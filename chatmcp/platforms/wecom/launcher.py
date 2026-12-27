"""企业微信聊天记录一键查看/导出启动器（支持 PyInstaller 打包为独立 exe）。

功能流程：
  1. 自动探测本机企业微信数据目录（支持多账号与手动指定自定义路径）
  2. 从运行中的 WXWork.exe 提取 16 字节数据库密钥（自动缓存复用）
  3. 逐库解密并自动合并 -wal 增量日志（只读源数据，绝不改动企微原文件）
  4. 启动本地 Web 查看器并自动打开默认浏览器（支持浏览图片、下载附件、导出 CSV）
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import Optional


def _get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_DIR = _get_app_dir()
if not getattr(sys, "frozen", False):
    _repo_root = Path(__file__).resolve().parents[3]
    if _repo_root.is_dir() and str(_repo_root) not in sys.path:
        sys.path.insert(0, str(_repo_root))

from chatmcp.paths import StorageLayout, migrate_legacy_data_if_needed, resolve_default_data_root
from chatmcp.platforms.wecom.crypto.decrypt import (
    PAGE_SZ,
    decrypt_database,
    is_wxsqlite3_aes128_page1,
    verify_key,
)
from chatmcp.platforms.wecom.crypto.key_extract import (
    extract_key,
    find_wecom_data_dirs,
    is_wxwork_running,
    read_decrypted_account_label,
    read_self_corp_labels,
)
from chatmcp.platforms.wecom.reader import WeComReader
from chatmcp.platforms.wecom.web import run_web_server


def _safe_console_init() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except Exception:
                pass


def _print_banner() -> None:
    print("=" * 64)
    print("  ChatSpool · 企业微信命令行查看与导出工具 (WeCom CLI Launcher)")
    print("=" * 64)
    print("  [说明] 本工具纯本地运行、只读源数据、不上传任何内容。")
    print("  [合规] 请仅用于访问本人或经合法授权的本机企业微信数据。")
    print("=" * 64)
    print()


def _normalize_data_dir(raw_path: str) -> Optional[Path]:
    """Normalize user input path (accepts either <uid> or <uid>\\Data)."""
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


def _pick_first_encrypted_db(db_dir: Path) -> Optional[Path]:
    for name in ("message.db", "session.db", "user.db", "company.db"):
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


def _apply_company_labels(accounts: list[dict], labels: dict[str, dict[str, str]]) -> None:
    """Fill missing corp_name / user_name on accounts from parsed self_corp_list_table."""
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


def _enrich_accounts_via_active_company_db(accounts: list[dict], wecom_data_dir: Path) -> None:
    """Populate missing account/company names by reading cached or freshly decrypted company.db.

    Strategy:
    1. First scan any already-decrypted company.db / user.db under platforms/wecom/*/decrypted/.
    2. If multiple accounts exist and any still lacks corp_name/user_name, automatically
       decrypt the active account's company.db (reusing cached key or extracting from running
       WXWork.exe) so all associated enterprise names appear before the user chooses.
    """
    if not accounts:
        return

    # 1. Read from any previously decrypted company.db / user.db
    if wecom_data_dir.is_dir():
        for cdb in wecom_data_dir.glob("*/decrypted/company.db"):
            _apply_company_labels(accounts, read_self_corp_labels(str(cdb)))

    for acc in accounts:
        if not acc.get("user_name") or not acc.get("corp_name"):
            cached_dec = wecom_data_dir / acc["uid"] / "decrypted"
            if cached_dec.is_dir():
                fb_user, fb_corp = read_decrypted_account_label(str(cached_dec), acc["uid"])
                acc["user_name"] = acc.get("user_name") or fb_user
                acc["corp_name"] = acc.get("corp_name") or fb_corp

    # Check whether any account still misses its enterprise or user name
    missing = [a for a in accounts if not a.get("corp_name") or not a.get("user_name")]
    if not missing:
        return

    # 2. Pre-decrypt active account's company.db to resolve all associated enterprise names
    active = accounts[0]  # already sorted: is_current first, then latest mtime
    active_uid = active["uid"]
    active_db_dir = Path(active["data_dir"])
    src_company_db = active_db_dir / "company.db"
    if not src_company_db.is_file() or src_company_db.stat().st_size < PAGE_SZ:
        return

    active_work_dir = wecom_data_dir / active_uid
    key_file = active_work_dir / "key.txt"
    out_company_db = active_work_dir / "decrypted" / "company.db"

    key_hex = _load_valid_cached_key(key_file, active_db_dir)
    if not key_hex:
        if not is_wxwork_running():
            return
        print(
            f"[*] 检测到多个账号，正在优先读取当前活跃账号（{active_uid}）的企业列表以显示各账号名称..."
        )
        try:
            key_map = extract_key(
                db_dir=str(active_db_dir),
                timeout=120,
                progress_cb=lambda m: print(f"    {m}"),
                target_names={"company.db", "message.db"},
            )
            key_hex = key_map.get("_primary_key", "")
            if key_hex:
                _save_key(key_file, key_hex)
        except PermissionError as exc:
            print(f"[!] {exc}")
            print("    （跳过自动补全企业名称，将直接展示已识别的账号列表）")
            return
        except Exception:
            return

    if not key_hex:
        return

    try:
        raw_key = bytes.fromhex(key_hex)
        page1 = src_company_db.read_bytes()[:PAGE_SZ]
        if is_wxsqlite3_aes128_page1(page1) and verify_key(raw_key, page1):
            decrypt_database(str(src_company_db), str(out_company_db), raw_key, auto_wal=True)
            labels = read_self_corp_labels(str(out_company_db))
            _apply_company_labels(accounts, labels)
    except Exception:
        pass


