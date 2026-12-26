"""Message (消息) queries for decrypted WeCom databases.

Actual schema (from decrypted message.db):
  message_table: message_id, server_id, sequence, sender_id, conversation_id,
                 content_type, send_time, flag, content, devinfo, from_app_id,
                 msg_from_devinfo, extra_content, local_extra_content, client_id, ...
  message_small_table: same schema
  kf_message_tableV1: same schema (客服消息)
"""

import os
import re
import sqlite3
from typing import Optional

MESSAGE_TABLES = ("message_table", "message_small_table", "kf_message_tableV1")

MSG_TYPES = {
    0: "text",
    2: "text",
    4: "forward",
    7: "voice",
    14: "image",
    15: "file",
    20: "file",
    38: "app_message",
    40: "call",
    123: "mixed",
    503: "status",
    1011: "meeting",
}


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def _read_varint(data: bytes, i: int):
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


def _plausible(s: str) -> bool:
    if not s.strip():
        return False
    return all((ord(ch) >= 0x20) or ch in "\t\n\r" for ch in s)


def _extract_strings(data: bytes, depth: int = 0):
    """Recursively parse protobuf and collect plausible UTF-8 string fields
    with their nesting depth (the deepest is usually the real message text)."""
    out = []
    i = 0
    while i < len(data) and depth <= 8:
        try:
            tag, i = _read_varint(data, i)
        except ValueError:
            break
        wire = tag & 7
        if wire == 0:
            try:
                _, i = _read_varint(data, i)
            except ValueError:
                break
        elif wire == 1:
            i += 8
        elif wire == 2:
            try:
                ln, i = _read_varint(data, i)
            except ValueError:
                break
            chunk = data[i:i + ln]
            i += ln
            if not chunk:
                continue
            try:
                s = chunk.decode("utf-8")
                if _plausible(s):
                    out.append((depth, s))
            except UnicodeDecodeError:
                pass
            if (chunk[0] & 0x07) in (0, 1, 2, 5) and (chunk[0] >> 3) > 0:
                out.extend(_extract_strings(chunk, depth + 1))
        elif wire == 5:
            i += 4
        else:
            break
    return out


def _clean(s: str) -> str:
    s = s.strip()
    s = s.lstrip(
        "\x00\x01\x02\x03\x04\x05\x06\x07\x08\x0b\x0c\x0e\x0f"
        "\x10\x11\x12\x13\x14\x15\x16\x17\x18\x19\x1a\x1b\x1c\x1d\x1e\x1f"
    )
    return s.lstrip("'\"*").strip()


def _parse_content(raw) -> str:
    """Extract readable text from protobuf-encoded WeCom content.

    Prefers the deepest (innermost) string field, which is the actual message
    text, and ignores protobuf length-prefix/tag noise.
    """
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, (bytes, bytearray, memoryview)):
        data = bytes(raw)
        cands = _extract_strings(data)
        if cands:
            best = max(cands, key=lambda ds: (ds[0], len(_clean(ds[1]))))
            return _clean(best[1])
        try:
            s = data.decode("utf-8", errors="ignore")
        except Exception:
            return ""
        return _clean(s) if _plausible(s) else ""
    return str(raw).strip()


def _extract_image_url(raw) -> Optional[str]:
    """Extract a CDN image URL from image (content_type 4) content."""
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        return None
    data = bytes(raw)
    m = re.search(rb"https?://wework\.qpic\.cn/[A-Za-z0-9_./-]*/\d+", data)
    if m:
        return m.group(0).decode("utf-8", "ignore")
    s = data.decode("ascii", "ignore")
    m = re.search(r"https?://wework\.qpic\.cn/[A-Za-z0-9_./-]*/\d+", s)
    return m.group(0) if m else None


