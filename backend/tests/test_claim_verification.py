"""Research must fetch evidence, preserve uncertainty, and avoid repeated paid checks."""
from types import SimpleNamespace

import pytest

from src.models.article import FactSheet, VerifiedFact
from src.models.brief import ContentBrief
from src.stages.claim_verification import EvidenceComparison, is_primary_source, verify_article_claims
from src.stages.content_common import ContentRuntime
from src.stages.stage20_qa_llm_judge import audit_article_claims_against_fact_sheet

CLAIM = "Nghị định 12/2022 quy định trách nhiệm của người sử dụng lao động."
QUOTE = "Văn bản này quy định trách nhiệm của người sử dụng lao động trong hoạt động được điều chỉnh."
URL = "https://vbpl.vn.gov.vn/van-ban/12-2022"


@pytest.fixture
def research(isolated_env, two_projects):
    settings, _, service = isolated_env
    project, _ = two_projects
    calls, fetched = [], []
    class Router:
        def call_structured_with_usage(self, **kwargs):
            calls.append(kwargs)
            return EvidenceComparison(results=[{"claim_text": CLAIM, "status": "supported", "source_url": URL,
                                                "source_quote": QUOTE, "reason": "Khớp nguồn đã đọc."}]), None
    class Search:
        def has_live_serp_provider(self): return True
        def get_serp_top10(self, *args, **kwargs):
            return {"query": SimpleNamespace(organic_results=[SimpleNamespace(url=URL)])}
    class Scraper:
        def extract_clean_markdown(self, url):
            fetched.append(url)
            return QUOTE
    factory = SimpleNamespace(create=lambda name, **kwargs: Search() if name == "dataforseo" else Scraper())
    runtime = ContentRuntime(settings=settings, project=project, project_service=service,
                             ai_router=Router(), connector_factory=factory)
    brief = ContentBrief(project_id=project.id, project_slug=project.slug, node_id="n1", slug="legal",
                         main_keyword="quy định lao động", action_tag="NEW", page_type="BLOG_GUIDE",
                         search_intent="INFORMATIONAL", target_url=project.domain + "/legal/")
    facts = FactSheet(project_id=project.id, project_slug=project.slug, node_id="n1", slug="legal", action_tag="NEW")
    return runtime, brief, facts, calls, fetched


def test_fetched_source_with_matching_quote_resolves_exact_claim_only(research):
    runtime, brief, facts, calls, fetched = research
    assert audit_article_claims_against_fact_sheet(CLAIM, facts)
    result = verify_article_claims(runtime, brief, facts, CLAIM, writer_provider="gemini")
    assert fetched == [URL]
    assert len(calls) == 1
    assert not audit_article_claims_against_fact_sheet(CLAIM, result)
    assert audit_article_claims_against_fact_sheet(CLAIM.replace("12/2022", "13/2022"), result)
    assert (runtime.article_dir(brief.slug) / "01_fact_sheet.json").is_file()


def test_model_invented_quote_does_not_resolve_claim(research):
    runtime, brief, facts, calls, fetched = research
    runtime.connector_factory.create = lambda name, **kwargs: SimpleNamespace(
        has_live_serp_provider=lambda: True,
        get_serp_top10=lambda *args, **kwargs: {"q": SimpleNamespace(organic_results=[SimpleNamespace(url=URL)])},
        extract_clean_markdown=lambda url: "Nội dung nguồn không chứa câu trích dẫn được AI trả về.",
    )
    result = verify_article_claims(runtime, brief, facts, CLAIM)
    assert result.claim_verifications[0].status == "insufficient"
    assert audit_article_claims_against_fact_sheet(CLAIM, result)
    verify_article_claims(runtime, brief, facts, CLAIM)
    assert len(calls) == 1  # Identical unresolved claims do not trigger an endless retry loop.


def test_no_research_connection_keeps_warning_without_model_call(research):
    runtime, brief, facts, calls, _ = research
    runtime.connector_factory.create = lambda *args, **kwargs: SimpleNamespace(has_live_serp_provider=lambda: False)
    result = verify_article_claims(runtime, brief, facts, CLAIM)
    assert not calls
    assert result.verification_warnings
    assert audit_article_claims_against_fact_sheet(CLAIM, result)


@pytest.mark.parametrize("url", ["https://gov.vn.attacker.example/x", "http://localhost/x", "file:///source", "https://tomec.vn/x"])
def test_legal_claims_do_not_use_lookalike_or_brand_domains(url):
    assert not is_primary_source(url, "https://tomec.vn")


