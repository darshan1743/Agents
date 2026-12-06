import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
SECTION_RE = re.compile(r"(?m)^##\s+(.+?)\s*$")


@dataclass(frozen=True)
class ChunkDocument:
    chunk_id: str
    doc_id: str
    doc_type: str
    title: str
    section_heading: str
    service: str
    component: str
    severity: str
    tags: list[str]
    content: str
    content_hash: str
    source_path: str


def _parse_frontmatter(raw_text: str) -> tuple[dict[str, Any], str]:
    match = FRONTMATTER_RE.match(raw_text)
    if not match:
        return {}, raw_text
    meta = yaml.safe_load(match.group(1)) or {}
    body = raw_text[match.end() :]
    return meta, body


def chunk_markdown_file(path: Path, root_dir: Path | None = None) -> list[ChunkDocument]:
    """Parse a Markdown runbook/postmortem into section-aware chunks with deterministic IDs."""
    raw_text = path.read_text(encoding="utf-8")
    meta, body = _parse_frontmatter(raw_text)

    rel_path = str(path.relative_to(root_dir)) if root_dir else str(path)
    doc_id = str(meta.get("doc_id") or path.stem)
    doc_type = str(meta.get("doc_type") or "runbook")
    title = str(meta.get("title") or path.stem.replace("_", " ").title())
    service = str(meta.get("service") or "all")
    component = str(meta.get("component") or "general")
    severity = str(meta.get("severity") or "medium")
    tags = [str(t) for t in (meta.get("tags") or [])]

    headings = list(SECTION_RE.finditer(body))
    sections: list[tuple[str, str]] = []

    if not headings:
        cleaned = body.strip()
        if cleaned:
            sections.append(("Overview", cleaned))
    else:
        preamble = body[: headings[0].start()].strip()
        if preamble:
            sections.append(("Overview", preamble))
        for idx, match in enumerate(headings):
            heading = match.group(1).strip()
            start = match.end()
            end = headings[idx + 1].start() if idx + 1 < len(headings) else len(body)
            section_text = body[start:end].strip()
            if section_text:
                sections.append((heading, section_text))

    chunks: list[ChunkDocument] = []
    tags_line = ", ".join(tags) if tags else "none"

    for idx, (heading, section_text) in enumerate(sections, start=1):
        enriched = (
            f"Title: {title}\n"
            f"Section: {heading}\n"
            f"Component: {component} | Severity: {severity} | Tags: {tags_line}\n\n"
            f"{section_text}"
        )
        content_hash = hashlib.sha256(enriched.encode("utf-8")).hexdigest()
        chunks.append(
            ChunkDocument(
                chunk_id=f"{doc_id}::s{idx:02d}",
                doc_id=doc_id,
                doc_type=doc_type,
                title=title,
                section_heading=heading,
                service=service,
                component=component,
                severity=severity,
                tags=tags,
                content=enriched,
                content_hash=content_hash,
                source_path=rel_path,
            )
        )
    return chunks


def load_knowledge_directory(kb_dir: Path) -> list[ChunkDocument]:
    """Recursively load and chunk all Markdown files in a knowledge base directory."""
    if not kb_dir.exists():
        return []
    chunks: list[ChunkDocument] = []
    for md_file in sorted(kb_dir.rglob("*.md")):
        chunks.extend(chunk_markdown_file(md_file, root_dir=kb_dir))
    return chunks
