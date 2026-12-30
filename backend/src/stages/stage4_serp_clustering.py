"""Stage 4: SERP Overlap (DataForSEO/Serper.dev) or Embedding Semantic Clustering & Batch LLM Intent/PageType."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import logging
import re
import threading
from typing import Any

import networkx as nx
from pydantic import BaseModel, Field

from src.clients.ai_router import AIRouter
from src.clients.dataforseo_client import DataForSEOConnector, SerperQuotaExhaustedError
from src.models.connectors import SERPResult
from src.models.keywords import (
    GroupDemandMetricType,
    IntentClassificationBatch,
    KeywordGroup,
    KeywordGroupsArtifact,
    MasterKeywordRecord,
    MasterKeywordsArtifact,
    PageType,
    SearchIntent,
)
from src.prompts import load_prompt_template
from src.stages.strategy_common import (
    ARTIFACT_KEYWORD_GROUPS,
    ARTIFACT_MASTER_KEYWORDS,
    StrategyRuntime,
    calibrate_similarity_threshold,
)
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import (
    build_lexical_vectors,
    cosine_similarity,
    normalize_url,
    strip_vietnamese_accents,
)

logger = logging.getLogger(__name__)


class IntentCheckpoint(BaseModel):
    """Only complete, validated batches are reusable across strategy retries."""

    project_id: str
    project_slug: str
    batches: dict[str, IntentClassificationBatch] = Field(default_factory=dict)


def _load_intent_checkpoint(runtime: StrategyRuntime) -> IntentCheckpoint:
    path = runtime.artifact_path(".stage4_intent_checkpoint.json")
    if path.exists():
        try:
            saved = read_json_artifact(IntentCheckpoint, path)
            if (saved.project_id, saved.project_slug) == (runtime.project.id, runtime.project.slug):
                return saved
        except (ValueError, OSError) as exc:
            logger.warning("Ignoring unreadable Stage 4 intent checkpoint: %s", exc)
    return IntentCheckpoint(project_id=runtime.project.id, project_slug=runtime.project.slug)


def _intent_batch_key(runtime: StrategyRuntime, system_prompt: str, user_prompt: str) -> str:
    route: dict[str, Any] = {}
    if isinstance(runtime.ai_router, AIRouter):
        router = runtime.ai_router
        route = {
            "task": router.resolve_task("stage4_intent_classifier", runtime.project.id).model_dump(mode="json"),
            "providers": {name: cfg.model_dump(mode="json") for name, cfg in router.config.providers.items()},
            "fallback": router.config.default_fallback_enabled,
            "mode": router.mode,
            "cli": router._any_cli_account_active(),
        }
    payload = {
        "version": 1, "project_id": runtime.project.id,
        "system": system_prompt, "user": user_prompt, "route": route,
        "schema": IntentClassificationBatch.model_json_schema(),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _finalize_graph_communities(
    graph: nx.Graph,
    keywords: list[MasterKeywordRecord],
    louvain_min_component_size: int = 7,
) -> list[list[MasterKeywordRecord]]:
    """Split sparse large connected components with Louvain and deterministically order clusters."""
    communities: list[list[int]] = []
    for comp in nx.connected_components(graph):
        comp_list = sorted(comp)
        if len(comp_list) >= louvain_min_component_size:
            sub = graph.subgraph(comp_list)
            # Break chaining effect on larger components using Louvain community detection
            if nx.density(sub) < 0.65:
                parts = nx.community.louvain_communities(sub, weight="weight", seed=42)
                for part in parts:
                    communities.append(sorted(part))
                continue
        communities.append(comp_list)

    clusters: list[list[MasterKeywordRecord]] = []
    for member_indices in communities:
        members = [keywords[idx] for idx in member_indices]
        members.sort(
            key=lambda r: (
                0 if r.volume_value is not None else 1,
                -(r.volume_value if r.volume_value is not None else -1),
                -r.search_volume,
                len(r.normalized_keyword),
                r.normalized_keyword,
            )
        )
        clusters.append(members)

    clusters.sort(
        key=lambda grp: (
            -sum(m.volume_value for m in grp if m.volume_value is not None),
            -sum(m.search_volume for m in grp),
            grp[0].normalized_keyword,
        )
    )
    return clusters


def cluster_keywords_by_serp_overlap(
    keywords: list[MasterKeywordRecord],
    overlap_threshold: int = 3,
    louvain_min_component_size: int = 7,
) -> list[list[MasterKeywordRecord]]:
    """Deterministic SERP Overlap Clustering using NetworkX Connected Components + Louvain."""
    if not keywords:
        return []

    graph = nx.Graph()
    url_sets: list[set[str]] = []
    for idx, rec in enumerate(keywords):
        graph.add_node(idx)
        cleaned = {normalize_url(u) for u in rec.serp_top10_urls[:10] if normalize_url(u)}
        url_sets.append(cleaned)

    n = len(keywords)
    for i in range(n):
        if not url_sets[i]:
            continue
        for j in range(i + 1, n):
            if not url_sets[j]:
                continue
            overlap = len(url_sets[i] & url_sets[j])
            if overlap >= overlap_threshold:
                graph.add_edge(i, j, weight=overlap)

    return _finalize_graph_communities(
        graph, keywords, louvain_min_component_size=louvain_min_component_size
    )


def cluster_keywords_by_embeddings(
    keywords: list[MasterKeywordRecord],
    vectors: list[list[float]],
    similarity_threshold: float = 0.82,
    louvain_min_component_size: int = 7,
) -> list[list[MasterKeywordRecord]]:
    """Semantic Embedding Clustering fallback (Option B) using NetworkX + Louvain."""
    if not keywords:
        return []

    graph = nx.Graph()
    n = len(keywords)
    for idx in range(n):
        graph.add_node(idx)

    for i in range(n):
        vec_i = vectors[i] if i < len(vectors) else []
        if not vec_i:
            continue
        for j in range(i + 1, n):
            vec_j = vectors[j] if j < len(vectors) else []
            if not vec_j:
                continue
            sim = cosine_similarity(vec_i, vec_j)
            if sim >= similarity_threshold:
                graph.add_edge(i, j, weight=sim)

    return _finalize_graph_communities(
        graph, keywords, louvain_min_component_size=louvain_min_component_size
    )


_YEAR_TOKEN_RE = re.compile(r"\b20\d{2}\b")
_NON_YEAR_ALNUM_NUM_RE = re.compile(r"\b[a-z]*\d+[a-z\d]*\b")
_CONFLICT_INTENT_GROUPS: tuple[tuple[str, ...], ...] = (
    ("la gi", "khai niem", "dinh nghia", "nguyen nhan", "dau hieu", "trieu chung"),
    ("gia bao nhieu", "bang gia", "chi phi", "bao gia"),
    ("quy trinh", "cach ", "huong dan", "luu y", "can chuan bi"),
    ("so sanh", "review", "danh gia", "top "),
)


def _canonical_kw_key(text: str) -> str:
    """Accent-folded, year-stripped, punctuation-normalized canonical key for variant detection."""
    folded = strip_vietnamese_accents(text or "")
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", folded)
    cleaned = _YEAR_TOKEN_RE.sub(" ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _non_year_number_tokens(text: str) -> set[str]:
    """Extract numeric/code tokens excluding 4-digit years (e.g. '25', 'a00', 'c03', '12')."""
    folded = strip_vietnamese_accents(text or "")
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", folded)
    tokens: set[str] = set()
    for tok in _NON_YEAR_ALNUM_NUM_RE.findall(cleaned):
        if _YEAR_TOKEN_RE.fullmatch(tok):
            continue
        tokens.add(tok)
    return tokens


def _has_conflicting_intent_modifier(kw_a: str, kw_b: str) -> bool:
    """Prevent merging singletons with clearly distinct editorial/commercial intent modifiers."""
    a = f" {strip_vietnamese_accents(kw_a)} "
    b = f" {strip_vietnamese_accents(kw_b)} "
    groups_a = {
        idx for idx, cues in enumerate(_CONFLICT_INTENT_GROUPS) if any(c in a for c in cues)
    }
    groups_b = {
        idx for idx, cues in enumerate(_CONFLICT_INTENT_GROUPS) if any(c in b for c in cues)
    }
    if not groups_a or not groups_b:
        return False
    return groups_a.isdisjoint(groups_b)


def _sort_cluster_members(members: list[MasterKeywordRecord]) -> list[MasterKeywordRecord]:
    return sorted(
        members,
        key=lambda r: (
            0 if r.volume_value is not None else 1,
            -(r.volume_value if r.volume_value is not None else -1),
            -r.search_volume,
            len(r.normalized_keyword),
            r.normalized_keyword,
        ),
    )


def _sort_clusters(clusters: list[list[MasterKeywordRecord]]) -> list[list[MasterKeywordRecord]]:
    return sorted(
        clusters,
        key=lambda grp: (
            -sum(m.volume_value for m in grp if m.volume_value is not None),
            -sum(m.search_volume for m in grp),
            grp[0].normalized_keyword,
        ),
    )


def merge_singleton_clusters_hybrid(
    clusters: list[list[MasterKeywordRecord]],
    vectors_by_norm: dict[str, list[float]],
    *,
    serp_overlap_min: int = 2,
    hybrid_sim_threshold: float = 0.84,
    strict_sim_threshold: float = 0.90,
    louvain_min_component_size: int = 7,
) -> tuple[list[list[MasterKeywordRecord]], int]:
    """Layer-2 hybrid merge for SERP singleton clusters using SERP near-overlap + semantic similarity.

    Merges a singleton into an existing multi-keyword cluster or pairs it with other singletons when:
      1. Canonical key matches (same accent-folded, year-stripped phrase, len >= 4), OR
      2. SERP overlap >= `serp_overlap_min` (default 2) AND cosine >= `hybrid_sim_threshold` (0.84), OR
      3. Cosine >= `strict_sim_threshold` (0.90), provided non-year numbers/codes match and intent modifiers do not conflict.
    """
    if len(clusters) < 2:
        return clusters, 0

    multi_clusters: list[list[MasterKeywordRecord]] = [
        list(grp) for grp in clusters if len(grp) >= 2
    ]
    singletons: list[MasterKeywordRecord] = [
        grp[0] for grp in clusters if len(grp) == 1
    ]
    if not singletons:
        return clusters, 0

    url_set_cache: dict[str, set[str]] = {}
    canon_cache: dict[str, str] = {}
    num_cache: dict[str, set[str]] = {}

    def _get_urls(rec: MasterKeywordRecord) -> set[str]:
        cached = url_set_cache.get(rec.normalized_keyword)
        if cached is None:
            cached = {normalize_url(u) for u in rec.serp_top10_urls[:10] if normalize_url(u)}
            url_set_cache[rec.normalized_keyword] = cached
        return cached

    def _get_canon(rec: MasterKeywordRecord) -> str:
        cached = canon_cache.get(rec.normalized_keyword)
        if cached is None:
            cached = _canonical_kw_key(rec.normalized_keyword)
            canon_cache[rec.normalized_keyword] = cached
        return cached

    def _get_nums(rec: MasterKeywordRecord) -> set[str]:
        cached = num_cache.get(rec.normalized_keyword)
        if cached is None:
            cached = _non_year_number_tokens(rec.normalized_keyword)
            num_cache[rec.normalized_keyword] = cached
        return cached

    def _pair_merge_score(a: MasterKeywordRecord, b: MasterKeywordRecord) -> float | None:
        ca, cb = _get_canon(a), _get_canon(b)
        if len(ca) >= 4 and ca == cb:
            return 2.0

        va = vectors_by_norm.get(a.normalized_keyword) or []
        vb = vectors_by_norm.get(b.normalized_keyword) or []
        sim = cosine_similarity(va, vb) if (va and vb) else 0.0

        ua, ub = _get_urls(a), _get_urls(b)
        overlap = len(ua & ub) if (ua and ub) else 0

        if overlap >= serp_overlap_min and sim >= hybrid_sim_threshold:
            return 1.0 + sim

        if sim >= strict_sim_threshold:
            nums_a, nums_b = _get_nums(a), _get_nums(b)
            if (nums_a or nums_b) and nums_a != nums_b:
                return None
            if _has_conflicting_intent_modifier(a.normalized_keyword, b.normalized_keyword):
                return None
            return sim

        return None

    # Pass 1: Attach singletons to the best matching existing multi-keyword cluster
    remaining_singletons: list[MasterKeywordRecord] = []
    merged_count = 0

    for s_rec in singletons:
        best_idx: int | None = None
        best_score = -1.0
        for idx, grp in enumerate(multi_clusters):
            # Compare against cluster main keyword and up to 5 top members
            for member in grp[:6]:
                score = _pair_merge_score(s_rec, member)
                if score is not None and score > best_score:
                    best_score = score
                    best_idx = idx
        if best_idx is not None:
            multi_clusters[best_idx].append(s_rec)
            merged_count += 1
        else:
            remaining_singletons.append(s_rec)

    # Pass 2: Pair remaining singletons with each other using graph + Louvain to prevent chaining
    paired_singleton_clusters: list[list[MasterKeywordRecord]] = []
    if len(remaining_singletons) >= 2:
        graph = nx.Graph()
        for i in range(len(remaining_singletons)):
            graph.add_node(i)
        for i in range(len(remaining_singletons)):
            for j in range(i + 1, len(remaining_singletons)):
                score = _pair_merge_score(remaining_singletons[i], remaining_singletons[j])
                if score is not None:
                    graph.add_edge(i, j, weight=score)
        paired_singleton_clusters = _finalize_graph_communities(
            graph,
            remaining_singletons,
            louvain_min_component_size=louvain_min_component_size,
        )
        merged_count += len(remaining_singletons) - len(paired_singleton_clusters)
    elif len(remaining_singletons) == 1:
        paired_singleton_clusters = [remaining_singletons]

    final_clusters = [_sort_cluster_members(grp) for grp in multi_clusters] + paired_singleton_clusters
    return _sort_clusters(final_clusters), merged_count


def _embed_records_with_fallback(
    runtime: StrategyRuntime,
    records: list[MasterKeywordRecord],
    *,
    embed_batch_size: int = 100,
    progress_label: str = "AI Embedding",
) -> tuple[dict[str, list[float]], bool]:
    """Compute embedding vectors keyed by normalized_keyword, falling back to lexical vectors."""
    unique_recs: list[MasterKeywordRecord] = []
    seen_norms: set[str] = set()
    for rec in records:
        if rec.normalized_keyword not in seen_norms:
            seen_norms.add(rec.normalized_keyword)
            unique_recs.append(rec)
    if not unique_recs:
        return {}, False

    texts = [r.keyword for r in unique_recs]
    vectors: list[list[float]] = []
    used_lexical = False
    try:
        total_batches = max(
            1,
            (len(texts) + max(1, embed_batch_size) - 1) // max(1, embed_batch_size),
        )
        for batch_idx, start in enumerate(
            range(0, len(texts), max(1, embed_batch_size)), start=1
        ):
            batch_texts = texts[start : start + embed_batch_size]
            runtime.report_progress(
                4,
                f"Đang tính {progress_label} lô {batch_idx}/{total_batches} ({len(batch_texts)} từ khóa)...",
            )
            batch_vecs = runtime.ai_router.embed_texts(
                batch_texts,
                project_id=runtime.project.id,
                job_id=runtime.job_id,
            )
            vectors.extend(batch_vecs)
        if len(vectors) != len(unique_recs):
            raise ValueError(f"Expected {len(unique_recs)} embeddings, got {len(vectors)}")
    except Exception as exc:
        logger.warning(
            "AI embedding failed during Stage 4 (%s); falling back to lexical vectors.",
            exc,
        )
        runtime.report_progress(
            4,
            f"AI Embedding gặp lỗi ({exc}) — dùng vector từ vựng (lexical) dự phòng để gom nhóm...",
            level="warning",
        )
        vectors = build_lexical_vectors(texts)
        used_lexical = True

    return {
        rec.normalized_keyword: vec for rec, vec in zip(unique_recs, vectors)
    }, used_lexical


def _heuristic_intent_and_page_type(
    main_keyword: str, serp_titles: list[str]
) -> tuple[SearchIntent, PageType]:
    """Deterministic fallback intent/page_type classifier from Vietnamese/English keyword & SERP signals."""
    text = strip_vietnamese_accents(f"{main_keyword} {' '.join(serp_titles[:3])}")
    kw_ascii = strip_vietnamese_accents(main_keyword)

    if any(tok in kw_ascii for tok in ("tinh toan", "cong cu", "calculator", "tool", "uoc tinh")):
        return "INFORMATIONAL", "TOOL_CALCULATOR"
    if any(tok in kw_ascii for tok in ("dat lich", "dang ky", "mua ngay", "lien he", "booking")):
        return "TRANSACTIONAL", "SERVICE_PRODUCT_PAGE"
    if any(tok in kw_ascii for tok in ("so sanh", "top ", "review", "danh gia", "nen chon")):
        return "COMMERCIAL", "COMPARISON"
    if any(tok in kw_ascii for tok in ("bang gia", "chi phi", "gia bao nhieu", "uy tin", "dich vu", "goi ")):
        return "COMMERCIAL", "SERVICE_PRODUCT_PAGE"
    if any(tok in kw_ascii for tok in ("danh muc", "san pham", "cac loai")):
        return "COMMERCIAL", "CATEGORY_PAGE"
    if any(tok in text for tok in ("bang gia", "bao gia", "dich vu")) and not any(
        tok in kw_ascii for tok in ("la gi", "huong dan", "kien thuc", "kinh nghiem", "quy trinh")
    ):
        return "COMMERCIAL", "SERVICE_PRODUCT_PAGE"
    return "INFORMATIONAL", "BLOG_GUIDE"


def _cluster_via_embeddings(
    runtime: StrategyRuntime,
    records: list[MasterKeywordRecord],
    *,
    sim_threshold: float,
    embed_batch_size: int = 100,
) -> tuple[list[list[MasterKeywordRecord]], bool]:
    """Cluster keywords via AI embeddings with deterministic lexical vector fallback."""
    if not records:
        return [], False
    all_kw_strings = [rec.keyword for rec in records]
    vectors: list[list[float]] = []
    used_lexical = False
    try:
        total_embed_batches = max(
            1,
            (len(all_kw_strings) + max(1, embed_batch_size) - 1)
            // max(1, embed_batch_size),
        )
        for batch_idx, start in enumerate(
            range(0, len(all_kw_strings), max(1, embed_batch_size)), start=1
        ):
            batch_texts = all_kw_strings[start : start + embed_batch_size]
            runtime.report_progress(
                4,
                f"Đang tính AI Embedding lô {batch_idx}/{total_embed_batches} ({len(batch_texts)} từ khóa)...",
            )
            batch_vecs = runtime.ai_router.embed_texts(
                batch_texts,
                project_id=runtime.project.id,
                job_id=runtime.job_id,
            )
            vectors.extend(batch_vecs)
    except Exception as exc:
        logger.warning(
            "AI embedding failed during Stage 4 fallback (%s); falling back to lexical vectors.",
            exc,
        )
        runtime.report_progress(
            4,
            f"AI Embedding gặp lỗi ({exc}) — dùng vector từ vựng (lexical) dự phòng để gom nhóm...",
            level="warning",
        )
        vectors = build_lexical_vectors(all_kw_strings)
        used_lexical = True

    effective_sim_threshold = (
        sim_threshold
        if used_lexical
        else calibrate_similarity_threshold(
            sim_threshold,
            getattr(runtime.ai_router, "last_embedding_meta", None),
            openai_delta=0.12,
        )
    )
    clustered = cluster_keywords_by_embeddings(
        records,
        vectors,
        similarity_threshold=effective_sim_threshold,
    )
    return clustered, used_lexical


def run_stage4_serp_clustering(
    runtime: StrategyRuntime,
    *,
    overlap_threshold: int | None = None,
    similarity_threshold: float | None = None,
    serp_batch_size: int = 50,
    embed_batch_size: int = 100,
    llm_batch_size: int = 40,
    llm_concurrency: int = 1,
) -> KeywordGroupsArtifact:
    """Execute Stage 4 (SERP Overlap via DataForSEO/Serper OR Option B Embedding Clustering -> Batch LLM Intent)."""
    source_ctx = runtime.load_source_context()
    master_artifact = read_json_artifact(
        MasterKeywordsArtifact, runtime.artifact_path(ARTIFACT_MASTER_KEYWORDS)
    )
    threshold = (
        overlap_threshold
        if overlap_threshold is not None
        else runtime.settings.serp_overlap_threshold
    )
    sim_threshold = (
        similarity_threshold
        if similarity_threshold is not None
        else runtime.settings.semantic_cluster_similarity_threshold
    )

    dataforseo: Any = runtime.connector_factory.create(
        "dataforseo", project_slug_or_id=runtime.project.id
    )
    assert isinstance(dataforseo, DataForSEOConnector)

    serp_provider = dataforseo.active_serp_provider()
    serp_by_kw: dict[str, SERPResult] = {}
    updated_records: list[MasterKeywordRecord] = list(master_artifact.keywords)
    clustering_method = "serp_overlap"

    if serp_provider in ("mcp", "dataforseo", "serper"):
        provider_label = {
            "mcp": "MCP",
            "dataforseo": "DataForSEO",
            "serper": "Serper.dev",
        }[serp_provider]
        # 1. Fetch Top 10 SERP URLs (cached) and store normalized URLs on MasterKeywordRecord
        all_kw_strings = [rec.keyword for rec in master_artifact.keywords]
        total_serp_batches = max(
            1, (len(all_kw_strings) + max(1, serp_batch_size) - 1) // max(1, serp_batch_size)
        )
        serp_quota_exhausted = False
        for batch_idx, start in enumerate(
            range(0, len(all_kw_strings), max(1, serp_batch_size)), start=1
        ):
            batch_kws = all_kw_strings[start : start + serp_batch_size]
            runtime.report_progress(
                4,
                f"Đang lấy SERP Top 10 ({provider_label}) lô {batch_idx}/{total_serp_batches} ({len(batch_kws)} từ khóa)...",
            )
            try:
                fetched = dataforseo.get_serp_top10(
                    keywords=batch_kws,
                    location_code=source_ctx.location_code,
                    lang=source_ctx.language,
                )
                serp_by_kw.update(fetched)
            except SerperQuotaExhaustedError as exc:
                serp_by_kw.update(exc.partial_results)
                serp_quota_exhausted = True
                runtime.report_progress(
                    4,
                    f"{provider_label} đã hết hạn mức credit ở lô {batch_idx}/{total_serp_batches} — dừng gọi SERP và tự động gom nhóm phần từ khóa còn lại bằng Embedding để tránh sinh nhóm đơn lẻ.",
                    level="warning",
                )
                break

        updated_records = []
        for rec in master_artifact.keywords:
            serp = serp_by_kw.get(rec.keyword) or serp_by_kw.get(rec.keyword.strip())
            top10_urls: list[str] = []
            if serp is not None:
                for item in serp.organic_results[:10]:
                    norm_u = normalize_url(item.url)
                    if norm_u and norm_u not in top10_urls:
                        top10_urls.append(norm_u)
            updated_records.append(rec.model_copy(update={"serp_top10_urls": top10_urls}))

        # Persist enriched serp_top10_urls back to 03_master_keywords.json (per spec Section 4.4)
        master_artifact = master_artifact.model_copy(update={"keywords": updated_records})
        write_json_artifact(master_artifact, runtime.artifact_path(ARTIFACT_MASTER_KEYWORDS))

        # 2. Deterministic SERP Overlap Clustering + Hybrid Embedding Fallback for SERP-less keywords
        records_with_serp = [r for r in updated_records if r.serp_top10_urls]
        records_without_serp = [r for r in updated_records if not r.serp_top10_urls]

        if len(records_without_serp) >= 2:
            runtime.report_progress(
                4,
                f"Đang gom nhóm lai: {len(records_with_serp)} từ khóa theo SERP {provider_label} (ngưỡng >= {threshold} URL) + {len(records_without_serp)} từ khóa thiếu SERP bằng AI Embedding...",
                level="warning" if serp_quota_exhausted else "info",
            )
            serp_clusters = cluster_keywords_by_serp_overlap(
                records_with_serp, overlap_threshold=threshold
            )
            fallback_clusters, used_lexical = _cluster_via_embeddings(
                runtime,
                records_without_serp,
                sim_threshold=sim_threshold,
                embed_batch_size=embed_batch_size,
            )
            clustered_members = serp_clusters + fallback_clusters
            clustered_members.sort(
                key=lambda grp: (
                    -sum(m.volume_value for m in grp if m.volume_value is not None),
                    -sum(m.search_volume for m in grp),
                    grp[0].normalized_keyword,
                )
            )
            fallback_suffix = "lexical" if used_lexical else "embedding"
            clustering_method = f"serp_overlap_{serp_provider}_hybrid_{fallback_suffix}"
        else:
            runtime.report_progress(
                4,
                f"Đang gom nhóm {len(updated_records)} từ khóa theo trùng lặp SERP {provider_label} (ngưỡng >= {threshold} URL)...",
            )
            clustered_members = cluster_keywords_by_serp_overlap(
                updated_records, overlap_threshold=threshold
            )
            clustering_method = f"serp_overlap_{serp_provider}"

        # 2b. Layer-2 Hybrid Singleton Merge (collapse near-duplicate / 2-URL-overlap singletons)
        singletons_before_merge = sum(1 for grp in clustered_members if len(grp) == 1)
        singletons_merged_count = 0
        if (
            getattr(runtime.settings, "stage4_singleton_merge_enabled", True)
            and singletons_before_merge >= 1
            and len(clustered_members) >= 2
        ):
            # Embed only singleton records + up to top 6 representatives per multi-keyword cluster
            records_to_embed: list[MasterKeywordRecord] = []
            for grp in clustered_members:
                records_to_embed.extend(grp[:6] if len(grp) >= 2 else grp)
            vectors_by_norm, _used_lex = _embed_records_with_fallback(
                runtime,
                records_to_embed,
                embed_batch_size=embed_batch_size,
                progress_label="AI Embedding (gom tầng 2 cho nhóm 1 từ khóa)",
            )
            stage4_emb_meta = (
                None if _used_lex else getattr(runtime.ai_router, "last_embedding_meta", None)
            )
            eff_hybrid_sim = calibrate_similarity_threshold(
                getattr(runtime.settings, "stage4_singleton_hybrid_similarity", 0.84),
                stage4_emb_meta,
                openai_delta=0.12,
            )
            eff_strict_sim = calibrate_similarity_threshold(
                getattr(runtime.settings, "stage4_singleton_strict_similarity", 0.90),
                stage4_emb_meta,
                openai_delta=0.10,
            )
            clustered_members, singletons_merged_count = merge_singleton_clusters_hybrid(
                clustered_members,
                vectors_by_norm,
                serp_overlap_min=max(1, threshold - 1),
                hybrid_sim_threshold=eff_hybrid_sim,
                strict_sim_threshold=eff_strict_sim,
            )
            if singletons_merged_count > 0:
                singletons_after_merge = sum(1 for grp in clustered_members if len(grp) == 1)
                runtime.report_progress(
                    4,
                    f"Gom tầng 2 (SERP + Embedding) đã gộp {singletons_merged_count} nhóm 1 từ khóa bị tách vụn (còn {singletons_after_merge} nhóm đơn lẻ / {len(clustered_members)} tổng nhóm).",
                )
    else:
        singletons_before_merge = 0
        singletons_merged_count = 0
        # Option B: No DataForSEO / Serper.dev configured -> AI Embedding Semantic Clustering (0 SERP cost)
        runtime.report_progress(
            4,
            f"Chưa cấu hình DataForSEO / Serper.dev — chuyển sang Phương án B: gom nhóm bằng AI Embedding ({len(updated_records)} từ khóa, ngưỡng >= {sim_threshold:.2f})...",
        )
        clustered_members, used_lexical = _cluster_via_embeddings(
            runtime,
            updated_records,
            sim_threshold=sim_threshold,
            embed_batch_size=embed_batch_size,
        )
        clustering_method = "lexical_semantic" if used_lexical else "embedding_semantic"

    # 3. Build KeywordGroups with deterministic Main Keyword selection
    draft_groups: list[KeywordGroup] = []
    serp_snippets_by_gid: dict[str, list[dict[str, str]]] = {}
    for idx, members in enumerate(clustered_members, start=1):
        gid = f"grp_{idx:03d}"
        main_rec = members[0]
        secondary = [m.keyword for m in members[1:]]
        measured_members = [m for m in members if m.volume_value is not None]
        gsc_members = [m for m in members if m.gsc_exposure_monthly_proxy is not None]
        measured_ratio = round(len(measured_members) / max(1, len(members)), 4)
        measured_market_vol = (
            sum(m.volume_value for m in measured_members if m.volume_value is not None)
            if measured_members
            else None
        )
        gsc_proxy_vol = (
            sum(
                m.gsc_exposure_monthly_proxy
                for m in gsc_members
                if m.gsc_exposure_monthly_proxy is not None
            )
            if gsc_members
            else None
        )
        # Never sum incompatible units (market volume + site GSC exposure proxy) into total_search_volume
        if measured_market_vol is not None:
            total_vol = measured_market_vol
        elif gsc_proxy_vol is not None:
            total_vol = gsc_proxy_vol
        else:
            total_vol = sum(m.search_volume for m in members)

        if measured_members and len(measured_members) == len(members):
            demand_type: GroupDemandMetricType = "MEASURED_MARKET"
        elif measured_members and gsc_members:
            demand_type = "MIXED_MARKET_AND_GSC"
        elif measured_members:
            demand_type = "MEASURED_MARKET"
        elif gsc_members:
            demand_type = "GSC_PROXY_ONLY"
        else:
            demand_type = "UNMEASURED"

        kds = [m.keyword_difficulty for m in members if m.keyword_difficulty is not None]
        avg_kd = round(sum(kds) / len(kds), 1) if kds else None
        # Aggregate CPC strictly within a single currency so VND and USD are never averaged together
        cpc_by_currency: dict[str, list[float]] = {}
        for m in members:
            if m.cpc is not None and m.cpc > 0:
                cur = (m.cpc_currency or "").strip().upper()
                if not cur:
                    cur = "VND" if (source_ctx.country_code.upper() == "VN" and m.cpc >= 50) else "USD"
                cpc_by_currency.setdefault(cur, []).append(float(m.cpc))
        if cpc_by_currency:
            preferred_cur = "VND" if source_ctx.country_code.upper() == "VN" else "USD"
            cpc_currency = max(
                cpc_by_currency.keys(),
                key=lambda c: (len(cpc_by_currency[c]), 1 if c == preferred_cur else 0, c),
            )
            chosen_cpcs = cpc_by_currency[cpc_currency]
            avg_cpc = round(sum(chosen_cpcs) / len(chosen_cpcs), 2)
        else:
            avg_cpc = None
            cpc_currency = None

        serp = serp_by_kw.get(main_rec.keyword) or serp_by_kw.get(main_rec.keyword.strip())
        top5_snippets = (
            [
                {"position": str(it.position), "title": it.title, "url": normalize_url(it.url)}
                for it in serp.organic_results[:5]
            ]
            if serp
            else []
        )
        serp_snippets_by_gid[gid] = top5_snippets

        draft_groups.append(
            KeywordGroup(
                group_id=gid,
                main_keyword=main_rec.keyword,
                secondary_keywords=secondary,
                total_search_volume=total_vol,
                measured_market_volume=measured_market_vol,
                gsc_exposure_proxy_volume=gsc_proxy_vol,
                demand_metric_type=demand_type,
                measured_keyword_ratio=measured_ratio,
                avg_kd=avg_kd,
                avg_cpc=avg_cpc,
                cpc_currency=cpc_currency,
                representative_serp_urls=list(main_rec.serp_top10_urls[:10]),
                grouping_method=clustering_method,
            )
        )

    # 4. Classify Intent & Page Type in compact char-budgeted batches with checkpointing
    system_prompt, user_template = load_prompt_template("stage4_intent_classifier.txt")
    classified_map: dict[str, tuple[SearchIntent, PageType]] = {}
    checkpoint = _load_intent_checkpoint(runtime)
    checkpoint_lock = threading.Lock()

    def _build_group_payload(g: KeywordGroup) -> dict[str, Any]:
        snippets = [
            {
                "pos": s["position"],
                "title": (s["title"] or "")[:120],
                "url": (s["url"] or "")[:150],
            }
            for s in serp_snippets_by_gid.get(g.group_id, [])[:5]
        ]
        item: dict[str, Any] = {
            "group_id": g.group_id,
            "main_keyword": g.main_keyword,
            "secondary_keywords": g.secondary_keywords[:5],
            "top5_serp": snippets,
        }
        if g.avg_cpc is not None:
            item["avg_cpc"] = g.avg_cpc
            item["cpc_currency"] = g.cpc_currency
        return item

    max_prompt_chars = getattr(runtime.settings, "max_ai_prompt_chars", 60000)
    payload_char_budget = max(
        8000,
        int(max_prompt_chars * 0.72) - len(system_prompt) - len(user_template),
    )
    max_per_batch = max(1, int(llm_batch_size))

    batches: list[tuple[int, list[KeywordGroup]]] = []
    cur_batch: list[KeywordGroup] = []
    cur_chars = 2  # "[]"
    for g in draft_groups:
        entry_len = len(json.dumps(_build_group_payload(g), ensure_ascii=False, separators=(",", ":"))) + 1
        if cur_batch and (len(cur_batch) >= max_per_batch or cur_chars + entry_len > payload_char_budget):
            batches.append((len(batches) + 1, cur_batch))
            cur_batch = []
            cur_chars = 2
        cur_batch.append(g)
        cur_chars += entry_len
    if cur_batch:
        batches.append((len(batches) + 1, cur_batch))
    total_llm_batches = max(1, len(batches))

    def _classify_batch(item: tuple[int, list[KeywordGroup]]) -> tuple[int, list[Any]]:
        batch_idx, batch = item
        payload = [_build_group_payload(g) for g in batch]
        user_prompt = user_template.format(
            batch_size=len(batch),
            language=source_ctx.language,
            groups_payload=json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        )
        batch_key = _intent_batch_key(runtime, system_prompt, user_prompt)
        expected_ids = {g.group_id for g in batch}
        with checkpoint_lock:
            llm_res = checkpoint.batches.get(batch_key)
        if llm_res is not None and (
            {it.group_id for it in llm_res.items} != expected_ids
            or len(llm_res.items) != len(batch)
        ):
            llm_res = None

        if llm_res is None:
            with checkpoint_lock:
                runtime.report_progress(
                    4,
                    f"Đang gọi AI phân loại Intent & Page Type lô {batch_idx}/{total_llm_batches} ({len(batch)} nhóm)...",
                )
            llm_res, _usage = runtime.ai_router.call_structured_with_usage(
                task_name="stage4_intent_classifier",
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=IntentClassificationBatch,
                project_id=runtime.project.id,
                job_id=runtime.job_id,
            )
            if (
                {it.group_id for it in llm_res.items} == expected_ids
                and len(llm_res.items) == len(batch)
            ):
                with checkpoint_lock:
                    checkpoint.batches[batch_key] = llm_res
                    write_json_artifact(
                        checkpoint, runtime.artifact_path(".stage4_intent_checkpoint.json")
                    )
        else:
            with checkpoint_lock:
                runtime.report_progress(
                    4,
                    f"Dùng kết quả Intent & Page Type đã lưu lô {batch_idx}/{total_llm_batches} ({len(batch)} nhóm).",
                )
        return batch_idx, list(llm_res.items)

    workers = max(1, min(int(llm_concurrency), len(batches) or 1))
    if workers == 1 or len(batches) <= 1:
        for b in batches:
            _, items = _classify_batch(b)
            for it in items:
                classified_map[it.group_id] = (it.search_intent, it.page_type)
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(_classify_batch, b) for b in batches]
            for fut in as_completed(futures):
                _, items = fut.result()
                for it in items:
                    classified_map[it.group_id] = (it.search_intent, it.page_type)

    final_groups: list[KeywordGroup] = []
    for g in draft_groups:
        if g.group_id in classified_map:
            intent, page_type = classified_map[g.group_id]
        else:
            titles = [s["title"] for s in serp_snippets_by_gid.get(g.group_id, [])]
            intent, page_type = _heuristic_intent_and_page_type(g.main_keyword, titles)
        final_groups.append(
            g.model_copy(update={"search_intent": intent, "page_type": page_type})
        )

    artifact = KeywordGroupsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        serp_overlap_threshold=threshold,
        clustering_method=clustering_method,
        groups=final_groups,
    )
    write_json_artifact(artifact, runtime.artifact_path(ARTIFACT_KEYWORD_GROUPS))
    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="strategy_stage4",
        action="strategy.stage4_serp_clustering_completed",
        target_type="artifact",
        target_id=ARTIFACT_KEYWORD_GROUPS,
        details={
            "input_keywords": len(updated_records),
            "keyword_groups": len(final_groups),
            "serp_overlap_threshold": threshold,
            "clustering_method": clustering_method,
            "serp_provider": serp_provider,
            "singletons_before_merge": singletons_before_merge,
            "singletons_merged_count": singletons_merged_count,
            "singletons_after_merge": sum(1 for g in final_groups if not g.secondary_keywords),
        },
    )
    return artifact
