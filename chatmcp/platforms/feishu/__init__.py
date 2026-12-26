"""Feishu / Lark (飞书) platform package — reserved for upcoming integration.

When implementing Feishu support, follow the ChatMCP platform layout:
  - Source modules: ``chatmcp/platforms/feishu/{decrypt.py, reader.py, manager.py, exporter.py}``
  - Runtime data:   ``<data_root>/platforms/feishu/``
  - Export output:  ``<data_root>/exports/feishu/``
  - MCP tools:      ``feishu_list_sessions``, ``feishu_get_messages``, ``feishu_search_messages``
"""

from ..base import PlatformSpec

PLATFORM_SPEC = PlatformSpec(
    id="feishu",
    name="Feishu",
    display_name="飞书",
    category="im",
    status="planned",
    export_formats=("csv", "json", "zip"),
    mcp_tool_prefix="feishu_",
    description="飞书（Lark）聊天记录本地解密、导出与 MCP 接入（规划中）",
)

__all__ = ["PLATFORM_SPEC"]
