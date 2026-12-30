"""Regressions for the four stopped articles: sources, retry, and early checks."""
from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest
import respx
import yaml
from pydantic import ValidationError
from pypdf import PdfWriter

from test_api_projects_and_ai import api_client
from test_token_usage import bundle
from src.clients.scraper_psi_client import ScraperAndPSIConnector
from src.core.orchestrator import SEOOrchestrator
from src.models.article import BrandVoiceConfig, ResearchSource, VerifiedFact
from src.models.orchestrator import OrchestratorJobStatus as S
from src.stages.content_pipeline import run_content_pipeline
from src.stages.editorial_research import SourceResearchIncomplete, research_external_sources
from src.stages.writing_policy import canonical_source_url
from src.utils.source_urls import extract_http_urls


def test_balanced_parentheses_in_who_link_and_query_document_identity():
    url = "https://www.who.int/news-room/fact-sheets/detail/cardiovascular-diseases-(cvds)"
    assert extract_http_urls(f"[WHO]({url}). <{url}>") == [url]
    assert canonical_source_url("https://gov.vn/doc?id=1&utm_source=a") == "https://gov.vn/doc?id=1"
    assert canonical_source_url("https://gov.vn/doc?id=1") != canonical_source_url("https://gov.vn/doc?id=2")


def test_pinned_sources_are_fetched_even_without_search_and_not_faked(bundle):
    runtime, brief, facts, _, _ = bundle
    url = "https://www.who.int/source-(test)"
    seen = []
    class Scraper:
        def extract_clean_markdown(self, target):
            seen.append(target)
            return "Actual source passage. " * 20
    runtime.connector_factory = SimpleNamespace(create=lambda name, **k:
        SimpleNamespace(has_live_serp_provider=lambda: False) if name == "dataforseo" else Scraper())
    voice = BrandVoiceConfig(min_external_sources=1, reference_source_urls=[url])
    research_external_sources(runtime, brief, facts, voice)
    research_external_sources(runtime, brief, facts, voice)
    assert seen == [url]
    assert len(facts.research_sources) == 1


def test_research_shortens_overly_specific_queries_using_named_documents(bundle):
    runtime, brief, facts, _, _ = bundle
    brief.required_entities = ["Phòng xét nghiệm ISO 15189:2022", "lấy mẫu xét nghiệm"]
    queries = []
    class Search:
        def has_live_serp_provider(self): return True
        def get_serp_top10(self, items, **kwargs):
            queries.extend(items)
            return {}
    runtime.connector_factory = SimpleNamespace(create=lambda name, **k: Search())
    research_external_sources(runtime, brief, facts, BrandVoiceConfig(min_external_sources=3))
    assert any(q.startswith("ISO 15189:2022 ") for q in queries)
    assert len(queries) <= 4
    assert not facts.research_sources


def test_explicit_revision_does_not_wait_for_source_research(bundle):
    runtime, brief, _, provider, image = bundle
    (runtime.workspace_dir / "brand_voice.yaml").write_text(
        yaml.safe_dump({"min_external_sources": 3}), encoding="utf-8")
    payload_path = runtime.article_dir(brief.slug) / "final_payload.json"
    before = payload_path.read_bytes()
    runtime.connector_factory = SimpleNamespace(create=lambda *a, **k:
        SimpleNamespace(has_live_serp_provider=lambda: False))
    result = run_content_pipeline(settings=runtime.settings, project_service=runtime.project_service,
        ai_router=runtime.ai_router, connector_factory=runtime.connector_factory,
        project_slug_or_id=runtime.project.id, slug=brief.slug, revision_notes=["Bổ sung nguồn"])
    assert len(provider.calls) == 1
    assert "Giới thiệu đã sửa" in result.final_payload.markdown_content
    assert image.read_bytes() == b"saved-image-content"



def test_manual_repair_reloads_new_project_documents_but_preserves_media(bundle, monkeypatch):
    runtime, brief, facts, provider, image = bundle
    reads = []
    def refresh(*args):
        reads.append(True)
        facts.verified_facts.append(VerifiedFact(fact="Thông tin mới đã bổ sung", source_file="new.md"))
        return facts
    monkeypatch.setattr("src.stages.content_pipeline.run_stage8_grounding", refresh)
    result = run_content_pipeline(settings=runtime.settings, project_service=runtime.project_service,
        ai_router=runtime.ai_router, connector_factory=runtime.connector_factory,
        project_slug_or_id=runtime.project.id, slug=brief.slug,
        revision_notes=["Sửa mở bài"], refresh_grounding=True)
    assert reads == [True]
    assert "Thông tin mới đã bổ sung" in provider.calls[0]["user_prompt"]
    assert "Giới thiệu đã sửa" in result.final_payload.markdown_content
    assert image.read_bytes() == b"saved-image-content"


