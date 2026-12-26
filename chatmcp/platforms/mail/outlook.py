"""Microsoft Graph Outlook Mail client with OAuth2 PKCE, Device Code, and Windows DPAPI cache.

Uses only Python stdlib + `requests` (zero heavy crypto dependencies), keeping the
desktop executable compact while supporting:
  - Multi-account Outlook / Microsoft 365 delegated sign-in (`Mail.Read`, `User.Read`)
  - Browser OAuth2 PKCE flow (reusing system browser SSO / MFA)
  - Device Code flow fallback (no redirect URI port setup needed)
  - Automatic silent refresh token renewal
  - Windows DPAPI per-user encryption for persisted tokens
  - Mail folder listing, message listing/search, HTML/text reading, attachment download,
    RFC-822 `.eml` export, CSV export, and batch archival export
"""

from __future__ import annotations

import base64
import csv
import ctypes
import ctypes.wintypes as wt
import hashlib
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import requests
from requests.adapters import HTTPAdapter

logger = logging.getLogger("chatmcp.platforms.mail.outlook")

CLOUD_PRESETS = {
    "china": {
        "label": "世纪互联版（中国区）",
        "auth_host": "https://login.chinacloudapi.cn",
        "graph_host": "https://microsoftgraph.chinacloudapi.cn",
        "device_login_url": "https://microsoft.com/deviceloginchina",
    },
    "global": {
        "label": "国际版（Global）",
        "auth_host": "https://login.microsoftonline.com",
        "graph_host": "https://graph.microsoft.com",
        "device_login_url": "https://microsoft.com/devicelogin",
    },
}

DEFAULT_TENANT = "common"

BUILTIN_MAIL_DEFAULTS = {
    "cloud": "china",
    "tenant_id": DEFAULT_TENANT,
    "client_id": "",
    "redirect_uri": "",
}


def _cloud_preset(cloud: str) -> dict:
    return CLOUD_PRESETS.get((cloud or "").strip().lower(), CLOUD_PRESETS["china"])


def _scope_for_cloud(cloud: str) -> str:
    graph_host = _cloud_preset(cloud)["graph_host"]
    return f"{graph_host}/Mail.Read offline_access openid profile"


def _decode_jwt_payload(jwt_token: str) -> dict:
    """Decode unverified JWT payload segment from token endpoint response."""
    if not jwt_token or "." not in jwt_token:
        return {}
    parts = jwt_token.split(".")
    if len(parts) < 2:
        return {}
    seg = parts[1]
    pad = "=" * (-len(seg) % 4)
    try:
        raw = base64.urlsafe_b64decode((seg + pad).encode("ascii"))
        obj = json.loads(raw.decode("utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}

WELL_KNOWN_FOLDER_LABELS = {
    "inbox": "收件箱",
    "sent items": "已发送",
    "sentitems": "已发送",
    "drafts": "草稿箱",
    "deleted items": "已删除",
    "deleteditems": "已删除",
    "junk email": "垃圾邮件",
    "junkemail": "垃圾邮件",
    "archive": "归档",
    "outbox": "发件箱",
    "conversation history": "会话历史",
}


# ---------------------------------------------------------------------------
# Windows DPAPI encryption helpers (fallback to base64 on non-Windows)
# ---------------------------------------------------------------------------

class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wt.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_protect(raw: bytes) -> bytes:
    if os.name != "nt":
        return b"PLAIN:" + base64.b64encode(raw)
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = _DATA_BLOB(len(raw), buf)
        blob_out = _DATA_BLOB()
        # CRYPTPROTECT_UI_FORBIDDEN = 0x1
        if not crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            "WeComWorkbenchMailTokens",
            None,
            None,
            None,
            0x1,
            ctypes.byref(blob_out),
        ):
            raise OSError("CryptProtectData failed")
        try:
            encrypted = ctypes.string_at(blob_out.pbData, blob_out.cbData)
            return b"DPAPI:" + base64.b64encode(encrypted)
        finally:
            kernel32.LocalFree(blob_out.pbData)
    except Exception:
        logger.exception("DPAPI protect failed, falling back to plain base64")
        return b"PLAIN:" + base64.b64encode(raw)


def _dpapi_unprotect(stored: bytes) -> bytes:
    if stored.startswith(b"PLAIN:"):
        return base64.b64decode(stored[6:])
    if stored.startswith(b"DPAPI:") and os.name == "nt":
        raw = base64.b64decode(stored[6:])
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = _DATA_BLOB(len(raw), buf)
        blob_out = _DATA_BLOB()
        if not crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            None,
            None,
            None,
            0x1,
            ctypes.byref(blob_out),
        ):
            raise OSError("CryptUnprotectData failed")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            kernel32.LocalFree(blob_out.pbData)
    raise ValueError("Unsupported token store format")


def _safe_filename(name: str, fallback: str = "file", max_len: int = 80) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (name or "").strip()).strip(". ")
    if not cleaned:
        return fallback
    return cleaned[:max_len]


def _format_recipient(rec: Optional[dict]) -> str:
    if not rec:
        return ""
    ea = rec.get("emailAddress") or {}
    name = (ea.get("name") or "").strip()
    addr = (ea.get("address") or "").strip()
    if name and addr and name.lower() != addr.lower():
        return f"{name} <{addr}>"
    return addr or name


def _format_recipients(recs: Optional[list]) -> str:
    if not recs:
        return ""
    return "; ".join(x for x in (_format_recipient(r) for r in recs) if x)


