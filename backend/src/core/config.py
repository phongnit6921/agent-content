"""Application settings and path resolution."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_repo_root() -> Path:
    env_root = os.getenv("SEO_AGENT_ROOT")
    if env_root:
        return Path(env_root).resolve()
    # backend/src/core/config.py -> parents[3] is repo root
    return Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Central settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=str(_default_repo_root() / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    repo_root: Path = Field(default_factory=_default_repo_root)

    # Dual-AI mode, API keys & CLI Account modes (Antigravity / ChatGPT)
    ai_router_mode: Literal["live"] | None = Field(
        default=None, alias="AI_ROUTER_MODE"
    )
    gemini_auth_mode: Literal["api_key", "antigravity"] = Field(
        default="api_key", alias="GEMINI_AUTH_MODE"
    )
    codex_auth_mode: Literal["api_key", "chatgpt"] = Field(
        default="api_key", alias="CODEX_AUTH_MODE"
    )
    antigravity_cli_path: str = Field(default="", alias="ANTIGRAVITY_CLI_PATH")
    codex_cli_path: str = Field(default="", alias="CODEX_CLI_PATH")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    codex_api_key: str = Field(default="", alias="CODEX_API_KEY")
    codex_base_url: str = Field(default="", alias="CODEX_BASE_URL")

    # Safety Guardrails & System
    allow_auto_publish_on_approve: bool = Field(
        default=False, alias="ALLOW_AUTO_PUBLISH_ON_APPROVE"
    )
    max_qa_revisions: int = Field(default=2, alias="MAX_QA_REVISIONS", ge=0, le=5)
    max_daily_usd_budget: float = Field(
        default=10.0, alias="MAX_DAILY_USD_BUDGET", gt=0
    )
    credentials_encryption_key: str = Field(
        default="", alias="CREDENTIALS_ENCRYPTION_KEY"
    )
    database_path_override: str = Field(default="", alias="DATABASE_PATH")

    # Connector env defaults / fallbacks
    dataforseo_login: str = Field(default="", alias="DATAFORSEO_LOGIN")
    dataforseo_password: str = Field(default="", alias="DATAFORSEO_PASSWORD")
    serper_api_key: str = Field(default="", alias="SERPER_API_KEY")
    keyword_csv_fallback_path: str = Field(
        default="", alias="KEYWORD_CSV_FALLBACK_PATH"
    )
    gsc_credentials_path: str = Field(
        default="config/gsc_service_account.json", alias="GSC_CREDENTIALS_PATH"
    )
    gsc_csv_fallback_path: str = Field(default="", alias="GSC_CSV_FALLBACK_PATH")
    ga4_property_id: str = Field(default="", alias="GA4_PROPERTY_ID")
    ga4_credentials_path: str = Field(
        default="config/ga4_service_account.json", alias="GA4_CREDENTIALS_PATH"
    )
    ga4_csv_fallback_path: str = Field(default="", alias="GA4_CSV_FALLBACK_PATH")
    shared_google_oauth_dir: str = Field(
        default="", alias="SHARED_GOOGLE_OAUTH_DIR"
    )
    shared_google_oauth_bridge_url: str = Field(
        default="http://127.0.0.1:43891", alias="SHARED_GOOGLE_OAUTH_BRIDGE_URL"
    )
    psi_api_key: str = Field(default="", alias="PSI_API_KEY")
    wp_site_url: str = Field(default="", alias="WP_SITE_URL")
    wp_username: str = Field(default="", alias="WP_USERNAME")
    wp_app_password: str = Field(default="", alias="WP_APP_PASSWORD")
    wp_seo_plugin: Literal["rankmath", "yoast", "none"] = Field(
        default="rankmath", alias="WP_SEO_PLUGIN"
    )
    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = Field(default="", alias="TELEGRAM_CHAT_ID")
    slack_webhook_url: str = Field(default="", alias="SLACK_WEBHOOK_URL")

    # Module 1: Strategy Agent thresholds & defaults
    serp_overlap_threshold: int = Field(
        default=3, alias="SERP_OVERLAP_THRESHOLD", ge=1, le=10
    )
    semantic_cluster_similarity_threshold: float = Field(
        default=0.82, alias="SEMANTIC_CLUSTER_SIMILARITY_THRESHOLD", ge=0.0, le=1.0
    )
    stage4_singleton_merge_enabled: bool = Field(
        default=True, alias="STAGE4_SINGLETON_MERGE_ENABLED"
    )
    stage4_singleton_hybrid_similarity: float = Field(
        default=0.84, alias="STAGE4_SINGLETON_HYBRID_SIMILARITY", ge=0.0, le=1.0
    )
    stage4_singleton_strict_similarity: float = Field(
        default=0.90, alias="STAGE4_SINGLETON_STRICT_SIMILARITY", ge=0.0, le=1.0
    )
    cannibal_similarity_threshold: float = Field(
        default=0.80, alias="CANNIBAL_SIMILARITY_THRESHOLD", ge=0.0, le=1.0
    )
    stage5_gsc_min_query_impressions: int = Field(
        default=20, alias="STAGE5_GSC_MIN_QUERY_IMPRESSIONS", ge=1
    )
    stage5_gsc_min_impression_share: float = Field(
        default=0.15, alias="STAGE5_GSC_MIN_IMPRESSION_SHARE", gt=0.0, le=1.0
    )
    stage5_gsc_max_position: float = Field(
        default=30.0, alias="STAGE5_GSC_MAX_POSITION", ge=1.0, le=100.0
    )
    stage5_gsc_semantic_floor: float = Field(
        default=0.68, alias="STAGE5_GSC_SEMANTIC_FLOOR", ge=0.0, le=1.0
    )
    stage5_pair_similarity_threshold: float = Field(
        default=0.82, alias="STAGE5_PAIR_SIMILARITY_THRESHOLD", ge=0.0, le=1.0
    )
    stage5_enable_llm_verifier: bool = Field(
        default=True, alias="STAGE5_ENABLE_LLM_VERIFIER"
    )
    zero_volume_similarity_threshold: float = Field(
        default=0.72, alias="ZERO_VOLUME_SIMILARITY_THRESHOLD", ge=0.0, le=1.0
    )
    gsc_min_impressions: int = Field(
        default=50, alias="GSC_MIN_IMPRESSIONS", ge=0
    )
    stage3_max_keywords: int = Field(
        default=2000, alias="STAGE3_MAX_KEYWORDS", ge=50, le=10000
    )
    stage3_enable_ai_filter: bool = Field(
        default=True, alias="STAGE3_ENABLE_AI_FILTER"
    )
    stage3_ai_filter_batch_size: int = Field(
        default=150, alias="STAGE3_AI_FILTER_BATCH_SIZE", ge=20, le=300
    )
    stage3_ai_pre_cap: int = Field(
        default=3500, alias="STAGE3_AI_PRE_CAP", ge=200, le=10000
    )
    sprint_capacity_per_week: int = Field(
        default=5, alias="SPRINT_CAPACITY_PER_WEEK", ge=1, le=50
    )

    # Module 2: Content, Media & CMS settings (None = inherit from config/ai_routing.yaml)
    image_mode: Literal["placeholder", "generate"] | None = Field(
        default=None, alias="IMAGE_MODE"
    )
    image_provider: Literal["gemini_imagen", "openai_dalle"] | None = Field(
        default=None, alias="IMAGE_PROVIDER"
    )
    cms_provider: Literal["wordpress", "local_only"] = Field(
        default="wordpress", alias="CMS_PROVIDER"
    )

    # Module 3: Technical Audit, Performance Monitoring & Alerting thresholds
    decay_clicks_drop_pct: float = Field(
        default=25.0, alias="DECAY_CLICKS_DROP_PCT", gt=0.0, le=100.0
    )
    decay_pos_drop: float = Field(
        default=3.0, alias="DECAY_POS_DROP", gt=0.0
    )
    critical_drop_pct: float = Field(
        default=40.0, alias="CRITICAL_DROP_PCT", gt=0.0, le=100.0
    )
    decay_min_prev_clicks: int = Field(
        default=50, alias="DECAY_MIN_PREV_CLICKS", ge=0
    )
    quick_win_min_pos: float = Field(
        default=4.0, alias="QUICK_WIN_MIN_POS", ge=1.0
    )
    quick_win_max_pos: float = Field(
        default=15.0, alias="QUICK_WIN_MAX_POS", ge=1.0
    )
    quick_win_min_impressions: int = Field(
        default=500, alias="QUICK_WIN_MIN_IMPRESSIONS", ge=0
    )
    quick_win_max_ctr: float = Field(
        default=0.025, alias="QUICK_WIN_MAX_CTR", gt=0.0, le=1.0
    )
    cannibal_min_impressions: int = Field(
        default=200, alias="CANNIBAL_MIN_IMPRESSIONS", ge=0
    )
    cannibal_min_share: float = Field(
        default=0.20, alias="CANNIBAL_MIN_SHARE", gt=0.0, le=1.0
    )
    notify_provider: Literal["telegram", "slack", "console_only"] = Field(
        default="console_only", alias="NOTIFY_PROVIDER"
    )

    # Token limits also protect subscription/CLI accounts whose USD cost is zero.
    max_job_ai_tokens: int = Field(default=600000, alias="MAX_JOB_AI_TOKENS", ge=1000)
    # Site-wide strategy and bulk briefs have many more calls than one article.
    max_strategy_ai_tokens: int = Field(
        default=2000000, alias="MAX_STRATEGY_AI_TOKENS", ge=1000
    )
    max_ai_prompt_chars: int = Field(default=60000, alias="MAX_AI_PROMPT_CHARS", ge=1000)

    # Article jobs finish text/QA first; images are generated independently in Approvals.
    defer_article_images: bool = Field(default=True, alias="DEFER_ARTICLE_IMAGES")

    # Module 4: QA Gatekeeper & Orchestrator settings
    auto_verify_claims: bool = Field(default=True, alias="AUTO_VERIFY_CLAIMS")
    qa_pass_threshold: float = Field(
        default=80.0, alias="QA_PASS_THRESHOLD", ge=0.0, le=100.0
    )
    qa_revise_threshold: float = Field(
        default=55.0, alias="QA_REVISE_THRESHOLD", ge=0.0, le=100.0
    )
    job_dedup_cooldown_days: int = Field(
        default=30, alias="JOB_DEDUP_COOLDOWN_DAYS", ge=0, le=365
    )
    default_cms_publish_mode: Literal["draft", "publish"] = Field(
        default="draft", alias="DEFAULT_CMS_PUBLISH_MODE"
    )
    local_api_token: str = Field(default="", alias="SEO_AGENT_API_TOKEN")
    gsc_data_lag_days: int = Field(default=3, alias="GSC_DATA_LAG_DAYS", ge=0, le=10)

    @property
    def config_dir(self) -> Path:
        return self.repo_root / "config"

    @property
    def ai_routing_path(self) -> Path:
        return self.config_dir / "ai_routing.yaml"

    @property
    def connectors_config_path(self) -> Path:
        return self.config_dir / "connectors.yaml"

    @property
    def default_brand_voice_path(self) -> Path:
        return self.config_dir / "brand_voice.yaml"

    @property
    def qa_rubric_path(self) -> Path:
        return self.config_dir / "qa_rubric.yaml"

    @property
    def data_dir(self) -> Path:
        return self.repo_root / "data"

    @property
    def projects_dir(self) -> Path:
        return self.data_dir / "projects"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / ".cache"

    @property
    def database_path(self) -> Path:
        if self.database_path_override:
            p = Path(self.database_path_override)
            return p if p.is_absolute() else (self.repo_root / p)
        return self.data_dir / "system.db"

    @property
    def secret_key_path(self) -> Path:
        return self.data_dir / ".secret.key"

    @property
    def ai_credentials_path(self) -> Path:
        return self.data_dir / ".ai_credentials.enc"


def get_settings(repo_root: Path | None = None) -> Settings:
    """Create a fresh Settings instance (avoids stale globals across tests)."""
    if repo_root is not None:
        return Settings(repo_root=repo_root.resolve())
    return Settings()