def test_missing_citations_skip_full_text_ai_judge(bundle):
    runtime, brief, _, provider, _ = bundle
    (runtime.workspace_dir / "brand_voice.yaml").write_text(
        yaml.safe_dump({"min_external_sources": 3}), encoding="utf-8")
    orchestrator = SEOOrchestrator(settings=runtime.settings, db=runtime.project_service.db,
        project_service=runtime.project_service, ai_router=runtime.ai_router,
        connector_factory=runtime.connector_factory)
    job = orchestrator.store.create_job(project_id=runtime.project.id, source_type="ROADMAP_NEW",
        node_id=brief.node_id, target_url=brief.target_url, slug=brief.slug)
    report = orchestrator._run_qa_for_job(job)
    assert report.review_method == "code"
    assert report.overall_score is None and report.evaluated_char_count == 0
    assert any("EXTERNAL_SOURCES" in error for error in report.soft_warnings)
    assert not provider.calls


@pytest.mark.parametrize("saved_article", [False, True])
def test_retry_repair_uses_saved_article_or_continues_before_drafting(api_client, monkeypatch, saved_article):
    client, container = api_client
    project = client.post("/api/projects", json={"name": "Repair", "slug": "repair", "domain": "https://repair.vn"}).json()["project"]
    store = container.orchestrator.store
    job = store.create_job(project_id=project["id"], source_type="ROADMAP_NEW", node_id="n",
        target_url="https://repair.vn/article/", slug="article")
    for state in (S.BRIEFING, S.BRIEF_READY, S.DRAFTING):
        store.transition_status(job.job_id, state)
    if saved_article:
        from test_stage20_qa_fixes import _sample_payload
        from src.utils.exporters import write_json_artifact
        payload = _sample_payload().model_copy(update={"project_id": project["id"], "project_slug": "repair", "slug": "article"})
        write_json_artifact(payload, container.project_service.project_workspace_dir("repair") / "08_articles/article/final_payload.json")
        store.transition_status(job.job_id, S.QA_CHECKING)
    store.transition_status(job.job_id, S.FAILED_NEEDS_HUMAN,
        metadata_updates={"resume_from_status": "QA_CHECKING" if saved_article else "DRAFTING"})
    monkeypatch.setattr(container.task_runner, "submit", lambda *a, **k: None)
    response = client.post(f"/api/jobs/{job.job_id}/retry?mode=repair")
    assert response.status_code == 200, response.text
    resumed = response.json()
    assert resumed["status"] == ("REVISION_REQUIRED" if saved_article else "BRIEF_READY")
    assert resumed["metadata"]["refresh_grounding"] is True
    assert resumed["revision_count"] == (1 if saved_article else 0)
    assert bool(resumed["revision_notes"]) == saved_article


def test_source_pdf_is_extracted_as_text_not_parsed_as_html(tmp_path, monkeypatch):
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    buf = BytesIO(); writer.write(buf)
    monkeypatch.setattr("src.clients.scraper_psi_client.assert_safe_public_http_url", lambda u: None)
    quote = "Bằng chứng có thể đọc được trong tài liệu nguồn. " * 10
    monkeypatch.setattr("pypdf._page.PageObject.extract_text", lambda self: quote)
    connector = ScraperAndPSIConnector(cache_dir=tmp_path / "cache", max_attempts=1)
    with respx.mock:
        respx.get("https://gov.vn/source.pdf").mock(return_value=httpx.Response(200, content=buf.getvalue(), headers={"Content-Type": "application/pdf"}))
        assert quote in connector.extract_clean_markdown("https://gov.vn/source.pdf")


@pytest.mark.parametrize("url", ["file:///private.txt", "https://user:pass@who.int/a", "not-a-url"])
def test_reference_sources_reject_non_web_urls_and_embedded_credentials(url):
    with pytest.raises(ValidationError):
        BrandVoiceConfig(reference_source_urls=[url])


