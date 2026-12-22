"""Checks that a generated report is grounded in its source list."""
from __future__ import annotations

import re
from typing import Any


def verify_report(markdown: str, source_count: int) -> dict[str, Any]:
    citations = sorted({int(m) for m in re.findall(r"\[(\d+)\]", markdown)})
    valid = [c for c in citations if 1 <= c <= source_count]
    invalid = [c for c in citations if c < 1 or c > source_count]
    has_sources_section = "## Sources" in markdown
    words = len(markdown.split())
    warnings: list[str] = []
    if not valid:
        warnings.append("The report contains no inline citations.")
    if invalid:
        warnings.append(f"Citations out of range: {invalid}.")
    if not has_sources_section:
        warnings.append("The sources section is missing.")
    if source_count < 2:
        warnings.append("Only one source was used; treat conclusions as provisional.")
    if words < 150:
        warnings.append("The report is short.")
    summary = "Verification passed." if not warnings else "Verification notes: " + " ".join(warnings)
    return {
        "ok": not warnings,
        "sources_used": source_count,
        "citations_found": len(valid),
        "invalid_citations": invalid,
        "warnings": warnings,
        "summary": summary,
    }
