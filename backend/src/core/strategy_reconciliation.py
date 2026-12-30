"""Keep every inventoried URL visible; cautiously backfill existing content as KEEP.

These local lexical scores are evidence for classification, not a semantic oracle.
Uncertain coverage stays UNCLASSIFIED. No crawl, AI, CMS or automatic merge runs here.
"""
from __future__ import annotations
import hashlib
from functools import lru_cache
import re
from collections import Counter
import math
from pathlib import Path
from urllib.parse import urlsplit
import yaml
from src.models.context import SourceContext
from src.models.inventory import InventoryArtifact, InventoryURL
from src.models.keywords import KeywordGroupsArtifact
from src.models.roadmap import RoadmapArtifact, RoadmapNode, TopicalMapMergedArtifact
from src.models.strategy_alignment import URLCoverageArtifact, URLCoverageEntry
from src.models.topical_map import TopicalCluster, TopicalMapDraft
from src.utils.exporters import read_json_artifact, write_json_artifact, export_roadmap_csv
from src.utils.text_norm import normalize_url, strip_vietnamese_accents, matches_negative_scope

COVERAGE_FILE = "05_url_coverage.json"
_STOP = set("va la cua cho tai voi trong cac nhung mot duoc khi nao can de ve co gi hay tu den theo ban se nhu hoac ma nay".split())
_MATCH_STOP = frozenset(
    _STOP
    | {
        "o",
        "top",
        "moi",
        "nhat",
        "tot",
        "chi",
        "tiet",
        "tong",
        "hop",
        "day",
        "du",
    }
)
_YEAR_OR_BIG_NUM_RE = re.compile(r"^(?:20[123]\d|[2-9]\d{1,3}|1\d{2,})$")

PROTECTED_EXACT_SLUGS: frozenset[str] = frozenset(
    {
        "home",
        "gioi-thieu",
        "ve-chung-toi",
        "about",
        "about-us",
        "lien-he",
        "contact",
        "contact-us",
        "tuyen-dung",
        "careers",
        "career",
        "chinh-sach",
        "chinh-sach-bao-mat",
        "chinh-sach-va-dieu-khoan",
        "chinh-sach-rieng-tu",
        "chinh-sach-thanh-toan",
        "chinh-sach-hoan-tien",
        "dieu-khoan",
        "dieu-khoan-su-dung",
        "mien-tru-trach-nhiem",
        "privacy",
        "privacy-policy",
        "terms",
        "terms-of-service",
        "terms-and-conditions",
        "disclaimer",
        "cookie-policy",
        "sitemap",
        "dat-lich",
        "dat-lich-kham",
        "booking",
        "tra-cuu-ket-qua",
        "tin-tuc",
        "blog",
        "kien-thuc",
    }
)

PROTECTED_SEGMENT_PREFIXES: tuple[str, ...] = (
    "chuyen-gia-",
    "bac-si-",
    "doi-ngu-",
    "tac-gia-",
    "chuyen-khoa-",
    "chinh-sach-",
    "dieu-khoan-",
    "mien-tru-",
    "danh-muc-",
    "chuyen-muc-",
)

PROTECTED_TOP_DIRS: frozenset[str] = frozenset(
    {
        "author",
        "authors",
        "doctor",
        "doctors",
        "team",
        "chuyen-gia",
        "bac-si",
        "doi-ngu",
        "chuyen-khoa",
        "category",
        "categories",
        "tag",
        "tags",
        "danh-muc",
        "chuyen-muc",
        "lien-he",
        "gioi-thieu",
        "chinh-sach",
        "dieu-khoan",
        "tuyen-dung",
    }
)


def is_protected_url(inv_url: InventoryURL) -> bool:
    """Single source of truth: homepage, legal/trust E-E-A-T, doctor/author, specialty & taxonomy hubs."""
    parsed = urlsplit((inv_url.url or "").strip())
    path = parsed.path.strip("/").lower()
    if not path:
        return True

    segments = [strip_vietnamese_accents(s) for s in path.split("/") if s]
    if not segments:
        return True

    first_seg = segments[0]
    last_seg = re.sub(r"\.(html?|php|aspx?)$", "", segments[-1])
    slug_folded = strip_vietnamese_accents(inv_url.slug or last_seg).strip("/")

    if slug_folded in PROTECTED_EXACT_SLUGS or last_seg in PROTECTED_EXACT_SLUGS:
        return True
    if first_seg in PROTECTED_TOP_DIRS:
        return True
    if any(slug_folded.startswith(pref) or last_seg.startswith(pref) for pref in PROTECTED_SEGMENT_PREFIXES):
        return True
    return False

