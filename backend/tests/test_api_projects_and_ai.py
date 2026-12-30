"""Phase 6 FastAPI tests: Multi-Project CRUD, Isolation, Credential Masking, KB & Dual-AI Config."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from src.api.deps import build_container
from src.api.server import create_app


def test_google_ads_config_masking_isolation_and_live_test_endpoint(api_client):
    from unittest.mock import patch
    from src.clients.google_ads_client import GoogleAdsKeywordClient
    from src.models.common import HealthCheckResult

    client, container = api_client
    projects = []
    for slug in ("ads-alpha", "ads-beta"):
        response = client.post("/api/projects", json={
            "name": slug, "slug": slug, "domain": f"https://{slug}.vn", "language": "vi",
        })
        assert response.status_code == 201
        projects.append(response.json()["project"]["id"])
    project_a, project_b = projects
    path = f"/api/projects/{project_a}/connectors/dataforseo"
    secrets = {"google_ads_client_id": "private-client-id", "google_ads_client_secret": "private-client-secret",
               "google_ads_refresh_token": "private-refresh-token"}
    saved = client.put(path, json={"config": {
        "google_ads_enabled": True, "google_ads_customer_id": "1234567890",
    }, "credentials": secrets})
    assert saved.status_code == 200
    for secret in secrets.values():
        assert secret not in saved.text
        assert secret not in client.get(f"/api/projects/{project_a}").text
    b = container.connector_factory.create("dataforseo", project_slug_or_id=project_b).google_ads_client()
    assert not b.enabled and not b.credentials.get("google_ads_refresh_token")
    a = container.connector_factory.create("dataforseo", project_slug_or_id=project_a).google_ads_client()
    assert a.enabled and a.credentials["google_ads_refresh_token"] == secrets["google_ads_refresh_token"]

    def health(conn, location_code, lang):
        assert conn.project_id == project_a and lang == "vi"
        return HealthCheckResult(component="google_ads", category="connector", mode="direct_api",
            status="OK", detail="Keyword Planning connected")
    with patch.object(GoogleAdsKeywordClient, "health_check", autospec=True, side_effect=health):
        result = client.post(path + "/google-ads/test")
    assert result.status_code == 200 and result.json()["status"] == "OK"
    assert client.post("/api/projects/nonexistent/connectors/dataforseo/google-ads/test").status_code == 404
    # No network request is made for the disabled project B.
    assert client.post(f"/api/projects/{project_b}/connectors/dataforseo/google-ads/test").json()["status"] == "ERROR"
    # Config-only saves and CSV uploads preserve encrypted Google OAuth credentials.
    assert client.put(path, json={"config": {"google_ads_enabled": False}}).status_code == 200
    uploaded = client.post(path + "/upload-credentials", files={
        "file": ("keyword-planner.csv", b"Keyword,Avg. monthly searches\nclinic,100\n", "text/csv"),
    })
    assert uploaded.status_code == 200
    cfg = container.connector_factory.create("dataforseo", project_slug_or_id=project_a).google_ads_client()
    assert not cfg.enabled and cfg.credentials["google_ads_refresh_token"] == secrets["google_ads_refresh_token"]


@pytest.fixture()
def api_client(isolated_env):
    """Return a FastAPI TestClient wired to an isolated temporary workspace & SQLite DB."""
    settings, db, _service = isolated_env
    # Close fixture DB before container opens its own engine on the same temp sqlite file
    db.dispose()
    container = build_container(settings=settings)
    app = create_app(container=container)
    with TestClient(app) as client:
        yield client, container
    container.close()


def test_health_and_project_crud_with_strict_isolation_and_masking(api_client):
    client, container = api_client

    # Health check
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"
    assert r_health.json()["ai_mode"] == "live"

    # Create two isolated projects
    r_a = client.post(
        "/api/projects",
        json={
            "name": "Alpha Clinic",
            "slug": "alpha-clinic",
            "domain": "https://alpha-clinic.vn",
            "language": "vi",
            "country_code": "VN",
            "daily_budget_usd": 8.0,
            "business_description": "Phòng khám chuyên khoa tiêu hóa",
            "core_products_services": ["Nội soi dạ dày", "Khám tổng quát"],
            "negative_scope": ["Thẩm mỹ"],
            "competitor_domains": ["https://comp-a.vn"],
        },
    )
    assert r_a.status_code == 201, r_a.text
    proj_a = r_a.json()
    pid_a = proj_a["project"]["id"]
    assert proj_a["project"]["slug"] == "alpha-clinic"
    assert proj_a["source_context"]["project_id"] == pid_a
    assert "Nội soi dạ dày" in proj_a["source_context"]["core_products_services"]
    assert len(proj_a["connectors"]) == 6

    # Duplicate slug -> 409 Conflict
    r_dup = client.post(
        "/api/projects",
        json={"name": "Alpha Duplicate", "slug": "alpha-clinic", "domain": "https://dup.vn"},
    )
    assert r_dup.status_code == 409

    # Create second project
    r_b = client.post(
        "/api/projects",
        json={"name": "Beta Vespa", "slug": "beta-vespa", "domain": "https://beta-vespa.vn"},
    )
    assert r_b.status_code == 201
    pid_b = r_b.json()["project"]["id"]

    # Store secret WordPress credentials on project A -> MUST NEVER leak plaintext on GET
    secret_pw = "super-secret-wp-app-pass-9876"
    r_wp = client.put(
        f"/api/projects/{pid_a}/connectors/wordpress",
        json={
            "mode": "direct_api",
            "config": {"site_url": "https://alpha-clinic.vn", "seo_plugin": "rankmath"},
            "credentials": {"username": "alpha_admin", "app_password": secret_pw},
        },
    )
    assert r_wp.status_code == 200
    assert secret_pw not in r_wp.text
    assert r_wp.json()["credentials_masked"]["app_password"].startswith("su***")

    # Verify GET project A masks credentials and project B does not see project A's secrets
    r_get_a = client.get(f"/api/projects/{pid_a}")
    assert r_get_a.status_code == 200
    assert secret_pw not in r_get_a.text

    r_get_b = client.get(f"/api/projects/{pid_b}")
    assert r_get_b.status_code == 200
    wp_b = next(c for c in r_get_b.json()["connectors"] if c["connector_name"] == "wordpress")
    assert wp_b["credentials_masked"] == {}

    # Upload Service Account JSON for GSC -> stored isolated & masked
    sa_bytes = b'{"type": "service_account", "project_id": "alpha-gcp", "private_key": "SECRET_KEY_12345"}'
    r_sa = client.post(
        f"/api/projects/{pid_a}/connectors/gsc/upload-credentials",
        files={"file": ("gsc_sa.json", sa_bytes, "application/json")},
    )
    assert r_sa.status_code == 200
    assert "SECRET_KEY_12345" not in r_sa.text
    assert "credentials_path" in r_sa.json()["credentials_masked"]

    # Test Connection on unconfigured connector honestly returns ERROR (no mock pass)
    r_test = client.post(
        f"/api/projects/{pid_a}/test-connection", json={"connector_name": "dataforseo"}
    )
    assert r_test.status_code == 200
    assert r_test.json()["all_ok"] is False
    assert r_test.json()["results"][0]["status"] == "ERROR"

    # Update Brand Voice & Source Context via PUT
    r_upd = client.put(
        f"/api/projects/{pid_a}",
        json={
            "daily_budget_usd": 12.5,
            "brand_voice": {
                "tone_of_voice": "Y khoa chuẩn mực, dễ hiểu",
                "forbidden_phrases": ["chữa khỏi 100%"],
            },
        },
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["project"]["daily_budget_usd"] == 12.5
    assert r_upd.json()["brand_voice"]["forbidden_phrases"] == ["chữa khỏi 100%"]

    # Knowledge Base upload, list, isolation check & delete
    r_kb_up = client.post(
        f"/api/projects/{pid_a}/knowledge-base/upload",
        files={"file": ("bang_gia.md", "# Bảng giá\nNội soi: 1.500.000đ".encode("utf-8"), "text/markdown")},
    )
    assert r_kb_up.status_code == 201
    assert r_kb_up.json()["filename"] == "bang_gia.md"

    # Reject disallowed extension
    r_kb_bad = client.post(
        f"/api/projects/{pid_a}/knowledge-base/upload",
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
    )
    assert r_kb_bad.status_code == 400

    # Project B must NOT see Project A's Knowledge Base file
    r_kb_b = client.get(f"/api/projects/{pid_b}/knowledge-base")
    assert r_kb_b.status_code == 200
    assert all(f["filename"] != "bang_gia.md" for f in r_kb_b.json())

    # Delete KB file from Project A
    r_kb_del = client.delete(f"/api/projects/{pid_a}/knowledge-base/bang_gia.md")
    assert r_kb_del.status_code == 200
    assert r_kb_del.json()["deleted"] is True

    # Soft delete (default) -> archives project B
    r_soft = client.delete(f"/api/projects/{pid_b}")
    assert r_soft.status_code == 200
    assert r_soft.json()["action"] == "archived"
    active_ids = [p["id"] for p in client.get("/api/projects").json()]
    assert pid_b not in active_ids

    # Hard delete with WRONG confirm_domain -> 400
    r_bad_hard = client.delete(
        f"/api/projects/{pid_b}?hard=true&confirm_domain=wrong-domain.com"
    )
    assert r_bad_hard.status_code == 400

    # Hard delete with matching domain -> removes DB row & workspace folder
    ws_b = container.project_service.project_workspace_dir("beta-vespa")
    assert ws_b.exists()
    r_hard = client.delete(
        f"/api/projects/{pid_b}?hard=true&confirm_domain=beta-vespa.vn"
    )
    assert r_hard.status_code == 200
    assert r_hard.json()["action"] == "deleted"
    assert not ws_b.exists()


def test_ai_config_strict_dual_ai_policy_and_yaml_persistence(api_client):
    client, container = api_client

    r_get = client.get("/api/ai-config")
    assert r_get.status_code == 200
    cfg = r_get.json()
    assert len(cfg["tasks"]) == 11
    assert set(cfg["providers"].keys()) == {"gemini", "codex"}

    # STRICT DUAL-AI POLICY: Any 3rd-party provider MUST be rejected with HTTP 422
    r_forbidden = client.put(
        "/api/ai-config",
        json={
            "tasks": {
                "stage9_section_writer": {
                    "provider": "anthropic",
                    "model": "claude-3-7-sonnet",
                    "temperature": 0.4,
                }
            }
        },
    )
    assert r_forbidden.status_code == 422

    # Valid Dual-AI update persists directly into config/ai_routing.yaml (including provider defaults)
    r_put = client.put(
        "/api/ai-config",
        json={
            "default_fallback_enabled": False,
            "max_daily_usd_budget": 18.5,
            "providers": {
                "gemini": {
                    "default_model": "gemini-3.8-flash",
                    "fast_model": "gemini-3.5-flash-lite",
                    "embedding_model": "gemini-embedding-001",
                },
                "codex": {
                    "default_model": "gpt-5.4",
                    "fast_model": "gpt-5.4-mini",
                    "embedding_model": "text-embedding-3-small",
                },
            },
            "tasks": {
                "stage9_section_writer": {
                    "provider": "codex",
                    "model": "gpt-5.4",
                    "temperature": 0.3,
                },
                "stage20_qa_judge": {
                    "provider": "gemini",
                    "model": "gemini-3.8-flash",
                    "temperature": 0.0,
                },
            },
        },
    )
    assert r_put.status_code == 200
    updated = r_put.json()
    assert updated["default_fallback_enabled"] is False
    assert updated["max_daily_usd_budget"] == 18.5
    assert updated["providers"]["gemini"]["default_model"] == "gemini-3.8-flash"
    assert updated["providers"]["codex"]["default_model"] == "gpt-5.4"
    assert updated["tasks"]["stage9_section_writer"]["provider"] == "codex"
    assert updated["tasks"]["stage20_qa_judge"]["provider"] == "gemini"
    assert "gemini-embedding-001" in updated["available_embedding_models"]["gemini"]

    # Confirm YAML file on disk matches
    raw_yaml = yaml.safe_load(Path(container.ai_router.config_path).read_text(encoding="utf-8"))
    assert raw_yaml["default_fallback_enabled"] is False
    assert raw_yaml["providers"]["gemini"]["default_model"] == "gemini-3.8-flash"
    assert raw_yaml["providers"]["codex"]["default_model"] == "gpt-5.4"
    assert raw_yaml["tasks"]["stage9_section_writer"]["provider"] == "codex"
    assert raw_yaml["tasks"]["stage20_qa_judge"]["provider"] == "gemini"

    # Reject 3rd-party provider in providers update too
    r_bad_prov = client.put(
        "/api/ai-config",
        json={"providers": {"anthropic": {"default_model": "claude-3-7"}}},
    )
    assert r_bad_prov.status_code == 422

    # Discover models endpoint falls back gracefully to curated list when keys are unconfigured
    r_disc = client.post("/api/ai-config/discover-models", json={})
    assert r_disc.status_code == 200
    disc = r_disc.json()
    assert "gemini" in disc["available_models"]
    assert "codex" in disc["available_models"]
    assert "gemini-3.8-flash" in disc["available_models"]["gemini"]
    assert "gpt-5.4" in disc["available_models"]["codex"]


def test_ai_provider_credentials_encrypted_storage_and_strategy_status(
    api_client, monkeypatch: pytest.MonkeyPatch
):
    client, container = api_client
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    container.settings.gemini_api_key = ""
    container.settings.codex_api_key = ""
    container.ai_router.reload_credentials()

    # Initially unconfigured -> test-connection reports ERROR honestly
    r_test_empty = client.post("/api/ai-config/test-connection", json={})
    assert r_test_empty.status_code == 200
    assert r_test_empty.json()["all_ok"] is False
    assert len(r_test_empty.json()["results"]) == 2

    # Save Gemini & ChatGPT/Codex keys -> encrypted on disk, strictly masked in response, hot-reloaded
    secret_gemini = "AIzaSySuperSecretGeminiKey123456"
    secret_codex = "sk-proj-SuperSecretOpenAIKey987654"
    r_save = client.put(
        "/api/ai-config/credentials",
        json={
            "gemini_api_key": secret_gemini,
            "codex_api_key": secret_codex,
            "codex_base_url": "https://api.openai.com/v1",
        },
    )
    assert r_save.status_code == 200, r_save.text
    assert secret_gemini not in r_save.text
    assert secret_codex not in r_save.text
    st = r_save.json()["provider_status"]
    assert st["gemini"]["configured"] is True
    assert st["gemini"]["source"] == "saved"
    assert st["gemini"]["api_key_masked"] == "AI***56"
    assert st["codex"]["configured"] is True
    assert st["codex"]["source"] == "saved"
    assert st["codex"]["api_key_masked"] == "sk***54"
    assert st["codex"]["base_url"] == "https://api.openai.com/v1"

    # Encrypted file exists and does NOT contain plaintext keys
    enc_path = container.settings.ai_credentials_path
    assert enc_path.is_file()
    raw_enc = enc_path.read_text(encoding="utf-8")
    assert secret_gemini not in raw_enc
    assert secret_codex not in raw_enc

    # Clear saved keys cleanly
    r_clear = client.put(
        "/api/ai-config/credentials",
        json={"clear_gemini_key": True, "clear_codex_key": True, "clear_codex_base_url": True},
    )
    assert r_clear.status_code == 200
    assert r_clear.json()["provider_status"]["gemini"]["configured"] is False
    assert r_clear.json()["provider_status"]["codex"]["configured"] is False

    # Strategy status endpoint on fresh project
    r_proj = client.post(
        "/api/projects",
        json={"name": "Status Test", "slug": "status-test", "domain": "https://status-test.vn"},
    )
    assert r_proj.status_code == 201
    pid = r_proj.json()["project"]["id"]

    r_st = client.get(f"/api/projects/{pid}/strategy/status")
    assert r_st.status_code == 200, r_st.text
    body = r_st.json()
    assert body["has_run"] is False
    assert body["is_running"] is False
    assert body["status"] == "idle"
    assert body["next_suggested_stage"] == 1
    assert len(body["stages"]) == 6
    assert [s["stage"] for s in body["stages"]] == [1, 2, 3, 4, 5, 6]


def test_hard_delete_returns_409_when_workspace_is_locked(api_client, monkeypatch):
    client, container = api_client
    r = client.post(
        "/api/projects",
        json={"name": "Locked Site", "slug": "locked-site", "domain": "https://locked-site.vn"},
    )
    assert r.status_code == 201
    pid = r.json()["project"]["id"]
    ws = container.project_service.project_workspace_dir("locked-site")

    original_rename = Path.rename

    def _blocked_rename(self: Path, target: Path):
        if self == ws:
            raise PermissionError("file in use")
        return original_rename(self, target)

    monkeypatch.setattr(Path, "rename", _blocked_rename)

    r_del = client.delete(f"/api/projects/{pid}?hard=true&confirm_domain=locked-site.vn")
    assert r_del.status_code == 409
    assert "locked-site" in r_del.json()["detail"]

    # Project still exists in DB and on disk
    assert client.get(f"/api/projects/{pid}").status_code == 200
    assert ws.is_dir()
