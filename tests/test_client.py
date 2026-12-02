import unittest

from http_lab.client import ClientError, parse_response_bytes


class TestParseResponseBytes(unittest.TestCase):
    def test_content_length_body(self):
        resp = parse_response_bytes(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n"
            b"Content-Length: 5\r\n\r\nhello")
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.reason, "OK")
        self.assertEqual(resp.text, "hello")
        self.assertTrue(resp.ok)

    def test_chunked_body(self):
        resp = parse_response_bytes(
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
            b"5\r\nhello\r\n6\r\n world\r\n0\r\n\r\n")
        self.assertEqual(resp.text, "hello world")

    def test_chunked_with_trailers(self):
        resp = parse_response_bytes(
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
            b"3\r\nabc\r\n0\r\nX-Trailer: 1\r\n\r\n")
        self.assertEqual(resp.text, "abc")

    def test_close_delimited_body(self):
        resp = parse_response_bytes(
            b"HTTP/1.0 404 Not Found\r\n\r\nmissing")
        self.assertEqual(resp.status, 404)
        self.assertEqual(resp.text, "missing")
        self.assertFalse(resp.ok)

    def test_json_body(self):
        resp = parse_response_bytes(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
            b"Content-Length: 7\r\n\r\n{\"a\":1}")
        self.assertEqual(resp.json(), {"a": 1})

    def test_malformed_status_line(self):
        with self.assertRaises(ClientError):
            parse_response_bytes(b"NOT HTTP\r\n\r\n")


if __name__ == "__main__":
    unittest.main()
