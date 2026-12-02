"""Small HTTP/1.1 client: GET/POST, response parsing, redirects.

Response bodies are framed three ways, all handled here:
Content-Length, ``Transfer-Encoding: chunked``, and read-until-EOF
(for ``Connection: close`` responses without a length).
"""
from __future__ import annotations

import json as _json
import socket
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

REDIRECT_STATUSES = {301, 302, 303, 307, 308}


class ClientError(Exception):
    pass


class TooManyRedirects(ClientError):
    pass


@dataclass
class ClientResponse:
    status: int
    reason: str
    version: str
    headers: dict[str, str]  # lower-cased keys
    body: bytes
    url: str = ""
    history: list[int] = field(default_factory=list)  # redirect statuses seen

    def header(self, name: str, default=None):
        return self.headers.get(name.lower(), default)

    @property
    def text(self) -> str:
        charset = "utf-8"
        ctype = self.header("content-type") or ""
        if "charset=" in ctype:
            charset = ctype.split("charset=", 1)[1].split(";")[0].strip()
        return self.body.decode(charset, errors="replace")

    def json(self):
        return _json.loads(self.text)

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


def _read_status_and_headers(rfile) -> tuple[str, int, str, dict[str, str]]:
    line = rfile.readline(8193)
    if not line:
        raise ClientError("server closed the connection without responding")
    text = line.decode("iso-8859-1").strip()
    parts = text.split(None, 2)
    if len(parts) < 2 or not parts[0].startswith("HTTP/"):
        raise ClientError(f"malformed status line: {text!r}")
    version, status = parts[0], int(parts[1])
    reason = parts[2] if len(parts) > 2 else ""
    headers: dict[str, str] = {}
    while True:
        hline = rfile.readline(65537)
        if not hline or hline in (b"\r\n", b"\n"):
            break
        name, sep, value = hline.decode("iso-8859-1").rstrip("\r\n").partition(":")
        if not sep:
            raise ClientError(f"malformed response header: {hline!r}")
        key = name.strip().lower()
        val = value.strip()
        headers[key] = f"{headers[key]}, {val}" if key in headers else val
    return version, status, reason, headers


def _read_chunked(rfile) -> bytes:
    chunks: list[bytes] = []
    while True:
        size_line = rfile.readline(8193)
        if not size_line:
            raise ClientError("connection closed inside chunked body")
        size_token = size_line.decode("iso-8859-1").strip().split(";")[0]
        try:
            size = int(size_token, 16)
        except ValueError:
            raise ClientError(f"invalid chunk size: {size_line!r}") from None
        if size == 0:
            # Consume trailers up to the blank line.
            while True:
                trailer = rfile.readline(8193)
                if not trailer or trailer in (b"\r\n", b"\n"):
                    break
            break
        chunk = rfile.read(size)
        if len(chunk) < size:
            raise ClientError("connection closed inside chunk data")
        chunks.append(chunk)
        crlf = rfile.read(2)
        if crlf != b"\r\n":
            raise ClientError("chunk not terminated by CRLF")
    return b"".join(chunks)


def _read_body(rfile, status: int, headers: dict[str, str]) -> bytes:
    if status in (204, 304) or 100 <= status < 200:
        return b""
    te = (headers.get("transfer-encoding") or "").lower()
    if "chunked" in te:
        return _read_chunked(rfile)
    length_raw = headers.get("content-length")
    if length_raw is not None:
        length = int(length_raw)
        body = rfile.read(length)
        if len(body) < length:
            raise ClientError("connection closed inside response body")
        return body
    # No framing header: body runs until the server closes.
    return rfile.read()


def parse_response_bytes(data: bytes) -> ClientResponse:
    """Parse a complete response from bytes (used by tests/tools)."""
    import io
    rfile = io.BytesIO(data)
    version, status, reason, headers = _read_status_and_headers(rfile)
    body = _read_body(rfile, status, headers)
    return ClientResponse(status=status, reason=reason, version=version,
                          headers=headers, body=body)


def _single_request(method: str, url: str, headers: dict[str, str],
                    body: bytes, timeout: float) -> ClientResponse:
    parts = urlsplit(url)
    if parts.scheme not in ("http", ""):
        raise ClientError(f"only http:// URLs are supported, got {parts.scheme!r}")
    host = parts.hostname or "127.0.0.1"
    port = parts.port or 80
    target = parts.path or "/"
    if parts.query:
        target += "?" + parts.query

    req_headers = {"Host": parts.netloc or host,
                   "User-Agent": "http-lab/1.0",
                   "Connection": "close",
                   "Accept": "*/*"}
    for key, value in headers.items():
        req_headers[key] = value
    if body:
        req_headers["Content-Length"] = str(len(body))
        req_headers.setdefault("Content-Type", "application/octet-stream")
    lines = [f"{method} {target} HTTP/1.1"]
    lines += [f"{k}: {v}" for k, v in req_headers.items()]
    payload = ("\r\n".join(lines) + "\r\n\r\n").encode("iso-8859-1") + body

    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(payload)
        rfile = sock.makefile("rb")
        try:
            version, status, reason, resp_headers = _read_status_and_headers(rfile)
            # Skip informational 1xx responses (e.g. 100 Continue).
            while 100 <= status < 200 and status != 101:
                version, status, reason, resp_headers = _read_status_and_headers(rfile)
            resp_body = b"" if method == "HEAD" else _read_body(rfile, status, resp_headers)
        finally:
            rfile.close()
    return ClientResponse(status=status, reason=reason, version=version,
                          headers=resp_headers, body=resp_body, url=url)


def request(method: str, url: str, headers: dict | None = None,
            body: bytes | str | None = None, timeout: float = 10.0,
            follow_redirects: bool = True, max_redirects: int = 5) -> ClientResponse:
    """Perform an HTTP request, following redirects when asked.

    303 always becomes GET; 301/302 turn POST into GET (historical
    browser behaviour); 307/308 preserve method and body.
    """
    method = method.upper()
    if body is None:
        body_bytes = b""
    elif isinstance(body, str):
        body_bytes = body.encode("utf-8")
    else:
        body_bytes = body
    headers = dict(headers or {})
    history: list[int] = []
    current_url, current_method, current_body = url, method, body_bytes
    for _ in range(max_redirects + 1):
        resp = _single_request(current_method, current_url, headers,
                               current_body, timeout)
        resp.history = list(history)
        location = resp.header("location")
        if not (follow_redirects and resp.status in REDIRECT_STATUSES and location):
            return resp
        history.append(resp.status)
        if len(history) > max_redirects:
            raise TooManyRedirects(f"exceeded {max_redirects} redirects")
        current_url = urljoin(current_url, location)
        if resp.status == 303 or (resp.status in (301, 302) and current_method == "POST"):
            current_method, current_body = "GET", b""
            headers.pop("Content-Type", None)
            headers.pop("content-type", None)
    raise TooManyRedirects(f"exceeded {max_redirects} redirects")


def get(url: str, **kwargs) -> ClientResponse:
    return request("GET", url, **kwargs)


def post(url: str, body: bytes | str | None = None,
         json_data=None, **kwargs) -> ClientResponse:
    headers = dict(kwargs.pop("headers", {}) or {})
    if json_data is not None:
        body = _json.dumps(json_data).encode("utf-8")
        headers.setdefault("Content-Type", "application/json")
    return request("POST", url, body=body, headers=headers, **kwargs)
