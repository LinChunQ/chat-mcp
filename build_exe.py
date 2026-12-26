"""Build script to package ChatMCP (语脉 MCP) into a standalone Windows .exe.

Usage:
    python build_exe.py                  # Recommended: windowed desktop app + ready-to-share .zip
    python build_exe.py --onefile        # Single-file windowed desktop .exe
    python build_exe.py --console-mode   # Legacy WeCom console wizard + browser mode
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_NAME = "ChatMCP"
README_FOR_USERS = r"""ChatMCP · 语脉 MCP 工作台（Windows 绿色免安装桌面版）
================================================================

使用步骤：
1. 双击运行 ChatMCP.exe，直接弹出图形桌面窗口（无命令行黑框）。
2. 【企微】页：确保本机已打开并登录企业微信，顶部下拉框自动识别本机所有企业微信账号
   （如更改过存储位置，点击【+ 目录】选择文件夹）；点击【一键提取并解密】自动提取密钥
   并按 SQLite WAL 协议合并实时消息，支持浏览文字、图片（点击放大）、附件与导出 CSV/ZIP。
3. 【微信】页：自动探测本机微信 PC 版（3.x WeChat Files 与 4.x xwechat_files，含自定义迁移目录）；
   保持微信登录状态点击【一键提取并解密】，支持 SQLCipher 3/4 + WAL 实时合并、图片 .dat 解码、
   WeFlow 风格会话统计报告以及 HTML / Markdown / JSON / CSV / TXT / ZIP 含媒体全量导出。
4. 【QQ】页：自动探测本机 NTQQ 数据目录（Tencent Files\<QQ号>\nt_qq\nt_db\nt_msg.db）；
   支持从运行中的 QQ 进程只读扫描内存密钥或手动输入 16 位密钥（也支持直连明文库），去除 1024 字节头并按
   SQLCipher 4 + WAL 实时解密、解析 40800 Protobuf 消息体、统计分析及 6 种格式导出。
5. 【钉钉】页：自动探测本机钉钉 V2/V3 数据目录（也可点击【+ 目录】手动选择）；
   V3 版本在顶部填写 9-10 位数字 UID 后点击【一键解密钉钉库】，即可浏览会话/消息、
   查看本地图片与附件，支持单会话导出 CSV 及 JSON+图片+附件 ZIP 打包导出。
6. 【QQ邮箱】页：输入 QQ 邮箱 / 腾讯企业邮地址与 16 位 IMAP 授权码即可只读连接
   （凭据经 Windows DPAPI 加密仅存于本机），支持文件夹浏览、搜索、HTML/纯文本阅读、
   内联图片显示、附件下载、单封 .eml 保存、CSV 导出与批量归档。
7. 【谷歌邮箱 Gmail】页：支持「16 位 Google 应用专用密码（IMAP4 SSL）」与「Google OAuth 2.0（官方 REST API）」
   两种只读接入方式，内置纯 Python HTTP / SOCKS5 代理隧道，凭据与令牌经 Windows DPAPI 加密仅存于本机，
   支持标签浏览、Gmail 语法搜索、HTML/内联图渲染、附件下载及 EML / CSV / JSON / Markdown 批量导出。
