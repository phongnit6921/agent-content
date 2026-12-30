"""Tests for Shared Google OAuth 2.0 sync (Quota Monitor / ga4-gsc-mcp) in GSC, GA4 & API."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.api.server import create_app
from src.clients.ga4_client import GA4Connector
from src.clients.google_oauth import (
    get_shared_oauth_access_token,
    get_shared_oauth_status,
)
from src.clients.gsc_client import GSCConnector
from src.core.config import Settings


def _seed_oauth_dir(
    oauth_dir: Path,
    *,
    access_token: str = "ya29.valid-token",
    refresh_token: str = "1//valid-refresh",
    access_expires_in_sec: int = 3600,
    refresh_expires_in_sec: int = 5 * 86400,
) -> Path:
    oauth_dir.mkdir(parents=True, exist_ok=True)
    client_secret = {
        "installed": {
            "client_id": "123456.apps.googleusercontent.com",
            "client_secret": "GOCSPX-test-secret",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }
    (oauth_dir / "client_secret_test.json").write_text(
        json.dumps(client_secret), encoding="utf-8"
    )
    now = datetime.now(timezone.utc)
    token_payload = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "scope": "https://www.googleapis.com/auth/analytics.readonly https://www.googleapis.com/auth/webmasters.readonly",
        "token_type": "Bearer",
        "expiry_date": int((now + timedelta(seconds=access_expires_in_sec)).timestamp() * 1000),
        "updated_at": now.isoformat().replace("+00:00", "Z"),
        "refresh_token_issued_at": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        "refresh_token_expires_at": (now + timedelta(seconds=refresh_expires_in_sec)).isoformat().replace("+00:00", "Z"),
        "refresh_token_expires_in": 604800,
    }
    (oauth_dir / "token.json").write_text(json.dumps(token_payload), encoding="utf-8")
    return oauth_dir


def test_shared_oauth_status_and_cached_access_token(tmp_path: Path) -> None:
    oauth_dir = _seed_oauth_dir(tmp_path / "creds")
    st = get_shared_oauth_status(oauth_dir)
    assert st["ready"] is True
    assert st["state"] == "ok"
    assert st["has_client_secret"] is True
    assert st["has_refresh_token"] is True
    assert len(st["granted_scopes"]) == 2

    # Still valid -> returns existing access_token without refreshing
    tok = get_shared_oauth_access_token(oauth_dir)
    assert tok == "ya29.valid-token"


def test_shared_oauth_refreshes_expired_token_preserving_node_fields(tmp_path: Path) -> None:
    oauth_dir = _seed_oauth_dir(tmp_path / "creds", access_expires_in_sec=-120)

    class _FakeCreds:
        def __init__(self, **kwargs):
            self.token = kwargs.get("token")
            self.refresh_token = kwargs.get("refresh_token")
            self.expiry = None

        def refresh(self, _request):
            self.token = "ya29.fresh-token"
            self.expiry = datetime.now(timezone.utc) + timedelta(hours=1)

    with patch("google.oauth2.credentials.Credentials", _FakeCreds):
        tok = get_shared_oauth_access_token(oauth_dir)

    assert tok == "ya29.fresh-token"
    saved = json.loads((oauth_dir / "token.json").read_text(encoding="utf-8"))
    assert saved["access_token"] == "ya29.fresh-token"
    assert saved["refresh_token"] == "1//valid-refresh"
    assert saved["refresh_token_expires_in"] == 604800
    assert "refresh_token_expires_at" in saved
    assert isinstance(saved["expiry_date"], int)


def test_gsc_connector_shared_oauth_health_and_query(tmp_path: Path) -> None:
    oauth_dir = _seed_oauth_dir(tmp_path / "creds")
    conn = GSCConnector(
        mode="direct_api",
        cache_dir=tmp_path / "cache",
        project_id="proj_btec",
        project_slug="btec",
        config={
            "auth_type": "shared_oauth",
            "oauth_credentials_dir": str(oauth_dir),
            "site_url": "https://btec.fpt.edu.vn/",
        },
        credentials={},
    )

    with patch(
        "src.clients.gsc_client.list_shared_gsc_sites",
        return_value=[
            {"site_url": "https://btec.fpt.edu.vn/", "permission_level": "siteOwner"},
            {"site_url": "https://melbourne.fpt.edu.vn/", "permission_level": "siteFullUser"},
        ],
    ):
        hc = conn.health_check()
        assert hc.status == "OK"
        assert "Shared OAuth" in hc.detail
        assert "siteOwner" in hc.detail

    # Unmatched site should fail health_check cleanly
    conn.config["site_url"] = "https://not-in-account.vn/"
    with patch(
        "src.clients.gsc_client.list_shared_gsc_sites",
        return_value=[{"site_url": "https://btec.fpt.edu.vn/", "permission_level": "siteOwner"}],
    ):
        hc_err = conn.health_check()
        assert hc_err.status == "ERROR"


def test_ga4_connector_shared_oauth_health(tmp_path: Path) -> None:
    oauth_dir = _seed_oauth_dir(tmp_path / "creds")
    conn = GA4Connector(
        mode="direct_api",
        cache_dir=tmp_path / "cache",
        project_id="proj_mel",
        project_slug="melbourne",
        config={
            "auth_type": "shared_oauth",
            "oauth_credentials_dir": str(oauth_dir),
            "property_id": "370681224",
        },
        credentials={},
    )

    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_client = MagicMock()
    fake_client.__enter__.return_value.get.return_value = fake_resp

    with patch("src.clients.ga4_client.httpx.Client", return_value=fake_client):
        hc = conn.health_check()
        assert hc.status == "OK"
        assert "370681224" in hc.detail
        assert "Shared OAuth" in hc.detail


def test_api_shared_google_oauth_routes_and_connector_config(tmp_path: Path) -> None:
    import shutil

    oauth_dir = _seed_oauth_dir(tmp_path / "creds")
    real_config_dir = Path(__file__).resolve().parents[2] / "config"
    shutil.copytree(real_config_dir, tmp_path / "config")
    settings = Settings(
        repo_root=tmp_path,
        SHARED_GOOGLE_OAUTH_DIR=str(oauth_dir),
    )
    app = create_app(repo_root=tmp_path, settings=settings)

    with TestClient(app) as client:
        st_resp = client.get("/api/projects/shared-google-oauth/status")
        assert st_resp.status_code == 200
        st = st_resp.json()
        assert st["ready"] is True
        assert st["state"] == "ok"
        assert "access_token" not in st
        assert "refresh_token" not in st

        with (
            patch(
                "src.clients.google_oauth.list_shared_gsc_sites",
                return_value=[{"site_url": "https://melbourne.fpt.edu.vn/", "permission_level": "siteFullUser"}],
            ),
            patch(
                "src.clients.google_oauth.list_shared_ga4_properties",
                return_value=[
                    {
                        "property_id": "370681224",
                        "display_name": "melbourne.fpt.edu.vn - GA4",
                        "account_name": "Melbourne Polytechnic Việt Nam",
                    }
                ],
            ),
        ):
            res_resp = client.get("/api/projects/shared-google-oauth/resources")
            assert res_resp.status_code == 200
            payload = res_resp.json()
            assert len(payload["gsc_sites"]) == 1
            assert payload["gsc_sites"][0]["site_url"] == "https://melbourne.fpt.edu.vn/"
            assert len(payload["ga4_properties"]) == 1
            assert payload["ga4_properties"][0]["property_id"] == "370681224"

        # Create project & save shared_oauth connectors
        create_resp = client.post(
            "/api/projects",
            json={
                "name": "Melbourne",
                "slug": "melbourne",
                "domain": "https://melbourne.fpt.edu.vn",
            },
        )
        assert create_resp.status_code == 201
        pid = create_resp.json()["project"]["id"]

        gsc_up = client.put(
            f"/api/projects/{pid}/connectors/gsc",
            json={
                "mode": "direct_api",
                "config": {"auth_type": "shared_oauth", "site_url": "https://melbourne.fpt.edu.vn/"},
            },
        )
        assert gsc_up.status_code == 200
        assert gsc_up.json()["config"]["auth_type"] == "shared_oauth"

        ga4_up = client.put(
            f"/api/projects/{pid}/connectors/ga4",
            json={
                "mode": "direct_api",
                "config": {"auth_type": "shared_oauth", "property_id": "370681224"},
            },
        )
        assert ga4_up.status_code == 200
        assert ga4_up.json()["config"]["auth_type"] == "shared_oauth"

        projects_list = client.get("/api/projects").json()
        assert projects_list[0]["connectors_ok"] is True
