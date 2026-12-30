"""Fast writing is the only production flow: one write, code QA, human review."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import yaml

from test_token_usage import bundle, BODY
from test_content_quality_flow import make_orchestrator, make_job
from test_free_serp_and_fallback import _make_runtime
from src.models.ai import AIUsageRecord
from src.models.article import ArticleDraftLLMResponse, FinalArticlePayload
from src.models.brief import ContentBriefLLMResponse, HeadingOutlineItem
from src.models.orchestrator import OrchestratorJobStatus as S
from src.models.roadmap import RoadmapNode
from src.stages.content_pipeline import run_content_pipeline
from src.stages.stage7_content_brief import run_stage7_content_brief
from src.stages.stage8_grounding import run_stage8_grounding
from src.utils.exporters import read_json_artifact, write_json_artifact


def test_overlong_draft_and_bad_metadata_are_saved_after_one_call(bundle, monkeypatch):
    runtime, brief, facts, provider, image = bundle
    (runtime.workspace_dir / 'brand_voice.yaml').write_text(yaml.safe_dump({
        'target_word_count_range': [100, 200], 'min_external_sources': 3,
    }), encoding='utf8')
    monkeypatch.setattr('src.stages.content_pipeline.run_stage8_grounding', lambda *a, **k: facts)
    calls=[]
    def write(**kwargs):
        calls.append(kwargs)
        assert kwargs['response_model'] is ArticleDraftLLMResponse
        assert kwargs['enable_search']
        return ArticleDraftLLMResponse(markdown_content=BODY + '\n' + ('nội dung ' * 250),
            seo_title='', meta_description=''), AIUsageRecord(provider='gemini', model='test')
    monkeypatch.setattr(runtime.ai_router, 'call_structured_with_usage', write)
    result=run_content_pipeline(settings=runtime.settings, project_service=runtime.project_service,
        ai_router=runtime.ai_router, connector_factory=runtime.connector_factory,
        project_slug_or_id=runtime.project.id, slug=brief.slug, image_mode='generate')
    assert len(calls)==1
    assert result.media_manifest.image_mode=='placeholder'
    assert result.final_payload.metadata.seo_title == ''
    assert result.pre_qa_report.word_count > 200
    assert not result.pre_qa_report.passed
    assert (result.article_dir/'final_payload.json').is_file()
    assert image.read_bytes()==b'saved-image-content'
    orch=make_orchestrator(runtime,monkeypatch);job=make_job(orch,runtime,brief)
    report=orch._run_qa_for_job(job)
    assert report.review_method=='code' and report.overall_score is None
    assert any('[WORD_COUNT]' in x for x in report.soft_warnings)
    assert not any('[WORD_COUNT]' in x for x in report.hard_errors)
    assert any('[ONPAGE_META]' in x for x in report.hard_errors)
    assert any('[EXTERNAL_SOURCES]' in x for x in report.soft_warnings)
    assert len(calls)==1


def test_stage8_local_knowledge_never_calls_ai_or_external_research(bundle, monkeypatch):
    runtime,brief,_,_,_=bundle
    kb=runtime.workspace_dir/'knowledge_base';kb.mkdir(exist_ok=True)
    (kb/'service.md').write_text('# Dịch vụ\n\nKhám tổng quát gồm tư vấn theo nhu cầu tại cơ sở.\n',encoding='utf8')
    def forbidden(*a,**k): pytest.fail('Local context must not use AI, embeddings or external research')
    monkeypatch.setattr(runtime.ai_router,'embed_texts_with_meta',forbidden)
    monkeypatch.setattr(runtime.ai_router,'call_structured_with_usage',forbidden)
    monkeypatch.setattr('src.stages.editorial_research.research_external_sources',forbidden)
    runtime.connector_factory=SimpleNamespace(create=forbidden)
    sheet=run_stage8_grounding(runtime,brief)
    assert sheet.project_id==runtime.project.id
    assert sheet.verified_facts
    assert sheet.embedding_provider=='local'


def test_code_qa_and_content_approval_do_not_require_ai_judge(bundle,monkeypatch):
    runtime,brief,facts,provider,_=bundle
    brief.internal_links_to_insert=[{"target_url":runtime.project.domain+'/dich-vu/',"anchor_text":"liên kết"}]
    write_json_artifact(brief,runtime.briefs_dir/(brief.slug+'_brief.json'))
    monkeypatch.setattr('src.stages.content_pipeline.run_stage8_grounding',lambda *a,**k:facts)
    orch=make_orchestrator(runtime,monkeypatch);job=make_job(orch,runtime,brief)
    job,report=orch.process_job(job.job_id)
    assert job.status==S.AWAITING_APPROVAL and report.review_method=='code'
    assert len(provider.calls)==1
    assert not orch.load_latest_qa_report(job).stale
    result=orch.approve_content(job.job_id)
    assert result.job.status==S.AWAITING_MEDIA
    assert len(provider.calls)==1
    _,rechecked=orch.run_optional_qa(job.job_id)
    assert rechecked.review_method=='code' and not rechecked.judge_provider
    assert len(provider.calls)==1


def test_overlong_article_can_skip_shortening_and_proceed_to_internal_links(bundle, monkeypatch):
    runtime, brief, facts, provider, image = bundle
    brief.internal_links_to_insert = [{"target_url": runtime.project.domain + "/dich-vu/", "anchor_text": "liên kết"}]
    write_json_artifact(brief, runtime.briefs_dir / (brief.slug + '_brief.json'))
    monkeypatch.setattr('src.stages.content_pipeline.run_stage8_grounding', lambda *a, **k: facts)
    orch = make_orchestrator(runtime, monkeypatch)
    job, _ = orch.process_job(make_job(orch, runtime, brief).job_id)
    path = runtime.article_dir(brief.slug) / 'final_payload.json'
    payload = read_json_artifact(FinalArticlePayload, path)
    payload.markdown_content += '\n\n' + ('Nội dung bổ sung. ' * 100)
    from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
    payload.html_content = convert_markdown_to_html(payload.markdown_content)
    write_json_artifact(payload, path)
    saved = path.read_bytes()
    calls_before = len(provider.calls)

    job, report = orch.run_optional_qa(job.job_id)
    assert report.deterministic_passed and report.verdict == 'PASS', report.hard_errors
    assert any('[WORD_COUNT]' in warning for warning in report.soft_warnings)
    assert not any('[WORD_COUNT]' in error for error in report.hard_errors)
    assert not any('[WORD_COUNT]' in note for note in report.actionable_revision_notes)
    assert not orch.load_latest_qa_report(job).stale
    result = orch.approve_content(job.job_id)
    assert result.job.status == S.AWAITING_MEDIA
    assert not result.job.metadata.get('internal_links_applied')
    assert len(provider.calls) == calls_before
    assert path.read_bytes() == saved
    assert image.read_bytes() == b'saved-image-content'


def test_brief_reuse_skips_serp_and_ai_but_changed_inputs_rebuild(tmp_path):
    ai=MagicMock()
    ai.embed_texts.return_value=[[1.0,0.0]]
    ai.call_structured_with_usage.return_value=(ContentBriefLLMResponse(
        recommended_title_options=['Khám tổng quát'],
        heading_outline=[HeadingOutlineItem(level='H2',text='Quy trình')]),SimpleNamespace())
    runtime=_make_runtime(tmp_path,ai_router=ai)
    node=RoadmapNode(node_id='n',cluster_id='c',role='PILLAR',section='CORE',
        main_keyword='khám tổng quát',search_intent='INFORMATIONAL',page_type='BLOG_GUIDE',action_tag='NEW',target_url='')
    with patch('src.clients.dataforseo_client.DataForSEOConnector.get_autocomplete_ideas',return_value=[]):
        first=run_stage7_content_brief(runtime,prepared_nodes=[node])[0]
    assert first.input_fingerprint
    count=ai.call_structured_with_usage.call_count
    with patch('src.clients.dataforseo_client.DataForSEOConnector.get_autocomplete_ideas',side_effect=AssertionError('No repeat SERP')):
        cached=run_stage7_content_brief(runtime,prepared_nodes=[node],reuse_existing=True)[0]
    assert cached.generated_at==first.generated_at
    assert ai.call_structured_with_usage.call_count==count
    node.secondary_keywords=['chuẩn bị khám']
    with patch('src.clients.dataforseo_client.DataForSEOConnector.get_autocomplete_ideas',return_value=[]):
        changed=run_stage7_content_brief(runtime,prepared_nodes=[node],reuse_existing=True)[0]
    assert changed.input_fingerprint!=first.input_fingerprint
    assert ai.call_structured_with_usage.call_count==count+1


def test_code_qa_blocks_competitor_links_including_approval_gate(bundle,monkeypatch):
    runtime,brief,facts,_,_=bundle
    context=runtime.load_source_context();context.competitor_domains=['rival.example']
    monkeypatch.setattr(type(runtime),'load_source_context',lambda self:context)
    monkeypatch.setattr('src.stages.content_pipeline.run_stage8_grounding',lambda *a,**k:facts)
    orch=make_orchestrator(runtime,monkeypatch);job=make_job(orch,runtime,brief)
    job,_=orch.process_job(job.job_id)
    path=runtime.article_dir(brief.slug)/'final_payload.json'
    payload=read_json_artifact(FinalArticlePayload,path)
    payload.markdown_content+='\n[Đối thủ](https://sub.rival.example/source)\n'
    from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
    payload.html_content=convert_markdown_to_html(payload.markdown_content)
    write_json_artifact(payload,path)
    report=orch._run_qa_for_job(job)
    assert any('[COMPETITOR_SOURCE]' in e for e in report.hard_errors)
    from src.core.exceptions import PublishGuardrailError
    with pytest.raises(PublishGuardrailError,match='COMPETITOR_SOURCE'):
        orch.approve_content(job.job_id)


def test_writing_cannot_push_cms_before_human_review(bundle):
    runtime,brief,_,provider,_=bundle
    with pytest.raises(ValueError,match='người duyệt'):
        run_content_pipeline(settings=runtime.settings,project_service=runtime.project_service,
            ai_router=runtime.ai_router,connector_factory=runtime.connector_factory,
            project_slug_or_id=runtime.project.id,slug=brief.slug,push_cms=True)
    assert not provider.calls


def test_code_qa_does_not_need_source_ledger_or_ai_budget(bundle,monkeypatch):
    runtime,brief,_,provider,_=bundle
    orch=make_orchestrator(runtime,monkeypatch);job=make_job(orch,runtime,brief)
    job=orch.store.transition_status(job.job_id,S.DRAFTING)
    job=orch.store.transition_status(job.job_id,S.QA_CHECKING)
    (runtime.article_dir(brief.slug)/'01_fact_sheet.json').unlink()
    monkeypatch.setattr(orch.guardrails,'check_daily_budget',lambda *a,**k:pytest.fail('Code QA needs no AI budget'))
    result,report=orch.process_job(job.job_id)
    assert result.status==S.AWAITING_APPROVAL and report.review_method=='code'
    assert not provider.calls
    assert not orch.load_latest_qa_report(result).stale


def test_image_generation_requires_links_before_spending_on_images(bundle,monkeypatch):
    from fastapi import HTTPException
    from src.api.routes.approvals import generate_article_media
    runtime,brief,_,_,_=bundle
    orch=make_orchestrator(runtime,monkeypatch);job=make_job(orch,runtime,brief)
    for state in (S.DRAFTING,S.QA_CHECKING,S.AWAITING_APPROVAL,S.AWAITING_MEDIA):
        job=orch.store.transition_status(job.job_id,state)
    container=SimpleNamespace(orchestrator=orch)
    with pytest.raises(HTTPException,match='') as exc:
        generate_article_media(job.job_id,request=SimpleNamespace(),req=None,project_id=None,container=container)
    assert exc.value.status_code==400
    assert 'liên kết nội bộ' in exc.value.detail