8. 【AI接入】页：本地暴露 MCP Streamable HTTP（/mcp）与 HTTP REST API（/api/v1/*），
   可直接接入 WorkBuddy / Orca / Codex 及标准 MCP 客户端，跨平台检索并自动总结工作与聊天记录。
9. 【无边框工作台 / 系统托盘 / 开机自启】：窗口采用无系统标题栏一体顶栏设计，支持拖拽、
   边缘缩放与系统托盘驻留（关闭窗口默认最小化到托盘，后台持续运行本地 MCP 服务），可在
   【定时同步与设置】页一键开启 Windows 开机自启。

目录规范：
- 本地数据根目录：%LOCALAPPDATA%\ChatMCP\data
  ├── config/             全局配置（AI Token、定时同步设置）
  ├── logs/               运行日志（app.log）
  ├── platforms/<平台>/   各平台独立的缓存密钥、解密库与凭据（wecom / dingtalk / mail 等）
  └── exports/<平台>/     各平台独立的默认导出目录（wecom / dingtalk / mail 等）
- 首次启动会自动无损兼容迁移旧版 %LOCALAPPDATA%\WeComChatViewer\data 下的已有数据。

常见问题：
- 提示“权限不足”：请右键 ChatMCP.exe -> 选择【以管理员身份运行】。
- 杀毒软件拦截：因需读取本地 WXWork.exe 进程内存提取密钥，部分杀软可能误报；确认来源可信后放行即可。
- 隐私与安全：程序纯本地运行、只读源库、不联网上传任何数据；分享程序目录不会泄露任何个人数据。
"""


def _zip_dir(src_dir: Path, zip_path: Path) -> None:
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(src_dir.rglob("*")):
            if file_path.is_file():
                arcname = Path(src_dir.name) / file_path.relative_to(src_dir)
                zf.write(file_path, arcname)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build ChatMCP executable with PyInstaller")
    parser.add_argument("--onefile", action="store_true", help="Build a single-file .exe instead of portable folder")
    parser.add_argument("--console-mode", action="store_true", help="Package legacy WeCom console launcher instead of desktop GUI")
    parser.add_argument("--clean", action="store_true", help="Clean build/ and dist/ before building")
    args = parser.parse_args()

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("[!] 未安装 PyInstaller，请先执行：pip install pyinstaller", file=sys.stderr)
        return 1

    if not args.console_mode:
        try:
            import webview  # noqa: F401
        except ImportError:
            print("[!] 未安装 pywebview，请先执行：pip install pywebview", file=sys.stderr)
            return 1

    build_dir = ROOT / "build"
    dist_dir = ROOT / "dist"
    if args.clean:
        shutil.rmtree(build_dir, ignore_errors=True)
        shutil.rmtree(dist_dir, ignore_errors=True)

    entry_script = (
        ROOT / "chatmcp" / "platforms" / "wecom" / "launcher.py"
        if args.console_mode
        else ROOT / "chatmcp_desktop.py"
    )

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name",
        APP_NAME,
        "--console" if args.console_mode else "--windowed",
        "--paths",
        str(ROOT),
        "--hidden-import",
        "Cryptodome.Cipher._raw_ecb",
        "--hidden-import",
        "Cryptodome.Cipher._raw_cbc",
        "--hidden-import",
        "Cryptodome.Cipher._raw_aes",
        "--collect-submodules",
        "chatmcp",
        "--exclude-module",
        "Crypto",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "unittest",
        "--exclude-module",
        "mcp",
        "--exclude-module",
        "rich",
        "--exclude-module",
        "matplotlib",
        "--exclude-module",
        "numpy",
        "--exclude-module",
        "PIL",
    ]
    if not args.console_mode:
        icon_file = ROOT / "chatmcp" / "assets" / "chatmcp.ico"
        if icon_file.is_file():
            cmd.extend([
                "--icon",
                str(icon_file),
                "--add-data",
                f"{icon_file};chatmcp/assets",
            ])
        cmd.extend([
            "--collect-all",
            "webview",
            "--collect-all",
            "pythonnet",
            "--collect-all",
            "clr_loader",
        ])

    cmd.append("--onefile" if args.onefile else "--onedir")
    cmd.append(str(entry_script))

    print("[*] Running PyInstaller...")
    print("   ", " ".join(cmd))
    res = subprocess.run(cmd, cwd=str(ROOT))
    if res.returncode != 0:
        return res.returncode

    if args.onefile:
        exe_path = dist_dir / f"{APP_NAME}.exe"
        size_mb = exe_path.stat().st_size / (1024 * 1024)
        print(f"\n[+] 单文件打包成功：{exe_path} ({size_mb:.1f} MB)")
    else:
        out_dir = dist_dir / APP_NAME
        (out_dir / "使用说明.txt").write_text(README_FOR_USERS, encoding="utf-8")
        zip_path = dist_dir / f"{APP_NAME}-win64.zip"
        _zip_dir(out_dir, zip_path)
        zip_mb = zip_path.stat().st_size / (1024 * 1024)
        print(f"\n[+] 绿色免安装桌面版打包成功：{out_dir / (APP_NAME + '.exe')}")
        print(f"[+] 可直接分发的压缩包：{zip_path} ({zip_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
