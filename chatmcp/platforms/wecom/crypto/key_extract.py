"""Extract WeCom (企业微信) database decryption key from WXWork.exe process memory.

Three scanning strategies (fast -> thorough):
1. x'...' pattern: Fast regex match for SQL-embedded hex keys
2. cipher struct: Fast heap object layout scan
3. known-plaintext aligned scan: 16-byte aligned memory scan verified against
   wxSQLite3 AES-128-CBC page-1 plain-header fragment (verified on real WeCom DBs)

Requires: Windows, WXWork.exe running (same user or Administrator privileges).
"""

import base64
import bisect
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import sqlite3
import struct
import subprocess
import sys
import time
from typing import Callable, Optional

from .decrypt import (
    PAGE_SZ,
    aes_decrypt_block,
    derive_page_key,
    generate_initial_vector,
    is_plain_sqlite,
    is_wxsqlite3_aes128_page1,
    verify_key,
)

# Windows API constants
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
MEM_COMMIT = 0x1000
READABLE = {0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80}
CREATE_NO_WINDOW = 0x08000000

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    """MEMORY_BASIC_INFORMATION matching native pointer width (x64/x86)."""

    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wt.DWORD),
        ("PartitionId", wt.WORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wt.DWORD),
        ("Protect", wt.DWORD),
        ("Type", wt.DWORD),
    ]


kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.ReadProcessMemory.argtypes = [
    wt.HANDLE,
    ctypes.c_void_p,
    wt.LPVOID,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.ReadProcessMemory.restype = wt.BOOL
kernel32.VirtualQueryEx.argtypes = [
    wt.HANDLE,
    ctypes.c_void_p,
    ctypes.POINTER(MEMORY_BASIC_INFORMATION),
    ctypes.c_size_t,
]
kernel32.VirtualQueryEx.restype = ctypes.c_size_t
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL


def _read_process_memory(handle, addr: int, size: int) -> Optional[bytes]:
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    if kernel32.ReadProcessMemory(
        handle, ctypes.c_void_p(addr), buf, size, ctypes.byref(n)
    ):
        return buf.raw[: n.value]
    return None


def _enum_memory_regions(handle) -> list[tuple[int, int]]:
    regs = []
    addr = 0
    max_addr = 0x7FFFFFFFFFFF if ctypes.sizeof(ctypes.c_void_p) == 8 else 0x7FFFFFFF
    mbi = MEMORY_BASIC_INFORMATION()
    while addr < max_addr:
        if (
            kernel32.VirtualQueryEx(
                handle, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)
            )
            == 0
        ):
            break
        base = int(mbi.BaseAddress) if mbi.BaseAddress is not None else 0
        size = int(mbi.RegionSize)
        if size == 0:
            break
        if (
            mbi.State == MEM_COMMIT
            and mbi.Protect in READABLE
            and 0 < size < 500 * 1024 * 1024
        ):
            regs.append((base, size))
        nxt = base + size
        if nxt <= addr:
            break
        addr = nxt
    return regs


def _get_wxwork_pids() -> list[tuple[int, int]]:
    """Get WXWork.exe PIDs sorted by memory usage (descending)."""
    kwargs = {"capture_output": True, "timeout": 30}
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    try:
        r = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq WXWork.exe", "/FO", "CSV", "/NH"],
            **kwargs,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    raw_out = r.stdout or b""
    try:
        stdout_text = raw_out.decode("mbcs", errors="replace") if os.name == "nt" else raw_out.decode("utf-8", errors="replace")
    except Exception:
        stdout_text = raw_out.decode("utf-8", errors="replace")
    pids = []
    for line in stdout_text.strip().splitlines():
        if not line.strip():
            continue
        parts = [p.strip().strip('"') for p in line.split('","')]
        if len(parts) >= 2:
            try:
                pid = int(parts[1])
            except ValueError:
                continue
            mem = 0
            if len(parts) >= 5:
                digits = re.sub(r"\D", "", parts[4])
                if digits:
                    mem = int(digits)
            pids.append((pid, mem))
    pids.sort(key=lambda x: x[1], reverse=True)
    return pids


