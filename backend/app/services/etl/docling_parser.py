"""
What this file does: Converts messy policy PDFs and hospital bills into table-safe Markdown and JSON using Docling.
Where data comes from: PDF files saved in `data/policies/` (or any uploaded policy/bill path).
What we do: Runs Docling with table-structure recognition and local OCR enabled so CPT tables stay intact.
What we pass next: Returns `ParsedPdfDocument` (Markdown + JSON + counts) for metadata tagging (`6.3`) and chunking (`7.1`).
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


class DoclingConverterProtocol(Protocol):
    """Minimal converter interface so tests can stub Docling offline."""

    def convert(self, source: Path) -> Any:
        ...


@dataclass(frozen=True)
class ParsedPdfDocument:
    """Table-safe Markdown and JSON output extracted from one PDF."""

    file_path: Path
    markdown_text: str
    json_dict: dict[str, Any]
    page_count: int
    table_count: int


def _build_default_docling_converter() -> DoclingConverterProtocol:
    """Create a Docling DocumentConverter with table structure and local OCR enabled."""
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_table_structure = True
    pipeline_options.do_ocr = True

    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options),
        }
    )


class DoclingPolicyParser:
    """Reads PDFs with Docling while keeping CPT tables and layout intact."""

    def __init__(self, converter: DoclingConverterProtocol | None = None) -> None:
        self._converter = converter

    def _get_converter(self) -> DoclingConverterProtocol:
        if self._converter is None:
            self._converter = _build_default_docling_converter()
        return self._converter

    def parse_pdf(self, pdf_path: Path | str) -> ParsedPdfDocument:
        """Parse a single PDF into table-safe Markdown and structured JSON."""
        path = Path(pdf_path)
        if not path.exists():
            raise FileNotFoundError(f"PDF file not found: {path}")
        if path.suffix.lower() != ".pdf":
            raise ValueError(f"Expected a .pdf file, got: {path.name}")

        conversion_result = self._get_converter().convert(path)
        document = conversion_result.document

        markdown_text = document.export_to_markdown()
        json_dict = document.export_to_dict()
        pages = json_dict.get("pages") or {}
        tables = json_dict.get("tables") or []

        return ParsedPdfDocument(
            file_path=path,
            markdown_text=markdown_text,
            json_dict=json_dict,
            page_count=len(pages),
            table_count=len(tables),
        )

    def parse_directory(self, directory_path: Path | str) -> list[ParsedPdfDocument]:
        """Parse all `.pdf` files in a folder sorted by filename."""
        directory = Path(directory_path)
        if not directory.exists():
            raise FileNotFoundError(f"Policy directory not found: {directory}")

        pdf_files = sorted(directory.glob("*.pdf"))
        return [self.parse_pdf(pdf_file) for pdf_file in pdf_files]
