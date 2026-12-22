"""Browser helpers: open URLs, web search, page reading, downloads, tab shortcuts."""
from __future__ import annotations

import html
import os
import re
import urllib.parse
import webbrowser
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 JARVISOmega/1.0"


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.links: list[dict[str, str]] = []
        self.title = ""
        self._skip = 0
        self._in_title = False
        self._href: str | None = None
        self._anchor: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript", "svg", "template"):
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "a":
            self._href = dict(attrs).get("href")
            self._anchor = []
        elif tag in ("p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "section", "article"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript", "svg", "template") and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag == "a" and self._href:
            text = " ".join("".join(self._anchor).split())[:120]
            if text and self._href.startswith(("http://", "https://")):
                self.links.append({"url": self._href, "text": text})
            self._href = None

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._in_title:
            self.title += data.strip() + " "
        if self._href is not None:
            self._anchor.append(data)
        if data.strip():
            self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        lines = [" ".join(line.split()) for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


def open_url(url: str, permissions=None) -> dict[str, Any]:
    if permissions:
        permissions.check("browser.open", "Open URL", url)
    if "://" not in url:
        url = "https://" + url
    webbrowser.open(url)
    return {"ok": True, "message": f"Opened {url} in the default browser."}


def search_web(query: str, permissions=None) -> dict[str, Any]:
    if permissions:
        permissions.check("browser.open", "Web search", query)
    url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(query)
    webbrowser.open(url)
    return {"ok": True, "message": f"Searched the web for '{query}' in the browser."}


def fetch_page(url: str, timeout: float = 20.0, max_chars: int = 8000) -> dict[str, Any]:
    """Download a page and return its readable text, title and links."""
    if "://" not in url:
        url = "https://" + url
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(url)
        if resp.status_code >= 400:
            return {"ok": False, "message": f"HTTP {resp.status_code} for {url}", "url": str(resp.url)}
        content_type = resp.headers.get("content-type", "")
        if "html" not in content_type and "xml" not in content_type and "text" not in content_type:
            return {"ok": False, "message": f"Not a readable web page ({content_type}).", "url": str(resp.url)}
        parser = _TextExtractor()
        parser.feed(resp.text)
        text = parser.text()
        title = " ".join(parser.title.split()) or url
        return {"ok": True, "url": str(resp.url), "title": title, "text": text[:max_chars],
                "truncated": len(text) > max_chars, "links": parser.links[:30],
                "message": f"Fetched '{title}' ({len(text)} characters)."}
    except httpx.TimeoutException:
        return {"ok": False, "message": f"Timed out loading {url}"}
    except Exception as exc:
        return {"ok": False, "message": f"Could not load {url}: {exc}"}


def search_results(query: str, max_results: int = 8, timeout: float = 20.0) -> list[dict[str, str]]:
    """Search DuckDuckGo HTML endpoint and return [{title, url, snippet}]."""
    results: list[dict[str, str]] = []
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.post("https://html.duckduckgo.com/html/", data={"q": query})
        if resp.status_code >= 400:
            return results
        blocks = re.findall(r'<a rel="nofollow" class="result__a" href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a rel="nofollow" class="result__a"|$)', resp.text, re.S)
        for href, title_html, rest in blocks:
            url = _clean_ddg_url(href)
            title = html.unescape(re.sub(r"<[^>]+>", "", title_html)).strip()
            snippet_match = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', rest, re.S)
            snippet = html.unescape(re.sub(r"<[^>]+>", "", snippet_match.group(1))).strip() if snippet_match else ""
            if url and title:
                results.append({"title": title, "url": url, "snippet": snippet})
            if len(results) >= max_results:
                break
    except Exception:
        return results
    return results


def _clean_ddg_url(href: str) -> str:
    href = html.unescape(href)
    if href.startswith("//duckduckgo.com/l/") or href.startswith("https://duckduckgo.com/l/"):
        parsed = urllib.parse.urlparse("https:" + href if href.startswith("//") else href)
        target = urllib.parse.parse_qs(parsed.query).get("uddg", [""])[0]
        return urllib.parse.unquote(target)
    if "uddg=" in href:
        target = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [""])[0]
        if target:
            return urllib.parse.unquote(target)
    return href


def download_file(url: str, dest_dir: str | None = None, permissions=None) -> dict[str, Any]:
    if "://" not in url:
        url = "https://" + url
    filename = os.path.basename(urllib.parse.urlparse(url).path) or "download"
    target_dir = Path(os.path.expanduser(dest_dir)) if dest_dir else Path.home() / "Downloads"
    target = target_dir / filename
    if permissions:
        permissions.check("browser.download", "Download file", f"{url} -> {target}")
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            with client.stream("GET", url) as resp:
                if resp.status_code >= 400:
                    return {"ok": False, "message": f"HTTP {resp.status_code} for {url}"}
                cd = resp.headers.get("content-disposition", "")
                match = re.search(r'filename="?([^";]+)"?', cd)
                if match:
                    target = target_dir / os.path.basename(match.group(1))
                with open(target, "wb") as handle:
                    for chunk in resp.iter_bytes(1 << 16):
                        handle.write(chunk)
        size = target.stat().st_size
        return {"ok": True, "message": f"Downloaded {target.name} ({size / 1024:.1f} KB) to {target}.", "path": str(target)}
    except Exception as exc:
        return {"ok": False, "message": f"Download failed: {exc}"}


def tab_shortcut(action: str, permissions=None) -> dict[str, Any]:
    """Manage browser tabs using keyboard shortcuts on the active window."""
    from . import keyboard
    shortcuts = {
        "new": ["ctrl", "t"], "close": ["ctrl", "w"], "reopen": ["ctrl", "shift", "t"],
        "next": ["ctrl", "tab"], "previous": ["ctrl", "shift", "tab"], "refresh": ["f5"],
        "back": ["alt", "left"], "forward": ["alt", "right"], "address": ["ctrl", "l"],
        "bookmark": ["ctrl", "d"], "find": ["ctrl", "f"],
    }
    keys = shortcuts.get(action.lower())
    if not keys:
        return {"ok": False, "message": f"Unknown browser tab action '{action}'. Available: {', '.join(shortcuts)}"}
    return keyboard.hotkey(keys, permissions)