def is_wxwork_running() -> bool:
    """Return True if any WXWork.exe process is currently running."""
    return bool(_get_wxwork_pids())


def _candidate_wxwork_roots() -> list[str]:
    """Collect candidate WXWork root directories from default path, registry, and AppData."""
    roots: list[str] = []

    userprofile = os.environ.get("USERPROFILE", "")
    if userprofile:
        roots.append(os.path.join(userprofile, "Documents", "WXWork"))

    # Check Windows Registry for custom WeCom data location
    if os.name == "nt":
        try:
            import winreg

            for subkey in (r"Software\Tencent\WXWork", r"Software\WOW6432Node\Tencent\WXWork"):
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as k:
                        for val_name in ("DataLocationPath", "FileSavePath", "DataPath"):
                            try:
                                val, _ = winreg.QueryValueEx(k, val_name)
                                if isinstance(val, str) and val.strip():
                                    p = os.path.normpath(val.strip())
                                    roots.append(p)
                                    roots.append(os.path.join(p, "WXWork"))
                            except OSError:
                                continue
                except OSError:
                    continue
        except ImportError:
            pass

    # Check %APPDATA%\Tencent\WXWork\Global\DataPath (or similar text config)
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        for rel in (
            os.path.join("Tencent", "WXWork", "Global", "DataPath"),
            os.path.join("Tencent", "WXWork", "DataPath"),
        ):
            cfg = os.path.join(appdata, rel)
            if os.path.isfile(cfg):
                try:
                    raw = open(cfg, "rb").read()
                    for enc in ("utf-8", "utf-16-le", "gbk"):
                        try:
                            text = raw.decode(enc).strip().strip("\x00")
                            if text and os.path.isdir(text):
                                roots.append(os.path.normpath(text))
                                roots.append(os.path.join(os.path.normpath(text), "WXWork"))
                                break
                        except UnicodeDecodeError:
                            continue
                except OSError:
                    continue

    # Deduplicate preserving order
    seen = set()
    unique = []
    for r in roots:
        norm = os.path.normpath(r)
        key = norm.lower()
        if key not in seen and os.path.isdir(norm):
            seen.add(key)
            unique.append(norm)
    return unique


def _parse_pb_fields(buf: bytes) -> list[tuple[int, str, object]]:
    """Minimal protobuf wire decoder (no external dependency)."""
    i, n = 0, len(buf)
    fields: list[tuple[int, str, object]] = []
    while i < n:
        tag = 0
        shift = 0
        while i < n:
            b = buf[i]
            i += 1
            tag |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
        fnum, wtype = tag >> 3, tag & 7
        if fnum == 0:
            break
        if wtype == 0:
            val = 0
            shift = 0
            while i < n:
                b = buf[i]
                i += 1
                val |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            fields.append((fnum, "varint", val))
        elif wtype == 2:
            ln = 0
            shift = 0
            while i < n:
                b = buf[i]
                i += 1
                ln |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            if i + ln > n:
                break
            fields.append((fnum, "bytes", buf[i : i + ln]))
            i += ln
        elif wtype == 5:
            if i + 4 > n:
                break
            fields.append((fnum, "i32", buf[i : i + 4]))
            i += 4
        elif wtype == 1:
            if i + 8 > n:
                break
            fields.append((fnum, "i64", buf[i : i + 8]))
            i += 8
        else:
            break
    return fields


def _pb_first_varint(fields: list[tuple[int, str, object]], fnum: int) -> Optional[int]:
    for num, wt_name, val in fields:
        if num == fnum and wt_name == "varint":
            return int(val)
    return None


def _pb_first_str(fields: list[tuple[int, str, object]], fnum: int) -> str:
    for num, wt_name, val in fields:
        if num == fnum and wt_name == "bytes" and isinstance(val, (bytes, bytearray)):
            try:
                text = val.decode("utf-8").strip()
                if text and text.isprintable():
                    return text
            except UnicodeDecodeError:
                continue
    return ""


