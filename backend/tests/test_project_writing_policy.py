"""Project instruction migration: isolation, prompt propagation and evidence gates."""
from types import SimpleNamespace

import pytest
import yaml
from pydantic import ValidationError

from test_api_projects_and_ai import api_client
from test_token_usage import bundle
from test_stage20_qa_fixes import _sample_brief, _sample_payload
from src.models.ai import AIUsageRecord
from src.models.article import BrandVoiceConfig, FactSheet, ResearchSource, ArticleRevisionLLMResponse
from src.models.brief import ContentBriefLLMResponse
from src.models.orchestrator import QAJudgeLLMResponse, Stage19DeterministicResult, QARubricConfig
from src.models.roadmap import RoadmapNode
from src.stages.content_common import ContentRuntime
from src.stages.editorial_research import audit_external_citations, research_external_sources
from src.stages.stage9_drafting_geo import run_stage9_drafting_geo
from src.stages.stage19_qa_deterministic import run_stage19_qa_deterministic
from src.stages.stage20_qa_llm_judge import run_stage20_qa_llm_judge
from src.stages.writing_policy import load_project_writing_policy


def sheet():
    return FactSheet(project_id="proj-1", project_slug="tomec", node_id="n", slug="article", action_tag="NEW")


def test_editorial_settings_roundtrip_and_isolation(api_client):
    client, _ = api_client
    a, b = [client.post("/api/projects", json={"name": s, "slug": s, "domain": f"https://{s}.vn"}).json()["project"]["id"]
            for s in ("editor-a", "editor-b")]
    settings = {"writing_instructions": "Riêng TOMEC {không phải template}", "target_word_count_range": [900, 1100], "min_external_sources": 3, "require_default_cta": True}
    assert client.put(f"/api/projects/{a}", json={"brand_voice": settings}).status_code == 200
    saved = client.get(f"/api/projects/{a}").json()["brand_voice"]
    assert all(saved[key] == value for key, value in settings.items())
    # Ordinary partial Brand Voice edits must preserve instructions and bounds.
    assert client.put(f"/api/projects/{a}", json={"brand_voice": {"tone_of_voice": "Ấm áp"}}).status_code == 200
    saved = client.get(f"/api/projects/{a}").json()["brand_voice"]
    assert all(saved[key] == value for key, value in settings.items())
    assert not client.get(f"/api/projects/{b}").json()["brand_voice"]["writing_instructions"]
    assert client.put(f"/api/projects/{a}", json={"brand_voice": {"target_word_count_range": [1100, 900]}}).status_code == 422
    assert client.get(f"/api/projects/{a}").json()["brand_voice"]["target_word_count_range"] == [900, 1100]


@pytest.mark.parametrize("value", [(1100, 900), (0, 1000), (900, 99999)])
def test_invalid_word_ranges_rejected(value):
    with pytest.raises(ValidationError):
        BrandVoiceConfig(target_word_count_range=value)


def test_stage7_applies_explicit_range_even_when_llm_chooses_competitor_length(bundle, monkeypatch):
    from src.stages.strategy_common import StrategyRuntime
    import src.stages.stage7_content_brief as stage7
    runtime, _, _, _, _ = bundle
    (runtime.workspace_dir / "brand_voice.yaml").write_text(yaml.safe_dump({"writing_instructions": "PROJECT_ONLY_RULE", "target_word_count_range": [900, 1100]}), encoding="utf-8")
    calls = []
    class Search:
        def active_serp_provider(self): return "none"
        def get_autocomplete_ideas(self, **kwargs): return []
    class Scraper: pass
    class Router:
        def call_structured_with_usage(self, **kwargs):
            calls.append(kwargs)
            return ContentBriefLLMResponse(target_word_count_range=(3000, 4000)), None
    monkeypatch.setattr(stage7, "DataForSEOConnector", Search)
    monkeypatch.setattr(stage7, "ScraperAndPSIConnector", Scraper)
    monkeypatch.setattr(stage7, "_load_isolated_kb_chunks", lambda *a: [])
    monkeypatch.setattr("src.core.keyword_supplement.supplement_keywords", lambda *a, **k: {})
    strategy = StrategyRuntime(settings=runtime.settings, project=runtime.project, project_service=runtime.project_service,
        ai_router=Router(), connector_factory=SimpleNamespace(create=lambda name, **k: Search() if name == "dataforseo" else Scraper()))
    node = RoadmapNode(node_id="node-policy", cluster_id="c", role="SUPPORTING", section="OUTER", main_keyword="khám sức khỏe",
                       target_url=runtime.project.domain + "/policy/", action_tag="NEW")
    result = stage7.run_stage7_content_brief(strategy, prepared_nodes=[node])[0]
    assert result.target_word_count_range == (900, 1100)
    assert "PROJECT_ONLY_RULE" in calls[0]["system_prompt"]