def test_search_redirect_is_resolved_before_authority_filter(bundle):
    runtime, brief, facts, _, _ = bundle
    proxy = "https://www.google.com/goto?url=opaque-link"
    destination = "https://who.int/actual-source"
    fetched = []
    class Search:
        def has_live_serp_provider(self): return True
        def get_serp_top10(self, *args, **kwargs):
            return {"q": SimpleNamespace(organic_results=[SimpleNamespace(url=proxy, title="WHO")])}
    class Scraper:
        def resolve_source_url(self, url):
            assert url == proxy
            return destination
        def extract_clean_markdown(self, url):
            fetched.append(url)
            return "Actual WHO source text. " * 20
    runtime.connector_factory = SimpleNamespace(create=lambda name, **k: Search() if name == "dataforseo" else Scraper())
    research_external_sources(runtime, brief, facts, BrandVoiceConfig(min_external_sources=1))
    assert fetched == [destination]
    assert facts.research_sources[0].url == destination


def test_search_redirect_to_non_authority_is_not_promoted_to_evidence(bundle):
    runtime, brief, facts, _, _ = bundle
    class Search:
        def has_live_serp_provider(self): return True
        def get_serp_top10(self, *args, **kwargs):
            return {"q": SimpleNamespace(organic_results=[SimpleNamespace(url="https://www.google.com/goto?url=x", title="Unknown")])}
    class Scraper:
        def resolve_source_url(self, url): return "https://example.com/commercial"
        def extract_clean_markdown(self, url): raise AssertionError("Must not read unapproved redirect destination")
    runtime.connector_factory = SimpleNamespace(create=lambda name, **k: Search() if name == "dataforseo" else Scraper())
    research_external_sources(runtime, brief, facts, BrandVoiceConfig(min_external_sources=1))
    assert not facts.research_sources


def test_query_planner_splits_vietnamese_hospitals_and_english_medical_terms(bundle):
    from src.stages.editorial_research import _plan_search_queries

    _, brief, _, _, _ = bundle
    brief.main_keyword = "xét nghiệm nước tiểu có cần nhịn ăn ko"
    brief.required_entities = [
        "Xét nghiệm nước tiểu (Tổng phân tích nước tiểu – Urinalysis)",
        "Nhịn ăn trước xét nghiệm (Fasting)",
        "Phòng xét nghiệm đạt chuẩn ISO 15189:2022 (TOMEC)",
    ]
    queries = _plan_search_queries(
        brief,
        ["gov.vn", "iso.org", "who.int", "cdc.gov", "nih.gov", "nhs.uk", "benhvien108.vn", "benhvienk.vn"],
        exclude_brand="tomec",
    )
    assert len(queries) <= 4
    assert any("site:benhvien108.vn" in q and "nhịn ăn" in q for q in queries)
    en_queries = [q for q in queries if "site:nih.gov" in q or "site:nhs.uk" in q]
    assert len(en_queries) == 1
    assert "Urinalysis" in en_queries[0] and "Fasting" in en_queries[0]
    assert "nhịn ăn" not in en_queries[0]
    assert "site:iso.org" not in en_queries[0]