def _extract_media_key(raw) -> Optional[str]:
    """Extract the WeCom file/image media key (306x / 3081 / 3082 DER hex or *1* key)."""
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        return None
    data = bytes(raw)
    # 1. Prefer top-level protobuf field 1 if it looks like a WeCom file/image key
    for fn, wt, val in _iter_pb_fields(data):
        if fn == 1 and wt == 2:
            try:
                s = val.decode("ascii")
            except UnicodeDecodeError:
                s = ""
            if s:
                if re.fullmatch(r"30[0-9a-fA-F]{38,}", s):
                    return s
                if s.startswith("*1*") and len(s) >= 24:
                    return s
    # 2. Scan ASCII view for full ASN.1 DER-encoded WeCom file IDs (306x... or 3081/3082...020102...)
    s = data.decode("ascii", "ignore")
    m = re.search(r"30(?:6[0-9a-fA-F]|8[12][0-9a-fA-F]{2})020102[0-9a-fA-F]{20,}", s)
    if m:
        return m.group(0)
    m2 = re.search(r"(?<![0-9a-fA-F])30[0-9a-fA-F]{38,}", s)
    return m2.group(0) if m2 else None


def _is_valid_filename(s: str) -> bool:
    if not s or "\n" in s or "\r" in s or len(s) > 220:
        return False
    low = s.lower()
    if low.startswith(("http://", "https://", "ftp://")):
        return False
    if "/" in s or "\\" in s:
        return False
    if _is_noise_token(s):
        return False
    if re.fullmatch(r"[0-9a-fA-F]{16,}", s):
        return False
    return bool(re.search(r"\.[A-Za-z0-9]{1,8}$", s) and not s.startswith("."))


def _extract_filename_from_protobuf(raw) -> str:
    """Extract the real attachment filename from a WeCom file/image protobuf."""
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        return ""
    data = bytes(raw)
    # Prefer top-level field 2 when it is a clean filename
    for fn, wt, val in _iter_pb_fields(data):
        if fn == 2 and wt == 2:
            try:
                s = _clean(val.decode("utf-8"))
            except UnicodeDecodeError:
                s = ""
            if _is_valid_filename(s):
                return s
    cands = _extract_strings(data)
    best = ""
    for _depth, s in cands:
        cleaned = _clean(s)
        if _is_valid_filename(cleaned):
            if len(cleaned) > len(best):
                best = cleaned
    return best


def _extract_file_size_from_protobuf(raw) -> int:
    """Extract file size in bytes from top-level f4 or f19 of a WeCom file/image protobuf."""
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        return 0
    size_f4 = 0
    size_f19 = 0
    for fn, wt, val in _iter_pb_fields(bytes(raw)):
        if fn == 4 and wt == 0 and int(val) > 0:
            size_f4 = int(val)
        elif fn == 19 and wt == 0 and int(val) > 0:
            size_f19 = int(val)
    return size_f4 or size_f19


def _parse_file_protobuf(
    raw,
    cache_mapping: Optional[dict],
    uid_dir: Optional[str],
    file_index: Optional[dict],
    forced_kind: Optional[str] = None,
) -> Optional[dict]:
    """Parse a WeCom file/image protobuf (ct=14/15/20 or forward f103/f107 subitem).

    Returns a dict with:
      kind: 'image' | 'file'
      media_path: local path (empty string if not cached locally)
      file_name: filename
      file_size: bytes
      file_ext: lowercase extension
      local_available: bool
      is_image: bool
    """
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        return None
    data = bytes(raw)
    f1_key = None
    f2_name = ""
    f4_size = 0
    f19_size = 0
    for fn, wt, val in _iter_pb_fields(data):
        if fn == 1 and wt == 2 and f1_key is None:
            try:
                s = val.decode("ascii")
                if re.fullmatch(r"30[0-9a-fA-F]{38,}", s) or (s.startswith("*1*") and len(s) >= 24):
                    f1_key = s
            except UnicodeDecodeError:
                pass
        elif fn == 2 and wt == 2 and not f2_name:
            try:
                cand = _clean(val.decode("utf-8"))
                if _is_valid_filename(cand):
                    f2_name = cand
            except UnicodeDecodeError:
                pass
        elif fn == 4 and wt == 0 and int(val) > 0:
            f4_size = int(val)
        elif fn == 19 and wt == 0 and int(val) > 0:
            f19_size = int(val)

    mkey = f1_key or _extract_media_key(data)
    fname_hint = f2_name or _extract_filename_from_protobuf(data)
    pb_size = f4_size or f19_size

    if not mkey and not fname_hint:
        return None

    kind, mpath = _resolve_media_path(
        mkey, cache_mapping, uid_dir, filename_hint=fname_hint, file_index=file_index
    )

    if kind == "image" and mpath:
        bname = fname_hint or os.path.basename(mpath)
        try:
            fsize = os.path.getsize(mpath)
        except OSError:
            fsize = pb_size
        return {
            "kind": "image",
            "media_path": mpath,
            "file_name": bname,
            "file_size": fsize,
            "file_ext": _extract_file_ext(bname),
            "local_available": True,
            "is_image": True,
        }

    if kind == "file" and mpath:
        bname = fname_hint or os.path.basename(mpath)
        try:
            fsize = os.path.getsize(mpath)
        except OSError:
            fsize = pb_size
        return {
            "kind": "file",
            "media_path": mpath,
            "file_name": bname,
            "file_size": fsize,
            "file_ext": _extract_file_ext(bname),
            "local_available": True,
            "is_image": False,
        }

    if fname_hint:
        ext = _extract_file_ext(fname_hint)
        is_img = forced_kind == "image" or ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
        return {
            "kind": "image" if is_img else "file",
            "media_path": "",
            "file_name": fname_hint,
            "file_size": pb_size,
            "file_ext": ext,
            "local_available": False,
            "is_image": is_img,
        }

    if forced_kind in ("image", "file"):
        is_img = forced_kind == "image"
        return {
            "kind": forced_kind,
            "media_path": "",
            "file_name": "图片" if is_img else "未知文件",
            "file_size": pb_size,
            "file_ext": "",
            "local_available": False,
            "is_image": is_img,
        }
    return None


