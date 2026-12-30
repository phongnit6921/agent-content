"""Pydantic schemas for Module 2: Content Production, GEO/AEO, Media, Schema & Pre-QA."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.models.connectors import FinalArticlePayload as ConnectorFinalArticlePayload

ContentActionTag = Literal["NEW", "REFRESH", "MERGE"]
ImageType = Literal[
    "HERO",
    "DIAGRAM",
    "COMPARISON_CHART",
    "ILLUSTRATION",
    "REAL_PHOTO_PLACEHOLDER",
]


def _clean_str_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        return [stripped] if stripped else []
    result: list[str] = []
    for item in value:  # type: ignore[union-attr]
        text = str(item).strip()
        if text and text not in result:
            result.append(text)
    return result


class BrandVoiceConfig(BaseModel):
    """Per-project brand voice loaded from `data/projects/{slug}/brand_voice.yaml`.

    Backward-compatible with Phase 1 scaffold fields (`tone`, `point_of_view`,
    `reading_level`, `terminology_preferences`) while exposing all Module 2 fields.
    """

    model_config = ConfigDict(extra="allow")

    project_slug: str = ""
    tone_of_voice: str = "Chuyên gia thân thiện, thực chiến, minh bạch dữ liệu, không sáo rỗng"
    pronoun_rules: str = "Xưng 'chúng tôi' (hoặc tên thương hiệu), gọi người đọc là 'bạn'"
    forbidden_phrases: list[str] = Field(default_factory=list)
    formatting_rules: list[str] = Field(
        default_factory=lambda: [
            "Đoạn văn tối đa 3-4 dòng để dễ đọc trên di động",
            "In đậm ý chính và thông số quan trọng",
            "Trả lời trực diện 40-60 từ ngay dưới các Heading dạng câu hỏi (Answer-First)",
        ]
    )
    default_cta_block: str = ""
    writing_instructions: str = Field(default="", max_length=20000)
    target_word_count_range: tuple[int, int] | None = None
    min_external_sources: int = Field(default=0, ge=0, le=6)
    reference_source_urls: list[str] = Field(default_factory=list, max_length=30)
    authority_source_domains: list[str] = Field(default_factory=list, max_length=60)
    require_default_cta: bool = False
    require_key_takeaways: bool = True
    image_style_lock: str = ""
    image_negative_prompt: str = ""

    # Backward-compatible Phase 1 scaffold fields
    tone: str = ""
    point_of_view: str = ""
    reading_level: str = ""
    terminology_preferences: dict[str, str] = Field(default_factory=dict)

    @field_validator("reference_source_urls")
    @classmethod
    def validate_reference_source_urls(cls, values: list[str]) -> list[str]:
        result = []
        for value in values:
            value = value.strip()
            parsed = urlsplit(value)
            if len(value) > 2048 or parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError("Nguồn tham khảo phải là URL http/https công khai, không kèm thông tin đăng nhập.")
            if value not in result:
                result.append(value)
        return result

    @field_validator("authority_source_domains")
    @classmethod
    def validate_authority_source_domains(cls, values: list[str]) -> list[str]:
        result = []
        for raw in values:
            cleaned = str(raw).strip().lower()
            if not cleaned:
                continue
            if "://" in cleaned:
                cleaned = (urlsplit(cleaned).hostname or "").lower()
            cleaned = cleaned.lstrip(".").removeprefix("www.").split("/")[0].split(":")[0]
            if not cleaned or len(cleaned) > 255 or " " in cleaned:
                raise ValueError(f"Domain nguồn thẩm quyền không hợp lệ: '{raw}'.")
            if cleaned not in result:
                result.append(cleaned)
        return result

    @field_validator("target_word_count_range")
    @classmethod
    def validate_word_range(cls, value: tuple[int, int] | None) -> tuple[int, int] | None:
        if value is not None and not (100 <= value[0] <= value[1] <= 20000):
            raise ValueError("Word range must satisfy 100 <= minimum <= maximum <= 20000.")
        return value

    @field_validator("forbidden_phrases", "formatting_rules", mode="before")
    @classmethod
    def _normalize_lists(cls, value: object) -> list[str]:
        return _clean_str_list(value)

    @model_validator(mode="before")
    @classmethod
    def _map_phase1_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        merged = dict(data)
        if not merged.get("tone_of_voice") and merged.get("tone"):
            merged["tone_of_voice"] = str(merged["tone"]).strip()
        if not merged.get("pronoun_rules") and merged.get("point_of_view"):
            merged["pronoun_rules"] = str(merged["point_of_view"]).strip()
        return merged


# ==============================================================================
# STAGE 8: FACT GROUNDING & CLAIM-EVIDENCE LEDGER
# ==============================================================================
FactSourceType = Literal[
    "kb_document",
    "medical_legal_guideline",
    "brand_usp",
    "editorial_guardrail",
]
FactApprovalStatus = Literal["auto_extracted", "human_verified", "needs_review"]


class VerifiedFact(BaseModel):
    """A single grounded evidence record extracted from internal KB or verified context."""

    fact_id: str = ""
    fact: str
    source_file: str
    source_quote: str = ""
    heading_context: str = ""
    source_type: FactSourceType = "kb_document"
    category: str = "general"
    effective_date: str | None = None
    verified_by: str | None = None
    approval_status: FactApprovalStatus = "auto_extracted"


class ClaimVerification(BaseModel):
    """AI comparison against fetched evidence; a model's memory is never evidence."""

    claim_text: str
    status: Literal["supported", "contradicted", "insufficient"]
    source_url: str = ""
    source_quote: str = ""
    reason: str = ""
    evidence_version: str = ""
    checked_at: datetime | None = None


