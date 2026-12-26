"""Gmail (Google Mail) platform package for ChatMCP."""

from ..base import PlatformSpec
from .manager import GMAIL_IMAP_HOST, GMAIL_IMAP_PORT, GmailManager, detect_system_proxy

PLATFORM_SPEC = PlatformSpec(
    id="gmail",
    name="Gmail",
    display_name="谷歌邮箱 (Gmail)",
    category="mail",
    status="available",
    export_formats=("eml", "csv", "json", "md", "batch"),
    mcp_tool_prefix="gmail_",
    description="Gmail 只读浏览、搜索、多格式导出与 MCP 接入（支持应用专用密码 IMAP4_SSL 与 Google OAuth 2.0 REST API，内置 HTTP/SOCKS5 代理）",
)

__all__ = [
    "PLATFORM_SPEC",
    "GMAIL_IMAP_HOST",
    "GMAIL_IMAP_PORT",
    "GmailManager",
    "detect_system_proxy",
]
