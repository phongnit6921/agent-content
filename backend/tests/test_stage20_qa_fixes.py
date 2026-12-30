"""Regression tests for Stage 8 frontmatter filtering & Stage 20 QA false-positive hallucination fixes."""

from __future__ import annotations

from src.models.article import (
    ArticleMetadata,
    BrandVoiceConfig,
    ClaimVerification,
    FactSheet,
    FinalArticlePayload,
    KeywordCoverage,
    PreQAReport,
    ResearchSource,
    SchemaBundle,
    VerifiedFact,
)
from src.models.brief import ContentBrief
from src.models.ai import AIUsageRecord
from src.models.orchestrator import QAJudgeLLMResponse, Stage19DeterministicResult
from src.prompts import load_prompt_template
from src.stages.editorial_research import research_sources_prompt
from src.stages.stage8_grounding import _extract_fact_statements
from src.stages.stage20_qa_llm_judge import (
    _collect_allowed_internal_url_keys,
    _format_allowed_internal_links,
    _is_false_positive_internal_link_flag,
    run_stage20_qa_llm_judge,
    select_relevant_facts_for_window,
)


def _sample_brief() -> ContentBrief:
    return ContentBrief(
        project_id="proj-1",
        project_slug="tomec",
        node_id="node_329",
        slug="noi-soi-tieu-hoa-o-dau-tot-ha-noi",
        target_url="https://tomec.vn/noi-soi-tieu-hoa-o-dau-tot-ha-noi/",
        action_tag="NEW",
        page_type="Comparison",
        search_intent="Commercial",
        main_keyword="nội soi tiêu hóa ở đâu tốt hà nội",
        internal_links_to_insert=[
            {
                "target_url": "https://tomec.vn/noi-soi-tieu-hoa-la-gi-nhung-ai-nen-thuc-hien-dinh-ky-de-bao-ve-suc-khoe/",
                "anchor_texts": ["nội soi tiêu hóa là gì"],
                "link_type": "SUPPORTING_TO_PILLAR",
            },
            {
                "target_url": "https://tomec.vn/bao-gia-kham-suc-khoe-doanh-nghiep-cac-yeu-to-quyet-dinh-chi-phi/",
                "anchor_texts": ["báo giá khám sức khỏe doanh nghiệp"],
                "link_type": "LATERAL",
            },
        ],
    )


def _sample_payload() -> FinalArticlePayload:
    meta = ArticleMetadata(
        seo_title="Nội soi tiêu hóa ở đâu tốt Hà Nội?",
        meta_description="Tiêu chí chọn địa chỉ nội soi tiêu hóa uy tín tại Hà Nội.",
        url_slug="noi-soi-tieu-hoa-o-dau-tot-ha-noi",
        focus_keyword="nội soi tiêu hóa ở đâu tốt hà nội",
    )
    return FinalArticlePayload(
        project_id="proj-1",
        project_slug="tomec",
        node_id="node_329",
        slug="noi-soi-tieu-hoa-o-dau-tot-ha-noi",
        action_tag="NEW",
        target_url="https://tomec.vn/noi-soi-tieu-hoa-o-dau-tot-ha-noi/",
        metadata=meta,
        markdown_content="# Test\n\nBody.",
        html_content="<h1>Test</h1><p>Body.</p>",
        schema_bundle=SchemaBundle(
            project_id="proj-1",
            project_slug="tomec",
            node_id="node_329",
            slug="noi-soi-tieu-hoa-o-dau-tot-ha-noi",
            metadata=meta,
        ),
        pre_qa_report=PreQAReport(
            project_id="proj-1",
            project_slug="tomec",
            node_id="node_329",
            slug="noi-soi-tieu-hoa-o-dau-tot-ha-noi",
            passed=True,
            word_count=1800,
            keyword_coverage=KeywordCoverage(),
        ),
    )


