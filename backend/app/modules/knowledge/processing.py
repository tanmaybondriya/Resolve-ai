from collections.abc import Iterator
from pathlib import PureWindowsPath
from unicodedata import normalize

from fastapi import HTTPException, UploadFile, status

from app.modules.logs.processing import redact


MAX_DOCUMENT_BYTES = 1024 * 1024
CHUNK_SIZE = 1200
OVERLAP = 150


def read_document(file: UploadFile) -> tuple[str, str]:
    filename = file.filename or ""
    path = PureWindowsPath(filename)
    if not filename or len(filename) > 255 or path.name != filename or not filename.isprintable():
        raise HTTPException(status_code=422, detail="Invalid document filename")
    if path.suffix.lower() not in {".md", ".txt"}:
        raise HTTPException(status_code=415, detail="Upload a Markdown or plain text document")
    raw = file.file.read(MAX_DOCUMENT_BYTES + 1)
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Document exceeds 1 MiB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="Document must be UTF-8") from exc
    if not text.strip() or any(ord(c) < 32 and c not in "\r\n\t" for c in text):
        raise HTTPException(status_code=422, detail="Document is empty or contains binary data")
    # Redact before splitting so a credential cannot straddle a chunk boundary.
    content = redact(normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n")).strip())
    return redact(filename)[:255], content


def split_document(content: str) -> Iterator[dict]:
    """Character offsets refer to the normalized, redacted text. End offsets are exclusive."""
    start = 0
    sequence = 1
    while start < len(content):
        end = min(start + CHUNK_SIZE, len(content))
        if end < len(content):
            # Prefer a paragraph, line or word break in the latter half of the chunk.
            for separator in ("\n\n", "\n", " "):
                stop = content.rfind(separator, start + CHUNK_SIZE // 2, end)
                if stop >= 0:
                    end = stop + len(separator)
                    break
        yield {
            "sequence": sequence, "start_offset": start, "end_offset": end,
            "content": content[start:end],
        }
        if end == len(content):
            break
        start = end - OVERLAP
        sequence += 1
