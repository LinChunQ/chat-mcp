"""DingTalk (钉钉) V2/V3 local database decryption, browsing, and export.

Adapted from E2ern1ty/dingwave-V3 (MIT License) using pycryptodomex (Cryptodome).
"""

from ..base import PlatformSpec
from .decrypt import (
    detect_dingtalk_accounts,
    detect_version,
    decrypt_dingtalk_db,
    generate_key,
    generate_key_v2,
    generate_key_v3,
    read_v3_salt,
)
from .manager import DingTalkManager
from .reader import DingTalkReader

PLATFORM_SPEC = PlatformSpec(
    id="dingtalk",
    name="DingTalk",
    display_name="钉钉",
    category="im",
    status="available",
    export_formats=("csv", "json", "zip"),
    mcp_tool_prefix="dingtalk_",
    description="钉钉 V2/V3 本地数据库只读解密、浏览、导出与 MCP 接入",
)

__all__ = [
    "PLATFORM_SPEC",
    "DingTalkManager",
    "DingTalkReader",
    "detect_dingtalk_accounts",
    "detect_version",
    "decrypt_dingtalk_db",
    "generate_key",
    "generate_key_v2",
    "generate_key_v3",
    "read_v3_salt",
]