def _extract_file_ext(filename: str) -> str:
    low = (filename or "").strip().lower()
    for compound in (".tar.gz", ".tar.bz2", ".tar.xz"):
        if low.endswith(compound):
            return compound
    _, ext = os.path.splitext(low)
    return ext


def _iter_pb_fields(data: bytes):
    """Yield (field_num, wire_type, value) tuples for top-level protobuf fields."""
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


def _is_noise_token(s: str) -> bool:
    t = s.strip()
    if not t:
        return True
    if re.fullmatch(r"30[0-9a-fA-F]{20,}", t):
        return True
    if re.fullmatch(r"[0-9a-fA-F]{24,}", t):
        return True
    if re.fullmatch(r"CAEQ[A-Za-z0-9+/=]{12,}", t):
        return True
    if t.startswith("*1*") and len(t) >= 24 and " " not in t:
        return True
    return False


def _enrich_quote_file(quote: Optional[dict], file_index: Optional[dict]) -> Optional[dict]:
    """If a quoted reply references a file like '[foo.zip]', attach file metadata/local path."""
    if not quote or not quote.get("text"):
        return quote
    qtext = quote["text"].strip()
    m = re.fullmatch(r"\[([^\]\r\n]{1,220}\.[A-Za-z0-9]{1,8})\]", qtext)
    if not m:
        return quote
    fname = m.group(1).strip()
    if not fname or fname.startswith("."):
        return quote
    ext = _extract_file_ext(fname)
    is_img = ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
    mpath = ""
    fsize = 0
    local_ok = False
    if file_index:
        hit = file_index.get(fname.lower())
        if hit and os.path.isfile(hit[1]):
            mpath = hit[1]
            local_ok = True
            try:
                fsize = os.path.getsize(mpath)
            except OSError:
                fsize = 0
    quote["file"] = {
        "file_name": fname,
        "file_size": fsize,
        "file_ext": ext,
        "media_path": mpath,
        "local_available": local_ok,
        "is_image": is_img,
    }
    return quote


def _parse_quote_block(text: str) -> Optional[dict]:
    """Parse WeCom quote prefix: '\"Sender：\\nQuoted text\"\\n------\\n'."""
    t = text.strip()
    m = re.match(r'^["“]?([^"\n：:]{1,40})[：:]\s*\n(.*?)["”]?\s*\n-{4,}\s*$', t, re.S)
    if m:
        return {"sender": m.group(1).strip(), "text": m.group(2).strip().rstrip('"”')}
    m2 = re.match(r'^["“]?([^"\n：:]{1,40})[：:]\s*\n(.*?)\n-{4,}', t, re.S)
    if m2:
        body = m2.group(2).strip().rstrip('"”')
        return {"sender": m2.group(1).strip(), "text": body}
    return None


