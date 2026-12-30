"""Module 2 WordPress CMS Adapter with NEW/REFRESH/MERGE contracts, Media Dedup, Backup & Schema Sync."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

from bs4 import BeautifulSoup

from src.clients.wordpress_client import WordPressConnector
from src.core.exceptions import PublishGuardrailError
from src.models.article import FinalArticlePayload
from src.utils.html_sanitizer import strip_production_media_placeholders_from_soup
from src.utils.text_norm import extract_url_slug

FORCED_DRAFT_STATUS = "draft"
CMS_LIVE_BACKUP_FILENAME = "00_cms_live_backup.json"
MERGE_REDIRECT_PLAN_FILENAME = "07_merge_redirect_plan.json"


class WordPressCMSAdapter:
    """High-level CMS adapter wrapping a project-isolated `WordPressConnector`."""

    def __init__(self, connector: WordPressConnector) -> None:
        self.connector = connector

    @staticmethod
    def _resolve_asset_file(local_path: str, base_dir: Path | None) -> Path | None:
        p = Path(local_path)
        if p.is_absolute():
            return p if p.is_file() else None
        if base_dir is not None:
            candidate = (base_dir / p).resolve()
            try:
                candidate.relative_to(base_dir.resolve())
            except ValueError:
                return None
            if candidate.is_file():
                return candidate
        return None

    @staticmethod
    def _is_unresolved_local_img_src(src: str) -> bool:
        norm = (src or "").strip().replace("\\", "/").lstrip("./").lower()
        return norm.startswith("assets/") or "/media/file/" in norm

    @staticmethod
    def _remove_orphan_img(img: Any) -> None:
        parent = img.parent
        if parent is not None and parent.name == "figure" and len(parent.find_all("img")) == 1:
            parent.decompose()
            return
        if parent is not None and parent.name == "p" and len(parent.find_all("img")) == 1:
            # Remove single-image paragraph (including optional italic caption generated with the image)
            img.decompose()
            non_caption_children = [
                c
                for c in parent.contents
                if (getattr(c, "name", None) not in ("em", "i", "br") and str(c).strip())
            ]
            if not non_caption_children:
                parent.decompose()
            return
        img.decompose()

    @classmethod
    def _rewrite_html_media_urls(
        cls,
        html_content: str,
        replacements: dict[str, tuple[str, str]],
    ) -> str:
        """Replace local `assets/*.webp` image sources with uploaded CMS URLs and strip any skipped/missing local images."""
        if not html_content:
            return html_content

        soup = BeautifulSoup(html_content, "lxml")
        strip_production_media_placeholders_from_soup(soup)
        for img in list(soup.find_all("img")):
            src = str(img.get("src") or "").strip()
            if not src:
                cls._remove_orphan_img(img)
                continue
            normalized = src.replace("\\", "/").lstrip("./")
            matched = False
            for key, (remote_url, alt_text) in replacements.items():
                if normalized == key or normalized.endswith(f"/{key}") or src == key:
                    img["src"] = remote_url
                    if not img.get("alt") and alt_text:
                        img["alt"] = alt_text
                    matched = True
                    break
            if not matched and cls._is_unresolved_local_img_src(src):
                cls._remove_orphan_img(img)

        body = soup.body
        if body is not None:
            return "".join(str(child) for child in body.contents)
        return str(soup)

    @staticmethod
    def _sync_hero_url_into_schema(payload: FinalArticlePayload) -> None:
        """Update JSON-LD `Article`/`BlogPosting` `image` field with real uploaded WordPress media URL (`B3`)."""
        hero_url: str | None = None
        for asset in payload.media_assets:
            if asset.image_type == "HERO" and asset.cms_media_url:
                hero_url = asset.cms_media_url
                break
        if hero_url is None:
            for asset in payload.media_assets:
                if asset.cms_media_url:
                    hero_url = asset.cms_media_url
                    break
        if not hero_url:
            return
        for schema_obj in payload.schema_bundle.json_ld_schemas:
            if isinstance(schema_obj, dict) and schema_obj.get("@type") in (
                "Article",
                "BlogPosting",
                "NewsArticle",
            ):
                schema_obj["image"] = hero_url

    def _upload_or_reuse_media_assets(
        self,
        updated: FinalArticlePayload,
        article_dir: Path | None,
    ) -> None:
        """Upload local `.webp` assets once and reuse `cms_media_id` when SHA-256 matches (`F06`)."""
        replacements: dict[str, tuple[str, str]] = {}

        for asset in updated.media_assets:
            if not asset.local_path:
                continue
            file_path = self._resolve_asset_file(asset.local_path, article_dir)
            if file_path is None:
                continue
            current_sha = hashlib.sha256(file_path.read_bytes()).hexdigest()
            if (
                asset.cms_media_id is not None
                and asset.cms_media_url
                and asset.file_sha256 == current_sha
            ):
                # Reuse already-uploaded WordPress attachment without duplicating media
                remote_url = asset.cms_media_url
            else:
                media_res = self.connector.upload_media(
                    file_path=str(file_path),
                    alt_text=asset.alt_text,
                    filename=asset.seo_filename,
                )
                asset.cms_media_id = int(media_res["id"])
                asset.cms_media_url = str(media_res["source_url"])
                asset.file_sha256 = current_sha
                remote_url = asset.cms_media_url

            rel_key = f"assets/{asset.seo_filename}"
            replacements[rel_key] = (remote_url, asset.alt_text)
            replacements[asset.local_path.replace("\\", "/").lstrip("./")] = (
                remote_url,
                asset.alt_text,
            )
            replacements[asset.seo_filename] = (remote_url, asset.alt_text)

        updated.html_content = self._rewrite_html_media_urls(
            updated.html_content, replacements
        )
        self._sync_hero_url_into_schema(updated)

    def _prepare_existing_post_contract(
        self,
        updated: FinalArticlePayload,
        article_dir: Path | None,
    ) -> dict[str, Any] | None:
        """Resolve existing WordPress post on REFRESH/MERGE and save pre-change backup (`F06`)."""
        existing: dict[str, Any] | None = None
        if updated.cms_post_id is not None:
            try:
                existing = self.connector.get_post(updated.cms_post_id)
            except Exception:
                existing = None
        elif updated.action_tag in ("REFRESH", "MERGE"):
            lookup_slug = (
                extract_url_slug(updated.target_url)
                or updated.metadata.url_slug
                or updated.slug
            )
            try:
                existing = self.connector.find_post_by_slug(lookup_slug)
            except Exception:
                existing = None

        if existing is not None and existing.get("id"):
            updated.cms_post_id = int(existing["id"])
            updated.cms_original_status = str(existing.get("status") or "")
            updated.cms_modified_gmt = str(existing.get("modified_gmt") or "") or None
            if article_dir is not None:
                article_dir.mkdir(parents=True, exist_ok=True)
                backup_path = article_dir / CMS_LIVE_BACKUP_FILENAME
                if not backup_path.is_file():
                    backup_path.write_text(
                        json.dumps(existing, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                    )

        if updated.action_tag == "MERGE" and article_dir is not None:
            article_dir.mkdir(parents=True, exist_ok=True)
            plan_path = article_dir / MERGE_REDIRECT_PLAN_FILENAME
            plan_data = {
                "action": "MERGE",
                "primary_target_url": updated.target_url,
                "primary_post_id": updated.cms_post_id,
                "requires_human_redirect_approval": True,
                "note": (
                    "Agent không tự ý xóa bài cũ hoặc sửa quy tắc 301 trên server. "
                    "Biên tập viên/Dev kiểm tra nội dung bài đích đã hợp nhất rồi cấu hình 301 thủ công."
                ),
            }
            plan_path.write_text(
                json.dumps(plan_data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        return existing

    def push_article(
        self,
        payload: FinalArticlePayload,
        *,
        article_dir: Path | None = None,
        publish_mode: Literal["draft", "publish"] = FORCED_DRAFT_STATUS,
        canonical_url: str | None = None,
    ) -> tuple[FinalArticlePayload, dict[str, Any]]:
        """Execute full NEW/REFRESH/MERGE contract safely for either `draft` or `publish`."""
        updated = payload.model_copy(deep=True)
        existing = self._prepare_existing_post_contract(updated, article_dir)
        self._upload_or_reuse_media_assets(updated, article_dir)

        wp_payload = updated.to_wp_payload(canonical_url=canonical_url)

        # Preserve existing taxonomy & featured image if new payload didn't specify replacements
        if existing is not None:
            if not wp_payload.categories and isinstance(existing.get("categories"), list):
                wp_payload.categories = [int(c) for c in existing["categories"] if str(c).isdigit()]
            if not wp_payload.tags and isinstance(existing.get("tags"), list):
                wp_payload.tags = [int(t) for t in existing["tags"] if str(t).isdigit()]
            if wp_payload.featured_media_id is None and existing.get("featured_media"):
                try:
                    fm = int(existing["featured_media"])
                    if fm > 0:
                        wp_payload.featured_media_id = fm
                except (TypeError, ValueError):
                    pass

        remote_is_live = (
            existing is not None
            and str(existing.get("status") or "").strip().lower() == "publish"
        )

        if publish_mode == FORCED_DRAFT_STATUS and remote_is_live:
            # NEVER unpublish a live post when pushing a draft revision (`F06`)!
            # Instead, create/update a separate companion draft post `{slug}-seo-draft` so the live URL stays online.
            base_slug = wp_payload.slug
            companion_slug = (
                base_slug
                if base_slug.endswith("-seo-draft")
                else f"{base_slug[:140]}-seo-draft"
            )
            companion_existing = None
            try:
                companion_existing = self.connector.find_post_by_slug(companion_slug)
            except Exception:
                companion_existing = None
            wp_payload.slug = companion_slug
            wp_payload.post_id = (
                int(companion_existing["id"])
                if companion_existing and companion_existing.get("id")
                else None
            )
            post_res = self.connector.upsert_post(
                wp_payload,
                status=FORCED_DRAFT_STATUS,
                protect_published_from_draft=True,
            )
        else:
            post_res = self.connector.upsert_post(
                wp_payload,
                status=publish_mode,
                protect_published_from_draft=(publish_mode == FORCED_DRAFT_STATUS),
                expected_modified_gmt=updated.cms_modified_gmt if remote_is_live else None,
            )

        post_id = int(post_res["id"])
        site_url = self.connector._site_url()
        if not (publish_mode == FORCED_DRAFT_STATUS and remote_is_live):
            updated.cms_post_id = post_id
        updated.cms_edit_url = f"{site_url}/wp-admin/post.php?post={post_id}&action=edit"
        updated.cms_status = str(post_res.get("status") or publish_mode)
        return updated, post_res

    def push_draft(
        self,
        payload: FinalArticlePayload,
        *,
        article_dir: Path | None = None,
        status: str = FORCED_DRAFT_STATUS,
        canonical_url: str | None = None,
    ) -> tuple[FinalArticlePayload, dict[str, Any]]:
        """Upload local media assets and upsert WordPress post strictly as `draft`."""
        if status.strip().lower() != FORCED_DRAFT_STATUS:
            raise PublishGuardrailError(
                f"Module 2 CMS Adapter strictly forbids status='{status}'. "
                "Draft-Only Guardrail enforces status='draft' (human approval required to publish)."
            )
        return self.push_article(
            payload,
            article_dir=article_dir,
            publish_mode=FORCED_DRAFT_STATUS,
            canonical_url=canonical_url,
        )
