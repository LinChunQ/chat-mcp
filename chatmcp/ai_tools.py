"""Unified AI-ready tool registry for ChatSpool (WeCom, WeChat, QQ, DingTalk, Mail, Gmail, and future platforms).

Provides clean, token-efficient JSON outputs shared by both:
  - MCP Streamable HTTP (`POST /mcp`)
  - HTTP REST API (`/api/v1/*` + `/api/v1/openapi.json`)
"""

from __future__ import annotations

import html as html_lib
import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from .platforms import list_platforms
from .platforms.wecom.crypto.key_extract import is_wxwork_running
from .platforms.wecom.reader import WeComReader

if TYPE_CHECKING:
    from .desktop_app import DesktopState


class _HTMLTextExtractor(HTMLParser):
    """Strip HTML tags, scripts, styles, and data URIs into clean readable text."""

    _SKIP_TAGS = {"script", "style", "head", "noscript", "svg"}
    _BLOCK_TAGS = {
        "p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
        "blockquote", "hr", "table", "section", "article", "header", "footer",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0:
            if t == "br":
                self._parts.append("\n")
            elif t == "li":
                self._parts.append("\n- ")
            elif t in self._BLOCK_TAGS:
                self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0 and t in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        raw = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.split("\n")]
        cleaned: list[str] = []
        blank_run = 0
        for line in lines:
            if not line:
                blank_run += 1
                if blank_run <= 1 and cleaned:
                    cleaned.append("")
            else:
                blank_run = 0
                cleaned.append(line)
        return "\n".join(cleaned).strip()


def html_to_clean_text(html_content: str) -> str:
    """Convert Outlook HTML email body to compact, LLM-friendly plain text."""
    if not html_content:
        return ""
    # Strip embedded data: URIs before parsing to keep parser fast
    compact = re.sub(r"data:[a-zA-Z0-9/+.-]+;base64,[A-Za-z0-9+/=\s]+", "[inline-image]", html_content)
    parser = _HTMLTextExtractor()
    try:
        parser.feed(compact)
        parser.close()
        return parser.get_text()
    except Exception:
        text = re.sub(r"<[^>]+>", " ", compact)
        return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def parse_timestamp(val: Any) -> Optional[int]:
    """Parse Unix seconds (int/float/numeric str) or ISO-8601 date/datetime into Unix seconds."""
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        v = int(val)
        return v // 1000 if v > 10**12 else v
    s = str(val).strip()
    if not s:
        return None
    if s.isdigit():
        v = int(s)
        return v // 1000 if v > 10**12 else v
    try:
        iso = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        return int(dt.timestamp())
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return int(datetime.strptime(s, fmt).timestamp())
            except ValueError:
                continue
    return None


def _fmt_unix(ts: Any) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


