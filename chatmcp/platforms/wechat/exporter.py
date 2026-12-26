"""WeFlow-style multi-format exporter for WeChat (微信) conversations.

Supported export formats:
  - ``csv``: UTF-8 BOM CSV (Excel friendly)
  - ``json``: Structured JSON (AI / ChatLab friendly)
  - ``html``: Self-contained WeChat-styled HTML archive (with quote/forward/media)
  - ``markdown``: Clean Markdown grouped by date (for AI summarization / Notion / Obsidian)
  - ``txt``: Plain text log
  - ``zip``: Complete bundle containing CSV + JSON + HTML + Markdown + decrypted ``images/`` + ``files/``
"""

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
from .decrypt import decrypt_wechat_dat_file
from .reader import WeChatReader


def _msg_summary_text(m: dict) -> str:
    content = (m.get("content") or "").strip()
    q = m.get("quote")
    if q and q.get("text"):
        q_sender = q.get("sender") or ""
        prefix = f"「引用 {q_sender}: {q['text']}」\n" if q_sender else f"「引用: {q['text']}」\n"
        return prefix + content
    return content


def build_session_csv(
    reader: WeChatReader,
    talker: str,
    since: Optional[int] = None,
    until: Optional[int] = None,
) -> bytes:
    msgs = reader.get_all_messages(talker, since=since, until=until)
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(["时间", "发送人", "发送人ID", "是否本人", "类型", "内容", "图片/附件"])
    for m in msgs:
        writer.writerow([
            m.get("time", ""),
            m.get("sender_name", ""),
            m.get("sender_id", ""),
            "是" if m.get("is_sender") else "否",
            m.get("type_name", ""),
            _msg_summary_text(m),
            m.get("file_name") or m.get("media_path") or "",
        ])
    return buf.getvalue().encode("utf-8")


def build_session_json(
    reader: WeChatReader,
    talker: str,
    session_name: str = "",
    since: Optional[int] = None,
    until: Optional[int] = None,
) -> bytes:
    msgs = reader.get_all_messages(talker, since=since, until=until)
    payload = {
        "platform": "wechat",
        "version": reader.version,
        "talker": talker,
        "session_name": session_name or reader._display_name(talker),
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
                "link": m.get("link"),
                "file_name": m.get("file_name", ""),
                "file_size": m.get("file_size", 0),
                "forward_record": m.get("forward_record"),
            }
            for m in msgs
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def build_session_markdown(
    reader: WeChatReader,
    talker: str,
    session_name: str = "",
    since: Optional[int] = None,
    until: Optional[int] = None,
    media_ref_map: Optional[dict[int, str]] = None,
) -> bytes:
    msgs = reader.get_all_messages(talker, since=since, until=until)
    title = session_name or reader._display_name(talker) or talker
    lines: list[str] = [
        f"# 微信聊天记录：{title}",
        "",
        f"- 会话 ID：`{talker}`",
        f"- 导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 消息总数：{len(msgs)}",
        "",
    ]
    cur_date = ""
    for m in msgs:
        t_str = m.get("time", "")
        day = t_str[:10] if len(t_str) >= 10 else ""
        if day and day != cur_date:
            cur_date = day
            lines.append(f"## {day}")
            lines.append("")
        hhmmss = t_str[11:] if len(t_str) >= 19 else t_str
        sender = m.get("sender_name") or "未知"
        lines.append(f"**{sender}** `{hhmmss}`")
        q = m.get("quote")
        if q and q.get("text"):
            q_sender = q.get("sender") or ""
            lines.append(f"> {q_sender}：{q['text']}" if q_sender else f"> {q['text']}")
        ref = (media_ref_map or {}).get(int(m.get("id") or 0), "")
        if ref and m.get("media_kind") == "image":
            lines.append(f"![图片]({ref})")
        elif ref and m.get("media_kind") == "file":
            fname = m.get("file_name") or os.path.basename(ref)
            lines.append(f"[附件：{fname}]({ref})")
        else:
            body = (m.get("content") or "").strip() or "[空消息]"
            lines.append(body)
        if m.get("link") and m["link"].get("url"):
            lines.append(f"- 链接：[{m['link'].get('title') or m['link']['url']}]({m['link']['url']})")
        fwd = m.get("forward_record")
        if fwd and fwd.get("items"):
            lines.append(f"- 合并转发（{fwd.get('title', '聊天记录')}，共 {len(fwd['items'])} 条）：")
            for it in fwd["items"][:20]:
                seg = it.get("text") or (f"[文件] {it['files'][0]['file_name']}" if it.get("files") else "[消息]")
                lines.append(f"  - {it.get('sender_name', '')}: {seg}")
        lines.append("")
    return "\n".join(lines).encode("utf-8")