def _parse_rich_message(
    raw,
    cache_mapping: Optional[dict],
    uid_dir: Optional[str],
    file_index: Optional[dict],
) -> dict:
    """Parse WeCom RichMessage (ct=0/2/123 and ct=4 inner f101) into quote + text + images + files."""
    result: dict = {"quote": None, "text": "", "images": [], "files": []}
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        result["text"] = str(raw or "").strip()
        return result

    data = bytes(raw)
    text_parts: list[str] = []
    seen_imgs: set[str] = set()
    seen_files: set[str] = set()

    items = [val for fn, wt, val in _iter_pb_fields(data) if fn == 1 and wt == 2]
    if not items:
        items = [data]

    for item_bytes in items:
        # Check if this item contains a media key (306x / 308x / *1*)
        mkey = _extract_media_key(item_bytes)
        if mkey:
            parsed_file = _parse_file_protobuf(item_bytes, cache_mapping, uid_dir, file_index)
            if parsed_file:
                if parsed_file["kind"] == "image" and parsed_file["media_path"]:
                    if parsed_file["media_path"] not in seen_imgs:
                        seen_imgs.add(parsed_file["media_path"])
                        result["images"].append(parsed_file["media_path"])
                    continue
                dedup_key = parsed_file["media_path"] or parsed_file["file_name"]
                if dedup_key and dedup_key not in seen_files:
                    seen_files.add(dedup_key)
                    result["files"].append(
                        {
                            "file_name": parsed_file["file_name"],
                            "file_size": parsed_file["file_size"],
                            "file_ext": parsed_file["file_ext"],
                            "media_path": parsed_file["media_path"],
                            "local_available": parsed_file["local_available"],
                            "is_image": parsed_file["is_image"],
                        }
                    )
                continue

        # Extract text from this item (deepest non-noise string)
        cands = [(d, _clean(s)) for d, s in _extract_strings(item_bytes)]
        cands = [(d, s) for d, s in cands if s and not _is_noise_token(s)]
        if not cands:
            continue

        # Check for quote block first
        quote_hit = None
        for _d, s in cands:
            if "------" in s:
                q = _parse_quote_block(s)
                if q:
                    quote_hit = q
                    break
        if quote_hit and result["quote"] is None:
            result["quote"] = _enrich_quote_file(quote_hit, file_index)
            continue

        # Otherwise pick deepest clean text string in this item
        best_text = max(cands, key=lambda ds: (ds[0], len(ds[1])))[1]
        if best_text and not _is_noise_token(best_text):
            # Avoid adding raw quote string again
            if "------" in best_text and result["quote"] is not None:
                continue
            text_parts.append(best_text)

    # Support ct=0 split-item quotes: [sender, quoted_body..., "------", reply...]
    if result["quote"] is None and any("------" in p for p in text_parts):
        sep_idx = next((i for i, p in enumerate(text_parts) if "------" in p), -1)
        if sep_idx >= 1:
            before = text_parts[:sep_idx]
            sep_part = text_parts[sep_idx]
            after = text_parts[sep_idx + 1 :]
            # Strip trailing ------ from sep_part
            before_sep, _, after_sep = sep_part.partition("------")
            before_sep = before_sep.strip().rstrip('"”')
            after_sep = after_sep.lstrip("- \n\r")
            if before_sep:
                before.append(before_sep)
            if after_sep:
                after = [after_sep] + after
            q_sender = before[0].strip().rstrip("：:")
            q_body = " ".join(x.strip() for x in before[1:] if x.strip()).strip().rstrip('"”')
            if q_sender and q_body and len(q_sender) <= 40:
                result["quote"] = _enrich_quote_file({"sender": q_sender, "text": q_body}, file_index)
                text_parts = after

    # Join @mentions and adjacent text cleanly
    joined = ""
    for part in text_parts:
        if not joined:
            joined = part
        elif joined.endswith("@") or part.startswith((" ", "\n", "，", "。", "？", "！", "、")):
            joined += part
        else:
            joined += " " + part
    result["text"] = joined.strip()
    return result


