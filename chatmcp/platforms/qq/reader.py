"""NTQQ decrypted SQLite reader, ``40800`` Protobuf parser & conversation analytics.

Reads decrypted NTQQ databases:
  - ``nt_msg.db``: ``c2c_msg_table`` (private chats) & ``group_msg_table`` (group chats)
  - ``profile_info.db``: ``profile_info_v6`` (``1000``=uid, ``1002``=uin, ``20002``=nickname, ``20009``=remark)
  - ``group_info.db``: group metadata & ``group_member*`` display names

Parses the canonical ``40800`` repeated ``MsgContent`` Protobuf schema documented by
``QQBackup/nt_msg_db_util`` (text, images, files, voice, video, stickers, reply quotes,
merged forwards, calls, system notices, and mixed multi-segment messages).
"""

from __future__ import annotations

import html
import logging
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("chatmcp.platforms.qq.reader")

# Segment content_type (field 45002 inside MsgContent)
SEG_TYPE_NAMES: dict[int, str] = {
    1: "文本",
    2: "图片",
    3: "文件",
    4: "语音",
    5: "视频",
    6: "表情",
    7: "引用回复",
    8: "灰条提示",
    9: "语音通话",
    10: "卡片",
    11: "商城表情",
    16: "合并转发",
    21: "通话",
}


# ----------------------------------------------------------------------
# Zero-dependency Protobuf wire decoder for NTQQ 40800 MsgBody
# ----------------------------------------------------------------------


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


def _decode_utf8(raw: bytes) -> str:
    return raw.decode("utf-8", errors="ignore").strip("\x00")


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


def _strip_xml(s: str) -> str:
    if not s:
        return ""
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def _parse_msg_content_segment(seg_bytes: bytes) -> dict[str, Any]:
    """Parse a single ``MsgContent`` Protobuf segment from NTQQ ``40800``."""
    seg: dict[str, Any] = {
        "content_type": 0,
        "text": "",
        "filename": "",
        "filepath": "",
        "local_path": "",
        "filesize": 0,
        "md5_hex": "",
        "cdn_url": "",
        "reply": None,
        "call_desc": "",
        "call_duration": 0,
        "sys_content": "",
        "fwd_meta": "",
        "legacy_fwd_xml": "",
    }
    text_fallbacks: list[str] = []
    ref_msg_bytes: Optional[bytes] = None
    reply_summary = ""
    reply_nick = ""

    for fn, wt, val in _iter_pb_fields(seg_bytes):
        if fn == 45002 and wt == 0:
            seg["content_type"] = int(val)
        elif fn == 45101 and wt == 2:
            seg["text"] += _decode_utf8(val)
        elif fn == 45402 and wt == 2:
            seg["filename"] = _decode_utf8(val)
        elif fn == 45403 and wt == 2:
            seg["filepath"] = _decode_utf8(val)
        elif fn == 45405 and wt == 0:
            seg["filesize"] = int(val)
        elif fn == 45406 and wt == 2:
            seg["md5_hex"] = val.hex().lower() if len(val) == 16 else _decode_utf8(val).lower()
        elif fn == 45802 and wt == 2 and not seg["cdn_url"]:
            seg["cdn_url"] = _decode_utf8(val)
        elif fn == 45812 and wt == 2 and not seg["local_path"]:
            seg["local_path"] = _decode_utf8(val)
        elif fn == 45814 and wt == 2 and not seg["local_path"]:
            seg["local_path"] = _decode_utf8(val)
        elif fn == 45815 and wt == 2:
            t = _decode_utf8(val).strip()
            if t:
                text_fallbacks.append(t)
        elif fn == 47413 and wt == 2:
            reply_summary = _decode_utf8(val).strip()
        elif fn == 47421 and wt == 2:
            reply_nick = _decode_utf8(val).strip()
        elif fn == 47710 and wt == 2:
            ref_msg_bytes = val
        elif fn == 47901 and wt == 2:
            seg["fwd_meta"] = _decode_utf8(val)
        elif fn == 48152 and wt == 0:
            seg["call_duration"] = int(val)
        elif fn == 48153 and wt == 2:
            seg["call_desc"] = _decode_utf8(val)
        elif fn == 48602 and wt == 2:
            seg["legacy_fwd_xml"] = _decode_utf8(val)
        elif fn == 80900 and wt == 2:
            seg["sys_content"] = _decode_utf8(val)
        elif fn == 45923 and wt == 2 and not seg["sys_content"]:
            seg["sys_content"] = _decode_utf8(val)

    if ref_msg_bytes:
        ref_seg = _parse_msg_content_segment(ref_msg_bytes)
        r_text = ref_seg.get("text") or reply_summary or (
            f"[文件] {ref_seg['filename']}" if ref_seg.get("filename") else ""
        )
        if r_text or reply_nick:
            seg["reply"] = {"sender": reply_nick, "text": r_text}
    elif reply_summary:
        seg["reply"] = {"sender": reply_nick, "text": reply_summary}

    if not seg["text"] and text_fallbacks and seg["content_type"] in (0, 1, 8, 10):
        seg["text"] = " ".join(text_fallbacks)
    return seg


