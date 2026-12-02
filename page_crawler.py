#!/usr/bin/env python3
"""Crawl a URL or receive page data from the Page Crawler Chrome extension."""

from __future__ import annotations

import argparse
import hmac
import json
import re
import secrets
import sys
import threading
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

MAX_BYTES = 5 * 1024 * 1024
IGNORED_TAGS = {"script", "style", "noscript", "svg", "template"}
VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}


class PageParser(HTMLParser):
    def __init__(self, page_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.title_parts: list[str] = []
        self.description = ""
        self.body_parts: list[str] = []
        self.main_parts: list[str] = []
        self.images: list[dict[str, str]] = []
        self.links: list[dict[str, str]] = []
        self.anchors: list[dict[str, object]] = []
        self.title_depth = 0
        self.head_depth = 0
        self.body_depth = 0
        self.body_seen = False
        self.semantic_depth = 0
        self.semantic_selected = False
        self.ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.ignored_depth:
            if tag not in VOID_TAGS:
                self.ignored_depth += 1
            return
        if tag in IGNORED_TAGS:
            self.ignored_depth = 1
            return

        attributes = dict(attrs)
        if tag == "meta" and (attributes.get("name") or "").casefold() == "description":
            self.description = attributes.get("content") or ""
        elif tag == "title":
            self.title_depth += 1
        elif tag == "head":
            self.head_depth += 1
        elif tag == "body":
            self.body_seen = True
            self.body_depth += 1
        elif tag in {"main", "article"} and not self.semantic_selected:
            self.semantic_selected = True
            self.semantic_depth += 1
        elif tag in {"main", "article"} and self.semantic_depth:
            self.semantic_depth += 1

        if tag == "a" and "href" in attributes:
            self.anchors.append({"url": urljoin(self.page_url, attributes["href"] or ""), "parts": []})
        elif tag == "img":
            src = attributes.get("src") or ""
            self.images.append({
                "src": urljoin(self.page_url, src) if src else "",
                "alt": attributes.get("alt") or "",
            })

    def handle_endtag(self, tag: str) -> None:
        if self.ignored_depth:
            if tag in IGNORED_TAGS and self.ignored_depth == 1:
                self.ignored_depth = 0
            elif tag not in VOID_TAGS:
                self.ignored_depth = max(1, self.ignored_depth - 1)
            return

        if tag == "title" and self.title_depth:
            self.title_depth -= 1
        elif tag == "head" and self.head_depth:
            self.head_depth -= 1
        elif tag == "body" and self.body_depth:
            self.body_depth -= 1
        elif tag in {"main", "article"} and self.semantic_depth:
            self.semantic_depth -= 1
        elif tag == "a" and self.anchors:
            anchor = self.anchors.pop()
            parts = anchor["parts"]
            self.links.append({
                "text": " ".join(" ".join(parts).split()),
                "url": str(anchor["url"]),
            })

    def handle_data(self, data: str) -> None:
        if self.ignored_depth or not data.strip():
            return
        if self.title_depth:
            self.title_parts.append(data)
        in_body = self.body_depth > 0 or (not self.body_seen and self.head_depth == 0)
        if in_body:
            self.body_parts.append(data)
        if self.semantic_depth and in_body:
            self.main_parts.append(data)
        for anchor in self.anchors:
            parts = anchor["parts"]
            parts.append(data)


def parse_html(html: str, page_url: str) -> dict[str, object]:
    parser = PageParser(page_url)
    parser.feed(html)
    parser.close()
    text_parts = parser.main_parts or parser.body_parts
    return {
        "url": page_url,
        "title": " ".join(" ".join(parser.title_parts).split()),
        "description": parser.description.strip(),
        "links": parser.links,
        "images": parser.images,
        "text": " ".join(" ".join(text_parts).split()),
    }


def crawl_url(url: str) -> dict[str, object]:
    parsed_url = urlsplit(url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise ValueError("URL must start with http:// or https://")

    request = Request(url, headers={"User-Agent": "PageCrawler/1.0"})
    with urlopen(request, timeout=20) as response:
        content = response.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise ValueError(f"Page exceeds the {MAX_BYTES // (1024 * 1024)} MB size limit")
        charset = response.headers.get_content_charset() or "utf-8"
        try:
            html = content.decode(charset, errors="replace")
        except LookupError:
            html = content.decode("utf-8", errors="replace")
        return parse_html(html, response.geturl())


def valid_extension_origin(origin: str) -> bool:
    return re.fullmatch(r"chrome-extension://[a-p]{32}", origin) is not None


def create_handler(token: str) -> type[BaseHTTPRequestHandler]:
    class ReceiverHandler(BaseHTTPRequestHandler):
        def send_json(self, status: int, payload: dict[str, str], origin: str = "") -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            if valid_extension_origin(origin):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            origin = self.headers.get("Origin", "")
            if self.path != "/crawl" or not valid_extension_origin(origin):
                self.send_json(403, {"error": "Only the Page Crawler extension may connect"}, origin)
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Vary", "Origin")
            self.end_headers()

        def do_POST(self) -> None:
            origin = self.headers.get("Origin", "")
            if origin and not valid_extension_origin(origin):
                self.send_json(403, {"error": "Only the Page Crawler extension may connect"}, origin)
                return
            if self.path != "/crawl":
                self.send_json(404, {"error": "Not found"}, origin)
                return
            authorization = self.headers.get("Authorization", "")
            supplied_token = authorization.removeprefix("Bearer ")
            if not hmac.compare_digest(supplied_token, token):
                self.send_json(401, {"error": "Invalid CLI token"}, origin)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self.send_json(400, {"error": "Invalid Content-Length"}, origin)
                return
            if size < 1 or size > MAX_BYTES:
                self.send_json(413, {"error": "Request must be between 1 byte and 5 MB"}, origin)
                return
            try:
                payload = json.loads(self.rfile.read(size))
            except (json.JSONDecodeError, UnicodeDecodeError):
                self.send_json(400, {"error": "Request body must be valid JSON"}, origin)
                return
            if (
                not isinstance(payload, dict)
                or not isinstance(payload.get("url"), str)
                or not isinstance(payload.get("title"), str)
                or not isinstance(payload.get("description"), str)
                or not isinstance(payload.get("links"), list)
                or not isinstance(payload.get("images"), list)
                or not isinstance(payload.get("text"), str)
            ):
                self.send_json(400, {"error": "Page data is missing required fields"}, origin)
                return

            print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)
            self.send_json(200, {"status": "received"}, origin)

        def log_message(self, _format: str, *_args: object) -> None:
            return

    return ReceiverHandler


def run_listener(host: str, port: int, token: str | None) -> int:
    access_token = token or secrets.token_urlsafe(24)
    try:
        server = ThreadingHTTPServer((host, port), create_handler(access_token))
    except OSError as exc:
        print(f"Could not start listener on {host}:{port}: {exc}", file=sys.stderr)
        return 1

    print(f"Listening for Page Crawler data on {host}:{port}/crawl")
    print(f"CLI token (paste into the extension): {access_token}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Page Crawler listener.")
    finally:
        server.server_close()
    return 0


def run_crawl(url: str, output: Path | None) -> int:
    try:
        result = crawl_url(url)
        serialized = json.dumps(result, ensure_ascii=False, indent=2)
        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(serialized + "\n", encoding="utf-8")
            print(f"Saved crawl data to {output}")
        else:
            print(serialized)
    except (OSError, URLError, TimeoutError, ValueError) as exc:
        print(f"Crawl failed: {exc}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Crawl web pages or receive data from the Chrome extension.")
    commands = parser.add_subparsers(dest="command", required=True)

    crawl = commands.add_parser("crawl", help="Fetch and extract data from a URL")
    crawl.add_argument("url", help="Page URL (http:// or https://)")
    crawl.add_argument("-o", "--output", type=Path, help="Write JSON to this file instead of stdout")

    listen = commands.add_parser("listen", help="Receive the active browser page from the extension")
    listen.add_argument("--host", default="127.0.0.1", help="Listener address (default: 127.0.0.1)")
    listen.add_argument("--port", type=int, default=8765, help="Listener port (default: 8765)")
    listen.add_argument("--token", help="Use a fixed token instead of generating one")

    args = parser.parse_args()
    if args.command == "crawl":
        return run_crawl(args.url, args.output)
    if args.token is not None and len(args.token) < 16:
        parser.error("--token must be at least 16 characters")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    return run_listener(args.host, args.port, args.token)


if __name__ == "__main__":
    raise SystemExit(main())
