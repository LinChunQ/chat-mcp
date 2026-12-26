"""WeChat (微信 3.x / 4.x) local chat decryption, browsing, analytics & WeFlow-style export.

Follows the ChatMCP platform layout:
  - Source modules: ``chatmcp/platforms/wechat/{decrypt.py, reader.py, exporter.py, manager.py}``
  - Runtime data:   ``<data_root>/platforms/wechat/``
  - Export output:  ``<data_root>/exports/wechat/``
  - MCP tools:      ``wechat_list_sessions``, ``wechat_get_messages``, ``wechat_search_messages``, ``wechat_get_stats``
"""

from ..base import PlatformSpec
from .decrypt import (
    decrypt_wechat_account,
    decrypt_wechat_dat_bytes,
    decrypt_wechat_dat_file,
    detect_wechat_accounts,
    detect_wechat_process,
    extract_wechat3_key,
    extract_wechat4_keys,
)
from .exporter import (
    build_session_csv,
    build_session_html,
    build_session_json,
    build_session_markdown,
    build_session_txt,
    build_session_zip,
    export_batch_bundle,
)
from .manager import WeChatManager
from .reader import WeChatReader

PLATFORM_SPEC = PlatformSpec(
    id="wechat",
    name="WeChat",
    display_name="微信",
    category="im",
    status="available",
    export_formats=("csv", "json", "html", "markdown", "txt", "zip"),
    mcp_tool_prefix="wechat_",
    description="微信（PC 3.x / 4.x）聊天记录本地解密（含 WAL 合并与图片 .dat 解码）、多格式导出（参考 WeFlow）与 MCP 接入",
)

__all__ = [
    "PLATFORM_SPEC",
    "WeChatManager",
    "WeChatReader",
    "detect_wechat_accounts",
    "detect_wechat_process",
    "extract_wechat3_key",
    "extract_wechat4_keys",
    "decrypt_wechat_account",
    "decrypt_wechat_dat_bytes",
    "decrypt_wechat_dat_file",
    "build_session_csv",
    "build_session_json",
    "build_session_html",
    "build_session_markdown",
    "build_session_txt",
    "build_session_zip",
    "export_batch_bundle",
]
