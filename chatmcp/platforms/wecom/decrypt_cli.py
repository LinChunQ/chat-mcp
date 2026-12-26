"""Decrypt an authorized WeCom (企业微信) encrypted SQLite database.

WeCom local DBs use the **wxSQLite3 AES-128-CBC "plain header" mode** (from
SQLite3MultipleCiphers / SQLite3MC). Confirmed parameters:

  * page size: 4096 bytes
  * per-page key:  page_key = MD5(raw_key(16B) + page_no(4B LE) + b"sAlT")
  * per-page IV:   IV = MD5(LCG_stream(page_no+1))   (sqlite3mcGenerateInitialVector)
  * page 1 keeps SQLite header bytes 16..23 (page size / versions / payload
    fractions) in PLAINTEXT; the rest of the file is page-by-page AES-128-CBC.

A 16-byte raw key (extracted from the WXWork.exe process on your own device, see
find_wecom_key.py) is required. This script is read-only: it only reads the input
file and writes the decrypted copy to --output.

Legal note: only use on data you own or are authorized to access (your own
device, or an authorized corporate archive/dump).
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

SQLITE_HDR = b"SQLite format 3\x00"
PAGE_SZ = 4096
WXSQLITE3_SALT = b"sAlT"

# ---------------------------------------------------------------------------
# AES: prefer pycryptodome / cryptography, fall back to a self-tested pure-Python
# implementation so the tool has zero external dependencies.
# ---------------------------------------------------------------------------

def _pure_aes_tables():
    """Build AES S-box / inverse S-box and round constants via GF(2^8) arithmetic."""
    def gf_mul(a, b):
        p = 0
        for _ in range(8):
            if b & 1:
                p ^= a
            carry = a & 0x80
            a = (a << 1) & 0xFF
            if carry:
                a ^= 0x1B
            b >>= 1
        return p

    def gf_inv(a):
        if a == 0:
            return 0
        r, base, e = 1, a, 254  # a^254 == a^-1 in GF(2^8)
        while e:
            if e & 1:
                r = gf_mul(r, base)
            base = gf_mul(base, base)
            e >>= 1
        return r

    def rotl(x, k):
        return ((x << k) | (x >> (8 - k))) & 0xFF

    sbox = [0] * 256
    for x in range(256):
        inv = gf_inv(x)
        sbox[x] = inv ^ rotl(inv, 1) ^ rotl(inv, 2) ^ rotl(inv, 3) ^ rotl(inv, 4) ^ 0x63
    inv_sbox = [0] * 256
    for i, s in enumerate(sbox):
        inv_sbox[s] = i
    rcon = [1]
    for _ in range(1, 14):
        rcon.append(gf_mul(rcon[-1], 2))
    return sbox, inv_sbox, rcon, gf_mul


def _pure_aes_round_keys(key: bytes):
    sbox, _, rcon, _ = _pure_aes_tables()
    if len(key) == 16:
        nk, nr = 4, 10
    elif len(key) == 24:
        nk, nr = 6, 12
    elif len(key) == 32:
        nk, nr = 8, 14
    else:
        raise ValueError("AES key must be 16, 24 or 32 bytes")

    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        temp = list(w[i - 1])
        if i % nk == 0:
            temp = [sbox[t] for t in temp[1:] + temp[:1]]  # RotWord + SubWord
            temp[0] ^= rcon[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            temp = [sbox[t] for t in temp]
        w.append([w[i - nk][j] ^ temp[j] for j in range(4)])
    return [[b for word in w[4 * r:4 * r + 4] for b in word] for r in range(nr + 1)]


def _pure_aes_decrypt_block(block: bytes, rk) -> bytes:
    _, inv_sbox, _, gf_mul = _pure_aes_tables()

    def add_round_key(st, k):
        return [st[i] ^ k[i] for i in range(16)]

    def inv_sub_bytes(st):
        return [inv_sbox[b] for b in st]

    def inv_shift_rows(st):
        return [
            st[0], st[13], st[10], st[7],
            st[4], st[1], st[14], st[11],
            st[8], st[5], st[2], st[15],
            st[12], st[9], st[6], st[3],
        ]

    def inv_mix_columns(st):
        out = [0] * 16
        for c in range(4):
            a = st[c * 4:c * 4 + 4]
            out[c * 4 + 0] = gf_mul(a[0], 14) ^ gf_mul(a[1], 11) ^ gf_mul(a[2], 13) ^ gf_mul(a[3], 9)
            out[c * 4 + 1] = gf_mul(a[0], 9) ^ gf_mul(a[1], 14) ^ gf_mul(a[2], 11) ^ gf_mul(a[3], 13)
            out[c * 4 + 2] = gf_mul(a[0], 13) ^ gf_mul(a[1], 9) ^ gf_mul(a[2], 14) ^ gf_mul(a[3], 11)
            out[c * 4 + 3] = gf_mul(a[0], 11) ^ gf_mul(a[1], 13) ^ gf_mul(a[2], 9) ^ gf_mul(a[3], 14)
        return out

    nr = len(rk) - 1
    st = add_round_key(list(block), rk[nr])
    for r in range(nr - 1, 0, -1):
        st = inv_mix_columns(add_round_key(inv_sub_bytes(inv_shift_rows(st)), rk[r]))
    st = add_round_key(inv_sub_bytes(inv_shift_rows(st)), rk[0])
    return bytes(st)


def _pure_aes_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    rk = _pure_aes_round_keys(key)
    prev, out = iv, bytearray()
    for i in range(0, len(data), 16):
        ct = data[i:i + 16]
        pt = _pure_aes_decrypt_block(ct, rk)
        out += bytes(a ^ b for a, b in zip(pt, prev))
        prev = ct
    return bytes(out)


def _selftest() -> None:
    """Known-answer tests so a buggy pure-Python AES can never silently corrupt
    output: it refuses to run instead."""
    # FIPS-197 AES-128 block: key=000102..0f, plaintext=00112233445566778899aabbccddeeff
    # -> ciphertext=69c4e0d86a7b0430d8cdb78070b4c55a
    key = bytes(range(16))
    plain = bytes.fromhex("00112233445566778899aabbccddeeff")
    expect = bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")
    rk = _pure_aes_round_keys(key)
    if _pure_aes_decrypt_block(expect, rk) != plain:
        raise SystemExit("internal error: pure-Python AES block self-test failed (FIPS-197)")

    # AES-128 CBC: key=0, iv=0, ciphertext=E(0,0)=66e94bd4ef8a2c3b884cfa59ca342b2e
    zero = bytes(16)
    ct = bytes.fromhex("66e94bd4ef8a2c3b884cfa59ca342b2e")
    if _pure_aes_cbc_decrypt(zero, zero, ct) != zero:
        raise SystemExit("internal error: pure-Python AES CBC self-test failed")

    # NIST SP 800-38A F.2.1, AES-128-CBC (multi-block chaining).
    nkey = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
    niv = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    npt = bytes.fromhex(
        "6bc1bee22e409f96e93d7e117393172a"
        "ae2d8a571e03ac9c9eb76fac45af8e51"
        "30c81c46a35ce411e5fbc1191a0a52ef"
        "f69f2445df4f9b17ad2b417be66c3710")
    nct = bytes.fromhex(
        "7649abac8119b246cee98e9b12e9197d"
        "5086cb9b507219ee95db113a917678b2"
        "73bed6b8e3c1743b7116e69e22229516"
        "3ff1caa1681fac09120eca307586e1a7")
    if _pure_aes_cbc_decrypt(nkey, niv, nct) != npt:
        raise SystemExit("internal error: pure-Python AES CBC self-test failed (NIST 800-38A)")


def aes_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    """AES-CBC decrypt, preferring a C-backed library."""
    try:
        from Crypto.Cipher import AES
        return AES.new(key, AES.MODE_CBC, iv).decrypt(data)
    except ImportError:
        pass
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        return dec.update(data) + dec.finalize()
    except ImportError:
        pass
    _selftest()
    return _pure_aes_cbc_decrypt(key, iv, data)


def aes_decrypt_block(key: bytes, block: bytes) -> bytes:
    """Decrypt a single 16-byte block (used by the memory key scanner)."""
    try:
        from Crypto.Cipher import AES
        return AES.new(key, AES.MODE_ECB).decrypt(block)
    except ImportError:
        pass
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        dec = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
        return dec.update(block) + dec.finalize()
    except ImportError:
        pass
    _selftest()
    return _pure_aes_decrypt_block(block, _pure_aes_round_keys(key))


# ---------------------------------------------------------------------------
# WeCom wxSQLite3 AES-128-CBC "plain header" scheme
# ---------------------------------------------------------------------------

def _modmult(a: int, b: int, c: int, m: int, s: int) -> int:
    """LCG step from SQLite3MultipleCiphers sqlite3mcGenerateInitialVector()."""
    q = s // a
    s = b * (s - a * q) - c * q
    if s < 0:
        s += m
    return s


def generate_initial_vector(page_no: int) -> bytes:
    """Match SQLite3MultipleCiphers sqlite3mcGenerateInitialVector()."""
    z = page_no + 1
    initkey = bytearray(16)
    for idx in range(4):
        z = _modmult(52774, 40692, 3791, 2147483399, z)
        initkey[idx * 4:idx * 4 + 4] = struct.pack("<I", z & 0xFFFFFFFF)
    return hashlib.md5(initkey).digest()


def derive_page_key(raw_key: bytes, page_no: int) -> bytes:
    """Derive the per-page AES-128 key: MD5(raw_key + page_no(LE) + b"sAlT")."""
    if len(raw_key) != 16:
        raise ValueError("WeCom wxSQLite3 AES-128 raw key must be 16 bytes")
    return hashlib.md5(raw_key + struct.pack("<I", page_no) + WXSQLITE3_SALT).digest()


def has_plain_header_fragment(page: bytes) -> bool:
    """New wxSQLite3 AES mode keeps SQLite header bytes 16..23 in plaintext."""
    if len(page) < 24:
        return False
    h = page[16:24]
    page_size = (h[0] << 8) | h[1]
    if page_size == 1:
        page_size = 65536
    return (
        page_size >= 512
        and page_size <= 65536
        and (page_size & (page_size - 1)) == 0
        and h[5] == 0x40
        and h[6] == 0x20
        and h[7] == 0x20
    )


def is_plain_sqlite_page(page: bytes) -> bool:
    return page[:len(SQLITE_HDR)] == SQLITE_HDR


def looks_like_sqlite_page1(page: bytes) -> bool:
    if page[:len(SQLITE_HDR)] != SQLITE_HDR:
        return False
    if len(page) < 108:
        return False
    return page[100] in (0x02, 0x05, 0x0A, 0x0D)


def decrypt_page(raw_key: bytes, page_data: bytes, page_no: int) -> bytes:
    """Decrypt one wxSQLite3 AES-128-CBC page to a normal SQLite page."""
    if len(page_data) != PAGE_SZ:
        raise ValueError(f"page must be exactly {PAGE_SZ} bytes (got {len(page_data)})")

    data = bytearray(page_data)
    if page_no == 1 and has_plain_header_fragment(data):
        fragment = bytes(data[16:24])          # plaintext header fragment on disk
        data[16:24] = data[8:16]               # prepend salt[8:16] to the ciphertext stream
        decrypted = aes_cbc_decrypt(
            derive_page_key(raw_key, page_no),
            generate_initial_vector(page_no),
            bytes(data[16:]),
        )
        data[16:] = decrypted
        if bytes(data[16:24]) != fragment:
            raise ValueError("WeCom wxSQLite3 AES-128 key validation failed (header fragment mismatch)")
        data[:16] = SQLITE_HDR
        return bytes(data)

    return aes_cbc_decrypt(
        derive_page_key(raw_key, page_no),
        generate_initial_vector(page_no),
        bytes(data),
    )


def verify_key(raw_key: bytes, page1: bytes) -> bool:
    if len(raw_key) != 16 or len(page1) < PAGE_SZ:
        return False
    try:
        decrypted = decrypt_page(raw_key, page1[:PAGE_SZ], 1)
    except (ValueError, KeyError):
        return False
    return looks_like_sqlite_page1(decrypted)


def decrypt_file(src: Path, dst: Path, raw_key: bytes) -> int:
    """Decrypt an entire WeCom DB file, returning the number of pages written."""
    size = src.stat().st_size
    pages = 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as fin, dst.open("wb") as fout:
        page_no = 1
        while True:
            page = fin.read(PAGE_SZ)
            if not page:
                break
            if len(page) < PAGE_SZ:
                page += b"\x00" * (PAGE_SZ - len(page))
            fout.write(decrypt_page(raw_key, page, page_no))
            page_no += 1
            pages += 1
    return pages


def _wal_checksum(data: bytes, big_endian: bool, s0: int = 0, s1: int = 0) -> tuple[int, int]:
    """SQLite3 WAL cumulative checksum (walChecksumBytes)."""
    fmt = ">II" if big_endian else "<II"
    for x0, x1 in struct.iter_unpack(fmt, data):
        s0 = (s0 + x0 + s1) & 0xFFFFFFFF
        s1 = (s1 + x1 + s0) & 0xFFFFFFFF
    return s0, s1


def decrypt_wal_frames(wal_bytes: bytes, raw_key: bytes):
    """Decrypt valid committed frames inside a WeCom -wal file per SQLite3 WAL spec.

    Validates WAL header checksum, per-frame salt1/salt2, cumulative frame checksum,
    and commit boundaries (dbsize > 0), and supports page 1 as well as pages >= 2.
    """
    if len(wal_bytes) < 32 + 24 + PAGE_SZ:
        return {}, 0
    magic, _fmt_ver, page_size, _ckpt, salt1, salt2, hdr_ck1, hdr_ck2 = struct.unpack(
        ">8I", wal_bytes[:32]
    )
    if magic not in (0x377F0682, 0x377F0683):
        return {}, 0
    if page_size != PAGE_SZ:
        raise ValueError(f"unsupported WAL page size {page_size} (expected {PAGE_SZ})")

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
        pgno, dbsize, fs1, fs2, fck1, fck2 = struct.unpack(">6I", wal_bytes[off:off + 24])
        if fs1 != salt1 or fs2 != salt2:
            break
        page_enc = wal_bytes[off + 24:off + frame_sz]
        s0, s1 = _wal_checksum(wal_bytes[off:off + 8], big_endian, s0, s1)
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
    """Overlay decrypted committed WAL pages onto a decrypted main DB and fix the header."""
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
            out[(pgno - 1) * PAGE_SZ:pgno * PAGE_SZ] = page
    if len(out) >= 32:
        if out[18] == 2 and out[19] == 2:
            out[18] = 1
            out[19] = 1
        change = struct.unpack(">I", out[24:28])[0]
        out[24:28] = struct.pack(">I", (change + 1) & 0xFFFFFFFF)
        out[28:32] = struct.pack(">I", n_final)
    return bytes(out)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    p = argparse.ArgumentParser(
        description="Decrypt an authorized WeCom (企业微信) wxSQLite3 AES-128 database.")
    p.add_argument("--input", required=True, type=Path, help="Encrypted SQLite db (e.g. message.db)")
    p.add_argument("--key", required=True, help="16-byte raw key as 32 hex chars")
    p.add_argument("--output", type=Path, help="Decrypted output path (default: <input>.plain.db)")
    p.add_argument("--wal", type=Path,
                   help="Optional message.db-wal path to merge into the result (use after WeCom is closed)")
    args = p.parse_args()

    key_hex = args.key.strip().lower().replace("0x", "").replace(" ", "")
    if key_hex.startswith("x'") and key_hex.endswith("'"):
        key_hex = key_hex[2:-1]
    if len(key_hex) != 32:
        p.error("--key must be a 16-byte raw key (32 hex chars)")
    try:
        raw_key = bytes.fromhex(key_hex)
    except ValueError:
        p.error("--key is not valid hex")

    src = args.input.expanduser().resolve()
    if not src.is_file():
        p.error(f"input not found: {src}")
    with src.open("rb") as f:
        page1 = f.read(PAGE_SZ)

    if is_plain_sqlite_page(page1):
        print("Input is already a plaintext SQLite database; nothing to decrypt.", file=sys.stderr)
        return 0

    if not has_plain_header_fragment(page1):
        print("Input does not look like a WeCom wxSQLite3 AES-128 database "
              "(missing plain header fragment).", file=sys.stderr)
        return 1

    if not verify_key(raw_key, page1):
        print("Key validation failed: the 16-byte key does not decrypt this database.",
              file=sys.stderr)
        return 1

    out_path = args.output or src.with_name(src.name + ".plain.db")
    out_path = out_path.expanduser().resolve()
    pages = decrypt_file(src, out_path, raw_key)

    wal_pages = None
    if args.wal:
        wal_path = args.wal.expanduser().resolve()
        if not wal_path.is_file():
            p.error(f"--wal not found: {wal_path}")
        wal_pages, final_size = decrypt_wal_frames(wal_path.read_bytes(), raw_key)
        if wal_pages:
            merged = merge_wal(out_path.read_bytes(), wal_pages, final_size)
            out_path.write_bytes(merged)

    if wal_pages:
        print(f"Decrypted OK  -> {out_path}  ({pages} pages, {len(wal_pages)} WAL pages merged)")
    else:
        print(f"Decrypted OK  -> {out_path}  ({pages} pages)")
    print("Rename/copy the output to message.db, then run:")
    print(f"  python export_wecom_demo.py --data-dir {out_path.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