def test_stage8_extract_fact_statements_skips_frontmatter_and_html_comments() -> None:
    chunk = (
        "[DNA > 1. Doanh nghiệp]\n"
        "---\n"
        'tags: ["sản-phẩm", "y-khoa"]\n'
        "product_key: noi-soi-tieu-hoa-tomec\n"
        "<!-- taki:auto -->\n"
        "- Địa chỉ: 36-38 Lê Văn Hưu, Phường Cửa Nam, Hà Nội · Tổng đài 1900 886 886 (24/7) · info@tomec.vn\n"
    )
    items = _extract_fact_statements(chunk, max_items=6)
    extracted_texts = [stmt for stmt, _q, _h in items]
    assert len(extracted_texts) == 1
    assert "36-38 Lê Văn Hưu" in extracted_texts[0]
    assert "1900 886 886 (24/7)" in extracted_texts[0]


def test_stage20_select_relevant_facts_preserves_core_dna_facts_and_drops_noise() -> None:
    facts: list[VerifiedFact] = [
        VerifiedFact(
            fact_id="fact_noise_1",
            fact='tags: ["sản-phẩm"]',
            source_file="knowledge_base/service.md",
            source_quote='tags: ["sản-phẩm"]',
        ),
        VerifiedFact(
            fact_id="fact_noise_2",
            fact="<!-- taki:auto -->",
            source_file="knowledge_base/service.md",
            source_quote="<!-- taki:auto -->",
        ),
    ]
    # Add 35 high-overlap filler facts so a naive top-28 cutoff would drop the address fact
    for i in range(1, 36):
        facts.append(
            VerifiedFact(
                fact_id=f"fact_fill_{i:02d}",
                fact=f"Nội soi tiêu hóa công nghệ NBI máy Olympus CV-190 mục số {i}",
                source_file="knowledge_base/service.md",
                source_quote=f"Nội soi tiêu hóa công nghệ NBI mục số {i}",
            )
        )
    facts.append(
        VerifiedFact(
            fact_id="fact_dna_contact",
            fact="Địa chỉ: 36-38 Lê Văn Hưu, Phường Cửa Nam, Hà Nội · Tổng đài 1900 886 886 (24/7) · info@tomec.vn",
            source_file="knowledge_base/tomec-dna-tong-quan.md",
            source_quote="- Địa chỉ: 36-38 Lê Văn Hưu, Phường Cửa Nam, Hà Nội · Tổng đài 1900 886 886 (24/7)",
            heading_context="DNA · TOMEC > 1. Doanh nghiệp",
        )
    )
    sheet = FactSheet(
        project_id="proj-1",
        project_slug="tomec",
        node_id="node_329",
        slug="noi-soi-tieu-hoa-o-dau-tot-ha-noi",
        action_tag="NEW",
        verified_facts=facts,
    )

    rendered = select_relevant_facts_for_window(
        "Nội soi tiêu hóa công nghệ NBI máy Olympus CV-190 tại Hà Nội.",
        sheet,
        max_facts=28,
    )
    assert "36-38 Lê Văn Hưu" in rendered
    assert "1900 886 886 (24/7)" in rendered
    assert "fact_noise_1" not in rendered
    assert "fact_noise_2" not in rendered


