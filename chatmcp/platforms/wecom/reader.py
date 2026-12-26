"""Main WeComReader class — unified interface for WeCom chat data access."""

import os
import shutil
import sqlite3
import time
from typing import Optional

from .crypto.decrypt import decrypt_database, is_plain_sqlite, is_wxsqlite3_aes128_page1, verify_key
from .crypto.key_extract import extract_key
from .db.contact import build_user_map, get_group_members, list_contacts
from .db.message import get_message_count, get_messages, search_messages
from .db.session import get_session_count, list_sessions


class WeComReader:
    """Agent-reusable WeCom (企业微信) local chat reader.

    Usage:
        reader = WeComReader()           # auto-detect
        reader = WeComReader(db_dir=...) # explicit path

        # One-step init + decrypt
        reader.init()

        # Query
        sessions = reader.list_sessions()
        msgs = reader.get_messages("R:12345")
        results = reader.search_messages("keyword")
        contacts = reader.contacts()
    """

    def __init__(
        self,
        db_dir: Optional[str] = None,
        decrypted_dir: Optional[str] = None,
        key_map: Optional[dict] = None,
        raw_key: Optional[str] = None,
    ):
        """Initialize reader.

        Args:
            db_dir: Path to WeCom Data directory (auto-detected if None).
            decrypted_dir: Path for decrypted DB output (default: ./wxwork_decrypted).
            key_map: Pre-extracted key map from extract_key(). If None, init() will extract.
            raw_key: Optional 32-char hex key (e.g. loaded from cache) used directly without scanning.
        """
        self._db_dir = db_dir
        self._decrypted_dir = decrypted_dir or os.path.join(os.getcwd(), "wxwork_decrypted")
        self._key_map = key_map
        self._raw_key = raw_key.strip().lower() if raw_key else None
        self._user_map: Optional[dict] = None
        self._cache_mapping: Optional[dict] = None
        self._cache_mapping_ts: float = 0.0
        self._file_index: Optional[dict] = None
        self._file_index_ts: float = 0.0
        self._self_id: Optional[int] = None
        self._self_id_loaded: bool = False

    @property
    def db_dir(self) -> Optional[str]:
        return self._db_dir

    @property
    def decrypted_dir(self) -> str:
        return self._decrypted_dir

    def status(self) -> dict:
        """Check current status of decrypted data."""
        result = {
            "db_dir": self._db_dir,
            "decrypted_dir": self._decrypted_dir,
            "decrypted": os.path.isdir(self._decrypted_dir),
            "databases": {},
        }

        if os.path.isdir(self._decrypted_dir):
            for name in os.listdir(self._decrypted_dir):
                path = os.path.join(self._decrypted_dir, name)
                if name.endswith(".db") and os.path.isfile(path):
                    sz = os.path.getsize(path)
                    try:
                        conn = sqlite3.connect(path)
                        tables = [
                            r[0]
                            for r in conn.execute(
                                "SELECT name FROM sqlite_master WHERE type='table'"
                            ).fetchall()
                        ]
                        conn.close()
                    except Exception:
                        tables = []
                    result["databases"][name] = {
                        "size_mb": round(sz / 1024 / 1024, 1),
                        "tables": tables,
                    }

        return result

    def init(
        self,
        timeout: int = 120,
        verbose: bool = False,
        auto_wal: bool = True,
        progress_cb=None,
    ) -> dict:
        """Extract keys from WXWork.exe (if needed) and decrypt all databases.

        Args:
            timeout: Max seconds for memory scan per process.
            verbose: Print progress.
            auto_wal: Merge non-empty -wal files when decrypting.
            progress_cb: Optional callable(str) for progress updates.

        Returns:
            Dict with success status, key count, db count, WAL stats, etc.
        """
        # Extract keys if neither raw_key nor key_map is provided
        if self._key_map is None and not self._raw_key:
            if verbose:
                print("[*] Extracting keys from WXWork.exe memory...")
            self._key_map = extract_key(
                db_dir=self._db_dir, timeout=timeout, verbose=verbose, progress_cb=progress_cb
            )
            if self._key_map.get("_primary_key"):
                self._raw_key = self._key_map["_primary_key"]

        if self._key_map and self._key_map.get("_db_dir") and not self._db_dir:
            self._db_dir = self._key_map["_db_dir"]
        if not self._db_dir:
            raise RuntimeError("No db_dir found")

        # Decrypt databases
        os.makedirs(self._decrypted_dir, exist_ok=True)
        success = 0
        copied = 0
        failed = 0
        wal_merged_dbs = 0
        wal_merged_pages = 0

        for root, dirs, files in os.walk(self._db_dir):
            dirs[:] = [d for d in dirs if d not in ("-journal",)]
            for name in files:
                if not name.endswith(".db") or name.endswith("-wal") or name.endswith("-shm"):
                    continue
                path = os.path.join(root, name)
                rel = os.path.relpath(path, self._db_dir)
                out_path = os.path.join(self._decrypted_dir, rel)

                try:
                    if os.path.getsize(path) < 4096:
                        continue
                    with open(path, "rb") as f:
                        page1 = f.read(4096)
                except OSError:
                    failed += 1
                    continue

                if is_plain_sqlite(page1):
                    try:
                        os.makedirs(os.path.dirname(out_path), exist_ok=True)
                        shutil.copy2(path, out_path)
                        copied += 1
                    except OSError:
                        failed += 1
                    continue

                if not is_wxsqlite3_aes128_page1(page1):
                    failed += 1
                    continue

                # Find key for this DB
                salt_hex = page1[:16].hex()
                key_hex = self._key_map.get(salt_hex) if self._key_map else None
                if not key_hex and self._raw_key:
                    try:
                        if verify_key(bytes.fromhex(self._raw_key), page1):
                            key_hex = self._raw_key
                    except ValueError:
                        pass
                if not key_hex and self._key_map:
                    for k, v in self._key_map.items():
                        if k.startswith("_"):
                            continue
                        if verify_key(bytes.fromhex(v), page1):
                            key_hex = v
                            break

                if not key_hex:
                    failed += 1
                    continue

                try:
                    if progress_cb:
                        progress_cb(f"正在解密 {rel} ...")
                    wal_pages = decrypt_database(
                        path, out_path, bytes.fromhex(key_hex), auto_wal=auto_wal
                    )
                    success += 1
                    if wal_pages > 0:
                        wal_merged_dbs += 1
                        wal_merged_pages += wal_pages
                except Exception:
                    failed += 1

        # Invalidate cached lookups so refreshed data is visible immediately
        self._user_map = None
        self._cache_mapping = None
        self._cache_mapping_ts = 0.0
        self._file_index = None
        self._file_index_ts = 0.0
        self._self_id = None
        self._self_id_loaded = False

        return {
            "success": success > 0,
            "decrypted": success,
            "copied": copied,
            "failed": failed,
            "wal_merged_dbs": wal_merged_dbs,
            "wal_merged_pages": wal_merged_pages,
            "decrypted_dir": self._decrypted_dir,
            "primary_key": self._raw_key,
        }

    def _get_db_path(self, name: str) -> Optional[str]:
        """Get path to a decrypted database file."""
        if not os.path.isdir(self._decrypted_dir):
            return None
        path = os.path.join(self._decrypted_dir, name)
        return path if os.path.isfile(path) else None

    def _ensure_user_map(self):
        """Lazy-load user map for sender name resolution."""
        if self._user_map is not None:
            return
        user_db = self._get_db_path("user.db")
        if user_db:
            self._user_map = build_user_map(user_db)
        else:
            self._user_map = {}

    def _load_cache_mapping(self, max_age: float = 15.0) -> dict:
        """Load 306x/308x key -> (type, file_name) from the WeCom CacheMapping DB (auto-refreshed)."""
        now = time.monotonic()
        if self._cache_mapping is not None and (now - self._cache_mapping_ts) < max_age:
            return self._cache_mapping
        mapping: dict = {}
        if not self._db_dir:
            self._cache_mapping = mapping
            self._cache_mapping_ts = now
            return self._cache_mapping
        uid_dir = os.path.dirname(os.path.normpath(self._db_dir))
        map_dir = os.path.join(uid_dir, "CacheMapping")
        if not os.path.isdir(map_dir):
            self._cache_mapping = mapping
            self._cache_mapping_ts = now
            return self._cache_mapping
        for fn in os.listdir(map_dir):
            if not fn.endswith(".db"):
                continue
            try:
                conn = sqlite3.connect(os.path.join(map_dir, fn))
                for mtype, key, fname in conn.execute(
                    "SELECT type, key, file_name FROM mapping"
                ):
                    mapping[key] = (str(mtype), fname)
                conn.close()
            except sqlite3.Error:
                continue
        self._cache_mapping = mapping
        self._cache_mapping_ts = now
        return self._cache_mapping

    def _load_file_index(self, max_age: float = 15.0) -> dict:
        """Build a filename(lower) -> (kind, full_path) index over Cache/File and Cache/Image."""
        now = time.monotonic()
        if self._file_index is not None and (now - self._file_index_ts) < max_age:
            return self._file_index
        idx: dict = {}
        uid_dir = self._uid_dir()
        if uid_dir:
            for kind, sub in (("file", "File"), ("image", "Image")):
                root_dir = os.path.join(uid_dir, "Cache", sub)
                if not os.path.isdir(root_dir):
                    continue
                for r, _dirs, files in os.walk(root_dir):
                    for fn in files:
                        key = fn.lower()
                        full = os.path.join(r, fn)
                        if key not in idx:
                            idx[key] = (kind, full)
        self._file_index = idx
        self._file_index_ts = now
        return idx

    def _uid_dir(self) -> Optional[str]:
        return os.path.dirname(os.path.normpath(self._db_dir)) if self._db_dir else None

    def _detect_self_id(self) -> Optional[int]:
        """Infer the account owner id from S:<a>_<b> conversation ids.

        The owner appears as a participant in the vast majority of single chats.
        """
        if self._self_id_loaded:
            return self._self_id
        self._self_id_loaded = True
        session_db = self._get_db_path("session.db")
        if not session_db:
            return None
        import re as _re
        from collections import Counter
        try:
            conn = sqlite3.connect(session_db)
            counts = Counter()
            for (cid,) in conn.execute(
                "SELECT id FROM conversation_table WHERE id LIKE 'S:%'"
            ):
                m = _re.match(r"^S:(\d+)_(\d+)$", cid)
                if m:
                    counts[int(m.group(1))] += 1
                    counts[int(m.group(2))] += 1
            conn.close()
        except sqlite3.Error:
            return None
        self._self_id = counts.most_common(1)[0][0] if counts else None
        return self._self_id

    def _resolve_session_name(self, cid: str, name: str) -> str:
        """Resolve a friendly display name for single-chat / contact ids."""
        if name:
            return name
        self._ensure_user_map()
        if cid.startswith("S:"):
            parts = cid[2:].split("_")
            self_id = self._detect_self_id()
            for p in parts:
                if p.isdigit() and int(p) != self_id:
                    return self._user_map.get(int(p), "")
        for prefix in ("M:", "Y:", "O:"):
            if cid.startswith(prefix):
                tail = cid[len(prefix):]
                if tail.isdigit():
                    return self._user_map.get(int(tail), "")
        return ""

    def list_sessions(
        self,
        limit: int = 50,
        offset: int = 0,
        keyword: Optional[str] = None,
        session_type: Optional[str] = None,
    ) -> list[dict]:
        """List WeCom sessions/conversations.

        When ``keyword`` is given, filtering happens AFTER friendly names are resolved
        (single-chat names come from user.db, not session.db), case-insensitively.
        """
        session_db = self._get_db_path("session.db")
        if not session_db:
            return []

        kw = (keyword or "").strip()
        if not kw:
            sessions = list_sessions(
                session_db, limit=limit, offset=offset, session_type=session_type
            )
            for s in sessions:
                resolved = self._resolve_session_name(s["id"], s.get("name", ""))
                if resolved:
                    s["name"] = resolved
            return sessions

        # Keyword search: fetch everything, resolve names, then filter + paginate in Python
        all_sessions = list_sessions(
            session_db, limit=100000, offset=0, session_type=session_type
        )
        kw_lower = kw.lower()
        matched: list[dict] = []
        for s in all_sessions:
            resolved = self._resolve_session_name(s["id"], s.get("name", ""))
            if resolved:
                s["name"] = resolved
            haystack = f"{s.get('name', '')} {s['id']}".lower()
            if kw_lower in haystack:
                matched.append(s)
        return matched[offset : offset + limit]

    def get_messages(
        self,
        conversation_id: str,
        limit: int = 50,
        offset: int = 0,
        since: Optional[int] = None,
        until: Optional[int] = None,
    ) -> list[dict]:
        """Get messages for a conversation."""
        msg_db = self._get_db_path("message.db")
        if not msg_db:
            return []

        self._ensure_user_map()
        cache_mapping = self._load_cache_mapping()
        file_index = self._load_file_index()
        messages = get_messages(
            msg_db, conversation_id, limit=limit, offset=offset,
            since=since, until=until, cache_mapping=cache_mapping,
            uid_dir=self._uid_dir(), file_index=file_index,
        )

        # Enrich with sender names
        for msg in messages:
            sender_id = msg.get("sender_id")
            if sender_id and isinstance(sender_id, int) and sender_id in self._user_map:
                msg["sender_name"] = self._user_map[sender_id]

        return messages

    def search_messages(
        self,
        keyword: str,
        conversation_id: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        """Search messages by keyword."""
        msg_db = self._get_db_path("message.db")
        if not msg_db:
            return []

        self._ensure_user_map()
        results = search_messages(msg_db, keyword, conversation_id=conversation_id, limit=limit)

        for msg in results:
            sender_id = msg.get("sender_id")
            if sender_id and isinstance(sender_id, int) and sender_id in self._user_map:
                msg["sender_name"] = self._user_map[sender_id]

        return results

    def contacts(
        self,
        keyword: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        """List contacts."""
        user_db = self._get_db_path("user.db")
        if not user_db:
            return []
        return list_contacts(user_db, keyword=keyword, limit=limit, offset=offset)

    def group_members(self, conversation_id: str) -> dict[int, str]:
        """Get group members with nicknames."""
        session_db = self._get_db_path("session.db")
        if not session_db:
            return {}
        return get_group_members(session_db, conversation_id)

    def session_count(self) -> int:
        """Get total session count."""
        session_db = self._get_db_path("session.db")
        if not session_db:
            return 0
        return get_session_count(session_db)

    def message_count(self, conversation_id: str) -> int:
        """Get message count for a conversation."""
        msg_db = self._get_db_path("message.db")
        if not msg_db:
            return 0
        return get_message_count(msg_db, conversation_id)
