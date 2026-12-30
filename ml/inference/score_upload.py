"""Score processed windows through the authenticated local ResolveAI API."""

import argparse
import json
from datetime import UTC, datetime
from getpass import getpass
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import UUID

from backend.app.modules.logs.features import LogWindow
from backend.app.modules.logs.detector import load_detector, score_rows


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Keep the bearer token on the intended local API.
        return None


def score_upload(incident_id: UUID, upload_id: UUID, token: str, port: int = 8000) -> dict:
    detector = load_detector()
    client = build_opener(ProxyHandler({}), NoRedirect())
    url = f"http://127.0.0.1:{port}/incidents/{incident_id}/logs/{upload_id}/features"
    windows = []
    offset = 0
    while True:
        request = Request(
            f"{url}?limit=100&offset={offset}", headers={"Authorization": f"Bearer {token}"}
        )
        with client.open(request, timeout=30) as response:
            page = json.load(response)
        if UUID(page["upload_id"]) != upload_id or page["window_seconds"] != detector["window_seconds"]:
            raise ValueError("Unexpected upload or window size in the features response")
        for row in page["windows"]:
            start = datetime.fromisoformat(row["window_start"])
            if start.tzinfo is None or start.second or start.microsecond:
                raise ValueError("Expected timezone-aware minute windows")
            row["window_start"] = start.astimezone(UTC)
            if windows and row["window_start"] <= windows[-1].window_start:
                raise ValueError("Expected distinct chronological windows")
            windows.append(LogWindow(**row))
        if not page["has_more"]:
            break
        if not page["windows"]:
            raise ValueError("Empty intermediate features page")
        offset += len(page["windows"])

    if not windows:
        raise ValueError("No timestamped windows to score. Check the log timestamps.")

    results = score_rows(windows, detector)
    return {
        "incident_id": str(incident_id),
        "upload_id": str(upload_id),
        "missing_timestamp_count": page["missing_timestamp_count"],
        "window_count": len(windows),
        "flagged_count": sum(row["flagged"] for row in results),
        "windows": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("incident_id", type=UUID)
    parser.add_argument("upload_id", type=UUID)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    token = getpass("Access token (without Bearer): ").strip()
    try:
        report = score_upload(args.incident_id, args.upload_id, token, args.port)
    except HTTPError as exc:
        if exc.code == 409:
            parser.error("Process this upload first using POST /incidents/{incident_id}/logs/{upload_id}/process")
        parser.error(f"Features request returned HTTP {exc.code}. Check access and upload IDs.")
    except (URLError, TimeoutError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
