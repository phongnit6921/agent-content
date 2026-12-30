"""Tests for Multi-Project CRUD, filesystem isolation, encryption, and DB constraints."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.core.db_models import (
    AuditLogORM,
    CostLogORM,
    ProjectAIRoutingORM,
    ProjectConnectorORM,
)
from src.core.exceptions import (
    ProjectAlreadyExistsError,
    ProjectDeleteError,
    ProjectNotFoundError,
)
from src.models.ai import AIUsageRecord
from src.models.project import ProjectConnectorUpsert, ProjectCreate, ProjectUpdate


def test_project_crud_and_filesystem_scaffolding(isolated_env) -> None:
    settings, _db, service = isolated_env

    created = service.create_project(
        ProjectCreate(
            name="TOMEC Clinic",
            slug="tomec-vn",
            domain="tomec.vn",
            daily_budget_usd=12.5,
        )
    )
    assert created.domain == "https://tomec.vn"
    assert created.slug == "tomec-vn"

    # Verify isolated workspace folders & starter YAML files
    ws = Path(created.workspace_path)
    assert ws == settings.projects_dir / "tomec-vn"
    for expected_dir in (
        "knowledge_base",
        "07_briefs",
        "08_articles",
        "09_monitoring",
        "10_qa_reports",
    ):
        assert (ws / expected_dir).is_dir()

    src_ctx = yaml.safe_load((ws / "source_context.yaml").read_text(encoding="utf-8"))
    assert src_ctx["project_id"] == created.id
    assert src_ctx["domain"] == "https://tomec.vn"
    assert (ws / "brand_voice.yaml").is_file()

    # Duplicate slug rejected
    with pytest.raises(ProjectAlreadyExistsError):
        service.create_project(
            ProjectCreate(name="Duplicate", slug="tomec-vn", domain="https://dup.vn")
        )

    # Update project
    updated = service.update_project(
        "tomec-vn", ProjectUpdate(name="TOMEC Clinic Updated", daily_budget_usd=20.0)
    )
    assert updated.name == "TOMEC Clinic Updated"
    assert updated.daily_budget_usd == 20.0

    # List projects
    projects = service.list_projects()
    assert len(projects) == 1
    assert projects[0].slug == "tomec-vn"


def test_multi_project_credential_isolation_and_encryption(
    isolated_env, two_projects
) -> None:
    _settings, db, service = isolated_env
    site_a, site_b = two_projects

    service.upsert_connector_config(
        slug_or_id=site_a.slug,
        connector_name="wordpress",
        payload=ProjectConnectorUpsert(
            mode="direct_api",
            config={"site_url": "https://alpha.example.com", "seo_plugin": "yoast"},
            credentials={
                "username": "alpha_admin",
                "app_password": "SUPER_SECRET_ALPHA_PASSWORD",
            },
        ),
    )

    # Confirm ciphertext at rest (plaintext password must NEVER appear in DB column)
    with db.session() as sess:
        row_a = sess.scalar(
            select(ProjectConnectorORM).where(
                ProjectConnectorORM.project_id == site_a.id,
                ProjectConnectorORM.connector_name == "wordpress",
            )
        )
        assert row_a is not None
        assert "SUPER_SECRET_ALPHA_PASSWORD" not in row_a.credentials_encrypted
        assert len(row_a.credentials_encrypted) > 20

    # Confirm runtime isolation: site-a gets its secrets, site-b gets zero leakage
    mode_a, cfg_a, creds_a, _ = service.get_connector_runtime_config(site_a.id, "wordpress")
    mode_b, cfg_b, creds_b, _ = service.get_connector_runtime_config(site_b.id, "wordpress")

    assert mode_a == "direct_api"
    assert cfg_a["seo_plugin"] == "yoast"
    assert creds_a["app_password"] == "SUPER_SECRET_ALPHA_PASSWORD"

    assert mode_b == "direct_api"
    assert cfg_b["site_url"] == "https://beta.example.com"
    assert creds_b == {}


def test_project_delete_cascades_cleanly_without_affecting_siblings(
    isolated_env, two_projects
) -> None:
    _settings, db, service = isolated_env
    site_a, site_b = two_projects

    service.record_cost_log(
        project_id=site_a.id,
        task_name="stage2_topical_map",
        usage=AIUsageRecord(
            provider="gemini",
            model="gemini-2.5-pro",
            tokens_in=100,
            tokens_out=50,
            estimated_usd=0.01,
        ),
    )
    service.record_cost_log(
        project_id=site_b.id,
        task_name="stage20_qa_judge",
        usage=AIUsageRecord(
            provider="codex",
            model="gpt-5-codex",
            tokens_in=200,
            tokens_out=80,
            estimated_usd=0.02,
        ),
    )

    service.delete_project(site_a.slug, remove_files=True)

    with pytest.raises(ProjectNotFoundError):
        service.get_project(site_a.slug)

    assert not Path(site_a.workspace_path).exists()
    assert Path(site_b.workspace_path).is_dir()

    with db.session() as sess:
        assert sess.scalars(select(ProjectConnectorORM).where(ProjectConnectorORM.project_id == site_a.id)).all() == []
        assert sess.scalars(select(CostLogORM).where(CostLogORM.project_id == site_a.id)).all() == []
        assert sess.scalars(select(AuditLogORM).where(AuditLogORM.project_id == site_a.id)).all() == []

        # Site B remains completely intact
        assert len(sess.scalars(select(ProjectConnectorORM).where(ProjectConnectorORM.project_id == site_b.id)).all()) == 6
        assert len(sess.scalars(select(CostLogORM).where(CostLogORM.project_id == site_b.id)).all()) == 1


def test_db_check_constraint_enforces_dual_ai_policy(isolated_env, two_projects) -> None:
    _settings, db, _service = isolated_env
    site_a, _ = two_projects

    with pytest.raises(IntegrityError):
        with db.session() as sess:
            sess.add(
                ProjectAIRoutingORM(
                    project_id=site_a.id,
                    task_name="stage9_section_writer",
                    provider="anthropic",
                    model="claude-3-7-sonnet",
                )
            )
            sess.flush()


def test_project_delete_handles_readonly_files_and_dirs(isolated_env, two_projects) -> None:
    _settings, _db, service = isolated_env
    site_a, _ = two_projects

    ws = Path(site_a.workspace_path)
    ro_dir = ws / "knowledge_base" / "readonly_sub"
    ro_dir.mkdir(parents=True, exist_ok=True)
    ro_file = ro_dir / "locked_attr.txt"
    ro_file.write_text("read only content", encoding="utf-8")

    os.chmod(ro_file, stat.S_IREAD)
    os.chmod(ro_dir, stat.S_IREAD)

    try:
        deleted_slug = service.delete_project(site_a.id, remove_files=True)
        assert deleted_slug == site_a.slug
        assert not ws.exists()
        with pytest.raises(ProjectNotFoundError):
            service.get_project(site_a.id)
    finally:
        # Ensure temp dir cleanup doesn't fail if assertion failed
        for target in (ro_file, ro_dir):
            if target.exists():
                os.chmod(target, stat.S_IWRITE | stat.S_IREAD)


def test_project_delete_preserves_db_when_workspace_is_locked(
    isolated_env, two_projects, monkeypatch
) -> None:
    _settings, _db, service = isolated_env
    site_a, _ = two_projects
    ws = Path(site_a.workspace_path)

    original_rename = Path.rename

    def _blocked_rename(self: Path, target: Path):
        if self == ws:
            raise PermissionError("Simulated locked file inside workspace")
        return original_rename(self, target)

    monkeypatch.setattr(Path, "rename", _blocked_rename)

    with pytest.raises(ProjectDeleteError):
        service.delete_project(site_a.id, remove_files=True)

    # Project record and workspace must remain completely intact (no split-brain)
    still_there = service.get_project(site_a.id)
    assert still_there.slug == site_a.slug
    assert ws.is_dir()
