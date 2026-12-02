"""HTTP response construction and serialisation."""
from __future__ import annotations

import json as _json
from dataclasses import dataclass, field

STATUS_TEXT = {
    100: "Continue", 200: "OK", 201: "Created", 204: "No Content",
    301: "Moved Permanently", 302: "Found", 303: "See Other",
    304: "Not Modified", 307: "Temporary Redirect",
    308: "Permanent Redirect", 400: "Bad Request", 401: "Unauthorized",
    403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
    408: "Request Timeout", 411: "Length Required",
    413: "Content Too Large", 414: "URI Too Long",
    415: "Unsupported Media Type", 431: "Request Header Fields Too Large",
    500: "Internal Server Error", 501: "Not Implemented",
    503: "Service Unavailable",
}


@dataclass
class Response:
    status: int = 200
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    content_type: str | None = None

    def __post_init__(self):
        if isinstance(self.body, str):
            self.body = self.body.encode("utf-8")

    @property
    def reason(self) -> str:
        return STATUS_TEXT.get(self.status, "Unknown")

    def set_header(self, name: str, value: str) -> "Response":
        self.headers[name] = value
        return self

    def to_bytes(self, keep_alive: bool = True, version: str = "HTTP/1.1") -> bytes:
        """Serialise to wire bytes with correct Content-Length framing.

        Content-Length is always emitted (except for 204, where a body
        is forbidden) so the peer can find the message boundary on a
        persistent connection without waiting for EOF.
        """
        headers = dict(self.headers)
        # Normalise any caller-supplied framing headers: ours win.
        for key in list(headers):
            if key.lower() in ("content-length", "connection", "content-type"):
                del headers[key]
        if self.content_type:
            headers["Content-Type"] = self.content_type
        if self.status == 204:
            body = b""
        else:
            body = self.body
            headers["Content-Length"] = str(len(body))
        headers["Connection"] = "keep-alive" if keep_alive else "close"
        lines = [f"{version} {self.status} {self.reason}"]
        lines += [f"{k}: {v}" for k, v in headers.items()]
        head = "\r\n".join(lines) + "\r\n\r\n"
        return head.encode("iso-8859-1") + body


def json_response(data, status: int = 200, headers: dict | None = None) -> Response:
    body = _json.dumps(data, ensure_ascii=False).encode("utf-8")
    return Response(status=status, body=body, headers=headers or {},
                    content_type="application/json; charset=utf-8")


def text_response(text: str, status: int = 200, headers: dict | None = None) -> Response:
    return Response(status=status, body=text.encode("utf-8"),
                    headers=headers or {},
                    content_type="text/plain; charset=utf-8")


def html_response(html: str, status: int = 200, headers: dict | None = None) -> Response:
    return Response(status=status, body=html.encode("utf-8"),
                    headers=headers or {},
                    content_type="text/html; charset=utf-8")


def error_response(status: int, message: str | None = None) -> Response:
    return json_response(
        {"error": STATUS_TEXT.get(status, "Error"),
         "message": message or STATUS_TEXT.get(status, "Error"),
         "status": status}, status=status)
