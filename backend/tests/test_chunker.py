"""
What this file does: Tests Parent-Child chunking, token overlap, and table-row safety (`7.1`).
Where data comes from: Sample `TaggedPolicyDocument` fixtures in memory.
What we do: Verifies Parent/Child linking, overlap preservation, and repeated Markdown table headers.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from datetime import date
from pathlib import Path

from app.services.etl.chunker import chunk_tagged_policy_document
from app.services.etl.policy_tagger import TaggedPolicyBlock, TaggedPolicyDocument


def test_chunker_links_children_to_parents_with_overlap() -> None:
    lines = [
        f"Rule {i}: Outpatient imaging requires clinical documentation and prior approval."
        for i in range(1, 15)
    ]
    tagged_doc = TaggedPolicyDocument(
        file_path=Path("pol.pdf"),
        file_sha256="abc123",
        policy_id="POL-2026",
        effective_date=date(2026, 1, 1),
        skipped=False,
        blocks=[
            TaggedPolicyBlock(
                policy_id="POL-2026",
                page_number=4,
                section_title="Imaging Rules",
                effective_date=date(2026, 1, 1),
                block_type="text",
                content_markdown="\n".join(lines),
            )
        ],
    )

    result = chunk_tagged_policy_document(
        tagged_doc,
        parent_max_tokens=1200,
        parent_overlap_tokens=120,
        child_max_tokens=60,
        child_overlap_tokens=20,
    )

    assert len(result.parents) == 1
    assert len(result.children) >= 3
    parent = result.parents[0]
    assert parent.section_title == "Imaging Rules"
    assert all(child.parent_id == parent.parent_id for child in result.children)

    # Second child should overlap with the end of the first child
    first_last_line = result.children[0].content_markdown.splitlines()[-1]
    assert first_last_line in result.children[1].content_markdown


def test_chunker_keeps_table_rows_intact_and_repeats_header() -> None:
    table_markdown = "\n".join(
        [
            "| CPT | Service | Prior Auth | Max Allowed |",
            "| --- | --- | --- | --- |",
            "| 73721 | Knee MRI | Yes | $1,500.00 |",
            "| 70450 | Head CT | No | $900.00 |",
            "| 99214 | Office Visit | No | $250.00 |",
            "| 99285 | ER Visit Level 5 | No | $1,800.00 |",
        ]
    )
    tagged_doc = TaggedPolicyDocument(
        file_path=Path("table.pdf"),
        file_sha256="def456",
        policy_id="POL-2026",
        effective_date=date(2026, 1, 1),
        skipped=False,
        blocks=[
            TaggedPolicyBlock(
                policy_id="POL-2026",
                page_number=2,
                section_title="Fee Schedule",
                effective_date=date(2026, 1, 1),
                block_type="table",
                content_markdown=table_markdown,
            )
        ],
    )

    result = chunk_tagged_policy_document(
        tagged_doc,
        parent_max_tokens=1200,
        child_max_tokens=35,
        child_overlap_tokens=10,
    )

    assert len(result.children) >= 2
    for child in result.children:
        assert "| CPT | Service | Prior Auth | Max Allowed |" in child.content_markdown
