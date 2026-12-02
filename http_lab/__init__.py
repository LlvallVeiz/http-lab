"""http-lab: an HTTP/1.1 server + client toolkit (stdlib only)."""
from .app import create_demo_router
from .client import ClientError, ClientResponse, TooManyRedirects, get, post, request
from .parser import ParseError, Request, parse_request_bytes
from .response import Response, html_response, json_response, text_response
from .router import Router
from .server import HttpServer
from .static_files import serve_static

__version__ = "1.0.0"

__all__ = [
    "ClientError", "ClientResponse", "HttpServer", "ParseError", "Request",
    "Response", "Router", "TooManyRedirects", "create_demo_router", "get",
    "html_response", "json_response", "parse_request_bytes", "post",
    "request", "serve_static", "text_response", "__version__",
]
