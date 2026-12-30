"""Bounded, evidence-labelled keyword supplementation for an ad-hoc article.

Autocomplete/PAA candidates are not measured volume or SERP overlap clusters.
Only the current job's manual group is updated; other groups and metrics survive.
"""
from __future__ import annotations
from src.core.strategy_lock import strategy_lock
from src.core.strategy_reconciliation import checked_artifact, topic_score
from src.models.keywords import MasterKeywordsArtifact, MasterKeywordRecord, KeywordGroupsArtifact
from src.models.roadmap import RoadmapArtifact, TopicalMapMergedArtifact
from src.utils.text_norm import normalize_vietnamese_keyword, matches_negative_scope, is_search_operator_query
from src.utils.exporters import write_json_artifact


def supplement_keywords(runtime, node, connector, source_ctx, *, autocomplete=None, paa=None):
    evidence = {"method": "inherited_strategy", "added_keywords": [], "warnings": []}
    if node.secondary_keywords:
        return evidence
    provider = connector.active_keyword_provider()
    records = []
    if provider in ("dataforseo", "mcp"):
        try:
            records = connector.get_keyword_ideas([node.main_keyword], location_code=source_ctx.location_code, lang=source_ctx.language)
        except Exception:
            evidence["warnings"].append("Nguồn keyword API chưa trả dữ liệu; dùng gợi ý miễn phí nếu có.")
    if records:
        method = "API"
    else:
        method = "AUTOCOMPLETE"
        if autocomplete is None:
            try:
                autocomplete = connector.get_autocomplete_ideas([node.main_keyword], location_code=source_ctx.location_code, lang=source_ctx.language, max_per_seed=10)
            except Exception:
                autocomplete = []
                evidence["warnings"].append("Không lấy được Google Autocomplete.")
        records = autocomplete
    candidates = [(r.keyword, method) for r in records] + [(q, "PAA") for q in (paa or [])]
    known = {normalize_vietnamese_keyword(node.main_keyword)}
    additions = []
    for kw, source in candidates:
        norm = normalize_vietnamese_keyword(kw)
        if norm in known or not norm or is_search_operator_query(kw) or matches_negative_scope(kw, source_ctx.negative_scope) or topic_score(node.main_keyword, kw) < 0.60:
            continue
        known.add(norm)
        additions.append((kw.strip(), source))
        if len(additions) >= 12:
            break
    with strategy_lock(runtime.workspace_dir):
        roadmap = checked_artifact(RoadmapArtifact, runtime.workspace_dir, "06_roadmap_and_links.json", runtime.project.id, source_ctx.domain)
        # Do not turn a neighbouring page's assigned primary query into this page's secondary query.
        claimed = {normalize_vietnamese_keyword(n.main_keyword) for n in roadmap.nodes if n.node_id != node.node_id} if roadmap else set()
        additions = [(kw, src) for kw, src in additions if normalize_vietnamese_keyword(kw) not in claimed]
        node.secondary_keywords = [kw for kw, _ in additions]
        if additions:
            master = checked_artifact(MasterKeywordsArtifact, runtime.workspace_dir, "03_master_keywords.json", runtime.project.id, source_ctx.domain)
            if master is None:
                master = MasterKeywordsArtifact(project_id=runtime.project.id, project_slug=runtime.project.slug)
            existing = {k.normalized_keyword for k in master.keywords}
            for kw, source in additions:
                norm = normalize_vietnamese_keyword(kw)
                if norm not in existing:
                    # KeywordRecord has default zeros: never infer measured volume from its presence alone.
                    master.keywords.append(MasterKeywordRecord(keyword=kw, normalized_keyword=norm, source=source, metric_type="UNMEASURED", confidence="NONE"))
                    existing.add(norm)
                    master.total_raw += 1
            master.unmeasured_count = sum(k.metric_type == "UNMEASURED" for k in master.keywords)
            write_json_artifact(master, runtime.workspace_dir / "03_master_keywords.json")
            groups = checked_artifact(KeywordGroupsArtifact, runtime.workspace_dir, "04_keyword_groups.json", runtime.project.id, source_ctx.domain)
            if groups:
                for group in groups.groups:
                    if group.group_id == node.keyword_group_id and group.grouping_method == "manual_strategy_alignment":
                        group.secondary_keywords = list(dict.fromkeys(group.secondary_keywords + node.secondary_keywords))
                write_json_artifact(groups, runtime.workspace_dir / "04_keyword_groups.json")
            for filename, model in [("06_roadmap_and_links.json", RoadmapArtifact), ("05_topical_map_merged.json", TopicalMapMergedArtifact)]:
                artifact = checked_artifact(model, runtime.workspace_dir, filename, runtime.project.id, source_ctx.domain)
                if artifact:
                    for existing_node in artifact.nodes:
                        if existing_node.node_id == node.node_id:
                            existing_node.secondary_keywords = list(dict.fromkeys(existing_node.secondary_keywords + node.secondary_keywords))
                    write_json_artifact(artifact, runtime.workspace_dir / filename)
            if roadmap:
                from src.utils.exporters import export_roadmap_csv
                updated = checked_artifact(RoadmapArtifact, runtime.workspace_dir, "06_roadmap_and_links.json", runtime.project.id, source_ctx.domain)
                export_roadmap_csv(updated, runtime.workspace_dir / "06_roadmap_export.csv")
    evidence.update(method=method, added_keywords=[{"keyword":kw, "source":source, "metric_type":"UNMEASURED"} for kw, source in additions])
    if not additions:
        evidence["warnings"].append("Chưa có từ khóa phụ phù hợp từ nguồn dữ liệu; không tự sinh giả.")
    return evidence