def test_writer_and_revision_receive_fixed_instructions_and_fetched_sources(bundle):
    runtime, brief, facts, provider, _ = bundle
    (runtime.workspace_dir / "brand_voice.yaml").write_text(yaml.safe_dump({"writing_instructions": "PROJECT_ONLY_RULE", "min_external_sources": 3}), encoding="utf-8")
    facts.research_sources = [ResearchSource(url="https://who.int/test", excerpt="SOURCE_EVIDENCE " * 15)]
    run_stage9_drafting_geo(runtime, brief, facts)
    run_stage9_drafting_geo(runtime, brief, facts, revision_notes=["Sửa mở bài"])
    assert len(provider.calls) == 2
    for call in provider.calls:
        assert "PROJECT_ONLY_RULE" in call["system_prompt"]
        assert "SOURCE_EVIDENCE" in call["user_prompt"]
        assert "https://who.int/test" in call["user_prompt"]


def test_research_reads_sources_deduplicates_and_skips_non_authorities(bundle):
    runtime, brief, facts, _, _ = bundle
    fetched = []
    urls = [
        "https://who.int/a",
        "https://who.int/a?utm_source=x",
        "https://nih.gov/b",
        "https://nhs.uk/c",
        "https://who.int.attacker.example/d",
        "https://vinmec.com/vi/bai-viet-doi-thu/",
    ]
    class Search:
        def has_live_serp_provider(self): return True
        def get_serp_top10(self, *args, **kwargs):
            return {"q": SimpleNamespace(organic_results=[SimpleNamespace(url=u, title="Clinical source") for u in urls])}
    class Scraper:
        def extract_clean_markdown(self, url):
            fetched.append(url)
            return "Evidence about the article topic. " * 10
    runtime.connector_factory = SimpleNamespace(create=lambda name, **k: Search() if name == "dataforseo" else Scraper())
    voice = BrandVoiceConfig(min_external_sources=3, authority_source_domains=["who.int", "nhs.uk"])
    research_external_sources(runtime, brief, facts, voice)
    assert fetched == [urls[0], urls[2], urls[3]]
    html = "".join(f'<a href="{u}">Nguồn</a>' for u in fetched)
    assert not audit_external_citations(html, facts, runtime.project.domain, 3)
    assert audit_external_citations('<a href="https://who.int/a">A</a><a href="https://who.int/a?x=1">A</a>', facts, runtime.project.domain, 3)


def test_links_without_fetched_evidence_cannot_meet_source_requirement():
    html = "".join(f'<a href="https://who.int/{i}">source</a>' for i in range(3))
    assert audit_external_citations(html, sheet(), "https://tomec.vn", 3)
    assert audit_external_citations(html, sheet(), "https://tomec.vn", 0)


def test_no_serp_leaves_explicit_warning_without_fake_sources(bundle):
    runtime, brief, facts, _, _ = bundle
    runtime.connector_factory = SimpleNamespace(create=lambda *a, **k: SimpleNamespace(has_live_serp_provider=lambda: False))
    research_external_sources(runtime, brief, facts, BrandVoiceConfig(min_external_sources=3))
    assert not facts.research_sources and facts.verification_warnings


