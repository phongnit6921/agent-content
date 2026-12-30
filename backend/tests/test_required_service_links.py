"""Mandatory service/specialty regression: candidate recall, natural aliases and gates."""
import json
from types import SimpleNamespace

from test_token_usage import bundle
from src.models.article import LinkPatchLLMResponse
from src.models.inventory import InventoryArtifact, InventoryURL
from src.stages.stage10_internal_links import (
    _MD_LINK_RE, _service_anchor_aliases, enrich_internal_link_candidates,
    ensure_required_service_link, run_stage10_internal_links, verify_and_sanitize_internal_links,
)
from src.utils.exporters import write_json_artifact


def test_service_stays_in_pool_when_ten_related_articles_rank_higher(bundle):
    runtime, brief, *_ = bundle
    domain = runtime.project.domain
    pages = [InventoryURL(url=domain + f'/related-{i}/', slug=f'related-{i}',
                          title='Xét nghiệm đông máu cơ bản PT APTT Fibrinogen', health_status='LIVE') for i in range(15)]
    pages.append(InventoryURL(url=domain + '/chuyen-khoa-xet-nghiem/', slug='chuyen-khoa-xet-nghiem',
                              title='Chuyên khoa Xét nghiệm - TOMEC', h1='CHUYÊN KHOA XÉT NGHIỆM', health_status='LIVE'))
    write_json_artifact(InventoryArtifact(project_id=runtime.project.id, project_slug=runtime.project.slug,
                                         domain=domain, urls=pages), runtime.workspace_dir / '01_inventory.json')
    result = enrich_internal_link_candidates(
        [], workspace_dir=runtime.workspace_dir, project_id=runtime.project.id, project_domain=domain,
        query_text='Xét nghiệm đông máu cơ bản PT APTT Fibrinogen\nKhoa Xét nghiệm tại TOMEC.', excluded_urls=set(),
    )
    assert len(result) == 10
    assert any(item['target_url'].endswith('/chuyen-khoa-xet-nghiem/') for item in result)


def test_ai_abstention_still_inserts_required_specialty_on_existing_khoa_phrase(bundle):
    runtime, brief, *_ = bundle
    domain = runtime.project.domain
    brief.internal_links_to_insert = [{
        'target_url': domain + '/chuyen-khoa-xet-nghiem/', 'target_h1': 'CHUYÊN KHOA XÉT NGHIỆM',
        'anchor_texts': ['Chuyên khoa Xét nghiệm - TOMEC'], 'link_type': 'SERVICE_OR_SPECIALTY',
    }]
    md = '# Đông máu\n\n## Xét nghiệm tại TOMEC\n\nKhoa Xét nghiệm tại TOMEC thực hiện phân tích mẫu theo chỉ định của bác sĩ.\n'
    calls = []
    def ai(**kwargs):
        calls.append(kwargs)
        return LinkPatchLLMResponse(patches=[]), None
    runtime.ai_router = SimpleNamespace(call_structured_with_usage=ai)
    actual, stats = run_stage10_internal_links(runtime, brief, md)
    assert f'[Khoa Xét nghiệm]({domain}/chuyen-khoa-xet-nghiem/)' in actual
    assert _MD_LINK_RE.sub(lambda m:m[1], actual) == md
    assert stats['service_or_specialty_count'] == 1
    assert not stats['requirements_met']  # Only 1 link inserted; minimum SEO threshold is 2.
    assert len(calls) == 1  # Mandatory repair never needs another AI pass.


def test_required_service_replaces_one_optional_link_at_five_link_cap():
    domain = 'https://tomec.vn'
    service = {'target_url': domain + '/chuyen-khoa-xet-nghiem/',
               'anchor_texts':['Chuyên khoa Xét nghiệm'], 'link_type':'SERVICE_OR_SPECIALTY'}
    optional = [{'target_url': domain + f'/article-{i}/', 'anchor_texts':[f'bài liên quan {i}']} for i in range(5)]
    md = '# Xét nghiệm\n\n## Tại phòng khám\n\n' + '\n\n'.join(
        f'Tham khảo [bài liên quan {i}]({domain}/article-{i}/) để hiểu rõ thông tin về phương pháp.' for i in range(5)
    ) + '\n\nKhoa Xét nghiệm tại TOMEC thực hiện phân tích mẫu theo chỉ định của bác sĩ.\n'
    repaired = ensure_required_service_link(md, [*optional,service], project_domain=domain,
                                            verified_urls=[item['target_url'] for item in optional])
    clean, urls, issues = verify_and_sanitize_internal_links(repaired,[*optional,service],project_domain=domain)
    assert len(urls) == 5 and service['target_url'] in urls and not issues
    assert _MD_LINK_RE.sub(lambda m:m[1],clean) == _MD_LINK_RE.sub(lambda m:m[1],md)


