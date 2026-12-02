"""Threaded HTTP/1.1 server built on socketserver.

Each connection is handled by one thread that loops: read a request,
dispatch it through the router, write the response, and — when the
request asked for persistence (HTTP/1.1 default) — read the next
request on the same connection. Correct Content-Length framing on
every response is what makes that loop possible.
"""
from __future__ import annotations

import socketserver
import threading
import traceback

from .parser import ParseError, UnsupportedTransferEncoding, read_request
from .response import Response, error_response
from .router import Router

SERVER_HEADER = "http-lab/1.0"


class _Handler(socketserver.StreamRequestHandler):
    # StreamRequestHandler provides buffered rfile/wfile over the socket.
    timeout = 30  # seconds; idle keep-alive connections are dropped

    def handle(self):
        server: "HttpServer" = self.server  # type: ignore[assignment]
        while True:
            try:
                request = read_request(self.rfile)
            except UnsupportedTransferEncoding as exc:
                self._send(error_response(501, str(exc)), keep_alive=False)
                return
            except ParseError as exc:
                self._send(error_response(400, str(exc)), keep_alive=False)
                return
            except (ConnectionError, TimeoutError, OSError):
                return
            if request is None:
                return  # peer closed an idle connection

            # Answer "Expect: 100-continue" so clients send the body.
            if (request.header("expect") or "").lower() == "100-continue":
                # Body was already read by read_request; a late 100 is
                # harmless but pointless, so this branch only documents
                # that we deliberately do not require the dance.
                pass

            try:
                response = server.router.dispatch(request)
            except Exception:  # handler bug -> 500, keep serving others
                if server.debug:
                    traceback.print_exc()
                response = error_response(500, "internal server error")

            keep_alive = request.keep_alive
            self._send(response, keep_alive=keep_alive,
                       head_only=(request.method == "HEAD"),
                       version=request.version)
            if server.log_requests:
                print(f"{self.client_address[0]} {request.method} "
                      f"{request.raw_target} -> {response.status}")
            if not keep_alive:
                return

    def _send(self, response: Response, keep_alive: bool,
              head_only: bool = False, version: str = "HTTP/1.1"):
        response.set_header("Server", SERVER_HEADER)
        data = response.to_bytes(keep_alive=keep_alive, version=version)
        if head_only:
            # HEAD: same headers as GET (incl. Content-Length), no body.
            data = data.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
        try:
            self.wfile.write(data)
            self.wfile.flush()
        except (ConnectionError, OSError):
            pass


class HttpServer(socketserver.ThreadingTCPServer):
    """Thread-per-connection HTTP server.

    ``port=0`` asks the OS for a free ephemeral port (used by tests);
    read the bound port from :attr:`port` after construction.
    """

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, router: Router, host: str = "127.0.0.1",
                 port: int = 8000, log_requests: bool = False,
                 debug: bool = False):
        self.router = router
        self.log_requests = log_requests
        self.debug = debug
        self._thread: threading.Thread | None = None
        super().__init__((host, port), _Handler)

    @property
    def host(self) -> str:
        return self.server_address[0]

    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def serve_in_thread(self) -> threading.Thread:
        thread = threading.Thread(target=self.serve_forever,
                                  kwargs={"poll_interval": 0.05},
                                  daemon=True, name="http-lab-server")
        thread.start()
        self._thread = thread
        return thread

    def stop(self):
        self.shutdown()
        self.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def __enter__(self) -> "HttpServer":
        self.serve_in_thread()
        return self

    def __exit__(self, *exc):
        self.stop()
        return False
