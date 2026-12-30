"""Pydantic models and task catalog for the Daily/Weekly Automation Scheduler."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

AutomationScope = Literal["project", "global"]
AutomationCadence = Literal["daily", "weekly"]
AutomationTriggerType = Literal["scheduled", "misfire_catchup", "manual"]
AutomationRunStatus = Literal["queued", "running", "completed", "skipped", "failed"]
AutomationCategory = Literal["monitoring", "production", "maintenance", "briefing"]

AutomationTaskType = Literal[
    "daily_gsc_ga4_pulse",
    "daily_competitor_radar",
    "daily_wp_sync_and_changelog",
    "daily_canary_tech_watchdog",
    "daily_queue_watchdog",
    "daily_internal_link_radar",
    "daily_auto_write_drip",
    "weekly_deep_audit_and_report",
    "daily_housekeeping",
    "daily_morning_briefing",
]


class AutomationTaskDefinition(BaseModel):
    """Static descriptor and sensible defaults for each built-in automation task."""

    task_type: AutomationTaskType
    scope: AutomationScope
    category: AutomationCategory
    display_name: str
    description: str
    default_cadence: AutomationCadence = "daily"
    default_run_time: str = "08:30"
    default_day_of_week: int | None = None
    default_enabled: bool = True
    uses_ai: bool = False
    default_misfire_grace_minutes: int = 960
    default_max_daily_auto_usd: float = 2.0
    default_config: dict[str, Any] = Field(default_factory=dict)


AUTOMATION_TASK_CATALOG: dict[AutomationTaskType, AutomationTaskDefinition] = {
    "daily_housekeeping": AutomationTaskDefinition(
        task_type="daily_housekeeping",
        scope="global",
        category="maintenance",
        display_name="Sao lưu DB, dọn cache & kiểm tra kết nối",
        description=(
            "Sao lưu an toàn data/system.db (giữ 14 ngày), dọn file cache hết hạn trong data/.cache/ "
            "và kiểm tra sức khỏe các kết nối của từng dự án."
        ),
        default_cadence="daily",
        default_run_time="08:05",
        default_enabled=True,
        uses_ai=False,
        default_config={
            "backup_keep_days": 14,
            "cache_max_age_days": 7,
            "check_connectors": True,
        },
    ),
    "daily_gsc_ga4_pulse": AutomationTaskDefinition(
        task_type="daily_gsc_ga4_pulse",
        scope="project",
        category="monitoring",
        display_name="Theo dõi GSC & GA4 hàng ngày (Decay / Quick Win)",
        description=(
            "Chạy Chặng 14 (0 token AI): kéo dữ liệu GSC + GA4 so sánh 28 ngày, "
            "phát hiện tụt top đột ngột, content decay, quick win và cannibalization."
        ),
        default_cadence="daily",
        default_run_time="08:15",
        default_enabled=True,
        uses_ai=False,
        default_config={
            "compare_mode": "prev",
            "include_ga4": True,
        },
    ),
    "daily_competitor_radar": AutomationTaskDefinition(
        task_type="daily_competitor_radar",
        scope="project",
        category="monitoring",
        display_name="Radar Sitemap đối thủ",
        description=(
            "Chạy Chặng 17 (0 token AI): quét sitemap.xml các đối thủ đã khai báo để phát hiện "
            "bài viết mới đăng trong 24h và chủ đề đối thủ đang đánh."
        ),
        default_cadence="daily",
        default_run_time="08:25",
        default_enabled=True,
        uses_ai=False,
        default_config={},
    ),
    "daily_wp_sync_and_changelog": AutomationTaskDefinition(
        task_type="daily_wp_sync_and_changelog",
        scope="project",
        category="monitoring",
        display_name="Đồng bộ Publish WordPress & đo hiệu quả 14/30/60 ngày",
        description=(
            "Tự động kiểm tra các bài nháp đã đẩy WordPress xem đã Publish chưa để ghi ChangeLog "
            "kèm baseline 28 ngày, sau đó đánh giá mốc 14D/30D/60D và kiểm tra Index (tối đa 20 URL/ngày)."
        ),
        default_cadence="daily",
        default_run_time="08:35",
        default_enabled=True,
        uses_ai=False,
        default_config={
            "sync_wordpress_publish": True,
            "evaluate_milestones": True,
        },
    ),
    "daily_canary_tech_watchdog": AutomationTaskDefinition(
        task_type="daily_canary_tech_watchdog",
        scope="project",
        category="monitoring",
        display_name="Canh lỗi kỹ thuật khẩn cấp (Canary Watchdog)",
        description=(
            "Quét nhanh không làm nặng web (0 token AI): kiểm tra trang chủ, robots.txt, sitemap.xml, "
            "chứng chỉ SSL và Top URL quan trọng để bắt ngay lỗi 4xx/5xx, noindex, mất canonical/schema."
        ),
        default_cadence="daily",
        default_run_time="08:45",
        default_enabled=True,
        uses_ai=False,
        default_config={
            "canary_url_limit": 20,
            "ssl_warn_days": 14,
            "timeout_seconds": 12,
        },
    ),
    "daily_queue_watchdog": AutomationTaskDefinition(
        task_type="daily_queue_watchdog",
        scope="project",
        category="production",
        display_name="Giám sát hàng đợi & tự retry lỗi mạng tạm thời",
        description=(
            "Kiểm tra các bài viết bị tồn lâu quá ngưỡng giờ ở trạng thái chờ duyệt/chờ ảnh/nháp WP, "
            "và tự thử chạy lại tối đa 1 lần với bài lỗi do timeout/rate-limit tạm thời."
        ),
        default_cadence="daily",
        default_run_time="08:55",
        default_enabled=True,
        uses_ai=False,
        default_config={
            "stale_hours": 48,
            "auto_retry_transient": True,
            "max_auto_retries": 1,
        },
    ),
    "daily_internal_link_radar": AutomationTaskDefinition(
        task_type="daily_internal_link_radar",
        scope="project",
        category="production",
        display_name="Gợi ý gắn Internal Link cho bài mới xuất bản",
        description=(
            "Quét các bài vừa xuất bản (14 ngày gần đây) và đối chiếu Topical Map/Roadmap (0 token AI) "
            "để đề xuất 3–5 bài cũ cùng cụm chủ đề nên trỏ link nội bộ về bài mới, chống trang mồ côi."
        ),
        default_cadence="daily",
        default_run_time="09:05",
        default_enabled=True,
        uses_ai=False,
        default_config={
            "lookback_days": 14,
            "max_suggestions_per_target": 5,
        },
    ),
    "daily_morning_briefing": AutomationTaskDefinition(
        task_type="daily_morning_briefing",
        scope="global",
        category="briefing",
        display_name="Bản tin SEO tổng hợp hàng ngày (Web Dashboard)",
        description=(
            "Tổng hợp toàn bộ biến động GSC/GA4, cảnh báo kỹ thuật, bài mới của đối thủ, hàng đợi chờ duyệt, "
            "gợi ý Internal Link và chi phí AI của tất cả dự án lên màn hình Tổng quan & Tự động hóa."
        ),
        default_cadence="daily",
        default_run_time="09:15",
        default_enabled=True,
        uses_ai=False,
        default_config={
            "use_ai_summary": False,
        },
    ),
    "daily_auto_write_drip": AutomationTaskDefinition(
        task_type="daily_auto_write_drip",
        scope="project",
        category="production",
        display_name="Tự động viết bài định kỳ theo hạn mức (Draft-Only)",
        description=(
            "Tự động chọn tối đa N bài ưu tiên từ Action Tickets hoặc Sprint Roadmap, chạy Brief → Viết bài → "
            "QA bằng code rồi dừng ở trạng thái Chờ duyệt nội dung (tuyệt đối không tự Publish). "
            "Mặc định TẮT để bạn chủ động bật và đặt trần chi phí."
        ),
        default_cadence="daily",
        default_run_time="09:30",
        default_enabled=False,
        uses_ai=True,
        default_max_daily_auto_usd=2.5,
        default_config={
            "max_articles_per_day": 1,
            "max_daily_auto_tokens": 500000,
            "include_tickets": True,
            "include_roadmap": True,
        },
    ),
    "weekly_deep_audit_and_report": AutomationTaskDefinition(
        task_type="weekly_deep_audit_and_report",
        scope="project",
        category="monitoring",
        display_name="Audit Kỹ thuật toàn site & Báo cáo tuần (Thứ 2)",
        description=(
            "Chạy định kỳ mỗi tuần: Website Technical & GEO Audit v2 đầy đủ + sinh Action Tickets mới "
            "và Báo cáo tổng hợp tuần (lưu trực tiếp lên Dashboard, không gửi Telegram)."
        ),
        default_cadence="weekly",
        default_run_time="10:00",
        default_day_of_week=0,  # Monday
        default_enabled=True,
        uses_ai=True,
        default_max_daily_auto_usd=1.5,
        default_config={
            "run_full_audit": True,
            "generate_weekly_report": True,
            "with_cwv": True,
        },
    ),
}

PROJECT_TASK_ORDER: list[AutomationTaskType] = [
    "daily_gsc_ga4_pulse",
    "daily_competitor_radar",
    "daily_wp_sync_and_changelog",
    "daily_canary_tech_watchdog",
    "daily_queue_watchdog",
    "daily_internal_link_radar",
    "daily_auto_write_drip",
    "weekly_deep_audit_and_report",
]

GLOBAL_TASK_ORDER: list[AutomationTaskType] = [
    "daily_housekeeping",
    "daily_morning_briefing",
]


class AutomationScheduleRead(BaseModel):
    id: str
    project_id: str | None = None
    project_slug: str | None = None
    project_name: str | None = None
    task_type: AutomationTaskType
    scope: AutomationScope
    category: AutomationCategory
    display_name: str
    description: str
    cadence: AutomationCadence
    run_time: str
    day_of_week: int | None = None
    timezone: str = "Asia/Ho_Chi_Minh"
    enabled: bool
    uses_ai: bool
    misfire_grace_minutes: int
    max_daily_auto_usd: float
    config: dict[str, Any] = Field(default_factory=dict)
    is_running: bool = False
    last_run_at: datetime | None = None
    last_run_status: str | None = None
    last_run_summary: str | None = None
    next_run_at: datetime | None = None
    updated_at: datetime


class AutomationScheduleUpdate(BaseModel):
    enabled: bool | None = None
    cadence: AutomationCadence | None = None
    run_time: str | None = None
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    misfire_grace_minutes: int | None = Field(default=None, ge=0, le=10080)
    max_daily_auto_usd: float | None = Field(default=None, ge=0.0, le=500.0)
    config: dict[str, Any] | None = None

    @field_validator("run_time")
    @classmethod
    def _validate_run_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        parts = cleaned.split(":")
        if len(parts) != 2 or not (parts[0].isdigit() and parts[1].isdigit()):
            raise ValueError("run_time phải có định dạng HH:MM (ví dụ 08:30).")
        hh, mm = int(parts[0]), int(parts[1])
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            raise ValueError("run_time ngoài phạm vi 00:00 - 23:59.")
        return f"{hh:02d}:{mm:02d}"


class AutomationRunRead(BaseModel):
    id: str
    schedule_id: str
    project_id: str | None = None
    project_slug: str | None = None
    project_name: str | None = None
    task_type: str
    display_name: str = ""
    trigger_type: AutomationTriggerType
    status: AutomationRunStatus
    summary_text: str = ""
    metrics: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    cost_usd: float = 0.0
    tokens_used: int = 0
    started_at: datetime
    finished_at: datetime | None = None
    duration_seconds: float | None = None


class BriefingActionItem(BaseModel):
    severity: Literal["critical", "warning", "info", "success"] = "info"
    project_slug: str | None = None
    project_name: str | None = None
    category: str
    title: str
    detail: str
    suggested_nav: str = "monitoring"


class ProjectBriefingSummary(BaseModel):
    project_id: str
    project_slug: str
    project_name: str
    domain: str
    gsc_clicks_28d: int | None = None
    gsc_clicks_change_pct: float | None = None
    gsc_snapshot_date: str | None = None
    critical_drop_count: int = 0
    content_decay_count: int = 0
    quick_win_count: int = 0
    cannibalization_count: int = 0
    canary_status: Literal["OK", "WARN", "CRITICAL", "NOT_RUN"] = "NOT_RUN"
    canary_issues_count: int = 0
    canary_checked_at: str | None = None
    competitor_new_urls: int = 0
    competitor_new_topics: list[str] = Field(default_factory=list)
    wp_published_synced_today: int = 0
    changelog_not_indexed_count: int = 0
    changelog_negative_count: int = 0
    pending_approval_count: int = 0
    pending_media_count: int = 0
    ready_to_push_count: int = 0
    stale_jobs_count: int = 0
    failed_jobs_count: int = 0
    internal_link_opportunities_count: int = 0
    today_spend_usd: float = 0.0
    today_tokens: int = 0


class DailyBriefingArtifact(BaseModel):
    generated_at: datetime
    briefing_date: str
    timezone: str = "Asia/Ho_Chi_Minh"
    headline: str
    executive_summary: str = ""
    ai_summary_used: bool = False
    total_projects: int = 0
    runs_today_total: int = 0
    runs_today_completed: int = 0
    runs_today_failed: int = 0
    runs_today_skipped: int = 0
    total_today_spend_usd: float = 0.0
    total_today_tokens: int = 0
    housekeeping_summary: str = ""
    connector_warnings: list[str] = Field(default_factory=list)
    action_items: list[BriefingActionItem] = Field(default_factory=list)
    projects: list[ProjectBriefingSummary] = Field(default_factory=list)


class AutomationSchedulerStatus(BaseModel):
    engine_running: bool
    timezone: str = "Asia/Ho_Chi_Minh"
    active_run_count: int = 0
    enabled_schedules_count: int = 0
    total_schedules_count: int = 0
    runs_today_completed: int = 0
    runs_today_failed: int = 0
    runs_today_skipped: int = 0
    auto_spend_today_usd: float = 0.0
    auto_tokens_today: int = 0
    last_tick_at: datetime | None = None


class AutomationOverviewResponse(BaseModel):
    status: AutomationSchedulerStatus
    schedules: list[AutomationScheduleRead]
    recent_runs: list[AutomationRunRead]
    latest_briefing: DailyBriefingArtifact | None = None


class AutomationRunNowResponse(BaseModel):
    schedule_id: str
    task_type: str
    started: bool
    message: str


class AutomationCatchupResponse(BaseModel):
    triggered_count: int
    schedule_ids: list[str]
    message: str


class InternalLinkOpportunity(BaseModel):
    target_url: str
    target_slug: str
    target_title: str = ""
    target_keyword: str = ""
    published_date: str = ""
    source_candidates: list[dict[str, Any]] = Field(default_factory=list)


class InternalLinkOpportunitiesArtifact(BaseModel):
    project_id: str
    project_slug: str
    generated_at: datetime
    total_targets_scanned: int = 0
    total_suggestions: int = 0
    opportunities: list[InternalLinkOpportunity] = Field(default_factory=list)
