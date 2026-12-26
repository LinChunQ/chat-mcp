"""Recover the WeCom (企业微信) DB key from a running WXWork.exe process (Windows).

Method (known-plaintext search against the wxSQLite3 AES-128 "plain header" mode):
  * page 1 of the encrypted DB keeps SQLite header bytes 16..23 in PLAINTEXT
    (the "fragment": page size / versions / payload fractions);
  * the per-page key is  page_key = MD5(raw_key + page_no(LE) + b"sAlT");
  * the per-page IV is   IV = MD5(LCG_stream(page_no+1));
  * so a candidate raw_key W is correct iff
        AES_decrypt(page_key(W,1), C0)[0:8] ^ IV[0:8] == fragment
    where C0 = disk[8:16] + disk[24:32] is the first ciphertext block of page 1.

We scan the readable committed memory of WXWork.exe and test each 16-byte aligned
word as the raw key. Candidates that pass the 8-byte check are re-verified against
the full page-1 header before being reported.

Requirements:
  * Windows + a real Python with pycryptodome (`pip install pycryptodome`).
  * Run from an elevated (Administrator) prompt, otherwise ReadProcessMemory fails.

Legal note: run this ONLY against a process/device you own or are authorized to
access (your own WeCom, or an authorized corporate forensic/compliance task).
"""

from __future__ import annotations

import argparse
import ctypes
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

from .decrypt_cli import (
    PAGE_SZ,
    SQLITE_HDR,
    aes_decrypt_block,
    derive_page_key,
    generate_initial_vector,
    has_plain_header_fragment,
    verify_key,
)

PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
MEM_COMMIT = 0x1000

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wintypes.DWORD),
        ("PartitionId", wintypes.WORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wintypes.DWORD),
        ("Protect", wintypes.DWORD),
        ("Type", wintypes.DWORD),
    ]


kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.ReadProcessMemory.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, wintypes.LPVOID, ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t)]
kernel32.ReadProcessMemory.restype = wintypes.BOOL
kernel32.VirtualQueryEx.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(MEMORY_BASIC_INFORMATION),
    ctypes.c_size_t]
kernel32.VirtualQueryEx.restype = ctypes.c_size_t
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


def get_wxwork_pids() -> list[int]:
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq WXWork.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"failed to list processes: {exc}", file=sys.stderr)
        return []
    pids: list[int] = []
    for line in out.stdout.splitlines():
        parts = [p.strip().strip('"') for p in line.split(",")]
        if len(parts) >= 2:
            try:
                pids.append(int(parts[1]))
            except ValueError:
                continue
    return pids


def iter_commit_regions(handle: int):
    mbi = MEMORY_BASIC_INFORMATION()
    addr = 0
    max_addr = 0x7FFFFFFFFFFF if ctypes.sizeof(ctypes.c_void_p) == 8 else 0x7FFFFFFF
    while addr < max_addr:
        ret = kernel32.VirtualQueryEx(handle, ctypes.c_void_p(addr),
                                      ctypes.byref(mbi), ctypes.sizeof(mbi))
        if not ret:
            break
        base = int(mbi.BaseAddress) if mbi.BaseAddress is not None else 0
        size = int(mbi.RegionSize)
        if size == 0:
            break
        if mbi.State == MEM_COMMIT:
            yield base, size
        addr = base + size


def read_mem(handle: int, addr: int, size: int) -> bytes:
    buf = ctypes.create_string_buffer(size)
    read = ctypes.c_size_t(0)
    kernel32.ReadProcessMemory(handle, ctypes.c_void_p(addr), buf, size,
                               ctypes.byref(read))
    return buf.raw[:read.value]


def scan_process(pid: int, page1: bytes, c0: bytes, target: bytes, stride: int) -> bytes | None:
    handle = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
    if not handle:
        err = ctypes.get_last_error()
        print(f"  OpenProcess(pid={pid}) failed (error {err}). "
              "Run from an Administrator prompt.", file=sys.stderr)
        return None
    try:
        tested = 0
        for base, size in iter_commit_regions(handle):
            offset = 0
            while offset < size:
                chunk = read_mem(handle, base + offset, min(1 << 20, size - offset))
                if chunk:
                    for i in range(0, len(chunk) - 16 + 1, stride):
                        candidate = chunk[i:i + 16]
                        page_key = derive_page_key(candidate, 1)
                        d = aes_decrypt_block(page_key, c0)
                        if d[:8] == target and verify_key(candidate, page1):
                            return candidate
                        tested += 1
                        if tested % 5_000_000 == 0:
                            print(f"  ... {tested:,} keys tested", file=sys.stderr)
                offset += 1 << 20
    finally:
        kernel32.CloseHandle(handle)
    return None


def main() -> int:
    p = argparse.ArgumentParser(
        description="Recover a WeCom DB key from WXWork.exe memory (known-plaintext search).")
    p.add_argument("--db", required=True, type=Path,
                   help="Encrypted message.db (only its first page is used)")
    p.add_argument("--pid", type=int, default=0, help="WXWork.exe PID (default: auto-detect)")
    p.add_argument("--stride", type=int, default=16,
                   help="Candidate step in bytes (16 = aligned words; 1 = exhaustive/slow)")
    args = p.parse_args()

    db = args.db.expanduser().resolve()
    if not db.is_file():
        p.error(f"--db not found: {db}")
    page1 = db.read_bytes()[:PAGE_SZ]
    if len(page1) < PAGE_SZ:
        p.error("--db too small (need at least one 4096-byte page)")

    if page1[:16] == SQLITE_HDR:
        print("--db is already a plaintext SQLite database; no key needed.", file=sys.stderr)
        return 0
    if not has_plain_header_fragment(page1):
        print("--db does not look like a WeCom wxSQLite3 AES-128 database "
              "(missing plain header fragment).", file=sys.stderr)
        return 1

    # target = fragment XOR iv[0:8]; fragment = page1[16:24]
    iv = generate_initial_vector(1)
    fragment = page1[16:24]
    target = bytes(a ^ b for a, b in zip(fragment, iv[:8]))
    c0 = page1[8:16] + page1[24:32]  # first ciphertext block of the page-1 stream

    pids = [args.pid] if args.pid else get_wxwork_pids()
    if not pids:
        print("No WXWork.exe process found. Start WeCom first, or pass --pid.",
              file=sys.stderr)
        return 1

    print(f"Scanning pid(s) {pids} for the 16-byte raw key (stride={args.stride})...",
          file=sys.stderr)
    for pid in pids:
        found = scan_process(pid, page1, c0, target, args.stride)
        if found:
            print("FOUND KEY (hex):", found.hex())
            print(f"\nThen decrypt with:\n"
                  f"  python wecom_decrypt.py --input \"{db}\" --key {found.hex()}")
            return 0
    print("No key found.", file=sys.stderr)
    print("Hints: try --stride 1 (unaligned key). Close other WXWork instances, or",
          file=sys.stderr)
    print("ensure WeCom is fully logged in and the message.db belongs to this login.",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
