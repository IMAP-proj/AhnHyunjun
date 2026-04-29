"""PDF 첨부파일에서 페이지별 텍스트를 추출한다."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from project_paths import resolve_project_path


def extract_pdf_text_pages(pdf_path: Path) -> list[dict[str, Any]]:
    """pdfplumber를 우선 사용하고, 없으면 pypdf로 PDF 텍스트를 추출한다."""

    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF 파일을 찾을 수 없습니다: {pdf_path}")

    try:
        import pdfplumber

        pages = []
        with pdfplumber.open(str(pdf_path)) as pdf:
            for index, page in enumerate(pdf.pages, 1):
                pages.append({"page": index, "text": page.extract_text() or ""})
        return pages
    except ModuleNotFoundError:
        pass

    try:
        from pypdf import PdfReader
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "PDF 텍스트 추출에는 pdfplumber 또는 pypdf가 필요합니다. "
            "`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` 실행 후 다시 실행하세요."
        ) from exc

    reader = PdfReader(str(pdf_path))
    return [
        {"page": index, "text": page.extract_text() or ""}
        for index, page in enumerate(reader.pages, 1)
    ]


def attach_pdf_text(mail: dict[str, Any]) -> dict[str, Any]:
    """메일 첨부파일의 source_pdf_path를 text_pages로 변환한다."""

    prepared = {**mail}
    attachments = []
    for attachment in mail.get("attachments", []):
        item = {**attachment}
        source_pdf_path = item.get("source_pdf_path")
        if source_pdf_path:
            pdf_path = resolve_project_path(source_pdf_path)
            text_pages = extract_pdf_text_pages(pdf_path)
            item["text_pages"] = text_pages
            item["page_count"] = len(text_pages)
            item["extraction_method"] = "pdfplumber_or_pypdf"
            item["resolved_pdf_path"] = str(pdf_path)
        attachments.append(item)
    prepared["attachments"] = attachments
    return prepared
