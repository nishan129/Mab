"""Response headers for SAT's JSON and metrics endpoints."""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def security_headers(production: bool, *, api_docs: bool = False) -> dict[str, str]:
    headers = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY"}
    if not api_docs:
        headers["Content-Security-Policy"] = (
            "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        )
    if production:
        headers["Strict-Transport-Security"] = "max-age=31536000"
    return headers


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, *, production: bool, docs_paths: tuple[str, ...] = ()):
        self.app = app
        self.production = production
        self.docs_paths = docs_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in security_headers(
                    self.production, api_docs=scope["path"] in self.docs_paths,
                ).items():
                    headers[name] = value
            await send(message)

        await self.app(scope, receive, send_with_security_headers)
