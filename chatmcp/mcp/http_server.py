"""MCP Streamable HTTP (JSON-RPC 2.0) server backed by AIToolRegistry.

Compatible with WorkBuddy, Orca, Codex CLI, and any client supporting standard
MCP Streamable HTTP (protocol versions 2024-11-05, 2025-03-26, 2025-06-18).
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Optional

from flask import Response, request

from ..ai_tools import AIToolRegistry

logger = logging.getLogger("chatmcp.mcp")

SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2025-03-26"

SERVER_INFO = {
    "name": "chatspool",
    "version": "0.2.0",
}

SERVER_INSTRUCTIONS = (
    "ChatSpool — Local read-only MCP bridge to the user's multi-platform chats and emails "
    "(WeCom / 企业微信, WeChat / 微信, QQ / NTQQ, DingTalk / 钉钉, QQ Mail / IMAP, and Gmail; extensible for Feishu) "
    "for AI summarization and cross-platform search. "
    "Call comm_status first to inspect connected platforms and accounts, use comm_search_all to search "
    "across all platforms simultaneously, or call platform-specific wecom_* / wechat_* / qq_* / dingtalk_* / mail_* / gmail_* tools directly."
)


def _rpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _rpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class MCPHttpHandler:
    """Stateless/session-aware MCP Streamable HTTP JSON-RPC dispatcher."""

    def __init__(self, registry: AIToolRegistry):
        self.registry = registry

    def _handle_single(self, msg: Any) -> tuple[Optional[dict[str, Any]], Optional[str]]:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
            return _rpc_error(None, -32600, "Invalid JSON-RPC 2.0 request"), None

        method = str(msg.get("method", ""))
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        has_id = "id" in msg and msg["id"] is not None
        req_id = msg.get("id")

        # Notifications have no id and expect no JSON-RPC response body
        if not has_id or method.startswith("notifications/"):
            return None, None

        if method == "initialize":
            req_ver = str(params.get("protocolVersion") or "").strip()
            negotiated = (
                req_ver if req_ver in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
            )
            session_id = uuid.uuid4().hex
            return (
                _rpc_result(
                    req_id,
                    {
                        "protocolVersion": negotiated,
                        "capabilities": {
                            "tools": {"listChanged": False},
                        },
                        "serverInfo": SERVER_INFO,
                        "instructions": SERVER_INSTRUCTIONS,
                    },
                ),
                session_id,
            )

        if method == "ping":
            return _rpc_result(req_id, {}), None

        if method == "tools/list":
            return _rpc_result(req_id, {"tools": self.registry.list_tools()}), None

        if method == "tools/call":
            tool_name = str(params.get("name") or "").strip()
            arguments = params.get("arguments")
            if arguments is None:
                arguments = {}
            if not isinstance(arguments, dict):
                return _rpc_error(req_id, -32602, "Tool arguments must be an object"), None
            try:
                out = self.registry.call_tool(tool_name, arguments)
                text = json.dumps(out, ensure_ascii=False, indent=2, default=str)
                return (
                    _rpc_result(
                        req_id,
                        {
                            "content": [{"type": "text", "text": text}],
                            "isError": False,
                        },
                    ),
                    None,
                )
            except KeyError as exc:
                return _rpc_error(req_id, -32602, str(exc)), None
            except Exception as exc:
                logger.warning("MCP tool %s error: %s", tool_name, exc)
                return (
                    _rpc_result(
                        req_id,
                        {
                            "content": [{"type": "text", "text": f"调用失败：{exc}"}],
                            "isError": True,
                        },
                    ),
                    None,
                )

        if method == "resources/list":
            return _rpc_result(req_id, {"resources": []}), None

        if method == "resources/templates/list":
            return _rpc_result(req_id, {"resourceTemplates": []}), None

        if method == "prompts/list":
            return _rpc_result(req_id, {"prompts": []}), None

        return _rpc_error(req_id, -32601, f"Method not found: {method}"), None

    def handle_flask_request(self) -> Response:
        if request.method == "GET":
            return Response(
                "Method Not Allowed: use POST /mcp for JSON-RPC requests.",
                status=405,
                headers={"Allow": "POST, DELETE"},
            )
        if request.method == "DELETE":
            return Response("", status=204)

        payload = request.get_json(silent=True)
        if payload is None:
            body = json.dumps(_rpc_error(None, -32700, "Parse error: invalid JSON"), ensure_ascii=False)
            return Response(body, status=400, mimetype="application/json; charset=utf-8")

        new_session_id: Optional[str] = None
        if isinstance(payload, list):
            if not payload:
                body = json.dumps(_rpc_error(None, -32600, "Empty batch"), ensure_ascii=False)
                return Response(body, status=400, mimetype="application/json; charset=utf-8")
            responses = []
            for item in payload:
                resp_obj, sid = self._handle_single(item)
                if sid:
                    new_session_id = sid
                if resp_obj is not None:
                    responses.append(resp_obj)
            if not responses:
                return Response("", status=202)
            out_body = json.dumps(responses, ensure_ascii=False)
        else:
            resp_obj, sid = self._handle_single(payload)
            if sid:
                new_session_id = sid
            if resp_obj is None:
                return Response("", status=202)
            out_body = json.dumps(resp_obj, ensure_ascii=False)

        headers = {}
        session_hdr = new_session_id or request.headers.get("Mcp-Session-Id")
        if session_hdr:
            headers["Mcp-Session-Id"] = session_hdr
        return Response(
            out_body,
            status=200,
            mimetype="application/json; charset=utf-8",
            headers=headers,
        )