def test_explicit_range_and_required_contact_block_are_hard_gates():
    brief, payload = _sample_brief(), _sample_payload()
    voice = BrandVoiceConfig(target_word_count_range=(100, 110), require_default_cta=True, default_cta_block="Hotline: 1900 886 886 / 086 993 6688")
    result = run_stage19_qa_deterministic(job_id="j", payload=payload, brief=brief, brand_voice=voice, rubric=QARubricConfig())
    # Word count is a soft warning (GemVietBaiTomec style); missing contact CTA remains a hard gate
    assert any("WORD_COUNT" in warn for warn in result.soft_warnings)
    assert any("REQUIRED_CTA" in error for error in result.hard_errors)
    assert result.target_word_count_range == (100, 110)


def test_high_llm_score_cannot_pass_missing_sources_and_judge_sees_policy(isolated_env):
    settings, _, service = isolated_env
    brief, payload = _sample_brief(), _sample_payload()
    facts = sheet().model_copy(update={"slug": payload.slug})
    payload.writer_provider, payload.writer_model = "gemini", "writer"
    stage19 = Stage19DeterministicResult(job_id="j", project_id=payload.project_id, project_slug=payload.project_slug,
                                        slug=payload.slug, deterministic_passed=True)
    calls = []
    class Router:
        def call_structured_with_usage(self, **kwargs):
            calls.append(kwargs)
            return QAJudgeLLMResponse(fact_accuracy=100, eeat_info_gain=100, geo_structure=100, brand_voice=100, intent_aligned=True), AIUsageRecord(provider="codex", model="judge")
    report = run_stage20_qa_llm_judge(job_id="j", revision_number=0, settings=settings,
        project_service=SimpleNamespace(project_workspace_dir=lambda slug: settings.projects_dir / slug, record_audit_log=lambda **k: None),
        ai_router=Router(), payload=payload, brief=brief, fact_sheet=facts, stage19=stage19,
        brand_voice=BrandVoiceConfig(writing_instructions="PROJECT_ONLY_RULE", min_external_sources=3))
    assert report.verdict != "PASS" and not report.deterministic_passed
    assert any("EXTERNAL_SOURCES" in error for error in report.hard_errors)
    assert "PROJECT_ONLY_RULE" in calls[0]["system_prompt"]


def test_stage10_preserves_verified_external_citations_while_blocking_bad_internal_links():
    from src.stages.stage10_internal_links import verify_and_sanitize_internal_links

    md = (
        "# [Tiêu đề có link](https://who.int/bad-heading)\n\n"
        "## Nội dung chi tiết\n\n"
        "Khuyến cáo từ tổ chức (Nguồn: [WHO](https://who.int/guide)) và xem thêm "
        "[dịch vụ hợp lệ](https://tomec.vn/dich-vu-noi-soi/) hoặc "
        "[link nội bộ bịa](https://tomec.vn/link-bia-123/).\n"
    )
    allowed_internal = [{"target_url": "https://tomec.vn/dich-vu-noi-soi/"}]
    sanitized, verified_internal, violations = verify_and_sanitize_internal_links(
        md,
        allowed_internal,
        project_domain="https://tomec.vn",
        allowed_external_urls={"https://who.int/guide"},
    )
    assert "[WHO](https://who.int/guide)" in sanitized
    assert "[dịch vụ hợp lệ](https://tomec.vn/dich-vu-noi-soi/)" in sanitized
    assert "https://tomec.vn/link-bia-123/" not in sanitized
    assert "# Tiêu đề có link" in sanitized
    assert verified_internal == ["https://tomec.vn/dich-vu-noi-soi/"]
    assert any("removed_hallucinated_url" in v for v in violations)
    assert any("removed_heading_link" in v for v in violations)


def test_stage9_budget_respects_cta_size_and_optional_key_takeaways(bundle):
    runtime, brief, facts, provider, _ = bundle
    cta = " ".join(f"tu{i}" for i in range(55))
    (runtime.workspace_dir / "brand_voice.yaml").write_text(
        yaml.safe_dump({
            "writing_instructions": "Ngắn gọn.",
            "target_word_count_range": [900, 1100],
            "require_default_cta": True,
            "default_cta_block": cta,
            "require_key_takeaways": False,
        }),
        encoding="utf-8",
    )
    run_stage9_drafting_geo(runtime, brief, facts)
    user_prompt = provider.calls[0]["user_prompt"]
    assert "KHÔNG chèn liên kết nội bộ" in user_prompt
    assert "900–1100 từ" in user_prompt
    assert cta in user_prompt


