"""Lightweight Model Context Protocol (MCP) Client bridge for Shared Connectors."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any

from src.core.exceptions import ConnectorError
from src.models.common import HealthCheckResult


@dataclass
class MCPServerSpec:
    """Connection specification for an MCP server configured in `connectors.yaml`."""

    name: str
    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    url: str | None = None


class MCPBridge:
    """Thin wrapper around the official `mcp` Python SDK for calling MCP server tools."""

    def __init__(
        self,
        servers: dict[str, MCPServerSpec] | None = None,
    ) -> None:
        self.servers: dict[str, MCPServerSpec] = servers or {}

    def register_server(self, spec: MCPServerSpec) -> None:
        self.servers[spec.name] = spec

    async def call_tool_async(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> Any:
        args = arguments or {}
        spec = self.servers.get(server_name)
        if spec is None or not spec.command:
            raise ConnectorError(
                f"MCP server '{server_name}' is not configured with a runnable command."
            )

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=spec.command,
            args=spec.args,
            env=spec.env or None,
        )
        try:
            async with stdio_client(params) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.call_tool(tool_name, arguments=args)
                    return self._parse_tool_result(result)
        except Exception as exc:
            raise ConnectorError(
                f"MCP call failed ({server_name}.{tool_name}): {exc}"
            ) from exc

    def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> Any:
        """Synchronous convenience wrapper around `call_tool_async`."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.call_tool_async(server_name, tool_name, arguments))
        # Fallback if invoked inside an active event loop
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(
                asyncio.run, self.call_tool_async(server_name, tool_name, arguments)
            ).result()

    @staticmethod
    def _parse_tool_result(result: Any) -> Any:
        content = getattr(result, "content", None)
        if not content:
            return {}
        texts: list[str] = []
        for item in content:
            text = getattr(item, "text", None)
            if text is not None:
                texts.append(text)
        joined = "\n".join(texts).strip()
        if not joined:
            return {}
        try:
            return json.loads(joined)
        except json.JSONDecodeError:
            return {"raw_text": joined}

    def health_check(self, server_name: str) -> HealthCheckResult:
        started = time.perf_counter()
        spec = self.servers.get(server_name)
        if spec is None or not spec.command:
            return HealthCheckResult(
                component=server_name,
                category="connector",
                mode="mcp",
                status="ERROR",
                detail=f"MCP server '{server_name}' has no command configured",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            )

        return HealthCheckResult(
            component=server_name,
            category="connector",
            mode="mcp",
            status="OK",
            detail=f"MCP server configured: {spec.command} {' '.join(spec.args)}",
            latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
        )