def test_stage20_internal_link_whitelist_prompt_and_false_positive_filter() -> None:
    brief = _sample_brief()
    payload = _sample_payload()
    sheet = FactSheet(
        project_id="proj-1",
        project_slug="tomec",
        node_id="node_329",
        slug=brief.slug,
        action_tag="NEW",
        verified_facts=[
            VerifiedFact(
                fact_id="fact_012",
                fact="Nội soi tiêu hóa — /dich-vu-noi-soi-tieu-hoa-tomec/",
                source_file="knowledge_base/tomec-dna-tong-quan.md",
                source_quote="| Nội soi tiêu hóa | /dich-vu-noi-soi-tieu-hoa-tomec/ |",
            )
        ],
    )

    formatted_links = _format_allowed_internal_links(brief, payload)
    assert "noi-soi-tieu-hoa-la-gi-nhung-ai-nen-thuc-hien-dinh-ky-de-bao-ve-suc-khoe" in formatted_links

    # Prompt template must accept `allowed_internal_links` cleanly
    _sys_p, user_tpl = load_prompt_template("stage20_qa_judge.txt")
    assert "{allowed_internal_links}" in user_tpl

    allowed_keys = _collect_allowed_internal_url_keys(brief, payload, sheet)

    # 1) False positive on Stage 10 internal link -> filtered out
    fp_flag = {
        "claim_in_article": "Xem thêm [nội soi tiêu hóa là gì](https://tomec.vn/noi-soi-tieu-hoa-la-gi-nhung-ai-nen-thuc-hien-dinh-ky-de-bao-ve-suc-khoe/) trước khi đặt lịch.",
        "issue": "Đường dẫn nội bộ không có trong 01_fact_sheet.json (có nguy cơ URL chưa xác thực hoặc tự tạo).",
    }
    assert _is_false_positive_internal_link_flag(fp_flag, allowed_keys) is True

    # 2) Genuine hallucinated URL NOT in whitelist -> kept
    bad_url_flag = {
        "claim_in_article": "Xem thêm [bài bịa](https://tomec.vn/url-khong-ton-tai-12345/) ngay.",
        "issue": "Đường dẫn nội bộ không có trong danh sách xác thực.",
    }
    assert _is_false_positive_internal_link_flag(bad_url_flag, allowed_keys) is False

    # 3) Genuine medical over-generalization flag -> kept
    med_flag = {
        "claim_in_article": "Theo ACS (2018) và USPSTF (2021), từ 45 tuổi trở lên tầm soát dạ dày – đại tràng định kỳ.",
        "issue": "Gộp và suy diễn mở rộng khuyến cáo tầm soát ung thư đại trực tràng sang cả chỉ định nội soi dạ dày định kỳ.",
    }
    assert _is_false_positive_internal_link_flag(med_flag, allowed_keys) is False


def test_stage20_select_relevant_facts_enforces_max_chars_and_keeps_core_facts() -> None:
    facts: list[VerifiedFact] = [
        VerifiedFact(
            fact_id="fact_dna",
            fact="Địa chỉ: 36-38 Lê Văn Hưu, Phường Cửa Nam, Hà Nội · Hotline 1900 886 886",
            source_file="knowledge_base/tomec-dna-tong-quan.md",
            source_quote="36-38 Lê Văn Hưu",
            heading_context="DNA · TOMEC > 1. Doanh nghiệp",
        ),
        VerifiedFact(
            fact_id="fact_relevant",
            fact="Phòng xét nghiệm đạt chuẩn ISO 15189:2022 vận hành hệ thống Roche Cobas 8000",
            source_file="knowledge_base/dich-vu-xet-nghiem-iso-15189.md",
            source_quote="ISO 15189:2022",
            heading_context="Xét nghiệm",
        ),
    ]
    for i in range(1, 45):
        facts.append(
            VerifiedFact(
                fact_id=f"fact_price_{i:02d}",
                fact=f"Giá Khám chuyên khoa gói {i} tại phòng khám theo bảng giá 28/09/2026: {i * 100}.000 đồng. " + ("Chi tiết danh mục khám không liên quan. " * 4),
                source_file="knowledge_base/bang-gia.md",
                source_quote="Bảng giá",
                heading_context=f"Bảng giá > Gói {i}",
                category="pricing",
            )
        )
    sheet = FactSheet(
        project_id="proj-1",
        project_slug="tomec",
        node_id="node_427",
        slug="gan-nhiem-mo-do-2-can-lam-xet-nghiem-gi",
        action_tag="NEW",
        verified_facts=facts,
        editorial_guardrails=[f"Quy chuẩn kiểm chứng y khoa số {i}: " + ("Nội dung quy chuẩn chi tiết. " * 6) for i in range(1, 15)],
        missing_info_warnings=["Chưa có giá gói xét nghiệm gan nhiễm mỡ riêng."],
        claim_verifications=[
            ClaimVerification(
                claim_text="Phòng xét nghiệm đạt chuẩn ISO 15189:2022",
                status="supported",
                source_url="knowledge_base/dich-vu-xet-nghiem-iso-15189.md",
                source_quote="Phòng xét nghiệm đạt ISO 15189:2022",
                reason="Khớp nguồn nội bộ.",
            )
        ],
    )
    window = "Gan nhiễm mỡ độ 2 cần làm xét nghiệm máu tại Phòng xét nghiệm đạt chuẩn ISO 15189:2022 với Roche Cobas 8000."
    rendered = select_relevant_facts_for_window(window, sheet, max_chars=4_000)
    assert len(rendered) <= 4_000
    assert "36-38 Lê Văn Hưu" in rendered
    assert "Roche Cobas 8000" in rendered
    assert "[ĐỐI CHIẾU NGUỒN: supported]" in rendered