def _select_account_dir(explicit_dir: Optional[str], wecom_data_dir: Path) -> tuple[str, Path]:
    if explicit_dir:
        norm = _normalize_data_dir(explicit_dir)
        if not norm:
            raise RuntimeError(f"指定的数据目录不存在：{explicit_dir}")
        uid = norm.parent.name if norm.name.lower() == "data" else norm.name
        return uid, norm

    accounts = find_wecom_data_dirs(require_message_db=True)
    if accounts:
        _enrich_accounts_via_active_company_db(accounts, wecom_data_dir)
        print()
        print(f"[*] 检测到 {len(accounts)} 个本机企业微信账号：")
        for idx, acc in enumerate(accounts, 1):
            uid = acc["uid"]
            user_name = acc.get("user_name", "")
            corp_name = acc.get("corp_name", "")
            label_parts = [p for p in (corp_name, user_name) if p]
            display_name = " · ".join(label_parts) if label_parts else f"账号 {uid}"
            cur_tag = " [当前登录]" if acc.get("is_current") else ""
            ts = (
                datetime.fromtimestamp(acc["mtime"]).strftime("%Y-%m-%d %H:%M")
                if acc["mtime"]
                else "未知时间"
            )
            size_info = f"{acc['size_mb']} MB" if acc["has_message_db"] else "无 message.db"
            print(f"  [{idx}] {display_name}{cur_tag}  ({size_info}, 更新于 {ts})")
            print(f"      账号ID: {uid}  |  路径: {acc['data_dir']}")
        print("  [m] 手动输入其他路径（如更改过企微文件存储位置）")
        print()

        while True:
            default_hint = "1"
            choice = input(f"请选择编号 [默认 {default_hint}]，或输入 m 手动指定: ").strip()
            if not choice:
                picked = accounts[0]
                return picked["uid"], Path(picked["data_dir"])
            if choice.lower() == "m":
                break
            if choice.isdigit():
                i = int(choice)
                if 1 <= i <= len(accounts):
                    picked = accounts[i - 1]
                    return picked["uid"], Path(picked["data_dir"])
            print("[!] 输入无效，请重新输入。")
    else:
        print("[!] 未自动检测到默认路径下的企业微信数据目录。")
        print("    提示：可在企业微信【设置 -> 文档/文件管理 -> 文件存储位置】中查看路径，")
        print("    然后进入对应账号数字文件夹下的 Data 目录。")
        print()

    while True:
        raw = input("请粘贴或拖入企业微信 Data 目录路径（直接回车退出）: ").strip()
        if not raw:
            raise SystemExit(0)
        norm = _normalize_data_dir(raw)
        if not norm:
            print("[!] 路径不存在，请检查后重试。")
            continue
        if not any(norm.glob("*.db")):
            print(f"[!] 目录 {norm} 下未找到 .db 数据库文件，请确认选择了正确的 Data 目录。")
            continue
        uid = norm.parent.name if norm.name.lower() == "data" else norm.name
        return uid, norm


