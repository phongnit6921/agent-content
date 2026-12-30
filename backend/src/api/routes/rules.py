"""Editable Writing Rules (brand_voice.yaml) and Grading Rules (qa_rubric.yaml) endpoints."""

from __future__ import annotations

from typing import Any, Literal

import yaml
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, ValidationError

from src.api.deps import AppContainer, get_container, resolve_project
from src.models.article import BrandVoiceConfig
from src.models.orchestrator import QARubricConfig
from src.stages.stage19_qa_deterministic import load_qa_rubric

router = APIRouter(prefix="/api/rules", tags=["Rules"])


class WritingRulesResponse(BaseModel):
    scope: Literal["global", "project"]
    project_id: str | None = None
    project_slug: str | None = None
    file_path: str
    is_project_override: bool = False
    rules: BrandVoiceConfig


class WritingRulesUpdateRequest(BaseModel):
    project_id: str | None = None
    rules: dict[str, Any] = Field(default_factory=dict)


class GradingRulesResponse(BaseModel):
    file_path: str
    rubric: QARubricConfig
    normalized_weights: dict[str, float]


class GradingRulesUpdateRequest(BaseModel):
    rubric: QARubricConfig


def _friendly_path(container: AppContainer, path) -> str:
    try:
        return str(path.resolve().relative_to(container.settings.repo_root.resolve())).replace(
            "\\", "/"
        )
    except ValueError:
        return str(path).replace("\\", "/")


@router.get("/writing", response_model=WritingRulesResponse)
def get_writing_rules(
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> WritingRulesResponse:
    """Return active writing rules for a project or the global fallback."""
    if project_id:
        proj = resolve_project(project_id, container)
        ws = container.project_service.project_workspace_dir(proj.slug)
        proj_path = ws / "brand_voice.yaml"
        is_override = proj_path.is_file()
        target_path = proj_path if is_override else container.settings.default_brand_voice_path
        raw: dict[str, Any] = {}
        if target_path.is_file():
            raw = yaml.safe_load(target_path.read_text(encoding="utf-8")) or {}
        voice = BrandVoiceConfig.model_validate(raw)
        voice.project_slug = proj.slug
        return WritingRulesResponse(
            scope="project",
            project_id=proj.id,
            project_slug=proj.slug,
            file_path=_friendly_path(container, proj_path),
            is_project_override=is_override,
            rules=voice,
        )

    global_path = container.settings.default_brand_voice_path
    raw = {}
    if global_path.is_file():
        raw = yaml.safe_load(global_path.read_text(encoding="utf-8")) or {}
    voice = BrandVoiceConfig.model_validate(raw)
    voice.project_slug = ""
    return WritingRulesResponse(
        scope="global",
        project_id=None,
        project_slug=None,
        file_path=_friendly_path(container, global_path),
        is_project_override=False,
        rules=voice,
    )


@router.put("/writing", response_model=WritingRulesResponse)
def update_writing_rules(
    payload: WritingRulesUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> WritingRulesResponse:
    """Persist writing rules directly to project or global brand_voice.yaml."""
    if payload.project_id:
        proj = resolve_project(payload.project_id, container)
        ws = container.project_service.project_workspace_dir(proj.slug)
        ws.mkdir(parents=True, exist_ok=True)
        target_path = ws / "brand_voice.yaml"
        fallback_path = target_path if target_path.is_file() else container.settings.default_brand_voice_path
        existing: dict[str, Any] = {}
        if fallback_path.is_file():
            existing = yaml.safe_load(fallback_path.read_text(encoding="utf-8")) or {}
        merged = {**existing, **payload.rules, "project_slug": proj.slug}
        try:
            voice = BrandVoiceConfig.model_validate(merged)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc
        voice.project_slug = proj.slug
        target_path.write_text(
            yaml.safe_dump(voice.model_dump(mode="json"), allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        return WritingRulesResponse(
            scope="project",
            project_id=proj.id,
            project_slug=proj.slug,
            file_path=_friendly_path(container, target_path),
            is_project_override=True,
            rules=voice,
        )

    global_path = container.settings.default_brand_voice_path
    global_path.parent.mkdir(parents=True, exist_ok=True)
    existing = {}
    if global_path.is_file():
        existing = yaml.safe_load(global_path.read_text(encoding="utf-8")) or {}
    merged = {**existing, **payload.rules, "project_slug": ""}
    try:
        voice = BrandVoiceConfig.model_validate(merged)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    voice.project_slug = ""
    global_path.write_text(
        yaml.safe_dump(voice.model_dump(mode="json"), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return WritingRulesResponse(
        scope="global",
        project_id=None,
        project_slug=None,
        file_path=_friendly_path(container, global_path),
        is_project_override=False,
        rules=voice,
    )


@router.get("/grading", response_model=GradingRulesResponse)
def get_grading_rules(
    container: AppContainer = Depends(get_container),
) -> GradingRulesResponse:
    """Return active grading/QA rubric from config/qa_rubric.yaml."""
    rubric_path = container.settings.qa_rubric_path
    rubric = load_qa_rubric(container.settings, path=rubric_path)
    return GradingRulesResponse(
        file_path=_friendly_path(container, rubric_path),
        rubric=rubric,
        normalized_weights=rubric.weights.normalized(),
    )


@router.put("/grading", response_model=GradingRulesResponse)
def update_grading_rules(
    payload: GradingRulesUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> GradingRulesResponse:
    """Persist updated grading/QA rubric directly to config/qa_rubric.yaml and apply live."""
    rubric = payload.rubric
    rubric_path = container.settings.qa_rubric_path
    rubric_path.parent.mkdir(parents=True, exist_ok=True)
    header = "# Cấu hình Trọng số & Ngưỡng chấm điểm QA Gatekeeper (Module 4 — Chặng 19 & 20)\n"
    dumped = yaml.safe_dump(
        rubric.model_dump(mode="json"),
        allow_unicode=True,
        sort_keys=False,
    )
    rubric_path.write_text(header + dumped, encoding="utf-8")

    # Sync live in-memory settings immediately so no restart is required
    container.settings.qa_pass_threshold = rubric.thresholds.pass_threshold
    container.settings.qa_revise_threshold = rubric.thresholds.revise_threshold
    container.settings.max_qa_revisions = rubric.revision_guardrails.max_qa_revisions

    return GradingRulesResponse(
        file_path=_friendly_path(container, rubric_path),
        rubric=rubric,
        normalized_weights=rubric.weights.normalized(),
    )
