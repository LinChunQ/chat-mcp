"""QQ Mail (IMAP4_SSL) client with authorization-code auth and Windows DPAPI cache.

Uses only Python stdlib (`imaplib`, `email`, `ssl`, `sqlite3`, `ctypes`), keeping
the desktop executable compact while supporting:
  - Multi-account QQ Mail / Foxmail / Tencent Exmail (and custom IMAP) sign-in
  - Windows DPAPI per-user encryption for persisted email + authorization codes
  - Modified UTF-7 IMAP folder decoding and standard QQ folder ordering
  - Read-only folder browsing (`SELECT ... readonly=True`), pagination, and search
  - HTML/plain body parsing with inline `cid:` image embedding
  - Attachment download, RFC-822 `.eml` export, CSV export, and batch archival export
"""

from __future__ import annotations

import base64
import csv
import ctypes
import ctypes.wintypes as wt
import email
import email.policy
import imaplib
import io
import json
import logging
import os
import re
import ssl
import sqlite3
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from email.header import decode_header
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger("chatmcp.platforms.mail.qqmail")

IMAP_PRESETS = {
    "qq": {
        "label": "QQ 邮箱（个人 / Foxmail）",
        "imap_host": "imap.qq.com",
        "imap_port": 993,
    },
    "exmail": {
        "label": "腾讯企业邮箱（Exmail）",
        "imap_host": "imap.exmail.qq.com",
        "imap_port": 993,
    },
    "custom": {
        "label": "自定义 IMAP 邮箱",
        "imap_host": "",
        "imap_port": 993,
    },
}

WELL_KNOWN_FOLDER_LABELS = {
    "inbox": "收件箱",
    "sent messages": "已发送",
    "sent": "已发送",
    "drafts": "草稿箱",
    "deleted messages": "已删除",
    "trash": "已删除",
    "junk": "垃圾邮件",
    "junk email": "垃圾邮件",
    "spam": "垃圾邮件",
    "archive": "归档",
    "notes": "记事本",
}

FOLDER_ORDER = {
    "收件箱": 0,
    "已发送": 1,
    "草稿箱": 2,
    "归档": 3,
    "已删除": 4,
    "垃圾邮件": 5,
    "记事本": 6,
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
            "WeComWorkbenchQQMailAuth",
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
    raise ValueError("Unsupported credential store format")


# ---------------------------------------------------------------------------
# IMAP Modified UTF-7 & Email Header Helpers
# ---------------------------------------------------------------------------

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
                    enc = "gb18030"
                try:
                    parts.append(chunk.decode(enc, errors="replace"))
                except LookupError:
                    parts.append(chunk.decode("gb18030", errors="replace"))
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


def _parse_email_date(date_val: Optional[str]) -> str:
    if not date_val:
        return ""
    try:
        dt = parsedate_to_datetime(str(date_val))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().isoformat()
    except Exception:
        return str(date_val).strip()


def _safe_filename(name: str, fallback: str = "file", max_len: int = 80) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (name or "").strip()).strip(". ")
    if not cleaned:
        return fallback
    return cleaned[:max_len]


