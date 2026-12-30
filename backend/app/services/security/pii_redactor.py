"""
What this file does: Detects and masks patient PII (names, SSNs, phones, emails, MRNs, Member IDs) before external AI calls.
Where data comes from: Raw hospital bill text submitted by users (`extract_details_from_claim.py`, `claim_graph.py`).
What we do: Swaps sensitive values for consistent placeholders (`<PERSON_1>`, `<US_SSN_1>`, `<MRN_1>`) and stores a token map.
What we pass next: Sends redacted text to OpenAI and lets authorized staff rehydrate placeholders from the Token Vault.
"""

import re
from dataclasses import dataclass, field

# Custom & standard patterns so redaction works locally even without heavy spaCy downloads
_ENTITY_PATTERNS: tuple[tuple[str, re.Pattern[str], int], ...] = (
    ("US_SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), 0),
    ("MRN", re.compile(r"\bMRN[-:\s]?\d{4,10}\b", re.IGNORECASE), 0),
    ("MEMBER_ID", re.compile(r"\bMEM-[A-Z0-9]{2,16}\b", re.IGNORECASE), 0),
    ("EMAIL_ADDRESS", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), 0),
    ("PHONE_NUMBER", re.compile(r"(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b"), 0),
    (
        "PERSON",
        re.compile(
            r"\b(?:Patient|Member|Name|Subscriber)\s*:\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})"
        ),
        1,
    ),
)


@dataclass(frozen=True)
class DetectedPiiSpan:
    """One detected sensitive span inside raw text."""

    entity_type: str
    start: int
    end: int
    original_value: str


@dataclass(frozen=True)
class RedactedTextResult:
    """Redacted text paired with its secret `{placeholder: original_value}` lookup map."""

    redacted_text: str
    token_map: dict[str, str] = field(default_factory=dict)
    entities_found: list[str] = field(default_factory=list)


class PiiRedactor:
    """Detects PII locally (Presidio + custom MRN/Member ID patterns) and swaps safe placeholders."""

    def __init__(self, *, use_presidio_if_available: bool = True) -> None:
        self._analyzer = None
        if use_presidio_if_available:
            self._analyzer = self._try_build_presidio_analyzer()

    @staticmethod
    def _try_build_presidio_analyzer() -> object | None:
        try:
            from presidio_analyzer import (  # type: ignore[import-not-found]
                AnalyzerEngine,
                Pattern,
                PatternRecognizer,
            )

            analyzer = AnalyzerEngine()
            mrn_recognizer = PatternRecognizer(
                supported_entity="MRN",
                patterns=[Pattern(name="mrn", regex=r"\bMRN[-:\s]?\d{4,10}\b", score=0.9)],
            )
            member_recognizer = PatternRecognizer(
                supported_entity="MEMBER_ID",
                patterns=[Pattern(name="mem_id", regex=r"\bMEM-[A-Z0-9]{2,16}\b", score=0.9)],
            )
            analyzer.registry.add_recognizer(mrn_recognizer)
            analyzer.registry.add_recognizer(member_recognizer)
            return analyzer
        except Exception:
            return None

    def detect_spans(self, text: str) -> list[DetectedPiiSpan]:
        """Find non-overlapping PII spans in text using Presidio (when loaded) + deterministic patterns."""
        spans: list[DetectedPiiSpan] = []

        if self._analyzer is not None:
            try:
                results = self._analyzer.analyze(  # type: ignore[attr-defined]
                    text=text,
                    entities=["PERSON", "US_SSN", "PHONE_NUMBER", "EMAIL_ADDRESS", "MRN", "MEMBER_ID"],
                    language="en",
                )
                for res in results:
                    spans.append(
                        DetectedPiiSpan(
                            entity_type=res.entity_type,
                            start=res.start,
                            end=res.end,
                            original_value=text[res.start : res.end],
                        )
                    )
            except Exception:
                pass

        for entity_type, pattern, group_idx in _ENTITY_PATTERNS:
            for match in pattern.finditer(text):
                start, end = match.span(group_idx)
                spans.append(
                    DetectedPiiSpan(
                        entity_type=entity_type,
                        start=start,
                        end=end,
                        original_value=match.group(group_idx),
                    )
                )

        # Deduplicate & keep non-overlapping spans sorted by start position
        spans.sort(key=lambda s: (s.start, -(s.end - s.start)))
        filtered: list[DetectedPiiSpan] = []
        last_end = -1
        for span in spans:
            if span.start >= last_end:
                filtered.append(span)
                last_end = span.end
        return filtered

    def redact(self, raw_text: str) -> RedactedTextResult:
        """Swap every detected PII value with a consistent numbered placeholder like `<PERSON_1>`."""
        spans = self.detect_spans(raw_text)
        if not spans:
            return RedactedTextResult(redacted_text=raw_text)

        counters: dict[str, int] = {}
        value_to_placeholder: dict[tuple[str, str], str] = {}
        token_map: dict[str, str] = {}
        entities_found: list[str] = []

        chunks: list[str] = []
        cursor = 0
        for span in spans:
            chunks.append(raw_text[cursor : span.start])
            cache_key = (span.entity_type, span.original_value)
            placeholder = value_to_placeholder.get(cache_key)
            if placeholder is None:
                counters[span.entity_type] = counters.get(span.entity_type, 0) + 1
                placeholder = f"<{span.entity_type}_{counters[span.entity_type]}>"
                value_to_placeholder[cache_key] = placeholder
                token_map[placeholder] = span.original_value
                entities_found.append(span.entity_type)
            chunks.append(placeholder)
            cursor = span.end

        chunks.append(raw_text[cursor:])
        return RedactedTextResult(
            redacted_text="".join(chunks),
            token_map=token_map,
            entities_found=entities_found,
        )

    @staticmethod
    def rehydrate(text: str, token_map: dict[str, str]) -> str:
        """Restore real values from placeholders (for authorized internal staff screens only)."""
        restored = text
        for placeholder, original_value in token_map.items():
            restored = restored.replace(placeholder, original_value)
        return restored