def test_research_sources_prompt_enforces_max_chars_while_keeping_all_urls() -> None:
    sources = [
        ResearchSource(
            url=f"https://bachmai.gov.vn/bai-viet/gan-nhiem-mo-{i}",
            title=f"Bệnh viện Bạch Mai - Nguồn {i}",
            excerpt=(
                f"Đoạn mở đầu chung không liên quan lắm nguồn {i}. " * 30
                + f"\n\nXét nghiệm men gan AST, ALT, GGT và chỉ số FIB-4 giúp đánh giá gan nhiễm mỡ độ 2 nguồn {i}.\n\n"
                + ("Giờ làm việc thứ 2 đến thứ 6 footer bệnh viện. " * 40)
            ),
        )
        for i in range(1, 6)
    ]
    sheet = FactSheet(
        project_id="proj-1",
        project_slug="tomec",
        node_id="node_427",
        slug="gan-nhiem-mo-do-2-can-lam-xet-nghiem-gi",
        action_tag="NEW",
        research_sources=sources,
    )
    unbounded = research_sources_prompt(sheet)
    assert len(unbounded) > 12_000

    bounded = research_sources_prompt(
        sheet,
        max_chars=8_000,
        query="gan nhiễm mỡ độ 2 xét nghiệm men gan AST ALT GGT FIB-4",
    )
    assert len(bounded) <= 8_000
    for s in sources:
        assert s.url in bounded
    assert "FIB-4" in bounded


