"""WeCom (企业微信) local database decryption, reader, and exporter."""

from ..base import PlatformSpec
from .exporter import build_session_csv, build_session_zip
from .reader import WeComReader

PLATFORM_SPEC = PlatformSpec(
    id="wecom",
    name="WeCom",
    display_name="企业微信",
    category="im",
    status="available",
    export_formats=("csv", "zip", "json"),
    mcp_tool_prefix="wecom_",
    description="企业微信本地数据库（wxSQLite3 AES-128-CBC + WAL）只读解密、浏览、导出与 MCP 接入",
)

__all__ = [
    "PLATFORM_SPEC",
    "WeComReader",
    "build_session_csv",
    "build_session_zip",
]
