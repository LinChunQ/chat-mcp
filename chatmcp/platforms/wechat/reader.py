"""Unified WeChat (微信 3.x / 4.x) decrypted SQLite reader, message parser & analytics.

Supports both:
  - WeChat 3.x decrypted layout: ``MicroMsg.db`` + ``Multi/MSG*.db`` (+ ``OpenIMContact.db``)
  - WeChat 4.x decrypted layout (WeFlow): ``session/session.db`` + ``contact/contact.db``
    + ``message/message_*.db``

Parses rich WeChat message types including text, images (`.dat` paths), files, links,
quote replies (49/57), merged forwarded chat records (49/19), voice, video, stickers,
locations, calls, transfers, red packets, and system notices, plus WeFlow-style
conversation statistics.
"""

from __future__ import annotations

import hashlib
import html
import logging
import os
import re
import sqlite3
import struct
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("chatmcp.platforms.wechat.reader")

MSG_TYPE_NAMES: dict[int, str] = {
    1: "文本",
    3: "图片",
    34: "语音",
    37: "好友验证",
    42: "名片",
    43: "视频",
    47: "表情",
    48: "位置",
    49: "复合消息",
    50: "音视频通话",
    10000: "系统消息",
    10002: "系统通知",
}

APPMSG_SUBTYPE_NAMES: dict[int, str] = {
    4: "视频链接",
    5: "链接",
    6: "文件",
    8: "GIF表情",
    19: "聊天记录",
    33: "小程序",
    36: "小程序",
    51: "视频号",
    57: "引用消息",
    63: "视频号直播",
    74: "文件(上传中)",
    2000: "转账",
    2001: "红包",
}


# ----------------------------------------------------------------------
# Low-level decoders: pure-Python LZ4 block, optional Zstd, Protobuf, XML
# ----------------------------------------------------------------------


def lz4_decompress_block(src: bytes, max_output: int = 8 * 1024 * 1024) -> bytes:
    """Pure-Python LZ4 raw block decompressor (used by WeChat 3.x CompressContent)."""
    if not src:
        return b""
    out = bytearray()
    i = 0
    n = len(src)
    while i < n:
        token = src[i]
        i += 1
        lit_len = token >> 4
        if lit_len == 15:
            while i < n:
                b = src[i]
                i += 1
                lit_len += b
                if b != 255:
                    break
        if i + lit_len > n:
            break
        out.extend(src[i : i + lit_len])
        i += lit_len
        if i >= n:
            break
        if i + 2 > n:
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        if offset == 0 or offset > len(out):
            break
        match_len = (token & 0x0F) + 4
        if (token & 0x0F) == 15:
            while i < n:
                b = src[i]
                i += 1
                match_len += b
                if b != 255:
                    break
        if len(out) + match_len > max_output:
            break
        # Handle overlapping copy cleanly
        if offset >= match_len:
            start = len(out) - offset
            out.extend(out[start : start + match_len])
        else:
            for _ in range(match_len):
                out.append(out[-offset])
    return bytes(out)


def _decompress_wechat_blob(raw: Any) -> str:
    """Decompress WeChat 3.x (LZ4) or 4.x (Zstd) compressed content to UTF-8 text."""
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    data = bytes(raw)
    if not data:
        return ""
    # Already plain UTF-8 XML or text?
    if data.startswith((b"<msg", b"<?xml", b"\xef\xbb\xbf<")):
        return data.decode("utf-8", errors="ignore").rstrip("\x00")

    # Zstd magic: 28 B5 2F FD (WeChat 4.x)
    if data[:4] == b"\x28\xb5\x2f\xfd":
        try:
            import zstandard  # type: ignore

            dctx = zstandard.ZstdDecompressor()
            dec = dctx.decompress(data, max_output_size=8 * 1024 * 1024)
            return dec.decode("utf-8", errors="ignore").rstrip("\x00")
        except Exception:
            return ""

    # Try LZ4 raw block (WeChat 3.x CompressContent)
    try:
        dec = lz4_decompress_block(data)
        if dec:
            text = dec.decode("utf-8", errors="ignore").rstrip("\x00")
            if "<" in text or len(text) >= 4:
                return text
    except Exception:
        pass

    try:
        return data.decode("utf-8", errors="ignore").rstrip("\x00")
    except Exception:
        return ""


def _read_varint(data: bytes, i: int) -> tuple[int, int]:
    r, shift = 0, 0
    while i < len(data):
        b = data[i]
        i += 1
        r |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
        if shift > 70:
            raise ValueError("varint too long")
    return r, i


def _iter_pb_fields(data: bytes):
    i = 0
    n = len(data)
    while i < n:
        try:
            tag, i = _read_varint(data, i)
        except ValueError:
            break
        fn = tag >> 3
        wire = tag & 7
        if fn == 0:
            break
        if wire == 0:
            try:
                v, i = _read_varint(data, i)
            except ValueError:
                break
            yield fn, 0, v
        elif wire == 1:
            if i + 8 > n:
                break
            yield fn, 1, data[i : i + 8]
            i += 8
        elif wire == 2:
            try:
                ln, i = _read_varint(data, i)
            except ValueError:
                break
            if ln < 0 or i + ln > n:
                break
            yield fn, 2, data[i : i + ln]
            i += ln
        elif wire == 5:
            if i + 4 > n:
                break
            yield fn, 5, data[i : i + 4]
            i += 4
        else:
            break


