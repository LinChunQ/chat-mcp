"""wxSQLite3 AES-128-CBC database decryption for WeCom (企业微信).

Encryption parameters (from wechat-decrypt wxwork_crypto.py):
- Algorithm: AES-128-CBC per page
- Key derivation: MD5(raw_key + page_no_le32 + "sAlT")
- IV derivation: MD5 of pseudo-random initkey based on page_no
- No HMAC, no reserve area (unlike SQLCipher)
- Supports merging encrypted SQLite -wal frames into decrypted output
"""

import hashlib
import os
import sqlite3
import struct
import time
from typing import Optional

try:
    from Cryptodome.Cipher import AES
except ImportError:
    from Crypto.Cipher import AES

PAGE_SZ = 4096
SQLITE_HDR = b"SQLite format 3\x00"
WXSQLITE3_SALT = b"sAlT"


def _modmult(a: int, b: int, c: int, m: int, s: int) -> int:
    """Modular multiplication matching SQLite3MultipleCiphers."""
    q = s // a
    s = b * (s - a * q) - c * q
    if s < 0:
        s += m
    return s


def generate_initial_vector(page_no: int) -> bytes:
    """Generate per-page IV matching sqlite3mcGenerateInitialVector()."""
    z = page_no + 1
    initkey = bytearray(16)
    for idx in range(4):
        z = _modmult(52774, 40692, 3791, 2147483399, z)
        initkey[idx * 4 : idx * 4 + 4] = struct.pack("<I", z & 0xFFFFFFFF)
    return hashlib.md5(initkey).digest()


def derive_page_key(raw_key: bytes, page_no: int) -> bytes:
    """Derive per-page AES-128 key from raw_key and page number."""
    if len(raw_key) != 16:
        raise ValueError("wxSQLite3 AES-128 raw key must be 16 bytes")
    material = raw_key + struct.pack("<I", page_no) + WXSQLITE3_SALT
    return hashlib.md5(material).digest()


def aes_decrypt_block(key: bytes, block: bytes) -> bytes:
    """Decrypt a single 16-byte AES-128 block (ECB) for known-plaintext scanning."""
    return AES.new(key, AES.MODE_ECB).decrypt(block)


def is_plain_sqlite(page: bytes) -> bool:
    """Check if page starts with SQLite header (unencrypted)."""
    return page[: len(SQLITE_HDR)] == SQLITE_HDR


def has_wxsqlite3_plain_header_fragment(page: bytes) -> bool:
    """Check for wxSQLite3 AES mode: header bytes 16..23 kept in plaintext."""
    if len(page) < 24:
        return False
    header = page[16:24]
    page_size = (header[0] << 8) | header[1]
    if page_size == 1:
        page_size = 65536
    return (
        512 <= page_size <= 65536
        and (page_size & (page_size - 1)) == 0
        and header[5] == 0x40
        and header[6] == 0x20
        and header[7] == 0x20
    )


def is_wxsqlite3_aes128_page1(page: bytes) -> bool:
    """Check if page 1 is wxSQLite3 AES-128 encrypted."""
    return not is_plain_sqlite(page) and has_wxsqlite3_plain_header_fragment(page)


def _decrypt_aes128_cbc(raw_key: bytes, page_no: int, data: bytes) -> bytes:
    page_key = derive_page_key(raw_key, page_no)
    iv = generate_initial_vector(page_no)
    return AES.new(page_key, AES.MODE_CBC, iv).decrypt(data)


def decrypt_page(raw_key: bytes, page_data: bytes, page_no: int) -> bytes:
    """Decrypt one wxSQLite3 AES-128-CBC page."""
    if len(page_data) != PAGE_SZ:
        raise ValueError(f"page must be exactly {PAGE_SZ} bytes")

    data = bytearray(page_data)
    if page_no == 1 and has_wxsqlite3_plain_header_fragment(data):
        db_header_fragment = bytes(data[16:24])
        data[16:24] = data[8:16]
        decrypted_tail = _decrypt_aes128_cbc(raw_key, page_no, bytes(data[16:]))
        data[16:] = decrypted_tail
        if bytes(data[16:24]) != db_header_fragment:
            raise ValueError("wxSQLite3 AES-128 key validation failed")
        data[:16] = SQLITE_HDR
        return bytes(data)

    return _decrypt_aes128_cbc(raw_key, page_no, bytes(data))


