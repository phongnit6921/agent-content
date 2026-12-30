"""One versioned evidence set shared by grounding, writing and review."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from src.models.article import FactSheet, ResearchSource
from src.stages.writing_policy import canonical_source_url


def seal_evidence_policy(runtime, sheet: FactSheet) -> None:
    from src.stages.claim_verification import _collect_authority_domains

    ctx, voice = runtime.load_source_context(), runtime.load_brand_voice()
    policy = json.dumps([_collect_authority_domains(voice), ctx.competitor_domains], sort_keys=True)
    sheet.evidence_policy_hash = hashlib.sha256(policy.encode()).hexdigest()


def begin_research_attempt(sheet: FactSheet, key: str) -> bool:
    """Bound failed/repeated network work too; explicit grounding refresh resets this ledger."""
    key = hashlib.sha256(key.encode()).hexdigest()
    now = datetime.now(timezone.utc)
    attempted = sheet.source_research_attempts.get(key)
    if attempted is not None and attempted.tzinfo is None:
        attempted = attempted.replace(tzinfo=timezone.utc)
    if attempted is not None and now - attempted < timedelta(hours=24):
        return False
    sheet.source_research_attempts[key] = now
    return True


def evidence_version(sheet: FactSheet) -> str:
    """Content identity, excluding review results, warnings and retrieval timestamps."""
    data = {
        "project_id": sheet.project_id,
        "slug": sheet.slug,
        "policy": sheet.evidence_policy_hash,
        "facts": sorted(
            (f.model_dump(mode="json") for f in sheet.verified_facts),
            key=lambda f: json.dumps(f, ensure_ascii=False, sort_keys=True),
        ),
        "kb": sheet.kb_source_texts,
        "sources": sorted(({
            "url": canonical_source_url(s.url), "title": s.title,
            "text": s.content_text or s.excerpt,
        } for s in sheet.research_sources), key=lambda s: s["url"]),
    }
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def register_source(sheet: FactSheet, *, url: str, title: str, text: str, excerpt: str) -> None:
    """Persist fetched text once; excerpts may later be selected for a specific claim."""
    key = canonical_source_url(url)
    if not key or not text.strip():
        return
    source = ResearchSource(
        url=url, title=title, excerpt=excerpt, content_text=text,
        source_id="src_" + hashlib.sha256(key.encode()).hexdigest()[:16],
    )
    for index, saved in enumerate(sheet.research_sources):
        if canonical_source_url(saved.url) == key:
            sheet.research_sources[index] = source
            return
    sheet.research_sources.append(source)


def snapshot_kb_sources(runtime, sheet: FactSheet) -> None:
    """Capture cited project documents at grounding; legacy ledgers are filled once."""
    from src.stages.stage7_content_brief import KB_READABLE_EXTENSIONS, extract_kb_document_text

    root = runtime.workspace_dir.resolve()
    for fact in sheet.verified_facts:
        rel = fact.source_file
        if rel in sheet.kb_source_texts or fact.source_type == "editorial_guardrail":
            continue
        path = (root / rel).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() not in KB_READABLE_EXTENSIONS or not path.is_file():
            continue
        try:
            text = extract_kb_document_text(path)
        except (OSError, UnicodeError):
            continue
        if text:
            sheet.kb_source_texts[rel] = text
