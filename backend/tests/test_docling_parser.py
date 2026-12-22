"""
What this file does: Tests the Docling table-safe PDF parser (`6.2`).
Where data comes from: Temporary `.pdf` files and an in-memory Docling converter stub.
What we do: Verifies Markdown/JSON extraction, table counts, directory parsing, and missing/invalid file errors.
What we pass next: Reports pass/fail results via `pytest` without downloading OCR models.
"""

from pathlib import Path
from typing import Any

import pytest

from app.services.etl.docling_parser import DoclingPolicyParser, ParsedPdfDocument


class _FakeDoclingDocument:
    def export_to_markdown(self) -> str:
        return (
            "# Imaging Policy\n\n"
            "| CPT Code | Service | Prior Auth | Max Allowed |\n"
            "| --- | --- | --- | --- |\n"
            "| 73721 | Knee MRI | Yes | $1,500.00 |\n"
        )

    def export_to_dict(self) -> dict[str, Any]:
        return {
            "pages": {"1": {"page_no": 1}},
            "tables": [{"id": "table_0"}],
        }


class _FakeConversionResult:
    document = _FakeDoclingDocument()


class _FakeConverter:
    def __init__(self) -> None:
        self.called_paths: list[Path] = []

    def convert(self, source: Path) -> _FakeConversionResult:
        self.called_paths.append(source)
        return _FakeConversionResult()


def test_parse_pdf_preserves_markdown_tables_and_counts(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample_policy.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n%fake\n")

    fake_converter = _FakeConverter()
    parser = DoclingPolicyParser(converter=fake_converter)

    parsed = parser.parse_pdf(pdf_path)

    assert isinstance(parsed, ParsedPdfDocument)
    assert parsed.file_path == pdf_path
    assert "| 73721 | Knee MRI | Yes | $1,500.00 |" in parsed.markdown_text
    assert parsed.page_count == 1
    assert parsed.table_count == 1
    assert fake_converter.called_paths == [pdf_path]


def test_parse_directory_reads_only_pdf_files_sorted(tmp_path: Path) -> None:
    (tmp_path / "b_policy.pdf").write_bytes(b"%PDF-1.4\n")
    (tmp_path / "a_policy.pdf").write_bytes(b"%PDF-1.4\n")
    (tmp_path / "README.md").write_text("ignore me", encoding="utf-8")

    fake_converter = _FakeConverter()
    parser = DoclingPolicyParser(converter=fake_converter)

    results = parser.parse_directory(tmp_path)

    assert [item.file_path.name for item in results] == ["a_policy.pdf", "b_policy.pdf"]


def test_parse_pdf_raises_for_missing_or_non_pdf(tmp_path: Path) -> None:
    parser = DoclingPolicyParser(converter=_FakeConverter())

    with pytest.raises(FileNotFoundError):
        parser.parse_pdf(tmp_path / "missing.pdf")

    txt_path = tmp_path / "notes.txt"
    txt_path.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError):
        parser.parse_pdf(txt_path)
