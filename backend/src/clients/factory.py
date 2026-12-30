"""Project-isolated ConnectorFactory assembling all 6 Shared Connectors."""

from __future__ import annotations

from typing import Any

from src.clients.base import BaseConnector
from src.clients.dataforseo_client import DataForSEOConnector
from src.clients.ga4_client import GA4Connector
from src.clients.gsc_client import GSCConnector
from src.clients.mcp_bridge import MCPBridge, MCPServerSpec
from src.clients.notify_client import NotifyConnector
from src.clients.scraper_psi_client import ScraperAndPSIConnector
from src.clients.wordpress_client import WordPressConnector
from src.core.config import Settings
from src.core.project_service import ProjectService, load_connectors_file_config
from src.models.common import (
    ALLOWED_CONNECTORS,
    ConnectorMode,
    ConnectorName,
    HealthCheckResult,
)

CONNECTOR_CLASSES: dict[ConnectorName, type[BaseConnector]] = {
    "dataforseo": DataForSEOConnector,
    "gsc": GSCConnector,
    "ga4": GA4Connector,
    "wordpress": WordPressConnector,
    "scraper_psi": ScraperAndPSIConnector,
    "notify": NotifyConnector,
}


class ConnectorFactory:
    """Instantiates connectors strictly isolated to a given project's config & credentials."""

    def __init__(
        self,
        settings: Settings,
        project_service: ProjectService | None = None,
        mcp_bridge: MCPBridge | None = None,
    ) -> None:
        self.settings = settings
        self.project_service = project_service
        self.file_config = load_connectors_file_config(settings.connectors_config_path)
        self.mcp_bridge = mcp_bridge or self._build_default_mcp_bridge()

    def _build_default_mcp_bridge(self) -> MCPBridge:
        bridge = MCPBridge()
        for name, item in self.file_config.connectors.items():
            if item.mcp_server_command or item.mcp_server_url:
                bridge.register_server(
                    MCPServerSpec(
                        name=name,
                        command=item.mcp_server_command,
                        args=list(item.mcp_server_args),
                        url=item.mcp_server_url,
                    )
                )
        return bridge

    def _env_defaults(
        self, connector_name: ConnectorName, include_project_private_env: bool
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Build default config and credentials from `.env`.

        When running in project-scoped mode, private site credentials (WP/GSC/GA4)
        come from that project's encrypted DB record first to prevent cross-project leakage.
        """
        s = self.settings
        if connector_name == "dataforseo":
            cfg_defaults: dict[str, Any] = {}
            if s.keyword_csv_fallback_path:
                cfg_defaults["csv_fallback_path"] = s.keyword_csv_fallback_path
            return cfg_defaults, {
                "login": s.dataforseo_login,
                "password": s.dataforseo_password,
                "serper_api_key": s.serper_api_key,
            }
        if connector_name == "scraper_psi":
            return {}, {"psi_api_key": s.psi_api_key}
        if connector_name == "notify" and not include_project_private_env:
            return {"notify_provider": s.notify_provider}, {}
        if connector_name in ("gsc", "ga4") and not include_project_private_env:
            if s.shared_google_oauth_dir:
                return {"oauth_credentials_dir": s.shared_google_oauth_dir}, {}
            return {}, {}
        if not include_project_private_env:
            return {}, {}
        if connector_name == "gsc":
            gsc_cfg: dict[str, Any] = {"csv_fallback_path": s.gsc_csv_fallback_path}
            if s.shared_google_oauth_dir:
                gsc_cfg["oauth_credentials_dir"] = s.shared_google_oauth_dir
            return (
                gsc_cfg,
                {"credentials_path": s.gsc_credentials_path},
            )
        if connector_name == "ga4":
            ga4_cfg: dict[str, Any] = {
                "property_id": s.ga4_property_id,
                "csv_fallback_path": s.ga4_csv_fallback_path,
            }
            if s.shared_google_oauth_dir:
                ga4_cfg["oauth_credentials_dir"] = s.shared_google_oauth_dir
            return (
                ga4_cfg,
                {"credentials_path": s.ga4_credentials_path},
            )
        if connector_name == "wordpress":
            return (
                {"site_url": s.wp_site_url, "seo_plugin": s.wp_seo_plugin},
                {"username": s.wp_username, "app_password": s.wp_app_password},
            )
        if connector_name == "notify":
            return (
                {
                    "telegram_chat_id": s.telegram_chat_id,
                    "notify_provider": s.notify_provider,
                },
                {
                    "telegram_bot_token": s.telegram_bot_token,
                    "telegram_chat_id": s.telegram_chat_id,
                    "slack_webhook_url": s.slack_webhook_url,
                },
            )
        return {}, {}

    def create(
        self,
        connector_name: ConnectorName,
        project_slug_or_id: str | None = None,
        mode_override: ConnectorMode | None = None,
    ) -> BaseConnector:
        if connector_name not in CONNECTOR_CLASSES:
            raise ValueError(
                f"Unknown connector '{connector_name}'. Allowed: {ALLOWED_CONNECTORS}."
            )

        file_item = self.file_config.connectors.get(connector_name)
        mode: ConnectorMode = file_item.mode if file_item else "direct_api"
        cfg: dict[str, Any] = file_item.model_dump(exclude_none=True) if file_item else {}
        creds: dict[str, Any] = {}
        project_id: str | None = None
        project_slug: str | None = None
        allow_auto_publish_project = False

        if project_slug_or_id is not None and self.project_service is not None:
            project = self.project_service.get_project(project_slug_or_id)
            project_id = project.id
            project_slug = project.slug
            p_mode, p_cfg, p_creds, p_auto_pub = (
                self.project_service.get_connector_runtime_config(
                    project.id, connector_name
                )
            )
            mode = p_mode
            allow_auto_publish_project = p_auto_pub
            # Merge global non-private env defaults first, then strictly override with project DB values
            env_cfg, env_creds = self._env_defaults(
                connector_name, include_project_private_env=False
            )
            cfg.update(env_cfg)
            cfg.update({k: v for k, v in p_cfg.items() if v not in ("", None)})
            creds.update(env_creds)
            creds.update({k: v for k, v in p_creds.items() if v not in ("", None)})
        else:
            env_cfg, env_creds = self._env_defaults(
                connector_name, include_project_private_env=True
            )
            cfg.update(env_cfg)
            creds.update(env_creds)

        if mode_override is not None:
            mode = mode_override

        cls = CONNECTOR_CLASSES[connector_name]
        common_kwargs: dict[str, Any] = {
            "mode": mode,
            "cache_dir": self.settings.cache_dir,
            "cache_ttl_hours": float(cfg.get("cache_ttl_hours", 24.0)),
            "project_id": project_id,
            "project_slug": project_slug,
            "config": cfg,
            "credentials": creds,
            "mcp_bridge": self.mcp_bridge,
            "max_attempts": self.file_config.retry.max_attempts,
            "backoff_base_seconds": self.file_config.retry.backoff_base_seconds,
        }

        if connector_name == "wordpress":
            audit_cb = None
            if project_id and self.project_service is not None:
                ps = self.project_service
                pid = project_id

                def _audit(action: str, details: dict[str, Any]) -> None:
                    ps.record_audit_log(
                        project_id=pid,
                        actor="wordpress_connector",
                        action=action,
                        target_type="wordpress_post",
                        target_id=str(details.get("slug") or ""),
                        details=details,
                    )

                audit_cb = _audit

            common_kwargs["allow_auto_publish_env"] = (
                self.settings.allow_auto_publish_on_approve
            )
            common_kwargs["allow_auto_publish_project"] = allow_auto_publish_project
            common_kwargs["audit_callback"] = audit_cb

        return cls(**common_kwargs)

    def create_all(
        self, project_slug_or_id: str | None = None
    ) -> dict[ConnectorName, BaseConnector]:
        return {
            name: self.create(name, project_slug_or_id=project_slug_or_id)  # type: ignore[arg-type]
            for name in ALLOWED_CONNECTORS
        }

    def health_check_all(
        self, project_slug_or_id: str | None = None
    ) -> list[HealthCheckResult]:
        connectors = self.create_all(project_slug_or_id=project_slug_or_id)
        return [conn.health_check() for conn in connectors.values()]