def test_research_rejects_off_topic_sources_and_stops_at_required_count(bundle):
    runtime, brief, facts, _, _ = bundle
    brief.main_keyword = "xét nghiệm nước tiểu có cần nhịn ăn ko"
    brief.required_entities = [
        "Xét nghiệm nước tiểu (Tổng phân tích nước tiểu – Urinalysis)",
        "Nhịn ăn trước xét nghiệm (Fasting)",
    ]
    candidates = [
        ("https://yte.nghean.gov.vn/xet-nghiem-nuoc-tieu", "Xét nghiệm nước tiểu có phải nhịn ăn không?",
         "Trước khi xét nghiệm nước tiểu, người bệnh nên nhịn ăn 6-8 tiếng để tránh ảnh hưởng chỉ số nước tiểu. " * 6),
        ("https://bachmai.gov.vn/nhung-xet-nghiem-khong-can-nhin-an", "Những xét nghiệm nào không cần nhịn ăn?",
         "Xét nghiệm nước tiểu và xét nghiệm máu sinh hóa cần lưu ý thời gian nhịn ăn 8-12 tiếng theo hướng dẫn. " * 6),
        ("https://www.cdc.gov/hepatitis-a/hcp/diagnosis-testing/index.html", "Clinical Screening and Diagnosis for Hepatitis A",
         "The results of a blood test will determine if a person is infected with the hepatitis A virus (HAV). " * 6),
        ("https://medlineplus.gov/lab-tests/urinalysis/", "Urinalysis: MedlinePlus Medical Test",
         "A urinalysis is a test of your urine. Fasting is usually not required for a standard urinalysis unless paired with blood tests. " * 5),
        ("https://www.nhs.uk/tests-and-treatments/urine-test/", "Urine test - NHS",
         "A urine test checks your urine sample for infection and kidney markers; fasting is normally not needed. " * 5),
    ]
    pages = {u: body for u, _, body in candidates}

    class Search:
        def has_live_serp_provider(self): return True
        def get_serp_top10(self, *args, **kwargs):
            return {"q": SimpleNamespace(organic_results=[SimpleNamespace(url=u, title=t) for u, t, _ in candidates])}

    class Scraper:
        def extract_clean_markdown(self, url):
            return pages[url]

    runtime.connector_factory = SimpleNamespace(create=lambda name, **k: Search() if name == "dataforseo" else Scraper())
    voice = BrandVoiceConfig(
        min_external_sources=3,
        authority_source_domains=["gov.vn", "gov", "cdc.gov", "nih.gov", "nhs.uk", "medlineplus.gov"],
    )
    research_external_sources(runtime, brief, facts, voice)
    kept_urls = [s.url for s in facts.research_sources]
    assert "https://www.cdc.gov/hepatitis-a/hcp/diagnosis-testing/index.html" not in kept_urls
    assert len(kept_urls) == 3
    assert "https://medlineplus.gov/lab-tests/urinalysis/" in kept_urls
    assert all(source.content_text for source in facts.research_sources)


def test_flagged_source_urls_extracted_from_qa_report_and_excluded_on_repair(bundle, tmp_path):
    import json
    from src.stages.editorial_research import extract_flagged_source_urls

    runtime, brief, facts, _, _ = bundle
    bad_url = "https://www.cdc.gov/hepatitis-a/hcp/diagnosis-testing/index.html"
    good_url = "https://www.nhs.uk/tests-and-treatments/urine-test/"
    qa_report = tmp_path / "rev0_qa.json"
    qa_report.write_text(json.dumps({
        "hallucination_flags": [{
            "claim_in_article": f"Không tự mua thuốc (Nguồn: [CDC]({bad_url})).",
            "issue": "Dẫn nguồn sai ngữ cảnh (source misattribution): URL CDC là tài liệu Viêm gan A.",
            "kb_evidence": "CDC Hepatitis A",
        }],
    }, ensure_ascii=False), encoding="utf-8")

    flagged = extract_flagged_source_urls(qa_report_paths=[str(qa_report)])
    assert canonical_source_url(bad_url) in flagged

    facts.research_sources = [ResearchSource(url=bad_url, title="CDC", excerpt="Old bad source " * 20)]
    fetched = []

    class Search:
        def has_live_serp_provider(self): return True
        def get_serp_top10(self, *args, **kwargs):
            return {"q": SimpleNamespace(organic_results=[
                SimpleNamespace(url=bad_url, title="CDC Hepatitis A"),
                SimpleNamespace(url=good_url, title="Urine test"),
            ])}

    class Scraper:
        def extract_clean_markdown(self, url):
            fetched.append(url)
            return "Urine test clinical preparation guidance and fasting notes. " * 10

    runtime.connector_factory = SimpleNamespace(create=lambda name, **k: Search() if name == "dataforseo" else Scraper())
    voice = BrandVoiceConfig(min_external_sources=1, authority_source_domains=["cdc.gov", "nhs.uk"])
    research_external_sources(runtime, brief, facts, voice, excluded_urls=flagged)
    assert fetched == [good_url]
    assert [s.url for s in facts.research_sources] == [good_url]


