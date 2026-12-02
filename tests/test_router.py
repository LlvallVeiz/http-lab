import unittest

from http_lab.parser import parse_request_bytes
from http_lab.response import json_response
from http_lab.router import Router


def make_request(method: str, target: str):
    return parse_request_bytes(f"{method} {target} HTTP/1.1\r\n\r\n".encode())


class TestRouter(unittest.TestCase):
    def setUp(self):
        self.router = Router()

        @self.router.get("/")
        def index(req):
            return json_response({"page": "index"})

        @self.router.get("/users/{id}")
        def user(req):
            return json_response({"id": req.params["id"]})

        @self.router.route("/api/echo", methods=("POST",))
        def echo(req):
            return json_response({"echo": req.text})

        @self.router.get("/files/{path:path}")
        def files(req):
            return json_response({"path": req.params["path"]})

    def test_root_route(self):
        resp = self.router.dispatch(make_request("GET", "/"))
        self.assertEqual(resp.status, 200)

    def test_path_param_extraction(self):
        req = make_request("GET", "/users/42")
        resp = self.router.dispatch(req)
        self.assertEqual(resp.status, 200)
        self.assertEqual(req.params, {"id": "42"})

    def test_path_param_percent_decoded(self):
        req = make_request("GET", "/users/john%20doe")
        self.router.dispatch(req)
        self.assertEqual(req.params["id"], "john doe")

    def test_wildcard_path_param(self):
        req = make_request("GET", "/files/a/b/c.txt")
        resp = self.router.dispatch(req)
        self.assertEqual(resp.status, 200)
        self.assertEqual(req.params["path"], "a/b/c.txt")

    def test_404_for_unknown_path(self):
        resp = self.router.dispatch(make_request("GET", "/nope"))
        self.assertEqual(resp.status, 404)

    def test_405_with_allow_header(self):
        resp = self.router.dispatch(make_request("GET", "/api/echo"))
        self.assertEqual(resp.status, 405)
        self.assertEqual(resp.headers.get("Allow"), "POST")

    def test_405_when_posting_to_get_only_route(self):
        resp = self.router.dispatch(make_request("POST", "/users/7"))
        self.assertEqual(resp.status, 405)
        self.assertIn("GET", resp.headers.get("Allow", ""))

    def test_head_falls_back_to_get(self):
        resp = self.router.dispatch(make_request("HEAD", "/"))
        self.assertEqual(resp.status, 200)

    def test_segment_count_must_match(self):
        resp = self.router.dispatch(make_request("GET", "/users"))
        self.assertEqual(resp.status, 404)
        resp = self.router.dispatch(make_request("GET", "/users/1/extra"))
        self.assertEqual(resp.status, 404)

    def test_invalid_patterns_rejected(self):
        with self.assertRaises(ValueError):
            self.router.add_route("no-leading-slash", lambda r: None)
        with self.assertRaises(ValueError):
            self.router.add_route("/x/{a:path}/tail", lambda r: None)
        with self.assertRaises(ValueError):
            self.router.add_route("/x/{a}/{a}", lambda r: None)


if __name__ == "__main__":
    unittest.main()