def _parse_bytes_extra(raw: Any) -> dict[str, Any]:
    """Parse WeChat 3.x ``BytesExtra`` protobuf (field 3 repeated {f1: key, f2: val}).

    Known field keys:
      - 1: actual sender wxid in group chats
      - 3: thumbnail image relative path (FileStorage\\MsgAttach\\..._t.dat)
      - 4: full/HD image or file relative path (FileStorage\\...)
      - 5: video / extra path
    """
    out: dict[str, Any] = {"sender_wxid": "", "thumb_rel": "", "media_rel": "", "paths": []}
    if not isinstance(raw, (bytes, bytearray, memoryview)) or not raw:
        return out
    data = bytes(raw)
    for fn, wt, val in _iter_pb_fields(data):
        if fn == 3 and wt == 2:
            sub_key = 0
            sub_val = ""
            for sfn, swt, sval in _iter_pb_fields(val):
                if sfn == 1 and swt == 0:
                    sub_key = int(sval)
                elif sfn == 2 and swt == 2:
                    sub_val = sval.decode("utf-8", errors="ignore").strip()
            if not sub_val:
                continue
            if sub_key == 1 and not out["sender_wxid"]:
                out["sender_wxid"] = sub_val
            elif sub_key == 3:
                out["thumb_rel"] = sub_val
                out["paths"].append(sub_val)
            elif sub_key == 4:
                out["media_rel"] = sub_val
                out["paths"].append(sub_val)
            elif "FileStorage" in sub_val or sub_val.lower().endswith((".dat", ".mp4", ".jpg", ".png")):
                out["paths"].append(sub_val)
    return out


def _strip_xml_tags(s: str) -> str:
    if not s:
        return ""
    cleaned = re.sub(r"<[^>]+>", "", s)
    return html.unescape(cleaned).strip()


def _safe_xml_root(xml_text: str) -> Optional[ET.Element]:
    if not xml_text:
        return None
    s = xml_text.strip()
    idx = s.find("<")
    if idx > 0:
        s = s[idx:]
    if not s.startswith("<"):
        return None
    try:
        return ET.fromstring(s)
    except ET.ParseError:
        # Remove invalid XML control characters and retry
        s2 = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
        try:
            return ET.fromstring(s2)
        except ET.ParseError:
            return None


def _xml_text(root: Optional[ET.Element], path: str) -> str:
    if root is None:
        return ""
    el = root.find(path)
    if el is not None and el.text:
        return el.text.strip()
    return ""


def _parse_forward_record_xml(record_xml: str) -> Optional[dict]:
    """Parse WeChat `<recordinfo>` merged forwarded chat record XML."""
    root = _safe_xml_root(record_xml)
    if root is None:
        return None
    title = _xml_text(root, "title") or "聊天记录"
    items: list[dict] = []
    datalist = root.find("datalist")
    if datalist is None:
        return None
    for item in datalist.findall("dataitem"):
        dtype = (item.attrib.get("datatype") or "").strip()
        sender = _xml_text(item, "sourcename") or "未知成员"
        stime = _xml_text(item, "sourcetime")
        desc = _xml_text(item, "datadesc")
        title_it = _xml_text(item, "datatitle")
        fsize_s = _xml_text(item, "datasize")
        try:
            fsize = int(fsize_s) if fsize_s.isdigit() else 0
        except ValueError:
            fsize = 0

        text = desc
        files: list[dict] = []
        links: list[dict] = []
        if dtype == "2":
            text = text or "[图片]"
        elif dtype == "4":
            text = text or "[视频]"
        elif dtype == "8":
            fname = title_it or desc or "未知文件"
            files.append({
                "file_name": fname,
                "file_size": fsize,
                "media_path": "",
                "local_available": False,
            })
            text = ""
        elif dtype == "5":
            url = _xml_text(item, "link") or _xml_text(item, "weburlitem/link")
            if url:
                links.append({"title": title_it or url, "url": url})
            text = desc or title_it
        elif dtype == "17":
            text = f"[聊天记录] {title_it or desc}"
        elif not text and title_it:
            text = title_it

        items.append({
            "sender_name": sender,
            "send_time_str": stime,
            "text": text,
            "files": files,
            "links": links,
        })

    if not items:
        return None
    return {"title": title, "count": len(items), "items": items}


def _extract_file_ext(filename: str) -> str:
    low = (filename or "").strip().lower()
    for compound in (".tar.gz", ".tar.bz2", ".tar.xz"):
        if low.endswith(compound):
            return compound
    _, ext = os.path.splitext(low)
    return ext


def _format_ts(ts: Optional[int]) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError, OverflowError):
        return str(ts)


def _format_file_size(size: int) -> str:
    if not size:
        return ""
    val = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024:
            return f"{val:.0f} {unit}" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.1f} TB"


# ----------------------------------------------------------------------
# Unified WeChatReader (3.x & 4.x)
# ----------------------------------------------------------------------