def test_cross_project_sources_are_rejected(research):
    runtime, brief, facts, _, _ = research
    facts.project_id = "other-project"
    with pytest.raises(ValueError, match="Cross-project"):
        verify_article_claims(runtime, brief, facts, CLAIM)


def test_media_production_notes_are_not_factual_article_claims(research):
    _, _, facts, _, _ = research
    markdown = "# Bài viết\n\n<!-- SEO_AGENT_MEDIA_START -->\n> Chụp ảnh máy đạt ISO 15189:2022.\n<!-- SEO_AGENT_MEDIA_END -->\n\nThông tin giới thiệu."
    assert not audit_article_claims_against_fact_sheet(markdown, facts)


def test_verify_article_claims_hydrates_relevant_cited_primary_sources(research):
    import yaml
    from src.stages.editorial_research import audit_external_citations

    runtime, brief, facts, calls, fetched = research
    brief.main_keyword = "xét nghiệm đánh giá chức năng thận"
    brief.required_entities = ["Bệnh thận mạn (CKD)", "Độ lọc cầu thận ước tính (eGFR)"]
    (runtime.workspace_dir / "brand_voice.yaml").write_text(
        yaml.safe_dump({"min_external_sources": 3}), encoding="utf-8"
    )

    u1 = "https://pubmed.ncbi.nlm.nih.gov/38490803/"
    u2 = "https://www.niddk.nih.gov/health-information/kidney-disease/chronic-kidney-disease-ckd/tests-diagnosis"
    u3 = "https://medlineplus.gov/kidneytests.html"
    u_offtopic = "https://www.who.int/source-(test)"
    u_broken = "https://gov.vn/doc?id=1"
    u_non_primary = "https://gov.vn.attacker.example/x"

    pages = {
        u1: "KDIGO 2024 clinical practice guideline for chronic kidney disease (CKD) evaluation and eGFR testing. " * 4,
        u2: "NIDDK explains blood eGFR and urine tests used to diagnose chronic kidney disease (CKD) early. " * 4,
        u3: "MedlinePlus overview of kidney tests including eGFR, creatinine, and CKD screening guidelines. " * 4,
        u_offtopic: "Completely unrelated astronomy study about distant exoplanet atmospheres and orbital resonance. " * 4,
        u_non_primary: "Unverified domain discussing chronic kidney disease (CKD) and eGFR tests. " * 4,
    }

    class MultiScraper:
        def extract_clean_markdown(self, url):
            fetched.append(url)
            if url == u_broken:
                raise RuntimeError("404 Not Found")
            return pages[url]

    runtime.connector_factory = SimpleNamespace(
        create=lambda name, **kwargs: SimpleNamespace(has_live_serp_provider=lambda: False)
        if name == "dataforseo"
        else MultiScraper()
    )

    markdown = (
        "# Xét nghiệm đánh giá chức năng thận\n\n"
        "Nội dung bài viết.\n\n"
        "## Tài liệu tham khảo\n"
        f"- [KDIGO 2024 CKD Guideline]({u1})\n"
        f"- [NIDDK CKD Tests]({u2})\n"
        f"- [MedlinePlus Kidney Tests]({u3})\n"
        f"- [Off-topic Source]({u_offtopic})\n"
        f"- [Broken Source]({u_broken})\n"
        f"- [Non-primary Domain]({u_non_primary})\n"
    )
    html = (
        "<h1>Xét nghiệm đánh giá chức năng thận</h1>"
        f'<a href="{u1}">KDIGO</a>'
        f'<a href="{u2}">NIDDK</a>'
        f'<a href="{u3}">MedlinePlus</a>'
        f'<a href="{u_offtopic}">Off-topic</a>'
        f'<a href="{u_broken}">Broken</a>'
        f'<a href="{u_non_primary}">Non-primary</a>'
    )

    result = verify_article_claims(runtime, brief, facts, markdown, writer_provider="gemini")
    hydrated_urls = {s.url for s in result.research_sources}
    assert hydrated_urls == {u1, u2, u3}
    assert u_non_primary not in fetched
    assert audit_external_citations(html, result, runtime.project.domain, 3)  # Bad extra citations must be removed too.
    clean_html = "".join(f'<a href="{url}">Verified source</a>' for url in (u1, u2, u3))
    assert not audit_external_citations(clean_html, result, runtime.project.domain, 3)
    assert not calls  # No pending factual claims -> no paid LLM call needed.
    assert (runtime.article_dir(brief.slug) / "01_fact_sheet.json").is_file()


