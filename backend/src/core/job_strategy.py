"""Resolve a one-keyword job against the site's strategy before any writing starts."""
from __future__ import annotations
import hashlib
from pathlib import Path
from src.core.strategy_reconciliation import (
    checked_artifact, load_context, same_site, structural, url_topic, topic_score, tokens,
    closest_cluster, build_url_coverage, save_roadmap, COVERAGE_FILE, canonical_topic,
)
from src.models.keywords import KeywordGroupsArtifact, KeywordGroup, MasterKeywordsArtifact, MasterKeywordRecord
from src.models.roadmap import RoadmapNode, InternalLinkOut, TopicalMapMergedArtifact
from src.models.strategy_alignment import JobStrategyPlan, AlignmentCandidate
from src.utils.exporters import write_json_artifact
from src.utils.text_norm import normalize_url, matches_negative_scope, normalize_vietnamese_keyword
from src.utils.url_structure import load_project_url_structure


def plan_keyword_job(ws: Path, project_id: str, domain: str, *, main_keyword: str = "",
        action_tag: str = "NEW", target_url: str | None = None, cannibal_urls: list[str] | None = None,
        cluster_id: str | None = None, differentiation_reason: str = "") -> JobStrategyPlan:
    requested = "NEW" if action_tag == "NEW_COMPETITOR_GAP" else action_tag
    plan = JobStrategyPlan(project_id=project_id, requested_action=requested)
    try:
        ctx, inv, draft, roadmap = load_context(ws, project_id, domain, required=True)
    except (ValueError, OSError) as exc:
        plan.messages.append(str(exc))
        return plan
    plan.inventory_generated_at, plan.roadmap_generated_at = inv.generated_at, roadmap.generated_at
    kw = main_keyword.strip()
    live = {normalize_url(u.url): u for u in inv.urls if u.is_indexable_live and same_site(u.url, domain)}
    eligible = {k: u for k, u in live.items() if not structural(u) and not matches_negative_scope(
        f"{u.title or ''} {u.h1 or ''} {u.slug.replace('-', ' ')}", ctx.negative_scope)}
    target = normalize_url(target_url or "")
    if target_url and not same_site(target_url, domain):
        plan.messages.append("URL đích phải thuộc website của dự án.")
        return plan
    if not kw and target in live:
        kw = url_topic(live[target])
    if not kw or not tokens(kw):
        plan.messages.append("Nhập từ khóa chính hoặc chọn URL hiện hữu có tiêu đề.")
        return plan
    if matches_negative_scope(kw, ctx.negative_scope):
        plan.messages.append("Từ khóa thuộc phạm vi loại trừ của dự án.")
        return plan
    if not draft.clusters:
        plan.messages.append("Topical map chưa có cụm chủ đề. Hoàn thiện Chặng 2 trước.")
        return plan
    clusters = {c.cluster_id: c for c in draft.clusters}
    if cluster_id and cluster_id not in clusters:
        plan.messages.append("Cụm chủ đề đã chọn không tồn tại trong dự án.")
        return plan
    if requested == "NEW" and target and target in {normalize_url(u.url) for u in inv.urls} and target not in eligible:
        plan.messages.append("URL đích đã được ghi nhận nhưng không đủ điều kiện viết mới/refresh (lỗi, chuyển hướng, ngoài phạm vi hoặc trang cấu trúc).")
        return plan
    # Scores use editorial topic, not incidental impressions from unrelated GSC queries.
    scored = []
    for key, u in eligible.items():
        score = max(topic_score(kw, url_topic(u)), topic_score(kw, u.slug.replace('-', ' ')))
        specific = (tokens(kw) & tokens(url_topic(u) + " " + u.slug.replace("-", " "))) - set("dich vu goi san pham huong dan".split())
        if score >= 0.90 or score >= 0.58 and specific:
            scored.append((score, key, u))
    scored.sort(key=lambda row: (-row[0], row[1]))
    plan.candidates = [AlignmentCandidate(url=u.url, title=u.title or u.h1 or u.slug,
        score=s, reason="Mức trùng chủ đề theo tiêu đề/H1/slug; cần xét intent trước khi gộp.") for s, _, u in scored[:8]]
    strong = [r for r in scored if r[0] >= 0.90]
    effective = requested
    if requested in ("REFRESH", "MERGE"):
        if target not in eligible:
            plan.messages.append("REFRESH/MERGE cần URL đích sống, cho phép index, thuộc phạm vi nội dung của dự án.")
            return plan
    elif target in eligible:
        effective = "REFRESH"
        plan.messages.append("URL dự kiến đã có trên website; chuyển NEW thành REFRESH.")
    elif len(strong) == 1:
        effective, target = "REFRESH", strong[0][1]
        plan.messages.append("Đã có bài trùng chủ đề rõ ràng; chuyển NEW thành REFRESH trên URL hiện hữu.")
    elif len(strong) > 1:
        plan.decision = "NEEDS_REVIEW"
        plan.messages.append("Có nhiều bài cùng chủ đề. Chọn URL để REFRESH hoặc chỉ định rõ URL đích và nguồn MERGE; hệ thống không tự gộp.")
        return plan
    elif scored and len(differentiation_reason.strip()) < 20:
        plan.decision = "NEEDS_REVIEW"
        plan.messages.append("Có bài cũ liên quan. Chọn URL để REFRESH hoặc nêu góc độ/intent khác biệt (ít nhất 20 ký tự) trước khi viết NEW.")
        return plan
    sources = list(dict.fromkeys(normalize_url(u) for u in (cannibal_urls or []) if u.strip()))
    if effective == "MERGE":
        if not sources or any(u not in eligible or u == target for u in sources):
            plan.messages.append("MERGE cần ít nhất một URL nguồn khác URL đích; mọi nguồn phải sống, cùng website và không phải trang cấu trúc/ngoài phạm vi.")
            return plan
    elif sources:
        plan.messages.append("Chỉ dùng danh sách URL nguồn cho hành động MERGE.")
        return plan
    # Prefer exact keyword/URL owners and inherit their intent, keyword group and link context.
    owners = [n for n in roadmap.nodes if normalize_url(n.target_url) == target] if target else []
    keyword_nodes = sorted(roadmap.nodes, key=lambda n: (-max([topic_score(kw, n.main_keyword)] + [topic_score(kw, s) for s in n.secondary_keywords]), n.node_id)) if roadmap.nodes else []
    match = owners[0] if owners else next((n for n in keyword_nodes if max([topic_score(kw, n.main_keyword)] + [topic_score(kw, s) for s in n.secondary_keywords]) >= 0.90), None)
    cluster = clusters.get(cluster_id) if cluster_id else clusters.get(match.cluster_id) if match else None
    if cluster is None:
        cluster, _, confident = closest_cluster(kw, draft)
        if not confident:
            plan.decision = "NEEDS_REVIEW"
            plan.messages.append("Chưa xác định chắc chắn cụm chủ đề. Chọn cụm phù hợp trong form trước khi tạo job.")
            return plan
    if effective == "NEW":
        # NEW articles do not pre-generate a target_url in Stages 1-7
        target_url = ""
        target = ""
    else:
        target_url = eligible[target].url
    secondary = list(match.secondary_keywords) if match else []
    if match and normalize_vietnamese_keyword(kw) != normalize_vietnamese_keyword(match.main_keyword):
        secondary.insert(0, match.main_keyword)
    try:
        groups = checked_artifact(KeywordGroupsArtifact, ws, "04_keyword_groups.json", project_id, domain)
    except (ValueError, OSError) as exc:
        plan.messages.append(str(exc))
        return plan
    group_match = None
    if groups:
        for g in groups.groups:
            if g.group_id == (match.keyword_group_id if match else None) or max([topic_score(kw, g.main_keyword)] + [topic_score(kw, s) for s in g.secondary_keywords]) >= 0.90:
                secondary.extend([g.main_keyword, *g.secondary_keywords])
                if group_match is None:
                    group_match = g
    if target in eligible:
        secondary.extend(q.query for q in eligible[target].top_gsc_queries if q.impressions > 0 and topic_score(kw, q.query) >= 0.65)
    secondary = list(dict.fromkeys(s for s in secondary if s.strip() and normalize_vietnamese_keyword(s) != normalize_vietnamese_keyword(kw) and not matches_negative_scope(s, ctx.negative_scope)))[:20]
    node_hash_seed = f"{cluster.cluster_id}|{target or normalize_vietnamese_keyword(kw)}"
    node = match.model_copy(deep=True) if match else RoadmapNode(
        node_id="manual_" + hashlib.sha256(node_hash_seed.encode()).hexdigest()[:16],
        cluster_id=cluster.cluster_id, role="SUPPORTING", section=cluster.section,
        main_keyword=kw, target_url=target_url, action_tag=effective)
    if match is not None and effective != "NEW" and normalize_url(match.target_url) != target:
        node.node_id = "manual_" + hashlib.sha256(node_hash_seed.encode()).hexdigest()[:16]
        node.role = "SUPPORTING"
        node.sprint_week = None
    if match is None and group_match is not None:
        node.search_intent, node.page_type = group_match.search_intent, group_match.page_type
        node.keyword_group_id = group_match.group_id
    elif match is None:
        folded = canonical_topic(kw)
        if any(p in folded for p in ("so sanh", "tot hon")):
            node.search_intent, node.page_type = "COMMERCIAL", "COMPARISON"
        elif any(p in folded for p in ("dat lich", "dang ky kham")):
            node.search_intent, node.page_type = "TRANSACTIONAL", "SERVICE_PRODUCT_PAGE"
        elif cluster.pillar_type == "COMMERCIAL_PILLAR" and len(tokens(kw)) <= 8 and not any(
                p in folded for p in ("la gi", "tai sao", "khi nao", "quy trinh", "huong dan", "ho so", "can gi", "co nen", "dau hieu")):
            node.search_intent, node.page_type = "COMMERCIAL", "SERVICE_PRODUCT_PAGE"
        plan.messages.append("Intent và loại trang dự kiến được suy ra từ từ khóa và vai trò cụm; brief sẽ phân tích SERP để làm rõ nội dung.")
    node.cluster_id, node.section = cluster.cluster_id, cluster.section
    node.main_keyword, node.secondary_keywords = kw, secondary
    node.action_tag, node.target_url = effective, target_url
    node.cannibal_urls = [eligible[u].url for u in sources]
    if effective != "MERGE":
        node.cannibal_evidence = []
    if differentiation_reason.strip():
        node.differentiation_notes.append("Intent khác biệt do người dùng xác định: " + differentiation_reason.strip())
    if effective == "NEW":
        # NEW articles skip pre-planned internal links; internal linking runs as a separate step after media.
        node.internal_links_out = []
        node.internal_links_in = []
    else:
        coverage = build_url_coverage(inv, draft, roadmap.nodes, ctx)
        mapped_clusters = {normalize_url(e.url): e.cluster_id or (e.suggested_cluster_id if e.confidence >= 0.82 else None) for e in coverage.entries}
        # Only already-live URLs can become executable article links. Future roadmap URLs stay out.
        candidates = []
        for key, u in eligible.items():
            if key == target or key in sources:
                continue
            owner = next((n for n in roadmap.nodes if normalize_url(n.target_url) == key and n.cluster_id == cluster.cluster_id), None)
            similarity = topic_score(kw, url_topic(u))
            if similarity >= 0.30 and (owner or mapped_clusters.get(key) == cluster.cluster_id):
                candidates.append((0 if owner and owner.role == "PILLAR" else 1, -similarity, key, u, owner))
        candidates.sort(key=lambda r: r[:3])
        node.internal_links_out = [InternalLinkOut(target_node_id=owner.node_id if owner else "url_" + hashlib.sha256(key.encode()).hexdigest()[:16],
            target_url=u.url, anchor_texts=[url_topic(u)],
            link_type="SUPPORTING_TO_PILLAR" if owner and owner.role == "PILLAR" and node.role != "PILLAR" else "LATERAL")
            for _, _, key, u, owner in candidates[:5]]
        node.internal_links_in = []
    plan.node, plan.effective_action, plan.decision = node, effective, "READY"
    if effective == "NEW":
        plan.messages.append(f"Cụm: {cluster.cluster_name}. {len(secondary)} từ khóa phụ (bài viết mới chưa tạo URL và liên kết nội bộ; đi link sau bước tạo ảnh).")
    else:
        plan.messages.append(f"Cụm: {cluster.cluster_name}. {len(secondary)} từ khóa phụ; {len(node.internal_links_out)} link tới URL hiện hữu.")
    if not secondary:
        plan.messages.append("Chưa có từ khóa phụ được xác minh trong dữ liệu; không tự bịa số liệu hoặc coi từ khóa gợi ý là đã nghiên cứu.")
    return plan