def build_session_txt(
    reader: WeChatReader,
    talker: str,
    session_name: str = "",
    since: Optional[int] = None,
    until: Optional[int] = None,
) -> bytes:
    msgs = reader.get_all_messages(talker, since=since, until=until)
    title = session_name or reader._display_name(talker) or talker
    lines = [
        f"微信聊天记录：{title} ({talker})",
        f"导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | 共 {len(msgs)} 条",
        "=" * 60,
        "",
    ]
    for m in msgs:
        lines.append(f"[{m.get('time', '')}] {m.get('sender_name', '')}: {_msg_summary_text(m)}")
    return "\n".join(lines).encode("utf-8")


def build_session_html(
    reader: WeChatReader,
    talker: str,
    session_name: str = "",
    since: Optional[int] = None,
    until: Optional[int] = None,
    media_ref_map: Optional[dict[int, str]] = None,
) -> bytes:
    """Build a clean, self-contained WeFlow-style WeChat HTML chat archive."""
    msgs = reader.get_all_messages(talker, since=since, until=until)
    title = session_name or reader._display_name(talker) or talker
    rows_html: list[str] = []
    cur_date = ""

    for m in msgs:
        t_str = m.get("time", "")
        day = t_str[:10] if len(t_str) >= 10 else ""
        if day and day != cur_date:
            cur_date = day
            rows_html.append(f'<div class="day-sep"><span>{html.escape(day)}</span></div>')

        side = "me" if m.get("is_sender") else "other"
        sender = html.escape(m.get("sender_name") or "")
        hhmm = html.escape(t_str[11:16] if len(t_str) >= 16 else t_str)

        parts: list[str] = []
        q = m.get("quote")
        if q and q.get("text"):
            qs = html.escape(q.get("sender") or "")
            qt = html.escape(q.get("text") or "")
            parts.append(f'<div class="quote"><b>{qs}：</b>{qt}</div>')

        ref = (media_ref_map or {}).get(int(m.get("id") or 0), "")
        if ref and m.get("media_kind") == "image":
            parts.append(f'<img class="chat-img" src="{html.escape(ref)}" loading="lazy" alt="图片">')
        elif ref and m.get("media_kind") == "file":
            fname = html.escape(m.get("file_name") or os.path.basename(ref))
            parts.append(f'<div class="file-box">📎 <a href="{html.escape(ref)}" download>{fname}</a></div>')
        else:
            body_txt = html.escape(m.get("content") or "").replace("\n", "<br>")
            parts.append(f'<div class="txt">{body_txt or "[空消息]"}</div>')

        if m.get("link") and m["link"].get("url"):
            ltitle = html.escape(m["link"].get("title") or m["link"]["url"])
            lurl = html.escape(m["link"]["url"])
            parts.append(f'<div class="link-box">🔗 <a href="{lurl}" target="_blank" rel="noopener">{ltitle}</a></div>')

        fwd = m.get("forward_record")
        if fwd and fwd.get("items"):
            ftitle = html.escape(fwd.get("title") or "聊天记录")
            fitems = "".join(
                f"<div><b>{html.escape(it.get('sender_name', ''))}</b>: "
                f"{html.escape(it.get('text') or (('[文件] ' + it['files'][0]['file_name']) if it.get('files') else '[消息]'))}</div>"
                for it in fwd["items"][:30]
            )
            parts.append(f'<details class="fwd"><summary>📑 {ftitle}（共 {len(fwd["items"])} 条）</summary><div class="fwd-body">{fitems}</div></details>')

        rows_html.append(
            f'<div class="row {side}">'
            f'<div class="meta">{sender} · {hhmm}</div>'
            f'<div class="bubble">{"".join(parts)}</div>'
            f"</div>"
        )

    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>微信聊天记录 - {html.escape(title)}</title>
