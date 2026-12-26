"""Standardized per-platform data & export directory layout for ChatMCP.

Directory convention under ``<data_root>`` (default ``%LOCALAPPDATA%\\ChatMCP\\data``):

    <data_root>/
    ├── config/                         # Global configuration (ai_service.json, sync_config.json)
    ├── logs/                           # Runtime logs (app.log)
    ├── platforms/                      # Per-platform local storage (keys, decrypted DBs, caches)
    │   ├── wecom/
    │   │   ├── custom_accounts.json
    │   │   └── <uid>/{key.txt, sync_fingerprint.json, decrypted/}
    │   ├── dingtalk/
    │   │   ├── accounts.json
    │   │   └── <account_id>/decrypted/dingtalk.db
    │   ├── mail/
    │   │   ├── qqmail/{qqmail_accounts.dpapi, qqmail_cache.db}
    │   │   └── outlook/{mail_config.json, mail_tokens.dpapi, mail_cache.db}
    │   ├── feishu/                     # Reserved for Feishu / Lark
    │   ├── wechat/                     # Reserved for WeChat
    │   └── qq/                         # Reserved for QQ
    └── exports/                        # Per-platform standardized export output directories
        ├── wecom/
        ├── dingtalk/
        ├── mail/
        ├── feishu/
        ├── wechat/
        └── qq/

Includes automatic non-destructive migration from legacy ``WeComChatViewer\\data``
so existing cached keys, decrypted databases, AI tokens, and mail credentials
continue working without re-configuration.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("chatmcp.paths")

APP_STORAGE_DIR_NAME = "ChatMCP"
LEGACY_STORAGE_DIR_NAME = "WeComChatViewer"
KNOWN_PLATFORMS = ("wecom", "dingtalk", "mail", "gmail", "feishu", "wechat", "qq")

_MIGRATION_MARKER = ".migrated_v2_layout"


def _is_portable_mode() -> bool:
    return (
        os.environ.get("CHATMCP_PORTABLE") == "1"
        or os.environ.get("WECOM_PORTABLE") == "1"
    )


def resolve_legacy_data_root(app_dir: Optional[Path] = None) -> Optional[Path]:
    """Return the legacy WeComChatViewer data directory if applicable."""
    if _is_portable_mode() and app_dir is not None:
        return (app_dir.resolve() / "data").resolve()
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            return (Path(local_app_data) / LEGACY_STORAGE_DIR_NAME / "data").resolve()
    return (Path.home() / ".wecom_chat_viewer" / "data").resolve()


def resolve_default_data_root(app_dir: Path) -> Path:
    """Return persistent per-user data directory (survives app rebuilds/upgrades).

    Set ``CHATMCP_PORTABLE=1`` (or legacy ``WECOM_PORTABLE=1``) to keep data
    alongside the executable instead.
    """
    if _is_portable_mode():
        return (app_dir.resolve() / "data").resolve()
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            return (Path(local_app_data) / APP_STORAGE_DIR_NAME / "data").resolve()
    return (Path.home() / ".chatmcp" / "data").resolve()


def sanitize_filename(name: str, fallback: str = "export", max_len: int = 80) -> str:
    """Sanitize a filename component for cross-platform filesystem safety."""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (name or "").strip()).strip(". ")
    if not cleaned:
        return fallback
    return cleaned[:max_len]


class StorageLayout:
    """Centralized path resolver for ChatMCP config, logs, per-platform data, and exports."""

    def __init__(self, data_root: Path):
        self.root = data_root.resolve()
        self.config_dir = self.root / "config"
        self.logs_dir = self.root / "logs"
        self.platforms_dir = self.root / "platforms"
        self.exports_dir = self.root / "exports"

    def ensure_base_dirs(self) -> None:
        for p in (self.root, self.config_dir, self.logs_dir, self.platforms_dir, self.exports_dir):
            p.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Global config & logs
    # ------------------------------------------------------------------

    @property
    def ai_config_file(self) -> Path:
        return self.config_dir / "ai_service.json"

    @property
    def sync_config_file(self) -> Path:
        return self.config_dir / "sync_config.json"

    @property
    def app_config_file(self) -> Path:
        return self.config_dir / "app_config.json"

    @property
    def log_file(self) -> Path:
        return self.logs_dir / "app.log"

    # ------------------------------------------------------------------
    # Per-platform data & export directories
    # ------------------------------------------------------------------

    def platform_data_dir(self, platform: str, *subpaths: str, create: bool = True) -> Path:
        p = self.platforms_dir / platform.strip().lower()
        for part in subpaths:
            p = p / part
        if create:
            p.mkdir(parents=True, exist_ok=True)
        return p

    def platform_export_dir(self, platform: str, *subpaths: str, create: bool = True) -> Path:
        p = self.exports_dir / platform.strip().lower()
        for part in subpaths:
            p = p / part
        if create:
            p.mkdir(parents=True, exist_ok=True)
        return p

    def make_export_run_dir(
        self,
        platform: str,
        prefix: str = "export",
        base_dir: Optional[Path] = None,
    ) -> Path:
        """Return a timestamped export directory organized under the platform folder.

        When ``base_dir`` is provided (e.g. user picked a custom folder), creates
        ``<base_dir>/<platform>/<prefix>_<YYYYMMDD_HHMMSS>`` so exports from different
        platforms remain cleanly separated even inside a shared target folder.
        When ``base_dir`` is omitted, uses ``<data_root>/exports/<platform>/<prefix>_<YYYYMMDD_HHMMSS>``.
        """
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        plat = platform.strip().lower()
        folder_name = f"{sanitize_filename(prefix, fallback='export')}_{stamp}"
        if base_dir is not None:
            resolved = base_dir.resolve()
            # Avoid double-nesting if user already selected a folder named after the platform
            if resolved.name.lower() == plat:
                return resolved / folder_name
            return resolved / plat / folder_name
        return self.platform_export_dir(plat, create=True) / folder_name

    def describe_paths(self) -> dict[str, object]:
        """Return a JSON-serializable summary of standardized directories."""
        return {
            "data_root": str(self.root),
            "config_dir": str(self.config_dir),
            "logs_dir": str(self.logs_dir),
            "platforms_dir": str(self.platforms_dir),
            "exports_dir": str(self.exports_dir),
            "platform_exports": {
                plat: str(self.platform_export_dir(plat, create=False))
                for plat in KNOWN_PLATFORMS
            },
        }


def _copy_if_missing(src: Path, dst: Path) -> bool:
    if not src.exists():
        return False
    if src.is_dir():
        if dst.exists() and any(dst.iterdir()):
            return False
        dst.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copytree(src, dst, dirs_exist_ok=True)
            return True
        except (OSError, shutil.Error):
            logger.warning("Failed to migrate dir %s -> %s", src, dst, exc_info=True)
            try:
                if dst.is_dir() and not any(dst.iterdir()):
                    dst.rmdir()
            except OSError:
                pass
            return False
    if dst.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(src, dst)
        return True
    except (OSError, shutil.Error):
        logger.warning("Failed to migrate file %s -> %s", src, dst, exc_info=True)
        return False


def _is_legacy_wecom_account_dir(entry: Path) -> bool:
    if not entry.is_dir():
        return False
    reserved = {"config", "logs", "platforms", "exports", "dingtalk", "dingtalk_export", "mail_export"}
    if entry.name.lower() in reserved:
        return False
    return (
        (entry / "key.txt").is_file()
        or (entry / "decrypted").is_dir()
        or (entry / "sync_fingerprint.json").is_file()
    )


def migrate_legacy_data_if_needed(
    layout: StorageLayout,
    app_dir: Optional[Path] = None,
    legacy_root: Optional[Path] = None,
) -> list[str]:
    """Non-destructively migrate legacy WeComChatViewer / flat data into ChatMCP layout.

    Returns a list of migrated item descriptions (empty if nothing needed migration).
    """
    layout.ensure_base_dirs()
    marker = layout.root / _MIGRATION_MARKER
    if marker.is_file():
        return []

    migrated: list[str] = []
    sources: list[Path] = [layout.root]

    # Only pull from global legacy WeComChatViewer\data when using the default ChatMCP
    # data_root (or when the caller explicitly passes legacy_root).
    resolved_legacy = legacy_root.resolve() if legacy_root is not None else None
    if resolved_legacy is None and app_dir is not None:
        default_root = resolve_default_data_root(app_dir)
        if layout.root == default_root:
            resolved_legacy = resolve_legacy_data_root(app_dir)

    if resolved_legacy and resolved_legacy.is_dir() and resolved_legacy != layout.root:
        sources.append(resolved_legacy)

    for src_root in sources:
        same_root = src_root == layout.root

        # Global config files
        for fname, dst in (
            ("ai_service.json", layout.ai_config_file),
            ("sync_config.json", layout.sync_config_file),
        ):
            src = src_root / fname
            if _copy_if_missing(src, dst):
                migrated.append(f"{fname} -> config/{fname}")

        # WeCom custom accounts
        src_custom = src_root / "custom_accounts.json"
        dst_custom = layout.platform_data_dir("wecom") / "custom_accounts.json"
        if _copy_if_missing(src_custom, dst_custom):
            migrated.append("custom_accounts.json -> platforms/wecom/custom_accounts.json")

        # WeCom per-uid directories
        try:
            entries = list(src_root.iterdir())
        except OSError:
            entries = []
        for entry in entries:
            if _is_legacy_wecom_account_dir(entry):
                dst_acc = layout.platform_data_dir("wecom", create=True) / entry.name
                if _copy_if_missing(entry, dst_acc):
                    migrated.append(f"{entry.name}/ -> platforms/wecom/{entry.name}/")

        # DingTalk data directory
        src_dt = src_root / "dingtalk"
        if src_dt.is_dir():
            dst_dt = layout.platform_data_dir("dingtalk")
            for child in src_dt.iterdir():
                if _copy_if_missing(child, dst_dt / child.name):
                    migrated.append(f"dingtalk/{child.name} -> platforms/dingtalk/{child.name}")

        # QQ Mail credentials & cache
        qqmail_dir = layout.platform_data_dir("mail", "qqmail")
        for fname in ("qqmail_accounts.dpapi", "qqmail_cache.db"):
            if _copy_if_missing(src_root / fname, qqmail_dir / fname):
                migrated.append(f"{fname} -> platforms/mail/qqmail/{fname}")

        # Outlook credentials & cache (if present from older versions)
        outlook_dir = layout.platform_data_dir("mail", "outlook")
        for fname in ("mail_config.json", "mail_tokens.dpapi", "mail_cache.db"):
            if _copy_if_missing(src_root / fname, outlook_dir / fname):
                migrated.append(f"{fname} -> platforms/mail/outlook/{fname}")

        # Legacy export directories
        for legacy_exp, plat in (("dingtalk_export", "dingtalk"), ("mail_export", "mail")):
            src_exp = src_root / legacy_exp
            if src_exp.is_dir() and not same_root:
                dst_exp = layout.platform_export_dir(plat)
                for child in src_exp.iterdir():
                    if _copy_if_missing(child, dst_exp / child.name):
                        migrated.append(f"{legacy_exp}/{child.name} -> exports/{plat}/{child.name}")

    try:
        marker.write_text(
            f"migrated_at={datetime.now().isoformat()}\nitems={len(migrated)}\n",
            encoding="utf-8",
        )
    except OSError:
        pass

    if migrated:
        logger.info("Migrated %d legacy items into ChatMCP layout: %s", len(migrated), migrated)
    return migrated
