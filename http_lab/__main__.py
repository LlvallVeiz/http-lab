"""CLI entry point: ``python3 -m http_lab serve|get|post``."""
from __future__ import annotations

import argparse
import json
import sys

from .app import create_demo_router
from .client import ClientError, get, post
from .server import HttpServer


def _parse_headers(items: list[str]) -> dict[str, str]:
    headers = {}
    for item in items or []:
        name, sep, value = item.partition(":")
        if not sep:
            raise SystemExit(f"invalid --header {item!r}, expected 'Name: value'")
        headers[name.strip()] = value.strip()
    return headers


def _print_response(resp) -> None:
    print(f"{resp.version} {resp.status} {resp.reason}")
    for key, value in resp.headers.items():
        print(f"{key}: {value}")
    print()
    print(resp.text)


def cmd_serve(args) -> int:
    router = create_demo_router(args.static_dir)
    server = HttpServer(router, host=args.host, port=args.port,
                        log_requests=True)
    print(f"http-lab serving on http://{args.host}:{server.port} "
          f"(static dir: {args.static_dir}) — Ctrl-C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down")
    finally:
        server.server_close()
    return 0


def cmd_get(args) -> int:
    try:
        resp = get(args.url, headers=_parse_headers(args.header),
                   follow_redirects=not args.no_redirect)
    except ClientError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    _print_response(resp)
    return 0 if resp.ok else 2


def cmd_post(args) -> int:
    headers = _parse_headers(args.header)
    try:
        if args.json is not None:
            resp = post(args.url, json_data=json.loads(args.json),
                        headers=headers)
        else:
            resp = post(args.url, body=args.data or "", headers=headers)
    except ClientError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    _print_response(resp)
    return 0 if resp.ok else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="http_lab",
        description="HTTP/1.1 server + client toolkit (Python stdlib only)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="run the demo HTTP server")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--static-dir", default="static")
    p_serve.set_defaults(func=cmd_serve)

    p_get = sub.add_parser("get", help="GET a URL")
    p_get.add_argument("url")
    p_get.add_argument("--header", action="append", default=[],
                       help="'Name: value' (repeatable)")
    p_get.add_argument("--no-redirect", action="store_true")
    p_get.set_defaults(func=cmd_get)

    p_post = sub.add_parser("post", help="POST to a URL")
    p_post.add_argument("url")
    p_post.add_argument("--data", default=None, help="raw request body")
    p_post.add_argument("--json", default=None,
                        help="JSON body, e.g. '{\"a\": 1}'")
    p_post.add_argument("--header", action="append", default=[],
                        help="'Name: value' (repeatable)")
    p_post.set_defaults(func=cmd_post)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