def _read_profiles_metadata(wxwork_root: str) -> dict[str, dict]:
    """Read unencrypted account metadata (user_name, corp_name, is_current) from Profiles/."""
    meta: dict[str, dict] = {}
    profiles_dir = os.path.join(wxwork_root, "Profiles")
    if not os.path.isdir(profiles_dir):
        return meta

    current_profile = ""
    setting_path = os.path.join(profiles_dir, "setting.json")
    if os.path.isfile(setting_path):
        try:
            current_profile = str(
                json.load(open(setting_path, "r", encoding="utf-8")).get("CurrentProfile", "")
            )
        except Exception:
            pass

    try:
        entries = os.listdir(profiles_dir)
    except OSError:
        return meta

    for pdir in entries:
        io_path = os.path.join(profiles_dir, pdir, "io_data.json")
        if not os.path.isfile(io_path):
            continue
        try:
            data = json.load(open(io_path, "r", encoding="utf-8"))
        except Exception:
            continue

        uid_int: Optional[int] = None
        user_name = ""
        corp_name = ""
        corp_id: Optional[int] = None

        if isinstance(data.get("user_info"), str):
            try:
                uf = _parse_pb_fields(base64.b64decode(data["user_info"]))
                uid_int = _pb_first_varint(uf, 1)
                user_name = _pb_first_str(uf, 2)
                corp_id = _pb_first_varint(uf, 13)
            except Exception:
                pass

        if uid_int is None and isinstance(data.get("login_keys"), str):
            try:
                lf = _parse_pb_fields(base64.b64decode(data["login_keys"]))
                uid_int = _pb_first_varint(lf, 1)
            except Exception:
                pass

        if isinstance(data.get("corp_info"), str):
            try:
                cf = _parse_pb_fields(base64.b64decode(data["corp_info"]))
                corp_name = _pb_first_str(cf, 1)
            except Exception:
                pass

        if uid_int is not None:
            meta[str(uid_int)] = {
                "user_name": user_name,
                "corp_name": corp_name,
                "corp_id": str(corp_id) if corp_id else "",
                "is_current": (pdir == current_profile and bool(current_profile)),
            }
    return meta


def read_self_corp_labels(company_db: str) -> dict[str, dict[str, str]]:
    """Parse self_corp_list_table from a decrypted company.db.

    Returns mapping keyed by str(uid) (and also 'corp:<corp_id>') ->
        {"user_name": str, "corp_name": str}
    """
    labels: dict[str, dict[str, str]] = {}
    if not os.path.isfile(company_db):
        return labels
    try:
        conn = sqlite3.connect(company_db)
        rows = conn.execute(
            "SELECT corpany_id, self_corp_info FROM self_corp_list_table"
        ).fetchall()
        conn.close()
    except sqlite3.Error:
        return labels

    for corp_id, blob in rows:
        if not isinstance(blob, (bytes, bytearray)):
            continue
        fields = _parse_pb_fields(bytes(blob))
        uid = _pb_first_varint(fields, 2)
        corp_name = _pb_first_str(fields, 3) or _pb_first_str(fields, 24)
        user_name = ""
        for num, wt_name, val in fields:
            if num == 11 and wt_name == "bytes" and isinstance(val, (bytes, bytearray)):
                sub = _parse_pb_fields(bytes(val))
                user_name = _pb_first_str(sub, 1)
                if user_name:
                    break
        info = {"user_name": user_name, "corp_name": corp_name}
        if uid:
            labels[str(uid)] = info
        if corp_id:
            labels[f"corp:{corp_id}"] = info
    return labels