def _load_valid_cached_key(key_file: Path, db_dir: Path) -> Optional[str]:
    if not key_file.is_file():
        return None
    try:
        key_hex = key_file.read_text(encoding="utf-8").strip().lower()
    except OSError:
        return None
    if len(key_hex) != 32:
        return None
    try:
        raw_key = bytes.fromhex(key_hex)
    except ValueError:
        return None

    sample_db = _pick_first_encrypted_db(db_dir)
    if not sample_db:
        return key_hex
    try:
        page1 = sample_db.read_bytes()[:PAGE_SZ]
        if verify_key(raw_key, page1):
            return key_hex
    except OSError:
        return None
    return None


def _save_key(key_file: Path, key_hex: str) -> None:
    try:
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_text(key_hex.strip().lower() + "\n", encoding="utf-8")
    except OSError:
        pass


def _extract_key_interactive(db_dir: Path, key_file: Path) -> tuple[dict, str]:
    while not is_wxwork_running():
        print()
        print("[!] 未检测到运行中的企业微信（WXWork.exe）。")
        print("    提取数据库密钥需要企业微信处于已登录运行状态。")
        ans = input("请先打开并登录企业微信，完成后按回车重试（输入 q 退出）: ").strip()
        if ans.lower() == "q":
            raise SystemExit(0)

    print()
    print("[*] 正在从 WXWork.exe 进程内存提取数据库密钥，请稍候（通常需 5~30 秒）...")

    def _progress(msg: str) -> None:
        print(f"    {msg}")

    key_map = extract_key(
        db_dir=str(db_dir),
        timeout=180,
        progress_cb=_progress,
        target_names={"message.db", "session.db", "user.db", "company.db"},
    )
    primary_key = key_map.get("_primary_key", "")
    if primary_key:
        _save_key(key_file, primary_key)
        print(f"[+] 密钥提取成功！（已缓存至 {key_file}，后续刷新无需重复扫描）")
    else:
        print("[+] 密钥提取成功！")
    return key_map, primary_key


def _prompt_before_decrypt(db_dir: Path) -> None:
    msg_wal = db_dir / "message.db-wal"
    wal_size = msg_wal.stat().st_size if msg_wal.is_file() else 0
    if is_wxwork_running():
        print()
        print("[提示] 检测到企业微信正在运行。")
        if wal_size > 0:
            print(f"       当前存在约 {wal_size / 1024:.0f} KB 未落盘的 WAL 日志（最新收发的消息）。")
        print("       推荐先在任务栏右下角托盘右键【退出企业微信】，让数据完整落盘，")
        print("       再按回车开始解密；也可以直接按回车，程序将尝试自动合并 WAL 日志。")
        input("准备好后请按回车键继续解密...")


def _decrypt_all(
    db_dir: Path,
    decrypted_dir: Path,
    key_map: Optional[dict],
    raw_key: Optional[str],
) -> WeComReader:
    print()
    print(f"[*] 正在解密数据库到：{decrypted_dir}")
    wreader = WeComReader(
        db_dir=str(db_dir),
        decrypted_dir=str(decrypted_dir),
        key_map=key_map,
        raw_key=raw_key,
    )
    res = wreader.init(auto_wal=True, progress_cb=lambda m: print(f"    {m}"))
    if not res.get("success") and res.get("copied", 0) == 0:
        raise RuntimeError("未能成功解密任何数据库，请确认密钥正确且文件未被独占锁定。")
    wal_info = (
        f"，自动合并 {res['wal_merged_dbs']} 个库的 {res['wal_merged_pages']} 页 WAL 增量日志"
        if res.get("wal_merged_pages")
        else ""
    )
    print(
        f"[+] 解密完成：成功 {res['decrypted']} 个，直拷明文库 {res['copied']} 个，"
        f"跳过/失败 {res['failed']} 个{wal_info}。"
    )
    return wreader


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="企业微信聊天记录一键查看/导出启动器")
    p.add_argument("--db-dir", help="企业微信 Data 目录路径（留空则自动探测）")
    p.add_argument("--decrypted-dir", help="解密后数据库输出目录（默认程序同目录 data/<uid>/decrypted）")
    p.add_argument("--key", help="直接指定 32 位十六进制密钥（跳过内存扫描）")
    p.add_argument("--port", type=int, default=8765, help="Web 服务起始端口（默认 8765，占用自动顺延）")
    p.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    p.add_argument("--no-browser", action="store_true", help="启动服务后不自动打开浏览器")
    p.add_argument("--serve-only", action="store_true", help="直接启动查看已有解密数据，不交互询问")
    return p.parse_args()


