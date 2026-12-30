"""Regressions for contextual selection, conservative fallback and honest diagnostics."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup

from test_token_usage import bundle
from test_stage20_qa_fixes import _sample_brief, _sample_payload
from src.models.article import BrandVoiceConfig, LinkPatchItem, LinkPatchLLMResponse
from src.models.inventory import InventoryArtifact, InventoryURL
from src.models.orchestrator import QARubricConfig
from src.stages.internal_link_policy import audit_internal_anchors, normalize_anchor
from src.stages.stage10_internal_links import (
    _apply_llm_link_patches, _find_natural_phrase_match, _inject_links_deterministically,
    enrich_internal_link_candidates, run_stage10_internal_links, verify_and_sanitize_internal_links,
)
from src.stages.stage19_qa_deterministic import run_stage19_qa_deterministic
from src.utils.exporters import write_json_artifact

DOMAIN = "https://tomec.vn"


def link(path, title, **extra):
    return {"target_url": DOMAIN + path, "anchor_texts": [title], "target_title": title, **extra}


def paragraph(text):
    return "# Tiêu đề\n\nMở bài giữ nguyên.\n\n## Nội dung\n\n" + text + "\n"


def test_same_anchor_different_urls_is_removed_even_with_accents_and_punctuation():
    links = [link('/a/', 'khám sức khỏe định kỳ'), link('/b/', 'khám sức khỏe định kỳ')]
    md = paragraph(f"Nội dung [Khám sức khỏe định kỳ]({DOMAIN}/a/).\n\n"
                   f"Nội dung [KHÁM SỨC KHOẺ  ĐỊNH KỲ!]({DOMAIN}/b/).")
    cleaned, verified, issues = verify_and_sanitize_internal_links(md, links, project_domain=DOMAIN)
    assert verified == [DOMAIN + '/a/']
    assert 'KHÁM SỨC KHOẺ  ĐỊNH KỲ!' in cleaned
    assert any('duplicate_anchor' in x for x in issues)
    assert normalize_anchor('Khám sức khỏe') == normalize_anchor('KHÁM SỨC KHOẺ!')


@pytest.mark.parametrize('anchor', ['tổng quát', 'khám sức khỏe', 'giải đáp', 'xem thêm'])
def test_generic_anchors_are_removed_without_changing_prose(anchor):
    target = link('/dich-vu-kham/', 'Dịch vụ khám tổng quát')
    md = paragraph(f"Nội dung [{anchor}]({target['target_url']}) trong câu.")
    cleaned, verified, issues = verify_and_sanitize_internal_links(md, [target], project_domain=DOMAIN)
    assert verified == []
    assert cleaned == md.replace(f"[{anchor}]({target['target_url']})", anchor)
    assert any('generic_anchor' in x for x in issues)


def test_business_target_is_rejected_in_personal_paragraph():
    target = link('/doanh-nghiep/', 'Dịch vụ khám sức khỏe doanh nghiệp')
    # The anchor itself must not manufacture business context; test original paragraph in AI below.
    cleaned, verified, _ = verify_and_sanitize_internal_links(
        paragraph(f"Giá gói [khám sức khỏe định kỳ]({target['target_url']}) tổng quát cá nhân."),
        [target], project_domain=DOMAIN,
    )
    assert not verified and '](' not in cleaned


def test_preparation_target_requires_preparation_context_and_anchor():
    target = link('/chuan-bi/', 'Chuẩn bị trước khi khám tổng quát')
    bad = paragraph(f"Chi phí [gói khám tổng quát]({target['target_url']}) phụ thuộc danh mục xét nghiệm.")
    good = paragraph(f"Bạn cần [chuẩn bị trước khi khám tổng quát]({target['target_url']}) theo hướng dẫn của bác sĩ.")
    assert not verify_and_sanitize_internal_links(bad, [target], project_domain=DOMAIN)[1]
    assert verify_and_sanitize_internal_links(good, [target], project_domain=DOMAIN)[1]


def test_fallback_never_cuts_a_long_anchor_or_adds_a_sentence():
    text = "Giá gói khám sức khỏe tổng quát cá nhân phụ thuộc vào danh mục xét nghiệm và nhu cầu của từng người."
    target = link('/doanh-nghiep/', 'Dịch vụ khám sức khỏe doanh nghiệp')
    assert _find_natural_phrase_match(text, target['anchor_texts']) is None
    md = paragraph(text)
    decisions = []
    assert _inject_links_deterministically(md, [target], decisions=decisions) == md
    assert decisions[0]['reasons'] == ['no_full_descriptive_phrase']


def test_fallback_accepts_one_good_link_without_forcing_service_or_four_links():
    title = 'chuẩn bị trước khi nội soi dạ dày'
    target = link('/chuan-bi-noi-soi/', title)
    service = link('/dich-vu-doanh-nghiep/', 'khám sức khỏe doanh nghiệp', link_type='SERVICE_OR_SPECIALTY')
    md = paragraph(f"Người bệnh cần {title} đúng hướng dẫn của bác sĩ để bảo đảm an toàn khi thực hiện.")
    actual = _inject_links_deterministically(md, [service, target])
    assert actual.count('](') == 1
    assert actual == md.replace(title, f"[{title}]({target['target_url']})")


def test_fallback_rejects_duplicate_anchor_and_keeps_existing_citation_and_image():
    title = 'nội soi tiêu hóa'
    a, b = link('/a/', title), link('/b/', title)
    md = paragraph(f"Nên tìm hiểu [{title}]({a['target_url']}) theo tư vấn bác sĩ khi có triệu chứng kéo dài.\n\n"
                   f"Kỹ thuật {title} được bác sĩ chỉ định tùy theo tình trạng cụ thể và triệu chứng từng người.\n\n"
                   '![Ảnh](assets/photo.webp)\n\nNguồn: [WHO](https://who.int/guide).')
    assert _inject_links_deterministically(md, [a, b], existing_urls={a['target_url']}) == md


def test_sanitizer_handles_relative_self_links_cap_and_paragraph_limit():
    links = [link(f'/p{i}/', f'chủ đề riêng {i}') for i in range(7)]
    md = paragraph('\n\n'.join(f"Đọc [chủ đề riêng {i}](/p{i}/)." for i in range(7)))
    cleaned, verified, issues = verify_and_sanitize_internal_links(
        md, links, project_domain=DOMAIN, excluded_urls={DOMAIN + '/p0/'})
    assert len(verified) == 5
    assert any('self_or_excluded_url' in x for x in issues)
    assert any('excess_internal_link' in x for x in issues)
    one_paragraph = paragraph(f"[chủ đề riêng 1](/p1/). Câu khác [chủ đề riêng 2](/p2/).")
    assert len(verify_and_sanitize_internal_links(one_paragraph, links, project_domain=DOMAIN)[1]) == 1


def test_zero_patch_ai_abstention_is_respected_without_fallback(bundle):
    runtime, brief, *_ = bundle
    title = 'nội soi tiêu hóa'
    target = {'target_url': runtime.project.domain + '/noi-soi-tieu-hoa/', 'anchor_texts': [title]}
    brief.internal_links_to_insert = [target]
    calls = []
    class Router:
        def call_structured_with_usage(self, **kwargs):
            calls.append(kwargs)
            return LinkPatchLLMResponse(patches=[]), None
    runtime.ai_router = Router()
    md = paragraph(f"Bạn nên tìm hiểu {title} và trao đổi cùng bác sĩ về các bước thực hiện trước khi đặt lịch.")
    actual, stats = run_stage10_internal_links(runtime, brief, md)
    assert actual == md and stats['injected_count'] == 0
    assert stats['ai_selection_completed'] and not stats['used_llm_patches']
    assert len(calls) == 1
    assert 'target_url' in calls[0]['user_prompt']
    assert 'BẮT BUỘC' in calls[0]['system_prompt']
    assert not stats['requirements_met']


def test_ai_optional_links_do_not_complete_service_requirement_with_wrong_audience(bundle):
    runtime, brief, *_ = bundle
    domain = runtime.project.domain
    a, b = 'chuẩn bị trước khi nội soi dạ dày', 'chi phí nội soi tiêu hóa'
    brief.internal_links_to_insert = [
        {'target_url': domain + '/chuan-bi-noi-soi/', 'anchor_texts': [a]},
        {'target_url': domain + '/chi-phi-noi-soi/', 'anchor_texts': [b]},
        {'target_url': domain + '/dich-vu-doanh-nghiep/', 'anchor_texts': ['khám doanh nghiệp'], 'link_type': 'SERVICE_OR_SPECIALTY'},
    ]
    md = paragraph(f"Người bệnh cần {a} theo tư vấn của bác sĩ để hạn chế rủi ro trong khi thực hiện.\n\n"
                   f"Bạn có thể hỏi bác sĩ về {b} và danh mục kiểm tra phù hợp trước khi đăng ký thực hiện.")
    blocks = md.strip().split('\n\n')
    patches = [LinkPatchItem(block_id=i, updated_paragraph=blocks[i].replace(t, f"[{t}]({domain + path})"))
               for i, t, path in [(3, a, '/chuan-bi-noi-soi/'), (4, b, '/chi-phi-noi-soi/')]]
    runtime.ai_router = SimpleNamespace(call_structured_with_usage=lambda **kw: (LinkPatchLLMResponse(patches=patches), None))
    actual, stats = run_stage10_internal_links(runtime, brief, md)
    assert stats['injected_count'] == 2 and stats['service_or_specialty_count'] == 0
    assert not stats['requirements_met']
    assert a in actual and b in actual


def test_overlong_article_can_receive_link_markup_without_adding_words(bundle):
    runtime, brief, *_ = bundle
    title = 'nội soi tiêu hóa'
    target = {'target_url': runtime.project.domain + '/noi-soi/', 'anchor_texts': [title]}
    md = paragraph(f"Người bệnh nên tìm hiểu {title} theo hướng dẫn của bác sĩ để chuẩn bị tốt trước khi thực hiện.")
    patched = md.strip().split('\n\n')[3].replace(title, f"[{title}]({target['target_url']})")
    runtime.ai_router = SimpleNamespace(call_structured_with_usage=lambda **kw: (
        LinkPatchLLMResponse(patches=[LinkPatchItem(block_id=3, updated_paragraph=patched)]), None))
    actual, completed = _apply_llm_link_patches(runtime, brief, md, [target], max_words=10)
    assert completed and f"[{title}]" in actual
    assert actual.replace(f"[{title}]({target['target_url']})", title) == md


@pytest.mark.parametrize('mutation', ['number', 'name', 'source', 'audience', 'html'])
def test_ai_patch_cannot_change_facts_sources_or_audience(bundle, mutation):
    runtime, brief, *_ = bundle
    domain = runtime.project.domain
    title = 'khám sức khỏe doanh nghiệp' if mutation == 'audience' else 'nội soi tiêu hóa'
    target = {'target_url': domain + '/noi-soi/', 'anchor_texts': [title]}
    text = 'Tại TOMEC, gói khám cá nhân có 12 hạng mục; nội soi tiêu hóa cần bác sĩ tư vấn trước khi thực hiện.'
    md = paragraph(text)
    new = text.replace('nội soi tiêu hóa', f"[nội soi tiêu hóa]({target['target_url']})")
    if mutation == 'number': new = new.replace('12', '20')
    if mutation == 'name': new = new.replace('TOMEC', 'OTHER')
    if mutation == 'source': new += ' [WHO](https://who.int/new).'
    if mutation == 'audience': new = text.replace('gói khám cá nhân', f"gói [khám sức khỏe doanh nghiệp]({target['target_url']})")
    if mutation == 'html': new = '<a href="https://other.example/a">Nội soi</a> ' + new
    runtime.ai_router = SimpleNamespace(call_structured_with_usage=lambda **kw: (
        LinkPatchLLMResponse(patches=[LinkPatchItem(block_id=3, updated_paragraph=new)]), None))
    actual, completed = _apply_llm_link_patches(runtime, brief, md, [target], max_words=1000)
    assert completed and actual == md


def test_candidate_hydration_excludes_dead_negative_self_and_other_site(bundle):
    runtime, brief, *_ = bundle
    domain = runtime.project.domain
    def page(path, title, **kw):
        return InventoryURL(url=domain + path, slug=path.strip('/'), title=title, h1=title, health_status=kw.pop('health_status', 'LIVE'), **kw)
    inv = InventoryArtifact(project_id=runtime.project.id, project_slug=runtime.project.slug, domain=domain, urls=[
        page('/good/', 'Chuẩn bị trước khi nội soi dạ dày'),
        page('/dead/', 'Nội soi dạ dày', health_status='NOT_FOUND'),
        page('/self/', 'Nội soi dạ dày'),
        page('/negative/', 'Nội soi dạ dày trẻ em'),
    ])
    write_json_artifact(inv, runtime.workspace_dir / '01_inventory.json')
    cached = runtime.workspace_dir / '08_articles/good/final_payload.json'
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps({'project_id': runtime.project.id, 'target_url': domain + '/good/', 'markdown_content': 'Nội dung đã lưu của trang đích.'}), encoding='utf-8')
    result = enrich_internal_link_candidates(
        [{'target_url': domain + '/good/', 'anchor_texts': ['chuẩn bị']}, {'target_url': domain + '/dead/'}, {'target_url': 'https://other.example/good/'}],
        workspace_dir=runtime.workspace_dir, project_id=runtime.project.id, project_domain=domain,
        query_text='nội soi dạ dày chuẩn bị', excluded_urls={domain + '/self/'}, negative_scope=['trẻ em'],
    )
    assert len(result) == 1 and result[0]['target_title'].startswith('Chuẩn bị')
    assert result[0]['target_summary'] == 'Nội dung đã lưu của trang đích.'


def test_ui_flags_both_conflicting_anchors_and_ignores_external_references():
    from src.api.routes.approvals import _extract_links_from_html
    html = ('<h1>Bài viết</h1><h2>Nội dung</h2>'
            '<p><a href="/a/">Nội soi tiêu hóa</a></p>'
            '<p><a href="/b/">NỘI SOI TIÊU HÓA</a></p>'
            '<p><a href="https://who.int/a">WHO</a></p>'
            '<h2>Tài liệu tham khảo</h2><p><a href="/source/">Nguồn</a></p>')
    rows = _extract_links_from_html(html, DOMAIN)
    assert len(rows) == 2
    assert all(not row.valid and 'Trùng anchor' in row.reason for row in rows)


def test_ui_warns_near_identical_anchors_and_keeps_descriptive_link_green():
    html = ('<h2>Nội dung</h2><p><a href="/a/">gói khám sức khỏe định kỳ</a></p>'
            '<p><a href="/b/">khám sức khỏe định kỳ</a></p>')
    rows = audit_internal_anchors(BeautifulSoup(html, 'html.parser'), project_domain=DOMAIN)
    assert all('similar_anchor' in issues for _, issues in rows)
    assert audit_internal_anchors(BeautifulSoup('<h2>Nội dung</h2><p><a href="/a/">nội soi tiêu hóa</a></p>', 'html.parser'), project_domain=DOMAIN)[0][1] == []


def test_qa_blocks_duplicate_anchor_and_missing_service_without_forcing_four_links():
    brief, payload = _sample_brief(), _sample_payload()
    brief.internal_links_to_insert = [link(f'/p{i}/', 'Nội soi tiêu hóa') for i in range(4)]
    payload.html_content = '<h1>Bài viết</h1><h2>Nội dung</h2><p><a href="/p0/">Nội soi tiêu hóa</a></p><p><a href="/p1/">nội soi tiêu hóa</a></p>'
    result = run_stage19_qa_deterministic(
        job_id='duplicate-anchor', payload=payload, brief=brief,
        brand_voice=BrandVoiceConfig(target_word_count_range=(100, 500)), rubric=QARubricConfig(), project_domain=DOMAIN,
    )
    assert any('DUPLICATE_ANCHOR' in error for error in result.hard_errors)
    assert any('INTERNAL_LINK_SERVICE_REQUIRED' in error for error in result.hard_errors)
    assert not any('INTERNAL_LINK_COUNT' in warning for warning in result.soft_warnings)


def test_internal_link_endpoint_leaves_step_incomplete_without_service_and_preserves_media(bundle):
    from fastapi.testclient import TestClient
    from src.api.deps import build_container
    from src.api.server import create_app
    from src.models.orchestrator import OrchestratorJobStatus as S
    runtime, brief, _, _, image = bundle
    container = build_container(settings=runtime.settings)
    try:
        job = container.orchestrator.store.create_job(
            project_id=runtime.project.id, source_type='ROADMAP_NEW', node_id=brief.node_id,
            target_url=brief.target_url, slug=brief.slug,
        )
        for state in [S.BRIEFING, S.BRIEF_READY, S.DRAFTING, S.QA_CHECKING, S.AWAITING_APPROVAL, S.AWAITING_MEDIA]:
            job = container.orchestrator.store.transition_status(job.job_id, state)
        calls = []
        def no_links(**kwargs):
            calls.append(kwargs)
            return LinkPatchLLMResponse(patches=[]), None
        container.ai_router = SimpleNamespace(call_structured_with_usage=no_links)
        # No candidates means no AI is needed either.
        brief.internal_links_to_insert = []
        write_json_artifact(brief, runtime.briefs_dir / (brief.slug + '_brief.json'))
        client = TestClient(create_app(container=container))
        res = client.post('/api/approvals/' + job.job_id + '/internal-links')
        assert res.status_code == 200, res.text
        assert res.json()['inserted_count'] == 0
        saved = container.orchestrator.store.get_job(job.job_id)
        assert not saved.metadata['internal_links_applied']
        assert saved.metadata['internal_links_stats']['minimum_required'] == 2
        assert not saved.metadata['internal_links_stats']['requirements_met']
        assert client.post('/api/approvals/' + job.job_id + '/approve-media').status_code == 400
        assert saved.metadata['internal_links_stats']['policy_version'] == 'contextual_v4_seo_rules'
        assert image.read_bytes() == b'saved-image-content'
        assert not calls and saved.cms_post_id is None
        assert client.get('/api/approvals/' + job.job_id).status_code == 200
    finally:
        container.close()


@pytest.mark.parametrize('anchor', [
    'tại đây', 'xem thêm', 'xem thêm tại đây', 'click vào đây',
    'click vào đây để biết chi tiết', 'bấm vào đây', 'here', 'link',
])
def test_banned_generic_anchors_and_phrases_are_blocked(anchor):
    target = link('/dich-vu-noi-soi/', 'Dịch vụ nội soi tiêu hóa')
    md = paragraph(f"Bạn có thể tham khảo [{anchor}]({target['target_url']}) trước khi khám.")
    cleaned, verified, issues = verify_and_sanitize_internal_links(md, [target], project_domain=DOMAIN)
    assert verified == []
    assert any('generic_anchor' in x for x in issues)


def test_contact_homepage_link_is_preserved_and_excluded_from_seo_count():
    links = [
        link('/chuyen-khoa-tieu-hoa/', 'chuyên khoa tiêu hóa'),
        link('/dich-vu-noi-soi-tieu-hoa/', 'dịch vụ nội soi tiêu hóa không đau'),
        link('/dau-hieu-viem-da-day/', 'dấu hiệu viêm dạ dày'),
        link('/chi-phi-noi-soi/', 'chi phí nội soi tiêu hóa'),
    ]
    md = (
        "# Nội soi tiêu hóa\n\nMở bài không có link.\n\n"
        "## Quy trình khám\n\n"
        f"Bạn nên khám tại [chuyên khoa tiêu hóa]({DOMAIN}/chuyen-khoa-tieu-hoa/).\n\n"
        f"Tìm hiểu [dịch vụ nội soi tiêu hóa không đau]({DOMAIN}/dich-vu-noi-soi-tieu-hoa/).\n\n"
        "## Nhận biết triệu chứng và chi phí\n\n"
        f"Theo dõi [dấu hiệu viêm dạ dày]({DOMAIN}/dau-hieu-viem-da-day/) sớm.\n\n"
        f"Tham khảo [chi phí nội soi tiêu hóa]({DOMAIN}/chi-phi-noi-soi/) trước khi đặt lịch.\n\n"
        "**Thông tin liên hệ**\n\n"
        f"Hotline: 1900 8868 | Website: [tomec.vn]({DOMAIN}/)\n"
    )
    cleaned, verified, issues = verify_and_sanitize_internal_links(md, links, project_domain=DOMAIN)
    assert len(verified) == 4
    assert f"[tomec.vn]({DOMAIN}/)" in cleaned
    assert not issues

    from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
    html = convert_markdown_to_html(cleaned, project_domain=DOMAIN)
    audit_rows = audit_internal_anchors(BeautifulSoup(html, 'html.parser'), project_domain=DOMAIN, allowed_links=links)
    assert len(audit_rows) == 4
    assert all(not row_issues for _, row_issues in audit_rows)


def test_pre_h2_link_is_relocated_below_h2_and_editorial_notes_are_stripped(bundle):
    runtime, brief, *_ = bundle
    domain = runtime.project.domain
    brief.internal_links_to_insert = [
        {'target_url': domain + '/chuyen-khoa-tieu-hoa/', 'anchor_texts': ['chuyên khoa tiêu hóa']},
        {'target_url': domain + '/dich-vu-noi-soi-tieu-hoa/', 'anchor_texts': ['dịch vụ nội soi tiêu hóa không đau']},
        {'target_url': domain + '/dau-hieu-gan-nhiem-mo/', 'anchor_texts': ['dấu hiệu nhận biết gan nhiễm mỡ độ 2']},
        {'target_url': domain + '/kham-suc-khoe-tong-quat/', 'anchor_texts': ['khám sức khỏe tổng quát định kỳ']},
    ]
    draft = (
        "# Hướng dẫn khám tiêu hóa\n\n"
        f"Mở bài đang chứa sẵn [chuyên khoa tiêu hóa]({domain}/chuyen-khoa-tieu-hoa/) cần chuyển xuống dưới.\n\n"
        "Ghi chú biên tập: chèn internal link vào đoạn 2 và 3\n\n"
        "## Khi nào cần thăm khám chuyên khoa\n\n"
        "Người bệnh có triệu chứng kéo dài nên đặt lịch tại chuyên khoa tiêu hóa để bác sĩ đánh giá nguyên nhân.\n\n"
        "## Lựa chọn dịch vụ phù hợp\n\n"
        "Nhiều khách hàng ưu tiên dịch vụ nội soi tiêu hóa không đau để giảm cảm giác khó chịu.\n\n"
        "## Theo dõi sức khỏe định kỳ\n\n"
        "Bạn nên nhận biết sớm dấu hiệu nhận biết gan nhiễm mỡ độ 2 thông qua siêu âm ổ bụng.\n\n"
        "## Kế hoạch tầm soát hằng năm\n\n"
        "Chủ động khám sức khỏe tổng quát định kỳ giúp phát hiện bất thường ở giai đoạn sớm.\n"
    )
    runtime.ai_router = None  # Force deterministic fallback
    actual, stats = run_stage10_internal_links(runtime, brief, draft)
    pre_h2, post_h2 = actual.split("## Khi nào cần thăm khám chuyên khoa", 1)
    assert "](" not in pre_h2
    assert "Ghi chú biên tập" not in actual
    assert f"[chuyên khoa tiêu hóa]({domain}/chuyen-khoa-tieu-hoa/)" in post_h2
    assert stats['injected_count'] == 4
    assert stats['specialty_count'] == 1
    assert stats['service_count'] == 1
    assert stats['related_article_count'] == 2
    assert stats['requirements_met'] is True
    assert len(stats['relocated_pre_h2_links']) == 1
    assert len(stats['editorial_notes_removed']) == 1


def test_stage10_live_http_200_filters_broken_404_candidates(bundle):
    runtime, brief, *_ = bundle
    domain = runtime.project.domain
    brief.internal_links_to_insert = [
        {'target_url': domain + '/chuyen-khoa-xet-nghiem/', 'anchor_texts': ['chuyên khoa xét nghiệm']},
        {'target_url': domain + '/dich-vu-404-hong/', 'anchor_texts': ['dịch vụ xét nghiệm máu']},
        {'target_url': domain + '/dich-vu-xet-nghiem-tong-quat/', 'anchor_texts': ['dịch vụ xét nghiệm tổng quát']},
    ]
    draft = (
        "# Xét nghiệm máu\n\nMở bài.\n\n"
        "## Quy trình xét nghiệm\n\n"
        "Mẫu bệnh phẩm được phân tích tại chuyên khoa xét nghiệm đạt chuẩn an toàn.\n\n"
        "## Gói xét nghiệm phù hợp\n\n"
        "Bạn có thể tham khảo dịch vụ xét nghiệm máu hoặc dịch vụ xét nghiệm tổng quát theo tư vấn bác sĩ.\n"
    )
    runtime.ai_router = None
    def checker(url: str) -> int:
        return 404 if '404-hong' in url else 200
    actual, stats = run_stage10_internal_links(
        runtime, brief, draft, verify_live_http=True, http_status_checker=checker,
    )
    assert 'dich-vu-404-hong' not in actual
    assert 'dich-vu-xet-nghiem-tong-quat' in actual
    assert 'chuyen-khoa-xet-nghiem' in actual
    assert stats['injected_count'] == 2
    assert stats['requirements_met'] is True
    assert len(stats['broken_urls_removed']) == 1


def test_html_sanitizer_cleans_internal_link_attributes_and_whitespace():
    from src.utils.html_sanitizer import sanitize_article_html

    raw = (
        '<h2>Nội dung</h2>'
        '<p>Xem <span style="color:red"><a href="https://tomec.vn/dich-vu-noi-soi/" '
        'rel="nofollow" target="_blank" style="font-size:18px"> nội soi dạ dày </a></span>nhé.</p>'
        '<p>Nguồn: <a href="https://who.int/guide" target="_blank">WHO</a>.</p>'
    )
    cleaned = sanitize_article_html(raw, project_domain=DOMAIN)
    assert 'rel="nofollow"' not in cleaned
    assert 'style=' not in cleaned
    assert '<span>' not in cleaned
    assert 'href="https://tomec.vn/dich-vu-noi-soi/">nội soi dạ dày</a>' in cleaned
    assert 'href="https://tomec.vn/dich-vu-noi-soi/" target="_blank"' not in cleaned
    # External links may keep target="_blank" with noopener noreferrer
    assert 'https://who.int/guide' in cleaned and 'noopener' in cleaned


def test_stage19_enforces_html_link_rules_http_200_min_count_and_editorial_notes():
    brief, payload = _sample_brief(), _sample_payload()
    brief.internal_links_to_insert = [
        link('/chuyen-khoa-tieu-hoa/', 'chuyên khoa tiêu hóa'),
        link('/dich-vu-noi-soi/', 'dịch vụ nội soi tiêu hóa'),
    ]
    payload.markdown_content = (
        "# Tiêu đề\n\nMở bài.\n\n## Nội dung\n\n"
        "Ghi chú chèn link: kiểm tra lại anchor\n\n"
        "Đoạn văn chính.\n"
    )
    payload.html_content = (
        '<h1>Tiêu đề</h1><h2>Nội dung</h2>'
        '<p><span style="color:blue"><a href="/chuyen-khoa-tieu-hoa/" rel="nofollow" target="_blank"> chuyên khoa tiêu hóa </a></span></p>'
        '<p><a href="/dich-vu-noi-soi/">xem thêm tại đây</a></p>'
    )
    result = run_stage19_qa_deterministic(
        job_id='seo-rules-qa',
        payload=payload,
        brief=brief,
        brand_voice=BrandVoiceConfig(target_word_count_range=(100, 500)),
        rubric=QARubricConfig(),
        project_domain=DOMAIN,
        http_head_checker=lambda url: 404 if 'dich-vu-noi-soi' in url else 200,
    )
    assert any('BROKEN_LINK' in e for e in result.hard_errors)
    assert any('NOFOLLOW_INTERNAL' in e for e in result.hard_errors)
    assert any('INLINE_CSS' in e for e in result.hard_errors)
    assert any('ANCHOR_WHITESPACE' in e for e in result.hard_errors)
    assert any('GENERIC_ANCHOR' in e for e in result.hard_errors)
    assert any('EDITORIAL_LINK_NOTE_LEAK' in e for e in result.hard_errors)
    assert any('INTERNAL_LINK_MIN_COUNT' in e for e in result.hard_errors)
    assert any('TARGET_BLANK_INTERNAL' in w for w in result.soft_warnings)


def test_overlong_article_allows_small_contextual_word_additions_in_llm_patch(bundle):
    runtime, brief, *_ = bundle
    target = {
        'target_url': runtime.project.domain + '/chuyen-khoa-kham-nhi/',
        'anchor_texts': ['chuyên khoa Khám Nhi'],
        'link_category': 'SPECIALTY',
    }
    md = paragraph("Phụ huynh nên đưa bé đi khám định kỳ theo hướng dẫn của bác sĩ để theo dõi tăng trưởng.")
    patched = (
        f"Phụ huynh nên đưa bé đi khám định kỳ tại [chuyên khoa Khám Nhi]({target['target_url']}) "
        "theo hướng dẫn của bác sĩ để theo dõi tăng trưởng."
    )
    runtime.ai_router = SimpleNamespace(call_structured_with_usage=lambda **kw: (
        LinkPatchLLMResponse(patches=[LinkPatchItem(block_id=3, updated_paragraph=patched)]), None))
    audit = {}
    actual, completed = _apply_llm_link_patches(runtime, brief, md, [target], max_words=5, patch_audit=audit)
    assert completed is True
    assert audit.get('applied') == 1
    assert target['target_url'] in actual


def test_pediatric_article_ranks_chuyen_khoa_kham_nhi_and_drops_business_pages(bundle):
    runtime, brief, *_ = bundle
    domain = runtime.project.domain
    pages = [
        InventoryURL(url=domain + '/chuyen-khoa-kham-nhi/', slug='chuyen-khoa-kham-nhi',
                     title='Chuyên khoa Khám Nhi - Tomec', h1='CHUYÊN KHOA KHÁM NHI', health_status='LIVE'),
        InventoryURL(url=domain + '/goi-kham-suc-khoe-doanh-nghiep-co-ban/', slug='goi-kham-suc-khoe-doanh-nghiep-co-ban',
                     title='Gói khám sức khỏe doanh nghiệp cơ bản', health_status='LIVE'),
        InventoryURL(url=domain + '/dich-vu-kham-suc-khoe-tong-quat/', slug='dich-vu-kham-suc-khoe-tong-quat',
                     title='Dịch vụ khám sức khỏe tổng quát', health_status='LIVE'),
    ]
    write_json_artifact(
        InventoryArtifact(project_id=runtime.project.id, project_slug=runtime.project.slug, domain=domain, urls=pages),
        runtime.workspace_dir / '01_inventory.json',
    )
    result = enrich_internal_link_candidates(
        [], workspace_dir=runtime.workspace_dir, project_id=runtime.project.id, project_domain=domain,
        query_text='gói khám sức khỏe tổng quát cho trẻ em\nKhám tổng quát cho bé học sinh gồm những gì?',
        excluded_urls=set(),
    )
    urls = [item['target_url'] for item in result]
    assert domain + '/chuyen-khoa-kham-nhi/' in urls
    assert domain + '/goi-kham-suc-khoe-doanh-nghiep-co-ban/' not in urls