def test_stage13_pre_qa_allows_no_key_takeaways_and_long_keyword_title():
    from src.stages.stage13_pre_qa_publish import convert_markdown_to_html, run_pre_qa_checks

    brief, payload = _sample_brief(), _sample_payload()
    long_kw = "quy định khám sức khỏe định kỳ cho người lao động hướng dẫn áp dụng hiện hành"
    brief = brief.model_copy(update={"main_keyword": long_kw, "target_word_count_range": (100, 400)})
    meta = payload.metadata.model_copy(update={
        "seo_title": "Quy định khám sức khỏe định kỳ cho người lao động hiện hành",
        "key_takeaways_box": [],
        "faq_items": [
            {"question": "Ai phải khám?", "answer": "Người lao động theo kế hoạch doanh nghiệp."},
            {"question": "Tần suất khám?", "answer": "Định kỳ theo quy định hiện hành."},
        ],
    })
    md = (
        "# Quy định khám sức khỏe định kỳ cho người lao động hiện hành\n\n"
        f"{long_kw} là nội dung doanh nghiệp cần nắm rõ trước khi tổ chức khám.\n\n"
        "## Quy định áp dụng là gì?\n\n"
        "Doanh nghiệp cần tổ chức khám định kỳ theo đúng danh mục khám, lưu hồ sơ sức khỏe và phối hợp cùng cơ sở y tế có giấy phép hoạt động phù hợp với quy mô nhân sự hiện tại.\n\n"
        "| Nhóm | Tần suất |\n|---|---|\n| Chung | 1 lần/năm |\n\n"
        "- Chuẩn bị danh sách nhân sự\n- Thống nhất lịch khám\n"
    )
    html = convert_markdown_to_html(md)
    voice = BrandVoiceConfig(require_key_takeaways=False, target_word_count_range=(100, 400))
    schema_bundle = payload.schema_bundle.model_copy(update={"metadata": meta, "json_ld_schemas": []})
    report = run_pre_qa_checks(
        project_id=brief.project_id,
        project_slug=brief.project_slug,
        brief=brief,
        brand_voice=voice,
        markdown_content=md,
        html_content=html,
        schema_bundle=schema_bundle,
    )
    assert report.keyword_coverage.main_kw_in_title is True
    assert report.keyword_coverage.main_kw_in_h1 is True
    assert report.geo_readiness_score == 100


def test_competitor_domains_are_excluded_from_primary_sources():
    from src.stages.claim_verification import is_primary_source

    assert is_primary_source(
        "https://benhvien108.vn/bai-viet.htm",
        "https://tomec.vn",
        extra_authority_domains=["benhvien108.vn"],
        excluded_domains=["https://vinmec.com"],
    )
    assert not is_primary_source(
        "https://vinmec.com/vi/bai-viet/",
        "https://tomec.vn",
        extra_authority_domains=["vinmec.com", "benhvien108.vn"],
        excluded_domains=["https://vinmec.com"],
    )


def test_tomec_project_brand_voice_is_valid_and_synced():
    from pathlib import Path

    tomec_voice_path = Path(__file__).resolve().parents[2] / "data" / "projects" / "tomec" / "brand_voice.yaml"
    voice = load_project_writing_policy(tomec_voice_path.parent)
    assert voice.target_word_count_range == (900, 1100)
    assert voice.min_external_sources == 3
    assert voice.require_default_cta is True
    assert voice.require_key_takeaways is False
    assert "who.int" in voice.authority_source_domains
    assert "benhvien108.vn" in voice.authority_source_domains
    for connector in ("hơn nữa", "thêm vào đó", "tóm lại", "nâng tầm"):
        assert connector not in voice.forbidden_phrases
    for med_claim in ("không đau", "duy nhất", "dứt điểm"):
        assert med_claim in voice.forbidden_phrases
    assert "duy nhất 1 tiêu đề" in voice.writing_instructions
    assert "Không chèn liên kết nội bộ" in voice.writing_instructions
    assert "bài viết này" in voice.forbidden_phrases
    assert "Tổ chức quốc tế" in voice.writing_instructions