def read_decrypted_account_label(decrypted_dir: str, uid: str) -> tuple[str, str]:
    """Fallback: read (user_name, corp_name) from already-decrypted company.db / user.db."""
    user_name = ""
    corp_name = ""
    corp_id = None

    company_db = os.path.join(decrypted_dir, "company.db")
    if os.path.isfile(company_db):
        self_map = read_self_corp_labels(company_db)
        hit = self_map.get(str(uid))
        if hit:
            user_name = hit.get("user_name", "")
            corp_name = hit.get("corp_name", "")
            if user_name and corp_name:
                return user_name, corp_name

    user_db = os.path.join(decrypted_dir, "user.db")
    if os.path.isfile(user_db) and uid.isdigit():
        try:
            conn = sqlite3.connect(user_db)
            row = conn.execute(
                "SELECT name, real_name, english_name, corp_id FROM user_table WHERE id = ?",
                (int(uid),),
            ).fetchone()
            conn.close()
            if row:
                user_name = user_name or (row[0] or row[1] or row[2] or "").strip()
                corp_id = row[3]
        except sqlite3.Error:
            pass

    if os.path.isfile(company_db) and corp_id and not corp_name:
        try:
            conn = sqlite3.connect(company_db)
            row = conn.execute(
                "SELECT short_name, name FROM external_company_table_v2 WHERE corpany_id = ?",
                (corp_id,),
            ).fetchone()
            conn.close()
            if row:
                corp_name = (row[0] or row[1] or "").strip()
        except sqlite3.Error:
            pass

    return user_name, corp_name


def find_wecom_data_dirs(require_message_db: bool = True) -> list[dict]:
    """Discover all local WeCom account Data directories.

    Returns a list of dicts sorted by current login, then most recently modified:
        {
            "uid": str, "data_dir": str, "has_message_db": bool,
            "mtime": float, "size_mb": float,
            "user_name": str, "corp_name": str, "is_current": bool,
        }
    """
    found: dict[str, dict] = {}

    def _inspect_data_dir(uid: str, data_dir: str, profile_meta: dict[str, dict]):
        norm = os.path.normpath(data_dir)
        key = norm.lower()
        if key in found or not os.path.isdir(norm):
            return
        msg_db = os.path.join(norm, "message.db")
        has_msg = os.path.isfile(msg_db) and os.path.getsize(msg_db) >= PAGE_SZ
        if require_message_db and not has_msg:
            return
        if not has_msg:
            has_encrypted = False
            try:
                for fname in os.listdir(norm):
                    if not fname.endswith(".db"):
                        continue
                    fpath = os.path.join(norm, fname)
                    if os.path.isfile(fpath) and os.path.getsize(fpath) >= PAGE_SZ:
                        with open(fpath, "rb") as f:
                            header = f.read(16)
                        if header != b"SQLite format 3\x00":
                            has_encrypted = True
                            break
            except OSError:
                return
            if not has_encrypted:
                return

        try:
            mtime = os.path.getmtime(msg_db) if has_msg else os.path.getmtime(norm)
            size_mb = round(os.path.getsize(msg_db) / (1024 * 1024), 1) if has_msg else 0.0
        except OSError:
            mtime, size_mb = 0.0, 0.0

        pm = profile_meta.get(uid, {})
        found[key] = {
            "uid": uid,
            "data_dir": norm,
            "has_message_db": has_msg,
            "mtime": mtime,
            "size_mb": size_mb,
            "user_name": pm.get("user_name", ""),
            "corp_name": pm.get("corp_name", ""),
            "corp_id": pm.get("corp_id", ""),
            "is_current": bool(pm.get("is_current", False)),
        }

    for root in _candidate_wxwork_roots():
        if os.path.basename(root).lower() == "data":
            uid = os.path.basename(os.path.dirname(root)) or "default"
            parent_root = os.path.dirname(os.path.dirname(root))
            _inspect_data_dir(uid, root, _read_profiles_metadata(parent_root))
            continue
        profile_meta = _read_profiles_metadata(root)
        try:
            for name in os.listdir(root):
                sub = os.path.join(root, name)
                if not os.path.isdir(sub):
                    continue
                data_dir = os.path.join(sub, "Data")
                if os.path.isdir(data_dir):
                    _inspect_data_dir(name, data_dir, profile_meta)
        except OSError:
            continue

    items = list(found.values())
    items.sort(key=lambda x: (x["is_current"], x["has_message_db"], x["mtime"]), reverse=True)
    return items


def _auto_detect_db_dir() -> Optional[str]:
    """Scan local WeCom directories for the most recently used encrypted DB dir."""
    dirs = find_wecom_data_dirs()
    return dirs[0]["data_dir"] if dirs else None


