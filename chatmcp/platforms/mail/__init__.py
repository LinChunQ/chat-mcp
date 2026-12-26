"""Mail clients (QQ Mail IMAP4_SSL and legacy Outlook Microsoft Graph)."""

from ..base import PlatformSpec
from .qqmail import IMAP_PRESETS, QQMailManager

PLATFORM_SPEC = PlatformSpec(
    id="mail",
    name="Mail",
    display_name="邮箱（QQ 邮箱 / IMAP）",
    category="mail",
    status="available",
    export_formats=("eml", "csv", "batch"),
    mcp_tool_prefix="mail_",
    description="QQ 邮箱 / 腾讯企业邮 / 自定义 IMAP（及 Outlook Graph）只读浏览、导出与 MCP 接入",
)

__all__ = ["PLATFORM_SPEC", "IMAP_PRESETS", "QQMailManager"]