def test_stage20_judge_prompt_stays_within_max_ai_prompt_chars_on_heavy_context(isolated_env) -> None:
    from pathlib import Path
    from types import SimpleNamespace
    from src.stages.writing_policy import load_project_writing_policy

    settings, _, _ = isolated_env
    tomec_dir = Path(__file__).resolve().parents[2] / "data" / "projects" / "tomec"
    voice = (
        load_project_writing_policy(tomec_dir)
        if (tomec_dir / "brand_voice.yaml").is_file()
        else BrandVoiceConfig(writing_instructions="Quy tắc chi tiết. " * 250, min_external_sources=3)
    )
    brief = _sample_brief().model_copy(
        update={
            "slug": "gan-nhiem-mo-do-2-can-lam-xet-nghiem-gi",
            "main_keyword": "gan nhiễm mỡ độ 2 cần làm xét nghiệm gì",
            "information_gain_angles": ["Góc nhìn chuyên sâu " * 20 for _ in range(4)],
        }
    )
    article_md = (
        "# Gan nhiễm mỡ độ 2 cần làm xét nghiệm gì?\n\n"
        + ("Người bị gan nhiễm mỡ độ 2 cần làm xét nghiệm máu AST ALT GGT, mỡ máu, đường huyết và FIB-4. " * 65)
        + "\n\n## Tài liệu tham khảo\n\n"
        + "\n".join(f"- [Nguồn {i}](https://bachmai.gov.vn/nguon-{i})" for i in range(1, 6))
    )
    payload = _sample_payload().model_copy(
        update={
            "slug": brief.slug,
            "markdown_content": article_md,
            "html_content": "<h1>Gan nhiễm mỡ độ 2</h1>" + "".join(
                f'<a href="https://bachmai.gov.vn/nguon-{i}">Nguồn {i}</a>' for i in range(1, 6)
            ),
            "writer_provider": "gemini",
            "writer_model": "gemini-4-neon-medium",
        }
    )
    facts = FactSheet(
        project_id=payload.project_id,
        project_slug=payload.project_slug,
        node_id=payload.node_id,
        slug=payload.slug,
        action_tag="NEW",
        verified_facts=[
            VerifiedFact(
                fact_id="fact_dna",
                fact="Địa chỉ: 36-38 Lê Văn Hưu, Phường Cửa Nam, Hà Nội · Hotline 1900 886 886",
                source_file="knowledge_base/tomec-dna-tong-quan.md",
                source_quote="36-38 Lê Văn Hưu",
                heading_context="DNA · TOMEC > 1. Doanh nghiệp",
            ),
            *[
                VerifiedFact(
                    fact_id=f"fact_{i:03d}",
                    fact=f"Dữ kiện bảng giá gói {i}: " + ("Mô tả chi tiết hạng mục khám chuyên khoa. " * 5),
                    source_file="knowledge_base/bang-gia.md",
                    source_quote="Bảng giá",
                    heading_context=f"Bảng giá > Mục {i}",
                )
                for i in range(1, 45)
            ],
        ],
        editorial_guardrails=[f"Quy chuẩn y khoa {i}: " + ("Yêu cầu kiểm chứng chi tiết. " * 8) for i in range(1, 16)],
        research_sources=[
            ResearchSource(
                url=f"https://bachmai.gov.vn/nguon-{i}",
                title=f"Bệnh viện Bạch Mai {i}",
                excerpt=("Nội dung nguồn y khoa gan nhiễm mỡ độ 2 AST ALT GGT FIB-4. " * 70)[:4200],
            )
            for i in range(1, 6)
        ],
    )
    stage19 = Stage19DeterministicResult(
        job_id="job_heavy",
        project_id=payload.project_id,
        project_slug=payload.project_slug,
        slug=payload.slug,
        deterministic_passed=True,
    )
    calls: list[dict] = []

    class CapturingRouter:
        def call_structured_with_usage(self, **kwargs):
            calls.append(kwargs)
            return (
                QAJudgeLLMResponse(
                    fact_accuracy=90,
                    eeat_info_gain=90,
                    geo_structure=90,
                    brand_voice=90,
                    intent_aligned=True,
                ),
                AIUsageRecord(provider="codex", model="gpt-5-codex"),
            )

    report = run_stage20_qa_llm_judge(
        job_id="job_heavy",
        revision_number=0,
        settings=settings,
        project_service=SimpleNamespace(
            project_workspace_dir=lambda slug: settings.projects_dir / slug,
            record_audit_log=lambda **k: None,
        ),
        ai_router=CapturingRouter(),
        payload=payload,
        brief=brief,
        fact_sheet=facts,
        brand_voice=voice,
        stage19=stage19,
    )
    assert report.verdict == "PASS"
    assert len(calls) == 1
    total_chars = len(calls[0]["system_prompt"]) + len(calls[0]["user_prompt"])
    assert total_chars <= settings.max_ai_prompt_chars
    assert "36-38 Lê Văn Hưu" in calls[0]["user_prompt"]
    for i in range(1, 6):
        assert f"https://bachmai.gov.vn/nguon-{i}" in calls[0]["user_prompt"]