def test_audit_external_citation_style_enforces_single_end_reference_section():
    from src.stages.editorial_research import audit_external_citation_style

    repeated_inline_html = (
        "<h1>Tiêu đề</h1>"
        "<h2>Mục 1</h2>"
        '<p>Đoạn 1 (Nguồn: <a href="https://yte.nghean.gov.vn/a">Sở Y tế</a>).</p>'
        '<p>Đoạn 2 (Nguồn: <a href="https://yte.nghean.gov.vn/a">Sở Y tế</a>).</p>'
    )
    errors = audit_external_citation_style(repeated_inline_html, "https://tomec.vn", 3)
    assert len(errors) == 2
    assert all(e.startswith("[CITATION_STYLE]") for e in errors)

    misplaced_html = (
        "<h1>Tiêu đề</h1>"
        "<h2>Mục 1</h2>"
        '<p>Đoạn 1 có link <a href="https://yte.nghean.gov.vn/a">Sở Y tế</a>.</p>'
        "<h2>Tài liệu tham khảo</h2>"
        '<ul><li><a href="https://bachmai.gov.vn/b">Bạch Mai</a></li></ul>'
    )
    misplaced_errors = audit_external_citation_style(misplaced_html, "https://tomec.vn", 3)
    assert any("rải trong thân bài" in e for e in misplaced_errors)

    clean_html = (
        "<h1>Tiêu đề</h1>"
        "<h2>Mục 1</h2>"
        '<p>Theo Bệnh viện Bạch Mai, bạn nên chuẩn bị đúng hướng dẫn và xem <a href="https://tomec.vn/xet-nghiem/">dịch vụ</a>.</p>'
        "<h2>Tài liệu tham khảo</h2>"
        "<ul>"
        '<li><a href="https://yte.nghean.gov.vn/a">Sở Y tế Nghệ An</a></li>'
        '<li><a href="https://bachmai.gov.vn/b">Bệnh viện Bạch Mai</a></li>'
        '<li><a href="https://www.nhs.uk/tests-and-treatments/urine-test/">NHS – Urine test</a></li>'
        "</ul>"
    )
    assert audit_external_citation_style(clean_html, "https://tomec.vn", 3) == []


