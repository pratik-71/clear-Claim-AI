"""
What this file does: Tests page/section tagging and sha256 skip logic (`6.3`).
Where data comes from: Temporary `.pdf` files, a temp manifest JSON, and a stubbed Docling parser.
What we do: Verifies unchanged PDFs are skipped, modified PDFs are re-parsed, and blocks get exact tags.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from datetime import date
from pathlib import Path
from typing import Any

from app.services.etl.docling_parser import DoclingPolicyParser
from app.services.etl.policy_tagger import (
    PolicyIngestionManifest,
    ingest_policy_pdf,
)


class _FakeDoclingDocument:
    def export_to_markdown(self) -> str:
        return (
            "Policy ID: POL-2026\n"
            "Effective Date: 2026-01-01\n\n"
            "## Imaging & Prior Auth\n\n"
            "Knee MRI requires prior approval.\n"
        )

    def export_to_dict(self) -> dict[str, Any]:
        return {
            "pages": {"1": {"page_no": 1}, "2": {"page_no": 2}},
            "texts": [
                {
                    "label": "section_header",
                    "text": "General Coverage",
                    "prov": [{"page_no": 1}],
                },
                {
                    "label": "text",
                    "text": "Policy ID: POL-2026. Effective Date: 2026-01-01.",
                    "prov": [{"page_no": 1}],
                },
                {
                    "label": "section_header",
                    "text": "Imaging & Prior Auth",
                    "prov": [{"page_no": 2}],
                },
                {
                    "label": "text",
                    "text": "Knee MRI requires prior approval.",
                    "prov": [{"page_no": 2}],
                },
                {
                    "label": "section_header",
                    "text": "Silver Plan (POL-SILVER)",
                    "prov": [{"page_no": 3}],
                },
                {
                    "label": "text",
                    "text": "Annual imaging cap is $1,000.",
                    "prov": [{"page_no": 3}],
                },
            ],
            "tables": [
                {
                    "prov": [{"page_no": 2}],
                    "data": {
                        "grid": [
                            [{"text": "CPT"}, {"text": "Service"}, {"text": "Max"}],
                            [{"text": "73721"}, {"text": "Knee MRI"}, {"text": "$1,500"}],
                        ]
                    },
                }
            ],
        }


class _FakeConversionResult:
    document = _FakeDoclingDocument()


class _CountingConverter:
    def __init__(self) -> None:
        self.call_count = 0

    def convert(self, source: Path) -> _FakeConversionResult:
        self.call_count += 1
        return _FakeConversionResult()


def test_ingest_policy_pdf_tags_pages_sections_and_skips_unchanged(tmp_path: Path) -> None:
    pdf_path = tmp_path / "handbook.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nversion-1\n")

    manifest = PolicyIngestionManifest(tmp_path / ".ingested_manifest.json")
    converter = _CountingConverter()
    parser = DoclingPolicyParser(converter=converter)

    # First run parses and tags every block
    first_result = ingest_policy_pdf(pdf_path=pdf_path, manifest=manifest, parser=parser)
    assert first_result.skipped is False
    assert converter.call_count == 1
    assert first_result.policy_id == "POL-2026"
    assert first_result.effective_date == date(2026, 1, 1)

    # Check Page 2 text + table tags and Page 3 section-level policy override
    page_2_blocks = [b for b in first_result.blocks if b.page_number == 2]
    assert len(page_2_blocks) == 2
    assert all(b.section_title == "Imaging & Prior Auth" for b in page_2_blocks)
    assert "| 73721 | Knee MRI | $1,500 |" in page_2_blocks[1].content_markdown

    page_3_blocks = [b for b in first_result.blocks if b.page_number == 3]
    assert len(page_3_blocks) == 1
    assert page_3_blocks[0].policy_id == "POL-SILVER"
    assert page_3_blocks[0].section_title == "Silver Plan (POL-SILVER)"

    # Second run with unchanged PDF skips Docling completely
    second_result = ingest_policy_pdf(pdf_path=pdf_path, manifest=manifest, parser=parser)
    assert second_result.skipped is True
    assert converter.call_count == 1

    # Modifying the PDF changes sha256 and triggers re-parse
    pdf_path.write_bytes(b"%PDF-1.4\nversion-2\n")
    third_result = ingest_policy_pdf(pdf_path=pdf_path, manifest=manifest, parser=parser)
    assert third_result.skipped is False
    assert converter.call_count == 2
