import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from io import StringIO

from app.modules.logs.models import LogFormat


LEVELS = {
    "TRACE": "TRACE", "DEBUG": "DEBUG", "INFO": "INFO", "INFORMATION": "INFO",
    "WARN": "WARNING", "WARNING": "WARNING", "ERROR": "ERROR", "ERR": "ERROR",
    "CRITICAL": "CRITICAL", "FATAL": "CRITICAL", "PANIC": "CRITICAL",
}
TIMESTAMP = re.compile(
    r"^\[?(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\]?"
)
LEVEL = re.compile(r"^\[?([a-zA-Z]+)\]?(?=\s|:|$)")
SECRET = re.compile(
    r"""(?i)(?<![a-z0-9])(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|"""
    r"""token|authorization|cookie|set-cookie|client[_-]?secret|x-api-key)\b["']?\s*[:=]\s*"""
)
BEARER = re.compile(r"(?i)\b(?:bearer|basic)\s+[^\s,;]+")
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
URI_CREDENTIALS = re.compile(r"(://)[^/\s@]+@")
PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
    re.DOTALL,
)
INVALID_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


def redact(message: str) -> str:
    # Drop the rest of a credential-bearing line, including quoted or spaced values.
    message = PRIVATE_KEY.sub("[REDACTED]", message)
    message = INVALID_TEXT.sub("�", message)
    lines = []
    for line in StringIO(message, newline=None):
        line = line.rstrip("\n")
        match = SECRET.search(line)
        if match:
            line = line[:match.end()] + "[REDACTED]"
        line = BEARER.sub("[REDACTED]", line)
        line = URI_CREDENTIALS.sub(r"\1[REDACTED]@", line)
        line = EMAIL.sub("[EMAIL]", line)
        lines.append(IPV4.sub("[IP]", line))
    return "\n".join(lines)


def normalize_timestamp(value: object) -> datetime | None:
    try:
        if type(value) in (int, float):
            seconds = value / 1000 if abs(value) >= 100_000_000_000 else value
            return datetime.fromtimestamp(seconds, UTC)
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value.strip().replace(",", "."))
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC)
    except (ValueError, OverflowError, OSError):
        return None
    return None


def records(text: str, log_format: LogFormat) -> Iterator[dict]:
    if log_format == LogFormat.JSON:
        data = json.loads(text)
        yield from data if isinstance(data, list) else [data]
        return

    if log_format == LogFormat.TEXT:
        text = PRIVATE_KEY.sub("[REDACTED]", text)
    for line in StringIO(text, newline=None):
        line = line.strip()
        if not line:
            continue
        if log_format == LogFormat.JSONL:
            yield json.loads(line)
            continue

        timestamp = TIMESTAMP.match(line)
        if timestamp:
            line = line[timestamp.end():].lstrip()
        level = LEVEL.match(line)
        severity = level[1].upper() if level else ""
        if severity in LEVELS:
            line = line[level.end():].lstrip(" :")
        yield {
            "timestamp": timestamp[1] if timestamp else None,
            "level": severity,
            "message": line,
        }


def parse_entries(content: bytes, log_format: LogFormat) -> Iterator[dict]:
    for sequence, record in enumerate(records(content.decode("utf-8-sig"), log_format), 1):
        fields = {key.lower(): value for key, value in record.items()}
        timestamp = fields.get("timestamp", fields.get("@timestamp", fields.get("time")))
        severity = fields.get("level", fields.get("severity", fields.get("loglevel")))
        message = fields.get("message", fields.get("msg", fields.get("event")))
        if not isinstance(message, str):
            message = "[No text message]"
        yield {
            "sequence": sequence,
            "timestamp": normalize_timestamp(timestamp),
            "severity": LEVELS.get(str(severity).strip().upper(), "UNKNOWN"),
            "message": redact(message),
        }