class OutlookMailManager:
    """Manages Outlook OAuth2 configuration, DPAPI-encrypted tokens, and Graph API calls."""

    def __init__(self, app_dir: Path, data_root: Path):
        self.app_dir = app_dir.resolve()
        self.data_root = data_root.resolve()
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.config_file = self.data_root / "mail_config.json"
        self.token_file = self.data_root / "mail_tokens.dpapi"
        self.cache_db_path = self.data_root / "mail_cache.db"

        self._lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._http = requests.Session()
        adapter = HTTPAdapter(pool_connections=12, pool_maxsize=12)
        self._http.mount("https://", adapter)
        self._http.mount("http://", adapter)

        self._init_cache_db()
        self._config: dict = self._load_config()
        self._store: dict = self._load_tokens()  # {"accounts": {id: {...}}, "active_id": str}

        self._pending_pkce: Optional[dict] = None
        self._device_cancel = threading.Event()
        self._auth_flow: dict = {
            "status": "idle",  # idle | waiting_browser | waiting_device | success | error
            "mode": "",
            "message": "",
            "user_code": "",
            "verification_uri": "",
            "auth_url": "",
            "account_email": "",
            "updated_at": 0.0,
        }

    # ------------------------------------------------------------------
    # Local SQLite cache for instant mail viewing & prefetch
    # ------------------------------------------------------------------

    def _init_cache_db(self) -> None:
        conn = None
        try:
            conn = sqlite3.connect(self.cache_db_path)
            conn.execute(
                """CREATE TABLE IF NOT EXISTS mail_cache (
                    account_id TEXT NOT NULL,
                    cache_key TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (account_id, cache_key)
                )"""
            )
            conn.commit()
        except sqlite3.Error:
            logger.exception("Failed to initialize mail_cache.db")
        finally:
            if conn is not None:
                conn.close()

    def _cache_get(self, account_id: str, cache_key: str, max_age: Optional[float] = None) -> Optional[dict]:
        if not account_id:
            return None
        conn = None
        try:
            with self._cache_lock:
                conn = sqlite3.connect(self.cache_db_path)
                row = conn.execute(
                    "SELECT payload, updated_at FROM mail_cache WHERE account_id=? AND cache_key=?",
                    (account_id, cache_key),
                ).fetchone()
            if not row:
                return None
            if max_age is not None and (time.time() - float(row[1])) > max_age:
                return None
            return json.loads(row[0])
        except Exception:
            return None
        finally:
            if conn is not None:
                conn.close()

    def _cache_set(self, account_id: str, cache_key: str, payload: dict) -> None:
        if not account_id:
            return
        conn = None
        try:
            raw = json.dumps(payload, ensure_ascii=False)
            with self._cache_lock:
                conn = sqlite3.connect(self.cache_db_path)
                conn.execute(
                    "INSERT OR REPLACE INTO mail_cache (account_id, cache_key, payload, updated_at) VALUES (?, ?, ?, ?)",
                    (account_id, cache_key, raw, time.time()),
                )
                conn.commit()
        except Exception:
            pass
        finally:
            if conn is not None:
                conn.close()

    def _cache_clear_account(self, account_id: str) -> None:
        if not account_id:
            return
        conn = None
        try:
            with self._cache_lock:
                conn = sqlite3.connect(self.cache_db_path)
                conn.execute("DELETE FROM mail_cache WHERE account_id=?", (account_id,))
                conn.commit()
        except Exception:
            pass
        finally:
            if conn is not None:
                conn.close()

    # ------------------------------------------------------------------
    # Config & encrypted token persistence
    # ------------------------------------------------------------------

    def _load_bundled_defaults(self) -> dict:
        defaults_path = self.app_dir / "mail_defaults.json"
        if defaults_path.is_file():
            try:
                data = json.loads(defaults_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {}

    def _load_config(self) -> dict:
        base = {
            "cloud": os.environ.get("OUTLOOK_CLOUD", BUILTIN_MAIL_DEFAULTS["cloud"]).strip().lower() or "china",
            "client_id": os.environ.get("OUTLOOK_CLIENT_ID", BUILTIN_MAIL_DEFAULTS["client_id"]).strip(),
            "tenant_id": os.environ.get("OUTLOOK_TENANT_ID", BUILTIN_MAIL_DEFAULTS["tenant_id"]).strip() or DEFAULT_TENANT,
            "redirect_uri": os.environ.get("OUTLOOK_REDIRECT_URI", BUILTIN_MAIL_DEFAULTS["redirect_uri"]).strip(),
        }
        bundled = self._load_bundled_defaults()
        for k in ("cloud", "client_id", "tenant_id", "redirect_uri"):
            if bundled.get(k):
                base[k] = str(bundled[k]).strip()

        if self.config_file.is_file():
            try:
                saved = json.loads(self.config_file.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    for k in ("cloud", "client_id", "tenant_id", "redirect_uri"):
                        if k in saved and saved[k] is not None and str(saved[k]).strip() != "":
                            base[k] = str(saved[k]).strip()
            except Exception:
                logger.exception("Failed to read mail_config.json")

        if base["cloud"] not in CLOUD_PRESETS:
            base["cloud"] = "china"
        if not base["tenant_id"]:
            base["tenant_id"] = DEFAULT_TENANT
        return base

    def save_config(
        self,
        client_id: str,
        tenant_id: str = DEFAULT_TENANT,
        redirect_uri: str = "",
        cloud: str = "china",
    ) -> dict:
        norm_cloud = (cloud or "china").strip().lower()
        if norm_cloud not in CLOUD_PRESETS:
            norm_cloud = "china"
        cfg = {
            "cloud": norm_cloud,
            "client_id": (client_id or "").strip(),
            "tenant_id": (tenant_id or "").strip() or DEFAULT_TENANT,
            "redirect_uri": (redirect_uri or "").strip(),
        }
        with self._lock:
            self._config = cfg
            self.config_file.write_text(
                json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return dict(cfg)

    def get_config(self) -> dict:
        with self._lock:
            return dict(self._config)

    def _load_tokens(self) -> dict:
        empty = {"accounts": {}, "active_id": ""}
        if not self.token_file.is_file():
            return empty
        try:
            raw = _dpapi_unprotect(self.token_file.read_bytes())
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, dict) and isinstance(data.get("accounts"), dict):
                return {
                    "accounts": data["accounts"],
                    "active_id": str(data.get("active_id") or ""),
                }
        except Exception:
            logger.exception("Failed to decrypt mail_tokens.dpapi")
        return empty

    def _save_tokens_locked(self) -> None:
        raw = json.dumps(self._store, ensure_ascii=False).encode("utf-8")
        protected = _dpapi_protect(raw)
        tmp = self.token_file.with_suffix(".dpapi.tmp")
        tmp.write_bytes(protected)
        os.replace(tmp, self.token_file)

    # ------------------------------------------------------------------
    # Status & account management
    # ------------------------------------------------------------------

    def get_accounts_summary(self) -> list[dict]:
        with self._lock:
            items = []
            for aid, info in self._store["accounts"].items():
                items.append(
                    {
                        "id": aid,
                        "display_name": info.get("display_name") or info.get("email") or aid,
                        "email": info.get("email") or aid,
                        "tenant_id": info.get("tenant_id") or "",
                        "authorized_at": info.get("authorized_at") or 0.0,
                        "has_refresh_token": bool(info.get("refresh_token")),
                    }
                )
            items.sort(key=lambda x: x["authorized_at"], reverse=True)
            return items

    def get_active_account_id(self) -> str:
        with self._lock:
            active = self._store.get("active_id", "")
            if active and active in self._store["accounts"]:
                return active
            keys = list(self._store["accounts"].keys())
            if keys:
                self._store["active_id"] = keys[0]
                return keys[0]
            return ""

    def select_account(self, account_id: str) -> bool:
        with self._lock:
            if account_id not in self._store["accounts"]:
                return False
            self._store["active_id"] = account_id
            self._save_tokens_locked()
            return True

    def sign_out(self, account_id: Optional[str] = None) -> dict:
        with self._lock:
            target = account_id or self._store.get("active_id", "")
            removed = False
            if target and target in self._store["accounts"]:
                del self._store["accounts"][target]
                removed = True
            if self._store.get("active_id") == target:
                keys = list(self._store["accounts"].keys())
                self._store["active_id"] = keys[0] if keys else ""
            self._save_tokens_locked()
        if target:
            self._cache_clear_account(target)
        return {"success": removed, "active_account_id": self.get_active_account_id()}

    def get_status(self, default_callback_url: str = "") -> dict:
        with self._lock:
            cfg = dict(self._config)
            flow = dict(self._auth_flow)
        accounts = self.get_accounts_summary()
        active_id = self.get_active_account_id()
        return {
            "config": cfg,
            "cloud_label": _cloud_preset(cfg.get("cloud", "china"))["label"],
            "default_callback_url": default_callback_url,
            "accounts": accounts,
            "active_account_id": active_id,
            "authorized": bool(accounts),
            "dpapi_protected": os.name == "nt",
            "auth_flow": flow,
        }

    def cancel_auth(self) -> dict:
        self._device_cancel.set()
        with self._lock:
            self._pending_pkce = None
            self._auth_flow = {
                "status": "idle",
                "mode": "",
                "message": "已取消授权",
                "user_code": "",
                "verification_uri": "",
                "auth_url": "",
                "account_email": "",
                "updated_at": time.time(),
            }
            return dict(self._auth_flow)

    # ------------------------------------------------------------------
    # OAuth2: Browser PKCE + Device Code
    # ------------------------------------------------------------------

    def _require_client_id(self) -> tuple[str, str, str, str]:
        cfg = self.get_config()
        client_id = cfg["client_id"]
        if not client_id:
            raise ValueError(
                "请先填写 Microsoft Entra ID（Azure）应用的 Client ID（应用程序 ID）。"
            )
        return (
            cfg.get("cloud") or "china",
            client_id,
            cfg["tenant_id"] or DEFAULT_TENANT,
            cfg["redirect_uri"],
        )

    def _token_endpoint(self, cloud: str, tenant_id: str) -> str:
        host = _cloud_preset(cloud)["auth_host"]
        return f"{host}/{urllib.parse.quote(tenant_id)}/oauth2/v2.0/token"

    def _authorize_endpoint(self, cloud: str, tenant_id: str) -> str:
        host = _cloud_preset(cloud)["auth_host"]
        return f"{host}/{urllib.parse.quote(tenant_id)}/oauth2/v2.0/authorize"

    def _devicecode_endpoint(self, cloud: str, tenant_id: str) -> str:
        host = _cloud_preset(cloud)["auth_host"]
        return f"{host}/{urllib.parse.quote(tenant_id)}/oauth2/v2.0/devicecode"

    def _graph_base(self, cloud: str) -> str:
        return f"{_cloud_preset(cloud)['graph_host']}/v1.0"

    def _store_token_response(
        self, token_data: dict, cloud: str, client_id: str, tenant_id: str
    ) -> dict:
        access_token = token_data.get("access_token")
        if not access_token:
            raise RuntimeError(token_data.get("error_description") or "未获取到 access_token")

        expires_in = int(token_data.get("expires_in") or 3600)
        expires_at = time.time() + expires_in

        # Extract identity from id_token / access_token JWT claims first (requires no User.Read)
        claims = _decode_jwt_payload(token_data.get("id_token") or "")
        if not claims:
            claims = _decode_jwt_payload(access_token)
        email = (
            claims.get("preferred_username")
            or claims.get("upn")
            or claims.get("email")
            or claims.get("unique_name")
            or ""
        ).strip()
        display_name = (claims.get("name") or "").strip()
        graph_id = (claims.get("oid") or claims.get("sub") or "").strip()

        # Optional enrichment via Graph /me (only succeeds if User.Read is granted)
        try:
            me_resp = requests.get(
                f"{self._graph_base(cloud)}/me",
                headers={"Authorization": f"Bearer {access_token}"},
                params={"$select": "id,displayName,mail,userPrincipalName"},
                timeout=15,
            )
            if me_resp.status_code == 200:
                me = me_resp.json()
                email = (me.get("mail") or me.get("userPrincipalName") or email).strip()
                display_name = (me.get("displayName") or display_name).strip()
                graph_id = (me.get("id") or graph_id).strip()
        except Exception:
            pass

        if not email:
            email = graph_id or f"outlook_{int(time.time())}"
        if not display_name:
            display_name = email
        account_id = email.lower()

        record = {
            "id": account_id,
            "graph_id": graph_id,
            "email": email,
            "display_name": display_name,
            "cloud": cloud,
            "client_id": client_id,
            "tenant_id": tenant_id,
            "access_token": access_token,
            "refresh_token": token_data.get("refresh_token") or "",
            "expires_at": expires_at,
            "scope": token_data.get("scope") or _scope_for_cloud(cloud),
            "authorized_at": time.time(),
        }
        with self._lock:
            self._store["accounts"][account_id] = record
            self._store["active_id"] = account_id
            self._save_tokens_locked()
            self._auth_flow = {
                "status": "success",
                "mode": self._auth_flow.get("mode", ""),
                "message": f"授权成功：{display_name} ({email})",
                "user_code": "",
                "verification_uri": "",
                "auth_url": "",
                "account_email": email,
                "updated_at": time.time(),
            }
        return record

    def start_browser_auth(self, default_callback_url: str) -> dict:
        cloud, client_id, tenant_id, custom_redirect = self._require_client_id()
        redirect_uri = custom_redirect or default_callback_url
        if not redirect_uri:
            raise ValueError("缺少回调地址（redirect_uri）")

        self._device_cancel.set()
        verifier = secrets.token_urlsafe(48)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
            .rstrip(b"=")
            .decode("ascii")
        )
        state = secrets.token_urlsafe(24)
        scope = _scope_for_cloud(cloud)

        params = {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "response_mode": "query",
            "scope": scope,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        auth_url = f"{self._authorize_endpoint(cloud, tenant_id)}?{urllib.parse.urlencode(params)}"

        with self._lock:
            self._pending_pkce = {
                "state": state,
                "verifier": verifier,
                "cloud": cloud,
                "client_id": client_id,
                "tenant_id": tenant_id,
                "redirect_uri": redirect_uri,
                "scope": scope,
                "created_at": time.time(),
            }
            self._auth_flow = {
                "status": "waiting_browser",
                "mode": "browser",
                "message": "已在浏览器打开微软登录页，请完成登录与授权...",
                "user_code": "",
                "verification_uri": "",
                "auth_url": auth_url,
                "account_email": "",
                "updated_at": time.time(),
            }
            return dict(self._auth_flow)

    def handle_browser_callback(
        self,
        code: str = "",
        state: str = "",
        error: str = "",
        error_description: str = "",
    ) -> tuple[bool, str]:
        with self._lock:
            pending = self._pending_pkce
            self._pending_pkce = None

        if error:
            msg = f"微软授权被拒绝或失败：{error} {error_description}".strip()
            with self._lock:
                self._auth_flow.update(
                    {"status": "error", "message": msg, "updated_at": time.time()}
                )
            return False, msg

        if not pending or not code or state != pending.get("state"):
            msg = "授权回调无效或已过期，请返回桌面应用重新点击授权。"
            with self._lock:
                self._auth_flow.update(
                    {"status": "error", "message": msg, "updated_at": time.time()}
                )
            return False, msg

        try:
            cloud = pending.get("cloud") or "china"
            resp = requests.post(
                self._token_endpoint(cloud, pending["tenant_id"]),
                data={
                    "client_id": pending["client_id"],
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": pending["redirect_uri"],
                    "code_verifier": pending["verifier"],
                    "scope": pending.get("scope") or _scope_for_cloud(cloud),
                },
                timeout=25,
            )
            data = resp.json()
            if resp.status_code != 200 or "access_token" not in data:
                err_msg = data.get("error_description") or data.get("error") or resp.text[:200]
                raise RuntimeError(err_msg)
            rec = self._store_token_response(data, cloud, pending["client_id"], pending["tenant_id"])
            return True, f"已成功授权邮箱：{rec['display_name']} ({rec['email']})"
        except Exception as exc:
            logger.exception("OAuth2 code exchange failed")
            msg = f"换取令牌失败：{exc}"
            with self._lock:
                self._auth_flow.update(
                    {"status": "error", "message": msg, "updated_at": time.time()}
                )
            return False, msg

    def start_device_code_auth(self) -> dict:
        cloud, client_id, tenant_id, _ = self._require_client_id()
        scope = _scope_for_cloud(cloud)
        self._device_cancel.set()

        resp = requests.post(
            self._devicecode_endpoint(cloud, tenant_id),
            data={"client_id": client_id, "scope": scope},
            timeout=20,
        )
        data = resp.json()
        if resp.status_code != 200 or "device_code" not in data:
            err = data.get("error_description") or data.get("error") or resp.text[:240]
            raise RuntimeError(
                f"启动设备码登录失败：{err}（请确认在 Entra ID 应用的「身份验证 -> 高级设置」中启用了“允许公共客户端流”）"
            )

        device_code = data["device_code"]
        user_code = data.get("user_code", "")
        verification_uri = data.get("verification_uri") or _cloud_preset(cloud)["device_login_url"]
        interval = max(3, int(data.get("interval") or 5))
        expires_in = int(data.get("expires_in") or 900)
        deadline = time.time() + expires_in

        cancel_evt = threading.Event()
        self._device_cancel = cancel_evt

        with self._lock:
            self._pending_pkce = None
            self._auth_flow = {
                "status": "waiting_device",
                "mode": "device",
                "message": f"请在浏览器打开验证页面并输入代码：{user_code}",
                "user_code": user_code,
                "verification_uri": verification_uri,
                "auth_url": verification_uri,
                "account_email": "",
                "updated_at": time.time(),
            }
            snapshot = dict(self._auth_flow)

        def _poll() -> None:
            cur_interval = interval
            while not cancel_evt.is_set() and time.time() < deadline:
                if cancel_evt.wait(cur_interval):
                    return
                try:
                    r = requests.post(
                        self._token_endpoint(cloud, tenant_id),
                        data={
                            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                            "client_id": client_id,
                            "device_code": device_code,
                        },
                        timeout=20,
                    )
                    payload = r.json()
                    if r.status_code == 200 and "access_token" in payload:
                        self._store_token_response(payload, cloud, client_id, tenant_id)
                        return
                    err = payload.get("error", "")
                    if err == "authorization_pending":
                        continue
                    if err == "slow_down":
                        cur_interval += 5
                        continue
                    err_desc = payload.get("error_description") or err or "设备码登录失败"
                    with self._lock:
                        self._auth_flow.update(
                            {"status": "error", "message": err_desc, "updated_at": time.time()}
                        )
                    return
                except Exception as exc:
                    logger.exception("Device code poll error")
                    with self._lock:
                        self._auth_flow.update(
                            {"status": "error", "message": f"网络异常：{exc}", "updated_at": time.time()}
                        )
                    return

            if not cancel_evt.is_set():
                with self._lock:
                    self._auth_flow.update(
                        {"status": "error", "message": "设备码已过期，请重新获取。", "updated_at": time.time()}
                    )

        threading.Thread(target=_poll, daemon=True).start()
        return snapshot

    # ------------------------------------------------------------------
    # Token refresh & Graph HTTP helper
    # ------------------------------------------------------------------

    def _get_valid_access_token(self, account_id: Optional[str] = None) -> tuple[str, dict]:
        aid = account_id or self.get_active_account_id()
        if not aid:
            raise RuntimeError("尚未授权任何 Outlook 邮箱账号。")

        with self._lock:
            rec = dict(self._store["accounts"].get(aid) or {})
        if not rec:
            raise RuntimeError(f"邮箱账号不存在：{aid}")

        if rec.get("access_token") and time.time() < float(rec.get("expires_at") or 0) - 120:
            return rec["access_token"], rec

        refresh_token = rec.get("refresh_token")
        if not refresh_token:
            raise RuntimeError("登录令牌已过期且无刷新令牌，请重新授权 Outlook。")

        cfg = self.get_config()
        cloud = rec.get("cloud") or cfg.get("cloud") or "china"
        client_id = rec.get("client_id") or cfg.get("client_id")
        tenant_id = rec.get("tenant_id") or cfg.get("tenant_id") or DEFAULT_TENANT
        resp = requests.post(
            self._token_endpoint(cloud, tenant_id),
            data={
                "client_id": client_id,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "scope": _scope_for_cloud(cloud),
            },
            timeout=25,
        )
        data = resp.json()
        if resp.status_code != 200 or "access_token" not in data:
            err = data.get("error_description") or data.get("error") or resp.text[:200]
            raise RuntimeError(f"自动刷新令牌失败，请重新授权 Outlook：{err}")

        new_access = data["access_token"]
        new_refresh = data.get("refresh_token") or refresh_token
        expires_at = time.time() + int(data.get("expires_in") or 3600)
        with self._lock:
            if aid in self._store["accounts"]:
                self._store["accounts"][aid]["access_token"] = new_access
                self._store["accounts"][aid]["refresh_token"] = new_refresh
                self._store["accounts"][aid]["expires_at"] = expires_at
                self._save_tokens_locked()
                rec = dict(self._store["accounts"][aid])
        return new_access, rec

    def _graph_get(
        self,
        path_or_url: str,
        account_id: Optional[str] = None,
        params: Optional[dict] = None,
        extra_headers: Optional[dict] = None,
        raw_bytes: bool = False,
    ):
        token, rec = self._get_valid_access_token(account_id)
        cloud = rec.get("cloud") or self.get_config().get("cloud") or "china"
        graph_base = self._graph_base(cloud)
        url = path_or_url if path_or_url.startswith("https://") else f"{graph_base}{path_or_url}"
        headers = {"Authorization": f"Bearer {token}"}
        if extra_headers:
            headers.update(extra_headers)
        resp = self._http.get(url, headers=headers, params=params, timeout=30)
        if resp.status_code == 401:
            aid = account_id or self.get_active_account_id()
            with self._lock:
                if aid in self._store["accounts"]:
                    self._store["accounts"][aid]["expires_at"] = 0
            token, _ = self._get_valid_access_token(aid)
            headers["Authorization"] = f"Bearer {token}"
            resp = self._http.get(url, headers=headers, params=params, timeout=30)

        if resp.status_code >= 400:
            try:
                err_obj = resp.json().get("error", {})
                detail = f"{err_obj.get('code', '')}: {err_obj.get('message', '')}".strip(": ")
            except Exception:
                detail = resp.text[:240]
            raise RuntimeError(f"Microsoft Graph API 错误 ({resp.status_code}): {detail}")

        return resp.content if raw_bytes else resp.json()

    # ------------------------------------------------------------------
    # Mail browsing, search, attachments & export
    # ------------------------------------------------------------------

    def list_folders(self, account_id: Optional[str] = None, use_cache: bool = False) -> list[dict]:
        aid = account_id or self.get_active_account_id()
        if use_cache and aid:
            cached = self._cache_get(aid, "folders")
            if cached and isinstance(cached.get("folders"), list):
                return cached["folders"]

        data = self._graph_get(
            "/me/mailFolders",
            account_id=aid,
            params={
                "$top": 50,
                "$select": "id,displayName,totalItemCount,unreadItemCount,childFolderCount",
            },
        )
        folders = []
        for f in data.get("value", []):
            raw_name = (f.get("displayName") or "").strip()
            label = WELL_KNOWN_FOLDER_LABELS.get(raw_name.lower(), raw_name)
            folders.append(
                {
                    "id": f.get("id", ""),
                    "display_name": raw_name,
                    "label": label,
                    "total_count": int(f.get("totalItemCount") or 0),
                    "unread_count": int(f.get("unreadItemCount") or 0),
                }
            )
        # Put Inbox, Sent, Drafts, Archive near top (both English-mapped and native Chinese names)
        order = {
            "收件箱": 0,
            "已发送": 1,
            "已发送邮件": 1,
            "草稿箱": 2,
            "草稿": 2,
            "归档": 3,
            "存档": 3,
            "发件箱": 4,
            "已删除": 5,
            "已删除邮件": 5,
            "垃圾邮件": 6,
        }
        folders.sort(key=lambda x: (order.get(x["label"], 50), x["label"]))
        if aid:
            self._cache_set(aid, "folders", {"folders": folders})
        return folders

    def _normalize_message_summary(self, m: dict) -> dict:
        from_ea = (m.get("from") or {}).get("emailAddress") or {}
        return {
            "id": m.get("id", ""),
            "subject": (m.get("subject") or "").strip() or "(无主题)",
            "from_name": (from_ea.get("name") or from_ea.get("address") or "未知发件人").strip(),
            "from_address": (from_ea.get("address") or "").strip(),
            "to_text": _format_recipients(m.get("toRecipients")),
            "received_at": m.get("receivedDateTime") or "",
            "is_read": bool(m.get("isRead", True)),
            "has_attachments": bool(m.get("hasAttachments", False)),
            "preview": (m.get("bodyPreview") or "").strip(),
            "conversation_id": m.get("conversationId") or "",
        }

    def list_messages(
        self,
        account_id: Optional[str] = None,
        folder_id: str = "inbox",
        search: Optional[str] = None,
        top: int = 30,
        skip: int = 0,
        next_link: Optional[str] = None,
        use_cache: bool = False,
    ) -> dict:
        aid = account_id or self.get_active_account_id()
        cache_key = f"list:{folder_id}" if (not search and not next_link and skip == 0) else ""
        if use_cache and aid and cache_key:
            cached = self._cache_get(aid, cache_key)
            if cached and isinstance(cached.get("messages"), list):
                return cached

        select_fields = (
            "id,subject,from,toRecipients,receivedDateTime,isRead,"
            "hasAttachments,bodyPreview,conversationId"
        )
        if next_link:
            allowed_hosts = tuple(p["graph_host"] for p in CLOUD_PRESETS.values())
            if not next_link.startswith(allowed_hosts):
                raise ValueError("Invalid next_link")
            data = self._graph_get(
                next_link,
                account_id=aid,
                extra_headers={"ConsistencyLevel": "eventual"},
            )
        elif search and search.strip():
            escaped = search.strip().replace('"', " ")
            data = self._graph_get(
                "/me/messages",
                account_id=aid,
                params={
                    "$search": f'"{escaped}"',
                    "$top": top,
                    "$select": select_fields,
                },
                extra_headers={"ConsistencyLevel": "eventual"},
            )
        else:
            safe_folder = urllib.parse.quote(folder_id or "inbox", safe="")
            data = self._graph_get(
                f"/me/mailFolders/{safe_folder}/messages",
                account_id=aid,
                params={
                    "$top": top,
                    "$skip": skip,
                    "$orderby": "receivedDateTime desc",
                    "$select": select_fields,
                },
            )

        msgs = [self._normalize_message_summary(m) for m in data.get("value", [])]
        result = {
            "count": len(msgs),
            "messages": msgs,
            "next_link": data.get("@odata.nextLink") or "",
        }
        if aid and cache_key:
            self._cache_set(aid, cache_key, result)
            # Silently warm local cache for the top 5 emails in the background
            self.prefetch_messages([m["id"] for m in msgs[:5]], account_id=aid)
        return result

    def prefetch_messages(self, message_ids: list[str], account_id: Optional[str] = None) -> None:
        """Warm local cache for recent messages in a background thread."""
        aid = account_id or self.get_active_account_id()
        if not aid or not message_ids:
            return
        missing = [mid for mid in message_ids if mid and not self._cache_get(aid, f"msg:{mid}")]
        if not missing:
            return

        def _run() -> None:
            with ThreadPoolExecutor(max_workers=3) as pool:
                for mid in missing[:5]:
                    pool.submit(self._safe_prefetch_one, mid, aid)

        threading.Thread(target=_run, daemon=True).start()

    def _safe_prefetch_one(self, message_id: str, account_id: str) -> None:
        try:
            self.get_message(message_id, account_id=account_id, use_cache=True)
        except Exception:
            pass

    @staticmethod
    def _inline_cid_images(html: str, inline_map: dict[str, tuple[str, str]]) -> str:
        """Replace cid:... image references in HTML with base64 data URIs."""
        if not html or not inline_map:
            return html

        def _repl(match: re.Match) -> str:
            quote_char = match.group(1) or ""
            raw_cid = match.group(2).strip()
            decoded = urllib.parse.unquote(raw_cid).strip("<>").strip()
            hit = (
                inline_map.get(decoded.lower())
                or inline_map.get(raw_cid.lower())
                or inline_map.get(decoded.split("@")[0].lower())
            )
            if not hit:
                return match.group(0)
            ctype, b64_data = hit
            return f"src={quote_char}data:{ctype};base64,{b64_data}{quote_char}"

        return re.sub(
            r"""src\s*=\s*(["']?)cid:([^"'\s>]+)\1""",
            _repl,
            html,
            flags=re.IGNORECASE,
        )

    def get_message(
        self, message_id: str, account_id: Optional[str] = None, use_cache: bool = True
    ) -> dict:
        aid = account_id or self.get_active_account_id()
        if use_cache and aid:
            cached = self._cache_get(aid, f"msg:{message_id}")
            if cached:
                return cached

        mid = urllib.parse.quote(message_id, safe="")
        m = self._graph_get(
            f"/me/messages/{mid}",
            account_id=aid,
            params={
                "$select": (
                    "id,subject,from,toRecipients,ccRecipients,receivedDateTime,"
                    "sentDateTime,isRead,hasAttachments,body,bodyPreview,"
                    "conversationId,internetMessageId,webLink"
                )
            },
        )
        body = m.get("body") or {}
        body_type = (body.get("contentType") or "text").lower()
        body_content = body.get("content") or ""
        has_cid = body_type == "html" and ("cid:" in body_content.lower())

        attachments = []
        inline_map: dict[str, tuple[str, str]] = {}
        if m.get("hasAttachments") or has_cid:
            try:
                # Fetch lightweight metadata first so large non-inline files are NOT downloaded
                att_data = self._graph_get(
                    f"/me/messages/{mid}/attachments",
                    account_id=aid,
                    params={"$select": "id,name,contentType,size,isInline"},
                )
                inline_fetch_ids = []
                for a in att_data.get("value", []):
                    is_inline = bool(a.get("isInline", False))
                    name = a.get("name") or "attachment"
                    ctype = a.get("contentType") or "application/octet-stream"
                    sz = int(a.get("size") or 0)
                    att_id = a.get("id", "")

                    attachments.append(
                        {
                            "id": att_id,
                            "name": name,
                            "content_type": ctype,
                            "size": sz,
                            "is_inline": is_inline,
                            "content_id": "",
                        }
                    )
                    # Only fetch contentBytes for inline images (never big non-inline docs)
                    if has_cid and att_id and sz <= 8 * 1024 * 1024 and (
                        is_inline or ctype.lower().startswith("image/")
                    ):
                        inline_fetch_ids.append(att_id)

                if inline_fetch_ids:
                    def _fetch_inline(att_id_one: str) -> Optional[dict]:
                        try:
                            qaid = urllib.parse.quote(att_id_one, safe="")
                            return self._graph_get(
                                f"/me/messages/{mid}/attachments/{qaid}",
                                account_id=aid,
                            )
                        except Exception:
                            return None

                    if len(inline_fetch_ids) == 1:
                        fetched_list = [_fetch_inline(inline_fetch_ids[0])]
                    else:
                        with ThreadPoolExecutor(max_workers=min(4, len(inline_fetch_ids))) as pool:
                            fetched_list = list(pool.map(_fetch_inline, inline_fetch_ids))

                    for full_att in fetched_list:
                        if not full_att:
                            continue
                        content_bytes = full_att.get("contentBytes")
                        if not content_bytes:
                            continue
                        cid = (full_att.get("contentId") or "").strip("<>").strip()
                        name = full_att.get("name") or ""
                        ctype = full_att.get("contentType") or "image/png"
                        if cid:
                            inline_map[cid.lower()] = (ctype, content_bytes)
                            inline_map[cid.split("@")[0].lower()] = (ctype, content_bytes)
                        if name:
                            inline_map[name.lower()] = (ctype, content_bytes)
            except Exception:
                logger.exception("Failed to list attachments for %s", message_id)

        if has_cid and inline_map:
            body_content = self._inline_cid_images(body_content, inline_map)

        from_ea = (m.get("from") or {}).get("emailAddress") or {}
        detail = {
            "id": m.get("id", ""),
            "subject": (m.get("subject") or "").strip() or "(无主题)",
            "from_name": (from_ea.get("name") or from_ea.get("address") or "未知发件人").strip(),
            "from_address": (from_ea.get("address") or "").strip(),
            "from_text": _format_recipient(m.get("from")),
            "to_text": _format_recipients(m.get("toRecipients")),
            "cc_text": _format_recipients(m.get("ccRecipients")),
            "received_at": m.get("receivedDateTime") or "",
            "sent_at": m.get("sentDateTime") or "",
            "is_read": bool(m.get("isRead", True)),
            "has_attachments": bool(m.get("hasAttachments", False)),
            "body_type": body_type,
            "body_content": body_content,
            "preview": (m.get("bodyPreview") or "").strip(),
            "conversation_id": m.get("conversationId") or "",
            "web_link": m.get("webLink") or "",
            "attachments": attachments,
        }
        if aid:
            self._cache_set(aid, f"msg:{message_id}", detail)
        return detail

    def download_attachment(
        self, message_id: str, attachment_id: str, account_id: Optional[str] = None
    ) -> tuple[str, str, bytes]:
        mid = urllib.parse.quote(message_id, safe="")
        aid = urllib.parse.quote(attachment_id, safe="")
        att = self._graph_get(f"/me/messages/{mid}/attachments/{aid}", account_id=account_id)
        name = att.get("name") or "attachment.bin"
        ctype = att.get("contentType") or "application/octet-stream"
        b64 = att.get("contentBytes")
        if b64 is None:
            raise RuntimeError("此附件类型不支持直接下载（可能为云端引用附件或嵌套邮件项）。")
        return name, ctype, base64.b64decode(b64)

    def download_eml(self, message_id: str, account_id: Optional[str] = None) -> bytes:
        mid = urllib.parse.quote(message_id, safe="")
        return self._graph_get(f"/me/messages/{mid}/$value", account_id=account_id, raw_bytes=True)

    def build_messages_csv(
        self,
        account_id: Optional[str] = None,
        folder_id: str = "inbox",
        search: Optional[str] = None,
        limit: int = 200,
    ) -> tuple[bytes, int]:
        collected: list[dict] = []
        next_link = ""
        skip = 0
        while len(collected) < limit:
            batch = min(50, limit - len(collected))
            page = self.list_messages(
                account_id=account_id,
                folder_id=folder_id,
                search=search,
                top=batch,
                skip=skip if not next_link else 0,
                next_link=next_link or None,
            )
            msgs = page["messages"]
            if not msgs:
                break
            collected.extend(msgs)
            next_link = page.get("next_link") or ""
            skip += len(msgs)
            if not next_link:
                break

        buf = io.StringIO()
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(["时间", "发件人", "发件邮箱", "收件人", "主题", "含附件", "正文预览", "会话ID"])
        for m in collected:
            writer.writerow(
                [
                    m["received_at"],
                    m["from_name"],
                    m["from_address"],
                    m["to_text"],
                    m["subject"],
                    "是" if m["has_attachments"] else "否",
                    m["preview"],
                    m["conversation_id"],
                ]
            )
        return buf.getvalue().encode("utf-8"), len(collected)

    def batch_export_to_dir(
        self,
        out_dir: Path,
        account_id: Optional[str] = None,
        folder_id: str = "inbox",
        search: Optional[str] = None,
        limit: int = 50,
        include_eml: bool = True,
        include_attachments: bool = True,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> dict:
        out_dir = out_dir.resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        eml_dir = out_dir / "eml"
        att_root = out_dir / "attachments"
        if include_eml:
            eml_dir.mkdir(exist_ok=True)
        if include_attachments:
            att_root.mkdir(exist_ok=True)

        if progress_cb:
            progress_cb(f"正在拉取待导出邮件列表（最多 {limit} 封）...")

        collected: list[dict] = []
        next_link = ""
        skip = 0
        while len(collected) < limit:
            batch = min(50, limit - len(collected))
            page = self.list_messages(
                account_id=account_id,
                folder_id=folder_id,
                search=search,
                top=batch,
                skip=skip if not next_link else 0,
                next_link=next_link or None,
            )
            msgs = page["messages"]
            if not msgs:
                break
            collected.extend(msgs)
            next_link = page.get("next_link") or ""
            skip += len(msgs)
            if not next_link:
                break

        csv_buf = io.StringIO()
        csv_buf.write("\ufeff")
        writer = csv.writer(csv_buf)
        writer.writerow(["序号", "时间", "发件人", "发件邮箱", "收件人", "主题", "含附件", "EML文件", "正文预览"])

        eml_count = 0
        att_count = 0
        total = len(collected)
        for idx, m in enumerate(collected, 1):
            if progress_cb:
                progress_cb(f"正在导出第 {idx}/{total} 封：{m['subject'][:36]}")
            date_prefix = (m["received_at"][:10] or "unknown").replace("-", "")
            base_name = f"{idx:03d}_{date_prefix}_{_safe_filename(m['subject'], 'mail', 50)}"
            eml_rel = ""

            if include_eml:
                try:
                    raw_eml = self.download_eml(m["id"], account_id=account_id)
                    eml_file = eml_dir / f"{base_name}.eml"
                    eml_file.write_bytes(raw_eml)
                    eml_rel = f"eml/{eml_file.name}"
                    eml_count += 1
                except Exception:
                    logger.exception("Failed to export eml for %s", m["id"])

            if include_attachments and m.get("has_attachments"):
                try:
                    mid = urllib.parse.quote(m["id"], safe="")
                    att_list = self._graph_get(
                        f"/me/messages/{mid}/attachments",
                        account_id=account_id,
                        params={"$select": "id,name,isInline"},
                    ).get("value", [])
                    for a in att_list:
                        if a.get("isInline"):
                            continue
                        try:
                            fname, _, raw_att = self.download_attachment(
                                m["id"], a["id"], account_id=account_id
                            )
                            sub = att_root / base_name
                            sub.mkdir(exist_ok=True)
                            (sub / _safe_filename(fname, "attachment", 80)).write_bytes(raw_att)
                            att_count += 1
                        except Exception:
                            continue
                except Exception:
                    logger.exception("Failed to export attachments for %s", m["id"])

            writer.writerow(
                [
                    idx,
                    m["received_at"],
                    m["from_name"],
                    m["from_address"],
                    m["to_text"],
                    m["subject"],
                    "是" if m["has_attachments"] else "否",
                    eml_rel,
                    m["preview"],
                ]
            )

        (out_dir / "emails.csv").write_bytes(csv_buf.getvalue().encode("utf-8"))
        summary = f"邮件导出完成：{total} 封（EML {eml_count} 封，附件 {att_count} 个）"
        return {
            "total": total,
            "eml_count": eml_count,
            "att_count": att_count,
            "out_dir": str(out_dir),
            "summary": summary,
        }
