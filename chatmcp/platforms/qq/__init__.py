"""QQ (NTQQ) local database decryption, browsing, analytics & multi-format export.

Follows the ChatMCP platform layout:
  - Source modules: ``chatmcp/platforms/qq/{decrypt.py, reader.py, exporter.py, manager.py}``
  - Runtime data:   ``<data_root>/platforms/qq/``
  - Export output:  ``<data_root>/exports/qq/``
  - MCP tools:      ``qq_list_sessions``, ``qq_get_messages``, ``qq_search_messages``, ``qq_get_stats``
"""

from ..base import PlatformSpec
from .decrypt import (
    decrypt_ntqq_db,
    decrypt_qq_account,
    detect_qq_accounts,
    detect_qq_install,
    extract_ntqq_keys_from_memory,
    parse_ntqq_header,
    verify_ntqq_key,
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
from .manager import QQManager
from .reader import QQReader, parse_40800_blob

PLATFORM_SPEC = PlatformSpec(
    id="qq",
    name="QQ",
    display_name="QQ",
    category="im",
    status="available",
    export_formats=("csv", "json", "html", "markdown", "txt", "zip"),
    mcp_tool_prefix="qq_",
    description="QQ（NTQQ）本地数据库只读解密（去 1024B 头 + SQLCipher 4 + WAL）、40800 Protobuf 解析、多格式导出与 MCP 接入",
)

__all__ = [
    "PLATFORM_SPEC",
    "QQManager",
    "QQReader",
    "detect_qq_accounts",
    "detect_qq_install",
    "parse_ntqq_header",
    "verify_ntqq_key",
    "decrypt_ntqq_db",
    "decrypt_qq_account",
    "extract_ntqq_keys_from_memory",
    "parse_40800_blob",
    "build_session_csv",
    "build_session_json",
    "build_session_html",
    "build_session_markdown",
    "build_session_txt",
    "build_session_zip",
    "export_batch_bundle",
]