def _merge_file_record(rich: dict, parsed_file: Optional[dict]) -> None:
    """Append a parsed file/image dict into rich['images'] or rich['files'] with deduplication."""
    if not parsed_file:
        return
    if parsed_file["kind"] == "image" and parsed_file["media_path"]:
        if parsed_file["media_path"] not in rich["images"]:
            rich["images"].append(parsed_file["media_path"])
        return
    dedup_key = parsed_file["media_path"] or f"{parsed_file['file_name']}:{parsed_file['file_size']}"
    existing = {
        (f.get("media_path") or f"{f.get('file_name')}:{f.get('file_size')}")
        for f in rich["files"]
    }
    if dedup_key not in existing:
        rich["files"].append(
            {
                "file_name": parsed_file["file_name"],
                "file_size": parsed_file["file_size"],
                "file_ext": parsed_file["file_ext"],
                "media_path": parsed_file["media_path"],
                "local_available": parsed_file["local_available"],
                "is_image": parsed_file["is_image"],
            }
        )


def _parse_forward_record(
    raw,
    cache_mapping: Optional[dict],
    uid_dir: Optional[str],
    file_index: Optional[dict],
) -> Optional[dict]:
    """Parse WeCom ct=4 ForwardMessage (合并转发聊天记录)."""
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        return None
    data = bytes(raw)
    title_prefix = ""
    raw_items: list[bytes] = []
    for fn, wt, val in _iter_pb_fields(data):
        if fn == 1 and wt == 2:
            raw_items.append(val)
        elif fn == 2 and wt == 2:
            try:
                title_prefix = val.decode("utf-8", errors="ignore").strip()
            except Exception:
                pass

    if not raw_items:
        return None

    parsed_items: list[dict] = []
    for ibytes in raw_items:
        sender_name = ""
        send_time = 0
        inner_ct = 0
        body_bytes = b""
        file_blobs: list[bytes] = []
        mixed_blobs: list[bytes] = []
        extra_blobs: list[bytes] = []
        for ifn, iwt, ival in _iter_pb_fields(ibytes):
            if ifn == 2 and iwt == 0:
                send_time = int(ival)
            elif ifn == 5 and iwt == 0:
                inner_ct = int(ival)
            elif ifn == 11 and iwt == 2:
                sender_name = ival.decode("utf-8", errors="ignore").strip()
            elif ifn == 101 and iwt == 2:
                body_bytes = ival
            elif ifn == 103 and iwt == 2:
                file_blobs.append(ival)
            elif ifn == 107 and iwt == 2:
                mixed_blobs.append(ival)
            elif ifn >= 102 and iwt == 2:
                extra_blobs.append(ival)
            elif ifn == 17 and iwt == 2:
                extra_blobs.append(ival)

        rich = _parse_rich_message(body_bytes, cache_mapping, uid_dir, file_index) if body_bytes else {
            "quote": None, "text": "", "images": [], "files": []
        }

        # 1. Direct file/image attachment payload (f103, typically inner_ct in 14/15/20)
        forced_kind = "image" if inner_ct == 14 else ("file" if inner_ct in (15, 20) else None)
        for fb in file_blobs:
            pf = _parse_file_protobuf(fb, cache_mapping, uid_dir, file_index, forced_kind=forced_kind)
            _merge_file_record(rich, pf)

        # 2. Mixed message payload (f107, inner_ct=123): repeated f1 subitems with own f5/f101/f103
        mixed_texts: list[str] = []
        for mb in mixed_blobs:
            for mfn, mwt, mval in _iter_pb_fields(mb):
                if mfn != 1 or mwt != 2:
                    continue
                sub_ct = 0
                sub_body = b""
                sub_files: list[bytes] = []
                for sfn, swt, sval in _iter_pb_fields(mval):
                    if sfn == 5 and swt == 0:
                        sub_ct = int(sval)
                    elif sfn == 101 and swt == 2:
                        sub_body = sval
                    elif sfn == 103 and swt == 2:
                        sub_files.append(sval)
                if sub_body:
                    sub_rich = _parse_rich_message(sub_body, cache_mapping, uid_dir, file_index)
                    if sub_rich.get("quote") and not rich.get("quote"):
                        rich["quote"] = sub_rich["quote"]
                    if sub_rich.get("text"):
                        mixed_texts.append(sub_rich["text"])
                    for img in sub_rich.get("images", []):
                        if img not in rich["images"]:
                            rich["images"].append(img)
                    for f in sub_rich.get("files", []):
                        _merge_file_record(
                            rich,
                            {
                                "kind": "image" if f.get("is_image") else "file",
                                "media_path": f.get("media_path", ""),
                                "file_name": f.get("file_name", ""),
                                "file_size": f.get("file_size", 0),
                                "file_ext": f.get("file_ext", ""),
                                "local_available": bool(f.get("local_available")),
                                "is_image": bool(f.get("is_image")),
                            },
                        )
                sub_forced = "image" if sub_ct == 14 else ("file" if sub_ct in (15, 20) else None)
                for sfb in sub_files:
                    pf = _parse_file_protobuf(sfb, cache_mapping, uid_dir, file_index, forced_kind=sub_forced)
                    _merge_file_record(rich, pf)
        if mixed_texts:
            merged_mixed = "\n".join(t for t in mixed_texts if t).strip()
            rich["text"] = f"{rich['text']}\n{merged_mixed}".strip() if rich["text"] else merged_mixed

        # 3. Check other extra_blobs for doc titles / links / fallback media
        doc_links: list[dict] = []
        for eb in extra_blobs:
            if _extract_media_key(eb):
                pf = _parse_file_protobuf(eb, cache_mapping, uid_dir, file_index)
                if pf and (pf["media_path"] or pf["file_name"]):
                    _merge_file_record(rich, pf)
            strs = [_clean(s) for _, s in _extract_strings(eb) if not _is_noise_token(s)]
            urls = [s for s in strs if s.startswith(("http://", "https://")) and "get_doc_thumb" not in s and "qpic.cn" not in s]
            titles = [s for s in strs if not s.startswith(("http://", "https://")) and not re.fullmatch(r"[A-Za-z0-9_-]{18,}", s) and len(s) >= 2]
            if urls and titles:
                doc_links.append({"title": titles[0], "url": urls[0]})

        text = rich["text"]
        # Clean duplicate raw URL if we already have a nice doc_link
        for dl in doc_links:
            if dl["url"] in text:
                text = text.replace(dl["url"], "").strip()
        if not text and not rich["images"] and not rich["files"] and not doc_links:
            # Fallback to any readable string in body_bytes
            if body_bytes:
                text = _parse_content(body_bytes)

        parsed_items.append(
            {
                "sender_name": sender_name or "未知成员",
                "send_time": send_time,
                "text": text,
                "quote": rich.get("quote"),
                "images": rich["images"],
                "files": rich["files"],
                "links": doc_links,
            }
        )

    full_title = f"{title_prefix}的聊天记录" if title_prefix and not title_prefix.endswith("聊天记录") else (title_prefix or "聊天记录")
    return {"title": full_title, "count": len(parsed_items), "items": parsed_items}