def parse_40800_blob(blob: Any) -> list[dict[str, Any]]:
    """Decode NTQQ ``40800`` column into a list of parsed ``MsgContent`` dicts."""
    if not blob:
        return []
    if isinstance(blob, str):
        return [{"content_type": 1, "text": blob}]
    data = bytes(blob)
    segs: list[dict[str, Any]] = []
    has_outer_40800 = False
    for fn, wt, val in _iter_pb_fields(data):
        if fn == 40800 and wt == 2:
            has_outer_40800 = True
            segs.append(_parse_msg_content_segment(val))
    if not has_outer_40800:
        # Some older rows store a single MsgContent directly without the 40800 wrapper
        single = _parse_msg_content_segment(data)
        if any(
            single.get(k)
            for k in ("text", "filename", "local_path", "filepath", "reply", "call_desc", "sys_content", "fwd_meta", "legacy_fwd_xml")
        ) or single.get("content_type"):
            segs.append(single)
    return segs


def _parse_legacy_fwd_xml(xml_str: str) -> Optional[dict]:
    if not xml_str or "<" not in xml_str:
        return None
    try:
        idx = xml_str.find("<")
        root = ET.fromstring(xml_str[idx:])
    except ET.ParseError:
        return None
    title = ""
    items: list[dict] = []
    for elem in root.iter():
        tag = elem.tag.lower()
        txt = (elem.text or "").strip()
        if tag == "title" and txt and not title:
            title = txt
        elif tag == "summary" and txt:
            items.append({"sender_name": "", "text": txt, "files": [], "links": []})
    if not title and not items:
        return None
    return {"title": title or "聊天记录", "count": len(items), "items": items}


# ----------------------------------------------------------------------
# NTQQ Reader
# ----------------------------------------------------------------------


