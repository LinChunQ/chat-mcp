"""Multi-format exporter for QQ (NTQQ) conversations (CSV, JSON, HTML, Markdown, TXT, ZIP)."""

from __future__ import annotations

import csv
import html
import io
import json
import os
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from ...paths import sanitize_filename
from .reader import QQReader


def _summary_text(m: dict) -> str:
    content = (m.get("content") or "").strip()
    q = m.get("quote")
    if q and q.get("text"):
        qs = q.get("sender") or ""
        prefix = f"「回复 {qs}: {q['text']}」\n" if qs else f"「回复: {q['text']}」\n"
        return prefix + content
    return content


def build_session_csv(
    reader: QQReader,
    session_id: str,
    since: Optional[int] = None,
    until: Optional[int] = None,
) -> bytes:
    msgs = reader.get_all_messages(session_id, since=since, until=until)
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(["时间", "发送人", "发送人QQ", "是否本人", "类型", "内容", "图片/附件"])
    for m in msgs:
        atts = [f["file_name"] for f in (m.get("files") or []) if f.get("file_name")]
        atts.extend(os.path.basename(p) for p in (m.get("images") or []))
        writer.writerow([
            m.get("time", ""),
            m.get("sender_name", ""),
            m.get("sender_id", ""),
            "是" if m.get("is_sender") else "否",
            m.get("type_name", ""),
            _summary_text(m),
            "; ".join(atts),
        ])
    return buf.getvalue().encode("utf-8")


