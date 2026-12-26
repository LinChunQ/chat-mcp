"""DingTalk account manager integrated into DesktopState."""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
from pathlib import Path
from typing import Callable, Optional

from .decrypt import (
    auto_detect_v3_uid,
    decrypt_dingtalk_db,
    detect_dingtalk_accounts,
    detect_version,
    normalize_dingtalk_dir,
    read_v3_salt,
)
from .reader import DingTalkReader

logger = logging.getLogger("chatmcp.platforms.dingtalk.manager")


class DingTalkManager:
    """Manages detected & custom DingTalk accounts, V3 numeric UIDs, decryption, and active reader."""

    def __init__(self, data_root: Path, platform_dir: Optional[Path] = None):
        self.data_root = (
            platform_dir.resolve()
            if platform_dir is not None
            else (data_root.resolve() / "platforms" / "dingtalk")
        )
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.config_file = self.data_root / "accounts.json"

        self._lock = threading.Lock()
        self._saved: dict = self._load_saved()  # {"custom_dirs": [...], "uids": {id: uid}, "active_id": str}
        self.accounts: list[dict] = []
        self.active_id: str = ""
        self.reader: Optional[DingTalkReader] = None

        self.refresh_accounts()

    def _load_saved(self) -> dict:
        base = {"custom_dirs": [], "uids": {}, "active_id": ""}
        if self.config_file.is_file():
            try:
                obj = json.loads(self.config_file.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    base["custom_dirs"] = list(obj.get("custom_dirs") or [])
                    base["uids"] = dict(obj.get("uids") or {})
                    base["active_id"] = str(obj.get("active_id") or "")
            except Exception:
                logger.exception("Failed to read dingtalk/accounts.json")
        return base

    def _save_locked(self) -> None:
        self.config_file.write_text(
            json.dumps(self._saved, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _decrypted_db_path(self, account_id: str) -> Path:
        safe_id = "".join(c if c.isalnum() or c in ("-", "_", ".") else "_" for c in account_id)
        return self.data_root / safe_id / "decrypted" / "dingtalk.db"

    def refresh_accounts(self) -> list[dict]:
        detected = detect_dingtalk_accounts()
        by_dir: dict[str, dict] = {}
        for d in detected:
            norm = os.path.normcase(os.path.normpath(d["data_dir"]))
            by_dir[norm] = d

        with self._lock:
            custom_dirs = list(self._saved.get("custom_dirs") or [])
            saved_uids = dict(self._saved.get("uids") or {})
            saved_active = self._saved.get("active_id") or ""

        for raw_dir in custom_dirs:
            nd = normalize_dingtalk_dir(raw_dir)
            if not nd:
                continue
            norm = os.path.normcase(str(nd))
            if norm not in by_dir:
                ver = detect_version(nd)
                folder_id = nd.name.rsplit("_v", 1)[0] if "_v" in nd.name.lower() else nd.name
                db_file = nd / "DBFiles" / "dingtalk.db"
                st = db_file.stat()
                salt = read_v3_salt(nd) if ver == 3 else None
                auto_uid = auto_detect_v3_uid(nd, salt) if ver == 3 else folder_id
                by_dir[norm] = {
                    "id": nd.name,
                    "folder_id": folder_id,
                    "data_dir": str(nd),
                    "version": ver,
                    "has_salt": bool(salt),
                    "uid": auto_uid,
                    "size_mb": round(st.st_size / (1024 * 1024), 2),
                    "mtime": st.st_mtime,
                }

        accounts: list[dict] = []
        for acc in by_dir.values():
            aid = acc["id"]
            if saved_uids.get(aid):
                acc["uid"] = saved_uids[aid]
            dec_path = self._decrypted_db_path(aid)
            has_dec = dec_path.is_file() and dec_path.stat().st_size > 4096
            acc["has_decrypted"] = has_dec
            acc["decrypted_mtime"] = dec_path.stat().st_mtime if has_dec else 0.0
            acc["decrypted_db_path"] = str(dec_path)
            ver_tag = f"V{acc['version']}"
            uid_part = f"UID {acc['uid']}" if acc["uid"] else "待填数字UID"
            acc["display_name"] = f"钉钉 {ver_tag} ({uid_part})"
            accounts.append(acc)

        accounts.sort(key=lambda x: (x["has_decrypted"], x["version"], x["mtime"]), reverse=True)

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
            self.reader = DingTalkReader(
                data_dir=acc["data_dir"],
                decrypted_db_path=acc["decrypted_db_path"],
                user_uid=acc.get("uid") or "",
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
            "data_dir": str(self.data_root),
        }

    def get_account(self, account_id: Optional[str] = None) -> Optional[dict]:
        with self._lock:
            aid = account_id or self.active_id
            for a in self.accounts:
                if a["id"] == aid:
                    return dict(a)
        return None

    def get_reader(self, account_id: Optional[str] = None) -> tuple[DingTalkReader, dict]:
        acc = self.get_account(account_id)
        if not acc:
            raise RuntimeError("未检测到本地钉钉账号，请在【钉钉】页添加数据目录。")
        if not acc.get("has_decrypted"):
            raise RuntimeError(f"钉钉账号 {acc['display_name']} 尚未解密，请先点击【一键解密】。")
        with self._lock:
            if acc["id"] == self.active_id and self.reader is not None:
                return self.reader, acc
        return (
            DingTalkReader(
                data_dir=acc["data_dir"],
                decrypted_db_path=acc["decrypted_db_path"],
                user_uid=acc.get("uid") or "",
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

    def set_account_uid(self, account_id: str, uid: str) -> tuple[bool, str]:
        u = (uid or "").strip()
        if not u:
            return False, "UID 不能为空"
        with self._lock:
            if not any(a["id"] == account_id for a in self.accounts):
                return False, "钉钉账号不存在"
            self._saved["uids"][account_id] = u
            self._save_locked()
        self.refresh_accounts()
        return True, f"已保存数字 UID：{u}"

    def add_custom_account(self, raw_path: str, uid: str = "") -> tuple[bool, str, str]:
        nd = normalize_dingtalk_dir(raw_path)
        if not nd:
            return False, "所选目录未找到 DBFiles/dingtalk.db，请选择钉钉账号目录（如 *_v3 或 *_v2）。", ""
        with self._lock:
            norm = os.path.normcase(str(nd))
            existing = {os.path.normcase(str(Path(p))) for p in self._saved["custom_dirs"]}
            if norm not in existing:
                self._saved["custom_dirs"].append(str(nd))
            if uid.strip():
                self._saved["uids"][nd.name] = uid.strip()
            self._saved["active_id"] = nd.name
            self._save_locked()
        self.refresh_accounts()
        self.select_account(nd.name)
        return True, f"已添加钉钉目录：{nd.name}", nd.name

    def decrypt_account(
        self,
        account_id: Optional[str] = None,
        uid: Optional[str] = None,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> dict:
        acc = self.get_account(account_id)
        if not acc:
            raise RuntimeError("未选择有效的钉钉账号目录。")
        use_uid = (uid or "").strip() or (acc.get("uid") or "").strip()
        if not use_uid:
            raise RuntimeError(
                "钉钉 V3 解密需要 9-10 位数字 UID（不是 20 位 hex 文件夹名），请先在顶部输入数字 UID 后再解密。"
            )
        # Save UID for future runs
        with self._lock:
            self._saved["uids"][acc["id"]] = use_uid
            self._save_locked()

        out_path = self._decrypted_db_path(acc["id"])
        res = decrypt_dingtalk_db(
            data_dir=acc["data_dir"],
            output_path=out_path,
            uid=use_uid,
            version=acc["version"],
            progress_cb=progress_cb,
        )
        self.refresh_accounts()
        return res

    def clear_cache(self, account_id: Optional[str] = None) -> dict:
        acc = self.get_account(account_id)
        if not acc:
            return {"success": False, "error": "账号不存在"}
        dec_dir = self._decrypted_db_path(acc["id"]).parent
        if dec_dir.exists():
            shutil.rmtree(dec_dir, ignore_errors=True)
        self.refresh_accounts()
        return {"success": True}
