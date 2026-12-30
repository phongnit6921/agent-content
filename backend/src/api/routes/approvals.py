"""Human-in-the-loop Approval Queue, Placeholder Editor, Real Diff & Media endpoints (Module 5)."""

from __future__ import annotations

from src.core.media_library import load_library, prepare_asset_inputs
from src.prompts.featured_image import build_featured_image_prompt

import difflib
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, Response
from sqlalchemy import select

from src.api.deps import AppContainer, get_container, resolve_project
from src.api.schemas import (
    ApprovalDetailResponse,
    ApprovalQueueItem,
    ApproveContentRequest,
    ApproveJobRequest,
    ApproveMediaRequest,
    ExtractedLinkItem,
    GenerateArticleMediaRequest,
    GenerateArticleMediaResponse,
    MediaGenerationItemResult,
    RejectJobRequest,
    ReopenContentRequest,
    ReviseJobRequest,
    ReviseJobResponse,
    RunInternalLinksResponse,
    RunOptionalQAResponse,
    UpdateApprovalContentRequest,
    UploadArticleMediaResponse,
    VerifyLivePublicationRequest,
)
from src.api.security_local import resolve_verified_operator_actor
from src.clients.image_client import build_image_client, optimize_to_webp
from src.clients.providers.base_provider import estimate_image_usd
from src.core.db_models import OrchestratorJobORM, ProjectORM
from src.core.exceptions import (
    BudgetExceededError,
    DuplicateJobLeaseError,
    InvalidStateTransitionError,
    PublishGuardrailError,
)
from src.core.tomec_portal_service import sync_live_publication_to_portal
from src.models.ai import AIUsageRecord
from src.models.article import FactSheet, FinalArticlePayload, MediaManifest
from src.models.brief import ContentBrief
from src.models.orchestrator import (
    ApprovalActionResult,
    OrchestratorJobRecord,
    OrchestratorJobStatus,
    QACheckResult,
)
from src.stages.content_common import (
    ARTIFACT_DRAFT_RAW,
    ARTIFACT_FACT_SHEET,
    ARTIFACT_FINAL_PAYLOAD,
    ARTIFACT_HTML_EXPORT,
    ARTIFACT_MEDIA_MANIFEST,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ARTIFACT_SCHEMA_JSONLD,
    ARTICLES_SUBDIR,
    ASSETS_SUBDIR,
    ContentRuntime,
    atomic_write_text,
)
from src.stages.stage8_grounding import ARTIFACT_ORIGINAL_LIVE_MD
from src.stages.stage11_media_assets import (
    _inject_media_into_markdown,
    plan_media_assets_for_markdown,
)
from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
from src.stages.stage19_qa_deterministic import (
    load_qa_rubric,
    run_stage19_qa_deterministic,
    scan_payload_placeholders_and_leaks,
)
from src.stages.stage20_qa_llm_judge import (
    audit_article_claims_against_fact_sheet,
    decide_qa_verdict,
    determine_release_readiness,
)
from src.utils.article_exporter import (
    ExportFormat,
    ImageDownloadFormat,
    build_article_images_zip,
    build_content_disposition,
    convert_image_for_export,
    export_article_to_docx,
    export_article_to_pdf,
    resolve_article_export_bundle,
)
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.html_sanitizer import build_sandboxed_preview_srcdoc
from src.utils.text_norm import strip_vietnamese_accents

router = APIRouter(prefix="/api/approvals", tags=["Approvals"])

PLACEHOLDER_REGEX = re.compile(r"\[CẦN BỔ SUNG[^\]]*\]", re.IGNORECASE)

DiffSourceType = Literal[
    "cms_live_backup",
    "scraped_full_markdown",
    "raw_draft",
    "summary_fallback",
    "none",
]


def _resolve_article_dir(container: AppContainer, job: OrchestratorJobRecord) -> Path:
    meta_dir = job.metadata.get("article_dir")
    if meta_dir:
        p = Path(str(meta_dir))
        if p.is_dir():
            return p
    proj = container.project_service.get_project(job.project_id)
    return (
        container.project_service.project_workspace_dir(proj.slug)
        / ARTICLES_SUBDIR
        / job.slug
    )


def _load_payload_and_fact_sheet(
    container: AppContainer, job: OrchestratorJobRecord
) -> tuple[FinalArticlePayload | None, FactSheet | None]:
    article_dir = _resolve_article_dir(container, job)
    payload: FinalArticlePayload | None = None
    fact_sheet: FactSheet | None = None

    payload_path = article_dir / ARTIFACT_FINAL_PAYLOAD
    if payload_path.is_file():
        try:
            loaded = read_json_artifact(FinalArticlePayload, payload_path)
            if not loaded.project_id or loaded.project_id == job.project_id:
                # Upgrade known old auto-generated English briefs without touching existing image files.
                old_auto = [asset for asset in loaded.media_assets if asset.prompt_or_instruction.startswith("Editorial illustration for the topic:")]
                if old_auto:
                    planned = plan_media_assets_for_markdown(
                        slug=loaded.slug, main_keyword=loaded.metadata.focus_keyword,
                        article_markdown=loaded.markdown_content,
                    )
                    for asset in old_auto:
                        replacement = next((item for item in planned if item.image_type == asset.image_type and item.placement_heading == asset.placement_heading), None)
                        if replacement is None:
                            candidates = plan_media_assets_for_markdown(
                                slug=loaded.slug, main_keyword=loaded.metadata.focus_keyword,
                                article_markdown=f"# {asset.placement_heading}\n## {asset.placement_heading}\n",
                                illustration_count=1,
                            )
                            replacement = candidates[0 if asset.image_type == "HERO" else 1]
                        asset.prompt_or_instruction = replacement.prompt_or_instruction
                        asset.thumbnail_text = replacement.thumbnail_text
                for asset in loaded.media_assets:
                    if asset.image_type == "HERO":
                        asset.prompt_or_instruction = build_featured_image_prompt(asset.placement_heading)
                payload = loaded
        except Exception:
            payload = None

    fact_path = article_dir / ARTIFACT_FACT_SHEET
    if fact_path.is_file():
        try:
            loaded_fs = read_json_artifact(FactSheet, fact_path)
            if not loaded_fs.project_id or loaded_fs.project_id == job.project_id:
                fact_sheet = loaded_fs
        except Exception:
            fact_sheet = None

    return payload, fact_sheet


def _extract_host(raw_url: str) -> str:
    candidate = (raw_url or "").strip()
    if not candidate:
        return ""
    if "://" not in candidate:
        candidate = f"https://{candidate}"
    return (urlsplit(candidate).hostname or "").lower().removeprefix("www.")


def _extract_links_from_html(
    html: str, project_domain: str = "", *,
    allowed_links: list[dict] | None = None, current_url: str = "",
) -> list[ExtractedLinkItem]:
    from src.stages.internal_link_policy import audit_internal_anchors, LINK_ISSUE_LABELS
    soup = BeautifulSoup(html or "", "html.parser")
    return [
        ExtractedLinkItem(
            href=str(node.get("href") or ""), anchor_text=node.get_text(" ", strip=True),
            in_heading="heading" in issues, valid=not issues,
            reason="; ".join(LINK_ISSUE_LABELS[code] for code in issues),
        )
        for node, issues in audit_internal_anchors(
            soup, project_domain=project_domain, allowed_links=allowed_links, current_url=current_url,
        )
    ]


