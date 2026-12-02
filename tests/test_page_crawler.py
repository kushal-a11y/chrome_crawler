import unittest

from page_crawler import crawl_url, parse_html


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
        result = parse_html("<body><p>Body text</p><style>hidden</style></body>", "https://example.com")
        self.assertEqual(result["text"], "Body text")
        with self.assertRaisesRegex(ValueError, "http:// or https://"):
            crawl_url("file:///etc/passwd")


if __name__ == "__main__":
    unittest.main()
