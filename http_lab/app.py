"""Demo application used by ``python3 -m http_lab serve``."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .parser import Request
from .response import html_response, json_response
from .router import Router
from .static_files import serve_static

INDEX_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>http-lab</title></head>
<body>
<h1>http-lab</h1>
<p>An HTTP/1.1 server built from scratch on Python's standard library.</p>
<ul>
  <li><a href="/api/time">/api/time</a> — current UTC time as JSON</li>
  <li><a href="/api/users/42">/api/users/42</a> — path parameter demo</li>
  <li><a href="/static/hello.txt">/static/hello.txt</a> — static file demo</li>
  <li><code>POST /api/echo</code> — echoes the request body as JSON</li>
  <li><code>GET /redirect</code> — 302 redirect to /api/time</li>
</ul>
</body></html>
"""


def create_demo_router(static_dir: str | Path = "static") -> Router:
    router = Router()
    static_root = Path(static_dir)

    @router.get("/")
    def index(request: Request):
        return html_response(INDEX_HTML)

    @router.get("/api/time")
    def api_time(request: Request):
        now = datetime.now(timezone.utc)
        return json_response({"utc": now.isoformat(), "epoch": now.timestamp()})

    @router.route("/api/echo", methods=("POST",))
    def api_echo(request: Request):
        try:
            payload = request.json()
        except Exception:
            payload = request.text
        return json_response({"echo": payload,
                              "content_type": request.header("content-type"),
                              "query": request.query})

    @router.get("/api/users/{id}")
    def api_user(request: Request):
        return json_response({"id": request.params["id"],
                              "name": f"user-{request.params['id']}"})

    @router.get("/redirect")
    def redirect(request: Request):
        resp = json_response({"redirect": "/api/time"}, status=302)
        resp.set_header("Location", "/api/time")
        return resp

    @router.get("/static/{path:path}")
    def static(request: Request):
        return serve_static(static_root, request.params["path"])

    return router
