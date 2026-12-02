"""Static file serving with MIME mapping and traversal protection."""
from __future__ import annotations

import mimetypes
from pathlib import Path
from urllib.parse import unquote

from .response import Response, error_response

# Explicit map first (deterministic across platforms); mimetypes is the
# fallback for anything not listed here.
MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".svg": "image/svg+xml", ".webp": "image/webp",
    ".ico": "image/x-icon", ".pdf": "application/pdf",
    ".xml": "application/xml", ".csv": "text/csv; charset=utf-8",
    ".wasm": "application/wasm",
}


def guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in MIME_TYPES:
        return MIME_TYPES[ext]
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


def resolve_within(root: Path, rel_path: str) -> Path | None:
    """Resolve ``rel_path`` under ``root`` or return None on escape.

    The candidate is fully resolved (symlinks included) and must stay
    inside the resolved root, which defeats ``../`` segments, absolute
    paths, percent-encoded dots (already decoded by the caller), and
    symlink escapes alike.
    """
    root_resolved = root.resolve()
    # Reject NUL and backslash tricks outright.
    if "\x00" in rel_path:
        return None
    rel_path = rel_path.replace("\\", "/").lstrip("/")
    candidate = (root_resolved / rel_path).resolve()
    if candidate == root_resolved or root_resolved in candidate.parents:
        return candidate
    return None


def serve_static(root: str | Path, rel_path: str) -> Response:
    """Serve ``rel_path`` from ``root`` as a Response.

    403 on traversal attempts, 404 when the file does not exist,
    ``index.html`` for directory requests.
    """
    root_path = Path(root)
    decoded = unquote(rel_path)
    target = resolve_within(root_path, decoded)
    if target is None:
        return error_response(403, "path escapes the static root")
    if target.is_dir():
        index = target / "index.html"
        if index.is_file():
            target = index
        else:
            return error_response(404, "no index.html in directory")
    if not target.is_file():
        return error_response(404, f"static file not found: {decoded}")
    data = target.read_bytes()
    return Response(status=200, body=data, content_type=guess_mime(target),
                    headers={"Cache-Control": "public, max-age=60"})