<style>
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif; background:#ededed; color:#111; }}
  .hdr {{ position:sticky; top:0; background:#fff; border-bottom:1px solid #e5e7eb; padding:14px 20px; z-index:10; }}
  .hdr h1 {{ margin:0; font-size:17px; }}
  .hdr .sub {{ font-size:12px; color:#6b7280; margin-top:4px; }}
  .wrap {{ max-width:860px; margin:0 auto; padding:18px 16px 60px; }}
  .day-sep {{ text-align:center; margin:18px 0 12px; }}
  .day-sep span {{ background:#dadada; color:#555; font-size:12px; padding:3px 10px; border-radius:10px; }}
  .row {{ display:flex; flex-direction:column; margin-bottom:12px; }}
  .row.me {{ align-items:flex-end; }}
  .row.other {{ align-items:flex-start; }}
  .meta {{ font-size:11.5px; color:#6b7280; margin:0 4px 4px; }}
  .bubble {{ max-width:74%; padding:9px 13px; border-radius:8px; line-height:1.55; font-size:14px; word-break:break-word; box-shadow:0 1px 2px rgba(0,0,0,.05); }}
  .row.other .bubble {{ background:#fff; }}
  .row.me .bubble {{ background:#95ec69; }}
  .quote {{ background:rgba(0,0,0,.05); border-left:3px solid #07c160; padding:5px 8px; border-radius:4px; font-size:12.5px; color:#4b5563; margin-bottom:6px; }}
  .chat-img {{ max-width:300px; max-height:360px; border-radius:6px; display:block; }}
  .file-box, .link-box {{ margin-top:4px; font-size:13px; }}
  .file-box a, .link-box a {{ color:#1d4ed8; text-decoration:none; }}
  .fwd {{ margin-top:4px; font-size:12.5px; }}
  .fwd summary {{ cursor:pointer; color:#065f46; font-weight:600; }}
  .fwd-body {{ margin-top:6px; padding-left:8px; border-left:2px solid #cbd5e1; color:#374151; }}
</style>
</head>
<body>
<div class="hdr">
  <h1>{html.escape(title)}</h1>
  <div class="sub">会话 ID：{html.escape(talker)} · 共 {len(msgs)} 条消息 · 导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</div>
</div>
<div class="wrap">
  {"".join(rows_html)}
</div>
</body>
</html>"""
    return doc.encode("utf-8")


def build_session_zip(
    reader: WeChatReader,
    talker: str,
    session_name: str = "",
    since: Optional[int] = None,
    until: Optional[int] = None,
    include_media: bool = True,
    aes_key: Optional[bytes] = None,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> tuple[bytes, dict[str, int]]:
    """Build a self-contained WeFlow-style ZIP archive (CSV + JSON + HTML + MD + decrypted images & files)."""
    msgs = reader.get_all_messages(talker, since=since, until=until)
    title = session_name or reader._display_name(talker) or talker

    buf = io.BytesIO()
    img_count = 0
    file_count = 0
    used_arcnames: set[str] = set()
    media_ref_map: dict[int, str] = {}

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        if include_media:
            for idx, m in enumerate(msgs):
                mpath = m.get("media_path") or ""
                if not mpath or not os.path.isfile(mpath):
                    continue
                mid = int(m.get("id") or idx)
                kind = m.get("media_kind") or ""
                try:
                    if kind == "image":
                        if mpath.lower().endswith(".dat"):
                            plain, ext, _mime = decrypt_wechat_dat_file(Path(mpath), aes_key=aes_key)
                            if ext == ".bin":
                                continue
                            stem = sanitize_filename(Path(mpath).stem, fallback=f"img_{mid}")
                            arc = f"images/{stem}{ext}"
                            if arc in used_arcnames:
                                arc = f"images/{stem}_{mid}{ext}"
                            used_arcnames.add(arc)
                            zf.writestr(arc, plain)
                        else:
                            base = sanitize_filename(os.path.basename(mpath), fallback=f"img_{mid}.jpg")
                            arc = f"images/{base}"
                            if arc in used_arcnames:
                                s, e = os.path.splitext(base)
                                arc = f"images/{s}_{mid}{e}"
                            used_arcnames.add(arc)
                            zf.write(mpath, arc)
                        media_ref_map[mid] = arc
                        img_count += 1
                    elif kind == "file":
                        base = sanitize_filename(m.get("file_name") or os.path.basename(mpath), fallback=f"file_{mid}")
                        arc = f"files/{base}"
                        if arc in used_arcnames:
                            s, e = os.path.splitext(base)
                            arc = f"files/{s}_{mid}{e}"
                        used_arcnames.add(arc)
                        zf.write(mpath, arc)
                        media_ref_map[mid] = arc
                        file_count += 1
                except OSError:
                    continue
                if progress_cb and (idx + 1) % 200 == 0:
                    progress_cb(f"正在打包 {title} 媒体文件（{idx + 1}/{len(msgs)}）...")

        zf.writestr("messages.csv", build_session_csv(reader, talker, since=since, until=until))
        zf.writestr("messages.json", build_session_json(reader, talker, session_name=title, since=since, until=until))
        zf.writestr(
            "chat.md",
            build_session_markdown(reader, talker, session_name=title, since=since, until=until, media_ref_map=media_ref_map),
        )
        zf.writestr(
            "chat.html",
            build_session_html(reader, talker, session_name=title, since=since, until=until, media_ref_map=media_ref_map),
        )

    return buf.getvalue(), {"messages": len(msgs), "images": img_count, "files": file_count}


def export_batch_bundle(
    reader: WeChatReader,
    out_dir: Path,
    talkers: Optional[list[str]] = None,
    formats: tuple[str, ...] = ("json", "csv", "html", "markdown"),
    since: Optional[int] = None,
    until: Optional[int] = None,
    include_media: bool = True,
    create_zip: bool = True,
    aes_key: Optional[bytes] = None,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    """Export one, selected, or all WeChat sessions into a structured directory + optional ZIP."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    sessions = reader.list_sessions(limit=2000)["sessions"]
    if talkers:
        wanted = set(talkers)
        sessions = [s for s in sessions if s["username"] in wanted]

    total_sessions = len(sessions)
    total_messages = 0
    total_images = 0
    total_files = 0
    manifest_sessions: list[dict] = []

    for idx, s in enumerate(sessions, 1):
        u = s["username"]
        name = s["name"] or u
        if progress_cb:
            progress_cb(f"[{idx}/{total_sessions}] 正在导出微信会话：{name} ...")
        msgs = reader.get_all_messages(u, since=since, until=until)
        if not msgs:
            continue

        safe = sanitize_filename(name, fallback=sanitize_filename(u, fallback=f"chat_{idx}"))
        sdir = out_dir / f"{idx:03d}_{safe}"
        sdir.mkdir(parents=True, exist_ok=True)

        media_ref_map: dict[int, str] = {}
        s_imgs = 0
        s_files = 0
        if include_media:
            used_rel: set[str] = set()
            for mi, m in enumerate(msgs):
                mpath = m.get("media_path") or ""
                if not mpath or not os.path.isfile(mpath):
                    continue
                mid = int(m.get("id") or mi)
                kind = m.get("media_kind") or ""
                try:
                    if kind == "image":
                        img_dir = sdir / "images"
                        img_dir.mkdir(exist_ok=True)
                        if mpath.lower().endswith(".dat"):
                            plain, ext, _mime = decrypt_wechat_dat_file(Path(mpath), aes_key=aes_key)
                            if ext == ".bin":
                                continue
                            stem = sanitize_filename(Path(mpath).stem, fallback=f"img_{mid}")
                            rel = f"images/{stem}{ext}"
                            if rel in used_rel:
                                rel = f"images/{stem}_{mid}{ext}"
                            used_rel.add(rel)
                            (sdir / rel).write_bytes(plain)
                        else:
                            base = sanitize_filename(os.path.basename(mpath), fallback=f"img_{mid}.jpg")
                            rel = f"images/{base}"
                            if rel in used_rel:
                                st, ex = os.path.splitext(base)
                                rel = f"images/{st}_{mid}{ex}"
                            used_rel.add(rel)
                            (sdir / rel).write_bytes(Path(mpath).read_bytes())
                        media_ref_map[mid] = rel
                        s_imgs += 1
                    elif kind == "file":
                        f_dir = sdir / "files"
                        f_dir.mkdir(exist_ok=True)
                        base = sanitize_filename(m.get("file_name") or os.path.basename(mpath), fallback=f"file_{mid}")
                        rel = f"files/{base}"
                        if rel in used_rel:
                            st, ex = os.path.splitext(base)
                            rel = f"files/{st}_{mid}{ex}"
                        used_rel.add(rel)
                        (sdir / rel).write_bytes(Path(mpath).read_bytes())
                        media_ref_map[mid] = rel
                        s_files += 1
                except OSError:
                    continue

        if "csv" in formats:
            (sdir / "messages.csv").write_bytes(build_session_csv(reader, u, since=since, until=until))
        if "json" in formats:
            (sdir / "messages.json").write_bytes(build_session_json(reader, u, session_name=name, since=since, until=until))
        if "markdown" in formats or "md" in formats:
            (sdir / "chat.md").write_bytes(
                build_session_markdown(reader, u, session_name=name, since=since, until=until, media_ref_map=media_ref_map)
            )
        if "html" in formats:
            (sdir / "chat.html").write_bytes(
                build_session_html(reader, u, session_name=name, since=since, until=until, media_ref_map=media_ref_map)
            )
        if "txt" in formats:
            (sdir / "chat.txt").write_bytes(build_session_txt(reader, u, session_name=name, since=since, until=until))

        total_messages += len(msgs)
        total_images += s_imgs
        total_files += s_files
        manifest_sessions.append({
            "username": u,
            "name": name,
            "folder": sdir.name,
            "messages": len(msgs),
            "images": s_imgs,
            "files": s_files,
        })

    manifest = {
        "platform": "wechat",
        "version": reader.version,
        "exported_at": datetime.now().isoformat(),
        "total_sessions": len(manifest_sessions),
        "total_messages": total_messages,
        "total_images": total_images,
        "total_files": total_files,
        "sessions": manifest_sessions,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    zip_path_str = ""
    if create_zip:
        if progress_cb:
            progress_cb("正在生成 ZIP 归档包...")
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
        "messages": total_messages,
        "images": total_images,
        "files": total_files,
    }
