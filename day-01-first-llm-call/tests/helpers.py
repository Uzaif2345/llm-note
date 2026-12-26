"""A tiny scripted HTTP server for provider and client tests."""
from __future__ import annotations

import http.server
import json
import threading


class ScriptedHandler(http.server.BaseHTTPRequestHandler):
    script: list[tuple[int, dict]] = []
    requests: list[dict] = []

    def do_POST(self) -> None:  # noqa: N802 (http.server naming)
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        body = json.loads(raw.decode("utf-8"))
        type(self).requests.append(
            {
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "body": body,
            }
        )
        if type(self).script:
            status, payload = type(self).script.pop(0)
        else:
            status, payload = 500, {"error": "script exhausted"}
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args) -> None:  # silence test output
        return


class MockServer:
    """Start a background HTTP server with a scripted list of (status, payload) responses."""

    def __init__(self, script: list[tuple[int, dict]]) -> None:
        self.handler = type(
            "Handler", (ScriptedHandler,), {"script": list(script), "requests": []}
        )
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self.handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address[0], self.server.server_address[1]
        return f"http://{host}:{port}/v1"

    @property
    def requests(self) -> list[dict]:
        return self.handler.requests

    def __enter__(self) -> "MockServer":
        self.thread.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self.server.shutdown()
        self.server.server_close()


def ok_payload(text: str = "Hello", prompt_tokens: int | None = 10,
               completion_tokens: int | None = 5) -> dict:
    payload: dict = {"choices": [{"message": {"role": "assistant", "content": text}}]}
    if prompt_tokens is not None:
        payload["usage"] = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens or 0,
        }
    return payload