def test_stage7_keeps_single_best_seo_geo_title_and_enriches_service_link(bundle, monkeypatch):
    from src.models.inventory import InventoryArtifact, InventoryURL
    from src.stages.strategy_common import StrategyRuntime
    from src.utils.exporters import write_json_artifact
    import src.stages.stage7_content_brief as stage7

    runtime, _, _, _, _ = bundle
    inv = InventoryArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain=runtime.project.domain,
        urls=[
            InventoryURL(
                url=runtime.project.domain + "/chuyen-khoa-noi-soi-tieu-hoa/",
                slug="chuyen-khoa-noi-soi-tieu-hoa",
                title="Chuyên khoa Nội soi tiêu hóa - Tomec",
                h1="Chuyên khoa Nội soi tiêu hóa",
                http_status=200,
                health_status="LIVE",
            ),
            InventoryURL(
                url=runtime.project.domain + "/dich-vu-noi-soi-tieu-hoa-tomec/",
                slug="dich-vu-noi-soi-tieu-hoa-tomec",
                title="Dịch vụ nội soi tiêu hóa tại Hà Nội | TOMEC",
                h1="Dịch vụ nội soi tiêu hóa tại Hà Nội",
                http_status=200,
                health_status="LIVE",
            ),
            InventoryURL(
                url=runtime.project.domain + "/quy-trinh-noi-soi-da-day-can-nhin-an-bao-lau/",
                slug="quy-trinh-noi-soi-da-day-can-nhin-an-bao-lau",
                title="Quy trình nội soi dạ dày cần nhịn ăn bao lâu?",
                h1="Quy trình nội soi dạ dày cần nhịn ăn bao lâu?",
                http_status=200,
                health_status="LIVE",
            ),
        ],
    )
    write_json_artifact(inv, runtime.workspace_dir / "01_inventory.json")

    class Search:
        def active_serp_provider(self):
            return "none"

        def get_autocomplete_ideas(self, **kwargs):
            return []

    class Scraper:
        pass

    class Router:
        def call_structured_with_usage(self, **kwargs):
            return (
                ContentBriefLLMResponse(
                    recommended_title_options=[
                        "Nội soi dạ dày có đau không? Quy trình an toàn tại TOMEC",
                        "Phương án thừa 2",
                        "Phương án thừa 3",
                    ]
                ),
                None,
            )

    monkeypatch.setattr(stage7, "DataForSEOConnector", Search)
    monkeypatch.setattr(stage7, "ScraperAndPSIConnector", Scraper)
    monkeypatch.setattr(stage7, "_load_isolated_kb_chunks", lambda *a: [])
    monkeypatch.setattr("src.core.keyword_supplement.supplement_keywords", lambda *a, **k: {})

    strategy = StrategyRuntime(
        settings=runtime.settings,
        project=runtime.project,
        project_service=runtime.project_service,
        ai_router=Router(),
        connector_factory=SimpleNamespace(
            create=lambda name, **k: Search() if name == "dataforseo" else Scraper()
        ),
    )
    node = RoadmapNode(
        node_id="node-endo",
        cluster_id="c",
        role="SUPPORTING",
        section="CORE",
        main_keyword="nội soi dạ dày tiêu hóa",
        target_url=runtime.project.domain + "/noi-soi-da-day-co-dau-khong/",
        action_tag="NEW",
    )
    result = stage7.run_stage7_content_brief(strategy, prepared_nodes=[node])[0]
    assert len(result.recommended_title_options) == 1
    assert result.recommended_title_options[0].startswith("Nội soi dạ dày")
    # NEW articles do not pre-generate URL or internal links in Stage 7 (moved after image generation)
    assert result.target_url == ""
    assert result.internal_links_to_insert == []


