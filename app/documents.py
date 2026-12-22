from io import BytesIO
from pathlib import Path
import fitz
from docx import Document as DocxDocument
from fastapi import HTTPException, UploadFile

ALLOWED = {".pdf", ".docx", ".txt"}


def extract_document_bytes(filename: str, raw: bytes, max_bytes: int) -> tuple[str, list[tuple[int | None, str]], int]:
    filename = Path(filename or "document").name
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED:
        raise HTTPException(status_code=415, detail="Supported formats are PDF, DOCX and TXT.")
    if len(raw) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds the {max_bytes // (1024*1024)} MB upload limit.")
    if not raw:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    pages: list[tuple[int | None, str]] = []
    try:
        if suffix == ".pdf":
            pdf = fitz.open(stream=raw, filetype="pdf")
            if pdf.is_encrypted:
                pdf.close()
                raise HTTPException(status_code=400, detail="Password-protected PDFs are not supported.")
            pages = [(i + 1, page.get_text("text").strip()) for i, page in enumerate(pdf)]
            pdf.close()
        elif suffix == ".docx":
            doc = DocxDocument(BytesIO(raw))
            text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
            for table in doc.tables:
                for row in table.rows:
                    text += "\n" + " | ".join(cell.text for cell in row.cells)
            pages = [(None, text.strip())]
        else:
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("utf-8", errors="replace")
            pages = [(None, text.strip())]
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read this document: {exc}")
    if not any(text for _, text in pages):
        raise HTTPException(status_code=400, detail="No readable text was found. Scanned PDFs need OCR before upload.")
    return filename, pages, len(raw)


async def extract_document(file: UploadFile, max_bytes: int) -> tuple[str, list[tuple[int | None, str]], int, bytes]:
    filename = Path(file.filename or "document").name
    raw = await file.read(max_bytes + 1)
    name, pages, size = extract_document_bytes(filename, raw, max_bytes)
    return name, pages, size, raw