def _iso_to_unix(iso_str: str) -> int:
    if not iso_str:
        return 0
    try:
        return int(datetime.fromisoformat(iso_str.replace("Z", "+00:00")).timestamp())
    except Exception:
        return 0


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "comm_status",
        "description": "查看本地企业微信账号、钉钉账号（含解密状态）以及已连接的 QQ 邮箱列表。首次调用工具前建议先调用此接口了解可用账号。",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "wecom_sync",
        "description": "立即刷新并解密企业微信最新本地聊天记录（自动按 SQLite WAL 协议合并实时消息，无需退出企业微信）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "uid": {
                    "type": "string",
                    "description": "可选，指定企业微信账号 ID；留空则同步当前活跃账号。",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "wecom_list_sessions",
        "description": "列出企业微信聊天会话（单聊与群聊），支持按会话名关键字搜索。返回会话 ID、显示名称、类型和最后消息时间。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "可选，按会话名或联系人名筛选"},
                "limit": {"type": "integer", "description": "返回数量上限，默认 50，最大 200", "default": 50},
                "uid": {"type": "string", "description": "可选，指定企业微信账号 ID"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "wecom_get_messages",
        "description": "获取指定企业微信会话的聊天消息列表，支持按时间范围（since/until）和分页过滤。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "会话 ID（从 wecom_list_sessions 获取，如 R:xxx 或 S:xxx）"},
                "limit": {"type": "integer", "description": "返回消息条数，默认 50，最大 200", "default": 50},
                "offset": {"type": "integer", "description": "分页偏移量，默认 0", "default": 0},
                "since": {"type": "string", "description": "可选，起始时间（ISO 格式如 2026-12-01 或 2026-12-01 09:00:00，或 Unix 时间戳）"},
                "until": {"type": "string", "description": "可选，截止时间（ISO 格式或 Unix 时间戳）"},
                "uid": {"type": "string", "description": "可选，指定企业微信账号 ID"},
            },
            "required": ["session_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "wecom_search_messages",
        "description": "在企业微信聊天记录中按关键词检索消息内容，支持全局搜索或限定在某个会话内搜索。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "搜索关键词"},
                "session_id": {"type": "string", "description": "可选，限定在指定会话 ID 内搜索"},
                "limit": {"type": "integer", "description": "返回条数上限，默认 30，最大 100", "default": 30},
                "uid": {"type": "string", "description": "可选，指定企业微信账号 ID"},
            },
            "required": ["keyword"],
            "additionalProperties": False,
        },
    },
    {
        "name": "dingtalk_list_sessions",
        "description": "列出钉钉聊天会话（单聊与群聊），支持按会话名关键字搜索。返回会话 cid、名称、类型、成员数和最后消息时间。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "可选，按会话名或联系人名筛选"},
                "limit": {"type": "integer", "description": "返回数量上限，默认 50，最大 200", "default": 50},
                "account_id": {"type": "string", "description": "可选，指定钉钉账号目录 ID"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "dingtalk_get_messages",
        "description": "获取指定钉钉会话的聊天消息列表，支持按时间范围（since/until）和分页过滤。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cid": {"type": "string", "description": "钉钉会话 ID（从 dingtalk_list_sessions 获取）"},
                "limit": {"type": "integer", "description": "返回消息条数，默认 50，最大 200", "default": 50},
                "offset": {"type": "integer", "description": "从最新消息向前的分页偏移量，默认 0", "default": 0},
                "since": {"type": "string", "description": "可选，起始时间（ISO 格式或 Unix 时间戳）"},
                "until": {"type": "string", "description": "可选，截止时间（ISO 格式或 Unix 时间戳）"},
                "account_id": {"type": "string", "description": "可选，指定钉钉账号目录 ID"},
            },
            "required": ["cid"],
            "additionalProperties": False,
        },
    },
    {
        "name": "dingtalk_search_messages",
        "description": "在钉钉聊天记录中按关键词检索消息内容，支持全局搜索或限定在某个会话内搜索。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "搜索关键词"},
                "cid": {"type": "string", "description": "可选，限定在指定钉钉会话 cid 内搜索"},
                "limit": {"type": "integer", "description": "返回条数上限，默认 30，最大 100", "default": 30},
                "account_id": {"type": "string", "description": "可选，指定钉钉账号目录 ID"},
            },
            "required": ["keyword"],
            "additionalProperties": False,
        },
    },
    {
        "name": "wechat_list_sessions",
        "description": "列出微信（PC 3.x / 4.x）聊天会话（单聊与群聊），支持按备注、昵称或 wxid 关键字搜索。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "可选，按好友备注、昵称或群名筛选"},
                "type": {"type": "string", "description": "可选，筛选会话类型：private 或 group"},
                "limit": {"type": "integer", "description": "返回数量上限，默认 50，最大 200", "default": 50},
                "account_id": {"type": "string", "description": "可选，指定微信账号 ID"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "wechat_get_messages",
        "description": "获取指定微信会话的聊天消息（含引用回复、合并转发、文件与图片摘要），支持时间范围与分页。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "talker": {"type": "string", "description": "微信会话对象 username（如 wxid_xxx 或 xxx@chatroom，从 wechat_list_sessions 获取）"},
                "limit": {"type": "integer", "description": "返回消息条数，默认 50，最大 200", "default": 50},
                "offset": {"type": "integer", "description": "从最新消息向前的分页偏移量，默认 0", "default": 0},
                "since": {"type": "string", "description": "可选，起始时间（ISO 格式或 Unix 时间戳）"},
                "until": {"type": "string", "description": "可选，截止时间（ISO 格式或 Unix 时间戳）"},
                "account_id": {"type": "string", "description": "可选，指定微信账号 ID"},
            },
            "required": ["talker"],
            "additionalProperties": False,
        },
    },
    {
        "name": "wechat_search_messages",
        "description": "在微信聊天记录中按关键词检索消息内容，支持全局搜索或限定在某个会话内搜索。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "搜索关键词"},
                "talker": {"type": "string", "description": "可选，限定在指定微信会话 username 内搜索"},
                "limit": {"type": "integer", "description": "返回条数上限，默认 30，最大 100", "default": 30},
                "account_id": {"type": "string", "description": "可选，指定微信账号 ID"},
            },
            "required": ["keyword"],
            "additionalProperties": False,
        },
    },
    {
        "name": "wechat_get_stats",
        "description": "生成微信指定会话的统计分析报告（消息总数、活跃天数、高频发言人、消息类型分布、活跃时段与月度趋势）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "talker": {"type": "string", "description": "微信会话对象 username"},
                "since": {"type": "string", "description": "可选，起始时间"},
                "until": {"type": "string", "description": "可选，截止时间"},
                "account_id": {"type": "string", "description": "可选，指定微信账号 ID"},
            },
            "required": ["talker"],
            "additionalProperties": False,
        },
    },
    {
        "name": "qq_list_sessions",
        "description": "列出 QQ（NTQQ）聊天会话（单聊与群聊），支持按好友备注/昵称、群名或 QQ 号关键字搜索。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "可选，按名称或 QQ 号/群号筛选"},
                "type": {"type": "string", "description": "可选，筛选会话类型：private 或 group"},
                "limit": {"type": "integer", "description": "返回数量上限，默认 50，最大 200", "default": 50},
                "account_id": {"type": "string", "description": "可选，指定 QQ 账号 ID"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "qq_get_messages",
        "description": "获取指定 QQ（NTQQ）会话的聊天消息（含引用回复、图片、文件与合并转发），支持时间范围与分页。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "QQ 会话 ID（如 c2c:123456 或 group:789012，从 qq_list_sessions 获取）"},
                "limit": {"type": "integer", "description": "返回消息条数，默认 50，最大 200", "default": 50},
                "offset": {"type": "integer", "description": "从最新消息向前的分页偏移量，默认 0", "default": 0},
                "since": {"type": "string", "description": "可选，起始时间（ISO 格式或 Unix 时间戳）"},
                "until": {"type": "string", "description": "可选，截止时间（ISO 格式或 Unix 时间戳）"},
                "account_id": {"type": "string", "description": "可选，指定 QQ 账号 ID"},
            },
            "required": ["session_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "qq_search_messages",
        "description": "在 QQ（NTQQ）聊天记录中按关键词检索消息内容，支持全局搜索或限定在某个会话内搜索。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "搜索关键词"},
                "session_id": {"type": "string", "description": "可选，限定在指定会话 ID（c2c:xxx 或 group:xxx）内搜索"},
                "limit": {"type": "integer", "description": "返回条数上限，默认 30，最大 100", "default": 30},
                "account_id": {"type": "string", "description": "可选，指定 QQ 账号 ID"},
            },
            "required": ["keyword"],
            "additionalProperties": False,
        },
    },
    {
        "name": "qq_get_stats",
        "description": "生成 QQ（NTQQ）指定会话的统计分析报告（消息总数、活跃天数、最活跃时段、消息类型分布与发言排行）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "QQ 会话 ID（c2c:xxx 或 group:xxx）"},
                "since": {"type": "string", "description": "可选，起始时间"},
                "until": {"type": "string", "description": "可选，截止时间"},
                "account_id": {"type": "string", "description": "可选，指定 QQ 账号 ID"},
            },
            "required": ["session_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mail_list_folders",
        "description": "列出已连接 QQ 邮箱的文件夹列表（收件箱、已发送、草稿箱等）及未读/总邮件数。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "可选，指定 QQ 邮箱地址；留空使用当前活跃邮箱"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "mail_list_messages",
        "description": "列出或按关键词搜索 QQ 邮箱邮件摘要（发件人、主题、时间、附件标记）。如需完整正文请再调用 mail_read_message。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "folder_id": {"type": "string", "description": "文件夹 ID，默认 INBOX（收件箱）", "default": "INBOX"},
                "query": {"type": "string", "description": "可选，搜索关键词（主题/发件人/收件人）"},
                "limit": {"type": "integer", "description": "返回邮件数，默认 20，最大 50", "default": 20},
                "account_id": {"type": "string", "description": "可选，指定 QQ 邮箱地址"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "mail_read_message",
        "description": "读取指定 QQ 邮箱邮件的完整干净纯文本正文与附件列表（已自动去除 HTML 样式和内联 base64 图片以节省上下文 Token）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message_id": {"type": "string", "description": "邮件 ID（从 mail_list_messages 或 comm_search_all 获取）"},
                "max_chars": {"type": "integer", "description": "正文最大字符数，默认 6000，防止超长邮件占满上下文", "default": 6000},
                "account_id": {"type": "string", "description": "可选，指定 QQ 邮箱地址"},
            },
            "required": ["message_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "gmail_list_labels",
        "description": "列出已连接谷歌邮箱（Gmail）的标签/文件夹列表（收件箱、所有邮件、已加星标、已发送等）及未读/总邮件数。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "可选，指定 Gmail 邮箱地址；留空使用当前活跃账号"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "gmail_list_messages",
        "description": "列出或按关键词/Gmail 搜索语法搜索谷歌邮箱（Gmail）邮件摘要（支持 from:、has:attachment、after: 等语法）。如需完整正文请再调用 gmail_read_message。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "folder_id": {"type": "string", "description": "标签或文件夹 ID，默认 INBOX（可传 ALL、SENT、STARRED 等）", "default": "INBOX"},
                "query": {"type": "string", "description": "可选，搜索关键词或 Gmail 搜索语法（如 from:alice has:attachment）"},
                "limit": {"type": "integer", "description": "返回邮件数，默认 20，最大 50", "default": 20},
                "account_id": {"type": "string", "description": "可选，指定 Gmail 邮箱地址"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "gmail_read_message",
        "description": "读取指定谷歌邮箱（Gmail）邮件的完整干净纯文本正文与附件列表（已自动去除 HTML 样式和内联图片以节省上下文 Token）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message_id": {"type": "string", "description": "Gmail 邮件 ID（从 gmail_list_messages 或 comm_search_all 获取）"},
                "max_chars": {"type": "integer", "description": "正文最大字符数，默认 6000", "default": 6000},
                "account_id": {"type": "string", "description": "可选，指定 Gmail 邮箱地址"},
            },
            "required": ["message_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "comm_search_all",
        "description": "跨渠道联合检索：使用同一关键词同时搜索企业微信、微信、QQ、钉钉聊天记录以及 QQ 邮箱和谷歌邮箱（Gmail），将结果统一格式化并按时间倒序合并返回。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "搜索关键词（如项目名、人名、议题）"},
                "limit_per_source": {"type": "integer", "description": "每个渠道最多返回条数，默认 15，最大 50", "default": 15},
                "uid": {"type": "string", "description": "可选，指定企业微信账号 ID"},
                "account_id": {"type": "string", "description": "可选，指定 QQ 邮箱地址"},
                "gmail_account_id": {"type": "string", "description": "可选，指定 Gmail 邮箱地址"},
            },
            "required": ["keyword"],
            "additionalProperties": False,
        },
    },
]


