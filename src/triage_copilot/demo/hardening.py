"""Request-size limit and response headers for the public app, as plain ASGI middleware."""

from __future__ import annotations

import json

MAX_BODY_BYTES = 1_000_000

# Gradio's own page at "/" injects inline scripts and styles, so the CSP stays on the pages this
# repository writes; the Bandeja loads only its own files and fetches only its own origin.
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'"
)
CSP_PREFIX = "/bandeja"
LIMITED_PREFIX = "/api/"


class TooLarge(Exception):
    pass


class Hardening:
    def __init__(self, app, max_body: int = MAX_BODY_BYTES):
        self.app = app
        self.max_body = max_body

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        started = False

        async def send_with_headers(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = message.setdefault("headers", [])
                headers.append((b"x-content-type-options", b"nosniff"))
                headers.append((b"referrer-policy", b"no-referrer"))
                if path == CSP_PREFIX or path.startswith(CSP_PREFIX + "/"):
                    headers.append((b"content-security-policy", CSP.encode()))
            await send(message)

        if scope["method"] != "POST" or not path.startswith(LIMITED_PREFIX):
            await self.app(scope, receive, send_with_headers)
            return

        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.max_body:
            await self._reject(send_with_headers)
            return

        seen = 0
        exceeded = False

        async def counted_receive():
            nonlocal seen, exceeded
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_body:
                    exceeded = True
                    raise TooLarge
            return message

        async def send_limited(message):
            # FastAPI turns any exception raised while it reads the body into its own 400, so
            # the flag, not the exception, decides the answer for a body with no declared length.
            if exceeded:
                if message["type"] == "http.response.start":
                    await self._reject(send_with_headers)
                return
            await send_with_headers(message)

        try:
            await self.app(scope, counted_receive, send_limited)
        except TooLarge:
            if not started:
                await self._reject(send_with_headers)

    async def _reject(self, send):
        body = json.dumps({"detail": f"the request body is over {self.max_body} bytes"}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
