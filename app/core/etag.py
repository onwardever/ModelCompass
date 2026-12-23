import re

from fastapi import Response

from app.core.errors import AppError

_REVISION = re.compile(r'^"?([1-9][0-9]*)"?$')


def revision_etag(revision: int) -> str:
    return f'"{revision}"'


def set_etag(response: Response, revision: int) -> None:
    response.headers["ETag"] = revision_etag(revision)


def parse_if_match(value: str | None) -> int | None:
    if value is None or value.strip() == "*":
        return None
    match = _REVISION.fullmatch(value.strip())
    if match is None:
        raise AppError(400, "INVALID_ETAG", "If-Match must contain one revision ETag or *.")
    return int(match.group(1))


def matches_if_none_match(value: str | None, revision: int) -> bool:
    if value is None:
        return False
    expected = revision_etag(revision)
    for candidate in value.split(","):
        candidate = candidate.strip()
        if candidate == "*" or candidate == expected or candidate == f"W/{expected}":
            return True
    return False
