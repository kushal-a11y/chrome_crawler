const serverInput = document.querySelector("#server-url");
const tokenInput = document.querySelector("#token");
const sendButton = document.querySelector("#send");
const exportButton = document.querySelector("#export");
const status = document.querySelector("#status");
const summary = document.querySelector("#summary");
let latestData = null;

chrome.storage.local.get(["cliToken", "serverUrl"], (settings) => {
  if (settings.cliToken) tokenInput.value = settings.cliToken;
  if (settings.serverUrl) serverInput.value = settings.serverUrl;
});

tokenInput.addEventListener("change", () => {
  chrome.storage.local.set({ cliToken: tokenInput.value.trim() });
});
serverInput.addEventListener("change", () => {
  chrome.storage.local.set({ serverUrl: serverInput.value.trim() });
});

function getServerUrl() {
  const server = new URL(serverInput.value.trim());
  const localHost = ["127.0.0.1", "localhost"].includes(server.hostname);
  const codespacesHost = server.hostname.endsWith(".app.github.dev");
  if (
    server.username ||
    server.password ||
    (server.protocol !== "http:" && server.protocol !== "https:") ||
    (server.protocol === "http:" && !localHost) ||
    (server.protocol === "https:" && !codespacesHost && !localHost)
  ) {
    throw new Error("Use localhost for local CLI, or an HTTPS Codespaces forwarded address.");
  }
  return server;
}

async function extractActivePage() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) throw new Error("No active browser tab was found.");
  const [injected] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: () => {
      const description =
        document.querySelector('meta[name="description" i]')?.content?.trim() || "";
      const links = Array.from(document.querySelectorAll("a[href]"), (link) => ({
        text: (link.innerText || link.textContent || "").trim(),
        url: link.href,
      }));
      const images = Array.from(document.images, (image) => ({
        src: image.currentSrc || (image.getAttribute("src") ? image.src : ""),
        alt: image.alt || "",
      }));
      const main = document.querySelector("main, article");
      return {
        url: location.href,
        title: document.title,
        description,
        links,
        images,
        text: (main?.innerText || document.body?.innerText || "").trim(),
      };
    },
  });
  if (!injected?.result) throw new Error("The page did not return crawl data.");
  return injected.result;
}

sendButton.addEventListener("click", async () => {
  sendButton.disabled = true;
  status.textContent = "Reading the current page…";
  try {
    const server = getServerUrl();
    const remoteCodespacesHost =
      server.protocol === "https:" && server.hostname.endsWith(".app.github.dev");
    if (
      remoteCodespacesHost &&
      !(await chrome.permissions.contains({ origins: [`${server.origin}/*`] }))
    ) {
      const granted = await chrome.permissions.request({ origins: [`${server.origin}/*`] });
      if (!granted) throw new Error("Permission to contact the Codespaces endpoint was not granted.");
    }

    const token = tokenInput.value.trim();
    if (!token) throw new Error("Paste the CLI token before sending page data.");
    const data = await extractActivePage();
    const response = await fetch(new URL("/crawl", server), {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(data),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `CLI returned HTTP ${response.status}.`);

    latestData = data;
    document.querySelector("#page-title").textContent = data.title || "(untitled page)";
    document.querySelector("#page-url").textContent = data.url;
    document.querySelector("#page-counts").textContent =
      `${data.links.length} links · ${data.images.length} images`;
    summary.hidden = false;
    exportButton.disabled = false;
    status.textContent = "Page data sent to the CLI.";
  } catch (error) {
    status.textContent = error instanceof Error ? error.message : String(error);
  } finally {
    sendButton.disabled = false;
  }
});

exportButton.addEventListener("click", () => {
  if (!latestData) return;
  const blob = new Blob([JSON.stringify(latestData, null, 2)], { type: "application/json" });
  const downloadUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  const safeName = (latestData.title || "page")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 60);
  link.href = downloadUrl;
  link.download = `${safeName || "page"}.json`;
  link.click();
  URL.revokeObjectURL(downloadUrl);
});
