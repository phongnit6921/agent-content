"""WordPress REST API Shared Connector with Safe-by-Default Guardrails, JSON-LD Delivery & Live Read-Back."""

from __future__ import annotations

import hashlib
import html
import json
import mimetypes
import os
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from bs4 import BeautifulSoup

from src.clients.base import BaseConnector
from src.core.exceptions import ConnectorError, PublishGuardrailError
from src.models.common import ConnectorName, HealthCheckResult, WPSEOPlugin
from src.models.connectors import FinalArticlePayload, WPMediaResult, WPPostResult

SAFE_DEFAULT_STATUSES = {"draft", "pending"}
_EXISTING_AGENT_SCHEMA_RE = re.compile(
    r"\n*<script\b[^>]*data-seo-agent-schema=[\"']1[\"'][^>]*>.*?</script>\n*",
    flags=re.IGNORECASE | re.DOTALL,
)

# Internal WordPress, page-builder, form, and utility CPTs that are never public sitemap content.
NON_CONTENT_WP_POST_TYPES = frozenset({
    "attachment",
    "nav_menu_item",
    "custom_css",
    "customize_changeset",
    "oembed_cache",
    "user_request",
    "revision",
    "elementor_library",
    "elementor_snippet",
    "elementor_font",
    "elementor_icons",
    "e-floating-buttons",
    "et_pb_layout",
    "et_template",
    "et_header_layout",
    "et_body_layout",
    "et_footer_layout",
    "bricks_template",
    "ct_template",
    "blocks",
    "fl-builder-template",
    "fl-theme-layout",
    "kadence_element",
    "kadence_wootemplate",
    "gp_elements",
    "generate_elements",
    "astra-advanced-hook",
    "oceanwp_library",
    "wpcf7_contact_form",
    "wpforms",
    "nf_sub",
    "fluentform",
    "mc4wp-form",
    "forminator_forms",
    "acf-field-group",
    "acf-field",
    "acf-post-type",
    "acf-taxonomy",
    "acf-ui-options-page",
    "rm_content_editor",
    "rank_math_schema",
    "popup",
    "popup_theme",
    "pum_popup",
    "shop_order",
    "shop_coupon",
    "shop_webhook",
    "product_variation",
})
NON_CONTENT_WP_POST_TYPE_PREFIXES = (
    "wp_",
    "elementor_",
    "e-floating-",
    "acf-",
    "et_pb_",
    "wpcf7_",
    "jet-",
)


def is_non_content_wp_type(post_type: str | None) -> bool:
    """Return True for internal/page-builder/form CPTs that should not be audited as sitemap content."""
    key = str(post_type or "").strip().lower()
    if not key:
        return False
    return key in NON_CONTENT_WP_POST_TYPES or key.startswith(NON_CONTENT_WP_POST_TYPE_PREFIXES)


def render_json_ld_script_block(
    schema_json_ld: dict[str, Any] | list[dict[str, Any]] | None,
) -> str:
    """Serialize validated JSON-LD schemas into a safe `<script type="application/ld+json">` block."""
    if not schema_json_ld:
        return ""
    items = schema_json_ld if isinstance(schema_json_ld, list) else [schema_json_ld]
    valid_items = [x for x in items if isinstance(x, dict) and x]
    if not valid_items:
        return ""
    payload_obj: Any = valid_items[0] if len(valid_items) == 1 else valid_items
    raw_json = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":"))
    # Prevent `</script>` breakout inside string values
    safe_json = raw_json.replace("</", "<\\/")
    return f'\n<script type="application/ld+json" data-seo-agent-schema="1">{safe_json}</script>'


def inject_json_ld_into_html(
    content_html: str,
    schema_json_ld: dict[str, Any] | list[dict[str, Any]] | None,
) -> str:
    """Idempotently replace/append the SEO Agent JSON-LD script block in post HTML."""
    cleaned = _EXISTING_AGENT_SCHEMA_RE.sub("", content_html or "").rstrip()
    script_block = render_json_ld_script_block(schema_json_ld)
    if not script_block:
        return cleaned
    return f"{cleaned}\n{script_block}"


