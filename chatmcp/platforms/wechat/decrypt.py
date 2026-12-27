"""WeChat (微信 3.x / 4.x) local account detection, key extraction, SQLCipher 3/4 & .dat decryption.

Supports both:
  - WeChat 4.x (``Weixin.exe`` / ``xwechat_files/<wxid>/db_storage/`` — SQLCipher 4:
    PBKDF2-HMAC-SHA512 256k, AES-256-CBC, HMAC-SHA512, 80B reserve; `.dat` V3/V4 AES+XOR)
  - WeChat 3.x (``WeChat.exe`` / ``WeChat Files/<wxid>/Msg/`` — SQLCipher 3:
    PBKDF2-HMAC-SHA1 64k, AES-256-CBC, HMAC-SHA1, 48B reserve; `.dat` single-byte XOR)

Includes SQLite WAL frame merging during offline read-only decryption so the latest
unsynced messages are captured without closing WeChat.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import time
from pathlib import Path
from typing import Callable, Optional

from Cryptodome.Cipher import AES

logger = logging.getLogger("chatmcp.platforms.wechat.decrypt")

PAGE_SIZE = 4096
SQLITE_HEADER = b"SQLite format 3\x00"

# SQLCipher 3 (WeChat 3.x)
SC3_KDF_ITER = 64000
SC3_RESERVE = 48  # 16B IV + 20B HMAC-SHA1 + 12B pad
SC3_IV_SIZE = 16
SC3_HMAC_SIZE = 20

# SQLCipher 4 (WeChat 4.x / WCDB)
SC4_KDF_ITER = 256000
SC4_RESERVE = 80  # 16B IV + 64B HMAC-SHA512
SC4_IV_SIZE = 16
SC4_HMAC_SIZE = 64

# WeChat 4.x image .dat headers
DAT_V4_MAGIC_V1 = b"\x07\x08V1\x08\x07"
DAT_V4_MAGIC_V2 = b"\x07\x08V2\x08\x07"

IMAGE_SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"\xff\xd8\xff", ".jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", ".png", "image/png"),
    (b"GIF87a", ".gif", "image/gif"),
    (b"GIF89a", ".gif", "image/gif"),
    (b"RIFF", ".webp", "image/webp"),
    (b"BM", ".bmp", "image/bmp"),
]

# Windows API constants for read-only process memory scanning
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
MEM_COMMIT = 0x1000
READABLE_PROTECTS = {0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80}
WRITABLE_PROTECTS = {0x04, 0x08, 0x40, 0x80}
CREATE_NO_WINDOW = 0x08000000


class _MODULEINFO(ctypes.Structure):
    _fields_ = [
        ("lpBaseOfDll", ctypes.c_void_p),
        ("SizeOfImage", wt.DWORD),
        ("EntryPoint", ctypes.c_void_p),
    ]


class _MEMORY_BASIC_INFORMATION(ctypes.Structure):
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


def _win32_apis():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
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
        ctypes.POINTER(_MEMORY_BASIC_INFORMATION),
        ctypes.c_size_t,
    ]
    kernel32.VirtualQueryEx.restype = ctypes.c_size_t
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    kernel32.CloseHandle.restype = wt.BOOL
    psapi.EnumProcessModulesEx.argtypes = [
        wt.HANDLE,
        ctypes.POINTER(wt.HMODULE),
        wt.DWORD,
        ctypes.POINTER(wt.DWORD),
        wt.DWORD,
    ]
    psapi.EnumProcessModulesEx.restype = wt.BOOL
    psapi.GetModuleBaseNameW.argtypes = [wt.HANDLE, wt.HMODULE, wt.LPWSTR, wt.DWORD]
    psapi.GetModuleBaseNameW.restype = wt.DWORD
    psapi.GetModuleInformation.argtypes = [
        wt.HANDLE,
        wt.HMODULE,
        ctypes.POINTER(_MODULEINFO),
        wt.DWORD,
    ]
    psapi.GetModuleInformation.restype = wt.BOOL
    return kernel32, psapi


# ----------------------------------------------------------------------
# Process & Local Account Detection (WeChat 3.x & 4.x)
# ----------------------------------------------------------------------


def _list_pids_by_name(image_name: str) -> list[int]:
    if os.name != "nt":
        return []
    try:
        r = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image_name}", "/FO", "CSV", "/NH"],
            capture_output=True,
            timeout=15,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    text = (r.stdout or b"").decode("mbcs", errors="replace")
    pids: list[int] = []
    target = image_name.lower()
    for line in text.strip().splitlines():
        parts = [p.strip().strip('"') for p in line.split('","')]
        if len(parts) >= 2 and parts[0].lower() == target:
            try:
                pids.append(int(parts[1]))
            except ValueError:
                pass
    return pids


def detect_wechat_process() -> dict:
    """Detect running WeChat 4.x (Weixin.exe) and/or 3.x (WeChat.exe) processes."""
    v4_pids = _list_pids_by_name("Weixin.exe")
    v3_pids = _list_pids_by_name("WeChat.exe")
    return {
        "running": bool(v4_pids or v3_pids),
        "v4_running": bool(v4_pids),
        "v3_running": bool(v3_pids),
        "v4_pids": v4_pids,
        "v3_pids": v3_pids,
    }


def _read_registry_save_paths() -> list[Path]:
    """Read custom WeChat / Weixin FileSavePath from Windows Registry if present."""
    paths: list[Path] = []
    if os.name != "nt":
        return paths
    try:
        import winreg
    except ImportError:
        return paths

    for subkey in (r"Software\Tencent\WeChat", r"Software\Tencent\Weixin"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as k:
                val, _ = winreg.QueryValueEx(k, "FileSavePath")
                val_str = str(val or "").strip()
                if val_str and val_str.lower() != "mydocument:":
                    p = Path(val_str)
                    if p.is_dir():
                        paths.append(p)
        except OSError:
            pass
    return paths


def _default_candidate_roots() -> list[Path]:
    home = Path.home()
    cands: list[Path] = [
        home / "Documents" / "xwechat_files",
        home / "Documents" / "WeChat Files",
    ]
    for reg_root in _read_registry_save_paths():
        cands.extend([reg_root / "xwechat_files", reg_root / "WeChat Files", reg_root])
    # Deduplicate existing directories
    seen: set[str] = set()
    out: list[Path] = []
    for p in cands:
        try:
            if not p.is_dir():
                continue
            key = os.path.normcase(str(p.resolve()))
            if key not in seen:
                seen.add(key)
                out.append(p.resolve())
        except OSError:
            continue
    return out


def normalize_wechat_dir(raw_path: str) -> Optional[tuple[Path, int]]:
    """Normalize a user-selected directory to ``(account_root, version)``.

    Accepts:
      - WeChat 4.x account dir (contains ``db_storage/``) or ``db_storage`` itself
      - WeChat 3.x account dir (contains ``Msg/MicroMsg.db``) or ``Msg`` / ``Msg/Multi``
    """
    p = Path((raw_path or "").strip().strip('"'))
    if not p.exists():
        return None
    if p.is_file():
        p = p.parent
    p = p.resolve()

    # Check WeChat 4.x: db_storage
    for cand in (p, p.parent, p.parent.parent):
        if (cand / "db_storage").is_dir():
            db_s = cand / "db_storage"
            if (
                (db_s / "session" / "session.db").is_file()
                or (db_s / "contact" / "contact.db").is_file()
                or (db_s / "message").is_dir()
            ):
                return cand, 4

    # Check WeChat 3.x: Msg/MicroMsg.db
    for cand in (p, p.parent, p.parent.parent):
        if (cand / "Msg" / "MicroMsg.db").is_file():
            return cand, 3

    return None


def _inspect_account_dir(acc_dir: Path, version: int) -> dict:
    """Inspect a normalized WeChat 3.x or 4.x account directory."""
    wxid = acc_dir.name
    # WeChat 4.x folder names often look like wxid_xxx_abcd (with 4-char suffix)
    if version == 4:
        db_storage = acc_dir / "db_storage"
        probe_dbs = [
            db_storage / "session" / "session.db",
            db_storage / "contact" / "contact.db",
            db_storage / "message" / "message_0.db",
        ]
        msg_dir = db_storage / "message"
        msg_dbs = sorted(msg_dir.glob("message_*.db")) if msg_dir.is_dir() else []
        all_dbs = [p for p in probe_dbs if p.is_file()] + [p for p in msg_dbs if p not in probe_dbs]
        total_bytes = sum(p.stat().st_size for p in all_dbs if p.is_file())
        mtime = max((p.stat().st_mtime for p in all_dbs if p.is_file()), default=0.0)
        db_count = len(list(db_storage.rglob("*.db"))) if db_storage.is_dir() else 0
    else:
        msg_dir = acc_dir / "Msg"
        multi_dir = msg_dir / "Multi"
        micro = msg_dir / "MicroMsg.db"
        msg_dbs = sorted(multi_dir.glob("MSG*.db")) if multi_dir.is_dir() else []
        # Include WAL mtimes so recently active accounts float to the top
        stat_files = [micro] + list(msg_dbs)
        for p in list(stat_files):
            wal = Path(str(p) + "-wal")
            if wal.is_file():
                stat_files.append(wal)
        total_bytes = sum(p.stat().st_size for p in ([micro] + list(msg_dbs)) if p.is_file())
        mtime = max((p.stat().st_mtime for p in stat_files if p.is_file()), default=0.0)
        db_count = (1 if micro.is_file() else 0) + len(msg_dbs)

    # Check if there is an alias folder like account_<alias> (WeChat 3.x)
    alias_hint = ""
    try:
        for child in acc_dir.iterdir():
            if child.is_dir() and child.name.startswith("account_") and len(child.name) > 8:
                alias_hint = child.name[8:]
                break
    except OSError:
        pass

    return {
        "id": f"v{version}_{wxid}",
        "wxid": wxid,
        "alias_hint": alias_hint,
        "data_dir": str(acc_dir),
        "version": version,
        "db_count": db_count,
        "size_mb": round(total_bytes / (1024 * 1024), 1),
        "mtime": mtime,
    }


def detect_wechat_accounts() -> list[dict]:
    """Auto-detect local WeChat 4.x and 3.x account directories."""
    found: dict[str, dict] = {}
    skip_names = {"all users", "applet", "wmpf", "backup", "temp", "log"}

    for root in _default_candidate_roots():
        # Maybe root itself is an account dir
        direct = normalize_wechat_dir(str(root))
        if direct:
            acc_dir, ver = direct
            key = os.path.normcase(str(acc_dir))
            if key not in found:
                found[key] = _inspect_account_dir(acc_dir, ver)
            continue

        try:
            children = list(root.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_dir() or child.name.lower() in skip_names:
                continue
            norm = normalize_wechat_dir(str(child))
            if norm:
                acc_dir, ver = norm
                key = os.path.normcase(str(acc_dir))
                if key not in found:
                    found[key] = _inspect_account_dir(acc_dir, ver)

    accounts = list(found.values())
    accounts.sort(key=lambda x: (x["mtime"], x["version"], x["size_mb"]), reverse=True)
    return accounts


# ----------------------------------------------------------------------
# SQLCipher 3 (WeChat 3.x) & SQLCipher 4 (WeChat 4.x) Primitives
# ----------------------------------------------------------------------


def is_plain_sqlite(page1: bytes) -> bool:
    return len(page1) >= 16 and page1[:16] == SQLITE_HEADER


def _derive_sc3_keys(raw_key: bytes, salt: bytes) -> tuple[bytes, bytes]:
    enc_key = hashlib.pbkdf2_hmac("sha1", raw_key, salt, SC3_KDF_ITER, dklen=32)
    mac_salt = bytes(b ^ 0x3A for b in salt)
    mac_key = hashlib.pbkdf2_hmac("sha1", enc_key, mac_salt, 2, dklen=32)
    return enc_key, mac_key


def _derive_sc4_keys_from_passphrase(raw_key: bytes, salt: bytes) -> tuple[bytes, bytes]:
    enc_key = hashlib.pbkdf2_hmac("sha512", raw_key, salt, SC4_KDF_ITER, dklen=32)
    mac_salt = bytes(b ^ 0x3A for b in salt)
    mac_key = hashlib.pbkdf2_hmac("sha512", enc_key, mac_salt, 2, dklen=32)
    return enc_key, mac_key


def _derive_sc4_mac_from_raw_enc(enc_key: bytes, salt: bytes) -> bytes:
    mac_salt = bytes(b ^ 0x3A for b in salt)
    return hashlib.pbkdf2_hmac("sha512", enc_key, mac_salt, 2, dklen=32)


def verify_sqlcipher3_key(raw_key: bytes, page1: bytes) -> bool:
    if len(raw_key) != 32 or len(page1) < PAGE_SIZE or is_plain_sqlite(page1):
        return False
    salt = page1[:16]
    _enc_key, mac_key = _derive_sc3_keys(raw_key, salt)
    hmac_off = PAGE_SIZE - SC3_RESERVE + SC3_IV_SIZE
    expected = page1[hmac_off : hmac_off + SC3_HMAC_SIZE]
    calc = hmac.new(mac_key, page1[16:hmac_off] + struct.pack("<I", 1), hashlib.sha1).digest()
    return hmac.compare_digest(calc, expected)


def verify_sqlcipher4_key(key_bytes: bytes, page1: bytes, is_derived_enc_key: bool = True) -> bool:
    """Verify a SQLCipher 4 key against page 1.

    In WeChat 4.x (WCDB), memory typically holds the 32-byte *already-derived*
    encryption key (used with ``PRAGMA key = "x'<64hex><32salt>'"``). We also
    support raw passphrase keys when ``is_derived_enc_key=False``.
    """
    if len(key_bytes) != 32 or len(page1) < PAGE_SIZE or is_plain_sqlite(page1):
        return False
    salt = page1[:16]
    if is_derived_enc_key:
        mac_key = _derive_sc4_mac_from_raw_enc(key_bytes, salt)
    else:
        _enc_key, mac_key = _derive_sc4_keys_from_passphrase(key_bytes, salt)
    hmac_off = PAGE_SIZE - SC4_RESERVE + SC4_IV_SIZE
    expected = page1[hmac_off : hmac_off + SC4_HMAC_SIZE]
    calc = hmac.new(mac_key, page1[16:hmac_off] + struct.pack("<I", 1), hashlib.sha512).digest()
    return hmac.compare_digest(calc, expected)


def _decrypt_page_sc3(page: bytes, page_no: int, enc_key: bytes, mac_key: bytes) -> Optional[bytes]:
    if len(page) != PAGE_SIZE:
        return None
    start = 16 if page_no == 1 else 0
    iv_off = PAGE_SIZE - SC3_RESERVE
    hmac_off = iv_off + SC3_IV_SIZE
    expected = page[hmac_off : hmac_off + SC3_HMAC_SIZE]
    calc = hmac.new(mac_key, page[start:hmac_off] + struct.pack("<I", page_no), hashlib.sha1).digest()
    if not hmac.compare_digest(calc, expected):
        return None
    iv = page[iv_off : iv_off + SC3_IV_SIZE]
    cipher = AES.new(enc_key, AES.MODE_CBC, iv)
    plain = cipher.decrypt(page[start:iv_off])
    if page_no == 1:
        return SQLITE_HEADER + plain + (b"\x00" * SC3_RESERVE)
    return plain + (b"\x00" * SC3_RESERVE)


def _decrypt_page_sc4(page: bytes, page_no: int, enc_key: bytes, mac_key: bytes) -> Optional[bytes]:
    if len(page) != PAGE_SIZE:
        return None
    start = 16 if page_no == 1 else 0
    iv_off = PAGE_SIZE - SC4_RESERVE
    hmac_off = iv_off + SC4_IV_SIZE
    expected = page[hmac_off : hmac_off + SC4_HMAC_SIZE]
    calc = hmac.new(mac_key, page[start:hmac_off] + struct.pack("<I", page_no), hashlib.sha512).digest()
    if not hmac.compare_digest(calc, expected):
        return None
    iv = page[iv_off : iv_off + SC4_IV_SIZE]
    cipher = AES.new(enc_key, AES.MODE_CBC, iv)
    plain = cipher.decrypt(page[start:iv_off])
    if page_no == 1:
        return SQLITE_HEADER + plain + (b"\x00" * SC4_RESERVE)
    return plain + (b"\x00" * SC4_RESERVE)


def _read_wal_committed_frames(wal_path: Path) -> tuple[dict[int, bytes], int]:
    """Read committed WAL frames (latest per page_no) and committed db_size in pages."""
    if not wal_path.is_file():
        return {}, 0
    try:
        wal_data = wal_path.read_bytes()
    except OSError:
        return {}, 0
    if len(wal_data) < 32 + 24 + PAGE_SIZE:
        return {}, 0
    magic, _fmt, pg_sz, _ckpt, salt1, salt2 = struct.unpack_from(">IIIIII", wal_data, 0)
    if magic not in (0x377F0682, 0x377F0683) or pg_sz != PAGE_SIZE:
        return {}, 0

    frame_sz = 24 + PAGE_SIZE
    committed: dict[int, bytes] = {}
    pending: dict[int, bytes] = {}
    committed_db_pages = 0

    off = 32
    total = len(wal_data)
    while off + frame_sz <= total:
        pno, db_sz, fs1, fs2 = struct.unpack_from(">IIII", wal_data, off)
        if fs1 != salt1 or fs2 != salt2 or pno == 0:
            break
        frame_page = wal_data[off + 24 : off + frame_sz]
        pending[pno] = frame_page
        if db_sz > 0:
            committed.update(pending)
            pending.clear()
            committed_db_pages = db_sz
        off += frame_sz

    return committed, committed_db_pages


def decrypt_sqlcipher_db(
    src_path: Path,
    dst_path: Path,
    key_bytes: bytes,
    version: int = 3,
    is_derived_enc_key: bool = False,
    merge_wal: bool = True,
) -> dict:
    """Decrypt a SQLCipher 3 (WeChat 3.x) or SQLCipher 4 (WeChat 4.x) database with WAL merge.

    Reads source files in read-only mode and atomically replaces ``dst_path``.
    """
    src_path = Path(src_path)
    dst_path = Path(dst_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"数据库不存在：{src_path}")

    raw_size = src_path.stat().st_size
    if raw_size < PAGE_SIZE:
        raise ValueError(f"数据库文件过小：{src_path}")

    with open(src_path, "rb") as f:
        page1 = f.read(PAGE_SIZE)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst_path.with_suffix(dst_path.suffix + ".tmp")

    if is_plain_sqlite(page1):
        shutil.copy2(src_path, tmp_path)
        os.replace(tmp_path, dst_path)
        return {"pages": raw_size // PAGE_SIZE, "wal_pages": 0, "copied_plain": True}

    salt = page1[:16]
    if version == 4:
        if is_derived_enc_key:
            enc_key = key_bytes
            mac_key = _derive_sc4_mac_from_raw_enc(enc_key, salt)
        else:
            enc_key, mac_key = _derive_sc4_keys_from_passphrase(key_bytes, salt)
        decrypt_fn = _decrypt_page_sc4
    else:
        enc_key, mac_key = _derive_sc3_keys(key_bytes, salt)
        decrypt_fn = _decrypt_page_sc3

    # Quick page-1 verification before full pass
    plain1 = decrypt_fn(page1, 1, enc_key, mac_key)
    if plain1 is None:
        raise ValueError(f"密钥校验失败（HMAC 不匹配）：{src_path.name}")

    # Load WAL frames if present
    wal_frames: dict[int, bytes] = {}
    wal_db_pages = 0
    if merge_wal:
        wal_path = Path(str(src_path) + "-wal")
        wal_frames, wal_db_pages = _read_wal_committed_frames(wal_path)

    total_pages = raw_size // PAGE_SIZE
    zero_page = b"\x00" * PAGE_SIZE

    # Determine actual page 1 (prefer committed WAL page 1 if valid) so we know real SQLite db_size
    effective_p1 = plain1
    if 1 in wal_frames:
        cand1 = decrypt_fn(wal_frames[1], 1, enc_key, mac_key)
        if cand1 is not None:
            effective_p1 = cand1
    header_db_pages = struct.unpack_from(">I", effective_p1, 28)[0] if len(effective_p1) >= 32 else 0
    if header_db_pages > 0:
        final_pages = max(header_db_pages, wal_db_pages)
    else:
        final_pages = max(total_pages, wal_db_pages)
    wal_applied = 0

    try:
        with open(src_path, "rb") as fin, open(tmp_path, "wb") as fout:
            for pno in range(1, final_pages + 1):
                base_page = fin.read(PAGE_SIZE) if pno <= total_pages else b""
                out_page: Optional[bytes] = None

                if pno in wal_frames:
                    if pno == 1 and effective_p1 is not plain1:
                        out_page = effective_p1
                        wal_applied += 1
                    else:
                        cand = decrypt_fn(wal_frames[pno], pno, enc_key, mac_key)
                        if cand is not None:
                            out_page = cand
                            wal_applied += 1

                if out_page is None:
                    if pno == 1:
                        out_page = plain1
                    elif len(base_page) == PAGE_SIZE:
                        if base_page == zero_page:
                            # WeChat pre-allocates MSG*.db with all-zero unwritten pages
                            out_page = zero_page
                        else:
                            out_page = decrypt_fn(base_page, pno, enc_key, mac_key)
                            if out_page is None:
                                raise ValueError(f"{src_path.name} 第 {pno} 页解密失败")
                    else:
                        out_page = zero_page

                # Ensure SQLite header on page 1 marks standard journal mode (not WAL-only lock)
                if pno == 1 and len(out_page) == PAGE_SIZE:
                    ba = bytearray(out_page)
                    ba[18] = 1
                    ba[19] = 1
                    out_page = bytes(ba)

                fout.write(out_page)

        # Quick SQLite integrity sanity check
        conn = sqlite3.connect(str(tmp_path))
        try:
            conn.execute("SELECT name FROM sqlite_master LIMIT 1").fetchall()
        finally:
            conn.close()

        os.replace(tmp_path, dst_path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise

    return {"pages": final_pages, "wal_pages": wal_applied, "copied_plain": False}


# ----------------------------------------------------------------------
# Memory Key Extraction (WeChat 3.x & WeChat 4.x)
# ----------------------------------------------------------------------


def _rpm(kernel32, handle, addr: int, size: int) -> Optional[bytes]:
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    if kernel32.ReadProcessMemory(handle, ctypes.c_void_p(addr), buf, size, ctypes.byref(n)):
        return buf.raw[: n.value]
    return None


def extract_wechat3_key(
    account_dir: Path,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> str:
    """Extract the 32-byte (64-hex) SQLCipher 3 raw key from running ``WeChat.exe``.

    Uses a version-independent ``{ptr, len=32}`` pointer scan inside ``WeChatWin.dll``'s
    writable data sections, verified cryptographically against ``Msg/MicroMsg.db`` page 1.
    """
    if os.name != "nt":
        raise RuntimeError("自动提取微信密钥仅支持 Windows 平台。")

    micro_db = Path(account_dir) / "Msg" / "MicroMsg.db"
    if not micro_db.is_file():
        raise FileNotFoundError(f"未找到微信数据库：{micro_db}")
    page1 = micro_db.read_bytes()[:PAGE_SIZE]
    if is_plain_sqlite(page1):
        return ""

    pids = _list_pids_by_name("WeChat.exe")
    if not pids:
        raise RuntimeError("未检测到正在运行的 WeChat.exe，请先打开并登录微信电脑版（3.x）。")

    kernel32, psapi = _win32_apis()
    wxid = Path(account_dir).name.encode("ascii", errors="ignore")

    for pid in pids:
        if progress_cb:
            progress_cb(f"正在扫描 WeChat.exe (PID {pid}) 内存提取数据库密钥...")
        h = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
        if not h:
            continue
        try:
            mods = (wt.HMODULE * 1024)()
            needed = wt.DWORD(0)
            if not psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(needed), 0x03):
                continue
            count = needed.value // ctypes.sizeof(wt.HMODULE)
            dll_base = dll_size = 0
            for i in range(count):
                name_buf = ctypes.create_unicode_buffer(260)
                psapi.GetModuleBaseNameW(h, mods[i], name_buf, 260)
                if name_buf.value.lower() == "wechatwin.dll":
                    mi = _MODULEINFO()
                    if psapi.GetModuleInformation(h, mods[i], ctypes.byref(mi), ctypes.sizeof(mi)):
                        dll_base = int(mi.lpBaseOfDll)
                        dll_size = int(mi.SizeOfImage)
                    break
            if not dll_base or not dll_size:
                continue

            # Collect writable regions of WeChatWin.dll (typically ~2-4 MB)
            addr = dll_base
            end = dll_base + dll_size
            mbi = _MEMORY_BASIC_INFORMATION()
            writable_chunks: list[tuple[int, bytes]] = []
            while addr < end:
                if kernel32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)) == 0:
                    break
                rbase = int(mbi.BaseAddress) if mbi.BaseAddress is not None else 0
                rsize = int(mbi.RegionSize)
                if rsize == 0:
                    break
                if mbi.State == MEM_COMMIT and mbi.Protect in WRITABLE_PROTECTS and rsize < 64 * 1024 * 1024:
                    chunk = _rpm(kernel32, h, rbase, rsize)
                    if chunk:
                        writable_chunks.append((rbase, chunk))
                nxt = rbase + rsize
                if nxt <= addr:
                    break
                addr = nxt

            seen_ptrs: set[int] = set()
            seen_keys: set[bytes] = set()

            def _check_ptr(ptr: int) -> Optional[str]:
                if ptr in seen_ptrs or ptr < 0x10000 or ptr > 0x7FFFFFFFFFFF:
                    return None
                seen_ptrs.add(ptr)
                raw = _rpm(kernel32, h, ptr, 32)
                if not raw or len(raw) != 32 or raw in seen_keys:
                    return None
                if raw.count(0) > 6:
                    return None
                seen_keys.add(raw)
                if verify_sqlcipher3_key(raw, page1):
                    return raw.hex()
                return None

            # Pass 1: fast pointer scan around wxid / PUBLIC KEY anchors if present
            for _rbase, chunk in writable_chunks:
                for pat in (wxid, b"-----BEGIN PUBLIC KEY-----"):
                    if not pat:
                        continue
                    pos = 0
                    while True:
                        idx = chunk.find(pat, pos)
                        if idx == -1:
                            break
                        lo = max(0, (idx - 4096) & ~7)
                        hi = min(len(chunk) - 8, idx + 4096)
                        for off in range(lo, hi, 8):
                            hit = _check_ptr(struct.unpack_from("<Q", chunk, off)[0])
                            if hit:
                                return hit
                        pos = idx + 1

            # Pass 2: universal {ptr (8B), len == 32 (4B)} struct scan across WeChatWin.dll writable data
            for _rbase, chunk in writable_chunks:
                limit = len(chunk) - 16
                for off in range(0, limit, 8):
                    if struct.unpack_from("<I", chunk, off + 8)[0] == 32:
                        hit = _check_ptr(struct.unpack_from("<Q", chunk, off)[0])
                        if hit:
                            return hit

            # Pass 3: 32-bit WeChat fallback {ptr (4B), len == 32 (4B)}
            for _rbase, chunk in writable_chunks:
                limit = len(chunk) - 8
                for off in range(0, limit, 4):
                    if struct.unpack_from("<I", chunk, off + 4)[0] == 32:
                        ptr = struct.unpack_from("<I", chunk, off)[0]
                        if 0x10000 < ptr < 0x7FFFFFFF:
                            hit = _check_ptr(ptr)
                            if hit:
                                return hit
        finally:
            kernel32.CloseHandle(h)

    raise RuntimeError(
        "未能从当前运行的 WeChat.exe 中匹配到该账号的数据库密钥（请确认微信已登录该账号，或右键以管理员身份运行 ChatSpool，也可手动输入 64 位 hex 密钥）。"
    )


def extract_wechat4_keys(
    account_dir: Path,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> dict[str, str]:
    """Extract per-database SQLCipher 4 raw keys from running ``Weixin.exe`` memory.

    WeChat 4.x (WCDB) caches SQLCipher raw key specs ``x'<64-hex-enc-key><32-hex-salt>'``
    in process memory for opened databases. Returns ``{salt_hex: enc_key_hex}``.
    """
    if os.name != "nt":
        raise RuntimeError("自动提取微信 4.x 密钥仅支持 Windows 平台。")

    db_storage = Path(account_dir) / "db_storage"
    if not db_storage.is_dir():
        raise FileNotFoundError(f"未找到微信 4.x db_storage 目录：{db_storage}")

    # Collect target DB salts & page 1 buffers
    target_salts: dict[str, tuple[Path, bytes]] = {}
    for db_file in db_storage.rglob("*.db"):
        try:
            if db_file.stat().st_size < PAGE_SIZE:
                continue
            p1 = db_file.read_bytes()[:PAGE_SIZE]
            if not is_plain_sqlite(p1):
                target_salts[p1[:16].hex().lower()] = (db_file, p1)
        except OSError:
            continue

    if not target_salts:
        return {}

    pids = _list_pids_by_name("Weixin.exe")
    if not pids:
        raise RuntimeError(
            "未检测到正在运行的 Weixin.exe，请先打开并登录微信 4.x 电脑版，或手动导入密钥（支持 64 位 hex 或 WeFlow keys.json）。"
        )

    kernel32, _psapi = _win32_apis()
    pat = re.compile(rb"x'([0-9a-fA-F]{64})([0-9a-fA-F]{32})'")
    found: dict[str, str] = {}

    for pid in pids:
        if progress_cb:
            progress_cb(f"正在扫描 Weixin.exe (PID {pid}) 内存提取微信 4.x SQLCipher 4 密钥...")
        h = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
        if not h:
            continue
        try:
            addr = 0
            max_addr = 0x7FFFFFFFFFFF if ctypes.sizeof(ctypes.c_void_p) == 8 else 0x7FFFFFFF
            mbi = _MEMORY_BASIC_INFORMATION()
            while addr < max_addr:
                if kernel32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)) == 0:
                    break
                rbase = int(mbi.BaseAddress) if mbi.BaseAddress is not None else 0
                rsize = int(mbi.RegionSize)
                if rsize == 0:
                    break
                if mbi.State == MEM_COMMIT and mbi.Protect in READABLE_PROTECTS and 0 < rsize < 256 * 1024 * 1024:
                    # Read in 4MB slices with small overlap so patterns across boundaries aren't missed
                    step = 4 * 1024 * 1024
                    off = 0
                    while off < rsize:
                        sz = min(step + 128, rsize - off)
                        chunk = _rpm(kernel32, h, rbase + off, sz)
                        if chunk:
                            for m in pat.finditer(chunk):
                                key_hex = m.group(1).decode("ascii").lower()
                                salt_hex = m.group(2).decode("ascii").lower()
                                if salt_hex in target_salts and salt_hex not in found:
                                    _p, p1 = target_salts[salt_hex]
                                    if verify_sqlcipher4_key(bytes.fromhex(key_hex), p1, is_derived_enc_key=True):
                                        found[salt_hex] = key_hex
                        off += step
                    if len(found) >= len(target_salts):
                        break
                nxt = rbase + rsize
                if nxt <= addr:
                    break
                addr = nxt
        finally:
            kernel32.CloseHandle(h)
        if found:
            break

    if not found:
        raise RuntimeError(
            "未能从 Weixin.exe 内存中提取到 SQLCipher 4 密钥（请确保微信 4.x 已登录且已打开聊天窗口，或手动导入 WeFlow keys.json / 64 位 hex 密钥）。"
        )
    return found


def parse_manual_key_input(raw_input: str) -> dict[str, str]:
    """Parse user-supplied key input: 64-hex raw key, ``x'<96hex>'``, or WeFlow keys.json."""
    text = (raw_input or "").strip()
    if not text:
        return {}
    # JSON map (e.g. WeFlow / wechat-decrypt keys.json: {"db_rel_path": {"enc_key": ...}} or {"salt": "key"})
    if text.startswith("{"):
        obj = json.loads(text)
        out: dict[str, str] = {}
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and re.fullmatch(r"[0-9a-fA-F]{64}", v.strip()):
                    out[k.strip().lower()] = v.strip().lower()
                elif isinstance(v, dict):
                    ek = str(v.get("enc_key") or v.get("key") or "").strip()
                    sl = str(v.get("salt") or "").strip().lower()
                    if re.fullmatch(r"[0-9a-fA-F]{64}", ek):
                        if sl:
                            out[sl] = ek.lower()
                        out[k.strip().lower()] = ek.lower()
        return out
    m = re.fullmatch(r"x?'?([0-9a-fA-F]{64})([0-9a-fA-F]{32})'?", text)
    if m:
        return {m.group(2).lower(): m.group(1).lower(), "_default": m.group(1).lower()}
    if re.fullmatch(r"[0-9a-fA-F]{64}", text):
        return {"_default": text.lower()}
    raise ValueError("密钥格式无效：请填写 64 位十六进制密钥、x'<96位hex>' 或 JSON 密钥映射。")


# ----------------------------------------------------------------------
# Batch Decryption for a WeChat Account (3.x & 4.x)
# ----------------------------------------------------------------------


def decrypt_wechat_account(
    account_dir: Path,
    output_dir: Path,
    version: int,
    key_map: dict[str, str],
    progress_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    """Decrypt core WeChat databases (contacts, sessions, messages) into ``output_dir``."""
    account_dir = Path(account_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    decrypted = 0
    wal_merged_dbs = 0
    wal_merged_pages = 0
    failed = 0
    errors: list[str] = []

    if version == 3:
        raw_hex = key_map.get("_default") or next(iter(key_map.values()), "")
        if not raw_hex:
            raise RuntimeError("缺少微信 3.x 数据库密钥。")
        raw_key = bytes.fromhex(raw_hex)

        msg_dir = account_dir / "Msg"
        targets: list[tuple[Path, Path]] = []
        for core_name in ("MicroMsg.db", "OpenIMContact.db", "OpenIMMsg.db", "PublicMsg.db", "HardLinkImage.db", "HardLinkFile.db", "HardLinkVideo.db"):
            src = msg_dir / core_name
            if src.is_file() and src.stat().st_size >= PAGE_SIZE:
                targets.append((src, output_dir / core_name))
        multi_dir = msg_dir / "Multi"
        if multi_dir.is_dir():
            for src in sorted(multi_dir.glob("MSG*.db")):
                if re.fullmatch(r"MSG\d+\.db", src.name, re.I) and src.stat().st_size >= PAGE_SIZE:
                    targets.append((src, output_dir / "Multi" / src.name))

        total = len(targets)
        for idx, (src, dst) in enumerate(targets, 1):
            if progress_cb:
                progress_cb(f"[{idx}/{total}] 正在解密 {src.name}（含 WAL 实时合并）...")
            try:
                res = decrypt_sqlcipher_db(src, dst, raw_key, version=3, is_derived_enc_key=False, merge_wal=True)
                decrypted += 1
                if res["wal_pages"] > 0:
                    wal_merged_dbs += 1
                    wal_merged_pages += res["wal_pages"]
            except Exception as exc:
                failed += 1
                errors.append(f"{src.name}: {exc}")
                logger.warning("Failed to decrypt WeChat 3.x DB %s: %s", src.name, exc)
    else:
        db_storage = account_dir / "db_storage"
        targets4: list[tuple[Path, Path]] = []
        for rel in (
            Path("session") / "session.db",
            Path("contact") / "contact.db",
            Path("head_image") / "head_image.db",
            Path("hardlink") / "hardlink.db",
        ):
            src = db_storage / rel
            if src.is_file() and src.stat().st_size >= PAGE_SIZE:
                targets4.append((src, output_dir / rel))
        msg_dir4 = db_storage / "message"
        if msg_dir4.is_dir():
            for src in sorted(msg_dir4.glob("message_*.db")):
                if re.fullmatch(r"message_\d+\.db", src.name, re.I) and src.stat().st_size >= PAGE_SIZE:
                    targets4.append((src, output_dir / "message" / src.name))
            res_db = msg_dir4 / "message_resource.db"
            if res_db.is_file() and res_db.stat().st_size >= PAGE_SIZE:
                targets4.append((res_db, output_dir / "message" / res_db.name))

        total = len(targets4)
        for idx, (src, dst) in enumerate(targets4, 1):
            rel_key = str(src.relative_to(db_storage)).replace("\\", "/").lower()
            p1 = src.read_bytes()[:PAGE_SIZE]
            salt_hex = p1[:16].hex().lower()
            key_hex = (
                key_map.get(salt_hex)
                or key_map.get(rel_key)
                or key_map.get(src.name.lower())
                or key_map.get("_default")
                or ""
            )
            if not key_hex:
                # Try every key in key_map against page 1
                for cand_hex in set(key_map.values()):
                    if len(cand_hex) != 64:
                        continue
                    kb = bytes.fromhex(cand_hex)
                    if verify_sqlcipher4_key(kb, p1, is_derived_enc_key=True):
                        key_hex = cand_hex
                        break
            if not key_hex:
                failed += 1
                errors.append(f"{src.name}: 未找到匹配密钥")
                continue

            if progress_cb:
                progress_cb(f"[{idx}/{total}] 正在解密 {src.name}（SQLCipher 4 + WAL）...")
            kb = bytes.fromhex(key_hex)
            is_derived = verify_sqlcipher4_key(kb, p1, is_derived_enc_key=True)
            if not is_derived and not verify_sqlcipher4_key(kb, p1, is_derived_enc_key=False):
                failed += 1
                errors.append(f"{src.name}: 密钥不匹配")
                continue
            try:
                res = decrypt_sqlcipher_db(src, dst, kb, version=4, is_derived_enc_key=is_derived, merge_wal=True)
                decrypted += 1
                if res["wal_pages"] > 0:
                    wal_merged_dbs += 1
                    wal_merged_pages += res["wal_pages"]
            except Exception as exc:
                failed += 1
                errors.append(f"{src.name}: {exc}")
                logger.warning("Failed to decrypt WeChat 4.x DB %s: %s", src.name, exc)

    if decrypted == 0:
        detail = "；".join(errors[:3]) if errors else "未找到可解密的数据库文件"
        raise RuntimeError(f"微信数据库解密失败：{detail}")

    return {
        "success": True,
        "version": version,
        "decrypted": decrypted,
        "failed": failed,
        "wal_merged_dbs": wal_merged_dbs,
        "wal_merged_pages": wal_merged_pages,
        "errors": errors[:10],
        "decrypted_dir": str(output_dir),
    }


# ----------------------------------------------------------------------
# Image .dat Decryption (Legacy XOR + WeChat 4.x V1/V2 AES-128-ECB + XOR)
# ----------------------------------------------------------------------


def detect_image_format(data: bytes) -> tuple[str, str]:
    """Return ``(ext, mimetype)`` for raw image bytes, or ``('.bin', 'application/octet-stream')``."""
    for sig, ext, mime in IMAGE_SIGNATURES:
        if data.startswith(sig):
            if sig == b"RIFF" and data[8:12] != b"WEBP":
                continue
            return ext, mime
    return ".bin", "application/octet-stream"


def _unpad_pkcs7(data: bytes) -> bytes:
    if not data:
        return data
    pad = data[-1]
    if 1 <= pad <= 16 and data[-pad:] == bytes([pad]) * pad:
        return data[:-pad]
    return data


def _guess_xor_key(data: bytes) -> Optional[int]:
    if len(data) < 4:
        return None
    for sig, _ext, _mime in IMAGE_SIGNATURES:
        if len(data) < len(sig):
            continue
        k = data[0] ^ sig[0]
        if all((data[i] ^ k) == sig[i] for i in range(min(3, len(sig)))):
            return k
    return None


def decrypt_wechat_dat_bytes(
    data: bytes,
    aes_key: Optional[bytes] = None,
    xor_key: Optional[int] = None,
) -> tuple[bytes, str, str]:
    """Decrypt a WeChat ``.dat`` image buffer (3.x XOR or 4.x V1/V2 AES+XOR).

    Returns ``(plain_bytes, ext, mimetype)``.
    """
    if not data:
        return b"", ".bin", "application/octet-stream"

    # Already plaintext image?
    ext, mime = detect_image_format(data)
    if ext != ".bin":
        return data, ext, mime

    # WeChat 4.x V1 / V2 structured .dat header (15 bytes):
    #   [0:6]  magic: 07 08 V 1 08 07  or  07 08 V 2 08 07
    #   [6:10] aes_size (uint32 LE)
    #   [10:14] xor_size (uint32 LE)
    #   [14]   reserved
    if len(data) > 15 and data[:6] in (DAT_V4_MAGIC_V1, DAT_V4_MAGIC_V2):
        aes_size, xor_size = struct.unpack_from("<II", data, 6)
        body = data[15:]
        if data[:6] == DAT_V4_MAGIC_V1:
            use_aes = b"cfcd208495d565ef"
        else:
            use_aes = aes_key
        if use_aes and len(use_aes) >= 16:
            aes_aligned = ((aes_size + 15) // 16) * 16 if aes_size > 0 else 0
            if aes_aligned <= len(body):
                cipher = AES.new(use_aes[:16], AES.MODE_ECB)
                dec_head = _unpad_pkcs7(cipher.decrypt(body[:aes_aligned])) if aes_aligned > 0 else b""
                mid_end = max(aes_aligned, len(body) - xor_size)
                mid_plain = body[aes_aligned:mid_end]
                tail_raw = body[mid_end:]
                xk = xor_key
                if xk is None and tail_raw:
                    # Deduce XOR byte from JPEG EOI (FF D9) or PNG IEND
                    if dec_head.startswith(b"\xff\xd8") and len(tail_raw) >= 2:
                        k1 = tail_raw[-2] ^ 0xFF
                        k2 = tail_raw[-1] ^ 0xD9
                        if k1 == k2:
                            xk = k1
                if xk is not None and tail_raw:
                    tail_plain = bytes(b ^ xk for b in tail_raw)
                else:
                    tail_plain = tail_raw
                plain = dec_head + mid_plain + tail_plain
                ext, mime = detect_image_format(plain)
                if ext != ".bin":
                    return plain, ext, mime

    # WeChat 3.x (and fallback) single-byte XOR decryption
    xk = xor_key if xor_key is not None else _guess_xor_key(data)
    if xk is not None:
        # Fast C-level byte translation table
        table = bytes(i ^ xk for i in range(256))
        plain = data.translate(table)
        ext, mime = detect_image_format(plain)
        return plain, ext, mime

    return data, ".bin", "application/octet-stream"


def decrypt_wechat_dat_file(
    path: Path,
    aes_key: Optional[bytes] = None,
    xor_key: Optional[int] = None,
) -> tuple[bytes, str, str]:
    return decrypt_wechat_dat_bytes(Path(path).read_bytes(), aes_key=aes_key, xor_key=xor_key)