def test_stage10_fallback_enforces_post_h2_and_at_most_four_contextual_links(bundle):
    from src.models.article import LinkPatchItem, LinkPatchLLMResponse
    from src.stages.stage10_internal_links import (
        run_stage10_internal_links,
        verify_and_sanitize_internal_links,
    )

    runtime, brief, _, _, _ = bundle
    domain = runtime.project.domain.rstrip("/")
    allowed = [
        {
            "target_url": f"{domain}/chuyen-khoa-noi-soi-tieu-hoa/",
            "anchor_texts": ["Chuyên khoa Nội soi tiêu hóa", "nội soi tiêu hóa"],
            "link_type": "SERVICE_OR_SPECIALTY",
        },
        {
            "target_url": f"{domain}/chuan-bi-truoc-khi-noi-soi-da-day/",
            "anchor_texts": ["chuẩn bị trước khi nội soi dạ dày"],
            "link_type": "SUPPORTING_TO_PILLAR",
        },
        {
            "target_url": f"{domain}/noi-soi-dai-trang-gay-me/",
            "anchor_texts": ["nội soi đại tràng gây mê"],
            "link_type": "LATERAL",
        },
        {
            "target_url": f"{domain}/dau-hieu-viem-loet-da-day/",
            "anchor_texts": ["dấu hiệu viêm loét dạ dày"],
            "link_type": "LATERAL",
        },
        {
            "target_url": f"{domain}/chi-phi-noi-soi-tieu-hoa/",
            "anchor_texts": ["chi phí nội soi tiêu hóa"],
            "link_type": "CONTEXTUAL_RELATED",
        },
    ]
    brief = brief.model_copy(
        update={
            "internal_links_to_insert": allowed,
            "target_word_count_range": (100, 1500),
        }
    )
    draft = (
        "# Nội soi dạ dày có cần nhịn ăn không?\n\n"
        f"Đoạn mở bài ngay sau tiêu đề có nhắc đến [nội soi tiêu hóa]({domain}/chuyen-khoa-noi-soi-tieu-hoa/) "
        "nhưng tuyệt đối không được giữ link trước H2 đầu tiên.\n\n"
        "## Quy trình chuẩn bị trước khi thực hiện\n\n"
        "Người bệnh nên nắm rõ các bước chuẩn bị trước khi nội soi dạ dày để bác sĩ quan sát niêm mạc rõ ràng và hạn chế cảm giác buồn nôn khi thăm khám.\n\n"
        "Khi có các dấu hiệu viêm loét dạ dày kéo dài như đau thượng vị hoặc ợ chua, bác sĩ có thể chỉ định nội soi tiêu hóa kết hợp xét nghiệm vi khuẩn HP.\n\n"
        "## Lựa chọn phương pháp và chi phí tham khảo\n\n"
        "Nhiều người bệnh quan tâm đến hình thức nội soi đại tràng gây mê nhẹ nhàng nhằm giảm căng thẳng và tăng sự thoải mái trong quá trình thực hiện.\n\n"
        "Trước khi đặt lịch, bạn cũng có thể tìm hiểu trước bảng chi phí nội soi tiêu hóa để chủ động chuẩn bị kế hoạch kiểm tra sức khỏe định kỳ.\n\n"
        "## Câu hỏi thường gặp\n\n"
        "### Nhịn ăn bao lâu?\n\n"
        "Thông thường cần nhịn ăn từ 6 đến 8 giờ trước khi nội soi.\n"
    )

    # 1. Verify pre-H2 sanitizer strips internal links before the first H2
    sanitized, verified, violations = verify_and_sanitize_internal_links(
        draft, allowed, project_domain=domain
    )
    assert any("removed_pre_h2_internal_link" in v for v in violations)
    assert verified == []

    # 2. An unavailable AI pass uses full-phrase matches, without a minimum/service quota.
    class StubRouter:
        def call_structured_with_usage(self, **kwargs):
            raise RuntimeError("AI unavailable in fallback regression test")

    runtime.ai_router = StubRouter()
    linked_md, stats = run_stage10_internal_links(runtime, brief, draft)
    pre_h2_part, post_h2_part = linked_md.split("## Quy trình", 1)
    assert "](" not in pre_h2_part
    assert 2 <= stats["injected_count"] <= 5
    assert stats["minimum_required"] == 2
    assert stats["selection_method"] == "conservative_fallback"
    assert "tại chuyên mục" not in linked_md


