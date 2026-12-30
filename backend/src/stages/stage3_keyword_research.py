"""Stage 3: Bottom-Up Keyword Research (DataForSEO / Google Autocomplete / CSV + GSC), NFC Cleaning & Negative Scope."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from src.clients.ai_router import AIRouter
from src.clients.dataforseo_client import DataForSEOConnector
from src.core.exceptions import TokenBudgetExceededError
from src.models.inventory import InventoryArtifact
from src.models.keywords import (
    KeywordRelevanceFilterBatch,
    KeywordSource,
    MasterKeywordRecord,
    MasterKeywordsArtifact,
)
from src.models.topical_map import TopicalMapDraft
from src.prompts import load_prompt_template
from src.stages.strategy_common import (
    ARTIFACT_INVENTORY,
    ARTIFACT_MASTER_KEYWORDS,
    ARTIFACT_TOPICAL_MAP_DRAFT,
    StrategyRuntime,
)
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import (
    build_lexical_vectors,
    cosine_similarity,
    is_low_quality_keyword_noise,
    is_search_operator_query,
    matches_negative_scope,
    normalize_vietnamese_keyword,
    strip_vietnamese_accents,
)

logger = logging.getLogger(__name__)

ARTIFACT_STAGE3_FILTER_CHECKPOINT = ".stage3_filter_checkpoint.json"


class Stage3FilterCheckpoint(BaseModel):
    """Persisted AI keyword-filter decisions keyed by context + batch hash."""

    project_id: str
    project_slug: str
    batches: dict[str, list[int]] = Field(default_factory=dict)


def _load_stage3_filter_checkpoint(runtime: StrategyRuntime) -> Stage3FilterCheckpoint:
    path = runtime.artifact_path(ARTIFACT_STAGE3_FILTER_CHECKPOINT)
    if path.exists():
        try:
            saved = read_json_artifact(Stage3FilterCheckpoint, path)
            if (saved.project_id, saved.project_slug) == (
                runtime.project.id,
                runtime.project.slug,
            ):
                return saved
        except (ValueError, OSError) as exc:
            logger.warning("Ignoring unreadable Stage 3 filter checkpoint: %s", exc)
    return Stage3FilterCheckpoint(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
    )


def _extract_allowed_short_tokens(source_ctx: Any, draft: TopicalMapDraft) -> set[str]:
    """Allow explicit short uppercase acronyms/brand tokens (e.g. 'BTEC', 'HND', 'IT', 'AI') to survive Layer 1."""
    tokens: set[str] = set()
    sources = [
        source_ctx.business_name,
        draft.central_entity,
        *list(source_ctx.core_entities or []),
    ]
    for text in sources:
        raw = (text or "").strip()
        if not raw:
            continue
        # Only preserve ALL-CAPS acronyms (2..4 chars, e.g. AI, IT, BTEC, FPT, HND)
        for tok in re.findall(r"\b[A-Z0-9]{2,4}\b", raw):
            tokens.add(tok.lower())
    return tokens


def _compute_topic_relevance_scores(
    records: list[MasterKeywordRecord],
    source_ctx: Any,
    draft: TopicalMapDraft,
) -> dict[str, float]:
    """Score each keyword's lexical relevance against Stage 2 clusters and Source Context."""
    if not records:
        return {}
    reference_texts: list[str] = []
    if draft.central_entity:
        reference_texts.append(draft.central_entity)
    if draft.central_search_intent:
        reference_texts.append(draft.central_search_intent)
    for item in source_ctx.core_products_services or []:
        if item and item.strip():
            reference_texts.append(item.strip())
    for cluster in draft.clusters:
        parts = [cluster.cluster_name, cluster.pillar_topic, *cluster.seed_keywords[:12]]
        joined = " ".join(p.strip() for p in parts if p and p.strip())
        if joined:
            reference_texts.append(joined)
    if not reference_texts:
        return {r.normalized_keyword: 1.0 for r in records}

    ref_token_set: set[str] = set()
    for ref in reference_texts:
        for tok in re.findall(r"[a-z0-9]+", strip_vietnamese_accents(ref)):
            if len(tok) >= 2:
                ref_token_set.add(tok)

    ref_vecs = build_lexical_vectors(reference_texts)
    kw_vecs = build_lexical_vectors([r.normalized_keyword for r in records])

    scores: dict[str, float] = {}
    for rec, vec in zip(records, kw_vecs):
        max_sim = max((cosine_similarity(vec, rv) for rv in ref_vecs), default=0.0)
        kw_tokens = [
            t
            for t in re.findall(r"[a-z0-9]+", strip_vietnamese_accents(rec.normalized_keyword))
            if len(t) >= 2
        ]
        overlap_ratio = (
            sum(1 for t in kw_tokens if t in ref_token_set) / max(1, len(kw_tokens))
            if kw_tokens
            else 0.0
        )
        scores[rec.normalized_keyword] = round(max(0.0, max_sim) * 0.65 + overlap_ratio * 0.35, 4)
    return scores


