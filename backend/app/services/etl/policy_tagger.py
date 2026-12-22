"""
What this file does: Tags parsed policy blocks with page/section metadata and skips unchanged PDFs via sha256.
Where data comes from: `ParsedPdfDocument` from `docling_parser.py` and `.pdf` files in `data/policies/`.
What we do: Computes sha256 hashes to skip already-read files and attaches `policy_id`, `page_number`, `section_title`, and `effective_date`.
What we pass next: Returns `TaggedPolicyDocument` blocks ready for chunking (`7.1`) and `pgvector` storage (`7.2`).
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal

from app.services.etl.docling_parser import DoclingPolicyParser, ParsedPdfDocument

POLICY_ID_REGEX = re.compile(
    r"(?:Policy\s*ID|Plan\s*ID|Plan\s*Code)\s*[:#]\s*([A-Z0-9][A-Z0-9_-]{2,63})",
    re.IGNORECASE,
)
SECTION_POLICY_OVERRIDE_REGEX = re.compile(r"\b(POL-[A-Z0-9_-]{2,32})\b")
EFFECTIVE_DATE_REGEX = re.compile(
    r"Effective\s*Date\s*[:#]?\s*(\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TaggedPolicyBlock:
    """One parsed text or table block tagged with exact source citation metadata."""

    policy_id: str
    page_number: int
    section_title: str
    effective_date: date | None
    block_type: Literal["text", "table"]
    content_markdown: str


@dataclass(frozen=True)
class TaggedPolicyDocument:
    """Full tagged result for one PDF, or a skipped marker if sha256 was unchanged."""

    file_path: Path
    file_sha256: str
    policy_id: str
    effective_date: date | None
    skipped: bool
    blocks: list[TaggedPolicyBlock] = field(default_factory=list)
    detected_effective_dates: list[date] = field(default_factory=list)


def compute_file_sha256(file_path: Path | str) -> str:
    """Compute the hex sha256 fingerprint of a file without loading it all into RAM."""
    path = Path(file_path)
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


class PolicyIngestionManifest:
    """Tracks `{filename: sha256}` in a JSON file so unchanged PDFs are skipped."""

    def __init__(self, manifest_path: Path | str) -> None:
        self.manifest_path = Path(manifest_path)
        self._hashes: dict[str, str] = self._load()

    def _load(self) -> dict[str, str]:
        if not self.manifest_path.exists():
            return {}
        raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in raw.items()}

    def save(self) -> None:
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(
            json.dumps(self._hashes, indent=2, sort_keys=True),
            encoding="utf-8",
        )

    def is_unchanged(self, file_path: Path, file_sha256: str) -> bool:
        key = file_path.name
        return self._hashes.get(key) == file_sha256

    def mark_ingested(self, file_path: Path, file_sha256: str) -> None:
        self._hashes[file_path.name] = file_sha256
        self.save()


def _extract_page_number(item: dict[str, Any], default_page: int = 1) -> int:
    prov = item.get("prov") or []
    if prov and isinstance(prov[0], dict) and "page_no" in prov[0]:
        return int(prov[0]["page_no"])
    return default_page


def resolve_policy_metadata(
    markdown_text: str,
    file_path: Path,
    explicit_policy_id: str | None = None,
    explicit_effective_date: date | None = None,
) -> tuple[str, date | None, list[date]]:
    """Resolve policy_id and effective_date using explicit input first, then full-doc regex."""
    resolved_policy_id = explicit_policy_id
    if not resolved_policy_id:
        match = POLICY_ID_REGEX.search(markdown_text)
        resolved_policy_id = match.group(1).upper() if match else file_path.stem

    found_dates: list[date] = []
    for raw_date in EFFECTIVE_DATE_REGEX.findall(markdown_text):
        try:
            parsed_date = date.fromisoformat(raw_date)
        except ValueError:
            continue
        if parsed_date not in found_dates:
            found_dates.append(parsed_date)

    resolved_effective_date = explicit_effective_date or (
        found_dates[0] if found_dates else None
    )
    return resolved_policy_id, resolved_effective_date, found_dates


def _table_dict_to_markdown(table_item: dict[str, Any]) -> str:
    """Convert a Docling table dict into Markdown rows if grid data is present."""
    if isinstance(table_item.get("markdown"), str) and table_item["markdown"].strip():
        return table_item["markdown"].strip()

    grid = (table_item.get("data") or {}).get("grid") or []
    if not grid:
        return ""

    rows: list[str] = []
    for row_index, row in enumerate(grid):
        cells = [str(cell.get("text", "")).strip() for cell in row]
        rows.append("| " + " | ".join(cells) + " |")
        if row_index == 0:
            rows.append("| " + " | ".join("---" for _ in cells) + " |")
    return "\n".join(rows)


def tag_parsed_policy_document(
    parsed_doc: ParsedPdfDocument,
    file_sha256: str,
    explicit_policy_id: str | None = None,
    explicit_effective_date: date | None = None,
) -> TaggedPolicyDocument:
    """Attach policy_id, page_number, section_title, and effective_date to every block."""
    doc_policy_id, doc_effective_date, found_dates = resolve_policy_metadata(
        markdown_text=parsed_doc.markdown_text,
        file_path=parsed_doc.file_path,
        explicit_policy_id=explicit_policy_id,
        explicit_effective_date=explicit_effective_date,
    )

    json_dict = parsed_doc.json_dict
    raw_texts = json_dict.get("texts") or []
    raw_tables = json_dict.get("tables") or []

    # Combine texts and tables ordered by (page_no, source_order)
    ordered_items: list[tuple[int, int, str, dict[str, Any]]] = []
    for idx, item in enumerate(raw_texts):
        ordered_items.append((_extract_page_number(item), idx, "text", item))
    for idx, item in enumerate(raw_tables):
        ordered_items.append(
            (_extract_page_number(item), len(raw_texts) + idx, "table", item)
        )
    ordered_items.sort(key=lambda entry: (entry[0], entry[1]))

    blocks: list[TaggedPolicyBlock] = []
    current_section = "General"
    current_policy_id = doc_policy_id

    for page_no, _, kind, item in ordered_items:
        if kind == "text":
            label = str(item.get("label", "text"))
            text_value = str(item.get("text", "")).strip()
            if not text_value:
                continue

            if label in {"section_header", "title"}:
                current_section = text_value
                if explicit_policy_id is None:
                    override_match = SECTION_POLICY_OVERRIDE_REGEX.search(text_value)
                    current_policy_id = (
                        override_match.group(1).upper()
                        if override_match
                        else doc_policy_id
                    )
                continue

            blocks.append(
                TaggedPolicyBlock(
                    policy_id=current_policy_id,
                    page_number=page_no,
                    section_title=current_section,
                    effective_date=doc_effective_date,
                    block_type="text",
                    content_markdown=text_value,
                )
            )
        else:
            table_md = _table_dict_to_markdown(item)
            if not table_md:
                continue
            blocks.append(
                TaggedPolicyBlock(
                    policy_id=current_policy_id,
                    page_number=page_no,
                    section_title=current_section,
                    effective_date=doc_effective_date,
                    block_type="table",
                    content_markdown=table_md,
                )
            )

    if not blocks and parsed_doc.markdown_text.strip():
        blocks.append(
            TaggedPolicyBlock(
                policy_id=doc_policy_id,
                page_number=1,
                section_title="General",
                effective_date=doc_effective_date,
                block_type="text",
                content_markdown=parsed_doc.markdown_text.strip(),
            )
        )

    return TaggedPolicyDocument(
        file_path=parsed_doc.file_path,
        file_sha256=file_sha256,
        policy_id=doc_policy_id,
        effective_date=doc_effective_date,
        skipped=False,
        blocks=blocks,
        detected_effective_dates=found_dates,
    )


def ingest_policy_pdf(
    pdf_path: Path | str,
    manifest: PolicyIngestionManifest,
    parser: DoclingPolicyParser | None = None,
    explicit_policy_id: str | None = None,
    explicit_effective_date: date | None = None,
    force: bool = False,
) -> TaggedPolicyDocument:
    """Skip unchanged PDFs by sha256; otherwise parse with Docling and tag every block."""
    path = Path(pdf_path)
    file_sha256 = compute_file_sha256(path)

    if not force and manifest.is_unchanged(path, file_sha256):
        fallback_policy_id = explicit_policy_id or path.stem
        return TaggedPolicyDocument(
            file_path=path,
            file_sha256=file_sha256,
            policy_id=fallback_policy_id,
            effective_date=explicit_effective_date,
            skipped=True,
            blocks=[],
        )

    active_parser = parser or DoclingPolicyParser()
    parsed_doc = active_parser.parse_pdf(path)
    tagged_doc = tag_parsed_policy_document(
        parsed_doc=parsed_doc,
        file_sha256=file_sha256,
        explicit_policy_id=explicit_policy_id,
        explicit_effective_date=explicit_effective_date,
    )
    manifest.mark_ingested(path, file_sha256)
    return tagged_doc