def commit_plan_node(plan: JobStrategyPlan, ws: Path, domain: str) -> RoadmapNode:
    if plan.decision != "READY" or plan.node is None:
        raise ValueError("Chưa hoàn tất đối chiếu chiến lược.")
    ctx, inv, draft, roadmap = load_context(ws, plan.project_id, domain, required=True)
    node = plan.node
    groups = checked_artifact(KeywordGroupsArtifact, ws, "04_keyword_groups.json", plan.project_id, domain)
    if groups is None:
        groups = KeywordGroupsArtifact(project_id=plan.project_id, project_slug=inv.project_slug, clustering_method="manual_strategy_alignment")
    if not node.keyword_group_id:
        grp_seed = normalize_url(node.target_url) or normalize_vietnamese_keyword(node.main_keyword)
        node.keyword_group_id = "manual_group_" + hashlib.sha256(grp_seed.encode()).hexdigest()[:16]
        if not any(g.group_id == node.keyword_group_id for g in groups.groups):
            groups.groups.append(KeywordGroup(group_id=node.keyword_group_id, main_keyword=node.main_keyword,
                secondary_keywords=node.secondary_keywords, search_intent=node.search_intent, page_type=node.page_type,
                grouping_method="manual_strategy_alignment"))
            write_json_artifact(groups, ws / "04_keyword_groups.json")
    master = checked_artifact(MasterKeywordsArtifact, ws, "03_master_keywords.json", plan.project_id, domain)
    if master is None:
        master = MasterKeywordsArtifact(project_id=plan.project_id, project_slug=inv.project_slug)
    if not any(k.normalized_keyword == normalize_vietnamese_keyword(node.main_keyword) for k in master.keywords):
        master.keywords.append(MasterKeywordRecord(keyword=node.main_keyword, normalized_keyword=normalize_vietnamese_keyword(node.main_keyword), source="SEED", metric_type="UNMEASURED", confidence="NONE"))
        master.total_raw += 1
        master.unmeasured_count = sum(k.metric_type == "UNMEASURED" for k in master.keywords)
        write_json_artifact(master, ws / "03_master_keywords.json")
    existing = next((n for n in roadmap.nodes if n.node_id == node.node_id), None)
    if existing is None:
        roadmap.nodes.append(node.model_copy(deep=True))
        save_roadmap(roadmap, ws)
        merged = checked_artifact(TopicalMapMergedArtifact, ws, "05_topical_map_merged.json", plan.project_id, domain)
        if merged and all(n.node_id != node.node_id for n in merged.nodes):
            merged.nodes.append(node.model_copy(deep=True))
            write_json_artifact(merged, ws / "05_topical_map_merged.json")
    if existing is not None and not existing.keyword_group_id:
        existing.keyword_group_id = node.keyword_group_id
        save_roadmap(roadmap, ws)
        merged = checked_artifact(TopicalMapMergedArtifact, ws, "05_topical_map_merged.json", plan.project_id, domain)
        if merged:
            for item in merged.nodes:
                if item.node_id == existing.node_id:
                    item.keyword_group_id = node.keyword_group_id
            write_json_artifact(merged, ws / "05_topical_map_merged.json")
    # Keep the existing editorial roadmap decision; the job carries its own resolved snapshot.
    write_json_artifact(build_url_coverage(inv, draft, roadmap.nodes, ctx), ws / COVERAGE_FILE)
    return node
