"""Dual-AI Router Configuration endpoints (STRICTLY `gemini` & `codex` ONLY)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.api.deps import AppContainer, get_container, resolve_project
from src.api.schemas import (
    AICliLoginRequest,
    AICliLoginResponse,
    AIConfigResponse,
    AIConfigUpdateRequest,
    AICredentialsUpdateRequest,
    AIDiscoverModelsRequest,
    AIDiscoverModelsResponse,
    AIProviderCredentialStatus,
    AIProviderDiscoveredModels,
    AITestConnectionRequest,
    AITestConnectionResponse,
)
from src.clients.ai_router import save_ai_routing_config
from src.clients.image_client import GEMINI_IMAGE_MODELS, OPENAI_IMAGE_MODELS
from src.clients.providers.cli_utils import (
    ANTIGRAVITY_ACCOUNT_MODELS,
    CHATGPT_ACCOUNT_MODELS,
    launch_cli_login,
    list_agy_models,
    list_codex_account_models,
)
from src.clients.providers.codex_provider import CodexProvider
from src.clients.providers.gemini_provider import GeminiProvider
from src.models.ai import AITaskConfig
from src.models.project import ProjectUpdate

router = APIRouter(prefix="/api/ai-config", tags=["AI Router"])

# Curated Dual-AI chat/generation model catalog (strictly Google Gemini & OpenAI ChatGPT/Codex)
DUAL_AI_MODEL_CATALOG: dict[str, list[str]] = {
    "gemini": [
        "gemini-3.8-flash",
        "gemini-3.7-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-pro-preview",
        "gemini-3.1-flash-lite",
        "gemini-3-flash-preview",
        "gemini-4-neon",
        "gemini-4-carbon",
        "gemini-4-hydrogen",
        "gemini-4-argon",
        "gemini-4-helium",
        "gemini-flash-latest",
        "gemini-pro-latest",
    ],
    "codex": [
        "gpt-5.4",
        "gpt-5.4-mini",
        "gpt-5.4-nano",
        "gpt-5.4-pro",
        "gpt-5.5",
        "gpt-5.5-pro",
        "gpt-5.3-codex",
        "gpt-5.2",
        "gpt-5.1",
        "gpt-6.3-astra",
        "gpt-6.2-astra",
        "gpt-6.2-sol",
        "gpt-6-astra",
        "gpt-6-luna",
        "gpt-6-sol",
        "gpt-4.1",
        "gpt-4.1-mini",
        "gpt-4o",
        "gpt-4o-mini",
    ],
}

# Curated Dual-AI embedding model catalog
DUAL_AI_EMBEDDING_CATALOG: dict[str, list[str]] = {
    "gemini": [
        "gemini-embedding-001",
        "gemini-embedding-2",
    ],
    "codex": [
        "text-embedding-3-small",
        "text-embedding-3-large",
    ],
}

# In-memory cache of live-discovered models per provider (populated via /discover-models)
_LIVE_MODEL_CACHE: dict[str, dict[str, list[str]]] = {}


def _merge_unique(*lists: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for items in lists:
        for item in items:
            val = (item or "").strip()
            if val and val not in seen:
                seen.add(val)
                merged.append(val)
    return merged


def _default_chat_catalog_for_mode(container: AppContainer, prov: str) -> list[str]:
    inst = container.ai_router.providers.get(prov)
    if prov == "gemini" and isinstance(inst, GeminiProvider) and inst.auth_mode == "antigravity":
        return list(ANTIGRAVITY_ACCOUNT_MODELS)
    if prov == "codex" and isinstance(inst, CodexProvider) and inst.auth_mode == "chatgpt":
        return list_codex_account_models() or list(CHATGPT_ACCOUNT_MODELS)
    return list(DUAL_AI_MODEL_CATALOG[prov])


def _build_catalogs(container: AppContainer, effective_tasks: dict[str, AITaskConfig]) -> tuple[
    dict[str, list[str]],
    dict[str, list[str]],
    dict[str, str],
]:
    router_cfg = container.ai_router.config
    chat_catalog: dict[str, list[str]] = {}
    emb_catalog: dict[str, list[str]] = {}
    sources: dict[str, str] = {}

    for prov in ("gemini", "codex"):
        base_chat = _default_chat_catalog_for_mode(container, prov)
        live = _LIVE_MODEL_CACHE.get(prov)
        if live and (live.get("chat") or live.get("embedding")):
            sources[prov] = "live"
            chat_catalog[prov] = _merge_unique(live.get("chat", []), base_chat)
            emb_catalog[prov] = _merge_unique(
                live.get("embedding", []), DUAL_AI_EMBEDDING_CATALOG[prov]
            )
        else:
            sources[prov] = "curated"
            chat_catalog[prov] = list(base_chat)
            emb_catalog[prov] = list(DUAL_AI_EMBEDDING_CATALOG[prov])

        prov_cfg = router_cfg.providers.get(prov)
        if prov_cfg:
            for m in (prov_cfg.default_model, prov_cfg.fast_model):
                if m and m not in chat_catalog[prov]:
                    chat_catalog[prov].append(m)
            if prov_cfg.embedding_model and prov_cfg.embedding_model not in emb_catalog[prov]:
                emb_catalog[prov].append(prov_cfg.embedding_model)

    for task_name, task_cfg in effective_tasks.items():
        prov = task_cfg.provider
        if task_name == "embeddings":
            if prov in emb_catalog and task_cfg.model not in emb_catalog[prov]:
                emb_catalog[prov].append(task_cfg.model)
        else:
            if prov in chat_catalog and task_cfg.model not in chat_catalog[prov]:
                chat_catalog[prov].append(task_cfg.model)

    return chat_catalog, emb_catalog, sources


def _build_image_catalogs(
    container: AppContainer,
) -> tuple[dict[str, list[str]], dict[str, str]]:
    router_cfg = container.ai_router.config
    img_cfg = router_cfg.image_generation
    gemini_inst = container.ai_router.providers.get("gemini")
    is_agy = isinstance(gemini_inst, GeminiProvider) and gemini_inst.auth_mode == "antigravity"

    gemini_live_imgs = list((_LIVE_MODEL_CACHE.get("gemini") or {}).get("image") or [])
    openai_live_imgs = list((_LIVE_MODEL_CACHE.get("codex") or {}).get("image") or [])

    gemini_prefix = ["antigravity-nano-banana"] if is_agy else []
    gemini_models = _merge_unique(
        gemini_prefix,
        gemini_live_imgs,
        [img_cfg.gemini_model],
        list(GEMINI_IMAGE_MODELS),
    )
    openai_models = _merge_unique(
        openai_live_imgs,
        [img_cfg.openai_model],
        list(OPENAI_IMAGE_MODELS),
    )

    image_sources: dict[str, str] = {
        "gemini_imagen": "live" if gemini_live_imgs else "curated",
        "openai_dalle": "live" if openai_live_imgs else "curated",
    }
    return (
        {
            "gemini_imagen": gemini_models,
            "openai_dalle": openai_models,
        },
        image_sources,
    )


def _build_ai_config_response(
    container: AppContainer,
    project_id: str | None = None,
    *,
    check_accounts: bool = False,
    include_usage: bool = False,
) -> AIConfigResponse:
    router_cfg = container.ai_router.config
    resolved_pid: str | None = None
    overrides: dict[str, dict] = {}
    budget = container.settings.max_daily_usd_budget

    if project_id:
        proj = resolve_project(project_id, container)
        resolved_pid = proj.id
        overrides = container.project_service.get_project_ai_overrides(proj.id)
        budget = min(proj.daily_budget_usd, container.settings.max_daily_usd_budget)

    effective_tasks = container.ai_router.get_effective_tasks(project_id=resolved_pid)
    chat_catalog, emb_catalog, sources = _build_catalogs(container, effective_tasks)
    image_catalog, image_sources = _build_image_catalogs(container)

    raw_status = container.ai_router.get_provider_credential_status(
        check_accounts=check_accounts,
        include_usage=include_usage,
    )
    provider_status = {
        prov: AIProviderCredentialStatus.model_validate(info)
        for prov, info in raw_status.items()
    }

    return AIConfigResponse(
        default_mode=container.ai_router.mode,
        default_fallback_enabled=router_cfg.default_fallback_enabled,
        max_daily_usd_budget=round(float(budget), 2),
        providers=router_cfg.providers,
        provider_status=provider_status,
        tasks=effective_tasks,
        image_generation=router_cfg.image_generation,
        available_image_models=image_catalog,
        available_models=chat_catalog,
        available_embedding_models=emb_catalog,
        live_models_source=sources,  # type: ignore[arg-type]
        live_image_models_source=image_sources,  # type: ignore[arg-type]
        project_id=resolved_pid,
        project_overrides=overrides,
    )


@router.get("", response_model=AIConfigResponse)
def get_ai_config(
    project_id: str | None = Query(default=None),
    check_accounts: bool = Query(default=False),
    include_usage: bool = Query(default=False),
    container: AppContainer = Depends(get_container),
) -> AIConfigResponse:
    """Read Dual-AI routing config (`config/ai_routing.yaml` + optional project overrides)."""
    return _build_ai_config_response(
        container,
        project_id=project_id,
        check_accounts=check_accounts,
        include_usage=include_usage,
    )


@router.put("", response_model=AIConfigResponse)
def update_ai_config(
    payload: AIConfigUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> AIConfigResponse:
    """Update Dual-AI routing config (strictly `gemini` or `codex`) and persist to YAML/DB."""
    ai_router = container.ai_router
    resolved_pid: str | None = None
    if payload.project_id:
        resolved_pid = resolve_project(payload.project_id, container).id

    # Validate unknown task names up-front before writing anything
    for task_name in payload.tasks.keys():
        if task_name not in ai_router.config.tasks:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Unknown AI task '{task_name}'. "
                    f"Allowed tasks: {sorted(ai_router.config.tasks.keys())}."
                ),
            )

    yaml_changed = False
    if payload.default_fallback_enabled is not None:
        ai_router.config.default_fallback_enabled = payload.default_fallback_enabled
        yaml_changed = True

    if payload.providers:
        for prov_name, prov_update in payload.providers.items():
            if prov_name not in ai_router.config.providers:
                continue
            prov_cfg = ai_router.config.providers[prov_name]
            if prov_update.default_model is not None and prov_update.default_model.strip():
                prov_cfg.default_model = prov_update.default_model.strip()
                yaml_changed = True
            if prov_update.fast_model is not None and prov_update.fast_model.strip():
                prov_cfg.fast_model = prov_update.fast_model.strip()
                yaml_changed = True
            if prov_update.embedding_model is not None and prov_update.embedding_model.strip():
                prov_cfg.embedding_model = prov_update.embedding_model.strip()
                yaml_changed = True

    if payload.max_daily_usd_budget is not None:
        if resolved_pid is not None:
            container.project_service.update_project(
                resolved_pid,
                ProjectUpdate(daily_budget_usd=payload.max_daily_usd_budget),
                actor="api",
            )
            if payload.max_daily_usd_budget > container.settings.max_daily_usd_budget:
                container.settings.max_daily_usd_budget = payload.max_daily_usd_budget
        else:
            container.settings.max_daily_usd_budget = payload.max_daily_usd_budget

    for task_name, item in payload.tasks.items():
        if resolved_pid is not None:
            ai_router.update_task_config(
                task_name=task_name,
                provider=item.provider,
                model=item.model,
                temperature=item.temperature,
                project_slug_or_id=resolved_pid,
                save=False,
            )
        else:
            current = ai_router.config.tasks[task_name]
            ai_router.config.tasks[task_name] = AITaskConfig(
                provider=item.provider,
                model=item.model,
                temperature=(
                    item.temperature if item.temperature is not None else current.temperature
                ),
                note=item.note if item.note is not None else current.note,
            )
            yaml_changed = True

    if payload.image_generation is not None:
        img_cfg = ai_router.config.image_generation
        img_upd = payload.image_generation
        if img_upd.mode is not None:
            img_cfg.mode = img_upd.mode
            yaml_changed = True
        if img_upd.provider is not None:
            img_cfg.provider = img_upd.provider
            yaml_changed = True
        if img_upd.gemini_model is not None and img_upd.gemini_model.strip():
            img_cfg.gemini_model = img_upd.gemini_model.strip()
            yaml_changed = True
        if img_upd.openai_model is not None and img_upd.openai_model.strip():
            img_cfg.openai_model = img_upd.openai_model.strip()
            yaml_changed = True
        if img_upd.fallback_enabled is not None:
            img_cfg.fallback_enabled = img_upd.fallback_enabled
            yaml_changed = True
        if img_upd.max_width is not None:
            img_cfg.max_width = img_upd.max_width
            yaml_changed = True
        if img_upd.quality is not None:
            img_cfg.quality = img_upd.quality
            yaml_changed = True

    if yaml_changed:
        save_ai_routing_config(ai_router.config_path, ai_router.config)

    return _build_ai_config_response(container, project_id=resolved_pid)


def _sync_project_overrides_for_provider(
    container: AppContainer,
    *,
    provider: str,
    valid_models: set[str],
    default_model: str,
    fast_model: str,
) -> int:
    """Align per-project DB routing overrides whose model is incompatible with the new auth mode."""
    if not valid_models:
        return 0
    updated_count = 0
    projects = container.project_service.list_projects(include_archived=True)
    for proj in projects:
        overrides = container.project_service.get_project_ai_overrides(proj.id)
        for task_name, ov in overrides.items():
            if task_name == "embeddings" or ov.get("provider") != provider:
                continue
            current_model = str(ov.get("model") or "").strip()
            if current_model not in valid_models:
                new_model = fast_model if "classifier" in task_name else default_model
                container.project_service.set_project_ai_override(
                    slug_or_id=proj.id,
                    task_name=task_name,
                    provider=provider,
                    model=new_model,
                    temperature=ov.get("temperature"),
                    actor="ai_auth_sync",
                )
                updated_count += 1
    return updated_count


def _sync_models_for_auth_mode(
    container: AppContainer,
    *,
    gemini_auth_mode: str | None,
    codex_auth_mode: str | None,
) -> bool:
    """Align provider defaults, global tasks, and per-project overrides when switching auth mode."""
    ai_router = container.ai_router
    yaml_changed = False
    overrides_updated = 0

    if gemini_auth_mode == "antigravity":
        g_prov = ai_router.providers.get("gemini")
        cli_path = g_prov.cli_path if isinstance(g_prov, GeminiProvider) else ""
        try:
            avail = list_agy_models(cli_path) or list(ANTIGRAVITY_ACCOUNT_MODELS)
        except Exception:
            avail = list(ANTIGRAVITY_ACCOUNT_MODELS)
        default_m = (
            "gemini-4-neon-high"
            if "gemini-4-neon-high" in avail
            else (avail[0] if avail else "gemini-4-neon-high")
        )
        fast_m = (
            "gemini-4-hydrogen-medium"
            if "gemini-4-hydrogen-medium" in avail
            else (
                "gemini-4-hydrogen-low"
                if "gemini-4-hydrogen-low" in avail
                else default_m
            )
        )
        prov_cfg = ai_router.config.providers["gemini"]
        if prov_cfg.default_model not in avail:
            prov_cfg.default_model = default_m
            yaml_changed = True
        if prov_cfg.fast_model not in avail:
            prov_cfg.fast_model = fast_m
            yaml_changed = True
        for task_name, task_cfg in ai_router.config.tasks.items():
            if task_name == "embeddings" or task_cfg.provider != "gemini":
                continue
            if task_cfg.model not in avail:
                task_cfg.model = (
                    prov_cfg.fast_model if "classifier" in task_name else prov_cfg.default_model
                )
                yaml_changed = True
        overrides_updated += _sync_project_overrides_for_provider(
            container,
            provider="gemini",
            valid_models=set(avail),
            default_model=prov_cfg.default_model,
            fast_model=prov_cfg.fast_model,
        )
    elif gemini_auth_mode == "api_key":
        api_models = set(DUAL_AI_MODEL_CATALOG["gemini"])
        prov_cfg = ai_router.config.providers["gemini"]
        if prov_cfg.default_model not in api_models:
            prov_cfg.default_model = "gemini-3.8-flash"
            yaml_changed = True
        if prov_cfg.fast_model not in api_models:
            prov_cfg.fast_model = "gemini-3.8-flash"
            yaml_changed = True
        for task_name, task_cfg in ai_router.config.tasks.items():
            if task_name == "embeddings" or task_cfg.provider != "gemini":
                continue
            if task_cfg.model not in api_models:
                task_cfg.model = (
                    prov_cfg.fast_model if "classifier" in task_name else prov_cfg.default_model
                )
                yaml_changed = True
        overrides_updated += _sync_project_overrides_for_provider(
            container,
            provider="gemini",
            valid_models=api_models,
            default_model=prov_cfg.default_model,
            fast_model=prov_cfg.fast_model,
        )

    if codex_auth_mode == "chatgpt":
        avail = list_codex_account_models() or list(CHATGPT_ACCOUNT_MODELS)
        default_m = avail[0] if avail else "gpt-6.1-sol"
        fast_m = next(
            (m for m in avail if "luna" in m or "sol" in m),
            default_m,
        )
        prov_cfg = ai_router.config.providers["codex"]
        if prov_cfg.default_model not in avail:
            prov_cfg.default_model = default_m
            yaml_changed = True
        if prov_cfg.fast_model not in avail:
            prov_cfg.fast_model = fast_m
            yaml_changed = True
        for task_name, task_cfg in ai_router.config.tasks.items():
            if task_name == "embeddings" or task_cfg.provider != "codex":
                continue
            if task_cfg.model not in avail:
                task_cfg.model = (
                    prov_cfg.fast_model if "classifier" in task_name else prov_cfg.default_model
                )
                yaml_changed = True
        overrides_updated += _sync_project_overrides_for_provider(
            container,
            provider="codex",
            valid_models=set(avail),
            default_model=prov_cfg.default_model,
            fast_model=prov_cfg.fast_model,
        )
    elif codex_auth_mode == "api_key":
        api_models = set(DUAL_AI_MODEL_CATALOG["codex"])
        prov_cfg = ai_router.config.providers["codex"]
        if prov_cfg.default_model not in api_models:
            prov_cfg.default_model = "gpt-5.4"
            yaml_changed = True
        if prov_cfg.fast_model not in api_models:
            prov_cfg.fast_model = "gpt-5.4-mini"
            yaml_changed = True
        for task_name, task_cfg in ai_router.config.tasks.items():
            if task_name == "embeddings" or task_cfg.provider != "codex":
                continue
            if task_cfg.model not in api_models:
                task_cfg.model = (
                    prov_cfg.fast_model if "classifier" in task_name else prov_cfg.default_model
                )
                yaml_changed = True
        overrides_updated += _sync_project_overrides_for_provider(
            container,
            provider="codex",
            valid_models=api_models,
            default_model=prov_cfg.default_model,
            fast_model=prov_cfg.fast_model,
        )

    if yaml_changed:
        save_ai_routing_config(ai_router.config_path, ai_router.config)
    return yaml_changed or overrides_updated > 0


@router.put("/credentials", response_model=AIConfigResponse)
def update_ai_credentials(
    payload: AICredentialsUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> AIConfigResponse:
    """Save encrypted Gemini/Antigravity & ChatGPT/Codex credentials/auth modes and hot-reload."""
    container.ai_router.update_provider_credentials(
        gemini_api_key=payload.gemini_api_key,
        codex_api_key=payload.codex_api_key,
        codex_base_url=payload.codex_base_url,
        gemini_auth_mode=payload.gemini_auth_mode,
        codex_auth_mode=payload.codex_auth_mode,
        antigravity_cli_path=payload.antigravity_cli_path,
        codex_cli_path=payload.codex_cli_path,
        clear_gemini_key=payload.clear_gemini_key,
        clear_codex_key=payload.clear_codex_key,
        clear_codex_base_url=payload.clear_codex_base_url,
    )
    if (
        payload.gemini_api_key
        or payload.clear_gemini_key
        or payload.gemini_auth_mode is not None
        or payload.antigravity_cli_path is not None
    ):
        _LIVE_MODEL_CACHE.pop("gemini", None)
    if (
        payload.codex_api_key
        or payload.codex_base_url is not None
        or payload.clear_codex_key
        or payload.clear_codex_base_url
        or payload.codex_auth_mode is not None
        or payload.codex_cli_path is not None
    ):
        _LIVE_MODEL_CACHE.pop("codex", None)

    if payload.sync_recommended_models:
        _sync_models_for_auth_mode(
            container,
            gemini_auth_mode=payload.gemini_auth_mode,
            codex_auth_mode=payload.codex_auth_mode,
        )

    check_accts = (
        payload.gemini_auth_mode == "antigravity" or payload.codex_auth_mode == "chatgpt"
    )
    return _build_ai_config_response(
        container,
        check_accounts=check_accts,
        include_usage=(payload.gemini_auth_mode == "antigravity"),
    )


@router.post("/cli-login", response_model=AICliLoginResponse)
def trigger_cli_login(
    payload: AICliLoginRequest,
    container: AppContainer = Depends(get_container),
) -> AICliLoginResponse:
    """Start official browser OAuth login for Antigravity (`agy login`) or ChatGPT (`codex login`)."""
    prov_inst = container.ai_router.providers.get(payload.provider)
    cli_path = getattr(prov_inst, "cli_path", "") if prov_inst is not None else ""
    res = launch_cli_login(payload.provider, custom_path=cli_path)
    return AICliLoginResponse(
        provider=payload.provider,
        started=bool(res["started"]),
        command=str(res["command"]),
        message=str(res["message"]),
    )


@router.post("/test-connection", response_model=AITestConnectionResponse)
def test_ai_connection(
    payload: AITestConnectionRequest | None = None,
    container: AppContainer = Depends(get_container),
) -> AITestConnectionResponse:
    """Run live API health check for Gemini, ChatGPT/Codex, or both."""
    req = payload or AITestConnectionRequest()
    ai_router = container.ai_router
    ai_router.reload_credentials()

    targets = [req.provider] if req.provider else ["gemini", "codex"]
    results = [
        ai_router.providers[prov].health_check(
            ai_router.config.providers[prov].default_model
        )
        for prov in targets
    ]
    all_ok = all(r.status == "OK" for r in results)
    return AITestConnectionResponse(results=results, all_ok=all_ok)


@router.post("/discover-models", response_model=AIDiscoverModelsResponse)
def discover_ai_models(
    payload: AIDiscoverModelsRequest | None = None,
    container: AppContainer = Depends(get_container),
) -> AIDiscoverModelsResponse:
    """Fetch live available models from configured Gemini / OpenAI API keys."""
    req = payload or AIDiscoverModelsRequest()
    ai_router = container.ai_router
    ai_router.reload_credentials()

    targets = [req.provider] if req.provider else ["gemini", "codex"]
    discovered: dict[str, AIProviderDiscoveredModels] = {}

    for prov in targets:
        curated_img = list(GEMINI_IMAGE_MODELS if prov == "gemini" else OPENAI_IMAGE_MODELS)
        try:
            live_data = ai_router.providers[prov].list_models()
            chat_list = live_data.get("chat", [])
            emb_list = live_data.get("embedding", [])
            img_list = live_data.get("image", [])
            if chat_list or emb_list or img_list:
                _LIVE_MODEL_CACHE[prov] = {
                    "chat": chat_list,
                    "embedding": emb_list,
                    "image": img_list,
                }
                discovered[prov] = AIProviderDiscoveredModels(
                    provider=prov,  # type: ignore[arg-type]
                    chat=chat_list,
                    embedding=emb_list,
                    image=img_list,
                    source="live",
                    error=None,
                )
            else:
                fallback_chat = _default_chat_catalog_for_mode(container, prov)
                discovered[prov] = AIProviderDiscoveredModels(
                    provider=prov,  # type: ignore[arg-type]
                    chat=fallback_chat,
                    embedding=list(DUAL_AI_EMBEDDING_CATALOG[prov]),
                    image=curated_img,
                    source="curated",
                    error="API/CLI không trả về model nào; đang dùng danh sách mặc định.",
                )
        except Exception as exc:
            fallback_chat = _default_chat_catalog_for_mode(container, prov)
            discovered[prov] = AIProviderDiscoveredModels(
                provider=prov,  # type: ignore[arg-type]
                chat=fallback_chat,
                embedding=list(DUAL_AI_EMBEDDING_CATALOG[prov]),
                image=curated_img,
                source="curated",
                error=str(exc),
            )

    effective_tasks = ai_router.get_effective_tasks()
    chat_catalog, emb_catalog, _sources = _build_catalogs(container, effective_tasks)
    image_catalog, _img_sources = _build_image_catalogs(container)
    return AIDiscoverModelsResponse(
        providers=discovered,
        available_models=chat_catalog,
        available_embedding_models=emb_catalog,
        available_image_models=image_catalog,
    )
