"""QQ (NTQQ) local account detection, 1024B header parsing, SQLCipher 4 + WAL decryption & key extraction.

Technical notes (NTQQ Windows):
  - Databases under ``Documents\\Tencent Files\\<qq>\\nt_qq\\nt_db\\`` (e.g. ``nt_msg.db``,
    ``profile_info.db``, ``group_info.db``) prepend a 1024-byte custom header starting with
    ``SQLite header 3\\x00`` and ``QQ_NT DB`` metadata (including the HMAC algorithm name).
  - Following the 1024-byte header is a standard SQLCipher 4 page stream (4096B pages):
      * ``cipher_page_size = 4096``
      * ``kdf_iter = 4000``
      * ``cipher_kdf_algorithm = PBKDF2_HMAC_SHA512``
      * ``cipher_hmac_algorithm = HMAC_SHA1`` (48B reserve: 16B IV + 20B HMAC-SHA1 + 12B pad)
        — or ``HMAC_SHA512`` (80B reserve) / ``HMAC_SHA256`` (48B reserve) auto-detected from header.
  - Also supports reading already-decrypted plain SQLite ``nt_msg.db`` directories directly,
    SQLite WAL incremental frame merging, and corrupted-page skipping.
  - Key extraction supports:
      1) Non-intrusive read-only memory scan of running ``QQ.exe`` processes
         (``extract_ntqq_keys_from_memory``)
      2) Manual 16-char passphrase or 64-char raw hex key input (cached locally after verification)
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import hmac
import logging
import os
import re
import shutil
import sqlite3
import struct
import subprocess
from pathlib import Path
from typing import Callable, Optional

from Cryptodome.Cipher import AES

logger = logging.getLogger("chatmcp.platforms.qq.decrypt")

NTQQ_HEADER_SIZE = 1024
PAGE_SIZE = 4096
SQLITE_HEADER = b"SQLite format 3\x00"
NTQQ_MAGIC = b"SQLite header 3\x00"
CREATE_NO_WINDOW = 0x08000000

# HMAC / KDF presets supported by NTQQ SQLCipher variants
_HMAC_CONFIGS = {
    "HMAC_SHA1": ("sha1", 20, 48),
    "HMAC_SHA256": ("sha256", 32, 48),
    "HMAC_SHA512": ("sha512", 64, 80),
}


# ----------------------------------------------------------------------
# Process, Install Path & Local Account Detection
# ----------------------------------------------------------------------


def _list_qq_pids() -> list[int]:
    if os.name != "nt":
        return []
    try:
        r = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq QQ.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            timeout=15,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    text = (r.stdout or b"").decode("mbcs", errors="replace")
    pids: list[int] = []
    for line in text.strip().splitlines():
        parts = [p.strip().strip('"') for p in line.split('","')]
        if len(parts) >= 2 and parts[0].lower() == "qq.exe":
            try:
                pids.append(int(parts[1]))
            except ValueError:
                pass
    return pids


def detect_qq_install() -> dict:
    """Locate installed NTQQ executable (QQ.exe) on Windows."""
    qq_exe: Optional[Path] = None
    cand_dirs: list[Path] = []

    if os.name == "nt":
        try:
            import winreg

            for root_key, sub in (
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Tencent\QQNT"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Tencent\QQNT"),
                (winreg.HKEY_CURRENT_USER, r"Software\Tencent\QQNT"),
            ):
                try:
                    with winreg.OpenKey(root_key, sub) as k:
                        val, _ = winreg.QueryValueEx(k, "Install")
                        if val:
                            cand_dirs.append(Path(str(val)))
                except OSError:
                    pass
        except ImportError:
            pass

        for base in (
            Path(r"C:\Program Files\Tencent\QQNT"),
            Path(r"C:\Program Files (x86)\Tencent\QQNT"),
            Path(r"D:\Program Files\Tencent\QQNT"),
            Path(r"D:\App\QQNT"),
        ):
            if base.is_dir():
                cand_dirs.append(base)

    for d in cand_dirs:
        exe = d / "QQ.exe"
        if exe.is_file():
            qq_exe = exe
            break

    pids = _list_qq_pids()
    return {
        "running": bool(pids),
        "pids": pids,
        "qq_exe": str(qq_exe) if qq_exe else "",
        "ntqq_installed": bool(qq_exe),
    }


def _read_qq_user_data_roots() -> list[Path]:
    home = Path.home()
    cands: list[Path] = [
        home / "Documents" / "Tencent Files",
        Path(r"D:\Documents\Tencent Files"),
    ]
    if os.name == "nt":
        try:
            import winreg

            for sub, val_name in (
                (r"Software\Tencent\QQNT", "DataDir"),
                (r"Software\Tencent\bugReport\QQ", "InstallDir"),
            ):
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
                        v, _ = winreg.QueryValueEx(k, val_name)
                        if v:
                            cands.append(Path(str(v)))
                except OSError:
                    pass
        except ImportError:
            pass

        # Read UserDataInfo.ini if present
        pub_doc = Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Documents" / "Tencent" / "QQ" / "UserDataInfo.ini"
        if pub_doc.is_file():
            try:
                txt = pub_doc.read_text(encoding="utf-8", errors="ignore")
                m = re.search(r"UserDataSavePath\s*=\s*(.+)", txt)
                if m:
                    p = Path(m.group(1).strip())
                    if p.is_dir():
                        cands.append(p)
            except OSError:
                pass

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


def parse_ntqq_header(db_path: Path) -> dict:
    """Inspect an NTQQ database file header (first 1024 bytes).

    Returns ``is_ntqq_header``, ``is_plain_sqlite``, ``hmac_algorithm``, ``version``,
    ``header_offset``, and ``salt_hex``.
    """
    db_path = Path(db_path)
    with open(db_path, "rb") as f:
        head = f.read(NTQQ_HEADER_SIZE + 32)

    if len(head) >= 16 and head[:16] == SQLITE_HEADER:
        return {
            "is_ntqq_header": False,
            "is_plain_sqlite": True,
            "hmac_algorithm": "",
            "version": "",
            "header_offset": 0,
            "salt_hex": "",
        }

    is_ntqq = len(head) >= NTQQ_HEADER_SIZE + 16 and (
        head[:16] == NTQQ_MAGIC or b"QQ_NT DB" in head[:64]
    )
    if is_ntqq:
        hdr = head[:NTQQ_HEADER_SIZE]
        hmac_algo = "HMAC_SHA1"
        for algo in ("HMAC_SHA512", "HMAC_SHA256", "HMAC_SHA1"):
            if algo.encode("ascii") in hdr:
                hmac_algo = algo
                break
        ver_m = re.search(rb"\b(\d+\.\d+\.\d+\.\d+)\b", hdr)
        ver = ver_m.group(1).decode("ascii") if ver_m else ""
        salt_hex = head[NTQQ_HEADER_SIZE : NTQQ_HEADER_SIZE + 16].hex()
        return {
            "is_ntqq_header": True,
            "is_plain_sqlite": False,
            "hmac_algorithm": hmac_algo,
            "version": ver,
            "header_offset": NTQQ_HEADER_SIZE,
            "salt_hex": salt_hex,
        }

    # Stripped SQLCipher file (no 1024B header, raw encrypted page 1)
    return {
        "is_ntqq_header": False,
        "is_plain_sqlite": False,
        "hmac_algorithm": "HMAC_SHA1",
        "version": "",
        "header_offset": 0,
        "salt_hex": head[:16].hex() if len(head) >= 16 else "",
    }


def normalize_qq_dir(raw_path: str) -> Optional[tuple[Path, Path, str]]:
    """Normalize a user-selected QQ path to ``(account_root, nt_db_dir, qq_uin)``.

    Accepts:
      - ``.../Tencent Files/<qq>`` (contains ``nt_qq/nt_db/nt_msg.db``)
      - ``.../Tencent Files/<qq>/nt_qq``
      - ``.../Tencent Files/<qq>/nt_qq/nt_db`` (or any folder directly containing ``nt_msg.db``)
      - Direct path to ``nt_msg.db``
    """
    p = Path((raw_path or "").strip().strip('"'))
    if not p.exists():
        return None
    if p.is_file():
        p = p.parent
    p = p.resolve()

    nt_db: Optional[Path] = None
    acc_root: Optional[Path] = None

    if (p / "nt_msg.db").is_file():
        nt_db = p
        if p.name.lower() == "nt_db" and p.parent.name.lower() == "nt_qq":
            acc_root = p.parent.parent
        elif p.name.lower() == "nt_db":
            acc_root = p.parent
        else:
            acc_root = p
    elif (p / "nt_db" / "nt_msg.db").is_file():
        nt_db = p / "nt_db"
        acc_root = p.parent if p.name.lower() == "nt_qq" else p
    elif (p / "nt_qq" / "nt_db" / "nt_msg.db").is_file():
        nt_db = p / "nt_qq" / "nt_db"
        acc_root = p

    if not nt_db or not acc_root:
        return None

    # Infer numeric QQ UIN from directory hierarchy
    uin = ""
    for cand in (acc_root.name, p.name, p.parent.name):
        if re.fullmatch(r"\d{5,13}", cand):
            uin = cand
            break
    if not uin:
        uin = acc_root.name
    return acc_root, nt_db, uin


def inspect_qq_account(acc_root: Path, nt_db: Path, uin: str) -> dict:
    msg_db = nt_db / "nt_msg.db"
    wal_db = nt_db / "nt_msg.db-wal"
    hdr = parse_ntqq_header(msg_db)

    core_files = [
        nt_db / name
        for name in ("nt_msg.db", "profile_info.db", "group_info.db", "files_in_chat.db", "rich_media.db")
    ]
    total_bytes = 0
    mtime = 0.0
    db_count = 0
    for f in core_files:
        if f.is_file():
            db_count += 1
            st = f.stat()
            total_bytes += st.st_size
            mtime = max(mtime, st.st_mtime)
        w = Path(str(f) + "-wal")
        if w.is_file():
            wst = w.stat()
            total_bytes += wst.st_size
            mtime = max(mtime, wst.st_mtime)

    return {
        "id": f"ntqq_{uin}",
        "uin": uin,
        "account_dir": str(acc_root),
        "nt_db_dir": str(nt_db),
        "nt_data_dir": str(acc_root / "nt_qq" / "nt_data") if (acc_root / "nt_qq" / "nt_data").is_dir() else str(acc_root),
        "is_plain": hdr["is_plain_sqlite"],
        "hmac_algorithm": hdr["hmac_algorithm"],
        "header_version": hdr["version"],
        "db_count": db_count,
        "size_mb": round(total_bytes / (1024 * 1024), 2),
        "wal_kb": round(wal_db.stat().st_size / 1024, 1) if wal_db.is_file() else 0.0,
        "mtime": mtime,
    }


def detect_qq_accounts() -> list[dict]:
    """Auto-detect local NTQQ account directories under ``Tencent Files``."""
    found: dict[str, dict] = {}
    skip_names = {"0", "all users", "nt_qq", "screenshot", "mobilefile"}

    for root in _read_qq_user_data_roots():
        try:
            children = list(root.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_dir() or child.name.lower() in skip_names:
                continue
            norm = normalize_qq_dir(str(child))
            if norm:
                acc_root, nt_db, uin = norm
                key = os.path.normcase(str(nt_db))
                if key not in found:
                    found[key] = inspect_qq_account(acc_root, nt_db, uin)

    accounts = list(found.values())
    accounts.sort(key=lambda x: (x["mtime"], x["size_mb"]), reverse=True)
    return accounts


# ----------------------------------------------------------------------
# SQLCipher 4 (NTQQ variant: kdf_iter=4000, PBKDF2-SHA512, HMAC-SHA1/256/512)
# ----------------------------------------------------------------------


def _derive_ntqq_keys(
    passphrase: bytes,
    salt: bytes,
    kdf_iter: int = 4000,
    kdf_algo: str = "sha512",
) -> tuple[bytes, bytes]:
    enc_key = hashlib.pbkdf2_hmac(kdf_algo, passphrase, salt, kdf_iter, dklen=32)
    mac_salt = bytes(b ^ 0x3A for b in salt)
    mac_key = hashlib.pbkdf2_hmac(kdf_algo, enc_key, mac_salt, 2, dklen=32)
    return enc_key, mac_key


def _decrypt_ntqq_page(
    page: bytes,
    page_no: int,
    enc_key: bytes,
    mac_key: bytes,
    hmac_algo: str,
    hmac_len: int,
    reserve: int,
) -> Optional[bytes]:
    if len(page) != PAGE_SIZE:
        return None
    start = 16 if page_no == 1 else 0
    iv_off = PAGE_SIZE - reserve
    hmac_off = iv_off + 16
    expected = page[hmac_off : hmac_off + hmac_len]
    calc = hmac.new(mac_key, page[start:hmac_off] + struct.pack("<I", page_no), hmac_algo).digest()
    if not hmac.compare_digest(calc, expected):
        return None
    iv = page[iv_off : iv_off + 16]
    cipher = AES.new(enc_key, AES.MODE_CBC, iv)
    plain = cipher.decrypt(page[start:iv_off])
    if page_no == 1:
        return SQLITE_HEADER + plain + (b"\x00" * reserve)
    return plain + (b"\x00" * reserve)


def _verify_raw_enc_key(
    enc_key: bytes,
    page1: bytes,
    hdr: dict,
) -> Optional[dict]:
    """Verify a raw 32-byte SQLCipher AES encryption key against page 1."""
    if len(enc_key) != 32 or len(page1) < PAGE_SIZE:
        return None
    salt = page1[:16]
    mac_salt = bytes(b ^ 0x3A for b in salt)
    preferred_hmac = hdr["hmac_algorithm"] if hdr["hmac_algorithm"] in _HMAC_CONFIGS else "HMAC_SHA1"
    hmac_order = [preferred_hmac] + [k for k in ("HMAC_SHA1", "HMAC_SHA512", "HMAC_SHA256") if k != preferred_hmac]
    for kdf_algo in ("sha512", "sha256", "sha1"):
        mac_key = hashlib.pbkdf2_hmac(kdf_algo, enc_key, mac_salt, 2, dklen=32)
        for hname in hmac_order:
            hmac_algo, hmac_len, reserve = _HMAC_CONFIGS[hname]
            plain1 = _decrypt_ntqq_page(page1, 1, enc_key, mac_key, hmac_algo, hmac_len, reserve)
            if plain1 is not None:
                return {
                    "plain": False,
                    "header_offset": hdr["header_offset"],
                    "kdf_iter": 0,
                    "kdf_algo": kdf_algo,
                    "hmac_name": hname,
                    "hmac_algo": hmac_algo,
                    "hmac_len": hmac_len,
                    "reserve": reserve,
                    "enc_key": enc_key,
                    "mac_key": mac_key,
                }
    return None


def verify_ntqq_key(
    passphrase: str | bytes,
    db_path: Path,
) -> Optional[dict]:
    """Verify an NTQQ key (16-char passphrase OR 64-char raw hex enc_key) against ``db_path`` page 1.

    Tries the HMAC algorithm declared in the 1024B header first, then common NTQQ/SQLCipher
    parameter combinations so different NTQQ releases work seamlessly.
    """
    hdr = parse_ntqq_header(db_path)
    if hdr["is_plain_sqlite"]:
        return {"plain": True}

    offset = hdr["header_offset"]
    with open(db_path, "rb") as f:
        f.seek(offset)
        page1 = f.read(PAGE_SIZE)
    if len(page1) < PAGE_SIZE:
        return None

    # Support raw 64-char hex enc_key (either "raw:<64hex>" or plain 64 hex chars)
    if isinstance(passphrase, str):
        raw_s = passphrase.strip()
        if raw_s.lower().startswith("raw:"):
            raw_s = raw_s[4:].strip()
        if re.fullmatch(r"[0-9a-fA-F]{64}", raw_s):
            matched = _verify_raw_enc_key(bytes.fromhex(raw_s), page1, hdr)
            if matched is not None:
                return matched

    key_bytes = passphrase.encode("utf-8") if isinstance(passphrase, str) else bytes(passphrase)
    if not key_bytes:
        return None
    salt = page1[:16]

    # Build ordered parameter candidates (most likely first)
    preferred_hmac = hdr["hmac_algorithm"] if hdr["hmac_algorithm"] in _HMAC_CONFIGS else "HMAC_SHA1"
    hmac_order = [preferred_hmac] + [k for k in ("HMAC_SHA1", "HMAC_SHA512", "HMAC_SHA256") if k != preferred_hmac]

    candidates: list[tuple[int, str, str]] = []
    for hname in hmac_order:
        candidates.append((4000, "sha512", hname))
    candidates.append((256000, "sha512", preferred_hmac))
    candidates.append((64000, "sha1", "HMAC_SHA1"))

    for kdf_iter, kdf_algo, hname in candidates:
        hmac_algo, hmac_len, reserve = _HMAC_CONFIGS[hname]
        enc_key, mac_key = _derive_ntqq_keys(key_bytes, salt, kdf_iter=kdf_iter, kdf_algo=kdf_algo)
        plain1 = _decrypt_ntqq_page(page1, 1, enc_key, mac_key, hmac_algo, hmac_len, reserve)
        if plain1 is not None:
            return {
                "plain": False,
                "header_offset": offset,
                "kdf_iter": kdf_iter,
                "kdf_algo": kdf_algo,
                "hmac_name": hname,
                "hmac_algo": hmac_algo,
                "hmac_len": hmac_len,
                "reserve": reserve,
                "enc_key": enc_key,
                "mac_key": mac_key,
            }
    return None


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
        pending[pno] = wal_data[off + 24 : off + frame_sz]
        if db_sz > 0:
            committed.update(pending)
            pending.clear()
            committed_db_pages = db_sz
        off += frame_sz

    return committed, committed_db_pages


def decrypt_ntqq_db(
    src_path: Path,
    dst_path: Path,
    passphrase: str | bytes = "",
    merge_wal: bool = True,
) -> dict:
    """Decrypt a single NTQQ SQLCipher database (stripping 1024B header + merging WAL)."""
    src_path = Path(src_path)
    dst_path = Path(dst_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"NTQQ 数据库不存在：{src_path}")

    hdr = parse_ntqq_header(src_path)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst_path.with_suffix(dst_path.suffix + ".tmp")

    if hdr["is_plain_sqlite"]:
        shutil.copy2(src_path, tmp_path)
        os.replace(tmp_path, dst_path)
        return {"pages": src_path.stat().st_size // PAGE_SIZE, "wal_pages": 0, "skipped_bad_pages": 0, "copied_plain": True}

    params = verify_ntqq_key(passphrase, src_path)
    if not params:
        raise ValueError(f"密钥校验失败（HMAC 不匹配）：{src_path.name}")

    offset = params["header_offset"]
    enc_key = params["enc_key"]
    mac_key = params["mac_key"]
    hmac_algo = params["hmac_algo"]
    hmac_len = params["hmac_len"]
    reserve = params["reserve"]

    payload_size = src_path.stat().st_size - offset
    if payload_size < PAGE_SIZE:
        raise ValueError(f"数据库内容过小：{src_path.name}")

    wal_frames: dict[int, bytes] = {}
    wal_db_pages = 0
    if merge_wal:
        wal_path = Path(str(src_path) + "-wal")
        wal_frames, wal_db_pages = _read_wal_committed_frames(wal_path)

    total_pages = payload_size // PAGE_SIZE
    final_pages = max(total_pages, wal_db_pages)
    zero_page = b"\x00" * PAGE_SIZE
    wal_applied = 0
    bad_pages = 0

    try:
        with open(src_path, "rb") as fin, open(tmp_path, "wb") as fout:
            fin.seek(offset)
            for pno in range(1, final_pages + 1):
                base_page = fin.read(PAGE_SIZE) if pno <= total_pages else b""
                out_page: Optional[bytes] = None

                if pno in wal_frames:
                    cand = _decrypt_ntqq_page(wal_frames[pno], pno, enc_key, mac_key, hmac_algo, hmac_len, reserve)
                    if cand is not None:
                        out_page = cand
                        wal_applied += 1

                if out_page is None:
                    if len(base_page) == PAGE_SIZE:
                        if base_page == zero_page:
                            out_page = zero_page
                        else:
                            out_page = _decrypt_ntqq_page(base_page, pno, enc_key, mac_key, hmac_algo, hmac_len, reserve)
                            if out_page is None:
                                if pno == 1:
                                    raise ValueError(f"{src_path.name} 第 1 页解密失败")
                                bad_pages += 1
                                out_page = zero_page
                    else:
                        out_page = zero_page

                if pno == 1 and len(out_page) == PAGE_SIZE:
                    ba = bytearray(out_page)
                    ba[18] = 1
                    ba[19] = 1
                    out_page = bytes(ba)

                fout.write(out_page)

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

    return {
        "pages": final_pages,
        "wal_pages": wal_applied,
        "skipped_bad_pages": bad_pages,
        "copied_plain": False,
        "hmac_algorithm": params["hmac_name"],
        "kdf_iter": params["kdf_iter"],
    }


def decrypt_qq_account(
    nt_db_dir: Path,
    output_dir: Path,
    passphrase: str = "",
    per_db_keys: Optional[dict[str, str]] = None,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    """Decrypt core NTQQ databases (``nt_msg.db``, ``profile_info.db``, ``group_info.db``, etc.)."""
    nt_db_dir = Path(nt_db_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    db_key_map = dict(per_db_keys or {})

    core_names = (
        "nt_msg.db",
        "profile_info.db",
        "group_info.db",
        "files_in_chat.db",
        "rich_media.db",
    )
    targets = [nt_db_dir / name for name in core_names if (nt_db_dir / name).is_file() and (nt_db_dir / name).stat().st_size >= PAGE_SIZE]
    if not targets:
        raise FileNotFoundError(f"未在 {nt_db_dir} 找到 nt_msg.db 等核心数据库。")

    # Validate key availability for nt_msg.db first if encrypted
    msg_db = nt_db_dir / "nt_msg.db"
    if msg_db.is_file():
        hdr = parse_ntqq_header(msg_db)
        msg_key = db_key_map.get("nt_msg.db") or passphrase.strip()
        if not hdr["is_plain_sqlite"] and not msg_key:
            raise RuntimeError(
                "NTQQ 数据库已使用 SQLCipher 4 加密，请保持 QQ 登录并点击【自动提取密钥】，或点击【密钥设置】粘贴 16 位密钥。"
            )

    decrypted = 0
    failed = 0
    wal_merged_dbs = 0
    wal_merged_pages = 0
    errors: list[str] = []

    for idx, src in enumerate(targets, 1):
        if progress_cb:
            progress_cb(f"[{idx}/{len(targets)}] 正在解密 {src.name}（去 1024B 头 + SQLCipher 4 + WAL）...")
        use_key = passphrase.strip() or db_key_map.get(src.name, "")
        try:
            res = decrypt_ntqq_db(src, output_dir / src.name, passphrase=use_key, merge_wal=True)
            decrypted += 1
            if res["wal_pages"] > 0:
                wal_merged_dbs += 1
                wal_merged_pages += res["wal_pages"]
        except Exception as exc:
            # If passphrase didn't match but we have a per-DB raw key, retry with raw key
            alt_key = db_key_map.get(src.name, "")
            if alt_key and alt_key != use_key:
                try:
                    res = decrypt_ntqq_db(src, output_dir / src.name, passphrase=alt_key, merge_wal=True)
                    decrypted += 1
                    if res["wal_pages"] > 0:
                        wal_merged_dbs += 1
                        wal_merged_pages += res["wal_pages"]
                    continue
                except Exception:
                    pass
            failed += 1
            errors.append(f"{src.name}: {exc}")
            logger.warning("Failed to decrypt NTQQ DB %s: %s", src.name, exc)

    if decrypted == 0 or not (output_dir / "nt_msg.db").is_file():
        detail = "；".join(errors[:3]) if errors else "nt_msg.db 解密失败"
        raise RuntimeError(f"QQ 数据库解密失败：{detail}")

    return {
        "success": True,
        "decrypted": decrypted,
        "failed": failed,
        "wal_merged_dbs": wal_merged_dbs,
        "wal_merged_pages": wal_merged_pages,
        "errors": errors[:10],
        "decrypted_dir": str(output_dir),
    }


def extract_ntqq_keys_from_memory(
    nt_db_dir: Path,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> dict[str, str]:
    """Read-only scan of running ``QQ.exe`` processes for SQLCipher 4 ``key_spec`` raw keys.

    Matches ``x'<64-hex enc_key><32-hex salt>'`` (and nearby raw salt pointers) directly
    in live NTQQ process memory and verifies every candidate against each DB's Page 1 HMAC.
    Read-only and non-intrusive; takes ~1 second when QQ is already logged in.
    """
    if os.name != "nt":
        return {}
    pids = _list_qq_pids()
    if not pids:
        return {}

    nt_db_dir = Path(nt_db_dir)
    core_names = (
        "nt_msg.db",
        "profile_info.db",
        "group_info.db",
        "files_in_chat.db",
        "rich_media.db",
    )
    targets: dict[str, tuple[bytes, bytes, dict, bytes]] = {}
    for name in core_names:
        p = nt_db_dir / name
        if not p.is_file() or p.stat().st_size < PAGE_SIZE:
            continue
        hdr = parse_ntqq_header(p)
        if hdr["is_plain_sqlite"] or not hdr["salt_hex"]:
            continue
        with open(p, "rb") as f:
            f.seek(hdr["header_offset"])
            p1 = f.read(PAGE_SIZE)
        if len(p1) < PAGE_SIZE:
            continue
        targets[name] = (
            bytes.fromhex(hdr["salt_hex"]),
            hdr["salt_hex"].lower().encode("ascii"),
            hdr,
            p1,
        )

    if not targets:
        return {}

    if progress_cb:
        progress_cb(f"正在从运行中的 QQ 进程只读扫描 {len(targets)} 个数据库密钥（无需重启 QQ）...")

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    PROCESS_QUERY_INFORMATION = 0x0400
    PROCESS_VM_READ = 0x0010
    MEM_COMMIT = 0x1000
    PAGE_GUARD = 0x100
    PAGE_NOACCESS = 0x01
    READABLE_MASK = 0x02 | 0x04 | 0x20 | 0x40  # R, RW, RX, RWX

    class MBI(ctypes.Structure):
        _fields_ = [
            ("BaseAddress", ctypes.c_void_p),
            ("AllocationBase", ctypes.c_void_p),
            ("AllocationProtect", wt.DWORD),
            ("__align1", wt.DWORD),
            ("RegionSize", ctypes.c_size_t),
            ("State", wt.DWORD),
            ("Protect", wt.DWORD),
            ("Type", wt.DWORD),
            ("__align2", wt.DWORD),
        ]

    kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel32.OpenProcess.restype = wt.HANDLE
    kernel32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
    kernel32.VirtualQueryEx.restype = ctypes.c_size_t
    kernel32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    kernel32.ReadProcessMemory.restype = wt.BOOL
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    kernel32.CloseHandle.restype = wt.BOOL

    found: dict[str, str] = {}
    remaining = set(targets.keys())

    for pid in pids:
        if not remaining:
            break
        h = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
        if not h:
            continue
        addr = 0x10000
        mbi = MBI()
        try:
            while addr < 0x7FFFFFFFFFFF and remaining:
                if not kernel32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
                    break
                rsize = mbi.RegionSize
                if rsize <= 0:
                    break
                next_addr = (mbi.BaseAddress or 0) + rsize
                if (
                    mbi.State == MEM_COMMIT
                    and not (mbi.Protect & (PAGE_GUARD | PAGE_NOACCESS))
                    and (mbi.Protect & READABLE_MASK)
                    and rsize <= 64 * 1024 * 1024
                ):
                    buf = (ctypes.c_char * rsize)()
                    nr = ctypes.c_size_t(0)
                    if kernel32.ReadProcessMemory(h, ctypes.c_void_p(mbi.BaseAddress), buf, rsize, ctypes.byref(nr)) and nr.value > 0:
                        mem = bytes(buf[:nr.value])
                        for dname in list(remaining):
                            raw_salt, hex_salt, hdr, p1 = targets[dname]
                            # 1. Fast path: SQLCipher key_spec "x'<64hex><32hex_salt>'"
                            pos = 0
                            matched_hex = ""
                            while True:
                                idx = mem.find(hex_salt, pos)
                                if idx < 0:
                                    break
                                if idx >= 64:
                                    cand_hex = mem[idx - 64 : idx].decode("ascii", errors="ignore")
                                    if re.fullmatch(r"[0-9a-fA-F]{64}", cand_hex):
                                        if _verify_raw_enc_key(bytes.fromhex(cand_hex), p1, hdr) is not None:
                                            matched_hex = cand_hex.lower()
                                            break
                                pos = idx + 32
                            # 2. Secondary path: raw 16B salt in sqlcipher_cipher_ctx -> nearby pointer to 32B enc_key
                            if not matched_hex:
                                ridx = mem.find(raw_salt)
                                if ridx >= 0:
                                    win = mem[max(0, ridx - 256) : min(len(mem), ridx + 256)]
                                    for off in range(0, len(win) - 8, 8):
                                        ptr = struct.unpack_from("<Q", win, off)[0]
                                        if 0x10000000 < ptr < 0x7FFFFFFFFFFF:
                                            pb = (ctypes.c_char * 32)()
                                            pnr = ctypes.c_size_t(0)
                                            if (
                                                kernel32.ReadProcessMemory(h, ctypes.c_void_p(ptr), pb, 32, ctypes.byref(pnr))
                                                and pnr.value == 32
                                            ):
                                                ek = bytes(pb[:32])
                                                if _verify_raw_enc_key(ek, p1, hdr) is not None:
                                                    matched_hex = ek.hex()
                                                    break
                            if matched_hex:
                                found[dname] = matched_hex
                                remaining.discard(dname)
                addr = next_addr
        finally:
            kernel32.CloseHandle(h)

    if found and progress_cb:
        progress_cb(f"已直接从运行中的 QQ 内存捕获 {len(found)}/{len(targets)} 个数据库密钥（无需重启 QQ）")
    return found
