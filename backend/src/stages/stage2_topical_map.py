"""Stage 2: Top-Down Semantic Topical Map Draft via AIRouter (`stage2_topical_map`) + Checkpoint 1."""

from __future__ import annotations

from src.models.context import SourceContext
from src.models.inventory import InventoryArtifact
from src.models.topical_map import (
    TopicalCluster,
    TopicalMapDraft,
    TopicalMapLLMResponse,
)
from src.prompts import load_prompt_template
from src.stages.strategy_common import (
    ARTIFACT_INVENTORY,
    ARTIFACT_TOPICAL_MAP_DRAFT,
    StrategyRuntime,
)
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import (
    cosine_similarity,
    matches_negative_scope,
    normalize_vietnamese_keyword,
    slugify,
)
from src.core.strategy_reconciliation import topic_score
from urllib.parse import urlsplit


def _dedupe_phrases(items: list[str]) -> list[str]:
    """Deduplicate phrases case/accent-whitespace insensitively while keeping first spelling."""
    seen: set[str] = set()
    out: list[str] = []
    for raw in items:
        s = raw.strip()
        if not s:
            continue
        key = normalize_vietnamese_keyword(s)
        if key and key not in seen:
            seen.add(key)
            out.append(s)
    return out


def _merge_cluster_into(target: TopicalCluster, incoming: TopicalCluster) -> None:
    target.seed_keywords = _dedupe_phrases(target.seed_keywords + incoming.seed_keywords)
    target.planned_subtopics = _dedupe_phrases(
        target.planned_subtopics + incoming.planned_subtopics
    )


def _merge_duplicate_clusters(
    clusters: list[TopicalCluster],
    *,
    runtime: StrategyRuntime | None = None,
    lexical_threshold: float = 0.72,
    embedding_threshold: float = 0.85,
) -> list[TopicalCluster]:
    """Merge duplicate clusters across Stage 2 batches so `_2`, `_3` copies are never emitted."""
    merged: list[TopicalCluster] = []
    cross_section_lexical_threshold = max(lexical_threshold, 0.85)
    for cluster in clusters:
        norm_cid = slugify(cluster.cluster_id or cluster.cluster_name).replace("-", "_")
        label = cluster.pillar_topic or cluster.cluster_name
        existing = next(
            (
                c
                for c in merged
                if (
                    slugify(c.cluster_id or c.cluster_name).replace("-", "_") == norm_cid
                    or (
                        c.section == cluster.section
                        and (
                            topic_score(c.pillar_topic or c.cluster_name, label) >= lexical_threshold
                            or topic_score(c.cluster_name, cluster.cluster_name) >= lexical_threshold
                        )
                    )
                    or topic_score(c.pillar_topic or c.cluster_name, label) >= cross_section_lexical_threshold
                    or topic_score(c.cluster_name, cluster.cluster_name) >= cross_section_lexical_threshold
                )
            ),
            None,
        )
        if existing is not None:
            _merge_cluster_into(existing, cluster)
        else:
            copied = cluster.model_copy(deep=True)
            if norm_cid and norm_cid != "untitled":
                copied.cluster_id = norm_cid
            merged.append(copied)

    # Optional semantic dedupe using embeddings if live AIRouter is available
    if len(merged) >= 2 and runtime is not None and hasattr(runtime.ai_router, "embed_texts"):
        try:
            texts = [f"{c.cluster_name} {c.pillar_topic}" for c in merged]
            vecs = runtime.ai_router.embed_texts(
                texts, project_id=runtime.project.id, job_id=runtime.job_id
            )
            if isinstance(vecs, list) and len(vecs) == len(merged) and all(
                isinstance(v, list) and v for v in vecs
            ):
                final: list[TopicalCluster] = []
                final_vecs: list[list[float]] = []
                cross_section_emb_threshold = max(embedding_threshold + 0.05, 0.90)
                for cl, vec in zip(merged, vecs):
                    dup_idx = next(
                        (
                            i
                            for i, (fc, fvec) in enumerate(zip(final, final_vecs))
                            if (
                                fc.section == cl.section
                                and cosine_similarity(vec, fvec) >= embedding_threshold
                            )
                            or cosine_similarity(vec, fvec) >= cross_section_emb_threshold
                        ),
                        None,
                    )
                    if dup_idx is not None:
                        _merge_cluster_into(final[dup_idx], cl)
                    else:
                        final.append(cl)
                        final_vecs.append(vec)
                merged = final
        except Exception:
            # Keep lexical-merged clusters if embeddings are unavailable
            pass

    return merged


def _sanitize_clusters(
    clusters: list[TopicalCluster], negative_scope: list[str]
) -> list[TopicalCluster]:
    """Ensure unique cluster_ids and strip any negative_scope items."""
    seen_ids: set[str] = set()
    cleaned: list[TopicalCluster] = []
    for idx, cl in enumerate(clusters, start=1):
        base_id = slugify(cl.cluster_id or cl.cluster_name).replace("-", "_")
        if not base_id or base_id == "untitled":
            base_id = f"cluster_{idx:02d}"
        cid = base_id
        suffix = 2
        while cid in seen_ids:
            cid = f"{base_id}_{suffix}"
            suffix += 1
        seen_ids.add(cid)

        seeds = list(
            dict.fromkeys(
                s.strip()
                for s in cl.seed_keywords
                if s.strip() and not matches_negative_scope(s, negative_scope)
            )
        )
        subtopics = list(
            dict.fromkeys(
                s.strip()
                for s in cl.planned_subtopics
                if s.strip() and not matches_negative_scope(s, negative_scope)
            )
        )
        cleaned.append(
            cl.model_copy(
                update={
                    "cluster_id": cid,
                    "seed_keywords": seeds,
                    "planned_subtopics": subtopics,
                }
            )
        )
    return cleaned


