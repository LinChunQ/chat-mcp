"""Native Windows desktop application entry point for ChatMCP (语脉 MCP).

Launches a frameless-console desktop workbench and local MCP Streamable HTTP
bridge for multi-platform chat & mail browsing, decryption, standardized
per-platform export, and AI summarization.
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Optional

from werkzeug.serving import make_server


def _get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_DIR = _get_app_dir()
if not getattr(sys, "frozen", False):
    if str(APP_DIR) not in sys.path:
        sys.path.insert(0, str(APP_DIR))

from chatmcp.desktop_app import DesktopState, create_desktop_app, find_available_port
from chatmcp.paths import StorageLayout, resolve_default_data_root
from chatmcp.win_desktop import (
    DesktopShellController,
    get_app_icon_path,
    set_windows_app_id,
)


def _setup_logging(log_file: Path) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[logging.FileHandler(log_file, encoding="utf-8")],
    )
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


def _normalize_dialog_result(res) -> Optional[str]:
    if not res:
        return None
    if isinstance(res, (list, tuple)):
        return str(res[0]) if res else None
    return str(res)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="ChatMCP（语脉 MCP）多平台聊天与邮件工作台")
    p.add_argument("--port", type=int, default=18765, help="本地服务起始端口（占用自动顺延）")
    p.add_argument("--browser", action="store_true", help="使用系统浏览器打开而不启动桌面窗口")
    p.add_argument("--serve-only", action="store_true", help="仅启动本地服务不弹窗口（用于测试）")
    p.add_argument("--minimized", action="store_true", help="启动时静默最小化到系统托盘（适用于开机自启）")
    p.add_argument("--debug", action="store_true", help="开启 WebView 开发者工具")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    set_windows_app_id()
    data_root = resolve_default_data_root(APP_DIR)
    layout = StorageLayout(data_root)
    _setup_logging(layout.log_file)
    logger = logging.getLogger("chatmcp.desktop")

    window_holder: dict = {"window": None, "webview": None}

    def pick_folder(default_dir: Optional[str] = None) -> Optional[str]:
        win = window_holder["window"]
        wv = window_holder["webview"]
        if not win or not wv:
            return None
        try:
            dlg = getattr(wv, "FileDialog", None)
            dialog_type = dlg.FOLDER if dlg else wv.FOLDER_DIALOG
            res = win.create_file_dialog(dialog_type, directory=default_dir or "")
            return _normalize_dialog_result(res)
        except Exception:
            logger.exception("Folder dialog failed")
            return None

    def pick_save_file(default_filename: str, default_dir: Optional[str] = None) -> Optional[str]:
        win = window_holder["window"]
        wv = window_holder["webview"]
        if not win or not wv:
            return None
        try:
            dlg = getattr(wv, "FileDialog", None)
            dialog_type = dlg.SAVE if dlg else wv.SAVE_DIALOG
            ext = Path(default_filename).suffix.lower()
            if ext == ".csv":
                ftypes = ("CSV 文件 (*.csv)", "所有文件 (*.*)")
            elif ext == ".eml":
                ftypes = ("EML 邮件原文 (*.eml)", "所有文件 (*.*)")
            elif ext:
                ftypes = (f"{ext.upper().lstrip('.')} 文件 (*{ext})", "所有文件 (*.*)")
            else:
                ftypes = ("所有文件 (*.*)",)
            res = win.create_file_dialog(
                dialog_type,
                directory=default_dir or "",
                save_filename=default_filename,
                file_types=ftypes,
            )
            chosen = _normalize_dialog_result(res)
            if chosen and ext and not chosen.lower().endswith(ext):
                chosen += ext
            return chosen
        except Exception:
            logger.exception("Save dialog failed")
            return None

    use_desktop_window = not args.browser and not args.serve_only
    state = DesktopState(
        app_dir=APP_DIR,
        data_root=data_root,
        folder_picker=pick_folder if use_desktop_window else None,
        save_file_picker=pick_save_file if use_desktop_window else None,
    )
    icon_path = get_app_icon_path(APP_DIR)
    shell_ctrl: Optional[DesktopShellController] = None
    if use_desktop_window:
        shell_ctrl = DesktopShellController(
            app_dir=APP_DIR,
            get_config=state.get_app_settings,
            update_config=state.update_app_settings,
            icon_path=icon_path,
            start_minimized=bool(args.minimized),
            min_size=(960, 620),
        )
        state.shell_controller = shell_ctrl

    state.start_auto_sync_scheduler()
    app = create_desktop_app(state)

    host = "127.0.0.1"
    port = find_available_port(host, args.port)
    state.server_port = port
    url = f"http://{host}:{port}"

    server = make_server(host, port, app, threaded=True)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    logger.info("Local backend listening on %s", url)

    if args.serve_only:
        print(f"[*] Desktop backend serving at {url}", flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            server.shutdown()
        return 0

    if args.browser:
        print(f"[*] Opening {url} in browser...", flush=True)
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            server.shutdown()
        return 0

    # Launch frameless native desktop window via pywebview (Edge WebView2)
    try:
        import webview

        window_holder["webview"] = webview
        win = webview.create_window(
            title="ChatMCP · 语脉 MCP 工作台",
            url=url,
            width=1260,
            height=820,
            min_size=(960, 620),
            frameless=True,
            easy_drag=False,
            shadow=True,
            resizable=True,
            hidden=bool(args.minimized),
            js_api=shell_ctrl.js_api if shell_ctrl else None,
            text_select=True,
        )
        window_holder["window"] = win
        if shell_ctrl is not None:
            shell_ctrl.attach(win)

        icon_arg = str(icon_path) if (icon_path and icon_path.is_file()) else None
        try:
            webview.start(gui="edgechromium", debug=args.debug, icon=icon_arg)
        except Exception:
            logger.exception("edgechromium startup failed, retrying default gui")
            webview.start(debug=args.debug, icon=icon_arg)
    except Exception:
        logger.exception("Desktop window failed to start, falling back to browser")
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    finally:
        if shell_ctrl is not None:
            shell_ctrl.cleanup_tray()
        state.stop_auto_sync_scheduler()
        try:
            server.shutdown()
        except Exception:
            pass

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
