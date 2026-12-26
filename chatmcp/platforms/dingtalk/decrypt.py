"""Pure-Python DingTalk V2/V3 database decryption and account detection.

Encryption scheme (reference: E2ern1ty/dingwave-V3):
  - AES-128-ECB over 4096-byte pages of `DBFiles/dingtalk.db`
  - V2 key: `MD5(uid).hexdigest()[:16]`
  - V3 key: `MD5(PBKDF2_HMAC_SHA1(uid + salt, b"666DingT", 1000, 32)).hexdigest()[:16]`
    where `salt` is read from Base64-encoded JSON `{data_dir}/user_config`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional

try:
    from Cryptodome.Cipher import AES
except ImportError:
    from Crypto.Cipher import AES

logger = logging.getLogger("chatmcp.platforms.dingtalk.decrypt")

_V3_PBKDF2_SALT = b"666DingTalk888"[:8]  # b"666DingT"
_V3_PBKDF2_ITERATIONS = 1000
_V3_PBKDF2_DKLEN = 32
_AES_PAGE_SIZE = 4096
SQLITE_HEADER = b"SQLite format 3\x00"


def detect_version(data_dir: str | Path) -> int:
    """Detect DingTalk database version (2 or 3) from the account directory."""
    p = Path(data_dir)
    if "_v3" in p.name.lower() or (p / "user_config").is_file():
        return 3
    return 2


def read_v3_salt(data_dir: str | Path) -> Optional[str]:
    """Read 32-char hex salt from V3 `{data_dir}/user_config` (Base64 JSON)."""
    cfg_path = Path(data_dir) / "user_config"
    if not cfg_path.is_file():
        return None
    try:
        raw = cfg_path.read_text(encoding="utf-8", errors="ignore").strip()
        decoded = base64.b64decode(raw).decode("utf-8")
        obj = json.loads(decoded)
        salt = (obj.get("salt") or "").strip()
        return salt or None
    except Exception as exc:
        logger.warning("Failed to read DingTalk V3 user_config at %s: %s", cfg_path, exc)
        return None


def _detect_v3_uid_from_plist() -> Optional[str]:
    """On macOS, try reading short numeric V3 UID from DingTalk plist."""
    if sys.platform != "darwin":
        return None
    import plistlib

    plist_path = Path.home() / (
        "Library/Containers/5ZSL2CJU2T.com.dingtalk.mac/"
        "Data/Library/Preferences/5ZSL2CJU2T.com.dingtalk.mac.plist"
    )
    if not plist_path.is_file():
        return None
    try:
        with plist_path.open("rb") as f:
            plist = plistlib.load(f)
        safe_mode = plist.get("SafeModeKey", {})
        if isinstance(safe_mode, dict) and safe_mode.get("safemode_last_crash_uid"):
            return str(safe_mode["safemode_last_crash_uid"]).strip()
    except Exception:
        pass
    return None


def _collect_windows_registry_uids() -> list[str]:
    """Collect candidate numeric DingTalk UIDs from Windows Registry (HKCU\\Software\\DingTalk)."""
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:
        return []

    found: list[str] = []

    def _add(val: object) -> None:
        s = str(val or "").strip()
        if s.isdigit() and 7 <= len(s) <= 12 and s not in found:
            found.append(s)

    def _scan_key(key_path: str, depth: int = 0) -> None:
        if depth > 2:
            return
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path)
        except OSError:
            return
        try:
            # Highest priority: exact last_user value
            try:
                val, _ = winreg.QueryValueEx(key, "last_user")
                _add(val)
            except OSError:
                pass

            i = 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(key, i)
                    i += 1
                except OSError:
                    break
                low = str(name).lower()
                if "uid" in low or "user" in low:
                    _add(val)
                    for m in re.findall(r"(?<!\d)(\d{8,11})(?!\d)", str(val)):
                        _add(m)

            j = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, j)
                    j += 1
                except OSError:
                    break
                if sub.isdigit() and 7 <= len(sub) <= 12:
                    _add(sub)
                _scan_key(f"{key_path}\\{sub}", depth + 1)
        finally:
            try:
                winreg.CloseKey(key)
            except OSError:
                pass

    for root in (r"Software\DingTalk", r"Software\Alibaba\DingTalk"):
        _scan_key(root, 0)
    return found


def _collect_local_dir_uids(data_dir: Optional[Path] = None) -> list[str]:
    """Collect candidate numeric DingTalk UIDs from LocalAppData logout files and sibling *_v2 dirs."""
    found: list[str] = []

    def _add(s: str) -> None:
        if s.isdigit() and 7 <= len(s) <= 12 and s not in found:
            found.append(s)

    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if local_appdata:
        local_dt = Path(local_appdata) / "DingTalk"
        if local_dt.is_dir():
            try:
                for entry in local_dt.iterdir():
                    for m in re.findall(r"logout_(\d{7,12})-logout", entry.name):
                        _add(m)
            except OSError:
                pass

    if data_dir is not None:
        parent = data_dir.parent
        if parent.is_dir():
            try:
                for entry in parent.iterdir():
                    if entry.is_dir() and entry.name.lower().endswith("_v2"):
                        prefix = entry.name.rsplit("_v", 1)[0]
                        _add(prefix)
            except OSError:
                pass

    return found


def auto_detect_v3_uid(data_dir: str | Path, salt_hex: Optional[str] = None) -> str:
    """Automatically detect and cryptographically verify the V3 numeric UID for `data_dir`."""
    p = Path(data_dir).resolve()
    db_file = p / "DBFiles" / "dingtalk.db"
    salt = salt_hex if salt_hex is not None else read_v3_salt(p)

    candidates: list[str] = []

    def _push(val: Optional[str]) -> None:
        s = (val or "").strip()
        if s and s not in candidates:
            candidates.append(s)

    _push(os.environ.get("DINGTALK_UID", ""))
    for u in _collect_windows_registry_uids():
        _push(u)
    _push(_detect_v3_uid_from_plist())
    for u in _collect_local_dir_uids(p):
        _push(u)

    if not candidates:
        return ""

    # Verify each candidate against dingtalk.db page 1 SQLite header
    if salt and db_file.is_file():
        for cand in candidates:
            try:
                key = generate_key_v3(cand, salt)
                if verify_dingtalk_key(db_file, key):
                    logger.info("Auto-verified DingTalk V3 UID %s for %s", cand, p.name)
                    return cand
            except Exception:
                continue

    # If verification wasn't possible (e.g. locked file), return the highest-priority candidate
    return candidates[0]


def generate_key_v2(uid: str) -> bytes:
    """Generate 16-byte ASCII AES key for DingTalk V2: MD5(uid).hex()[:16]."""
    u = (uid or "").strip()
    if not u:
        raise ValueError("缺少钉钉 V2 UID")
    return hashlib.md5(u.encode("utf-8")).hexdigest()[:16].encode("ascii")


def generate_key_v3(uid: str, salt_hex: str) -> bytes:
    """Generate 16-byte ASCII AES key for DingTalk V3 via PBKDF2-SHA1 + MD5."""
    u = (uid or "").strip()
    if not u:
        raise ValueError("缺少钉钉 V3 数字 UID（9-10位数字 ID，可在钉钉页输入框填写）")
    if not salt_hex:
        raise ValueError("未找到 V3 user_config 中的 salt 字段，无法派生解密密钥。")
    password = (u + salt_hex).encode("utf-8")
    dk = hashlib.pbkdf2_hmac(
        "sha1",
        password,
        _V3_PBKDF2_SALT,
        _V3_PBKDF2_ITERATIONS,
        dklen=_V3_PBKDF2_DKLEN,
    )
    return hashlib.md5(dk).hexdigest()[:16].encode("ascii")


def generate_key(uid: str, version: int = 2, salt_hex: Optional[str] = None) -> bytes:
    if version == 3:
        return generate_key_v3(uid, salt_hex or "")
    return generate_key_v2(uid)


def verify_dingtalk_key(encrypted_db_path: str | Path, key: bytes) -> bool:
    """Quickly verify AES key against the first 16 bytes of dingtalk.db."""
    p = Path(encrypted_db_path)
    if not p.is_file() or p.stat().st_size < 16:
        return False
    with p.open("rb") as f:
        block = f.read(16)
    if block == SQLITE_HEADER:
        return True
    cipher = AES.new(key, AES.MODE_ECB)
    return cipher.decrypt(block) == SQLITE_HEADER


def _copy_encrypted_db_temp(src_db: Path, temp_parent: Path, retries: int = 3) -> Path:
    temp_dir = Path(tempfile.mkdtemp(prefix="dt_enc_", dir=str(temp_parent)))
    dest_db = temp_dir / "dingtalk_encrypted.db"
    files = [
        (src_db, dest_db),
        (Path(str(src_db) + "-wal"), Path(str(dest_db) + "-wal")),
        (Path(str(src_db) + "-shm"), Path(str(dest_db) + "-shm")),
    ]
    last_err: Optional[Exception] = None
    for attempt in range(retries):
        try:
            for src, dst in files:
                if src.is_file():
                    shutil.copy2(src, dst)
            return dest_db
        except OSError as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(1.5)
    shutil.rmtree(temp_dir, ignore_errors=True)
    raise RuntimeError(f"复制钉钉加密库失败（请确认钉钉文件未被独占占用）：{last_err}")


def decrypt_dingtalk_db(
    data_dir: str | Path,
    output_path: str | Path,
    uid: str,
    version: Optional[int] = None,
    salt_hex: Optional[str] = None,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> dict:
    """Copy and decrypt `{data_dir}/DBFiles/dingtalk.db` into `output_path`."""
    data_path = Path(data_dir).resolve()
    src_db = data_path / "DBFiles" / "dingtalk.db"
    if not src_db.is_file():
        raise FileNotFoundError(f"未找到钉钉数据库文件：{src_db}")

    ver = version if version in (2, 3) else detect_version(data_path)
    salt = salt_hex if salt_hex is not None else (read_v3_salt(data_path) if ver == 3 else None)
    key = generate_key(uid=uid, version=ver, salt_hex=salt)

    out_file = Path(output_path).resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)

    if progress_cb:
        progress_cb(f"正在只读复制钉钉 V{ver} 加密数据库...")

    copied_db = _copy_encrypted_db_temp(src_db, out_file.parent)
    temp_dir = copied_db.parent
    tmp_out = out_file.with_suffix(".db.tmp")
    try:
        total_size = copied_db.stat().st_size
        if total_size < 16:
            raise RuntimeError("钉钉数据库文件为空")

        with copied_db.open("rb") as fin:
            first_block = fin.read(16)
            already_plain = first_block == SQLITE_HEADER
            cipher = AES.new(key, AES.MODE_ECB)
            if not already_plain and cipher.decrypt(first_block) != SQLITE_HEADER:
                hint = (
                    "V3 版本需填写 9-10 位数字 UID（而非文件夹名），请核对 UID 是否正确。"
                    if ver == 3
                    else "请核对 V2 账号 UID 是否正确。"
                )
                raise RuntimeError(f"钉钉数据库密钥校验失败（SQLite 头不匹配）。{hint}")

            if progress_cb:
                size_mb = total_size / (1024 * 1024)
                progress_cb(f"密钥校验通过，正在解密 dingtalk.db ({size_mb:.1f} MB)...")

            fin.seek(0)
            chunk_pages = 256  # 1 MB per read/decrypt batch
            chunk_bytes = chunk_pages * _AES_PAGE_SIZE
            written = 0
            with tmp_out.open("wb") as fout:
                if already_plain:
                    shutil.copyfileobj(fin, fout, length=chunk_bytes)
                    written = total_size
                else:
                    while True:
                        buf = fin.read(chunk_bytes)
                        if not buf:
                            break
                        rem = len(buf) % _AES_PAGE_SIZE
                        full_len = len(buf) - rem
                        if full_len > 0:
                            fout.write(cipher.decrypt(buf[:full_len]))
                        if rem > 0:
                            # Partial trailing page kept as-is (matches dingwave-V3)
                            fout.write(buf[full_len:])
                        written += len(buf)

        os.replace(tmp_out, out_file)
        size_mb = round(written / (1024 * 1024), 2)
        return {
            "success": True,
            "version": ver,
            "uid": uid,
            "output_path": str(out_file),
            "size_mb": size_mb,
            "summary": f"钉钉 V{ver} 数据库解密完成（{size_mb:.1f} MB）",
        }
    finally:
        if tmp_out.exists():
            try:
                tmp_out.unlink()
            except OSError:
                pass
        shutil.rmtree(temp_dir, ignore_errors=True)


def normalize_dingtalk_dir(raw_path: str) -> Optional[Path]:
    """Normalize a user-selected DingTalk directory to the account root containing DBFiles/dingtalk.db."""
    cleaned = (raw_path or "").strip().strip('"').strip("'")
    if not cleaned:
        return None
    p = Path(cleaned).expanduser()
    if p.is_file():
        p = p.parent
    if not p.is_dir():
        return None
    if p.name.lower() == "dbfiles" and (p / "dingtalk.db").is_file():
        return p.parent.resolve()
    if (p / "DBFiles" / "dingtalk.db").is_file():
        return p.resolve()
    return None


def detect_dingtalk_accounts() -> list[dict]:
    """Auto-detect local DingTalk V2/V3 account directories."""
    search_bases: list[Path] = []
    appdata = os.environ.get("APPDATA", "").strip()
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    userprofile = os.environ.get("USERPROFILE", "").strip()

    if appdata:
        search_bases.append(Path(appdata) / "DingTalk")
    if local_appdata and local_appdata.lower() != appdata.lower():
        search_bases.append(Path(local_appdata) / "DingTalk")
    if userprofile:
        up = Path(userprofile)
        search_bases.append(up / "AppData" / "Roaming" / "DingTalk")
        search_bases.append(up / "AppData" / "Local" / "DingTalk")
        search_bases.append(up / "DingTalk")

    home = Path.home()
    if sys.platform == "darwin":
        search_bases.append(
            home / "Library/Containers/5ZSL2CJU2T.com.dingtalk.mac/Data/Library/Application Support/DingTalkMac"
        )
        search_bases.append(home / "Library/Application Support/DingTalk")
    elif sys.platform.startswith("linux"):
        search_bases.append(home / ".config/DingTalk")
        search_bases.append(home / ".local/share/DingTalk")

    seen_bases: set[str] = set()
    unique_bases: list[Path] = []
    for b in search_bases:
        norm = os.path.normcase(os.path.normpath(str(b)))
        if norm not in seen_bases:
            seen_bases.add(norm)
            unique_bases.append(b)

    env_uid = os.environ.get("DINGTALK_UID", "").strip()
    plist_uid = _detect_v3_uid_from_plist()

    found: list[dict] = []
    seen_dirs: set[str] = set()

    env_dir = os.environ.get("DINGTALK_DATA_DIR", "").strip()
    if env_dir:
        nd = normalize_dingtalk_dir(env_dir)
        if nd:
            norm_d = os.path.normcase(str(nd))
            seen_dirs.add(norm_d)
            ver = detect_version(nd)
            folder_id = nd.name.rsplit("_v", 1)[0] if "_v" in nd.name.lower() else nd.name
            db_file = nd / "DBFiles" / "dingtalk.db"
            st = db_file.stat()
            salt = read_v3_salt(nd) if ver == 3 else None
            auto_uid = auto_detect_v3_uid(nd, salt) if ver == 3 else folder_id
            found.append(
                {
                    "id": nd.name,
                    "folder_id": folder_id,
                    "data_dir": str(nd),
                    "version": ver,
                    "has_salt": bool(salt),
                    "uid": auto_uid,
                    "size_mb": round(st.st_size / (1024 * 1024), 2),
                    "mtime": st.st_mtime,
                }
            )

    for base in unique_bases:
        if not base.is_dir():
            continue
        try:
            entries = list(base.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_dir():
                continue
            low = entry.name.lower()
            if not (low.endswith("_v2") or low.endswith("_v3")):
                continue
            db_file = entry / "DBFiles" / "dingtalk.db"
            if not db_file.is_file():
                continue
            norm_d = os.path.normcase(str(entry.resolve()))
            if norm_d in seen_dirs:
                continue
            seen_dirs.add(norm_d)

            ver = detect_version(entry)
            folder_id = entry.name.rsplit("_v", 1)[0]
            st = db_file.stat()
            salt = read_v3_salt(entry) if ver == 3 else None
            auto_uid = auto_detect_v3_uid(entry, salt) if ver == 3 else folder_id

            found.append(
                {
                    "id": entry.name,
                    "folder_id": folder_id,
                    "data_dir": str(entry.resolve()),
                    "version": ver,
                    "has_salt": bool(salt),
                    "uid": auto_uid,
                    "size_mb": round(st.st_size / (1024 * 1024), 2),
                    "mtime": st.st_mtime,
                }
            )

    found.sort(key=lambda x: (x["version"], x["mtime"]), reverse=True)
    return found