def _resolve_real_diff_baseline(
    article_dir: Path,
    fact_sheet: FactSheet | None,
) -> tuple[str, DiffSourceType]:
    """Resolve full-text baseline for Split-View Diff instead of 6-line summary (`Section 23`)."""
    backup_path = article_dir / "00_cms_live_backup.json"
    if backup_path.is_file():
        try:
            backup = json.loads(backup_path.read_text(encoding="utf-8"))
            raw_wp = str(backup.get("raw_content") or "").strip()
            if raw_wp:
                return raw_wp, "cms_live_backup"
            rendered_wp = str(backup.get("rendered_content") or "").strip()
            if rendered_wp:
                soup = BeautifulSoup(rendered_wp, "html.parser")
                return soup.get_text("\n", strip=True), "cms_live_backup"
        except Exception:
            pass

    live_md_path = article_dir / ARTIFACT_ORIGINAL_LIVE_MD
    if live_md_path.is_file():
        live_md = live_md_path.read_text(encoding="utf-8", errors="ignore").strip()
        if live_md:
            return live_md, "scraped_full_markdown"

    if fact_sheet and fact_sheet.original_scraped_markdown:
        if fact_sheet.original_scraped_markdown.strip():
            return fact_sheet.original_scraped_markdown.strip(), "scraped_full_markdown"

    raw_draft_path = article_dir / ARTIFACT_DRAFT_RAW
    if raw_draft_path.is_file():
        raw_draft = raw_draft_path.read_text(encoding="utf-8", errors="ignore").strip()
        if raw_draft:
            return raw_draft, "raw_draft"

    if fact_sheet and fact_sheet.existing_content_summary:
        return fact_sheet.existing_content_summary, "summary_fallback"

    return "", "none"


def _collect_all_placeholders(
    payload: FinalArticlePayload | None,
    qa_report: QACheckResult | None,
) -> list[str]:
    placeholders_set: list[str] = []
    if payload is not None:
        all_ph, meta_ph, _leaks = scan_payload_placeholders_and_leaks(payload)
        for p in [*all_ph, *meta_ph]:
            if p not in placeholders_set:
                placeholders_set.append(p)
        for match in PLACEHOLDER_REGEX.findall(payload.markdown_content or ""):
            if match not in placeholders_set:
                placeholders_set.append(match)
    elif qa_report is not None:
        for p in qa_report.placeholders_found:
            if p not in placeholders_set:
                placeholders_set.append(p)
    return placeholders_set


def _build_approval_detail_response(
    container: AppContainer,
    job: OrchestratorJobRecord,
) -> ApprovalDetailResponse:
    article_dir = _resolve_article_dir(container, job)
    qa_report = container.orchestrator.load_latest_qa_report(job)
    payload, fact_sheet = _load_payload_and_fact_sheet(container, job)
    approvals = container.orchestrator.store.list_approvals(
        job.project_id, job_id=job.job_id
    )

    diff_old_text, diff_source = _resolve_real_diff_baseline(article_dir, fact_sheet)
    diff_new_text = payload.markdown_content if payload else ""
    from_label_map: dict[DiffSourceType, str] = {
        "cms_live_backup": "WordPress Live Backup (Toàn văn)",
        "scraped_full_markdown": "Bài Live Đã Cào (Toàn văn)",
        "raw_draft": "Bản Nháp Đầu Tiên (02_draft_raw.md)",
        "summary_fallback": "Tóm tắt bài cũ (Fallback)",
        "none": "Trống",
    }

    diff_unified = ""
    if diff_old_text and diff_new_text:
        diff_lines = list(
            difflib.unified_diff(
                diff_old_text.splitlines(),
                diff_new_text.splitlines(),
                fromfile=from_label_map[diff_source],
                tofile="Phiên bản hiện tại (Optimized)",
                lineterm="",
                n=2,
            )
        )
        diff_unified = "\n".join(diff_lines)

    project_domain = ""
    content_brief: ContentBrief | None = None
    try:
        proj = container.project_service.get_project(job.project_id)
        project_domain = proj.domain or ""
        briefs_dir = (
            container.project_service.project_workspace_dir(proj.slug)
            / "07_briefs"
        )
        brief_path = next(
            (
                p
                for p in (
                    briefs_dir / f"{job.slug}_brief.json",
                    briefs_dir / f"{job.slug}.json",
                )
                if p.is_file()
            ),
            None,
        )
        if brief_path is not None:
            loaded_brief = read_json_artifact(ContentBrief, brief_path)
            if not loaded_brief.project_id or loaded_brief.project_id == job.project_id:
                content_brief = loaded_brief
    except Exception:
        content_brief = None
    if not project_domain:
        project_domain = (payload.target_url if payload and payload.target_url else "") or job.target_url or ""

    placeholders_set = _collect_all_placeholders(payload, qa_report)
    internal_links = _extract_links_from_html(
        payload.html_content if payload else "",
        project_domain=project_domain,
        allowed_links=content_brief.internal_links_to_insert if content_brief else None,
        current_url=(payload.target_url if payload else "") or job.target_url,
    )
    serp_preview = {
        "title": payload.metadata.seo_title if payload else job.slug,
        "url": (payload.target_url if payload and payload.target_url else job.target_url),
        "description": payload.metadata.meta_description if payload else "",
    }
    srcdoc = (
        build_sandboxed_preview_srcdoc(
            payload.html_content,
            title=payload.metadata.seo_title or job.slug,
        )
        if payload and payload.html_content
        else ""
    )

    return ApprovalDetailResponse(
        job=job,
        qa_report=qa_report,
        payload=payload,
        fact_sheet=fact_sheet,
        content_brief=content_brief,
        approvals=approvals,
        diff_old_text=diff_old_text,
        diff_new_text=diff_new_text,
        diff_unified=diff_unified,
        diff_source=diff_source,
        sandboxed_preview_srcdoc=srcdoc,
        internal_links=internal_links,
        placeholders=placeholders_set,
        serp_preview=serp_preview,
    )


MEDIA_EDITABLE_STATUSES: frozenset[OrchestratorJobStatus] = frozenset(
    {
        OrchestratorJobStatus.AWAITING_MEDIA,
        OrchestratorJobStatus.MEDIA_APPROVED,
        OrchestratorJobStatus.CMS_DRAFT_PUSHED,
    }
)


def _require_media_stage_unlocked(job: OrchestratorJobRecord) -> None:
    """Block ALL image generation/upload/delete operations until article content is approved OK."""
    if job.status in MEDIA_EDITABLE_STATUSES:
        return
    if job.status == OrchestratorJobStatus.AWAITING_APPROVAL:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Chưa duyệt nội dung: vui lòng duyệt nội dung bài viết OK trước khi mở khóa luồng tạo ảnh."
            ),
        )
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            f"Không thể tạo hoặc chỉnh sửa ảnh khi job đang ở trạng thái '{job.status.value}'. "
            "Luồng tạo ảnh chỉ mở sau khi bài viết đã được duyệt nội dung (AWAITING_MEDIA)."
        ),
    )


def _invalidate_media_approval_if_needed(
    container: AppContainer,
    job: OrchestratorJobRecord,
    *,
    actor: str,
    reason: str,
) -> OrchestratorJobRecord:
    """If media changes after `MEDIA_APPROVED`, revert to `AWAITING_MEDIA` so updated images are re-approved."""
    if job.status != OrchestratorJobStatus.MEDIA_APPROVED:
        return job
    updated = container.orchestrator.store.transition_status(
        job.job_id,
        OrchestratorJobStatus.AWAITING_MEDIA,
        actor=actor,
        clear_error=True,
        audit_detail={"reason": reason},
    )
    container.task_runner.events.publish(
        updated.job_id,
        "status_update",
        {"status": updated.status.value, "reason": reason},
    )
    return updated