def _resolve_media_path(
    media_key: Optional[str],
    cache_mapping,
    uid_dir: Optional[str],
    filename_hint: str = "",
    file_index: Optional[dict] = None,
):
    """Resolve a 306x key (or filename fallback) to a local cache file.

    Returns (kind, path) where kind is 'image' or 'file', or (None, None).
    """
    if cache_mapping and media_key and media_key in cache_mapping:
        mtype, fname = cache_mapping[media_key]
        fname_norm = fname.replace("\\", "/")
        if re.match(r"^[A-Za-z]:/", fname_norm):
            path = os.path.normpath(fname_norm)
        else:
            root = "Image" if mtype == "2" else "File"
            path = os.path.normpath(os.path.join(uid_dir or "", "Cache", root, fname_norm))
        if os.path.isfile(path):
            return ("image" if mtype == "2" else "file", path)

    # Fallback: look up by filename inside uid_dir/Cache/File or Cache/Image index
    if filename_hint and file_index:
        hit = file_index.get(filename_hint.lower())
        if hit and os.path.isfile(hit[1]):
            return (hit[0], os.path.normpath(hit[1]))

    return (None, None)


def get_messages(
    db_path: str,
    conversation_id: str,
    limit: int = 50,
    offset: int = 0,
    since: Optional[int] = None,
    until: Optional[int] = None,
    msg_type: Optional[int] = None,
    cache_mapping: Optional[dict] = None,
    uid_dir: Optional[str] = None,
    file_index: Optional[dict] = None,
) -> list[dict]:
    """Get messages for a specific conversation.

    Uses actual column names from decrypted WeCom schema:
      sender_id, conversation_id, content_type, send_time, content, message_id, server_id
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        messages = []
        for table in MESSAGE_TABLES:
            if not _table_exists(conn, table):
                continue

            # Use explicit column names matching actual schema
            query = (
                f'SELECT message_id, server_id, sequence, sender_id, conversation_id, '
                f'content_type, send_time, flag, content, from_app_id '
                f'FROM "{table}" WHERE conversation_id = ?'
            )

            params: list = [conversation_id]

            if since is not None:
                query += " AND send_time >= ?"
                params.append(since)
            if until is not None:
                query += " AND send_time < ?"
                params.append(until)
            if msg_type is not None:
                query += " AND content_type = ?"
                params.append(msg_type)

            query += " ORDER BY sequence DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            for row in conn.execute(query, params):
                ct = row["content_type"]
                msg = {
                    "message_id": row["message_id"],
                    "server_id": row["server_id"],
                    "sequence": row["sequence"],
                    "sender_id": row["sender_id"],
                    "conversation_id": row["conversation_id"],
                    "content_type": ct,
                    "type_name": MSG_TYPES.get(ct, f"type_{ct}"),
                    "send_time": row["send_time"],
                    "flag": row["flag"],
                    "content": _parse_content(row["content"]),
                    "from_app_id": row["from_app_id"],
                }
                if ct == 4:
                    fwd = _parse_forward_record(row["content"], cache_mapping, uid_dir, file_index)
                    if fwd and fwd.get("items"):
                        msg["type_name"] = "聊天记录"
                        msg["forward_record"] = fwd
                        preview_lines = []
                        for it in fwd["items"][:3]:
                            seg = (
                                it["text"]
                                or (it["links"][0]["title"] if it["links"] else "")
                                or ("[图片]" if it["images"] else "")
                                or (
                                    (("[图片] " if it["files"][0].get("is_image") else "[文件] ") + it["files"][0].get("file_name", ""))
                                    if it["files"]
                                    else ""
                                )
                                or "[消息]"
                            )
                            preview_lines.append(f"{it['sender_name']}: {seg[:60]}")
                        msg["content"] = f"[{fwd['title']}] " + " | ".join(preview_lines)
                    else:
                        url = _extract_image_url(row["content"])
                        if url:
                            msg["type_name"] = "image"
                            msg["image_url"] = url
                            msg["content"] = "[图片]"
                elif ct in (0, 2):
                    rich = _parse_rich_message(row["content"], cache_mapping, uid_dir, file_index)
                    if rich["quote"]:
                        msg["quote"] = rich["quote"]
                    if rich["images"]:
                        msg["images"] = rich["images"]
                        msg["media_path"] = rich["images"][0]
                        msg["media_kind"] = "image"
                    if rich["files"]:
                        msg["files"] = rich["files"]
                    if rich["text"]:
                        msg["content"] = rich["text"]
                elif ct == 123:
                    rich = _parse_rich_message(row["content"], cache_mapping, uid_dir, file_index)
                    if rich["quote"]:
                        msg["quote"] = rich["quote"]
                    if rich["images"]:
                        msg["images"] = rich["images"]
                        msg["media_path"] = rich["images"][0]
                        msg["media_kind"] = "image"
                    if rich["files"]:
                        msg["files"] = rich["files"]
                        if not rich["images"]:
                            f0 = rich["files"][0]
                            msg["file_name"] = f0["file_name"]
                            msg["file_size"] = f0["file_size"]
                            msg["file_ext"] = f0["file_ext"]
                            msg["media_path"] = f0["media_path"]
                            msg["local_available"] = f0["local_available"]
                            msg["media_kind"] = "file"
                    if rich["text"]:
                        msg["content"] = rich["text"]
                    elif rich["images"]:
                        msg["content"] = "[图片]"
                    elif rich["files"]:
                        msg["content"] = "[文件] " + rich["files"][0]["file_name"]
                elif ct in (14, 15, 20):
                    forced_kind = "image" if ct == 14 else "file"
                    pf = _parse_file_protobuf(
                        row["content"],
                        cache_mapping,
                        uid_dir,
                        file_index,
                        forced_kind=forced_kind,
                    )
                    if pf and pf["kind"] == "image" and pf["local_available"]:
                        msg["media_path"] = pf["media_path"]
                        msg["media_kind"] = "image"
                        msg["file_name"] = pf["file_name"]
                        msg["file_size"] = pf["file_size"]
                        msg["local_available"] = True
                        msg["content"] = "[图片]"
                    elif pf and pf["kind"] == "file" and pf["local_available"]:
                        msg["media_path"] = pf["media_path"]
                        msg["media_kind"] = "file"
                        msg["file_name"] = pf["file_name"]
                        msg["file_ext"] = pf["file_ext"]
                        msg["file_size"] = pf["file_size"]
                        msg["local_available"] = True
                        msg["content"] = "[文件] " + pf["file_name"]
                    elif pf and pf["file_name"]:
                        msg["file_name"] = pf["file_name"]
                        msg["file_ext"] = pf["file_ext"]
                        msg["file_size"] = pf["file_size"]
                        msg["media_kind"] = "image" if pf["is_image"] else "file"
                        msg["local_available"] = False
                        msg["content"] = ("[图片] " if pf["is_image"] else "[文件] ") + pf["file_name"]
                    else:
                        text = msg["content"]
                        if not text or len(text) <= 2 or re.fullmatch(r"[0-9a-fA-F ]+", text):
                            msg["content"] = "[文件]"
                        else:
                            msg["content"] = "[文件] " + text
                        msg["media_kind"] = "file"
                        msg["local_available"] = False
                messages.append(msg)

        # chronological order: oldest first (normal chat reading order)
        messages.sort(key=lambda m: m.get("sequence", 0), reverse=False)
        return messages[:limit]
    finally:
        conn.close()


def search_messages(
    db_path: str,
    keyword: str,
    conversation_id: Optional[str] = None,
    limit: int = 50,
) -> list[dict]:
    """Search messages by keyword in content field."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        messages = []
        for table in MESSAGE_TABLES:
            if not _table_exists(conn, table):
                continue

            query = (
                f'SELECT message_id, server_id, sequence, sender_id, conversation_id, '
                f'content_type, send_time, flag, content '
                f'FROM "{table}" WHERE content LIKE ?'
            )
            params: list = [f"%{keyword}%"]

            if conversation_id:
                query += " AND conversation_id = ?"
                params.append(conversation_id)

            query += " ORDER BY sequence DESC LIMIT ?"
            params.append(limit)

            for row in conn.execute(query, params):
                ct = row["content_type"]
                messages.append({
                    "message_id": row["message_id"],
                    "server_id": row["server_id"],
                    "sequence": row["sequence"],
                    "sender_id": row["sender_id"],
                    "conversation_id": row["conversation_id"],
                    "content_type": ct,
                    "type_name": MSG_TYPES.get(ct, f"type_{ct}"),
                    "send_time": row["send_time"],
                    "flag": row["flag"],
                    "content": _parse_content(row["content"]),
                })

        messages.sort(key=lambda m: m.get("sequence", 0), reverse=True)
        return messages[:limit]
    finally:
        conn.close()


def get_message_count(db_path: str, conversation_id: str) -> int:
    """Get total message count for a conversation."""
    conn = sqlite3.connect(db_path)
    try:
        total = 0
        for table in MESSAGE_TABLES:
            if not _table_exists(conn, table):
                continue
            row = conn.execute(
                f'SELECT COUNT(*) FROM "{table}" WHERE conversation_id = ?',
                (conversation_id,),
            ).fetchone()
            total += row[0] if row else 0
        return total
    finally:
        conn.close()