def test_pubmed_url_fetches_via_eutils_xml_and_rejects_http_203_cookie_wall(tmp_path, monkeypatch):
    monkeypatch.setattr("src.clients.scraper_psi_client.assert_safe_public_http_url", lambda u: None)
    connector = ScraperAndPSIConnector(cache_dir=tmp_path / "cache", max_attempts=1)
    sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <PubmedArticleSet>
      <PubmedArticle>
        <MedlineCitation>
          <Article>
            <Journal>
              <Title>Endoscopy</Title>
              <JournalIssue><PubDate><Year>2019</Year></PubDate></JournalIssue>
            </Journal>
            <ArticleTitle>Bowel preparation for colonoscopy: ESGE Guideline - Update 2019.</ArticleTitle>
            <Abstract>
              <AbstractText Label="RECOMMENDATIONS">ESGE recommends a low fiber diet on the day preceding colonoscopy and split-dose bowel preparation regimens to achieve adequate Boston Bowel Preparation Scale scores.</AbstractText>
            </Abstract>
            <AuthorList>
              <Author><LastName>Hassan</LastName><Initials>C</Initials></Author>
            </AuthorList>
          </Article>
        </MedlineCitation>
        <PubmedData>
          <ArticleIdList>
            <ArticleId IdType="doi">10.1055/a-0959-0505</ArticleId>
          </ArticleIdList>
        </PubmedData>
      </PubmedArticle>
    </PubmedArticleSet>"""

    pubmed_url = "https://pubmed.ncbi.nlm.nih.gov/31295746/"
    cookie_wall_url = "https://example.gov/blocked-article"
    # Pre-seed a poisoned cache entry to verify self-healing.
    connector.cache.set(
        connector_name="scraper_psi",
        method="extract_clean_markdown_v2",
        params={"mode": "direct_api", "url": pubmed_url},
        value="# Cookies must be enabled\n\nEnable cookies for pubmed.ncbi.nlm.nih.gov and reload this page to continue.",
        ttl_seconds=3600.0,
        scope_id=None,
    )

    with respx.mock:
        eutils_route = respx.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
            params={"db": "pubmed", "id": "31295746", "retmode": "xml"},
        ).mock(return_value=httpx.Response(200, text=sample_xml, headers={"Content-Type": "application/xml"}))
        respx.get(cookie_wall_url).mock(
            return_value=httpx.Response(
                203,
                text="<html><body><h1>Cookies must be enabled</h1><p>Enable cookies and reload.</p></body></html>",
            )
        )

        md = connector.extract_clean_markdown(pubmed_url)
        assert eutils_route.called
        assert "Bowel preparation for colonoscopy: ESGE Guideline" in md
        assert "low fiber diet" in md
        assert "PMID: 31295746" in md
        assert len(md) >= 120

        with pytest.raises(ValueError, match="203"):
            connector.extract_clean_markdown(cookie_wall_url)
        hit, _ = connector.cache.get(
            connector_name="scraper_psi",
            method="extract_clean_markdown_v2",
            params={"mode": "direct_api", "url": cookie_wall_url},
            scope_id=None,
        )
        assert not hit


def test_stage8_merges_reference_source_domains_skips_bare_roots_and_anchors_entity_queries(bundle):
    runtime, brief, facts, _, _ = bundle
    brief.main_keyword = (
        "Hướng dẫn chuẩn bị trước khi nội soi đại tràng: "
        "Chế độ ăn ít chất xơ và cách uống dung dịch làm sạch ruột đúng quy trình"
    )
    brief.required_entities = [
        "Nội soi đại tràng (Colonoscopy)",
        "Chế độ ăn ít chất xơ (Low-fiber diet)",
    ]
    queries: list[str] = []
    scraped: list[str] = []

    class Search:
        def has_live_serp_provider(self): return True
        def get_serp_top10(self, items, **kwargs):
            queries.extend(items)
            return {}

    class Scraper:
        def extract_clean_markdown(self, url):
            scraped.append(url)
            return "Actual clinical guide about colonoscopy prep. " * 10

    runtime.connector_factory = SimpleNamespace(
        create=lambda name, **k: Search() if name == "dataforseo" else Scraper()
    )
    voice = BrandVoiceConfig(
        min_external_sources=3,
        authority_source_domains=[],
        reference_source_urls=[
            "https://www.niddk.nih.gov/",
            "https://medlineplus.gov/",
            "https://moh.gov.vn/",
        ],
    )
    research_external_sources(runtime, brief, facts, voice)
    # Bare homepage URLs must configure search domains, never be scraped directly as pinned pages.
    assert scraped == []
    assert any("site:niddk.nih.gov" in q and "Colonoscopy" in q for q in queries)
    assert any("site:moh.gov.vn" in q for q in queries)
    # Secondary entity queries must not drift away from colonoscopy.
    for q in queries:
        if "chất xơ" in q.lower():
            assert "nội soi" in q.lower()


def test_vietnamese_relevance_rejects_off_topic_fiber_articles_for_colonoscopy(bundle):
    from src.stages.editorial_research import _is_source_relevant

    _, brief, _, _, _ = bundle
    brief.main_keyword = (
        "Hướng dẫn chuẩn bị trước khi nội soi đại tràng: "
        "Chế độ ăn ít chất xơ và cách uống dung dịch làm sạch ruột đúng quy trình"
    )
    brief.required_entities = [
        "Nội soi đại tràng (Colonoscopy)",
        "Chế độ ăn ít chất xơ (Low-fiber diet)",
    ]

    ok, _ = _is_source_relevant(
        "https://bachmai.gov.vn/bai-viet/3-luu-y-chuan-bi-truoc-khi-noi-soi-da-day-dai-trang",
        "3 lưu ý vàng cần chuẩn bị trước khi nội soi dạ dày, đại tràng gây mê",
        "Trước khi nội soi đại tràng, người bệnh cần ăn ít chất xơ và uống thuốc làm sạch ruột đúng giờ.",
        brief,
        exclude_brand="tomec2026",
    )
    assert ok is True

    off_topic_1, _ = _is_source_relevant(
        "http://tytphuong3q6.medinet.gov.vn/chuyen-muc/chat-xo-thuc-pham-chuc-nang-100-tu-nhien-c9965-22449.aspx",
        "Chất xơ, thực phẩm chức năng 100% tự nhiên",
        "Chế độ ăn giàu chất xơ giúp ruột khỏe mạnh, uống đủ nước và ăn ít chất béo trong quá trình giảm cân.",
        brief,
        exclude_brand="tomec2026",
    )
    assert off_topic_1 is False

    off_topic_2, _ = _is_source_relevant(
        "https://yte.nghean.gov.vn/tin-chuyen-nganh/tai-sao-chat-xo-can-thiet-cho-suc-khoe-685936",
        "Tại sao chất xơ cần thiết cho sức khỏe? - Sở Y tế",
        "Chất xơ giúp cải thiện nhu động ruột, phòng ngừa táo bón và hỗ trợ giảm nguy cơ ung thư đại tràng khi ăn uống điều độ.",
        brief,
        exclude_brand="tomec2026",
    )
    assert off_topic_2 is False
