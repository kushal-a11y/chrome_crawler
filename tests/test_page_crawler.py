import json
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from page_crawler import create_handler, crawl_url, parse_html


class ParseHtmlTests(unittest.TestCase):
    def test_extracts_metadata_links_images_and_main_text(self):
        result = parse_html(
            """
            <html><head><title> Example  Page </title>
            <meta name="description" content="A description"></head>
            <body><nav>Navigation text</nav><main>
            <h1>Hello</h1><a href="/about"><span>About</span> us</a>
            <img src="/photo.png" alt="Photo">
            <script>not visible</script></main><article>More</article></body></html>
            """,
            "https://example.com/start",
        )

        self.assertEqual(result["title"], "Example Page")
        self.assertEqual(result["description"], "A description")
        self.assertEqual(result["links"], [{"text": "About us", "url": "https://example.com/about"}])
        self.assertEqual(result["images"], [{"src": "https://example.com/photo.png", "alt": "Photo"}])
        self.assertEqual(result["text"], "Hello About us")

    def test_falls_back_to_body_and_ignores_non_http_urls(self):
        result = parse_html(
            "<head><title>Page title</title></head><body><p>Body text</p><style>hidden</style></body>",
            "https://example.com",
        )
        self.assertEqual(result["text"], "Body text")
        with self.assertRaisesRegex(ValueError, "http:// or https://"):
            crawl_url("file:///etc/passwd")

    def test_fetches_and_extracts_a_url(self):
        page = b"<html><head><title>Fetched</title></head><body><p>URL content</p></body></html>"

        class PageHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)

            def log_message(self, _format, *_args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), PageHandler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = crawl_url(f"http://127.0.0.1:{server.server_port}/")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
        self.assertEqual(result["title"], "Fetched")
        self.assertEqual(result["text"], "URL content")


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        self.token = "test-token-that-is-long-enough"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(self.token))
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}/crawl"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def post(self, token, origin=None):
        page = {
            "url": "https://example.com/",
            "title": "Example",
            "description": "",
            "links": [],
            "images": [],
            "text": "Page text",
        }
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        if origin:
            headers["Origin"] = origin
        return urlopen(Request(self.endpoint, json.dumps(page).encode(), headers))

    def test_receives_data_with_token_and_extension_origin(self):
        origin = "chrome-extension://" + "a" * 32
        output = StringIO()
        with redirect_stdout(output):
            with self.post(self.token, origin) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers["Access-Control-Allow-Origin"], origin)
        self.assertIn('"title": "Example"', output.getvalue())

    def test_rejects_bad_token_and_non_extension_origin(self):
        with self.assertRaises(HTTPError) as bad_token:
            self.post("incorrect-token")
        self.assertEqual(bad_token.exception.code, 401)
        bad_token.exception.close()

        with self.assertRaises(HTTPError) as bad_origin:
            self.post(self.token, "https://example.com")
        self.assertEqual(bad_origin.exception.code, 403)
        bad_origin.exception.close()


if __name__ == "__main__":
    unittest.main()