def _quote_imap_mailbox(name: str) -> str:
    escaped = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _parse_imap_list_line(raw_line: bytes) -> Optional[tuple[str, str]]:
    """Parse an IMAP LIST response line into (flags_str, mailbox_name)."""
    line = raw_line.decode("ascii", errors="replace").strip()
    m = re.match(r'^\(([^)]*)\)\s+(?:"([^"]*)"|NIL)\s+(.+)$', line)
    if not m:
        return None
    flags = m.group(1) or ""
    mailbox = m.group(3).strip()
    if mailbox.startswith('"') and mailbox.endswith('"') and len(mailbox) >= 2:
        mailbox = mailbox[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return flags, mailbox


def _split_message_id(message_id: str) -> tuple[str, str]:
    """Split composite message_id 'folder::uid' into (folder, uid)."""
    if "::" in message_id:
        folder, uid = message_id.rsplit("::", 1)
        return folder or "INBOX", uid.strip()
    return "INBOX", message_id.strip()


def _extract_part_text(part: email.message.Message) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        raw = part.get_payload()
        return raw if isinstance(raw, str) else ""
    charset = (part.get_content_charset() or "").strip().lower()
    candidates = [c for c in (charset, "utf-8", "gb18030", "gbk", "latin-1") if c]
    for enc in candidates:
        try:
            return payload.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return payload.decode("utf-8", errors="replace")


def _strip_html_preview(html_text: str, max_len: int = 180) -> str:
    if not html_text:
        return ""
    cleaned = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", html_text)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def _imap_error_hint(exc: Exception) -> str:
    msg = str(exc)
    low = msg.lower()
    if "login" in low or "auth" in low or "password" in low or "invalid" in low or "fail" in low:
        return (
            f"QQ 邮箱登录失败：{msg}。"
            "请确认：1) 已在网页版 QQ 邮箱「设置 → 账号 → POP3/IMAP/SMTP服务」中开启 IMAP/SMTP 服务；"
            "2) 密码栏填写的是 16 位「授权码」，而非 QQ 登录密码。"
        )
    return f"IMAP 连接失败：{msg}"


class QQMailManager:
    """Manages QQ Mail (IMAP4_SSL) accounts, DPAPI credentials, caching, and exports."""

    def __init__(self, app_dir: Path, data_root: Path):
        self.app_dir = app_dir.resolve()
        self.data_root = data_root.resolve()
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.cred_file = self.data_root / "qqmail_accounts.dpapi"
        self.cache_db_path = self.data_root / "qqmail_cache.db"

        self._lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._init_cache_db()
        self._store: dict = self._load_accounts()  # {"accounts": {id: {...}}, "active_id": str}

    # ------------------------------------------------------------------
    # Local SQLite cache
    # ------------------------------------------------------------------

    def _init_cache_db(self) -> None:
        conn = None
        try:
            conn = sqlite3.connect(self.cache_db_path)
            conn.execute(
                """CREATE TABLE IF NOT EXISTS mail_cache (
                    account_id TEXT NOT NULL,
                    cache_key TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (account_id, cache_key)
                )"""
            )
            conn.commit()
        except sqlite3.Error:
            logger.exception("Failed to initialize qqmail_cache.db")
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
                    "SELECT payload, updated_at FROM mail_cache WHERE account_id=? AND cache_key=?",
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
                    "INSERT OR REPLACE INTO mail_cache (account_id, cache_key, payload, updated_at) VALUES (?, ?, ?, ?)",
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
                conn.execute("DELETE FROM mail_cache WHERE account_id=?", (account_id,))
                conn.commit()
        except Exception:
            pass
        finally:
            if conn is not None:
                conn.close()

    # ------------------------------------------------------------------
    # Credential persistence (Windows DPAPI)
    # ------------------------------------------------------------------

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
            logger.exception("Failed to decrypt qqmail_accounts.dpapi")
        return empty

    def _save_accounts_locked(self) -> None:
        raw = json.dumps(self._store, ensure_ascii=False).encode("utf-8")
        protected = _dpapi_protect(raw)
        tmp = self.cred_file.with_suffix(".dpapi.tmp")
        tmp.write_bytes(protected)
        os.replace(tmp, self.cred_file)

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
                        "preset": info.get("preset") or "qq",
                        "imap_host": info.get("imap_host") or "imap.qq.com",
                        "imap_port": int(info.get("imap_port") or 993),
                        "authorized_at": info.get("authorized_at") or 0.0,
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

    def get_status(self, **_kwargs) -> dict:
        accounts = self.get_accounts_summary()
        active_id = self.get_active_account_id()
        return {
            "provider": "qqmail",
            "presets": IMAP_PRESETS,
            "accounts": accounts,
            "active_account_id": active_id,
            "authorized": bool(accounts),
            "dpapi_protected": os.name == "nt",
        }

    # ------------------------------------------------------------------
    # IMAP connection helper
    # ------------------------------------------------------------------

    def _get_account_record(self, account_id: Optional[str] = None) -> dict:
        aid = account_id or self.get_active_account_id()
        if not aid:
            raise RuntimeError("尚未连接任何 QQ 邮箱账号，请先在【QQ邮箱】页输入邮箱和授权码登录。")
        with self._lock:
            rec = dict(self._store["accounts"].get(aid) or {})
        if not rec:
            raise RuntimeError(f"邮箱账号不存在：{aid}")
        return rec

    def _connect_imap(
        self,
        email_addr: str,
        auth_code: str,
        imap_host: str = "imap.qq.com",
        imap_port: int = 993,
        timeout: int = 20,
    ) -> imaplib.IMAP4_SSL:
        ctx = ssl.create_default_context()
        try:
            conn = imaplib.IMAP4_SSL(imap_host, int(imap_port), ssl_context=ctx, timeout=timeout)
            typ, _ = conn.login(email_addr, auth_code)
            if typ != "OK":
                try:
                    conn.logout()
                except Exception:
                    pass
                raise RuntimeError("IMAP 登录未返回 OK")
            return conn
        except Exception as exc:
            raise RuntimeError(_imap_error_hint(exc)) from exc

    def _open_account_imap(self, account_id: Optional[str] = None) -> tuple[imaplib.IMAP4_SSL, dict]:
        rec = self._get_account_record(account_id)
        conn = self._connect_imap(
            email_addr=rec["email"],
            auth_code=rec["auth_code"],
            imap_host=rec.get("imap_host") or "imap.qq.com",
            imap_port=int(rec.get("imap_port") or 993),
        )
        return conn, rec

    def login_account(
        self,
        email_addr: str,
        auth_code: str,
        display_name: str = "",
        preset: str = "qq",
        imap_host: str = "",
        imap_port: int = 993,
    ) -> dict:
        email_clean = (email_addr or "").strip()
        code_clean = (auth_code or "").strip().replace(" ", "")
        if not email_clean or "@" not in email_clean:
            raise ValueError("请输入完整的邮箱地址（例如：123456@qq.com）")
        if not code_clean:
            raise ValueError("请输入 16 位 IMAP 授权码")

        preset_key = (preset or "qq").strip().lower()
        if preset_key not in IMAP_PRESETS:
            preset_key = "custom"
        host = (imap_host or "").strip() or IMAP_PRESETS[preset_key]["imap_host"] or "imap.qq.com"
        port = int(imap_port or IMAP_PRESETS[preset_key]["imap_port"] or 993)

        # Verify connection & credentials immediately
        conn = self._connect_imap(email_clean, code_clean, host, port)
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
            "auth_code": code_clean,
            "preset": preset_key,
            "imap_host": host,
            "imap_port": port,
            "authorized_at": time.time(),
        }
        with self._lock:
            self._store["accounts"][account_id] = record
            self._store["active_id"] = account_id
            self._save_accounts_locked()
        self._cache_clear_account(account_id)
        return {
            "id": account_id,
            "email": email_clean,
            "display_name": label,
            "imap_host": host,
            "imap_port": port,
        }

    # ------------------------------------------------------------------
    # Folders, message listing, search & reading
    # ------------------------------------------------------------------

    def list_folders(self, account_id: Optional[str] = None, use_cache: bool = False) -> list[dict]:
        aid = account_id or self.get_active_account_id()
        if use_cache and aid:
            cached = self._cache_get(aid, "folders")
            if cached and isinstance(cached.get("folders"), list):
                return cached["folders"]

        conn, rec = self._open_account_imap(aid)
        aid = rec["id"]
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
                if "\\Noselect" in flags or "\\noselect" in flags.lower():
                    continue
                if raw_mailbox in seen:
                    continue
                seen.add(raw_mailbox)

                decoded_name = imap_utf7_decode(raw_mailbox).strip()
                base_name = decoded_name.split("/")[-1].strip()
                label = WELL_KNOWN_FOLDER_LABELS.get(decoded_name.lower()) or WELL_KNOWN_FOLDER_LABELS.get(
                    base_name.lower(), decoded_name
                )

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
                        "display_name": decoded_name,
                        "label": label,
                        "total_count": total_cnt,
                        "unread_count": unread_cnt,
                    }
                )
        finally:
            try:
                conn.logout()
            except Exception:
                pass

        folders.sort(key=lambda x: (FOLDER_ORDER.get(x["label"], 50), x["label"]))
        if aid:
            self._cache_set(aid, "folders", {"folders": folders})
        return folders

    def _select_folder(self, conn: imaplib.IMAP4_SSL, folder_id: str) -> str:
        target = folder_id or "INBOX"
        if target.lower() == "inbox":
            target = "INBOX"
        typ, _ = conn.select(_quote_imap_mailbox(target), readonly=True)
        if typ != "OK":
            raise RuntimeError(f"无法打开邮箱文件夹：{imap_utf7_decode(target)}")
        return target

    def _fetch_summaries_by_uids(
        self, conn: imaplib.IMAP4_SSL, folder_id: str, uids: list[str]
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
        i = 0
        while i < len(data):
            item = data[i]
            i += 1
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
                "id": f"{folder_id}::{uid}",
                "uid": uid,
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
            }

        # Preserve requested order (newest first)
        return [by_uid[u] for u in uids if u in by_uid]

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
        if next_link and next_link.startswith("skip:"):
            try:
                skip = int(next_link.split(":", 1)[1])
            except ValueError:
                skip = 0

        norm_folder = "INBOX" if (not folder_id or folder_id.lower() == "inbox") else folder_id
        cache_key = f"list:{norm_folder}" if (not search and skip == 0) else ""
        if use_cache and aid and cache_key:
            cached = self._cache_get(aid, cache_key)
            if cached and isinstance(cached.get("messages"), list):
                return cached

        conn, rec = self._open_account_imap(aid)
        aid = rec["id"]
        try:
            active_folder = self._select_folder(conn, norm_folder)
            typ, uid_data = conn.uid("SEARCH", None, "ALL")
            if typ != "OK" or not uid_data or not uid_data[0]:
                return {"count": 0, "messages": [], "next_link": ""}
            all_uids = uid_data[0].decode("ascii", errors="ignore").split()
            all_uids.reverse()  # newest UID first

            if search and search.strip():
                kw = search.strip()
                kw_low = kw.lower()
                matched: list[dict] = []
                # Scan recent messages in batches (up to 400 recent messages for responsive UX)
                scan_uids = all_uids[:400]
                batch_sz = 80
                for start in range(0, len(scan_uids), batch_sz):
                    batch = scan_uids[start : start + batch_sz]
                    summaries = self._fetch_summaries_by_uids(conn, active_folder, batch)
                    for s in summaries:
                        haystack = f"{s['subject']} {s['from_name']} {s['from_address']} {s['to_text']}".lower()
                        if kw_low in haystack:
                            matched.append(s)
                            if len(matched) >= skip + top + 1:
                                break
                    if len(matched) >= skip + top + 1:
                        break
                page_msgs = matched[skip : skip + top]
                has_more = len(matched) > skip + top
            else:
                page_uids = all_uids[skip : skip + top]
                page_msgs = self._fetch_summaries_by_uids(conn, active_folder, page_uids)
                has_more = (skip + top) < len(all_uids)
        finally:
            try:
                conn.logout()
            except Exception:
                pass

        result = {
            "count": len(page_msgs),
            "messages": page_msgs,
            "next_link": f"skip:{skip + len(page_msgs)}" if has_more else "",
        }
        if aid and cache_key:
            self._cache_set(aid, cache_key, result)
        return result

    @staticmethod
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

    def _fetch_raw_rfc822(self, message_id: str, account_id: Optional[str] = None) -> bytes:
        folder_id, uid = _split_message_id(message_id)
        if not uid:
            raise ValueError("无效的邮件 ID")
        conn, _ = self._open_account_imap(account_id)
        try:
            self._select_folder(conn, folder_id)
            typ, data = conn.uid("FETCH", uid, "(BODY.PEEK[])")
            if typ != "OK" or not data:
                raise RuntimeError("未能获取邮件原文")
            for item in data:
                if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], (bytes, bytearray)):
                    return bytes(item[1])
            raise RuntimeError("邮件内容为空或已被删除")
        finally:
            try:
                conn.logout()
            except Exception:
                pass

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

            is_attachment = disp == "attachment" or (bool(fname) and disp != "inline" and ctype not in ("text/plain", "text/html"))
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
                attachments.append(
                    {
                        "id": att_id,
                        "name": fname or f"inline_{part_idx}.png",
                        "content_type": ctype,
                        "size": len(payload),
                        "is_inline": True,
                        "content_id": cid,
                    }
                )
                att_blobs[att_id] = (fname or f"inline_{part_idx}.png", ctype, payload)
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
                body_content = self._inline_cid_images(body_content, inline_map)
            preview = _strip_html_preview(body_content)
        else:
            body_type = "text"
            body_content = "\n".join(plain_parts).strip()
            preview = re.sub(r"\s+", " ", body_content)[:180]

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
            "web_link": "https://mail.qq.com",
            "attachments": attachments,
        }
        return detail, att_blobs

    def get_message(
        self, message_id: str, account_id: Optional[str] = None, use_cache: bool = True
    ) -> dict:
        aid = account_id or self.get_active_account_id()
        if use_cache and aid:
            cached = self._cache_get(aid, f"msg:{message_id}")
            if cached:
                return cached

        raw = self._fetch_raw_rfc822(message_id, account_id=aid)
        detail, _ = self._parse_rfc822_message(message_id, raw)
        if aid:
            self._cache_set(aid, f"msg:{message_id}", detail)
        return detail

    def download_eml(self, message_id: str, account_id: Optional[str] = None) -> bytes:
        return self._fetch_raw_rfc822(message_id, account_id=account_id)

    def download_attachment(
        self, message_id: str, attachment_id: str, account_id: Optional[str] = None
    ) -> tuple[str, str, bytes]:
        raw = self._fetch_raw_rfc822(message_id, account_id=account_id)
        _, att_blobs = self._parse_rfc822_message(message_id, raw)
        hit = att_blobs.get(attachment_id)
        if not hit:
            raise RuntimeError("未找到指定附件")
        return hit

    # ------------------------------------------------------------------
    # Export helpers (CSV + Batch EML & Attachments)
    # ------------------------------------------------------------------

    def build_messages_csv(
        self,
        account_id: Optional[str] = None,
        folder_id: str = "INBOX",
        search: Optional[str] = None,
        limit: int = 200,
    ) -> tuple[bytes, int]:
        collected: list[dict] = []
        skip = 0
        while len(collected) < limit:
            batch = min(50, limit - len(collected))
            page = self.list_messages(
                account_id=account_id,
                folder_id=folder_id,
                search=search,
                top=batch,
                skip=skip,
            )
            msgs = page["messages"]
            if not msgs:
                break
            collected.extend(msgs)
            skip += len(msgs)
            if not page.get("next_link"):
                break

        buf = io.StringIO()
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(["时间", "发件人", "发件邮箱", "收件人", "主题", "含附件", "正文预览", "邮件ID"])
        for m in collected:
            writer.writerow(
                [
                    m["received_at"],
                    m["from_name"],
                    m["from_address"],
                    m["to_text"],
                    m["subject"],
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
            progress_cb(f"正在拉取待导出 QQ 邮件列表（最多 {limit} 封）...")

        page = self.list_messages(
            account_id=account_id,
            folder_id=folder_id,
            search=search,
            top=limit,
            skip=0,
        )
        collected = page["messages"]

        csv_buf = io.StringIO()
        csv_buf.write("\ufeff")
        writer = csv.writer(csv_buf)
        writer.writerow(["序号", "时间", "发件人", "发件邮箱", "收件人", "主题", "含附件", "EML文件", "正文预览"])

        eml_count = 0
        att_count = 0
        total = len(collected)

        for idx, m in enumerate(collected, 1):
            if progress_cb:
                progress_cb(f"正在导出第 {idx}/{total} 封：{m['subject'][:36]}")
            date_prefix = (m["received_at"][:10] or "unknown").replace("-", "")
            base_name = f"{idx:03d}_{date_prefix}_{_safe_filename(m['subject'], 'mail', 50)}"
            eml_rel = ""
            preview = m.get("preview") or ""

            try:
                raw_eml = self.download_eml(m["id"], account_id=account_id)
                if include_eml:
                    eml_file = eml_dir / f"{base_name}.eml"
                    eml_file.write_bytes(raw_eml)
                    eml_rel = f"eml/{eml_file.name}"
                    eml_count += 1

                detail, att_blobs = self._parse_rfc822_message(m["id"], raw_eml)
                preview = detail.get("preview") or preview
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
                        (sub / _safe_filename(fname, "attachment", 80)).write_bytes(raw_att)
                        att_count += 1
            except Exception:
                logger.exception("Failed to export QQ mail %s", m["id"])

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

        (out_dir / "emails.csv").write_bytes(csv_buf.getvalue().encode("utf-8"))
        summary = f"QQ 邮件导出完成：{total} 封（EML {eml_count} 封，附件 {att_count} 个）"
        return {
            "total": total,
            "eml_count": eml_count,
            "att_count": att_count,
            "out_dir": str(out_dir),
            "summary": summary,
        }