class AIToolRegistry:
    """Executes AI-facing tools over the running DesktopState."""

    def __init__(self, state: "DesktopState"):
        self.state = state

    def list_tools(self) -> list[dict[str, Any]]:
        return TOOL_SCHEMAS

    def _get_wecom_reader(self, uid: Optional[str] = None) -> tuple[WeComReader, dict]:
        target_uid = (uid or "").strip() or self.state.active_uid
        if not target_uid:
            raise RuntimeError("未检测到本地企业微信账号，请在桌面端添加或检测目录。")
        acc = self.state.get_account(target_uid)
        if not acc:
            raise RuntimeError(f"未找到企业微信账号：{target_uid}")
        if not acc.get("has_decrypted"):
            raise RuntimeError(
                f"企业微信账号 {acc['display_name']} ({target_uid}) 尚未解密，请先调用 wecom_sync 工具或在桌面端点击解密。"
            )
        if target_uid == self.state.active_uid and self.state.reader is not None:
            return self.state.reader, acc
        db_dir = Path(acc["data_dir"])
        raw_key = self.state._load_valid_key(target_uid, db_dir)
        reader = WeComReader(
            db_dir=str(db_dir),
            decrypted_dir=str(self.state._decrypted_dir(target_uid)),
            raw_key=raw_key,
        )
        return reader, acc

    def call_tool(self, name: str, arguments: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        args = arguments or {}
        dispatch = {
            "comm_status": self.comm_status,
            "wecom_sync": self.wecom_sync,
            "wecom_list_sessions": self.wecom_list_sessions,
            "wecom_get_messages": self.wecom_get_messages,
            "wecom_search_messages": self.wecom_search_messages,
            "dingtalk_list_sessions": self.dingtalk_list_sessions,
            "dingtalk_get_messages": self.dingtalk_get_messages,
            "dingtalk_search_messages": self.dingtalk_search_messages,
            "wechat_list_sessions": self.wechat_list_sessions,
            "wechat_get_messages": self.wechat_get_messages,
            "wechat_search_messages": self.wechat_search_messages,
            "wechat_get_stats": self.wechat_get_stats,
            "qq_list_sessions": self.qq_list_sessions,
            "qq_get_messages": self.qq_get_messages,
            "qq_search_messages": self.qq_search_messages,
            "qq_get_stats": self.qq_get_stats,
            "mail_list_folders": self.mail_list_folders,
            "mail_list_messages": self.mail_list_messages,
            "mail_read_message": self.mail_read_message,
            "gmail_list_labels": self.gmail_list_labels,
            "gmail_list_messages": self.gmail_list_messages,
            "gmail_read_message": self.gmail_read_message,
            "comm_search_all": self.comm_search_all,
        }
        fn = dispatch.get(name)
        if not fn:
            raise KeyError(f"Unknown tool: {name}")
        return fn(args)

    # ------------------------------------------------------------------
    # Tool implementations
    # ------------------------------------------------------------------

    def comm_status(self, _args: dict[str, Any]) -> dict[str, Any]:
        wecom_accounts = []
        for a in self.state.get_accounts_snapshot():
            wecom_accounts.append(
                {
                    "uid": a["uid"],
                    "display_name": a["display_name"],
                    "is_active": a["uid"] == self.state.active_uid,
                    "is_current_login": bool(a.get("is_current")),
                    "has_decrypted": bool(a.get("has_decrypted")),
                    "has_cached_key": bool(a.get("has_cached_key")),
                    "decrypted_at": _fmt_unix(a.get("decrypted_mtime")),
                }
            )
        mail_accounts = self.state.mail.get_accounts_summary()
        gmail_accounts = self.state.gmail.get_accounts_summary()
        dt_status = self.state.dingtalk.get_status()
        wx_status = self.state.wechat.get_status()
        qq_status = self.state.qq.get_status()
        return {
            "wecom": {
                "wxwork_running": is_wxwork_running(),
                "active_uid": self.state.active_uid,
                "accounts": wecom_accounts,
            },
            "wechat": {
                "process": wx_status.get("process", {}),
                "active_id": wx_status.get("active_id", ""),
                "accounts": [
                    {
                        "id": a["id"],
                        "wxid": a["wxid"],
                        "display_name": a["display_name"],
                        "version": a["version"],
                        "has_decrypted": bool(a.get("has_decrypted")),
                        "decrypted_at": _fmt_unix(a.get("decrypted_mtime")),
                    }
                    for a in wx_status.get("accounts", [])
                ],
            },
            "qq": {
                "install": qq_status.get("install", {}),
                "active_id": qq_status.get("active_id", ""),
                "accounts": [
                    {
                        "id": a["id"],
                        "uin": a["uin"],
                        "display_name": a["display_name"],
                        "has_decrypted": bool(a.get("has_decrypted")),
                        "has_key": bool(a.get("has_key")),
                        "decrypted_at": _fmt_unix(a.get("decrypted_mtime")),
                    }
                    for a in qq_status.get("accounts", [])
                ],
            },
            "dingtalk": {
                "active_id": dt_status.get("active_id", ""),
                "accounts": [
                    {
                        "id": a["id"],
                        "display_name": a["display_name"],
                        "version": a["version"],
                        "uid": a.get("uid", ""),
                        "has_decrypted": bool(a.get("has_decrypted")),
                        "decrypted_at": _fmt_unix(a.get("decrypted_mtime")),
                    }
                    for a in dt_status.get("accounts", [])
                ],
            },
            "qq_mail": {
                "authorized": bool(mail_accounts),
                "active_account_id": self.state.mail.get_active_account_id(),
                "accounts": [
                    {
                        "id": m["id"],
                        "display_name": m["display_name"],
                        "email": m["email"],
                        "imap_host": m.get("imap_host", "imap.qq.com"),
                    }
                    for m in mail_accounts
                ],
            },
            "gmail": {
                "authorized": bool(gmail_accounts),
                "active_account_id": self.state.gmail.get_active_account_id(),
                "accounts": [
                    {
                        "id": g["id"],
                        "display_name": g["display_name"],
                        "email": g["email"],
                        "auth_mode": g.get("auth_mode", "imap"),
                    }
                    for g in gmail_accounts
                ],
            },
            "platforms": [
                spec.to_dict(
                    data_dir=self.state.layout.platform_data_dir(spec.id, create=False),
                    export_dir=self.state.layout.platform_export_dir(spec.id, create=False),
                )
                for spec in list_platforms(include_planned=True)
            ],
            "exports_dir": str(self.state.layout.exports_dir),
        }

    def wecom_sync(self, args: dict[str, Any]) -> dict[str, Any]:
        uid = (args.get("uid") or "").strip() or self.state.active_uid
        if not uid:
            raise RuntimeError("未检测到本地企业微信账号。")
        acc = self.state.get_account(uid)
        if not acc:
            raise RuntimeError(f"未找到企业微信账号：{uid}")

        db_dir = Path(acc["data_dir"])
        dec_dir = self.state._decrypted_dir(uid)
        key_hex = self.state._load_valid_key(uid, db_dir)
        key_map = None
        if not key_hex:
            if not is_wxwork_running():
                raise RuntimeError("未缓存密钥且企业微信未运行，请先打开企业微信。")
            from .platforms.wecom.crypto.key_extract import extract_key

            key_map = extract_key(
                db_dir=str(db_dir),
                timeout=120,
                target_names={"message.db", "session.db", "user.db", "company.db"},
            )
            key_hex = key_map.get("_primary_key", "")
            if key_hex:
                self.state._save_key(uid, key_hex)

        wreader = WeComReader(
            db_dir=str(db_dir),
            decrypted_dir=str(dec_dir),
            key_map=key_map,
            raw_key=key_hex,
        )
        res = wreader.init(auto_wal=True)
        if res.get("success") or res.get("copied", 0) > 0:
            from .desktop_app import compute_db_fingerprint
            self.state._save_fingerprint(uid, compute_db_fingerprint(db_dir))
        self.state.refresh_accounts()
        return {
            "uid": uid,
            "display_name": acc["display_name"],
            "success": bool(res.get("success") or res.get("copied", 0) > 0),
            "decrypted_dbs": res.get("decrypted", 0),
            "wal_merged_dbs": res.get("wal_merged_dbs", 0),
            "wal_merged_pages": res.get("wal_merged_pages", 0),
        }

    def wecom_list_sessions(self, args: dict[str, Any]) -> dict[str, Any]:
        reader, acc = self._get_wecom_reader(args.get("uid"))
        keyword = (args.get("keyword") or "").strip() or None
        limit = min(200, max(1, int(args.get("limit") or 50)))
        sessions = reader.list_sessions(limit=limit, keyword=keyword)
        return {
            "account": acc["display_name"],
            "uid": acc["uid"],
            "count": len(sessions),
            "sessions": [
                {
                    "session_id": s.get("id", ""),
                    "name": s.get("name") or s.get("id", ""),
                    "type": s.get("type", ""),
                    "last_message_time": _fmt_unix(s.get("last_message_time")),
                }
                for s in sessions
            ],
        }

    def _clean_wecom_msg(self, m: dict[str, Any], session_map: Optional[dict[str, str]] = None) -> dict[str, Any]:
        item = {
            "id": m.get("id"),
            "time": _fmt_unix(m.get("send_time")),
            "timestamp": m.get("send_time") or 0,
            "sender": m.get("sender_name") or str(m.get("sender_id") or ""),
            "type": m.get("type_name") or "text",
            "content": (m.get("content") or "").strip(),
        }
        cid = m.get("conversation_id")
        if cid:
            item["session_id"] = cid
            if session_map and cid in session_map:
                item["session_name"] = session_map[cid]
        if m.get("media_path"):
            item["media_path"] = m["media_path"]
        elif m.get("image_url"):
            item["image_url"] = m["image_url"]
        return item

    def wecom_get_messages(self, args: dict[str, Any]) -> dict[str, Any]:
        session_id = (args.get("session_id") or "").strip()
        if not session_id:
            raise ValueError("缺少必需参数 session_id")
        reader, acc = self._get_wecom_reader(args.get("uid"))
        limit = min(200, max(1, int(args.get("limit") or 50)))
        offset = max(0, int(args.get("offset") or 0))
        since = parse_timestamp(args.get("since"))
        until = parse_timestamp(args.get("until"))
        msgs = reader.get_messages(session_id, limit=limit, offset=offset, since=since, until=until)
        return {
            "account": acc["display_name"],
            "session_id": session_id,
            "count": len(msgs),
            "messages": [self._clean_wecom_msg(m) for m in msgs],
        }

    def wecom_search_messages(self, args: dict[str, Any]) -> dict[str, Any]:
        keyword = (args.get("keyword") or "").strip()
        if not keyword:
            raise ValueError("缺少必需参数 keyword")
        reader, acc = self._get_wecom_reader(args.get("uid"))
        session_id = (args.get("session_id") or "").strip() or None
        limit = min(100, max(1, int(args.get("limit") or 30)))
        results = reader.search_messages(keyword, conversation_id=session_id, limit=limit)

        session_map = {}
        try:
            for s in reader.list_sessions(limit=500):
                session_map[s["id"]] = s.get("name") or s["id"]
        except Exception:
            pass

        return {
            "account": acc["display_name"],
            "keyword": keyword,
            "count": len(results),
            "messages": [self._clean_wecom_msg(m, session_map) for m in results],
        }

    def dingtalk_list_sessions(self, args: dict[str, Any]) -> dict[str, Any]:
        reader, acc = self.state.dingtalk.get_reader(args.get("account_id"))
        keyword = (args.get("keyword") or "").strip() or None
        limit = min(200, max(1, int(args.get("limit") or 50)))
        res = reader.list_conversations(limit=limit, keyword=keyword)
        return {
            "account": acc["display_name"],
            "account_id": acc["id"],
            "count": res["count"],
            "sessions": [
                {
                    "cid": c["cid"],
                    "name": c["title"],
                    "type": c["type"],
                    "member_count": c["member_count"],
                    "last_message_time": _fmt_unix(c["last_message_time"]),
                }
                for c in res["conversations"]
            ],
        }

    def dingtalk_get_messages(self, args: dict[str, Any]) -> dict[str, Any]:
        cid = (args.get("cid") or args.get("session_id") or "").strip()
        if not cid:
            raise ValueError("缺少必需参数 cid")
        reader, acc = self.state.dingtalk.get_reader(args.get("account_id"))
        limit = min(200, max(1, int(args.get("limit") or 50)))
        offset = max(0, int(args.get("offset") or 0))
        since_s = parse_timestamp(args.get("since"))
        until_s = parse_timestamp(args.get("until"))
        res = reader.get_messages(
            cid,
            limit=limit,
            offset=offset,
            since_ms=since_s * 1000 if since_s is not None else None,
            until_ms=until_s * 1000 if until_s is not None else None,
        )
        return {
            "account": acc["display_name"],
            "cid": cid,
            "total": res["total"],
            "count": res["count"],
            "messages": [
                {
                    "id": m["id"],
                    "time": m["created_at_str"],
                    "timestamp": m["send_time"],
                    "sender": m["sender_name"],
                    "type": m["type_name"],
                    "content": m["text"],
                }
                for m in res["messages"]
            ],
        }

    def dingtalk_search_messages(self, args: dict[str, Any]) -> dict[str, Any]:
        keyword = (args.get("keyword") or "").strip()
        if not keyword:
            raise ValueError("缺少必需参数 keyword")
        reader, acc = self.state.dingtalk.get_reader(args.get("account_id"))
        cid = (args.get("cid") or args.get("session_id") or "").strip() or None
        limit = min(100, max(1, int(args.get("limit") or 30)))
        results = reader.search_messages(keyword, cid=cid, limit=limit)
        conv_map = {}
        try:
            for c in reader.list_conversations(limit=1000)["conversations"]:
                conv_map[c["cid"]] = c["title"]
        except Exception:
            pass
        return {
            "account": acc["display_name"],
            "keyword": keyword,
            "count": len(results),
            "messages": [
                {
                    "id": m["id"],
                    "cid": m["cid"],
                    "session_name": conv_map.get(m["cid"], m["cid"]),
                    "time": m["created_at_str"],
                    "timestamp": m["send_time"],
                    "sender": m["sender_name"],
                    "type": m["type_name"],
                    "content": m["text"],
                }
                for m in results
            ],
        }

    def wechat_list_sessions(self, args: dict[str, Any]) -> dict[str, Any]:
        reader, acc = self.state.wechat.get_reader(args.get("account_id"))
        keyword = (args.get("keyword") or "").strip() or None
        stype = (args.get("type") or "").strip() or None
        limit = min(200, max(1, int(args.get("limit") or 50)))
        res = reader.list_sessions(limit=limit, keyword=keyword, session_type=stype)
        return {
            "account": acc["display_name"],
            "account_id": acc["id"],
            "version": acc["version"],
            "total": res["total"],
            "count": res["count"],
            "sessions": [
                {
                    "talker": s["username"],
                    "name": s["name"],
                    "type": s["type"],
                    "last_message_time": s["last_time_str"],
                    "summary": s["summary"],
                }
                for s in res["sessions"]
            ],
        }

    def wechat_get_messages(self, args: dict[str, Any]) -> dict[str, Any]:
        talker = (args.get("talker") or args.get("username") or args.get("session_id") or "").strip()
        if not talker:
            raise ValueError("缺少必需参数 talker")
        reader, acc = self.state.wechat.get_reader(args.get("account_id"))
        limit = min(200, max(1, int(args.get("limit") or 50)))
        offset = max(0, int(args.get("offset") or 0))
        since_s = parse_timestamp(args.get("since"))
        until_s = parse_timestamp(args.get("until"))
        res = reader.get_messages(talker, limit=limit, offset=offset, since=since_s, until=until_s)
        return {
            "account": acc["display_name"],
            "talker": talker,
            "total": res["total"],
            "count": res["count"],
            "messages": [
                {
                    "id": m["id"],
                    "time": m["time"],
                    "timestamp": m["create_time"],
                    "sender": m["sender_name"],
                    "is_sender": m["is_sender"],
                    "type": m["type_name"],
                    "content": m["content"],
                    **({"quote": m["quote"]} if m.get("quote") else {}),
                    **({"file_name": m["file_name"]} if m.get("file_name") else {}),
                }
                for m in res["messages"]
            ],
        }

    def wechat_search_messages(self, args: dict[str, Any]) -> dict[str, Any]:
        keyword = (args.get("keyword") or "").strip()
        if not keyword:
            raise ValueError("缺少必需参数 keyword")
        reader, acc = self.state.wechat.get_reader(args.get("account_id"))
        talker = (args.get("talker") or args.get("username") or "").strip() or None
        limit = min(100, max(1, int(args.get("limit") or 30)))
        results = reader.search_messages(keyword, talker=talker, limit=limit)
        return {
            "account": acc["display_name"],
            "keyword": keyword,
            "count": len(results),
            "messages": [
                {
                    "id": m["id"],
                    "talker": m["talker"],
                    "session_name": m.get("session_name") or m["talker"],
                    "time": m["time"],
                    "timestamp": m["create_time"],
                    "sender": m["sender_name"],
                    "type": m["type_name"],
                    "content": m["content"],
                }
                for m in results
            ],
        }

    def wechat_get_stats(self, args: dict[str, Any]) -> dict[str, Any]:
        talker = (args.get("talker") or args.get("username") or "").strip()
        if not talker:
            raise ValueError("缺少必需参数 talker")
        reader, acc = self.state.wechat.get_reader(args.get("account_id"))
        since_s = parse_timestamp(args.get("since"))
        until_s = parse_timestamp(args.get("until"))
        stats = reader.get_stats(talker, since=since_s, until=until_s)
        stats["account"] = acc["display_name"]
        return stats

    def qq_list_sessions(self, args: dict[str, Any]) -> dict[str, Any]:
        reader, acc = self.state.qq.get_reader(args.get("account_id"))
        keyword = (args.get("keyword") or "").strip() or None
        stype = (args.get("type") or "").strip() or None
        limit = min(200, max(1, int(args.get("limit") or 50)))
        res = reader.list_sessions(limit=limit, keyword=keyword, session_type=stype)
        return {
            "account": acc["display_name"],
            "account_id": acc["id"],
            "total": res["total"],
            "count": res["count"],
            "sessions": [
                {
                    "session_id": s["session_id"],
                    "peer_id": s["peer_id"],
                    "name": s["name"],
                    "type": s["type"],
                    "message_count": s["message_count"],
                    "last_message_time": s["last_time_str"],
                }
                for s in res["sessions"]
            ],
        }

    def qq_get_messages(self, args: dict[str, Any]) -> dict[str, Any]:
        session_id = (args.get("session_id") or "").strip()
        if not session_id:
            raise ValueError("缺少必需参数 session_id")
        reader, acc = self.state.qq.get_reader(args.get("account_id"))
        limit = min(200, max(1, int(args.get("limit") or 50)))
        offset = max(0, int(args.get("offset") or 0))
        since_s = parse_timestamp(args.get("since"))
        until_s = parse_timestamp(args.get("until"))
        res = reader.get_messages(session_id, limit=limit, offset=offset, since=since_s, until=until_s)
        return {
            "account": acc["display_name"],
            "session_id": session_id,
            "total": res["total"],
            "count": res["count"],
            "messages": [
                {
                    "id": m["id"],
                    "time": m["time"],
                    "timestamp": m["create_time"],
                    "sender": m["sender_name"],
                    "is_sender": m["is_sender"],
                    "type": m["type_name"],
                    "content": m["content"],
                    **({"quote": m["quote"]} if m.get("quote") else {}),
                    **({"files": [f["file_name"] for f in m["files"]]} if m.get("files") else {}),
                }
                for m in res["messages"]
            ],
        }

    def qq_search_messages(self, args: dict[str, Any]) -> dict[str, Any]:
        keyword = (args.get("keyword") or "").strip()
        if not keyword:
            raise ValueError("缺少必需参数 keyword")
        reader, acc = self.state.qq.get_reader(args.get("account_id"))
        sid = (args.get("session_id") or "").strip() or None
        limit = min(100, max(1, int(args.get("limit") or 30)))
        results = reader.search_messages(keyword, session_id=sid, limit=limit)
        return {
            "account": acc["display_name"],
            "keyword": keyword,
            "count": len(results),
            "messages": [
                {
                    "id": m["id"],
                    "session_id": m["session_id"],
                    "session_name": m.get("session_name") or m["session_id"],
                    "time": m["time"],
                    "timestamp": m["create_time"],
                    "sender": m["sender_name"],
                    "type": m["type_name"],
                    "content": m["content"],
                }
                for m in results
            ],
        }

    def qq_get_stats(self, args: dict[str, Any]) -> dict[str, Any]:
        session_id = (args.get("session_id") or "").strip()
        if not session_id:
            raise ValueError("缺少必需参数 session_id")
        reader, acc = self.state.qq.get_reader(args.get("account_id"))
        since_s = parse_timestamp(args.get("since"))
        until_s = parse_timestamp(args.get("until"))
        stats = reader.get_stats(session_id, since=since_s, until=until_s)
        stats["account"] = acc["display_name"]
        return stats

    def mail_list_folders(self, args: dict[str, Any]) -> dict[str, Any]:
        account_id = (args.get("account_id") or "").strip() or None
        folders = self.state.mail.list_folders(account_id=account_id)
        return {
            "account_id": account_id or self.state.mail.get_active_account_id(),
            "count": len(folders),
            "folders": folders,
        }

    def mail_list_messages(self, args: dict[str, Any]) -> dict[str, Any]:
        account_id = (args.get("account_id") or "").strip() or None
        folder_id = (args.get("folder_id") or "inbox").strip() or "inbox"
        query = (args.get("query") or "").strip() or None
        limit = min(50, max(1, int(args.get("limit") or 20)))
        res = self.state.mail.list_messages(
            account_id=account_id,
            folder_id=folder_id,
            search=query,
            top=limit,
        )
        return {
            "account_id": account_id or self.state.mail.get_active_account_id(),
            "folder_id": folder_id,
            "query": query or "",
            "count": res["count"],
            "has_more": bool(res.get("next_link")),
            "messages": [
                {
                    "message_id": m["id"],
                    "received_at": m["received_at"],
                    "from": f"{m['from_name']} <{m['from_address']}>" if m["from_address"] else m["from_name"],
                    "to": m["to_text"],
                    "subject": m["subject"],
                    "has_attachments": m["has_attachments"],
                    "is_read": m["is_read"],
                    "preview": m["preview"][:300],
                }
                for m in res["messages"]
            ],
        }

    def mail_read_message(self, args: dict[str, Any]) -> dict[str, Any]:
        message_id = (args.get("message_id") or args.get("id") or "").strip()
        if not message_id:
            raise ValueError("缺少必需参数 message_id")
        account_id = (args.get("account_id") or "").strip() or None
        max_chars = min(30000, max(200, int(args.get("max_chars") or 6000)))
        detail = self.state.mail.get_message(message_id, account_id=account_id)

        if detail["body_type"] == "html":
            body_text = html_to_clean_text(detail["body_content"])
        else:
            body_text = (detail["body_content"] or detail["preview"] or "").strip()

        truncated = False
        if len(body_text) > max_chars:
            body_text = body_text[:max_chars] + "\n...[正文已截断，可调大 max_chars 读取更多]"
            truncated = True

        visible_atts = [
            {
                "attachment_id": a["id"],
                "name": a["name"],
                "content_type": a["content_type"],
                "size": a["size"],
            }
            for a in detail.get("attachments", [])
            if not a.get("is_inline")
        ]
        return {
            "message_id": detail["id"],
            "subject": detail["subject"],
            "from": detail["from_text"],
            "to": detail["to_text"],
            "cc": detail["cc_text"],
            "received_at": detail["received_at"],
            "body_text": body_text,
            "truncated": truncated,
            "attachments": visible_atts,
            "web_link": detail["web_link"],
        }

    def gmail_list_labels(self, args: dict[str, Any]) -> dict[str, Any]:
        account_id = (args.get("account_id") or "").strip() or None
        folders = self.state.gmail.list_folders(account_id=account_id)
        return {
            "account_id": account_id or self.state.gmail.get_active_account_id(),
            "count": len(folders),
            "labels": folders,
        }

    def gmail_list_messages(self, args: dict[str, Any]) -> dict[str, Any]:
        account_id = (args.get("account_id") or "").strip() or None
        folder_id = (args.get("folder_id") or "INBOX").strip() or "INBOX"
        query = (args.get("query") or "").strip() or None
        limit = min(50, max(1, int(args.get("limit") or 20)))
        res = self.state.gmail.list_messages(
            account_id=account_id,
            folder_id=folder_id,
            search=query,
            top=limit,
        )
        return {
            "account_id": account_id or self.state.gmail.get_active_account_id(),
            "folder_id": folder_id,
            "query": query or "",
            "count": res["count"],
            "has_more": bool(res.get("next_link")),
            "messages": [
                {
                    "message_id": m["id"],
                    "received_at": m["received_at"],
                    "from": f"{m['from_name']} <{m['from_address']}>" if m["from_address"] else m["from_name"],
                    "to": m["to_text"],
                    "subject": m["subject"],
                    "labels": m.get("labels") or [],
                    "has_attachments": m["has_attachments"],
                    "is_read": m["is_read"],
                    "preview": (m.get("preview") or "")[:300],
                }
                for m in res["messages"]
            ],
        }

    def gmail_read_message(self, args: dict[str, Any]) -> dict[str, Any]:
        message_id = (args.get("message_id") or args.get("id") or "").strip()
        if not message_id:
            raise ValueError("缺少必需参数 message_id")
        account_id = (args.get("account_id") or "").strip() or None
        max_chars = min(30000, max(200, int(args.get("max_chars") or 6000)))
        detail = self.state.gmail.get_message(message_id, account_id=account_id)

        if detail["body_type"] == "html":
            body_text = html_to_clean_text(detail["body_content"])
        else:
            body_text = (detail["body_content"] or detail["preview"] or "").strip()

        truncated = False
        if len(body_text) > max_chars:
            body_text = body_text[:max_chars] + "\n...[正文已截断，可调大 max_chars 读取更多]"
            truncated = True

        visible_atts = [
            {
                "attachment_id": a["id"],
                "name": a["name"],
                "content_type": a["content_type"],
                "size": a["size"],
            }
            for a in detail.get("attachments", [])
            if not a.get("is_inline")
        ]
        return {
            "message_id": detail["id"],
            "subject": detail["subject"],
            "from": detail["from_text"],
            "to": detail["to_text"],
            "cc": detail["cc_text"],
            "received_at": detail["received_at"],
            "labels": detail.get("labels") or [],
            "body_text": body_text,
            "truncated": truncated,
            "attachments": visible_atts,
            "web_link": detail["web_link"],
        }

    def comm_search_all(self, args: dict[str, Any]) -> dict[str, Any]:
        keyword = (args.get("keyword") or "").strip()
        if not keyword:
            raise ValueError("缺少必需参数 keyword")
        limit = min(50, max(1, int(args.get("limit_per_source") or 15)))

        items: list[dict[str, Any]] = []
        warnings: list[str] = []

        # 1. Search WeCom
        try:
            wc = self.wecom_search_messages({"keyword": keyword, "limit": limit, "uid": args.get("uid")})
            for m in wc["messages"]:
                items.append(
                    {
                        "source": "wecom",
                        "timestamp": m.get("timestamp") or 0,
                        "time": m.get("time", ""),
                        "title": m.get("session_name") or m.get("session_id") or "企微会话",
                        "sender": m.get("sender", ""),
                        "snippet": (m.get("content") or "")[:300],
                        "ref": {"session_id": m.get("session_id", ""), "message_id": m.get("id")},
                    }
                )
        except Exception as exc:
            warnings.append(f"企微检索跳过：{exc}")

        # 2. Search DingTalk
        try:
            dt = self.dingtalk_search_messages({"keyword": keyword, "limit": limit})
            for m in dt["messages"]:
                items.append(
                    {
                        "source": "dingtalk",
                        "timestamp": m.get("timestamp") or 0,
                        "time": m.get("time", ""),
                        "title": m.get("session_name") or m.get("cid") or "钉钉会话",
                        "sender": m.get("sender", ""),
                        "snippet": (m.get("content") or "")[:300],
                        "ref": {"cid": m.get("cid", ""), "message_id": m.get("id")},
                    }
                )
        except Exception as exc:
            warnings.append(f"钉钉检索跳过：{exc}")

        # 2.5 Search WeChat
        try:
            wx = self.wechat_search_messages({"keyword": keyword, "limit": limit})
            for m in wx["messages"]:
                items.append(
                    {
                        "source": "wechat",
                        "timestamp": m.get("timestamp") or 0,
                        "time": m.get("time", ""),
                        "title": m.get("session_name") or m.get("talker") or "微信会话",
                        "sender": m.get("sender", ""),
                        "snippet": (m.get("content") or "")[:300],
                        "ref": {"talker": m.get("talker", ""), "message_id": m.get("id")},
                    }
                )
        except Exception as exc:
            warnings.append(f"微信检索跳过：{exc}")

        # 2.6 Search QQ (NTQQ)
        try:
            qqr = self.qq_search_messages({"keyword": keyword, "limit": limit})
            for m in qqr["messages"]:
                items.append(
                    {
                        "source": "qq",
                        "timestamp": m.get("timestamp") or 0,
                        "time": m.get("time", ""),
                        "title": m.get("session_name") or m.get("session_id") or "QQ会话",
                        "sender": m.get("sender", ""),
                        "snippet": (m.get("content") or "")[:300],
                        "ref": {"session_id": m.get("session_id", ""), "message_id": m.get("id")},
                    }
                )
        except Exception as exc:
            warnings.append(f"QQ 检索跳过：{exc}")

        # 3. Search QQ Mail
        if self.state.mail.get_accounts_summary():
            try:
                ml = self.mail_list_messages(
                    {"query": keyword, "limit": limit, "account_id": args.get("account_id")}
                )
                for m in ml["messages"]:
                    items.append(
                        {
                            "source": "qq_mail",
                            "timestamp": _iso_to_unix(m["received_at"]),
                            "time": m["received_at"],
                            "title": m["subject"],
                            "sender": m["from"],
                            "snippet": m["preview"][:300],
                            "ref": {"message_id": m["message_id"], "has_attachments": m["has_attachments"]},
                        }
                    )
            except Exception as exc:
                warnings.append(f"QQ 邮箱检索跳过：{exc}")
        else:
            warnings.append("QQ 邮箱尚未连接，跳过邮箱检索。")

        # 4. Search Gmail
        if self.state.gmail.get_accounts_summary():
            try:
                gm = self.gmail_list_messages(
                    {"query": keyword, "limit": limit, "account_id": args.get("gmail_account_id")}
                )
                for m in gm["messages"]:
                    items.append(
                        {
                            "source": "gmail",
                            "timestamp": _iso_to_unix(m["received_at"]),
                            "time": m["received_at"],
                            "title": m["subject"],
                            "sender": m["from"],
                            "snippet": m["preview"][:300],
                            "ref": {"message_id": m["message_id"], "has_attachments": m["has_attachments"]},
                        }
                    )
            except Exception as exc:
                warnings.append(f"Gmail 检索跳过：{exc}")
        else:
            warnings.append("Gmail 尚未连接，跳过谷歌邮箱检索。")

        items.sort(key=lambda x: x["timestamp"], reverse=True)
        return {
            "keyword": keyword,
            "total": len(items),
            "warnings": warnings,
            "items": items,
        }


def build_openapi_spec(base_url: str) -> dict[str, Any]:
    """Generate a compact OpenAPI 3.0.3 schema for standard MCP / HTTP REST clients and custom agents."""
    return {
        "openapi": "3.0.3",
        "info": {
            "title": "ChatSpool Local Communication Data API",
            "version": "0.2.0",
            "description": "ChatSpool（语脉）本地多平台聊天与邮件只读接口（支持企业微信、微信、QQ、钉钉、QQ 邮箱、Gmail，预留飞书扩展）。",
        },
        "servers": [{"url": base_url.rstrip("/")}],
        "security": [{"bearerAuth": []}],
        "components": {
            "securitySchemes": {
                "bearerAuth": {"type": "http", "scheme": "bearer"},
            }
        },
        "paths": {
            "/api/v1/status": {
                "get": {"operationId": "comm_status", "summary": "查看企微与邮箱状态", "responses": {"200": {"description": "OK"}}}
            },
            "/api/v1/wecom/sync": {
                "post": {
                    "operationId": "wecom_sync",
                    "summary": "刷新并解密最新企微消息（含 WAL）",
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/wecom/sessions": {
                "get": {
                    "operationId": "wecom_list_sessions",
                    "summary": "列出企业微信会话",
                    "parameters": [
                        {"name": "keyword", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}},
                        {"name": "uid", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/wecom/messages": {
                "get": {
                    "operationId": "wecom_get_messages",
                    "summary": "获取指定企微会话消息",
                    "parameters": [
                        {"name": "session_id", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}},
                        {"name": "offset", "in": "query", "schema": {"type": "integer", "default": 0}},
                        {"name": "since", "in": "query", "schema": {"type": "string"}},
                        {"name": "until", "in": "query", "schema": {"type": "string"}},
                        {"name": "uid", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/wecom/search": {
                "get": {
                    "operationId": "wecom_search_messages",
                    "summary": "搜索企业微信消息",
                    "parameters": [
                        {"name": "keyword", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "session_id", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 30}},
                        {"name": "uid", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/mail/folders": {
                "get": {
                    "operationId": "mail_list_folders",
                    "summary": "列出邮箱文件夹（QQ 邮箱 / IMAP）",
                    "parameters": [
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/mail/messages": {
                "get": {
                    "operationId": "mail_list_messages",
                    "summary": "列出或搜索邮件摘要（QQ 邮箱 / IMAP）",
                    "parameters": [
                        {"name": "folder_id", "in": "query", "schema": {"type": "string", "default": "inbox"}},
                        {"name": "query", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 20}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/mail/message": {
                "get": {
                    "operationId": "mail_read_message",
                    "summary": "读取邮件干净纯文本正文与附件列表",
                    "parameters": [
                        {"name": "message_id", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "max_chars", "in": "query", "schema": {"type": "integer", "default": 6000}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/gmail/labels": {
                "get": {
                    "operationId": "gmail_list_labels",
                    "summary": "列出谷歌邮箱（Gmail）标签与文件夹",
                    "parameters": [
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/gmail/messages": {
                "get": {
                    "operationId": "gmail_list_messages",
                    "summary": "列出或搜索谷歌邮箱（Gmail）邮件摘要",
                    "parameters": [
                        {"name": "folder_id", "in": "query", "schema": {"type": "string", "default": "INBOX"}},
                        {"name": "query", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 20}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/gmail/message": {
                "get": {
                    "operationId": "gmail_read_message",
                    "summary": "读取谷歌邮箱（Gmail）邮件干净纯文本正文与附件列表",
                    "parameters": [
                        {"name": "message_id", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "max_chars", "in": "query", "schema": {"type": "integer", "default": 6000}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/dingtalk/sessions": {
                "get": {
                    "operationId": "dingtalk_list_sessions",
                    "summary": "列出钉钉聊天会话",
                    "parameters": [
                        {"name": "keyword", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/dingtalk/messages": {
                "get": {
                    "operationId": "dingtalk_get_messages",
                    "summary": "获取指定钉钉会话消息",
                    "parameters": [
                        {"name": "cid", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}},
                        {"name": "offset", "in": "query", "schema": {"type": "integer", "default": 0}},
                        {"name": "since", "in": "query", "schema": {"type": "string"}},
                        {"name": "until", "in": "query", "schema": {"type": "string"}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/dingtalk/search": {
                "get": {
                    "operationId": "dingtalk_search_messages",
                    "summary": "搜索钉钉消息",
                    "parameters": [
                        {"name": "keyword", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "cid", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 30}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/wechat/sessions": {
                "get": {
                    "operationId": "wechat_list_sessions",
                    "summary": "列出微信（3.x/4.x）聊天会话",
                    "parameters": [
                        {"name": "keyword", "in": "query", "schema": {"type": "string"}},
                        {"name": "type", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/wechat/messages": {
                "get": {
                    "operationId": "wechat_get_messages",
                    "summary": "获取指定微信会话消息",
                    "parameters": [
                        {"name": "talker", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}},
                        {"name": "offset", "in": "query", "schema": {"type": "integer", "default": 0}},
                        {"name": "since", "in": "query", "schema": {"type": "string"}},
                        {"name": "until", "in": "query", "schema": {"type": "string"}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/wechat/search": {
                "get": {
                    "operationId": "wechat_search_messages",
                    "summary": "搜索微信消息",
                    "parameters": [
                        {"name": "keyword", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "talker", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 30}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/wechat/stats": {
                "get": {
                    "operationId": "wechat_get_stats",
                    "summary": "获取指定微信会话的统计分析报告",
                    "parameters": [
                        {"name": "talker", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "since", "in": "query", "schema": {"type": "string"}},
                        {"name": "until", "in": "query", "schema": {"type": "string"}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/qq/sessions": {
                "get": {
                    "operationId": "qq_list_sessions",
                    "summary": "列出 QQ（NTQQ）聊天会话",
                    "parameters": [
                        {"name": "keyword", "in": "query", "schema": {"type": "string"}},
                        {"name": "type", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/qq/messages": {
                "get": {
                    "operationId": "qq_get_messages",
                    "summary": "获取指定 QQ 会话消息",
                    "parameters": [
                        {"name": "session_id", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}},
                        {"name": "offset", "in": "query", "schema": {"type": "integer", "default": 0}},
                        {"name": "since", "in": "query", "schema": {"type": "string"}},
                        {"name": "until", "in": "query", "schema": {"type": "string"}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/qq/search": {
                "get": {
                    "operationId": "qq_search_messages",
                    "summary": "搜索 QQ 消息",
                    "parameters": [
                        {"name": "keyword", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "session_id", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 30}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/qq/stats": {
                "get": {
                    "operationId": "qq_get_stats",
                    "summary": "获取指定 QQ 会话的统计分析报告",
                    "parameters": [
                        {"name": "session_id", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "since", "in": "query", "schema": {"type": "string"}},
                        {"name": "until", "in": "query", "schema": {"type": "string"}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/v1/search": {
                "get": {
                    "operationId": "comm_search_all",
                    "summary": "跨平台同时搜索企微、钉钉聊天记录和 QQ 邮箱邮件",
                    "parameters": [
                        {"name": "keyword", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "limit_per_source", "in": "query", "schema": {"type": "integer", "default": 15}},
                        {"name": "uid", "in": "query", "schema": {"type": "string"}},
                        {"name": "account_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
        },
    }