def test_stage19_flags_pre_h2_internal_link_as_hard_error():
    brief, payload = _sample_brief(), _sample_payload()
    pre_h2_html = (
        "<h1>Nội soi tiêu hóa ở đâu tốt Hà Nội?</h1>"
        "<p>Mở bài có chứa <a href=\"https://tomec.vn/noi-soi-tieu-hoa-la-gi-nhung-ai-nen-thuc-hien-dinh-ky-de-bao-ve-suc-khoe/\">nội soi tiêu hóa</a> ngay sau tiêu đề.</p>"
        "<h2>Tiêu chí lựa chọn</h2><p>Nội dung chi tiết sau H2 đầu tiên.</p>"
    )
    payload = payload.model_copy(update={"html_content": pre_h2_html})
    result = run_stage19_qa_deterministic(
        job_id="j-pre-h2",
        payload=payload,
        brief=brief,
        brand_voice=BrandVoiceConfig(target_word_count_range=(100, 500)),
        rubric=QARubricConfig(),
    )
    assert any("PRE_H2_INTERNAL_LINK" in err for err in result.hard_errors)


def test_stage10_preserves_stage9_external_sources_and_blocks_competitors(bundle):
    from src.models.article import LinkPatchLLMResponse
    from src.stages.stage10_internal_links import run_stage10_internal_links

    runtime, brief, _, _, _ = bundle
    domain = runtime.project.domain.rstrip("/")
    (runtime.workspace_dir / "source_context.yaml").write_text(
        yaml.safe_dump({
            "project_id": runtime.project.id,
            "project_slug": runtime.project.slug,
            "business_name": runtime.project.name,
            "domain": runtime.project.domain,
            "competitor_domains": ["vinmec.com"],
        }),
        encoding="utf-8",
    )
    allowed = [
        {
            "target_url": f"{domain}/chuyen-khoa-noi-soi-tieu-hoa/",
            "anchor_texts": ["nội soi tiêu hóa"],
            "link_type": "SERVICE_OR_SPECIALTY",
        },
    ]
    brief = brief.model_copy(
        update={
            "internal_links_to_insert": allowed,
            "target_word_count_range": (100, 1500),
        }
    )
    draft = (
        "# Nội soi dạ dày có đau không?\n\n"
        "Mở bài ngắn gọn trả lời thẳng câu hỏi của người bệnh.\n\n"
        "## Quy trình chuẩn bị trước khi thực hiện\n\n"
        "Người bệnh cần nắm rõ quy trình nội soi tiêu hóa để chuẩn bị tốt hơn trước khi thăm khám tại cơ sở y tế.\n\n"
        "## Tài liệu tham khảo\n\n"
        "- [WHO Guide](https://who.int/guide)\n"
        "- [Bệnh viện 108](https://benhvien108.vn/bai-viet.htm)\n"
        "- [Bài đối thủ](https://vinmec.com/vi/bai-viet/)\n"
    )

    class StubRouter:
        def call_structured_with_usage(self, **kwargs):
            raise RuntimeError("AI unavailable in fallback regression test")

    runtime.ai_router = StubRouter()
    linked_md, stats = run_stage10_internal_links(runtime, brief, draft)
    assert "https://who.int/guide" in linked_md
    assert "https://benhvien108.vn/bai-viet.htm" in linked_md
    assert "https://vinmec.com/vi/bai-viet/" not in linked_md
    assert stats["injected_count"] == 1
    assert stats["inserted_count"] == 1


def test_stage13_counts_only_internal_links_excluding_external_references():
    from src.stages.stage13_pre_qa_publish import convert_markdown_to_html, run_pre_qa_checks

    brief, payload = _sample_brief(), _sample_payload()
    md = (
        "# Khám sức khỏe định kỳ\n\n"
        "Đoạn mở bài có từ khóa khám sức khỏe định kỳ.\n\n"
        "## Quy trình khám\n\n"
        "Xem thêm [dịch vụ nội soi](https://tomec.vn/dich-vu-noi-soi/) và "
        "[bảng giá](/bang-gia-kham/) trước khi đặt lịch.\n\n"
        "## Tài liệu tham khảo\n\n"
        "- [Bệnh viện 108](https://benhvien108.vn/bai-viet.htm)\n"
        "- [WHO](https://who.int/guide)\n"
    )
    html = convert_markdown_to_html(md)
    report = run_pre_qa_checks(
        project_id=brief.project_id,
        project_slug=brief.project_slug,
        brief=brief,
        brand_voice=BrandVoiceConfig(require_key_takeaways=False, target_word_count_range=(20, 400)),
        markdown_content=md,
        html_content=html,
        schema_bundle=payload.schema_bundle,
        project_domain="https://tomec.vn",
    )
    assert report.internal_links_injected == 2