@router.get("", response_model=list[ApprovalQueueItem])
def list_approval_queue(
    project_id: str | None = Query(default=None),
    include_all_statuses: bool = Query(default=False),
    stage: Literal["all", "content", "media", "publish"] | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> list[ApprovalQueueItem]:
    """List jobs awaiting content review, image generation/review, WP push, or human intervention."""
    resolved_pid: str | None = None
    if project_id:
        resolved_pid = resolve_project(project_id, container).id

    if include_all_statuses:
        target_statuses = None
    elif stage == "content":
        target_statuses = [
            OrchestratorJobStatus.AWAITING_APPROVAL.value,
            OrchestratorJobStatus.FAILED_NEEDS_HUMAN.value,
        ]
    elif stage == "media":
        target_statuses = [
            OrchestratorJobStatus.AWAITING_MEDIA.value,
            OrchestratorJobStatus.MEDIA_APPROVED.value,
        ]
    elif stage == "publish":
        target_statuses = [
            OrchestratorJobStatus.MEDIA_APPROVED.value,
            OrchestratorJobStatus.CMS_DRAFT_PUSHED.value,
        ]
    else:
        target_statuses = [
            OrchestratorJobStatus.AWAITING_APPROVAL.value,
            OrchestratorJobStatus.AWAITING_MEDIA.value,
            OrchestratorJobStatus.MEDIA_APPROVED.value,
            OrchestratorJobStatus.CMS_DRAFT_PUSHED.value,
            OrchestratorJobStatus.FAILED_NEEDS_HUMAN.value,
        ]

    with container.db.session() as sess:
        stmt = (
            select(OrchestratorJobORM, ProjectORM.slug)
            .join(ProjectORM, ProjectORM.id == OrchestratorJobORM.project_id)
            .order_by(OrchestratorJobORM.updated_at.desc())
        )
        if resolved_pid is not None:
            stmt = stmt.where(OrchestratorJobORM.project_id == resolved_pid)
        if target_statuses is not None:
            stmt = stmt.where(OrchestratorJobORM.status.in_(target_statuses))
        rows = sess.execute(stmt).all()

    items: list[ApprovalQueueItem] = []
    for orm, proj_slug in rows:
        job = container.orchestrator.store._to_job_record(orm, project_slug=proj_slug)
        qa: QACheckResult | None = container.orchestrator.load_latest_qa_report(job)
        payload, _fs = _load_payload_and_fact_sheet(container, job)
        ph_list = _collect_all_placeholders(payload, qa)
        media_ready = 0
        media_total = 0
        media_missing_ai = 0
        media_hero_ready = False
        media_min_ready = False
        if payload is not None:
            article_dir = _resolve_article_dir(container, job)
            media_info = container.orchestrator._inspect_media_requirements(
                payload, article_dir
            )
            media_ready = int(media_info["ready_count"])
            media_total = int(media_info["total_count"])
            media_missing_ai = len(media_info["missing_ai"])
            media_hero_ready = bool(media_info["hero_ok"])
            media_min_ready = bool(media_info["can_approve"])

        items.append(
            ApprovalQueueItem(
                job=job,
                seo_title=payload.metadata.seo_title if payload else job.slug,
                main_keyword=(
                    (payload.metadata.focus_keyword if payload else "")
                    or str(job.metadata.get("main_keyword") or "")
                ),
                action_tag=(
                    payload.action_tag
                    if payload
                    else str(job.metadata.get("action_tag") or "NEW")
                ),
                word_count=payload.pre_qa_report.word_count if payload else 0,
                placeholder_count=len(ph_list),
                hard_error_count=len(qa.hard_errors) if qa else 0,
                hallucination_count=len(qa.hallucination_flags) if qa else 0,
                unverified_claim_count=len(qa.unverified_claims) if qa else 0,
                media_total_count=media_total,
                media_ready_count=media_ready,
                media_missing_ai_count=media_missing_ai,
                media_hero_ready=media_hero_ready,
                media_min_ready=media_min_ready,
                release_readiness=(
                    "NEEDS_DATA_COMPLETION"
                    if len(ph_list) > 0
                    else (qa.release_readiness if qa else "PUBLISH_READY")
                ),
                pass_scope=qa.pass_scope if qa else "PUBLISH_READY",
                requires_same_provider_confirm=(
                    qa.requires_same_provider_confirm if qa else False
                ),
                qa_scores=qa.scores if qa else {},
                summary_for_human=(
                    qa.summary_for_human if qa else (job.error_message or "")
                ),
            )
        )
    return items


@router.get("/{job_id}", response_model=ApprovalDetailResponse)
def get_approval_detail(
    job_id: str,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> ApprovalDetailResponse:
    """Return full Split-View review bundle for a single job."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return _build_approval_detail_response(container, job)


@router.put("/{job_id}/content", response_model=ApprovalDetailResponse)
def update_approval_content_endpoint(
    job_id: str,
    req: UpdateApprovalContentRequest,
    request: Request,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> ApprovalDetailResponse:
    """Fill `[CẦN BỔ SUNG]` placeholders or edit Markdown/Meta directly on Dashboard, then re-run 0-token Stage 19 QA (`F01`)."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if container.task_runner.is_running(job.job_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Job '{job.job_id}' đang chạy trong tiến trình nền; vui lòng đợi hoàn tất trước khi sửa nội dung.",
        )

    if job.status in (
        OrchestratorJobStatus.AWAITING_MEDIA,
        OrchestratorJobStatus.MEDIA_APPROVED,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Nội dung đã được duyệt và đang ở bước tạo/duyệt ảnh. "
                "Vui lòng bấm 'Quay lại duyệt nội dung' trước khi chỉnh sửa chữ để đảm bảo duyệt lại nội dung."
            ),
        )

    article_dir = _resolve_article_dir(container, job)
    payload, fact_sheet = _load_payload_and_fact_sheet(container, job)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy final_payload.json cho job này.",
        )

    md_text = (
        req.markdown_content
        if req.markdown_content is not None
        else payload.markdown_content
    )
    seo_title = (
        req.seo_title.strip()
        if req.seo_title is not None and req.seo_title.strip()
        else payload.metadata.seo_title
    )
    meta_desc = (
        req.meta_description.strip()
        if req.meta_description is not None and req.meta_description.strip()
        else payload.metadata.meta_description
    )

    for raw_token, replacement in (req.placeholder_replacements or {}).items():
        clean_rep = str(replacement or "").strip()
        if not raw_token or not clean_rep:
            continue
        md_text = md_text.replace(raw_token, clean_rep)
        seo_title = seo_title.replace(raw_token, clean_rep)
        meta_desc = meta_desc.replace(raw_token, clean_rep)
        for faq in payload.metadata.faq_items:
            faq.question = faq.question.replace(raw_token, clean_rep)
            faq.answer = faq.answer.replace(raw_token, clean_rep)

    payload.metadata.seo_title = seo_title
    payload.metadata.meta_description = meta_desc
    payload.schema_bundle.metadata = payload.metadata.model_copy(deep=True)

    # Sync updated title/description/FAQ into JSON-LD schema bundle
    for schema_obj in payload.schema_bundle.json_ld_schemas:
        if not isinstance(schema_obj, dict):
            continue
        stype = str(schema_obj.get("@type") or "")
        if stype in ("Article", "BlogPosting", "MedicalWebPage"):
            schema_obj["headline"] = seo_title
            schema_obj["description"] = meta_desc
        elif stype == "HowTo":
            schema_obj["name"] = seo_title
            schema_obj["description"] = meta_desc
        elif stype in ("Service", "Product"):
            schema_obj["description"] = meta_desc
        elif stype == "FAQPage" and payload.metadata.faq_items:
            schema_obj["mainEntity"] = [
                {
                    "@type": "Question",
                    "name": item.question,
                    "acceptedAnswer": {"@type": "Answer", "text": item.answer},
                }
                for item in payload.metadata.faq_items
            ]

    updated_md = _inject_media_into_markdown(md_text, payload.media_assets)
    updated_html = convert_markdown_to_html(updated_md, project_domain=payload.target_url or "")
    payload.markdown_content = updated_md
    payload.html_content = updated_html

    soup = BeautifulSoup(updated_html, "html.parser")
    plain_words = [w for w in soup.get_text(" ", strip=True).split() if w.strip()]
    all_ph, meta_ph, prod_leaks = scan_payload_placeholders_and_leaks(payload)
    combined_ph = list(dict.fromkeys([*all_ph, *meta_ph]))

    payload.pre_qa_report.word_count = len(plain_words)
    payload.pre_qa_report.placeholder_count = len(combined_ph)

    atomic_write_text(updated_md, article_dir / ARTIFACT_OPTIMIZED_ARTICLE)
    atomic_write_text(updated_html + "\n", article_dir / ARTIFACT_HTML_EXPORT)
    atomic_write_text(
        json.dumps(payload.schema_bundle.json_ld_schemas, ensure_ascii=False, indent=2) + "\n",
        article_dir / ARTIFACT_SCHEMA_JSONLD,
    )
    write_json_artifact(payload, article_dir / ARTIFACT_FINAL_PAYLOAD)

    # Re-run 0-token Stage 19 deterministic QA & update QA report + release_readiness
    project = container.project_service.get_project(job.project_id)
    runtime = ContentRuntime(
        settings=container.settings,
        project=project,
        project_service=container.project_service,
        ai_router=container.ai_router,
        connector_factory=container.connector_factory,
        job_id=job.system_job_id,
    )
    brief_file = runtime.briefs_dir / f"{job.slug}_brief.json"
    if brief_file.is_file():
        # Replace stale legacy scores/findings with a fresh code-only report.
        qa_report = container.orchestrator._run_qa_for_job(job)
        with container.db.session() as sess:
            orm = sess.get(OrchestratorJobORM, job.job_id)
            if orm is not None:
                meta = json.loads(orm.metadata_json or "{}")
                paths = list(meta.get("qa_report_paths") or [])
                if qa_report.report_path not in paths:
                    paths.append(qa_report.report_path)
                meta.update({"placeholder_count": len(qa_report.placeholders_found),
                             "release_readiness": qa_report.release_readiness,
                             "pass_scope": qa_report.pass_scope, "review_method": "code",
                             "qa_report_paths": paths, "latest_qa_report_path": qa_report.report_path})
                orm.metadata_json = json.dumps(meta, ensure_ascii=False)
                orm.last_qa_verdict = qa_report.verdict
                orm.last_qa_score = None

    actor = resolve_verified_operator_actor(request)
    container.project_service.record_audit_log(
        project_id=job.project_id,
        job_id=job.system_job_id,
        actor=actor,
        action="approvals.content_updated",
        target_type="orchestrator_job",
        target_id=job.job_id,
        details={
            "remaining_placeholders": len(combined_ph),
            "replaced_keys": list((req.placeholder_replacements or {}).keys()),
            "word_count": len(plain_words),
            "notes": req.notes,
        },
    )

    refreshed_job = container.orchestrator.store.get_job(job.job_id, project_id=job.project_id)
    return _build_approval_detail_response(container, refreshed_job)