def run() -> int:
    _safe_console_init()
    args = parse_args()
    _print_banner()

    layout = StorageLayout(resolve_default_data_root(APP_DIR))
    migrate_legacy_data_if_needed(layout, APP_DIR)
    wecom_data_dir = layout.platform_data_dir("wecom")

    uid, db_dir = _select_account_dir(args.db_dir, wecom_data_dir)
    account_work_dir = wecom_data_dir / uid
    decrypted_dir = Path(args.decrypted_dir).resolve() if args.decrypted_dir else (account_work_dir / "decrypted")
    key_file = account_work_dir / "key.txt"

    has_existing = (decrypted_dir / "message.db").is_file()
    raw_key = args.key.strip().lower() if args.key else _load_valid_cached_key(key_file, db_dir)
    key_map: Optional[dict] = None

    if args.serve_only:
        if not has_existing:
            raise RuntimeError(f"未找到已解密的 message.db：{decrypted_dir}")
        wreader = WeComReader(db_dir=str(db_dir), decrypted_dir=str(decrypted_dir), raw_key=raw_key)
        print(f"[*] 使用已有解密目录：{decrypted_dir}")
        run_web_server(
            wreader, host=args.host, port=args.port, open_browser=not args.no_browser, quiet=True
        )
        return 0

    mode = "decrypt"
    if has_existing:
        mtime = datetime.fromtimestamp((decrypted_dir / "message.db").stat().st_mtime).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        print()
        print(f"[*] 检测到已有解密数据（更新时间：{mtime}）")
        print("  [1] 直接打开查看已有聊天记录（默认）")
        print("  [2] 重新解密最新聊天记录" + ("（复用缓存密钥）" if raw_key else "（需提取密钥）"))
        print("  [3] 重新从 WXWork.exe 提取密钥并解密")
        choice = input("请选择 [1/2/3，默认 1]: ").strip()
        if choice in ("", "1"):
            mode = "serve"
        elif choice == "2":
            mode = "decrypt"
        elif choice == "3":
            mode = "rescan"
            raw_key = None
        else:
            mode = "serve"

    if mode == "serve":
        wreader = WeComReader(db_dir=str(db_dir), decrypted_dir=str(decrypted_dir), raw_key=raw_key)
    else:
        if raw_key and mode != "rescan":
            print(f"[+] 已复用有效缓存密钥（{key_file.name}），跳过内存扫描。")
        else:
            key_map, raw_key = _extract_key_interactive(db_dir, key_file)
        _prompt_before_decrypt(db_dir)
        wreader = _decrypt_all(db_dir, decrypted_dir, key_map, raw_key)

    print()
    run_web_server(
        wreader,
        host=args.host,
        port=args.port,
        open_browser=not args.no_browser,
        quiet=True,
    )
    return 0


def main() -> int:
    try:
        return run()
    except KeyboardInterrupt:
        print("\n[*] 已停止服务，再见。")
        return 0
    except PermissionError as exc:
        print(f"\n[权限不足] {exc}")
        if sys.stdin and sys.stdin.isatty():
            input("\n按回车键退出...")
        return 1
    except Exception as exc:
        print(f"\n[运行出错] {exc}")
        if os.environ.get("WECOM_DEBUG"):
            traceback.print_exc()
        if sys.stdin and sys.stdin.isatty():
            input("\n按回车键退出...")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
