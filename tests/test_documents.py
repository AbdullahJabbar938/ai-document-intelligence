import pytest
from fastapi import HTTPException
from app.documents import extract_document_bytes


def test_extract_txt_document():
    filename, pages, size = extract_document_bytes("notes.txt", b"hello DocMind", 1024)
    assert filename == "notes.txt"
    assert pages == [(None, "hello DocMind")]
    assert size == len(b"hello DocMind")


def test_reject_unsupported_document_type():
    with pytest.raises(HTTPException) as exc:
        extract_document_bytes("payload.exe", b"data", 1024)
    assert exc.value.status_code == 415


def test_reject_oversized_document():
    with pytest.raises(HTTPException) as exc:
        extract_document_bytes("notes.txt", b"x" * 20, 10)
    assert exc.value.status_code == 413
