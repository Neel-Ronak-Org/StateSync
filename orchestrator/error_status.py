"""The HTTP status for an error code returned by the store (workspaces, library)."""

from __future__ import annotations

ERROR_STATUS: dict[str, int] = {"not_found": 404, "invalid": 422, "limit_reached": 409}


def error_status(code: str | None) -> int:
    return ERROR_STATUS.get(code or "", 500)