def test_hydrate_english_sources_with_vietnamese_anchor_and_reference_domains(research):
    import yaml
    from src.stages.editorial_research import audit_external_citations

    runtime, brief, facts, calls, fetched = research
    brief.main_keyword = "Hướng dẫn chuẩn bị trước khi nội soi đại tràng: Chế độ ăn ít chất xơ"
    brief.required_entities = [
        "Nội soi đại tràng (Colonoscopy)",
        "Thang điểm Boston đánh giá độ sạch đại tràng (BBPS)",
    ]
    (runtime.workspace_dir / "brand_voice.yaml").write_text(
        yaml.safe_dump({
            "min_external_sources": 3,
            "reference_source_urls": ["https://www.mayoclinic.org/"],
        }),
        encoding="utf-8",
    )

    u1 = "https://pubmed.ncbi.nlm.nih.gov/31295746/"
    u2 = "https://www.niddk.nih.gov/health-information/diagnostic-tests/colonoscopy"
    u3 = "https://www.mayoclinic.org/tests-procedures/colonoscopy/about/pac-20393569"

    pages = {
        u1: "# Bowel preparation for colonoscopy\n\nESGE guideline recommends split-dose bowel preparation and BBPS scoring for colonoscopy quality. " * 3,
        u2: "# Colonoscopy\n\nNIDDK guide on how to prepare for a colonoscopy with a low-fiber and clear liquid diet. " * 3,
        u3: "# Colonoscopy preparation\n\nMayo Clinic explains colonoscopy prep steps and clear liquid instructions. " * 3,
    }

    class MultiScraper:
        def extract_clean_markdown(self, url):
            fetched.append(url)
            return pages[url]

    runtime.connector_factory = SimpleNamespace(
        create=lambda name, **kwargs: SimpleNamespace(has_live_serp_provider=lambda: False)
        if name == "dataforseo"
        else MultiScraper()
    )

    markdown = (
        "# Nội soi đại tràng\n\n"
        "## Tài liệu tham khảo\n"
        f"- [Calderwood AH và cộng sự – Chuẩn hóa ngưỡng đánh giá sạch ruột trên thang điểm Boston (BBPS, PubMed)]({u1})\n"
        f"- [Viện Quốc gia về Bệnh Đái tháo đường, Tiêu hóa và Thận Hoa Kỳ (NIDDK – NIH) – Hướng dẫn nội soi]({u2})\n"
        f"- [Mayo Clinic – Hướng dẫn quy trình nội soi đại tràng]({u3})\n"
    )
    html = (
        f'<a href="{u1}">BBPS</a>'
        f'<a href="{u2}">NIDDK</a>'
        f'<a href="{u3}">Mayo</a>'
    )

    result = verify_article_claims(
        runtime, brief, facts, markdown, writer_provider="gemini", html_content=html
    )
    hydrated_urls = {s.url for s in result.research_sources}
    assert hydrated_urls == {u1, u2, u3}
    assert not audit_external_citations(html, result, runtime.project.domain, 3)
    assert not calls