def run_stage2_topical_map(runtime: StrategyRuntime) -> TopicalMapDraft:
    """Execute Stage 2 via AIRouter (`stage2_topical_map`) and save Checkpoint 1 draft."""
    source_ctx = runtime.load_source_context()
    inventory_path = runtime.artifact_path(ARTIFACT_INVENTORY)
    inventory = (
        read_json_artifact(InventoryArtifact, inventory_path)
        if inventory_path.exists()
        else InventoryArtifact(
            project_id=runtime.project.id,
            project_slug=runtime.project.slug,
            domain=source_ctx.domain,
        )
    )

    live_urls = [u for u in inventory.urls if u.is_indexable_live]
    site_lines = [
        f"- {urlsplit(u.url).path} | title={u.title or u.h1 or u.slug}"
        for u in live_urls
    ]
    comp_lines = [
        f"- {c.domain}: {', '.join(c.slugs[:15])}" for c in inventory.competitors[:5]
    ]

    system_prompt, user_template = load_prompt_template("stage2_topical_map.txt")
    task_cfg = runtime.ai_router.resolve_task("stage2_topical_map", project_id=runtime.project.id)
    runtime.report_progress(
        2,
        f"Đang gọi AI ({task_cfg.provider}/{task_cfg.model}) dựng khung Topical Map từ {len(live_urls)} URL sống...",
    )
    user_prompt = user_template.format(
        business_name=source_ctx.business_name or runtime.project.name,
        domain=source_ctx.domain,
        language=source_ctx.language,
        country_code=source_ctx.country_code,
        location_code=source_ctx.location_code,
        business_description=source_ctx.business_description,
        core_products_services=", ".join(source_ctx.core_products_services) or "Chưa khai báo",
        target_audience=source_ctx.target_audience or "Khách hàng mục tiêu trên Google Search",
        usp_and_proofs="; ".join(source_ctx.usp_and_proofs) or "Chưa khai báo",
        negative_scope=", ".join(source_ctx.negative_scope) or "Không có",
        site_inventory_summary="\n".join(site_lines) or "(Website mới chưa có URL)",
        competitor_summary="\n".join(comp_lines) or "(Chưa có dữ liệu đối thủ)",
    )

    batches: list[list[str]] = [[]]
    for line in site_lines:
        if batches[-1] and sum(len(s) + 1 for s in batches[-1]) + len(line) > 18000:
            batches.append([])
        batches[-1].append(line)

    all_clusters: list[TopicalCluster] = []
    responses: list[TopicalMapLLMResponse] = []
    usage = None
    for idx, lines in enumerate(batches, 1):
        batch_prompt = user_prompt.replace(
            "\n".join(site_lines) or "(Website mới chưa có URL)",
            "\n".join(lines) or "(Website mới chưa có URL)",
        )
        if idx > 1 and all_clusters:
            # Phase 2B: lock the canonical cluster skeleton from Phase 2A to prevent duplicate `_2`/`_3` clusters
            locked_summary = "\n".join(
                f"- {c.cluster_id} [{c.section}] ({c.pillar_type}): {c.cluster_name} | pillar={c.pillar_topic}"
                for c in all_clusters
            )
            batch_prompt += (
                "\n\n### RÀNG BUỘC PHA 2B (KHÔNG TẠO CỤM TRÙNG LẶP)\n"
                "Khung Topical Map chính đã được chốt ở Pha 2A gồm các cụm sau:\n"
                f"{locked_summary}\n\n"
                "Với lô URL này, CHỈ trả về các cụm cần bổ sung `seed_keywords` và `planned_subtopics` "
                "bằng cách GIỮ NGUYÊN đúng `cluster_id` đã có ở trên. TUYỆT ĐỐI KHÔNG tự sinh cụm mới "
                "trùng chủ đề với cụm đã có (chỉ thêm cụm mới nếu có mảng dịch vụ hoàn toàn khác biệt)."
            )
            runtime.report_progress(
                2,
                f"Pha 2B: bổ sung subtopic từ lô {idx}/{len(batches)} vào {len(all_clusters)} cụm đã chốt...",
            )
        else:
            runtime.report_progress(
                2,
                f"Pha 2A: dựng khung topical map từ lô {idx}/{len(batches)} ({len(live_urls)} URL sống)...",
            )

        response, usage = runtime.ai_router.call_structured_with_usage(
            task_name="stage2_topical_map",
            system_prompt=system_prompt,
            user_prompt=batch_prompt,
            response_model=TopicalMapLLMResponse,
            project_id=runtime.project.id,
            job_id=runtime.job_id,
        )
        responses.append(response)
        all_clusters = _merge_duplicate_clusters(
            all_clusters + list(response.clusters),
            runtime=runtime if idx == len(batches) else None,
        )

    llm_response = responses[0]
    cleaned_clusters = _sanitize_clusters(all_clusters, source_ctx.negative_scope)

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain=source_ctx.domain,
        central_entity=llm_response.central_entity,
        central_search_intent=llm_response.central_search_intent,
        clusters=cleaned_clusters,
        checkpoint_approved=False,
    )
    write_json_artifact(draft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT))
    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="strategy_stage2",
        action="strategy.checkpoint_1_reached",
        target_type="artifact",
        target_id=ARTIFACT_TOPICAL_MAP_DRAFT,
        details={
            "central_entity": draft.central_entity,
            "cluster_count": len(draft.clusters),
            "provider": usage.provider,
            "model": usage.model,
        },
    )
    return draft
