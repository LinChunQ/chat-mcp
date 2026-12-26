"""Gmail (Google Mail) client supporting both App Password (IMAP4_SSL) and Google OAuth 2.0 (Gmail REST API v1).

Zero heavy third-party dependencies — built on Python stdlib + `requests`:
  1. App Password Mode (IMAP4_SSL `imap.gmail.com:993`):
     - Fastest setup using a 16-digit Google App Password (no Google Cloud project needed)
     - Built-in pure-Python HTTP CONNECT & SOCKS5 proxy tunneling for `imaplib.IMAP4_SSL`
     - Read-only `SELECT ... readonly=True` (never alters server unread status)
     - Gmail `[Gmail]/...` folder & custom label mapping + `X-GM-RAW` server-side search
  2. Google OAuth 2.0 Mode (Gmail REST API v1, `gmail.readonly`):
     - Supports Desktop OAuth `credentials.json` import or manual Client ID + Client Secret
     - Browser OAuth 2.0 PKCE flow with loopback callback `http://127.0.0.1:<port>/api/gmail/callback`
     - Automatic silent access-token refresh via stored refresh token
     - Full Gmail search syntax (`from:`, `has:attachment`, `after:`, full-text), labels,
       inline `cid:` image embedding, attachment download, and exact RFC-822 `.eml` export
  3. Security, Caching & Exports:
     - Windows DPAPI per-user encryption for App Passwords, OAuth secrets & tokens
     - Local SQLite cache (`gmail_cache.db`) for instant folder/list/message rendering
     - Single `.eml` & attachment save, CSV list export, and batch archival export
       (`emails.csv`, `emails.json`, `emails.md`, `eml/*.eml`, `attachments/*`)
"""

from __future__ import annotations

import base64
import csv
import ctypes
import ctypes.wintypes as wt
import email
import email.policy
import hashlib
import html as html_lib
import imaplib
import io
import json
import logging
import os
import re
import secrets
import socket
import sqlite3
import ssl
import struct
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.header import decode_header
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Optional

import requests
from requests.adapters import HTTPAdapter

logger = logging.getLogger("chatmcp.platforms.gmail.manager")

GMAIL_IMAP_HOST = "imap.gmail.com"
GMAIL_IMAP_PORT = 993

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly email profile"

GMAIL_SYSTEM_LABEL_MAP = {
    "INBOX": ("收件箱", 0),
    "ALL": ("所有邮件", 1),
    "STARRED": ("已加星标", 2),
    "IMPORTANT": ("重要邮件", 3),
    "SENT": ("已发送", 4),
    "DRAFT": ("草稿箱", 5),
    "CATEGORY_PERSONAL": ("主要", 10),
    "CATEGORY_SOCIAL": ("社交", 11),
    "CATEGORY_PROMOTIONS": ("推广", 12),
    "CATEGORY_UPDATES": ("动态", 13),
    "CATEGORY_FORUMS": ("论坛", 14),
    "SPAM": ("垃圾邮件", 80),
    "TRASH": ("已删除", 90),
}

GMAIL_HIDDEN_SYSTEM_LABELS = {
    "UNREAD",
    "CHAT",
    "YELLOW_STAR",
    "BLUE_STAR",
    "RED_STAR",
    "ORANGE_STAR",
    "GREEN_STAR",
    "PURPLE_STAR",
}

GMAIL_IMAP_FOLDER_LABELS = {
    "inbox": ("收件箱", 0),
    "[gmail]/all mail": ("所有邮件", 1),
    "[gmail]/所有邮件": ("所有邮件", 1),
    "[gmail]/starred": ("已加星标", 2),
    "[gmail]/已加星标": ("已加星标", 2),
    "[gmail]/important": ("重要邮件", 3),
    "[gmail]/重要": ("重要邮件", 3),
    "[gmail]/sent mail": ("已发送", 4),
    "[gmail]/已发邮件": ("已发送", 4),
    "[gmail]/sent": ("已发送", 4),
    "[gmail]/drafts": ("草稿箱", 5),
    "[gmail]/草稿": ("草稿箱", 5),
    "[gmail]/spam": ("垃圾邮件", 80),
    "[gmail]/垃圾邮件": ("垃圾邮件", 80),
    "[gmail]/trash": ("已删除", 90),
    "[gmail]/已删除邮件": ("已删除", 90),
    "[gmail]/bin": ("已删除", 90),
}


# ---------------------------------------------------------------------------
# Windows DPAPI encryption helpers (fallback to base64 on non-Windows)
# ---------------------------------------------------------------------------

class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wt.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_protect(raw: bytes) -> bytes:
    if os.name != "nt":
        return b"PLAIN:" + base64.b64encode(raw)
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = _DATA_BLOB(len(raw), buf)
        blob_out = _DATA_BLOB()
        if not crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            "ChatMCPGmailCredentials",
            None,
            None,
            None,
            0x1,
            ctypes.byref(blob_out),
        ):
            raise OSError("CryptProtectData failed")
        try:
            encrypted = ctypes.string_at(blob_out.pbData, blob_out.cbData)
            return b"DPAPI:" + base64.b64encode(encrypted)
        finally:
            kernel32.LocalFree(blob_out.pbData)
    except Exception:
        logger.exception("DPAPI protect failed, falling back to plain base64")
        return b"PLAIN:" + base64.b64encode(raw)


def _dpapi_unprotect(stored: bytes) -> bytes:
    if stored.startswith(b"PLAIN:"):
        return base64.b64decode(stored[6:])
    if stored.startswith(b"DPAPI:") and os.name == "nt":
        raw = base64.b64decode(stored[6:])
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = _DATA_BLOB(len(raw), buf)
        blob_out = _DATA_BLOB()
        if not crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            None,
            None,
            None,
            0x1,
            ctypes.byref(blob_out),
        ):
            raise OSError("CryptUnprotectData failed")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            kernel32.LocalFree(blob_out.pbData)
    raise ValueError("Unsupported Gmail credential store format")


# ---------------------------------------------------------------------------
# Proxy detection & Pure-Python HTTP CONNECT / SOCKS5 IMAP4_SSL Tunneling
# ---------------------------------------------------------------------------

def normalize_proxy_url(proxy_url: str) -> str:
    val = (proxy_url or "").strip()
    if not val:
        return ""
    if "://" not in val:
        val = "http://" + val
    return val


def detect_system_proxy() -> str:
    """Detect active HTTP/HTTPS/SOCKS proxy from environment or Windows system settings."""
    for env_key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        v = (os.environ.get(env_key) or "").strip()
        if v:
            return normalize_proxy_url(v)
    try:
        proxies = urllib.request.getproxies()
        for key in ("https", "http", "all", "socks", "socks5"):
            v = (proxies.get(key) or "").strip()
            if v:
                return normalize_proxy_url(v)
    except Exception:
        pass
    return ""


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise OSError("代理服务器提前关闭了连接")
        buf.extend(chunk)
    return bytes(buf)


def _open_proxied_tcp(target_host: str, target_port: int, proxy_url: str, timeout: float = 20.0) -> socket.socket:
    """Establish a TCP tunnel to (target_host, target_port) via HTTP CONNECT or SOCKS5 proxy."""
    parsed = urllib.parse.urlparse(normalize_proxy_url(proxy_url))
    scheme = (parsed.scheme or "http").lower()
    proxy_host = parsed.hostname
    if not proxy_host:
        raise ValueError(f"无效的代理地址：{proxy_url}")
    default_port = 1080 if scheme.startswith("socks") else 8080
    proxy_port = parsed.port or default_port
    username = urllib.parse.unquote(parsed.username) if parsed.username else None
    password = urllib.parse.unquote(parsed.password) if parsed.password else None

    sock = socket.create_connection((proxy_host, proxy_port), timeout=timeout)
    try:
        if scheme in ("http", "https"):
            req_lines = [
                f"CONNECT {target_host}:{target_port} HTTP/1.1",
                f"Host: {target_host}:{target_port}",
                "Proxy-Connection: Keep-Alive",
            ]
            if username is not None:
                token = base64.b64encode(f"{username}:{password or ''}".encode("utf-8")).decode("ascii")
                req_lines.append(f"Proxy-Authorization: Basic {token}")
            raw_req = ("\r\n".join(req_lines) + "\r\n\r\n").encode("ascii")
            sock.sendall(raw_req)

            resp = bytearray()
            while b"\r\n\r\n" not in resp:
                chunk = sock.recv(4096)
                if not chunk:
                    raise OSError("HTTP 代理无响应")
                resp.extend(chunk)
                if len(resp) > 65536:
                    raise OSError("HTTP 代理响应头过大")
            status_line = bytes(resp).split(b"\r\n", 1)[0].decode("ascii", errors="replace")
            parts = status_line.split(" ", 2)
            if len(parts) < 2 or not parts[1].startswith("200"):
                raise OSError(f"HTTP 代理 CONNECT 隧道建立失败：{status_line}")
            return sock

        if scheme in ("socks5", "socks5h", "socks"):
            methods = b"\x00\x02" if username is not None else b"\x00"
            sock.sendall(b"\x05" + bytes([len(methods)]) + methods)
            ver, chosen = _recv_exact(sock, 2)
            if ver != 5 or chosen == 0xFF:
                raise OSError("SOCKS5 代理不支持当前认证方式")
            if chosen == 0x02:
                u_bytes = (username or "").encode("utf-8")
                p_bytes = (password or "").encode("utf-8")
                sock.sendall(b"\x01" + bytes([len(u_bytes)]) + u_bytes + bytes([len(p_bytes)]) + p_bytes)
                _, auth_status = _recv_exact(sock, 2)
                if auth_status != 0x00:
                    raise OSError("SOCKS5 代理用户名或密码认证失败")

            host_bytes = target_host.encode("idna")
            req = b"\x05\x01\x00\x03" + bytes([len(host_bytes)]) + host_bytes + struct.pack("!H", int(target_port))
            sock.sendall(req)
            rep_hdr = _recv_exact(sock, 4)
            if rep_hdr[0] != 5 or rep_hdr[1] != 0x00:
                raise OSError(f"SOCKS5 代理连接目标失败（错误码 {rep_hdr[1]}）")
            atyp = rep_hdr[3]
            if atyp == 1:
                _recv_exact(sock, 4 + 2)
            elif atyp == 3:
                dlen = _recv_exact(sock, 1)[0]
                _recv_exact(sock, dlen + 2)
            elif atyp == 4:
                _recv_exact(sock, 16 + 2)
            return sock

        raise ValueError(f"不支持的代理协议：{scheme}（请使用 http:// 或 socks5://）")
    except Exception:
        try:
            sock.close()
        except Exception:
            pass
        raise


