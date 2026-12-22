"""
What this file does: Splits tagged policy sections into small Child chunks (~250 tokens) linked to Parent sections (~1,200 tokens).
Where data comes from: `TaggedPolicyDocument` from `policy_tagger.py`.
What we do: Groups blocks by section, splits with token overlap, and keeps Markdown table rows + headers intact.
What we pass next: Returns `ChunkedPolicyResult` (`parents` + `children`) for Postgres `pgvector` storage (`7.2`) and embedding (`7.3`).
"""

import math
from dataclasses import dataclass
from datetime import date

from app.services.etl.policy_tagger import TaggedPolicyBlock, TaggedPolicyDocument

DEFAULT_PARENT_MAX_TOKENS = 1200
DEFAULT_PARENT_OVERLAP_TOKENS = 120
DEFAULT_CHILD_MAX_TOKENS = 250
DEFAULT_CHILD_OVERLAP_TOKENS = 40


@dataclass(frozen=True)
class PolicyParentChunk:
    """Larger policy section (~1,200 tokens) handed to the AI for full context."""

    parent_id: str
    policy_id: str
    section_title: str
    page_start: int
    page_end: int
    effective_date: date | None
    token_count: int
    content_markdown: str


@dataclass(frozen=True)
class PolicyChildChunk:
    """Small searchable snippet (~250 tokens) linked to its Parent via `parent_id`."""

    chunk_id: str
    parent_id: str
    policy_id: str
    section_title: str
    page_number: int
    effective_date: date | None
    chunk_index: int
    token_count: int
    content_markdown: str


@dataclass(frozen=True)
class ChunkedPolicyResult:
    """All Parent and Child chunks produced from one tagged policy document."""

    policy_id: str
    parents: list[PolicyParentChunk]
    children: list[PolicyChildChunk]


def estimate_tokens(text: str) -> int:
    """Estimate token count (~4 characters per token) without external tokenizers."""
    stripped = text.strip()
    if not stripped:
        return 0
    return max(1, math.ceil(len(stripped) / 4))


def _is_markdown_table_header(lines: list[str]) -> bool:
    return (
        len(lines) >= 2
        and lines[0].lstrip().startswith("|")
        and lines[1].lstrip().startswith("|")
        and "---" in lines[1]
    )


def _split_text_into_units(text: str) -> list[str]:
    """Split text into atomic units (lines / table rows) so we never cut mid-row."""
    raw_lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    return raw_lines if raw_lines else [text.strip()]


def _split_units_with_overlap(
    units: list[str],
    max_tokens: int,
    overlap_tokens: int,
) -> list[str]:
    """Group units into chunks <= max_tokens, carrying trailing overlap into the next chunk."""
    if not units:
        return []

    table_header: list[str] = units[:2] if _is_markdown_table_header(units) else []
    header_tokens = estimate_tokens("\n".join(table_header)) if table_header else 0

    chunks: list[str] = []
    current_units: list[str] = []
    current_tokens = 0

    idx = 0
    while idx < len(units):
        unit = units[idx]
        unit_tokens = estimate_tokens(unit)

        if current_units and current_tokens + unit_tokens > max_tokens:
            chunks.append("\n".join(current_units))

            # Build overlap tail from the end of current_units
            overlap_units: list[str] = []
            overlap_sum = 0
            for prev_unit in reversed(current_units):
                if prev_unit in table_header:
                    continue
                prev_tokens = estimate_tokens(prev_unit)
                if overlap_sum + prev_tokens > overlap_tokens:
                    break
                overlap_units.insert(0, prev_unit)
                overlap_sum += prev_tokens

            # Re-attach Markdown table header if splitting inside a table
            if table_header and idx >= 2:
                current_units = [*table_header, *overlap_units]
                current_tokens = header_tokens + overlap_sum
            else:
                current_units = overlap_units
                current_tokens = overlap_sum

            # Prevent infinite loop if a single unit exceeds max_tokens
            if current_tokens + unit_tokens > max_tokens and not current_units:
                chunks.append(unit)
                idx += 1
                continue

        current_units.append(unit)
        current_tokens += unit_tokens
        idx += 1

    if current_units:
        chunks.append("\n".join(current_units))

    return chunks


def _group_blocks_by_section(
    blocks: list[TaggedPolicyBlock],
) -> list[list[TaggedPolicyBlock]]:
    """Group consecutive blocks that share the same (policy_id, section_title)."""
    if not blocks:
        return []

    groups: list[list[TaggedPolicyBlock]] = [[blocks[0]]]
    for block in blocks[1:]:
        prev = groups[-1][-1]
        if (
            block.policy_id == prev.policy_id
            and block.section_title == prev.section_title
        ):
            groups[-1].append(block)
        else:
            groups.append([block])
    return groups


def chunk_tagged_policy_document(
    tagged_doc: TaggedPolicyDocument,
    *,
    parent_max_tokens: int = DEFAULT_PARENT_MAX_TOKENS,
    parent_overlap_tokens: int = DEFAULT_PARENT_OVERLAP_TOKENS,
    child_max_tokens: int = DEFAULT_CHILD_MAX_TOKENS,
    child_overlap_tokens: int = DEFAULT_CHILD_OVERLAP_TOKENS,
) -> ChunkedPolicyResult:
    """Split a tagged policy document into Parent (~1,200 tok) and Child (~250 tok) chunks."""
    if parent_max_tokens <= 0 or child_max_tokens <= 0:
        raise ValueError("Token limits must be positive.")
    if parent_overlap_tokens < 0 or child_overlap_tokens < 0:
        raise ValueError("Overlap tokens cannot be negative.")

    parents: list[PolicyParentChunk] = []
    children: list[PolicyChildChunk] = []
    parent_counter = 0

    for section_blocks in _group_blocks_by_section(tagged_doc.blocks):
        first_block = section_blocks[0]
        section_units: list[str] = []
        for block in section_blocks:
            section_units.extend(_split_text_into_units(block.content_markdown))

        parent_texts = _split_units_with_overlap(
            units=section_units,
            max_tokens=parent_max_tokens,
            overlap_tokens=parent_overlap_tokens,
        )

        page_start = min(b.page_number for b in section_blocks)
        page_end = max(b.page_number for b in section_blocks)

        for parent_text in parent_texts:
            parent_counter += 1
            parent_id = f"{first_block.policy_id}::p{parent_counter}"

            parents.append(
                PolicyParentChunk(
                    parent_id=parent_id,
                    policy_id=first_block.policy_id,
                    section_title=first_block.section_title,
                    page_start=page_start,
                    page_end=page_end,
                    effective_date=first_block.effective_date,
                    token_count=estimate_tokens(parent_text),
                    content_markdown=parent_text,
                )
            )

            child_units = _split_text_into_units(parent_text)
            child_texts = _split_units_with_overlap(
                units=child_units,
                max_tokens=child_max_tokens,
                overlap_tokens=child_overlap_tokens,
            )

            for child_idx, child_text in enumerate(child_texts, start=1):
                children.append(
                    PolicyChildChunk(
                        chunk_id=f"{parent_id}::c{child_idx}",
                        parent_id=parent_id,
                        policy_id=first_block.policy_id,
                        section_title=first_block.section_title,
                        page_number=page_start,
                        effective_date=first_block.effective_date,
                        chunk_index=child_idx,
                        token_count=estimate_tokens(child_text),
                        content_markdown=child_text,
                    )
                )

    return ChunkedPolicyResult(
        policy_id=tagged_doc.policy_id,
        parents=parents,
        children=children,
    )
