"""Tests for WordPress content activity metrics (published & edited posts/pages) in Project Dashboard."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
import httpx

from src.api.deps import build_container
from src.api.server import create_app
from src.clients.wordpress_client import WordPressConnector
from src.models.project import ProjectConnectorUpsert, ProjectCreate


def _iso_gmt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def test_wp_get_content_activity_buckets_and_edit_filtering(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "src.utils.net_safety.assert_safe_public_http_url",
        lambda url, resolve_dns=True: url,
    )

    local_tz = datetime.now().astimezone().tzinfo or timezone.utc
    now_local = datetime.now(local_tz).replace(hour=12, minute=0, second=0, microsecond=0)
    today_dt = now_local
    yesterday_dt = now_local - timedelta(days=1)
    day_5_dt = now_local - timedelta(days=5)
    day_20_dt = now_local - timedelta(days=20)
    day_60_dt = now_local - timedelta(days=60)

    posts_published_fixture = [
        # Published today, NOT edited (modified = date + 10s -> excluded from edited)
        {
            "id": 101,
            "link": "https://example.edu.vn/bai-hom-nay/",
            "title": {"rendered": "Bài hôm nay &#8211; Chuẩn SEO"},
            "date_gmt": _iso_gmt(today_dt),
            "modified_gmt": _iso_gmt(today_dt + timedelta(seconds=10)),
            "type": "post",
        },
        # Published yesterday, edited today (+24h -> counts in published yesterday AND edited today)
        {
            "id": 102,
            "link": "https://example.edu.vn/bai-hom-qua/",
            "title": {"rendered": "Bài hôm qua &amp; cập nhật"},
            "date_gmt": _iso_gmt(yesterday_dt),
            "modified_gmt": _iso_gmt(today_dt),
            "type": "post",
        },
        # Published 5 days ago (in 7d)
        {
            "id": 103,
            "link": "https://example.edu.vn/bai-5-ngay/",
            "title": {"rendered": "Bài 5 ngày trước"},
            "date_gmt": _iso_gmt(day_5_dt),
            "modified_gmt": _iso_gmt(day_5_dt),
            "type": "post",
        },
        # Published 20 days ago (in 28d only)
        {
            "id": 104,
            "link": "https://example.edu.vn/bai-20-ngay/",
            "title": {"rendered": "Bài 20 ngày trước"},
            "date_gmt": _iso_gmt(day_20_dt),
            "modified_gmt": _iso_gmt(day_20_dt),
            "type": "post",
        },
        # Published 60 days ago (outside 28d -> ignored)
        {
            "id": 105,
            "link": "https://example.edu.vn/bai-cu/",
            "title": {"rendered": "Bài cũ 60 ngày"},
            "date_gmt": _iso_gmt(day_60_dt),
            "modified_gmt": _iso_gmt(day_60_dt),
            "type": "post",
        },
    ]

    posts_modified_fixture = [
        posts_published_fixture[0],  # same as publish -> must NOT count as edited
        posts_published_fixture[1],  # edited today -> counts in edited_posts today/7d/28d
        # Old post (60d ago) edited 5 days ago -> counts in edited_posts 7d/28d
        {
            "id": 201,
            "link": "https://example.edu.vn/bai-cu-sua-5-ngay/",
            "title": {"rendered": "Bài cũ sửa 5 ngày trước"},
            "date_gmt": _iso_gmt(day_60_dt),
            "modified_gmt": _iso_gmt(day_5_dt),
            "type": "post",
        },
    ]

    pages_published_fixture = [
        {
            "id": 301,
            "link": "https://example.edu.vn/trang-moi/",
            "title": {"rendered": "Trang tuyển sinh mới"},
            "date_gmt": _iso_gmt(today_dt),
            "modified_gmt": _iso_gmt(today_dt),
            "type": "page",
        }
    ]

    pages_modified_fixture = [
        pages_published_fixture[0],  # initial publish -> not edited
        # Old page edited yesterday -> counts in edited_pages yesterday/7d/28d
        {
            "id": 302,
            "link": "https://example.edu.vn/bang-gia/",
            "title": {"rendered": "Bảng giá dịch vụ"},
            "date_gmt": _iso_gmt(day_60_dt),
            "modified_gmt": _iso_gmt(yesterday_dt),
            "type": "page",
        },
        # Old page edited 20 days ago -> counts in edited_pages 28d
        {
            "id": 303,
            "link": "https://example.edu.vn/gioi-thieu/",
            "title": {"rendered": "Giới thiệu"},
            "date_gmt": _iso_gmt(day_60_dt),
            "modified_gmt": _iso_gmt(day_20_dt),
            "type": "page",
        },
    ]

    call_count = {"n": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        path = request.url.path
        params = dict(request.url.params)
        headers = {"X-WP-TotalPages": "1"}
        if path.endswith("/wp-json/wp/v2/posts"):
            if "modified_after" in params:
                return httpx.Response(200, json=posts_modified_fixture, headers=headers)
            return httpx.Response(200, json=posts_published_fixture, headers=headers)
        if path.endswith("/wp-json/wp/v2/pages"):
            if "modified_after" in params:
                return httpx.Response(200, json=pages_modified_fixture, headers=headers)
            return httpx.Response(200, json=pages_published_fixture, headers=headers)
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    real_client = httpx.Client

    def _patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        kwargs.pop("limits", None)
        return real_client(*args, **kwargs)

    monkeypatch.setattr("src.clients.wordpress_client.httpx.Client", _patched_client)

    wp = WordPressConnector(
        cache_dir=tmp_path / "cache",
        project_id="proj-1",
        project_slug="demo",
        config={"site_url": "https://example.edu.vn"},
        credentials={"username": "editor", "app_password": "secret"},
    )

    res = wp.get_content_activity()
    assert res["source"] == "wordpress_api"
    assert res["published_posts"] == {"today": 1, "yesterday": 1, "last_7d": 3, "last_28d": 4}
    assert res["published_pages"] == {"today": 1, "yesterday": 0, "last_7d": 1, "last_28d": 1}
    assert res["edited_posts"] == {"today": 1, "yesterday": 0, "last_7d": 2, "last_28d": 2}
    assert res["edited_pages"] == {"today": 0, "yesterday": 1, "last_7d": 1, "last_28d": 2}
    assert res["edited_total"] == {"today": 1, "yesterday": 1, "last_7d": 3, "last_28d": 4}

    # HTML entities decoded cleanly
    titles = {item["id"]: item["title"] for item in res["recent_published"]}
    assert titles[101] == "Bài hôm nay – Chuẩn SEO"
    assert titles[102] == "Bài hôm qua & cập nhật"

    # Initial publish (id=101, 301) must NOT appear in recent_edited
    edited_ids = {item["id"] for item in res["recent_edited"]}
    assert 101 not in edited_ids
    assert 301 not in edited_ids
    assert edited_ids == {102, 201, 302, 303}
    assert len(res["daily_trend_28d"]) == 28

    # Second call hits disk cache (no extra HTTP requests)
    calls_before = call_count["n"]
    res_cached = wp.get_content_activity()
    assert call_count["n"] == calls_before
    assert res_cached["published_posts"] == res["published_posts"]

    # bypass_cache=True triggers fresh HTTP calls
    wp.get_content_activity(bypass_cache=True)
    assert call_count["n"] > calls_before


def test_wp_get_content_activity_auth_required_and_not_configured(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "src.utils.net_safety.assert_safe_public_http_url",
        lambda url, resolve_dns=True: url,
    )

    # Not configured
    wp_empty = WordPressConnector(cache_dir=tmp_path / "c1", project_id="p0", config={})
    res_empty = wp_empty.get_content_activity()
    assert res_empty["source"] == "not_configured"

    # Auth required (401)
    transport = httpx.MockTransport(lambda req: httpx.Response(401, json={"code": "rest_unauthorized"}))
    real_client = httpx.Client

    def _patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        kwargs.pop("limits", None)
        return real_client(*args, **kwargs)

    monkeypatch.setattr("src.clients.wordpress_client.httpx.Client", _patched_client)

    wp_unauth = WordPressConnector(
        cache_dir=tmp_path / "c2",
        project_id="p1",
        config={"site_url": "https://locked.example.edu.vn"},
        credentials={},
    )
    res_401 = wp_unauth.get_content_activity()
    assert res_401["source"] == "auth_required"
    assert res_401["published_posts"]["last_28d"] == 0


def test_project_dashboard_endpoint_includes_content_activity(isolated_env, monkeypatch):
    settings, _db, service = isolated_env
    project = service.create_project(
        ProjectCreate(name="Demo Clinic", slug="demo-clinic", domain="https://demo-clinic.vn")
    )
    service.upsert_connector_config(
        project.id,
        "wordpress",
        ProjectConnectorUpsert(
            mode="direct_api",
            config={"site_url": "https://demo-clinic.vn"},
            credentials={"username": "admin", "app_password": "app-pw"},
        ),
    )

    monkeypatch.setattr(
        WordPressConnector,
        "get_content_activity",
        lambda self, **kwargs: {
            "source": "wordpress_api",
            "error_detail": None,
            "timezone_label": "UTC+7",
            "reference_date": "2026-12-28",
            "published_posts": {"today": 3, "yesterday": 2, "last_7d": 11, "last_28d": 42},
            "published_pages": {"today": 0, "yesterday": 1, "last_7d": 1, "last_28d": 2},
            "edited_posts": {"today": 4, "yesterday": 1, "last_7d": 15, "last_28d": 38},
            "edited_pages": {"today": 1, "yesterday": 0, "last_7d": 2, "last_28d": 6},
            "edited_total": {"today": 5, "yesterday": 1, "last_7d": 17, "last_28d": 44},
            "daily_trend_28d": [
                {
                    "date": "2026-12-28",
                    "published_posts": 3,
                    "published_pages": 0,
                    "edited_posts": 4,
                    "edited_pages": 1,
                }
            ],
            "recent_published": [
                {
                    "id": 99,
                    "title": "Bài kiểm thử mới",
                    "url": "https://demo-clinic.vn/bai-kiem-thu-moi/",
                    "content_type": "post",
                    "published_at": "2026-12-28T10:00:00+07:00",
                    "published_date": "2026-12-28",
                    "modified_at": "2026-12-28T10:00:00+07:00",
                    "modified_date": "2026-12-28",
                    "bucket": "today",
                }
            ],
            "recent_edited": [],
            "is_truncated": False,
        },
    )

    container = build_container(settings=settings)
    app = create_app(container=container)
    with TestClient(app) as client:
        resp = client.get(f"/api/dashboard/projects/{project.id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["data_sources"]["wordpress_source"] == "live_api"
        ca = body["content_activity"]
        assert ca["source"] == "wordpress_api"
        assert ca["published_posts"] == {"today": 3, "yesterday": 2, "last_7d": 11, "last_28d": 42}
        assert ca["edited_total"] == {"today": 5, "yesterday": 1, "last_7d": 17, "last_28d": 44}
        assert len(ca["recent_published"]) == 1
