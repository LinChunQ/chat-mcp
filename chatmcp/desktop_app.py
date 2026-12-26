"""Flask backend and state manager for the ChatMCP (语脉 MCP) Desktop Workbench."""

from __future__ import annotations

import hmac
import json
import logging
import os
import re
import secrets
import shutil
import socket
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote

from flask import Flask, Response, render_template_string, request, send_file

from .ai_tools import AIToolRegistry, build_openapi_spec
from .mcp.http_server import MCPHttpHandler
from .paths import (
    StorageLayout,
    migrate_legacy_data_if_needed,
    resolve_default_data_root,
    sanitize_filename,
)
from .win_desktop import (
    get_app_icon_path,
    get_autostart_status,
    set_autostart,
)
from .platforms import list_platforms
from .platforms.dingtalk import DingTalkManager
from .platforms.gmail import GmailManager
from .platforms.mail.qqmail import QQMailManager
from .platforms.qq import (
    QQManager,
    build_session_csv as build_qq_session_csv,
    build_session_html as build_qq_session_html,
    build_session_json as build_qq_session_json,
    build_session_markdown as build_qq_session_markdown,
    build_session_txt as build_qq_session_txt,
    build_session_zip as build_qq_session_zip,
    export_batch_bundle as export_qq_batch_bundle,
)
from .platforms.wechat import (
    WeChatManager,
    build_session_csv as build_wechat_session_csv,
    build_session_html as build_wechat_session_html,
    build_session_json as build_wechat_session_json,
    build_session_markdown as build_wechat_session_markdown,
    build_session_txt as build_wechat_session_txt,
    build_session_zip as build_wechat_session_zip,
    decrypt_wechat_dat_file,
    export_batch_bundle as export_wechat_batch_bundle,
)
from .platforms.wecom import WeComReader
from .platforms.wecom.crypto.decrypt import (
    PAGE_SZ,
    decrypt_database,
    is_wxsqlite3_aes128_page1,
    verify_key,
)
from .platforms.wecom.crypto.key_extract import (
    extract_key,
    find_wecom_data_dirs,
    is_wxwork_running,
    read_decrypted_account_label,
    read_self_corp_labels,
)
from .platforms.wecom.exporter import (
    build_session_csv as build_wecom_session_csv,
    build_session_zip as build_wecom_session_zip,
)

logger = logging.getLogger("chatmcp.desktop")

CORE_DB_NAMES = {"message.db", "session.db", "user.db", "company.db"}
SYNC_ALLOWED_INTERVALS = (5, 15, 30, 60)
DEFAULT_SYNC_CONFIG = {
    "enabled": True,
    "interval_minutes": 60,
    "start_hour": 8,
    "end_hour": 22,
}
DEFAULT_APP_CONFIG = {
    "tray_enabled": True,
    "close_to_tray": True,
    "start_minimized_on_autostart": True,
}
WATCHED_DB_FILES = (
    "message.db",
    "message.db-wal",
    "session.db",
    "session.db-wal",
    "user.db",
    "user.db-wal",
    "company.db",
    "company.db-wal",
)


def compute_db_fingerprint(db_dir: Path) -> list[list]:
    """Compute a lightweight [name, size, mtime_ns] fingerprint via stat() only."""
    fp: list[list] = []
    for fname in WATCHED_DB_FILES:
        p = db_dir / fname
        try:
            st = p.stat()
            fp.append([fname, st.st_size, st.st_mtime_ns])
        except OSError:
            continue
    return fp


