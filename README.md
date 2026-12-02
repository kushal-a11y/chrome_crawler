# Page Crawler Description

A Python command-line crawler with a small Manifest V3 Chrome extension. The CLI
can fetch a URL itself, or receive data extracted from the active browser tab.
No third-party Python packages are required.

## Crawl a URL from the command line

```sh
python page_crawler.py crawl https://example.com
python page_crawler.py crawl https://example.com --output example.json
```

The JSON contains the page URL, title, meta description, links, images, and
main text (falling back to the page body when there is no `<main>` or
`<article>`).

## Send the active browser page to the CLI

1. Start the receiver in a terminal:

   ```sh
   python page_crawler.py listen
   ```

   The CLI prints a one-time token. Keep the listener running.
2. In Chrome, open `chrome://extensions`, enable **Developer mode**, select
   **Load unpacked**, and choose this repository's `extension` directory.
3. Open a normal web page, click the Page Crawler extension, paste the CLI
   token, then click **Send current page to CLI**. The extracted JSON appears
   in the terminal. **Export JSON** downloads the same data from the popup.

The receiver listens only on `127.0.0.1` by default and requires the token.
The popup remembers the token and CLI address in local extension storage.
Both Chrome and the listener must run on the same local machine; port
forwarding is not required.

Only HTTP(S) pages are supported by the URL crawler. The extension requires
Chrome's `activeTab` scripting permission, which is granted when you click its
icon; some browser-internal pages cannot be read.