def test_required_service_can_replace_optional_link_in_the_only_eligible_paragraph():
    domain='https://tomec.vn'
    service={'target_url':domain+'/chuyen-khoa-xet-nghiem/','anchor_texts':['Chuyên khoa Xét nghiệm']}
    optional={'target_url':domain+'/article/','anchor_texts':['các chỉ số đông máu']}
    md=f'## Xét nghiệm\n\nKhoa Xét nghiệm tại TOMEC phân tích [các chỉ số đông máu]({optional["target_url"]}) theo chỉ định.\n'
    repaired=ensure_required_service_link(md,[optional,service],project_domain=domain,verified_urls=[optional['target_url']])
    assert service['target_url'] in repaired and optional['target_url'] not in repaired
    assert _MD_LINK_RE.sub(lambda m:m[1],repaired)==_MD_LINK_RE.sub(lambda m:m[1],md)


def test_service_does_not_overwrite_existing_external_anchor_or_drop_citation():
    domain='https://tomec.vn'
    service={'target_url':domain+'/chuyen-khoa-xet-nghiem/','anchor_texts':['Chuyên khoa Xét nghiệm']}
    md='## Xét nghiệm\n\nNguồn [Khoa Xét nghiệm](https://who.int/guide). Khoa Xét nghiệm tại TOMEC thực hiện phân tích mẫu theo chỉ định.\n'
    repaired=ensure_required_service_link(md,[service],project_domain=domain,verified_urls=[])
    assert '[Khoa Xét nghiệm](https://who.int/guide)' in repaired
    assert f'[Khoa Xét nghiệm]({service["target_url"]})' in repaired
    assert repaired.count('](')==2


def test_service_alias_keeps_audience_and_does_not_fall_back_to_generic_health_anchor():
    item={'target_url':'https://tomec.vn/dich-vu-kham-suc-khoe-doanh-nghiep/',
          'target_h1':'DỊCH VỤ KHÁM SỨC KHỎE DOANH NGHIỆP', 'anchor_texts':[]}
    aliases=_service_anchor_aliases(item)
    assert any(x.casefold()=='khám sức khỏe doanh nghiệp' for x in aliases)
    assert not any(x.casefold()=='khám sức khỏe' for x in aliases)


def test_missing_service_remains_unresolved_without_inserting_wrong_audience(bundle):
    runtime, brief, *_=bundle
    domain=runtime.project.domain
    brief.internal_links_to_insert=[{'target_url':domain+'/dich-vu-doanh-nghiep/',
                                    'anchor_texts':['Khám sức khỏe doanh nghiệp']}]
    runtime.ai_router=SimpleNamespace(call_structured_with_usage=lambda **kw:(LinkPatchLLMResponse(patches=[]),None))
    md='# Khám cá nhân\n\n## Gói khám cá nhân\n\nGói khám sức khỏe tổng quát cá nhân được lựa chọn theo độ tuổi và nhu cầu.\n'
    actual,stats=run_stage10_internal_links(runtime,brief,md)
    assert actual==md and not stats['requirements_met'] and stats['requirement_errors']


def test_service_repair_mode_uses_existing_short_bold_phrase_without_any_ai_call(bundle):
    runtime, brief, *_=bundle
    domain=runtime.project.domain
    brief.internal_links_to_insert=[{'target_url':domain+'/chuyen-khoa-xet-nghiem/',
                                    'anchor_texts':['Chuyên khoa Xét nghiệm']}]
    def forbidden(**kw):
        raise AssertionError('Service-only repair must never call AI')
    runtime.ai_router=SimpleNamespace(call_structured_with_usage=forbidden)
    md='## Xét nghiệm tại TOMEC\n\n**Khoa Xét nghiệm** tại TOMEC.\n'
    actual,stats=run_stage10_internal_links(runtime,brief,md,required_service_only=True)
    assert f'**[Khoa Xét nghiệm]({domain}/chuyen-khoa-xet-nghiem/)**' in actual
    assert _MD_LINK_RE.sub(lambda m:m[1],actual)==md
    assert stats['requirements_met'] and not stats['ai_selection_completed']
    assert stats['selection_method']=='required_service_repair'