def _collect_db_files(
    db_dir: str, target_names: Optional[set[str]] = None
) -> tuple[list, dict]:
    """Collect encrypted .db files with their salts and page 1 data."""
    db_files = []  # (rel_path, abs_path, size, salt_hex, page1_bytes)
    salt_to_dbs = {}  # salt_hex -> [rel_path, ...]
    wanted = {n.lower() for n in target_names} if target_names else None

    for root, dirs, files in os.walk(db_dir):
        dirs[:] = [d for d in dirs if d not in ("-journal",)]
        for name in files:
            if not name.endswith(".db") or name.endswith("-wal") or name.endswith("-shm"):
                continue
            if wanted is not None and name.lower() not in wanted:
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, db_dir)
            try:
                sz = os.path.getsize(path)
                if sz < PAGE_SZ:
                    continue
                with open(path, "rb") as f:
                    page1 = f.read(PAGE_SZ)
            except OSError:
                continue
            if is_plain_sqlite(page1):
                continue
            if not is_wxsqlite3_aes128_page1(page1):
                continue
            salt_hex = page1[:16].hex()
            db_files.append((rel, path, sz, salt_hex, page1))
            salt_to_dbs.setdefault(salt_hex, []).append(rel)

    # Prioritize message.db / session.db / user.db first
    priority = {"message.db": 0, "session.db": 1, "user.db": 2, "company.db": 3}
    db_files.sort(key=lambda item: (priority.get(os.path.basename(item[0]).lower(), 99), item[0]))
    return db_files, salt_to_dbs


def _verify_key_wxwork(enc_key: bytes, db_page1: bytes) -> tuple[bool, str]:
    """Verify key against database page 1."""
    if len(enc_key) == 16 and verify_key(enc_key, db_page1):
        return True, "wxSQLite3 AES-128-CBC, per-page MD5 key/IV, no HMAC"
    return False, ""


def _cross_verify_known_keys(
    key_map: dict[str, str],
    remaining_salts: set[str],
    db_files: list,
) -> None:
    """Try already-discovered keys against all remaining salts (WeCom DBs share one account key)."""
    if not remaining_salts or not key_map:
        return
    known_keys = list({v for k, v in key_map.items() if not k.startswith("_")})
    for salt_hex in list(remaining_salts):
        for rel, path, sz, s, page1 in db_files:
            if s != salt_hex:
                continue
            for known_key_hex in known_keys:
                enc_key = bytes.fromhex(known_key_hex)
                ok, _ = _verify_key_wxwork(enc_key, page1)
                if ok:
                    key_map[salt_hex] = known_key_hex
                    remaining_salts.discard(salt_hex)
                    break
            break


