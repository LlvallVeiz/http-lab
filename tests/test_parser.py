import io
import unittest

from http_lab.parser import (
    ParseError, UnsupportedTransferEncoding, parse_request_bytes,
    parse_target, read_request,
)


class TestParseRequestBytes(unittest.TestCase):
    def test_simple_get(self):
        req = parse_request_bytes(
            b"GET /index.html HTTP/1.1\r\nHost: example.test\r\n\r\n")
        self.assertEqual(req.method, "GET")
        self.assertEqual(req.path, "/index.html")
        self.assertEqual(req.version, "HTTP/1.1")
        self.assertEqual(req.header("host"), "example.test")
        self.assertEqual(req.body, b"")
        self.assertTrue(req.keep_alive)

    def test_headers_case_insensitive_and_combined(self):
        req = parse_request_bytes(
            b"GET / HTTP/1.1\r\nX-Test: one\r\nx-test: two\r\n"
            b"Content-Type: text/plain\r\n\r\n")
        self.assertEqual(req.header("X-TEST"), "one, two")
        self.assertEqual(req.header("content-type"), "text/plain")

    def test_query_string_parsing(self):
        req = parse_request_bytes(
            b"GET /search?q=hello+world&page=2&tag=a&tag=b&empty= HTTP/1.1\r\n\r\n")
        self.assertEqual(req.path, "/search")
        self.assertEqual(req.query_param("q"), "hello world")
        self.assertEqual(req.query_param("page"), "2")
        self.assertEqual(req.query["tag"], ["a", "b"])
        self.assertEqual(req.query_param("empty"), "")
        self.assertIsNone(req.query_param("missing"))

    def test_percent_decoding(self):
        path, qs, query = parse_target("/users/john%20doe/files/a%2Fb?x=%41")
        self.assertEqual(path, "/users/john doe/files/a/b")
        self.assertEqual(query["x"], ["A"])

    def test_post_body_content_length(self):
        body = b'{"name": "rivaldy"}'
        raw = (b"POST /api/echo HTTP/1.1\r\nContent-Type: application/json\r\n"
               b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
        req = parse_request_bytes(raw)
        self.assertEqual(req.method, "POST")
        self.assertEqual(req.body, body)
        self.assertEqual(req.json(), {"name": "rivaldy"})

    def test_body_shorter_than_content_length_rejected(self):
        with self.assertRaises(ParseError):
            parse_request_bytes(
                b"POST / HTTP/1.1\r\nContent-Length: 10\r\n\r\nshort")

    def test_malformed_request_line_rejected(self):
        with self.assertRaises(ParseError):
            parse_request_bytes(b"GET /only-two\r\n\r\n")

    def test_malformed_header_rejected(self):
        with self.assertRaises(ParseError):
            parse_request_bytes(b"GET / HTTP/1.1\r\nNoColonHere\r\n\r\n")

    def test_chunked_request_rejected_as_unsupported(self):
        with self.assertRaises(UnsupportedTransferEncoding):
            parse_request_bytes(
                b"POST / HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n")

    def test_keep_alive_rules(self):
        http10 = parse_request_bytes(b"GET / HTTP/1.0\r\n\r\n")
        self.assertFalse(http10.keep_alive)
        http10_ka = parse_request_bytes(
            b"GET / HTTP/1.0\r\nConnection: keep-alive\r\n\r\n")
        self.assertTrue(http10_ka.keep_alive)
        http11_close = parse_request_bytes(
            b"GET / HTTP/1.1\r\nConnection: close\r\n\r\n")
        self.assertFalse(http11_close.keep_alive)


class TestReadRequest(unittest.TestCase):
    def test_read_two_requests_from_one_stream(self):
        stream = io.BytesIO(
            b"GET /one HTTP/1.1\r\nHost: x\r\n\r\n"
            b"POST /two HTTP/1.1\r\nContent-Length: 3\r\n\r\nabc")
        first = read_request(stream)
        second = read_request(stream)
        self.assertEqual(first.path, "/one")
        self.assertEqual(second.path, "/two")
        self.assertEqual(second.body, b"abc")
        self.assertIsNone(read_request(stream))  # clean EOF

    def test_empty_stream_returns_none(self):
        self.assertIsNone(read_request(io.BytesIO(b"")))


if __name__ == "__main__":
    unittest.main()