def looks_like_sqlite_page1(page: bytes) -> bool:
    """Verify decrypted page looks like a valid SQLite page 1."""
    if page[: len(SQLITE_HDR)] != SQLITE_HDR:
        return False
    if len(page) < 108:
        return False
    btree_page_type = page[100]
    return btree_page_type in (0x02, 0x05, 0x0A, 0x0D)


def verify_key(raw_key: bytes, page1: bytes) -> bool:
    """Verify raw_key can decrypt page 1."""
    if len(raw_key) != 16 or len(page1) < PAGE_SZ:
        return False
    try:
        decrypted = decrypt_page(raw_key, page1[:PAGE_SZ], 1)
    except (ValueError, KeyError):
        return False
    return looks_like_sqlite_page1(decrypted)


def _wal_checksum(data: bytes, big_endian: bool, s0: int = 0, s1: int = 0) -> tuple[int, int]:
    """SQLite3 WAL cumulative checksum (walChecksumBytes)."""
    fmt = ">II" if big_endian else "<II"
    for x0, x1 in struct.iter_unpack(fmt, data):
        s0 = (s0 + x0 + s1) & 0xFFFFFFFF
        s1 = (s1 + x1 + s0) & 0xFFFFFFFF
    return s0, s1


def decrypt_wal_frames(wal_bytes: bytes, raw_key: bytes) -> tuple[dict[int, bytes], int]:
    """Decrypt valid committed frames from a WeCom -wal file per SQLite3 WAL spec.

    Validates:
      1. 32-byte WAL header magic, page size (4096), and header checksum.
      2. Per-frame salt1/salt2 matching the WAL header (stops immediately at stale
         frames left over from earlier checkpoints).
      3. Cumulative SQLite WAL checksum over frame header[0:8] + encrypted page bytes.
      4. Transaction boundaries: only commits buffered frames when dbsize > 0,
         discarding any partial uncommitted trailing transaction.
      5. Supports decrypting page 1 as well as pages >= 2.
    """
    if len(wal_bytes) < 32 + 24 + PAGE_SZ:
        return {}, 0
    magic, _fmt_ver, page_size, _ckpt, salt1, salt2, hdr_ck1, hdr_ck2 = struct.unpack(
        ">8I", wal_bytes[:32]
    )
    if magic not in (0x377F0682, 0x377F0683) or page_size != PAGE_SZ:
        return {}, 0

    big_endian = magic == 0x377F0683
    s0, s1 = _wal_checksum(wal_bytes[:24], big_endian, 0, 0)
    if s0 != hdr_ck1 or s1 != hdr_ck2:
        return {}, 0

    committed: dict[int, bytes] = {}
    pending: dict[int, bytes] = {}
    committed_dbsize = 0

    off = 32
    frame_sz = 24 + PAGE_SZ
    while off + frame_sz <= len(wal_bytes):
        pgno, dbsize, fs1, fs2, fck1, fck2 = struct.unpack(">6I", wal_bytes[off : off + 24])
        if fs1 != salt1 or fs2 != salt2:
            break

        page_enc = wal_bytes[off + 24 : off + frame_sz]
        s0, s1 = _wal_checksum(wal_bytes[off : off + 8], big_endian, s0, s1)
        s0, s1 = _wal_checksum(page_enc, big_endian, s0, s1)
        if s0 != fck1 or s1 != fck2:
            break

        if pgno >= 1:
            pending[pgno] = decrypt_page(raw_key, page_enc, pgno)
        if dbsize > 0:
            committed.update(pending)
            pending.clear()
            committed_dbsize = dbsize

        off += frame_sz

    return committed, committed_dbsize


