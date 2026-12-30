"""Reuse complete independent judgments for unchanged windows, evidence and AI routing."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from pydantic import BaseModel, Field

from src.clients.ai_router import AIRouter
from src.models.ai import AIUsageRecord
from src.models.orchestrator import QAJudgeLLMResponse
from src.utils.exporters import read_json_artifact, write_json_artifact


class WindowJudgment(BaseModel):
    result: QAJudgeLLMResponse
    usage: AIUsageRecord


class WindowCheckpoint(BaseModel):
    project_id: str
    slug: str
    windows: dict[str, WindowJudgment] = Field(default_factory=dict)


class JudgeWindowCache:
    def __init__(self, path: Path, project_id: str, slug: str):
        self.path = path
        self.saved = WindowCheckpoint(project_id=project_id, slug=slug)
        self.reused = 0
        if path.is_file():
            try:
                loaded = read_json_artifact(WindowCheckpoint, path)
                if loaded.project_id == project_id and loaded.slug == slug:
                    self.saved = loaded
            except (OSError, ValueError):
                pass

    def call(self, ai_router, **kwargs):
        # Fake/test routers without a durable model identity do not reuse disk judgments.
        if not isinstance(ai_router, AIRouter):
            return ai_router.call_structured_with_usage(**kwargs)
        route = ai_router.resolve_task("stage20_qa_judge", project_id=kwargs["project_id"])
        if kwargs.get("writer_provider"):
            route = ai_router._independent_judge_config(route, kwargs["writer_provider"])
        signature = {
            "system": kwargs["system_prompt"],
            # Revision counters are provenance, not a change in a window's meaning/evidence.
            "user": re.sub(r"(?m)^- Job ID: .*?\| Vòng kiểm duyệt: rev\d+\s*$",
                           "- Kiểm duyệt nội dung", kwargs["user_prompt"]),
            "writer": kwargs.get("writer_provider"), "route": route.model_dump(mode="json"),
            "config": ai_router.config.model_dump(mode="json"), "mode": ai_router.mode,
            "schema": QAJudgeLLMResponse.model_json_schema(),
        }
        key = hashlib.sha256(json.dumps(signature, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if key in self.saved.windows:
            self.reused += 1
            record = self.saved.windows[key]
            return record.result.model_copy(deep=True), record.usage.model_copy(deep=True)
        result, usage = ai_router.call_structured_with_usage(**kwargs)
        self.saved.windows[key] = WindowJudgment(result=result, usage=usage)
        write_json_artifact(self.saved, self.path)
        return result, usage
