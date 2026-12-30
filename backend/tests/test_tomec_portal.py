"""Unit and end-to-end closed-loop tests for TOMEC Approval Portal (`hanhtomec.truongdx.id.vn`) & Google Drive integration."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from src.api.deps import build_container
from src.api.server import create_app
from src.clients.google_drive_client import (
    DriveUploadResult,
    GoogleDriveClient,
    build_drive_oauth_state,
    verify_drive_oauth_state,
)
from src.core.db_models import OrchestratorJobORM
from src.core.exceptions import ConnectorError
from src.core.tomec_portal_service import (
    build_hanh_revision_prompt,
    sync_live_publication_to_portal,
)
from src.models.article import (
    ArticleMetadata,
    FinalArticlePayload,
    KeywordCoverage,
    MediaAsset,
    PreQAReport,
    SchemaBundle,
)
from src.stages.content_common import (
    ARTIFACT_FINAL_PAYLOAD,
    ARTIFACT_HTML_EXPORT,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ARTICLES_SUBDIR,
    ASSETS_SUBDIR,
)
from src.utils.exporters import write_json_artifact


@pytest.fixture()
def portal_client(isolated_env):
    settings, db, _ = isolated_env
    db.dispose()
    container = build_container(settings=settings)
    with TestClient(create_app(container=container)) as client:
        yield client, container
    container.close()


def _create_sample_webp(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (640, 360), color=(24, 118, 210))
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=85)
    path.write_bytes(buf.getvalue())


def _seed_project_with_article(
    client: TestClient,
    container,
    *,
    slug: str = "tomec-test",
    job_id: str = "job_tomec_001",
    article_slug: str = "kham-suc-khoe-tong-quat",
    status_val: str = "MEDIA_APPROVED",
    internal_links_applied: bool = True,
    with_placeholder: bool = False,
):
    resp = client.post(
        "/api/projects",
        json={"name": f"Proj {slug}", "slug": slug, "domain": f"https://{slug}.vn"},
    )
    assert resp.status_code == 201
    pid = resp.json()["project"]["id"]
    ws = container.project_service.project_workspace_dir(slug)
    art_dir = ws / ARTICLES_SUBDIR / article_slug
    assets_dir = art_dir / ASSETS_SUBDIR
    _create_sample_webp(assets_dir / f"{article_slug}-hero.webp")
    _create_sample_webp(assets_dir / f"{article_slug}-fig1.webp")

    body_extra = " Chi phí [CẦN BỔ SUNG: giá gói khám]." if with_placeholder else ""
    md = (
        f"# Khám sức khỏe tổng quát tại TOMEC\n\n"
        f"Bài viết hướng dẫn chi tiết về [gói khám sức khỏe](https://{slug}.vn/goi-kham/).{body_extra}\n\n"
        f"## Quy trình thực hiện\n\n"
        f"![Ảnh đại diện](assets/{article_slug}-hero.webp)\n\n"
        f"Nội dung chuẩn y khoa đầy đủ chi tiết.\n\n"
        f"![Ảnh minh họa](assets/{article_slug}-fig1.webp)\n"
    )
    html = (
        f"<h1>Khám sức khỏe tổng quát tại TOMEC</h1>"
        f"<p>Bài viết hướng dẫn chi tiết về <a href=\"https://{slug}.vn/goi-kham/\">gói khám sức khỏe</a>.{body_extra}</p>"
        f"<h2>Quy trình thực hiện</h2>"
        f"<p><img src=\"assets/{article_slug}-hero.webp\" alt=\"Ảnh đại diện\" /></p>"
        f"<p>Nội dung chuẩn y khoa đầy đủ chi tiết.</p>"
        f"<p><img src=\"assets/{article_slug}-fig1.webp\" alt=\"Ảnh minh họa\" /></p>"
    )

    payload = FinalArticlePayload(
        project_id=pid,
        project_slug=slug,
        node_id="node_1",
        slug=article_slug,
        action_tag="NEW",
        target_url=f"https://{slug}.vn/{article_slug}/",
        metadata=ArticleMetadata(
            seo_title="Khám sức khỏe tổng quát tại TOMEC",
            meta_description="Hướng dẫn khám sức khỏe tổng quát định kỳ chuẩn y khoa.",
            url_slug=article_slug,
            focus_keyword="khám sức khỏe tổng quát",
        ),
        markdown_content=md,
        html_content=html,
        media_assets=[
            MediaAsset(
                asset_id="hero_01",
                image_type="HERO",
                placement_heading="Khám sức khỏe tổng quát tại TOMEC",
                seo_filename=f"{article_slug}-hero.webp",
                alt_text="Ảnh đại diện khám sức khỏe tổng quát",
                prompt_or_instruction="Ảnh đại diện khám sức khỏe tổng quát chuẩn TOMEC",
                local_path=f"assets/{article_slug}-hero.webp",
            ),
            MediaAsset(
                asset_id="illus_01",
                image_type="ILLUSTRATION",
                placement_heading="Quy trình thực hiện",
                seo_filename=f"{article_slug}-fig1.webp",
                alt_text="Quy trình khám sức khỏe",
                prompt_or_instruction="Ảnh minh họa quy trình khám sức khỏe",
                local_path=f"assets/{article_slug}-fig1.webp",
            ),
        ],
        schema_bundle=SchemaBundle(
            project_id=pid,
            project_slug=slug,
            node_id="node_1",
            slug=article_slug,
            metadata=ArticleMetadata(
                seo_title="Khám sức khỏe tổng quát tại TOMEC",
                meta_description="Hướng dẫn khám sức khỏe tổng quát định kỳ chuẩn y khoa.",
                url_slug=article_slug,
                focus_keyword="khám sức khỏe tổng quát",
            ),
            json_ld_schemas=[],
            schema_valid=True,
        ),
        pre_qa_report=PreQAReport(
            project_id=pid,
            project_slug=slug,
            node_id="node_1",
            slug=article_slug,
            passed=True,
            word_count=450,
            keyword_coverage=KeywordCoverage(),
            internal_links_injected=1,
        ),
    )

    (art_dir / ARTIFACT_OPTIMIZED_ARTICLE).write_text(md, encoding="utf-8")
    (art_dir / ARTIFACT_HTML_EXPORT).write_text(html, encoding="utf-8")
    write_json_artifact(payload, art_dir / ARTIFACT_FINAL_PAYLOAD)

    sys_job = container.project_service.create_job(pid, "orchestrator_lifecycle", status="completed")
    with container.db.session() as sess:
        sess.add(
            OrchestratorJobORM(
                job_id=job_id,
                project_id=pid,
                system_job_id=sys_job.id,
                source_type="ROADMAP_NEW",
                node_id="node_1",
                target_url=f"https://{slug}.vn/{article_slug}/",
                normalized_target_url=f"https://{slug}.vn/{article_slug}/",
                slug=article_slug,
                status=status_val,
                metadata_json=json.dumps(
                    {
                        "article_dir": str(art_dir),
                        "internal_links_applied": internal_links_applied,
                    }
                ),
            )
        )
    return pid, ws, job_id


def test_drive_oauth_state_roundtrip_and_tamper_guard():
    secret = "test-client-secret-123"
    state = build_drive_oauth_state("proj-abc", secret)
    assert verify_drive_oauth_state(state, secret) == "proj-abc"

    with pytest.raises(ConnectorError):
        verify_drive_oauth_state(state + "x", secret)

    with pytest.raises(ConnectorError):
        verify_drive_oauth_state(state, "wrong-secret")


def test_portal_config_isolation_and_secret_masking(portal_client):
    client, _container = portal_client
    r1 = client.post("/api/projects", json={"name": "Tomec", "slug": "tomec", "domain": "https://tomec.vn"})
    r2 = client.post("/api/projects", json={"name": "Btec", "slug": "btec", "domain": "https://btec.vn"})
    pid_tomec = r1.json()["project"]["id"]
    pid_btec = r2.json()["project"]["id"]

    upd = client.put(
        f"/api/projects/{pid_tomec}/tomec-portal/config",
        json={
            "enabled": True,
            "portal_base_url": "https://hanhtomec.truongdx.id.vn/",
            "default_writer": "Trường",
            "default_designer": "AI",
            "drive_folder_id_or_path": "Tomec 2026/SEO Agent",
            "agent_token": "super-secret-agent-token",
        },
    )
    assert upd.status_code == 200
    body = upd.json()
    assert body["enabled"] is True
    assert body["portal_base_url"] == "https://hanhtomec.truongdx.id.vn"
    assert body["has_agent_token"] is True
    assert body["agent_token_masked"] == "****"
    assert "super-secret-agent-token" not in json.dumps(body)

    # Other project stays completely isolated & disabled
    other = client.get(f"/api/projects/{pid_btec}/tomec-portal/config").json()
    assert other["enabled"] is False
    assert other["has_agent_token"] is False


def test_google_drive_client_multipart_upload_and_permissions(tmp_path):
    ws = tmp_path / "tomec"
    cred = ws / ".credentials"
    cred.mkdir(parents=True)
    (cred / "google_drive_token.json").write_text(
        json.dumps(
            {
                "access_token": "fake-access-token",
                "refresh_token": "fake-refresh-token",
                "expiry_date": int((time.time() + 3600) * 1000),
                "email": "truong@tomec.vn",
            }
        ),
        encoding="utf-8",
    )

    calls: list[tuple[str, str]] = []
    counter = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        url = str(request.url)
        if request.method == "GET" and "/drive/v3/files" in url:
            return httpx.Response(200, json={"files": []})
        if request.method == "POST" and "/permissions" in url:
            return httpx.Response(200, json={"id": "anyoneWithLink"})
        if request.method == "POST" and ("/drive/v3/files" in url or "/upload/drive/v3/files" in url):
            counter["n"] += 1
            fid = f"drive_id_{counter['n']}"
            return httpx.Response(
                200,
                json={"id": fid, "name": f"item_{counter['n']}", "webViewLink": f"https://drive.google.com/file/d/{fid}/view"},
            )
        return httpx.Response(404, json={"error": "not mocked"})

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    drive = GoogleDriveClient(ws, http_client=mock_http)
    res = drive.upload_article_package(
        root_folder_id_or_path="Tomec 2026/SEO Agent",
        code="B425",
        title="Khám sức khỏe tổng quát",
        review_round=1,
        docx_bytes=b"PK-fake-docx",
        pdf_bytes=b"%PDF-1.4 fake",
        hero_image=("hero.png", b"\x89PNG-fake", "image/png"),
        extra_images=[("fig1.jpg", b"\xff\xd8-fake", "image/jpeg")],
        doc_share_role="commenter",
    )

    assert res.doc_link == f"https://docs.google.com/document/d/{res.doc_id}/edit"
    assert res.pdf_link == f"https://drive.google.com/file/d/{res.pdf_id}/view"
    assert res.image_link == f"https://drive.google.com/file/d/{res.image_id}/view"
    assert len(res.extra_image_links) == 1
    assert any("/permissions" in u for _, u in calls)
    mock_http.close()


def test_closed_loop_push_feedback_revise_resubmit_and_mark_published(portal_client, monkeypatch):
    client, container = portal_client
    pid, ws, job_id = _seed_project_with_article(client, container)

    # Enable portal config with secret token
    assert (
        client.put(
            f"/api/projects/{pid}/tomec-portal/config",
            json={
                "enabled": True,
                "portal_base_url": "https://hanhtomec.truongdx.id.vn",
                "default_writer": "Trường",
                "default_designer": "AI",
                "drive_folder_id_or_path": "Tomec 2026/SEO Agent",
                "agent_token": "tok-123",
                "local_export_dir": str(ws / "local_mirror"),
            },
        ).status_code
        == 200
    )

    # Mock Google Drive upload & PDF export (avoid heavy headless browser in unit test)
    monkeypatch.setattr(
        "src.core.tomec_portal_service.export_article_to_pdf",
        lambda bundle, include_metadata=True: b"%PDF-1.4 mock pdf bytes",
    )
    upload_rounds: list[int] = []

    def fake_upload(self, **kwargs):
        upload_rounds.append(kwargs["review_round"])
        r = kwargs["review_round"]
        return DriveUploadResult(
            folder_id="fld_425",
            folder_link="https://drive.google.com/drive/folders/fld_425",
            doc_id=f"doc_425_v{r}",
            doc_link=f"https://docs.google.com/document/d/doc_425_v{r}/edit",
            pdf_id=f"pdf_425_v{r}",
            pdf_link=f"https://drive.google.com/file/d/pdf_425_v{r}/view",
            image_id=f"img_425_v{r}",
            image_link=f"https://drive.google.com/file/d/img_425_v{r}/view",
        )

    monkeypatch.setattr(GoogleDriveClient, "upload_article_package", fake_upload)

    # Stateful mock of tomec-seo-portal Worker API
    portal_state: dict[str, Any] = {
        "version": 10,
        "article": None,
    }

    def fake_portal_request(base_url, token, method, route, *, params=None, json_body=None, http_client=None):
        assert token == "tok-123"
        if route == "/api/agent/articles/reserve-code":
            if portal_state["article"] is not None:
                art = portal_state["article"]
                return {
                    "ok": True,
                    "existing": True,
                    "article_id": art["id"],
                    "code": art["code"],
                    "status": art["status"],
                    "review_round": art["review_round"],
                    "revision_count": art["revision_count"],
                }
            return {"ok": True, "existing": False, "code": "B425", "code_num": 425}

        if route == "/api/agent/articles/submit-hanh":
            portal_state["version"] += 1
            if portal_state["article"] is None:
                portal_state["article"] = {
                    "id": 901,
                    "code": json_body["code"],
                    "title": json_body["title"],
                    "writer": json_body["writer"],
                    "designer": json_body["designer"],
                    "doc_link": json_body["doc_link"],
                    "image_link": json_body["image_link"],
                    "pdf_link": json_body["pdf_link"],
                    "status": "WAIT_HANH",
                    "review_round": 1,
                    "revision_count": 0,
                    "hanh_feedback": "",
                    "hanh_fix_type": "",
                    "design_note": "",
                    "approved_at": "",
                    "web_link": "",
                    "published_date": "",
                    "external_job_id": json_body["external_job_id"],
                    "updated_at": "2026-12-28 17:00:00",
                }
            else:
                art = portal_state["article"]
                art["doc_link"] = json_body["doc_link"]
                art["image_link"] = json_body["image_link"]
                art["pdf_link"] = json_body["pdf_link"]
                art["status"] = "WAIT_HANH"
                art["review_round"] += 1
                art["updated_at"] = "2026-12-28 18:00:00"
            return {"ok": True, "article": portal_state["article"], "version": portal_state["version"]}

        if route == "/api/agent/articles/status":
            return {
                "ok": True,
                "unchanged": False,
                "version": portal_state["version"],
                "articles": [portal_state["article"]] if portal_state["article"] else [],
                "logs_by_article": {},
            }

        if route == "/api/agent/articles/901/mark-published":
            portal_state["version"] += 1
            art = portal_state["article"]
            art["status"] = "PUBLISHED"
            art["web_link"] = json_body["web_link"]
            art["published_date"] = "2026-12-28"
            return {"ok": True, "article": art, "version": portal_state["version"]}

        raise AssertionError(f"Unexpected portal call: {method} {route}")

    monkeypatch.setattr("src.core.tomec_portal_service._portal_request", fake_portal_request)

    # 1. Push Round 1 to Hạnh
    r_push1 = client.post(f"/api/approvals/{job_id}/push-tomec-portal", json={"note": "Gửi Hạnh duyệt lần 1"})
    assert r_push1.status_code == 200, r_push1.text
    d1 = r_push1.json()
    assert d1["resubmitted"] is False
    assert d1["portal"]["code"] == "B425"
    assert d1["portal"]["portal_status"] == "WAIT_HANH"
    assert d1["portal"]["review_round"] == 1
    assert upload_rounds == [1]
    assert (ws / "local_mirror").is_dir()

    # 2. Simulate Hạnh rejecting with content + image feedback on hanhtomec
    portal_state["version"] += 1
    portal_state["article"]["status"] = "WAIT_CONTENT_REVISE"
    portal_state["article"]["revision_count"] = 1
    portal_state["article"]["hanh_fix_type"] = "both"
    portal_state["article"]["hanh_feedback"] = "Bổ sung phần lưu ý nhịn ăn trước khi lấy máu."
    portal_state["article"]["design_note"] = "Đổi ảnh đại diện sáng hơn và rõ logo TOMEC."

    r_sync = client.post(f"/api/projects/{pid}/tomec-portal/sync", json={"force": True})
    assert r_sync.status_code == 200
    sync_body = r_sync.json()
    assert sync_body["changed_count"] == 1
    assert sync_body["counts"]["WAIT_CONTENT_REVISE"] == 1
    synced_portal = sync_body["items"][0]["portal"]
    assert "nhịn ăn" in synced_portal["hanh_feedback"]
    assert "logo TOMEC" in synced_portal["design_note"]

    prompt = build_hanh_revision_prompt(synced_portal)
    assert "B425" in prompt and "nhịn ăn" in prompt

    # 3. 1-click handle feedback -> manual_edit reopens content to AWAITING_APPROVAL
    r_fb = client.post(
        f"/api/approvals/{job_id}/handle-hanh-feedback",
        json={"action": "manual_edit"},
    )
    assert r_fb.status_code == 200, r_fb.text
    assert r_fb.json()["job"]["status"] == "AWAITING_APPROVAL"

    # Re-approve content -> media -> resubmit Round 2 reuses B425
    container.orchestrator.store.transition_status(job_id, "AWAITING_MEDIA", actor="tester")
    container.orchestrator.store.transition_status(job_id, "MEDIA_APPROVED", actor="tester")

    r_push2 = client.post(f"/api/approvals/{job_id}/push-tomec-portal", json={"note": "Đã sửa theo note Hạnh"})
    assert r_push2.status_code == 200, r_push2.text
    d2 = r_push2.json()
    assert d2["resubmitted"] is True
    assert d2["portal"]["code"] == "B425"
    assert d2["portal"]["review_round"] == 2
    assert d2["portal"]["portal_status"] == "WAIT_HANH"
    assert upload_rounds == [1, 2]

    # 4. Simulate Boss OK (`WAIT_SEO`) -> sync -> confirm live publication auto marks PUBLISHED on portal
    portal_state["version"] += 1
    portal_state["article"]["status"] = "WAIT_SEO"
    r_sync2 = client.post(f"/api/approvals/{job_id}/sync-tomec-portal")
    assert r_sync2.status_code == 200
    assert r_sync2.json()["items"][0]["portal"]["portal_status"] == "WAIT_SEO"

    job_now = container.orchestrator.store.get_job(job_id)
    pub_meta = sync_live_publication_to_portal(
        container,
        job_now,
        web_link="https://tomec.vn/kham-suc-khoe-tong-quat/",
        actor="tester",
    )
    assert pub_meta is not None
    assert pub_meta["portal_status"] == "PUBLISHED"
    assert pub_meta["web_link"] == "https://tomec.vn/kham-suc-khoe-tong-quat/"


def test_push_guardrails_block_missing_links_or_placeholders(portal_client):
    client, container = portal_client
    pid, _ws, job_no_links = _seed_project_with_article(
        client,
        container,
        slug="tomec-guard",
        job_id="job_guard_1",
        internal_links_applied=False,
    )
    client.put(
        f"/api/projects/{pid}/tomec-portal/config",
        json={"enabled": True, "agent_token": "tok-guard"},
    )
    res = client.post(f"/api/approvals/{job_no_links}/push-tomec-portal")
    assert res.status_code == 400
    assert "liên kết nội bộ" in res.json()["detail"].lower()

    pid2, _ws2, job_ph = _seed_project_with_article(
        client,
        container,
        slug="tomec-guard2",
        job_id="job_guard_2",
        with_placeholder=True,
    )
    client.put(
        f"/api/projects/{pid2}/tomec-portal/config",
        json={"enabled": True, "agent_token": "tok-guard"},
    )
    res2 = client.post(f"/api/approvals/{job_ph}/push-tomec-portal")
    assert res2.status_code == 400
    assert "cần bổ sung" in res2.json()["detail"].lower()