def _demand_rank_tuple(
    rec: MasterKeywordRecord,
    *,
    relevance_score: float,
    gsc_clicks: int,
    gsc_impressions: int,
) -> tuple[float, ...]:
    """Composite priority key for pre-capping and final scope capping."""
    has_market = 1.0 if (rec.volume_value is not None and rec.volume_value > 0) else 0.0
    market_vol = float(rec.volume_value or 0)
    proxy_vol = float(rec.gsc_exposure_monthly_proxy or 0)
    # Blend relevance strongly so high-volume off-topic terms don't crowd out core niche keywords
    weighted_demand = (market_vol + proxy_vol * 2.0 + float(gsc_clicks) * 15.0) * (
        0.25 + relevance_score
    )
    return (
        weighted_demand,
        relevance_score,
        has_market,
        float(gsc_clicks),
        float(gsc_impressions),
        float(rec.search_volume),
    )


def _run_ai_keyword_relevance_filter(
    runtime: StrategyRuntime,
    candidates: list[MasterKeywordRecord],
    *,
    source_ctx: Any,
    draft: TopicalMapDraft,
    gsc_clicks_map: dict[str, int],
    gsc_impr_map: dict[str, int],
    batch_size: int = 150,
) -> set[str]:
    """Batch-classify candidate keywords with LLM and return normalized_keywords to drop."""
    if not candidates:
        return set()

    system_prompt, user_template = load_prompt_template("stage3_keyword_filter.txt")
    core_products_text = "\n".join(
        f"- {p}" for p in (source_ctx.core_products_services or []) if p and p.strip()
    ) or "- (Chưa khai báo)"
    clusters_lines = []
    for cl in draft.clusters[:30]:
        sample_seeds = ", ".join(cl.seed_keywords[:5])
        clusters_lines.append(f"- {cl.cluster_name} ({cl.pillar_topic}): {sample_seeds}")
    clusters_summary = "\n".join(clusters_lines) or "- (Chưa có cụm chủ đề)"
    neg_text = ", ".join(source_ctx.negative_scope or []) or "Không có"

    checkpoint = _load_stage3_filter_checkpoint(runtime)
    checkpoint_dirty = False
    drop_norms: set[str] = set()

    effective_batch = max(20, int(batch_size))
    total_batches = max(1, (len(candidates) + effective_batch - 1) // effective_batch)

    route_meta: dict[str, Any] = {}
    if isinstance(runtime.ai_router, AIRouter):
        try:
            route_meta = runtime.ai_router.resolve_task(
                "stage4_intent_classifier", runtime.project.id
            ).model_dump(mode="json")
        except Exception:
            route_meta = {}

    for batch_idx, start in enumerate(range(0, len(candidates), effective_batch), start=1):
        batch = candidates[start : start + effective_batch]
        payload_items = []
        id_to_norm: dict[int, str] = {}
        for local_idx, rec in enumerate(batch, start=1):
            id_to_norm[local_idx] = rec.normalized_keyword
            item: dict[str, Any] = {
                "id": local_idx,
                "kw": rec.keyword,
                "src": rec.source,
            }
            if rec.volume_value is not None:
                item["vol"] = rec.volume_value
            clicks = gsc_clicks_map.get(rec.normalized_keyword, 0)
            impr = gsc_impr_map.get(rec.normalized_keyword, 0)
            if impr > 0:
                item["gsc_impr"] = impr
                item["gsc_clicks"] = clicks
            payload_items.append(item)

        user_prompt = user_template.format(
            business_name=source_ctx.business_name or runtime.project.name,
            domain=source_ctx.domain,
            business_description=(source_ctx.business_description or "")[:900],
            core_products_services=core_products_text[:1500],
            target_audience=(source_ctx.target_audience or "")[:500],
            negative_scope=neg_text[:600],
            clusters_summary=clusters_summary[:2500],
            batch_size=len(batch),
            keywords_payload=json.dumps(payload_items, ensure_ascii=False),
        )
        batch_key = hashlib.sha256(
            json.dumps(
                {
                    "v": 1,
                    "project_id": runtime.project.id,
                    "system": system_prompt,
                    "user": user_prompt,
                    "route": route_meta,
                },
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

        cached_drop_ids = checkpoint.batches.get(batch_key)
        if cached_drop_ids is not None:
            runtime.report_progress(
                3,
                f"Dùng kết quả AI lọc từ khóa đã lưu lô {batch_idx}/{total_batches} ({len(batch)} từ khóa).",
            )
            valid_drops = [i for i in cached_drop_ids if i in id_to_norm]
        else:
            runtime.report_progress(
                3,
                f"Tầng 2 — Đang gọi AI lọc từ khóa rác & lệch chủ đề lô {batch_idx}/{total_batches} ({len(batch)} từ khóa)...",
            )
            try:
                llm_res, _usage = runtime.ai_router.call_structured_with_usage(
                    task_name="stage4_intent_classifier",
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    response_model=KeywordRelevanceFilterBatch,
                    project_id=runtime.project.id,
                    job_id=runtime.job_id,
                )
                valid_drops = sorted({int(i) for i in llm_res.drop_ids if int(i) in id_to_norm})
                checkpoint.batches[batch_key] = valid_drops
                checkpoint_dirty = True
                write_json_artifact(
                    checkpoint, runtime.artifact_path(ARTIFACT_STAGE3_FILTER_CHECKPOINT)
                )
            except TokenBudgetExceededError:
                raise
            except Exception as exc:
                logger.warning(
                    "Stage 3 AI keyword filter failed on batch %d/%d (%s); keeping batch.",
                    batch_idx,
                    total_batches,
                    exc,
                )
                runtime.report_progress(
                    3,
                    f"AI lọc từ khóa lô {batch_idx}/{total_batches} gặp lỗi ({exc}) — giữ nguyên lô này và tiếp tục.",
                    level="warning",
                )
                valid_drops = []

        for did in valid_drops:
            drop_norms.add(id_to_norm[did])

    if checkpoint_dirty:
        write_json_artifact(
            checkpoint, runtime.artifact_path(ARTIFACT_STAGE3_FILTER_CHECKPOINT)
        )
    return drop_norms

_SOURCE_PRIORITY: dict[KeywordSource, int] = {
    "API": 5,
    "GSC": 4,
    "PAA": 3,
    "AUTOCOMPLETE": 2,
    "SEED": 1,
}

_KW_HEADER_ALIASES = frozenset(
    {
        "keyword",
        "keywords",
        "query",
        "search term",
        "từ khóa",
        "tu khoa",
    }
)
_VOL_HEADER_ALIASES = frozenset(
    {
        "search_volume",
        "search volume",
        "volume",
        "avg. monthly searches",
        "avg monthly searches",
        "monthly searches",
        "số lần tìm kiếm trung bình hàng tháng",
        "lượng tìm kiếm",
    }
)
_KD_HEADER_ALIASES = frozenset(
    {
        "keyword_difficulty",
        "keyword difficulty",
        "kd",
        "difficulty",
    }
)
_CPC_HEADER_ALIASES = frozenset(
    {
        "cpc",
        "cpc (usd)",
        "cpc (vnd)",
    }
)
_CPC_LOW_ALIASES = frozenset({"top of page bid (low range)"})
_CPC_HIGH_ALIASES = frozenset({"top of page bid (high range)"})
_CURRENCY_HEADER_ALIASES = frozenset({"currency", "account currency", "tiền tệ"})


def _parse_shorthand_number(token: str) -> float | None:
    """Parse numeric strings such as '1,200', '10K', '1.5M', '500'."""
    cleaned = token.strip().upper().replace(",", "").replace(" ", "")
    if not cleaned:
        return None
    mult = 1.0
    if cleaned.endswith("K"):
        mult = 1_000.0
        cleaned = cleaned[:-1]
    elif cleaned.endswith("M"):
        mult = 1_000_000.0
        cleaned = cleaned[:-1]
    cleaned = re.sub(r"[^0-9.]", "", cleaned)
    if not cleaned:
        return None
    try:
        return float(cleaned) * mult
    except ValueError:
        return None


def _parse_volume_value(raw: str | None) -> int:
    """Parse exact numbers or Google Keyword Planner ranges ('100 - 1K', '1K – 10K')."""
    text = (raw or "").strip()
    if not text:
        return 0
    # Range formats: "100 - 1K", "1K – 10K", "10–100"
    parts = re.split(r"\s*[-–—]\s*", text)
    if len(parts) == 2:
        low = _parse_shorthand_number(parts[0])
        high = _parse_shorthand_number(parts[1])
        if low is not None and high is not None:
            return max(0, int(round((low + high) / 2.0)))
    single = _parse_shorthand_number(text)
    return max(0, int(round(single))) if single is not None else 0


def _parse_optional_float(raw: str | None, *, min_v: float = 0.0, max_v: float | None = None) -> float | None:
    val = _parse_shorthand_number(raw or "")
    if val is None or val < min_v:
        return None
    if max_v is not None and val > max_v:
        return None
    return round(val, 2)


def _normalize_currency_code(raw: str | None, *, cpc_value: float | None, default_country: str = "VN", header_hint: str = "") -> str | None:
    if cpc_value is None:
        return None
    cleaned = (raw or "").strip().upper()
    if cleaned in ("VND", "VNĐ", "DONG", "Đ"):
        return "VND"
    if cleaned in ("USD", "$", "US$"):
        return "USD"
    if len(cleaned) == 3 and cleaned.isalpha():
        return cleaned
    hint = (header_hint or "").lower()
    if "vnd" in hint:
        return "VND"
    if "usd" in hint:
        return "USD"
    if default_country.upper() == "VN" and cpc_value >= 50:
        return "VND"
    return "USD"


def _load_keyword_csv_records(csv_path: Path, *, default_country: str = "VN") -> list[MasterKeywordRecord]:
    """Read optional Keyword Planner / Ahrefs / Semrush CSV export for volume enrichment."""
    if not csv_path.is_file():
        return []

    raw_bytes = csv_path.read_bytes()
    text: str | None = None
    for enc in ("utf-8-sig", "utf-16", "utf-16-le", "cp1258", "latin-1"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        return []

    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []

    # Google Keyword Planner CSVs often have 2 metadata banner lines before the header row
    header_idx = 0
    delimiter = ","
    for idx, line in enumerate(lines[:10]):
        delim = "\t" if line.count("\t") > line.count(",") else ","
        cols = [c.strip().strip('"').lower() for c in next(csv.reader([line], delimiter=delim))]
        if any(c in _KW_HEADER_ALIASES for c in cols):
            header_idx = idx
            delimiter = delim
            break

    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])), delimiter=delimiter)
    if not reader.fieldnames:
        return []

    field_map: dict[str, str] = {}
    for col in reader.fieldnames:
        norm_col = (col or "").strip().strip('"').lower()
        if "keyword" not in field_map and norm_col in _KW_HEADER_ALIASES:
            field_map["keyword"] = col
        elif "volume" not in field_map and norm_col in _VOL_HEADER_ALIASES:
            field_map["volume"] = col
        elif "kd" not in field_map and norm_col in _KD_HEADER_ALIASES:
            field_map["kd"] = col
        elif "cpc" not in field_map and norm_col in _CPC_HEADER_ALIASES:
            field_map["cpc"] = col
        elif "cpc_low" not in field_map and norm_col in _CPC_LOW_ALIASES:
            field_map["cpc_low"] = col
        elif "cpc_high" not in field_map and norm_col in _CPC_HIGH_ALIASES:
            field_map["cpc_high"] = col
        elif "currency" not in field_map and norm_col in _CURRENCY_HEADER_ALIASES:
            field_map["currency"] = col

    if "keyword" not in field_map:
        return []

    records: list[MasterKeywordRecord] = []
    for row in reader:
        kw_raw = (row.get(field_map["keyword"]) or "").strip()
        norm = normalize_vietnamese_keyword(kw_raw)
        if not norm:
            continue
        has_vol_col = "volume" in field_map
        raw_vol_cell = (row.get(field_map["volume"]) or "").strip() if has_vol_col else ""
        has_measured_vol = bool(has_vol_col and raw_vol_cell)
        vol = _parse_volume_value(raw_vol_cell) if has_measured_vol else 0
        is_range_vol = bool(has_measured_vol and re.search(r"[-–—]", raw_vol_cell))
        kd = (
            _parse_optional_float(row.get(field_map["kd"]), min_v=0.0, max_v=100.0)
            if "kd" in field_map
            else None
        )
        cpc_vals: list[float] = []
        if "cpc" in field_map:
            v = _parse_optional_float(row.get(field_map["cpc"]), min_v=0.0)
            if v is not None:
                cpc_vals.append(v)
        else:
            for key in ("cpc_low", "cpc_high"):
                if key in field_map:
                    v = _parse_optional_float(row.get(field_map[key]), min_v=0.0)
                    if v is not None:
                        cpc_vals.append(v)
        cpc = round(sum(cpc_vals) / len(cpc_vals), 2) if cpc_vals else None
        cpc_currency = _normalize_currency_code(
            row.get(field_map["currency"]) if "currency" in field_map else None,
            cpc_value=cpc,
            default_country=default_country,
            header_hint=field_map.get("cpc", ""),
        )
        records.append(
            MasterKeywordRecord(
                keyword=kw_raw,
                normalized_keyword=norm,
                source="API",
                search_volume=vol,
                volume_value=vol if has_measured_vol else None,
                metric_type="MEASURED_MARKET_CSV" if has_measured_vol else "UNMEASURED",
                confidence=(
                    ("MEDIUM" if is_range_vol else "HIGH")
                    if has_measured_vol
                    else "NONE"
                ),
                keyword_difficulty=kd,
                cpc=cpc,
                cpc_currency=cpc_currency,
            )
        )
    return records


