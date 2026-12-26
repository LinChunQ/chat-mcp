"""WeChat (微信 3.x / 4.x) account manager integrated into ChatMCP DesktopState."""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
from pathlib import Path
from typing import Callable, Optional

from .decrypt import (
    decrypt_wechat_account,
    detect_wechat_accounts,
    detect_wechat_process,
    extract_wechat3_key,
    extract_wechat4_keys,
    normalize_wechat_dir,
    parse_manual_key_input,
    _inspect_account_dir,
)
from .reader import WeChatReader

logger = logging.getLogger("chatmcp.platforms.wechat.manager")


class WeChatManager:
    """Manages detected & custom WeChat 3.x/4.x accounts, cached keys, decryption & active reader."""

    def __init__(self, data_root: Path, platform_dir: Optional[Path] = None):
        self.data_root = (
            platform_dir.resolve()
            if platform_dir is not None
            else (data_root.resolve() / "platforms" / "wechat")
        )
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.config_file = self.data_root / "accounts.json"

        self._lock = threading.Lock()
        self._saved: dict = self._load_saved()
        self.accounts: list[dict] = []
        self.active_id: str = ""
        self.reader: Optional[WeChatReader] = None

        self.refresh_accounts()

    def _load_saved(self) -> dict:
        base = {"custom_dirs": [], "active_id": "", "image_keys": {}}
        if self.config_file.is_file():
            try:
                obj = json.loads(self.config_file.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    base["custom_dirs"] = list(obj.get("custom_dirs") or [])
                    base["active_id"] = str(obj.get("active_id") or "")
                    base["image_keys"] = dict(obj.get("image_keys") or {})
            except Exception:
                logger.exception("Failed to read wechat/accounts.json")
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

    def _keys_file(self, account_id: str) -> Path:
        return self._account_work_dir(account_id) / "keys.json"

    def _load_cached_keys(self, account_id: str) -> dict[str, str]:
        kf = self._keys_file(account_id)
        if not kf.is_file():
            return {}
        try:
            obj = json.loads(kf.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                return {str(k): str(v) for k, v in obj.items() if isinstance(v, str)}
        except Exception:
            pass
        return {}

    def _save_cached_keys(self, account_id: str, keys: dict[str, str]) -> None:
        kf = self._keys_file(account_id)
        kf.parent.mkdir(parents=True, exist_ok=True)
        kf.write_text(json.dumps(keys, ensure_ascii=False, indent=2), encoding="utf-8")

    def _has_decrypted_data(self, account_id: str, version: int) -> tuple[bool, float]:
        ddir = self._decrypted_dir(account_id)
        if not ddir.is_dir():
            return False, 0.0
        probe = (ddir / "session" / "session.db") if version == 4 else (ddir / "MicroMsg.db")
        if probe.is_file() and probe.stat().st_size > 4096:
            return True, probe.stat().st_mtime
        return False, 0.0

    def refresh_accounts(self) -> list[dict]:
        detected = detect_wechat_accounts()
        by_dir: dict[str, dict] = {}
        for d in detected:
            norm = os.path.normcase(os.path.normpath(d["data_dir"]))
            by_dir[norm] = d

        with self._lock:
            custom_dirs = list(self._saved.get("custom_dirs") or [])
            saved_active = self._saved.get("active_id") or ""

        for raw_dir in custom_dirs:
            norm_res = normalize_wechat_dir(raw_dir)
            if not norm_res:
                continue
            acc_dir, ver = norm_res
            key = os.path.normcase(str(acc_dir))
            if key not in by_dir:
                by_dir[key] = _inspect_account_dir(acc_dir, ver)

        accounts: list[dict] = []
        for acc in by_dir.values():
            aid = acc["id"]
            has_dec, dec_mtime = self._has_decrypted_data(aid, acc["version"])
            cached_keys = self._load_cached_keys(aid)
            acc["has_decrypted"] = has_dec
            acc["decrypted_mtime"] = dec_mtime
            acc["decrypted_dir"] = str(self._decrypted_dir(aid))
            acc["has_key"] = bool(cached_keys)
            ver_tag = f"V{acc['version']}"
            label = acc["alias_hint"] or acc["wxid"]
            acc["display_name"] = f"微信 {ver_tag} · {label} ({acc['size_mb']} MB)"
            accounts.append(acc)

        accounts.sort(key=lambda x: (x["has_decrypted"], x["mtime"], x["version"]), reverse=True)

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
            self.reader = WeChatReader(
                account_dir=acc["data_dir"],
                decrypted_dir=acc["decrypted_dir"],
                version=acc["version"],
                self_wxid=acc["wxid"],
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
            "process": detect_wechat_process(),
            "data_dir": str(self.data_root),
        }

    def get_account(self, account_id: Optional[str] = None) -> Optional[dict]:
        with self._lock:
            aid = account_id or self.active_id
            for a in self.accounts:
                if a["id"] == aid:
                    return dict(a)
        return None

    def get_image_aes_key(self, account_id: Optional[str] = None) -> Optional[bytes]:
        acc = self.get_account(account_id)
        if not acc:
            return None
        with self._lock:
            raw = str((self._saved.get("image_keys") or {}).get(acc["id"], "")).strip()
        if not raw:
            return None
        if len(raw) == 32:
            try:
                return bytes.fromhex(raw)
            except ValueError:
                pass
        if len(raw) >= 16:
            return raw[:16].encode("utf-8", errors="ignore")
        return None

    def set_image_aes_key(self, account_id: str, key_str: str) -> tuple[bool, str]:
        with self._lock:
            if not any(a["id"] == account_id for a in self.accounts):
                return False, "微信账号不存在"
            self._saved.setdefault("image_keys", {})[account_id] = (key_str or "").strip()
            self._save_locked()
        return True, "已保存图片解密密钥"

    def get_reader(self, account_id: Optional[str] = None) -> tuple[WeChatReader, dict]:
        acc = self.get_account(account_id)
        if not acc:
            raise RuntimeError("未检测到本地微信账号，请在【微信】页添加数据目录。")
        if not acc.get("has_decrypted"):
            raise RuntimeError(f"微信账号 {acc['display_name']} 尚未解密，请先点击【一键提取并解密】。")
        with self._lock:
            if acc["id"] == self.active_id and self.reader is not None:
                return self.reader, acc
        return (
            WeChatReader(
                account_dir=acc["data_dir"],
                decrypted_dir=acc["decrypted_dir"],
                version=acc["version"],
                self_wxid=acc["wxid"],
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
        norm = normalize_wechat_dir(raw_path)
        if not norm:
            return (
                False,
                "所选目录未找到微信数据库（3.x 需含 Msg/MicroMsg.db，4.x 需含 db_storage/），请选择微信账号目录。",
                "",
            )
        acc_dir, ver = norm
        aid = f"v{ver}_{acc_dir.name}"
        with self._lock:
            norm_key = os.path.normcase(str(acc_dir))
            existing = {os.path.normcase(str(Path(p))) for p in self._saved["custom_dirs"]}
            if norm_key not in existing:
                self._saved["custom_dirs"].append(str(acc_dir))
            self._saved["active_id"] = aid
            self._save_locked()
        self.refresh_accounts()
        self.select_account(aid)
        return True, f"已添加微信 V{ver} 目录：{acc_dir.name}", aid

    def save_manual_key(self, account_id: str, raw_key_input: str) -> tuple[bool, str]:
        acc = self.get_account(account_id)
        if not acc:
            return False, "微信账号不存在"
        try:
            parsed = parse_manual_key_input(raw_key_input)
        except Exception as exc:
            return False, str(exc)
        if not parsed:
            return False, "密钥不能为空"
        self._save_cached_keys(acc["id"], parsed)
        self.refresh_accounts()
        return True, f"已保存 {len(parsed)} 项密钥配置"

    def decrypt_account(
        self,
        account_id: Optional[str] = None,
        force_rescan: bool = False,
        manual_key: str = "",
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> dict:
        acc = self.get_account(account_id)
        if not acc:
            raise RuntimeError("未选择有效的微信账号目录。")

        aid = acc["id"]
        acc_dir = Path(acc["data_dir"])
        ver = acc["version"]

        key_map: dict[str, str] = {}
        if manual_key.strip():
            key_map = parse_manual_key_input(manual_key)
        elif not force_rescan:
            key_map = self._load_cached_keys(aid)

        if not key_map:
            if ver == 3:
                hex_key = extract_wechat3_key(acc_dir, progress_cb=progress_cb)
                key_map = {"_default": hex_key} if hex_key else {}
            else:
                key_map = extract_wechat4_keys(acc_dir, progress_cb=progress_cb)

        if key_map:
            self._save_cached_keys(aid, key_map)

        try:
            res = decrypt_wechat_account(
                account_dir=acc_dir,
                output_dir=self._decrypted_dir(aid),
                version=ver,
                key_map=key_map,
                progress_cb=progress_cb,
            )
        except Exception:
            # If cached key failed (e.g. account re-keyed), retry fresh memory scan once
            if not force_rescan and not manual_key.strip():
                if progress_cb:
                    progress_cb("缓存密钥校验失败，正在重新从微信进程提取最新密钥...")
                if ver == 3:
                    hex_key = extract_wechat3_key(acc_dir, progress_cb=progress_cb)
                    key_map = {"_default": hex_key} if hex_key else {}
                else:
                    key_map = extract_wechat4_keys(acc_dir, progress_cb=progress_cb)
                if key_map:
                    self._save_cached_keys(aid, key_map)
                res = decrypt_wechat_account(
                    account_dir=acc_dir,
                    output_dir=self._decrypted_dir(aid),
                    version=ver,
                    key_map=key_map,
                    progress_cb=progress_cb,
                )
            else:
                raise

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