class ResearchSource(BaseModel):
    """Fetched source excerpt, not an automatic medical claim approval."""

    url: str
    title: str = ""
    excerpt: str
    source_id: str = ""
    content_text: str = ""
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class FactSheet(BaseModel):
    """Output of Stage 8 persisted to `08_articles/{slug}/01_fact_sheet.json`."""

    project_id: str
    project_slug: str
    node_id: str
    slug: str
    action_tag: ContentActionTag
    verified_facts: list[VerifiedFact] = Field(default_factory=list)
    editorial_guardrails: list[str] = Field(default_factory=list)
    research_sources: list[ResearchSource] = Field(default_factory=list)
    kb_source_texts: dict[str, str] = Field(default_factory=dict)
    evidence_policy_hash: str = ""
    existing_content_summary: str | None = None
    original_scraped_markdown: str | None = None
    existing_urls_scraped: list[str] = Field(default_factory=list)
    missing_info_warnings: list[str] = Field(default_factory=list)
    retrieval_mode: Literal["semantic", "lexical_fallback", "empty"] = "semantic"
    embedding_provider: str = ""
    embedding_model: str = ""
    degraded_retrieval: bool = False
    claim_verifications: list[ClaimVerification] = Field(default_factory=list)
    verification_attempted_at: datetime | None = None
    verification_claims_hash: str = ""
    verification_evidence_version: str = ""
    source_research_attempts: dict[str, datetime] = Field(default_factory=dict)
    verification_warnings: list[str] = Field(default_factory=list)
    kb_chunk_version: str = "v2_structural_overlap"
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ==============================================================================
# STAGE 11: MEDIA ASSETS
# ==============================================================================
class MediaAsset(BaseModel):
    """Planned and/or generated image asset for an article."""

    asset_id: str
    placement_heading: str
    image_type: ImageType
    prompt_or_instruction: str
    seo_filename: str
    alt_text: str
    thumbnail_text: str = ""
    reference_image_ids: list[str] = Field(default_factory=list)
    reference_sources: list[str] = Field(default_factory=list)
    reference_sha256: list[str] = Field(default_factory=list)
    caption: str | None = None
    local_path: str | None = None
    file_sha256: str | None = None
    cms_media_id: int | None = None
    cms_media_url: str | None = None


