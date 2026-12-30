"""Pydantic v2 schemas for Module 4: QA Gatekeeper, State Machine & Orchestrator."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class OrchestratorJobStatus(str, Enum):
    """15-state crash-safe State Machine for Module 4 Orchestrator jobs (with separated Content -> Media -> CMS gates)."""

    QUEUED = "QUEUED"
    BRIEFING = "BRIEFING"
    BRIEF_READY = "BRIEF_READY"
    DRAFTING = "DRAFTING"
    QA_CHECKING = "QA_CHECKING"
    REVISION_REQUIRED = "REVISION_REQUIRED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    AWAITING_MEDIA = "AWAITING_MEDIA"
    MEDIA_APPROVED = "MEDIA_APPROVED"
    APPROVED = "APPROVED"
    PUSHING_CMS = "PUSHING_CMS"
    CMS_DRAFT_PUSHED = "CMS_DRAFT_PUSHED"
    DEPLOYED_MONITORING = "DEPLOYED_MONITORING"
    REJECTED = "REJECTED"
    FAILED_NEEDS_HUMAN = "FAILED_NEEDS_HUMAN"


ALLOWED_ORCHESTRATOR_STATUSES: tuple[str, ...] = tuple(s.value for s in OrchestratorJobStatus)

JobSourceType = Literal[
    "ROADMAP_NEW",
    "M3_TICKET_REFRESH",
    "M3_TICKET_MERGE",
    "M3_TICKET_NEW_GAP",
]
QAVerdict = Literal["PASS", "REVISE", "FAIL"]
ReleaseReadiness = Literal[
    "BLOCKED",
    "NEEDS_DATA_COMPLETION",
    "CMS_DRAFT_READY",
    "PUBLISH_READY",
]
QAPassScope = Literal[
    "NONE",
    "STRUCTURAL_DRAFT_ONLY",
    "CMS_DRAFT_READY",
    "PUBLISH_READY",
]
JudgeIndependenceStatus = Literal[
    "INDEPENDENT_CROSS_PROVIDER",
    "SAME_PROVIDER_DIFFERENT_MODEL",
    "SAME_PROVIDER_FALLBACK",
    "SAME_PROVIDER_CONFIGURED",
    "UNKNOWN",
]
ApprovalDecision = Literal[
    "APPROVE_CONTENT",
    "APPROVE_MEDIA",
    "APPROVE",
    "REVISE",
    "REJECT",
]
ApprovalChannel = Literal["cli", "telegram", "api"]
CMSPublishMode = Literal["draft", "publish"]


# ==============================================================================
# QA RUBRIC CONFIG (`config/qa_rubric.yaml`)
# ==============================================================================
class QARubricWeights(BaseModel):
    """Weighted scoring axes for Stage 20 LLM-as-a-Judge."""

    fact_accuracy: float = Field(default=0.35, ge=0.0, le=1.0)
    eeat_info_gain: float = Field(default=0.25, ge=0.0, le=1.0)
    geo_structure: float = Field(default=0.20, ge=0.0, le=1.0)
    brand_voice: float = Field(default=0.20, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_sum(self) -> "QARubricWeights":
        total = self.fact_accuracy + self.eeat_info_gain + self.geo_structure + self.brand_voice
        if total <= 0:
            raise ValueError("QA rubric weights must sum to a positive value.")
        return self

    def normalized(self) -> dict[str, float]:
        total = self.fact_accuracy + self.eeat_info_gain + self.geo_structure + self.brand_voice
        return {
            "fact_accuracy": self.fact_accuracy / total,
            "eeat_info_gain": self.eeat_info_gain / total,
            "geo_structure": self.geo_structure / total,
            "brand_voice": self.brand_voice / total,
        }


class QARubricThresholds(BaseModel):
    """Score cutoffs governing PASS / REVISE / FAIL verdict."""

    pass_threshold: float = Field(default=80.0, ge=0.0, le=100.0)
    revise_threshold: float = Field(default=55.0, ge=0.0, le=100.0)

    @model_validator(mode="after")
    def _validate_order(self) -> "QARubricThresholds":
        if self.revise_threshold > self.pass_threshold:
            raise ValueError("revise_threshold must be <= pass_threshold.")
        return self


class QARevisionGuardrails(BaseModel):
    """Hard caps protecting against infinite revision loops and hallucinated passes."""

    max_qa_revisions: int = Field(default=2, ge=0, le=5)
    require_zero_hallucinations_for_pass: bool = True
    require_deterministic_pass: bool = True
    block_publish_with_placeholders: bool = True
    block_publish_on_unverified_high_risk_claims: bool = True
    require_independent_judge_for_publish: bool = False


class QADeterministicRules(BaseModel):
    """Rule limits enforced with 0 tokens in Stage 19."""

    max_title_len: int = Field(default=65, ge=20, le=120)
    max_meta_desc_len: int = Field(default=160, ge=50, le=320)
    word_count_tolerance_pct: float = Field(default=0.20, ge=0.05, le=0.50)
    forbid_links_in_headings: bool = True
    require_single_h1: bool = True
    require_valid_heading_hierarchy: bool = True
    forbid_production_notes_in_html: bool = True
    forbid_placeholders_in_meta_or_schema: bool = True


class QARubricConfig(BaseModel):
    """Root validated config for `config/qa_rubric.yaml`."""

    weights: QARubricWeights = Field(default_factory=QARubricWeights)
    thresholds: QARubricThresholds = Field(default_factory=QARubricThresholds)
    revision_guardrails: QARevisionGuardrails = Field(default_factory=QARevisionGuardrails)
    deterministic_rules: QADeterministicRules = Field(default_factory=QADeterministicRules)


# ==============================================================================
# STAGE 19 & STAGE 20: QA GATEKEEPER SCHEMAS
# ==============================================================================
class CheckedLinkRecord(BaseModel):
    """Audit record for a single internal link inspected in Stage 19."""

    href: str
    anchor_text: str = ""
    in_heading: bool = False
    allowed_by_brief: bool = False
    http_status: int | None = None
    valid: bool = True
    reason: str = ""


class UnverifiedClaimRecord(BaseModel):
    """Concrete factual/numeric/YMYL claim in the article lacking a verified KB evidence link."""

    claim_text: str
    section_heading: str = ""
    category: str = "factual"
    risk_level: Literal["HIGH", "MEDIUM", "LOW"] = "MEDIUM"
    reason: str = ""
    matched_fact_id: str | None = None


class Stage19DeterministicResult(BaseModel):
    """Output of Stage 19 (Layer 1 — 0-token Python Deterministic QA)."""

    job_id: str
    project_id: str
    project_slug: str
    slug: str
    deterministic_passed: bool
    release_readiness: ReleaseReadiness = "CMS_DRAFT_READY"
    core_answer_missing: bool = False
    hard_errors: list[str] = Field(default_factory=list)
    soft_warnings: list[str] = Field(default_factory=list)
    placeholders_found: list[str] = Field(default_factory=list)
    placeholder_count: int = Field(default=0, ge=0)
    production_artifacts_found: list[str] = Field(default_factory=list)
    forbidden_phrases_found: list[str] = Field(default_factory=list)
    schema_valid: bool = True
    faq_schema_matched: bool = True
    h1_count: int = Field(default=0, ge=0)
    heading_hierarchy_valid: bool = True
    word_count: int = Field(default=0, ge=0)
    target_word_count_range: tuple[int, int] = (1400, 2200)
    seo_title_len: int = Field(default=0, ge=0)
    meta_description_len: int = Field(default=0, ge=0)
    checked_links: list[CheckedLinkRecord] = Field(default_factory=list)
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HallucinationFlag(BaseModel):
    """Suspicious or fabricated numeric/factual claim caught during QA."""

    claim_in_article: str
    issue: str
    kb_evidence: str = ""
    section_heading: str = ""
    evidence_status: Literal["contradicted", "unsupported"] = "unsupported"
    suggested_fix: str = ""


class QAIssue(BaseModel):
    """One finding with evidence from either or both QA layers."""

    claim: str
    evidence_status: Literal["contradicted", "unsupported"] = "unsupported"
    reasons: list[str] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    suggested_fix: str = ""


class QAJudgeLLMResponse(BaseModel):
    """Structured Dual-AI output contract for `stage20_qa_judge`."""

    fact_accuracy: float = Field(default=85.0, ge=0.0, le=100.0)
    eeat_info_gain: float = Field(default=85.0, ge=0.0, le=100.0)
    geo_structure: float = Field(default=85.0, ge=0.0, le=100.0)
    brand_voice: float = Field(default=85.0, ge=0.0, le=100.0)
    intent_aligned: bool = True
    hallucination_flags: list[HallucinationFlag] = Field(default_factory=list)
    actionable_revision_notes: list[str] = Field(default_factory=list)
    summary_for_human: str = ""


class QACheckResult(BaseModel):
    """Combined Stage 19 + Stage 20 QA report saved to `10_qa_reports/{job_id}_rev{n}_qa.json`."""

    job_id: str
    project_id: str
    project_slug: str
    slug: str
    revision_number: int = Field(default=0, ge=0)
    review_method: Literal["code", "legacy_ai"] = "legacy_ai"
    deterministic_passed: bool
    release_readiness: ReleaseReadiness = "CMS_DRAFT_READY"
    pass_scope: QAPassScope = "CMS_DRAFT_READY"
    core_answer_missing: bool = False
    hard_errors: list[str] = Field(default_factory=list)
    soft_warnings: list[str] = Field(default_factory=list)
    placeholders_found: list[str] = Field(default_factory=list)
    production_artifacts_found: list[str] = Field(default_factory=list)
    unverified_claims: list[UnverifiedClaimRecord] = Field(default_factory=list)
    scores: dict[str, float] = Field(default_factory=dict)
    overall_score: float | None = Field(default=None, ge=0.0, le=100.0)
    evidence_version: str = ""
    verdict: QAVerdict
    intent_aligned: bool = True
    hallucination_flags: list[dict[str, Any]] = Field(default_factory=list)
    actionable_revision_notes: list[str] = Field(default_factory=list)
    issues: list[QAIssue] = Field(default_factory=list)
    review_phase: Literal["content", "final"] = "final"
    content_fingerprint: str = ""
    stale: bool = False
    summary_for_human: str = ""
    writer_provider: str = ""
    writer_model: str = ""
    judge_provider: str = ""
    judge_model: str = ""
    fallback_used: bool = False
    judge_independent: bool = True
    judge_independence_status: JudgeIndependenceStatus = "UNKNOWN"
    requires_same_provider_confirm: bool = False
    evaluated_char_count: int = Field(default=0, ge=0)
    total_char_count: int = Field(default=0, ge=0)
    coverage_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    sections_evaluated_count: int = Field(default=1, ge=0)
    report_path: str | None = None
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ==============================================================================
# ORCHESTRATOR JOB, APPROVAL & INGEST RECORDS
# ==============================================================================
class OrchestratorJobRecord(BaseModel):
    """Crash-safe Orchestrator Job persisted in SQLite (`orchestrator_jobs`)."""

    job_id: str
    project_id: str
    project_slug: str = ""
    system_job_id: str | None = None
    source_type: JobSourceType
    node_id: str
    target_url: str
    slug: str
    status: OrchestratorJobStatus = OrchestratorJobStatus.QUEUED
    revision_count: int = Field(default=0, ge=0)
    max_revisions: int = Field(default=2, ge=0, le=5)
    last_qa_score: float | None = None
    last_qa_verdict: QAVerdict | None = None
    revision_notes: list[str] = Field(default_factory=list)
    cms_post_id: int | None = None
    cms_edit_url: str | None = None
    cms_status: str | None = None
    error_message: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None


class ApprovalRecord(BaseModel):
    """Immutable Human-in-the-loop approval/revision/rejection audit record."""

    id: str
    project_id: str
    job_id: str
    channel: ApprovalChannel = "cli"
    actor: str = "human"
    decision: ApprovalDecision
    publish_mode: CMSPublishMode = "draft"
    notes: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DeduplicationCheckResult(BaseModel):
    """Result of checking whether a URL is already active or recently refreshed."""

    is_duplicate: bool
    reason: str = ""
    conflicting_job_id: str | None = None
    conflicting_status: str | None = None


class IngestResult(BaseModel):
    """Summary returned when ingesting jobs from Module 1 Sprint or Module 3 Action Tickets."""

    project_id: str
    project_slug: str
    source: str
    created_jobs: list[OrchestratorJobRecord] = Field(default_factory=list)
    skipped_duplicates: list[dict[str, Any]] = Field(default_factory=list)
    tech_tickets_notified: list[dict[str, Any]] = Field(default_factory=list)


class ApprovalActionResult(BaseModel):
    """Structured result returned after `approve_job` / `reject_job` / `request_revision`."""

    job: OrchestratorJobRecord
    approval: ApprovalRecord
    changelog_entry_id: str | None = None
    cms_post_id: int | None = None
    cms_edit_url: str | None = None
    cms_status: str | None = None
