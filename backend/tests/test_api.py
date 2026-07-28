import json
import unittest

from app.main import app


async def request(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    request_body = b"" if body is None else json.dumps(body).encode("utf-8")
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

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": (
            [(b"content-type", b"application/json")]
            if body is not None
            else []
        ),
        "client": ("test", 50000),
        "server": ("testserver", 80),
        "root_path": "",
    }

    await app(scope, receive, send)

    start = next(message for message in messages if message["type"] == "http.response.start")
    response_body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    return start["status"], json.loads(response_body)


class ApiContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_success(self) -> None:
        status, response = await request("GET", "/api/health")

        self.assertEqual(status, 200)
        self.assertEqual(
            response,
            {
                "ok": True,
                "data": {"status": "ok"},
                "error": None,
            },
        )

    async def test_chat_success(self) -> None:
        status, response = await request(
            "POST",
            "/api/chat",
            {"message": "在吗？"},
        )

        self.assertEqual(status, 200)
        self.assertEqual(
            response,
            {
                "ok": True,
                "data": {"reply": "我在。"},
                "error": None,
            },
        )

    async def test_chat_validation_error(self) -> None:
        status, response = await request("POST", "/api/chat", {})

        self.assertEqual(status, 422)
        self.assertEqual(
            response,
            {
                "ok": False,
                "data": None,
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "请求参数无效。",
                },
            },
        )


if __name__ == "__main__":
    unittest.main()
