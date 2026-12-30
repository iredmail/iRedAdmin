import importlib.util
import os
import sys
import tempfile
import types
import unittest
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_NAME = "_static_middleware_test_web"
package = types.ModuleType(PACKAGE_NAME)
package.__path__ = [str(ROOT / "web")]
sys.modules[PACKAGE_NAME] = package
sys.modules[PACKAGE_NAME + ".utils"] = types.ModuleType(PACKAGE_NAME + ".utils")
sys.modules[PACKAGE_NAME + ".webapi"] = types.ModuleType(PACKAGE_NAME + ".webapi")
spec = importlib.util.spec_from_file_location(
    PACKAGE_NAME + ".httpserver", ROOT / "web/httpserver.py"
)
httpserver = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = httpserver
spec.loader.exec_module(httpserver)
StaticMiddleware = httpserver.StaticMiddleware

SOURCE_CONTENT = b"dummy application source"
STATIC_CONTENT = b"public static file"


class StaticMiddlewareTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        (self.root / "static").mkdir()
        (self.root / "app.py").write_bytes(SOURCE_CONTENT)
        (self.root / "static/file.txt").write_bytes(STATIC_CONTENT)

        old_cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old_cwd)

        self.fallback_paths = []

        def fallback(environ, start_response):
            self.fallback_paths.append(environ["PATH_INFO"])
            start_response("404 Not Found", [("Content-Type", "text/plain")])
            return [b"dynamic not found"]

        self.app = StaticMiddleware(fallback)

    @staticmethod
    def request(app, path):
        environ = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": path,
            "REMOTE_ADDR": "127.0.0.1",
            "REMOTE_PORT": "12345",
            "SERVER_NAME": "localhost",
            "SERVER_PORT": "80",
            "SERVER_PROTOCOL": "HTTP/1.1",
            "wsgi.url_scheme": "http",
            "wsgi.input": BytesIO(),
            "wsgi.errors": BytesIO(),
        }
        response = {}

        def start_response(status, headers, exc_info=None):
            response["status"] = status

        result = app(environ, start_response)
        try:
            body = b"".join(result)
        finally:
            if hasattr(result, "close"):
                result.close()

        return int(response["status"].split(" ", 1)[0]), body

    def test_delimiters_cannot_expose_working_directory(self):
        paths = (
            "/app.py?/../static/file.txt",
            "/app.py#/../static/file.txt",
            "/?/../static/",
            "/#/../static/",
        )
        for path in paths:
            with self.subTest(path=path):
                status, body = self.request(self.app, path)
                self.assertEqual(status, 404)
                self.assertEqual(body, b"dynamic not found")
                self.assertNotIn(SOURCE_CONTENT, body)
                self.assertNotIn(b"app.py", body)
                self.assertEqual(self.fallback_paths[-1], path)

    def test_normal_static_file_is_served(self):
        status, body = self.request(self.app, "/static/file.txt")

        self.assertEqual(status, 200)
        self.assertEqual(body, STATIC_CONTENT)
        self.assertEqual(self.fallback_paths, [])


if __name__ == "__main__":
    unittest.main()