class _ProxiedIMAP4_SSL(imaplib.IMAP4_SSL):
    """`imaplib.IMAP4_SSL` subclass with optional pure-Python HTTP CONNECT / SOCKS5 proxy support."""

    def __init__(
        self,
        host: str = GMAIL_IMAP_HOST,
        port: int = GMAIL_IMAP_PORT,
        *,
        ssl_context: Optional[ssl.SSLContext] = None,
        timeout: Optional[float] = 20.0,
        proxy_url: str = "",
    ):
        self._proxy_url = normalize_proxy_url(proxy_url)
        super().__init__(host=host, port=port, ssl_context=ssl_context, timeout=timeout)

    def _create_socket(self, timeout):
        if self._proxy_url:
            raw_sock = _open_proxied_tcp(
                self.host,
                int(self.port),
                self._proxy_url,
                timeout=float(timeout or 20.0),
            )
            return self.ssl_context.wrap_socket(raw_sock, server_hostname=self.host)
        return super()._create_socket(timeout)


# ---------------------------------------------------------------------------
# Email / IMAP / Base64URL Utility Helpers
# ---------------------------------------------------------------------------

def _b64url_decode(data: str) -> bytes:
    if not data:
        return b""
    s = data.strip()
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode((s + pad).encode("ascii"))


def imap_utf7_decode(text: str) -> str:
    """Decode IMAP Modified UTF-7 (RFC 3501 Section 5.1.3) mailbox names."""
    if not text or "&" not in text:
        return text
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] != "&":
            out.append(text[i])
            i += 1
            continue
        end = text.find("-", i + 1)
        if end == -1:
            out.append(text[i:])
            break
        if end == i + 1:
            out.append("&")
        else:
            b64 = text[i + 1 : end].replace(",", "/")
            pad = "=" * (-len(b64) % 4)
            try:
                raw = base64.b64decode((b64 + pad).encode("ascii"))
                out.append(raw.decode("utf-16-be", errors="replace"))
            except Exception:
                out.append(text[i : end + 1])
        i = end + 1
    return "".join(out)


def _decode_mime_header(val: Optional[str]) -> str:
    if not val:
        return ""
    parts: list[str] = []
    try:
        for chunk, charset in decode_header(str(val)):
            if isinstance(chunk, bytes):
                enc = (charset or "utf-8").strip().lower()
                if enc in ("unknown-8bit", "x-unknown", "default"):
                    enc = "utf-8"
                try:
                    parts.append(chunk.decode(enc, errors="replace"))
                except LookupError:
                    parts.append(chunk.decode("utf-8", errors="replace"))
            else:
                parts.append(str(chunk))
    except Exception:
        return str(val).strip()
    return "".join(parts).replace("\r", " ").replace("\n", " ").strip()


def _parse_addr_list(header_val: Optional[str]) -> list[tuple[str, str]]:
    if not header_val:
        return []
    pairs = getaddresses([str(header_val)])
    out: list[tuple[str, str]] = []
    for raw_name, addr in pairs:
        name = _decode_mime_header(raw_name).strip().strip('"')
        addr_clean = (addr or "").strip()
        if name or addr_clean:
            out.append((name, addr_clean))
    return out


def _format_addr_pairs(pairs: list[tuple[str, str]]) -> str:
    items = []
    for name, addr in pairs:
        if name and addr and name.lower() != addr.lower():
            items.append(f"{name} <{addr}>")
        else:
            items.append(addr or name)
    return "; ".join(x for x in items if x)


def _parse_email_date(date_val: Optional[str], fallback_ms: Optional[str] = None) -> str:
    if date_val:
        try:
            dt = parsedate_to_datetime(str(date_val))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone().isoformat()
        except Exception:
            pass
    if fallback_ms:
        try:
            ts = int(fallback_ms) / 1000.0
            return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat()
        except Exception:
            pass
    return str(date_val or "").strip()


def _safe_filename(name: str, fallback: str = "file", max_len: int = 80) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (name or "").strip()).strip(". ")
    if not cleaned:
        return fallback
    return cleaned[:max_len]