def _scan_known_plaintext(
    handle,
    regions: list[tuple[int, int]],
    page1: bytes,
    timeout: float,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Optional[bytes]:
    """Strategy 3: known-plaintext 16-byte aligned scan against page-1 fragment."""
    iv = generate_initial_vector(1)
    fragment = page1[16:24]
    target = bytes(a ^ b for a, b in zip(fragment, iv[:8]))
    c0 = page1[8:16] + page1[24:32]

    t0 = time.time()
    tested = 0
    chunk_sz = 1 << 20  # 1 MiB

    for base, size in regions:
        if time.time() - t0 > timeout:
            break
        offset = 0
        while offset < size:
            if time.time() - t0 > timeout:
                break
            chunk = _read_process_memory(handle, base + offset, min(chunk_sz, size - offset))
            if chunk:
                limit = len(chunk) - 16 + 1
                for i in range(0, limit, 16):
                    candidate = chunk[i : i + 16]
                    page_key = derive_page_key(candidate, 1)
                    d = aes_decrypt_block(page_key, c0)
                    if d[:8] == target and verify_key(candidate, page1):
                        return candidate
                    tested += 1
                    if tested % 3_000_000 == 0 and progress_cb:
                        progress_cb(f"正在深度扫描进程内存... 已检测 {tested:,} 个候选密钥")
            offset += chunk_sz
    return None


def extract_key(
    db_dir: Optional[str] = None,
    timeout: int = 120,
    verbose: bool = False,
    progress_cb: Optional[Callable[[str], None]] = None,
    target_names: Optional[set[str]] = None,
) -> dict[str, str]:
    """Extract decryption keys from WXWork.exe process memory.

    Args:
        db_dir: Path to WeCom data directory. Auto-detected if None.
        timeout: Max seconds for scan per process.
        verbose: Print progress to stderr.
        progress_cb: Optional callback receiving human-readable progress messages.

    Returns:
        Dict mapping salt_hex -> enc_key_hex for each database found.
        Also includes "_db_dir" and "_primary_key" keys.

    Raises:
        PermissionError: If OpenProcess failed with Access Denied.
        RuntimeError: If WXWork.exe is not running or no keys found.
    """
    def _log(msg: str):
        if progress_cb:
            progress_cb(msg)
        elif verbose:
            print(msg, file=sys.stderr)

    if db_dir is None:
        db_dir = _auto_detect_db_dir()
    if not db_dir or not os.path.isdir(db_dir):
        raise RuntimeError(
            "未找到企业微信数据目录，请手动指定 Data 目录（例如 %USERPROFILE%\\Documents\\WXWork\\<账号ID>\\Data）。"
        )

    db_files, salt_to_dbs = _collect_db_files(db_dir, target_names=target_names)
    if not db_files:
        raise RuntimeError(f"在目录中未找到加密的企业微信数据库：{db_dir}")

    pids = _get_wxwork_pids()
    if not pids:
        raise RuntimeError("未检测到运行中的企业微信进程（WXWork.exe），请先打开并登录企业微信。")

    key_map: dict[str, str] = {}
    remaining_salts = set(salt_to_dbs.keys())
    hex_re = re.compile(b"x'([0-9a-fA-F]{32,192})'")
    access_denied = False
    opened_any = False

    for pid, mem_kb in pids:
        handle = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
        if not handle:
            err = ctypes.get_last_error()
            if err == 5:
                access_denied = True
            continue
        opened_any = True
        _log(f"正在扫描 WXWork.exe (PID={pid})...")

        try:
            regions = _enum_memory_regions(handle)

            # Strategy 1: x'...' pattern scan (very fast)
            for base, size in regions:
                data = _read_process_memory(handle, base, size)
                if not data:
                    continue

                for m in hex_re.finditer(data):
                    hex_str = m.group(1).decode()
                    hex_len = len(hex_str)

                    candidates = []
                    if hex_len == 32:
                        candidates.append((hex_str, None))
                    elif hex_len == 64:
                        candidates.append((hex_str[:32], hex_str[32:]))
                        candidates.append((hex_str, None))
                    elif hex_len == 96:
                        candidates.append((hex_str[:64], hex_str[64:]))
                        candidates.append((hex_str[:32], hex_str[-32:]))

                    for enc_key_hex, salt_hex in candidates:
                        if len(enc_key_hex) != 32:
                            continue
                        enc_key = bytes.fromhex(enc_key_hex)

                        targets = (
                            [(s, salt_to_dbs[s]) for s in remaining_salts if s == salt_hex]
                            if salt_hex
                            else [(s, salt_to_dbs[s]) for s in remaining_salts]
                        )

                        found_new = False
                        for s, _ in targets:
                            for rel, path, sz, salt, page1 in db_files:
                                if salt == s:
                                    ok, _ = _verify_key_wxwork(enc_key, page1)
                                    if ok:
                                        key_map[s] = enc_key_hex.lower()
                                        remaining_salts.discard(s)
                                        found_new = True
                                    break
                        if found_new:
                            _cross_verify_known_keys(key_map, remaining_salts, db_files)
                        if not remaining_salts:
                            break
                    if not remaining_salts:
                        break
                if not remaining_salts:
                    break

            # Strategy 2: cipher struct scan (fast heuristic for 32-bit WXWork)
            if remaining_salts:
                memory_regions = []
                for base, size in regions:
                    data = _read_process_memory(handle, base, size)
                    if data:
                        memory_regions.append((int(base), int(base) + len(data), data))
                memory_regions.sort(key=lambda item: item[0])
                starts = [item[0] for item in memory_regions]

                page_sizes = {512, 1024, 2048, 4096, 8192, 16384, 32768, 65536}
                t0 = time.time()
                struct_budget = min(timeout * 0.25, 20.0)

                for base, end, data in memory_regions:
                    if time.time() - t0 > struct_budget:
                        break
                    max_off = len(data) - 0x40
                    off = 0
                    while 0 <= off < max_off:
                        flag0, flag4 = struct.unpack_from("<II", data, off)
                        if flag0 in (1, 2) and flag4 in (1, 2, 4096, 8192, 16384):
                            cipher_addr = base + off
                            ps_holder = _read_u32(memory_regions, starts, cipher_addr + 0x30)
                            if ps_holder and _valid_ptr(memory_regions, starts, ps_holder, 8):
                                ps_obj = _read_u32(memory_regions, starts, ps_holder + 4)
                                if ps_obj and _valid_ptr(memory_regions, starts, ps_obj + 0x24, 4):
                                    page_size = _read_u32(memory_regions, starts, ps_obj + 0x24)
                                    if page_size in page_sizes:
                                        enc_key = data[off + 8 : off + 24]
                                        if enc_key != b"\x00" * 16 and len(set(enc_key)) >= 6:
                                            found_new = False
                                            for s in list(remaining_salts):
                                                for rel, path, sz, salt, page1 in db_files:
                                                    if salt == s:
                                                        ok, _ = _verify_key_wxwork(enc_key, page1)
                                                        if ok:
                                                            key_map[s] = enc_key.hex()
                                                            remaining_salts.discard(s)
                                                            found_new = True
                                                        break
                                            if found_new:
                                                _cross_verify_known_keys(key_map, remaining_salts, db_files)
                                            if not remaining_salts:
                                                break
                        off += 4
                    if not remaining_salts:
                        break

            # Strategy 3: known-plaintext 16-byte aligned scan (guaranteed fallback)
            if remaining_salts:
                _log(f"快速模式未命中，启动已知明文深度扫描 (PID={pid})...")
                # Pick highest-priority unresolved DB (typically message.db)
                target_entry = None
                for entry in db_files:
                    if entry[3] in remaining_salts:
                        target_entry = entry
                        break
                if target_entry is not None:
                    _, _, _, target_salt, target_page1 = target_entry
                    found_raw = _scan_known_plaintext(
                        handle, regions, target_page1, timeout=timeout, progress_cb=_log
                    )
                    if found_raw:
                        key_map[target_salt] = found_raw.hex()
                        remaining_salts.discard(target_salt)
                        _cross_verify_known_keys(key_map, remaining_salts, db_files)

        finally:
            kernel32.CloseHandle(handle)

        if not remaining_salts:
            break

    _cross_verify_known_keys(key_map, remaining_salts, db_files)

    if not key_map:
        if access_denied and not opened_any:
            raise PermissionError(
                "读取 WXWork.exe 进程内存被拒绝（权限不足）。请右键点击本程序，选择“以管理员身份运行”后重试。"
            )
        raise RuntimeError(
            "未能从 WXWork.exe 内存中提取到数据库密钥。请确认企业微信已完全登录，且所选目录属于当前登录账号。"
        )

    # Record primary key (prefer message.db's key, else first key)
    primary_key = None
    for rel, _, _, salt, _ in db_files:
        if os.path.basename(rel).lower() == "message.db" and salt in key_map:
            primary_key = key_map[salt]
            break
    if not primary_key:
        for k, v in key_map.items():
            if not k.startswith("_"):
                primary_key = v
                break

    key_map["_db_dir"] = db_dir
    if primary_key:
        key_map["_primary_key"] = primary_key
    return key_map


def _read_u32(memory_regions, starts, addr):
    idx = bisect.bisect_right(starts, addr) - 1
    if idx < 0:
        return None
    base, end, data = memory_regions[idx]
    if base <= addr and addr + 4 <= end:
        return struct.unpack_from("<I", data, addr - base)[0]
    return None


def _valid_ptr(memory_regions, starts, addr, length=4):
    idx = bisect.bisect_right(starts, addr) - 1
    if idx < 0:
        return False
    base, end, _ = memory_regions[idx]
    return base <= addr and addr + length <= end
