"""End-to-end tests: real server on port 0 + real client requests."""
import socket
import tempfile
import unittest
from pathlib import Path

from http_lab.app import create_demo_router
from http_lab.client import get, post, request
from http_lab.server import HttpServer


def read_one_response(rfile):
    """Read one Content-Length framed response from a raw socket stream."""
    status_line = rfile.readline().decode("iso-8859-1").strip()
    headers = {}
    while True:
        line = rfile.readline()
        if line in (b"\r\n", b"\n", b""):
            break
        name, _, value = line.decode("iso-8859-1").rstrip("\r\n").partition(":")
        headers[name.strip().lower()] = value.strip()
    length = int(headers.get("content-length", "0"))
    body = rfile.read(length) if length else b""
    return status_line, headers, body


class TestEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        static_dir = Path(cls._tmp.name)
        (static_dir / "hello.txt").write_text("static hello", encoding="utf-8")
        cls.server = HttpServer(create_demo_router(static_dir),
                                host="127.0.0.1", port=0)
        cls.server.serve_in_thread()
        cls.base = cls.server.base_url

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()
        cls._tmp.cleanup()

    def test_get_json_route(self):
        resp = get(f"{self.base}/api/time")
        self.assertEqual(resp.status, 200)
        payload = resp.json()
        self.assertIn("utc", payload)
        self.assertIn("epoch", payload)

    def test_get_index_html(self):
        resp = get(f"{self.base}/")
        self.assertEqual(resp.status, 200)
        self.assertIn("http-lab", resp.text)
        self.assertIn("text/html", resp.header("content-type"))

    def test_path_param_route(self):
        resp = get(f"{self.base}/api/users/42")
        self.assertEqual(resp.json()["id"], "42")

    def test_post_echo_json(self):
        resp = post(f"{self.base}/api/echo", json_data={"msg": "halo"})
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.json()["echo"], {"msg": "halo"})

    def test_post_echo_raw_text(self):
        resp = post(f"{self.base}/api/echo", body="plain text body")
        self.assertEqual(resp.json()["echo"], "plain text body")

    def test_static_file_over_http(self):
        resp = get(f"{self.base}/static/hello.txt")
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.text, "static hello")
        self.assertIn("text/plain", resp.header("content-type"))

    def test_static_traversal_blocked_over_http(self):
        # Client sends the raw path; server must refuse the escape.
        resp = get(f"{self.base}/static/../secret.txt")
        self.assertIn(resp.status, (403, 404))
        self.assertNotIn("static hello", resp.text)

    def test_404_and_405_over_http(self):
        self.assertEqual(get(f"{self.base}/missing").status, 404)
        resp = get(f"{self.base}/api/echo")  # POST-only route
        self.assertEqual(resp.status, 405)
        self.assertEqual(resp.header("allow"), "POST")

    def test_redirect_following(self):
        resp = get(f"{self.base}/redirect")
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.history, [302])
        self.assertIn("utc", resp.json())
        no_follow = get(f"{self.base}/redirect", follow_redirects=False)
        self.assertEqual(no_follow.status, 302)

    def test_query_string_round_trip(self):
        resp = post(f"{self.base}/api/echo?x=1&x=2", json_data={})
        self.assertEqual(resp.json()["query"], {"x": ["1", "2"]})

    def test_head_request_has_no_body(self):
        resp = request("HEAD", f"{self.base}/api/time")
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.body, b"")
        self.assertGreater(int(resp.header("content-length")), 0)

    def test_keep_alive_two_requests_one_connection(self):
        with socket.create_connection((self.server.host, self.server.port),
                                      timeout=5) as sock:
            rfile = sock.makefile("rb")
            sock.sendall(b"GET /api/time HTTP/1.1\r\nHost: x\r\n"
                         b"Connection: keep-alive\r\n\r\n")
            status1, headers1, body1 = read_one_response(rfile)
            self.assertIn("200", status1)
            self.assertEqual(headers1.get("connection"), "keep-alive")
            self.assertIn(b"utc", body1)

            # Second request on the SAME connection.
            sock.sendall(b"GET /api/users/7 HTTP/1.1\r\nHost: x\r\n"
                         b"Connection: close\r\n\r\n")
            status2, headers2, body2 = read_one_response(rfile)
            self.assertIn("200", status2)
            self.assertIn(b'"7"', body2)
            self.assertEqual(headers2.get("connection"), "close")

    def test_malformed_request_gets_400(self):
        with socket.create_connection((self.server.host, self.server.port),
                                      timeout=5) as sock:
            rfile = sock.makefile("rb")
            sock.sendall(b"GARBAGE\r\n\r\n")
            status, _, _ = read_one_response(rfile)
            self.assertIn("400", status)


if __name__ == "__main__":
    unittest.main()