def build_session_json(
    reader: QQReader,
    session_id: str,
    session_name: str = "",
    since: Optional[int] = None,
    until: Optional[int] = None,
) -> bytes:
    msgs = reader.get_all_messages(session_id, since=since, until=until)
    payload = {
        "platform": "qq",
        "session_id": session_id,
        "session_name": session_name or session_id,
        "exported_at": datetime.now().isoformat(),
        "total_messages": len(msgs),
        "messages": [
            {
                "id": m.get("id"),
                "time": m.get("time", ""),
                "timestamp": m.get("create_time", 0),
                "sender_id": m.get("sender_id", ""),
                "sender_name": m.get("sender_name", ""),
                "is_sender": bool(m.get("is_sender")),
                "type": m.get("type_name", ""),
                "content": m.get("content", ""),
                "quote": m.get("quote"),
                "files": [
                    {"file_name": f.get("file_name", ""), "file_size": f.get("file_size", 0)}
                    for f in (m.get("files") or [])
                ],
                "forward_record": m.get("forward_record"),
            }
            for m in msgs
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def build_session_markdown(
    reader: QQReader,
    session_id: str,
    session_name: str = "",
    since: Optional[int] = None,
    until: Optional[int] = None,
    media_ref_map: Optional[dict[int, list[str]]] = None,
) -> bytes:
    msgs = reader.get_all_messages(session_id, since=since, until=until)
    title = session_name or session_id
    lines: list[str] = [
        f"# QQ 聊天记录：{title}",
        "",
        f"- 会话 ID：`{session_id}`",
        f"- 导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 消息总数：{len(msgs)}",
        "",
    ]
    cur_day = ""
    for m in msgs:
        t_str = m.get("time", "")
        day = t_str[:10] if len(t_str) >= 10 else ""
        if day and day != cur_day:
            cur_day = day
            lines.append(f"## {day}")
            lines.append("")
        hhmmss = t_str[11:] if len(t_str) >= 19 else t_str
        lines.append(f"**{m.get('sender_name') or '未知'}** `{hhmmss}`")
        q = m.get("quote")
        if q and q.get("text"):
            qs = q.get("sender") or ""
            lines.append(f"> {qs}：{q['text']}" if qs else f"> {q['text']}")
        refs = (media_ref_map or {}).get(int(m.get("id") or 0), [])
        for r in refs:
            if r.startswith("images/"):
                lines.append(f"![图片]({r})")
            else:
                lines.append(f"[附件：{os.path.basename(r)}]({r})")
        body = (m.get("content") or "").strip()
        if body and not (refs and body == "[图片]"):
            lines.append(body)
        lines.append("")
    return "\n".join(lines).encode("utf-8")


def build_session_txt(
    reader: QQReader,
    session_id: str,
    session_name: str = "",
    since: Optional[int] = None,
    until: Optional[int] = None,
) -> bytes:
    msgs = reader.get_all_messages(session_id, since=since, until=until)
    title = session_name or session_id
    lines = [
        f"QQ 聊天记录：{title} ({session_id})",
        f"导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | 共 {len(msgs)} 条",
        "=" * 60,
        "",
    ]
    for m in msgs:
        lines.append(f"[{m.get('time', '')}] {m.get('sender_name', '')}: {_summary_text(m)}")
    return "\n".join(lines).encode("utf-8")


def build_session_html(
    reader: QQReader,
    session_id: str,
    session_name: str = "",
    since: Optional[int] = None,
    until: Optional[int] = None,
    media_ref_map: Optional[dict[int, list[str]]] = None,
) -> bytes:
    msgs = reader.get_all_messages(session_id, since=since, until=until)
    title = session_name or session_id
    rows_html: list[str] = []
    cur_day = ""

    for m in msgs:
        t_str = m.get("time", "")
        day = t_str[:10] if len(t_str) >= 10 else ""
        if day and day != cur_day:
            cur_day = day
            rows_html.append(f'<div class="day-sep"><span>{html.escape(day)}</span></div>')
        side = "me" if m.get("is_sender") else "other"
        sender = html.escape(m.get("sender_name") or "")
        hhmm = html.escape(t_str[11:16] if len(t_str) >= 16 else t_str)

        parts: list[str] = []
        q = m.get("quote")
        if q and q.get("text"):
            parts.append(f'<div class="quote"><b>{html.escape(q.get("sender") or "")}：</b>{html.escape(q.get("text") or "")}</div>')
        refs = (media_ref_map or {}).get(int(m.get("id") or 0), [])
        for r in refs:
            if r.startswith("images/"):
                parts.append(f'<img class="chat-img" src="{html.escape(r)}" loading="lazy" alt="图片">')
            else:
                parts.append(f'<div class="file-box">📎 <a href="{html.escape(r)}" download>{html.escape(os.path.basename(r))}</a></div>')
        body = (m.get("content") or "").strip()
        if body and not (refs and body == "[图片]"):
            parts.append(f'<div class="txt">{html.escape(body).replace(chr(10), "<br>")}</div>')
        if not parts:
            parts.append('<div class="txt">[空消息]</div>')

        rows_html.append(
            f'<div class="row {side}"><div class="meta">{sender} · {hhmm}</div><div class="bubble">{"".join(parts)}</div></div>'
        )

    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>QQ 聊天记录 - {html.escape(title)}</title>
<style>
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif; background:#f2f4f7; color:#111; }}
  .hdr {{ position:sticky; top:0; background:#fff; border-bottom:1px solid #e5e7eb; padding:14px 20px; z-index:10; }}
  .hdr h1 {{ margin:0; font-size:17px; }}
  .hdr .sub {{ font-size:12px; color:#6b7280; margin-top:4px; }}
  .wrap {{ max-width:860px; margin:0 auto; padding:18px 16px 60px; }}
  .day-sep {{ text-align:center; margin:18px 0 12px; }}
  .day-sep span {{ background:#e2e8f0; color:#475569; font-size:12px; padding:3px 10px; border-radius:10px; }}
  .row {{ display:flex; flex-direction:column; margin-bottom:12px; }}
  .row.me {{ align-items:flex-end; }}
  .row.other {{ align-items:flex-start; }}
  .meta {{ font-size:11.5px; color:#6b7280; margin:0 4px 4px; }}
  .bubble {{ max-width:74%; padding:9px 13px; border-radius:10px; line-height:1.55; font-size:14px; word-break:break-word; box-shadow:0 1px 2px rgba(0,0,0,.05); }}
  .row.other .bubble {{ background:#fff; }}
  .row.me .bubble {{ background:#dbeafe; }}
  .quote {{ background:rgba(0,0,0,.05); border-left:3px solid #2563eb; padding:5px 8px; border-radius:4px; font-size:12.5px; color:#4b5563; margin-bottom:6px; }}
  .chat-img {{ max-width:300px; max-height:360px; border-radius:6px; display:block; margin-bottom:4px; }}
  .file-box {{ margin-top:4px; font-size:13px; }}
  .file-box a {{ color:#1d4ed8; text-decoration:none; }}
</style>
</head>
<body>
<div class="hdr">
  <h1>{html.escape(title)}</h1>
  <div class="sub">会话 ID：{html.escape(session_id)} · 共 {len(msgs)} 条消息 · 导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</div>
</div>
<div class="wrap">{"".join(rows_html)}</div>
</body>
</html>"""
    return doc.encode("utf-8")


def build_session_zip(
    reader: QQReader,
    session_id: str,
    session_name: str = "",
    since: Optional[int] = None,
    until: Optional[int] = None,
    include_media: bool = True,
) -> tuple[bytes, dict[str, int]]:
    msgs = reader.get_all_messages(session_id, since=since, until=until)
    title = session_name or session_id
    buf = io.BytesIO()
    img_count = 0
    file_count = 0
    used: set[str] = set()
    ref_map: dict[int, list[str]] = {}

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        if include_media:
            for idx, m in enumerate(msgs):
                mid = int(m.get("id") or idx)
                for p in (m.get("images") or []):
                    if not os.path.isfile(p):
                        continue
                    base = sanitize_filename(os.path.basename(p), fallback=f"img_{mid}.jpg")
                    arc = f"images/{base}"
                    if arc in used:
                        s, e = os.path.splitext(base)
                        arc = f"images/{s}_{mid}{e}"
                    used.add(arc)
                    try:
                        zf.write(p, arc)
                        ref_map.setdefault(mid, []).append(arc)
                        img_count += 1
                    except OSError:
                        pass
                for f in (m.get("files") or []):
                    p = f.get("media_path") or ""
                    if not p or not os.path.isfile(p):
                        continue
                    base = sanitize_filename(f.get("file_name") or os.path.basename(p), fallback=f"file_{mid}")
                    arc = f"files/{base}"
                    if arc in used:
                        s, e = os.path.splitext(base)
                        arc = f"files/{s}_{mid}{e}"
                    used.add(arc)
                    try:
                        zf.write(p, arc)
                        ref_map.setdefault(mid, []).append(arc)
                        file_count += 1
                    except OSError:
                        pass

        zf.writestr("messages.csv", build_session_csv(reader, session_id, since=since, until=until))
        zf.writestr("messages.json", build_session_json(reader, session_id, session_name=title, since=since, until=until))
        zf.writestr("chat.md", build_session_markdown(reader, session_id, session_name=title, since=since, until=until, media_ref_map=ref_map))
        zf.writestr("chat.html", build_session_html(reader, session_id, session_name=title, since=since, until=until, media_ref_map=ref_map))

    return buf.getvalue(), {"messages": len(msgs), "images": img_count, "files": file_count}


def export_batch_bundle(
    reader: QQReader,
    out_dir: Path,
    session_ids: Optional[list[str]] = None,
    formats: tuple[str, ...] = ("json", "csv", "html", "markdown"),
    include_media: bool = True,
    create_zip: bool = True,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sessions = reader.list_sessions(limit=2000)["sessions"]
    if session_ids:
        wanted = set(session_ids)
        sessions = [s for s in sessions if s["session_id"] in wanted]

    total_msgs = 0
    total_imgs = 0
    total_files = 0
    manifest_sessions: list[dict] = []

    for idx, s in enumerate(sessions, 1):
        sid = s["session_id"]
        name = s["name"] or sid
        if progress_cb:
            progress_cb(f"[{idx}/{len(sessions)}] 正在导出 QQ 会话：{name} ...")
        msgs = reader.get_all_messages(sid)
        if not msgs:
            continue

        safe = sanitize_filename(name, fallback=sanitize_filename(sid, fallback=f"qq_{idx}"))
        sdir = out_dir / f"{idx:03d}_{safe}"
        sdir.mkdir(parents=True, exist_ok=True)

        ref_map: dict[int, list[str]] = {}
        s_imgs = 0
        s_files = 0
        if include_media:
            used_rel: set[str] = set()
            for mi, m in enumerate(msgs):
                mid = int(m.get("id") or mi)
                for p in (m.get("images") or []):
                    if not os.path.isfile(p):
                        continue
                    (sdir / "images").mkdir(exist_ok=True)
                    base = sanitize_filename(os.path.basename(p), fallback=f"img_{mid}.jpg")
                    rel = f"images/{base}"
                    if rel in used_rel:
                        st, ex = os.path.splitext(base)
                        rel = f"images/{st}_{mid}{ex}"
                    used_rel.add(rel)
                    try:
                        (sdir / rel).write_bytes(Path(p).read_bytes())
                        ref_map.setdefault(mid, []).append(rel)
                        s_imgs += 1
                    except OSError:
                        pass
                for f in (m.get("files") or []):
                    p = f.get("media_path") or ""
                    if not p or not os.path.isfile(p):
                        continue
                    (sdir / "files").mkdir(exist_ok=True)
                    base = sanitize_filename(f.get("file_name") or os.path.basename(p), fallback=f"file_{mid}")
                    rel = f"files/{base}"
                    if rel in used_rel:
                        st, ex = os.path.splitext(base)
                        rel = f"files/{st}_{mid}{ex}"
                    used_rel.add(rel)
                    try:
                        (sdir / rel).write_bytes(Path(p).read_bytes())
                        ref_map.setdefault(mid, []).append(rel)
                        s_files += 1
                    except OSError:
                        pass

        if "csv" in formats:
            (sdir / "messages.csv").write_bytes(build_session_csv(reader, sid))
        if "json" in formats:
            (sdir / "messages.json").write_bytes(build_session_json(reader, sid, session_name=name))
        if "markdown" in formats or "md" in formats:
            (sdir / "chat.md").write_bytes(build_session_markdown(reader, sid, session_name=name, media_ref_map=ref_map))
        if "html" in formats:
            (sdir / "chat.html").write_bytes(build_session_html(reader, sid, session_name=name, media_ref_map=ref_map))
        if "txt" in formats:
            (sdir / "chat.txt").write_bytes(build_session_txt(reader, sid, session_name=name))

        total_msgs += len(msgs)
        total_imgs += s_imgs
        total_files += s_files
        manifest_sessions.append({
            "session_id": sid,
            "name": name,
            "folder": sdir.name,
            "messages": len(msgs),
            "images": s_imgs,
            "files": s_files,
        })

    (out_dir / "manifest.json").write_text(
        json.dumps(
            {
                "platform": "qq",
                "exported_at": datetime.now().isoformat(),
                "total_sessions": len(manifest_sessions),
                "total_messages": total_msgs,
                "total_images": total_imgs,
                "total_files": total_files,
                "sessions": manifest_sessions,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    zip_path_str = ""
    if create_zip:
        if progress_cb:
            progress_cb("正在打包 QQ 导出 ZIP 归档...")
        zip_path = out_dir.with_suffix(".zip")
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for fp in sorted(out_dir.rglob("*")):
                if fp.is_file():
                    zf.write(fp, fp.relative_to(out_dir))
        zip_path_str = str(zip_path)

    return {
        "success": True,
        "output_dir": str(out_dir),
        "zip_path": zip_path_str,
        "sessions": len(manifest_sessions),
        "messages": total_msgs,
        "images": total_imgs,
        "files": total_files,
    }
