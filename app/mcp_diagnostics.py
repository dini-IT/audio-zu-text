# SPDX-License-Identifier: AGPL-3.0-only
"""Minimal MCP transport diagnostics without credentials or user content."""
import logging
import time

logger = logging.getLogger(__name__)


class MCPRequestLogMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] not in {
            "/mcp", "/.well-known/oauth-protected-resource",
            "/.well-known/oauth-protected-resource/mcp",
        }:
            return await self.app(scope, receive, send)
        started = time.monotonic()
        status = 500

        async def observe(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, observe)
        finally:
            # Do not include headers, query strings, bodies, IPs, or identity.
            method = scope["method"] if scope["method"] in {"GET", "POST", "DELETE", "OPTIONS", "HEAD"} else "OTHER"
            logger.info("MCP HTTP %s %s status=%s duration_ms=%d", method, scope["path"],
                        status, (time.monotonic() - started) * 1000)