def run_stage3_keyword_research(
    runtime: StrategyRuntime,
    *,
    gsc_min_impressions: int | None = None,
    seed_batch_size: int = 20,
    max_keywords: int | None = None,
    enable_ai_filter: bool | None = None,
    ai_filter_batch_size: int | None = None,
) -> MasterKeywordsArtifact:
    """Execute Stage 3 with 3-layer keyword filtering (Hygiene -> Relevance/AI -> Scope Cap)."""
    source_ctx = runtime.load_source_context()
    draft = read_json_artifact(
        TopicalMapDraft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT)
    )
    inv_path = runtime.artifact_path(ARTIFACT_INVENTORY)
    inventory = (
        read_json_artifact(InventoryArtifact, inv_path)
        if inv_path.exists()
        else InventoryArtifact(
            project_id=runtime.project.id,
            project_slug=runtime.project.slug,
            domain=source_ctx.domain,
        )
    )

    min_impr = (
        gsc_min_impressions
        if gsc_min_impressions is not None
        else runtime.settings.gsc_min_impressions
    )
    effective_max_keywords = (
        max_keywords
        if max_keywords is not None
        else runtime.settings.stage3_max_keywords
    )
    effective_ai_batch_size = (
        ai_filter_batch_size
        if ai_filter_batch_size is not None
        else runtime.settings.stage3_ai_filter_batch_size
    )
    use_ai_filter = (
        enable_ai_filter
        if enable_ai_filter is not None
        else (
            runtime.settings.stage3_enable_ai_filter
            and isinstance(runtime.ai_router, AIRouter)
        )
    )
    allowed_short_tokens = _extract_allowed_short_tokens(source_ctx, draft)

    # 1. Gather all seed_keywords from Stage 2 draft
    seeds: list[str] = []
    seen_seeds: set[str] = set()
    for cluster in draft.clusters:
        for seed in cluster.seed_keywords:
            norm = normalize_vietnamese_keyword(seed)
            if norm and norm not in seen_seeds:
                seen_seeds.add(norm)
                seeds.append(seed.strip())

    raw_candidates: list[MasterKeywordRecord] = []

    # 2. Expand keywords via DataForSEO (if configured) OR free Google Autocomplete fallback
    dataforseo: Any = runtime.connector_factory.create(
        "dataforseo", project_slug_or_id=runtime.project.id
    )
    assert isinstance(dataforseo, DataForSEOConnector)

    kw_provider = dataforseo.active_keyword_provider()
    total_batches = max(1, (len(seeds) + max(1, seed_batch_size) - 1) // max(1, seed_batch_size))

    if kw_provider in ("mcp", "dataforseo"):
        for batch_idx, start in enumerate(
            range(0, len(seeds), max(1, seed_batch_size)), start=1
        ):
            batch = seeds[start : start + seed_batch_size]
            runtime.report_progress(
                3,
                f"Đang mở rộng từ khóa DataForSEO lô {batch_idx}/{total_batches} ({len(batch)} seed)...",
            )
            ideas = dataforseo.get_keyword_ideas(
                seeds=batch,
                location_code=source_ctx.location_code,
                lang=source_ctx.language,
            )
            for idea in ideas:
                norm = normalize_vietnamese_keyword(idea.keyword)
                if not norm:
                    continue
                raw_candidates.append(
                    MasterKeywordRecord(
                        keyword=idea.keyword.strip(),
                        normalized_keyword=norm,
                        source="API",
                        search_volume=int(idea.search_volume),
                        volume_value=int(idea.search_volume),
                        metric_type="MEASURED_MARKET_API",
                        confidence="HIGH",
                        keyword_difficulty=float(idea.keyword_difficulty),
                        cpc=float(idea.cpc),
                        cpc_currency="USD" if float(idea.cpc) > 0 else None,
                    )
                )
    else:
        runtime.report_progress(
            3,
            "Chưa cấu hình DataForSEO — dùng chế độ miễn phí: Google Autocomplete + GSC (+ CSV nếu có)...",
        )
        for batch_idx, start in enumerate(
            range(0, len(seeds), max(1, seed_batch_size)), start=1
        ):
            batch = seeds[start : start + seed_batch_size]
            runtime.report_progress(
                3,
                f"Đang mở rộng từ khóa Google Autocomplete lô {batch_idx}/{total_batches} ({len(batch)} seed)...",
            )
            ideas = dataforseo.get_autocomplete_ideas(
                seeds=batch,
                location_code=source_ctx.location_code,
                lang=source_ctx.language,
            )
            for idea in ideas:
                norm = normalize_vietnamese_keyword(idea.keyword)
                if not norm:
                    continue
                raw_candidates.append(
                    MasterKeywordRecord(
                        keyword=idea.keyword.strip(),
                        normalized_keyword=norm,
                        source="AUTOCOMPLETE",
                        search_volume=0,
                        volume_value=None,
                        metric_type="UNMEASURED",
                        confidence="NONE",
                        keyword_difficulty=None,
                        cpc=None,
                    )
                )

    # 2b. Optional CSV enrichment (Google Keyword Planner / Ahrefs / Semrush export)
    csv_keywords_loaded = 0
    raw_csv_path = str(dataforseo.config.get("csv_fallback_path") or "").strip()
    if raw_csv_path:
        csv_file = Path(raw_csv_path)
        if not csv_file.is_absolute():
            csv_file = runtime.settings.repo_root / csv_file
        try:
            csv_records = _load_keyword_csv_records(csv_file, default_country=source_ctx.country_code)
            csv_keywords_loaded = len(csv_records)
            if csv_records:
                runtime.report_progress(
                    3,
                    f"Đã nạp thêm {csv_keywords_loaded} từ khóa có Search Volume từ CSV Fallback.",
                )
                raw_candidates.extend(csv_records)
        except Exception as exc:
            logger.warning("Failed to parse keyword CSV fallback '%s': %s", csv_file, exc)

    # Preserve original seeds as SEED fallback (in case API/Autocomplete dropped niche seeds)
    for seed in seeds:
        norm = normalize_vietnamese_keyword(seed)
        if norm:
            raw_candidates.append(
                MasterKeywordRecord(
                    keyword=seed.strip(),
                    normalized_keyword=norm,
                    source="SEED",
                    search_volume=0,
                    volume_value=None,
                    metric_type="UNMEASURED",
                    confidence="NONE",
                    keyword_difficulty=None,
                    cpc=None,
                )
            )

    # 3. Merge real GSC queries with impressions >= min_impr (default 50)
    runtime.report_progress(3, "Tầng 1 — Đang hợp nhất truy vấn GSC, lọc loại trừ & dọn từ khóa rác...")
    gsc_query_pool = list(inventory.gsc_queries_summary)
    if not gsc_query_pool:
        for inv_url in inventory.urls:
            gsc_query_pool.extend(inv_url.top_gsc_queries)

    gsc_clicks_map: dict[str, int] = {}
    gsc_impr_map: dict[str, int] = {}
    for q_stat in gsc_query_pool:
        if q_stat.impressions < min_impr:
            continue
        norm = normalize_vietnamese_keyword(q_stat.query)
        if not norm:
            continue
        gsc_clicks_map[norm] = max(gsc_clicks_map.get(norm, 0), int(q_stat.clicks or 0))
        gsc_impr_map[norm] = max(gsc_impr_map.get(norm, 0), int(q_stat.impressions or 0))
        # Site-own GSC exposure proxy (12m impressions / 12); kept distinct from market search volume (`F18`)
        monthly_est = max(1, int(round(q_stat.impressions / 12.0)))
        raw_candidates.append(
            MasterKeywordRecord(
                keyword=q_stat.query.strip(),
                normalized_keyword=norm,
                source="GSC",
                search_volume=monthly_est,
                volume_value=None,
                gsc_exposure_monthly_proxy=monthly_est,
                metric_type="GSC_EXPOSURE_PROXY",
                confidence="MEDIUM",
                keyword_difficulty=None,
                cpc=None,
            )
        )

    # 3b. Enrich discovered keywords using project-owned Google Ads OAuth.
    # Do not replace existing market measurements or manufacture KD from ads competition.
    ads = dataforseo.google_ads_client()
    if ads.enabled:
        measured = {r.normalized_keyword for r in raw_candidates if r.volume_value is not None}
        seen_eligible: set[str] = set()
        eligible: list[str] = []
        for r in raw_candidates:
            if (
                r.normalized_keyword not in measured
                and r.normalized_keyword not in seen_eligible
                and not is_search_operator_query(r.keyword)
                and not matches_negative_scope(r.keyword, source_ctx.negative_scope)
                and (
                    r.normalized_keyword in seen_seeds
                    or not is_low_quality_keyword_noise(
                        r.keyword, allowed_short_tokens=allowed_short_tokens
                    )[0]
                )
            ):
                seen_eligible.add(r.normalized_keyword)
                eligible.append(r.keyword)
        if eligible:
            runtime.report_progress(3, f"Đang bổ sung Google Ads Search Volume cho {len(eligible)} từ khóa...")
            try:
                ads_records = ads.get_historical_metrics(eligible, source_ctx.location_code, source_ctx.language)
                raw_candidates.extend(ads_records)
                runtime.report_progress(3, f"Google Ads đã bổ sung {len(ads_records)} từ khóa có volume thị trường; KD SEO giữ trống nếu chưa có.")
            except Exception:
                # Never copy credentials or remote response bodies into job logs.
                runtime.report_progress(3, "Không lấy được volume Google Ads. Giữ dữ liệu CSV/GSC/Autocomplete; dùng nút Kiểm tra Google Ads trong Kết nối để xem hướng xử lý.", level="warning")

    # 4. Layer 1: NFC deduplication + strict negative_scope + deterministic hygiene noise filter
    total_raw = len(raw_candidates)
    filtered_negative_count = 0
    filtered_noise_norms: set[str] = set()
    merged_by_norm: dict[str, MasterKeywordRecord] = {}

    for rec in raw_candidates:
        if is_search_operator_query(rec.keyword) or matches_negative_scope(
            rec.keyword, source_ctx.negative_scope
        ):
            filtered_negative_count += 1
            continue

        # Protect approved Stage 2 seeds from heuristic noise filter; filter all other sources
        if rec.normalized_keyword not in seen_seeds:
            is_noise, _reason = is_low_quality_keyword_noise(
                rec.keyword, allowed_short_tokens=allowed_short_tokens
            )
            if is_noise:
                filtered_noise_norms.add(rec.normalized_keyword)
                continue

        existing = merged_by_norm.get(rec.normalized_keyword)
        if existing is None:
            merged_by_norm[rec.normalized_keyword] = rec
            continue

        # Merge duplicate preserving true market volume vs GSC site exposure provenance (`F18`)
        keep_new_source = (
            _SOURCE_PRIORITY[rec.source] > _SOURCE_PRIORITY[existing.source]
        )
        best_source = rec.source if keep_new_source else existing.source

        market_candidates = [
            item
            for item in (existing, rec)
            if item.metric_type in ("MEASURED_MARKET_API", "MEASURED_MARKET_CSV")
            and item.volume_value is not None
        ]
        if market_candidates:
            # Prefer positive measured volume first so API=0 never overwrites CSV>0; then prefer API over CSV
            market_candidates.sort(
                key=lambda x: (
                    1 if (x.volume_value or 0) > 0 else 0,
                    1 if x.metric_type == "MEASURED_MARKET_API" else 0,
                    x.volume_value or 0,
                ),
                reverse=True,
            )
            best_market = market_candidates[0]
            best_metric_type = best_market.metric_type
            best_volume_value = best_market.volume_value
            best_confidence = best_market.confidence
            best_metric_provider = best_market.metric_provider
        else:
            best_volume_value = None
            best_metric_provider = None
            if (
                existing.metric_type == "GSC_EXPOSURE_PROXY"
                or rec.metric_type == "GSC_EXPOSURE_PROXY"
            ):
                best_metric_type = "GSC_EXPOSURE_PROXY"
                best_confidence = "MEDIUM"
            else:
                best_metric_type = "UNMEASURED"
                best_confidence = "NONE"

        gsc_proxies = [
            p
            for p in (
                existing.gsc_exposure_monthly_proxy,
                rec.gsc_exposure_monthly_proxy,
            )
            if p is not None
        ]
        best_gsc_proxy = max(gsc_proxies) if gsc_proxies else None

        if best_volume_value is not None:
            best_volume = best_volume_value
        elif best_gsc_proxy is not None:
            best_volume = best_gsc_proxy
        else:
            best_volume = max(existing.search_volume, rec.search_volume)

        best_kd = (
            rec.keyword_difficulty
            if (keep_new_source and rec.keyword_difficulty is not None)
            or existing.keyword_difficulty is None
            else existing.keyword_difficulty
        )
        use_new_cpc = (keep_new_source and rec.cpc is not None) or existing.cpc is None
        best_cpc = rec.cpc if use_new_cpc else existing.cpc
        best_cpc_currency = (
            (rec.cpc_currency or existing.cpc_currency)
            if use_new_cpc
            else (existing.cpc_currency or rec.cpc_currency)
        )
        best_kw = rec.keyword if len(rec.keyword) >= len(existing.keyword) else existing.keyword

        merged_by_norm[rec.normalized_keyword] = MasterKeywordRecord(
            keyword=best_kw,
            normalized_keyword=rec.normalized_keyword,
            source=best_source,
            search_volume=best_volume,
            volume_value=best_volume_value,
            gsc_exposure_monthly_proxy=best_gsc_proxy,
            metric_type=best_metric_type,
            confidence=best_confidence,
            metric_provider=best_metric_provider,
            keyword_difficulty=best_kd,
            cpc=best_cpc,
            cpc_currency=best_cpc_currency,
            serp_top10_urls=existing.serp_top10_urls or rec.serp_top10_urls,
        )

    filtered_noise_count = len(filtered_noise_norms)
    deduped_records = list(merged_by_norm.values())
    seed_records = [r for r in deduped_records if r.normalized_keyword in seen_seeds]
    non_seed_records = [r for r in deduped_records if r.normalized_keyword not in seen_seeds]

    # 5. Layer 2: Topical Relevance Scoring + AI Batch Relevance Filter (on non-seed candidates)
    relevance_scores = _compute_topic_relevance_scores(non_seed_records, source_ctx, draft)
    filtered_irrelevant_count = 0

    ai_pre_cap = max(
        runtime.settings.stage3_ai_pre_cap,
        effective_max_keywords * 2,
    )
    if len(non_seed_records) > ai_pre_cap:
        non_seed_records.sort(
            key=lambda r: (
                *_demand_rank_tuple(
                    r,
                    relevance_score=relevance_scores.get(r.normalized_keyword, 0.0),
                    gsc_clicks=gsc_clicks_map.get(r.normalized_keyword, 0),
                    gsc_impressions=gsc_impr_map.get(r.normalized_keyword, 0),
                ),
                r.normalized_keyword,
            ),
            reverse=True,
        )
        trimmed = len(non_seed_records) - ai_pre_cap
        filtered_irrelevant_count += trimmed
        non_seed_records = non_seed_records[:ai_pre_cap]
        runtime.report_progress(
            3,
            f"Tầng 2 — Đã sơ lọc {trimmed} từ khóa đuôi dài/ít liên quan trước khi đưa vào AI (còn {len(non_seed_records)} ứng viên).",
        )

    if use_ai_filter and non_seed_records:
        # Sort deterministically before batching so checkpoint hashes stay stable across re-runs
        non_seed_records.sort(
            key=lambda r: (
                -(r.volume_value if r.volume_value is not None else -1),
                -r.search_volume,
                r.normalized_keyword,
            )
        )
        ai_dropped_norms = _run_ai_keyword_relevance_filter(
            runtime,
            non_seed_records,
            source_ctx=source_ctx,
            draft=draft,
            gsc_clicks_map=gsc_clicks_map,
            gsc_impr_map=gsc_impr_map,
            batch_size=effective_ai_batch_size,
        )
        if ai_dropped_norms:
            before_cnt = len(non_seed_records)
            non_seed_records = [
                r for r in non_seed_records if r.normalized_keyword not in ai_dropped_norms
            ]
            ai_removed = before_cnt - len(non_seed_records)
            filtered_irrelevant_count += ai_removed
            runtime.report_progress(
                3,
                f"Tầng 2 — AI đã lọc bỏ {ai_removed} từ khóa rác / sai chính tả / lệch chủ đề.",
            )

    # 6. Layer 3: Smart Scope Cap (keep <= stage3_max_keywords, always prioritizing approved Seeds)
    capped_count = 0
    combined_records = list(seed_records) + list(non_seed_records)
    if effective_max_keywords > 0 and len(combined_records) > effective_max_keywords:
        seed_records_sorted = sorted(
            seed_records,
            key=lambda item: (
                -(item.volume_value if item.volume_value is not None else -1),
                -item.search_volume,
                item.normalized_keyword,
            ),
        )
        if len(seed_records_sorted) >= effective_max_keywords:
            capped_count = len(combined_records) - effective_max_keywords
            combined_records = seed_records_sorted[:effective_max_keywords]
        else:
            remaining_slots = effective_max_keywords - len(seed_records_sorted)
            non_seed_ranked = sorted(
                non_seed_records,
                key=lambda r: (
                    *_demand_rank_tuple(
                        r,
                        relevance_score=relevance_scores.get(r.normalized_keyword, 0.0),
                        gsc_clicks=gsc_clicks_map.get(r.normalized_keyword, 0),
                        gsc_impressions=gsc_impr_map.get(r.normalized_keyword, 0),
                    ),
                    r.normalized_keyword,
                ),
                reverse=True,
            )
            capped_count = max(0, len(non_seed_ranked) - remaining_slots)
            combined_records = seed_records_sorted + non_seed_ranked[:remaining_slots]
        if capped_count > 0:
            runtime.report_progress(
                3,
                f"Tầng 3 — Áp giới hạn quy mô dự án {effective_max_keywords} từ khóa chất lượng nhất (cắt bỏ {capped_count} từ khóa ưu tiên thấp).",
            )

    final_keywords = sorted(
        combined_records,
        key=lambda item: (
            -(item.volume_value if item.volume_value is not None else -1),
            -item.search_volume,
            item.normalized_keyword,
        ),
    )

    measured_market_count = sum(
        1
        for k in final_keywords
        if k.metric_type in ("MEASURED_MARKET_API", "MEASURED_MARKET_CSV")
    )
    gsc_proxy_count = sum(
        1 for k in final_keywords if k.metric_type == "GSC_EXPOSURE_PROXY"
    )
    unmeasured_count = sum(
        1 for k in final_keywords if k.metric_type == "UNMEASURED"
    )

    artifact = MasterKeywordsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        total_raw=total_raw,
        filtered_negative_count=filtered_negative_count,
        filtered_noise_count=filtered_noise_count,
        filtered_irrelevant_count=filtered_irrelevant_count,
        capped_count=capped_count,
        measured_market_count=measured_market_count,
        gsc_proxy_count=gsc_proxy_count,
        unmeasured_count=unmeasured_count,
        keywords=final_keywords,
    )
    write_json_artifact(artifact, runtime.artifact_path(ARTIFACT_MASTER_KEYWORDS))
    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="strategy_stage3",
        action="strategy.stage3_keywords_completed",
        target_type="artifact",
        target_id=ARTIFACT_MASTER_KEYWORDS,
        details={
            "keyword_provider": kw_provider,
            "csv_keywords_loaded": csv_keywords_loaded,
            "seed_count": len(seeds),
            "total_raw": total_raw,
            "filtered_negative_count": filtered_negative_count,
            "filtered_noise_count": filtered_noise_count,
            "filtered_irrelevant_count": filtered_irrelevant_count,
            "capped_count": capped_count,
            "ai_filter_enabled": use_ai_filter,
            "max_keywords": effective_max_keywords,
            "final_keyword_count": len(final_keywords),
        },
    )
    return artifact
