from __future__ import annotations

from typing import Any

from ..db import db
from ..providers.base import ProviderError
from ..utils import new_id, now_iso, truncate
from .base import AgentContext, BaseAgent


class ResearcherAgent(BaseAgent):
    role = "researcher"

    def run(self, context: AgentContext) -> dict[str, Any]:
        client = context.providers.get_tavily()
        report = ["# Research Notes", "", f"Project: {context.specification.get('name', '')}", ""]
        if not client:
            message = "Tavily belum dikonfigurasi. Riset eksternal dilewati dan tidak ada sumber yang dikarang."
            context.event("research_skipped", message, level="warning", data={"provider": "tavily", "status": "unconfigured"})
            report.extend(["> Status: skipped (unconfigured)", "", message])
            self._write_report(context, report)
            return {"status": "skipped", "reason": "tavily_unconfigured", "sources": 0, "report": "docs/research.md"}
        framework = context.architecture.get("framework") or context.project["target"]
        features = ", ".join(context.specification.get("features", [])[:8])
        queries = [
            f"{framework} official documentation best practices {context.specification.get('app_type', 'web application')}",
            f"{framework} {features} implementation accessibility responsive design",
        ]
        sources: list[dict[str, Any]] = []
        try:
            for query in queries:
                context.event("research_started", f"Mencari dokumentasi: {query}")
                result = client.search(query, max_results=5, search_depth="advanced")
                for item in result.get("results", []):
                    source = {
                        "query": query,
                        "title": str(item.get("title") or item.get("url") or "Untitled"),
                        "url": str(item.get("url") or ""),
                        "content": truncate(str(item.get("content") or item.get("raw_content") or ""), 12000),
                        "score": item.get("score"),
                        "source": "tavily-search",
                        "metadata": {"published_date": item.get("published_date")},
                    }
                    if source["url"]:
                        sources.append(source)
            if sources:
                context.event("extract_started", f"Mengekstrak {min(3, len(sources))} dokumentasi prioritas.")
                extracted = client.extract([source["url"] for source in sources[:3]], query=f"{framework} implementation guidance")
                for item in extracted.get("results", []):
                    url = item.get("url")
                    for source in sources:
                        if source["url"] == url and item.get("raw_content"):
                            source["content"] = truncate(str(item["raw_content"]), 20000)
                            source["source"] = "tavily-extract"
                            break
            for source in sources:
                db.insert(
                    "research_items",
                    {
                        "id": new_id("research"),
                        "project_id": context.project_id,
                        "query": source["query"],
                        "title": source["title"],
                        "url": source["url"],
                        "content": source["content"],
                        "score": source["score"],
                        "source": source["source"],
                        "metadata_json": __import__("json").dumps(source["metadata"], ensure_ascii=False),
                        "created_at": now_iso(),
                    },
                )
            report.extend([f"> Status: completed · {len(sources)} sumber", ""])
            for index, source in enumerate(sources, start=1):
                report.extend([f"## {index}. {source['title']}", f"- URL: {source['url']}", f"- Query: {source['query']}", "", truncate(source["content"], 1800), ""])
            self._write_report(context, report)
            context.event("research_completed", f"Riset selesai dengan {len(sources)} sumber yang dapat ditelusuri.", data={"sources": len(sources)})
            return {"status": "completed", "sources": len(sources), "report": "docs/research.md"}
        except ProviderError as exc:
            message = f"Riset Tavily gagal: {exc}. Tidak ada sumber yang diklaim berhasil."
            context.event("research_failed", message, level="error", data={"error": str(exc)})
            report.extend(["> Status: failed", "", message])
            self._write_report(context, report)
            return {"status": "failed", "reason": str(exc), "sources": len(sources), "report": "docs/research.md"}

    @staticmethod
    def _write_report(context: AgentContext, lines: list[str]) -> None:
        path = context.workdir / "docs" / "research.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")
