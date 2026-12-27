"""QQ (NTQQ) account manager integrated into ChatMCP DesktopState."""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
from pathlib import Path
from typing import Callable, Optional

from .decrypt import (
    decrypt_qq_account,
    detect_qq_accounts,
    detect_qq_install,
    extract_ntqq_keys_from_memory,
    inspect_qq_account,
    normalize_qq_dir,
    verify_ntqq_key,
)
from .reader import QQReader

logger = logging.getLogger("chatmcp.platforms.qq.manager")


class QQManager:
    """Manages detected & custom NTQQ accounts, cached keys, decryption & active reader."""

    def __init__(self, data_root: Path, platform_dir: Optional[Path] = None):
        self.data_root = (
            platform_dir.resolve()
            if platform_dir is not None
            else (data_root.resolve() / "platforms" / "qq")
        )
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.config_file = self.data_root / "accounts.json"

        self._lock = threading.Lock()
        self._saved: dict = self._load_saved()
        self.accounts: list[dict] = []
        self.active_id: str = ""
        self.reader: Optional[QQReader] = None

        self.refresh_accounts()

    def _load_saved(self) -> dict:
        base = {"custom_dirs": [], "active_id": ""}
        if self.config_file.is_file():
            try:
                obj = json.loads(self.config_file.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    base["custom_dirs"] = list(obj.get("custom_dirs") or [])
                    base["active_id"] = str(obj.get("active_id") or "")
            except Exception:
                logger.exception("Failed to read qq/accounts.json")
        return base

    def _save_locked(self) -> None:
        self.config_file.write_text(
            json.dumps(self._saved, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _account_work_dir(self, account_id: str) -> Path:
        safe = "".join(c if c.isalnum() or c in ("-", "_", ".") else "_" for c in account_id)
        return self.data_root / safe

    def _decrypted_dir(self, account_id: str) -> Path:
        return self._account_work_dir(account_id) / "decrypted"

    def _key_file(self, account_id: str) -> Path:
        return self._account_work_dir(account_id) / "key.txt"

    def _db_keys_file(self, account_id: str) -> Path:
        return self._account_work_dir(account_id) / "db_keys.json"

    def _load_cached_key(self, account_id: str) -> str:
        kf = self._key_file(account_id)
        if not kf.is_file():
            return ""
        try:
            return kf.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def _save_cached_key(self, account_id: str, key: str) -> None:
        kf = self._key_file(account_id)
        kf.parent.mkdir(parents=True, exist_ok=True)
        kf.write_text(key.strip(), encoding="utf-8")

    def _load_cached_db_keys(self, account_id: str) -> dict[str, str]:
        jf = self._db_keys_file(account_id)
        if not jf.is_file():
            return {}
        try:
            obj = json.loads(jf.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                return {str(k): str(v) for k, v in obj.items() if k and v}
        except Exception:
            pass
        return {}

    def _save_cached_db_keys(self, account_id: str, db_keys: dict[str, str]) -> None:
        jf = self._db_keys_file(account_id)
        jf.parent.mkdir(parents=True, exist_ok=True)
        merged = self._load_cached_db_keys(account_id)
        merged.update({k: v for k, v in db_keys.items() if k and v})
        jf.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

    def _has_decrypted_data(self, account_id: str) -> tuple[bool, float]:
        ddir = self._decrypted_dir(account_id)
        probe = ddir / "nt_msg.db"
        if probe.is_file() and probe.stat().st_size > 4096:
            return True, probe.stat().st_mtime
        return False, 0.0

    def refresh_accounts(self) -> list[dict]:
        detected = detect_qq_accounts()
        by_dir: dict[str, dict] = {}
        for d in detected:
            norm = os.path.normcase(os.path.normpath(d["nt_db_dir"]))
            by_dir[norm] = d

        with self._lock:
            custom_dirs = list(self._saved.get("custom_dirs") or [])
            saved_active = self._saved.get("active_id") or ""

        for raw_dir in custom_dirs:
            norm_res = normalize_qq_dir(raw_dir)
            if not norm_res:
                continue
            acc_root, nt_db, uin = norm_res
            key = os.path.normcase(str(nt_db))
            if key not in by_dir:
                by_dir[key] = inspect_qq_account(acc_root, nt_db, uin)

        accounts: list[dict] = []
        for acc in by_dir.values():
            aid = acc["id"]
            has_dec, dec_mtime = self._has_decrypted_data(aid)
            cached_key = self._load_cached_key(aid)
            cached_db_keys = self._load_cached_db_keys(aid)
            acc["has_decrypted"] = has_dec
            acc["decrypted_mtime"] = dec_mtime
            acc["decrypted_dir"] = str(self._decrypted_dir(aid))
            acc["has_key"] = (
                bool(cached_key)
                or bool(cached_db_keys.get("nt_msg.db"))
                or bool(acc.get("is_plain"))
            )
            acc["display_name"] = f"NTQQ · {acc['uin']} ({acc['size_mb']} MB)"
            accounts.append(acc)

        accounts.sort(key=lambda x: (x["has_decrypted"], x["mtime"], x["size_mb"]), reverse=True)

        with self._lock:
            self.accounts = accounts
            valid_ids = {a["id"] for a in accounts}
            if self.active_id in valid_ids:
                chosen = self.active_id
            elif saved_active in valid_ids:
                chosen = saved_active
            elif accounts:
                chosen = accounts[0]["id"]
            else:
                chosen = ""
            self.active_id = chosen
            self._rebuild_reader_locked()
            return [dict(a) for a in self.accounts]

    def _rebuild_reader_locked(self) -> None:
        acc = next((a for a in self.accounts if a["id"] == self.active_id), None)
        if acc and acc.get("has_decrypted"):
            self.reader = QQReader(
                nt_data_dir=acc["nt_data_dir"],
                decrypted_dir=acc["decrypted_dir"],
                self_uin=acc["uin"],
            )
        else:
            self.reader = None

    def get_status(self) -> dict:
        with self._lock:
            accs = [dict(a) for a in self.accounts]
            active_id = self.active_id
        return {
            "accounts": accs,
            "active_id": active_id,
            "install": detect_qq_install(),
            "data_dir": str(self.data_root),
        }

    def get_account(self, account_id: Optional[str] = None) -> Optional[dict]:
        with self._lock:
            aid = account_id or self.active_id
            for a in self.accounts:
                if a["id"] == aid:
                    return dict(a)
        return None

    def get_reader(self, account_id: Optional[str] = None) -> tuple[QQReader, dict]:
        acc = self.get_account(account_id)
        if not acc:
            raise RuntimeError("未检测到本地 NTQQ 账号，请在【QQ】页添加 nt_db 目录。")
        if not acc.get("has_decrypted"):
            raise RuntimeError(f"QQ 账号 {acc['display_name']} 尚未解密，请先配置密钥并点击【解密 / 刷新】。")
        with self._lock:
            if acc["id"] == self.active_id and self.reader is not None:
                return self.reader, acc
        return (
            QQReader(
                nt_data_dir=acc["nt_data_dir"],
                decrypted_dir=acc["decrypted_dir"],
                self_uin=acc["uin"],
            ),
            acc,
        )

    def select_account(self, account_id: str) -> bool:
        with self._lock:
            if not any(a["id"] == account_id for a in self.accounts):
                return False
            self.active_id = account_id
            self._saved["active_id"] = account_id
            self._save_locked()
            self._rebuild_reader_locked()
            return True

    def add_custom_account(self, raw_path: str) -> tuple[bool, str, str]:
        norm = normalize_qq_dir(raw_path)
        if not norm:
            return (
                False,
                "所选目录未找到 nt_msg.db，请选择 QQ 账号目录（Tencent Files\\<QQ号>）或 nt_db 目录。",
                "",
            )
        acc_root, nt_db, uin = norm
        aid = f"ntqq_{uin}"
        with self._lock:
            norm_key = os.path.normcase(str(nt_db))
            existing = {os.path.normcase(str(Path(p))) for p in self._saved["custom_dirs"]}
            if norm_key not in existing:
                self._saved["custom_dirs"].append(str(nt_db))
            self._saved["active_id"] = aid
            self._save_locked()
        self.refresh_accounts()
        self.select_account(aid)
        return True, f"已添加 NTQQ 目录：{uin}", aid

    def save_key(self, account_id: str, key: str, verify: bool = True) -> tuple[bool, str]:
        acc = self.get_account(account_id)
        if not acc:
            return False, "QQ 账号不存在"
        k = (key or "").strip()
        if not k:
            return False, "密钥不能为空"
        if verify and not acc.get("is_plain"):
            msg_db = Path(acc["nt_db_dir"]) / "nt_msg.db"
            if msg_db.is_file() and not verify_ntqq_key(k, msg_db):
                return False, "密钥校验未通过（与本地 nt_msg.db HMAC 不匹配），请检查是否复制完整。"
        self._save_cached_key(acc["id"], k)
        self.refresh_accounts()
        return True, "密钥校验通过并已保存"

    def extract_key_for_account(
        self,
        account_id: Optional[str] = None,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> dict:
        acc = self.get_account(account_id)
        if not acc:
            raise RuntimeError("未选择有效的 QQ 账号目录。")
        nt_db = Path(acc["nt_db_dir"])

        # Tier 1: Fast read-only memory scan on live running QQ.exe (zero restart, ~1s)
        mem_keys = extract_ntqq_keys_from_memory(nt_db, progress_cb=progress_cb)
        if mem_keys.get("nt_msg.db"):
            self._save_cached_db_keys(acc["id"], mem_keys)
            self.refresh_accounts()
            preview = mem_keys["nt_msg.db"][:8] + "****"
            return {
                "success": True,
                "account_id": acc["id"],
                "method": "memory",
                "db_count": len(mem_keys),
                "key_preview": preview,
            }

        install = detect_qq_install()
        if not install.get("running"):
            raise RuntimeError(
                "未检测到运行中的 QQ（QQ.exe）。请先打开并登录对应的 QQ 账号，保持在线后点击重试，或点击【密钥设置】手动输入 16 位数据库密钥。"
            )
        raise RuntimeError(
            "未在当前运行中的 QQ 进程内存中命中该账号的数据库密钥。请确认该 QQ 账号已登录并打开过聊天列表后重试（必要时可右键以管理员身份运行 ChatSpool），或点击【密钥设置】手动输入 16 位数据库密钥。"
        )

    def decrypt_account(
        self,
        account_id: Optional[str] = None,
        manual_key: str = "",
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> dict:
        acc = self.get_account(account_id)
        if not acc:
            raise RuntimeError("未选择有效的 QQ 账号目录。")

        nt_db = Path(acc["nt_db_dir"])
        key = (manual_key or "").strip() or self._load_cached_key(acc["id"])
        db_keys = self._load_cached_db_keys(acc["id"])

        if not acc.get("is_plain") and not key and not db_keys.get("nt_msg.db"):
            # Try non-intrusive read-only live memory scan when QQ.exe is running
            mem_keys = extract_ntqq_keys_from_memory(nt_db, progress_cb=progress_cb)
            if mem_keys.get("nt_msg.db"):
                self._save_cached_db_keys(acc["id"], mem_keys)
                db_keys = self._load_cached_db_keys(acc["id"])
            else:
                raise RuntimeError(
                    "尚未获取到该 QQ 账号密钥：请保持该账号在 QQ 客户端登录并打开聊天后重试（只读扫描内存，无需重启 QQ），或点击【密钥设置】手动粘贴 16 位数据库密钥。"
                )

        if manual_key.strip():
            self._save_cached_key(acc["id"], key)

        res = decrypt_qq_account(
            nt_db_dir=nt_db,
            output_dir=self._decrypted_dir(acc["id"]),
            passphrase=key,
            per_db_keys=db_keys,
            progress_cb=progress_cb,
        )
        self.refresh_accounts()
        return res

    def clear_cache(self, account_id: Optional[str] = None) -> dict:
        acc = self.get_account(account_id)
        if not acc:
            return {"success": False, "error": "账号不存在"}
        wdir = self._account_work_dir(acc["id"])
        if wdir.exists():
            shutil.rmtree(wdir, ignore_errors=True)
        self.refresh_accounts()
        return {"success": True}
