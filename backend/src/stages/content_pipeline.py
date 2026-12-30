"""Module 2 Content & GEO/AEO Pipeline Runners (Single Article, Sprint Batch & Draft Push)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)

from src.clients.ai_router import AIRouter
from src.clients.factory import ConnectorFactory
from src.core.config import Settings
from src.core.project_service import ProjectService
from src.models.article import (
    FactSheet,
    FinalArticlePayload,
    MediaManifest,
    PreQAReport,
    SchemaBundle,
)
from src.models.roadmap import RoadmapArtifact
from src.stages.content_common import (
    ARTIFACT_FINAL_PAYLOAD,
    ARTIFACT_FACT_SHEET,
    ARTIFACT_OPTIMIZED_ARTICLE,
    atomic_write_text,
    ContentRuntime,
)
from src.stages.stage7_content_brief import _resolve_brief_slug
from src.stages.stage8_grounding import run_stage8_grounding
from src.stages.stage9_drafting_geo import run_stage9_drafting_geo
from src.stages.stage10_internal_links import run_stage10_internal_links
from src.stages.stage11_media_assets import run_stage11_media_assets
from src.stages.stage12_meta_schema import run_stage12_meta_schema
from src.stages.stage13_pre_qa_publish import (
    push_payload_to_wordpress_draft,
    run_stage13_pre_qa_publish,
)
from src.utils.exporters import read_json_artifact, write_json_artifact


@dataclass
class ContentPipelineResult:
    """Structured result returned after executing Stages 8 -> 13 for one article."""

    project_id: str
    project_slug: str
    job_id: str
    slug: str
    node_id: str
    action_tag: str
    article_dir: Path
    fact_sheet: FactSheet
    media_manifest: MediaManifest
    schema_bundle: SchemaBundle
    pre_qa_report: PreQAReport
    final_payload: FinalArticlePayload


def run_content_pipeline(
    *,
    settings: Settings,
    project_service: ProjectService,
    ai_router: AIRouter,
    connector_factory: ConnectorFactory,
    project_slug_or_id: str,
    slug: str,
    push_cms: bool = False,
    image_mode: Literal["placeholder", "generate"] | None = None,
    revision_notes: list[str] | None = None,
    refresh_grounding: bool = False,
    excluded_source_urls: set[str] | None = None,
) -> ContentPipelineResult:
    """Execute Module 2 Stages 8 -> 13 for a single brief slug, strictly isolated by `project_id`."""
    if push_cms:
        raise ValueError("Luồng viết nhanh phải qua người duyệt. Hãy duyệt nội dung, liên kết và ảnh trước khi đẩy CMS.")
    project = project_service.get_project(project_slug_or_id)
    job = project_service.create_job(
        project_id=project.id,
        job_type="content_production",
        stage="stage8_grounding",
        status="running",
        payload={
            "slug": slug,
            "push_cms": push_cms,
            "image_mode": (
                image_mode
                or settings.image_mode
                or ai_router.config.image_generation.mode
            ),
            "revision_notes_count": len(revision_notes or []),
        },
    )

    runtime = ContentRuntime(
        settings=settings,
        project=project,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
        job_id=job.id,
    )

    try:
        brief = runtime.load_brief(slug)

        previous_payload = None
        if revision_notes:
            previous_payload = read_json_artifact(
                FinalArticlePayload, runtime.article_dir(slug) / ARTIFACT_FINAL_PAYLOAD
            )
            if previous_payload.project_id != project.id or previous_payload.slug != brief.slug:
                raise ValueError("Revision payload project/article mismatch.")

        # Stage 8 prepares local project knowledge. External research belongs to
        # the single writing call; source quotas never prevent saving a draft.
        project_service.update_job(job.id, stage="stage8_grounding", status="running")
        from src.stages.editorial_research import extract_flagged_source_urls
        effective_excluded_urls = set(excluded_source_urls or set())
        effective_excluded_urls.update(extract_flagged_source_urls(revision_notes=revision_notes))

        if previous_payload is not None and not refresh_grounding:
            fact_sheet = read_json_artifact(
                FactSheet, runtime.article_dir(slug) / ARTIFACT_FACT_SHEET
            )
        else:
            if effective_excluded_urls:
                fact_sheet = run_stage8_grounding(
                    runtime, brief, excluded_source_urls=effective_excluded_urls
                )
            else:
                fact_sheet = run_stage8_grounding(runtime, brief)

        from src.stages.evidence_ledger import seal_evidence_policy
        seal_evidence_policy(runtime, fact_sheet)
        write_json_artifact(fact_sheet, runtime.article_dir(slug) / ARTIFACT_FACT_SHEET)

        # Stage 9: GEO/AEO Drafting (NO internal links here)
        project_service.update_job(job.id, stage="stage9_drafting_geo", status="running")
        metadata_updates: dict[str, str] = {}
        draft_md = run_stage9_drafting_geo(
            runtime, brief, fact_sheet, revision_notes=revision_notes,
            metadata_updates=metadata_updates,
        )

        # Internal links are a separate operator step after content approval,
        # before generating images. No additional writing call here.
        linked_md = draft_md
        atomic_write_text(linked_md, runtime.article_dir(slug) / ARTIFACT_OPTIMIZED_ARTICLE)

        # Stage 11: Media Assets Planning & Placeholder / WebP Generation
        project_service.update_job(job.id, stage="stage11_media_assets", status="running")
        media_manifest, article_with_media = run_stage11_media_assets(
            runtime, brief, linked_md, image_mode="placeholder",
            reuse_existing=previous_payload is not None,
        )

        # Stage 12: SEO Metadata + Exact FAQ Extraction + JSON-LD Validation
        project_service.update_job(job.id, stage="stage12_meta_schema", status="running")
        schema_bundle = run_stage12_meta_schema(
            runtime, brief, article_with_media, media_manifest,
            existing_metadata=(previous_payload.metadata.model_copy(update=metadata_updates)
                               if previous_payload else None),
            generated_metadata=metadata_updates if previous_payload is None else None,
        )

        # Stage 13: Deterministic Pre-QA + Final Payload + Optional WP Draft Push
        project_service.update_job(job.id, stage="stage13_pre_qa_publish", status="running")
        final_payload = run_stage13_pre_qa_publish(
            runtime,
            brief,
            schema_bundle,
            media_manifest,
            article_with_media,
            push_cms=push_cms,
        )

        project_service.update_job(
            job.id,
            stage="stage13_completed",
            status="completed",
            result={
                "slug": brief.slug,
                "node_id": brief.node_id,
                "action_tag": fact_sheet.action_tag,
                "pre_qa_passed": final_payload.pre_qa_report.passed,
                "word_count": final_payload.pre_qa_report.word_count,
                "geo_readiness_score": final_payload.pre_qa_report.geo_readiness_score,
                "cms_post_id": final_payload.cms_post_id,
                "cms_status": final_payload.cms_status,
            },
            mark_completed=True,
        )

        return ContentPipelineResult(
            project_id=project.id,
            project_slug=project.slug,
            job_id=job.id,
            slug=brief.slug,
            node_id=brief.node_id,
            action_tag=fact_sheet.action_tag,
            article_dir=runtime.article_dir(brief.slug),
            fact_sheet=fact_sheet,
            media_manifest=media_manifest,
            schema_bundle=schema_bundle,
            pre_qa_report=final_payload.pre_qa_report,
            final_payload=final_payload,
        )
    except Exception as exc:
        project_service.update_job(
            job.id,
            status="failed",
            error_message=str(exc),
            mark_completed=True,
        )
        raise


def run_content_sprint(
    *,
    settings: Settings,
    project_service: ProjectService,
    ai_router: AIRouter,
    connector_factory: ConnectorFactory,
    project_slug_or_id: str,
    sprint_week: int,
    push_cms: bool = False,
    image_mode: Literal["placeholder", "generate"] | None = None,
) -> tuple[str, list[ContentPipelineResult]]:
    """Run Stages 8 -> 13 sequentially for all briefs scheduled in a Sprint week."""
    project = project_service.get_project(project_slug_or_id)
    runtime = ContentRuntime(
        settings=settings,
        project=project,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
    )

    roadmap = read_json_artifact(RoadmapArtifact, runtime.roadmap_path)
    sprint_nodes = [
        n
        for n in roadmap.nodes
        if n.sprint_week == sprint_week and n.action_tag != "KEEP"
    ]
    if not sprint_nodes:
        raise ValueError(
            f"No actionable nodes scheduled for sprint_week={sprint_week} in project '{project.slug}'."
        )

    slugs_with_briefs: list[str] = []
    for node in sprint_nodes:
        candidate_slug = _resolve_brief_slug(node)
        if (runtime.briefs_dir / f"{candidate_slug}_brief.json").is_file():
            slugs_with_briefs.append(candidate_slug)

    if not slugs_with_briefs:
        raise FileNotFoundError(
            f"No ContentBrief files found in {runtime.briefs_dir} for Sprint {sprint_week}. "
            f"Hãy chạy `python -m src.main brief --project {project.slug} --sprint {sprint_week}` trước."
        )

    batch_job = project_service.create_job(
        project_id=project.id,
        job_type="content_sprint",
        stage=f"sprint_{sprint_week}",
        status="running",
        payload={
            "sprint_week": sprint_week,
            "slugs": slugs_with_briefs,
            "push_cms": push_cms,
        },
    )

    results: list[ContentPipelineResult] = []
    try:
        for slug in slugs_with_briefs:
            res = run_content_pipeline(
                settings=settings,
                project_service=project_service,
                ai_router=ai_router,
                connector_factory=connector_factory,
                project_slug_or_id=project.id,
                slug=slug,
                push_cms=push_cms,
                image_mode=image_mode,
            )
            results.append(res)

        project_service.update_job(
            batch_job.id,
            stage=f"sprint_{sprint_week}_completed",
            status="completed",
            result={
                "sprint_week": sprint_week,
                "articles_produced": len(results),
                "slugs": [r.slug for r in results],
                "all_pre_qa_passed": all(r.pre_qa_report.passed for r in results),
            },
            mark_completed=True,
        )
        return batch_job.id, results
    except Exception as exc:
        project_service.update_job(
            batch_job.id,
            status="failed",
            error_message=str(exc),
            mark_completed=True,
        )
        raise


def run_publish_draft(
    *,
    settings: Settings,
    project_service: ProjectService,
    ai_router: AIRouter,
    connector_factory: ConnectorFactory,
    project_slug_or_id: str,
    slug: str,
) -> tuple[str, FinalArticlePayload]:
    """Push an existing (possibly human-edited) `final_payload.json` to WordPress as Draft."""
    project = project_service.get_project(project_slug_or_id)
    job = project_service.create_job(
        project_id=project.id,
        job_type="content_publish_draft",
        stage="publish_draft",
        status="running",
        payload={"slug": slug},
    )
    runtime = ContentRuntime(
        settings=settings,
        project=project,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
        job_id=job.id,
    )

    try:
        payload_path = runtime.article_dir(slug) / ARTIFACT_FINAL_PAYLOAD
        payload = read_json_artifact(FinalArticlePayload, payload_path)
        if payload.project_id != project.id:
            raise ValueError(
                f"Cross-project isolation violation: payload belongs to '{payload.project_id}', "
                f"expected '{project.id}'."
            )

        updated, _post_res = push_payload_to_wordpress_draft(runtime, payload)
        project_service.update_job(
            job.id,
            stage="publish_draft_completed",
            status="completed",
            result={
                "slug": updated.slug,
                "cms_post_id": updated.cms_post_id,
                "cms_edit_url": updated.cms_edit_url,
                "cms_status": updated.cms_status,
            },
            mark_completed=True,
        )
        return job.id, updated
    except Exception as exc:
        project_service.update_job(
            job.id,
            status="failed",
            error_message=str(exc),
            mark_completed=True,
        )
        raise