def compute_dir_db_fingerprint(root_dir: Path, max_depth: int = 2) -> list[list]:
    """Compute a lightweight [relpath, size, mtime_ns] fingerprint for *.db / *.db-wal files."""
    if not root_dir.is_dir():
        return []
    fp: list[list] = []
    base = root_dir.resolve()
    stack: list[tuple[Path, int]] = [(base, 0)]
    while stack:
        cur, depth = stack.pop()
        try:
            entries = list(cur.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir():
                    if depth < max_depth:
                        stack.append((entry, depth + 1))
                elif entry.is_file():
                    low = entry.name.lower()
                    if low.endswith(".db") or low.endswith(".db-wal") or low.endswith(".sqlite") or low.endswith(".sqlite-wal"):
                        st = entry.stat()
                        rel = str(entry.relative_to(base)).replace("\\", "/")
                        fp.append([rel, st.st_size, st.st_mtime_ns])
            except OSError:
                continue
    fp.sort(key=lambda x: x[0])
    return fp


def compute_qq_db_fingerprint(nt_db_dir: Path) -> list[list]:
    """Compute a lightweight fingerprint for core NTQQ databases & WAL files."""
    names = (
        "nt_msg.db",
        "nt_msg.db-wal",
        "profile_info.db",
        "profile_info.db-wal",
        "group_info.db",
        "group_info.db-wal",
        "files_in_chat.db",
        "files_in_chat.db-wal",
        "rich_media.db",
        "rich_media.db-wal",
    )
    fp: list[list] = []
    for fname in names:
        p = nt_db_dir / fname
        try:
            st = p.stat()
            fp.append([fname, st.st_size, st.st_mtime_ns])
        except OSError:
            continue
    return fp


def _fingerprint_max_mtime(fp: list[list]) -> float:
    if not fp:
        return 0.0
    try:
        return max(float(item[2]) / 1e9 for item in fp if len(item) >= 3)
    except Exception:
        return 0.0


def is_within_sync_window(start_hour: int, end_hour: int, now: Optional[datetime] = None) -> bool:
    """Return True if current local hour is inside [start_hour, end_hour)."""
    cur = now or datetime.now()
    hour = cur.hour
    if start_hour == end_hour:
        return True
    if start_hour < end_hour:
        return start_hour <= hour < end_hour
    # Wrap-around window (e.g. 22:00 -> 06:00)
    return hour >= start_hour or hour < end_hour


def safe_jsonify(data, status: int = 200) -> Response:
    def _default(obj):
        if isinstance(obj, bytes):
            try:
                return obj.decode("utf-8", errors="replace")
            except Exception:
                return obj.hex()
        if isinstance(obj, datetime):
            return obj.isoformat()
        return str(obj)

    return Response(
        json.dumps(data, ensure_ascii=False, default=_default),
        status=status,
        mimetype="application/json",
    )


_ALLOWED_LOCAL_HOST_RE = re.compile(
    r"^(?:127\.0\.0\.1|localhost|\[::1\])(?::(\d{1,5}))?$",
    re.IGNORECASE,
)
_ALLOWED_LOCAL_ORIGIN_RE = re.compile(
    r"^http://(?:127\.0\.0\.1|localhost|\[::1\])(?::(\d{1,5}))?$",
    re.IGNORECASE,
)
DESKTOP_SESSION_HEADER = "X-Desktop-Session-Token"


def _is_valid_port(port_str: Optional[str]) -> bool:
    if port_str is None:
        return True
    try:
        port = int(port_str)
    except ValueError:
        return False
    return 1 <= port <= 65535


def _parse_allowed_local_host(host: str) -> Optional[int]:
    """Return port (0 if omitted) when ``host`` is a valid loopback Host header, else None."""
    if not host:
        return None
    m = _ALLOWED_LOCAL_HOST_RE.fullmatch(host)
    if not m or not _is_valid_port(m.group(1)):
        return None
    return int(m.group(1)) if m.group(1) is not None else 0


def _is_allowed_local_origin(origin: str, expected_port: int = 0) -> bool:
    """Return True when ``origin`` is an allowed same-origin loopback http URL."""
    if not origin:
        return False
    m = _ALLOWED_LOCAL_ORIGIN_RE.fullmatch(origin)
    if not m or not _is_valid_port(m.group(1)):
        return False
    if expected_port > 0:
        origin_port = int(m.group(1)) if m.group(1) is not None else 80
        if origin_port != expected_port:
            return False
    return True


def find_available_port(host: str = "127.0.0.1", start_port: int = 18765, max_tries: int = 100) -> int:
    for port in range(start_port, start_port + max_tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    return start_port


def normalize_data_dir(raw_path: str) -> Optional[Path]:
    cleaned = raw_path.strip().strip('"').strip("'")
    if not cleaned:
        return None
    p = Path(cleaned).expanduser()
    if p.is_file():
        p = p.parent
    if not p.is_dir():
        return None
    if (p / "Data").is_dir():
        return (p / "Data").resolve()
    return p.resolve()


class DesktopState:
    """Holds multi-platform managers, standardized storage layout, and background task state."""

    def __init__(
        self,
        app_dir: Path,
        data_root: Optional[Path] = None,
        folder_picker: Optional[Callable[..., Optional[str]]] = None,
        save_file_picker: Optional[Callable[..., Optional[str]]] = None,
    ):
        self.app_dir = app_dir.resolve()
        self.data_root = (data_root.resolve() if data_root else resolve_default_data_root(self.app_dir))
        self.layout = StorageLayout(self.data_root)
        migrate_legacy_data_if_needed(self.layout, self.app_dir)

        self.wecom_data_dir = self.layout.platform_data_dir("wecom")
        self.custom_file = self.wecom_data_dir / "custom_accounts.json"

        self.folder_picker = folder_picker
        self.save_file_picker = save_file_picker
        self.shell_controller = None
        self.server_port: int = 0
        self.desktop_session_token: str = secrets.token_urlsafe(32)
        self.app_config_file = self.layout.app_config_file
        self.app_config: dict = self._load_app_config()
        self.mail = QQMailManager(
            app_dir=self.app_dir,
            data_root=self.layout.platform_data_dir("mail", "qqmail"),
        )
        self.gmail = GmailManager(
            app_dir=self.app_dir,
            data_root=self.layout.platform_data_dir("gmail"),
        )
        self.dingtalk = DingTalkManager(
            data_root=self.data_root,
            platform_dir=self.layout.platform_data_dir("dingtalk"),
        )
        self.wechat = WeChatManager(
            data_root=self.data_root,
            platform_dir=self.layout.platform_data_dir("wechat"),
        )
        self.qq = QQManager(
            data_root=self.data_root,
            platform_dir=self.layout.platform_data_dir("qq"),
        )
        self.ai_config_file = self.layout.ai_config_file
        self.ai_config: dict = self._load_ai_config()
        self.ai_tools = AIToolRegistry(self)
        self.mcp_handler = MCPHttpHandler(self.ai_tools)

        self.sync_config_file = self.layout.sync_config_file
        self.sync_config: dict = self._load_sync_config()
        self._sync_wakeup = threading.Event()
        self._sync_stop = threading.Event()
        self._sync_thread: Optional[threading.Thread] = None
        self.sync_status: dict = {
            "last_check_at": 0.0,
            "last_sync_at": 0.0,
            "last_result": "等待首次定时检测",
            "last_changed": False,
            "next_check_at": 0.0,
        }

        self._lock = threading.Lock()
        self.accounts: list[dict] = []
        self.active_uid: Optional[str] = None
        self.reader: Optional[WeComReader] = None

        self.task: dict = {
            "running": False,
            "kind": "",
            "uid": "",
            "message": "",
            "logs": [],
            "done": False,
            "error": "",
            "result": None,
        }

        self.refresh_accounts()

    # ------------------------------------------------------------------
    # Paths & key cache helpers
    # ------------------------------------------------------------------

    def _account_work_dir(self, uid: str) -> Path:
        return self.wecom_data_dir / uid

    def _decrypted_dir(self, uid: str) -> Path:
        return self._account_work_dir(uid) / "decrypted"

    def _key_file(self, uid: str) -> Path:
        return self._account_work_dir(uid) / "key.txt"

    def _fingerprint_file(self, uid: str) -> Path:
        return self._account_work_dir(uid) / "sync_fingerprint.json"

    def _load_saved_fingerprint(self, uid: str) -> Optional[list]:
        fp_file = self._fingerprint_file(uid)
        if not fp_file.is_file():
            return None
        try:
            data = json.loads(fp_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
        return None

    def _save_fingerprint(self, uid: str, fp: list) -> None:
        try:
            fp_file = self._fingerprint_file(uid)
            fp_file.parent.mkdir(parents=True, exist_ok=True)
            fp_file.write_text(json.dumps(fp), encoding="utf-8")
        except OSError:
            pass

    def _load_app_config(self) -> dict:
        cfg = dict(DEFAULT_APP_CONFIG)
        if self.app_config_file.is_file():
            try:
                saved = json.loads(self.app_config_file.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    cfg["tray_enabled"] = bool(saved.get("tray_enabled", True))
                    cfg["close_to_tray"] = bool(saved.get("close_to_tray", True))
                    cfg["start_minimized_on_autostart"] = bool(
                        saved.get("start_minimized_on_autostart", True)
                    )
            except Exception:
                logger.exception("Failed to read app_config.json")
        return cfg

    def get_app_settings(self) -> dict:
        with self._lock:
            cfg = dict(self.app_config)
        auto = get_autostart_status(self.app_dir)
        ctrl = self.shell_controller
        return {
            "tray_enabled": bool(cfg.get("tray_enabled", True)),
            "close_to_tray": bool(cfg.get("close_to_tray", True)),
            "start_minimized_on_autostart": bool(
                cfg.get("start_minimized_on_autostart", True)
            ),
            "autostart_enabled": bool(auto.get("enabled", False)),
            "autostart_supported": bool(auto.get("supported", False)),
            "autostart_command": str(auto.get("command", "")),
            "is_frozen": bool(auto.get("is_frozen", False)),
            "is_desktop": ctrl is not None,
            "frameless": ctrl is not None,
            "is_maximized": bool(ctrl.is_maximized) if ctrl is not None else False,
        }

    def update_app_settings(self, updates: dict) -> dict:
        with self._lock:
            cfg = dict(self.app_config)
            if "tray_enabled" in updates:
                cfg["tray_enabled"] = bool(updates["tray_enabled"])
            if "close_to_tray" in updates:
                cfg["close_to_tray"] = bool(updates["close_to_tray"])
            if "start_minimized_on_autostart" in updates:
                cfg["start_minimized_on_autostart"] = bool(
                    updates["start_minimized_on_autostart"]
                )
            # Enabling close-to-tray requires tray icon to be available
            if cfg["close_to_tray"] and not cfg["tray_enabled"]:
                if "tray_enabled" in updates and not updates["tray_enabled"]:
                    cfg["close_to_tray"] = False
                else:
                    cfg["tray_enabled"] = True
            self.app_config = cfg
            self.app_config_file.parent.mkdir(parents=True, exist_ok=True)
            self.app_config_file.write_text(
                json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        auto_err = ""
        if "autostart_enabled" in updates or "start_minimized_on_autostart" in updates:
            cur_auto = get_autostart_status(self.app_dir)
            want_auto = (
                bool(updates["autostart_enabled"])
                if "autostart_enabled" in updates
                else bool(cur_auto.get("enabled", False))
            )
            if "autostart_enabled" in updates or want_auto:
                res_auto = set_autostart(
                    enabled=want_auto,
                    app_dir=self.app_dir,
                    start_minimized=bool(cfg["start_minimized_on_autostart"]),
                )
                auto_err = str(res_auto.get("error", "") or "")

        merged = self.get_app_settings()
        if self.shell_controller is not None:
            self.shell_controller.sync_tray_state(merged)
        if auto_err:
            merged["error"] = auto_err
        return merged

    def _load_sync_config(self) -> dict:
        cfg = dict(DEFAULT_SYNC_CONFIG)
        if self.sync_config_file.is_file():
            try:
                saved = json.loads(self.sync_config_file.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    cfg["enabled"] = bool(saved.get("enabled", True))
                    iv = int(saved.get("interval_minutes", 60))
                    if iv in SYNC_ALLOWED_INTERVALS:
                        cfg["interval_minutes"] = iv
                    sh = int(saved.get("start_hour", 8))
                    eh = int(saved.get("end_hour", 22))
                    if 0 <= sh <= 23:
                        cfg["start_hour"] = sh
                    if 1 <= eh <= 24:
                        cfg["end_hour"] = eh
            except Exception:
                logger.exception("Failed to read sync_config.json")
        return cfg

    def save_sync_config(
        self,
        enabled: bool,
        interval_minutes: int,
        start_hour: int,
        end_hour: int,
    ) -> dict:
        iv = int(interval_minutes)
        if iv not in SYNC_ALLOWED_INTERVALS:
            raise ValueError(f"定时周期仅支持 {SYNC_ALLOWED_INTERVALS} 分钟")
        sh = int(start_hour)
        eh = int(end_hour)
        if not (0 <= sh <= 23) or not (1 <= eh <= 24):
            raise ValueError("生效时间范围须在 00:00 至 24:00 之间")

        cfg = {
            "enabled": bool(enabled),
            "interval_minutes": iv,
            "start_hour": sh,
            "end_hour": eh,
        }
        with self._lock:
            self.sync_config = cfg
            self.sync_config_file.write_text(
                json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self.sync_status["next_check_at"] = (
                time.time() + iv * 60 if cfg["enabled"] else 0.0
            )
        self._sync_wakeup.set()
        return self.get_sync_state()

    def _platform_fp_file(self, platform: str, acc_id: str) -> Path:
        if platform == "wecom":
            return self._fingerprint_file(acc_id)
        safe = "".join(c if c.isalnum() or c in ("-", "_", ".") else "_" for c in acc_id)
        return self.layout.platform_data_dir(platform, create=False) / safe / "sync_fingerprint.json"

    def _load_platform_fp(self, platform: str, acc_id: str) -> Optional[list]:
        fp_file = self._platform_fp_file(platform, acc_id)
        if not fp_file.is_file():
            return None
        try:
            data = json.loads(fp_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
        return None

    def _save_platform_fp(self, platform: str, acc_id: str, fp: list) -> None:
        try:
            fp_file = self._platform_fp_file(platform, acc_id)
            fp_file.parent.mkdir(parents=True, exist_ok=True)
            fp_file.write_text(json.dumps(fp), encoding="utf-8")
        except OSError:
            pass

    def _collect_global_sync_targets(self) -> list[dict]:
        """Collect all already-decrypted local platform accounts eligible for silent auto-sync."""
        targets: list[dict] = []

        # 1. WeCom: all decrypted accounts (or active_uid if cached key exists)
        wecom_accs = self.get_accounts_snapshot()
        dec_wecom = [a for a in wecom_accs if a.get("has_decrypted")]
        if not dec_wecom and self.active_uid:
            act = self.get_account(self.active_uid)
            if act and act.get("has_cached_key"):
                dec_wecom = [act]
        for a in dec_wecom:
            fp = compute_db_fingerprint(Path(a["data_dir"]))
            targets.append({
                "platform": "wecom",
                "platform_name": "企业微信",
                "id": a["uid"],
                "display_name": a.get("display_name") or a["uid"],
                "decrypted_mtime": float(a.get("decrypted_mtime") or 0.0),
                "has_decrypted": bool(a.get("has_decrypted")),
                "cur_fp": fp,
                "acc": a,
            })

        # 2. WeChat (3.x / 4.x): all decrypted accounts with cached key
        for a in self.wechat.get_status().get("accounts", []):
            if a.get("has_decrypted") and a.get("has_key"):
                fp = compute_dir_db_fingerprint(Path(a["data_dir"]), max_depth=2)
                targets.append({
                    "platform": "wechat",
                    "platform_name": "微信",
                    "id": a["id"],
                    "display_name": a.get("display_name") or a["id"],
                    "decrypted_mtime": float(a.get("decrypted_mtime") or 0.0),
                    "has_decrypted": True,
                    "cur_fp": fp,
                    "acc": a,
                })

        # 3. QQ (NTQQ): all decrypted accounts with cached key or plain DB
        for a in self.qq.get_status().get("accounts", []):
            if a.get("has_decrypted") and a.get("has_key"):
                fp = compute_qq_db_fingerprint(Path(a["nt_db_dir"]))
                targets.append({
                    "platform": "qq",
                    "platform_name": "QQ",
                    "id": a["id"],
                    "display_name": a.get("display_name") or a["id"],
                    "decrypted_mtime": float(a.get("decrypted_mtime") or 0.0),
                    "has_decrypted": True,
                    "cur_fp": fp,
                    "acc": a,
                })

        # 4. DingTalk (V2 / V3): all decrypted accounts (V3 requires saved UID)
        for a in self.dingtalk.get_status().get("accounts", []):
            if a.get("has_decrypted") and (a.get("version") != 3 or a.get("uid")):
                fp = compute_dir_db_fingerprint(Path(a["data_dir"]), max_depth=2)
                targets.append({
                    "platform": "dingtalk",
                    "platform_name": "钉钉",
                    "id": a["id"],
                    "display_name": a.get("display_name") or a["id"],
                    "decrypted_mtime": float(a.get("decrypted_mtime") or 0.0),
                    "has_decrypted": True,
                    "cur_fp": fp,
                    "acc": a,
                })

        return targets

    def _is_target_changed(self, target: dict) -> bool:
        cur_fp = target["cur_fp"]
        if not cur_fp:
            return False
        saved_fp = self._load_platform_fp(target["platform"], target["id"])
        if saved_fp is not None:
            return cur_fp != saved_fp
        # First check without saved fingerprint: compare file mtime against decrypted_mtime
        if target["has_decrypted"] and target["decrypted_mtime"] > 0:
            max_src = _fingerprint_max_mtime(cur_fp)
            if max_src <= target["decrypted_mtime"] + 2.0:
                self._save_platform_fp(target["platform"], target["id"], cur_fp)
                return False
        return True

    def get_sync_state(self) -> dict:
        with self._lock:
            cfg = dict(self.sync_config)
            st = dict(self.sync_status)
            uid = self.active_uid
        in_win = is_within_sync_window(cfg["start_hour"], cfg["end_hour"])
        targets = self._collect_global_sync_targets()
        by_plat: dict[str, dict] = {
            "wecom": {"id": "wecom", "name": "企业微信", "ready": 0, "pending": 0},
            "wechat": {"id": "wechat", "name": "微信", "ready": 0, "pending": 0},
            "qq": {"id": "qq", "name": "QQ", "ready": 0, "pending": 0},
            "dingtalk": {"id": "dingtalk", "name": "钉钉", "ready": 0, "pending": 0},
        }
        has_changes = False
        for t in targets:
            info = by_plat[t["platform"]]
            info["ready"] += 1
            if self._is_target_changed(t):
                info["pending"] += 1
                has_changes = True
        return {
            "config": cfg,
            "status": {
                **st,
                "in_window": in_win,
                "has_pending_changes": has_changes,
                "active_uid": uid or "",
                "total_ready_accounts": len(targets),
                "platforms": list(by_plat.values()),
            },
        }

    def run_change_check_and_sync(self, respect_window: bool = False) -> dict:
        """Check source DB fingerprints across ALL decrypted platforms and silently sync changed ones.

        Never scans process memory or restarts chat apps on a timer; only reuses locally cached keys.
        """
        now_ts = time.time()
        with self._lock:
            cfg = dict(self.sync_config)
            task_busy = self.task["running"]

        def _record(
            msg: str,
            changed: bool = False,
            synced: bool = False,
            synced_platforms: Optional[list[str]] = None,
        ) -> dict:
            with self._lock:
                self.sync_status["last_check_at"] = now_ts
                self.sync_status["last_result"] = msg
                self.sync_status["last_changed"] = changed
                if synced:
                    self.sync_status["last_sync_at"] = time.time()
            return {
                "changed": changed,
                "synced": synced,
                "synced_platforms": synced_platforms or [],
                "message": msg,
            }

        if respect_window and not is_within_sync_window(cfg["start_hour"], cfg["end_hour"]):
            return _record(
                f"当前不在生效时段（{cfg['start_hour']:02d}:00-{cfg['end_hour']:02d}:00），已休眠跳过"
            )

        if task_busy:
            return _record("已有手动任务执行中，本次跳过")

        targets = self._collect_global_sync_targets()
        if not targets:
            return _record("暂无已解密的本地平台，请先在对应平台完成一次解密")

        synced_names: list[str] = []
        synced_plats: list[str] = []
        skipped_count = 0
        errors: list[str] = []
        any_changed = False

        for target in targets:
            plat = target["platform"]
            pname = target["platform_name"]
            aid = target["id"]
            cur_fp = target["cur_fp"]

            if not cur_fp or not self._is_target_changed(target):
                skipped_count += 1
                continue

            any_changed = True
            try:
                if plat == "wecom":
                    db_dir = Path(target["acc"]["data_dir"])
                    key_hex = self._load_valid_key(aid, db_dir)
                    if not key_hex:
                        errors.append(f"{pname}缺少缓存密钥")
                        continue
                    wreader = WeComReader(
                        db_dir=str(db_dir),
                        decrypted_dir=str(self._decrypted_dir(aid)),
                        raw_key=key_hex,
                    )
                    res = wreader.init(auto_wal=True)
                    if res.get("success") or res.get("copied", 0) > 0:
                        self._save_platform_fp(plat, aid, cur_fp)
                        self.refresh_accounts()
                        if pname not in synced_names:
                            synced_names.append(pname)
                        if plat not in synced_plats:
                            synced_plats.append(plat)
                        logger.info("[auto_sync:wecom:%s] synced %d dbs", aid, res.get("decrypted", 0))
                    else:
                        errors.append(f"{pname}解密未完成")

                elif plat == "wechat":
                    res = self.wechat.decrypt_account(aid, force_rescan=False)
                    if res.get("success"):
                        self._save_platform_fp(plat, aid, cur_fp)
                        if pname not in synced_names:
                            synced_names.append(pname)
                        if plat not in synced_plats:
                            synced_plats.append(plat)
                        logger.info("[auto_sync:wechat:%s] synced %d dbs", aid, res.get("decrypted", 0))

                elif plat == "qq":
                    res = self.qq.decrypt_account(aid)
                    if res.get("success"):
                        self._save_platform_fp(plat, aid, cur_fp)
                        if pname not in synced_names:
                            synced_names.append(pname)
                        if plat not in synced_plats:
                            synced_plats.append(plat)
                        logger.info("[auto_sync:qq:%s] synced %d dbs", aid, res.get("decrypted", 0))

                elif plat == "dingtalk":
                    res = self.dingtalk.decrypt_account(aid)
                    if res.get("success"):
                        self._save_platform_fp(plat, aid, cur_fp)
                        if pname not in synced_names:
                            synced_names.append(pname)
                        if plat not in synced_plats:
                            synced_plats.append(plat)
                        logger.info("[auto_sync:dingtalk:%s] synced", aid)
            except Exception as exc:
                logger.exception("Background auto-sync failed for %s:%s", plat, aid)
                errors.append(f"{pname}：{exc}")

        if synced_names:
            msg = f"已自动同步：{'、'.join(synced_names)}"
            if skipped_count:
                msg += f"（{skipped_count} 个账号无新消息已跳过）"
            if errors:
                msg += f"；部分跳过：{'；'.join(errors[:2])}"
            return _record(msg, changed=True, synced=True, synced_platforms=synced_plats)

        if errors:
            return _record(f"检测发现变更但同步未完成：{'；'.join(errors[:2])}", changed=True, synced=False)

        ready_plat_names = []
        for t in targets:
            if t["platform_name"] not in ready_plat_names:
                ready_plat_names.append(t["platform_name"])
        return _record(
            f"全部已解密平台（{'、'.join(ready_plat_names)}）均为最新，无新消息",
            changed=any_changed,
            synced=False,
        )

    def start_auto_sync_scheduler(self) -> None:
        """Start the lightweight background change-detection scheduler thread."""
        if self._sync_thread and self._sync_thread.is_alive():
            return
        self._sync_stop.clear()

        def _loop() -> None:
            while not self._sync_stop.is_set():
                with self._lock:
                    cfg = dict(self.sync_config)
                if not cfg["enabled"]:
                    with self._lock:
                        self.sync_status["next_check_at"] = 0.0
                    self._sync_wakeup.wait(timeout=30.0)
                    self._sync_wakeup.clear()
                    continue

                interval_sec = max(60, int(cfg["interval_minutes"]) * 60)
                target_ts = time.time() + interval_sec
                with self._lock:
                    self.sync_status["next_check_at"] = target_ts

                # Wait until target_ts or woken up by config change / shutdown
                while not self._sync_stop.is_set():
                    remaining = target_ts - time.time()
                    if remaining <= 0:
                        break
                    if self._sync_wakeup.wait(timeout=min(remaining, 30.0)):
                        self._sync_wakeup.clear()
                        # Config changed: recalculate schedule immediately
                        target_ts = 0
                        break

                if self._sync_stop.is_set() or target_ts == 0:
                    continue

                self.run_change_check_and_sync(respect_window=True)

        self._sync_thread = threading.Thread(target=_loop, name="wecom-auto-sync", daemon=True)
        self._sync_thread.start()

    def stop_auto_sync_scheduler(self) -> None:
        self._sync_stop.set()
        self._sync_wakeup.set()

    def _load_custom_dirs(self) -> list[str]:
        if not self.custom_file.is_file():
            return []
        try:
            data = json.loads(self.custom_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(x) for x in data if isinstance(x, str)]
        except Exception:
            pass
        return []

    def _save_custom_dirs(self, paths: list[str]) -> None:
        try:
            self.custom_file.write_text(
                json.dumps(paths, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass

    def _load_ai_config(self) -> dict:
        cfg = {"enabled": True, "api_token": ""}
        if self.ai_config_file.is_file():
            try:
                saved = json.loads(self.ai_config_file.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    cfg["enabled"] = bool(saved.get("enabled", True))
                    cfg["api_token"] = str(saved.get("api_token") or "").strip()
            except Exception:
                logger.exception("Failed to load ai_service.json")
        if not cfg["api_token"]:
            cfg["api_token"] = "wcv_" + secrets.token_urlsafe(24)
            self._save_ai_config(cfg)
        return cfg

    def _save_ai_config(self, cfg: dict) -> None:
        try:
            self.ai_config_file.write_text(
                json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass

    def get_ai_service_status(self, base_url: str = "") -> dict:
        with self._lock:
            cfg = dict(self.ai_config)
        root = base_url.rstrip("/") if base_url else (
            f"http://127.0.0.1:{self.server_port}" if self.server_port else "http://127.0.0.1:18765"
        )
        return {
            "enabled": cfg["enabled"],
            "api_token": cfg["api_token"],
            "base_url": root,
            "mcp_url": f"{root}/mcp",
            "rest_base_url": f"{root}/api/v1",
            "openapi_url": f"{root}/api/v1/openapi.json",
            "tool_count": len(self.ai_tools.list_tools()),
            "tools": [
                {"name": t["name"], "description": t["description"]}
                for t in self.ai_tools.list_tools()
            ],
        }

    def set_ai_service_enabled(self, enabled: bool) -> dict:
        with self._lock:
            self.ai_config["enabled"] = bool(enabled)
            self._save_ai_config(self.ai_config)
        return self.get_ai_service_status()

    def regenerate_ai_token(self) -> dict:
        with self._lock:
            self.ai_config["api_token"] = "wcv_" + secrets.token_urlsafe(24)
            self._save_ai_config(self.ai_config)
        return self.get_ai_service_status()

    def verify_ai_token(self, provided: str) -> bool:
        with self._lock:
            expected = self.ai_config.get("api_token", "")
        return bool(expected) and bool(provided) and secrets.compare_digest(provided, expected)

    def _pick_first_encrypted_db(self, db_dir: Path) -> Optional[Path]:
        for name in ("message.db", "company.db", "session.db", "user.db"):
            cand = db_dir / name
            if cand.is_file() and cand.stat().st_size >= PAGE_SZ:
                try:
                    if is_wxsqlite3_aes128_page1(cand.read_bytes()[:PAGE_SZ]):
                        return cand
                except OSError:
                    continue
        for cand in db_dir.glob("*.db"):
            if cand.stat().st_size >= PAGE_SZ:
                try:
                    if is_wxsqlite3_aes128_page1(cand.read_bytes()[:PAGE_SZ]):
                        return cand
                except OSError:
                    continue
        return None

    def _load_valid_key(self, uid: str, db_dir: Path) -> Optional[str]:
        kf = self._key_file(uid)
        if not kf.is_file():
            return None
        try:
            key_hex = kf.read_text(encoding="utf-8").strip().lower()
        except OSError:
            return None
        if len(key_hex) != 32:
            return None
        try:
            raw_key = bytes.fromhex(key_hex)
        except ValueError:
            return None
        sample = self._pick_first_encrypted_db(db_dir)
        if not sample:
            return key_hex
        try:
            if verify_key(raw_key, sample.read_bytes()[:PAGE_SZ]):
                return key_hex
        except OSError:
            return None
        return None

    def _save_key(self, uid: str, key_hex: str) -> None:
        try:
            kf = self._key_file(uid)
            kf.parent.mkdir(parents=True, exist_ok=True)
            kf.write_text(key_hex.strip().lower() + "\n", encoding="utf-8")
        except OSError:
            pass

    # ------------------------------------------------------------------
    # Account discovery & enrichment
    # ------------------------------------------------------------------

    def _apply_company_labels(self, accounts: list[dict], labels: dict[str, dict[str, str]]) -> None:
        for acc in accounts:
            uid = acc["uid"]
            corp_id = acc.get("corp_id", "")
            hit = labels.get(uid) or (labels.get(f"corp:{corp_id}") if corp_id else None)
            if not hit:
                continue
            if not acc.get("corp_name") and hit.get("corp_name"):
                acc["corp_name"] = hit["corp_name"]
            if not acc.get("user_name") and hit.get("user_name"):
                acc["user_name"] = hit["user_name"]

    def _collect_cached_company_labels(self, accounts: list[dict]) -> None:
        if self.wecom_data_dir.is_dir():
            for cdb in self.wecom_data_dir.glob("*/decrypted/company.db"):
                self._apply_company_labels(accounts, read_self_corp_labels(str(cdb)))
        for acc in accounts:
            if not acc.get("user_name") or not acc.get("corp_name"):
                dec = self._decrypted_dir(acc["uid"])
                if dec.is_dir():
                    fb_u, fb_c = read_decrypted_account_label(str(dec), acc["uid"])
                    acc["user_name"] = acc.get("user_name") or fb_u
                    acc["corp_name"] = acc.get("corp_name") or fb_c

    def refresh_accounts(self) -> list[dict]:
        detected = find_wecom_data_dirs(require_message_db=True)
        seen_paths = {os.path.normpath(a["data_dir"]).lower() for a in detected}

        for acc in detected:
            acc["is_custom"] = False

        # Append user-added custom directories
        for raw_path in self._load_custom_dirs():
            norm = normalize_data_dir(raw_path)
            if not norm or str(norm).lower() in seen_paths:
                continue
            msg_db = norm / "message.db"
            has_msg = msg_db.is_file() and msg_db.stat().st_size >= PAGE_SZ
            uid = norm.parent.name if norm.name.lower() == "data" else norm.name
            mtime = msg_db.stat().st_mtime if has_msg else norm.stat().st_mtime
            size_mb = round(msg_db.stat().st_size / (1024 * 1024), 1) if has_msg else 0.0
            detected.append(
                {
                    "uid": uid,
                    "data_dir": str(norm),
                    "has_message_db": has_msg,
                    "mtime": mtime,
                    "size_mb": size_mb,
                    "user_name": "",
                    "corp_name": "",
                    "corp_id": "",
                    "is_current": False,
                    "is_custom": True,
                }
            )
            seen_paths.add(str(norm).lower())

        self._collect_cached_company_labels(detected)

        for acc in detected:
            uid = acc["uid"]
            db_dir = Path(acc["data_dir"])
            dec_msg = self._decrypted_dir(uid) / "message.db"
            acc["has_decrypted"] = dec_msg.is_file() and dec_msg.stat().st_size >= PAGE_SZ
            acc["decrypted_mtime"] = dec_msg.stat().st_mtime if acc["has_decrypted"] else 0.0
            acc["has_cached_key"] = self._load_valid_key(uid, db_dir) is not None
            wal = db_dir / "message.db-wal"
            acc["wal_kb"] = round(wal.stat().st_size / 1024, 1) if wal.is_file() else 0.0
            parts = [p for p in (acc.get("corp_name"), acc.get("user_name")) if p]
            acc["display_name"] = " · ".join(parts) if parts else f"账号 {uid}"

        with self._lock:
            self.accounts = detected
            valid_uids = [a["uid"] for a in detected]
            if not self.active_uid or self.active_uid not in valid_uids:
                self.active_uid = valid_uids[0] if valid_uids else None
            self._rebuild_reader_locked()

        return self.get_accounts_snapshot()

    def _rebuild_reader_locked(self) -> None:
        if not self.active_uid:
            self.reader = None
            return
        acc = next((a for a in self.accounts if a["uid"] == self.active_uid), None)
        if not acc:
            self.reader = None
            return
        db_dir = Path(acc["data_dir"])
        raw_key = self._load_valid_key(acc["uid"], db_dir)
        self.reader = WeComReader(
            db_dir=str(db_dir),
            decrypted_dir=str(self._decrypted_dir(acc["uid"])),
            raw_key=raw_key,
        )

    def get_accounts_snapshot(self) -> list[dict]:
        with self._lock:
            return [dict(a) for a in self.accounts]

    def get_account(self, uid: str) -> Optional[dict]:
        with self._lock:
            acc = next((a for a in self.accounts if a["uid"] == uid), None)
            return dict(acc) if acc else None

    def select_account(self, uid: str) -> bool:
        with self._lock:
            if not any(a["uid"] == uid for a in self.accounts):
                return False
            self.active_uid = uid
            self._rebuild_reader_locked()
            return True

    def add_custom_account(self, raw_path: str) -> tuple[bool, str, Optional[str]]:
        norm = normalize_data_dir(raw_path)
        if not norm:
            return False, "所选路径不存在，请检查后重试。", None
        if not any(norm.glob("*.db")):
            return False, f"目录 {norm} 下未找到 .db 数据库文件，请选择企微账号下的 Data 目录。", None

        customs = self._load_custom_dirs()
        norm_str = str(norm)
        if norm_str.lower() not in {c.lower() for c in customs}:
            customs.append(norm_str)
            self._save_custom_dirs(customs)

        uid = norm.parent.name if norm.name.lower() == "data" else norm.name
        self.refresh_accounts()
        self.select_account(uid)
        return True, f"已添加目录：{norm_str}", uid

    def clear_cache(self, uid: str, clear_key: bool = False, clear_decrypted: bool = True) -> dict:
        removed = []
        if clear_decrypted:
            ddir = self._decrypted_dir(uid)
            if ddir.is_dir():
                shutil.rmtree(ddir, ignore_errors=True)
                removed.append("已解密数据库")
        if clear_key:
            kf = self._key_file(uid)
            if kf.is_file():
                try:
                    kf.unlink()
                    removed.append("缓存密钥")
                except OSError:
                    pass
        self.refresh_accounts()
        return {"success": True, "removed": removed}

    # ------------------------------------------------------------------
    # Background task execution (non-blocking UI)
    # ------------------------------------------------------------------

    def get_task_snapshot(self) -> dict:
        with self._lock:
            return {
                "running": self.task["running"],
                "kind": self.task["kind"],
                "uid": self.task["uid"],
                "message": self.task["message"],
                "logs": list(self.task["logs"][-30:]),
                "done": self.task["done"],
                "error": self.task["error"],
                "result": self.task["result"],
            }

    def _start_task(self, kind: str, uid: str, initial_msg: str, target_fn: Callable[[Callable[[str], None]], dict]) -> tuple[bool, str]:
        with self._lock:
            if self.task["running"]:
                return False, f"当前已有任务正在执行：{self.task['message']}"
            self.task = {
                "running": True,
                "kind": kind,
                "uid": uid,
                "message": initial_msg,
                "logs": [initial_msg],
                "done": False,
                "error": "",
                "result": None,
            }

        def _progress(msg: str) -> None:
            logger.info("[%s:%s] %s", kind, uid, msg)
            with self._lock:
                self.task["message"] = msg
                self.task["logs"].append(msg)

        def _worker() -> None:
            try:
                res = target_fn(_progress)
                self.refresh_accounts()
                with self._lock:
                    self.task["running"] = False
                    self.task["done"] = True
                    self.task["result"] = res
                    if res and res.get("summary"):
                        self.task["message"] = res["summary"]
            except Exception as exc:
                logger.exception("Task %s failed", kind)
                with self._lock:
                    self.task["running"] = False
                    self.task["done"] = True
                    self.task["error"] = str(exc)
                    self.task["message"] = f"失败：{exc}"

        threading.Thread(target=_worker, daemon=True).start()
        return True, "任务已启动"

    def start_resolve_names_task(self) -> tuple[bool, str]:
        """Pre-decrypt the active account's company.db to populate all associated enterprise names."""
        accounts = self.get_accounts_snapshot()
        if not accounts:
            return False, "未检测到本地企业微信账号"
        missing = [a for a in accounts if not a.get("corp_name") or not a.get("user_name")]
        if not missing:
            return False, "所有账号名称已完整"

        active = accounts[0]
        active_uid = active["uid"]
        active_db_dir = Path(active["data_dir"])
        src_company = active_db_dir / "company.db"
        if not src_company.is_file() or src_company.stat().st_size < PAGE_SZ:
            return False, "当前活跃账号目录下未找到 company.db"

        def _job(progress: Callable[[str], None]) -> dict:
            key_hex = self._load_valid_key(active_uid, active_db_dir)
            if not key_hex:
                if not is_wxwork_running():
                    raise RuntimeError("企业微信未运行，暂无法自动提取活跃账号的企业名称。")
                progress(f"正在提取当前活跃账号（{active['display_name']}）密钥以读取企业列表...")
                key_map = extract_key(
                    db_dir=str(active_db_dir),
                    timeout=120,
                    progress_cb=progress,
                    target_names={"company.db", "message.db"},
                )
                key_hex = key_map.get("_primary_key", "")
                if key_hex:
                    self._save_key(active_uid, key_hex)

            if not key_hex:
                raise RuntimeError("未能获取到活跃账号密钥。")

            out_company = self._decrypted_dir(active_uid) / "company.db"
            raw_key = bytes.fromhex(key_hex)
            page1 = src_company.read_bytes()[:PAGE_SZ]
            if is_wxsqlite3_aes128_page1(page1) and verify_key(raw_key, page1):
                progress("正在解密活跃账号 company.db 解析全部企业名称...")
                decrypt_database(str(src_company), str(out_company), raw_key, auto_wal=True)
                labels = read_self_corp_labels(str(out_company))
                count = len([k for k in labels if not k.startswith("corp:")])
                return {"resolved": count, "summary": f"已识别 {count} 个关联企业账号名称"}
            return {"resolved": 0, "summary": "company.db 无需解密或密钥不匹配"}

        return self._start_task(
            "resolve_names",
            active_uid,
            "正在优先读取活跃账号企业列表...",
            _job,
        )

    def start_decrypt_task(self, uid: str, force_rescan: bool = False) -> tuple[bool, str]:
        acc = self.get_account(uid)
        if not acc:
            return False, f"账号不存在：{uid}"
        db_dir = Path(acc["data_dir"])
        dec_dir = self._decrypted_dir(uid)

        def _job(progress: Callable[[str], None]) -> dict:
            key_hex = None if force_rescan else self._load_valid_key(uid, db_dir)
            key_map = None

            if key_hex:
                progress("已复用本地缓存密钥，准备解密数据库...")
            else:
                if not is_wxwork_running():
                    raise RuntimeError(
                        "未检测到运行中的企业微信（WXWork.exe）。请先打开并登录对应企业微信账号后重试。"
                    )
                progress("正在扫描 WXWork.exe 进程内存提取 16 字节密钥（通常需 5~30 秒）...")
                key_map = extract_key(
                    db_dir=str(db_dir),
                    timeout=180,
                    progress_cb=progress,
                    target_names=CORE_DB_NAMES,
                )
                key_hex = key_map.get("_primary_key", "")
                if key_hex:
                    self._save_key(uid, key_hex)
                    progress("密钥提取成功并已缓存到本地。")

            wreader = WeComReader(
                db_dir=str(db_dir),
                decrypted_dir=str(dec_dir),
                key_map=key_map,
                raw_key=key_hex,
            )
            res = wreader.init(auto_wal=True, progress_cb=progress)
            if not res.get("success") and res.get("copied", 0) == 0:
                raise RuntimeError("未能成功解密任何数据库，请确认企业微信已登录正确账号且文件未被独占锁定。")

            self._save_fingerprint(uid, compute_db_fingerprint(db_dir))
            wal_part = (
                f"，合并 {res['wal_merged_dbs']} 个库共 {res['wal_merged_pages']} 页 WAL 增量"
                if res.get("wal_merged_pages")
                else ""
            )
            summary = f"解密完成：成功 {res['decrypted']} 个库{wal_part}"
            res["summary"] = summary
            return res

        return self._start_task(
            "decrypt",
            uid,
            f"开始解密 {acc['display_name']} ...",
            _job,
        )

    def start_mail_batch_export_task(
        self,
        out_dir: Path,
        account_id: Optional[str] = None,
        folder_id: str = "INBOX",
        search: Optional[str] = None,
        limit: int = 50,
    ) -> tuple[bool, str]:
        def _job(progress: Callable[[str], None]) -> dict:
            return self.mail.batch_export_to_dir(
                out_dir=out_dir,
                account_id=account_id,
                folder_id=folder_id,
                search=search,
                limit=limit,
                include_eml=True,
                include_attachments=True,
                progress_cb=progress,
            )

        return self._start_task(
            "mail_export",
            account_id or self.mail.get_active_account_id() or "mail",
            "正在准备批量导出 QQ 邮件...",
            _job,
        )

    def start_gmail_batch_export_task(
        self,
        out_dir: Path,
        account_id: Optional[str] = None,
        folder_id: str = "INBOX",
        search: Optional[str] = None,
        limit: int = 50,
    ) -> tuple[bool, str]:
        def _job(progress: Callable[[str], None]) -> dict:
            return self.gmail.batch_export_to_dir(
                out_dir=out_dir,
                account_id=account_id,
                folder_id=folder_id,
                search=search,
                limit=limit,
                include_eml=True,
                include_attachments=True,
                progress_cb=progress,
            )

        return self._start_task(
            "gmail_export",
            account_id or self.gmail.get_active_account_id() or "gmail",
            "正在准备批量导出 Gmail 邮件...",
            _job,
        )

    def start_dingtalk_decrypt_task(
        self, account_id: Optional[str] = None, uid: Optional[str] = None
    ) -> tuple[bool, str]:
        acc = self.dingtalk.get_account(account_id)
        if not acc:
            return False, "未检测到钉钉账号目录，请先添加目录。"

        def _job(progress: Callable[[str], None]) -> dict:
            return self.dingtalk.decrypt_account(
                account_id=acc["id"], uid=uid, progress_cb=progress
            )

        return self._start_task(
            "dingtalk_decrypt",
            acc["id"],
            f"开始解密 {acc['display_name']} ...",
            _job,
        )

    def start_dingtalk_export_task(
        self,
        out_dir: Path,
        account_id: Optional[str] = None,
        cids: Optional[list[str]] = None,
        since_ms: Optional[int] = None,
        create_zip: bool = True,
    ) -> tuple[bool, str]:
        reader, acc = self.dingtalk.get_reader(account_id)

        def _job(progress: Callable[[str], None]) -> dict:
            return reader.export_bundle(
                out_dir=out_dir,
                cids=cids,
                since_ms=since_ms,
                include_attachments=True,
                create_zip=create_zip,
                progress_cb=progress,
            )

        return self._start_task(
            "dingtalk_export",
            acc["id"],
            "正在准备导出钉钉聊天记录...",
            _job,
        )

    def start_wechat_decrypt_task(
        self,
        account_id: Optional[str] = None,
        force_rescan: bool = False,
        manual_key: str = "",
    ) -> tuple[bool, str]:
        acc = self.wechat.get_account(account_id)
        if not acc:
            return False, "未检测到微信账号目录，请先添加目录。"

        def _job(progress: Callable[[str], None]) -> dict:
            return self.wechat.decrypt_account(
                account_id=acc["id"],
                force_rescan=force_rescan,
                manual_key=manual_key,
                progress_cb=progress,
            )

        return self._start_task(
            "wechat_decrypt",
            acc["id"],
            f"开始解密 {acc['display_name']} ...",
            _job,
        )

    def start_wechat_export_task(
        self,
        out_dir: Path,
        account_id: Optional[str] = None,
        talkers: Optional[list[str]] = None,
        formats: tuple[str, ...] = ("json", "csv", "html", "markdown"),
        since: Optional[int] = None,
        until: Optional[int] = None,
        include_media: bool = True,
        create_zip: bool = True,
    ) -> tuple[bool, str]:
        reader, acc = self.wechat.get_reader(account_id)
        aes_key = self.wechat.get_image_aes_key(acc["id"])

        def _job(progress: Callable[[str], None]) -> dict:
            return export_wechat_batch_bundle(
                reader=reader,
                out_dir=out_dir,
                talkers=talkers,
                formats=formats,
                since=since,
                until=until,
                include_media=include_media,
                create_zip=create_zip,
                aes_key=aes_key,
                progress_cb=progress,
            )

        return self._start_task(
            "wechat_export",
            acc["id"],
            "正在准备导出微信聊天记录（WeFlow 多格式归档）...",
            _job,
        )

    def start_qq_extract_key_task(self, account_id: Optional[str] = None) -> tuple[bool, str]:
        acc = self.qq.get_account(account_id)
        if not acc:
            return False, "未检测到 QQ 账号目录，请先添加目录。"

        def _job(progress: Callable[[str], None]) -> dict:
            return self.qq.extract_key_for_account(account_id=acc["id"], progress_cb=progress)

        return self._start_task(
            "qq_extract_key",
            acc["id"],
            f"正在从运行中的 QQ 进程只读扫描 {acc['display_name']} 的数据库密钥...",
            _job,
        )

    def start_qq_decrypt_task(
        self,
        account_id: Optional[str] = None,
        manual_key: str = "",
    ) -> tuple[bool, str]:
        acc = self.qq.get_account(account_id)
        if not acc:
            return False, "未检测到 QQ 账号目录，请先添加目录。"

        def _job(progress: Callable[[str], None]) -> dict:
            return self.qq.decrypt_account(
                account_id=acc["id"],
                manual_key=manual_key,
                progress_cb=progress,
            )

        return self._start_task(
            "qq_decrypt",
            acc["id"],
            f"开始解密 {acc['display_name']} ...",
            _job,
        )

    def start_qq_export_task(
        self,
        out_dir: Path,
        account_id: Optional[str] = None,
        session_ids: Optional[list[str]] = None,
        formats: tuple[str, ...] = ("json", "csv", "html", "markdown"),
        include_media: bool = True,
        create_zip: bool = True,
    ) -> tuple[bool, str]:
        reader, acc = self.qq.get_reader(account_id)

        def _job(progress: Callable[[str], None]) -> dict:
            return export_qq_batch_bundle(
                reader=reader,
                out_dir=out_dir,
                session_ids=session_ids,
                formats=formats,
                include_media=include_media,
                create_zip=create_zip,
                progress_cb=progress,
            )

        return self._start_task(
            "qq_export",
            acc["id"],
            "正在准备导出 QQ 聊天记录（多格式归档）...",
            _job,
        )


def create_desktop_app(state: DesktopState) -> Flask:
    """Build the Flask app serving both the 3-column desktop UI and all JSON APIs."""
    from .desktop_ui import DESKTOP_HTML

    app = Flask(__name__)
    desktop_session_token = getattr(state, "desktop_session_token", "") or secrets.token_urlsafe(32)
    state.desktop_session_token = desktop_session_token
    app.config["DESKTOP_SESSION_TOKEN"] = desktop_session_token

    @app.before_request
    def _enforce_local_security():
        # 1. DNS rebinding protection: strictly validate Host header against loopback whitelist.
        raw_host = (request.headers.get("Host") or "").strip()
        host_port = _parse_allowed_local_host(raw_host)
        if host_port is None:
            return safe_jsonify({"error": "Forbidden: invalid Host header"}, 403)

        path = request.path or ""
        is_oauth_callback = request.method == "GET" and path == "/api/gmail/callback"

        # 2. Cross-origin / CSRF protection: validate Origin & Sec-Fetch-Site when present.
        origin = (request.headers.get("Origin") or "").strip()
        if origin:
            expected_port = state.server_port or host_port
            if not _is_allowed_local_origin(origin, expected_port=expected_port):
                return safe_jsonify({"error": "Forbidden: disallowed Origin header"}, 403)

        sec_fetch_site = (request.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sec_fetch_site == "cross-site" and not is_oauth_callback:
            return safe_jsonify({"error": "Forbidden: cross-site request blocked"}, 403)

        # 3. Internal desktop session token check for internal /api/* (excluding /api/v1/*) & /media.
        is_external_api = path == "/mcp" or path == "/api/v1" or path.startswith("/api/v1/")
        needs_internal_token = (
            (path.startswith("/api/") and not is_external_api and not is_oauth_callback)
            or path == "/media"
        )
        if needs_internal_token:
            provided = (request.headers.get(DESKTOP_SESSION_HEADER) or "").strip()
            expected = str(app.config.get("DESKTOP_SESSION_TOKEN") or "")
            if not provided or not expected or not hmac.compare_digest(provided, expected):
                return safe_jsonify(
                    {
                        "error": f"Unauthorized: missing or invalid {DESKTOP_SESSION_HEADER} header"
                    },
                    401,
                )
        return None

    @app.route("/")
    def index():
        html = render_template_string(
            DESKTOP_HTML,
            desktop_session_token=app.config["DESKTOP_SESSION_TOKEN"],
        )
        resp = Response(html, mimetype="text/html; charset=utf-8")
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Frame-Options"] = "DENY"
        return resp

    @app.route("/favicon.ico")
    def favicon():
        icon_path = get_app_icon_path(state.app_dir)
        if icon_path and icon_path.is_file():
            return send_file(str(icon_path), mimetype="image/x-icon")
        return Response(status=204)

    @app.route("/api/bootstrap")
    def api_bootstrap():
        return safe_jsonify(
            {
                "app_name": "ChatMCP",
                "accounts": state.get_accounts_snapshot(),
                "active_uid": state.active_uid,
                "wxwork_running": is_wxwork_running(),
                "app_dir": str(state.app_dir),
                "data_dir": str(state.data_root),
                "exports_dir": str(state.layout.exports_dir),
                "paths": state.layout.describe_paths(),
                "platforms": [
                    spec.to_dict(
                        data_dir=state.layout.platform_data_dir(spec.id, create=False),
                        export_dir=state.layout.platform_export_dir(spec.id, create=False),
                    )
                    for spec in list_platforms(include_planned=True)
                ],
                "has_native_dialogs": bool(state.folder_picker),
                "desktop_shell": state.get_app_settings(),
                "task": state.get_task_snapshot(),
            }
        )

    @app.route("/api/app/settings")
    def api_app_settings_get():
        return safe_jsonify({"success": True, **state.get_app_settings()})

    @app.route("/api/app/settings", methods=["POST"])
    def api_app_settings_set():
        body = request.get_json(silent=True) or {}
        try:
            res = state.update_app_settings(body)
            ok = not bool(res.get("error"))
            return safe_jsonify({"success": ok, **res}, 200 if ok else 400)
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/window/action", methods=["POST"])
    def api_window_action():
        ctrl = state.shell_controller
        if ctrl is None:
            return safe_jsonify(
                {"success": False, "error": "仅桌面窗口模式支持窗口控制"}, 400
            )
        body = request.get_json(silent=True) or {}
        action = str(body.get("action") or "").strip().lower()
        if action == "minimize":
            ctrl.minimize()
            return safe_jsonify({"success": True})
        if action == "toggle_maximize":
            maximized = ctrl.toggle_maximize()
            return safe_jsonify({"success": True, "maximized": maximized})
        if action == "close":
            ctrl.handle_close_request()
            return safe_jsonify({"success": True})
        if action == "hide_to_tray":
            ctrl.hide_to_tray(show_tip=True)
            return safe_jsonify({"success": True})
        if action == "show":
            ctrl.show_window()
            return safe_jsonify({"success": True})
        if action == "quit":
            threading.Timer(0.05, ctrl.quit_app).start()
            return safe_jsonify({"success": True})
        return safe_jsonify({"success": False, "error": f"未知窗口操作: {action}"}, 400)

    @app.route("/api/accounts/scan", methods=["POST"])
    def api_accounts_scan():
        accounts = state.refresh_accounts()
        return safe_jsonify(
            {
                "accounts": accounts,
                "active_uid": state.active_uid,
                "wxwork_running": is_wxwork_running(),
            }
        )

    @app.route("/api/accounts/resolve-names", methods=["POST"])
    def api_resolve_names():
        ok, msg = state.start_resolve_names_task()
        return safe_jsonify({"started": ok, "message": msg, "task": state.get_task_snapshot()})

    @app.route("/api/accounts/select", methods=["POST"])
    def api_select_account():
        body = request.get_json(silent=True) or {}
        uid = str(body.get("uid", "")).strip()
        if not state.select_account(uid):
            return safe_jsonify({"success": False, "error": "账号不存在"}, 404)
        return safe_jsonify(
            {
                "success": True,
                "active_uid": state.active_uid,
                "accounts": state.get_accounts_snapshot(),
                "wxwork_running": is_wxwork_running(),
            }
        )

    @app.route("/api/accounts/add", methods=["POST"])
    def api_add_account():
        body = request.get_json(silent=True) or {}
        raw_path = str(body.get("path", ""))
        ok, msg, uid = state.add_custom_account(raw_path)
        return safe_jsonify(
            {
                "success": ok,
                "message": msg,
                "uid": uid,
                "accounts": state.get_accounts_snapshot(),
                "active_uid": state.active_uid,
            },
            200 if ok else 400,
        )

    @app.route("/api/accounts/browse", methods=["POST"])
    def api_browse_account():
        if not state.folder_picker:
            return safe_jsonify({"success": False, "message": "当前运行模式不支持原生目录选择，请直接粘贴路径。"}, 400)
        chosen = state.folder_picker()
        if not chosen:
            return safe_jsonify({"success": False, "cancelled": True, "message": "已取消选择"})
        ok, msg, uid = state.add_custom_account(chosen)
        return safe_jsonify(
            {
                "success": ok,
                "message": msg,
                "uid": uid,
                "accounts": state.get_accounts_snapshot(),
                "active_uid": state.active_uid,
            },
            200 if ok else 400,
        )

    @app.route("/api/accounts/clear-cache", methods=["POST"])
    def api_clear_cache():
        body = request.get_json(silent=True) or {}
        uid = str(body.get("uid") or state.active_uid or "").strip()
        if not uid:
            return safe_jsonify({"success": False, "error": "未指定账号"}, 400)
        res = state.clear_cache(
            uid,
            clear_key=bool(body.get("clear_key", False)),
            clear_decrypted=bool(body.get("clear_decrypted", True)),
        )
        res["accounts"] = state.get_accounts_snapshot()
        return safe_jsonify(res)

    @app.route("/api/decrypt", methods=["POST"])
    def api_decrypt():
        body = request.get_json(silent=True) or {}
        uid = str(body.get("uid") or state.active_uid or "").strip()
        force_rescan = bool(body.get("force_rescan", False))
        ok, msg = state.start_decrypt_task(uid, force_rescan=force_rescan)
        return safe_jsonify({"started": ok, "message": msg, "task": state.get_task_snapshot()})

    @app.route("/api/task")
    def api_task():
        snap = state.get_task_snapshot()
        payload = {
            "task": snap,
            "wxwork_running": is_wxwork_running(),
        }
        if not snap["running"] and snap["done"]:
            payload["accounts"] = state.get_accounts_snapshot()
            payload["active_uid"] = state.active_uid
            payload["dingtalk"] = state.dingtalk.get_status()
            payload["wechat"] = state.wechat.get_status()
            payload["qq"] = state.qq.get_status()
        return safe_jsonify(payload)

    @app.route("/api/open-data-dir", methods=["POST"])
    def api_open_data_dir():
        try:
            if os.name == "nt":
                os.startfile(str(state.data_root))
            return safe_jsonify({"success": True, "path": str(state.data_root)})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 500)

    @app.route("/api/open-export-dir", methods=["POST"])
    def api_open_export_dir():
        body = request.get_json(silent=True) or {}
        platform = str(body.get("platform", "")).strip().lower()
        target = state.layout.platform_export_dir(platform) if platform else state.layout.exports_dir
        target.mkdir(parents=True, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(str(target))
            return safe_jsonify({"success": True, "path": str(target)})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 500)

    def _pick_save_for_platform(platform: str, default_filename: str) -> Optional[str]:
        if not state.save_file_picker:
            return None
        default_dir = str(state.layout.platform_export_dir(platform, create=True))
        try:
            return state.save_file_picker(default_filename, default_dir)
        except TypeError:
            return state.save_file_picker(default_filename)

    def _pick_folder_for_platform(platform: Optional[str] = None) -> Optional[str]:
        if not state.folder_picker:
            return None
        default_dir = str(state.layout.platform_export_dir(platform, create=True)) if platform else ""
        try:
            return state.folder_picker(default_dir) if default_dir else state.folder_picker()
        except TypeError:
            return state.folder_picker()

    # ------------------------------------------------------------------
    # Scheduled Read-Only Change-Detection Sync APIs
    # ------------------------------------------------------------------

    @app.route("/api/sync/config")
    def api_sync_config_get():
        return safe_jsonify(state.get_sync_state())

    @app.route("/api/sync/config", methods=["POST"])
    def api_sync_config_set():
        body = request.get_json(silent=True) or {}
        try:
            res = state.save_sync_config(
                enabled=bool(body.get("enabled", True)),
                interval_minutes=int(body.get("interval_minutes", 60)),
                start_hour=int(body.get("start_hour", 8)),
                end_hour=int(body.get("end_hour", 22)),
            )
            return safe_jsonify({"success": True, **res})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/sync/check-now", methods=["POST"])
    def api_sync_check_now():
        res = state.run_change_check_and_sync(respect_window=False)
        return safe_jsonify(
            {
                "success": True,
                **res,
                "sync": state.get_sync_state(),
                "accounts": state.get_accounts_snapshot(),
            }
        )

    # ------------------------------------------------------------------
    # Chat browsing & export APIs
    # ------------------------------------------------------------------

    def _is_allowed_wecom_media(path: str, reader: WeComReader) -> bool:
        full = os.path.normpath(path)
        full_low = full.lower()
        uid_dir = os.path.normpath(os.path.dirname(os.path.normpath(reader.db_dir)))
        if full_low.startswith(uid_dir.lower() + os.sep):
            return True
        # Also allow original local file paths explicitly recorded in WeCom CacheMapping
        try:
            cmap = reader._load_cache_mapping()
            for _mtype, fname in cmap.values():
                if os.path.normpath(fname).lower() == full_low:
                    return True
        except Exception:
            pass
        return False

    @app.route("/media")
    def media():
        path = request.args.get("path", "")
        r = state.reader
        if not r or not r.db_dir:
            return "not configured", 404
        full = os.path.normpath(path)
        if not _is_allowed_wecom_media(full, r):
            return "forbidden", 403
        if not os.path.isfile(full):
            return "not found", 404
        as_att = request.args.get("download") == "1"
        dname = request.args.get("name") or os.path.basename(full)
        return send_file(full, as_attachment=as_att, download_name=dname)

    @app.route("/api/media-save", methods=["POST"])
    def api_media_save():
        body = request.get_json(silent=True) or {}
        raw_path = str(body.get("path", "")).strip()
        source = str(body.get("source", "wecom")).strip().lower()
        name_hint = str(body.get("name", "")).strip()
        if not raw_path:
            return safe_jsonify({"success": False, "error": "缺少文件路径"}, 400)
        full = os.path.normpath(raw_path)
        if not os.path.isfile(full):
            return safe_jsonify({"success": False, "error": "本地文件不存在或已被清理"}, 404)
        if source == "wecom":
            r = state.reader
            if not r or not r.db_dir or not _is_allowed_wecom_media(full, r):
                return safe_jsonify({"success": False, "error": "无权访问该文件"}, 403)
        elif source == "wechat":
            acc = state.wechat.get_account()
            if not acc or not acc.get("data_dir"):
                return safe_jsonify({"success": False, "error": "微信账号未就绪"}, 403)
            wroot = os.path.normpath(acc["data_dir"]).lower()
            if not full.lower().startswith(wroot + os.sep):
                return safe_jsonify({"success": False, "error": "无权访问该文件"}, 403)
        elif source == "qq":
            acc = state.qq.get_account()
            if not acc or not acc.get("account_dir"):
                return safe_jsonify({"success": False, "error": "QQ 账号未就绪"}, 403)
            qroot = os.path.normpath(acc["account_dir"]).lower()
            if not full.lower().startswith(qroot + os.sep):
                return safe_jsonify({"success": False, "error": "无权访问该文件"}, 403)
        fname = name_hint or os.path.basename(full)
        if state.save_file_picker:
            out_path = state.save_file_picker(fname)
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                shutil.copy2(full, out_path)
                return safe_jsonify({"success": True, "path": out_path})
            except OSError as exc:
                return safe_jsonify({"success": False, "error": f"保存失败：{exc}"}, 500)
        return safe_jsonify({"success": False, "fallback_download": True})

    @app.route("/api/sessions")
    def api_sessions():
        r = state.reader
        if not r:
            return safe_jsonify({"count": 0, "sessions": []})
        keyword = request.args.get("keyword") or None
        limit = int(request.args.get("limit", 500))
        sessions = r.list_sessions(limit=limit, keyword=keyword)
        return safe_jsonify({"count": len(sessions), "sessions": sessions})

    @app.route("/api/messages")
    def api_messages():
        r = state.reader
        if not r:
            return safe_jsonify({"count": 0, "messages": []})
        session_id = request.args.get("session_id")
        if not session_id:
            return safe_jsonify({"error": "session_id required"}, 400)
        limit = int(request.args.get("limit", 50))
        offset = int(request.args.get("offset", 0))
        messages = r.get_messages(session_id, limit=limit, offset=offset)
        return safe_jsonify({"count": len(messages), "messages": messages})

    @app.route("/api/search")
    def api_search():
        r = state.reader
        if not r:
            return safe_jsonify({"count": 0, "results": []})
        keyword = request.args.get("q", "").strip()
        if not keyword:
            return safe_jsonify({"count": 0, "results": []})
        session_id = request.args.get("session_id") or None
        limit = int(request.args.get("limit", 100))
        results = r.search_messages(keyword, conversation_id=session_id, limit=limit)
        return safe_jsonify({"count": len(results), "results": results})

    @app.route("/api/search-all")
    def api_search_all():
        keyword = (request.args.get("keyword") or request.args.get("q") or "").strip()
        if not keyword:
            return safe_jsonify({"keyword": "", "total": 0, "warnings": [], "items": []})
        try:
            limit_per_source = int(
                request.args.get("limit_per_source") or request.args.get("limit") or 15
            )
        except ValueError:
            limit_per_source = 15
        try:
            res = state.ai_tools.comm_search_all(
                {
                    "keyword": keyword,
                    "limit_per_source": limit_per_source,
                    "uid": request.args.get("uid"),
                    "account_id": request.args.get("account_id"),
                    "gmail_account_id": request.args.get("gmail_account_id"),
                }
            )
            return safe_jsonify(res)
        except Exception as exc:
            return safe_jsonify(
                {"keyword": keyword, "total": 0, "warnings": [str(exc)], "items": []},
                400,
            )

    def _build_session_csv(session_id: str) -> bytes:
        return build_wecom_session_csv(state.reader, session_id)

    @app.route("/api/export")
    def api_export():
        session_id = request.args.get("session_id")
        if not session_id:
            return safe_jsonify({"error": "session_id required"}, 400)
        name = request.args.get("name", session_id)
        safe_name = sanitize_filename(name, fallback="chat")
        data = _build_session_csv(session_id)
        filename = f"{safe_name}.csv"
        resp = Response(data, mimetype="text/csv; charset=utf-8")
        resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
        return resp

    @app.route("/api/export-save", methods=["POST"])
    def api_export_save():
        body = request.get_json(silent=True) or {}
        session_id = str(body.get("session_id", "")).strip()
        name = str(body.get("name", session_id))
        if not session_id:
            return safe_jsonify({"success": False, "error": "未选择会话"}, 400)
        safe_name = sanitize_filename(name, fallback="chat")
        default_filename = f"{safe_name}.csv"

        if state.save_file_picker:
            out_path = _pick_save_for_platform("wecom", default_filename)
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            data = _build_session_csv(session_id)
            try:
                Path(out_path).write_bytes(data)
                return safe_jsonify({"success": True, "path": out_path})
            except OSError as exc:
                return safe_jsonify({"success": False, "error": f"保存失败：{exc}"}, 500)
        return safe_jsonify({"success": False, "fallback_download": True})

    def _build_session_zip(session_id: str, session_name: str) -> tuple[bytes, dict]:
        return build_wecom_session_zip(state.reader, session_id, session_name)

    @app.route("/api/export-zip")
    def api_export_zip_get():
        session_id = request.args.get("session_id")
        if not session_id:
            return safe_jsonify({"error": "session_id required"}, 400)
        name = request.args.get("name", session_id)
        safe_name = sanitize_filename(name, fallback="chat")
        data, _ = _build_session_zip(session_id, name)
        resp = Response(data, mimetype="application/zip")
        resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(safe_name + '.zip')}"
        return resp

    @app.route("/api/export-zip-save", methods=["POST"])
    def api_export_zip_save():
        body = request.get_json(silent=True) or {}
        session_id = str(body.get("session_id", "")).strip()
        name = str(body.get("name", session_id))
        if not session_id:
            return safe_jsonify({"success": False, "error": "未选择会话"}, 400)
        safe_name = sanitize_filename(name, fallback="chat")
        if state.save_file_picker:
            out_path = _pick_save_for_platform("wecom", f"{safe_name}.zip")
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                data, stats = _build_session_zip(session_id, name)
                Path(out_path).write_bytes(data)
                return safe_jsonify({"success": True, "path": out_path, **stats})
            except OSError as exc:
                return safe_jsonify({"success": False, "error": f"保存失败：{exc}"}, 500)
        return safe_jsonify({"success": False, "fallback_download": True})

    def _default_mail_callback() -> str:
        if state.server_port:
            return f"http://localhost:{state.server_port}/api/mail/callback"
        return request.host_url.rstrip("/") + "/api/mail/callback"

    def _default_gmail_callback() -> str:
        if state.server_port:
            return f"http://127.0.0.1:{state.server_port}/api/gmail/callback"
        return request.host_url.rstrip("/") + "/api/gmail/callback"

    @app.route("/api/open-url", methods=["POST"])
    def api_open_url():
        body = request.get_json(silent=True) or {}
        url = str(body.get("url", "")).strip()
        if not (url.startswith("https://") or url.startswith("http://")):
            return safe_jsonify({"success": False, "error": "无效链接"}, 400)
        try:
            webbrowser.open(url)
            return safe_jsonify({"success": True})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 500)

    # ------------------------------------------------------------------
    # QQ Mail APIs (IMAP4_SSL + Authorization Code)
    # ------------------------------------------------------------------

    @app.route("/api/mail/status")
    def api_mail_status():
        return safe_jsonify(state.mail.get_status())

    @app.route("/api/mail/login", methods=["POST"])
    def api_mail_login():
        body = request.get_json(silent=True) or {}
        try:
            rec = state.mail.login_account(
                email_addr=str(body.get("email", "")),
                auth_code=str(body.get("auth_code", "")),
                display_name=str(body.get("display_name", "")),
                preset=str(body.get("preset", "qq")),
                imap_host=str(body.get("imap_host", "")),
                imap_port=int(body.get("imap_port") or 993),
            )
            return safe_jsonify(
                {
                    "success": True,
                    "account": rec,
                    "status": state.mail.get_status(),
                }
            )
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/mail/accounts/select", methods=["POST"])
    def api_mail_select_account():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id", "")).strip()
        if not state.mail.select_account(aid):
            return safe_jsonify({"success": False, "error": "邮箱账号不存在"}, 404)
        return safe_jsonify({"success": True, "status": state.mail.get_status()})

    @app.route("/api/mail/accounts/logout", methods=["POST"])
    def api_mail_logout():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id", "")).strip() or None
        state.mail.sign_out(aid)
        return safe_jsonify({"success": True, "status": state.mail.get_status()})

    @app.route("/api/mail/folders")
    def api_mail_folders():
        try:
            aid = request.args.get("account_id") or None
            use_cache = request.args.get("cached") == "1"
            folders = state.mail.list_folders(account_id=aid, use_cache=use_cache)
            return safe_jsonify({"success": True, "folders": folders})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/mail/messages")
    def api_mail_messages():
        try:
            aid = request.args.get("account_id") or None
            folder_id = request.args.get("folder_id", "inbox")
            search = request.args.get("q") or None
            top = min(100, max(1, int(request.args.get("top", 30))))
            skip = max(0, int(request.args.get("skip", 0)))
            next_link = request.args.get("next_link") or None
            use_cache = request.args.get("cached") == "1"
            res = state.mail.list_messages(
                account_id=aid,
                folder_id=folder_id,
                search=search,
                top=top,
                skip=skip,
                next_link=next_link,
                use_cache=use_cache,
            )
            res["success"] = True
            return safe_jsonify(res)
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/mail/message")
    def api_mail_message_detail():
        msg_id = request.args.get("id", "").strip()
        if not msg_id:
            return safe_jsonify({"success": False, "error": "缺少邮件 id"}, 400)
        try:
            aid = request.args.get("account_id") or None
            use_cache = request.args.get("refresh") != "1"
            detail = state.mail.get_message(msg_id, account_id=aid, use_cache=use_cache)
            return safe_jsonify({"success": True, "message": detail})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/mail/eml")
    def api_mail_eml_download():
        msg_id = request.args.get("id", "").strip()
        subject = request.args.get("subject", "email")
        if not msg_id:
            return safe_jsonify({"error": "missing id"}, 400)
        try:
            raw = state.mail.download_eml(msg_id, account_id=request.args.get("account_id") or None)
            safe_name = "".join(c if c not in r'\/:*?"<>|' else "_" for c in subject).strip()[:60] or "email"
            resp = Response(raw, mimetype="message/rfc822")
            resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(safe_name + '.eml')}"
            return resp
        except Exception as exc:
            return safe_jsonify({"error": str(exc)}, 400)

    @app.route("/api/mail/eml-save", methods=["POST"])
    def api_mail_eml_save():
        body = request.get_json(silent=True) or {}
        msg_id = str(body.get("id", "")).strip()
        subject = str(body.get("subject", "email"))
        if not msg_id:
            return safe_jsonify({"success": False, "error": "缺少邮件 id"}, 400)
        safe_name = "".join(c if c not in r'\/:*?"<>|' else "_" for c in subject).strip()[:60] or "email"
        default_name = f"{safe_name}.eml"
        if state.save_file_picker:
            out_path = _pick_save_for_platform("mail", default_name)
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                raw = state.mail.download_eml(msg_id, account_id=body.get("account_id") or None)
                Path(out_path).write_bytes(raw)
                return safe_jsonify({"success": True, "path": out_path})
            except Exception as exc:
                return safe_jsonify({"success": False, "error": str(exc)}, 400)
        return safe_jsonify({"success": False, "fallback_download": True})

    @app.route("/api/mail/attachment")
    def api_mail_attachment_download():
        msg_id = request.args.get("message_id", "").strip()
        att_id = request.args.get("attachment_id", "").strip()
        if not msg_id or not att_id:
            return safe_jsonify({"error": "missing params"}, 400)
        try:
            fname, ctype, raw = state.mail.download_attachment(
                msg_id, att_id, account_id=request.args.get("account_id") or None
            )
            resp = Response(raw, mimetype=ctype)
            resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(fname)}"
            return resp
        except Exception as exc:
            return safe_jsonify({"error": str(exc)}, 400)

    @app.route("/api/mail/attachment-save", methods=["POST"])
    def api_mail_attachment_save():
        body = request.get_json(silent=True) or {}
        msg_id = str(body.get("message_id", "")).strip()
        att_id = str(body.get("attachment_id", "")).strip()
        fname_hint = str(body.get("name", "attachment"))
        if not msg_id or not att_id:
            return safe_jsonify({"success": False, "error": "缺少附件参数"}, 400)
        if state.save_file_picker:
            out_path = _pick_save_for_platform("mail", fname_hint)
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                _, _, raw = state.mail.download_attachment(
                    msg_id, att_id, account_id=body.get("account_id") or None
                )
                Path(out_path).write_bytes(raw)
                return safe_jsonify({"success": True, "path": out_path})
            except Exception as exc:
                return safe_jsonify({"success": False, "error": str(exc)}, 400)
        return safe_jsonify({"success": False, "fallback_download": True})

    @app.route("/api/mail/export-csv")
    def api_mail_export_csv_get():
        folder_id = request.args.get("folder_id", "inbox")
        folder_name = request.args.get("folder_name", "outlook")
        search = request.args.get("q") or None
        limit = min(500, max(1, int(request.args.get("limit", 200))))
        try:
            data, _ = state.mail.build_messages_csv(
                account_id=request.args.get("account_id") or None,
                folder_id=folder_id,
                search=search,
                limit=limit,
            )
            safe_name = "".join(c if c not in r'\/:*?"<>|' else "_" for c in folder_name).strip() or "outlook"
            resp = Response(data, mimetype="text/csv; charset=utf-8")
            resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(safe_name + '.csv')}"
            return resp
        except Exception as exc:
            return safe_jsonify({"error": str(exc)}, 400)

    @app.route("/api/mail/export-csv-save", methods=["POST"])
    def api_mail_export_csv_save():
        body = request.get_json(silent=True) or {}
        folder_id = str(body.get("folder_id", "inbox"))
        folder_name = str(body.get("folder_name", "outlook"))
        search = str(body.get("q", "")).strip() or None
        limit = min(500, max(1, int(body.get("limit", 200))))
        safe_name = sanitize_filename(folder_name, fallback="mail")
        if state.save_file_picker:
            out_path = _pick_save_for_platform("mail", f"{safe_name}.csv")
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                data, cnt = state.mail.build_messages_csv(
                    account_id=body.get("account_id") or None,
                    folder_id=folder_id,
                    search=search,
                    limit=limit,
                )
                Path(out_path).write_bytes(data)
                return safe_jsonify({"success": True, "path": out_path, "count": cnt})
            except Exception as exc:
                return safe_jsonify({"success": False, "error": str(exc)}, 400)
        return safe_jsonify({"success": False, "fallback_download": True})

    @app.route("/api/mail/export-batch", methods=["POST"])
    def api_mail_export_batch():
        body = request.get_json(silent=True) or {}
        folder_id = str(body.get("folder_id", "inbox"))
        search = str(body.get("q", "")).strip() or None
        limit = min(200, max(1, int(body.get("limit", 50))))
        out_dir_str = str(body.get("out_dir", "")).strip()

        if not out_dir_str:
            if state.folder_picker:
                chosen = _pick_folder_for_platform("mail")
                if not chosen:
                    return safe_jsonify({"started": False, "cancelled": True})
                out_dir_str = str(state.layout.make_export_run_dir("mail", prefix="batch", base_dir=Path(chosen)))
            else:
                out_dir_str = str(state.layout.make_export_run_dir("mail", prefix="batch"))

        ok, msg = state.start_mail_batch_export_task(
            out_dir=Path(out_dir_str),
            account_id=body.get("account_id") or None,
            folder_id=folder_id,
            search=search,
            limit=limit,
        )
        return safe_jsonify(
            {"started": ok, "message": msg, "out_dir": out_dir_str, "task": state.get_task_snapshot()}
        )

    # ------------------------------------------------------------------
    # Gmail (谷歌邮箱 — App Password IMAP4_SSL & Google OAuth 2.0 REST API)
    # ------------------------------------------------------------------

    @app.route("/api/gmail/status")
    def api_gmail_status():
        return safe_jsonify(state.gmail.get_status(default_callback_url=_default_gmail_callback()))

    @app.route("/api/gmail/login-imap", methods=["POST"])
    def api_gmail_login_imap():
        body = request.get_json(silent=True) or {}
        try:
            rec = state.gmail.login_imap_account(
                email_addr=str(body.get("email", "")),
                app_password=str(body.get("app_password", "")),
                display_name=str(body.get("display_name", "")),
                proxy_url=str(body.get("proxy_url", "")),
                imap_host=str(body.get("imap_host", "") or "imap.gmail.com"),
                imap_port=int(body.get("imap_port") or 993),
            )
            return safe_jsonify(
                {
                    "success": True,
                    "account": rec,
                    "status": state.gmail.get_status(default_callback_url=_default_gmail_callback()),
                }
            )
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/gmail/oauth/config", methods=["POST"])
    def api_gmail_oauth_config():
        body = request.get_json(silent=True) or {}
        try:
            cfg = state.gmail.save_oauth_config(
                client_id=str(body.get("client_id", "")),
                client_secret=str(body.get("client_secret", "")),
                credentials_json=str(body.get("credentials_json", "")),
                proxy_url=body.get("proxy_url"),
            )
            return safe_jsonify(
                {
                    "success": True,
                    "oauth_config": cfg,
                    "status": state.gmail.get_status(default_callback_url=_default_gmail_callback()),
                }
            )
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/gmail/oauth/start", methods=["POST"])
    def api_gmail_oauth_start():
        body = request.get_json(silent=True) or {}
        try:
            flow = state.gmail.start_oauth_browser_auth(
                default_callback_url=_default_gmail_callback(),
                proxy_url=body.get("proxy_url"),
            )
            if body.get("open_browser", True) and flow.get("auth_url"):
                try:
                    webbrowser.open(flow["auth_url"])
                except Exception:
                    pass
            return safe_jsonify(
                {
                    "success": True,
                    "auth_flow": flow,
                    "status": state.gmail.get_status(default_callback_url=_default_gmail_callback()),
                }
            )
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/gmail/oauth/cancel", methods=["POST"])
    def api_gmail_oauth_cancel():
        flow = state.gmail.cancel_oauth()
        return safe_jsonify({"success": True, "auth_flow": flow})

    @app.route("/api/gmail/callback")
    def api_gmail_callback():
        ok, msg = state.gmail.handle_oauth_callback(
            code=request.args.get("code", ""),
            state=request.args.get("state", ""),
            error=request.args.get("error", ""),
            error_description=request.args.get("error_description", ""),
        )
        title = "Gmail 授权成功" if ok else "Gmail 授权失败"
        color = "#10b981" if ok else "#ef4444"
        badge = "✓" if ok else "✕"
        tpl = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{{ title }} · ChatMCP</title>
<style>
body{font-family:-apple-system,"Microsoft YaHei UI",sans-serif;background:#0f172a;color:#e2e8f0;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;}
.card{background:#1e293b;border:1px solid #334155;border-radius:16px;padding:32px 36px;max-width:480px;text-align:center;box-shadow:0 20px 50px rgba(0,0,0,.35);}
.ico{width:54px;height:54px;border-radius:50%;background:{{ color }};color:#fff;font-size:28px;font-weight:700;display:inline-flex;align-items:center;justify-content:center;margin-bottom:14px;}
h2{margin:0 0 10px;font-size:20px;}
p{margin:0 0 16px;color:#cbd5e1;font-size:14px;line-height:1.6;word-break:break-word;}
.hint{font-size:12px;color:#94a3b8;}
</style></head><body>
<div class="card">
  <div class="ico">{{ badge }}</div>
  <h2>{{ title }}</h2>
  <p>{{ msg }}</p>
  <div class="hint">现在可以关闭此浏览器标签页并返回 ChatMCP 桌面工作台。</div>
</div></body></html>"""
        return render_template_string(tpl, title=title, color=color, badge=badge, msg=msg), (200 if ok else 400)

    @app.route("/api/gmail/proxy", methods=["POST"])
    def api_gmail_proxy():
        body = request.get_json(silent=True) or {}
        proxy = state.gmail.set_default_proxy(str(body.get("proxy_url", "")))
        return safe_jsonify(
            {
                "success": True,
                "proxy_url": proxy,
                "status": state.gmail.get_status(default_callback_url=_default_gmail_callback()),
            }
        )

    @app.route("/api/gmail/accounts/select", methods=["POST"])
    def api_gmail_select_account():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id", "")).strip()
        if not state.gmail.select_account(aid):
            return safe_jsonify({"success": False, "error": "Gmail 账号不存在"}, 404)
        return safe_jsonify(
            {"success": True, "status": state.gmail.get_status(default_callback_url=_default_gmail_callback())}
        )

    @app.route("/api/gmail/accounts/logout", methods=["POST"])
    def api_gmail_logout():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id", "")).strip() or None
        state.gmail.sign_out(aid)
        return safe_jsonify(
            {"success": True, "status": state.gmail.get_status(default_callback_url=_default_gmail_callback())}
        )

    @app.route("/api/gmail/folders")
    def api_gmail_folders():
        try:
            aid = request.args.get("account_id") or None
            use_cache = request.args.get("cached") == "1"
            folders = state.gmail.list_folders(account_id=aid, use_cache=use_cache)
            return safe_jsonify({"success": True, "folders": folders})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/gmail/messages")
    def api_gmail_messages():
        try:
            aid = request.args.get("account_id") or None
            folder_id = request.args.get("folder_id", "INBOX")
            search = request.args.get("q") or None
            top = min(100, max(1, int(request.args.get("top", 30))))
            skip = max(0, int(request.args.get("skip", 0)))
            next_link = request.args.get("next_link") or None
            use_cache = request.args.get("cached") == "1"
            res = state.gmail.list_messages(
                account_id=aid,
                folder_id=folder_id,
                search=search,
                top=top,
                skip=skip,
                next_link=next_link,
                use_cache=use_cache,
            )
            res["success"] = True
            return safe_jsonify(res)
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/gmail/message")
    def api_gmail_message_detail():
        msg_id = request.args.get("id", "").strip()
        if not msg_id:
            return safe_jsonify({"success": False, "error": "缺少邮件 id"}, 400)
        try:
            aid = request.args.get("account_id") or None
            use_cache = request.args.get("refresh") != "1"
            detail = state.gmail.get_message(msg_id, account_id=aid, use_cache=use_cache)
            return safe_jsonify({"success": True, "message": detail})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/gmail/eml")
    def api_gmail_eml_download():
        msg_id = request.args.get("id", "").strip()
        subject = request.args.get("subject", "gmail")
        if not msg_id:
            return safe_jsonify({"error": "missing id"}, 400)
        try:
            raw = state.gmail.download_eml(msg_id, account_id=request.args.get("account_id") or None)
            safe_name = sanitize_filename(subject, fallback="gmail", max_len=60)
            resp = Response(raw, mimetype="message/rfc822")
            resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(safe_name + '.eml')}"
            return resp
        except Exception as exc:
            return safe_jsonify({"error": str(exc)}, 400)

    @app.route("/api/gmail/eml-save", methods=["POST"])
    def api_gmail_eml_save():
        body = request.get_json(silent=True) or {}
        msg_id = str(body.get("id", "")).strip()
        subject = str(body.get("subject", "gmail"))
        if not msg_id:
            return safe_jsonify({"success": False, "error": "缺少邮件 id"}, 400)
        default_name = f"{sanitize_filename(subject, fallback='gmail', max_len=60)}.eml"
        if state.save_file_picker:
            out_path = _pick_save_for_platform("gmail", default_name)
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                raw = state.gmail.download_eml(msg_id, account_id=body.get("account_id") or None)
                Path(out_path).write_bytes(raw)
                return safe_jsonify({"success": True, "path": out_path})
            except Exception as exc:
                return safe_jsonify({"success": False, "error": str(exc)}, 400)
        return safe_jsonify({"success": False, "fallback_download": True})

    @app.route("/api/gmail/attachment")
    def api_gmail_attachment_download():
        msg_id = request.args.get("message_id", "").strip()
        att_id = request.args.get("attachment_id", "").strip()
        name_hint = request.args.get("name", "attachment")
        if not msg_id or not att_id:
            return safe_jsonify({"error": "missing params"}, 400)
        try:
            fname, ctype, raw = state.gmail.download_attachment(
                msg_id,
                att_id,
                account_id=request.args.get("account_id") or None,
                filename_hint=name_hint,
            )
            resp = Response(raw, mimetype=ctype)
            resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(fname)}"
            return resp
        except Exception as exc:
            return safe_jsonify({"error": str(exc)}, 400)

    @app.route("/api/gmail/attachment-save", methods=["POST"])
    def api_gmail_attachment_save():
        body = request.get_json(silent=True) or {}
        msg_id = str(body.get("message_id", "")).strip()
        att_id = str(body.get("attachment_id", "")).strip()
        fname_hint = str(body.get("name", "attachment"))
        if not msg_id or not att_id:
            return safe_jsonify({"success": False, "error": "缺少附件参数"}, 400)
        if state.save_file_picker:
            out_path = _pick_save_for_platform("gmail", fname_hint)
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                _, _, raw = state.gmail.download_attachment(
                    msg_id,
                    att_id,
                    account_id=body.get("account_id") or None,
                    filename_hint=fname_hint,
                )
                Path(out_path).write_bytes(raw)
                return safe_jsonify({"success": True, "path": out_path})
            except Exception as exc:
                return safe_jsonify({"success": False, "error": str(exc)}, 400)
        return safe_jsonify({"success": False, "fallback_download": True})

    @app.route("/api/gmail/export-csv")
    def api_gmail_export_csv_get():
        folder_id = request.args.get("folder_id", "INBOX")
        folder_name = request.args.get("folder_name", "gmail")
        search = request.args.get("q") or None
        limit = min(500, max(1, int(request.args.get("limit", 200))))
        try:
            data, _ = state.gmail.build_messages_csv(
                account_id=request.args.get("account_id") or None,
                folder_id=folder_id,
                search=search,
                limit=limit,
            )
            safe_name = sanitize_filename(folder_name, fallback="gmail")
            resp = Response(data, mimetype="text/csv; charset=utf-8")
            resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(safe_name + '.csv')}"
            return resp
        except Exception as exc:
            return safe_jsonify({"error": str(exc)}, 400)

    @app.route("/api/gmail/export-csv-save", methods=["POST"])
    def api_gmail_export_csv_save():
        body = request.get_json(silent=True) or {}
        folder_id = str(body.get("folder_id", "INBOX"))
        folder_name = str(body.get("folder_name", "gmail"))
        search = str(body.get("q", "")).strip() or None
        limit = min(500, max(1, int(body.get("limit", 200))))
        safe_name = sanitize_filename(folder_name, fallback="gmail")
        if state.save_file_picker:
            out_path = _pick_save_for_platform("gmail", f"{safe_name}.csv")
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                data, cnt = state.gmail.build_messages_csv(
                    account_id=body.get("account_id") or None,
                    folder_id=folder_id,
                    search=search,
                    limit=limit,
                )
                Path(out_path).write_bytes(data)
                return safe_jsonify({"success": True, "path": out_path, "count": cnt})
            except Exception as exc:
                return safe_jsonify({"success": False, "error": str(exc)}, 400)
        return safe_jsonify({"success": False, "fallback_download": True})

    @app.route("/api/gmail/export-batch", methods=["POST"])
    def api_gmail_export_batch():
        body = request.get_json(silent=True) or {}
        folder_id = str(body.get("folder_id", "INBOX"))
        search = str(body.get("q", "")).strip() or None
        limit = min(200, max(1, int(body.get("limit", 50))))
        out_dir_str = str(body.get("out_dir", "")).strip()

        if not out_dir_str:
            if state.folder_picker:
                chosen = _pick_folder_for_platform("gmail")
                if not chosen:
                    return safe_jsonify({"started": False, "cancelled": True})
                out_dir_str = str(state.layout.make_export_run_dir("gmail", prefix="batch", base_dir=Path(chosen)))
            else:
                out_dir_str = str(state.layout.make_export_run_dir("gmail", prefix="batch"))

        ok, msg = state.start_gmail_batch_export_task(
            out_dir=Path(out_dir_str),
            account_id=body.get("account_id") or None,
            folder_id=folder_id,
            search=search,
            limit=limit,
        )
        return safe_jsonify(
            {"started": ok, "message": msg, "out_dir": out_dir_str, "task": state.get_task_snapshot()}
        )

    # ------------------------------------------------------------------
    # DingTalk (钉钉 V2/V3) Chat Decryption, Browsing & Export APIs
    # ------------------------------------------------------------------

    @app.route("/api/dingtalk/status")
    def api_dingtalk_status():
        return safe_jsonify(state.dingtalk.get_status())

    @app.route("/api/dingtalk/scan", methods=["POST"])
    def api_dingtalk_scan():
        state.dingtalk.refresh_accounts()
        return safe_jsonify({"success": True, **state.dingtalk.get_status()})

    @app.route("/api/dingtalk/accounts/select", methods=["POST"])
    def api_dingtalk_select():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id", "")).strip()
        if not state.dingtalk.select_account(aid):
            return safe_jsonify({"success": False, "error": "钉钉账号不存在"}, 404)
        return safe_jsonify({"success": True, **state.dingtalk.get_status()})

    @app.route("/api/dingtalk/accounts/add", methods=["POST"])
    def api_dingtalk_add():
        body = request.get_json(silent=True) or {}
        ok, msg, aid = state.dingtalk.add_custom_account(
            str(body.get("path", "")), uid=str(body.get("uid", ""))
        )
        return safe_jsonify(
            {"success": ok, "message": msg, "account_id": aid, **state.dingtalk.get_status()},
            200 if ok else 400,
        )

    @app.route("/api/dingtalk/accounts/browse", methods=["POST"])
    def api_dingtalk_browse():
        if not state.folder_picker:
            return safe_jsonify(
                {"success": False, "message": "当前模式不支持原生目录选择，请粘贴路径。"}, 400
            )
        chosen = state.folder_picker()
        if not chosen:
            return safe_jsonify({"success": False, "cancelled": True})
        ok, msg, aid = state.dingtalk.add_custom_account(chosen)
        return safe_jsonify(
            {"success": ok, "message": msg, "account_id": aid, **state.dingtalk.get_status()},
            200 if ok else 400,
        )

    @app.route("/api/dingtalk/accounts/uid", methods=["POST"])
    def api_dingtalk_set_uid():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id") or state.dingtalk.active_id or "").strip()
        uid = str(body.get("uid", "")).strip()
        ok, msg = state.dingtalk.set_account_uid(aid, uid)
        return safe_jsonify(
            {"success": ok, "message": msg, **state.dingtalk.get_status()}, 200 if ok else 400
        )

    @app.route("/api/dingtalk/accounts/clear-cache", methods=["POST"])
    def api_dingtalk_clear_cache():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id") or state.dingtalk.active_id or "").strip()
        res = state.dingtalk.clear_cache(aid)
        return safe_jsonify({**res, **state.dingtalk.get_status()})

    @app.route("/api/dingtalk/decrypt", methods=["POST"])
    def api_dingtalk_decrypt():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id") or state.dingtalk.active_id or "").strip() or None
        uid = str(body.get("uid", "")).strip() or None
        ok, msg = state.start_dingtalk_decrypt_task(account_id=aid, uid=uid)
        return safe_jsonify({"started": ok, "message": msg, "task": state.get_task_snapshot()})

    @app.route("/api/dingtalk/sessions")
    def api_dingtalk_sessions():
        try:
            reader, _ = state.dingtalk.get_reader(request.args.get("account_id") or None)
            keyword = request.args.get("keyword") or None
            conv_type = request.args.get("type") or None
            limit = min(1000, max(1, int(request.args.get("limit", 500))))
            offset = max(0, int(request.args.get("offset", 0)))
            res = reader.list_conversations(
                limit=limit, offset=offset, keyword=keyword, conv_type=conv_type
            )
            return safe_jsonify({"success": True, **res})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc), "count": 0, "conversations": []})

    @app.route("/api/dingtalk/messages")
    def api_dingtalk_messages():
        cid = request.args.get("cid", "").strip()
        if not cid:
            return safe_jsonify({"success": False, "error": "cid required"}, 400)
        try:
            reader, _ = state.dingtalk.get_reader(request.args.get("account_id") or None)
            limit = min(200, max(1, int(request.args.get("limit", 50))))
            offset = max(0, int(request.args.get("offset", 0)))
            res = reader.get_messages(cid, limit=limit, offset=offset)
            return safe_jsonify({"success": True, **res})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc), "count": 0, "messages": []}, 400)

    @app.route("/api/dingtalk/search")
    def api_dingtalk_search():
        q = request.args.get("q", "").strip()
        if not q:
            return safe_jsonify({"success": True, "count": 0, "results": []})
        try:
            reader, _ = state.dingtalk.get_reader(request.args.get("account_id") or None)
            cid = request.args.get("cid") or None
            limit = min(200, max(1, int(request.args.get("limit", 100))))
            results = reader.search_messages(q, cid=cid, limit=limit)
            return safe_jsonify({"success": True, "count": len(results), "results": results})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc), "count": 0, "results": []}, 400)

    @app.route("/api/dingtalk/media")
    def api_dingtalk_media():
        raw_path = request.args.get("path", "").strip()
        if not raw_path:
            return "missing path", 400
        full = os.path.normpath(raw_path)
        if not os.path.isfile(full):
            return "not found", 404
        # Allow files inside active DingTalk data_dir or user's Downloads/Documents
        acc = state.dingtalk.get_account()
        allowed_roots = []
        if acc and acc.get("data_dir"):
            allowed_roots.append(os.path.normpath(acc["data_dir"]).lower())
        home = str(Path.home())
        for sub in ("Downloads", "Documents", "Desktop"):
            allowed_roots.append(os.path.normpath(os.path.join(home, sub)).lower())
        full_low = full.lower()
        if not any(full_low.startswith(r + os.sep) for r in allowed_roots):
            return "forbidden", 403
        return send_file(full)

    @app.route("/api/dingtalk/export-csv")
    def api_dingtalk_export_csv():
        cid = request.args.get("cid", "").strip()
        if not cid:
            return safe_jsonify({"error": "cid required"}, 400)
        name = request.args.get("name", cid)
        safe_name = "".join(c if c not in r'\/:*?"<>|' else "_" for c in name).strip() or "dingtalk"
        try:
            reader, _ = state.dingtalk.get_reader(request.args.get("account_id") or None)
            data = reader.build_session_csv(cid)
            resp = Response(data, mimetype="text/csv; charset=utf-8")
            resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(safe_name + '.csv')}"
            return resp
        except Exception as exc:
            return safe_jsonify({"error": str(exc)}, 400)

    @app.route("/api/dingtalk/export-csv-save", methods=["POST"])
    def api_dingtalk_export_csv_save():
        body = request.get_json(silent=True) or {}
        cid = str(body.get("cid", "")).strip()
        name = str(body.get("name", cid))
        if not cid:
            return safe_jsonify({"success": False, "error": "未选择会话"}, 400)
        safe_name = sanitize_filename(name, fallback="dingtalk")
        if state.save_file_picker:
            out_path = _pick_save_for_platform("dingtalk", f"{safe_name}.csv")
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                reader, _ = state.dingtalk.get_reader(body.get("account_id") or None)
                data = reader.build_session_csv(cid)
                Path(out_path).write_bytes(data)
                return safe_jsonify({"success": True, "path": out_path})
            except Exception as exc:
                return safe_jsonify({"success": False, "error": str(exc)}, 400)
        return safe_jsonify({"success": False, "fallback_download": True})

    @app.route("/api/dingtalk/export-bundle", methods=["POST"])
    def api_dingtalk_export_bundle():
        body = request.get_json(silent=True) or {}
        cids = body.get("cids") or None
        if isinstance(cids, list):
            cids = [str(x).strip() for x in cids if str(x).strip()]
        since_ms = body.get("since_ms")
        if since_ms is not None:
            since_ms = int(since_ms)
        create_zip = bool(body.get("create_zip", True))
        out_dir_str = str(body.get("out_dir", "")).strip()

        if not out_dir_str:
            if state.folder_picker:
                chosen = _pick_folder_for_platform("dingtalk")
                if not chosen:
                    return safe_jsonify({"started": False, "cancelled": True})
                out_dir_str = str(state.layout.make_export_run_dir("dingtalk", prefix="bundle", base_dir=Path(chosen)))
            else:
                out_dir_str = str(state.layout.make_export_run_dir("dingtalk", prefix="bundle"))

        try:
            ok, msg = state.start_dingtalk_export_task(
                out_dir=Path(out_dir_str),
                account_id=body.get("account_id") or None,
                cids=cids,
                since_ms=since_ms,
                create_zip=create_zip,
            )
            return safe_jsonify(
                {"started": ok, "message": msg, "out_dir": out_dir_str, "task": state.get_task_snapshot()}
            )
        except Exception as exc:
            return safe_jsonify({"started": False, "message": str(exc)}, 400)

    # ------------------------------------------------------------------
    # Local AI Integration: MCP Streamable HTTP (/mcp) + REST API (/api/v1/*)
    # ------------------------------------------------------------------

    def _current_base_url() -> str:
        if state.server_port:
            return f"http://127.0.0.1:{state.server_port}"
        return request.host_url.rstrip("/")

    def _extract_ai_token() -> str:
        auth = request.headers.get("Authorization", "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        xkey = request.headers.get("X-API-Key", "").strip()
        if xkey:
            return xkey
        return (request.args.get("token") or "").strip()

    def _check_ai_access() -> Optional[Response]:
        if not state.ai_config.get("enabled", True):
            return safe_jsonify(
                {"error": "本地 AI 服务已在桌面端关闭，请在【管理 -> AI 接入】中重新开启。"}, 503
            )
        if not state.verify_ai_token(_extract_ai_token()):
            return safe_jsonify(
                {
                    "error": "Unauthorized: 缺少或无效的 API Token（请携带 Authorization: Bearer <token> 或 X-API-Key）。"
                },
                401,
            )
        return None

    @app.route("/api/ai/status")
    def api_ai_status():
        return safe_jsonify(state.get_ai_service_status(_current_base_url()))

    @app.route("/api/ai/toggle", methods=["POST"])
    def api_ai_toggle():
        body = request.get_json(silent=True) or {}
        enabled = bool(body.get("enabled", True))
        state.set_ai_service_enabled(enabled)
        return safe_jsonify({"success": True, "status": state.get_ai_service_status(_current_base_url())})

    @app.route("/api/ai/regenerate-token", methods=["POST"])
    def api_ai_regenerate_token():
        state.regenerate_ai_token()
        return safe_jsonify({"success": True, "status": state.get_ai_service_status(_current_base_url())})

    @app.route("/mcp", methods=["POST", "GET", "DELETE"])
    def mcp_endpoint():
        denied = _check_ai_access()
        if denied is not None:
            return denied
        return state.mcp_handler.handle_flask_request()

    @app.route("/api/v1/openapi.json")
    def api_v1_openapi():
        denied = _check_ai_access()
        if denied is not None:
            return denied
        return safe_jsonify(build_openapi_spec(_current_base_url()))

    @app.route("/api/v1/tools")
    def api_v1_tools_list():
        denied = _check_ai_access()
        if denied is not None:
            return denied
        return safe_jsonify({"count": len(state.ai_tools.list_tools()), "tools": state.ai_tools.list_tools()})

    @app.route("/api/v1/tools/<tool_name>", methods=["POST"])
    def api_v1_tool_call(tool_name: str):
        denied = _check_ai_access()
        if denied is not None:
            return denied
        args = request.get_json(silent=True) or {}
        try:
            res = state.ai_tools.call_tool(tool_name, args)
            return safe_jsonify({"ok": True, "data": res})
        except KeyError as exc:
            return safe_jsonify({"ok": False, "error": str(exc)}, 404)
        except Exception as exc:
            return safe_jsonify({"ok": False, "error": str(exc)}, 400)

    def _run_rest_tool(tool_name: str, args: dict) -> Response:
        denied = _check_ai_access()
        if denied is not None:
            return denied
        try:
            res = state.ai_tools.call_tool(tool_name, args)
            return safe_jsonify({"ok": True, "data": res})
        except Exception as exc:
            return safe_jsonify({"ok": False, "error": str(exc)}, 400)

    @app.route("/api/v1/status")
    def api_v1_status():
        return _run_rest_tool("comm_status", {})

    @app.route("/api/v1/wecom/sync", methods=["POST"])
    def api_v1_wecom_sync():
        body = request.get_json(silent=True) or {}
        return _run_rest_tool("wecom_sync", {"uid": body.get("uid") or request.args.get("uid")})

    @app.route("/api/v1/wecom/sessions")
    def api_v1_wecom_sessions():
        return _run_rest_tool(
            "wecom_list_sessions",
            {
                "keyword": request.args.get("keyword"),
                "limit": request.args.get("limit", 50),
                "uid": request.args.get("uid"),
            },
        )

    @app.route("/api/v1/wecom/messages")
    def api_v1_wecom_messages():
        return _run_rest_tool(
            "wecom_get_messages",
            {
                "session_id": request.args.get("session_id"),
                "limit": request.args.get("limit", 50),
                "offset": request.args.get("offset", 0),
                "since": request.args.get("since"),
                "until": request.args.get("until"),
                "uid": request.args.get("uid"),
            },
        )

    @app.route("/api/v1/wecom/search")
    def api_v1_wecom_search():
        return _run_rest_tool(
            "wecom_search_messages",
            {
                "keyword": request.args.get("keyword") or request.args.get("q"),
                "session_id": request.args.get("session_id"),
                "limit": request.args.get("limit", 30),
                "uid": request.args.get("uid"),
            },
        )

    @app.route("/api/v1/mail/folders")
    def api_v1_mail_folders():
        return _run_rest_tool("mail_list_folders", {"account_id": request.args.get("account_id")})

    @app.route("/api/v1/mail/messages")
    def api_v1_mail_messages():
        return _run_rest_tool(
            "mail_list_messages",
            {
                "folder_id": request.args.get("folder_id", "inbox"),
                "query": request.args.get("query") or request.args.get("q"),
                "limit": request.args.get("limit", 20),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/mail/message")
    def api_v1_mail_message():
        return _run_rest_tool(
            "mail_read_message",
            {
                "message_id": request.args.get("message_id") or request.args.get("id"),
                "max_chars": request.args.get("max_chars", 6000),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/gmail/labels")
    def api_v1_gmail_labels():
        return _run_rest_tool("gmail_list_labels", {"account_id": request.args.get("account_id")})

    @app.route("/api/v1/gmail/messages")
    def api_v1_gmail_messages():
        return _run_rest_tool(
            "gmail_list_messages",
            {
                "folder_id": request.args.get("folder_id", "INBOX"),
                "query": request.args.get("query") or request.args.get("q"),
                "limit": request.args.get("limit", 20),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/gmail/message")
    def api_v1_gmail_message():
        return _run_rest_tool(
            "gmail_read_message",
            {
                "message_id": request.args.get("message_id") or request.args.get("id"),
                "max_chars": request.args.get("max_chars", 6000),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/dingtalk/sessions")
    def api_v1_dingtalk_sessions():
        return _run_rest_tool(
            "dingtalk_list_sessions",
            {
                "keyword": request.args.get("keyword"),
                "limit": request.args.get("limit", 50),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/dingtalk/messages")
    def api_v1_dingtalk_messages():
        return _run_rest_tool(
            "dingtalk_get_messages",
            {
                "cid": request.args.get("cid") or request.args.get("session_id"),
                "limit": request.args.get("limit", 50),
                "offset": request.args.get("offset", 0),
                "since": request.args.get("since"),
                "until": request.args.get("until"),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/dingtalk/search")
    def api_v1_dingtalk_search():
        return _run_rest_tool(
            "dingtalk_search_messages",
            {
                "keyword": request.args.get("keyword") or request.args.get("q"),
                "cid": request.args.get("cid") or request.args.get("session_id"),
                "limit": request.args.get("limit", 30),
                "account_id": request.args.get("account_id"),
            },
        )

    # ------------------------------------------------------------------
    # WeChat (微信 3.x / 4.x — WeFlow-style) Decryption, Browsing, Stats & Export
    # ------------------------------------------------------------------

    @app.route("/api/wechat/status")
    def api_wechat_status():
        return safe_jsonify(state.wechat.get_status())

    @app.route("/api/wechat/scan", methods=["POST"])
    def api_wechat_scan():
        state.wechat.refresh_accounts()
        return safe_jsonify({"success": True, **state.wechat.get_status()})

    @app.route("/api/wechat/accounts/select", methods=["POST"])
    def api_wechat_select():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id", "")).strip()
        if not state.wechat.select_account(aid):
            return safe_jsonify({"success": False, "error": "微信账号不存在"}, 404)
        return safe_jsonify({"success": True, **state.wechat.get_status()})

    @app.route("/api/wechat/accounts/add", methods=["POST"])
    def api_wechat_add():
        body = request.get_json(silent=True) or {}
        ok, msg, aid = state.wechat.add_custom_account(str(body.get("path", "")))
        return safe_jsonify(
            {"success": ok, "message": msg, "account_id": aid, **state.wechat.get_status()},
            200 if ok else 400,
        )

    @app.route("/api/wechat/accounts/browse", methods=["POST"])
    def api_wechat_browse():
        if not state.folder_picker:
            return safe_jsonify(
                {"success": False, "message": "当前模式不支持原生目录选择，请粘贴微信账号路径。"}, 400
            )
        chosen = state.folder_picker()
        if not chosen:
            return safe_jsonify({"success": False, "cancelled": True})
        ok, msg, aid = state.wechat.add_custom_account(chosen)
        return safe_jsonify(
            {"success": ok, "message": msg, "account_id": aid, **state.wechat.get_status()},
            200 if ok else 400,
        )

    @app.route("/api/wechat/accounts/key", methods=["POST"])
    def api_wechat_set_key():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id") or state.wechat.active_id or "").strip()
        raw_key = str(body.get("key", "")).strip()
        img_key = str(body.get("image_key", "")).strip()
        msgs: list[str] = []
        ok = True
        if raw_key:
            ok1, m1 = state.wechat.save_manual_key(aid, raw_key)
            ok = ok and ok1
            msgs.append(m1)
        if img_key:
            ok2, m2 = state.wechat.set_image_aes_key(aid, img_key)
            ok = ok and ok2
            msgs.append(m2)
        if not msgs:
            return safe_jsonify({"success": False, "message": "请输入数据库密钥或图片密钥"}, 400)
        return safe_jsonify(
            {"success": ok, "message": "；".join(msgs), **state.wechat.get_status()},
            200 if ok else 400,
        )

    @app.route("/api/wechat/accounts/clear-cache", methods=["POST"])
    def api_wechat_clear_cache():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id") or state.wechat.active_id or "").strip()
        res = state.wechat.clear_cache(aid)
        return safe_jsonify({**res, **state.wechat.get_status()})

    @app.route("/api/wechat/decrypt", methods=["POST"])
    def api_wechat_decrypt():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id") or state.wechat.active_id or "").strip() or None
        force = bool(body.get("force_rescan", False))
        manual_key = str(body.get("manual_key", "")).strip()
        ok, msg = state.start_wechat_decrypt_task(
            account_id=aid, force_rescan=force, manual_key=manual_key
        )
        return safe_jsonify({"started": ok, "message": msg, "task": state.get_task_snapshot()})

    @app.route("/api/wechat/sessions")
    def api_wechat_sessions():
        try:
            reader, _ = state.wechat.get_reader(request.args.get("account_id") or None)
            keyword = request.args.get("keyword") or None
            stype = request.args.get("type") or None
            limit = min(1000, max(1, int(request.args.get("limit", 500))))
            offset = max(0, int(request.args.get("offset", 0)))
            res = reader.list_sessions(limit=limit, offset=offset, keyword=keyword, session_type=stype)
            return safe_jsonify({"success": True, **res})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc), "count": 0, "sessions": []})

    @app.route("/api/wechat/messages")
    def api_wechat_messages():
        talker = (request.args.get("talker") or request.args.get("username") or "").strip()
        if not talker:
            return safe_jsonify({"success": False, "error": "talker required"}, 400)
        try:
            reader, _ = state.wechat.get_reader(request.args.get("account_id") or None)
            limit = min(200, max(1, int(request.args.get("limit", 50))))
            offset = max(0, int(request.args.get("offset", 0)))
            res = reader.get_messages(talker, limit=limit, offset=offset)
            return safe_jsonify({"success": True, **res})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc), "count": 0, "messages": []}, 400)

    @app.route("/api/wechat/search")
    def api_wechat_search():
        q = request.args.get("q", "").strip()
        if not q:
            return safe_jsonify({"success": True, "count": 0, "results": []})
        try:
            reader, _ = state.wechat.get_reader(request.args.get("account_id") or None)
            talker = request.args.get("talker") or None
            limit = min(200, max(1, int(request.args.get("limit", 100))))
            results = reader.search_messages(q, talker=talker, limit=limit)
            return safe_jsonify({"success": True, "count": len(results), "results": results})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc), "count": 0, "results": []}, 400)

    @app.route("/api/wechat/stats")
    def api_wechat_stats():
        talker = (request.args.get("talker") or request.args.get("username") or "").strip()
        if not talker:
            return safe_jsonify({"success": False, "error": "talker required"}, 400)
        try:
            reader, _ = state.wechat.get_reader(request.args.get("account_id") or None)
            stats = reader.get_stats(talker)
            return safe_jsonify({"success": True, "stats": stats})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/wechat/media")
    def api_wechat_media():
        raw_path = request.args.get("path", "").strip()
        if not raw_path:
            return "missing path", 400
        full = os.path.normpath(raw_path)
        if not os.path.isfile(full):
            return "not found", 404
        acc = state.wechat.get_account(request.args.get("account_id") or None)
        if not acc or not acc.get("data_dir"):
            return "not configured", 404
        allowed_root = os.path.normpath(acc["data_dir"]).lower()
        if not full.lower().startswith(allowed_root + os.sep):
            return "forbidden", 403

        if full.lower().endswith(".dat"):
            try:
                aes_key = state.wechat.get_image_aes_key(acc["id"])
                plain, ext, mime = decrypt_wechat_dat_file(Path(full), aes_key=aes_key)
                resp = Response(plain, mimetype=mime)
                resp.headers["Cache-Control"] = "private, max-age=3600"
                if request.args.get("download") == "1":
                    dname = request.args.get("name") or (Path(full).stem + ext)
                    resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(dname)}"
                return resp
            except Exception as exc:
                return f"decrypt failed: {exc}", 500

        as_att = request.args.get("download") == "1"
        dname = request.args.get("name") or os.path.basename(full)
        return send_file(full, as_attachment=as_att, download_name=dname)

    def _build_wechat_single_export(
        fmt: str,
        talker: str,
        name: str,
        account_id: Optional[str] = None,
    ) -> tuple[bytes, str, str]:
        reader, acc = state.wechat.get_reader(account_id)
        f = (fmt or "csv").strip().lower()
        if f == "csv":
            return build_wechat_session_csv(reader, talker), ".csv", "text/csv; charset=utf-8"
        if f == "json":
            return build_wechat_session_json(reader, talker, session_name=name), ".json", "application/json; charset=utf-8"
        if f in ("md", "markdown"):
            return build_wechat_session_markdown(reader, talker, session_name=name), ".md", "text/markdown; charset=utf-8"
        if f == "html":
            return build_wechat_session_html(reader, talker, session_name=name), ".html", "text/html; charset=utf-8"
        if f == "txt":
            return build_wechat_session_txt(reader, talker, session_name=name), ".txt", "text/plain; charset=utf-8"
        if f == "zip":
            aes_key = state.wechat.get_image_aes_key(acc["id"])
            data, _stats = build_wechat_session_zip(reader, talker, session_name=name, include_media=True, aes_key=aes_key)
            return data, ".zip", "application/zip"
        raise ValueError(f"不支持的导出格式：{fmt}")

    @app.route("/api/wechat/export")
    def api_wechat_export():
        talker = (request.args.get("talker") or "").strip()
        if not talker:
            return safe_jsonify({"error": "talker required"}, 400)
        fmt = request.args.get("format", "csv")
        name = request.args.get("name", talker)
        safe_name = sanitize_filename(name, fallback="wechat")
        try:
            data, ext, mime = _build_wechat_single_export(
                fmt, talker, name, account_id=request.args.get("account_id") or None
            )
            resp = Response(data, mimetype=mime)
            resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(safe_name + ext)}"
            return resp
        except Exception as exc:
            return safe_jsonify({"error": str(exc)}, 400)

    @app.route("/api/wechat/export-save", methods=["POST"])
    def api_wechat_export_save():
        body = request.get_json(silent=True) or {}
        talker = str(body.get("talker", "")).strip()
        fmt = str(body.get("format", "csv")).strip().lower()
        name = str(body.get("name", talker))
        if not talker:
            return safe_jsonify({"success": False, "error": "未选择会话"}, 400)
        ext_map = {"csv": ".csv", "json": ".json", "md": ".md", "markdown": ".md", "html": ".html", "txt": ".txt", "zip": ".zip"}
        ext = ext_map.get(fmt, ".csv")
        safe_name = sanitize_filename(name, fallback="wechat")
        if state.save_file_picker:
            out_path = _pick_save_for_platform("wechat", f"{safe_name}{ext}")
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                data, _ext, _mime = _build_wechat_single_export(
                    fmt, talker, name, account_id=body.get("account_id") or None
                )
                Path(out_path).write_bytes(data)
                return safe_jsonify({"success": True, "path": out_path})
            except Exception as exc:
                return safe_jsonify({"success": False, "error": str(exc)}, 400)
        return safe_jsonify({"success": False, "fallback_download": True})

    @app.route("/api/wechat/export-bundle", methods=["POST"])
    def api_wechat_export_bundle():
        body = request.get_json(silent=True) or {}
        talkers = body.get("talkers") or None
        if isinstance(talkers, list):
            talkers = [str(x).strip() for x in talkers if str(x).strip()]
        raw_formats = body.get("formats") or ["json", "csv", "html", "markdown"]
        formats = tuple(str(x).strip().lower() for x in raw_formats if str(x).strip()) or ("json", "csv", "html", "markdown")
        include_media = bool(body.get("include_media", True))
        create_zip = bool(body.get("create_zip", True))
        out_dir_str = str(body.get("out_dir", "")).strip()

        if not out_dir_str:
            if state.folder_picker:
                chosen = _pick_folder_for_platform("wechat")
                if not chosen:
                    return safe_jsonify({"started": False, "cancelled": True})
                out_dir_str = str(state.layout.make_export_run_dir("wechat", prefix="bundle", base_dir=Path(chosen)))
            else:
                out_dir_str = str(state.layout.make_export_run_dir("wechat", prefix="bundle"))

        try:
            ok, msg = state.start_wechat_export_task(
                out_dir=Path(out_dir_str),
                account_id=body.get("account_id") or None,
                talkers=talkers,
                formats=formats,
                include_media=include_media,
                create_zip=create_zip,
            )
            return safe_jsonify({"started": ok, "message": msg, "out_dir": out_dir_str, "task": state.get_task_snapshot()})
        except Exception as exc:
            return safe_jsonify({"started": False, "error": str(exc)}, 400)

    @app.route("/api/v1/wechat/sessions")
    def api_v1_wechat_sessions():
        return _run_rest_tool(
            "wechat_list_sessions",
            {
                "keyword": request.args.get("keyword"),
                "type": request.args.get("type"),
                "limit": request.args.get("limit", 50),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/wechat/messages")
    def api_v1_wechat_messages():
        return _run_rest_tool(
            "wechat_get_messages",
            {
                "talker": request.args.get("talker") or request.args.get("username") or request.args.get("session_id"),
                "limit": request.args.get("limit", 50),
                "offset": request.args.get("offset", 0),
                "since": request.args.get("since"),
                "until": request.args.get("until"),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/wechat/search")
    def api_v1_wechat_search():
        return _run_rest_tool(
            "wechat_search_messages",
            {
                "keyword": request.args.get("keyword") or request.args.get("q"),
                "talker": request.args.get("talker") or request.args.get("username"),
                "limit": request.args.get("limit", 30),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/wechat/stats")
    def api_v1_wechat_stats():
        return _run_rest_tool(
            "wechat_get_stats",
            {
                "talker": request.args.get("talker") or request.args.get("username"),
                "since": request.args.get("since"),
                "until": request.args.get("until"),
                "account_id": request.args.get("account_id"),
            },
        )

    # ------------------------------------------------------------------
    # QQ (NTQQ) Decryption, Key Extraction, Browsing, Stats & Export APIs
    # ------------------------------------------------------------------

    @app.route("/api/qq/status")
    def api_qq_status():
        return safe_jsonify(state.qq.get_status())

    @app.route("/api/qq/scan", methods=["POST"])
    def api_qq_scan():
        state.qq.refresh_accounts()
        return safe_jsonify({"success": True, **state.qq.get_status()})

    @app.route("/api/qq/accounts/select", methods=["POST"])
    def api_qq_select():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id", "")).strip()
        if not state.qq.select_account(aid):
            return safe_jsonify({"success": False, "error": "QQ 账号不存在"}, 404)
        return safe_jsonify({"success": True, **state.qq.get_status()})

    @app.route("/api/qq/accounts/add", methods=["POST"])
    def api_qq_add():
        body = request.get_json(silent=True) or {}
        ok, msg, aid = state.qq.add_custom_account(str(body.get("path", "")))
        return safe_jsonify(
            {"success": ok, "message": msg, "account_id": aid, **state.qq.get_status()},
            200 if ok else 400,
        )

    @app.route("/api/qq/accounts/browse", methods=["POST"])
    def api_qq_browse():
        if not state.folder_picker:
            return safe_jsonify(
                {"success": False, "message": "当前模式不支持原生目录选择，请粘贴 QQ nt_db 路径。"}, 400
            )
        chosen = state.folder_picker()
        if not chosen:
            return safe_jsonify({"success": False, "cancelled": True})
        ok, msg, aid = state.qq.add_custom_account(chosen)
        return safe_jsonify(
            {"success": ok, "message": msg, "account_id": aid, **state.qq.get_status()},
            200 if ok else 400,
        )

    @app.route("/api/qq/accounts/key", methods=["POST"])
    def api_qq_set_key():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id") or state.qq.active_id or "").strip()
        key = str(body.get("key", "")).strip()
        skip_verify = bool(body.get("skip_verify", False))
        ok, msg = state.qq.save_key(aid, key, verify=not skip_verify)
        return safe_jsonify(
            {"success": ok, "message": msg, **state.qq.get_status()},
            200 if ok else 400,
        )

    @app.route("/api/qq/accounts/clear-cache", methods=["POST"])
    def api_qq_clear_cache():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id") or state.qq.active_id or "").strip()
        res = state.qq.clear_cache(aid)
        return safe_jsonify({**res, **state.qq.get_status()})

    @app.route("/api/qq/extract-key", methods=["POST"])
    def api_qq_extract_key():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id") or state.qq.active_id or "").strip() or None
        ok, msg = state.start_qq_extract_key_task(account_id=aid)
        return safe_jsonify({"started": ok, "message": msg, "task": state.get_task_snapshot()})

    @app.route("/api/qq/decrypt", methods=["POST"])
    def api_qq_decrypt():
        body = request.get_json(silent=True) or {}
        aid = str(body.get("account_id") or state.qq.active_id or "").strip() or None
        manual_key = str(body.get("manual_key", "")).strip()
        ok, msg = state.start_qq_decrypt_task(
            account_id=aid, manual_key=manual_key
        )
        return safe_jsonify({"started": ok, "message": msg, "task": state.get_task_snapshot()})

    @app.route("/api/qq/sessions")
    def api_qq_sessions():
        try:
            reader, _ = state.qq.get_reader(request.args.get("account_id") or None)
            keyword = request.args.get("keyword") or None
            stype = request.args.get("type") or None
            limit = min(1000, max(1, int(request.args.get("limit", 500))))
            offset = max(0, int(request.args.get("offset", 0)))
            res = reader.list_sessions(limit=limit, offset=offset, keyword=keyword, session_type=stype)
            return safe_jsonify({"success": True, **res})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc), "count": 0, "sessions": []})

    @app.route("/api/qq/messages")
    def api_qq_messages():
        sid = (request.args.get("session_id") or "").strip()
        if not sid:
            return safe_jsonify({"success": False, "error": "session_id required"}, 400)
        try:
            reader, _ = state.qq.get_reader(request.args.get("account_id") or None)
            limit = min(200, max(1, int(request.args.get("limit", 50))))
            offset = max(0, int(request.args.get("offset", 0)))
            res = reader.get_messages(sid, limit=limit, offset=offset)
            return safe_jsonify({"success": True, **res})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc), "count": 0, "messages": []}, 400)

    @app.route("/api/qq/search")
    def api_qq_search():
        q = request.args.get("q", "").strip()
        if not q:
            return safe_jsonify({"success": True, "count": 0, "results": []})
        try:
            reader, _ = state.qq.get_reader(request.args.get("account_id") or None)
            sid = request.args.get("session_id") or None
            limit = min(200, max(1, int(request.args.get("limit", 100))))
            results = reader.search_messages(q, session_id=sid, limit=limit)
            return safe_jsonify({"success": True, "count": len(results), "results": results})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc), "count": 0, "results": []}, 400)

    @app.route("/api/qq/stats")
    def api_qq_stats():
        sid = (request.args.get("session_id") or "").strip()
        if not sid:
            return safe_jsonify({"success": False, "error": "session_id required"}, 400)
        try:
            reader, _ = state.qq.get_reader(request.args.get("account_id") or None)
            stats = reader.get_stats(sid)
            return safe_jsonify({"success": True, "stats": stats})
        except Exception as exc:
            return safe_jsonify({"success": False, "error": str(exc)}, 400)

    @app.route("/api/qq/media")
    def api_qq_media():
        raw_path = request.args.get("path", "").strip()
        if not raw_path:
            return "missing path", 400
        full = os.path.normpath(raw_path)
        if not os.path.isfile(full):
            return "not found", 404
        acc = state.qq.get_account(request.args.get("account_id") or None)
        if not acc or not acc.get("account_dir"):
            return "not configured", 404
        allowed_root = os.path.normpath(acc["account_dir"]).lower()
        if not full.lower().startswith(allowed_root + os.sep):
            return "forbidden", 403
        as_att = request.args.get("download") == "1"
        dname = request.args.get("name") or os.path.basename(full)
        return send_file(full, as_attachment=as_att, download_name=dname)

    def _build_qq_single_export(
        fmt: str,
        session_id: str,
        name: str,
        account_id: Optional[str] = None,
    ) -> tuple[bytes, str, str]:
        reader, _ = state.qq.get_reader(account_id)
        f = (fmt or "csv").strip().lower()
        if f == "csv":
            return build_qq_session_csv(reader, session_id), ".csv", "text/csv; charset=utf-8"
        if f == "json":
            return build_qq_session_json(reader, session_id, session_name=name), ".json", "application/json; charset=utf-8"
        if f in ("md", "markdown"):
            return build_qq_session_markdown(reader, session_id, session_name=name), ".md", "text/markdown; charset=utf-8"
        if f == "html":
            return build_qq_session_html(reader, session_id, session_name=name), ".html", "text/html; charset=utf-8"
        if f == "txt":
            return build_qq_session_txt(reader, session_id, session_name=name), ".txt", "text/plain; charset=utf-8"
        if f == "zip":
            data, _stats = build_qq_session_zip(reader, session_id, session_name=name, include_media=True)
            return data, ".zip", "application/zip"
        raise ValueError(f"不支持的导出格式：{fmt}")

    @app.route("/api/qq/export")
    def api_qq_export():
        sid = (request.args.get("session_id") or "").strip()
        if not sid:
            return safe_jsonify({"error": "session_id required"}, 400)
        fmt = request.args.get("format", "csv")
        name = request.args.get("name", sid)
        safe_name = sanitize_filename(name, fallback="qq")
        try:
            data, ext, mime = _build_qq_single_export(
                fmt, sid, name, account_id=request.args.get("account_id") or None
            )
            resp = Response(data, mimetype=mime)
            resp.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(safe_name + ext)}"
            return resp
        except Exception as exc:
            return safe_jsonify({"error": str(exc)}, 400)

    @app.route("/api/qq/export-save", methods=["POST"])
    def api_qq_export_save():
        body = request.get_json(silent=True) or {}
        sid = str(body.get("session_id", "")).strip()
        fmt = str(body.get("format", "csv")).strip().lower()
        name = str(body.get("name", sid))
        if not sid:
            return safe_jsonify({"success": False, "error": "未选择会话"}, 400)
        ext_map = {"csv": ".csv", "json": ".json", "md": ".md", "markdown": ".md", "html": ".html", "txt": ".txt", "zip": ".zip"}
        ext = ext_map.get(fmt, ".csv")
        safe_name = sanitize_filename(name, fallback="qq")
        if state.save_file_picker:
            out_path = _pick_save_for_platform("qq", f"{safe_name}{ext}")
            if not out_path:
                return safe_jsonify({"success": False, "cancelled": True})
            try:
                data, _ext, _mime = _build_qq_single_export(
                    fmt, sid, name, account_id=body.get("account_id") or None
                )
                Path(out_path).write_bytes(data)
                return safe_jsonify({"success": True, "path": out_path})
            except Exception as exc:
                return safe_jsonify({"success": False, "error": str(exc)}, 400)
        return safe_jsonify({"success": False, "fallback_download": True})

    @app.route("/api/qq/export-bundle", methods=["POST"])
    def api_qq_export_bundle():
        body = request.get_json(silent=True) or {}
        sids = body.get("session_ids") or None
        if isinstance(sids, list):
            sids = [str(x).strip() for x in sids if str(x).strip()]
        raw_formats = body.get("formats") or ["json", "csv", "html", "markdown"]
        formats = tuple(str(x).strip().lower() for x in raw_formats if str(x).strip()) or ("json", "csv", "html", "markdown")
        include_media = bool(body.get("include_media", True))
        create_zip = bool(body.get("create_zip", True))
        out_dir_str = str(body.get("out_dir", "")).strip()

        if not out_dir_str:
            if state.folder_picker:
                chosen = _pick_folder_for_platform("qq")
                if not chosen:
                    return safe_jsonify({"started": False, "cancelled": True})
                out_dir_str = str(state.layout.make_export_run_dir("qq", prefix="bundle", base_dir=Path(chosen)))
            else:
                out_dir_str = str(state.layout.make_export_run_dir("qq", prefix="bundle"))

        try:
            ok, msg = state.start_qq_export_task(
                out_dir=Path(out_dir_str),
                account_id=body.get("account_id") or None,
                session_ids=sids,
                formats=formats,
                include_media=include_media,
                create_zip=create_zip,
            )
            return safe_jsonify({"started": ok, "message": msg, "out_dir": out_dir_str, "task": state.get_task_snapshot()})
        except Exception as exc:
            return safe_jsonify({"started": False, "error": str(exc)}, 400)

    @app.route("/api/v1/qq/sessions")
    def api_v1_qq_sessions():
        return _run_rest_tool(
            "qq_list_sessions",
            {
                "keyword": request.args.get("keyword"),
                "type": request.args.get("type"),
                "limit": request.args.get("limit", 50),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/qq/messages")
    def api_v1_qq_messages():
        return _run_rest_tool(
            "qq_get_messages",
            {
                "session_id": request.args.get("session_id"),
                "limit": request.args.get("limit", 50),
                "offset": request.args.get("offset", 0),
                "since": request.args.get("since"),
                "until": request.args.get("until"),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/qq/search")
    def api_v1_qq_search():
        return _run_rest_tool(
            "qq_search_messages",
            {
                "keyword": request.args.get("keyword") or request.args.get("q"),
                "session_id": request.args.get("session_id"),
                "limit": request.args.get("limit", 30),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/qq/stats")
    def api_v1_qq_stats():
        return _run_rest_tool(
            "qq_get_stats",
            {
                "session_id": request.args.get("session_id"),
                "since": request.args.get("since"),
                "until": request.args.get("until"),
                "account_id": request.args.get("account_id"),
            },
        )

    @app.route("/api/v1/search")
    def api_v1_search_all():
        return _run_rest_tool(
            "comm_search_all",
            {
                "keyword": request.args.get("keyword") or request.args.get("q"),
                "limit_per_source": request.args.get("limit_per_source") or request.args.get("limit", 15),
                "uid": request.args.get("uid"),
                "account_id": request.args.get("account_id"),
                "gmail_account_id": request.args.get("gmail_account_id"),
            },
        )

    return app