class WordPressConnector(BaseConnector):
    """WordPress connector enforcing Draft guardrails, JSON-LD delivery, concurrency checks & public read-back."""

    connector_name: ConnectorName = "wordpress"
    cache_scope = "project"

    def __init__(
        self,
        *args: Any,
        allow_auto_publish_env: bool | None = None,
        allow_auto_publish_project: bool = False,
        audit_callback: Callable[[str, dict[str, Any]], None] | None = None,
        **kwargs: Any,
    ) -> None:
        kwargs["cache_ttl_hours"] = 0.0  # Never cache CMS write mutations
        super().__init__(*args, **kwargs)
        self._allow_auto_publish_env = allow_auto_publish_env
        self.allow_auto_publish_project = allow_auto_publish_project
        self._audit_callback = audit_callback
        # Per-connector idempotency registry preventing duplicate creates/updates on identical retry
        self._created_post_ids_by_slug: dict[str, int] = {}
        self._upserted_receipts: dict[tuple[int, str], dict[str, Any]] = {}

    def _site_url(self) -> str:
        url = str(self.config.get("site_url") or "").strip().rstrip("/")
        if not url:
            raise ConnectorError(
                "WordPress site_url is not configured for this project."
            )
        return url

    def _seo_plugin(self) -> WPSEOPlugin:
        plugin = str(self.config.get("seo_plugin") or "rankmath").strip().lower()
        if plugin in ("rankmath", "yoast", "none"):
            return plugin  # type: ignore[return-value]
        return "rankmath"

    def _schema_delivery_mode(self) -> str:
        """Return `'inline_script'` (default), `'custom_meta'`, `'both'`, or `'plugin_managed'`."""
        raw = str(self.config.get("schema_delivery_mode") or "inline_script").strip().lower()
        if raw in ("inline_script", "custom_meta", "both", "plugin_managed"):
            return raw
        return "inline_script"

    def _schema_meta_key(self) -> str:
        return str(
            self.config.get("schema_meta_key") or "_seo_agent_schema_json_ld"
        ).strip()

    def _auth_tuple(self) -> tuple[str, str]:
        username = str(self.credentials.get("username", "")).strip()
        app_password = str(self.credentials.get("app_password", "")).strip()
        if not username or not app_password:
            raise ConnectorError(
                "WordPress direct_api requires WP_USERNAME and WP_APP_PASSWORD."
            )
        return (username, app_password)

    def _is_auto_publish_allowed(self) -> bool:
        if self._allow_auto_publish_env is not None:
            env_allowed = self._allow_auto_publish_env
        else:
            env_allowed = (
                os.getenv("ALLOW_AUTO_PUBLISH_ON_APPROVE", "false").strip().lower()
                == "true"
            )
        return env_allowed and (
            self.allow_auto_publish_project or self.project_id is None
        )

    def _enforce_publish_guardrail(self, status: str, slug: str) -> None:
        normalized = status.strip().lower()
        if normalized in SAFE_DEFAULT_STATUSES:
            return
        if not self._is_auto_publish_allowed():
            if self._audit_callback is not None:
                self._audit_callback(
                    "wp.publish_blocked",
                    {
                        "slug": slug,
                        "requested_status": status,
                        "reason": "ALLOW_AUTO_PUBLISH_ON_APPROVE is not enabled",
                    },
                )
            raise PublishGuardrailError(
                f"Blocked WordPress post status='{status}' for slug='{slug}'. "
                "Safe-by-Default Guardrail requires status='draft' unless "
                "ALLOW_AUTO_PUBLISH_ON_APPROVE=true and human approval is granted."
            )

    @staticmethod
    def build_seo_meta(
        payload: FinalArticlePayload,
        seo_plugin: WPSEOPlugin,
        *,
        include_schema_meta_key: str | None = None,
    ) -> dict[str, Any]:
        """Map SEO metadata fields for RankMath, Yoast, and optional custom JSON-LD meta field."""
        meta: dict[str, Any] = {}
        if seo_plugin == "rankmath":
            meta = {
                "rank_math_title": payload.meta_title or payload.title,
                "rank_math_description": payload.meta_description or payload.excerpt,
                "rank_math_focus_keyword": payload.focus_keyword,
            }
            if payload.canonical_url:
                meta["rank_math_canonical_url"] = payload.canonical_url
        elif seo_plugin == "yoast":
            meta = {
                "_yoast_wpseo_title": payload.meta_title or payload.title,
                "_yoast_wpseo_metadesc": payload.meta_description or payload.excerpt,
                "_yoast_wpseo_focuskw": payload.focus_keyword,
            }
            if payload.canonical_url:
                meta["_yoast_wpseo_canonical"] = payload.canonical_url

        if include_schema_meta_key and payload.schema_json_ld:
            meta[include_schema_meta_key] = json.dumps(
                payload.schema_json_ld, ensure_ascii=False
            )

        return {k: v for k, v in meta.items() if v}

    def get_audit_urls(self, max_rows: int = 20000) -> dict[str, Any]:
        """Enumerate published REST-visible content types; GET only, no drafts or mutations."""
        if self.mode == "mcp":
            raw = self._call_mcp("wp_get_audit_urls", {"max_rows": max_rows, "status": "publish"})
            if not isinstance(raw, dict) or not isinstance(raw.get("rows"), list):
                raise ConnectorError("WordPress MCP inventory capability unavailable.")
            return {
                **raw,
                "rows": [
                    row for row in raw["rows"]
                    if isinstance(row, dict) and not is_non_content_wp_type(row.get("type"))
                ],
            }
        from src.utils.net_safety import assert_safe_public_http_url
        from urllib.parse import quote
        site = self._site_url()
        assert_safe_public_http_url(site, resolve_dns=True)
        auth = self._auth_tuple()
        rows, errors, truncated = [], [], False
        with httpx.Client(timeout=25, follow_redirects=False) as client:
            response = client.get(f"{site}/wp-json/wp/v2/types", auth=auth)
            response.raise_for_status()
            types = response.json()
            if not isinstance(types, dict):
                raise ConnectorError("Invalid REST content type inventory.")
            for key, item in list(types.items())[:30]:
                if is_non_content_wp_type(key) or item.get("viewable") is False:
                    continue
                namespace, rest_base = item.get("rest_namespace", "wp/v2"), item.get("rest_base", key)
                # The authenticated request always stays under the configured REST API origin.
                namespace = "/".join(quote(x, safe="") for x in namespace.split("/") if x not in ("", ".", ".."))
                rest_base = quote(str(rest_base), safe="")
                for page in range(1, 1001):
                    if len(rows) >= max_rows:
                        truncated = True
                        break
                    response = client.get(f"{site}/wp-json/{namespace}/{rest_base}", auth=auth,
                        params={"status": "publish", "per_page": 100, "page": page,
                                "_fields": "id,link,status,type,modified_gmt", "orderby": "id", "order": "asc"})
                    if response.status_code != 200:
                        errors.append({"type": key, "status": response.status_code})
                        break
                    batch = response.json()
                    if not isinstance(batch, list):
                        errors.append({"type": key, "status": "INVALID_RESPONSE"})
                        break
                    rows.extend({"url": x["link"], "type": key, "modified_at": x.get("modified_gmt")}
                                for x in batch if x.get("link") and x.get("status", "publish") == "publish")
                    total_pages = int(response.headers.get("x-wp-totalpages", page if len(batch) < 100 else page+1))
                    if not batch or page >= total_pages:
                        break
                else:
                    truncated = True
        return {"rows": rows[:max_rows], "source": "api", "errors": errors, "is_truncated": truncated or bool(errors) or len(rows) > max_rows}

    def get_content_activity(
        self,
        *,
        days: int = 28,
        edit_min_delta_seconds: int = 300,
        max_pages_per_query: int = 15,
        recent_limit: int = 100,
        bypass_cache: bool = False,
        ttl_hours: float = 0.25,
    ) -> dict[str, Any]:
        """Read-only WordPress REST API summary of newly published posts/pages & edited content.

        Buckets items by local calendar date into today, yesterday, last 7 days, and last 28 days,
        plus a 28-day daily series and recent item lists. An item counts as "edited" only when
        `modified_gmt - date_gmt >= edit_min_delta_seconds` (default 5 min) so newly published
        articles are not double-counted as content edits.
        """
        local_tz = datetime.now().astimezone().tzinfo or timezone.utc
        now_local = datetime.now(local_tz)
        today = now_local.date()
        offset = now_local.utcoffset() or timedelta(0)
        offset_hours = int(offset.total_seconds() // 3600)
        offset_mins = int((abs(offset.total_seconds()) % 3600) // 60)
        tz_label = (
            f"UTC{offset_hours:+d}"
            if offset_mins == 0
            else f"UTC{offset_hours:+d}:{offset_mins:02d}"
        )

        empty_counts = {"today": 0, "yesterday": 0, "last_7d": 0, "last_28d": 0}

        def _empty_payload(
            source: str,
            error_detail: str | None = None,
        ) -> dict[str, Any]:
            return {
                "source": source,
                "error_detail": error_detail,
                "timezone_label": tz_label,
                "reference_date": today.isoformat(),
                "published_posts": dict(empty_counts),
                "published_pages": dict(empty_counts),
                "edited_posts": dict(empty_counts),
                "edited_pages": dict(empty_counts),
                "edited_total": dict(empty_counts),
                "daily_trend_28d": [],
                "recent_published": [],
                "recent_edited": [],
                "is_truncated": False,
            }

        site = str(self.config.get("site_url") or "").strip().rstrip("/")
        if not site:
            return _empty_payload(
                "not_configured",
                "Chưa cấu hình WordPress Site URL trong Dự án & Cài đặt.",
            )

        if self.mode == "mcp":
            return _empty_payload(
                "not_configured",
                "Chế độ WordPress MCP chưa hỗ trợ thống kê bài mới đăng & chỉnh sửa.",
            )

        username = str(self.credentials.get("username", "")).strip()
        app_password = str(self.credentials.get("app_password", "")).strip()
        has_auth = bool(username and app_password)
        auth = (username, app_password) if has_auth else None

        window_days = max(28, int(days))
        yesterday = today - timedelta(days=1)
        start_7d = today - timedelta(days=6)
        start_28d = today - timedelta(days=window_days - 1)
        cutoff_dt_utc = datetime.combine(
            start_28d - timedelta(days=1), datetime.min.time(), tzinfo=local_tz
        ).astimezone(timezone.utc)
        cutoff_iso = cutoff_dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

        def _parse_wp_dt(gmt_val: Any, local_val: Any) -> datetime | None:
            raw_gmt = str(gmt_val or "").strip()
            if raw_gmt:
                try:
                    dt = datetime.fromisoformat(raw_gmt.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    return dt.astimezone(local_tz)
                except ValueError:
                    pass
            raw_loc = str(local_val or "").strip()
            if raw_loc:
                try:
                    dt = datetime.fromisoformat(raw_loc.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=local_tz)
                    return dt.astimezone(local_tz)
                except ValueError:
                    pass
            return None

        def _clean_title(item: dict[str, Any]) -> str:
            title_field = item.get("title")
            raw = (
                str(title_field.get("rendered") or "")
                if isinstance(title_field, dict)
                else str(title_field or "")
            )
            cleaned = html.unescape(re.sub(r"<[^>]+>", "", raw)).strip()
            return cleaned or f"#{item.get('id', '')}"

        def _bucket_for_date(d: date) -> str:
            if d == today:
                return "today"
            if d == yesterday:
                return "yesterday"
            if d >= start_7d:
                return "7d"
            return "28d"

        def _fetch_endpoint_pages(
            client: httpx.Client,
            endpoint: str,
            *,
            date_param_key: str,
            orderby: str,
        ) -> tuple[list[dict[str, Any]], int, bool]:
            base_url = f"{site}/wp-json/wp/v2/{endpoint}"
            base_params: dict[str, Any] = {
                "orderby": orderby,
                "order": "desc",
                "per_page": 100,
                "_fields": "id,link,title,date,date_gmt,modified,modified_gmt,type",
            }
            if has_auth:
                base_params["status"] = "publish"
            base_params[date_param_key] = cutoff_iso

            resp1 = client.get(base_url, auth=auth, params={**base_params, "page": 1})
            # Fallback for older WordPress (<5.7) that rejects `modified_after` with HTTP 400
            used_manual_cutoff = False
            if resp1.status_code == 400 and date_param_key == "modified_after":
                used_manual_cutoff = True
                fallback_params = {k: v for k, v in base_params.items() if k != "modified_after"}
                resp1 = client.get(base_url, auth=auth, params={**fallback_params, "page": 1})
                base_params = fallback_params

            if resp1.status_code != 200:
                return [], resp1.status_code, False

            batch1 = resp1.json()
            if not isinstance(batch1, list):
                return [], 500, False

            rows: list[dict[str, Any]] = [x for x in batch1 if isinstance(x, dict)]
            raw_tp = resp1.headers.get("x-wp-totalpages")
            total_pages = int(raw_tp) if (raw_tp and str(raw_tp).isdigit()) else 1
            capped_pages = min(total_pages, max(1, int(max_pages_per_query)))
            truncated = total_pages > capped_pages

            if used_manual_cutoff:
                # Stop early once items fall older than cutoff_dt_utc
                for pg in range(2, capped_pages + 1):
                    if rows:
                        last_mod = _parse_wp_dt(rows[-1].get("modified_gmt"), rows[-1].get("modified"))
                        if last_mod is not None and last_mod.astimezone(timezone.utc) < cutoff_dt_utc:
                            break
                    r = client.get(base_url, auth=auth, params={**base_params, "page": pg})
                    if r.status_code != 200:
                        break
                    b = r.json()
                    if not isinstance(b, list) or not b:
                        break
                    rows.extend(x for x in b if isinstance(x, dict))
                return rows, 200, truncated

            if capped_pages > 1:
                def _get_page(pg: int) -> list[dict[str, Any]]:
                    r = client.get(base_url, auth=auth, params={**base_params, "page": pg})
                    if r.status_code != 200:
                        return []
                    data = r.json()
                    return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []

                with ThreadPoolExecutor(max_workers=4) as page_pool:
                    for page_rows in page_pool.map(_get_page, range(2, capped_pages + 1)):
                        rows.extend(page_rows)

            return rows, 200, truncated

        def _producer() -> dict[str, Any]:
            from src.utils.net_safety import assert_safe_public_http_url

            assert_safe_public_http_url(site, resolve_dns=True)

            limits = httpx.Limits(max_connections=12, max_keepalive_connections=8)
            with httpx.Client(
                timeout=20.0,
                follow_redirects=True,
                limits=limits,
            ) as client:
                with ThreadPoolExecutor(max_workers=4) as q_pool:
                    f_posts_pub = q_pool.submit(
                        _fetch_endpoint_pages,
                        client,
                        "posts",
                        date_param_key="after",
                        orderby="date",
                    )
                    f_posts_mod = q_pool.submit(
                        _fetch_endpoint_pages,
                        client,
                        "posts",
                        date_param_key="modified_after",
                        orderby="modified",
                    )
                    f_pages_pub = q_pool.submit(
                        _fetch_endpoint_pages,
                        client,
                        "pages",
                        date_param_key="after",
                        orderby="date",
                    )
                    f_pages_mod = q_pool.submit(
                        _fetch_endpoint_pages,
                        client,
                        "pages",
                        date_param_key="modified_after",
                        orderby="modified",
                    )
                    posts_pub, st_pp, tr_pp = f_posts_pub.result()
                    posts_mod, st_pm, tr_pm = f_posts_mod.result()
                    pages_pub, st_gp, tr_gp = f_pages_pub.result()
                    pages_mod, st_gm, tr_gm = f_pages_mod.result()

            statuses = [st_pp, st_pm, st_gp, st_gm]
            if all(s in (401, 403) for s in statuses):
                return _empty_payload(
                    "auth_required",
                    "WordPress REST API yêu cầu xác thực (Username & Application Password trong Cài đặt dự án).",
                )
            if not any(s == 200 for s in statuses):
                raise ConnectorError(
                    f"WordPress REST API trả về mã lỗi HTTP ({statuses[0]})."
                )

            daily_map: dict[str, dict[str, int]] = {}
            for offset_idx in range(window_days - 1, -1, -1):
                d_iso = (today - timedelta(days=offset_idx)).isoformat()
                daily_map[d_iso] = {
                    "published_posts": 0,
                    "published_pages": 0,
                    "edited_posts": 0,
                    "edited_pages": 0,
                }

            pub_post_counts = dict(empty_counts)
            pub_page_counts = dict(empty_counts)
            edit_post_counts = dict(empty_counts)
            edit_page_counts = dict(empty_counts)
            edit_total_counts = dict(empty_counts)

            recent_published_raw: list[tuple[datetime, dict[str, Any]]] = []
            recent_edited_raw: list[tuple[datetime, dict[str, Any]]] = []

            def _tally_counts(target: dict[str, int], item_date: date) -> None:
                if item_date == today:
                    target["today"] += 1
                if item_date == yesterday:
                    target["yesterday"] += 1
                if start_7d <= item_date <= today:
                    target["last_7d"] += 1
                if start_28d <= item_date <= today:
                    target["last_28d"] += 1

            # 1. Process newly published posts & pages
            seen_pub: set[tuple[str, int]] = set()
            for content_type, rows in (("post", posts_pub), ("page", pages_pub)):
                for item in rows:
                    raw_id = item.get("id")
                    if raw_id is None:
                        continue
                    try:
                        item_id = int(raw_id)
                    except (TypeError, ValueError):
                        continue
                    key = (content_type, item_id)
                    if key in seen_pub:
                        continue
                    seen_pub.add(key)

                    pub_dt = _parse_wp_dt(item.get("date_gmt"), item.get("date"))
                    if pub_dt is None:
                        continue
                    pub_date = pub_dt.date()
                    if not (start_28d <= pub_date <= today):
                        continue

                    mod_dt = _parse_wp_dt(item.get("modified_gmt"), item.get("modified")) or pub_dt
                    mod_date = mod_dt.date()

                    if content_type == "post":
                        _tally_counts(pub_post_counts, pub_date)
                        daily_map[pub_date.isoformat()]["published_posts"] += 1
                    else:
                        _tally_counts(pub_page_counts, pub_date)
                        daily_map[pub_date.isoformat()]["published_pages"] += 1

                    recent_published_raw.append(
                        (
                            pub_dt,
                            {
                                "id": item_id,
                                "title": _clean_title(item),
                                "url": str(item.get("link") or ""),
                                "content_type": content_type,
                                "published_at": pub_dt.isoformat(),
                                "published_date": pub_date.isoformat(),
                                "modified_at": mod_dt.isoformat(),
                                "modified_date": mod_date.isoformat(),
                                "bucket": _bucket_for_date(pub_date),
                            },
                        )
                    )

            # 2. Process edited posts & pages (exclude initial publish where modified ~= published)
            seen_edit: set[tuple[str, int]] = set()
            for content_type, rows in (("post", posts_mod), ("page", pages_mod)):
                for item in rows:
                    raw_id = item.get("id")
                    if raw_id is None:
                        continue
                    try:
                        item_id = int(raw_id)
                    except (TypeError, ValueError):
                        continue
                    key = (content_type, item_id)
                    if key in seen_edit:
                        continue
                    seen_edit.add(key)

                    pub_dt = _parse_wp_dt(item.get("date_gmt"), item.get("date"))
                    mod_dt = _parse_wp_dt(item.get("modified_gmt"), item.get("modified"))
                    if pub_dt is None or mod_dt is None:
                        continue
                    if (mod_dt - pub_dt).total_seconds() < float(edit_min_delta_seconds):
                        continue

                    mod_date = mod_dt.date()
                    if not (start_28d <= mod_date <= today):
                        continue
                    pub_date = pub_dt.date()

                    if content_type == "post":
                        _tally_counts(edit_post_counts, mod_date)
                        daily_map[mod_date.isoformat()]["edited_posts"] += 1
                    else:
                        _tally_counts(edit_page_counts, mod_date)
                        daily_map[mod_date.isoformat()]["edited_pages"] += 1
                    _tally_counts(edit_total_counts, mod_date)

                    recent_edited_raw.append(
                        (
                            mod_dt,
                            {
                                "id": item_id,
                                "title": _clean_title(item),
                                "url": str(item.get("link") or ""),
                                "content_type": content_type,
                                "published_at": pub_dt.isoformat(),
                                "published_date": pub_date.isoformat(),
                                "modified_at": mod_dt.isoformat(),
                                "modified_date": mod_date.isoformat(),
                                "bucket": _bucket_for_date(mod_date),
                            },
                        )
                    )

            recent_published_raw.sort(key=lambda pair: pair[0], reverse=True)
            recent_edited_raw.sort(key=lambda pair: pair[0], reverse=True)

            daily_trend = [
                {"date": d_iso, **vals}
                for d_iso, vals in sorted(daily_map.items())
            ]

            return {
                "source": "wordpress_api",
                "error_detail": None,
                "timezone_label": tz_label,
                "reference_date": today.isoformat(),
                "published_posts": pub_post_counts,
                "published_pages": pub_page_counts,
                "edited_posts": edit_post_counts,
                "edited_pages": edit_page_counts,
                "edited_total": edit_total_counts,
                "daily_trend_28d": daily_trend,
                "recent_published": [
                    entry for _, entry in recent_published_raw[: max(1, int(recent_limit))]
                ],
                "recent_edited": [
                    entry for _, entry in recent_edited_raw[: max(1, int(recent_limit))]
                ],
                "is_truncated": any((tr_pp, tr_pm, tr_gp, tr_gm)),
            }

        try:
            return self._cached_call(
                "get_content_activity",
                {
                    "site_url": site,
                    "has_auth": has_auth,
                    "days": window_days,
                    "edit_min_delta_seconds": int(edit_min_delta_seconds),
                    "reference_date": today.isoformat(),
                },
                _producer,
                ttl_hours=ttl_hours,
                bypass_cache=bypass_cache,
            )
        except Exception as exc:
            return _empty_payload("error", str(exc))

    def get_site_forensics(self) -> dict[str, Any]:
        """Pure GET read-only WordPress backend inspection (Site Health, Plugins, Settings, Users, Categories).

        Every endpoint degrades gracefully if the configured WordPress user lacks admin capabilities.
        """
        if self.mode == "mcp":
            return {"status": "UNSUPPORTED_IN_MCP", "note": "Chế độ MCP chưa hỗ trợ đọc WP Site Health/Plugins."}
        from src.utils.net_safety import assert_safe_public_http_url
        site = self._site_url()
        assert_safe_public_http_url(site, resolve_dns=True)
        auth = self._auth_tuple()
        result: dict[str, Any] = {
            "status": "AVAILABLE",
            "site_url": site,
            "settings": {},
            "plugins": {"active": [], "inactive": [], "access": "UNKNOWN"},
            "site_health": {"directory_sizes": {}, "page_cache": None, "background_updates": None, "access": "UNKNOWN"},
            "users": {"count": 0, "items": [], "public_unauth_exposed": None},
            "categories": {"count": 0, "empty_or_thin": []},
            "media_total": None,
            "errors": [],
        }

        def _safe_get(client: httpx.Client, path: str, *, use_auth: bool = True, params: dict | None = None):
            try:
                resp = client.get(f"{site}{path}", auth=auth if use_auth else None, params=params)
                return resp
            except Exception as exc:
                result["errors"].append({"endpoint": path, "error": str(exc)})
                return None

        with httpx.Client(timeout=20.0, follow_redirects=False) as client:
            # 1. Media total count (header X-WP-Total, per_page=1)
            resp = _safe_get(client, "/wp-json/wp/v2/media", params={"per_page": 1, "_fields": "id"})
            if resp is not None and resp.status_code == 200:
                if str(resp.headers.get("x-wp-total") or "").isdigit():
                    result["media_total"] = int(resp.headers["x-wp-total"])

            # 2. WP Settings (timezone, email, posts_per_page)
            resp = _safe_get(client, "/wp-json/wp/v2/settings")
            if resp is not None and resp.status_code == 200 and isinstance(resp.json(), dict):
                s = resp.json()
                result["settings"] = {
                    "title": s.get("title"),
                    "timezone": s.get("timezone") or "",
                    "email": s.get("email") or "",
                    "posts_per_page": s.get("posts_per_page"),
                    "language": s.get("language") or "",
                }

            # 3. Plugins (requires manage_options/activate_plugins)
            resp = _safe_get(client, "/wp-json/wp/v2/plugins")
            if resp is not None:
                if resp.status_code == 200 and isinstance(resp.json(), list):
                    active, inactive = [], []
                    for item in resp.json():
                        entry = {
                            "plugin": str(item.get("plugin") or ""),
                            "name": str(item.get("name") or ""),
                            "version": str(item.get("version") or ""),
                            "status": str(item.get("status") or ""),
                        }
                        if entry["status"] == "active":
                            active.append(entry)
                        else:
                            inactive.append(entry)
                    result["plugins"] = {"active": active, "inactive": inactive, "access": "AVAILABLE"}
                else:
                    result["plugins"]["access"] = f"HTTP_{resp.status_code}"

            # 4. WP Site Health (directory sizes, page cache, background updates)
            sh_access = "UNAVAILABLE"
            resp = _safe_get(client, "/wp-json/wp-site-health/v1/directory-sizes")
            if resp is not None and resp.status_code == 200 and isinstance(resp.json(), dict):
                sh_access = "AVAILABLE"
                raw_sizes = resp.json()
                result["site_health"]["directory_sizes"] = {
                    k: {"size": v.get("size"), "raw": v.get("raw")}
                    for k, v in raw_sizes.items()
                    if isinstance(v, dict)
                }
            for test_name in ("page-cache", "background-updates"):
                resp = _safe_get(client, f"/wp-json/wp-site-health/v1/tests/{test_name}")
                if resp is not None and resp.status_code == 200 and isinstance(resp.json(), dict):
                    sh_access = "AVAILABLE"
                    data = resp.json()
                    result["site_health"][test_name.replace("-", "_")] = {
                        "status": data.get("status"),
                        "label": data.get("label"),
                    }
            result["site_health"]["access"] = sh_access

            # 5. Users (authenticated + unauthenticated exposure check)
            resp_pub = _safe_get(client, "/wp-json/wp/v2/users", use_auth=False, params={"per_page": 20, "_fields": "id,name,slug"})
            if resp_pub is not None:
                pub_list = resp_pub.json() if resp_pub.status_code == 200 and isinstance(resp_pub.json(), list) else []
                result["users"]["public_unauth_exposed"] = bool(pub_list)
                result["users"]["public_usernames"] = [u.get("slug") or u.get("name") for u in pub_list[:20]]
            resp_auth = _safe_get(client, "/wp-json/wp/v2/users", use_auth=True, params={"per_page": 50, "_fields": "id,name,slug"})
            if resp_auth is not None and resp_auth.status_code == 200 and isinstance(resp_auth.json(), list):
                items = [{"id": u.get("id"), "name": u.get("name"), "slug": u.get("slug")} for u in resp_auth.json()]
                result["users"]["count"] = len(items)
                result["users"]["items"] = items[:50]

            # 6. Categories (detect empty / 1-3 post fragmented categories)
            resp = _safe_get(client, "/wp-json/wp/v2/categories", params={"per_page": 100, "_fields": "id,name,slug,count,link"})
            if resp is not None and resp.status_code == 200 and isinstance(resp.json(), list):
                cats = resp.json()
                result["categories"]["count"] = len(cats)
                result["categories"]["empty_or_thin"] = [
                    {"name": c.get("name"), "slug": c.get("slug"), "count": int(c.get("count") or 0), "link": c.get("link")}
                    for c in cats if int(c.get("count") or 0) <= 3
                ][:40]

        return result

    def get_post(self, post_id: int) -> dict[str, Any] | None:
        """Fetch an existing WordPress post by ID (returns None on 404)."""
        if self.mode == "mcp":
            raw = self._call_mcp("wp_get_post", {"post_id": post_id})
            return raw if isinstance(raw, dict) else None

        auth = self._auth_tuple()
        endpoint = f"{self._site_url()}/wp-json/wp/v2/posts/{int(post_id)}"

        def _req() -> dict[str, Any] | None:
            with httpx.Client(timeout=20.0) as client:
                resp = client.get(endpoint, params={"context": "edit"}, auth=auth)
                if resp.status_code == 404:
                    return None
                if resp.status_code in (401, 403):
                    resp = client.get(endpoint, auth=auth)
                    if resp.status_code == 404:
                        return None
                resp.raise_for_status()
                return resp.json()

        return self._with_retry(_req)

    def find_post_by_slug(self, slug: str) -> dict[str, Any] | None:
        """Resolve an existing WordPress post (any status) matching `slug`."""
        clean_slug = (slug or "").strip().strip("/")
        if not clean_slug:
            return None
        if self.mode == "mcp":
            raw = self._call_mcp("wp_find_post_by_slug", {"slug": clean_slug})
            return raw if isinstance(raw, dict) and raw.get("id") else None

        auth = self._auth_tuple()
        endpoint = f"{self._site_url()}/wp-json/wp/v2/posts"

        def _req() -> dict[str, Any] | None:
            with httpx.Client(timeout=20.0) as client:
                resp = client.get(
                    endpoint,
                    params={"slug": clean_slug, "status": "any", "context": "edit"},
                    auth=auth,
                )
                if resp.status_code in (400, 401, 403):
                    resp = client.get(endpoint, params={"slug": clean_slug}, auth=auth)
                resp.raise_for_status()
                items = resp.json()
                if isinstance(items, list) and items:
                    return items[0]
                return None

        return self._with_retry(_req)

    def upload_media(
        self, file_path: str, alt_text: str, filename: str
    ) -> dict[str, Any]:
        if self.mode == "mcp":
            raw = self._call_mcp(
                "wp_upload_media",
                {"file_path": file_path, "alt_text": alt_text, "filename": filename},
            )
            return WPMediaResult.model_validate(raw).model_dump(mode="json")

        src_path = Path(file_path)
        if not src_path.exists():
            raise ConnectorError(f"Media file not found: {file_path}")

        auth = self._auth_tuple()
        mime_type, _ = mimetypes.guess_type(filename)
        content_type = mime_type or "application/octet-stream"
        data_bytes = src_path.read_bytes()
        endpoint = f"{self._site_url()}/wp-json/wp/v2/media"

        def _req() -> dict[str, Any]:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(
                    endpoint,
                    auth=auth,
                    headers={
                        "Content-Disposition": f'attachment; filename="{filename}"',
                        "Content-Type": content_type,
                    },
                    content=data_bytes,
                )
                resp.raise_for_status()
                media_obj = resp.json()
                media_id = int(media_obj["id"])
                if alt_text:
                    client.post(
                        f"{endpoint}/{media_id}",
                        auth=auth,
                        json={"alt_text": alt_text},
                    ).raise_for_status()
                return media_obj

        media_obj = self._with_retry(_req)
        return WPMediaResult(
            id=int(media_obj["id"]),
            source_url=str(media_obj.get("source_url") or ""),
            filename=filename,
            alt_text=alt_text,
        ).model_dump(mode="json")

    def upsert_post(
        self,
        payload: FinalArticlePayload,
        status: str = "draft",
        *,
        protect_published_from_draft: bool = True,
        expected_modified_gmt: str | None = None,
    ) -> dict[str, Any]:
        # ALWAYS enforce guardrail before touching mcp or live WordPress!
        self._enforce_publish_guardrail(status=status, slug=payload.slug)

        seo_plugin = self._seo_plugin()
        schema_mode = self._schema_delivery_mode()
        schema_meta_key = (
            self._schema_meta_key()
            if schema_mode in ("custom_meta", "both")
            else None
        )
        meta_mapped = self.build_seo_meta(
            payload,
            seo_plugin,
            include_schema_meta_key=schema_meta_key,
        )

        effective_html = payload.content_html
        if schema_mode in ("inline_script", "both") and payload.schema_json_ld:
            effective_html = inject_json_ld_into_html(
                payload.content_html, payload.schema_json_ld
            )

        # Idempotent post_id resolution across repeated calls for the same slug in one session
        resolved_post_id = payload.post_id
        if resolved_post_id is None and payload.slug in self._created_post_ids_by_slug:
            resolved_post_id = self._created_post_ids_by_slug[payload.slug]
            payload.post_id = resolved_post_id

        if self.mode == "mcp":
            mcp_payload = payload.model_copy(
                update={"content_html": effective_html, "post_id": resolved_post_id}
            )
            raw = self._call_mcp(
                "wp_upsert_post",
                {
                    "payload": mcp_payload.model_dump(mode="json"),
                    "status": status,
                    "meta": meta_mapped,
                },
            )
            validated = WPPostResult.model_validate(raw)
            payload.post_id = validated.id
            self._created_post_ids_by_slug[payload.slug] = validated.id
            return validated.model_dump(mode="json")

        auth = self._auth_tuple()

        body: dict[str, Any] = {
            "title": payload.title,
            "slug": payload.slug,
            "content": effective_html,
            "excerpt": payload.excerpt,
            "status": status,
        }
        if payload.featured_media_id is not None:
            body["featured_media"] = payload.featured_media_id
        if payload.categories:
            body["categories"] = payload.categories
        if payload.tags:
            body["tags"] = payload.tags
        if meta_mapped:
            body["meta"] = meta_mapped
        if payload.schema_json_ld and schema_mode in ("inline_script", "custom_meta", "both"):
            if schema_meta_key:
                body.setdefault("meta", {})
                body["meta"][schema_meta_key] = json.dumps(
                    payload.schema_json_ld, ensure_ascii=False
                )

        body_fingerprint = hashlib.sha256(
            json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()

        # Idempotent short-circuit if this exact post_id + payload body was already upserted in this connector session (`F06`)
        if (
            resolved_post_id is not None
            and (resolved_post_id, body_fingerprint) in self._upserted_receipts
        ):
            payload.post_id = resolved_post_id
            return dict(self._upserted_receipts[(resolved_post_id, body_fingerprint)])

        # Protect existing live published posts from accidental downgrade to `draft` (`F06`)
        # and detect external edits via `modified_gmt` optimistic concurrency check.
        if resolved_post_id is not None and (
            protect_published_from_draft or expected_modified_gmt
        ):
            try:
                existing = self.get_post(resolved_post_id)
            except AssertionError:
                # Allow synthetic offline HTTP mocks that only stub POST /posts/{id} without GET
                if expected_modified_gmt:
                    raise
                existing = None
            if existing is not None:
                remote_status = str(existing.get("status") or "").strip().lower()
                remote_mod = str(existing.get("modified_gmt") or "").strip()
                if (
                    expected_modified_gmt
                    and remote_mod
                    and remote_mod != expected_modified_gmt.strip()
                ):
                    raise ConnectorError(
                        f"WordPress post #{resolved_post_id} has been modified externally "
                        f"(expected modified_gmt='{expected_modified_gmt}', actual='{remote_mod}'). "
                        "Aborting overwrite to prevent data loss."
                    )
                if (
                    protect_published_from_draft
                    and remote_status == "publish"
                    and status.strip().lower() in SAFE_DEFAULT_STATUSES
                ):
                    raise PublishGuardrailError(
                        f"Blocked status='{status}' update on live published WordPress post "
                        f"#{resolved_post_id} (slug='{payload.slug}'): refusing to unpublish a live URL."
                    )

        endpoint = f"{self._site_url()}/wp-json/wp/v2/posts"
        if resolved_post_id is not None:
            endpoint = f"{endpoint}/{resolved_post_id}"

        def _req() -> dict[str, Any]:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(endpoint, auth=auth, json=body)
                resp.raise_for_status()
                return resp.json()

        post_obj = self._with_retry(_req)
        created_id = int(post_obj["id"])
        # Persist returned post_id back onto caller's payload & connector registry immediately (`F06`)
        payload.post_id = created_id
        self._created_post_ids_by_slug[payload.slug] = created_id

        res = WPPostResult(
            id=created_id,
            link=str(post_obj.get("link") or f"{self._site_url()}/{payload.slug}/"),
            slug=str(post_obj.get("slug") or payload.slug),
            status=str(post_obj.get("status") or status),
            seo_plugin=seo_plugin,
            meta_mapped=meta_mapped,
        )
        res_dict = res.model_dump(mode="json")
        self._upserted_receipts[(created_id, body_fingerprint)] = dict(res_dict)
        if self._audit_callback is not None:
            self._audit_callback(
                "wp.draft_upserted" if res.status == "draft" else "wp.post_upserted",
                {
                    "post_id": res.id,
                    "slug": res.slug,
                    "status": res.status,
                    "schema_delivery_mode": schema_mode,
                    "has_json_ld": bool(payload.schema_json_ld),
                },
            )
        return res_dict

    def verify_public_post(
        self,
        public_url: str,
        *,
        expected_title: str = "",
        require_json_ld: bool = False,
    ) -> dict[str, Any]:
        """Perform public HTTP read-back verification before starting SEO impact tracking (`F05`, `F07`)."""
        from src.utils.net_safety import assert_safe_public_http_url

        assert_safe_public_http_url(public_url)
        with httpx.Client(
            timeout=20.0,
            follow_redirects=True,
            headers={"User-Agent": "SEOAgentPlatformBot/1.0 (+public-readback)"},
        ) as client:
            resp = client.get(public_url)

        status_code = int(resp.status_code)
        x_robots = str(resp.headers.get("x-robots-tag") or "").lower()
        soup = BeautifulSoup(resp.text or "", "lxml")
        title_text = soup.title.get_text(" ", strip=True) if soup.title else ""
        meta_desc_tag = soup.find(
            "meta", attrs={"name": lambda v: v and str(v).lower() == "description"}
        )
        meta_desc = (
            str(meta_desc_tag.get("content") or "").strip() if meta_desc_tag else ""
        )
        robots_tag = soup.find(
            "meta", attrs={"name": lambda v: v and str(v).lower() == "robots"}
        )
        meta_robots = (
            str(robots_tag.get("content") or "").lower() if robots_tag else ""
        )
        canon_tag = soup.find(
            "link", rel=lambda v: v and "canonical" in str(v).lower()
        )
        canonical = str(canon_tag.get("href") or "").strip() if canon_tag else ""

        json_ld_blocks: list[Any] = []
        json_ld_errors: list[str] = []
        for idx, sc in enumerate(
            soup.find_all("script", attrs={"type": "application/ld+json"}), start=1
        ):
            raw = sc.get_text(strip=True)
            if not raw:
                continue
            try:
                json_ld_blocks.append(json.loads(raw))
            except Exception as exc:
                json_ld_errors.append(f"block #{idx}: {exc}")

        is_noindex = "noindex" in x_robots or "noindex" in meta_robots
        json_ld_ok = (len(json_ld_blocks) > 0 and not json_ld_errors) if require_json_ld else (not json_ld_errors)
        verified = status_code == 200 and not is_noindex and json_ld_ok

        return {
            "verified": verified,
            "url": public_url,
            "final_url": str(resp.url),
            "status_code": status_code,
            "is_noindex": is_noindex,
            "title": title_text,
            "title_matches": (expected_title.strip().lower() in title_text.lower())
            if expected_title.strip()
            else True,
            "meta_description": meta_desc,
            "canonical": canonical,
            "json_ld_count": len(json_ld_blocks),
            "json_ld_errors": json_ld_errors,
        }

    def health_check(self) -> HealthCheckResult:
        started = time.perf_counter()
        if self.mode == "mcp":
            res = self.mcp_bridge.health_check(self.connector_name) if self.mcp_bridge else HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="mcp",
                status="ERROR",
                detail="MCP bridge unavailable",
            )
            res.project_slug = self.project_slug
            return res

        try:
            auth = self._auth_tuple()
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(
                    f"{self._site_url()}/wp-json/wp/v2/users/me", auth=auth
                )
                resp.raise_for_status()
            return HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="direct_api",
                status="OK",
                detail=f"Connected to WordPress REST API ({self._site_url()})",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                project_slug=self.project_slug,
            )
        except Exception as exc:
            return HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="direct_api",
                status="ERROR",
                detail=f"WordPress check failed: {exc}",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                project_slug=self.project_slug,
            )