def same_site(url: str, domain: str) -> bool:
    a, b = urlsplit(url), urlsplit(domain)
    host_a = a.netloc.lower().removeprefix("www.")
    host_b = b.netloc.lower().removeprefix("www.")
    return a.scheme in ("http", "https") and bool(host_a) and host_a == host_b and not a.username and not a.password

def canonical_topic(text: str) -> str:
    return strip_vietnamese_accents(text)

@lru_cache(maxsize=16384)
def tokens(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", canonical_topic(text))) - _STOP

def topic_score(a: str, b: str) -> float:
    aa, bb = tokens(a), tokens(b)
    if not aa or not bb:
        return 0.0
    if aa == bb:
        return 1.0
    score = round(2 * len(aa & bb) / (len(aa) + len(bb)), 4)
    # A negated procedure/condition must never become an automatic duplicate decision.
    if ("khong" in aa) != ("khong" in bb):
        return min(score, 0.80)
    return score

def url_topic(u: InventoryURL) -> str:
    text = u.h1 or u.title or u.slug.replace("-", " ")
    return re.split(r"[:?|–]| — | - ", text, maxsplit=1)[0].strip()


def url_editorial_text(u: InventoryURL) -> str:
    """Clean full title/H1 without truncating at colons so major/entity terms are preserved."""
    t1 = re.split(r"\s*[|–—]\s*", (u.title or "").strip(), maxsplit=1)[0].strip()
    t2 = re.split(r"\s*[|–—]\s*", (u.h1 or "").strip(), maxsplit=1)[0].strip()
    slug_t = (u.slug or "").replace("-", " ").strip()
    if t1 and t2 and canonical_topic(t1) != canonical_topic(t2):
        return f"{t1} {t2}"
    return t1 or t2 or slug_t


def _matcher_tokens(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", canonical_topic(text or ""))
    out: list[str] = []
    for t in raw:
        if t in _MATCH_STOP or _YEAR_OR_BIG_NUM_RE.match(t):
            continue
        if len(t) >= 5 and t.endswith("s") and t not in ("class", "press", "bonus", "focus"):
            t = t[:-1]
        out.append(t)
    return out


@lru_cache(maxsize=16384)
def _matcher_features(text: str) -> frozenset[str]:
    tl = _matcher_tokens(text)
    if not tl:
        return frozenset()
    feats = set(tl)
    for i in range(len(tl) - 1):
        feats.add(f"{tl[i]}_{tl[i + 1]}")
    return frozenset(feats)


class ClusterMatcher:
    """Fast IDF-weighted + core-identity cluster matcher across all clusters in a TopicalMapDraft."""

    def __init__(self, clusters: list[TopicalCluster]):
        self.clusters = list(clusters)
        n = len(self.clusters)
        self.df: Counter[str] = Counter()
        self.core_df: Counter[str] = Counter()
        raw_entries: list[tuple[TopicalCluster, frozenset[str], frozenset[str], list[frozenset[str]]]] = []
        for c in self.clusters:
            core_f = _matcher_features(f"{c.cluster_name} {c.pillar_topic}")
            anchors = [c.cluster_name, c.pillar_topic, *c.seed_keywords, *c.planned_subtopics]
            anchor_feats = [af for a in anchors if (a or "").strip() for af in (_matcher_features(a),) if af]
            all_f = set(core_f)
            for af in anchor_feats:
                all_f |= af
            all_f_frozen = frozenset(all_f)
            raw_entries.append((c, core_f, all_f_frozen, anchor_feats))
            for f in all_f_frozen:
                self.df[f] += 1
            for f in core_f:
                self.core_df[f] += 1

        self.default_uni_idf = math.log((n + 1.0) / 1.5) + 0.25 if n > 0 else 1.0
        self.default_bi_idf = self.default_uni_idf * 1.35
        self.idf_map: dict[str, float] = {}
        for f, c_df in self.df.items():
            base = math.log((n + 1.0) / (c_df + 0.5)) + 0.25
            self.idf_map[f] = base * 1.35 if "_" in f else base

        max_spec_df = max(1, min(3, n // 3)) if n >= 3 else 1
        self.entries = []
        for c, core_f, all_f, anchor_feats in raw_entries:
            weighted_anchors = [
                (af, sum(self._w(f) for f in af)) for af in anchor_feats
            ]
            spec_all_f = frozenset(f for f in all_f if self.df[f] <= max_spec_df)
            spec_core_f = frozenset(f for f in core_f if self.core_df[f] <= max_spec_df)
            unique_core_bi = frozenset(
                f for f in spec_core_f if "_" in f and self.core_df[f] == 1
            )
            unique_core_uni = frozenset(
                f for f in spec_core_f if "_" not in f and self.core_df[f] == 1 and len(f) >= 4
            )
            self.entries.append(
                (c, spec_core_f, unique_core_bi, unique_core_uni, spec_all_f, weighted_anchors)
            )

    def _w(self, f: str) -> float:
        w = self.idf_map.get(f)
        if w is not None:
            return w
        return self.default_bi_idf if "_" in f else self.default_uni_idf

    def rank(
        self, text: str, alt_texts: tuple[str, ...] = ()
    ) -> list[tuple[float, TopicalCluster]]:
        if not self.entries:
            return []
        qf = _matcher_features(text)
        if not qf:
            return []
        alt_qfs: list[frozenset[str]] = [qf]
        for alt in alt_texts:
            af = _matcher_features(alt)
            if af and af not in alt_qfs:
                alt_qfs.append(af)
        q_weights = [sum(self._w(f) for f in fset) for fset in alt_qfs]
        main_w = q_weights[0]

        ranked: list[tuple[float, TopicalCluster]] = []
        for c, spec_core_f, unique_core_bi, unique_core_uni, spec_all_f, weighted_anchors in self.entries:
            best_anchor = 0.0
            for cand_qf, cand_w in zip(alt_qfs, q_weights):
                for af, aw in weighted_anchors:
                    inter = cand_qf & af
                    if not inter:
                        continue
                    has_bi = any("_" in f for f in inter)
                    if not has_bi and sum(1 for f in inter if "_" not in f) < 2:
                        continue
                    wi = sum(self._w(f) for f in inter)
                    sc = (2.0 * wi) / (cand_w + aw) if (cand_w + aw) > 0 else 0.0
                    if sc > best_anchor:
                        best_anchor = sc

            core_inter = qf & spec_core_f
            u_bi = qf & unique_core_bi
            u_uni = qf & unique_core_uni
            core_q_cov = sum(self._w(f) for f in core_inter) / max(1e-6, main_w)

            spec_inter = qf & spec_all_f
            spec_cov = sum(self._w(f) for f in spec_inter) / max(1e-6, main_w)
            spec_uni = sum(1 for f in spec_inter if "_" not in f)
            spec_bi = sum(1 for f in spec_inter if "_" in f)

            core_bonus = 0.0
            if u_bi:
                core_bonus = 0.24 + 0.18 * core_q_cov
            elif u_uni and (best_anchor >= 0.22 or spec_cov >= 0.15):
                core_bonus = 0.22 + 0.15 * core_q_cov
            elif len(core_inter) >= 2:
                core_bonus = 0.14 + 0.15 * core_q_cov

            combined = min(
                1.0,
                max(best_anchor, 0.50 * best_anchor + 0.50 * spec_cov) + core_bonus,
            )
            if best_anchor == 0.0 and core_bonus == 0.0 and spec_bi == 0 and spec_uni < 2:
                combined = 0.0
            ranked.append((round(combined, 4), c))

        ranked.sort(key=lambda x: (-x[0], x[1].cluster_id))
        return ranked


def build_cluster_matcher(draft: TopicalMapDraft | None) -> ClusterMatcher | None:
    if not draft or not draft.clusters:
        return None
    return ClusterMatcher(draft.clusters)


def structural(u: InventoryURL) -> bool:
    return is_protected_url(u)

def checked_artifact(model, ws: Path, filename: str, project_id: str, domain: str, *, required: bool = False):
    p = ws / filename
    if not p.is_file():
        if required:
            raise ValueError(f"Thiếu {filename}. Chạy chiến lược Chặng 1–6 trước khi tạo bài.")
        return None
    artifact = read_json_artifact(model, p)
    if artifact.project_id != project_id or (hasattr(artifact, "domain") and not same_site(artifact.domain, domain)):
        raise ValueError(f"Dữ liệu {filename} không thuộc dự án/website hiện tại.")
    return artifact

def load_context(ws: Path, project_id: str, domain: str, *, required: bool = False):
    raw = yaml.safe_load((ws / "source_context.yaml").read_text(encoding="utf-8")) if (ws / "source_context.yaml").is_file() else {}
    ctx = SourceContext.model_validate(raw or {"domain": domain})
    if ctx.project_id and ctx.project_id != project_id or not same_site(ctx.domain, domain):
        raise ValueError("Source Context không thuộc dự án/website hiện tại.")
    inv = checked_artifact(InventoryArtifact, ws, "01_inventory.json", project_id, domain, required=required)
    draft = checked_artifact(TopicalMapDraft, ws, "02_topical_map_draft.json", project_id, domain, required=required)
    roadmap = checked_artifact(RoadmapArtifact, ws, "06_roadmap_and_links.json", project_id, domain, required=required)
    return ctx, inv, draft, roadmap

def closest_cluster(
    text: str,
    draft: TopicalMapDraft | None,
    *,
    matcher: ClusterMatcher | None = None,
    alt_texts: tuple[str, ...] = (),
):
    active_matcher = matcher or build_cluster_matcher(draft)
    if active_matcher is None:
        return None, 0.0, False
    ranked = active_matcher.rank(text, alt_texts=alt_texts)
    if not ranked:
        return None, 0.0, False
    score, cluster = ranked[0]
    margin = score - (ranked[1][0] if len(ranked) > 1 else 0.0)
    confident = (score >= 0.52 and margin >= 0.08) or (score >= 0.80 and margin >= 0.03)
    return (cluster if score >= 0.35 else None), score, confident

def build_url_coverage(
    inventory: InventoryArtifact,
    draft: TopicalMapDraft | None,
    nodes: list[RoadmapNode],
    ctx: SourceContext,
    *,
    matcher: ClusterMatcher | None = None,
) -> URLCoverageArtifact:
    entries = []
    by_target: dict[str, list[RoadmapNode]] = {}
    by_source: dict[str, list[RoadmapNode]] = {}
    cluster_ids = {c.cluster_id for c in draft.clusters} if draft else set()
    active_matcher = matcher or build_cluster_matcher(draft)
    for n in nodes:
        by_target.setdefault(normalize_url(n.target_url), []).append(n)
        for url in n.cannibal_urls:
            by_source.setdefault(normalize_url(url), []).append(n)
    seen = set()
    for u in inventory.urls:
        key = normalize_url(u.url)
        if key in seen:
            continue
        seen.add(key)
        e = URLCoverageEntry(url=u.url, title=u.title or u.h1 or u.slug, health_status=u.health_status,
                             status="UNCLASSIFIED", reason="Chưa đủ bằng chứng gắn URL vào một cụm; cần phân loại.")
        owners = [n for n in by_target.get(key, []) if n.action_tag != "NEW" and n.cluster_id in cluster_ids]
        if not same_site(u.url, inventory.domain) or not u.is_indexable_live:
            e.status, e.reason = "UNHEALTHY", "URL ngoài website, chuyển hướng, lỗi hoặc không cho phép index; giữ trong sổ URL để xử lý."
        elif structural(u):
            e.status, e.reason = "STRUCTURAL", "Trang cấu trúc/tin cậy được quản lý riêng; không ép vào nhóm bài viết hoặc tự gộp."
        elif matches_negative_scope(f"{u.title or ''} {u.h1 or ''} {u.slug.replace('-', ' ')}", ctx.negative_scope):
            e.status, e.reason = "OUT_OF_SCOPE", "Nội dung khớp phạm vi loại trừ của dự án; vẫn giữ URL trong sổ quản lý."
        elif owners:
            e.status, e.reason = "MAPPED", "Đã có trang đích hiện hữu trong topical map."
            e.node_ids = [n.node_id for n in owners]
            e.cluster_id, e.confidence = owners[0].cluster_id, 1.0
        elif key in by_source:
            e.status, e.reason = "MERGE_SOURCE", "URL nguồn trong đề xuất gộp; đề xuất không đồng nghĩa đã chuyển hướng."
            e.node_ids = [n.node_id for n in by_source[key]]
            e.cluster_id = by_source[key][0].cluster_id
        else:
            c, score, confident = closest_cluster(
                url_editorial_text(u),
                draft,
                matcher=active_matcher,
                alt_texts=(url_topic(u), (u.slug or "").replace("-", " ").strip()),
            )
            e.suggested_cluster_id = c.cluster_id if c else None
            e.confidence = score
            if confident:
                e.reason = "Có cụm phù hợp theo tiêu đề/H1; sẽ bổ sung node KEEP khi đồng bộ URL."
        entries.append(e)
    counts = dict(Counter(e.status for e in entries))
    counts["TOTAL"] = len(entries)
    return URLCoverageArtifact(project_id=inventory.project_id, project_slug=inventory.project_slug,
        inventory_generated_at=inventory.generated_at, counts=counts, entries=entries)

def existing_node(u: InventoryURL, cluster, *, keyword: str | None = None) -> RoadmapNode:
    return RoadmapNode(node_id="url_" + hashlib.sha256(normalize_url(u.url).encode()).hexdigest()[:16],
        cluster_id=cluster.cluster_id, role="SUPPORTING", section=cluster.section,
        main_keyword=keyword or url_topic(u), target_url=u.url, action_tag="KEEP",
        gsc_avg_position=u.gsc_avg_position, gsc_clicks_12m=u.gsc_clicks_12m,
        differentiation_notes=["Bài hiện hữu được bổ sung từ inventory; KEEP, không tự đưa vào hàng đợi viết."])

def reconcile_nodes(inventory: InventoryArtifact, draft: TopicalMapDraft | None, nodes: list[RoadmapNode], ctx: SourceContext):
    active_matcher = build_cluster_matcher(draft)
    coverage = build_url_coverage(inventory, draft, nodes, ctx, matcher=active_matcher)
    result = list(nodes)
    urls = {normalize_url(u.url): u for u in inventory.urls}
    clusters = {c.cluster_id: c for c in draft.clusters} if draft else {}
    ids = {n.node_id for n in result}
    for e in coverage.entries:
        if e.status != "UNCLASSIFIED" or not e.suggested_cluster_id:
            continue
        u = urls[normalize_url(e.url)]
        c, _, confident = closest_cluster(
            url_editorial_text(u),
            draft,
            matcher=active_matcher,
            alt_texts=(url_topic(u), (u.slug or "").replace("-", " ").strip()),
        )
        if confident and c and c.cluster_id in clusters:
            n = existing_node(u, c)
            if n.node_id not in ids:
                result.append(n)
                ids.add(n.node_id)
    return result, build_url_coverage(inventory, draft, result, ctx, matcher=active_matcher)

def save_roadmap(roadmap: RoadmapArtifact, ws: Path):
    roadmap.summary_counts = dict(Counter(n.action_tag for n in roadmap.nodes))
    roadmap.summary_counts.update(TOTAL=len(roadmap.nodes), ZERO_VOLUME_AUTHORITY=sum(n.is_zero_volume_authority for n in roadmap.nodes))
    roadmap.merge_actions = [dict(node_id=n.node_id, main_keyword=n.main_keyword, target_url=n.target_url,
        cannibal_urls=n.cannibal_urls, cannibal_evidence=[e.model_dump(mode="json") for e in n.cannibal_evidence])
        for n in roadmap.nodes if n.action_tag == "MERGE"]
    write_json_artifact(roadmap, ws / "06_roadmap_and_links.json")
    export_roadmap_csv(roadmap, ws / "06_roadmap_export.csv")

def reconcile_workspace(ws: Path, project_id: str, domain: str) -> URLCoverageArtifact:
    ctx, inv, draft, roadmap = load_context(ws, project_id, domain, required=True)
    roadmap.nodes, coverage = reconcile_nodes(inv, draft, roadmap.nodes, ctx)
    save_roadmap(roadmap, ws)
    merged = checked_artifact(TopicalMapMergedArtifact, ws, "05_topical_map_merged.json", project_id, domain)
    if merged:
        # Retain each artifact's editorial decisions; append only missing backfilled KEEP nodes.
        ids = {n.node_id for n in merged.nodes}
        merged.nodes.extend(n.model_copy(deep=True) for n in roadmap.nodes if n.node_id not in ids and n.node_id.startswith("url_"))
        write_json_artifact(merged, ws / "05_topical_map_merged.json")
    write_json_artifact(coverage, ws / COVERAGE_FILE)
    return coverage
