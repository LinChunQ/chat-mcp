"""DingTalk decrypted SQLite reader, message parser, and exporter.

Adapted from E2ern1ty/dingwave-V3 (MIT License):
  - Reads `tbconversation`, `tbuser_profile_v2`, `im_image_info`, and 128 sharded
    message tables `tbmsg_000` .. `tbmsg_127`.
  - Parses 20+ message types (text, image, voice, file, rich text, quote, cards,
    approvals, video calls) and resolves local cached images & file attachments.
  - Supports CSV export per conversation and full/selected bundle export
    (`export.json` with AI-friendly `content` field + `images/` + `files/` + ZIP).
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger("chatmcp.platforms.dingtalk.reader")

CONTENT_TYPE_TEXT = 1
CONTENT_TYPE_IMAGE = 2
CONTENT_TYPE_VOICE = 300
CONTENT_TYPE_FILE = 501
CONTENT_TYPE_VIDEO_CALL = 1101
CONTENT_TYPE_RICH_TEXT = 1200
CONTENT_TYPE_APPROVAL = 1400
CONTENT_TYPE_INTERACTIVE_CARD = 2900
CONTENT_TYPE_MINI_APP_CARD = 2950
CONTENT_TYPE_QUOTE = 3100

CONTENT_TYPE_NAMES = {
    1: "文本",
    2: "图片",
    4: "文件",
    102: "系统消息",
    104: "系统通知",
    202: "链接",
    300: "语音",
    400: "视频",
    500: "位置",
    501: "文件",
    503: "文件",
    1101: "通话",
    1200: "富文本",
    1201: "交互卡片",
    1202: "系统提示",
    1400: "审批",
    1500: "任务",
    1600: "日程",
    2900: "互动卡片",
    2950: "小程序卡片",
    3100: "引用消息",
}


def _clean_surrogates(s: str) -> str:
    if not isinstance(s, str):
        return str(s)
    return "".join(ch for ch in s if not (0xD800 <= ord(ch) <= 0xDFFF))


def _format_ms(ts_ms: Optional[int]) -> str:
    if not ts_ms:
        return ""
    try:
        return datetime.fromtimestamp(ts_ms / 1000.0).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError, OverflowError):
        return str(ts_ms)


def _format_file_size(size: int) -> str:
    if not size:
        return ""
    val = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024:
            return f"{val:.0f}{unit}"
        val /= 1024.0
    return f"{val:.1f}TB"


def _sanitize_filename(name: str, fallback: str = "file", max_len: int = 160) -> str:
    cleaned = "".join("_" if c in '<>:"/\\|?*\r\n\t' else c for c in (name or "").strip()).strip(". ")
    if not cleaned:
        return fallback
    if len(cleaned) > max_len:
        stem, ext = os.path.splitext(cleaned)
        return stem[: max(1, max_len - len(ext))] + ext
    return cleaned


def _extract_ext_from_attachment(content_data: dict) -> dict:
    atts = content_data.get("attachments", [])
    if not atts or not isinstance(atts, list):
        return {}
    first = atts[0]
    if not isinstance(first, dict):
        return {}
    ext = first.get("extension", {})
    if isinstance(ext, str):
        try:
            ext = json.loads(ext)
        except json.JSONDecodeError:
            ext = {}
    return ext if isinstance(ext, dict) else {}


def _extract_rich_text(content_data: dict) -> str:
    ext = _extract_ext_from_attachment(content_data)
    if ext.get("markdown"):
        lines = str(ext["markdown"]).split("\n")
        cleaned = [ln for ln in lines if not ln.startswith("> ###### ") and not ln.startswith("---")]
        return "\n".join(cleaned).strip()
    if ext.get("title"):
        return str(ext["title"])
    if ext.get("desc"):
        return str(ext["desc"])
    return ""


def _extract_quote_text(content_data: dict) -> str:
    ext = _extract_ext_from_attachment(content_data)
    if ext.get("desc"):
        return str(ext["desc"])
    if ext.get("title"):
        return str(ext["title"])
    return str(content_data.get("text", ""))


def _extract_card_text(content_data: dict) -> str:
    ext = _extract_ext_from_attachment(content_data)
    if ext.get("searchDesc"):
        return str(ext["searchDesc"])
    last_i18n = ext.get("LastMessageI18n", "")
    if last_i18n:
        try:
            obj = json.loads(last_i18n) if isinstance(last_i18n, str) else last_i18n
            if isinstance(obj, dict) and obj.get("zh_CN"):
                return str(obj["zh_CN"])
        except json.JSONDecodeError:
            pass
    if ext.get("interactiveCardLastMessage"):
        return str(ext["interactiveCardLastMessage"])
    if ext.get("title"):
        return str(ext["title"])
    return ""


def _extract_approval_text(content_data: dict) -> str:
    ext = _extract_ext_from_attachment(content_data)
    if ext.get("markdown"):
        return str(ext["markdown"])
    if ext.get("title"):
        return str(ext["title"])
    return ""


class DingTalkReader:
    """Thread-safe reader for a decrypted DingTalk SQLite database."""

    def __init__(self, data_dir: str | Path, decrypted_db_path: str | Path, user_uid: str = ""):
        self.data_dir = Path(data_dir).resolve()
        self.db_path = Path(decrypted_db_path).resolve()
        self.user_uid = (user_uid or "").strip()
        self._cid_table_cache: dict[str, str] = {}
        self._existing_msg_tables: Optional[list[str]] = None
        self._user_cache: Optional[dict[str, dict]] = None

    def _connect(self) -> sqlite3.Connection:
        if not self.db_path.is_file():
            raise FileNotFoundError(f"尚未解密钉钉数据库：{self.db_path}")
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _get_msg_tables(self, conn: sqlite3.Connection) -> list[str]:
        if self._existing_msg_tables is not None:
            return self._existing_msg_tables
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'tbmsg_%' ORDER BY name"
        ).fetchall()
        self._existing_msg_tables = [r["name"] for r in rows]
        return self._existing_msg_tables

    def _get_user_map(self, conn: sqlite3.Connection) -> dict[str, dict]:
        if self._user_cache is not None:
            return self._user_cache
        users: dict[str, dict] = {}
        try:
            rows = conn.execute("SELECT uid, nick, realName FROM tbuser_profile_v2").fetchall()
            for r in rows:
                uid_str = str(r["uid"])
                users[uid_str] = {
                    "uid": r["uid"],
                    "nick": _clean_surrogates(r["nick"] or ""),
                    "real_name": _clean_surrogates(r["realName"] or ""),
                }
        except sqlite3.OperationalError:
            pass
        self._user_cache = users
        return users

    def _resolve_user_name(self, conn: sqlite3.Connection, uid: object) -> str:
        if uid is None or uid == "":
            return ""
        umap = self._get_user_map(conn)
        u = umap.get(str(uid))
        if u:
            return u["real_name"] or u["nick"] or str(uid)
        return str(uid)

    def _find_msg_table(self, conn: sqlite3.Connection, cid: str) -> Optional[str]:
        if cid in self._cid_table_cache:
            return self._cid_table_cache[cid]
        for table in self._get_msg_tables(conn):
            try:
                row = conn.execute(f'SELECT 1 FROM "{table}" WHERE cid = ? LIMIT 1', (cid,)).fetchone()
                if row:
                    self._cid_table_cache[cid] = table
                    return table
            except sqlite3.OperationalError:
                continue
        return None

    # ------------------------------------------------------------------
    # Stats & Conversations
    # ------------------------------------------------------------------

    def get_stats(self) -> dict:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*), SUM(CASE WHEN type=1 THEN 1 ELSE 0 END), "
                "SUM(CASE WHEN type=2 THEN 1 ELSE 0 END) FROM tbconversation WHERE status=1"
            ).fetchone()
            total_msgs = 0
            for table in self._get_msg_tables(conn):
                try:
                    total_msgs += conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                except sqlite3.OperationalError:
                    continue
            total_users = len(self._get_user_map(conn))
            return {
                "total_conversations": int(row[0] or 0),
                "single_chats": int(row[1] or 0),
                "group_chats": int(row[2] or 0),
                "total_messages": total_msgs,
                "total_users": total_users,
            }
        finally:
            conn.close()

    def list_conversations(
        self,
        limit: int = 500,
        offset: int = 0,
        keyword: Optional[str] = None,
        conv_type: Optional[str] = None,
    ) -> dict:
        conn = self._connect()
        try:
            umap = self._get_user_map(conn)
            sql = """
                SELECT cid, type, title, memberCount, createAt, lastModify,
                       unreadCount, top, ownerId
                FROM tbconversation
                WHERE status = 1
            """
            params: list = []
            if conv_type == "single":
                sql += " AND type = 1"
            elif conv_type == "group":
                sql += " AND type != 1"
            sql += " ORDER BY top DESC, lastModify DESC"

            rows = conn.execute(sql, params).fetchall()
            kw_low = (keyword or "").strip().lower()
            items: list[dict] = []

            for row in rows:
                cid = row["cid"]
                is_single = row["type"] == 1
                title = _clean_surrogates(row["title"] or "")
                other_uid = ""
                if is_single and ":" in cid:
                    parts = cid.split(":")
                    other_uid = parts[1] if (self.user_uid and parts[0] == self.user_uid) else parts[0]
                    if other_uid == self.user_uid and len(parts) > 1:
                        other_uid = parts[1]
                    u = umap.get(other_uid)
                    if u:
                        title = u["nick"] or u["real_name"] or title
                if not title:
                    title = cid

                if kw_low and kw_low not in title.lower() and kw_low not in cid.lower():
                    continue

                items.append(
                    {
                        "id": cid,
                        "cid": cid,
                        "name": title,
                        "title": title,
                        "type": "single" if is_single else "group",
                        "member_count": int(row["memberCount"] or 0),
                        "create_at": row["createAt"] or 0,
                        "last_modify": row["lastModify"] or 0,
                        "last_message_time": int((row["lastModify"] or 0) // 1000),
                        "unread_count": int(row["unreadCount"] or 0),
                        "is_top": bool((row["top"] or 0) > 0),
                        "other_uid": other_uid,
                    }
                )

            total = len(items)
            sliced = items[offset : offset + limit]
            return {"total": total, "count": len(sliced), "conversations": sliced}
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Messages & Search
    # ------------------------------------------------------------------

    def _parse_attachments(self, attachments_raw: str, content_data: dict) -> list[dict]:
        attachments: list[dict] = []
        content_att_map: dict[str, str] = {}
        content_atts = content_data.get("attachments", [])
        if isinstance(content_atts, list):
            for ca in content_atts:
                if not isinstance(ca, dict):
                    continue
                ext = ca.get("extension", {})
                if isinstance(ext, str):
                    try:
                        ext = json.loads(ext)
                    except json.JSONDecodeError:
                        ext = {}
                fname = (ext.get("f_name", "") if isinstance(ext, dict) else "") or ca.get("filename", "")
                fp = ca.get("filepath", "")
                if fname and fp:
                    content_att_map[fname] = fp

        def _parse_one(att: dict) -> dict:
            att_type = att.get("type", 0)
            ext = att.get("extension", {})
            if isinstance(ext, str):
                try:
                    ext = json.loads(ext)
                except json.JSONDecodeError:
                    pass
            a: dict = {
                "type": att_type,
                "url": att.get("url", ""),
                "size": att.get("size", 0),
            }
            if att_type == 501 or (isinstance(ext, dict) and ext.get("f_name")):
                a["filename"] = ext.get("f_name", "") if isinstance(ext, dict) else ""
                try:
                    a["file_size"] = int(ext.get("f_size", 0)) if isinstance(ext, dict) else 0
                except (ValueError, TypeError):
                    a["file_size"] = 0
                a["file_type"] = ext.get("f_type", "") if isinstance(ext, dict) else ""
                candidates = []
                if isinstance(ext, dict) and ext.get("path"):
                    candidates.append(ext["path"])
                if att.get("filepath"):
                    candidates.append(att["filepath"])
                if a["filename"] in content_att_map:
                    candidates.append(content_att_map[a["filename"]])
                fpath = ""
                for p in candidates:
                    if p and not str(p).startswith("\\\\") and os.path.isfile(p):
                        fpath = str(p)
                        break
                if not fpath and candidates:
                    fpath = str(candidates[0])
                if fpath and not fpath.startswith("\\\\") and os.path.isfile(fpath):
                    a["local_available"] = True
                    a["local_path"] = fpath
                else:
                    a["local_available"] = False
            return a

        try:
            if attachments_raw:
                att_list = json.loads(attachments_raw)
                if isinstance(att_list, list):
                    for item in att_list:
                        if isinstance(item, str):
                            item = json.loads(item)
                        if isinstance(item, dict):
                            attachments.append(_parse_one(item))
        except (json.JSONDecodeError, TypeError):
            pass

        if not attachments and isinstance(content_atts, list):
            for item in content_atts:
                if isinstance(item, dict):
                    attachments.append(_parse_one(item))

        return attachments

    def _get_image_info(self, conn: sqlite3.Connection, cid: str, mid: str, content_data: dict) -> dict:
        info: dict = {"file_size": 0, "url": "", "cached": False, "local_path": "", "images": []}
        try:
            rows = conn.execute(
                "SELECT url, local_path, size FROM im_image_info WHERE cid = ? AND mid = ?",
                (cid, mid),
            ).fetchall()
            for r in rows:
                lp = r["local_path"] or ""
                if lp and os.path.isfile(lp) and os.path.getsize(lp) > 500:
                    info["images"].append(
                        {
                            "file_size": os.path.getsize(lp),
                            "url": r["url"] or "",
                            "cached": True,
                            "local_path": lp,
                        }
                    )
        except sqlite3.OperationalError:
            pass

        if info["images"]:
            first = info["images"][0]
            info["file_size"] = first["file_size"]
            info["url"] = first["url"]
            info["cached"] = True
            info["local_path"] = first["local_path"]
            return info

        blurred = content_data.get("blurredPath", "")
        if blurred and os.path.isfile(blurred) and os.path.getsize(blurred) > 500:
            img = {
                "file_size": os.path.getsize(blurred),
                "url": "",
                "cached": True,
                "local_path": blurred,
            }
            info["images"].append(img)
            info["file_size"] = img["file_size"]
            info["cached"] = True
            info["local_path"] = blurred

        return info

    def _parse_row(self, row: sqlite3.Row, conn: sqlite3.Connection) -> dict:
        ct = row["contentType"] or 0
        raw_content = row["content"] or ""
        raw_att = row["attachments"] or ""

        try:
            content_data = json.loads(raw_content) if raw_content else {}
            if not isinstance(content_data, dict):
                content_data = {"text": str(content_data)}
        except json.JSONDecodeError:
            content_data = {"text": raw_content}

        if ct == CONTENT_TYPE_TEXT:
            text = str(content_data.get("text", ""))
        elif ct == CONTENT_TYPE_IMAGE:
            text = "[图片]"
        elif ct == CONTENT_TYPE_VOICE:
            text = "[语音]"
        elif ct == CONTENT_TYPE_FILE:
            text = "[文件]"
        elif ct in (CONTENT_TYPE_RICH_TEXT, 1201, 1202):
            text = _extract_rich_text(content_data)
        elif ct == CONTENT_TYPE_QUOTE:
            text = _extract_quote_text(content_data)
        elif ct in (CONTENT_TYPE_INTERACTIVE_CARD, CONTENT_TYPE_MINI_APP_CARD):
            text = _extract_card_text(content_data)
        elif ct == CONTENT_TYPE_APPROVAL:
            text = _extract_approval_text(content_data)
        elif ct == CONTENT_TYPE_VIDEO_CALL:
            text = "[通话记录]"
        else:
            text = str(content_data.get("text", ""))

        text = _clean_surrogates(text)
        sender_id = row["senderId"]
        sender_name = self._resolve_user_name(conn, sender_id)
        atts = self._parse_attachments(raw_att, content_data)

        at_ids = {}
        try:
            if row["atIds"]:
                parsed_at = json.loads(row["atIds"])
                if isinstance(parsed_at, dict):
                    at_ids = parsed_at
        except json.JSONDecodeError:
            pass

        created_ms = int(row["createdAt"] or 0)
        msg: dict = {
            "id": row["mid"],
            "cid": row["cid"],
            "sender_id": sender_id,
            "sender_name": sender_name,
            "content_type": ct,
            "type_name": CONTENT_TYPE_NAMES.get(ct, f"类型({ct})"),
            "text": text,
            "content": text,
            "created_at": created_ms,
            "send_time": int(created_ms // 1000) if created_ms else 0,
            "created_at_str": _format_ms(created_ms),
            "at_ids": at_ids,
            "attachments": atts,
        }

        if ct == CONTENT_TYPE_IMAGE or "[图片]" in text:
            msg["image_info"] = self._get_image_info(conn, row["cid"], row["mid"], content_data)

        return msg

    def get_messages(
        self,
        cid: str,
        limit: int = 50,
        offset: int = 0,
        since_ms: Optional[int] = None,
        until_ms: Optional[int] = None,
    ) -> dict:
        conn = self._connect()
        try:
            table = self._find_msg_table(conn, cid)
            if not table:
                return {"total": 0, "count": 0, "messages": []}

            where = "WHERE cid = ? AND recallStatus = 0"
            params: list = [cid]
            if since_ms is not None:
                where += " AND createdAt >= ?"
                params.append(since_ms)
            if until_ms is not None:
                where += " AND createdAt <= ?"
                params.append(until_ms)

            total = conn.execute(f'SELECT COUNT(*) FROM "{table}" {where}', params).fetchone()[0]
            actual_offset = max(0, total - limit - offset)
            actual_limit = min(limit, max(0, total - offset))
            if actual_limit <= 0:
                return {"total": total, "count": 0, "messages": []}

            sql = f'''
                SELECT primaryKey, cid, localId, mid, senderId, type, creatorType,
                       createdAt, lastModify, contentType, content, recallStatus,
                       atIds, attachments, extension, readStatus, sentlocaltime
                FROM "{table}" {where}
                ORDER BY createdAt ASC
                LIMIT ? OFFSET ?
            '''
            rows = conn.execute(sql, params + [actual_limit, actual_offset]).fetchall()
            msgs = [self._parse_row(r, conn) for r in rows]
            return {"total": total, "count": len(msgs), "messages": msgs}
        finally:
            conn.close()

    def search_messages(
        self,
        keyword: str,
        cid: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        kw = (keyword or "").strip()
        if not kw:
            return []
        conn = self._connect()
        try:
            if cid:
                t = self._find_msg_table(conn, cid)
                tables = [t] if t else []
            else:
                tables = self._get_msg_tables(conn)

            results: list[dict] = []
            for table in tables:
                try:
                    if cid:
                        rows = conn.execute(
                            f'''SELECT primaryKey, cid, localId, mid, senderId, type, creatorType,
                                       createdAt, lastModify, contentType, content, recallStatus,
                                       atIds, attachments, extension, readStatus, sentlocaltime
                                FROM "{table}"
                                WHERE cid = ? AND content LIKE ? AND recallStatus = 0
                                ORDER BY createdAt DESC LIMIT ?''',
                            (cid, f"%{kw}%", limit),
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            f'''SELECT primaryKey, cid, localId, mid, senderId, type, creatorType,
                                       createdAt, lastModify, contentType, content, recallStatus,
                                       atIds, attachments, extension, readStatus, sentlocaltime
                                FROM "{table}"
                                WHERE content LIKE ? AND recallStatus = 0
                                ORDER BY createdAt DESC LIMIT ?''',
                            (f"%{kw}%", limit),
                        ).fetchall()
                    for r in rows:
                        results.append(self._parse_row(r, conn))
                except sqlite3.OperationalError:
                    continue

            results.sort(key=lambda m: m.get("created_at") or 0, reverse=True)
            return results[:limit]
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Export: CSV & Full/Selected Bundle (JSON + images + files + ZIP)
    # ------------------------------------------------------------------

    def _fetch_all_messages_for_cid(
        self, conn: sqlite3.Connection, cid: str, since_ms: Optional[int] = None
    ) -> list[dict]:
        table = self._find_msg_table(conn, cid)
        if not table:
            return []
        where = "WHERE cid = ? AND recallStatus = 0"
        params: list = [cid]
        if since_ms is not None:
            where += " AND createdAt >= ?"
            params.append(since_ms)
        sql = f'''
            SELECT primaryKey, cid, localId, mid, senderId, type, creatorType,
                   createdAt, lastModify, contentType, content, recallStatus,
                   atIds, attachments, extension, readStatus, sentlocaltime
            FROM "{table}" {where}
            ORDER BY createdAt ASC
        '''
        rows = conn.execute(sql, params).fetchall()
        return [self._parse_row(r, conn) for r in rows]

    def build_session_csv(self, cid: str) -> bytes:
        conn = self._connect()
        try:
            all_msgs = self._fetch_all_messages_for_cid(conn, cid)
        finally:
            conn.close()

        buf = io.StringIO()
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(["时间", "发送人", "发送人ID", "类型", "内容", "附件/图片路径"])
        for m in all_msgs:
            media_refs = []
            img_info = m.get("image_info") or {}
            if img_info.get("local_path"):
                media_refs.append(img_info["local_path"])
            for a in m.get("attachments") or []:
                if a.get("local_path"):
                    media_refs.append(a["local_path"])
                elif a.get("filename"):
                    media_refs.append(a["filename"])
            writer.writerow(
                [
                    m["created_at_str"],
                    m["sender_name"],
                    m["sender_id"] if m["sender_id"] is not None else "",
                    m["type_name"],
                    m["text"],
                    "; ".join(media_refs),
                ]
            )
        return buf.getvalue().encode("utf-8")

    @staticmethod
    def _build_agent_content(msg: dict) -> str:
        text = msg.get("text", "")
        ct = msg.get("content_type", 0)
        at_ids = msg.get("at_ids", {})
        if isinstance(at_ids, dict):
            for uid, name in at_ids.items():
                text = text.replace(f"@{uid}", f"@{name}")

        content = text
        img_paths = msg.get("image_export_paths") or []
        if not img_paths and msg.get("attachment_export_path"):
            img_paths = [msg["attachment_export_path"]]

        if ct == CONTENT_TYPE_IMAGE:
            content = f"[图片: {img_paths[0]}]" if (img_paths and img_paths[0]) else "[图片未下载到本地]"
        elif "[图片]" in content:
            for ip in img_paths:
                content = content.replace("[图片]", f"[图片: {ip}]" if ip else "[图片未下载到本地]", 1)
            content = content.replace("[图片]", "[图片未下载到本地]")

        content = content.replace("[语音]", "[语音消息]")

        att_lines = []
        for att in msg.get("attachments", []):
            fname = att.get("filename", "")
            if not fname:
                continue
            exp = att.get("export_path", "")
            fsize = att.get("file_size", 0)
            if exp:
                sz_str = _format_file_size(fsize)
                ref = f"[附件: {fname}" + (f" ({sz_str})" if sz_str else "") + f" | {exp}]"
                att_lines.append(ref)
            elif att.get("local_available") is False:
                att_lines.append(f"[附件未下载: {fname}]")
            if "[文件]" in content and exp:
                content = content.replace("[文件]", "", 1)

        if att_lines:
            if content.strip():
                content += "\n"
            content += "\n".join(att_lines)
        return content.strip()

    def export_bundle(
        self,
        out_dir: Path,
        cids: Optional[list[str]] = None,
        since_ms: Optional[int] = None,
        include_attachments: bool = True,
        create_zip: bool = True,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> dict:
        """Export selected (or all) conversations into `out_dir` with `export.json`, `images/`, `files/`, and optional `.zip`."""
        out_dir = out_dir.resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        images_dir = out_dir / "images"
        files_dir = out_dir / "files"

        conv_res = self.list_conversations(limit=10000)
        conv_map = {c["cid"]: c for c in conv_res["conversations"]}
        target_cids = cids if cids else [c["cid"] for c in conv_res["conversations"]]

        conn = self._connect()
        total_msgs = 0
        img_count = 0
        file_count = 0
        exported_convs: list[dict] = []

        try:
            total_convs = len(target_cids)
            for idx, cid in enumerate(target_cids, 1):
                cmeta = conv_map.get(cid, {"cid": cid, "title": cid, "type": "group", "member_count": 0})
                if progress_cb:
                    progress_cb(f"正在导出钉钉会话 ({idx}/{total_convs})：{cmeta['title'][:30]}")
                raw_msgs = self._fetch_all_messages_for_cid(conn, cid, since_ms=since_ms)
                serialized = []
                for m in raw_msgs:
                    if include_attachments:
                        img_info = m.get("image_info") or {}
                        imgs = img_info.get("images") or []
                        if imgs:
                            images_dir.mkdir(exist_ok=True)
                            exp_paths = []
                            for i_idx, im in enumerate(imgs):
                                lp = im.get("local_path", "")
                                if lp and os.path.isfile(lp):
                                    ext = os.path.splitext(lp)[1] or ".jpg"
                                    safe_cid = _sanitize_filename(cid.split(":")[0], "c", 30)
                                    dst_name = _sanitize_filename(f"{safe_cid}_{m['id']}_{i_idx}{ext}")
                                    dst = images_dir / dst_name
                                    try:
                                        shutil.copy2(lp, dst)
                                        exp_paths.append(f"images/{dst.name}")
                                        img_count += 1
                                    except OSError:
                                        exp_paths.append(None)
                                else:
                                    exp_paths.append(None)
                            m["image_export_paths"] = exp_paths
                            primary = next((p for p in exp_paths if p), "")
                            if primary:
                                m["attachment_export_path"] = primary

                        for att in m.get("attachments") or []:
                            if att.get("local_available") and att.get("local_path") and os.path.isfile(att["local_path"]):
                                files_dir.mkdir(exist_ok=True)
                                fname = _sanitize_filename(att.get("filename") or f"{m['id']}.bin")
                                dst = files_dir / fname
                                if dst.exists():
                                    stem, ext = os.path.splitext(fname)
                                    dst = files_dir / f"{stem}_{m['id']}{ext}"
                                try:
                                    shutil.copy2(att["local_path"], dst)
                                    att["export_path"] = f"files/{dst.name}"
                                    file_count += 1
                                except OSError:
                                    pass

                    serialized.append(
                        {
                            "message_id": m["id"],
                            "sender_id": m["sender_id"],
                            "sender_name": m["sender_name"],
                            "content_type": m["content_type"],
                            "content_type_name": m["type_name"],
                            "text": m["text"],
                            "content": self._build_agent_content(m),
                            "created_at": m["created_at"],
                            "created_at_str": m["created_at_str"],
                            "attachments": m["attachments"],
                            "at_ids": m["at_ids"],
                        }
                    )

                total_msgs += len(serialized)
                exported_convs.append(
                    {
                        "conversation_id": cid,
                        "title": cmeta["title"],
                        "type": cmeta["type"],
                        "member_count": cmeta.get("member_count", 0),
                        "message_count": len(serialized),
                        "messages": serialized,
                    }
                )
        finally:
            conn.close()

        export_payload = {
            "export_time": datetime.now().isoformat(),
            "export_type": "selected" if cids else "full",
            "since_ms": since_ms,
            "total_conversations": len(exported_convs),
            "total_messages": total_msgs,
            "conversations": exported_convs,
        }
        json_path = out_dir / "export.json"
        json_path.write_text(json.dumps(export_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        zip_path_str = ""
        if create_zip:
            if progress_cb:
                progress_cb("正在打包 ZIP 归档...")
            zip_path = out_dir.parent / f"{out_dir.name}.zip"
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                for fp in sorted(out_dir.rglob("*")):
                    if fp.is_file():
                        zf.write(fp, fp.relative_to(out_dir))
            zip_path_str = str(zip_path)

        summary = f"钉钉导出完成：{len(exported_convs)} 个会话，{total_msgs} 条消息（图片 {img_count} 张，附件 {file_count} 个）"
        return {
            "out_dir": str(out_dir),
            "zip_path": zip_path_str,
            "conversations": len(exported_convs),
            "messages": total_msgs,
            "images": img_count,
            "files": file_count,
            "summary": summary,
        }