def merge_wal(main_plain: bytes, wal_pages: dict[int, bytes], final_size: int) -> bytes:
    """Overlay decrypted committed WAL pages onto a decrypted main DB and fix header."""
    n_main = len(main_plain) // PAGE_SZ
    max_wal_pg = max(wal_pages, default=0)
    n_final = max(final_size, max_wal_pg) if final_size > 0 else max(n_main, max_wal_pg)

    out = bytearray(main_plain)
    target_len = n_final * PAGE_SZ
    if len(out) < target_len:
        out += b"\x00" * (target_len - len(out))
    elif len(out) > target_len:
        del out[target_len:]

    for pgno, page in wal_pages.items():
        if 1 <= pgno <= n_final:
            out[(pgno - 1) * PAGE_SZ : pgno * PAGE_SZ] = page

    if len(out) >= 32:
        # Switch standalone decrypted DB header from WAL (2,2) to rollback (1,1)
        # so opening it without -wal/-shm sidecars stays clean.
        if out[18] == 2 and out[19] == 2:
            out[18] = 1
            out[19] = 1
        change = struct.unpack(">I", out[24:28])[0]
        out[24:28] = struct.pack(">I", (change + 1) & 0xFFFFFFFF)
        out[28:32] = struct.pack(">I", n_final)
    return bytes(out)


def _sqlite_quick_check(db_path: str) -> bool:
    """Fast SQLite integrity check on a decrypted database file."""
    conn = None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        rows = conn.execute("PRAGMA quick_check(1)").fetchall()
        return bool(rows) and rows[0][0] == "ok"
    except sqlite3.Error:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def decrypt_database(
    db_path: str,
    out_path: str,
    raw_key: bytes,
    wal_path: Optional[str] = None,
    auto_wal: bool = True,
    max_retries: int = 3,
) -> int:
    """Decrypt an entire wxSQLite3 AES-128-CBC database file, safely merging -wal.

    Handles live running WeCom databases by validating WAL salt/checksum/commit
    boundaries, writing atomically via a temporary file, and retrying on transient
    checkpoint races detected by PRAGMA quick_check.

    Returns the number of committed WAL pages merged (0 if none).
    """
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    tmp_path = out_path + ".tmp"
    last_error: Optional[Exception] = None

    for attempt in range(max(1, max_retries)):
        try:
            # Read main DB and WAL closely together into memory for a tight snapshot
            with open(db_path, "rb") as fin:
                main_enc = fin.read()

            resolved_wal = wal_path
            if resolved_wal is None and auto_wal:
                candidate = db_path + "-wal"
                if os.path.isfile(candidate) and os.path.getsize(candidate) >= 32 + 24 + PAGE_SZ:
                    resolved_wal = candidate

            wal_bytes = b""
            if resolved_wal and os.path.isfile(resolved_wal):
                try:
                    with open(resolved_wal, "rb") as wf:
                        wal_bytes = wf.read()
                except OSError:
                    wal_bytes = b""

            total_pages = (len(main_enc) + PAGE_SZ - 1) // PAGE_SZ
            plain_buf = bytearray(total_pages * PAGE_SZ)
            for page_no in range(1, total_pages + 1):
                start = (page_no - 1) * PAGE_SZ
                page = main_enc[start : start + PAGE_SZ]
                if len(page) < PAGE_SZ:
                    page += b"\x00" * (PAGE_SZ - len(page))
                plain_buf[start : start + PAGE_SZ] = decrypt_page(raw_key, page, page_no)

            merged_wal_pages = 0
            if wal_bytes:
                wal_pages, final_size = decrypt_wal_frames(wal_bytes, raw_key)
                if wal_pages:
                    final_bytes = merge_wal(bytes(plain_buf), wal_pages, final_size)
                    merged_wal_pages = len(wal_pages)
                else:
                    final_bytes = bytes(plain_buf)
            else:
                final_bytes = bytes(plain_buf)

            # Ensure standalone header is rollback mode (1,1) when no WAL sidecar exists
            if len(final_bytes) >= 20 and final_bytes[18] == 2 and final_bytes[19] == 2:
                fb = bytearray(final_bytes)
                fb[18] = 1
                fb[19] = 1
                final_bytes = bytes(fb)

            with open(tmp_path, "wb") as fout:
                fout.write(final_bytes)

            if _sqlite_quick_check(tmp_path) or attempt == max_retries - 1:
                os.replace(tmp_path, out_path)
                return merged_wal_pages

            time.sleep(0.2)
        except Exception as exc:
            last_error = exc
            if attempt < max_retries - 1:
                time.sleep(0.2)
            else:
                if os.path.isfile(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass
                raise

    if last_error:
        raise last_error
    return 0