class MediaManifest(BaseModel):
    """Output of Stage 11 persisted to `08_articles/{slug}/04_media_manifest.json`."""

    project_id: str
    project_slug: str
    node_id: str
    slug: str
    image_mode: Literal["placeholder", "generate"] = "placeholder"
    assets: list[MediaAsset] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ==============================================================================
# STAGE 12: METADATA & JSON-LD SCHEMA
# ==============================================================================
class FAQItem(BaseModel):
    """Exact Q&A item matching rendered FAQ text for Google FAQPage compliance."""

    question: str
    answer: str


class ArticleMetadata(BaseModel):
    """SEO metadata + GEO Key Takeaways + FAQ items extracted in Stage 12."""

    seo_title: str
    meta_description: str
    url_slug: str
    focus_keyword: str = ""
    key_takeaways_box: list[str] = Field(default_factory=list)
    faq_items: list[FAQItem] = Field(default_factory=list)


class SchemaBundle(BaseModel):
    """Output of Stage 12 carrying validated Schema.org JSON-LD blocks."""

    project_id: str
    project_slug: str
    node_id: str
    slug: str
    metadata: ArticleMetadata
    json_ld_schemas: list[dict[str, Any]] = Field(default_factory=list)
    schema_valid: bool = True
    validation_errors: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ==============================================================================
# STAGE 13: PRE-QA & FINAL PAYLOAD
# ==============================================================================
class KeywordCoverage(BaseModel):
    """Deterministic keyword placement metrics computed in Stage 13."""

    main_kw_in_title: bool = False
    main_kw_in_h1: bool = False
    main_kw_in_first_100w: bool = False
    secondary_kw_ratio: float = Field(default=0.0, ge=0.0, le=1.0)


class PreQAReport(BaseModel):
    """Output of Stage 13 deterministic self-audit persisted to `06_pre_qa_report.json`."""

    project_id: str
    project_slug: str
    node_id: str
    slug: str
    passed: bool
    word_count: int = Field(default=0, ge=0)
    target_word_count_range: tuple[int, int] = (1400, 2200)
    keyword_coverage: KeywordCoverage
    entity_coverage_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    geo_readiness_score: int = Field(default=0, ge=0, le=100)
    internal_links_injected: int = Field(default=0, ge=0)
    placeholder_count: int = Field(default=0, ge=0)
    forbidden_phrases_found: list[str] = Field(default_factory=list)
    schema_valid: bool = False
    h1_count: int = Field(default=0, ge=0)
    heading_hierarchy_valid: bool = True
    warnings: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class FinalArticlePayload(BaseModel):
    """Complete Module 2 package persisted to `final_payload.json` for QA & CMS Draft."""

    project_id: str
    project_slug: str
    node_id: str
    slug: str
    action_tag: ContentActionTag = "NEW"
    target_url: str = ""
    metadata: ArticleMetadata
    markdown_content: str
    html_content: str
    media_assets: list[MediaAsset] = Field(default_factory=list)
    schema_bundle: SchemaBundle
    pre_qa_report: PreQAReport
    cms_post_id: int | None = None
    cms_edit_url: str | None = None
    cms_status: str | None = None
    cms_original_status: str | None = None
    cms_modified_gmt: str | None = None
    writer_provider: str = ""
    writer_model: str = ""
    editor_provider: str = ""
    editor_model: str = ""
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def to_wp_payload(
        self,
        *,
        focus_keyword: str | None = None,
        canonical_url: str | None = None,
    ) -> ConnectorFinalArticlePayload:
        """Convert Module 2 package into Phase 1 `WordPressConnector` payload contract."""
        featured_id: int | None = None
        for asset in self.media_assets:
            if asset.image_type == "HERO" and asset.cms_media_id is not None:
                featured_id = asset.cms_media_id
                break
        if featured_id is None:
            for asset in self.media_assets:
                if asset.cms_media_id is not None:
                    featured_id = asset.cms_media_id
                    break

        return ConnectorFinalArticlePayload(
            slug=self.metadata.url_slug or self.slug,
            title=self.metadata.seo_title,
            content_html=self.html_content,
            excerpt=self.metadata.meta_description,
            meta_title=self.metadata.seo_title,
            meta_description=self.metadata.meta_description,
            focus_keyword=focus_keyword or self.metadata.focus_keyword,
            canonical_url=canonical_url or (self.target_url or None),
            featured_media_id=featured_id,
            schema_json_ld=self.schema_bundle.json_ld_schemas,
            post_id=self.cms_post_id,
        )