def test_hydrate_english_sources_via_vietnamese_topic_bridge_and_surface_warnings(research):
    import yaml
    from src.models.brief import HeadingOutlineItem
    from src.stages.editorial_research import audit_external_citations

    runtime, brief, facts, calls, fetched = research
    brief.main_keyword = "gói khám sức khỏe tổng quát trẻ em học sinh"
    brief.required_entities = [
        "Siêu âm ổ bụng tổng quát",
        "Xét nghiệm định lượng kháng thể viêm gan B (HBsAb)",
        "Chỉ số khối cơ thể (BMI)",
        "Học viện Nhi khoa Hoa Kỳ (AAP Bright Futures)",
    ]
    brief.heading_outline = [
        HeadingOutlineItem(level="H2", text="Siêu âm ổ bụng và đo thị lực cho trẻ em"),
    ]
    brief.paa_questions_to_answer = [
        "Khám sức khỏe tổng quát cho học sinh có cần nhịn ăn sáng không?",
    ]
    (runtime.workspace_dir / "brand_voice.yaml").write_text(
        yaml.safe_dump({
            "min_external_sources": 3,
            "reference_source_urls": [
                "https://medlineplus.gov/",
                "https://www.aap.org/",
            ],
        }),
        encoding="utf-8",
    )

    u_fasting = "https://medlineplus.gov/lab-tests/fasting-for-a-blood-test/"
    u_ultrasound = "https://medlineplus.gov/ency/article/003777.htm"
    u_aap = "https://www.aap.org/periodicityschedule"
    u_unapproved = "https://unknown-blog.example.com/health-tips"
    u_offtopic = "https://medlineplus.gov/astronomy-placeholder.html"

    pages = {
        u_fasting: "# Fasting for a Blood Test\n\nFasting means you do not eat or drink anything except water for 8 to 12 hours before a blood test. " * 3,
        u_ultrasound: "# Abdominal ultrasound\n\nAn abdominal ultrasound is a safe, non-invasive imaging test using sound waves to examine organs in the abdomen. " * 3,
        u_aap: "# Periodicity Schedule\n\nAAP Bright Futures preventive pediatric health care recommendations for children and adolescents. " * 3,
        u_offtopic: "# Distant Exoplanets\n\nTelescopes observed orbital resonance in distant star systems far from Earth. " * 4,
    }

    class MultiScraper:
        def extract_clean_markdown(self, url):
            fetched.append(url)
            return pages[url]

    runtime.connector_factory = SimpleNamespace(
        create=lambda name, **kwargs: SimpleNamespace(has_live_serp_provider=lambda: False)
        if name == "dataforseo"
        else MultiScraper()
    )

    markdown = (
        "# Gói khám sức khỏe tổng quát trẻ em học sinh\n\n"
        "## Tài liệu tham khảo\n"
        f"- [MedlinePlus – Fasting for a Blood Test]({u_fasting})\n"
        f"- [MedlinePlus – Abdominal Ultrasound]({u_ultrasound})\n"
        f"- [AAP – Periodicity Schedule]({u_aap})\n"
        f"- [Unapproved Blog]({u_unapproved})\n"
        f"- [Off-topic Page]({u_offtopic})\n"
    )
    html = (
        f'<a href="{u_fasting}">Fasting</a>'
        f'<a href="{u_ultrasound}">Ultrasound</a>'
        f'<a href="{u_aap}">AAP</a>'
        f'<a href="{u_unapproved}">Blog</a>'
        f'<a href="{u_offtopic}">Off-topic</a>'
    )

    result = verify_article_claims(
        runtime, brief, facts, markdown, writer_provider="gemini", html_content=html
    )
    hydrated_urls = {s.url for s in result.research_sources}
    assert hydrated_urls == {u_fasting, u_ultrasound, u_aap}
    assert u_unapproved not in fetched
    assert audit_external_citations(html, result, runtime.project.domain, 3)
    clean_html = "".join(f'<a href="{url}">Verified source</a>' for url in (u_fasting, u_ultrasound, u_aap))
    assert not audit_external_citations(clean_html, result, runtime.project.domain, 3)
    assert any(u_unapproved in w for w in result.verification_warnings)
    assert any(u_offtopic in w for w in result.verification_warnings)
    assert not calls


def test_verify_article_claims_reads_pdf_kb_and_decodes_uni_escapes(research, monkeypatch):
    from pypdf import PdfWriter
    from src.stages.stage7_content_brief import _decode_pdf_uni_escapes

    assert _decode_pdf_uni_escapes("GÓI KHÁM S/uni1EE8C KH/uni1ECEE TR/uni1EBA EM - H/uni1ECCC SINH") == (
        "GÓI KHÁM SỨC KHỎE TRẺ EM - HỌC SINH"
    )

    runtime, brief, facts, calls, _ = research
    kb_dir = runtime.workspace_dir / "knowledge_base"
    kb_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = kb_dir / "bang_gia.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    pdf_page_text = (
        "GÓI KHÁM S/uni1EE8C KH/uni1ECEE TR/uni1EBA EM - H/uni1ECCC SINH\n"
        "TỔNG DANH MỤC 10\n"
        "GIÁ GÓI 1.745.000 VNĐ\n"
    )
    monkeypatch.setattr("pypdf._page.PageObject.extract_text", lambda self: pdf_page_text)
    facts.verified_facts.append(
        VerifiedFact(
            fact="Khám Nội đa khoa tổng quát",
            source_file="knowledge_base/bang_gia.pdf",
            source_type="kb_document",
        )
    )
    pricing_claim = "Gói khám sức khỏe tổng quát trẻ em học sinh có giá niêm yết 1.745.000 VNĐ cho 10 danh mục."
    verify_article_claims(runtime, brief, facts, pricing_claim)
    assert len(calls) == 1
    sent_payload = calls[0]["user_prompt"]
    assert "knowledge_base/bang_gia.pdf" in sent_payload
    assert "GÓI KHÁM SỨC KHỎE TRẺ EM - HỌC SINH" in sent_payload
    assert "1.745.000" in sent_payload
