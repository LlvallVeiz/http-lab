import tempfile
import unittest
from pathlib import Path

from http_lab.static_files import guess_mime, resolve_within, serve_static


class TestStaticFiles(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "public"
        self.root.mkdir()
        (self.root / "hello.txt").write_text("hello static", encoding="utf-8")
        (self.root / "style.css").write_text("body{}", encoding="utf-8")
        (self.root / "index.html").write_text("<h1>idx</h1>", encoding="utf-8")
        sub = self.root / "sub"
        sub.mkdir()
        (sub / "data.json").write_text('{"k": 1}', encoding="utf-8")
        # A secret OUTSIDE the static root that traversal must never reach.
        (Path(self._tmp.name) / "secret.txt").write_text("TOP SECRET",
                                                         encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_serves_file_with_mime(self):
        resp = serve_static(self.root, "hello.txt")
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.body, b"hello static")
        self.assertIn("text/plain", resp.content_type)

    def test_serves_subdirectory_file(self):
        resp = serve_static(self.root, "sub/data.json")
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.content_type, "application/json")

    def test_directory_serves_index(self):
        resp = serve_static(self.root, "")
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.body, b"<h1>idx</h1>")

    def test_missing_file_404(self):
        self.assertEqual(serve_static(self.root, "nope.txt").status, 404)

    def test_dotdot_traversal_rejected(self):
        resp = serve_static(self.root, "../secret.txt")
        self.assertEqual(resp.status, 403)
        self.assertNotIn(b"TOP SECRET", resp.body)

    def test_encoded_traversal_rejected(self):
        for evil in ("%2e%2e/secret.txt", "..%2fsecret.txt",
                     "sub/../../secret.txt", "/../secret.txt"):
            resp = serve_static(self.root, evil)
            self.assertEqual(resp.status, 403, evil)
            self.assertNotIn(b"TOP SECRET", resp.body)

    def test_resolve_within_blocks_escape(self):
        self.assertIsNone(resolve_within(self.root, "../secret.txt"))
        inside = resolve_within(self.root, "hello.txt")
        self.assertIsNotNone(inside)
        self.assertTrue(str(inside).startswith(str(self.root.resolve())))

    def test_mime_mapping(self):
        self.assertIn("text/css", guess_mime(Path("x.css")))
        self.assertEqual(guess_mime(Path("x.png")), "image/png")
        self.assertEqual(guess_mime(Path("x.unknownext")),
                         "application/octet-stream")


if __name__ == "__main__":
    unittest.main()
