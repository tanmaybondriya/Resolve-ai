import json
import re
from io import StringIO
from pathlib import PureWindowsPath

from fastapi import HTTPException, UploadFile, status

from app.modules.logs.models import LogFormat, MAX_LOG_BYTES


SUPPORTED_EXTENSIONS = {
    ".log": LogFormat.TEXT,
    ".txt": LogFormat.TEXT,
    ".json": LogFormat.JSON,
    ".jsonl": LogFormat.JSONL,
    ".ndjson": LogFormat.JSONL,
}
CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def reject_nonstandard_json(value: str) -> None:
    raise ValueError("Nonstandard JSON number")


def validate_json_content(text: str, log_format: LogFormat) -> None:
    try:
        if log_format == LogFormat.JSON:
            value = json.loads(text, parse_constant=reject_nonstandard_json)
            if isinstance(value, dict):
                return
            if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
                return
            raise ValueError("Expected JSON object or nonempty array of objects")

        for line in StringIO(text):
            if line.strip():
                value = json.loads(line, parse_constant=reject_nonstandard_json)
                if not isinstance(value, dict):
                    raise ValueError("Expected JSON object per line")
    except (ValueError, RecursionError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid structured log content",
        ) from exc


def validate_upload(file: UploadFile) -> tuple[str, LogFormat, bytes]:
    filename = file.filename or ""
    if (
        not filename
        or len(filename) > 255
        or filename != PureWindowsPath(filename).name
        or CONTROL_CHARACTERS.search(filename)
        or any(character in filename for character in "\n\r\t")
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Invalid filename"
        )

    log_format = SUPPORTED_EXTENSIONS.get(PureWindowsPath(filename).suffix.lower())
    if log_format is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Unsupported log file type"
        )

    content = file.file.read(MAX_LOG_BYTES + 1)
    if len(content) > MAX_LOG_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Log file exceeds 10 MiB"
        )

    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Log file must be UTF-8 text"
        ) from exc

    if not decoded.strip() or CONTROL_CHARACTERS.search(decoded):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Log file is empty or contains binary control characters",
        )
    if log_format != LogFormat.TEXT:
        validate_json_content(decoded, log_format)

    return filename, log_format, content
