"""Windows native desktop shell integration for ChatMCP (语脉 MCP).

Provides:
- Application icon resolution & Windows AppUserModelID registration
- Windows per-user auto-start management via HKCU\\...\\Run (no admin needed)
- Frameless window native drag, smooth 8-direction resize, taskbar-safe maximize/restore
- Native WinForms system tray (NotifyIcon + ContextMenuStrip) with zero extra deps
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger("chatmcp.win_desktop")

APP_USER_MODEL_ID = "ChatMCP.Desktop.Workbench"
AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE_NAME = "ChatMCP"

# Win32 constants
GWL_STYLE = -16
WS_MINIMIZEBOX = 0x00020000
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
WM_NCLBUTTONDOWN = 0x00A1
HTCAPTION = 2
VK_LBUTTON = 0x01
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_DONOTROUND = 1
DWMWCP_ROUND = 2


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


def get_app_icon_path(app_dir: Optional[Path] = None) -> Optional[Path]:
    """Locate the bundled ChatMCP .ico icon across dev and PyInstaller builds."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "chatmcp" / "assets" / "chatmcp.ico")
        candidates.append(Path(meipass) / "assets" / "chatmcp.ico")
    here = Path(__file__).resolve().parent
    candidates.append(here / "assets" / "chatmcp.ico")
    if app_dir is not None:
        base = Path(app_dir).resolve()
        candidates.append(base / "chatmcp" / "assets" / "chatmcp.ico")
        candidates.append(base / "_internal" / "chatmcp" / "assets" / "chatmcp.ico")
    for p in candidates:
        if p.is_file():
            return p
    return None