# ==============================================================================
# STRUCTURED LLM RESPONSE SCHEMAS (STAGES 9 -> 12)
# ==============================================================================
class ArticleDraftLLMResponse(BaseModel):
    """One complete first draft, avoiding a fresh CLI session per heading."""

    markdown_content: str = Field(min_length=1)
    seo_title: str = Field(default="", description="Tiêu đề trọn ý dựa trên bài vừa viết, tối đa 65 ký tự.")
    meta_description: str = Field(default="", description="Mô tả trọn câu dựa trên bài vừa viết, tối đa 160 ký tự.")


class ArticleTextPatch(BaseModel):
    """A bounded, exact replacement in an existing draft."""

    old_text: str = Field(min_length=1, max_length=4000)
    new_text: str = Field(max_length=6000)


class ArticleRevisionLLMResponse(BaseModel):
    """Only changed passages are returned; unchanged content stays byte-for-byte."""

    patches: list[ArticleTextPatch] = Field(default_factory=list, max_length=20)
    seo_title: str | None = Field(default=None, min_length=1, max_length=65)
    meta_description: str | None = Field(default=None, min_length=1, max_length=160)


class IntroDraftLLMResponse(BaseModel):
    """Structured response for Stage 9 Step 1 (H1 + Intro + Key Takeaways)."""

    h1_title: str
    intro_markdown: str
    key_takeaways: list[str] = Field(default_factory=list)
    rolling_summary: str = ""


class SectionDraftLLMResponse(BaseModel):
    """Structured response for Stage 9 Step 2 (Single H2 + child H3 section)."""

    section_markdown: str
    rolling_summary: str = ""


class FAQConclusionLLMResponse(BaseModel):
    """Structured response for Stage 9 Step 3 (FAQ + Conclusion + CTA)."""

    faq_markdown: str
    conclusion_markdown: str


class EditorialPolishLLMResponse(BaseModel):
    """Structured response for Stage 9 Step 4 (Codex editorial pass)."""

    polished_markdown: str
    edits_summary: list[str] = Field(default_factory=list)


class LinkPatchItem(BaseModel):
    """Single contextual internal-link patch targeting an eligible post-H2 paragraph."""

    block_id: int
    updated_paragraph: str


class LinkPatchLLMResponse(BaseModel):
    """Structured patch response for Stage 10 contextual internal linking."""

    patches: list[LinkPatchItem] = Field(default_factory=list)
    inserted_urls: list[str] = Field(default_factory=list)


class LinkInjectionLLMResponse(BaseModel):
    """Structured response for Stage 10 (Codex contextual internal linking)."""

    linked_markdown: str
    inserted_urls: list[str] = Field(default_factory=list)


class MediaAssetPlanItem(BaseModel):
    """Single planned image emitted by Stage 11 LLM."""

    asset_id: str
    placement_heading: str
    image_type: ImageType
    prompt_or_instruction: str
    seo_filename: str
    alt_text: str
    caption: str | None = None


class MediaPlanLLMResponse(BaseModel):
    """Structured response for Stage 11 (Gemini media planner)."""

    assets: list[MediaAssetPlanItem] = Field(default_factory=list)


class SEOMetadataLLMResponse(BaseModel):
    """Only the two fields needing editorial judgement; schema stays deterministic."""

    seo_title: str = Field(min_length=1)
    meta_description: str = Field(min_length=1)


class MetaSchemaLLMResponse(BaseModel):
    """Structured response for Stage 12 (Codex SEO meta & schema hints)."""

    seo_title: str
    meta_description: str
    url_slug: str
    key_takeaways_box: list[str] = Field(default_factory=list)
    howto_steps: list[str] = Field(default_factory=list)