class QQReader:
    """Read-only reader for decrypted NTQQ databases (``nt_msg.db``, ``profile_info.db``, ``group_info.db``)."""

    def __init__(
        self,
        nt_data_dir: str | Path,
        decrypted_dir: str | Path,
        self_uin: str = "",
    ):
        self.nt_data_dir = Path(nt_data_dir).resolve()
        self.decrypted_dir = Path(decrypted_dir).resolve()
        self.self_uin = str(self_uin or "").strip()
        self._profiles_by_uid: Optional[dict[str, dict]] = None
        self._profiles_by_uin: Optional[dict[str, dict]] = None
        self._groups_map: Optional[dict[str, str]] = None
        self._group_members_map: Optional[dict[str, dict[str, str]]] = None
        self._media_index: Optional[dict[str, str]] = None

    def _connect(self, db_name: str) -> Optional[sqlite3.Connection]:
        p = self.decrypted_dir / db_name
        if not p.is_file():
            return None
        conn = sqlite3.connect(str(p))
        conn.row_factory = sqlite3.Row
        return conn

    # ------------------------------------------------------------------
    # Contact & Group metadata (schema-adaptive across NTQQ versions)
    # ------------------------------------------------------------------

    def _load_profiles(self) -> tuple[dict[str, dict], dict[str, dict]]:
        if self._profiles_by_uid is not None and self._profiles_by_uin is not None:
            return self._profiles_by_uid, self._profiles_by_uin
        by_uid: dict[str, dict] = {}
        by_uin: dict[str, dict] = {}
        conn = self._connect("profile_info.db")
        if conn is not None:
            try:
                tables = [
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND (sql IS NULL OR UPPER(sql) NOT LIKE 'CREATE VIRTUAL TABLE%')"
                    )
                ]
                # Prefer profile_info_v6 / profile_info_v* tables
                cand_tables = sorted(
                    [t for t in tables if "profile" in t.lower() or "buddy" in t.lower()],
                    key=lambda t: (0 if t.lower() == "profile_info_v6" else 1, t),
                )
                for tbl in cand_tables:
                    try:
                        cols = {r[1] for r in conn.execute(f'PRAGMA table_info("{tbl}")')}
                    except sqlite3.OperationalError:
                        continue
                    uid_col = next((c for c in ("1000", "uid", "nt_uid") if c in cols), None)
                    uin_col = next((c for c in ("1002", "uin", "qq") if c in cols), None)
                    nick_col = next((c for c in ("20002", "nick", "nickname") if c in cols), None)
                    remark_col = next((c for c in ("20009", "remark") if c in cols), None)
                    if not (uid_col or uin_col) or not (nick_col or remark_col):
                        continue
                    sel = [
                        f'"{uid_col}" AS uid' if uid_col else "'' AS uid",
                        f'"{uin_col}" AS uin' if uin_col else "'' AS uin",
                        f'"{nick_col}" AS nick' if nick_col else "'' AS nick",
                        f'"{remark_col}" AS remark' if remark_col else "'' AS remark",
                    ]
                    for row in conn.execute(f'SELECT {", ".join(sel)} FROM "{tbl}"'):
                        uid = str(row["uid"] or "").strip()
                        uin = str(row["uin"] or "").strip()
                        nick = str(row["nick"] or "").strip()
                        remark = str(row["remark"] or "").strip()
                        info = {
                            "uid": uid,
                            "uin": uin,
                            "nickname": nick,
                            "remark": remark,
                            "display_name": remark or nick or uin or uid,
                        }
                        if uid and uid not in by_uid:
                            by_uid[uid] = info
                        if uin and uin not in by_uin:
                            by_uin[uin] = info
            except sqlite3.Error:
                logger.warning("Failed reading profile_info.db", exc_info=True)
            finally:
                conn.close()
        self._profiles_by_uid = by_uid
        self._profiles_by_uin = by_uin
        return by_uid, by_uin

    def _load_groups(self) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
        if self._groups_map is not None and self._group_members_map is not None:
            return self._groups_map, self._group_members_map
        groups: dict[str, str] = {}
        members: dict[str, dict[str, str]] = {}
        conn = self._connect("group_info.db")
        if conn is not None:
            try:
                tables = [
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND (sql IS NULL OR UPPER(sql) NOT LIKE 'CREATE VIRTUAL TABLE%')"
                    )
                ]
                for tbl in tables:
                    tl = tbl.lower()
                    try:
                        cols = {r[1] for r in conn.execute(f'PRAGMA table_info("{tbl}")')}
                    except sqlite3.OperationalError:
                        continue
                    if "member" in tl:
                        gcode_col = next((c for c in ("group_code", "groupCode", "50001", "group_uin") if c in cols), None)
                        uid_col = next((c for c in ("uid", "member_uid", "1000") if c in cols), None)
                        uin_col = next((c for c in ("uin", "member_uin", "1002") if c in cols), None)
                        card_col = next((c for c in ("card_name", "cardName", "card", "20009") if c in cols), None)
                        nick_col = next((c for c in ("nick", "nickname", "nickName", "20002") if c in cols), None)
                        if gcode_col and (uid_col or uin_col) and (card_col or nick_col):
                            sel = [
                                f'"{gcode_col}" AS gc',
                                f'"{uid_col}" AS uid' if uid_col else "'' AS uid",
                                f'"{uin_col}" AS uin' if uin_col else "'' AS uin",
                                f'"{card_col}" AS card' if card_col else "'' AS card",
                                f'"{nick_col}" AS nick' if nick_col else "'' AS nick",
                            ]
                            for row in conn.execute(f'SELECT {", ".join(sel)} FROM "{tbl}"'):
                                gc = str(row["gc"] or "").strip()
                                disp = str(row["card"] or "").strip() or str(row["nick"] or "").strip()
                                if not gc or not disp:
                                    continue
                                gmap = members.setdefault(gc, {})
                                if row["uid"]:
                                    gmap[str(row["uid"]).strip()] = disp
                                if row["uin"]:
                                    gmap[str(row["uin"]).strip()] = disp
                    else:
                        gcode_col = next((c for c in ("group_code", "groupCode", "group_uin", "50001", "60001") if c in cols), None)
                        name_col = next((c for c in ("group_name", "groupName", "remark_name", "50003", "60007") if c in cols), None)
                        if gcode_col and name_col:
                            for row in conn.execute(f'SELECT "{gcode_col}" AS gc, "{name_col}" AS gn FROM "{tbl}"'):
                                gc = str(row["gc"] or "").strip()
                                gn = str(row["gn"] or "").strip()
                                if gc and gn and gc not in groups:
                                    groups[gc] = gn
            except sqlite3.Error:
                logger.warning("Failed reading group_info.db", exc_info=True)
            finally:
                conn.close()
        self._groups_map = groups
        self._group_members_map = members
        return groups, members

    def _resolve_user_name(self, uid: str = "", uin: str = "", group_code: str = "") -> str:
        by_uid, by_uin = self._load_profiles()
        if group_code:
            _g, gmem = self._load_groups()
            gm = gmem.get(str(group_code))
            if gm:
                if uid and gm.get(uid):
                    return gm[uid]
                if uin and gm.get(str(uin)):
                    return gm[str(uin)]
        if uid and uid in by_uid:
            return by_uid[uid]["display_name"]
        if uin and str(uin) in by_uin:
            return by_uin[str(uin)]["display_name"]
        return str(uin or uid or "未知用户")

    def _resolve_group_name(self, group_code: str) -> str:
        groups, _ = self._load_groups()
        return groups.get(str(group_code), f"QQ群 {group_code}")

    # ------------------------------------------------------------------
    # Local media / attachment lookup under nt_data/Pic & nt_data/File
    # ------------------------------------------------------------------

    def _load_media_index(self) -> dict[str, str]:
        if self._media_index is not None:
            return self._media_index
        idx: dict[str, str] = {}
        for sub in ("Pic", "File", "Video", "dataline"):
            root = self.nt_data_dir / sub
            if not root.is_dir():
                continue
            for r, _dirs, files in os.walk(root):
                for fn in files:
                    low = fn.lower()
                    full = os.path.join(r, fn)
                    if low not in idx:
                        idx[low] = full
                    stem = os.path.splitext(low)[0]
                    if len(stem) == 32 and stem not in idx:
                        idx[stem] = full
        self._media_index = idx
        return idx

    def _resolve_local_media(self, local_path: str = "", filename: str = "", md5_hex: str = "") -> str:
        for cand in (local_path,):
            if cand and os.path.isfile(cand):
                return os.path.normpath(cand)
        idx = self._load_media_index()
        if filename:
            hit = idx.get(filename.lower())
            if hit and os.path.isfile(hit):
                return hit
        if md5_hex:
            hit = idx.get(md5_hex.lower())
            if hit and os.path.isfile(hit):
                return hit
        return ""

    # ------------------------------------------------------------------
    # Session listing (C2C + Group aggregated from nt_msg.db)
    # ------------------------------------------------------------------

    def list_sessions(
        self,
        limit: int = 500,
        offset: int = 0,
        keyword: Optional[str] = None,
        session_type: Optional[str] = None,
    ) -> dict[str, Any]:
        conn = self._connect("nt_msg.db")
        if conn is None:
            return {"total": 0, "count": 0, "sessions": []}

        sessions: list[dict[str, Any]] = []
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}

            if "c2c_msg_table" in tables and session_type != "group":
                cols = {r[1] for r in conn.execute('PRAGMA table_info("c2c_msg_table")')}
                if "40030" in cols and "40050" in cols:
                    peer_uid_expr = '"40021"' if "40021" in cols else "''"
                    for row in conn.execute(
                        f'SELECT "40030" AS peer_uin, MAX({peer_uid_expr}) AS peer_uid, '
                        f'COUNT(*) AS cnt, MAX("40050") AS last_ts '
                        f'FROM "c2c_msg_table" WHERE "40030" IS NOT NULL AND "40030" != 0 '
                        f'GROUP BY "40030" ORDER BY last_ts DESC'
                    ):
                        uin = str(row["peer_uin"])
                        uid = str(row["peer_uid"] or "").strip()
                        name = self._resolve_user_name(uid=uid, uin=uin)
                        ts = int(row["last_ts"] or 0)
                        sessions.append({
                            "session_id": f"c2c:{uin}",
                            "peer_id": uin,
                            "peer_uid": uid,
                            "name": name,
                            "type": "private",
                            "message_count": int(row["cnt"] or 0),
                            "last_time": ts,
                            "last_time_str": _format_ts(ts),
                        })

            if "group_msg_table" in tables and session_type != "private":
                cols = {r[1] for r in conn.execute('PRAGMA table_info("group_msg_table")')}
                if "40030" in cols and "40050" in cols:
                    for row in conn.execute(
                        'SELECT "40030" AS group_uin, COUNT(*) AS cnt, MAX("40050") AS last_ts '
                        'FROM "group_msg_table" WHERE "40030" IS NOT NULL AND "40030" != 0 '
                        'GROUP BY "40030" ORDER BY last_ts DESC'
                    ):
                        guin = str(row["group_uin"])
                        name = self._resolve_group_name(guin)
                        ts = int(row["last_ts"] or 0)
                        sessions.append({
                            "session_id": f"group:{guin}",
                            "peer_id": guin,
                            "peer_uid": "",
                            "name": name,
                            "type": "group",
                            "message_count": int(row["cnt"] or 0),
                            "last_time": ts,
                            "last_time_str": _format_ts(ts),
                        })
        except sqlite3.Error:
            logger.warning("Failed listing NTQQ sessions", exc_info=True)
        finally:
            conn.close()

        sessions.sort(key=lambda s: s["last_time"], reverse=True)

        kw = (keyword or "").strip().lower()
        if kw:
            sessions = [
                s
                for s in sessions
                if kw in f"{s['name']} {s['peer_id']} {s['peer_uid']} {s['session_id']}".lower()
            ]

        total = len(sessions)
        sliced = sessions[offset : offset + limit]
        return {"total": total, "count": len(sliced), "sessions": sliced}

    # ------------------------------------------------------------------
    # Message decoding & fetching
    # ------------------------------------------------------------------

    def _row_to_message(self, row: sqlite3.Row, is_group: bool) -> dict[str, Any]:
        msg_id = int(row["msg_id"] or 0)
        ts = int(row["ts"] or 0)
        direction = int(row["direction"] or 0)
        sender_uid = str(row["sender_uid"] or "").strip()
        sender_uin = str(row["sender_uin"] or "").strip()
        peer_uin = str(row["peer_uin"] or "").strip()
        is_sender = direction in (1, 2) or (bool(self.self_uin) and sender_uin == self.self_uin)

        if is_sender:
            sender_name = "我"
        else:
            sender_name = self._resolve_user_name(
                uid=sender_uid,
                uin=sender_uin,
                group_code=peer_uin if is_group else "",
            )

        segs = parse_40800_blob(row["blob"])
        text_parts: list[str] = []
        images: list[str] = []
        image_urls: list[str] = []
        files: list[dict[str, Any]] = []
        quote: Optional[dict] = None
        forward_record: Optional[dict] = None
        first_seg_type = 0

        for seg in segs:
            ct = int(seg.get("content_type") or 0)
            if not first_seg_type and ct:
                first_seg_type = ct

            if seg.get("reply") and quote is None:
                quote = seg["reply"]

            if seg.get("text"):
                text_parts.append(seg["text"])

            if ct == 2 or (seg.get("md5_hex") and _extract_file_ext(seg.get("filename", "")) in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")):
                mpath = self._resolve_local_media(
                    local_path=seg.get("local_path") or seg.get("filepath", ""),
                    filename=seg.get("filename", ""),
                    md5_hex=seg.get("md5_hex", ""),
                )
                if mpath:
                    if mpath not in images:
                        images.append(mpath)
                elif seg.get("cdn_url"):
                    image_urls.append(seg["cdn_url"])
                else:
                    text_parts.append("[图片]")
            elif ct == 3 or (seg.get("filename") and ct not in (1, 2, 7)):
                fname = seg.get("filename") or os.path.basename(seg.get("local_path") or seg.get("filepath") or "") or "未知文件"
                mpath = self._resolve_local_media(
                    local_path=seg.get("local_path") or seg.get("filepath", ""),
                    filename=fname,
                    md5_hex=seg.get("md5_hex", ""),
                )
                fsize = int(seg.get("filesize") or 0)
                if mpath and not fsize:
                    try:
                        fsize = os.path.getsize(mpath)
                    except OSError:
                        pass
                files.append({
                    "file_name": fname,
                    "file_size": fsize,
                    "file_ext": _extract_file_ext(fname),
                    "media_path": mpath,
                    "local_available": bool(mpath and os.path.isfile(mpath)),
                })
            elif ct == 4:
                text_parts.append("[语音]")
            elif ct == 5:
                fname = seg.get("filename") or ""
                text_parts.append(f"[视频] {fname}".strip() if fname else "[视频]")
            elif ct in (6, 11):
                if not seg.get("text"):
                    text_parts.append("[表情]")
            elif seg.get("call_desc"):
                text_parts.append(f"[通话] {seg['call_desc']}")
            elif seg.get("sys_content"):
                text_parts.append(_strip_xml(seg["sys_content"]))
            elif seg.get("legacy_fwd_xml"):
                fwd = _parse_legacy_fwd_xml(seg["legacy_fwd_xml"])
                if fwd:
                    forward_record = fwd
            elif seg.get("fwd_meta"):
                text_parts.append(f"[合并转发] {seg['fwd_meta'][:80]}")

        content = "\n".join(p for p in text_parts if p).strip()
        if not content:
            if forward_record:
                content = f"[{forward_record['title']}]"
            elif images or image_urls:
                content = "[图片]"
            elif files:
                content = f"[文件] {files[0]['file_name']}"

        type_name = SEG_TYPE_NAMES.get(first_seg_type, "文本" if content else "消息")
        if forward_record:
            type_name = "聊天记录"
        elif files and not content.replace(f"[文件] {files[0]['file_name']}", "").strip():
            type_name = "文件"
        elif (images or image_urls) and content == "[图片]":
            type_name = "图片"

        return {
            "id": msg_id,
            "session_id": f"{'group' if is_group else 'c2c'}:{peer_uin}",
            "peer_id": peer_uin,
            "is_group": is_group,
            "is_sender": is_sender,
            "sender_id": sender_uin or sender_uid,
            "sender_name": sender_name,
            "create_time": ts,
            "time": _format_ts(ts),
            "type_name": type_name,
            "content": content,
            "quote": quote,
            "images": images,
            "image_urls": image_urls,
            "files": files,
            "forward_record": forward_record,
        }

    def _parse_session_id(self, session_id: str) -> tuple[str, str]:
        sid = (session_id or "").strip()
        if sid.startswith("group:"):
            return "group", sid[6:].strip()
        if sid.startswith("c2c:"):
            return "c2c", sid[4:].strip()
        return "c2c", sid

    def get_messages(
        self,
        session_id: str,
        limit: int = 50,
        offset: int = 0,
        since: Optional[int] = None,
        until: Optional[int] = None,
    ) -> dict[str, Any]:
        kind, peer_id = self._parse_session_id(session_id)
        table = "group_msg_table" if kind == "group" else "c2c_msg_table"
        conn = self._connect("nt_msg.db")
        if conn is None:
            return {"total": 0, "count": 0, "messages": []}

        try:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()
            if not exists:
                return {"total": 0, "count": 0, "messages": []}

            cols = {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}
            where = ['"40030" = ?']
            params: list[Any] = [int(peer_id) if peer_id.isdigit() else peer_id]
            if since is not None:
                where.append('"40050" >= ?')
                params.append(int(since))
            if until is not None:
                where.append('"40050" < ?')
                params.append(int(until))
            where_sql = " AND ".join(where)

            total = conn.execute(f'SELECT COUNT(*) FROM "{table}" WHERE {where_sql}', params).fetchone()[0]
            if total == 0:
                return {"total": 0, "count": 0, "messages": []}

            c_dir = '"40013"' if "40013" in cols else "0"
            c_suid = '"40020"' if "40020" in cols else "''"
            c_suin = '"40033"' if "40033" in cols else "''"
            c_blob = '"40800"' if "40800" in cols else "NULL"

            q = (
                f'SELECT "40001" AS msg_id, "40050" AS ts, {c_dir} AS direction, '
                f'{c_suid} AS sender_uid, {c_suin} AS sender_uin, "40030" AS peer_uin, '
                f'{c_blob} AS blob '
                f'FROM "{table}" WHERE {where_sql} ORDER BY "40050" DESC, "40001" DESC LIMIT ? OFFSET ?'
            )
            rows = conn.execute(q, params + [limit, offset]).fetchall()
            msgs = [self._row_to_message(r, is_group=(kind == "group")) for r in rows]
            msgs.sort(key=lambda m: (m["create_time"], m["id"]))
            return {"total": total, "count": len(msgs), "messages": msgs}
        except sqlite3.Error:
            logger.warning("Failed fetching NTQQ messages for %s", session_id, exc_info=True)
            return {"total": 0, "count": 0, "messages": []}
        finally:
            conn.close()

    def get_all_messages(
        self,
        session_id: str,
        since: Optional[int] = None,
        until: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        batch = 1000
        offset = 0
        while True:
            res = self.get_messages(session_id, limit=batch, offset=offset, since=since, until=until)
            chunk = res["messages"]
            if not chunk:
                break
            out.extend(chunk)
            if len(chunk) < batch:
                break
            offset += len(chunk)
        out.sort(key=lambda m: (m["create_time"], m["id"]))
        return out

    def search_messages(
        self,
        keyword: str,
        session_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        kw = (keyword or "").strip()
        if not kw:
            return []
        kw_bytes = kw.encode("utf-8")
        conn = self._connect("nt_msg.db")
        if conn is None:
            return []

        results: list[dict[str, Any]] = []
        try:
            tables_present = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            scan_targets: list[tuple[str, bool, Optional[str]]] = []
            if session_id:
                kind, pid = self._parse_session_id(session_id)
                scan_targets.append(("group_msg_table" if kind == "group" else "c2c_msg_table", kind == "group", pid))
            else:
                scan_targets.append(("c2c_msg_table", False, None))
                scan_targets.append(("group_msg_table", True, None))

            for tbl, is_grp, pid in scan_targets:
                if tbl not in tables_present or len(results) >= limit:
                    continue
                cols = {r[1] for r in conn.execute(f'PRAGMA table_info("{tbl}")')}
                if "40800" not in cols:
                    continue
                c_dir = '"40013"' if "40013" in cols else "0"
                c_suid = '"40020"' if "40020" in cols else "''"
                c_suin = '"40033"' if "40033" in cols else "''"
                where = ['instr("40800", ?) > 0']
                params: list[Any] = [kw_bytes]
                if pid:
                    where.append('"40030" = ?')
                    params.append(int(pid) if pid.isdigit() else pid)
                q = (
                    f'SELECT "40001" AS msg_id, "40050" AS ts, {c_dir} AS direction, '
                    f'{c_suid} AS sender_uid, {c_suin} AS sender_uin, "40030" AS peer_uin, '
                    f'"40800" AS blob FROM "{tbl}" WHERE {" AND ".join(where)} '
                    f'ORDER BY "40050" DESC LIMIT ?'
                )
                for row in conn.execute(q, params + [limit - len(results)]):
                    m = self._row_to_message(row, is_group=is_grp)
                    m["session_name"] = (
                        self._resolve_group_name(m["peer_id"])
                        if is_grp
                        else self._resolve_user_name(uin=m["peer_id"])
                    )
                    results.append(m)
        except sqlite3.Error:
            logger.warning("Failed searching NTQQ messages", exc_info=True)
        finally:
            conn.close()

        results.sort(key=lambda m: m["create_time"], reverse=True)
        return results[:limit]

    def get_stats(
        self,
        session_id: str,
        since: Optional[int] = None,
        until: Optional[int] = None,
    ) -> dict[str, Any]:
        kind, pid = self._parse_session_id(session_id)
        sname = self._resolve_group_name(pid) if kind == "group" else self._resolve_user_name(uin=pid)
        msgs = self.get_all_messages(session_id, since=since, until=until)
        total = len(msgs)
        if total == 0:
            return {
                "session_id": session_id,
                "session_name": sname,
                "total_messages": 0,
                "first_time": "",
                "last_time": "",
                "active_days": 0,
                "peak_hour": "-",
                "busiest_day": {"date": "", "count": 0},
                "top_senders": [],
                "type_distribution": [],
                "hourly_distribution": [0] * 24,
            }

        senders: Counter[str] = Counter()
        types: Counter[str] = Counter()
        days: Counter[str] = Counter()
        hourly = [0] * 24
        for m in msgs:
            senders[m["sender_name"] or "未知"] += 1
            types[m["type_name"] or "消息"] += 1
            ts = m.get("create_time") or 0
            if ts:
                try:
                    dt = datetime.fromtimestamp(ts)
                    days[dt.strftime("%Y-%m-%d")] += 1
                    hourly[dt.hour] += 1
                except (ValueError, OSError, OverflowError):
                    pass

        peak_h = max(range(24), key=lambda h: hourly[h])
        busiest = days.most_common(1)[0] if days else ("", 0)
        return {
            "session_id": session_id,
            "session_name": sname,
            "total_messages": total,
            "first_time": msgs[0]["time"],
            "last_time": msgs[-1]["time"],
            "active_days": len(days),
            "peak_hour": f"{peak_h:02d}:00-{peak_h:02d}:59",
            "busiest_day": {"date": busiest[0], "count": busiest[1]},
            "top_senders": [{"name": k, "count": v} for k, v in senders.most_common(15)],
            "type_distribution": [{"type": k, "count": v} for k, v in types.most_common(12)],
            "hourly_distribution": hourly,
        }