def set_windows_app_id(app_id: str = APP_USER_MODEL_ID) -> None:
    """Register an explicit AppUserModelID so Windows taskbar uses our custom icon."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        logger.debug("SetCurrentProcessExplicitAppUserModelID failed", exc_info=True)


def build_autostart_command(app_dir: Path, start_minimized: bool = True) -> str:
    """Build the command line stored in HKCU\\...\\Run for ChatMCP."""
    extra = " --minimized" if start_minimized else ""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        return f'"{exe}"{extra}'

    py_exe = Path(sys.executable).resolve()
    pythonw = py_exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.is_file() else py_exe
    entry = (app_dir.resolve() / "chatmcp_desktop.py").resolve()
    return f'"{runner}" "{entry}"{extra}'


def get_autostart_status(app_dir: Path) -> dict[str, Any]:
    """Read current Windows startup registry status for ChatMCP."""
    is_frozen = bool(getattr(sys, "frozen", False))
    if os.name != "nt":
        return {
            "supported": False,
            "enabled": False,
            "start_minimized": True,
            "command": "",
            "is_frozen": is_frozen,
        }
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ
        ) as key:
            val, _ = winreg.QueryValueEx(key, AUTOSTART_VALUE_NAME)
            cmd = str(val or "").strip()
            return {
                "supported": True,
                "enabled": bool(cmd),
                "start_minimized": "--minimized" in cmd.lower(),
                "command": cmd,
                "is_frozen": is_frozen,
            }
    except FileNotFoundError:
        return {
            "supported": True,
            "enabled": False,
            "start_minimized": True,
            "command": "",
            "is_frozen": is_frozen,
        }
    except Exception as exc:
        logger.warning("Failed to query autostart registry: %s", exc)
        return {
            "supported": True,
            "enabled": False,
            "start_minimized": True,
            "command": "",
            "is_frozen": is_frozen,
            "error": str(exc),
        }


def set_autostart(
    enabled: bool, app_dir: Path, start_minimized: bool = True
) -> dict[str, Any]:
    """Enable or disable Windows login auto-start for the current user."""
    if os.name != "nt":
        return {
            "supported": False,
            "enabled": False,
            "start_minimized": bool(start_minimized),
            "command": "",
            "error": "仅支持 Windows 系统开机自启",
        }
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            AUTOSTART_REG_PATH,
            0,
            winreg.KEY_SET_VALUE | winreg.KEY_READ,
        ) as key:
            if enabled:
                cmd = build_autostart_command(app_dir, start_minimized=start_minimized)
                winreg.SetValueEx(key, AUTOSTART_VALUE_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_VALUE_NAME)
                except FileNotFoundError:
                    pass
    except Exception as exc:
        logger.exception("Failed to update autostart registry")
        info = get_autostart_status(app_dir)
        info["error"] = str(exc)
        return info
    return get_autostart_status(app_dir)


def _dwm_set_corner_preference(hwnd: int, pref: int) -> None:
    try:
        val = ctypes.c_int(pref)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            wintypes.DWORD(DWMWA_WINDOW_CORNER_PREFERENCE),
            ctypes.byref(val),
            wintypes.DWORD(ctypes.sizeof(val)),
        )
    except Exception:
        pass


class DesktopWindowApi:
    """Exposed to WebView2 JS as ``window.pywebview.api`` for frameless chrome controls."""

    def __init__(self, controller: "DesktopShellController"):
        self._ctrl = controller

    def start_drag(self) -> dict[str, Any]:
        self._ctrl.start_drag()
        return {"ok": True}

    def start_resize(self, edge: str) -> dict[str, Any]:
        self._ctrl.start_resize(edge)
        return {"ok": True}

    def minimize(self) -> dict[str, Any]:
        self._ctrl.minimize()
        return {"ok": True}

    def toggle_maximize(self) -> dict[str, Any]:
        maximized = self._ctrl.toggle_maximize()
        return {"ok": True, "maximized": maximized}

    def is_maximized(self) -> bool:
        return self._ctrl.is_maximized

    def close(self) -> dict[str, Any]:
        self._ctrl.handle_close_request()
        return {"ok": True}

    def hide_to_tray(self) -> dict[str, Any]:
        self._ctrl.hide_to_tray(show_tip=True)
        return {"ok": True}

    def quit(self) -> dict[str, Any]:
        self._ctrl.quit_app()
        return {"ok": True}


class DesktopShellController:
    """Controls the WinForms frameless BrowserForm, taskbar icon, and system tray."""

    def __init__(
        self,
        app_dir: Path,
        get_config: Callable[[], dict[str, Any]],
        update_config: Callable[[dict[str, Any]], dict[str, Any]],
        icon_path: Optional[Path] = None,
        start_minimized: bool = False,
        min_size: tuple[int, int] = (960, 620),
    ):
        self.app_dir = app_dir.resolve()
        self._get_config = get_config
        self._update_config = update_config
        self.icon_path = icon_path or get_app_icon_path(self.app_dir)
        self.start_minimized = bool(start_minimized)
        self.min_size = min_size

        self.window = None
        self.form = None
        self.js_api = DesktopWindowApi(self)

        self._is_maximized = False
        self._normal_bounds: Optional[tuple[int, int, int, int]] = None
        self._force_exit = False
        self._balloon_shown = False
        self._resizing = False
        self._disposed = False

        # WinForms objects (created & touched only on the WinForms UI thread)
        self._tray_icon = None
        self._tray_menu = None
        self._tray_autostart_item = None
        self._tray_close_to_tray_item = None
        self._form_icon_obj = None
        self._tray_icon_obj = None

    @property
    def is_maximized(self) -> bool:
        return self._is_maximized

    def _run_on_ui(self, fn: Callable[[], None], wait: bool = False) -> None:
        form = self.form
        if form is None or self._disposed:
            return
        try:
            if form.IsDisposed:
                return
            from System import Action

            if form.InvokeRequired:
                if wait:
                    form.Invoke(Action(fn))
                else:
                    form.BeginInvoke(Action(fn))
            else:
                fn()
        except Exception:
            logger.debug("UI thread dispatch failed", exc_info=True)

    def _get_hwnd(self) -> int:
        if self.form is None:
            return 0
        try:
            return int(self.form.Handle.ToInt64())
        except Exception:
            try:
                return int(self.form.Handle.ToInt32())
            except Exception:
                return 0

    def _get_scale(self) -> float:
        hwnd = self._get_hwnd()
        if not hwnd:
            return 1.0
        try:
            return ctypes.windll.user32.GetDpiForWindow(hwnd) / 96.0
        except Exception:
            return 1.0

    # ------------------------------------------------------------------
    # Window attachment & setup
    # ------------------------------------------------------------------

    def attach(self, window) -> None:
        """Bind pywebview lifecycle events before webview.start()."""
        self.window = window
        window.events.shown += self._on_shown
        window.events.closing += self._on_closing
        window.events.closed += self._on_closed

    def _on_shown(self) -> None:
        if self.window is None:
            return
        self.form = getattr(self.window, "native", None)
        if self.form is None:
            return
        self._run_on_ui(self._configure_form_and_tray, wait=False)

    def _configure_form_and_tray(self) -> None:
        form = self.form
        if form is None or form.IsDisposed:
            return
        try:
            import System.Windows.Forms as WinForms
            from System.Drawing import Icon

            hwnd = self._get_hwnd()

            # 1. Apply crisp custom .ico to WinForms Form + Win32 WM_SETICON (taskbar & Alt+Tab)
            # Note: never mutate form.ShowInTaskbar or form.ShowIcon after Handle creation,
            # because WinForms RecreateHandle() would destroy the HWND and abort WebView2.
            if self.icon_path and self.icon_path.is_file():
                try:
                    self._form_icon_obj = Icon(str(self.icon_path))
                    form.Icon = self._form_icon_obj
                    if hwnd:
                        hicon = self._form_icon_obj.Handle.ToInt64()
                        ctypes.windll.user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon)
                        ctypes.windll.user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon)
                except Exception:
                    logger.warning("Failed to apply custom window icon", exc_info=True)

            # 2. Enable taskbar click-to-minimize/restore + Win11 rounded corners on frameless window
            if hwnd:
                try:
                    style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_STYLE)
                    ctypes.windll.user32.SetWindowLongW(
                        hwnd, GWL_STYLE, style | WS_MINIMIZEBOX
                    )
                    _dwm_set_corner_preference(hwnd, DWMWCP_ROUND)
                except Exception:
                    logger.debug("Failed to update frameless window style", exc_info=True)

            # 3. Create native System Tray (NotifyIcon)
            self._create_tray_icon(WinForms, Icon)

            if self.start_minimized and self._tray_icon is not None:
                self._tray_icon.Visible = True
        except Exception:
            logger.exception("Failed to configure WinForms shell & tray")

    def _create_tray_icon(self, WinForms, Icon) -> None:
        if self._tray_icon is not None:
            return
        cfg = self._get_config()
        tray_enabled = bool(cfg.get("tray_enabled", True)) or self.start_minimized

        menu = WinForms.ContextMenuStrip()

        item_show = WinForms.ToolStripMenuItem("显示主窗口")
        try:
            from System.Drawing import Font, FontStyle

            item_show.Font = Font(item_show.Font, FontStyle.Bold)
        except Exception:
            pass
        item_show.Click += lambda _s, _e: self.show_window()

        item_hide = WinForms.ToolStripMenuItem("隐藏到托盘")
        item_hide.Click += lambda _s, _e: self.hide_to_tray(show_tip=False)

        item_autostart = WinForms.ToolStripMenuItem("开机自动启动")
        item_autostart.Checked = bool(cfg.get("autostart_enabled", False))
        item_autostart.Click += self._on_tray_toggle_autostart

        item_close_tray = WinForms.ToolStripMenuItem("关闭时最小化到托盘")
        item_close_tray.Checked = bool(cfg.get("close_to_tray", True))
        item_close_tray.Click += self._on_tray_toggle_close_to_tray

        item_quit = WinForms.ToolStripMenuItem("退出 ChatMCP")
        item_quit.Click += lambda _s, _e: self.quit_app()

        menu.Items.Add(item_show)
        menu.Items.Add(item_hide)
        menu.Items.Add(WinForms.ToolStripSeparator())
        menu.Items.Add(item_autostart)
        menu.Items.Add(item_close_tray)
        menu.Items.Add(WinForms.ToolStripSeparator())
        menu.Items.Add(item_quit)

        tray = WinForms.NotifyIcon()
        tray.Text = "ChatMCP · 语脉 MCP 工作台"
        tray.ContextMenuStrip = menu
        if self.icon_path and self.icon_path.is_file():
            try:
                self._tray_icon_obj = Icon(str(self.icon_path))
                tray.Icon = self._tray_icon_obj
            except Exception:
                if self.form is not None and self.form.Icon is not None:
                    tray.Icon = self.form.Icon
        elif self.form is not None and self.form.Icon is not None:
            tray.Icon = self.form.Icon

        def _on_mouse_click(_sender, args):
            try:
                if args.Button == WinForms.MouseButtons.Left:
                    self.show_window()
            except Exception:
                pass

        tray.MouseClick += _on_mouse_click
        tray.DoubleClick += lambda _s, _e: self.show_window()
        tray.Visible = tray_enabled

        self._tray_menu = menu
        self._tray_autostart_item = item_autostart
        self._tray_close_to_tray_item = item_close_tray
        self._tray_icon = tray

    def _on_tray_toggle_autostart(self, _sender, _args) -> None:
        def _worker():
            try:
                cfg = self._get_config()
                new_val = not bool(cfg.get("autostart_enabled", False))
                self._update_config({"autostart_enabled": new_val})
            except Exception:
                logger.exception("Tray toggle autostart failed")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_tray_toggle_close_to_tray(self, _sender, _args) -> None:
        def _worker():
            try:
                cfg = self._get_config()
                new_val = not bool(cfg.get("close_to_tray", True))
                self._update_config({"close_to_tray": new_val})
            except Exception:
                logger.exception("Tray toggle close_to_tray failed")

        threading.Thread(target=_worker, daemon=True).start()

    def sync_tray_state(self, cfg: dict[str, Any]) -> None:
        """Refresh tray icon visibility and menu checkmarks when settings change."""

        def _apply():
            if self._tray_icon is not None:
                # Keep tray visible if window is currently hidden so user never loses access
                window_hidden = bool(self.form is not None and not self.form.Visible)
                self._tray_icon.Visible = bool(cfg.get("tray_enabled", True)) or window_hidden
            if self._tray_autostart_item is not None:
                self._tray_autostart_item.Checked = bool(cfg.get("autostart_enabled", False))
            if self._tray_close_to_tray_item is not None:
                self._tray_close_to_tray_item.Checked = bool(cfg.get("close_to_tray", True))

        self._run_on_ui(_apply, wait=False)

    # ------------------------------------------------------------------
    # Frameless Window Actions
    # ------------------------------------------------------------------

    def _notify_ui_max_state(self, maximized: bool) -> None:
        if self.window is None:
            return
        try:
            flag = "true" if maximized else "false"
            self.window.evaluate_js(
                f"window.__onWindowMaxState && window.__onWindowMaxState({flag});"
            )
        except Exception:
            pass

    def minimize(self) -> None:
        def _do():
            import System.Windows.Forms as WinForms

            if self.form and not self.form.IsDisposed:
                self.form.WindowState = WinForms.FormWindowState.Minimized

        self._run_on_ui(_do)

    def toggle_maximize(self) -> bool:
        done = threading.Event()
        result = {"maximized": self._is_maximized}

        def _do():
            import System.Windows.Forms as WinForms
            from System.Drawing import Rectangle

            form = self.form
            if form is None or form.IsDisposed:
                done.set()
                return
            hwnd = self._get_hwnd()
            if not self._is_maximized:
                self._normal_bounds = (
                    int(form.Left),
                    int(form.Top),
                    int(form.Width),
                    int(form.Height),
                )
                wa = WinForms.Screen.FromControl(form).WorkingArea
                form.WindowState = WinForms.FormWindowState.Normal
                form.Bounds = wa
                self._is_maximized = True
                if hwnd:
                    _dwm_set_corner_preference(hwnd, DWMWCP_DONOTROUND)
            else:
                if self._normal_bounds:
                    x, y, w, h = self._normal_bounds
                    form.Bounds = Rectangle(x, y, w, h)
                else:
                    scale = self._get_scale()
                    w = int(1260 * scale)
                    h = int(820 * scale)
                    wa = WinForms.Screen.FromControl(form).WorkingArea
                    x = wa.Left + max(0, (wa.Width - w) // 2)
                    y = wa.Top + max(0, (wa.Height - h) // 2)
                    form.Bounds = Rectangle(x, y, w, h)
                self._is_maximized = False
                if hwnd:
                    _dwm_set_corner_preference(hwnd, DWMWCP_ROUND)
            result["maximized"] = self._is_maximized
            done.set()

        self._run_on_ui(_do)
        done.wait(timeout=1.0)
        self._notify_ui_max_state(result["maximized"])
        return result["maximized"]

    def start_drag(self) -> None:
        """Initiate smooth native Windows caption drag (supports restore-on-drag)."""

        def _do():
            from System.Drawing import Rectangle

            form = self.form
            if form is None or form.IsDisposed:
                return
            hwnd = self._get_hwnd()
            if not hwnd:
                return

            # If dragging from maximized state, restore smoothly anchored under cursor
            if self._is_maximized:
                pt = _POINT()
                ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
                old_left = int(form.Left)
                old_width = max(1, int(form.Width))
                ratio = max(0.1, min(0.9, (pt.x - old_left) / old_width))
                if self._normal_bounds:
                    _, _, nw, nh = self._normal_bounds
                else:
                    scale = self._get_scale()
                    nw, nh = int(1260 * scale), int(820 * scale)
                new_left = int(pt.x - nw * ratio)
                new_top = int(pt.y - 20)
                form.Bounds = Rectangle(new_left, new_top, nw, nh)
                self._is_maximized = False
                _dwm_set_corner_preference(hwnd, DWMWCP_ROUND)
                threading.Thread(
                    target=self._notify_ui_max_state, args=(False,), daemon=True
                ).start()

            ctypes.windll.user32.ReleaseCapture()
            ctypes.windll.user32.PostMessageW(hwnd, WM_NCLBUTTONDOWN, HTCAPTION, 0)

        self._run_on_ui(_do)

    def start_resize(self, edge: str) -> None:
        """Smooth physical-pixel edge resize while left mouse button is held."""
        if self._is_maximized or self._resizing:
            return
        edge = (edge or "").strip().lower()
        if edge not in {"n", "s", "e", "w", "ne", "nw", "se", "sw"}:
            return
        hwnd = self._get_hwnd()
        if not hwnd:
            return

        rect = _RECT()
        pt0 = _POINT()
        if not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return
        if not ctypes.windll.user32.GetCursorPos(ctypes.byref(pt0)):
            return

        scale = self._get_scale()
        min_w = int(self.min_size[0] * scale)
        min_h = int(self.min_size[1] * scale)

        start_left, start_top, start_right, start_bottom = (
            rect.left,
            rect.top,
            rect.right,
            rect.bottom,
        )
        start_x, start_y = pt0.x, pt0.y
        self._resizing = True

        def _loop():
            user32 = ctypes.windll.user32
            last_box = (
                start_left,
                start_top,
                start_right - start_left,
                start_bottom - start_top,
            )
            try:
                while (user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000) != 0 and not self._disposed:
                    pt = _POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    dx = pt.x - start_x
                    dy = pt.y - start_y

                    left, top, right, bottom = (
                        start_left,
                        start_top,
                        start_right,
                        start_bottom,
                    )
                    if "e" in edge:
                        right = max(left + min_w, start_right + dx)
                    if "w" in edge:
                        left = min(right - min_w, start_left + dx)
                    if "s" in edge:
                        bottom = max(top + min_h, start_bottom + dy)
                    if "n" in edge:
                        top = min(bottom - min_h, start_top + dy)

                    box = (left, top, right - left, bottom - top)
                    if box != last_box:
                        user32.SetWindowPos(
                            hwnd,
                            0,
                            box[0],
                            box[1],
                            box[2],
                            box[3],
                            SWP_NOZORDER | SWP_NOACTIVATE,
                        )
                        last_box = box
                    time.sleep(0.008)
            finally:
                self._resizing = False

        threading.Thread(target=_loop, daemon=True).start()

    def show_window(self) -> None:
        """Restore and focus the main window from the system tray."""

        def _do():
            import System.Windows.Forms as WinForms

            form = self.form
            if form is None or form.IsDisposed:
                return
            form.Opacity = 1.0
            if not form.Visible:
                form.Show()
            if form.WindowState == WinForms.FormWindowState.Minimized:
                form.WindowState = WinForms.FormWindowState.Normal
            form.Activate()
            hwnd = self._get_hwnd()
            if hwnd:
                try:
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                except Exception:
                    pass
            # Re-sync tray visibility in case user turned tray icon off while hidden
            cfg = self._get_config()
            if self._tray_icon is not None and not cfg.get("tray_enabled", True):
                self._tray_icon.Visible = False

        self._run_on_ui(_do)

    def hide_to_tray(self, show_tip: bool = False) -> None:
        """Hide the main window into the Windows system tray."""

        def _do():
            import System.Windows.Forms as WinForms

            form = self.form
            if form is None or form.IsDisposed:
                return
            if self._tray_icon is not None:
                self._tray_icon.Visible = True
                if show_tip and not self._balloon_shown:
                    self._balloon_shown = True
                    try:
                        self._tray_icon.ShowBalloonTip(
                            2600,
                            "ChatMCP · 语脉 MCP",
                            "已最小化到系统托盘，本地 MCP 服务仍在后台运行。点击托盘图标可随时恢复窗口。",
                            WinForms.ToolTipIcon.Info,
                        )
                    except Exception:
                        pass
            form.Hide()

        self._run_on_ui(_do)

    def handle_close_request(self) -> None:
        """Called by the custom topbar × button."""
        cfg = self._get_config()
        if cfg.get("close_to_tray", True) and cfg.get("tray_enabled", True):
            self.hide_to_tray(show_tip=True)
        else:
            self.quit_app()

    def _on_closing(self) -> Optional[bool]:
        """Intercept Alt+F4 / system close to minimize to tray when configured."""
        if self._force_exit:
            self.cleanup_tray()
            return None
        cfg = self._get_config()
        if cfg.get("close_to_tray", True) and cfg.get("tray_enabled", True):
            self.hide_to_tray(show_tip=True)
            return False  # Cancel WinForms close
        self.cleanup_tray()
        return None

    def _on_closed(self) -> None:
        self.cleanup_tray()

    def _dispose_tray_on_ui(self) -> None:
        try:
            if self._tray_icon is not None:
                self._tray_icon.Visible = False
                self._tray_icon.Dispose()
                self._tray_icon = None
        except Exception:
            pass
        try:
            if self._tray_menu is not None:
                self._tray_menu.Dispose()
                self._tray_menu = None
        except Exception:
            pass
        try:
            if self._tray_icon_obj is not None:
                self._tray_icon_obj.Dispose()
                self._tray_icon_obj = None
        except Exception:
            pass
        try:
            if self._form_icon_obj is not None:
                self._form_icon_obj.Dispose()
                self._form_icon_obj = None
        except Exception:
            pass

    def cleanup_tray(self) -> None:
        """Ensure NotifyIcon is cleanly removed from Windows tray before exit."""
        if self._disposed:
            return
        self._run_on_ui(self._dispose_tray_on_ui, wait=True)
        self._disposed = True

    def quit_app(self) -> None:
        """Completely terminate the desktop window and exit the application."""
        self._force_exit = True
        if self.form is None and self.window is not None:
            self.form = getattr(self.window, "native", None)

        def _do_quit():
            import System.Windows.Forms as WinForms

            self._dispose_tray_on_ui()
            self._disposed = True
            form = self.form
            if form is not None and not form.IsDisposed:
                form.Close()
            else:
                WinForms.Application.Exit()

        self._run_on_ui(_do_quit)
