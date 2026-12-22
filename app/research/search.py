"""Web research: query planning, multi-source gathering, verification and report writing."""
from __future__ import annotations

import datetime
import json
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any

from ..ai.prompts.system import RESEARCH_QUERY_PLANNER, RESEARCH_SYSTEM
from ..ai.providers import ChatMessage
from ..computer.browser import fetch_page, search_results
from ..core.events import ACTIVITY, bus
from .verification import verify_report


class ResearchEngine:
    def __init__(self, router, settings, files_module=None):
        self.router = router
        self.settings = settings
        self.files = files_module
        self.reports_dir = Path(settings.home) / "reports"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    # -- query planning ----------------------------------------------
    def plan_queries(self, topic: str) -> list[str]:
        max_sources = int(self.settings.get("researcher.max_sources", 5))
        try:
            response = self.router.complete(
                "fast", [ChatMessage("system", RESEARCH_QUERY_PLANNER), ChatMessage("user", topic)],
                temperature=0.3, max_tokens=300,
            )
            text = response.content.strip()
            match = re.search(r"\[.*\]", text, re.S)
            if match:
                queries = json.loads(match.group(0))
                queries = [str(q).strip() for q in queries if isinstance(q, (str, int, float)) and str(q).strip()]
                if queries:
                    return queries[:max(2, max_sources)]
        except Exception:
            pass
        return [topic]

    # -- gathering ---------------------------------------------------
    def gather(self, topic: str, max_sources: int | None = None, max_pages: int | None = None,
               progress: callable | None = None) -> list[dict[str, Any]]:
        max_sources = max_sources or int(self.settings.get("researcher.max_sources", 5))
        max_pages = max_pages or int(self.settings.get("researcher.max_pages", 4))
        timeout = float(self.settings.get("researcher.timeout", 20))
        queries = self.plan_queries(topic)
        if progress:
            progress(f"Planned {len(queries)} search quer(ies).")
        candidates: list[dict[str, str]] = []
        seen: set[str] = set()
        for query in queries:
            if progress:
                progress(f"Searching: {query}")
            for result in search_results(query, max_results=max(3, max_sources)):
                url = result["url"]
                key = url.split("#")[0].rstrip("/").lower()
                if key in seen:
                    continue
                seen.add(key)
                if any(url.lower().endswith(ext) for ext in (".pdf", ".zip", ".exe", ".mp4")):
                    continue
                candidates.append(result)
            if len(candidates) >= max_sources * 2:
                break
        sources: list[dict[str, Any]] = []
        for result in candidates[:max_sources]:
            if progress:
                progress(f"Reading: {result['title'][:60]}")
            page = fetch_page(result["url"], timeout=timeout, max_chars=6000)
            if not page.get("ok"):
                continue
            text = page.get("text", "")
            if len(text) < 200:
                continue
            sources.append({
                "title": page.get("title") or result["title"],
                "url": page.get("url") or result["url"],
                "snippet": result.get("snippet", ""),
                "text": text,
            })
            if len(sources) >= max_pages:
                break
        return sources

    # -- report ------------------------------------------------------
    def research(self, topic: str, save_formats: list[str] | None = None, progress: callable | None = None) -> dict[str, Any]:
        started = time.time()
        if progress:
            progress(f"Starting research on: {topic}")
        sources = self.gather(topic, progress=progress)
        if not sources:
            return {"ok": False, "message": "Research failed: no readable web sources were found. Check the internet connection and try a more specific topic."}
        if progress:
            progress(f"Found {len(sources)} usable source(s). Writing report...")
        source_block = []
        for index, src in enumerate(sources, 1):
            source_block.append(f"[{index}] {src['title']}\nURL: {src['url']}\n{src['text'][:3500]}")
        prompt = f"Research topic: {topic}\n\nSources:\n" + "\n\n".join(source_block)
        try:
            response = self.router.complete(
                "research",
                [ChatMessage("system", RESEARCH_SYSTEM), ChatMessage("user", prompt)],
                temperature=0.3, max_tokens=3000,
            )
            body = response.content.strip()
            model_used = f"{response.provider}/{response.model}"
        except Exception as exc:
            return {"ok": False, "message": f"Research failed while writing the report: {exc}"}
        if not body:
            return {"ok": False, "message": "The research model returned an empty report."}
        now = datetime.datetime.now()
        slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:50] or "report"
        lines = [
            "# Research Report: " + topic, "",
            f"Generated: {now.strftime('%Y-%m-%d %H:%M')} | Model: {model_used} | Sources: {len(sources)}", "",
            body, "", "## Sources", "",
        ]
        for index, src in enumerate(sources, 1):
            lines.append(f"{index}. [{src['title']}]({src['url']})")
        lines.append("")
        lines.append("_Report generated by J.A.R.V.I.S. MARK OMEGA from the live web pages above. Verify critical facts before acting on them._")
        markdown = "\n".join(lines)
        verification = verify_report(markdown, len(sources))
        paths: dict[str, str] = {}
        base = self.reports_dir / f"{slug}_{now.strftime('%Y%m%d_%H%M')}"
        try:
            md_path = base.with_suffix(".md")
            md_path.write_text(markdown, encoding="utf-8")
            paths["markdown"] = str(md_path)
            if self.files is None:
                from ..computer import files as files_module
                self.files = files_module
            formats = save_formats or ["pdf", "docx"]
            for fmt in formats:
                ext = ".md" if fmt == "markdown" else f".{fmt}"
                if ext in paths:
                    continue
                result = self.files.write_document(str(base.with_suffix(ext)), markdown)
                if result.get("ok"):
                    paths[fmt] = str(base.with_suffix(ext))
        except Exception as exc:
            bus.emit(ACTIVITY, f"Could not save all report formats: {exc}")
        elapsed = round(time.time() - started, 1)
        return {
            "ok": True,
            "markdown": markdown,
            "paths": paths,
            "sources": [{"title": s["title"], "url": s["url"]} for s in sources],
            "verification": verification,
            "elapsed_s": elapsed,
            "message": f"Research report ready in {elapsed}s using {len(sources)} source(s). Saved: {', '.join(paths.values())}. {verification['summary']}",
        }


# Backwards compatible alias used by docs.
app = None
