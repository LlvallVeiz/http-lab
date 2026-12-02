import json
import unittest

from http_lab.response import (
    Response, error_response, html_response, json_response, text_response,
)


def split_head_body(raw: bytes):
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("iso-8859-1").split("\r\n")
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip()
    return lines[0], headers, body


class TestResponseSerialization(unittest.TestCase):
    def test_status_line_and_content_length(self):
        raw = text_response("hello").to_bytes()
        status_line, headers, body = split_head_body(raw)
        self.assertEqual(status_line, "HTTP/1.1 200 OK")
        self.assertEqual(headers["content-length"], "5")
        self.assertEqual(body, b"hello")

    def test_json_response(self):
        resp = json_response({"a": 1}, status=201)
        status_line, headers, body = split_head_body(resp.to_bytes())
        self.assertEqual(status_line, "HTTP/1.1 201 Created")
        self.assertIn("application/json", headers["content-type"])
        self.assertEqual(json.loads(body), {"a": 1})
        self.assertEqual(int(headers["content-length"]), len(body))

    def test_keep_alive_and_close_headers(self):
        _, headers, _ = split_head_body(text_response("x").to_bytes(keep_alive=True))
        self.assertEqual(headers["connection"], "keep-alive")
        _, headers, _ = split_head_body(text_response("x").to_bytes(keep_alive=False))
        self.assertEqual(headers["connection"], "close")

    def test_caller_framing_headers_cannot_override(self):
        resp = Response(body=b"abc", headers={"Content-Length": "999"})
        _, headers, body = split_head_body(resp.to_bytes())
        self.assertEqual(headers["content-length"], "3")
        self.assertEqual(body, b"abc")

    def test_204_has_no_body(self):
        raw = Response(status=204, body=b"ignored").to_bytes()
        _, headers, body = split_head_body(raw)
        self.assertEqual(body, b"")
        self.assertNotIn("content-length", headers)

    def test_html_response_content_type(self):
        _, headers, _ = split_head_body(html_response("<p>hi</p>").to_bytes())
        self.assertIn("text/html", headers["content-type"])

    def test_error_response_shape(self):
        resp = error_response(404, "gone")
        self.assertEqual(resp.status, 404)
        payload = json.loads(resp.body)
        self.assertEqual(payload["status"], 404)
        self.assertEqual(payload["message"], "gone")

    def test_unicode_body_length_is_bytes(self):
        text = "halo 🌍"
        _, headers, body = split_head_body(text_response(text).to_bytes())
        self.assertEqual(int(headers["content-length"]), len(text.encode("utf-8")))
        self.assertEqual(body.decode("utf-8"), text)


if __name__ == "__main__":
    unittest.main()
