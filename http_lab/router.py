"""Path-pattern router with method matching.

Patterns are slash-separated segments. ``{name}`` captures one segment,
``{name:path}`` captures the remainder (including slashes) and must be
the final segment — handy for static-file mounts such as
``/static/{path:path}``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable
from urllib.parse import unquote

from .parser import Request
from .response import Response, error_response

Handler = Callable[[Request], Response]

_PARAM_RE = re.compile(r"^\{([A-Za-z_][A-Za-z0-9_]*)(?::(path))?\}$")


@dataclass
class Route:
    pattern: str
    methods: frozenset[str]
    handler: Handler
    regex: re.Pattern

    def match_path(self, path: str) -> dict[str, str] | None:
        m = self.regex.match(path)
        if not m:
            return None
        return {k: unquote(v) for k, v in m.groupdict().items()}


def _compile(pattern: str) -> re.Pattern:
    if not pattern.startswith("/"):
        raise ValueError(f"route pattern must start with '/': {pattern!r}")
    segments = [s for s in pattern.split("/") if s != ""]
    parts: list[str] = []
    seen: set[str] = set()
    for i, seg in enumerate(segments):
        m = _PARAM_RE.match(seg)
        if m:
            name, kind = m.group(1), m.group(2)
            if name in seen:
                raise ValueError(f"duplicate path parameter {name!r} in {pattern!r}")
            seen.add(name)
            if kind == "path":
                if i != len(segments) - 1:
                    raise ValueError("{name:path} must be the last segment")
                parts.append(f"(?P<{name}>.*)")
            else:
                parts.append(f"(?P<{name}>[^/]+)")
        elif "{" in seg or "}" in seg:
            raise ValueError(f"malformed path parameter segment: {seg!r}")
        else:
            parts.append(re.escape(seg))
    if not parts:
        return re.compile(r"^/$")
    return re.compile("^/" + "/".join(parts) + "$")


class Router:
    def __init__(self):
        self.routes: list[Route] = []

    def add_route(self, pattern: str, handler: Handler,
                  methods: tuple[str, ...] = ("GET",)) -> Route:
        route = Route(pattern=pattern,
                      methods=frozenset(m.upper() for m in methods),
                      handler=handler, regex=_compile(pattern))
        self.routes.append(route)
        return route

    def route(self, pattern: str, methods: tuple[str, ...] = ("GET",)):
        """Decorator form of :meth:`add_route`."""
        def decorator(fn: Handler) -> Handler:
            self.add_route(pattern, fn, methods)
            return fn
        return decorator

    def get(self, pattern: str):
        return self.route(pattern, ("GET",))

    def post(self, pattern: str):
        return self.route(pattern, ("POST",))

    def dispatch(self, request: Request) -> Response:
        """Route a request: handler result, 405, or 404.

        A path that matches a pattern under other methods yields 405
        with an ``Allow`` header listing the valid methods (RFC 9110
        §15.5.6). HEAD falls back to the GET handler; the server
        strips the body for HEAD responses.
        """
        allowed: set[str] = set()
        for route in self.routes:
            params = route.match_path(request.path)
            if params is None:
                continue
            method = request.method
            if method in route.methods or (method == "HEAD" and "GET" in route.methods):
                request.params = params
                result = route.handler(request)
                if isinstance(result, Response):
                    return result
                if isinstance(result, (dict, list)):
                    from .response import json_response
                    return json_response(result)
                if isinstance(result, str):
                    from .response import text_response
                    return text_response(result)
                if isinstance(result, bytes):
                    return Response(body=result,
                                    content_type="application/octet-stream")
                raise TypeError(f"handler for {route.pattern} returned "
                                f"{type(result).__name__}, expected Response")
            allowed |= route.methods
        if allowed:
            resp = error_response(
                405, f"method {request.method} not allowed for {request.path}")
            resp.set_header("Allow", ", ".join(sorted(allowed)))
            return resp
        return error_response(404, f"no route for {request.path}")