class WeChatReader:
    """Unified read-only reader for decrypted WeChat 3.x and 4.x databases."""

    def __init__(
        self,
        account_dir: str | Path,
        decrypted_dir: str | Path,
        version: int = 3,
        self_wxid: str = "",
    ):
        self.account_dir = Path(account_dir).resolve()
        self.decrypted_dir = Path(decrypted_dir).resolve()
        self.version = version
        self.self_wxid = self_wxid or self.account_dir.name
        self._contacts_cache: Optional[dict[str, dict]] = None
        self._chatroom_members_cache: Optional[dict[str, dict[str, str]]] = None
        self._file_index_cache: Optional[dict[str, str]] = None
        self._msg_dbs_cache: Optional[list[Path]] = None

    def _connect(self, db_path: Path) -> sqlite3.Connection:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _msg_db_paths(self) -> list[Path]:
        if self._msg_dbs_cache is not None:
            return self._msg_dbs_cache
        paths: list[Path] = []
        if self.version == 4:
            msg_dir = self.decrypted_dir / "message"
            if msg_dir.is_dir():
                paths = sorted(
                    [p for p in msg_dir.glob("message_*.db") if re.fullmatch(r"message_\d+\.db", p.name, re.I)],
                    key=lambda p: int(re.search(r"(\d+)", p.stem).group(1)),
                )
        else:
            multi_dir = self.decrypted_dir / "Multi"
            if multi_dir.is_dir():
                paths = sorted(
                    [p for p in multi_dir.glob("MSG*.db") if re.fullmatch(r"MSG\d+\.db", p.name, re.I)],
                    key=lambda p: int(re.search(r"(\d+)", p.stem).group(1)),
                )
            for extra_name in ("OpenIMMsg.db", "PublicMsg.db"):
                ep = self.decrypted_dir / extra_name
                if ep.is_file():
                    paths.append(ep)
        self._msg_dbs_cache = paths
        return paths

    # ------------------------------------------------------------------
    # Contact & ChatRoom resolution
    # ------------------------------------------------------------------

    def _load_contacts(self) -> dict[str, dict]:
        if self._contacts_cache is not None:
            return self._contacts_cache
        cmap: dict[str, dict] = {}
        if self.version == 4:
            cdb = self.decrypted_dir / "contact" / "contact.db"
            if cdb.is_file():
                try:
                    conn = self._connect(cdb)
                    cols = {r[1].lower() for r in conn.execute("PRAGMA table_info(contact)")}
                    name_col = "username" if "username" in cols else "user_name"
                    remark_col = "remark" if "remark" in cols else "''"
                    nick_col = "nick_name" if "nick_name" in cols else ("nickname" if "nickname" in cols else "''")
                    alias_col = "alias" if "alias" in cols else "''"
                    head_col = "small_head_url" if "small_head_url" in cols else "''"
                    for row in conn.execute(
                        f"SELECT {name_col} AS u, {remark_col} AS r, {nick_col} AS n, {alias_col} AS a, {head_col} AS h FROM contact"
                    ):
                        u = str(row["u"] or "").strip()
                        if not u:
                            continue
                        remark = str(row["r"] or "").strip()
                        nick = str(row["n"] or "").strip()
                        alias = str(row["a"] or "").strip()
                        cmap[u] = {
                            "username": u,
                            "remark": remark,
                            "nickname": nick,
                            "alias": alias,
                            "display_name": remark or nick or alias or u,
                            "avatar": str(row["h"] or ""),
                        }
                    conn.close()
                except sqlite3.Error:
                    logger.warning("Failed reading WeChat 4.x contact.db", exc_info=True)
        else:
            for db_name in ("MicroMsg.db", "OpenIMContact.db"):
                cdb = self.decrypted_dir / db_name
                if not cdb.is_file():
                    continue
                try:
                    conn = self._connect(cdb)
                    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    if "Contact" in tables:
                        for row in conn.execute(
                            "SELECT UserName, Remark, NickName, Alias, SmallHeadImgUrl FROM Contact"
                        ):
                            u = str(row["UserName"] or "").strip()
                            if not u:
                                continue
                            remark = str(row["Remark"] or "").strip()
                            nick = str(row["NickName"] or "").strip()
                            alias = str(row["Alias"] or "").strip()
                            cmap[u] = {
                                "username": u,
                                "remark": remark,
                                "nickname": nick,
                                "alias": alias,
                                "display_name": remark or nick or alias or u,
                                "avatar": str(row["SmallHeadImgUrl"] or ""),
                            }
                    elif "OpenIMContact" in tables:
                        for row in conn.execute(
                            "SELECT UserName, Remark, NickName, SmallHeadImgUrl FROM OpenIMContact"
                        ):
                            u = str(row["UserName"] or "").strip()
                            if not u:
                                continue
                            remark = str(row["Remark"] or "").strip()
                            nick = str(row["NickName"] or "").strip()
                            cmap[u] = {
                                "username": u,
                                "remark": remark,
                                "nickname": nick,
                                "alias": "",
                                "display_name": remark or nick or u,
                                "avatar": str(row["SmallHeadImgUrl"] or ""),
                            }
                    conn.close()
                except sqlite3.Error:
                    logger.warning("Failed reading WeChat 3.x %s", db_name, exc_info=True)

        self._contacts_cache = cmap
        return cmap

    def _load_chatroom_members(self) -> dict[str, dict[str, str]]:
        """Return ``{chatroom_id: {member_wxid: display_name}}`` for group chats."""
        if self._chatroom_members_cache is not None:
            return self._chatroom_members_cache
        rooms: dict[str, dict[str, str]] = {}
        if self.version == 3:
            cdb = self.decrypted_dir / "MicroMsg.db"
            if cdb.is_file():
                try:
                    conn = self._connect(cdb)
                    for row in conn.execute(
                        "SELECT ChatRoomName, UserNameList, DisplayNameList FROM ChatRoom"
                    ):
                        rid = str(row["ChatRoomName"] or "").strip()
                        if not rid:
                            continue
                        users = [u for u in str(row["UserNameList"] or "").split("^G") if u]
                        names = str(row["DisplayNameList"] or "").split("^G")
                        mapping: dict[str, str] = {}
                        for idx, u in enumerate(users):
                            if idx < len(names) and names[idx].strip():
                                mapping[u] = names[idx].strip()
                        rooms[rid] = mapping
                    conn.close()
                except sqlite3.Error:
                    pass
        self._chatroom_members_cache = rooms
        return rooms

    def _display_name(self, username: str, room_id: str = "") -> str:
        if not username:
            return ""
        if room_id:
            rmap = self._load_chatroom_members().get(room_id)
            if rmap and rmap.get(username):
                return rmap[username]
        c = self._load_contacts().get(username)
        if c:
            return c["display_name"]
        return username

    # ------------------------------------------------------------------
    # Local file / image resolution
    # ------------------------------------------------------------------

    def _load_file_index(self) -> dict[str, str]:
        if self._file_index_cache is not None:
            return self._file_index_cache
        idx: dict[str, str] = {}
        file_roots = [
            self.account_dir / "FileStorage" / "File",
            self.account_dir / "msg" / "file",
        ]
        for root in file_roots:
            if not root.is_dir():
                continue
            for r, _dirs, files in os.walk(root):
                for fn in files:
                    key = fn.lower()
                    if key not in idx:
                        idx[key] = os.path.join(r, fn)
        self._file_index_cache = idx
        return idx

    def _resolve_relative_media(self, rel_path: str) -> str:
        if not rel_path:
            return ""
        rel_norm = rel_path.replace("\\", "/").lstrip("/")
        # Strip leading wxid/ prefix if present in BytesExtra
        wxid_prefix = self.account_dir.name + "/"
        if rel_norm.lower().startswith(wxid_prefix.lower()):
            rel_norm = rel_norm[len(wxid_prefix) :]
        cand = self.account_dir / rel_norm
        if cand.is_file():
            return str(cand)
        # If HD/full image doesn't exist, check sibling without/with _t suffix
        if rel_norm.lower().endswith(".dat"):
            stem = rel_norm[:-4]
            if stem.endswith("_t"):
                full_cand = self.account_dir / (stem[:-2] + ".dat")
                if full_cand.is_file():
                    return str(full_cand)
            else:
                thumb_cand = self.account_dir / (stem + "_t.dat")
                if thumb_cand.is_file():
                    return str(thumb_cand)
        return ""

    # ------------------------------------------------------------------
    # Session listing
    # ------------------------------------------------------------------

    def list_sessions(
        self,
        limit: int = 500,
        offset: int = 0,
        keyword: Optional[str] = None,
        session_type: Optional[str] = None,
    ) -> dict[str, Any]:
        """List WeChat conversations ordered by last message time (descending)."""
        contacts = self._load_contacts()
        sessions: list[dict[str, Any]] = []
        seen: set[str] = set()

        if self.version == 4:
            sdb = self.decrypted_dir / "session" / "session.db"
            if sdb.is_file():
                try:
                    conn = self._connect(sdb)
                    cols = {r[1].lower() for r in conn.execute("PRAGMA table_info(SessionTable)")}
                    ts_col = "sort_timestamp" if "sort_timestamp" in cols else ("last_timestamp" if "last_timestamp" in cols else "0")
                    sum_col = "summary" if "summary" in cols else "''"
                    unread_col = "unread_count" if "unread_count" in cols else "0"
                    for row in conn.execute(
                        f"SELECT username, {sum_col} AS summary, {ts_col} AS ts, {unread_col} AS unread "
                        f"FROM SessionTable ORDER BY {ts_col} DESC"
                    ):
                        u = str(row["username"] or "").strip()
                        if not u or u in seen:
                            continue
                        if u.startswith("gh_") or u in (
                            "notifymessage",
                            "brandsessionholder",
                            "brandservicesessionholder",
                            "newsapp",
                            "fmessage",
                            "@publicUser",
                            "@placeholder_foldgroup",
                            "chatroom_session_box",
                            "service_officialaccounts",
                            "officialaccounts",
                            "mphelper",
                            "weixin",
                        ):
                            continue
                        seen.add(u)
                        is_group = u.endswith("@chatroom")
                        c = contacts.get(u, {})
                        name = c.get("display_name") or u
                        ts = int(row["ts"] or 0)
                        sessions.append({
                            "username": u,
                            "name": name,
                            "remark": c.get("remark", ""),
                            "nickname": c.get("nickname", ""),
                            "type": "group" if is_group else "private",
                            "last_time": ts,
                            "last_time_str": _format_ts(ts),
                            "summary": _strip_xml_tags(str(row["summary"] or ""))[:120],
                            "unread": int(row["unread"] or 0),
                        })
                    conn.close()
                except sqlite3.Error:
                    logger.warning("Failed reading WeChat 4.x session.db", exc_info=True)
        else:
            mdb = self.decrypted_dir / "MicroMsg.db"
            if mdb.is_file():
                try:
                    conn = self._connect(mdb)
                    for row in conn.execute(
                        "SELECT strUsrName, strNickName, nTime, strContent, nUnReadCount, nOrder "
                        "FROM Session ORDER BY nTime DESC, nOrder DESC"
                    ):
                        u = str(row["strUsrName"] or "").strip()
                        if not u or u in seen:
                            continue
                        # Skip noisy internal containers and official-account pushes (gh_*)
                        if u.startswith("gh_") or u in (
                            "notifymessage",
                            "brandsessionholder",
                            "brandservicesessionholder",
                            "newsapp",
                            "fmessage",
                            "@publicUser",
                            "@placeholder_foldgroup",
                            "chatroom_session_box",
                            "service_officialaccounts",
                            "officialaccounts",
                            "mphelper",
                            "weixin",
                        ):
                            continue
                        seen.add(u)
                        is_group = u.endswith("@chatroom")
                        c = contacts.get(u, {})
                        name = c.get("display_name") or str(row["strNickName"] or "").strip() or u
                        ts = int(row["nTime"] or 0)
                        sessions.append({
                            "username": u,
                            "name": name,
                            "remark": c.get("remark", ""),
                            "nickname": c.get("nickname", "") or str(row["strNickName"] or ""),
                            "type": "group" if is_group else "private",
                            "last_time": ts,
                            "last_time_str": _format_ts(ts),
                            "summary": _strip_xml_tags(str(row["strContent"] or ""))[:120],
                            "unread": int(row["nUnReadCount"] or 0),
                        })
                    conn.close()
                except sqlite3.Error:
                    logger.warning("Failed reading WeChat 3.x Session table", exc_info=True)

        # Apply filters
        if session_type in ("group", "private"):
            sessions = [s for s in sessions if s["type"] == session_type]
        kw = (keyword or "").strip().lower()
        if kw:
            sessions = [
                s
                for s in sessions
                if kw in f"{s['name']} {s['remark']} {s['nickname']} {s['username']} {s['summary']}".lower()
            ]

        total = len(sessions)
        return {
            "total": total,
            "count": len(sessions[offset : offset + limit]),
            "sessions": sessions[offset : offset + limit],
        }

    # ------------------------------------------------------------------
    # Message parsing & fetching
    # ------------------------------------------------------------------

    def _parse_message_record(
        self,
        *,
        msg_id: int,
        talker: str,
        msg_type: int,
        sub_type: int,
        is_sender: bool,
        create_time: int,
        raw_content: str,
        compress_blob: Any,
        bytes_extra: Any,
        explicit_sender: str = "",
    ) -> dict[str, Any]:
        is_group = talker.endswith("@chatroom")
        extra = _parse_bytes_extra(bytes_extra)
        sender_wxid = explicit_sender or (self.self_wxid if is_sender else "")
        body = raw_content or ""

        # In group chats, incoming messages often start with "wxid_xxx:\n..."
        if is_group and not is_sender:
            if not sender_wxid and extra.get("sender_wxid"):
                sender_wxid = extra["sender_wxid"]
            m_prefix = re.match(r"^([A-Za-z0-9_@.-]{3,64}):\r?\n(.*)$", body, re.S)
            if m_prefix:
                if not sender_wxid:
                    sender_wxid = m_prefix.group(1).strip()
                body = m_prefix.group(2)
        elif not is_sender and not sender_wxid:
            sender_wxid = talker

        sender_name = "我" if is_sender else (self._display_name(sender_wxid, talker if is_group else "") or sender_wxid or "对方")
        type_name = MSG_TYPE_NAMES.get(msg_type, f"type_{msg_type}")

        msg: dict[str, Any] = {
            "id": msg_id,
            "talker": talker,
            "type": msg_type,
            "sub_type": sub_type,
            "type_name": type_name,
            "is_sender": bool(is_sender),
            "sender_id": sender_wxid,
            "sender_name": sender_name,
            "create_time": create_time,
            "time": _format_ts(create_time),
            "content": "",
            "media_path": "",
            "media_kind": "",
            "file_name": "",
            "file_size": 0,
            "local_available": False,
            "quote": None,
            "link": None,
            "forward_record": None,
        }

        if msg_type == 1:
            msg["content"] = body.strip()
        elif msg_type == 3:
            # Image: prefer full .dat, fall back to thumbnail _t.dat
            mpath = self._resolve_relative_media(extra.get("media_rel", "")) or self._resolve_relative_media(extra.get("thumb_rel", ""))
            if not mpath:
                for p in extra.get("paths", []):
                    hit = self._resolve_relative_media(p)
                    if hit:
                        mpath = hit
                        break
            msg["media_kind"] = "image"
            msg["media_path"] = mpath
            msg["local_available"] = bool(mpath)
            msg["content"] = "[图片]"
        elif msg_type == 34:
            root = _safe_xml_root(body)
            dur_ms = 0
            if root is not None:
                v = root.find("voicemsg")
                if v is not None and (v.attrib.get("voicelength") or "").isdigit():
                    dur_ms = int(v.attrib["voicelength"])
            sec = max(1, round(dur_ms / 1000)) if dur_ms else 0
            msg["content"] = f"[语音 {sec}秒]" if sec else "[语音]"
        elif msg_type == 43:
            mpath = self._resolve_relative_media(extra.get("media_rel", "")) or self._resolve_relative_media(extra.get("thumb_rel", ""))
            if mpath and mpath.lower().endswith(".mp4"):
                msg["media_kind"] = "video"
                msg["media_path"] = mpath
                msg["local_available"] = True
            msg["content"] = "[视频]"
        elif msg_type == 47:
            msg["content"] = "[表情]"
        elif msg_type == 48:
            root = _safe_xml_root(body)
            loc = root.find("location") if root is not None else None
            label = (loc.attrib.get("label") or loc.attrib.get("poiname") or "") if loc is not None else ""
            msg["content"] = f"[位置] {label}".strip() if label else "[位置]"
        elif msg_type == 42:
            root = _safe_xml_root(body)
            nick = root.attrib.get("nickname", "") if root is not None else ""
            msg["content"] = f"[名片] {nick}".strip() if nick else "[名片]"
        elif msg_type == 50:
            msg["content"] = "[音视频通话]"
        elif msg_type in (10000, 10002):
            cleaned = _strip_xml_tags(body)
            msg["content"] = cleaned or "[系统消息]"
        elif msg_type == 49:
            xml_str = _decompress_wechat_blob(compress_blob) or body
            root = _safe_xml_root(xml_str)
            appmsg = root.find("appmsg") if root is not None else None
            if appmsg is None and root is not None and root.tag == "appmsg":
                appmsg = root
            app_type = sub_type
            if not app_type and appmsg is not None:
                t_txt = _xml_text(appmsg, "type")
                if t_txt.isdigit():
                    app_type = int(t_txt)
            msg["sub_type"] = app_type
            msg["type_name"] = APPMSG_SUBTYPE_NAMES.get(app_type, "复合消息")

            title = _xml_text(appmsg, "title")
            des = _xml_text(appmsg, "des")
            url = _xml_text(appmsg, "url")

            if app_type == 57:
                # Quote reply
                refer = appmsg.find("refermsg") if appmsg is not None else None
                q_sender = _xml_text(refer, "displayname") or _xml_text(refer, "chatusr")
                q_type = _xml_text(refer, "type")
                q_raw = _xml_text(refer, "content")
                if q_type == "3":
                    q_text = "[图片]"
                elif q_type == "43":
                    q_text = "[视频]"
                elif q_type == "47":
                    q_text = "[表情]"
                elif q_type == "49":
                    q_root = _safe_xml_root(q_raw)
                    q_title = _xml_text(q_root, "appmsg/title") or _xml_text(q_root, "title")
                    q_text = q_title or _strip_xml_tags(q_raw) or "[引用消息]"
                else:
                    q_text = _strip_xml_tags(q_raw)
                if q_text or q_sender:
                    msg["quote"] = {"sender": q_sender, "text": q_text}
                msg["content"] = title or _strip_xml_tags(body)
            elif app_type in (6, 74):
                # File attachment
                fname = title or "未知文件"
                totallen_s = _xml_text(appmsg, "appattach/totallen")
                fsize = int(totallen_s) if totallen_s.isdigit() else 0
                mpath = self._resolve_relative_media(extra.get("media_rel", ""))
                if not mpath:
                    for p in extra.get("paths", []):
                        hit = self._resolve_relative_media(p)
                        if hit and not hit.lower().endswith(".dat"):
                            mpath = hit
                            break
                if not mpath and fname:
                    mpath = self._load_file_index().get(fname.lower(), "")
                if mpath and os.path.isfile(mpath):
                    if not fsize:
                        try:
                            fsize = os.path.getsize(mpath)
                        except OSError:
                            pass
                    msg["local_available"] = True
                msg["media_kind"] = "file"
                msg["media_path"] = mpath
                msg["file_name"] = fname
                msg["file_ext"] = _extract_file_ext(fname)
                msg["file_size"] = fsize
                msg["content"] = f"[文件] {fname}"
            elif app_type == 19:
                # Merged forwarded chat record
                rec_xml = _xml_text(appmsg, "recorditem")
                fwd = _parse_forward_record_xml(rec_xml) if rec_xml else None
                if fwd:
                    if title and fwd["title"] == "聊天记录":
                        fwd["title"] = title
                    msg["forward_record"] = fwd
                    preview = " | ".join(
                        f"{it['sender_name']}: {(it['text'] or '[消息]')[:50]}"
                        for it in fwd["items"][:3]
                    )
                    msg["content"] = f"[{fwd['title']}] {preview}"
                else:
                    msg["content"] = f"[聊天记录] {title}" + (f" - {des}" if des else "")
            elif app_type in (2000, 2001):
                fee = _xml_text(appmsg, "wcpayinfo/feedesc") or _xml_text(appmsg, "wcpayinfo/sendertitle")
                memo = _xml_text(appmsg, "wcpayinfo/pay_memo")
                label = "转账" if app_type == 2000 else "红包"
                parts = [p for p in (fee, memo, title) if p]
                msg["content"] = f"[{label}] " + " ".join(parts[:2]) if parts else f"[{label}]"
            elif app_type in (5, 4, 33, 36, 51, 63):
                label = APPMSG_SUBTYPE_NAMES.get(app_type, "链接")
                if url:
                    msg["link"] = {"title": title or url, "desc": des, "url": url}
                msg["content"] = f"[{label}] {title}" + (f" - {des[:80]}" if des and des != title else "")
            else:
                msg["content"] = title or des or _strip_xml_tags(body) or f"[{msg['type_name']}]"
        else:
            msg["content"] = _strip_xml_tags(body) or f"[{type_name}]"

        return msg

    def _get_messages_v3(
        self,
        talker: str,
        limit: int = 50,
        offset: int = 0,
        since: Optional[int] = None,
        until: Optional[int] = None,
        msg_type: Optional[int] = None,
    ) -> dict[str, Any]:
        """Fetch messages across sharded WeChat 3.x ``Multi/MSG*.db`` files (latest-first pagination)."""
        msg_dbs = self._msg_db_paths()
        if not msg_dbs:
            return {"total": 0, "count": 0, "messages": []}

        where = ["StrTalker = ?"]
        params: list[Any] = [talker]
        if since is not None:
            where.append("CreateTime >= ?")
            params.append(int(since))
        if until is not None:
            where.append("CreateTime < ?")
            params.append(int(until))
        if msg_type is not None:
            where.append("Type = ?")
            params.append(int(msg_type))
        where_sql = " AND ".join(where)

        # Count per shard so we only read the shards needed for [offset, offset + limit)
        shard_counts: list[tuple[Path, int]] = []
        total = 0
        for dbp in reversed(msg_dbs):
            try:
                conn = self._connect(dbp)
                cnt = conn.execute(f"SELECT COUNT(*) FROM MSG WHERE {where_sql}", params).fetchone()[0]
                conn.close()
                if cnt > 0:
                    shard_counts.append((dbp, cnt))
                    total += cnt
            except sqlite3.Error:
                continue

        if total == 0:
            return {"total": 0, "count": 0, "messages": []}

        # Walk shards newest -> oldest to gather the exact slice
        raw_rows: list[dict] = []
        skip = offset
        remaining = limit
        for dbp, cnt in shard_counts:
            if remaining <= 0:
                break
            if skip >= cnt:
                skip -= cnt
                continue
            try:
                conn = self._connect(dbp)
                q = (
                    "SELECT localId, MsgSvrID, Type, SubType, IsSender, CreateTime, Sequence, "
                    "StrTalker, StrContent, CompressContent, BytesExtra "
                    f"FROM MSG WHERE {where_sql} ORDER BY CreateTime DESC, Sequence DESC, localId DESC "
                    "LIMIT ? OFFSET ?"
                )
                for r in conn.execute(q, params + [remaining, skip]):
                    raw_rows.append(dict(r))
                conn.close()
            except sqlite3.Error:
                continue
            remaining = limit - len(raw_rows)
            skip = 0

        # Parse and sort chronologically (oldest -> newest for chat reading)
        parsed = [
            self._parse_message_record(
                msg_id=int(r.get("MsgSvrID") or r.get("localId") or 0),
                talker=str(r.get("StrTalker") or talker),
                msg_type=int(r.get("Type") or 0),
                sub_type=int(r.get("SubType") or 0),
                is_sender=bool(r.get("IsSender")),
                create_time=int(r.get("CreateTime") or 0),
                raw_content=str(r.get("StrContent") or ""),
                compress_blob=r.get("CompressContent"),
                bytes_extra=r.get("BytesExtra"),
            )
            for r in raw_rows
        ]
        parsed.sort(key=lambda m: (m["create_time"], m["id"]))
        return {"total": total, "count": len(parsed), "messages": parsed}

    def _get_messages_v4(
        self,
        talker: str,
        limit: int = 50,
        offset: int = 0,
        since: Optional[int] = None,
        until: Optional[int] = None,
        msg_type: Optional[int] = None,
    ) -> dict[str, Any]:
        """Fetch messages across sharded WeChat 4.x ``message/message_*.db`` (``Msg_<md5>``)."""
        table_name = f"Msg_{hashlib.md5(talker.encode('utf-8')).hexdigest()}"
        msg_dbs = self._msg_db_paths()
        if not msg_dbs:
            return {"total": 0, "count": 0, "messages": []}

        where: list[str] = ["1=1"]
        params: list[Any] = []
        if since is not None:
            where.append("create_time >= ?")
            params.append(int(since))
        if until is not None:
            where.append("create_time < ?")
            params.append(int(until))
        if msg_type is not None:
            where.append("(local_type & 4294967295) = ?")
            params.append(int(msg_type))
        where_sql = " AND ".join(where)

        raw_rows: list[tuple[dict, dict[int, str]]] = []
        total = 0
        for dbp in reversed(msg_dbs):
            try:
                conn = self._connect(dbp)
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
                ).fetchone()
                if not exists:
                    conn.close()
                    continue
                cnt = conn.execute(f'SELECT COUNT(*) FROM "{table_name}" WHERE {where_sql}', params).fetchone()[0]
                total += cnt
                name2id: dict[int, str] = {}
                try:
                    for nr in conn.execute("SELECT rowid, user_name FROM Name2Id"):
                        name2id[int(nr[0])] = str(nr[1] or "")
                except sqlite3.Error:
                    pass
                cols = {r[1].lower() for r in conn.execute(f'PRAGMA table_info("{table_name}")')}
                comp_col = "compress_content" if "compress_content" in cols else "NULL"
                src_col = "real_sender_id" if "real_sender_id" in cols else "0"
                sort_col = "sort_seq" if "sort_seq" in cols else "create_time"
                q = (
                    f"SELECT local_id, server_id, local_type, create_time, {src_col} AS sender_num, "
                    f"message_content, {comp_col} AS compress_content "
                    f'FROM "{table_name}" WHERE {where_sql} ORDER BY create_time DESC, {sort_col} DESC '
                    "LIMIT ? OFFSET ?"
                )
                for r in conn.execute(q, params + [limit + offset, 0]):
                    raw_rows.append((dict(r), name2id))
                conn.close()
            except sqlite3.Error:
                continue

        raw_rows.sort(key=lambda pair: (int(pair[0].get("create_time") or 0), int(pair[0].get("local_id") or 0)), reverse=True)
        sliced = raw_rows[offset : offset + limit]

        parsed: list[dict[str, Any]] = []
        for r, n2i in sliced:
            ltype = int(r.get("local_type") or 0)
            base_type = ltype & 0xFFFFFFFF
            sub_type = (ltype >> 32) & 0xFFFFFFFF
            sender_wxid = n2i.get(int(r.get("sender_num") or 0), "")
            is_sender = bool(sender_wxid and sender_wxid == self.self_wxid)
            raw_mc = r.get("message_content")
            content_str = _decompress_wechat_blob(raw_mc) if isinstance(raw_mc, (bytes, bytearray, memoryview)) else str(raw_mc or "")
            parsed.append(
                self._parse_message_record(
                    msg_id=int(r.get("server_id") or r.get("local_id") or 0),
                    talker=talker,
                    msg_type=base_type,
                    sub_type=sub_type,
                    is_sender=is_sender,
                    create_time=int(r.get("create_time") or 0),
                    raw_content=content_str,
                    compress_blob=r.get("compress_content"),
                    bytes_extra=None,
                    explicit_sender=sender_wxid,
                )
            )
        parsed.sort(key=lambda m: (m["create_time"], m["id"]))
        return {"total": total, "count": len(parsed), "messages": parsed}

    def get_messages(
        self,
        talker: str,
        limit: int = 50,
        offset: int = 0,
        since: Optional[int] = None,
        until: Optional[int] = None,
        msg_type: Optional[int] = None,
    ) -> dict[str, Any]:
        if self.version == 4:
            return self._get_messages_v4(talker, limit=limit, offset=offset, since=since, until=until, msg_type=msg_type)
        return self._get_messages_v3(talker, limit=limit, offset=offset, since=since, until=until, msg_type=msg_type)

    def get_all_messages(
        self,
        talker: str,
        since: Optional[int] = None,
        until: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        """Retrieve all messages for a conversation in chronological order (for export/stats)."""
        out: list[dict[str, Any]] = []
        batch = 1000
        offset = 0
        while True:
            res = self.get_messages(talker, limit=batch, offset=offset, since=since, until=until)
            chunk = res["messages"]
            if not chunk:
                break
            out.extend(chunk)
            if len(chunk) < batch:
                break
            offset += len(chunk)
        out.sort(key=lambda m: (m["create_time"], m["id"]))
        return out

    # ------------------------------------------------------------------
    # Global / per-session keyword search
    # ------------------------------------------------------------------

    def search_messages(
        self,
        keyword: str,
        talker: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        kw = (keyword or "").strip()
        if not kw:
            return []
        results: list[dict[str, Any]] = []
        like_pat = f"%{kw}%"

        if self.version == 3:
            for dbp in reversed(self._msg_db_paths()):
                if len(results) >= limit:
                    break
                try:
                    conn = self._connect(dbp)
                    q = (
                        "SELECT localId, MsgSvrID, Type, SubType, IsSender, CreateTime, Sequence, "
                        "StrTalker, StrContent, CompressContent, BytesExtra "
                        "FROM MSG WHERE StrContent LIKE ?"
                    )
                    params: list[Any] = [like_pat]
                    if talker:
                        q += " AND StrTalker = ?"
                        params.append(talker)
                    q += " ORDER BY CreateTime DESC LIMIT ?"
                    params.append(limit - len(results))
                    for r in conn.execute(q, params):
                        m = self._parse_message_record(
                            msg_id=int(r["MsgSvrID"] or r["localId"] or 0),
                            talker=str(r["StrTalker"] or ""),
                            msg_type=int(r["Type"] or 0),
                            sub_type=int(r["SubType"] or 0),
                            is_sender=bool(r["IsSender"]),
                            create_time=int(r["CreateTime"] or 0),
                            raw_content=str(r["StrContent"] or ""),
                            compress_blob=r["CompressContent"],
                            bytes_extra=r["BytesExtra"],
                        )
                        m["session_name"] = self._display_name(m["talker"])
                        results.append(m)
                    conn.close()
                except sqlite3.Error:
                    continue
        else:
            # WeChat 4.x: search matching Msg_<md5> tables
            target_tables: list[tuple[str, str]] = []
            if talker:
                target_tables.append((talker, f"Msg_{hashlib.md5(talker.encode('utf-8')).hexdigest()}"))
            else:
                for s in self.list_sessions(limit=500)["sessions"]:
                    u = s["username"]
                    target_tables.append((u, f"Msg_{hashlib.md5(u.encode('utf-8')).hexdigest()}"))
            for dbp in reversed(self._msg_db_paths()):
                if len(results) >= limit:
                    break
                try:
                    conn = self._connect(dbp)
                    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    n2i: dict[int, str] = {}
                    if "Name2Id" in existing:
                        for nr in conn.execute("SELECT rowid, user_name FROM Name2Id"):
                            n2i[int(nr[0])] = str(nr[1] or "")
                    for u, tname in target_tables:
                        if tname not in existing or len(results) >= limit:
                            continue
                        for r in conn.execute(
                            f'SELECT local_id, server_id, local_type, create_time, real_sender_id, message_content '
                            f'FROM "{tname}" WHERE message_content LIKE ? ORDER BY create_time DESC LIMIT ?',
                            (like_pat, limit - len(results)),
                        ):
                            ltype = int(r["local_type"] or 0)
                            swxid = n2i.get(int(r["real_sender_id"] or 0), "")
                            m = self._parse_message_record(
                                msg_id=int(r["server_id"] or r["local_id"] or 0),
                                talker=u,
                                msg_type=ltype & 0xFFFFFFFF,
                                sub_type=(ltype >> 32) & 0xFFFFFFFF,
                                is_sender=bool(swxid and swxid == self.self_wxid),
                                create_time=int(r["create_time"] or 0),
                                raw_content=_decompress_wechat_blob(r["message_content"]),
                                compress_blob=None,
                                bytes_extra=None,
                                explicit_sender=swxid,
                            )
                            m["session_name"] = self._display_name(u)
                            results.append(m)
                    conn.close()
                except sqlite3.Error:
                    continue

        results.sort(key=lambda m: m["create_time"], reverse=True)
        return results[:limit]

    # ------------------------------------------------------------------
    # WeFlow-style Conversation Statistics / Analytics
    # ------------------------------------------------------------------

    def get_stats(
        self,
        talker: str,
        since: Optional[int] = None,
        until: Optional[int] = None,
    ) -> dict[str, Any]:
        """Compute WeFlow-style conversation analytics (counts, top senders, hours, types)."""
        msgs = self.get_all_messages(talker, since=since, until=until)
        total = len(msgs)
        if total == 0:
            return {
                "talker": talker,
                "session_name": self._display_name(talker),
                "total_messages": 0,
                "first_time": "",
                "last_time": "",
                "active_days": 0,
                "top_senders": [],
                "type_distribution": [],
                "hourly_distribution": [0] * 24,
                "monthly_distribution": [],
            }

        sender_counter: Counter[str] = Counter()
        type_counter: Counter[str] = Counter()
        day_counter: Counter[str] = Counter()
        month_counter: Counter[str] = Counter()
        hourly = [0] * 24

        for m in msgs:
            sender_counter[m["sender_name"] or "未知"] += 1
            type_counter[m["type_name"] or "其他"] += 1
            ts = m.get("create_time") or 0
            if ts:
                try:
                    dt = datetime.fromtimestamp(ts)
                    day_counter[dt.strftime("%Y-%m-%d")] += 1
                    month_counter[dt.strftime("%Y-%m")] += 1
                    hourly[dt.hour] += 1
                except (ValueError, OSError, OverflowError):
                    pass

        peak_hour = max(range(24), key=lambda h: hourly[h])
        busiest_day = day_counter.most_common(1)[0] if day_counter else ("", 0)

        return {
            "talker": talker,
            "session_name": self._display_name(talker),
            "total_messages": total,
            "first_time": msgs[0]["time"],
            "last_time": msgs[-1]["time"],
            "active_days": len(day_counter),
            "peak_hour": f"{peak_hour:02d}:00-{peak_hour:02d}:59",
            "busiest_day": {"date": busiest_day[0], "count": busiest_day[1]},
            "top_senders": [{"name": k, "count": v} for k, v in sender_counter.most_common(15)],
            "type_distribution": [{"type": k, "count": v} for k, v in type_counter.most_common(12)],
            "hourly_distribution": hourly,
            "monthly_distribution": [{"month": k, "count": v} for k, v in sorted(month_counter.items())],
        }