@router.post("/{job_id}/approve-content", response_model=ApprovalActionResult)
def approve_content_endpoint(
    job_id: str,
    request: Request,
    payload: ApproveContentRequest | None = None,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> ApprovalActionResult:
    """Step 1 Gate: Approve article content (`AWAITING_APPROVAL` -> `AWAITING_MEDIA`) to unlock image generation."""
    req = payload or ApproveContentRequest()
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    actor = resolve_verified_operator_actor(request, fallback=req.actor)
    try:
        res = container.orchestrator.approve_content(
            job_id,
            project_slug_or_id=resolved_pid,
            confirm_same_provider_qa=req.confirm_same_provider_qa,
            actor=actor,
            channel="api",
            notes=req.notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateJobLeaseError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (PublishGuardrailError, InvalidStateTransitionError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    container.task_runner.events.publish(
        res.job.job_id,
        "status_update",
        {"status": res.job.status.value, "stage": "content_approved"},
    )
    return res


@router.post("/{job_id}/reopen-content", response_model=OrchestratorJobRecord)
def reopen_content_endpoint(
    job_id: str,
    request: Request,
    payload: ReopenContentRequest | None = None,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> OrchestratorJobRecord:
    """Reopen content review (`AWAITING_MEDIA` / `MEDIA_APPROVED` -> `AWAITING_APPROVAL`) to edit text."""
    req = payload or ReopenContentRequest()
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    actor = resolve_verified_operator_actor(request, fallback=req.actor)
    try:
        updated_job = container.orchestrator.reopen_content_review(
            job_id,
            project_slug_or_id=resolved_pid,
            actor=actor,
            notes=req.notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    container.task_runner.events.publish(
        updated_job.job_id,
        "status_update",
        {"status": updated_job.status.value, "stage": "reopen_content"},
    )
    return updated_job


@router.post("/{job_id}/approve-media", response_model=ApprovalActionResult)
def approve_media_endpoint(
    job_id: str,
    request: Request,
    payload: ApproveMediaRequest | None = None,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> ApprovalActionResult:
    """Step 3 Gate: Approve article images (`AWAITING_MEDIA` -> `MEDIA_APPROVED`) after internal links are applied."""
    req = payload or ApproveMediaRequest()
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    actor = resolve_verified_operator_actor(request, fallback=req.actor)
    try:
        current_job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if not bool((current_job.metadata or {}).get("internal_links_applied")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Chưa hoàn tất bước Thêm liên kết nội bộ (Bước 2). "
                "Vui lòng chèn liên kết nội bộ xong trước khi xác nhận ảnh và mở khóa đẩy lên Web."
            ),
        )
    try:
        res = container.orchestrator.approve_media(
            job_id,
            project_slug_or_id=resolved_pid,
            allow_missing_real_photos=req.allow_missing_real_photos,
            actor=actor,
            channel="api",
            notes=req.notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateJobLeaseError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (PublishGuardrailError, InvalidStateTransitionError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    container.task_runner.events.publish(
        res.job.job_id,
        "status_update",
        {"status": res.job.status.value, "stage": "media_approved"},
    )
    return res


@router.post("/{job_id}/approve", response_model=ApprovalActionResult)
def approve_job_endpoint(
    job_id: str,
    request: Request,
    payload: ApproveJobRequest | None = None,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> ApprovalActionResult:
    """Step 5 Gate: Push a `MEDIA_APPROVED` (with internal links applied) job safely to WordPress."""
    req = payload or ApproveJobRequest()
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    actor = resolve_verified_operator_actor(request, fallback=req.actor)
    try:
        current_job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if not bool((current_job.metadata or {}).get("internal_links_applied")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Chưa hoàn tất bước Thêm liên kết nội bộ (Bước 2). "
                "Bài viết bắt buộc phải qua trình tự: Duyệt nội dung → Thêm link → Tạo & Duyệt ảnh → Đẩy lên Web."
            ),
        )
    try:
        res = container.orchestrator.approve_job(
            job_id,
            project_slug_or_id=resolved_pid,
            mode=req.mode,
            confirm_live_publish=req.confirm_live_publish,
            confirm_same_provider_qa=req.confirm_same_provider_qa,
            verify_public_readback=req.verify_public_readback,
            actor=actor,
            channel="api",
            notes=req.notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateJobLeaseError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (PublishGuardrailError, InvalidStateTransitionError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    container.task_runner.events.publish(
        res.job.job_id,
        "status_update",
        {
            "status": res.job.status.value,
            "cms_post_id": res.cms_post_id,
            "cms_status": res.cms_status,
            "changelog_entry_id": res.changelog_entry_id,
        },
    )
    if res.cms_status == "publish":
        live_url = str(
            (res.job.metadata or {}).get("cms_public_url")
            or res.job.target_url
            or ""
        ).strip()
        if live_url:
            sync_live_publication_to_portal(
                container,
                res.job,
                web_link=live_url,
                actor=actor,
            )
    return res


@router.post("/{job_id}/verify-live", response_model=OrchestratorJobRecord)
def verify_live_publication_endpoint(
    job_id: str,
    request: Request,
    payload: VerifyLivePublicationRequest | None = None,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> OrchestratorJobRecord:
    """Confirm a `CMS_DRAFT_PUSHED` post is live (`publish` + HTTP 200 indexable) and record M3 ChangeLog (`F07`)."""
    req = payload or VerifyLivePublicationRequest()
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    actor = resolve_verified_operator_actor(request)
    try:
        updated_job = container.orchestrator.confirm_live_publication(
            job_id,
            project_slug_or_id=resolved_pid,
            actor=actor,
            channel="api",
            verify_http=req.verify_http,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (PublishGuardrailError, InvalidStateTransitionError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    container.task_runner.events.publish(
        updated_job.job_id,
        "status_update",
        {
            "status": updated_job.status.value,
            "cms_post_id": updated_job.cms_post_id,
            "cms_status": updated_job.cms_status,
            "changelog_entry_id": updated_job.metadata.get("changelog_entry_id"),
        },
    )
    live_url = str(
        (updated_job.metadata or {}).get("cms_public_url")
        or updated_job.target_url
        or ""
    ).strip()
    if live_url:
        sync_live_publication_to_portal(
            container,
            updated_job,
            web_link=live_url,
            actor=actor,
        )
        updated_job = container.orchestrator.store.get_job(
            updated_job.job_id, project_id=updated_job.project_id
        )
    return updated_job


@router.post("/{job_id}/revise", response_model=ReviseJobResponse)
def revise_job_endpoint(
    job_id: str,
    payload: ReviseJobRequest,
    request: Request,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> ReviseJobResponse:
    """Send job back to Module 2 (`REVISION_REQUIRED`) with explicit human revision notes."""
    if container.task_runner.is_running(job_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Job '{job_id}' đang chạy trong tiến trình nền; không thể gửi yêu cầu sửa chồng lấn.",
        )

    resolved_pid = resolve_project(project_id, container).id if project_id else None
    actor = resolve_verified_operator_actor(request, fallback=payload.actor)
    try:
        action_res, qa_res = container.orchestrator.request_revision(
            job_id,
            notes=payload.notes,
            project_slug_or_id=resolved_pid,
            actor=actor,
            channel="api",
            rerun=(payload.rerun and not payload.run_async),
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    bg_started = False
    if payload.rerun and payload.run_async:
        target_job_id = action_res.job.job_id
        target_project_id = action_res.job.project_id

        def _rerun_job() -> Any:
            container.task_runner.events.publish(
                target_job_id,
                "status_update",
                {"status": "DRAFTING", "message": "Đang chạy lại Module 2 theo ghi chú duyệt bài..."},
            )
            updated_job, updated_qa = container.orchestrator.process_job(
                target_job_id, project_slug_or_id=target_project_id
            )
            container.task_runner.events.publish(
                target_job_id,
                "status_update",
                {
                    "status": updated_job.status.value,
                    "last_qa_score": updated_job.last_qa_score,
                    "last_qa_verdict": updated_job.last_qa_verdict,
                },
            )
            return updated_job, updated_qa

        fut = container.task_runner.submit(target_job_id, _rerun_job)
        bg_started = not fut.done() or fut.result() is not None

    return ReviseJobResponse(
        result=action_res,
        qa_report=qa_res,
        background_started=bg_started,
    )


@router.post("/{job_id}/reject", response_model=ApprovalActionResult)
def reject_job_endpoint(
    job_id: str,
    request: Request,
    payload: RejectJobRequest | None = None,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> ApprovalActionResult:
    """Reject and cancel an Orchestrator job."""
    req = payload or RejectJobRequest()
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    actor = resolve_verified_operator_actor(request, fallback=req.actor)
    try:
        res = container.orchestrator.reject_job(
            job_id,
            reason=req.reason,
            project_slug_or_id=resolved_pid,
            actor=actor,
            channel="api",
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    container.task_runner.events.publish(
        res.job.job_id,
        "status_update",
        {"status": res.job.status.value, "reason": req.reason},
    )
    return res


def _sync_media_artifacts(
    article_dir: Path,
    payload: FinalArticlePayload,
    *,
    container: AppContainer | None = None,
    job_id: str | None = None,
) -> FinalArticlePayload:
    """Re-inject updated media assets into Markdown, HTML, manifest, final_payload.json, and job metadata."""
    updated_md = _inject_media_into_markdown(payload.markdown_content, payload.media_assets)
    updated_html = convert_markdown_to_html(updated_md, project_domain=payload.target_url or "")
    payload.markdown_content = updated_md
    payload.html_content = updated_html

    atomic_write_text(updated_md, article_dir / ARTIFACT_OPTIMIZED_ARTICLE)
    atomic_write_text(updated_html + "\n", article_dir / ARTIFACT_HTML_EXPORT)
    write_json_artifact(payload, article_dir / ARTIFACT_FINAL_PAYLOAD)

    manifest_path = article_dir / ARTIFACT_MEDIA_MANIFEST
    if manifest_path.is_file():
        manifest = read_json_artifact(MediaManifest, manifest_path)
        manifest.assets = list(payload.media_assets)
        if any(a.local_path for a in payload.media_assets):
            manifest.image_mode = "generate"
        write_json_artifact(manifest, manifest_path)

    if container is not None and job_id:
        media_info = container.orchestrator._inspect_media_requirements(
            payload, article_dir
        )
        container.orchestrator.store.update_metadata(
            job_id,
            {
                "media_ready_count": int(media_info["ready_count"]),
                "media_total_count": int(media_info["total_count"]),
                "media_missing_ai_count": len(media_info["missing_ai"]),
                "media_hero_ready": bool(media_info["hero_ok"]),
                "media_min_ready": bool(media_info["can_approve"]),
            },
        )
    return payload


@router.get("/{job_id}/export")
def export_article_endpoint(
    job_id: str,
    format: ExportFormat = Query(default="docx"),
    include_metadata: bool = Query(default=True),
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> Response:
    """Export an article at any stage (fresh draft, linked, or with images) as DOCX or PDF."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    article_dir = _resolve_article_dir(container, job)
    payload, _fs = _load_payload_and_fact_sheet(container, job)
    project_domain = ""
    try:
        proj = container.project_service.get_project(job.project_id)
        project_domain = proj.domain or ""
    except Exception:
        project_domain = ""

    bundle = resolve_article_export_bundle(
        article_dir,
        job,
        payload,
        project_domain=project_domain,
    )
    if bundle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bài viết chưa có nội dung để tải xuống. Vui lòng đợi AI viết xong bản thảo.",
        )

    filename = f"{bundle.slug}.{format}"
    if format == "docx":
        data = export_article_to_docx(bundle, include_metadata=include_metadata)
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        try:
            data = export_article_to_pdf(bundle, include_metadata=include_metadata)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Không thể xuất file PDF: {exc}",
            ) from exc
        media_type = "application/pdf"

    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-cache, no-store, must-revalidate",
        },
    )


@router.get("/{job_id}/media/download-all")
def download_all_article_media(
    job_id: str,
    format: ImageDownloadFormat = Query(default="original"),
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> Response:
    """Download all generated/uploaded images of an article packaged in a single ZIP archive."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    article_dir = _resolve_article_dir(container, job)
    payload, _fs = _load_payload_and_fact_sheet(container, job)
    bundle = resolve_article_export_bundle(article_dir, job, payload)
    if bundle is None:
        # Still allow downloading images even if only assets exist
        from src.utils.article_exporter import ArticleExportBundle, _collect_ready_image_files

        ready_files = _collect_ready_image_files(
            article_dir,
            list(payload.media_assets) if payload else [],
        )
        bundle = ArticleExportBundle(
            job_id=job.job_id,
            slug=job.slug,
            title=job.slug,
            meta_description="",
            focus_keyword="",
            target_url=job.target_url or "",
            stage_label="",
            word_count=0,
            clean_html="",
            article_dir=article_dir,
            media_assets=list(payload.media_assets) if payload else [],
            ready_image_files=ready_files,
        )

    zip_bytes, count = build_article_images_zip(bundle, fmt=format)
    if count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bài viết chưa có ảnh nào để tải xuống.",
        )

    suffix = f"-{format}" if format != "original" else ""
    zip_filename = f"{bundle.slug}-images{suffix}.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": build_content_disposition(zip_filename),
            "Cache-Control": "no-cache, no-store, must-revalidate",
        },
    )


@router.get("/{job_id}/media/file/{filename}")
def get_article_media_file(
    job_id: str,
    filename: str,
    download: bool = Query(default=False),
    format: ImageDownloadFormat = Query(default="original"),
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> Response:
    """Serve or download a generated/uploaded article image safely from the job's assets directory."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    safe_name = Path(filename).name
    if not safe_name or safe_name != filename or ".." in filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename.")

    assets_dir = (_resolve_article_dir(container, job) / ASSETS_SUBDIR).resolve()
    target = (assets_dir / safe_name).resolve()
    try:
        target.relative_to(assets_dir)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid path.") from exc

    if not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Media file not found: {safe_name}",
        )

    if download or format != "original":
        data, media_type, out_name = convert_image_for_export(target, fmt=format)
        headers = {"Cache-Control": "no-cache, no-store, must-revalidate"}
        if download:
            headers["Content-Disposition"] = build_content_disposition(out_name)
        return Response(content=data, media_type=media_type, headers=headers)

    return FileResponse(
        target,
        media_type="image/webp" if target.suffix.lower() == ".webp" else None,
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@router.post("/{job_id}/media/replan", response_model=ApprovalDetailResponse)
def replan_article_media(
    job_id: str,
    request: Request,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> ApprovalDetailResponse:
    """Re-plan media slots from the approved article headings (only allowed after content approval)."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    _require_media_stage_unlocked(job)

    if not job.metadata.get("internal_links_applied"):
        raise HTTPException(status_code=400, detail="Cần hoàn tất bước liên kết nội bộ trước khi tạo ảnh.")

    article_dir = _resolve_article_dir(container, job)
    payload, _fs = _load_payload_and_fact_sheet(container, job)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy final_payload.json cho job này.",
        )

    project = container.project_service.get_project(job.project_id)
    runtime = ContentRuntime(
        settings=container.settings,
        project=project,
        project_service=container.project_service,
        ai_router=container.ai_router,
        connector_factory=container.connector_factory,
        job_id=job.system_job_id,
    )
    source_ctx = runtime.load_source_context()
    brand_voice = runtime.load_brand_voice(source_ctx)

    planned = plan_media_assets_for_markdown(
        slug=payload.slug,
        main_keyword=payload.metadata.focus_keyword or str(job.metadata.get("main_keyword") or payload.slug),
        article_markdown=payload.markdown_content,
        image_style_lock=brand_voice.image_style_lock or "",
        image_negative_prompt=brand_voice.image_negative_prompt or "",
        illustration_count=load_library(container.project_service.project_workspace_dir(project.slug)).illustration_count,
    )
    payload.media_assets = planned
    _sync_media_artifacts(article_dir, payload, container=container, job_id=job.job_id)

    actor = resolve_verified_operator_actor(request)
    job = _invalidate_media_approval_if_needed(
        container,
        job,
        actor=actor,
        reason="Đã lên lại kế hoạch slot ảnh — cần tạo và duyệt ảnh lại trước khi đẩy web.",
    )
    container.project_service.record_audit_log(
        project_id=job.project_id,
        job_id=job.system_job_id,
        actor=actor,
        action="approvals.media_replanned",
        target_type="article",
        target_id=payload.slug,
        details={"orchestrator_job_id": job.job_id, "slots_count": len(planned)},
    )
    refreshed = container.orchestrator.store.get_job(job.job_id, project_id=job.project_id)
    return _build_approval_detail_response(container, refreshed)


@router.post("/{job_id}/media/generate", response_model=GenerateArticleMediaResponse)
def generate_article_media(
    job_id: str,
    request: Request,
    req: GenerateArticleMediaRequest | None = None,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> GenerateArticleMediaResponse:
    """Generate (or regenerate) AI `.webp` images with budget guardrail, `cost_logs`, and SHA-256 (`F06`, `F16`)."""
    body = req or GenerateArticleMediaRequest()
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    _require_media_stage_unlocked(job)

    if not job.metadata.get("internal_links_applied"):
        raise HTTPException(status_code=400, detail="Cần hoàn tất bước liên kết nội bộ trước khi tạo ảnh.")

    article_dir = _resolve_article_dir(container, job)
    payload, _fs = _load_payload_and_fact_sheet(container, job)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy final_payload.json cho job này.",
        )

    img_client = build_image_client(
        ai_router=container.ai_router,
        settings=container.settings,
        provider_override=body.provider,
        model_override=body.model,
    )
    assets_dir = article_dir / ASSETS_SUBDIR
    assets_dir.mkdir(parents=True, exist_ok=True)

    target_ids = set(body.asset_ids) if body.asset_ids else None
    results: list[MediaGenerationItemResult] = []
    generated_count = 0
    skipped_count = 0
    error_count = 0
    changed = False

    img_cfg = container.ai_router.config.image_generation
    eff_prov = body.provider or img_cfg.provider
    eff_model = body.model or (
        img_cfg.gemini_model if eff_prov == "gemini_imagen" else img_cfg.openai_model
    )

    for asset in payload.media_assets:
        if target_ids is not None and asset.asset_id not in target_ids:
            continue

        if (
            asset.image_type == "REAL_PHOTO_PLACEHOLDER"
            and not body.include_real_photo_placeholder
            and target_ids is None
        ):
            skipped_count += 1
            results.append(
                MediaGenerationItemResult(
                    asset_id=asset.asset_id,
                    seo_filename=asset.seo_filename,
                    status="skipped",
                    local_path=asset.local_path,
                    error="Slot ảnh thật E-E-A-T (khuyến nghị upload ảnh thực tế hoặc chọn tạo riêng).",
                )
            )
            continue

        existing_file = (
            (article_dir / asset.local_path).resolve()
            if asset.local_path
            else (assets_dir / asset.seo_filename).resolve()
        )
        if asset.local_path and existing_file.is_file() and not body.force_regenerate and target_ids is None:
            skipped_count += 1
            results.append(
                MediaGenerationItemResult(
                    asset_id=asset.asset_id,
                    seo_filename=asset.seo_filename,
                    status="skipped",
                    local_path=asset.local_path,
                    file_size_kb=round(existing_file.stat().st_size / 1024.0, 1),
                )
            )
            continue

        prompt_to_use = (
            body.prompt_override.strip()
            if (body.prompt_override and target_ids and len(target_ids) == 1)
            else None
        )
        est_cost = estimate_image_usd(
            eff_model,
            is_cli_subscription=(eff_model == "antigravity-nano-banana"),
        )
        try:
            candidate = asset.model_copy(deep=True)
            if prompt_to_use:
                candidate.prompt_or_instruction = prompt_to_use
            owning_project = container.project_service.get_project(job.project_id)
            workspace = container.project_service.project_workspace_dir(owning_project.slug)
            if candidate.image_type == "HERO":
                if body.thumbnail_text is not None:
                    candidate.thumbnail_text = body.thumbnail_text.strip()
                if not candidate.thumbnail_text:
                    from src.stages.stage11_media_assets import thumbnail_headline
                    candidate.thumbnail_text = thumbnail_headline(candidate.placement_heading, payload.metadata.focus_keyword)
                if not candidate.thumbnail_text:
                    raise ValueError("Ảnh đại diện cần một câu chữ thể hiện ý chính bài viết.")
            with container.ai_router.reserve_project_budget(
                job.project_id,
                est_cost + 0.02,
                task_name="image_generation",
                job_id=job.system_job_id,
            ):
                from src.core.media_library import article_image_context
                selection_before = img_client.selection_cost_usd
                reference_paths, logo_path = prepare_asset_inputs(
                    workspace, candidate, body.reference_image_ids.get(asset.asset_id),
                    selector=img_client.select_reference_ids,
                    article_context=article_image_context(payload.markdown_content, candidate.placement_heading, payload.metadata.focus_keyword),
                    exclude_ids={fid for other in payload.media_assets if other.asset_id != asset.asset_id for fid in other.reference_image_ids},
                )
                saved_path, prov_used, model_used = img_client.generate_asset_with_meta(
                    candidate,
                    assets_dir,
                    prompt_override=prompt_to_use,
                    reference_paths=reference_paths,
                    logo_path=logo_path,
                )
                actual_cost = estimate_image_usd(
                    model_used,
                    is_cli_subscription=(model_used == "antigravity-nano-banana"),
                ) + img_client.selection_cost_usd - selection_before
                ai_prov: Literal["gemini", "codex"] = (
                    "gemini" if "gemini" in prov_used else "codex"
                )
                container.project_service.record_cost_log(
                    project_id=job.project_id,
                    job_id=job.system_job_id,
                    task_name="image_generation",
                    usage=AIUsageRecord(
                        provider=ai_prov,
                        model=model_used,
                        mode="live",
                        tokens_in=0,
                        tokens_out=0,
                        estimated_usd=actual_cost,
                    ),
                )

            raw_saved = saved_path.read_bytes()
            asset.prompt_or_instruction = candidate.prompt_or_instruction
            asset.thumbnail_text = candidate.thumbnail_text
            asset.reference_image_ids = candidate.reference_image_ids
            asset.reference_sources = candidate.reference_sources
            asset.reference_sha256 = candidate.reference_sha256
            asset.local_path = f"{ASSETS_SUBDIR}/{saved_path.name}"
            asset.file_sha256 = hashlib.sha256(raw_saved).hexdigest()
            asset.cms_media_id = None
            asset.cms_media_url = None
            size_kb = round(len(raw_saved) / 1024.0, 1)
            generated_count += 1
            changed = True
            results.append(
                MediaGenerationItemResult(
                    asset_id=asset.asset_id,
                    seo_filename=saved_path.name,
                    status="generated",
                    provider_used=prov_used,
                    model_used=model_used,
                    local_path=asset.local_path,
                    file_size_kb=size_kb,
                )
            )
        except BudgetExceededError as exc:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=str(exc),
            ) from exc
        except Exception as exc:
            error_count += 1
            results.append(
                MediaGenerationItemResult(
                    asset_id=asset.asset_id,
                    seo_filename=asset.seo_filename,
                    status="error",
                    local_path=asset.local_path,
                    error=str(exc),
                )
            )

    if changed:
        _sync_media_artifacts(article_dir, payload, container=container, job_id=job.job_id)
        actor = resolve_verified_operator_actor(request)
        _invalidate_media_approval_if_needed(
            container,
            job,
            actor=actor,
            reason="Ảnh AI vừa được tạo/cập nhật — cần xác nhận duyệt ảnh lại trước khi đẩy web.",
        )
        container.project_service.record_audit_log(
            project_id=job.project_id,
            job_id=job.system_job_id,
            actor=actor,
            action="approvals.media_generated",
            target_type="article",
            target_id=payload.slug,
            details={
                "orchestrator_job_id": job.job_id,
                "generated_count": generated_count,
                "skipped_count": skipped_count,
                "error_count": error_count,
                "provider": eff_prov,
            },
        )

    return GenerateArticleMediaResponse(
        job_id=job.job_id,
        generated_count=generated_count,
        skipped_count=skipped_count,
        error_count=error_count,
        results=results,
        media_assets=list(payload.media_assets),
    )


@router.post("/{job_id}/media/{asset_id}/upload", response_model=UploadArticleMediaResponse)
async def upload_article_media(
    job_id: str,
    asset_id: str,
    request: Request,
    file: UploadFile = File(...),
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> UploadArticleMediaResponse:
    """Upload a real image (JPEG/PNG/WebP), optimize to `.webp` (<=1200px), record SHA-256, and attach to article."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    _require_media_stage_unlocked(job)

    article_dir = _resolve_article_dir(container, job)
    payload, _fs = _load_payload_and_fact_sheet(container, job)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy final_payload.json cho job này.",
        )

    target_asset = next((a for a in payload.media_assets if a.asset_id == asset_id), None)
    if target_asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy MediaAsset '{asset_id}'.",
        )

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File ảnh trống.")
    if len(raw_bytes) > 15 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File ảnh vượt quá giới hạn 15MB.",
        )

    img_cfg = container.ai_router.config.image_generation
    assets_dir = article_dir / ASSETS_SUBDIR
    assets_dir.mkdir(parents=True, exist_ok=True)
    target_filename = target_asset.seo_filename
    if not target_filename.lower().endswith(".webp"):
        target_filename = f"{Path(target_filename).stem}.webp"

    try:
        saved_path = optimize_to_webp(
            raw_bytes,
            assets_dir / target_filename,
            max_width=img_cfg.max_width,
            quality=img_cfg.quality,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Không thể xử lý file ảnh (chỉ hỗ trợ JPG/PNG/WebP): {exc}",
        ) from exc

    saved_bytes = saved_path.read_bytes()
    target_asset.local_path = f"{ASSETS_SUBDIR}/{saved_path.name}"
    target_asset.file_sha256 = hashlib.sha256(saved_bytes).hexdigest()
    target_asset.reference_sources = []
    target_asset.reference_sha256 = []
    target_asset.cms_media_id = None
    target_asset.cms_media_url = None
    _sync_media_artifacts(article_dir, payload, container=container, job_id=job.job_id)

    size_kb = round(len(saved_bytes) / 1024.0, 1)
    actor = resolve_verified_operator_actor(request)
    _invalidate_media_approval_if_needed(
        container,
        job,
        actor=actor,
        reason="Ảnh vừa được tải lên — cần xác nhận duyệt ảnh lại trước khi đẩy web.",
    )
    container.project_service.record_audit_log(
        project_id=job.project_id,
        job_id=job.system_job_id,
        actor=actor,
        action="approvals.media_uploaded",
        target_type="article",
        target_id=payload.slug,
        details={
            "orchestrator_job_id": job.job_id,
            "asset_id": asset_id,
            "seo_filename": saved_path.name,
            "file_size_kb": size_kb,
            "file_sha256": target_asset.file_sha256,
        },
    )

    return UploadArticleMediaResponse(
        job_id=job.job_id,
        asset=target_asset,
        file_size_kb=size_kb,
        media_assets=list(payload.media_assets),
    )


@router.delete("/{job_id}/media/{asset_id}", response_model=UploadArticleMediaResponse)
def delete_article_media(
    job_id: str,
    asset_id: str,
    request: Request,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> UploadArticleMediaResponse:
    """Remove a local generated/uploaded image and revert the asset slot to placeholder."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    _require_media_stage_unlocked(job)

    article_dir = _resolve_article_dir(container, job)
    payload, _fs = _load_payload_and_fact_sheet(container, job)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy final_payload.json.")

    target_asset = next((a for a in payload.media_assets if a.asset_id == asset_id), None)
    if target_asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Không tìm thấy MediaAsset '{asset_id}'.")

    if target_asset.local_path:
        candidate = (article_dir / target_asset.local_path).resolve()
        try:
            candidate.relative_to(article_dir.resolve())
            if candidate.is_file():
                candidate.unlink()
        except ValueError:
            pass

    target_asset.local_path = None
    target_asset.file_sha256 = None
    target_asset.reference_sources = []
    target_asset.reference_sha256 = []
    target_asset.cms_media_id = None
    target_asset.cms_media_url = None
    _sync_media_artifacts(article_dir, payload, container=container, job_id=job.job_id)
    _invalidate_media_approval_if_needed(
        container,
        job,
        actor=resolve_verified_operator_actor(request),
        reason="Đã xóa file ảnh — cần tạo/upload và duyệt ảnh lại trước khi đẩy web.",
    )

    return UploadArticleMediaResponse(
        job_id=job.job_id,
        asset=target_asset,
        file_size_kb=0.0,
        media_assets=list(payload.media_assets),
    )


@router.post("/{job_id}/internal-links", response_model=RunInternalLinksResponse)
def run_article_internal_links(
    job_id: str,
    request: Request,
    project_id: str | None = Query(default=None),
    required_service_only: bool = Query(default=False),
    verify_live_http: bool = Query(default=True),
    container: AppContainer = Depends(get_container),
) -> RunInternalLinksResponse:
    """Select contextual links after content approval, preserving any existing media."""
    from datetime import datetime, timezone
    from src.stages.stage10_internal_links import run_stage10_internal_links
    from src.stages.stage11_media_assets import _strip_existing_media_blocks

    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    allowed_statuses = {
        OrchestratorJobStatus.AWAITING_MEDIA,
        OrchestratorJobStatus.MEDIA_APPROVED,
        OrchestratorJobStatus.CMS_DRAFT_PUSHED,
    }
    if job.status not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Chỉ chạy bước đi link nội bộ sau khi duyệt nội dung / tạo ảnh "
                f"(trạng thái hiện tại: {job.status.value})."
            ),
        )

    article_dir = _resolve_article_dir(container, job)
    payload, _fs = _load_payload_and_fact_sheet(container, job)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy final_payload.json.")

    project = container.project_service.get_project(job.project_id)
    runtime = ContentRuntime(
        settings=container.settings,
        project=project,
        project_service=container.project_service,
        ai_router=container.ai_router,
        connector_factory=container.connector_factory,
        job_id=job.system_job_id,
    )
    brief = runtime.load_brief(payload.slug)

    # Strip existing media blocks before Stage 10 so images are never disturbed, then re-inject
    clean_md = _strip_existing_media_blocks(payload.markdown_content)
    linked_md, link_stats = run_stage10_internal_links(
        runtime,
        brief,
        clean_md,
        required_service_only=required_service_only,
        verify_live_http=verify_live_http,
    )
    merged_md = (
        _inject_media_into_markdown(linked_md, list(payload.media_assets))
        if payload.media_assets
        else linked_md
    )
    from src.stages.content_common import ARTIFACT_PRE_QA_REPORT
    from src.stages.stage13_pre_qa_publish import run_pre_qa_checks

    source_ctx = runtime.load_source_context()
    brand_voice = runtime.load_brand_voice(source_ctx)
    effective_domain = source_ctx.domain or project.domain or payload.target_url or job.target_url or ""
    merged_html = convert_markdown_to_html(merged_md, project_domain=effective_domain)
    updated_pre_qa = run_pre_qa_checks(
        project_id=project.id,
        project_slug=project.slug,
        brief=brief,
        brand_voice=brand_voice,
        markdown_content=merged_md,
        html_content=merged_html,
        schema_bundle=payload.schema_bundle,
        project_domain=effective_domain,
    )

    payload.markdown_content = merged_md
    payload.html_content = merged_html
    payload.pre_qa_report = updated_pre_qa
    write_json_artifact(updated_pre_qa, article_dir / ARTIFACT_PRE_QA_REPORT)
    write_json_artifact(payload, article_dir / ARTIFACT_FINAL_PAYLOAD)
    atomic_write_text(merged_md, article_dir / ARTIFACT_OPTIMIZED_ARTICLE)
    atomic_write_text(merged_html, article_dir / ARTIFACT_HTML_EXPORT)

    actor = resolve_verified_operator_actor(request)
    inserted_count = int(
        link_stats.get("injected_count")
        or link_stats.get("inserted_count")
        or link_stats.get("valid_internal_links")
        or 0
    )
    container.orchestrator.store.update_metadata(
        job.job_id,
        {
            "internal_links_applied": bool(link_stats.get("requirements_met", False)),
            "internal_links_applied_at": datetime.now(timezone.utc).isoformat(),
            "internal_links_applied_by": actor,
            "internal_links_stats": link_stats,
        },
    )
    container.project_service.record_audit_log(
        project_id=job.project_id,
        job_id=job.system_job_id,
        actor=actor,
        action="approvals.internal_links_applied",
        target_type="article",
        target_id=payload.slug,
        details={"orchestrator_job_id": job.job_id, **link_stats},
    )

    return RunInternalLinksResponse(
        job_id=job.job_id,
        inserted_count=inserted_count,
        stats=link_stats,
        extracted_links=_extract_links_from_html(
            merged_html,
            project_domain=project.domain or payload.target_url or job.target_url or "",
            allowed_links=brief.internal_links_to_insert,
            current_url=payload.target_url or job.target_url,
        ),
    )


@router.post("/{job_id}/run-qa", response_model=RunOptionalQAResponse)
def run_optional_qa_endpoint(
    job_id: str,
    request: Request,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> RunOptionalQAResponse:
    """Optional Stage 19+20 QA check — runs AFTER media approval (before publishing to web) without blocking."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        updated_job, qa_report = container.orchestrator.run_optional_qa(
            job_id,
            project_slug_or_id=resolved_pid,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateJobLeaseError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    container.project_service.record_audit_log(
        project_id=updated_job.project_id,
        job_id=updated_job.system_job_id,
        actor=resolve_verified_operator_actor(request),
        action="approvals.optional_qa_completed",
        target_type="orchestrator_job",
        target_id=updated_job.job_id,
        details={
            "overall_score": qa_report.overall_score,
            "verdict": qa_report.verdict,
            "deterministic_passed": qa_report.deterministic_passed,
        },
    )
    container.task_runner.events.publish(
        updated_job.job_id,
        "status_update",
        {
            "status": updated_job.status.value,
            "last_qa_score": updated_job.last_qa_score,
            "last_qa_verdict": updated_job.last_qa_verdict,
        },
    )
    return RunOptionalQAResponse(job=updated_job, qa_report=qa_report)
