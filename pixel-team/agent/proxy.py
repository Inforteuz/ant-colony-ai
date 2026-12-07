"""Key-holding proxy: the only thing a sandboxed coding agent can reach.

The API key arrives on stdin, so it never exists in the agent container, in an
environment variable or on disk. Only the Messages API is forwarded, only for
allowed models, and the whole task shares one token budget.
"""

import http.client
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ALLOWED_PATHS = {"/v1/messages", "/v1/messages/count_tokens"}
MAX_BODY = 8_000_000
USAGE_FIELD = re.compile(
    rb'"(input_tokens|output_tokens|cache_creation_input_tokens|cache_read_input_tokens)"\s*:\s*(\d+)'
)


class Meter:
    def __init__(self, token_budget, request_budget):
        self.token_budget, self.request_budget = token_budget, request_budget
        self.tokens = self.requests = 0
        self.lock = threading.Lock()

    def admit(self):
        with self.lock:
            if self.requests >= self.request_budget or self.tokens >= self.token_budget:
                return False
            self.requests += 1
            return True

    def add(self, body):
        # Streaming repeats usage fields cumulatively, so keep the largest of each.
        seen = {}
        for name, value in USAGE_FIELD.findall(body):
            seen[name] = max(seen.get(name, 0), int(value))
        spent = sum(
            value // 10 if name == b"cache_read_input_tokens" else value
            for name, value in seen.items()
        )
        with self.lock:
            self.tokens += spent
        return spent


def make_handler(upstream, key, models, meter):
    target = urlsplit(upstream)
    connection_class = (
        http.client.HTTPSConnection
        if target.scheme == "https"
        else http.client.HTTPConnection
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def refuse(self, status, message):
            body = json.dumps(
                {"type": "error", "error": {"type": "invalid_request_error", "message": message}}
            ).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                return self.refuse(200, "ok")
            self.refuse(404, "not forwarded")

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path not in ALLOWED_PATHS:
                return self.refuse(404, "not forwarded")
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    raise ValueError
                body = self.rfile.read(length)
                model = json.loads(body)["model"]
            except (ValueError, KeyError, TypeError):
                return self.refuse(400, "invalid request")
            if model not in models:
                return self.refuse(400, "model not allowed")
            if not meter.admit():
                return self.refuse(400, "task budget exhausted")
            headers = {
                "Content-Type": "application/json",
                "Authorization": "Bearer " + key,
                "x-api-key": key,
                "anthropic-version": self.headers.get("anthropic-version", "2023-06-01"),
            }
            if beta := self.headers.get("anthropic-beta"):
                headers["anthropic-beta"] = beta
            connection = connection_class(target.netloc, timeout=600)
            try:
                connection.request(
                    "POST", target.path.rstrip("/") + path.removeprefix("/v1"), body, headers
                )
                response = connection.getresponse()
                self.send_response(response.status)
                self.send_header(
                    "Content-Type", response.getheader("Content-Type", "application/json")
                )
                self.send_header("Connection", "close")
                self.end_headers()
                received = bytearray()
                while chunk := response.read1(65536):
                    received.extend(chunk)
                    self.wfile.write(chunk)
                    self.wfile.flush()
                if response.status == 200 and path == "/v1/messages":
                    meter.add(bytes(received))
                    print(
                        json.dumps({"requests": meter.requests, "tokens": meter.tokens}),
                        flush=True,
                    )
            except (OSError, http.client.HTTPException):
                try:
                    self.refuse(502, "upstream unavailable")
                except OSError:
                    pass
            finally:
                connection.close()
                self.close_connection = True

    return Handler


def main():
    key = sys.stdin.readline().strip()
    if not key:
        raise SystemExit("API key expected on stdin")
    meter = Meter(
        int(os.getenv("TOKEN_BUDGET", "600000")),
        int(os.getenv("REQUEST_BUDGET", "60")),
    )
    handler = make_handler(
        os.getenv("UPSTREAM", "https://api.smartface.uz/v1"),
        key,
        set(os.getenv("MODELS", "claude-sonnet-5-5 claude-haiku-5-5").split()),
        meter,
    )
    ThreadingHTTPServer(("0.0.0.0", 8080), handler).serve_forever()


if __name__ == "__main__":
    main()