def _quote_imap_mailbox(name: str) -> str:
    escaped = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _parse_imap_list_line(raw_line: bytes) -> Optional[tuple[str, str]]:
    line = raw_line.decode("ascii", errors="replace").strip()
    m = re.match(r'^\(([^)]*)\)\s+(?:"([^"]*)"|NIL)\s+(.+)$', line)
    if not m:
        return None
    flags = m.group(1) or ""
    mailbox = m.group(3).strip()
    if mailbox.startswith('"') and mailbox.endswith('"') and len(mailbox) >= 2:
        mailbox = mailbox[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return flags, mailbox


def _extract_part_text(part: email.message.Message) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        raw = part.get_payload()
        return raw if isinstance(raw, str) else ""
    charset = (part.get_content_charset() or "").strip().lower()
    candidates = [c for c in (charset, "utf-8", "gb18030", "latin-1") if c]
    for enc in candidates:
        try:
            return payload.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return payload.decode("utf-8", errors="replace")


def _strip_html_preview(html_text: str, max_len: int = 200) -> str:
    if not html_text:
        return ""
    cleaned = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", html_text)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html_lib.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def _html_to_clean_text(html_text: str) -> str:
    if not html_text:
        return ""
    text = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", "", html_text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|li|tr|h[1-6]|blockquote)>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_lib.unescape(text)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    out: list[str] = []
    blank = 0
    for ln in lines:
        if not ln:
            blank += 1
            if blank <= 1:
                out.append("")
        else:
            blank = 0
            out.append(ln)
    return "\n".join(out).strip()


def _inline_cid_images(html: str, inline_map: dict[str, tuple[str, str]]) -> str:
    if not html or not inline_map:
        return html

    def _repl(match: re.Match) -> str:
        quote_char = match.group(1) or ""
        raw_cid = match.group(2).strip()
        decoded = urllib.parse.unquote(raw_cid).strip("<>").strip()
        hit = (
            inline_map.get(decoded.lower())
            or inline_map.get(raw_cid.lower())
            or inline_map.get(decoded.split("@")[0].lower())
        )
        if not hit:
            return match.group(0)
        ctype, b64_data = hit
        return f"src={quote_char}data:{ctype};base64,{b64_data}{quote_char}"

    return re.sub(
        r"""src\s*=\s*(["']?)cid:([^"'\s>]+)\1""",
        _repl,
        html,
        flags=re.IGNORECASE,
    )


def _gmail_imap_error_hint(exc: Exception, proxy_url: str = "") -> str:
    msg = str(exc)
    low = msg.lower()
    if any(k in low for k in ("invalid credentials", "application-specific", "web login", "auth", "login", "password")):
        return (
            f"Gmail IMAP 登录失败：{msg}。"
            "请确认：1) Google 账号已开启「两步验证」并生成了 16 位「应用专用密码」（myaccount.google.com/apppasswords）；"
            "2) 密码栏填写的是应用专用密码，而非 Google 登录密码；"
            "3) 已在 Gmail 网页版设置中开启 IMAP 访问。"
        )
    if any(k in low for k in ("timed out", "timeout", "10060", "10061", "getaddrinfo", "connection refused", "reset")):
        proxy_tip = f"（当前代理：{proxy_url}）" if proxy_url else "（当前未配置代理，国内网络请填写本地 HTTP/SOCKS5 代理，如 http://127.0.0.1:7890）"
        return f"无法连接 imap.gmail.com:993：{msg} {proxy_tip}"
    return f"Gmail IMAP 错误：{msg}"


def _split_imap_message_id(message_id: str) -> tuple[str, str]:
    raw = (message_id or "").strip()
    if raw.startswith("imap::"):
        raw = raw[6:]
    if "::" in raw:
        folder, uid = raw.rsplit("::", 1)
        return folder or "INBOX", uid.strip()
    return "INBOX", raw


def _strip_api_message_id(message_id: str) -> str:
    raw = (message_id or "").strip()
    if raw.startswith("api::"):
        return raw[5:]
    return raw


def parse_google_credentials_json(raw_json: str) -> tuple[str, str]:
    """Extract (client_id, client_secret) from Google Cloud OAuth credentials.json text."""
    obj = json.loads(raw_json)
    if not isinstance(obj, dict):
        raise ValueError("credentials.json 格式无效：应为 JSON 对象")
    section = obj.get("installed") or obj.get("web") or obj
    if not isinstance(section, dict):
        raise ValueError("credentials.json 缺少 installed/web 配置段")
    cid = str(section.get("client_id") or "").strip()
    csec = str(section.get("client_secret") or "").strip()
    if not cid:
        raise ValueError("credentials.json 中未找到 client_id")
    return cid, csec


# ---------------------------------------------------------------------------
# GmailManager
# ---------------------------------------------------------------------------

class GmailManager:
    """Unified multi-account Gmail manager supporting IMAP4_SSL (App Password) & OAuth 2.0 REST API."""

    def __init__(self, app_dir: Path, data_root: Path):
        self.app_dir = app_dir.resolve()
        self.data_root = data_root.resolve()
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.cred_file = self.data_root / "gmail_accounts.dpapi"
        self.oauth_config_file = self.data_root / "gmail_oauth_config.dpapi"
        self.cache_db_path = self.data_root / "gmail_cache.db"

        self._lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._refresh_lock = threading.Lock()
        self._http = requests.Session()
        adapter = HTTPAdapter(pool_connections=12, pool_maxsize=12)
        self._http.mount("https://", adapter)
        self._http.mount("http://", adapter)

        self._init_cache_db()
        self._oauth_config: dict = self._load_oauth_config()
        self._store: dict = self._load_accounts()

        self._pending_pkce: Optional[dict] = None
        self._auth_flow: dict = {
            "status": "idle",  # idle | waiting_browser | success | error
            "message": "",
            "auth_url": "",
            "account_email": "",
            "updated_at": 0.0,
        }

    # ------------------------------------------------------------------
    # Local SQLite cache
    # ------------------------------------------------------------------

    def _init_cache_db(self) -> None:
        conn = None
        try:
            conn = sqlite3.connect(self.cache_db_path)
            conn.execute(
                """CREATE TABLE IF NOT EXISTS gmail_cache (
                    account_id TEXT NOT NULL,
                    cache_key TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (account_id, cache_key)
                )"""
            )
            conn.commit()
        except sqlite3.Error:
            logger.exception("Failed to initialize gmail_cache.db")
        finally:
            if conn is not None:
                conn.close()

    def _cache_get(self, account_id: str, cache_key: str, max_age: Optional[float] = None) -> Optional[dict]:
        if not account_id:
            return None
        conn = None
        try:
            with self._cache_lock:
                conn = sqlite3.connect(self.cache_db_path)
                row = conn.execute(
                    "SELECT payload, updated_at FROM gmail_cache WHERE account_id=? AND cache_key=?",
                    (account_id, cache_key),
                ).fetchone()
            if not row:
                return None
            if max_age is not None and (time.time() - float(row[1])) > max_age:
                return None
            return json.loads(row[0])
        except Exception:
            return None
        finally:
            if conn is not None:
                conn.close()

    def _cache_set(self, account_id: str, cache_key: str, payload: dict) -> None:
        if not account_id:
            return
        conn = None
        try:
            raw = json.dumps(payload, ensure_ascii=False)
            with self._cache_lock:
                conn = sqlite3.connect(self.cache_db_path)
                conn.execute(
                    "INSERT OR REPLACE INTO gmail_cache (account_id, cache_key, payload, updated_at) VALUES (?, ?, ?, ?)",
                    (account_id, cache_key, raw, time.time()),
                )
                conn.commit()
        except Exception:
            pass
        finally:
            if conn is not None:
                conn.close()

    def _cache_clear_account(self, account_id: str) -> None:
        if not account_id:
            return
        conn = None
        try:
            with self._cache_lock:
                conn = sqlite3.connect(self.cache_db_path)
                conn.execute("DELETE FROM gmail_cache WHERE account_id=?", (account_id,))
                conn.commit()
        except Exception:
            pass
        finally:
            if conn is not None:
                conn.close()

    # ------------------------------------------------------------------
    # Encrypted config & credential persistence (Windows DPAPI)
    # ------------------------------------------------------------------

    def _load_oauth_config(self) -> dict:
        base = {
            "client_id": os.environ.get("GMAIL_CLIENT_ID", "").strip(),
            "client_secret": os.environ.get("GMAIL_CLIENT_SECRET", "").strip(),
            "proxy_url": normalize_proxy_url(os.environ.get("GMAIL_PROXY", "")),
        }
        if self.oauth_config_file.is_file():
            try:
                raw = _dpapi_unprotect(self.oauth_config_file.read_bytes())
                saved = json.loads(raw.decode("utf-8"))
                if isinstance(saved, dict):
                    for k in ("client_id", "client_secret", "proxy_url"):
                        if saved.get(k) is not None:
                            base[k] = str(saved[k]).strip()
            except Exception:
                logger.exception("Failed to read gmail_oauth_config.dpapi")
        base["proxy_url"] = normalize_proxy_url(base["proxy_url"])
        return base

    def _save_oauth_config_locked(self) -> None:
        raw = json.dumps(self._oauth_config, ensure_ascii=False).encode("utf-8")
        protected = _dpapi_protect(raw)
        tmp = self.oauth_config_file.with_suffix(".dpapi.tmp")
        tmp.write_bytes(protected)
        os.replace(tmp, self.oauth_config_file)

    def save_oauth_config(
        self,
        client_id: str = "",
        client_secret: str = "",
        credentials_json: str = "",
        proxy_url: Optional[str] = None,
    ) -> dict:
        cid = (client_id or "").strip()
        csec = (client_secret or "").strip()
        if credentials_json and credentials_json.strip():
            cid, csec = parse_google_credentials_json(credentials_json.strip())
        if not cid:
            raise ValueError("请填写 Google OAuth Client ID 或粘贴 credentials.json 内容")

        with self._lock:
            self._oauth_config["client_id"] = cid
            if csec or credentials_json.strip():
                self._oauth_config["client_secret"] = csec
            if proxy_url is not None:
                self._oauth_config["proxy_url"] = normalize_proxy_url(proxy_url)
            self._save_oauth_config_locked()
            return self._public_oauth_config_locked()

    def set_default_proxy(self, proxy_url: str) -> str:
        norm = normalize_proxy_url(proxy_url)
        with self._lock:
            self._oauth_config["proxy_url"] = norm
            self._save_oauth_config_locked()
        return norm

    def _public_oauth_config_locked(self) -> dict:
        csec = self._oauth_config.get("client_secret") or ""
        return {
            "client_id": self._oauth_config.get("client_id") or "",
            "has_client_secret": bool(csec),
            "client_secret_hint": (csec[:4] + "••••" + csec[-4:]) if len(csec) > 8 else ("••••" if csec else ""),
            "proxy_url": self._oauth_config.get("proxy_url") or "",
        }

    def _load_accounts(self) -> dict:
        empty = {"accounts": {}, "active_id": ""}
        if not self.cred_file.is_file():
            return empty
        try:
            raw = _dpapi_unprotect(self.cred_file.read_bytes())
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, dict) and isinstance(data.get("accounts"), dict):
                return {
                    "accounts": data["accounts"],
                    "active_id": str(data.get("active_id") or ""),
                }
        except Exception:
            logger.exception("Failed to decrypt gmail_accounts.dpapi")
        return empty

    def _save_accounts_locked(self) -> None:
        raw = json.dumps(self._store, ensure_ascii=False).encode("utf-8")
        protected = _dpapi_protect(raw)
        tmp = self.cred_file.with_suffix(".dpapi.tmp")
        tmp.write_bytes(protected)
        os.replace(tmp, self.cred_file)

    # ------------------------------------------------------------------
    # Proxy helpers
    # ------------------------------------------------------------------

    def _effective_proxy(self, account_rec: Optional[dict] = None, explicit_proxy: Optional[str] = None) -> str:
        if explicit_proxy is not None and explicit_proxy.strip():
            return normalize_proxy_url(explicit_proxy)
        if account_rec and account_rec.get("proxy_url"):
            return normalize_proxy_url(str(account_rec["proxy_url"]))
        with self._lock:
            cfg_proxy = self._oauth_config.get("proxy_url") or ""
        if cfg_proxy:
            return normalize_proxy_url(cfg_proxy)
        return detect_system_proxy()

    def _requests_proxies(self, proxy_url: str) -> Optional[dict[str, str]]:
        norm = normalize_proxy_url(proxy_url)
        if not norm:
            return None
        return {"http": norm, "https": norm}

    def _http_request(
        self,
        method: str,
        url: str,
        *,
        proxy_url: str = "",
        headers: Optional[dict] = None,
        params: Optional[dict] = None,
        data: Optional[dict] = None,
        timeout: int = 25,
    ) -> requests.Response:
        proxies = self._requests_proxies(proxy_url)
        try:
            return self._http.request(
                method,
                url,
                headers=headers,
                params=params,
                data=data,
                proxies=proxies,
                timeout=timeout,
            )
        except requests.exceptions.InvalidSchema as exc:
            if "socks" in str(exc).lower():
                raise RuntimeError(
                    "OAuth / Gmail REST API 需要 HTTP 代理（如 http://127.0.0.1:7890）；"
                    "若使用 Clash / v2ray 混合端口，请将代理前缀由 socks5:// 改为 http://"
                ) from exc
            raise
        except requests.exceptions.RequestException as exc:
            proxy_tip = f"（当前代理：{proxy_url}）" if proxy_url else "（国内网络请在 Gmail 设置中填写本地代理，如 http://127.0.0.1:7890）"
            raise RuntimeError(f"请求 Google API 失败：{exc} {proxy_tip}") from exc

    # ------------------------------------------------------------------
    # Account & status management
    # ------------------------------------------------------------------

    def get_accounts_summary(self) -> list[dict]:
        with self._lock:
            items = []
            for aid, info in self._store["accounts"].items():
                items.append(
                    {
                        "id": aid,
                        "display_name": info.get("display_name") or info.get("email") or aid,
                        "email": info.get("email") or aid,
                        "auth_mode": info.get("auth_mode") or "imap",  # "imap" | "oauth"
                        "proxy_url": info.get("proxy_url") or "",
                        "imap_host": info.get("imap_host") or GMAIL_IMAP_HOST,
                        "imap_port": int(info.get("imap_port") or GMAIL_IMAP_PORT),
                        "authorized_at": info.get("authorized_at") or 0.0,
                        "has_refresh_token": bool(info.get("refresh_token")),
                    }
                )
            items.sort(key=lambda x: x["authorized_at"], reverse=True)
            return items

    def get_active_account_id(self) -> str:
        with self._lock:
            active = self._store.get("active_id", "")
            if active and active in self._store["accounts"]:
                return active
            keys = list(self._store["accounts"].keys())
            if keys:
                self._store["active_id"] = keys[0]
                return keys[0]
            return ""

    def select_account(self, account_id: str) -> bool:
        with self._lock:
            if account_id not in self._store["accounts"]:
                return False
            self._store["active_id"] = account_id
            self._save_accounts_locked()
            return True

    def sign_out(self, account_id: Optional[str] = None) -> dict:
        with self._lock:
            target = account_id or self._store.get("active_id", "")
            removed = False
            if target and target in self._store["accounts"]:
                del self._store["accounts"][target]
                removed = True
            if self._store.get("active_id") == target:
                keys = list(self._store["accounts"].keys())
                self._store["active_id"] = keys[0] if keys else ""
            self._save_accounts_locked()
        if target:
            self._cache_clear_account(target)
        return {"success": removed, "active_account_id": self.get_active_account_id()}

    def get_status(self, default_callback_url: str = "") -> dict:
        with self._lock:
            oauth_cfg = self._public_oauth_config_locked()
            flow = dict(self._auth_flow)
        accounts = self.get_accounts_summary()
        active_id = self.get_active_account_id()
        return {
            "provider": "gmail",
            "accounts": accounts,
            "active_account_id": active_id,
            "authorized": bool(accounts),
            "dpapi_protected": os.name == "nt",
            "oauth_config": oauth_cfg,
            "default_callback_url": default_callback_url,
            "detected_system_proxy": detect_system_proxy(),
            "auth_flow": flow,
        }

    def _get_account_record(self, account_id: Optional[str] = None) -> dict:
        aid = account_id or self.get_active_account_id()
        if not aid:
            raise RuntimeError("尚未连接任何 Gmail 账号，请先在【谷歌邮箱 Gmail】页使用应用专用密码或 Google OAuth 登录。")
        with self._lock:
            rec = dict(self._store["accounts"].get(aid) or {})
        if not rec:
            raise RuntimeError(f"Gmail 账号不存在：{aid}")
        return rec

    # ------------------------------------------------------------------
    # Mode 1: App Password (IMAP4_SSL)
    # ------------------------------------------------------------------

    def _connect_imap(
        self,
        email_addr: str,
        app_password: str,
        imap_host: str = GMAIL_IMAP_HOST,
        imap_port: int = GMAIL_IMAP_PORT,
        proxy_url: str = "",
        timeout: int = 20,
    ) -> _ProxiedIMAP4_SSL:
        ctx = ssl.create_default_context()
        try:
            conn = _ProxiedIMAP4_SSL(
                host=imap_host,
                port=int(imap_port),
                ssl_context=ctx,
                timeout=timeout,
                proxy_url=proxy_url,
            )
            typ, _ = conn.login(email_addr, app_password)
            if typ != "OK":
                try:
                    conn.logout()
                except Exception:
                    pass
                raise RuntimeError("IMAP 登录未返回 OK")
            return conn
        except Exception as exc:
            raise RuntimeError(_gmail_imap_error_hint(exc, proxy_url)) from exc

    def login_imap_account(
        self,
        email_addr: str,
        app_password: str,
        display_name: str = "",
        proxy_url: str = "",
        imap_host: str = GMAIL_IMAP_HOST,
        imap_port: int = GMAIL_IMAP_PORT,
    ) -> dict:
        email_clean = (email_addr or "").strip()
        pwd_clean = re.sub(r"\s+", "", app_password or "")
        if not email_clean or "@" not in email_clean:
            raise ValueError("请输入完整的 Gmail 邮箱地址（例如：yourname@gmail.com）")
        if not pwd_clean:
            raise ValueError("请输入 16 位 Google 应用专用密码")

        host = (imap_host or "").strip() or GMAIL_IMAP_HOST
        port = int(imap_port or GMAIL_IMAP_PORT)
        eff_proxy = normalize_proxy_url(proxy_url) if proxy_url is not None else ""
        connect_proxy = eff_proxy or self._effective_proxy()

        conn = self._connect_imap(
            email_addr=email_clean,
            app_password=pwd_clean,
            imap_host=host,
            imap_port=port,
            proxy_url=connect_proxy,
        )
        try:
            conn.logout()
        except Exception:
            pass

        account_id = email_clean.lower()
        label = (display_name or "").strip() or email_clean.split("@")[0]
        record = {
            "id": account_id,
            "email": email_clean,
            "display_name": label,
            "auth_mode": "imap",
            "app_password": pwd_clean,
            "imap_host": host,
            "imap_port": port,
            "proxy_url": eff_proxy,
            "authorized_at": time.time(),
        }
        with self._lock:
            self._store["accounts"][account_id] = record
            self._store["active_id"] = account_id
            if eff_proxy and not self._oauth_config.get("proxy_url"):
                self._oauth_config["proxy_url"] = eff_proxy
                self._save_oauth_config_locked()
            self._save_accounts_locked()
        self._cache_clear_account(account_id)
        return {
            "id": account_id,
            "email": email_clean,
            "display_name": label,
            "auth_mode": "imap",
            "proxy_url": eff_proxy,
        }

    # ------------------------------------------------------------------
    # Mode 2: Google OAuth 2.0 (PKCE + Gmail REST API v1)
    # ------------------------------------------------------------------

    def cancel_oauth(self) -> dict:
        with self._lock:
            self._pending_pkce = None
            self._auth_flow = {
                "status": "idle",
                "message": "已取消授权",
                "auth_url": "",
                "account_email": "",
                "updated_at": time.time(),
            }
            return dict(self._auth_flow)

    def start_oauth_browser_auth(self, default_callback_url: str, proxy_url: Optional[str] = None) -> dict:
        with self._lock:
            client_id = (self._oauth_config.get("client_id") or "").strip()
            client_secret = (self._oauth_config.get("client_secret") or "").strip()
            saved_proxy = self._oauth_config.get("proxy_url") or ""
        if not client_id:
            raise ValueError("请先在下方填写 Google Cloud OAuth Client ID（或粘贴 credentials.json）并保存。")
        if not default_callback_url:
            raise ValueError("缺少本地 OAuth 回调地址")

        eff_proxy = normalize_proxy_url(proxy_url) if (proxy_url is not None and proxy_url.strip()) else saved_proxy
        verifier = secrets.token_urlsafe(48)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
            .rstrip(b"=")
            .decode("ascii")
        )
        state = secrets.token_urlsafe(24)
        params = {
            "client_id": client_id,
            "redirect_uri": default_callback_url,
            "response_type": "code",
            "scope": GMAIL_READONLY_SCOPE,
            "access_type": "offline",
            "prompt": "consent select_account",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        auth_url = f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"

        with self._lock:
            self._pending_pkce = {
                "state": state,
                "verifier": verifier,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": default_callback_url,
                "proxy_url": eff_proxy,
                "created_at": time.time(),
            }
            self._auth_flow = {
                "status": "waiting_browser",
                "message": "已在系统浏览器打开 Google 登录授权页，请完成登录并同意只读访问 Gmail...",
                "auth_url": auth_url,
                "account_email": "",
                "updated_at": time.time(),
            }
            return dict(self._auth_flow)

    def handle_oauth_callback(
        self,
        code: str = "",
        state: str = "",
        error: str = "",
        error_description: str = "",
    ) -> tuple[bool, str]:
        with self._lock:
            pending = self._pending_pkce
            self._pending_pkce = None

        if error:
            msg = f"Google 授权被拒绝或失败：{error} {error_description}".strip()
            with self._lock:
                self._auth_flow.update({"status": "error", "message": msg, "updated_at": time.time()})
            return False, msg

        if not pending or not code or state != pending.get("state"):
            msg = "Google 授权回调无效或已过期，请返回桌面应用重新点击授权。"
            with self._lock:
                self._auth_flow.update({"status": "error", "message": msg, "updated_at": time.time()})
            return False, msg

        try:
            proxy_url = pending.get("proxy_url") or self._effective_proxy()
            token_payload = {
                "client_id": pending["client_id"],
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": pending["redirect_uri"],
                "code_verifier": pending["verifier"],
            }
            if pending.get("client_secret"):
                token_payload["client_secret"] = pending["client_secret"]

            resp = self._http_request(
                "POST",
                GOOGLE_TOKEN_URL,
                proxy_url=proxy_url,
                data=token_payload,
                timeout=25,
            )
            data = resp.json()
            if resp.status_code != 200 or "access_token" not in data:
                err_msg = data.get("error_description") or data.get("error") or resp.text[:240]
                raise RuntimeError(err_msg)

            access_token = data["access_token"]
            expires_at = time.time() + int(data.get("expires_in") or 3600)

            # Fetch Gmail profile & display name
            email_addr = ""
            display_name = ""
            prof_resp = self._http_request(
                "GET",
                f"{GMAIL_API_BASE}/profile",
                proxy_url=proxy_url,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=20,
            )
            if prof_resp.status_code == 200:
                email_addr = (prof_resp.json().get("emailAddress") or "").strip()

            try:
                ui_resp = self._http_request(
                    "GET",
                    GOOGLE_USERINFO_URL,
                    proxy_url=proxy_url,
                    headers={"Authorization": f"Bearer {access_token}"},
                    timeout=15,
                )
                if ui_resp.status_code == 200:
                    ui = ui_resp.json()
                    email_addr = email_addr or (ui.get("email") or "").strip()
                    display_name = (ui.get("name") or "").strip()
            except Exception:
                pass

            if not email_addr:
                raise RuntimeError("未能获取 Google 邮箱地址（请确认已勾选 gmail.readonly 权限）")
            if not display_name:
                display_name = email_addr.split("@")[0]

            account_id = email_addr.lower()
            with self._lock:
                existing = self._store["accounts"].get(account_id) or {}
                refresh_token = data.get("refresh_token") or existing.get("refresh_token") or ""
                record = {
                    "id": account_id,
                    "email": email_addr,
                    "display_name": display_name,
                    "auth_mode": "oauth",
                    "client_id": pending["client_id"],
                    "client_secret": pending.get("client_secret") or "",
                    "access_token": access_token,
                    "refresh_token": refresh_token,
                    "expires_at": expires_at,
                    "proxy_url": pending.get("proxy_url") or "",
                    "authorized_at": time.time(),
                }
                self._store["accounts"][account_id] = record
                self._store["active_id"] = account_id
                self._save_accounts_locked()
                self._auth_flow = {
                    "status": "success",
                    "message": f"Gmail 授权成功：{display_name} ({email_addr})",
                    "auth_url": "",
                    "account_email": email_addr,
                    "updated_at": time.time(),
                }
            self._cache_clear_account(account_id)
            return True, f"已成功授权 Gmail：{display_name} ({email_addr})"
        except Exception as exc:
            logger.exception("Gmail OAuth2 callback failed")
            msg = f"换取 Google 令牌失败：{exc}"
            with self._lock:
                self._auth_flow.update({"status": "error", "message": msg, "updated_at": time.time()})
            return False, msg

    def _ensure_oauth_access_token(self, rec: dict, force_refresh: bool = False) -> str:
        aid = rec.get("id") or ""
        with self._refresh_lock:
            now = time.time()
            with self._lock:
                live = dict(self._store["accounts"].get(aid) or rec)
            if not force_refresh and live.get("access_token") and float(live.get("expires_at") or 0) > now + 120:
                rec["access_token"] = live["access_token"]
                rec["expires_at"] = live["expires_at"]
                return str(live["access_token"])

            refresh_token = live.get("refresh_token") or ""
            if not refresh_token:
                raise RuntimeError(f"Gmail ({live.get('email')}) 访问令牌已过期且无 refresh_token，请重新授权。")

            proxy_url = self._effective_proxy(live)
            payload = {
                "client_id": live.get("client_id") or self._oauth_config.get("client_id") or "",
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            }
            csec = live.get("client_secret") or self._oauth_config.get("client_secret") or ""
            if csec:
                payload["client_secret"] = csec

            resp = self._http_request("POST", GOOGLE_TOKEN_URL, proxy_url=proxy_url, data=payload, timeout=25)
            data = resp.json()
            if resp.status_code != 200 or "access_token" not in data:
                err = data.get("error_description") or data.get("error") or resp.text[:200]
                raise RuntimeError(f"刷新 Gmail 令牌失败：{err}（请重新授权）")

            new_token = data["access_token"]
            new_exp = time.time() + int(data.get("expires_in") or 3600)
            with self._lock:
                stored = self._store["accounts"].get(aid)
                if stored:
                    stored["access_token"] = new_token
                    stored["expires_at"] = new_exp
                    if data.get("refresh_token"):
                        stored["refresh_token"] = data["refresh_token"]
                    self._save_accounts_locked()
            rec["access_token"] = new_token
            rec["expires_at"] = new_exp
            return new_token

    def _gmail_api_get(self, rec: dict, path: str, params: Optional[dict] = None) -> dict:
        token = self._ensure_oauth_access_token(rec)
        proxy_url = self._effective_proxy(rec)
        url = f"{GMAIL_API_BASE}/{path.lstrip('/')}"
        resp = self._http_request(
            "GET",
            url,
            proxy_url=proxy_url,
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=25,
        )
        if resp.status_code == 401:
            token = self._ensure_oauth_access_token(rec, force_refresh=True)
            resp = self._http_request(
                "GET",
                url,
                proxy_url=proxy_url,
                headers={"Authorization": f"Bearer {token}"},
                params=params,
                timeout=25,
            )
        if resp.status_code != 200:
            try:
                err_obj = resp.json().get("error") or {}
                err_msg = err_obj.get("message") or resp.text[:240]
            except Exception:
                err_msg = resp.text[:240]
            raise RuntimeError(f"Gmail API 调用失败 ({resp.status_code})：{err_msg}")
        return resp.json()

    # ------------------------------------------------------------------
    # Unified Public API: Folders / Labels
    # ------------------------------------------------------------------

    def list_folders(self, account_id: Optional[str] = None, use_cache: bool = False) -> list[dict]:
        aid = account_id or self.get_active_account_id()
        if use_cache and aid:
            cached = self._cache_get(aid, "folders")
            if cached and isinstance(cached.get("folders"), list):
                return cached["folders"]

        rec = self._get_account_record(aid)
        aid = rec["id"]
        if rec.get("auth_mode") == "oauth":
            folders = self._oauth_list_labels(rec)
        else:
            folders = self._imap_list_folders(rec)

        if aid:
            self._cache_set(aid, "folders", {"folders": folders})
        return folders

    def _oauth_list_labels(self, rec: dict) -> list[dict]:
        data = self._gmail_api_get(rec, "labels")
        raw_labels = data.get("labels") or []
        visible_ids: list[tuple[str, str, str, int]] = []
        for lb in raw_labels:
            lid = str(lb.get("id") or "")
            name = str(lb.get("name") or lid)
            ltype = str(lb.get("type") or "user")
            if not lid or lid in GMAIL_HIDDEN_SYSTEM_LABELS:
                continue
            if lid in GMAIL_SYSTEM_LABEL_MAP:
                zh_label, order = GMAIL_SYSTEM_LABEL_MAP[lid]
            else:
                zh_label, order = name, 50
            visible_ids.append((lid, name, zh_label, order))

        # Fetch counts concurrently for top 24 labels
        visible_ids.sort(key=lambda x: (x[3], x[2].lower()))
        top_labels = visible_ids[:24]
        counts: dict[str, tuple[int, int]] = {}

        def _fetch_one(lid: str) -> tuple[str, int, int]:
            try:
                det = self._gmail_api_get(rec, f"labels/{urllib.parse.quote(lid, safe='')}")
                return lid, int(det.get("messagesTotal") or 0), int(det.get("messagesUnread") or 0)
            except Exception:
                return lid, 0, 0

        with ThreadPoolExecutor(max_workers=6) as pool:
            for lid, tot, un in pool.map(lambda item: _fetch_one(item[0]), top_labels):
                counts[lid] = (tot, un)

        folders: list[dict] = []
        for lid, name, zh_label, order in top_labels:
            tot, un = counts.get(lid, (0, 0))
            folders.append(
                {
                    "id": lid,
                    "display_name": name,
                    "label": zh_label,
                    "total_count": tot,
                    "unread_count": un,
                    "_order": order,
                }
            )

        # Add virtual "ALL" label right after INBOX for convenient full-mailbox browsing
        total_all = 0
        try:
            prof = self._gmail_api_get(rec, "profile")
            total_all = int(prof.get("messagesTotal") or 0)
        except Exception:
            pass
        folders.append(
            {
                "id": "ALL",
                "display_name": "All Mail",
                "label": "所有邮件",
                "total_count": total_all,
                "unread_count": 0,
                "_order": 1,
            }
        )
        folders.sort(key=lambda x: (x["_order"], x["label"].lower()))
        for f in folders:
            f.pop("_order", None)
        return folders

    def _imap_list_folders(self, rec: dict) -> list[dict]:
        conn = self._connect_imap(
            email_addr=rec["email"],
            app_password=rec["app_password"],
            imap_host=rec.get("imap_host") or GMAIL_IMAP_HOST,
            imap_port=int(rec.get("imap_port") or GMAIL_IMAP_PORT),
            proxy_url=self._effective_proxy(rec),
        )
        folders: list[dict] = []
        try:
            typ, raw_list = conn.list()
            if typ != "OK" or not raw_list:
                return []
            seen: set[str] = set()
            for item in raw_list:
                if not isinstance(item, bytes):
                    continue
                parsed = _parse_imap_list_line(item)
                if not parsed:
                    continue
                flags, raw_mailbox = parsed
                low_flags = flags.lower()
                if "\\noselect" in low_flags:
                    continue
                if raw_mailbox in seen:
                    continue
                seen.add(raw_mailbox)

                decoded = imap_utf7_decode(raw_mailbox).strip()
                mapped = GMAIL_IMAP_FOLDER_LABELS.get(decoded.lower())
                if mapped:
                    label, order = mapped
                elif "\\sent" in low_flags:
                    label, order = "已发送", 4
                elif "\\drafts" in low_flags:
                    label, order = "草稿箱", 5
                elif "\\all" in low_flags:
                    label, order = "所有邮件", 1
                elif "\\flagged" in low_flags:
                    label, order = "已加星标", 2
                elif "\\important" in low_flags:
                    label, order = "重要邮件", 3
                elif "\\junk" in low_flags:
                    label, order = "垃圾邮件", 80
                elif "\\trash" in low_flags:
                    label, order = "已删除", 90
                else:
                    label, order = decoded, 50

                total_cnt = 0
                unread_cnt = 0
                try:
                    st_typ, st_data = conn.status(_quote_imap_mailbox(raw_mailbox), "(MESSAGES UNSEEN)")
                    if st_typ == "OK" and st_data and isinstance(st_data[0], bytes):
                        st_txt = st_data[0].decode("ascii", errors="ignore")
                        m_tot = re.search(r"MESSAGES\s+(\d+)", st_txt, re.I)
                        m_un = re.search(r"UNSEEN\s+(\d+)", st_txt, re.I)
                        if m_tot:
                            total_cnt = int(m_tot.group(1))
                        if m_un:
                            unread_cnt = int(m_un.group(1))
                except Exception:
                    pass

                folders.append(
                    {
                        "id": raw_mailbox,
                        "display_name": decoded,
                        "label": label,
                        "total_count": total_cnt,
                        "unread_count": unread_cnt,
                        "_order": order,
                    }
                )
        finally:
            try:
                conn.logout()
            except Exception:
                pass

        folders.sort(key=lambda x: (x["_order"], x["label"].lower()))
        for f in folders:
            f.pop("_order", None)
        return folders

    # ------------------------------------------------------------------
    # Unified Public API: Message Listing & Search
    # ------------------------------------------------------------------

    def list_messages(
        self,
        account_id: Optional[str] = None,
        folder_id: str = "INBOX",
        search: Optional[str] = None,
        top: int = 30,
        skip: int = 0,
        next_link: Optional[str] = None,
        use_cache: bool = False,
    ) -> dict:
        aid = account_id or self.get_active_account_id()
        norm_folder = (folder_id or "INBOX").strip() or "INBOX"
        if norm_folder.lower() == "inbox":
            norm_folder = "INBOX"
        cache_key = f"list:{norm_folder}" if (not search and skip == 0 and not next_link) else ""
        if use_cache and aid and cache_key:
            cached = self._cache_get(aid, cache_key)
            if cached and isinstance(cached.get("messages"), list):
                return cached

        rec = self._get_account_record(aid)
        aid = rec["id"]
        if rec.get("auth_mode") == "oauth":
            result = self._oauth_list_messages(
                rec, folder_id=norm_folder, search=search, top=top, next_link=next_link
            )
        else:
            result = self._imap_list_messages(
                rec, folder_id=norm_folder, search=search, top=top, skip=skip, next_link=next_link
            )

        if aid and cache_key:
            self._cache_set(aid, cache_key, result)
        return result

    @staticmethod
    def _gmail_payload_has_attachment(payload: Optional[dict]) -> bool:
        if not payload or not isinstance(payload, dict):
            return False
        fname = (payload.get("filename") or "").strip()
        body = payload.get("body") or {}
        if fname and (body.get("attachmentId") or body.get("size", 0) > 0):
            headers = {
                str(h.get("name", "")).lower(): str(h.get("value", ""))
                for h in (payload.get("headers") or [])
            }
            disp = headers.get("content-disposition", "").lower()
            ctype = (payload.get("mimeType") or "").lower()
            if not (disp.startswith("inline") and ctype.startswith("image/")):
                return True
        for part in payload.get("parts") or []:
            if GmailManager._gmail_payload_has_attachment(part):
                return True
        return False

    def _oauth_list_messages(
        self,
        rec: dict,
        folder_id: str = "INBOX",
        search: Optional[str] = None,
        top: int = 30,
        next_link: Optional[str] = None,
    ) -> dict:
        params: dict[str, Any] = {"maxResults": min(100, max(1, int(top)))}
        if folder_id and folder_id.upper() != "ALL" and not (search and folder_id == "INBOX"):
            params["labelIds"] = folder_id
        elif folder_id and folder_id.upper() != "ALL" and search:
            # Keep folder filter when searching specific non-ALL label unless user searches globally
            params["labelIds"] = folder_id
        if search and search.strip():
            params["q"] = search.strip()
        if next_link:
            params["pageToken"] = next_link

        list_data = self._gmail_api_get(rec, "messages", params=params)
        stubs = list_data.get("messages") or []
        next_token = list_data.get("nextPageToken") or ""
        if not stubs:
            return {"count": 0, "messages": [], "next_link": ""}

        def _fetch_summary(stub: dict) -> Optional[dict]:
            mid = stub.get("id")
            if not mid:
                return None
            try:
                m = self._gmail_api_get(
                    rec,
                    f"messages/{urllib.parse.quote(mid, safe='')}",
                    params={
                        "format": "full",
                        "fields": "id,threadId,labelIds,snippet,internalDate,payload(headers,mimeType,filename,body(attachmentId,size),parts(filename,mimeType,headers,body(attachmentId,size),parts(filename,mimeType,headers,body(attachmentId,size))))",
                    },
                )
            except Exception:
                return None
            payload = m.get("payload") or {}
            hdrs = {
                str(h.get("name", "")).lower(): str(h.get("value", ""))
                for h in (payload.get("headers") or [])
            }
            from_pairs = _parse_addr_list(hdrs.get("from"))
            to_pairs = _parse_addr_list(hdrs.get("to"))
            from_name = (from_pairs[0][0] or from_pairs[0][1]) if from_pairs else "未知发件人"
            from_addr = from_pairs[0][1] if from_pairs else ""
            subj = _decode_mime_header(hdrs.get("subject")) or "(无主题)"
            rec_iso = _parse_email_date(hdrs.get("date"), fallback_ms=m.get("internalDate"))
            label_ids = m.get("labelIds") or []
            return {
                "id": f"api::{mid}",
                "raw_id": mid,
                "folder_id": folder_id,
                "subject": subj,
                "from_name": from_name,
                "from_address": from_addr,
                "to_text": _format_addr_pairs(to_pairs),
                "received_at": rec_iso,
                "is_read": "UNREAD" not in label_ids,
                "has_attachments": self._gmail_payload_has_attachment(payload),
                "preview": html_lib.unescape(m.get("snippet") or "")[:200],
                "conversation_id": m.get("threadId") or hdrs.get("message-id") or "",
                "labels": label_ids,
            }

        with ThreadPoolExecutor(max_workers=8) as pool:
            fetched = list(pool.map(_fetch_summary, stubs))
        messages = [x for x in fetched if x is not None]
        return {
            "count": len(messages),
            "messages": messages,
            "next_link": next_token,
        }

    def _imap_select_folder(self, conn: _ProxiedIMAP4_SSL, folder_id: str) -> str:
        target = folder_id or "INBOX"
        if target.lower() in ("inbox", "all"):
            target = "INBOX"
        typ, _ = conn.select(_quote_imap_mailbox(target), readonly=True)
        if typ != "OK":
            raise RuntimeError(f"无法打开 Gmail 文件夹：{imap_utf7_decode(target)}")
        return target

    def _imap_fetch_summaries_by_uids(
        self, conn: _ProxiedIMAP4_SSL, folder_id: str, uids: list[str]
    ) -> list[dict]:
        if not uids:
            return []
        uid_set = ",".join(uids)
        typ, data = conn.uid(
            "FETCH",
            uid_set,
            "(UID FLAGS BODYSTRUCTURE BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE MESSAGE-ID)])",
        )
        if typ != "OK" or not data:
            return []

        by_uid: dict[str, dict] = {}
        for item in data:
            if not isinstance(item, tuple) or len(item) < 2:
                continue
            meta_bytes, hdr_bytes = item[0], item[1]
            meta_str = meta_bytes.decode("ascii", errors="ignore")
            m_uid = re.search(r"UID\s+(\d+)", meta_str)
            if not m_uid:
                continue
            uid = m_uid.group(1)
            is_read = "\\Seen" in meta_str
            has_att = (
                "attachment" in meta_str.lower()
                or '"mixed"' in meta_str.lower()
                or '"application"' in meta_str.lower()
            )
            msg = email.message_from_bytes(hdr_bytes, policy=email.policy.default)
            from_pairs = _parse_addr_list(msg.get("From"))
            to_pairs = _parse_addr_list(msg.get("To"))
            from_name = (from_pairs[0][0] or from_pairs[0][1]) if from_pairs else "未知发件人"
            from_addr = from_pairs[0][1] if from_pairs else ""
            subj = _decode_mime_header(msg.get("Subject")) or "(无主题)"
            rec_iso = _parse_email_date(msg.get("Date"))
            msg_id_hdr = (msg.get("Message-ID") or "").strip()

            by_uid[uid] = {
                "id": f"imap::{folder_id}::{uid}",
                "raw_id": uid,
                "folder_id": folder_id,
                "subject": subj,
                "from_name": from_name,
                "from_address": from_addr,
                "to_text": _format_addr_pairs(to_pairs),
                "received_at": rec_iso,
                "is_read": is_read,
                "has_attachments": has_att,
                "preview": "",
                "conversation_id": msg_id_hdr,
                "labels": [],
            }
        return [by_uid[u] for u in uids if u in by_uid]

    def _imap_list_messages(
        self,
        rec: dict,
        folder_id: str = "INBOX",
        search: Optional[str] = None,
        top: int = 30,
        skip: int = 0,
        next_link: Optional[str] = None,
    ) -> dict:
        if next_link and next_link.startswith("skip:"):
            try:
                skip = int(next_link.split(":", 1)[1])
            except ValueError:
                skip = 0

        conn = self._connect_imap(
            email_addr=rec["email"],
            app_password=rec["app_password"],
            imap_host=rec.get("imap_host") or GMAIL_IMAP_HOST,
            imap_port=int(rec.get("imap_port") or GMAIL_IMAP_PORT),
            proxy_url=self._effective_proxy(rec),
        )
        try:
            active_folder = self._imap_select_folder(conn, folder_id)
            if search and search.strip():
                kw = search.strip()
                # Try Gmail native X-GM-RAW server-side search first (supports Gmail syntax!)
                matched_uids: Optional[list[str]] = None
                try:
                    escaped_kw = kw.replace("\\", "\\\\").replace('"', '\\"')
                    if kw.isascii():
                        typ, uid_data = conn.uid("SEARCH", None, "X-GM-RAW", f'"{escaped_kw}"')
                    else:
                        conn.literal = kw.encode("utf-8")
                        typ, uid_data = conn.uid("SEARCH", "CHARSET", "UTF-8", "X-GM-RAW")
                    if typ == "OK" and uid_data:
                        matched_uids = (uid_data[0] or b"").decode("ascii", errors="ignore").split()
                        matched_uids.reverse()
                except Exception:
                    matched_uids = None

                if matched_uids is not None:
                    page_uids = matched_uids[skip : skip + top]
                    page_msgs = self._imap_fetch_summaries_by_uids(conn, active_folder, page_uids)
                    has_more = (skip + top) < len(matched_uids)
                else:
                    # Fallback: scan recent headers locally
                    typ, uid_data = conn.uid("SEARCH", None, "ALL")
                    all_uids = (uid_data[0] or b"").decode("ascii", errors="ignore").split() if typ == "OK" and uid_data else []
                    all_uids.reverse()
                    kw_low = kw.lower()
                    matched: list[dict] = []
                    for start in range(0, min(len(all_uids), 400), 80):
                        batch = all_uids[start : start + 80]
                        for s in self._imap_fetch_summaries_by_uids(conn, active_folder, batch):
                            hay = f"{s['subject']} {s['from_name']} {s['from_address']} {s['to_text']}".lower()
                            if kw_low in hay:
                                matched.append(s)
                                if len(matched) >= skip + top + 1:
                                    break
                        if len(matched) >= skip + top + 1:
                            break
                    page_msgs = matched[skip : skip + top]
                    has_more = len(matched) > skip + top
            else:
                typ, uid_data = conn.uid("SEARCH", None, "ALL")
                if typ != "OK" or not uid_data or not uid_data[0]:
                    return {"count": 0, "messages": [], "next_link": ""}
                all_uids = uid_data[0].decode("ascii", errors="ignore").split()
                all_uids.reverse()
                page_uids = all_uids[skip : skip + top]
                page_msgs = self._imap_fetch_summaries_by_uids(conn, active_folder, page_uids)
                has_more = (skip + top) < len(all_uids)
        finally:
            try:
                conn.logout()
            except Exception:
                pass

        return {
            "count": len(page_msgs),
            "messages": page_msgs,
            "next_link": f"skip:{skip + len(page_msgs)}" if has_more else "",
        }

    # ------------------------------------------------------------------
    # Unified Public API: Message Detail, EML, Attachments
    # ------------------------------------------------------------------

    def _parse_rfc822_message(self, message_id: str, raw: bytes) -> tuple[dict, dict[str, tuple[str, str, bytes]]]:
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        from_pairs = _parse_addr_list(msg.get("From"))
        to_pairs = _parse_addr_list(msg.get("To"))
        cc_pairs = _parse_addr_list(msg.get("Cc"))
        from_name = (from_pairs[0][0] or from_pairs[0][1]) if from_pairs else "未知发件人"
        from_addr = from_pairs[0][1] if from_pairs else ""
        subject = _decode_mime_header(msg.get("Subject")) or "(无主题)"
        rec_iso = _parse_email_date(msg.get("Date"))

        html_parts: list[str] = []
        plain_parts: list[str] = []
        attachments: list[dict] = []
        att_blobs: dict[str, tuple[str, str, bytes]] = {}
        inline_map: dict[str, tuple[str, str]] = {}

        part_idx = 0
        for part in msg.walk():
            if part.is_multipart():
                continue
            ctype = (part.get_content_type() or "application/octet-stream").lower()
            disp = (part.get_content_disposition() or "").lower()
            raw_fname = part.get_filename()
            fname = _decode_mime_header(raw_fname) if raw_fname else ""
            cid = (part.get("Content-ID") or "").strip("<>").strip()

            is_attachment = disp == "attachment" or (
                bool(fname) and disp != "inline" and ctype not in ("text/plain", "text/html")
            )
            is_inline_media = (disp == "inline" or bool(cid)) and ctype.startswith("image/")

            if is_inline_media:
                payload = part.get_payload(decode=True) or b""
                if payload and len(payload) <= 8 * 1024 * 1024:
                    b64 = base64.b64encode(payload).decode("ascii")
                    if cid:
                        inline_map[cid.lower()] = (ctype, b64)
                        inline_map[cid.split("@")[0].lower()] = (ctype, b64)
                    if fname:
                        inline_map[fname.lower()] = (ctype, b64)
                att_id = f"p{part_idx}"
                part_idx += 1
                att_name = fname or f"inline_{part_idx}.png"
                attachments.append(
                    {
                        "id": att_id,
                        "name": att_name,
                        "content_type": ctype,
                        "size": len(payload),
                        "is_inline": True,
                        "content_id": cid,
                    }
                )
                att_blobs[att_id] = (att_name, ctype, payload)
                continue

            if is_attachment:
                payload = part.get_payload(decode=True) or b""
                att_id = f"p{part_idx}"
                part_idx += 1
                att_name = fname or f"attachment_{part_idx}.bin"
                attachments.append(
                    {
                        "id": att_id,
                        "name": att_name,
                        "content_type": ctype,
                        "size": len(payload),
                        "is_inline": False,
                        "content_id": cid,
                    }
                )
                att_blobs[att_id] = (att_name, ctype, payload)
                continue

            if ctype == "text/html":
                html_parts.append(_extract_part_text(part))
            elif ctype == "text/plain":
                plain_parts.append(_extract_part_text(part))

        if html_parts:
            body_type = "html"
            body_content = "\n".join(html_parts)
            if inline_map and "cid:" in body_content.lower():
                body_content = _inline_cid_images(body_content, inline_map)
            preview = _strip_html_preview(body_content)
        else:
            body_type = "text"
            body_content = "\n".join(plain_parts).strip()
            preview = re.sub(r"\s+", " ", body_content)[:200]

        has_visible_att = any(not a["is_inline"] for a in attachments)
        detail = {
            "id": message_id,
            "subject": subject,
            "from_name": from_name,
            "from_address": from_addr,
            "from_text": _format_addr_pairs(from_pairs),
            "to_text": _format_addr_pairs(to_pairs),
            "cc_text": _format_addr_pairs(cc_pairs),
            "received_at": rec_iso,
            "sent_at": rec_iso,
            "is_read": True,
            "has_attachments": has_visible_att,
            "body_type": body_type,
            "body_content": body_content,
            "preview": preview,
            "conversation_id": (msg.get("Message-ID") or "").strip(),
            "web_link": "https://mail.google.com/mail/u/0/#inbox",
            "labels": [],
            "attachments": attachments,
        }
        return detail, att_blobs

    def _imap_fetch_raw_rfc822(self, rec: dict, message_id: str) -> bytes:
        folder_id, uid = _split_imap_message_id(message_id)
        if not uid:
            raise ValueError("无效的 Gmail IMAP 邮件 ID")
        conn = self._connect_imap(
            email_addr=rec["email"],
            app_password=rec["app_password"],
            imap_host=rec.get("imap_host") or GMAIL_IMAP_HOST,
            imap_port=int(rec.get("imap_port") or GMAIL_IMAP_PORT),
            proxy_url=self._effective_proxy(rec),
        )
        try:
            self._imap_select_folder(conn, folder_id)
            typ, data = conn.uid("FETCH", uid, "(BODY.PEEK[])")
            if typ != "OK" or not data:
                raise RuntimeError("未能获取 Gmail 邮件原文")
            for item in data:
                if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], (bytes, bytearray)):
                    return bytes(item[1])
            raise RuntimeError("邮件内容为空或已被删除")
        finally:
            try:
                conn.logout()
            except Exception:
                pass

    def _oauth_get_message(self, rec: dict, message_id: str) -> dict:
        mid = _strip_api_message_id(message_id)
        m = self._gmail_api_get(
            rec,
            f"messages/{urllib.parse.quote(mid, safe='')}",
            params={"format": "full"},
        )
        payload = m.get("payload") or {}
        hdrs = {
            str(h.get("name", "")).lower(): str(h.get("value", ""))
            for h in (payload.get("headers") or [])
        }
        from_pairs = _parse_addr_list(hdrs.get("from"))
        to_pairs = _parse_addr_list(hdrs.get("to"))
        cc_pairs = _parse_addr_list(hdrs.get("cc"))
        from_name = (from_pairs[0][0] or from_pairs[0][1]) if from_pairs else "未知发件人"
        from_addr = from_pairs[0][1] if from_pairs else ""
        subject = _decode_mime_header(hdrs.get("subject")) or "(无主题)"
        rec_iso = _parse_email_date(hdrs.get("date"), fallback_ms=m.get("internalDate"))
        label_ids = m.get("labelIds") or []

        html_parts: list[str] = []
        plain_parts: list[str] = []
        attachments: list[dict] = []
        inline_map: dict[str, tuple[str, str]] = {}

        def _walk_parts(node: dict) -> None:
            if not node:
                return
            mime_type = (node.get("mimeType") or "").lower()
            parts = node.get("parts") or []
            if parts and mime_type.startswith("multipart/"):
                for p in parts:
                    _walk_parts(p)
                return

            part_hdrs = {
                str(h.get("name", "")).lower(): str(h.get("value", ""))
                for h in (node.get("headers") or [])
            }
            disp = part_hdrs.get("content-disposition", "").lower()
            cid = part_hdrs.get("content-id", "").strip("<>").strip()
            fname = _decode_mime_header(node.get("filename") or "")
            body = node.get("body") or {}
            att_id = body.get("attachmentId") or ""
            raw_b64 = body.get("data") or ""
            size = int(body.get("size") or 0)

            is_inline_media = (disp.startswith("inline") or bool(cid)) and mime_type.startswith("image/")
            is_att = bool(att_id) or disp.startswith("attachment") or (
                bool(fname) and mime_type not in ("text/plain", "text/html")
            )

            if is_inline_media:
                raw_bytes = b""
                if raw_b64:
                    raw_bytes = _b64url_decode(raw_b64)
                elif att_id and size <= 6 * 1024 * 1024:
                    try:
                        ad = self._gmail_api_get(
                            rec,
                            f"messages/{urllib.parse.quote(mid, safe='')}/attachments/{urllib.parse.quote(att_id, safe='')}",
                        )
                        raw_bytes = _b64url_decode(ad.get("data") or "")
                    except Exception:
                        raw_bytes = b""
                if raw_bytes:
                    b64 = base64.b64encode(raw_bytes).decode("ascii")
                    if cid:
                        inline_map[cid.lower()] = (mime_type, b64)
                        inline_map[cid.split("@")[0].lower()] = (mime_type, b64)
                    if fname:
                        inline_map[fname.lower()] = (mime_type, b64)
                attachments.append(
                    {
                        "id": att_id or f"inline_{len(attachments)}",
                        "name": fname or f"inline_{len(attachments) + 1}.png",
                        "content_type": mime_type or "image/png",
                        "size": size or len(raw_bytes),
                        "is_inline": True,
                        "content_id": cid,
                    }
                )
                return

            if is_att:
                attachments.append(
                    {
                        "id": att_id or f"part_{len(attachments)}",
                        "name": fname or f"attachment_{len(attachments) + 1}.bin",
                        "content_type": mime_type or "application/octet-stream",
                        "size": size,
                        "is_inline": False,
                        "content_id": cid,
                    }
                )
                return

            if mime_type == "text/html" and raw_b64:
                html_parts.append(_b64url_decode(raw_b64).decode("utf-8", errors="replace"))
            elif mime_type == "text/plain" and raw_b64:
                plain_parts.append(_b64url_decode(raw_b64).decode("utf-8", errors="replace"))

        _walk_parts(payload)

        if html_parts:
            body_type = "html"
            body_content = "\n".join(html_parts)
            if inline_map and "cid:" in body_content.lower():
                body_content = _inline_cid_images(body_content, inline_map)
            preview = _strip_html_preview(body_content)
        else:
            body_type = "text"
            body_content = "\n".join(plain_parts).strip() or html_lib.unescape(m.get("snippet") or "")
            preview = re.sub(r"\s+", " ", body_content)[:200]

        has_visible_att = any(not a["is_inline"] for a in attachments)
        return {
            "id": f"api::{mid}",
            "subject": subject,
            "from_name": from_name,
            "from_address": from_addr,
            "from_text": _format_addr_pairs(from_pairs),
            "to_text": _format_addr_pairs(to_pairs),
            "cc_text": _format_addr_pairs(cc_pairs),
            "received_at": rec_iso,
            "sent_at": rec_iso,
            "is_read": "UNREAD" not in label_ids,
            "has_attachments": has_visible_att,
            "body_type": body_type,
            "body_content": body_content,
            "preview": preview,
            "conversation_id": m.get("threadId") or hdrs.get("message-id") or "",
            "web_link": f"https://mail.google.com/mail/u/0/#all/{mid}",
            "labels": label_ids,
            "attachments": attachments,
        }

    def get_message(
        self, message_id: str, account_id: Optional[str] = None, use_cache: bool = True
    ) -> dict:
        aid = account_id or self.get_active_account_id()
        if use_cache and aid:
            cached = self._cache_get(aid, f"msg:{message_id}")
            if cached:
                return cached

        rec = self._get_account_record(aid)
        aid = rec["id"]
        if rec.get("auth_mode") == "oauth":
            detail = self._oauth_get_message(rec, message_id)
        else:
            raw = self._imap_fetch_raw_rfc822(rec, message_id)
            detail, _ = self._parse_rfc822_message(message_id, raw)

        if aid:
            self._cache_set(aid, f"msg:{message_id}", detail)
        return detail

    def download_eml(self, message_id: str, account_id: Optional[str] = None) -> bytes:
        rec = self._get_account_record(account_id)
        if rec.get("auth_mode") == "oauth":
            mid = _strip_api_message_id(message_id)
            data = self._gmail_api_get(
                rec,
                f"messages/{urllib.parse.quote(mid, safe='')}",
                params={"format": "raw"},
            )
            raw_b64 = data.get("raw") or ""
            if not raw_b64:
                raise RuntimeError("未能获取 Gmail 邮件原文（raw 为空）")
            return _b64url_decode(raw_b64)
        return self._imap_fetch_raw_rfc822(rec, message_id)

    def download_attachment(
        self,
        message_id: str,
        attachment_id: str,
        account_id: Optional[str] = None,
        filename_hint: str = "attachment",
        content_type_hint: str = "application/octet-stream",
    ) -> tuple[str, str, bytes]:
        rec = self._get_account_record(account_id)
        if rec.get("auth_mode") == "oauth":
            mid = _strip_api_message_id(message_id)
            fname = filename_hint
            ctype = content_type_hint
            # Look up cached metadata for exact filename/mime
            cached = self._cache_get(rec["id"], f"msg:{message_id}")
            if cached:
                for a in cached.get("attachments") or []:
                    if a.get("id") == attachment_id:
                        fname = a.get("name") or fname
                        ctype = a.get("content_type") or ctype
                        break
            data = self._gmail_api_get(
                rec,
                f"messages/{urllib.parse.quote(mid, safe='')}/attachments/{urllib.parse.quote(attachment_id, safe='')}",
            )
            raw = _b64url_decode(data.get("data") or "")
            return fname, ctype, raw

        raw_eml = self._imap_fetch_raw_rfc822(rec, message_id)
        _, att_blobs = self._parse_rfc822_message(message_id, raw_eml)
        hit = att_blobs.get(attachment_id)
        if not hit:
            raise RuntimeError("未找到指定 Gmail 附件")
        return hit

    # ------------------------------------------------------------------
    # Export helpers (CSV + Batch EML / JSON / Markdown / Attachments)
    # ------------------------------------------------------------------

    def build_messages_csv(
        self,
        account_id: Optional[str] = None,
        folder_id: str = "INBOX",
        search: Optional[str] = None,
        limit: int = 200,
    ) -> tuple[bytes, int]:
        collected: list[dict] = []
        next_link: Optional[str] = None
        while len(collected) < limit:
            batch = min(50, limit - len(collected))
            page = self.list_messages(
                account_id=account_id,
                folder_id=folder_id,
                search=search,
                top=batch,
                next_link=next_link,
            )
            msgs = page["messages"]
            if not msgs:
                break
            collected.extend(msgs)
            next_link = page.get("next_link") or None
            if not next_link:
                break

        buf = io.StringIO()
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(["时间", "发件人", "发件邮箱", "收件人", "主题", "标签", "含附件", "正文预览", "邮件ID"])
        for m in collected:
            writer.writerow(
                [
                    m["received_at"],
                    m["from_name"],
                    m["from_address"],
                    m["to_text"],
                    m["subject"],
                    ",".join(m.get("labels") or []),
                    "是" if m["has_attachments"] else "否",
                    m["preview"],
                    m["id"],
                ]
            )
        return buf.getvalue().encode("utf-8"), len(collected)

    def batch_export_to_dir(
        self,
        out_dir: Path,
        account_id: Optional[str] = None,
        folder_id: str = "INBOX",
        search: Optional[str] = None,
        limit: int = 50,
        include_eml: bool = True,
        include_attachments: bool = True,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> dict:
        out_dir = out_dir.resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        eml_dir = out_dir / "eml"
        att_root = out_dir / "attachments"
        if include_eml:
            eml_dir.mkdir(exist_ok=True)
        if include_attachments:
            att_root.mkdir(exist_ok=True)

        if progress_cb:
            progress_cb(f"正在拉取待导出 Gmail 邮件列表（最多 {limit} 封）...")

        collected: list[dict] = []
        next_link: Optional[str] = None
        while len(collected) < limit:
            batch = min(50, limit - len(collected))
            page = self.list_messages(
                account_id=account_id,
                folder_id=folder_id,
                search=search,
                top=batch,
                next_link=next_link,
            )
            msgs = page["messages"]
            if not msgs:
                break
            collected.extend(msgs)
            next_link = page.get("next_link") or None
            if not next_link:
                break

        csv_buf = io.StringIO()
        csv_buf.write("\ufeff")
        writer = csv.writer(csv_buf)
        writer.writerow(["序号", "时间", "发件人", "发件邮箱", "收件人", "主题", "含附件", "EML文件", "正文预览"])

        json_records: list[dict] = []
        md_lines: list[str] = [
            f"# Gmail 邮件导出归档（{folder_id}）",
            "",
            f"- 导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"- 邮件数量：{len(collected)}",
            "",
            "---",
            "",
        ]

        eml_count = 0
        att_count = 0
        total = len(collected)
        rec = self._get_account_record(account_id)

        for idx, m in enumerate(collected, 1):
            if progress_cb:
                progress_cb(f"正在导出第 {idx}/{total} 封 Gmail：{m['subject'][:36]}")
            date_prefix = (m["received_at"][:10] or "unknown").replace("-", "")
            base_name = f"{idx:03d}_{date_prefix}_{_safe_filename(m['subject'], 'gmail', 50)}"
            eml_rel = ""
            preview = m.get("preview") or ""
            body_text = preview
            exported_atts: list[str] = []

            try:
                raw_eml = self.download_eml(m["id"], account_id=rec["id"])
                if include_eml:
                    eml_file = eml_dir / f"{base_name}.eml"
                    eml_file.write_bytes(raw_eml)
                    eml_rel = f"eml/{eml_file.name}"
                    eml_count += 1

                detail, att_blobs = self._parse_rfc822_message(m["id"], raw_eml)
                preview = detail.get("preview") or preview
                body_text = (
                    _html_to_clean_text(detail["body_content"])
                    if detail["body_type"] == "html"
                    else detail["body_content"]
                )
                if include_attachments:
                    for att in detail.get("attachments", []):
                        if att.get("is_inline"):
                            continue
                        blob = att_blobs.get(att["id"])
                        if not blob:
                            continue
                        fname, _, raw_att = blob
                        sub = att_root / base_name
                        sub.mkdir(exist_ok=True)
                        safe_att = _safe_filename(fname, "attachment", 80)
                        (sub / safe_att).write_bytes(raw_att)
                        exported_atts.append(f"attachments/{base_name}/{safe_att}")
                        att_count += 1
            except Exception:
                logger.exception("Failed to export Gmail message %s", m["id"])

            writer.writerow(
                [
                    idx,
                    m["received_at"],
                    m["from_name"],
                    m["from_address"],
                    m["to_text"],
                    m["subject"],
                    "是" if m["has_attachments"] else "否",
                    eml_rel,
                    preview,
                ]
            )
            json_records.append(
                {
                    "index": idx,
                    "id": m["id"],
                    "received_at": m["received_at"],
                    "from_name": m["from_name"],
                    "from_address": m["from_address"],
                    "to": m["to_text"],
                    "subject": m["subject"],
                    "labels": m.get("labels") or [],
                    "eml_file": eml_rel,
                    "attachments": exported_atts,
                    "body_text": body_text,
                }
            )
            md_lines.extend(
                [
                    f"## {idx}. {m['subject']}",
                    f"- **时间**：{m['received_at']}",
                    f"- **发件人**：{m['from_name']} <{m['from_address']}>",
                    f"- **收件人**：{m['to_text']}",
                    *( [f"- **附件**：{', '.join(exported_atts)}"] if exported_atts else [] ),
                    "",
                    body_text or "(无正文)",
                    "",
                    "---",
                    "",
                ]
            )

        (out_dir / "emails.csv").write_bytes(csv_buf.getvalue().encode("utf-8"))
        (out_dir / "emails.json").write_text(
            json.dumps(
                {
                    "platform": "gmail",
                    "account": rec["email"],
                    "folder_id": folder_id,
                    "query": search or "",
                    "exported_at": datetime.now().isoformat(),
                    "total": total,
                    "messages": json_records,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (out_dir / "emails.md").write_text("\n".join(md_lines), encoding="utf-8")

        summary = f"Gmail 导出完成：{total} 封（EML {eml_count} 封，附件 {att_count} 个，含 CSV/JSON/Markdown）"
        return {
            "total": total,
            "eml_count": eml_count,
            "att_count": att_count,
            "out_dir": str(out_dir),
            "summary": summary,
        }
