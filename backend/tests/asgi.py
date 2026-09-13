from __future__ import annotations

import json
from urllib.parse import urlsplit

from fastapi import FastAPI


async def request(
    app: FastAPI,
    method: str,
    target: str,
    body: dict | bytes | None = None,
    *,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    parsed = urlsplit(target)
    request_body = (
        b""
        if body is None
        else body
        if isinstance(body, bytes)
        else json.dumps(body).encode("utf-8")
    )
    messages: list[dict] = []
    request_sent = False

    async def receive() -> dict:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {
                "type": "http.request",
                "body": request_body,
                "more_body": False,
            }
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        messages.append(message)

    request_headers = (
        [(b"content-type", b"application/json")]
        if body is not None
        else []
    )
    request_headers.extend(
        (name.lower().encode("ascii"), value.encode("utf-8"))
        for name, value in (headers or {}).items()
    )
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": parsed.path,
        "raw_path": parsed.path.encode("ascii"),
        "query_string": parsed.query.encode("ascii"),
        "headers": request_headers,
        "client": ("test", 50000),
        "server": ("testserver", 80),
        "root_path": "",
    }

    await app(scope, receive, send)

    start = next(
        message for message in messages if message["type"] == "http.response.start"
    )
    response_body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    return start["status"], json.loads(response_body)
