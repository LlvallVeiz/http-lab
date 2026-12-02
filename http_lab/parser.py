"""HTTP/1.1 request parsing.

Implements the subset of RFC 9112 needed for a working server:

    request-line  = method SP request-target SP HTTP-version CRLF
    header-field  = field-name ":" OWS field-value OWS
    body          = exactly Content-Length octets (when present)

Framing is Content-Length based only. ``Transfer-Encoding: chunked``
request bodies are rejected with :class:`UnsupportedTransferEncoding`
so the server can answer 501 instead of mis-framing the connection.
"""
from __future__ import annotations

import json as _json
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, unquote, urlsplit

MAX_REQUEST_LINE = 8192
MAX_HEADER_BYTES = 65536
MAX_HEADERS = 200


class ParseError(ValueError):
    """Raised when a request cannot be parsed (server answers 400)."""


class UnsupportedTransferEncoding(ParseError):
    """Raised for chunked request bodies (server answers 501)."""


@dataclass
class Request:
    method: str
    raw_target: str
    path: str  # percent-decoded path, without the query string
    query_string: str
    query: dict[str, list[str]]
    version: str  # e.g. "HTTP/1.1"
    headers: dict[str, str]  # keys are lower-cased
    body: bytes = b""
    params: dict[str, str] = field(default_factory=dict)  # filled by Router

    def header(self, name: str, default: str | None = None) -> str | None:
        return self.headers.get(name.lower(), default)

    def query_param(self, name: str, default: str | None = None) -> str | None:
        values = self.query.get(name)
        return values[0] if values else default

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self):
        """Parse the body as JSON. Raises ValueError on invalid JSON."""
        return _json.loads(self.body.decode("utf-8"))

    @property
    def keep_alive(self) -> bool:
        """RFC 9112 §9.3: HTTP/1.1 defaults to persistent connections,
        HTTP/1.0 defaults to close; ``Connection`` overrides both."""
        conn = (self.header("connection") or "").lower()
        tokens = {t.strip() for t in conn.split(",") if t.strip()}
        if "close" in tokens:
            return False
        if "keep-alive" in tokens:
            return True
        return self.version.upper() == "HTTP/1.1"


def parse_target(raw_target: str) -> tuple[str, str, dict[str, list[str]]]:
    """Split a request-target into decoded path, query string, query dict."""
    parts = urlsplit(raw_target)
    path = unquote(parts.path or "/")
    if not path.startswith("/"):
        path = "/" + path
    query: dict[str, list[str]] = {}
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        query.setdefault(key, []).append(value)
    return path, parts.query, query


def parse_request_line(line: str) -> tuple[str, str, str]:
    parts = line.strip().split()
    if len(parts) != 3:
        raise ParseError(f"malformed request line: {line!r}")
    method, target, version = parts
    if not version.upper().startswith("HTTP/"):
        raise ParseError(f"unsupported HTTP version token: {version!r}")
    if not method.isalpha() or method.upper() != method:
        # Methods are case-sensitive tokens; normalise by upper-casing.
        method = method.upper()
    return method, target, version.upper()


def _parse_header_lines(lines: list[str]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for raw in lines:
        if not raw.strip():
            continue
        if raw[0] in " \t":
            raise ParseError("obsolete folded header lines are not supported")
        name, sep, value = raw.partition(":")
        if not sep or not name.strip():
            raise ParseError(f"malformed header line: {raw!r}")
        key = name.strip().lower()
        val = value.strip()
        # Repeated fields are combined with ", " per RFC 9110 §5.2.
        headers[key] = f"{headers[key]}, {val}" if key in headers else val
    return headers


def build_request(method: str, target: str, version: str,
                  headers: dict[str, str], body: bytes) -> Request:
    path, query_string, query = parse_target(target)
    return Request(method=method, raw_target=target, path=path,
                   query_string=query_string, query=query, version=version,
                   headers=headers, body=body)


def parse_request_bytes(data: bytes) -> Request:
    """Parse one complete request from raw bytes (used by tests/tools)."""
    head, sep, rest = data.partition(b"\r\n\r\n")
    if not sep:
        head, sep, rest = data.partition(b"\n\n")
        if not sep:
            raise ParseError("request head is not terminated by a blank line")
    lines = head.decode("iso-8859-1").splitlines()
    if not lines:
        raise ParseError("empty request")
    method, target, version = parse_request_line(lines[0])
    headers = _parse_header_lines(lines[1:])
    body = _extract_body(headers, rest)
    return build_request(method, target, version, headers, body)


def _extract_body(headers: dict[str, str], available: bytes) -> bytes:
    te = (headers.get("transfer-encoding") or "").lower()
    if te and te != "identity":
        raise UnsupportedTransferEncoding(
            f"Transfer-Encoding {te!r} is not supported for requests")
    length_raw = headers.get("content-length")
    if length_raw is None:
        return b""
    try:
        length = int(length_raw)
    except ValueError:
        raise ParseError(f"invalid Content-Length: {length_raw!r}") from None
    if length < 0:
        raise ParseError("negative Content-Length")
    if len(available) < length:
        raise ParseError("body shorter than Content-Length")
    return available[:length]


def read_request(rfile) -> Request | None:
    """Read one request from a buffered binary stream (e.g. socket rfile).

    Returns None on a clean EOF before any data (peer closed an idle
    keep-alive connection). Raises ParseError on malformed input.
    """
    line = rfile.readline(MAX_REQUEST_LINE + 1)
    if not line:
        return None
    if len(line) > MAX_REQUEST_LINE:
        raise ParseError("request line too long")
    # Tolerate stray blank lines before the request line (RFC 9112 §4).
    while line in (b"\r\n", b"\n"):
        line = rfile.readline(MAX_REQUEST_LINE + 1)
        if not line:
            return None
    method, target, version = parse_request_line(
        line.decode("iso-8859-1").rstrip("\r\n"))

    header_lines: list[str] = []
    total = 0
    while True:
        hline = rfile.readline(MAX_HEADER_BYTES + 1)
        if not hline:
            raise ParseError("connection closed inside header block")
        total += len(hline)
        if total > MAX_HEADER_BYTES:
            raise ParseError("header block too large")
        if hline in (b"\r\n", b"\n"):
            break
        header_lines.append(hline.decode("iso-8859-1").rstrip("\r\n"))
        if len(header_lines) > MAX_HEADERS:
            raise ParseError("too many headers")
    headers = _parse_header_lines(header_lines)

    te = (headers.get("transfer-encoding") or "").lower()
    if te and te != "identity":
        raise UnsupportedTransferEncoding(
            f"Transfer-Encoding {te!r} is not supported for requests")

    body = b""
    length_raw = headers.get("content-length")
    if length_raw is not None:
        try:
            length = int(length_raw)
        except ValueError:
            raise ParseError(
                f"invalid Content-Length: {length_raw!r}") from None
        if length < 0:
            raise ParseError("negative Content-Length")
        if length:
            body = rfile.read(length)
            if len(body) < length:
                raise ParseError("connection closed inside request body")
    return build_request(method, target, version, headers, body)