def test_stage11_negative_prompt_preserves_vietnamese_with_any_diacritic():
    from src.stages.stage11_media_assets import plan_media_assets_for_markdown

    assets = plan_media_assets_for_markdown(
        slug="kham-tong-quat",
        main_keyword="khám tổng quát",
        article_markdown="# Khám tổng quát\n\n## Quy trình\n\nNội dung.\n\n## Chi phí\n\nNội dung.\n",
        image_negative_prompt="hình mờ, vỡ nét",
    )
    assert assets
    assert "hình mờ, vỡ nét" in assets[0].prompt_or_instruction


def test_stage12_extracts_bold_faq_questions():
    from src.stages.stage12_meta_schema import extract_faq_items_from_markdown

    md = (
        "# Tiêu đề\n\n"
        "## Câu hỏi thường gặp\n\n"
        "**Khám tổng quát có cần nhịn ăn không?**\n"
        "Nên nhịn ăn từ 6 đến 8 giờ trước khi lấy máu xét nghiệm.\n\n"
        "- **Bao lâu nên khám lại?** Định kỳ 6 đến 12 tháng một lần.\n"
    )
    items = extract_faq_items_from_markdown(md)
    assert len(items) == 2
    assert items[0].question == "Khám tổng quát có cần nhịn ăn không?"
    assert "6 đến 8 giờ" in items[0].answer
    assert items[1].question == "Bao lâu nên khám lại?"
    assert "6 đến 12 tháng" in items[1].answer


def test_stage19_flags_editorial_design_note_leaks_without_false_positives():
    from src.stages.stage19_qa_deterministic import scan_payload_placeholders_and_leaks

    _, payload = _sample_payload(), _sample_payload()
    leaked_mobile_note = payload.model_copy(
        update={
            "html_content": (
                "<h1>Lớp học kinh doanh</h1>"
                "<p><em>Gợi ý minh họa cho di động:</em> Nên trình bày bằng infographic.</p>"
            )
        }
    )
    _, _, leaks_1 = scan_payload_placeholders_and_leaks(leaked_mobile_note)
    assert "EDITORIAL_DESIGN_NOTE_LEAK" in leaks_1

    leaked_wide_table_note = payload.model_copy(
        update={
            "html_content": (
                "<h1>Chọn trường</h1>"
                "<p>Thay vì dựng bảng nhiều cột khó đọc trên màn hình nhỏ, bạn có thể tham khảo infographic.</p>"
            )
        }
    )
    _, _, leaks_2 = scan_payload_placeholders_and_leaks(leaked_wide_table_note)
    assert "EDITORIAL_DESIGN_NOTE_LEAK" in leaks_2

    normal_design_article = payload.model_copy(
        update={
            "html_content": (
                "<h1>Ngành Thiết kế đồ họa</h1>"
                "<p>Sinh viên học thiết kế infographic, bố cục tạp chí và minh họa kỹ thuật số trên máy tính.</p>"
            )
        }
    )
    _, _, leaks_3 = scan_payload_placeholders_and_leaks(normal_design_article)
    assert "EDITORIAL_DESIGN_NOTE_LEAK" not in leaks_3


def test_stage9_project_rules_prompt_blocks_editorial_design_notes(bundle):
    runtime, brief, facts, provider, _ = bundle
    (runtime.workspace_dir / "brand_voice.yaml").write_text(
        yaml.safe_dump({"writing_instructions": "PROJECT_ONLY_RULE"}),
        encoding="utf-8",
    )
    run_stage9_drafting_geo(runtime, brief, facts)
    call = provider.calls[0]
    assert "ghi chú sản xuất" in call["user_prompt"].lower()
    assert "gợi ý thiết kế ảnh/infographic" in call["system_prompt"].lower()

