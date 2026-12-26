"""Export helpers for WeCom (企业微信) conversations (CSV and JSON+media ZIP)."""

from __future__ import annotations

import csv
import io
import json
import os
import zipfile
from datetime import datetime
from typing import Optional

from .reader import WeComReader


def _collect_all_messages(reader: Optional[WeComReader], session_id: str) -> list[dict]:
    all_msgs: list[dict] = []
    if not reader:
        return all_msgs
    batch = 500
    offset = 0
    while True:
        chunk = reader.get_messages(session_id, limit=batch, offset=offset)
        if not chunk:
            break
        all_msgs.extend(chunk)
        if len(chunk) < batch:
            break
        offset += len(chunk)
    all_msgs.sort(key=lambda m: (m.get("send_time") or 0, m.get("message_id") or 0))
    return all_msgs


def build_session_csv(reader: Optional[WeComReader], session_id: str) -> bytes:
    """Build UTF-8 BOM CSV bytes for a WeCom conversation."""
    all_msgs = _collect_all_messages(reader, session_id)
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(["时间", "发送人", "发送人ID", "类型", "内容", "图片/附件"])
    for m in all_msgs:
        ts = m.get("send_time")
        t_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else ""
        sender = m.get("sender_name") or ""
        sender_id = m.get("sender_id") if m.get("sender_id") is not None else ""
        tname = m.get("type_name") or ""
        content = m.get("content") or ""
        media = m.get("image_url") or m.get("media_path") or ""
        writer.writerow([t_str, sender, sender_id, tname, content, media])
    return buf.getvalue().encode("utf-8")


def build_session_zip(
    reader: Optional[WeComReader],
    session_id: str,
    session_name: str,
) -> tuple[bytes, dict[str, int]]:
    """Build a self-contained ZIP archive (CSV + JSON + cached images/files) for a WeCom session."""
    all_msgs = _collect_all_messages(reader, session_id)

    buf = io.BytesIO()
    file_count = 0
    img_count = 0
    used_arcnames: set[str] = set()
    json_msgs: list[dict] = []
    csv_buf = io.StringIO()
    csv_buf.write("\ufeff")
    writer = csv.writer(csv_buf)
    writer.writerow(["时间", "发送人", "发送人ID", "类型", "内容", "打包附件路径"])

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for m in all_msgs:
            ts = m.get("send_time")
            t_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else ""
            arc_ref = ""
            mpath = m.get("media_path") or ""
            if mpath and os.path.isfile(mpath):
                sub = "images" if m.get("media_kind") == "image" else "files"
                base = m.get("file_name") or os.path.basename(mpath)
                safe_base = "".join(c if c not in r'\/:*?"<>|' else "_" for c in base).strip() or "file"
                arc = f"{sub}/{safe_base}"
                if arc in used_arcnames:
                    stem, ext = os.path.splitext(safe_base)
                    arc = f"{sub}/{stem}_{m.get('message_id', file_count)}{ext}"
                used_arcnames.add(arc)
                try:
                    zf.write(mpath, arc)
                    arc_ref = arc
                    if sub == "images":
                        img_count += 1
                    else:
                        file_count += 1
                except OSError:
                    pass

            writer.writerow([
                t_str,
                m.get("sender_name") or "",
                m.get("sender_id") if m.get("sender_id") is not None else "",
                m.get("type_name") or "",
                m.get("content") or "",
                arc_ref or m.get("image_url") or "",
            ])
            json_msgs.append({
                "message_id": m.get("message_id"),
                "time": t_str,
                "send_time": ts,
                "sender_id": m.get("sender_id"),
                "sender_name": m.get("sender_name") or "",
                "type": m.get("type_name") or "",
                "content": m.get("content") or "",
                "file_name": m.get("file_name") or "",
                "attachment": arc_ref,
            })

        zf.writestr("messages.csv", csv_buf.getvalue().encode("utf-8"))
        zf.writestr(
            "messages.json",
            json.dumps(
                {
                    "platform": "wecom",
                    "session_id": session_id,
                    "session_name": session_name,
                    "exported_at": datetime.now().isoformat(),
                    "total_messages": len(json_msgs),
                    "files": file_count,
                    "images": img_count,
                    "messages": json_msgs,
                },
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8"),
        )
    return buf.getvalue(), {"messages": len(json_msgs), "files": file_count, "images": img_count}
