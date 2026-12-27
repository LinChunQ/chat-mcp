"""Self-contained HTML/CSS/JS frontend for the ChatSpool Desktop Workbench."""

DESKTOP_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ChatSpool · 语脉工作台</title>
<meta name="chatmcp-session-token" content="{{ desktop_session_token }}">
<link rel="icon" href="/favicon.ico" type="image/x-icon">
<style>
:root {
  --bg: #f6f7fb;
  --sidebar: #f0f2f8;
  --surface: #ffffff;
  --surface-2: #f8fafc;
  --surface-hover: #eef2ff;
  --border: #e5e8f0;
  --border-strong: #d3d9e6;
  --text: #111827;
  --text-2: #4b5563;
  --muted: #6b7280;
  --subtle: #9ca3af;
  --primary: #2558e8;
  --primary-hover: #1d47c4;
  --primary-soft: rgba(37, 88, 232, 0.10);
  --primary-text: #1e40af;
  --success: #10b981;
  --success-hover: #059669;
  --success-soft: rgba(16, 185, 129, 0.12);
  --success-text: #047857;
  --warn: #f59e0b;
  --warn-soft: rgba(245, 158, 11, 0.14);
  --warn-text: #b45309;
  --danger: #ef4444;
  --danger-soft: rgba(239, 68, 68, 0.12);
  --danger-text: #b91c1c;
  --purple: #7c3aed;
  --purple-soft: rgba(124, 58, 237, 0.10);
  --bubble-bg: #ffffff;
  --bubble-self-wx: #ecfdf5;
  --bubble-self-wx-border: #bbf7d0;
  --bubble-self-qq: #eff6ff;
  --bubble-self-qq-border: #bfdbfe;
  --code-bg: #0f172a;
  --code-fg: #e2e8f0;
  --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.04);
  --shadow-md: 0 4px 16px rgba(15, 23, 42, 0.07);
  --mono: "Cascadia Code", "JetBrains Mono", Consolas, ui-monospace, monospace;
}

body.dark {
  --bg: #0c1018;
  --sidebar: #111622;
  --surface: #151b28;
  --surface-2: #1a2232;
  --surface-hover: rgba(59, 130, 246, 0.14);
  --border: #232d42;
  --border-strong: #313e58;
  --text: #f1f5f9;
  --text-2: #cbd5e1;
  --muted: #94a3b8;
  --subtle: #64748b;
  --primary: #4f7cff;
  --primary-hover: #3b69f2;
  --primary-soft: rgba(79, 124, 255, 0.16);
  --primary-text: #93b4ff;
  --success: #34d399;
  --success-hover: #10b981;
  --success-soft: rgba(52, 211, 153, 0.14);
  --success-text: #6ee7b7;
  --warn: #fbbf24;
  --warn-soft: rgba(251, 191, 36, 0.15);
  --warn-text: #fcd34d;
  --danger: #f87171;
  --danger-soft: rgba(248, 113, 113, 0.15);
  --danger-text: #fca5a5;
  --purple: #a78bfa;
  --purple-soft: rgba(167, 139, 250, 0.16);
  --bubble-bg: #182030;
  --bubble-self-wx: rgba(16, 185, 129, 0.15);
  --bubble-self-wx-border: rgba(52, 211, 153, 0.35);
  --bubble-self-qq: rgba(79, 124, 255, 0.16);
  --bubble-self-qq-border: rgba(96, 165, 250, 0.35);
  --code-bg: #090d14;
  --code-fg: #dbeafe;
  --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.3);
  --shadow-md: 0 6px 20px rgba(0, 0, 0, 0.45);
}

*, *::before, *::after { margin: 0; padding: 0; box-sizing: border-box; }

html, body {
  height: 100%;
  width: 100%;
  font-family: "PingFang SC", "Microsoft YaHei UI", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  font-size: 13px;
  line-height: 1.5;
  background: var(--bg);
  color: var(--text);
  overflow: hidden;
  user-select: none;
  -webkit-font-smoothing: antialiased;
}

::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--border-strong); border-radius: 99px; }

.app-frame {
  display: flex;
  flex-direction: column;
  height: 100vh;
  width: 100vw;
  overflow: hidden;
  position: relative;
}
body.is-desktop:not(.is-maximized) .app-frame {
  border: 1px solid var(--border-strong);
}

/* Frameless window invisible resize edges */
.resize-edge {
  position: fixed;
  z-index: 9999;
  display: none;
}
body.is-desktop:not(.is-maximized) .resize-edge { display: block; }
.resize-n { top: 0; left: 8px; right: 8px; height: 4px; cursor: ns-resize; }
.resize-s { bottom: 0; left: 8px; right: 8px; height: 4px; cursor: ns-resize; }
.resize-w { left: 0; top: 8px; bottom: 8px; width: 4px; cursor: ew-resize; }
.resize-e { right: 0; top: 8px; bottom: 8px; width: 4px; cursor: ew-resize; }
.resize-nw { top: 0; left: 0; width: 8px; height: 8px; cursor: nwse-resize; }
.resize-ne { top: 0; right: 0; width: 8px; height: 8px; cursor: nesw-resize; }
.resize-sw { bottom: 0; left: 0; width: 8px; height: 8px; cursor: nesw-resize; }
.resize-se { bottom: 0; right: 0; width: 8px; height: 8px; cursor: nwse-resize; }

/* ==================== TOP UTILITY TITLEBAR ==================== */
.titlebar {
  height: 44px;
  background: var(--sidebar);
  border-bottom: 1px solid var(--border);
  padding: 0 14px;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
body.is-desktop .titlebar {
  padding-right: 0;
}
.brand-mini {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 700;
  font-size: 13.5px;
  letter-spacing: -0.01em;
  color: var(--text);
  cursor: pointer;
}
.logo-mark {
  width: 24px;
  height: 24px;
  border-radius: 7px;
  background: linear-gradient(135deg, #1d5cf5 0%, #6633f2 100%);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  box-shadow: 0 2px 6px rgba(37, 88, 232, 0.35);
  flex-shrink: 0;
}
.logo-mark svg { width: 15px; height: 15px; }
.version-tag {
  font-size: 10.5px;
  font-weight: 600;
  color: var(--muted);
  background: var(--surface);
  border: 1px solid var(--border);
  padding: 1px 6px;
  border-radius: 5px;
  font-family: var(--mono);
}
.titlebar-spacer {
  flex: 1;
  min-width: 24px;
  height: 100%;
}
.lang-btn {
  height: 28px;
  padding: 0 9px;
  border-radius: 7px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-2);
  font-size: 11.5px;
  font-weight: 600;
  font-family: var(--mono);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  transition: all 0.15s;
  white-space: nowrap;
}
.lang-btn:hover { border-color: var(--primary); color: var(--primary); }
.titlebar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.shield-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  font-weight: 500;
  padding: 3px 9px;
  border-radius: 99px;
  background: var(--success-soft);
  color: var(--success-text);
  white-space: nowrap;
}
.shield-pill svg { width: 12px; height: 12px; }
.icon-btn {
  width: 30px;
  height: 30px;
  border-radius: 7px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: all 0.15s;
}
.icon-btn:hover { background: var(--surface); border-color: var(--border); color: var(--text); }
.icon-btn svg { width: 15px; height: 15px; }

/* Frameless native-style window control buttons */
.win-controls {
  display: none;
  align-items: stretch;
  height: 44px;
  margin-left: 4px;
  border-left: 1px solid var(--border);
}
body.is-desktop .win-controls { display: inline-flex; }
.win-btn {
  width: 42px;
  height: 100%;
  border: none;
  background: transparent;
  color: var(--text-2);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background 0.12s, color 0.12s;
}
.win-btn svg { width: 12px; height: 12px; pointer-events: none; }
.win-btn:hover { background: var(--surface); color: var(--text); }
.win-btn.win-close:hover { background: #e81123; color: #ffffff; }
.win-btn .icon-restore { display: none; }
body.is-maximized .win-btn .icon-max { display: none; }
body.is-maximized .win-btn .icon-restore { display: block; }

.desktop-opt-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 16px;
  margin-bottom: 12px;
}
@media (max-width: 820px) {
  .desktop-opt-grid { grid-template-columns: 1fr; }
}
.desktop-opt-item {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 10px 12px;
  border-radius: 9px;
  border: 1px solid var(--border);
  background: var(--surface-2);
  cursor: pointer;
  transition: border-color 0.15s;
}
.desktop-opt-item:hover { border-color: var(--primary); }
.desktop-opt-item input[type="checkbox"] {
  width: 15px;
  height: 15px;
  margin-top: 2px;
  flex-shrink: 0;
  accent-color: var(--primary);
}
.desktop-opt-title { font-size: 12.5px; font-weight: 600; color: var(--text); }
.desktop-opt-desc { font-size: 11.5px; color: var(--muted); margin-top: 2px; line-height: 1.45; }

.privacy-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.privacy-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 9px 11px;
  border-radius: 9px;
  background: var(--surface-2);
  border: 1px solid var(--border);
}
.privacy-ico {
  width: 26px;
  height: 26px;
  border-radius: 7px;
  background: var(--success-soft);
  color: var(--success-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  flex-shrink: 0;
  margin-top: 1px;
}
.privacy-title { font-size: 12.5px; font-weight: 600; color: var(--text); }
.privacy-desc { font-size: 11.5px; color: var(--muted); margin-top: 2px; line-height: 1.5; }
.privacy-paths {
  margin-top: 10px;
  padding: 9px 11px;
  border-radius: 8px;
  background: var(--surface-2);
  border: 1px solid var(--border);
  font-size: 11.5px;
  color: var(--muted);
  line-height: 1.7;
  user-select: text;
  overflow-wrap: anywhere;
}
.sync-plat-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-bottom: 6px;
  align-items: center;
}

/* ==================== MAIN SHELL & SIDEBAR ==================== */
.shell {
  flex: 1;
  display: flex;
  min-height: 0;
  width: 100%;
}

.nav-rail {
  width: 220px;
  background: var(--sidebar);
  border-right: 1px solid var(--border);
  padding: 12px 10px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  flex-shrink: 0;
  overflow-y: auto;
}
.nav-group { display: flex; flex-direction: column; gap: 2px; }
.nav-label {
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--subtle);
  padding: 4px 10px 5px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.nav-btn {
  width: 100%;
  height: 35px;
  padding: 0 10px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--text-2);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 9px;
  transition: all 0.14s;
  text-align: left;
  position: relative;
}
.nav-btn svg {
  width: 16px;
  height: 16px;
  stroke: currentColor;
  fill: none;
  stroke-width: 1.9;
  stroke-linecap: round;
  stroke-linejoin: round;
  flex-shrink: 0;
}
.nav-btn:hover { background: var(--surface); color: var(--text); }
.nav-btn.active {
  background: var(--surface);
  color: var(--primary);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}
.nav-btn.active::before {
  content: "";
  position: absolute;
  left: 0;
  top: 7px;
  bottom: 7px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--primary);
}
.nav-btn.planned { opacity: 0.56; }
.nav-btn.planned:hover { background: transparent; color: var(--text-2); opacity: 0.78; }
.nav-text { flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
  background: var(--subtle);
}
.status-dot.live {
  background: var(--success);
  box-shadow: 0 0 0 3px var(--success-soft);
}
.status-dot.warn {
  background: var(--warn);
  box-shadow: 0 0 0 3px var(--warn-soft);
}
.nav-badge {
  font-size: 10px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 99px;
  background: var(--primary-soft);
  color: var(--primary-text);
  font-family: var(--mono);
}
.nav-badge.muted {
  background: var(--border);
  color: var(--muted);
  font-family: inherit;
  font-weight: 500;
}
.rail-spacer { flex: 1; }

/* Live MCP Pulse Mini-Card */
.mcp-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px;
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.mcp-card:hover { border-color: var(--primary); box-shadow: var(--shadow-sm); }
.mcp-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 5px;
}
.mcp-card-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text);
}
.mcp-card-addr {
  font-family: var(--mono);
  font-size: 10.5px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.mcp-card-meta {
  margin-top: 6px;
  display: flex;
  justify-content: space-between;
  font-size: 10.5px;
  color: var(--subtle);
}

/* ==================== WORKSPACE & SHARED CONTROLS ==================== */
.workspace {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--bg);
}
.view { display: none; flex: 1; flex-direction: column; min-height: 0; }
.view.active { display: flex; }

.topbar {
  height: 52px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  padding: 0 16px;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  overflow-x: auto;
}
.account-select {
  min-width: 210px;
  max-width: 340px;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--border-strong);
  border-radius: 7px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text);
  background: var(--surface);
  outline: none;
}
.account-select:focus { border-color: var(--primary); }

.btn {
  height: 32px;
  padding: 0 11px;
  border-radius: 7px;
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--text);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  transition: all 0.14s;
  white-space: nowrap;
}
.btn:hover:not(:disabled) { border-color: var(--primary); color: var(--primary); }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-primary { background: var(--primary); border-color: var(--primary); color: #fff; }
.btn-primary:hover:not(:disabled) { background: var(--primary-hover); border-color: var(--primary-hover); color: #fff; }
.btn-soft { background: var(--primary-soft); border-color: transparent; color: var(--primary-text); }
.btn-soft:hover:not(:disabled) { background: var(--primary); color: #fff; }
.btn-success { background: var(--success); border-color: var(--success); color: #fff; }
.btn-success:hover:not(:disabled) { background: var(--success-hover); border-color: var(--success-hover); color: #fff; }
.btn-danger { color: var(--danger); border-color: var(--danger-soft); }
.btn-danger:hover:not(:disabled) { background: var(--danger-soft); border-color: var(--danger); color: var(--danger); }
.btn-sm { height: 27px; padding: 0 9px; font-size: 11.5px; border-radius: 6px; }

.input {
  width: 100%;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--border-strong);
  border-radius: 7px;
  font-size: 12.5px;
  color: var(--text);
  outline: none;
  background: var(--surface-2);
  user-select: text;
  transition: border-color 0.14s, background 0.14s;
}
.input:focus { border-color: var(--primary); background: var(--surface); }

.pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 500;
  background: var(--surface-2);
  border: 1px solid var(--border);
  color: var(--muted);
  white-space: nowrap;
}
.pill .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--subtle); }
.pill.online { background: var(--success-soft); border-color: transparent; color: var(--success-text); }
.pill.online .dot { background: var(--success); }
.pill.blue { background: var(--primary-soft); border-color: transparent; color: var(--primary-text); }
.pill.amber { background: var(--warn-soft); border-color: transparent; color: var(--warn-text); }
.pill.purple { background: var(--purple-soft); border-color: transparent; color: var(--purple); }
.topbar-spacer { flex: 1; }

/* Progress Banner */
.progress-bar-wrap {
  display: none;
  background: var(--primary-soft);
  border-bottom: 1px solid var(--border);
  padding: 8px 16px;
  align-items: center;
  gap: 10px;
  font-size: 12.5px;
  color: var(--primary-text);
}
.progress-bar-wrap.show { display: flex; }
.progress-bar-wrap.error { background: var(--danger-soft); color: var(--danger-text); }
.progress-bar-wrap.success { background: var(--success-soft); color: var(--success-text); }
.spinner {
  width: 14px;
  height: 14px;
  border: 2px solid rgba(37, 88, 232, 0.25);
  border-top-color: var(--primary);
  border-radius: 50%;
  animation: spin 0.75s linear infinite;
  flex-shrink: 0;
}
@keyframes spin { to { transform: rotate(360deg); } }
.progress-msg { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.progress-close { background: none; border: none; cursor: pointer; color: inherit; font-size: 16px; padding: 0 4px; }

/* Segmented Control & Filter Chips */
.seg {
  display: flex;
  background: var(--bg);
  padding: 2px;
  border-radius: 7px;
  border: 1px solid var(--border);
}
.seg-btn {
  flex: 1;
  height: 25px;
  border: none;
  border-radius: 5px;
  background: transparent;
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.14s;
}
.seg-btn.active {
  background: var(--surface);
  color: var(--text);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}

.chip {
  font-size: 11.5px;
  padding: 3px 9px;
  border-radius: 99px;
  border: 1px solid var(--border);
  background: var(--surface-2);
  color: var(--text-2);
  cursor: pointer;
  transition: all 0.14s;
}
.chip:hover, .chip.active {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary-text);
}

/* ==================== OVERVIEW & OMNI-SEARCH ==================== */
.page-scroll { flex: 1; overflow-y: auto; padding: 22px 26px 32px; }
.page-container { max-width: 1140px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
}
.page-title { font-size: 19px; font-weight: 700; letter-spacing: -0.02em; color: var(--text); }
.page-sub { font-size: 12.5px; color: var(--muted); margin-top: 3px; }

.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px 18px;
  box-shadow: var(--shadow-sm);
  min-width: 0;
  max-width: 100%;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  gap: 10px;
  flex-wrap: wrap;
}
.card-title { font-size: 14px; font-weight: 600; color: var(--text); display: flex; align-items: center; gap: 7px; }

.omni-box {
  background: var(--surface);
  border: 1.5px solid var(--border-strong);
  border-radius: 14px;
  padding: 13px 15px;
  box-shadow: var(--shadow-md);
  transition: border-color 0.15s;
}
.omni-box:focus-within { border-color: var(--primary); }
.omni-row { display: flex; align-items: center; gap: 10px; }
.omni-input {
  flex: 1;
  border: none;
  background: transparent;
  color: var(--text);
  font-size: 14px;
  outline: none;
  user-select: text;
}
.omni-input::placeholder { color: var(--subtle); }
.omni-chips {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  padding-top: 9px;
  border-top: 1px dashed var(--border);
  flex-wrap: wrap;
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 11px;
  padding: 13px 14px;
  box-shadow: var(--shadow-sm);
}
.kpi-label {
  font-size: 11.5px;
  color: var(--muted);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.kpi-val {
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.02em;
  margin: 4px 0 2px;
  color: var(--text);
}
.kpi-sub {
  font-size: 11px;
  color: var(--subtle);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.overview-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
  gap: 14px;
  align-items: start;
}
.overview-grid > * { min-width: 0; }
.result-list { display: flex; flex-direction: column; gap: 8px; }
.result-item {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
  background: var(--surface-2);
  cursor: pointer;
  transition: all 0.14s;
  user-select: text;
}
.result-item:hover { border-color: var(--primary); background: var(--surface); transform: translateY(-1px); }
.result-top { display: flex; align-items: center; gap: 7px; margin-bottom: 4px; }
.src-tag {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 5px;
  flex-shrink: 0;
}
.src-tag.wecom { background: rgba(30, 128, 255, 0.12); color: #1d6fe2; }
.src-tag.wechat { background: rgba(16, 185, 129, 0.14); color: #059669; }
.src-tag.qq { background: rgba(59, 130, 246, 0.14); color: #2563eb; }
.src-tag.dingtalk { background: rgba(0, 137, 255, 0.12); color: #0284c7; }
.src-tag.qq_mail { background: rgba(245, 158, 11, 0.14); color: #b45309; }
.src-tag.gmail { background: rgba(234, 67, 53, 0.14); color: #dc2626; }
body.dark .src-tag.wecom { color: #60a5fa; }
body.dark .src-tag.wechat { color: #34d399; }
body.dark .src-tag.qq { color: #93c5fd; }
body.dark .src-tag.dingtalk { color: #38bdf8; }
body.dark .src-tag.qq_mail { color: #fbbf24; }
body.dark .src-tag.gmail { color: #f87171; }
.result-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text);
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.result-time { font-size: 11px; color: var(--subtle); font-family: var(--mono); flex-shrink: 0; }
.result-snippet { font-size: 12px; color: var(--text-2); line-height: 1.55; word-break: break-word; }
.result-snippet mark {
  background: var(--primary-soft);
  color: var(--primary-text);
  padding: 0 2px;
  border-radius: 3px;
  font-weight: 600;
}
.omni-warn-bar {
  margin-bottom: 10px;
  padding: 8px 11px;
  border-radius: 8px;
  background: var(--warn-soft);
  color: var(--warn-text);
  font-size: 11.5px;
  line-height: 1.55;
}

.plat-list { display: flex; flex-direction: column; gap: 8px; }
.plat-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 11px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--surface-2);
  transition: border-color 0.14s;
}
.plat-row:hover { border-color: var(--border-strong); }
.plat-ico {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 12.5px;
  color: #fff;
  flex-shrink: 0;
}
.plat-info { flex: 1; min-width: 0; }
.plat-name { font-size: 12.5px; font-weight: 600; color: var(--text); display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.plat-meta { font-size: 11px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 2px; }

.prompt-list { display: flex; flex-direction: column; gap: 7px; margin-top: 10px; }
.prompt-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--surface-2);
  border: 1px solid var(--border);
  font-size: 12px;
  color: var(--text-2);
  cursor: pointer;
  transition: all 0.14s;
}
.prompt-item:hover { border-color: var(--primary); color: var(--primary-text); background: var(--primary-soft); }
.prompt-item span { flex: 1; }

/* ==================== CHAT SPLIT LAYOUT (WECOM / WECHAT / QQ / DINGTALK) ==================== */
.chat-layout { flex: 1; display: flex; min-height: 0; }
.sidebar {
  width: 286px;
  background: var(--surface);
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
}
.sidebar-search {
  padding: 10px 10px 8px;
  border-bottom: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.session-count {
  padding: 5px 12px;
  font-size: 11px;
  color: var(--subtle);
  background: var(--surface-2);
  border-bottom: 1px solid var(--border);
  display: flex;
  justify-content: space-between;
}
.session-list { flex: 1; overflow-y: auto; }
.session-item {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
  transition: background 0.12s;
  position: relative;
}
.session-item:hover { background: var(--surface-2); }
.session-item.active { background: var(--primary-soft); }
.session-item.active::before {
  content: "";
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 3px;
  background: var(--primary);
}
.avatar {
  width: 34px;
  height: 34px;
  border-radius: 9px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12.5px;
  font-weight: 700;
  color: #fff;
  flex-shrink: 0;
}
.session-body { flex: 1; min-width: 0; }
.session-name {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.session-meta { display: flex; justify-content: space-between; align-items: center; margin-top: 3px; gap: 6px; }
.session-type {
  font-size: 10.5px;
  color: var(--muted);
  background: var(--surface-2);
  border: 1px solid var(--border);
  padding: 0 5px;
  border-radius: 4px;
}
.session-time { font-size: 10.5px; color: var(--subtle); white-space: nowrap; }

/* Chat Right Panel */
.chat-main { flex: 1; display: flex; flex-direction: column; min-width: 0; background: var(--bg); }
.chat-header {
  min-height: 50px;
  padding: 6px 16px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  flex-wrap: wrap;
}
.chat-header h3 {
  font-size: 14px;
  font-weight: 600;
  color: var(--text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.badge {
  font-size: 11px;
  color: var(--primary-text);
  background: var(--primary-soft);
  padding: 2px 8px;
  border-radius: 99px;
  white-space: nowrap;
  font-weight: 500;
}
.msg-search { width: 170px; height: 28px; font-size: 12px; }
.message-area {
  flex: 1;
  overflow-y: auto;
  padding: 16px 22px;
  display: flex;
  flex-direction: column;
  gap: 13px;
  user-select: text;
}
.chat-footer {
  height: 34px;
  background: var(--surface);
  border-top: 1px solid var(--border);
  padding: 0 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  color: var(--muted);
  flex-shrink: 0;
}
.footer-dir-link {
  font-family: var(--mono);
  color: var(--primary-text);
  background: none;
  border: none;
  font-size: 11px;
  cursor: pointer;
}
.footer-dir-link:hover { text-decoration: underline; }

.msg-row {
  display: flex;
  gap: 9px;
  max-width: 78%;
  align-items: flex-start;
  align-self: flex-start;
}
.msg-avatar {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 700;
  color: #fff;
  flex-shrink: 0;
  margin-top: 2px;
}
.msg { display: flex; flex-direction: column; min-width: 0; }
.msg-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  color: var(--muted);
  margin-bottom: 4px;
}
.msg-sender { font-weight: 600; color: var(--text-2); }
.msg-time { font-size: 11px; color: var(--subtle); }
.msg-bubble {
  padding: 9px 13px;
  border-radius: 10px;
  border-top-left-radius: 3px;
  background: var(--bubble-bg);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-sm);
  font-size: 13px;
  line-height: 1.6;
  color: var(--text);
  word-break: break-word;
  white-space: pre-wrap;
}
.msg-bubble.self-wx {
  background: var(--bubble-self-wx);
  border-color: var(--bubble-self-wx-border);
}
.msg-bubble.self-qq {
  background: var(--bubble-self-qq);
  border-color: var(--bubble-self-qq-border);
}
.msg-bubble img {
  display: block;
  max-width: 240px;
  max-height: 260px;
  border-radius: 6px;
  margin: 2px 0;
  cursor: zoom-in;
}
.msg-type-tag {
  font-size: 10px;
  color: #fff;
  background: #3b82f6;
  padding: 1px 5px;
  border-radius: 4px;
  margin-left: 6px;
  vertical-align: middle;
}
.msg-type-tag.image { background: #7c3aed; }
.msg-type-tag.voice { background: #ea580c; }
.msg-type-tag.file { background: #0891b2; }
.msg-type-tag.system { background: #64748b; }
.file-link { color: var(--primary); text-decoration: none; font-weight: 500; }
.file-link:hover { text-decoration: underline; }

.file-card {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 240px;
  max-width: 340px;
  padding: 10px 12px;
  border: 1px solid var(--border-strong);
  border-radius: 9px;
  background: var(--surface-2);
  transition: border-color 0.15s, background 0.15s;
}
.file-card.clickable { cursor: pointer; }
.file-card.clickable:hover { border-color: var(--primary); background: var(--primary-soft); }
.file-card-info { flex: 1; min-width: 0; }
.file-card-name { font-size: 12.5px; font-weight: 600; color: var(--text); word-break: break-all; line-height: 1.4; }
.file-card-meta { font-size: 11px; color: var(--muted); margin-top: 3px; display: flex; align-items: center; gap: 8px; }
.file-card-meta .dl-hint { color: var(--primary); font-weight: 500; }
.file-card-meta .miss-hint { color: var(--warn-text); }
.file-card-icon {
  width: 38px;
  height: 38px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  color: #fff;
  font-weight: 700;
  font-size: 11px;
}
.file-card-icon svg { width: 20px; height: 20px; stroke: currentColor; fill: none; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.file-card-icon.zip { background: #3b82f6; }
.file-card-icon.pdf { background: #ef4444; }
.file-card-icon.doc { background: #2563eb; }
.file-card-icon.xls { background: #16a34a; }
.file-card-icon.ppt { background: #ea580c; }
.file-card-icon.code { background: #4f46e5; }
.file-card-icon.other { background: #64748b; }

/* Quote Reply & Forwarded Chat Record */
.quote-box {
  border-left: 3px solid var(--primary);
  background: var(--surface-2);
  border-radius: 5px;
  padding: 6px 10px;
  margin-bottom: 8px;
  font-size: 12px;
  color: var(--text-2);
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-word;
}
.quote-sender { font-weight: 600; color: var(--text); margin-bottom: 2px; }
.forward-card {
  min-width: 260px;
  max-width: 360px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-left: 3px solid var(--primary);
  border-radius: 10px;
  padding: 11px 13px;
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.forward-card:hover { border-color: var(--primary); box-shadow: var(--shadow-md); }
.forward-card-title { font-size: 13px; font-weight: 600; color: var(--text); margin-bottom: 6px; }
.forward-card-preview { font-size: 12px; color: var(--muted); line-height: 1.55; display: flex; flex-direction: column; gap: 2px; }
.forward-card-preview div { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.forward-card-foot { margin-top: 8px; padding-top: 7px; border-top: 1px solid var(--border); font-size: 11px; color: var(--primary); display: flex; justify-content: space-between; }
.forward-modal-box { max-width: 680px; max-height: 82vh; display: flex; flex-direction: column; padding: 0; overflow: hidden; }
.forward-modal-head { padding: 15px 20px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }
.forward-modal-head h3 { margin: 0; font-size: 15px; color: var(--text); }
.forward-modal-body { flex: 1; overflow-y: auto; padding: 16px 20px; display: flex; flex-direction: column; gap: 12px; background: var(--bg); user-select: text; }
.forward-item { background: var(--surface); border: 1px solid var(--border); border-radius: 9px; padding: 11px 14px; }
.forward-item-meta { display: flex; justify-content: space-between; font-size: 12px; color: var(--muted); margin-bottom: 6px; }
.forward-item-meta strong { color: var(--text); font-weight: 600; }
.forward-item-text { font-size: 13px; line-height: 1.6; white-space: pre-wrap; word-break: break-word; color: var(--text); }
.forward-doc-link { display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border-radius: 6px; background: var(--primary-soft); color: var(--primary-text); font-size: 12px; font-weight: 500; text-decoration: none; margin: 4px 0; }
.msg-images-grid { display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0; }
.load-more { text-align: center; padding: 8px; }

.empty-state {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 32px;
  text-align: center;
  color: var(--muted);
  gap: 12px;
}
.onboarding-card, .empty-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 24px 28px;
  max-width: 490px;
  box-shadow: var(--shadow-md);
  text-align: left;
}
.onboarding-card h3, .empty-card h3 { font-size: 16px; color: var(--text); margin-bottom: 8px; }
.onboarding-card p, .empty-card p { font-size: 12.5px; color: var(--muted); line-height: 1.65; margin-bottom: 14px; }
.onboarding-actions { display: flex; gap: 8px; flex-wrap: wrap; }

/* ==================== ACCOUNTS & SETTINGS ==================== */
.two-col-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.12fr) minmax(0, 1fr);
  gap: 14px;
  align-items: stretch;
}
.two-col-grid > * { min-width: 0; }
.account-card-list { display: flex; flex-direction: column; gap: 10px; }
.acc-row {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  background: var(--surface-2);
}
.acc-row.active-acc { border-color: var(--primary); background: var(--primary-soft); }
.acc-info { min-width: 0; flex: 1; }
.acc-title { font-size: 13.5px; font-weight: 600; color: var(--text); display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.acc-sub { font-size: 11.5px; color: var(--muted); margin-top: 3px; word-break: break-all; }
.acc-tags { display: flex; gap: 6px; margin-top: 6px; flex-wrap: wrap; }
.tag { font-size: 10.5px; padding: 2px 7px; border-radius: 999px; background: var(--surface); border: 1px solid var(--border); color: var(--muted); }
.tag.blue { background: var(--primary-soft); border-color: transparent; color: var(--primary-text); }
.tag.green { background: var(--success-soft); border-color: transparent; color: var(--success-text); }
.tag.amber { background: var(--warn-soft); border-color: transparent; color: var(--warn-text); }
.acc-btns { display: flex; gap: 6px; flex-shrink: 0; flex-wrap: wrap; }

.timeline-bar {
  height: 10px;
  border-radius: 99px;
  background: var(--bg);
  border: 1px solid var(--border);
  position: relative;
  overflow: hidden;
  margin: 8px 0 4px;
}
.timeline-fill {
  position: absolute;
  top: 0;
  bottom: 0;
  background: linear-gradient(90deg, var(--primary), #6366f1);
  border-radius: 99px;
  transition: left 0.2s, width 0.2s;
}
.timeline-ticks {
  display: flex;
  justify-content: space-between;
  font-size: 10px;
  color: var(--subtle);
  font-family: var(--mono);
  margin-bottom: 10px;
}
.dir-tree {
  font-family: var(--mono);
  font-size: 11.5px;
  line-height: 1.75;
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: 9px;
  padding: 10px 13px;
  color: var(--text-2);
  white-space: pre;
  overflow-x: auto;
  user-select: text;
}

/* ==================== QQ MAIL WORKBENCH ==================== */
.mail-setup-wrap { flex: 1; overflow-y: auto; padding: 24px 28px; }
.mail-setup-container { max-width: 740px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 10px; }
.form-field { display: flex; flex-direction: column; gap: 5px; }
.form-field label { font-size: 12px; font-weight: 500; color: var(--text-2); }
.form-hint { font-size: 11.5px; color: var(--muted); line-height: 1.55; }
.device-code-box {
  margin-top: 12px;
  padding: 13px 15px;
  border-radius: 10px;
  background: var(--primary-soft);
  border: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.guide-details {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 15px;
  background: var(--surface);
  font-size: 12.5px;
  color: var(--muted);
  line-height: 1.7;
}
.guide-details summary { cursor: pointer; font-weight: 600; color: var(--text); }

.mail-layout { flex: 1; display: flex; min-height: 0; }
.mail-folders {
  width: 168px;
  background: var(--surface-2);
  border-right: 1px solid var(--border);
  overflow-y: auto;
  padding: 10px 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex-shrink: 0;
}
.folder-item {
  padding: 8px 10px;
  border-radius: 7px;
  cursor: pointer;
  font-size: 12.5px;
  color: var(--text-2);
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  transition: all 0.13s;
}
.folder-item:hover { background: var(--surface); color: var(--text); }
.folder-item.active { background: var(--primary-soft); color: var(--primary-text); font-weight: 600; }
.folder-badge {
  font-size: 10.5px;
  background: var(--primary);
  color: #fff;
  padding: 1px 6px;
  border-radius: 999px;
  font-family: var(--mono);
}
.mail-list-col {
  width: 300px;
  background: var(--surface);
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
}
.mail-list { flex: 1; overflow-y: auto; }
.mail-item {
  padding: 11px 13px;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
  border-left: 3px solid transparent;
  transition: background 0.12s;
}
.mail-item:hover { background: var(--surface-2); }
.mail-item.active { background: var(--primary-soft); border-left-color: var(--primary); }
.mail-item-top { display: flex; justify-content: space-between; align-items: center; gap: 6px; }
.mail-sender {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  display: flex;
  align-items: center;
  gap: 5px;
}
.mail-item.unread .mail-sender, .mail-item.unread .mail-subj { font-weight: 700; }
.unread-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--primary); flex-shrink: 0; }
.mail-date { font-size: 11px; color: var(--subtle); white-space: nowrap; }
.mail-subj { font-size: 12.5px; color: var(--text); margin-top: 3px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mail-preview { font-size: 11.5px; color: var(--muted); margin-top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mail-reader { flex: 1; display: flex; flex-direction: column; min-width: 0; background: var(--surface); }
.mail-reader-head { padding: 15px 20px 12px; border-bottom: 1px solid var(--border); background: var(--surface); flex-shrink: 0; }
.mail-reader-title-row { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.mail-reader-subj { font-size: 16px; font-weight: 700; color: var(--text); line-height: 1.4; user-select: text; }
.mail-reader-actions { display: flex; gap: 6px; flex-shrink: 0; flex-wrap: wrap; }
.mail-meta-grid { margin-top: 9px; font-size: 12px; color: var(--muted); line-height: 1.65; user-select: text; }
.mail-meta-grid strong { color: var(--text-2); font-weight: 600; }
.att-strip {
  padding: 9px 20px;
  background: var(--surface-2);
  border-bottom: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  align-items: center;
}
.att-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid var(--border-strong);
  border-radius: 7px;
  background: var(--surface);
  font-size: 11.5px;
  color: var(--text);
  cursor: pointer;
  transition: all 0.14s;
}
.att-chip:hover { border-color: var(--primary); color: var(--primary); background: var(--primary-soft); }
.mail-body-wrap { flex: 1; min-height: 0; display: flex; flex-direction: column; background: var(--surface); }
.mail-iframe { flex: 1; width: 100%; border: none; background: #ffffff; }
.mail-plain-pre {
  flex: 1;
  overflow: auto;
  padding: 18px 22px;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.75;
  color: var(--text-2);
  white-space: pre-wrap;
  word-break: break-word;
  user-select: text;
}

/* ==================== AI INTEGRATION CENTER ==================== */
.kv-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 11px;
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: 8px;
  margin-bottom: 8px;
  min-width: 0;
}
.kv-label { width: 104px; font-size: 12px; color: var(--muted); flex-shrink: 0; font-weight: 500; }
.kv-val {
  flex: 1;
  min-width: 0;
  font-family: var(--mono);
  font-size: 12px;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  user-select: text;
}
.tab-bar {
  display: flex;
  gap: 5px;
  padding-bottom: 8px;
  margin-bottom: 10px;
  border-bottom: 1px solid var(--border);
  flex-wrap: wrap;
}
.tab-btn {
  padding: 5px 9px;
  border-radius: 7px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.14s;
  white-space: nowrap;
}
.tab-btn:hover { background: var(--surface-2); color: var(--text); }
.tab-btn.active { background: var(--primary-soft); color: var(--primary-text); font-weight: 600; }
.code-block {
  background: var(--code-bg);
  color: var(--code-fg);
  border-radius: 9px;
  padding: 12px 14px;
  font-family: var(--mono);
  font-size: 11.5px;
  line-height: 1.6;
  overflow-x: auto;
  max-width: 100%;
  width: 100%;
  box-sizing: border-box;
  white-space: pre;
  user-select: text;
}
.form-hint { overflow-wrap: anywhere; word-break: break-word; }
.tool-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(265px, 1fr));
  gap: 10px;
}
.tool-card {
  border: 1px solid var(--border);
  border-radius: 9px;
  padding: 11px 12px;
  background: var(--surface-2);
  transition: border-color 0.14s;
}
.tool-card:hover { border-color: var(--primary); }
.tool-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.tool-name { font-family: var(--mono); font-size: 12px; font-weight: 700; color: var(--primary-text); }
.tool-desc { font-size: 11.5px; color: var(--muted); margin-top: 4px; line-height: 1.5; }

/* ==================== MODALS & TOAST ==================== */
.modal-backdrop {
  display: none;
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.58);
  z-index: 1000;
  align-items: center;
  justify-content: center;
  padding: 20px;
  backdrop-filter: blur(2px);
}
.modal-backdrop.show { display: flex; }
.modal-box {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 20px 22px;
  width: 100%;
  max-width: 480px;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.28);
}
.modal-box h3 { font-size: 15.5px; color: var(--text); margin-bottom: 8px; }
.modal-box p { font-size: 12.5px; color: var(--muted); margin-bottom: 14px; line-height: 1.55; }
.modal-footer, .modal-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
.lightbox-img { max-width: 90vw; max-height: 88vh; border-radius: 8px; box-shadow: 0 12px 40px rgba(0,0,0,0.45); }

.toast {
  position: fixed;
  right: 20px;
  bottom: 20px;
  background: #0f172a;
  color: #fff;
  padding: 10px 16px;
  border-radius: 9px;
  font-size: 12.5px;
  box-shadow: 0 8px 24px rgba(0,0,0,0.28);
  opacity: 0;
  transform: translateY(8px);
  pointer-events: none;
  transition: all 0.2s;
  z-index: 2000;
  max-width: 440px;
}
.toast.show { opacity: 1; transform: translateY(0); }

@media (max-width: 1120px) {
  .two-col-grid { grid-template-columns: 1fr; }
}
@media (max-width: 1040px) {
  .nav-rail { width: 186px; }
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .overview-grid, .two-col-grid { grid-template-columns: 1fr; }
  .sidebar { width: 236px; }
  .mail-folders { width: 136px; }
  .mail-list-col { width: 244px; }
}
</style>
</head>
<body>
<div class="app-frame">
  <!-- Frameless Window Resize Handles (Active only in desktop mode when not maximized) -->
  <div class="resize-edge resize-n" onmousedown="startWindowResize('n')"></div>
  <div class="resize-edge resize-s" onmousedown="startWindowResize('s')"></div>
  <div class="resize-edge resize-w" onmousedown="startWindowResize('w')"></div>
  <div class="resize-edge resize-e" onmousedown="startWindowResize('e')"></div>
  <div class="resize-edge resize-nw" onmousedown="startWindowResize('nw')"></div>
  <div class="resize-edge resize-ne" onmousedown="startWindowResize('ne')"></div>
  <div class="resize-edge resize-sw" onmousedown="startWindowResize('sw')"></div>
  <div class="resize-edge resize-se" onmousedown="startWindowResize('se')"></div>

  <!-- Top Frameless Utility Bar (Single Unified Titlebar) -->
  <header class="titlebar" id="appTitlebar">
    <div class="brand-mini" onclick="switchView('overview')" title="回到总览">
      <span class="logo-mark">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
          <path d="M5 5.5h14a2.5 2.5 0 0 1 2.5 2.5v7.5A2.5 2.5 0 0 1 19 18h-8.5L6 21v-3H5a2.5 2.5 0 0 1-2.5-2.5V8A2.5 2.5 0 0 1 5 5.5z" stroke-opacity="0.45" stroke-width="1.6"/>
          <path d="M5.5 11.8h2.8l2-4.2 3.4 8.2 2-4h2.8"/>
          <circle cx="5.5" cy="11.8" r="1.2" fill="#67e8f9" stroke="none"/>
          <circle cx="18.5" cy="11.8" r="1.2" fill="#67e8f9" stroke="none"/>
        </svg>
      </span>
      <span id="brandName">语脉 ChatSpool</span>
      <span class="version-tag">v0.2</span>
    </div>

    <div class="titlebar-spacer"></div>

    <div class="titlebar-right">
      <span class="shield-pill" title="所有解析与解密均为本机只读，绝不改动原始数据库，也不向外部服务器上传数据">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>
        <span id="shieldPillText">本地只读 · 零上传</span>
      </span>
      <button class="lang-btn" id="langToggleBtn" onclick="toggleLang()" title="切换界面语言（中文 / English）">EN</button>
      <button class="icon-btn" id="themeToggleBtn" onclick="toggleTheme()" title="切换浅色 / 深色主题">
        <svg id="themeIcon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>
      </button>
      <div class="win-controls" id="winControls">
        <button class="win-btn" id="winBtnMin" onclick="windowAction('minimize')" title="最小化到任务栏">
          <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.4"><line x1="1.5" y1="6" x2="10.5" y2="6"/></svg>
        </button>
        <button class="win-btn" id="winBtnMax" onclick="windowAction('toggle_maximize')" title="最大化 / 还原">
          <svg class="icon-max" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="1.8" y="1.8" width="8.4" height="8.4" rx="1"/></svg>
          <svg class="icon-restore" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.25"><rect x="1.6" y="3.2" width="6.8" height="6.8" rx="0.9"/><path d="M3.6 3.2V2.1a0.7 0.7 0 0 1 0.7-0.7h5.6a0.7 0.7 0 0 1 0.7 0.7v5.6a0.7 0.7 0 0 1-0.7 0.7H8.4"/></svg>
        </button>
        <button class="win-btn win-close" id="winBtnClose" onclick="windowAction('close')" title="最小化到系统托盘">
          <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><line x1="2.2" y1="2.2" x2="9.8" y2="9.8"/><line x1="9.8" y1="2.2" x2="2.2" y2="9.8"/></svg>
        </button>
      </div>
    </div>
  </header>

  <div class="shell">
    <!-- Structured Left Sidebar -->
    <nav class="nav-rail">
      <div class="nav-group">
        <div class="nav-label">中枢工作台</div>
        <button class="nav-btn active" data-view="overview" onclick="switchView('overview')" title="总览与跨平台聚合检索">
          <svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
          <span class="nav-text">总览与聚合检索</span>
        </button>
        <button class="nav-btn" data-view="ai" onclick="switchView('ai')" title="AI 接入（MCP Streamable HTTP + HTTP REST API）">
          <svg viewBox="0 0 24 24"><path d="M12 2L2 7l10 5 10-5-10-5z"/><path d="M2 17l10 5 10-5"/><path d="M2 12l10 5 10-5"/></svg>
          <span class="nav-text">AI 接入 (MCP)</span>
          <span class="nav-badge" id="navAiToolBadge">23</span>
        </button>
      </div>

      <div class="nav-group">
        <div class="nav-label">
          <span>通信数据源</span>
          <span style="font-family:var(--mono);font-size:10px;" id="navPlatformRatio">6/7</span>
        </div>
        <button class="nav-btn" data-view="wecom" onclick="switchView('wecom')" title="企业微信聊天记录（WAL 实时合并）">
          <svg viewBox="0 0 24 24"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/></svg>
          <span class="nav-text">企业微信</span>
          <span class="status-dot" id="navDotWecom" title="检测中"></span>
        </button>
        <button class="nav-btn" data-view="wechat" onclick="switchView('wechat')" title="微信聊天记录（3.x / 4.x 解密、统计与多格式导出）">
          <svg viewBox="0 0 24 24"><circle cx="9.5" cy="10.5" r="6"/><circle cx="16" cy="14.8" r="4.5"/></svg>
          <span class="nav-text">微信 WeChat</span>
          <span class="status-dot" id="navDotWechat" title="检测中"></span>
        </button>
        <button class="nav-btn" data-view="qq" onclick="switchView('qq')" title="QQ 聊天记录（NTQQ 解密、统计与多格式导出）">
          <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><circle cx="9.5" cy="10.5" r="1"/><circle cx="14.5" cy="10.5" r="1"/></svg>
          <span class="nav-text">QQ (NTQQ)</span>
          <span class="status-dot" id="navDotQq" title="检测中"></span>
        </button>
        <button class="nav-btn" data-view="dingtalk" onclick="switchView('dingtalk')" title="钉钉聊天记录（V2/V3 解密与导出）">
          <svg viewBox="0 0 24 24"><path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/></svg>
          <span class="nav-text">钉钉</span>
          <span class="status-dot" id="navDotDingtalk" title="检测中"></span>
        </button>
        <button class="nav-btn" data-view="mail" onclick="switchView('mail')" title="QQ 邮箱 / 腾讯企业邮 / 自定义 IMAP">
          <svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><polyline points="3 7 12 13 21 7"/></svg>
          <span class="nav-text">QQ 邮箱 / IMAP</span>
          <span class="status-dot" id="navDotMail" title="检测中"></span>
        </button>
        <button class="nav-btn" data-view="gmail" onclick="switchView('gmail')" title="谷歌邮箱 Gmail（应用专用密码 IMAP / Google OAuth 2.0）">
          <svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/><path d="M7 19V9"/><path d="M17 19V9"/></svg>
          <span class="nav-text">谷歌邮箱 Gmail</span>
          <span class="status-dot" id="navDotGmail" title="检测中"></span>
        </button>
        <button class="nav-btn planned" onclick="showToast('飞书适配器已在 chatmcp/platforms/feishu 预留标准包规范')">
          <svg viewBox="0 0 24 24"><path d="M4 17 10 4l10 4-6 12-10-3z"/></svg>
          <span class="nav-text">飞书 Lark</span>
          <span class="nav-badge muted">规划</span>
        </button>
      </div>

      <div class="rail-spacer"></div>

      <div class="nav-group">
        <button class="nav-btn" data-view="settings" onclick="switchView('settings')" title="定时同步、账号与本地数据目录管理">
          <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.77 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
          <span class="nav-text">同步与数据管理</span>
        </button>
      </div>

      <div class="mcp-card" onclick="switchView('ai')" title="点击进入 AI 接入中心查看配置与 Token">
        <div class="mcp-card-top">
          <span class="mcp-card-title"><span class="status-dot live" id="navMcpDot"></span><span id="navMcpStatusText">MCP 服务在线</span></span>
          <span style="font-size:10px;color:var(--primary-text);font-weight:600;">配置 →</span>
        </div>
        <div class="mcp-card-addr" id="navMcpAddr">127.0.0.1:18765/mcp</div>
        <div class="mcp-card-meta">
          <span>Streamable HTTP</span>
          <span id="navMcpToolsMeta">23 工具</span>
        </div>
      </div>
    </nav>

    <!-- Main Workspace -->
    <div class="workspace">
      <!-- ==================== VIEW 0: OVERVIEW & CROSS-PLATFORM SEARCH ==================== -->
      <section class="view active" id="view-overview">
        <div class="page-scroll">
          <div class="page-container">
            <div class="page-head">
              <div>
                <div class="page-title">语脉数据中枢 · 全平台工作台</div>
                <div class="page-sub">本地只读汇聚企业微信、微信、QQ、钉钉与邮箱沟通脉络，通过标准 MCP / REST API 赋能个人 AI 自动总结与检索</div>
              </div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button class="btn" id="overviewSyncBtn" onclick="triggerOverviewRefresh()">检测全部变更</button>
                <button class="btn btn-primary" onclick="switchView('ai')">接入 AI 客户端</button>
              </div>
            </div>

            <!-- Cross-platform Omni-Search -->
            <div class="omni-box">
              <div class="omni-row">
                <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="var(--primary)" stroke-width="2.2"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg>
                <input type="text" class="omni-input" id="omniSearchInput" placeholder="输入项目名、人名或议题，同时检索企业微信、微信、QQ、钉钉与邮箱..." onkeydown="if(event.key==='Enter') runOmniSearch()">
                <button class="btn btn-primary btn-sm" id="omniSearchBtn" onclick="runOmniSearch()">联合检索</button>
              </div>
              <div class="omni-chips">
                <span style="font-size:11px;color:var(--subtle);">来源筛选：</span>
                <button class="chip active" data-src="all" onclick="setOmniSourceFilter('all', this)">全部来源</button>
                <button class="chip" data-src="wecom" onclick="setOmniSourceFilter('wecom', this)">企业微信</button>
                <button class="chip" data-src="wechat" onclick="setOmniSourceFilter('wechat', this)">微信</button>
                <button class="chip" data-src="qq" onclick="setOmniSourceFilter('qq', this)">QQ</button>
                <button class="chip" data-src="dingtalk" onclick="setOmniSourceFilter('dingtalk', this)">钉钉</button>
                <button class="chip" data-src="qq_mail" onclick="setOmniSourceFilter('qq_mail', this)">QQ 邮箱</button>
                <button class="chip" data-src="gmail" onclick="setOmniSourceFilter('gmail', this)">Gmail</button>
                <span style="flex:1;"></span>
                <button class="chip" onclick="clearOmniSearch()" id="omniClearBtn" style="display:none;">清空结果</button>
              </div>
            </div>

            <!-- Live KPI Cards -->
            <div class="kpi-grid">
              <div class="kpi-card">
                <div class="kpi-label"><span>已就绪平台</span><span class="pill online" id="kpiReadyBadge">检测中</span></div>
                <div class="kpi-val" id="kpiReadyVal">-</div>
                <div class="kpi-sub" id="kpiReadySub">企微 · 微信 · QQ · 钉钉 · 邮箱</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label"><span>本地已接入账号</span><span class="pill">隔离缓存</span></div>
                <div class="kpi-val" id="kpiDataVal">-</div>
                <div class="kpi-sub" id="kpiDataSub">正在读取本地索引...</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label"><span>全平台定时自动同步</span><span class="pill blue" id="kpiSyncBadge">检测中</span></div>
                <div class="kpi-val" id="kpiSyncVal">-</div>
                <div class="kpi-sub" id="kpiSyncSub">等待同步状态...</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label"><span>本地 MCP / REST</span><span class="pill purple" id="kpiMcpBadge">23 工具</span></div>
                <div class="kpi-val" id="kpiMcpVal">-</div>
                <div class="kpi-sub" id="kpiMcpSub">仅绑定 127.0.0.1 · Bearer 鉴权</div>
              </div>
            </div>

            <!-- 2-Column Content -->
            <div class="overview-grid">
              <div class="card">
                <div class="card-header">
                  <div class="card-title">
                    <span id="omniPanelTitle">跨平台联合检索</span>
                    <span class="pill" id="omniCountTag">等待检索</span>
                  </div>
                  <span style="font-size:11px;color:var(--subtle);" id="omniPanelHint">按时间倒序合并 · 点击直达原平台</span>
                </div>
                <div id="omniWarnings"></div>
                <div class="result-list" id="omniResults">
                  <div style="padding:26px 14px;text-align:center;color:var(--muted);font-size:12.5px;line-height:1.8;">
                    在上方输入任意关键词并按回车，即可一键并发检索<strong>企业微信</strong>、<strong>微信</strong>、<strong>QQ</strong>、<strong>钉钉</strong>与<strong>QQ 邮箱</strong>。<br>
                    <span style="color:var(--subtle);font-size:11.5px;">支持随时按 Ctrl+K 呼出跨平台检索</span>
                  </div>
                </div>
              </div>

              <div style="display:flex;flex-direction:column;gap:14px;">
                <div class="card">
                  <div class="card-header">
                    <div class="card-title">数据源连接状态</div>
                    <button class="btn btn-sm" onclick="switchView('settings')">管理目录</button>
                  </div>
                  <div class="plat-list" id="overviewPlatformList"></div>
                </div>

                <div class="card">
                  <div class="card-header" style="margin-bottom:6px;">
                    <div class="card-title">AI 自动总结快捷指令</div>
                    <span class="pill blue">点击复制给 AI</span>
                  </div>
                  <div style="font-size:11.5px;color:var(--muted);">粘贴到已接入 ChatSpool 的 WorkBuddy / Orca / Codex / 标准 MCP 客户端即可执行：</div>
                  <div class="prompt-list">
                    <div class="prompt-item" onclick="copyText('请先调用 comm_status 查看可用账号，然后读取今天在企业微信、微信、QQ、钉钉和邮箱中的工作沟通记录，帮我总结关键结论、风险项与待办事项，按优先级输出。')">
                      <span>📋 总结今日全平台沟通的关键待办与结论</span>
                      <strong style="color:var(--primary);font-size:11px;">复制</strong>
                    </div>
                    <div class="prompt-item" onclick="copyText('请使用 comm_search_all 跨平台搜索指定项目或议题，按时间线梳理企微、微信、QQ、钉钉群聊与邮件中的进展、负责人和待确认问题。')">
                      <span>🔍 跨平台按议题追踪时间线、负责人与风险点</span>
                      <strong style="color:var(--primary);font-size:11px;">复制</strong>
                    </div>
                    <div class="prompt-item" onclick="copyText('请调用各平台工具汇总我本周的核心工作沟通记录，生成一份结构化的 Markdown 周报草稿。')">
                      <span>📝 自动汇总本周跨平台工作沟通，生成周报草稿</span>
                      <strong style="color:var(--primary);font-size:11px;">复制</strong>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ==================== VIEW 1: WECOM ==================== -->
      <section class="view" id="view-wecom">
        <header class="topbar">
          <select class="account-select" id="accountSelect" onchange="onAccountChange(this.value)"></select>
          <button class="btn" onclick="addCustomFolder()" title="选择自定义企业微信数据目录">+ 目录</button>
          <span class="pill" id="wxworkStatus"><span class="dot"></span><span id="wxworkStatusText">检测中...</span></span>
          <div class="topbar-spacer"></div>
          <button class="btn" id="rescanKeyBtn" onclick="startDecrypt(true)" title="强制重新从运行中的企业微信提取密钥并解密">重扫密钥</button>
          <button class="btn btn-primary" id="decryptBtn" onclick="startDecrypt(false)">一键解密 / 刷新</button>
        </header>

        <div class="progress-bar-wrap" id="progressBar">
          <div class="spinner" id="progressSpinner"></div>
          <div class="progress-msg" id="progressMsg">正在处理...</div>
          <button class="progress-close" onclick="hideProgress()" title="关闭提示">&times;</button>
        </div>

        <div class="chat-layout">
          <aside class="sidebar">
            <div class="sidebar-search">
              <input type="text" class="input" id="sessionSearch" placeholder="搜索企微会话名称..." onkeydown="if(event.key==='Enter'){clearTimeout(sessionTimer);loadSessions(this.value);}" oninput="debounceSessionSearch()">
              <div class="seg">
                <button class="seg-btn active" id="wcFilterAll" onclick="setWecomTypeFilter('')">全部</button>
                <button class="seg-btn" id="wcFilterGroup" onclick="setWecomTypeFilter('group')">群聊</button>
                <button class="seg-btn" id="wcFilterSingle" onclick="setWecomTypeFilter('single')">单聊</button>
              </div>
            </div>
            <div class="session-count">
              <span id="sessionCount">0 个会话</span>
              <span id="decryptedTimeTag"></span>
            </div>
            <div class="session-list" id="sessionList"></div>
          </aside>

          <main class="chat-main">
            <div class="empty-state" id="emptyPanel"></div>
            <div id="chatPanel" style="display:none; flex:1; flex-direction:column; min-height:0;">
              <div class="chat-header">
                <h3 id="chatTitle">-</h3>
                <span class="badge" id="chatBadge">-</span>
                <div class="topbar-spacer"></div>
                <input type="text" class="input msg-search" id="msgSearchInput" placeholder="搜当前会话消息..." oninput="debounceMsgSearch()">
                <button class="btn btn-sm" onclick="exportCurrentSessionZip()" title="导出聊天记录 + 全部本地附件/图片为 ZIP 压缩包">导出 ZIP 包</button>
                <button class="btn btn-soft btn-sm" onclick="exportCurrentSession()">导出 CSV</button>
              </div>
              <div class="message-area" id="messageArea"></div>
              <div class="chat-footer">
                <span>只读预览 · 原始 wxSQLite3 数据库未做任何修改</span>
                <button class="footer-dir-link" onclick="openExportDir('wecom')" title="打开企业微信导出目录">exports/wecom/ ↗</button>
              </div>
            </div>
          </main>
        </div>
      </section>

      <!-- ==================== VIEW 1.2: WECHAT (3.x / 4.x) ==================== -->
      <section class="view" id="view-wechat">
        <header class="topbar">
          <select class="account-select" id="wxAccountSelect" onchange="onWxAccountChange(this.value)"></select>
          <button class="btn" onclick="addWxFolder()" title="选择微信账号目录（WeChat Files/wxid_xxx 或 xwechat_files/wxid_xxx）">+ 目录</button>
          <span class="pill" id="wxProcStatus"><span class="dot"></span><span id="wxProcStatusText">检测中...</span></span>
          <div class="topbar-spacer"></div>
          <button class="btn" onclick="openWxKeyModal()" title="手动配置 64 位密钥、WeFlow keys.json 或 4.x 图片密钥">密钥设置</button>
          <button class="btn" id="wxExportAllBtn" onclick="exportWxBundle(false)" disabled title="批量导出全部会话（HTML + Markdown + JSON + CSV + 解密图片/附件 + ZIP）">批量导出</button>
          <button class="btn" id="wxRescanBtn" onclick="startWxDecrypt(true)" title="重新扫描运行中的微信提取最新密钥并解密">重扫密钥</button>
          <button class="btn btn-primary" id="wxDecryptBtn" onclick="startWxDecrypt(false)">一键解密 / 刷新</button>
        </header>

        <div class="progress-bar-wrap" id="wxProgressBar">
          <div class="spinner" id="wxProgressSpinner"></div>
          <div class="progress-msg" id="wxProgressMsg">正在处理微信数据库...</div>
          <button class="progress-close" onclick="hideWxProgress()" title="关闭提示">&times;</button>
        </div>

        <div class="chat-layout">
          <aside class="sidebar">
            <div class="sidebar-search">
              <input type="text" class="input" id="wxSessionSearch" placeholder="搜索好友备注、昵称或群名..." onkeydown="if(event.key==='Enter'){clearTimeout(wxState.sessionTimer);loadWxSessions();}" oninput="debounceWxSessionSearch()">
              <div class="seg">
                <button class="seg-btn active" id="wxFilterAll" onclick="setWxTypeFilter('')">全部</button>
                <button class="seg-btn" id="wxFilterPrivate" onclick="setWxTypeFilter('private')">单聊</button>
                <button class="seg-btn" id="wxFilterGroup" onclick="setWxTypeFilter('group')">群聊</button>
              </div>
            </div>
            <div class="session-count">
              <span id="wxSessionCount">0 个会话</span>
              <span id="wxDecryptedTag"></span>
            </div>
            <div class="session-list" id="wxSessionList"></div>
          </aside>

          <main class="chat-main">
            <div class="empty-state" id="wxEmptyPanel"></div>
            <div id="wxChatPanel" style="display:none; flex:1; flex-direction:column; min-height:0;">
              <div class="chat-header">
                <h3 id="wxChatTitle">-</h3>
                <span class="badge" id="wxChatBadge">-</span>
                <div class="topbar-spacer"></div>
                <input type="text" class="input msg-search" id="wxMsgSearchInput" placeholder="搜当前会话消息..." oninput="debounceWxMsgSearch()">
                <button class="btn btn-sm" onclick="openWxStatsModal()" title="查看当前会话的统计报告">统计报告</button>
                <select class="input" id="wxExportFormat" style="width:128px;height:28px;padding:0 8px;font-size:12px;" title="选择单会话导出格式">
                  <option value="zip">ZIP全量包(含图)</option>
                  <option value="html">HTML 网页版</option>
                  <option value="markdown">Markdown (.md)</option>
                  <option value="json">JSON (AI/ChatLab)</option>
                  <option value="csv">CSV (Excel)</option>
                  <option value="txt">TXT 纯文本</option>
                </select>
                <button class="btn btn-soft btn-sm" onclick="exportWxCurrent()">导出会话</button>
              </div>
              <div class="message-area" id="wxMessageArea"></div>
              <div class="chat-footer">
                <span>微信 3.x / 4.x 本地只读解密 · 支持统计与多格式归档</span>
                <button class="footer-dir-link" onclick="openExportDir('wechat')" title="打开微信导出目录">exports/wechat/ ↗</button>
              </div>
            </div>
          </main>
        </div>
      </section>

      <!-- ==================== VIEW 1.3: QQ (NTQQ) ==================== -->
      <section class="view" id="view-qq">
        <header class="topbar">
          <select class="account-select" id="qqAccountSelect" onchange="onQqAccountChange(this.value)"></select>
          <button class="btn" onclick="addQqFolder()" title="选择 QQ 账号目录（Tencent Files\<QQ号> 或 nt_db）">+ 目录</button>
          <span class="pill" id="qqStatusPill"><span class="dot"></span><span id="qqStatusPillText">检测中...</span></span>
          <div class="topbar-spacer"></div>
          <button class="btn" onclick="openQqKeyModal()" title="粘贴 16 位 NTQQ 数据库密钥（校验后本地缓存）">密钥设置</button>
          <button class="btn" id="qqExtractKeyBtn" onclick="startQqExtractKey()" title="从运行中的 QQ 进程只读扫描当前账号数据库密钥（无需重启 QQ）">提取密钥</button>
          <button class="btn" id="qqExportAllBtn" onclick="exportQqBundle(false)" disabled title="批量导出全部 QQ 会话（HTML + Markdown + JSON + CSV + 本地媒体 + ZIP）">批量导出</button>
          <button class="btn btn-primary" id="qqDecryptBtn" onclick="startQqDecrypt()">解密 / 刷新</button>
        </header>

        <div class="progress-bar-wrap" id="qqProgressBar">
          <div class="spinner" id="qqProgressSpinner"></div>
          <div class="progress-msg" id="qqProgressMsg">正在处理 NTQQ 数据库...</div>
          <button class="progress-close" onclick="hideQqProgress()" title="关闭提示">&times;</button>
        </div>

        <div class="chat-layout">
          <aside class="sidebar">
            <div class="sidebar-search">
              <input type="text" class="input" id="qqSessionSearch" placeholder="搜索好友备注、昵称、群名或 QQ 号..." onkeydown="if(event.key==='Enter'){clearTimeout(qqState.sessionTimer);loadQqSessions();}" oninput="debounceQqSessionSearch()">
              <div class="seg">
                <button class="seg-btn active" id="qqFilterAll" onclick="setQqTypeFilter('')">全部</button>
                <button class="seg-btn" id="qqFilterPrivate" onclick="setQqTypeFilter('private')">单聊</button>
                <button class="seg-btn" id="qqFilterGroup" onclick="setQqTypeFilter('group')">群聊</button>
              </div>
            </div>
            <div class="session-count">
              <span id="qqSessionCount">0 个会话</span>
              <span id="qqDecryptedTag"></span>
            </div>
            <div class="session-list" id="qqSessionList"></div>
          </aside>

          <main class="chat-main">
            <div class="empty-state" id="qqEmptyPanel"></div>
            <div id="qqChatPanel" style="display:none; flex:1; flex-direction:column; min-height:0;">
              <div class="chat-header">
                <h3 id="qqChatTitle">-</h3>
                <span class="badge" id="qqChatBadge">-</span>
                <div class="topbar-spacer"></div>
                <input type="text" class="input msg-search" id="qqMsgSearchInput" placeholder="搜当前会话消息..." oninput="debounceQqMsgSearch()">
                <button class="btn btn-sm" onclick="openQqStatsModal()" title="查看当前 QQ 会话的统计分析报告">统计报告</button>
                <select class="input" id="qqExportFormat" style="width:128px;height:28px;padding:0 8px;font-size:12px;" title="选择单会话导出格式">
                  <option value="zip">ZIP全量包(含图)</option>
                  <option value="html">HTML 网页版</option>
                  <option value="markdown">Markdown (.md)</option>
                  <option value="json">JSON (结构化)</option>
                  <option value="csv">CSV (Excel)</option>
                  <option value="txt">TXT 纯文本</option>
                </select>
                <button class="btn btn-soft btn-sm" onclick="exportQqCurrent()">导出会话</button>
              </div>
              <div class="message-area" id="qqMessageArea"></div>
              <div class="chat-footer">
                <span>NTQQ 本地 SQLCipher 只读解密 · 支持统计与多格式归档</span>
                <button class="footer-dir-link" onclick="openExportDir('qq')" title="打开 QQ 导出目录">exports/qq/ ↗</button>
              </div>
            </div>
          </main>
        </div>
      </section>

      <!-- ==================== VIEW 2: DINGTALK (V2 / V3) ==================== -->
      <section class="view" id="view-dingtalk">
        <header class="topbar">
          <select class="account-select" id="dtAccountSelect" onchange="onDtAccountChange(this.value)"></select>
          <button class="btn" onclick="addDtFolder()" title="选择钉钉账号目录（*_v3 或 *_v2）">+ 目录</button>
          <input type="text" class="input" id="dtUidInput" style="width:148px;height:32px;" placeholder="V3 数字UID (9-10位)" title="钉钉 V3 需填写 9-10 位数字 UID">
          <button class="btn" id="dtSaveUidBtn" onclick="saveDtUid()" title="保存数字 UID">保存UID</button>
          <div class="topbar-spacer"></div>
          <button class="btn" id="dtExportAllBtn" onclick="exportDtBundle(false)" disabled title="导出全部会话 JSON + 图片 + 附件并打包 ZIP">全量导出 ZIP</button>
          <button class="btn btn-primary" id="dtDecryptBtn" onclick="startDtDecrypt()">一键解密 / 刷新</button>
        </header>

        <div class="progress-bar-wrap" id="dtProgressBar">
          <div class="spinner" id="dtProgressSpinner"></div>
          <div class="progress-msg" id="dtProgressMsg">正在处理钉钉数据库...</div>
          <button class="progress-close" onclick="hideDtProgress()" title="关闭提示">&times;</button>
        </div>

        <div class="chat-layout">
          <aside class="sidebar">
            <div class="sidebar-search">
              <input type="text" class="input" id="dtSessionSearch" placeholder="搜索钉钉会话..." onkeydown="if(event.key==='Enter'){clearTimeout(dtState.sessionTimer);loadDtSessions();}" oninput="debounceDtSessionSearch()">
              <div class="seg">
                <button class="seg-btn active" id="dtFilterAll" onclick="setDtTypeFilter('')">全部</button>
                <button class="seg-btn" id="dtFilterGroup" onclick="setDtTypeFilter('group')">群聊</button>
                <button class="seg-btn" id="dtFilterSingle" onclick="setDtTypeFilter('single')">单聊</button>
              </div>
            </div>
            <div class="session-count">
              <span id="dtSessionCount">0 个会话</span>
              <span id="dtDecryptedTag"></span>
            </div>
            <div class="session-list" id="dtSessionList"></div>
          </aside>

          <main class="chat-main">
            <div class="empty-state" id="dtEmptyPanel"></div>
            <div id="dtChatPanel" style="display:none; flex:1; flex-direction:column; min-height:0;">
              <div class="chat-header">
                <h3 id="dtChatTitle">-</h3>
                <span class="badge" id="dtChatBadge">-</span>
                <div class="topbar-spacer"></div>
                <input type="text" class="input msg-search" id="dtMsgSearchInput" placeholder="搜当前会话消息..." oninput="debounceDtMsgSearch()">
                <button class="btn btn-sm" onclick="exportDtBundle(true)" title="导出当前会话为 JSON + 图片/附件 + ZIP">导出 JSON+附件</button>
                <button class="btn btn-soft btn-sm" onclick="exportDtCurrentCsv()">导出 CSV</button>
              </div>
              <div class="message-area" id="dtMessageArea"></div>
              <div class="chat-footer">
                <span>钉钉 V2/V3 本地解密缓存 · 支持离线浏览图片与附件</span>
                <button class="footer-dir-link" onclick="openExportDir('dingtalk')" title="打开钉钉导出目录">exports/dingtalk/ ↗</button>
              </div>
            </div>
          </main>
        </div>
      </section>

      <!-- ==================== VIEW 3: QQ MAIL WORKBENCH (IMAP) ==================== -->
      <section class="view" id="view-mail">
        <header class="topbar">
          <select class="account-select" id="mailAccountSelect" onchange="onMailAccountChange(this.value)"></select>
          <button class="btn" onclick="openMailSetup(true)" title="添加或切换 QQ 邮箱账号">+ 添加 QQ 邮箱</button>
          <span class="pill" id="mailAuthPill"><span class="dot"></span><span id="mailAuthPillText">未连接</span></span>
          <div class="topbar-spacer"></div>
          <button class="btn" id="mailRefreshBtn" onclick="refreshMailView(false)" disabled>刷新邮件</button>
          <button class="btn" id="mailCsvBtn" onclick="exportMailCsv()" disabled>导出列表 CSV</button>
          <button class="btn btn-primary" id="mailBatchBtn" onclick="exportMailBatch()" disabled>批量导出 EML/附件</button>
        </header>

        <div class="progress-bar-wrap" id="mailProgressBar">
          <div class="spinner" id="mailProgressSpinner"></div>
          <div class="progress-msg" id="mailProgressMsg">正在处理...</div>
          <button class="progress-close" onclick="hideMailProgress()" title="关闭提示">&times;</button>
        </div>

        <!-- QQ Mail Standard Auth-Code Login Panel -->
        <div class="mail-setup-wrap" id="mailSetupPanel">
          <div class="mail-setup-container">
            <div class="page-head">
              <div>
                <div class="page-title">连接 QQ 邮箱（IMAP 授权码登录）</div>
                <div class="page-sub">填写邮箱地址与 16 位 IMAP 授权码即可只读连接，凭据经 Windows DPAPI 加密仅存于本机，后续自动免登录</div>
              </div>
              <button class="btn" id="backToMailBtn" style="display:none;" onclick="openMailSetup(false)">返回邮件列表</button>
            </div>

            <div class="card">
              <div class="card-header">
                <div class="card-title">添加邮箱账号</div>
                <span class="tag green">IMAP4 SSL · 只读访问不改未读状态</span>
              </div>
              <div class="form-grid">
                <div class="form-field">
                  <label for="qqMailPreset">邮箱类型</label>
                  <select class="input" id="qqMailPreset" onchange="onQqMailPresetChange()">
                    <option value="qq">QQ 邮箱 / Foxmail（imap.qq.com:993）</option>
                    <option value="exmail">腾讯企业邮箱（imap.exmail.qq.com:993）</option>
                    <option value="custom">自定义 IMAP 服务器</option>
                  </select>
                </div>
                <div class="form-field">
                  <label for="qqMailDisplayName">显示名称（可选）</label>
                  <input type="text" class="input" id="qqMailDisplayName" placeholder="例如：个人QQ邮箱 / 工作邮箱">
                </div>
              </div>
              <div class="form-grid">
                <div class="form-field">
                  <label for="qqMailEmail">邮箱地址</label>
                  <input type="email" class="input" id="qqMailEmail" placeholder="例如：123456789@qq.com">
                </div>
                <div class="form-field">
                  <label for="qqMailAuthCode">IMAP 授权码（16 位字母，非 QQ 登录密码）</label>
                  <input type="password" class="input" id="qqMailAuthCode" placeholder="粘贴 16 位授权码" onkeydown="if(event.key==='Enter') loginQqMail()">
                </div>
              </div>
              <div class="form-grid" id="qqCustomImapRow" style="display:none;">
                <div class="form-field">
                  <label for="qqImapHost">IMAP 服务器地址</label>
                  <input type="text" class="input" id="qqImapHost" placeholder="例如：imap.qq.com">
                </div>
                <div class="form-field">
                  <label for="qqImapPort">SSL 端口</label>
                  <input type="number" class="input" id="qqImapPort" value="993">
                </div>
              </div>
              <div style="display:flex; gap:10px; align-items:center; margin-top:14px; flex-wrap:wrap;">
                <button class="btn btn-primary" style="height:36px; padding:0 18px;" id="btnQqMailLogin" onclick="loginQqMail()">测试连接并登录 QQ 邮箱</button>
                <button class="btn" style="height:36px;" onclick="openExternalUrl('https://wx.mail.qq.com/')">打开网页版 QQ 邮箱获取授权码</button>
              </div>
              <div id="mailAuthStatusArea" style="display:none; margin-top:12px;"></div>
            </div>

            <details class="guide-details" open>
              <summary>如何获取 QQ 邮箱 16 位 IMAP 授权码？（仅首次操作一次）</summary>
              <div style="margin-top:8px; font-size:12.5px; color:var(--muted); line-height:1.75;">
                1. 点击上方按钮或访问 <a href="javascript:void(0)" onclick="openExternalUrl('https://wx.mail.qq.com/')" class="file-link">mail.qq.com</a> 登录网页版 QQ 邮箱；<br>
                2. 进入顶部「设置」→「账号与安全」→「安全设置」；<br>
                3. 找到 <strong>POP3/IMAP/SMTP/Exchange/CardDAV 服务</strong>，开启「IMAP/SMTP 服务」并点击「生成授权码」；<br>
                4. 按页面提示完成密保手机验证后，复制 16 位英文授权码粘贴到上方即可。
              </div>
            </details>
          </div>
        </div>

        <!-- Mail 3-Pane Client -->
        <div class="mail-layout" id="mailClientPanel" style="display:none;">
          <aside class="mail-folders" id="mailFolderList"></aside>

          <section class="mail-list-col">
            <div class="sidebar-search">
              <input type="text" class="input" id="mailSearchInput" placeholder="搜索邮件（主题/发件人/正文，回车）" onkeydown="if(event.key==='Enter') searchMailNow()" oninput="debounceMailSearch()">
            </div>
            <div class="session-count">
              <span id="mailListCount">0 封邮件</span>
              <span id="mailFolderTitle">收件箱</span>
            </div>
            <div class="mail-list" id="mailList"></div>
          </section>

          <main class="mail-reader">
            <div class="empty-state" id="mailEmptyReader">
              <div style="font-size:13.5px; color:var(--subtle);">← 从左侧选择一封邮件查看正文与附件</div>
            </div>
            <div id="mailReaderContent" style="display:none; flex:1; flex-direction:column; min-height:0;">
              <div class="mail-reader-head">
                <div class="mail-reader-title-row">
                  <div class="mail-reader-subj" id="mailDetailSubj">-</div>
                  <div class="mail-reader-actions">
                    <button class="btn btn-sm" id="mailToggleModeBtn" onclick="toggleMailBodyMode()">纯文本</button>
                    <button class="btn btn-sm btn-soft" onclick="saveCurrentEml()">保存 .eml</button>
                    <button class="btn btn-sm" id="mailWebLinkBtn" onclick="openCurrentMailWeb()">网页打开</button>
                  </div>
                </div>
                <div class="mail-meta-grid" id="mailDetailMeta"></div>
              </div>
              <div class="att-strip" id="mailAttStrip" style="display:none;"></div>
              <div class="mail-body-wrap">
                <iframe class="mail-iframe" id="mailBodyFrame" sandbox="allow-popups allow-popups-to-escape-sandbox"></iframe>
                <pre class="mail-plain-pre" id="mailBodyPlain" style="display:none;"></pre>
              </div>
              <div class="chat-footer">
                <span>IMAP4 SSL 只读缓存 · 不会更改服务器未读状态</span>
                <button class="footer-dir-link" onclick="openExportDir('mail')" title="打开邮箱导出目录">exports/mail/ ↗</button>
              </div>
            </div>
          </main>
        </div>
      </section>

      <!-- ==================== VIEW 3.5: GMAIL WORKBENCH (IMAP + OAUTH 2.0) ==================== -->
      <section class="view" id="view-gmail">
        <header class="topbar">
          <select class="account-select" id="gmailAccountSelect" onchange="onGmailAccountChange(this.value)"></select>
          <button class="btn" onclick="openGmailSetup(true)" title="添加或切换谷歌邮箱账号">+ 添加 Gmail</button>
          <span class="pill" id="gmailAuthPill"><span class="dot"></span><span id="gmailAuthPillText">未连接</span></span>
          <div class="topbar-spacer"></div>
          <button class="btn" id="gmailRefreshBtn" onclick="refreshGmailView(false)" disabled>刷新邮件</button>
          <button class="btn" id="gmailCsvBtn" onclick="exportGmailCsv()" disabled>导出列表 CSV</button>
          <button class="btn btn-primary" id="gmailBatchBtn" onclick="exportGmailBatch()" disabled>批量导出 EML/JSON/MD</button>
        </header>

        <div class="progress-bar-wrap" id="gmailProgressBar">
          <div class="spinner" id="gmailProgressSpinner"></div>
          <div class="progress-msg" id="gmailProgressMsg">正在处理...</div>
          <button class="progress-close" onclick="hideGmailProgress()" title="关闭提示">&times;</button>
        </div>

        <!-- Gmail Setup Panel (App Password IMAP / Google OAuth 2.0) -->
        <div class="mail-setup-wrap" id="gmailSetupPanel">
          <div class="mail-setup-container">
            <div class="page-head">
              <div>
                <div class="page-title">连接谷歌邮箱（Gmail）</div>
                <div class="page-sub">支持「16 位应用专用密码（IMAP4 SSL）」与「Google OAuth 2.0（官方 REST API）」两种只读接入方式，凭据经 Windows DPAPI 加密仅存于本机</div>
              </div>
              <button class="btn" id="backToGmailBtn" style="display:none;" onclick="openGmailSetup(false)">返回邮件列表</button>
            </div>

            <div class="card">
              <div class="card-header">
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                  <button class="chip active" id="gmailTabImap" onclick="switchGmailSetupTab('imap')">方式一：应用专用密码（IMAP，最快）</button>
                  <button class="chip" id="gmailTabOauth" onclick="switchGmailSetupTab('oauth')">方式二：Google OAuth 2.0（官方 API）</button>
                </div>
                <span class="tag green">只读访问 · 内置代理隧道</span>
              </div>

              <!-- Mode 1: App Password IMAP -->
              <div id="gmailSetupImapPane">
                <div class="form-grid">
                  <div class="form-field">
                    <label for="gmailImapEmail">Gmail 邮箱地址</label>
                    <input type="email" class="input" id="gmailImapEmail" placeholder="例如：yourname@gmail.com">
                  </div>
                  <div class="form-field">
                    <label for="gmailImapDisplayName">显示名称（可选）</label>
                    <input type="text" class="input" id="gmailImapDisplayName" placeholder="例如：个人 Gmail / 海外工作邮箱">
                  </div>
                </div>
                <div class="form-grid">
                  <div class="form-field">
                    <label for="gmailImapPassword">16 位 Google 应用专用密码（非登录密码）</label>
                    <input type="password" class="input" id="gmailImapPassword" placeholder="例如：abcd efgh ijkl mnop（空格会自动去除）" onkeydown="if(event.key==='Enter') loginGmailImap()">
                  </div>
                  <div class="form-field">
                    <label for="gmailImapProxy">网络代理（可选，支持 HTTP / SOCKS5）</label>
                    <div style="display:flex; gap:6px;">
                      <input type="text" class="input" id="gmailImapProxy" placeholder="如 http://127.0.0.1:7890 或 socks5://127.0.0.1:7890" style="flex:1;">
                      <button class="btn btn-sm" type="button" onclick="fillGmailSystemProxy('gmailImapProxy')" title="填入检测到的系统代理">系统代理</button>
                    </div>
                  </div>
                </div>
                <div style="display:flex; gap:10px; align-items:center; margin-top:14px; flex-wrap:wrap;">
                  <button class="btn btn-primary" style="height:36px; padding:0 18px;" id="btnGmailImapLogin" onclick="loginGmailImap()">测试连接并登录 Gmail</button>
                  <button class="btn" style="height:36px;" onclick="openExternalUrl('https://myaccount.google.com/apppasswords')">打开 Google 应用专用密码页</button>
                </div>
              </div>

              <!-- Mode 2: Google OAuth 2.0 -->
              <div id="gmailSetupOauthPane" style="display:none;">
                <div class="form-field" style="margin-bottom:10px;">
                  <label for="gmailCredentialsJson">快捷导入：粘贴 Google Cloud 下载的 <code>credentials.json</code>（可选，粘贴后将自动解析 Client ID / Secret）</label>
                  <textarea class="input" id="gmailCredentialsJson" rows="3" style="height:auto; padding:8px 10px; font-family:var(--mono); font-size:11.5px;" placeholder='{"installed":{"client_id":"...apps.googleusercontent.com","client_secret":"GOCSPX-..."}}'></textarea>
                </div>
                <div class="form-grid">
                  <div class="form-field">
                    <label for="gmailOauthClientId">OAuth Client ID（桌面应用类型）</label>
                    <input type="text" class="input" id="gmailOauthClientId" placeholder="xxxx.apps.googleusercontent.com">
                  </div>
                  <div class="form-field">
                    <label for="gmailOauthClientSecret">OAuth Client Secret</label>
                    <input type="password" class="input" id="gmailOauthClientSecret" placeholder="GOCSPX-...">
                  </div>
                </div>
                <div class="form-grid">
                  <div class="form-field">
                    <label for="gmailOauthProxy">HTTP 代理（可选，国内网络建议填写）</label>
                    <div style="display:flex; gap:6px;">
                      <input type="text" class="input" id="gmailOauthProxy" placeholder="如 http://127.0.0.1:7890" style="flex:1;">
                      <button class="btn btn-sm" type="button" onclick="fillGmailSystemProxy('gmailOauthProxy')">系统代理</button>
                    </div>
                  </div>
                  <div class="form-field">
                    <label>本地回调地址（Desktop OAuth 自动放行）</label>
                    <input type="text" class="input" id="gmailOauthCallbackPreview" readonly style="font-family:var(--mono); font-size:11.5px;">
                  </div>
                </div>
                <div style="display:flex; gap:10px; align-items:center; margin-top:14px; flex-wrap:wrap;">
                  <button class="btn" style="height:36px;" onclick="saveGmailOauthConfig()">保存 OAuth 配置</button>
                  <button class="btn btn-primary" style="height:36px; padding:0 18px;" id="btnGmailOauthStart" onclick="startGmailOauth()">浏览器一键授权 Google 账号</button>
                  <button class="btn btn-sm" id="btnGmailOauthCancel" style="display:none; height:36px;" onclick="cancelGmailOauth()">取消授权</button>
                  <button class="btn" style="height:36px;" onclick="openExternalUrl('https://console.cloud.google.com/apis/credentials')">Google Cloud 控制台</button>
                </div>
              </div>

              <div id="gmailAuthStatusArea" style="display:none; margin-top:12px;"></div>
            </div>

            <details class="guide-details" open>
              <summary>如何获取 Gmail 16 位应用专用密码 / 配置 Google OAuth？（仅首次操作一次）</summary>
              <div style="margin-top:8px; font-size:12.5px; color:var(--muted); line-height:1.75;">
                <strong>方式一（推荐 · 应用专用密码 IMAP）：</strong><br>
                1. 登录 Google 账号并开启「两步验证」（2-Step Verification）；<br>
                2. 访问 <a href="javascript:void(0)" onclick="openExternalUrl('https://myaccount.google.com/apppasswords')" class="file-link">myaccount.google.com/apppasswords</a>，输入应用名称（如 <code>ChatSpool</code>）生成 16 位应用专用密码；<br>
                3. 在上方填写 Gmail 地址与 16 位密码；如处于国内网络环境，填入本地代理地址（如 <code>http://127.0.0.1:7890</code>）即可连接。<br><br>
                <strong>方式二（Google OAuth 2.0 · Gmail 官方 API）：</strong><br>
                1. 在 Google Cloud Console 启用 <strong>Gmail API</strong>，在「凭据」中创建 <strong>桌面应用（Desktop app）</strong> OAuth 客户端并下载 JSON；<br>
                2. 将 JSON 粘贴到上方保存后点击「浏览器一键授权」，授权 <code>gmail.readonly</code> 只读权限即可自动刷新令牌并长期免登录。
              </div>
            </details>
          </div>
        </div>

        <!-- Gmail 3-Pane Client -->
        <div class="mail-layout" id="gmailClientPanel" style="display:none;">
          <aside class="mail-folders" id="gmailFolderList"></aside>

          <section class="mail-list-col">
            <div class="sidebar-search">
              <input type="text" class="input" id="gmailSearchInput" placeholder="搜索 Gmail（支持 from: / has:attachment，回车）" onkeydown="if(event.key==='Enter') searchGmailNow()" oninput="debounceGmailSearch()">
            </div>
            <div class="session-count">
              <span id="gmailListCount">0 封邮件</span>
              <span id="gmailFolderTitle">收件箱</span>
            </div>
            <div class="mail-list" id="gmailList"></div>
          </section>

          <main class="mail-reader">
            <div class="empty-state" id="gmailEmptyReader">
              <div style="font-size:13.5px; color:var(--subtle);">← 从左侧选择一封 Gmail 邮件查看正文与附件</div>
            </div>
            <div id="gmailReaderContent" style="display:none; flex:1; flex-direction:column; min-height:0;">
              <div class="mail-reader-head">
                <div class="mail-reader-title-row">
                  <div class="mail-reader-subj" id="gmailDetailSubj">-</div>
                  <div class="mail-reader-actions">
                    <button class="btn btn-sm" id="gmailToggleModeBtn" onclick="toggleGmailBodyMode()">纯文本</button>
                    <button class="btn btn-sm btn-soft" onclick="saveCurrentGmailEml()">保存 .eml</button>
                    <button class="btn btn-sm" id="gmailWebLinkBtn" onclick="openCurrentGmailWeb()">Gmail 打开</button>
                  </div>
                </div>
                <div class="mail-meta-grid" id="gmailDetailMeta"></div>
              </div>
              <div class="att-strip" id="gmailAttStrip" style="display:none;"></div>
              <div class="mail-body-wrap">
                <iframe class="mail-iframe" id="gmailBodyFrame" sandbox="allow-popups allow-popups-to-escape-sandbox"></iframe>
                <pre class="mail-plain-pre" id="gmailBodyPlain" style="display:none;"></pre>
              </div>
              <div class="chat-footer">
                <span id="gmailFooterHint">Gmail 只读缓存 · 不会更改服务器未读状态</span>
                <button class="footer-dir-link" onclick="openExportDir('gmail')" title="打开 Gmail 导出目录">exports/gmail/ ↗</button>
              </div>
            </div>
          </main>
        </div>
      </section>

      <!-- ==================== VIEW 4: AI INTEGRATION CENTER ==================== -->
      <section class="view" id="view-ai">
        <div class="page-scroll">
          <div class="page-container">
            <div class="page-head">
              <div>
                <div class="page-title">AI 接入中心 · MCP Streamable HTTP &amp; REST API</div>
                <div class="page-sub">同时提供标准 MCP Streamable HTTP 与 OpenAPI REST 接口，供 WorkBuddy、Orca、Codex 及标准 MCP 客户端自动检索与总结</div>
              </div>
              <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
                <span class="pill online" id="aiStatusPill"><span class="dot"></span><span id="aiStatusText">服务已开启</span></span>
                <button class="btn btn-sm" id="aiToggleBtn" onclick="toggleAiService()">停用服务</button>
                <button class="btn btn-sm btn-primary" onclick="testAiService()">自检连通性</button>
              </div>
            </div>

            <div id="aiSelfTestResult" style="display:none; padding:10px 14px; border-radius:10px; font-size:12.5px; font-weight:500;"></div>

            <div class="two-col-grid">
              <div class="card">
                <div class="card-header">
                  <div class="card-title">1. 本地服务端点与安全令牌</div>
                  <button class="btn btn-sm btn-danger" onclick="regenerateAiToken()">重置 Token</button>
                </div>
                <div class="kv-row">
                  <span class="kv-label">MCP 端点</span>
                  <span class="kv-val" id="aiMcpUrl">-</span>
                  <button class="btn btn-sm" onclick="copyText(aiState.mcpUrl)">复制</button>
                </div>
                <div class="kv-row">
                  <span class="kv-label">HTTP REST 基址</span>
                  <span class="kv-val" id="aiRestUrl">-</span>
                  <button class="btn btn-sm" onclick="copyText(aiState.restUrl)">复制</button>
                </div>
                <div class="kv-row">
                  <span class="kv-label">OpenAPI Schema</span>
                  <span class="kv-val" id="aiOpenApiUrl">-</span>
                  <button class="btn btn-sm" onclick="copyText(aiState.openApiUrl)">复制</button>
                </div>
                <div class="kv-row" style="margin-bottom:0;">
                  <span class="kv-label">Bearer Token</span>
                  <span class="kv-val" id="aiTokenVal">-</span>
                  <button class="btn btn-sm" id="aiTokenVisBtn" onclick="toggleAiTokenVis()">显示</button>
                  <button class="btn btn-sm btn-soft" onclick="copyText(aiState.token)">复制</button>
                </div>
                <div class="form-hint" style="margin-top:10px;">
                  安全约束：服务仅监听本机回环地址 <code>127.0.0.1</code>，所有 AI 工具均为只读接口，需携带 Bearer Token 鉴权。
                </div>
              </div>

              <div class="card">
                <div class="card-header" style="margin-bottom:8px;">
                  <div class="card-title">2. 一键复制客户端配置</div>
                  <button class="btn btn-sm btn-primary" onclick="copyCurrentSnippet()">复制当前配置</button>
                </div>
                <div class="tab-bar" id="aiSnippetTabs">
                  <button class="tab-btn active" data-tab="workbuddy" onclick="switchAiSnippet('workbuddy')">WorkBuddy</button>
                  <button class="tab-btn" data-tab="orca" onclick="switchAiSnippet('orca')">Orca</button>
                  <button class="tab-btn" data-tab="codex" onclick="switchAiSnippet('codex')">Codex</button>
                  <button class="tab-btn" data-tab="standard" onclick="switchAiSnippet('standard')">标准 MCP</button>
                </div>
                <div class="form-hint" id="aiSnippetHint" style="margin-bottom:8px;"></div>
                <pre class="code-block" id="aiSnippetCode"></pre>
                <div id="aiSnippetExtraWrap" style="display:none; margin-top:12px;">
                  <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:6px;">
                    <div class="form-hint" id="aiSnippetExtraHint" style="margin:0;"></div>
                    <button class="btn btn-sm" id="aiSnippetExtraCopyBtn" onclick="copyExtraSnippet()">复制 HTTP 示例</button>
                  </div>
                  <pre class="code-block" id="aiSnippetExtraCode"></pre>
                </div>
              </div>
            </div>

            <div class="card">
              <div class="card-header">
                <div class="card-title">3. 已开放的 AI 工具清单 <span class="pill blue"><span id="aiToolCount">0</span> 个 · MCP 与 REST 共用</span></div>
                <div style="display:flex; gap:5px; flex-wrap:wrap;" id="aiToolFilterBar">
                  <button class="chip active" onclick="filterAiTools('all', this)">全部</button>
                  <button class="chip" onclick="filterAiTools('comm', this)">跨平台</button>
                  <button class="chip" onclick="filterAiTools('wecom', this)">企微</button>
                  <button class="chip" onclick="filterAiTools('wechat', this)">微信</button>
                  <button class="chip" onclick="filterAiTools('qq', this)">QQ</button>
                  <button class="chip" onclick="filterAiTools('dingtalk', this)">钉钉</button>
                  <button class="chip" onclick="filterAiTools('mail', this)">QQ 邮箱</button>
                  <button class="chip" onclick="filterAiTools('gmail', this)">Gmail</button>
                </div>
              </div>
              <div class="tool-grid" id="aiToolGrid"></div>
            </div>
          </div>
        </div>
      </section>

      <!-- ==================== VIEW 5: SYNC & DATA MANAGEMENT ==================== -->
      <section class="view" id="view-settings">
        <div class="page-scroll">
          <div class="page-container">
            <div class="page-head">
              <div>
                <div class="page-title">桌面托盘、开机自启与数据管理</div>
                <div class="page-sub">统一管理窗口托盘行为、Windows 开机自动启动、本地只读定时同步策略与各平台数据目录</div>
              </div>
              <div style="display:flex; gap:8px; flex-wrap:wrap;">
                <button class="btn" onclick="openExportDir()">打开导出目录</button>
                <button class="btn btn-primary" onclick="openDataDir()">打开本地数据目录</button>
              </div>
            </div>

            <!-- Desktop Window, System Tray & Windows Autostart -->
            <div class="card">
              <div class="card-header">
                <div class="card-title">系统托盘与开机自启</div>
                <span class="pill online" id="appShellStatusPill"><span class="dot"></span><span id="appShellStatusPillText">托盘就绪</span></span>
              </div>
              <div class="desktop-opt-grid">
                <label class="desktop-opt-item">
                  <input type="checkbox" id="appAutostartEnabled">
                  <div>
                    <div class="desktop-opt-title">Windows 开机自动启动</div>
                    <div class="desktop-opt-desc">登录系统时自动启动 ChatSpool（写入当前用户启动项 HKCU\...\Run，无需管理员权限）</div>
                  </div>
                </label>
                <label class="desktop-opt-item">
                  <input type="checkbox" id="appStartMinimized" checked>
                  <div>
                    <div class="desktop-opt-title">开机自启时静默最小化到托盘</div>
                    <div class="desktop-opt-desc">开机后在后台静默运行本地 MCP 与定时同步服务，不主动弹出主窗口</div>
                  </div>
                </label>
                <label class="desktop-opt-item">
                  <input type="checkbox" id="appTrayEnabled" checked>
                  <div>
                    <div class="desktop-opt-title">启用系统托盘图标</div>
                    <div class="desktop-opt-desc">在任务栏右下角托盘区常驻图标，单击恢复主窗口、右键快捷切换自启或退出</div>
                  </div>
                </label>
                <label class="desktop-opt-item">
                  <input type="checkbox" id="appCloseToTray" checked>
                  <div>
                    <div class="desktop-opt-title">点击关闭按钮（×）时最小化到托盘</div>
                    <div class="desktop-opt-desc">关闭窗口时不中止本地 MCP AI 桥接服务，需完全退出请右键托盘图标选择「退出 ChatSpool」</div>
                  </div>
                </label>
              </div>
              <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin-bottom:10px;">
                <button class="btn btn-primary btn-sm" id="saveAppSettingsBtn" onclick="saveAppSettings()">保存桌面设置</button>
                <button class="btn btn-soft btn-sm" id="hideToTrayBtn" onclick="windowAction('hide_to_tray')">立即最小化到托盘</button>
                <button class="btn btn-sm" id="quitAppBtn" onclick="windowAction('quit')" style="color:var(--danger-text);">完全退出程序</button>
              </div>
              <div style="font-size:12px; color:var(--text-2); line-height:1.65; background:var(--surface-2); border:1px solid var(--border); border-radius:8px; padding:8px 11px; user-select:text;" id="appShellStatusDetail">
                正在读取桌面托盘与开机自启状态...
              </div>
            </div>

            <div class="two-col-grid">
              <!-- Global Scheduled Read-Only Sync -->
              <div class="card">
                <div class="card-header">
                  <div class="card-title">全平台定时自动同步</div>
                  <span class="pill online" id="syncStatusPill"><span class="dot"></span><span id="syncStatusPillText">已开启</span></span>
                </div>
                <div style="display:flex; flex-wrap:wrap; gap:10px; align-items:flex-end; margin-bottom:10px;">
                  <label style="display:inline-flex; align-items:center; gap:6px; height:32px; font-size:12.5px; cursor:pointer;">
                    <input type="checkbox" id="syncEnabled" checked style="width:15px; height:15px;">
                    <span>启用定时同步</span>
                  </label>
                  <div class="form-field" style="min-width:128px;">
                    <label for="syncInterval">检测频率</label>
                    <select class="input" id="syncInterval">
                      <option value="5">每 5 分钟</option>
                      <option value="15">每 15 分钟</option>
                      <option value="30">每 30 分钟</option>
                      <option value="60" selected>每 60 分钟</option>
                    </select>
                  </div>
                  <div class="form-field" style="min-width:94px;">
                    <label for="syncStartHour">开始时间</label>
                    <select class="input" id="syncStartHour" onchange="updateSyncTimelinePreview()"></select>
                  </div>
                  <div class="form-field" style="min-width:94px;">
                    <label for="syncEndHour">结束时间</label>
                    <select class="input" id="syncEndHour" onchange="updateSyncTimelinePreview()"></select>
                  </div>
                </div>
                <div style="display:flex; gap:8px; margin-bottom:10px; flex-wrap:wrap;">
                  <button class="btn btn-primary btn-sm" onclick="saveSyncConfig()">保存设置</button>
                  <button class="btn btn-soft btn-sm" id="syncCheckNowBtn" onclick="runSyncCheckNow()">立即检测变更</button>
                </div>
                <div style="font-size:11.5px;color:var(--muted);display:flex;justify-content:space-between;">
                  <span>每日生效窗口：<strong id="syncWindowLabel">08:00 — 22:00</strong></span>
                </div>
                <div class="timeline-bar"><div class="timeline-fill" id="syncTimelineFill" style="left:33.3%;width:58.3%;"></div></div>
                <div class="timeline-ticks"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div>
                <div style="font-size:12px; color:var(--text-2); line-height:1.7; background:var(--surface-2); border:1px solid var(--border); border-radius:8px; padding:9px 11px;" id="syncStatusDetail">
                  正在读取定时同步状态...
                </div>
                <div class="form-hint" style="margin-top:8px;">
                  开启后会自动检查所有已解密平台（企微、微信、QQ、钉钉）有没有新聊天记录；没有新消息会自动跳过，全程只在本地静默更新，不影响聊天软件正常使用。
                </div>
              </div>

              <!-- Plain-Language Privacy & Local Storage Card -->
              <div class="card">
                <div class="card-header">
                  <div class="card-title">数据安全与隐私保障</div>
                  <span class="pill online">纯本地 · 不上传</span>
                </div>
                <div class="privacy-list">
                  <div class="privacy-item">
                    <span class="privacy-ico">🔒</span>
                    <div>
                      <div class="privacy-title">聊天记录只留在你自己的电脑里</div>
                      <div class="privacy-desc">所有消息和邮件都在本机整理，绝不上传到任何云端或第三方服务器，断网也能正常查看。</div>
                    </div>
                  </div>
                  <div class="privacy-item">
                    <span class="privacy-ico">👀</span>
                    <div>
                      <div class="privacy-title">只读取、不修改，不影响聊天软件</div>
                      <div class="privacy-desc">软件只会安全读取聊天记录的副本，不会改动企微、微信、QQ、钉钉或邮箱里的原始文件。</div>
                    </div>
                  </div>
                  <div class="privacy-item">
                    <span class="privacy-ico">📂</span>
                    <div>
                      <div class="privacy-title">软件和个人数据分开存放</div>
                      <div class="privacy-desc">聊天缓存、账号配置和导出文件都单独保存在个人目录；直接分享软件给别人不会泄露任何隐私，升级也不丢数据。</div>
                    </div>
                  </div>
                  <div class="privacy-item">
                    <span class="privacy-ico">🤖</span>
                    <div>
                      <div class="privacy-title">AI 助手仅在本机授权后可用</div>
                      <div class="privacy-desc">只有你在本机手动把连接码填进 WorkBuddy、Orca、Codex 等 AI 工具后，AI 才能帮你搜索和总结，外部网络无法访问。</div>
                    </div>
                  </div>
                </div>
                <div class="privacy-paths">
                  <div><strong>个人数据位置：</strong><code id="dataDirPath">-</code></div>
                  <div><strong>导出文件位置：</strong><code id="exportsDirPath">-</code></div>
                </div>
              </div>
            </div>

            <div class="card">
              <div class="card-header">
                <div class="card-title">本机企业微信账号</div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                  <button class="btn btn-sm" onclick="scanAccounts()">重新探测目录</button>
                  <button class="btn btn-sm" onclick="triggerResolveNames()">补全全部企业名称</button>
                  <button class="btn btn-sm btn-primary" onclick="addCustomFolder()">+ 添加自定义目录</button>
                </div>
              </div>
              <div class="account-card-list" id="settingsAccountList"></div>
            </div>

            <div class="card">
              <div class="card-header">
                <div class="card-title">本机微信账号（3.x / 4.x）</div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                  <button class="btn btn-sm" onclick="scanWxAccounts()">重新探测微信目录</button>
                  <button class="btn btn-sm btn-primary" onclick="addWxFolder()">+ 添加微信目录</button>
                </div>
              </div>
              <div class="account-card-list" id="settingsWxAccountList"></div>
            </div>

            <div class="card">
              <div class="card-header">
                <div class="card-title">本机 QQ 账号（NTQQ）</div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                  <button class="btn btn-sm" onclick="scanQqAccounts()">重新探测 QQ 目录</button>
                  <button class="btn btn-sm btn-primary" onclick="addQqFolder()">+ 添加 QQ 目录</button>
                </div>
              </div>
              <div class="account-card-list" id="settingsQqAccountList"></div>
            </div>

            <div class="card">
              <div class="card-header">
                <div class="card-title">本机钉钉账号（V2 / V3）</div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                  <button class="btn btn-sm" onclick="scanDtAccounts()">重新探测钉钉目录</button>
                  <button class="btn btn-sm btn-primary" onclick="addDtFolder()">+ 添加钉钉目录</button>
                </div>
              </div>
              <div class="account-card-list" id="settingsDtAccountList"></div>
            </div>

            <div class="card">
              <div class="card-header">
                <div class="card-title">QQ 邮箱账号管理</div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                  <button class="btn btn-sm btn-primary" onclick="switchView('mail'); openMailSetup(true);">+ 添加 QQ 邮箱</button>
                </div>
              </div>
              <div class="account-card-list" id="settingsMailAccountList"></div>
            </div>

            <div class="card">
              <div class="card-header">
                <div class="card-title">谷歌邮箱（Gmail）账号管理</div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                  <button class="btn btn-sm btn-primary" onclick="switchView('gmail'); openGmailSetup(true);">+ 添加 Gmail</button>
                </div>
              </div>
              <div class="account-card-list" id="settingsGmailAccountList"></div>
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>
</div>

<!-- Manual Path Modal -->
<div class="modal-backdrop" id="pathModal" onclick="if(event.target===this) closePathModal()">
  <div class="modal-box">
    <h3>添加自定义企业微信数据目录</h3>
    <p>可在企业微信【设置 → 文档/文件管理 → 文件存储位置】查看根目录，粘贴对应账号数字文件夹或其中的 <code>Data</code> 目录路径：</p>
    <input type="text" class="input" id="customPathInput" placeholder="例如：D:\WXWork\<企微UID>\Data">
    <div class="modal-footer">
      <button class="btn" onclick="closePathModal()">取消</button>
      <button class="btn btn-primary" onclick="submitCustomPath()">确认添加</button>
    </div>
  </div>
</div>

<!-- Manual DingTalk Path Modal -->
<div class="modal-backdrop" id="dtPathModal" onclick="if(event.target===this) closeDtPathModal()">
  <div class="modal-box">
    <h3>添加钉钉数据目录</h3>
    <p>请输入钉钉账号数据目录路径（包含 <code>DBFiles\dingtalk.db</code>，例如 <code>%APPDATA%\DingTalk\xxxx_v3</code> 或 <code>*_v2</code>）：</p>
    <input type="text" class="input" id="dtCustomPathInput" placeholder="例如：C:\Users\你\AppData\Roaming\DingTalk\xxxx_v3">
    <input type="text" class="input" id="dtCustomUidInput" style="margin-top:10px;" placeholder="可选：V3 数字 UID（9-10 位数字）">
    <div class="modal-footer">
      <button class="btn" onclick="closeDtPathModal()">取消</button>
      <button class="btn btn-primary" onclick="submitDtCustomPath()">确认添加</button>
    </div>
  </div>
</div>

<!-- WeChat Custom Path Modal -->
<div class="modal-backdrop" id="wxCustomPathModal" onclick="if(event.target===this) closeWxCustomPathModal()">
  <div class="modal-box">
    <h3>添加微信账号目录</h3>
    <p>支持微信 3.x（<code>WeChat Files\wxid_xxx</code>）或微信 4.x（<code>xwechat_files\wxid_xxx</code>，含 <code>db_storage</code>）：</p>
    <input type="text" class="input" id="wxCustomPathInput" placeholder="例如：C:\Users\你的用户名\Documents\WeChat Files\wxid_xxx">
    <div class="modal-footer">
      <button class="btn" onclick="closeWxCustomPathModal()">取消</button>
      <button class="btn btn-primary" onclick="submitWxCustomPath()">确认添加</button>
    </div>
  </div>
</div>

<!-- WeChat Manual Key Modal -->
<div class="modal-backdrop" id="wxKeyModal" onclick="if(event.target===this) closeWxKeyModal()">
  <div class="modal-box" style="max-width:520px;">
    <h3>微信密钥设置（可选）</h3>
    <p>默认点击【一键解密】会自动从运行中的 <code>WeChat.exe</code>（3.x）或 <code>Weixin.exe</code>（4.x）提取密钥。如需手动导入 64 位 hex 密钥或 WeFlow 的 <code>keys.json</code>，可粘贴于此：</p>
    <textarea class="input" id="wxManualKeyInput" rows="4" style="height:auto;padding:8px;font-family:var(--mono);font-size:12px;" placeholder="粘贴 64 位 hex 密钥、x'...' 或 WeFlow keys.json（留空则不修改）"></textarea>
    <p style="margin-top:10px;">微信 4.x 图片 <code>.dat</code> V2 解密 AES 密钥（仅 4.x 需要，3.x 图片自动 XOR 解密）：</p>
    <input type="text" class="input" id="wxImageKeyInput" style="font-family:var(--mono);" placeholder="可选：16 字符或 32 位 hex 图片 AES Key">
    <div class="modal-footer">
      <button class="btn" onclick="closeWxKeyModal()">取消</button>
      <button class="btn btn-primary" onclick="submitWxManualKey()">保存密钥</button>
    </div>
  </div>
</div>

<!-- WeChat / QQ Conversation Stats Modal -->
<div class="modal-backdrop" id="wxStatsModal" onclick="if(event.target===this) closeWxStatsModal()">
  <div class="modal-box forward-modal-box">
    <div class="forward-modal-head">
      <h3 id="wxStatsTitle">会话统计报告</h3>
      <button class="progress-close" onclick="closeWxStatsModal()" style="font-size:20px;color:var(--muted);">&times;</button>
    </div>
    <div class="forward-modal-body" id="wxStatsBody"></div>
  </div>
</div>

<!-- QQ Custom Path Modal -->
<div class="modal-backdrop" id="qqCustomPathModal" onclick="if(event.target===this) closeQqCustomPathModal()">
  <div class="modal-box">
    <h3>添加 QQ（NTQQ）账号目录</h3>
    <p>选择包含 <code>nt_qq\nt_db\nt_msg.db</code> 的账号目录，或已解密明文 <code>nt_msg.db</code> 所在目录：</p>
    <input type="text" class="input" id="qqCustomPathInput" placeholder="例如：C:\Users\你的用户名\Documents\Tencent Files\<你的QQ号>">
    <div class="modal-footer">
      <button class="btn" onclick="closeQqCustomPathModal()">取消</button>
      <button class="btn btn-primary" onclick="submitQqCustomPath()">确认添加</button>
    </div>
  </div>
</div>

<!-- QQ Manual Key Modal -->
<div class="modal-backdrop" id="qqKeyModal" onclick="if(event.target===this) closeQqKeyModal()">
  <div class="modal-box" style="max-width:520px;">
    <h3>设置 NTQQ 16 位数据库密钥</h3>
    <p>输入从 QQNT 提取的 16 位 ASCII 数据库密钥（保存时会自动用本地 <code>nt_msg.db</code> 进行 SQLCipher 4 HMAC 校验，验证通过后本地缓存）：</p>
    <input type="text" class="input" id="qqManualKeyInput" style="font-family:var(--mono);" placeholder="粘贴 16 位 NTQQ 数据库密钥">
    <div class="modal-footer">
      <button class="btn" onclick="closeQqKeyModal()">取消</button>
      <button class="btn btn-primary" onclick="submitQqKey()">校验并保存</button>
    </div>
  </div>
</div>

<!-- Forwarded Chat Record Modal -->
<div class="modal-backdrop" id="forwardModal" onclick="if(event.target===this) closeForwardModal()">
  <div class="modal-box forward-modal-box">
    <div class="forward-modal-head">
      <h3 id="forwardModalTitle">聊天记录</h3>
      <button class="progress-close" onclick="closeForwardModal()" style="font-size:20px;color:var(--muted);">&times;</button>
    </div>
    <div class="forward-modal-body" id="forwardModalBody"></div>
  </div>
</div>

<!-- Image Lightbox -->
<div class="modal-backdrop" id="lightbox" onclick="this.classList.remove('show')">
  <img class="lightbox-img" id="lightboxImg" src="" alt="预览">
</div>

<div class="toast" id="toast"></div>

<script>
/* ==================== INTERNAL SESSION AUTH & SAFE MEDIA/DOWNLOADS ==================== */
const DESKTOP_SESSION_HEADER = 'X-Desktop-Session-Token';
const DESKTOP_SESSION_TOKEN = (
  (typeof document !== 'undefined' &&
    document.querySelector &&
    document.querySelector('meta[name="chatmcp-session-token"]')?.getAttribute('content')) ||
  ''
).trim();

function _isInternalDesktopPath(rawUrl) {
  if (!rawUrl) return false;
  const s = String(rawUrl).trim();
  if (!s) return false;
  let pathname = '';
  if (s.startsWith('/')) {
    pathname = s.split('?')[0].split('#')[0];
  } else {
    try {
      const base = (typeof window !== 'undefined' && window.location && window.location.origin)
        ? window.location.origin
        : 'http://127.0.0.1';
      const parsed = new URL(s, base);
      if (typeof window !== 'undefined' && window.location && window.location.origin && parsed.origin !== window.location.origin) {
        return false;
      }
      pathname = parsed.pathname || '';
    } catch (_) {
      return false;
    }
  }
  if (pathname === '/api/v1' || pathname.startsWith('/api/v1/')) return false;
  return pathname.startsWith('/api/') || pathname === '/media';
}

(function installDesktopSessionFetch() {
  if (typeof window === 'undefined' || typeof window.fetch !== 'function') return;
  const nativeFetch = window.fetch.bind(window);
  window.fetch = function(input, init) {
    const reqUrl = (typeof input === 'string' || (typeof URL !== 'undefined' && input instanceof URL))
      ? String(input)
      : (input && typeof input === 'object' && 'url' in input ? String(input.url) : '');
    if (!DESKTOP_SESSION_TOKEN || !_isInternalDesktopPath(reqUrl)) {
      return nativeFetch(input, init);
    }
    const nextInit = init ? Object.assign({}, init) : {};
    if (typeof Headers !== 'undefined') {
      const hdrs = new Headers(
        nextInit.headers || (input && typeof input === 'object' && input.headers ? input.headers : undefined)
      );
      if (!hdrs.has(DESKTOP_SESSION_HEADER)) {
        hdrs.set(DESKTOP_SESSION_HEADER, DESKTOP_SESSION_TOKEN);
      }
      nextInit.headers = hdrs;
    } else {
      const hdrs = Object.assign({}, nextInit.headers || {});
      if (!hdrs[DESKTOP_SESSION_HEADER]) {
        hdrs[DESKTOP_SESSION_HEADER] = DESKTOP_SESSION_TOKEN;
      }
      nextInit.headers = hdrs;
    }
    return nativeFetch(input, nextInit);
  };
})();

async function downloadWithSessionToken(url, fallbackName = 'download') {
  try {
    const resp = await fetch(url);
    if (!resp.ok) {
      let errMsg = '下载失败 (HTTP ' + resp.status + ')';
      try {
        const j = await resp.json();
        if (j && (j.error || j.message)) errMsg = j.error || j.message;
      } catch (_) {}
      showToast(errMsg);
      return false;
    }
    const blob = await resp.blob();
    let filename = fallbackName;
    const cd = resp.headers && resp.headers.get ? (resp.headers.get('Content-Disposition') || '') : '';
    const mStar = cd.match(/filename\*\s*=\s*UTF-8''([^;\r\n]+)/i);
    if (mStar && mStar[1]) {
      try { filename = decodeURIComponent(mStar[1].trim()); } catch (_) {}
    } else {
      const mBasic = cd.match(/filename\s*=\s*"?([^";\r\n]+)"?/i);
      if (mBasic && mBasic[1]) filename = mBasic[1].trim();
    }
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = blobUrl;
    a.download = filename || fallbackName;
    a.style.display = 'none';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      a.remove();
      URL.revokeObjectURL(blobUrl);
    }, 1500);
    return true;
  } catch (e) {
    showToast('下载失败：' + (e && e.message ? e.message : String(e)));
    return false;
  }
}

const AUTH_IMG_PLACEHOLDER = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
const authMediaBlobCache = new Map();
const authMediaPending = new Map();

function renderAuthImgTag(url, attrs = '') {
  return `<img src="${AUTH_IMG_PLACEHOLDER}" data-auth-src="${escapeHtml(url)}"${attrs ? ' ' + attrs : ''}>`;
}

function loadAuthImgEl(img) {
  if (!img || !img.dataset || !img.dataset.authSrc) return;
  const url = img.dataset.authSrc;
  if (img.dataset.authLoadedUrl === url) return;
  img.dataset.authLoadedUrl = url;
  if (authMediaBlobCache.has(url)) {
    img.src = authMediaBlobCache.get(url);
    return;
  }
  let p = authMediaPending.get(url);
  if (!p) {
    p = fetch(url)
      .then(r => (r.ok ? r.blob() : null))
      .then(blob => {
        authMediaPending.delete(url);
        if (!blob) return '';
        const blobUrl = URL.createObjectURL(blob);
        if (authMediaBlobCache.size >= 300) {
          const oldestKey = authMediaBlobCache.keys().next().value;
          const oldestUrl = authMediaBlobCache.get(oldestKey);
          authMediaBlobCache.delete(oldestKey);
          try { URL.revokeObjectURL(oldestUrl); } catch (_) {}
        }
        authMediaBlobCache.set(url, blobUrl);
        return blobUrl;
      })
      .catch(() => {
        authMediaPending.delete(url);
        return '';
      });
    authMediaPending.set(url, p);
  }
  p.then(blobUrl => {
    if (blobUrl && img.dataset.authSrc === url) {
      img.src = blobUrl;
    }
  });
}

function hydrateAuthImages(root) {
  if (typeof document === 'undefined') return;
  const scope = root && root.querySelectorAll ? root : document;
  scope.querySelectorAll('img[data-auth-src]').forEach(loadAuthImgEl);
}

(function installAuthImgObserver() {
  if (typeof MutationObserver === 'undefined' || typeof document === 'undefined' || !document.body) return;
  const obs = new MutationObserver((mutations) => {
    for (const mut of mutations) {
      for (const node of mut.addedNodes) {
        if (!node || node.nodeType !== 1) continue;
        if (node.tagName === 'IMG' && node.dataset && node.dataset.authSrc) {
          loadAuthImgEl(node);
        } else if (node.querySelectorAll) {
          node.querySelectorAll('img[data-auth-src]').forEach(loadAuthImgEl);
        }
      }
    }
  });
  obs.observe(document.body, {childList: true, subtree: true});
})();

const AVATAR_PALETTE = [
  '#2558e8', '#0284c7', '#059669', '#7c3aed',
  '#d97706', '#0d9488', '#4f46e5', '#db2777'
];

function hashColor(str) {
  const s = String(str || 'C');
  let h = 0;
  for (let i = 0; i < s.length; i++) h = ((h << 5) - h + s.charCodeAt(i)) | 0;
  return AVATAR_PALETTE[Math.abs(h) % AVATAR_PALETTE.length];
}

function avatarChar(name) {
  const clean = String(name || '').replace(/^[\s📌\[\(【]+/, '').trim();
  return clean ? clean.charAt(0).toUpperCase() : '聊';
}

/* ==================== THEME ==================== */
function applyTheme(theme) {
  const isDark = theme === 'dark';
  document.body.classList.toggle('dark', isDark);
  const icon = document.getElementById('themeIcon');
  if (icon) {
    icon.innerHTML = isDark
      ? '<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>'
      : '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>';
  }
}

function toggleTheme() {
  const next = document.body.classList.contains('dark') ? 'light' : 'dark';
  applyTheme(next);
  try { localStorage.setItem('chatmcp-theme', next); } catch (e) {}
  showToast(next === 'dark' ? t('已切换至深色工作台', 'Switched to Dark Theme') : t('已切换至浅色工作台', 'Switched to Light Theme'));
}

/* ==================== BILINGUAL I18N (ZH / EN) ==================== */
let currentLang = 'zh';
try {
  const savedLang = localStorage.getItem('chatmcp-lang');
  if (savedLang === 'en' || savedLang === 'zh') currentLang = savedLang;
} catch (e) {}

function isEn() {
  return currentLang === 'en';
}

function t(zh, en) {
  return currentLang === 'en' ? en : zh;
}

const I18N_ZH_TO_EN = {
  // Brand & Topbar
  '语脉 ChatSpool': 'ChatSpool',
  '本地只读 · 零上传': 'Local Read-Only · Zero Upload',
  // Sidebar
  '中枢工作台': 'WORKSPACE',
  '总览与聚合检索': 'Overview & Search',
  'AI 接入 (MCP)': 'AI Bridge (MCP)',
  '通信数据源': 'DATA SOURCES',
  '企业微信': 'WeCom',
  '微信 WeChat': 'WeChat',
  'QQ (NTQQ)': 'QQ (NTQQ)',
  '钉钉': 'DingTalk',
  'QQ 邮箱 / IMAP': 'QQ Mail / IMAP',
  '谷歌邮箱 Gmail': 'Gmail',
  '飞书 Lark': 'Feishu / Lark',
  '规划': 'Planned',
  '同步与数据管理': 'Sync & Settings',
  'MCP 服务在线': 'MCP Online',
  'MCP 已停用': 'MCP Paused',
  '配置 →': 'Setup →',
  // Overview
  '语脉数据中枢 · 全平台工作台': 'ChatSpool Hub · Multi-Platform Workbench',
  '本地只读汇聚企业微信、微信、QQ、钉钉与邮箱沟通脉络，通过标准 MCP / REST API 赋能个人 AI 自动总结与检索': 'Read-only local workbench unifying WeCom, WeChat, QQ, DingTalk, and Email with standard MCP / REST APIs for personal AI search & summarization.',
  '检测全部变更': 'Check Changes',
  '接入 AI 客户端': 'Connect AI Client',
  '联合检索': 'Search All',
  '来源筛选：': 'Sources:',
  '全部来源': 'All Sources',
  '微信': 'WeChat',
  'QQ 邮箱': 'QQ Mail',
  '清空结果': 'Clear',
  '已就绪平台': 'Ready Platforms',
  '本地已接入账号': 'Local Accounts',
  '隔离缓存': 'Isolated',
  '全平台定时自动同步': 'Global Auto-Sync',
  '本地 MCP / REST': 'Local MCP / REST',
  '跨平台联合检索': 'Cross-Platform Search',
  '等待检索': 'Ready',
  '按时间倒序合并 · 点击直达原平台': 'Sorted by latest · Click to jump to source',
  '数据源连接状态': 'Data Source Health',
  '管理目录': 'Manage',
  'AI 自动总结快捷指令': 'AI Quick Prompts',
  '点击复制给 AI': 'Click to Copy',
  '粘贴到已接入 ChatSpool 的 WorkBuddy / Orca / Codex / 标准 MCP 客户端即可执行：': 'Paste into WorkBuddy / Orca / Codex / Standard MCP client connected to ChatSpool:',
  '📋 总结今日全平台沟通的关键待办与结论': '📋 Summarize today’s key takeaways & action items across all platforms',
  '🔍 跨平台按议题追踪时间线、负责人与风险点': '🔍 Track topic timeline, owners, and risks across all chats & emails',
  '📝 自动汇总本周跨平台工作沟通，生成周报草稿': '📝 Compile this week’s cross-platform discussions into a Markdown report',
  '复制': 'Copy',
  // AI Integration Center
  'AI 接入中心 · MCP Streamable HTTP & REST API': 'AI Bridge · MCP Streamable HTTP & REST API',
  '同时提供标准 MCP Streamable HTTP 与 OpenAPI REST 接口，供 WorkBuddy、Orca、Codex 及标准 MCP 客户端自动检索与总结': 'Exposes standard MCP Streamable HTTP and OpenAPI REST endpoints for WorkBuddy, Orca, Codex, and Standard MCP clients.',
  '服务已开启': 'Service Running',
  '服务已停用': 'Service Stopped',
  '停用服务': 'Disable',
  '启用服务': 'Enable',
  '自检连通性': 'Self-Test',
  '1. 本地服务端点与安全令牌': '1. Local Endpoints & Security Token',
  '重置 Token': 'Regenerate',
  'MCP 端点': 'MCP Endpoint',
  'HTTP REST 基址': 'REST Base URL',
  '显示': 'Show',
  '隐藏': 'Hide',
  '2. 一键复制客户端配置': '2. Client Config Snippets',
  '复制当前配置': 'Copy Snippet',
  '标准 MCP': 'Standard MCP',
  '复制 HTTP 示例': 'Copy HTTP Example',
  '3. 已开放的 AI 工具清单 ': '3. Exposed AI Tools ',
  '全部': 'All',
  '跨平台': 'Cross-Platform',
  '企微': 'WeCom',
  // Settings / Desktop Shell
  '桌面托盘、开机自启与数据管理': 'Desktop Tray, Auto-Start & Data Management',
  '统一管理窗口托盘行为、Windows 开机自动启动、本地只读定时同步策略与各平台数据目录': 'Manage system tray behavior, Windows startup, read-only scheduled sync, and isolated per-platform storage directories.',
  '打开导出目录': 'Open Exports Folder',
  '打开本地数据目录': 'Open Data Folder',
  '系统托盘与开机自启': 'System Tray & Auto-Start',
  'Windows 开机自动启动': 'Start Automatically with Windows',
  '登录系统时自动启动 ChatSpool（写入当前用户启动项 HKCU\\...\\Run，无需管理员权限）': 'Launch ChatSpool on Windows sign-in (writes HKCU\\...\\Run, no admin privileges required).',
  '开机自启时静默最小化到托盘': 'Start Minimized to Tray on Auto-Start',
  '开机后在后台静默运行本地 MCP 与定时同步服务，不主动弹出主窗口': 'Run local MCP bridge and scheduled sync silently in the background without popping up the window.',
  '启用系统托盘图标': 'Enable System Tray Icon',
  '在任务栏右下角托盘区常驻图标，单击恢复主窗口、右键快捷切换自启或退出': 'Keep an icon in the Windows notification area to restore the window or toggle settings quickly.',
  '点击关闭按钮（×）时最小化到托盘': 'Minimize to Tray on Close (×)',
  '关闭窗口时不中止本地 MCP AI 桥接服务，需完全退出请右键托盘图标选择「退出 ChatSpool」': 'Keep the local MCP server alive when closing the window; right-click the tray icon to quit completely.',
  '保存桌面设置': 'Save Desktop Settings',
  '立即最小化到托盘': 'Minimize to Tray Now',
  '完全退出程序': 'Quit ChatSpool',
  '开启后会自动检查所有已解密平台（企微、微信、QQ、钉钉）有没有新聊天记录；没有新消息会自动跳过，全程只在本地静默更新，不影响聊天软件正常使用。': 'Automatically checks all decrypted platforms (WeCom, WeChat, QQ, DingTalk) for new messages. Skips unchanged apps and updates quietly on your computer without disturbing your chat clients.',
  '启用定时同步': 'Enable Auto-Sync',
  '检测频率': 'Interval',
  '每 5 分钟': 'Every 5 min',
  '每 15 分钟': 'Every 15 min',
  '每 30 分钟': 'Every 30 min',
  '每 60 分钟': 'Every 60 min',
  '开始时间': 'Start Hour',
  '结束时间': 'End Hour',
  '保存设置': 'Save Settings',
  '立即检测变更': 'Check Now',
  '数据安全与隐私保障': 'Privacy & Data Safety',
  '纯本地 · 不上传': '100% Local · No Upload',
  '聊天记录只留在你自己的电脑里': 'Your chats stay strictly on your PC',
  '所有消息和邮件都在本机整理，绝不上传到任何云端或第三方服务器，断网也能正常查看。': 'Everything is processed locally on your machine—never uploaded to any cloud or third-party server, and works offline.',
  '只读取、不修改，不影响聊天软件': 'Read-only—never touches your chat apps',
  '软件只会安全读取聊天记录的副本，不会改动企微、微信、QQ、钉钉或邮箱里的原始文件。': 'ChatSpool only reads a safe copy and never modifies original files in WeCom, WeChat, QQ, DingTalk, or your email.',
  '软件和个人数据分开存放': 'App files and personal data stay separate',
  '聊天缓存、账号配置和导出文件都单独保存在个人目录；直接分享软件给别人不会泄露任何隐私，升级也不丢数据。': 'Caches, settings, and exports live in your personal folder, so sharing the app never leaks data and upgrades keep everything safe.',
  'AI 助手仅在本机授权后可用': 'AI access only with your local permission',
  '只有你在本机手动把连接码填进 WorkBuddy、Orca、Codex 等 AI 工具后，AI 才能帮你搜索和总结，外部网络无法访问。': 'AI tools such as WorkBuddy, Orca, or Codex can only search your chats after you paste your local token—unreachable from the internet.',
  '个人数据位置：': 'Personal Data Folder: ',
  '导出文件位置：': 'Exports Folder: ',
  '本机企业微信账号': 'Local WeCom Accounts',
  '重新探测目录': 'Rescan',
  '补全全部企业名称': 'Resolve Corp Names',
  '+ 添加自定义目录': '+ Add Folder',
  '本机微信账号（3.x / 4.x）': 'Local WeChat Accounts (3.x / 4.x)',
  '重新探测微信目录': 'Rescan WeChat',
  '+ 添加微信目录': '+ Add WeChat Folder',
  '本机 QQ 账号（NTQQ）': 'Local QQ Accounts (NTQQ)',
  '重新探测 QQ 目录': 'Rescan QQ',
  '+ 添加 QQ 目录': '+ Add QQ Folder',
  '本机钉钉账号（V2 / V3）': 'Local DingTalk Accounts (V2 / V3)',
  '重新探测钉钉目录': 'Rescan DingTalk',
  '+ 添加钉钉目录': '+ Add DingTalk Folder',
  'QQ 邮箱账号管理': 'QQ Mail Accounts',
  '+ 添加 QQ 邮箱': '+ Add QQ Mail',
  '谷歌邮箱 Gmail 账号管理': 'Gmail Accounts',
  '+ 添加 Gmail': '+ Add Gmail',
  // Platform common toolbars & filters
  '+ 目录': '+ Folder',
  '重扫密钥': 'Rescan Key',
  '解密 / 刷新': 'Decrypt / Refresh',
  '密钥设置': 'Key Setup',
  '提取密钥': 'Extract Key',
  '批量导出': 'Batch Export',
  '解密数据库': 'Decrypt DB',
  '一键解密': 'Decrypt',
  '单聊': 'Direct',
  '群聊': 'Groups',
  '全部会话': 'All Chats',
  '导出当前会话': 'Export Chat',
  '导出 CSV': 'Export CSV',
  '导出 ZIP': 'Export ZIP',
  '导出目录': 'Exports',
  '数据目录': 'Data Dir',
  '统计报告': 'Analytics',
  '刷新': 'Refresh',
  '搜索': 'Search',
  '退出登录': 'Sign Out',
  '添加账号': 'Add Account',
  '只读': 'Read-Only',
  '浏览': 'Open',
  '去解密': 'Decrypt',
  '去配置': 'Setup',
  '去登录': 'Sign In',
  '已解密': 'Decrypted',
  '待解密': 'Locked',
  '未连接': 'Disconnected',
  '就绪可用': 'Ready',
  '待配置': 'Setup Needed',
  '取消': 'Cancel',
  '保存': 'Save',
  '确认': 'Confirm',
  '关闭': 'Close',
};

const I18N_PH_ZH_TO_EN = {
  '输入项目名、人名或议题，同时检索企业微信、微信、QQ、钉钉与邮箱...': 'Search projects, people, or topics across WeCom, WeChat, QQ, DingTalk & Email...',
  '搜索会话名称...': 'Search chats...',
  '搜索好友备注、昵称、群名或 QQ 号...': 'Search contacts, groups, or QQ ID...',
  '搜索微信好友、群聊或微信号...': 'Search WeChat contacts or groups...',
  '搜索钉钉会话或联系人...': 'Search DingTalk chats...',
  '搜索消息内容...': 'Search messages...',
  '搜索邮件主题、发件人或正文...': 'Search email subject, sender, or body...',
};

function translateDomTree(root, toEn) {
  if (!root) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
  let node;
  while ((node = walker.nextNode())) {
    const parent = node.parentElement;
    if (!parent) continue;
    const tag = parent.tagName;
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'PRE' || tag === 'CODE') continue;
    const raw = node.nodeValue;
    if (!raw || !raw.trim()) continue;
    const trimmed = raw.trim();
    if (toEn) {
      if (Object.prototype.hasOwnProperty.call(I18N_ZH_TO_EN, trimmed)) {
        if (parent.dataset && !parent.dataset.i18nTextOrig && parent.childNodes.length === 1) {
          parent.dataset.i18nTextOrig = raw;
        }
        node._origZh = node._origZh || raw;
        node.nodeValue = raw.replace(trimmed, I18N_ZH_TO_EN[trimmed]);
      }
    } else if (node._origZh !== undefined) {
      node.nodeValue = node._origZh;
    } else if (parent.dataset && parent.dataset.i18nTextOrig && parent.childNodes.length === 1) {
      node.nodeValue = parent.dataset.i18nTextOrig;
    }
  }
  root.querySelectorAll('input[placeholder], textarea[placeholder]').forEach(el => {
    if (toEn) {
      const ph = el.getAttribute('placeholder') || '';
      if (Object.prototype.hasOwnProperty.call(I18N_PH_ZH_TO_EN, ph)) {
        if (!el.dataset.i18nPhOrig) el.dataset.i18nPhOrig = ph;
        el.setAttribute('placeholder', I18N_PH_ZH_TO_EN[ph]);
      }
    } else if (el.dataset.i18nPhOrig) {
      el.setAttribute('placeholder', el.dataset.i18nPhOrig);
    }
  });
}

function applyLang(lang, silent) {
  currentLang = lang === 'en' ? 'en' : 'zh';
  const en = currentLang === 'en';
  document.documentElement.lang = en ? 'en' : 'zh-CN';
  document.title = en ? 'ChatSpool · Multi-Platform Local Workbench' : 'ChatSpool · 语脉工作台';

  const brand = document.getElementById('brandName');
  if (brand) brand.textContent = en ? 'ChatSpool' : '语脉 ChatSpool';

  const langBtn = document.getElementById('langToggleBtn');
  if (langBtn) {
    langBtn.textContent = en ? '中文' : 'EN';
    langBtn.title = en ? 'Switch to Chinese (切换到中文)' : 'Switch to English (切换为英文)';
  }

  const minBtn = document.getElementById('winBtnMin');
  if (minBtn) minBtn.title = en ? 'Minimize' : '最小化到任务栏';
  const maxBtn = document.getElementById('winBtnMax');
  if (maxBtn) maxBtn.title = en ? 'Maximize / Restore' : '最大化 / 还原';
  const themeBtn = document.getElementById('themeToggleBtn');
  if (themeBtn) themeBtn.title = en ? 'Toggle Light / Dark Theme' : '切换浅色 / 深色主题';

  translateDomTree(document.body, en);

  if (typeof renderAppSettings === 'function') renderAppSettings(state.desktopShell);
  if (typeof renderSyncState === 'function' && state.syncData) renderSyncState(state.syncData);
  if (typeof renderAiView === 'function' && document.getElementById('aiStatusPill')) renderAiView();
  if (typeof updateSidebarAndOverviewIndicators === 'function') updateSidebarAndOverviewIndicators();

  if (!silent) {
    showToast(en ? 'Switched to English' : '已切换为简体中文');
  }
}

function toggleLang() {
  const next = currentLang === 'en' ? 'zh' : 'en';
  try { localStorage.setItem('chatmcp-lang', next); } catch (e) {}
  applyLang(next, false);
}

(function initSavedTheme() {
  try {
    const saved = localStorage.getItem('chatmcp-theme');
    if (saved === 'dark') applyTheme('dark');
  } catch (e) {}
})();

/* ==================== CORE STATE ==================== */
let state = {
  accounts: [],
  activeUid: null,
  wxworkRunning: false,
  hasNativeDialogs: false,
  dataDir: '',
  exportsDir: '',
  platforms: [],
  sessions: [],
  wecomTypeFilter: '',
  currentSession: null,
  currentSessionName: '',
  currentSessionType: '',
  currentOffset: 0,
  taskPolling: null,
  didAutoResolve: false,
  isDecrypting: false,
  syncData: null,
  desktopShell: {
    is_desktop: false,
    frameless: false,
    is_maximized: false,
    tray_enabled: true,
    close_to_tray: true,
    autostart_enabled: false,
    start_minimized_on_autostart: true,
    autostart_supported: false,
    autostart_command: '',
  },
};

/* ==================== FRAMELESS WINDOW, TRAY & AUTOSTART ==================== */
window.__onWindowMaxState = function(maximized) {
  state.desktopShell.is_maximized = !!maximized;
  document.body.classList.toggle('is-maximized', !!maximized);
};

function initFramelessTitlebar() {
  const bar = document.getElementById('appTitlebar');
  if (!bar) return;
  bar.addEventListener('mousedown', (e) => {
    if (e.button !== 0 || !state.desktopShell.is_desktop) return;
    if (e.target.closest('button, input, select, textarea, a, .brand-mini, .cmd-trigger, .win-controls')) {
      return;
    }
    if (window.pywebview && window.pywebview.api && window.pywebview.api.start_drag) {
      e.preventDefault();
      window.pywebview.api.start_drag();
    }
  });
  bar.addEventListener('dblclick', (e) => {
    if (!state.desktopShell.is_desktop) return;
    if (e.target.closest('button, input, select, textarea, a, .brand-mini, .cmd-trigger, .win-controls')) {
      return;
    }
    windowAction('toggle_maximize');
  });
}

function startWindowResize(edge) {
  if (!state.desktopShell.is_desktop || state.desktopShell.is_maximized) return;
  if (window.pywebview && window.pywebview.api && window.pywebview.api.start_resize) {
    window.pywebview.api.start_resize(edge);
  }
}

async function windowAction(action) {
  if (!state.desktopShell.is_desktop) {
    showToast('当前为浏览器预览模式，仅桌面端窗口支持此操作');
    return;
  }
  const api = window.pywebview && window.pywebview.api;
  try {
    if (api && typeof api[action] === 'function') {
      const res = await api[action]();
      if (action === 'toggle_maximize' && res && typeof res.maximized === 'boolean') {
        window.__onWindowMaxState(res.maximized);
      }
      return;
    }
    const resp = await fetch('/api/window/action', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({action}),
    });
    const data = await resp.json();
    if (action === 'toggle_maximize' && typeof data.maximized === 'boolean') {
      window.__onWindowMaxState(data.maximized);
    }
  } catch (e) {
    console.error('windowAction failed:', action, e);
  }
}

function renderAppSettings(data) {
  if (!data) return;
  state.desktopShell = Object.assign({}, state.desktopShell, data);
  const isDesktop = !!state.desktopShell.is_desktop;
  document.body.classList.toggle('is-desktop', isDesktop);
  document.body.classList.toggle('is-maximized', !!state.desktopShell.is_maximized);

  const closeBtn = document.getElementById('winBtnClose');
  if (closeBtn) {
    const toTray = !!(state.desktopShell.close_to_tray && state.desktopShell.tray_enabled);
    closeBtn.title = toTray ? t('最小化到系统托盘', 'Minimize to System Tray') : t('退出 ChatSpool', 'Quit ChatSpool');
  }

  const autoEl = document.getElementById('appAutostartEnabled');
  const minEl = document.getElementById('appStartMinimized');
  const trayEl = document.getElementById('appTrayEnabled');
  const closeTrayEl = document.getElementById('appCloseToTray');
  if (autoEl) {
    autoEl.checked = !!state.desktopShell.autostart_enabled;
    autoEl.disabled = !state.desktopShell.autostart_supported;
  }
  if (minEl) minEl.checked = !!state.desktopShell.start_minimized_on_autostart;
  if (trayEl) trayEl.checked = !!state.desktopShell.tray_enabled;
  if (closeTrayEl) closeTrayEl.checked = !!state.desktopShell.close_to_tray;

  const hideBtn = document.getElementById('hideToTrayBtn');
  const quitBtn = document.getElementById('quitAppBtn');
  if (hideBtn) hideBtn.disabled = !isDesktop;
  if (quitBtn) quitBtn.disabled = !isDesktop;

  const pill = document.getElementById('appShellStatusPill');
  const pillText = document.getElementById('appShellStatusPillText');
  if (pill && pillText) {
    const parts = [];
    parts.push(state.desktopShell.tray_enabled ? t('托盘已开启', 'Tray On') : t('托盘已关闭', 'Tray Off'));
    parts.push(state.desktopShell.autostart_enabled ? t('开机自启已开启', 'Auto-Start On') : t('未开启自启', 'Auto-Start Off'));
    pillText.textContent = parts.join(' · ');
    pill.className = 'pill ' + (state.desktopShell.autostart_enabled || state.desktopShell.tray_enabled ? 'online' : 'warn');
  }

  const detail = document.getElementById('appShellStatusDetail');
  if (detail) {
    const modeText = isDesktop
      ? t('无边框原生桌面窗口（支持拖拽、八向缩放与系统托盘）', 'Frameless native desktop window (drag, 8-edge resize & system tray)')
      : t('浏览器模式（开机自启仍可配置，托盘与窗口控制仅在桌面客户端生效）', 'Browser preview mode (window chrome & tray controls apply in desktop app)');
    const cmdLine = state.desktopShell.autostart_enabled && state.desktopShell.autostart_command
      ? `<div><strong>${t('启动项命令：', 'Startup Command: ')}</strong><code>${escapeHtml(state.desktopShell.autostart_command)}</code></div>`
      : `<div><strong>${t('开机自启：', 'Auto-Start: ')}</strong>${t('当前未写入 Windows 启动项；开启后将在登录系统时自动拉起本程序。', 'Not registered in Windows Startup yet; enable to launch automatically on sign-in.')}</div>`;
    detail.innerHTML = `<div><strong>${t('运行模式：', 'Mode: ')}</strong>${escapeHtml(modeText)}</div>${cmdLine}`;
  }
}

async function loadAppSettings() {
  try {
    const resp = await fetch('/api/app/settings');
    const data = await resp.json();
    if (data && data.success) renderAppSettings(data);
  } catch (e) {
    console.error(e);
  }
}

async function saveAppSettings() {
  const btn = document.getElementById('saveAppSettingsBtn');
  if (btn) { btn.disabled = true; btn.textContent = '保存中...'; }
  try {
    const payload = {
      autostart_enabled: document.getElementById('appAutostartEnabled').checked,
      start_minimized_on_autostart: document.getElementById('appStartMinimized').checked,
      tray_enabled: document.getElementById('appTrayEnabled').checked,
      close_to_tray: document.getElementById('appCloseToTray').checked,
    };
    const resp = await fetch('/api/app/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (data.success) {
      renderAppSettings(data);
      showToast('桌面托盘与开机自启设置已保存');
    } else {
      if (data.tray_enabled !== undefined) renderAppSettings(data);
      showToast(data.error || '保存失败');
    }
  } catch (e) {
    showToast('保存设置失败');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '保存桌面设置'; }
  }
}

initFramelessTitlebar();

let omniState = {
  keyword: '',
  sourceFilter: 'all',
  items: [],
  warnings: [],
  loading: false,
  hasSearched: false,
};

let sessionTimer = null;
let msgSearchTimer = null;

function escapeHtml(s) {
  const d = document.createElement('div');
  d.textContent = s == null ? '' : String(s);
  return d.innerHTML;
}

function escapeRegExp(s) {
  return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function highlightHtml(text, kw) {
  const safe = escapeHtml(text || '');
  const q = (kw || '').trim();
  if (!q) return safe;
  try {
    const re = new RegExp(escapeRegExp(escapeHtml(q)), 'gi');
    return safe.replace(re, m => '<mark>' + m + '</mark>');
  } catch (e) {
    return safe;
  }
}

function showToast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove('show'), 3200);
}

function switchView(name) {
  document.querySelectorAll('.nav-btn[data-view]').forEach(b => b.classList.toggle('active', b.dataset.view === name));
  document.querySelectorAll('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + name));
  if (name === 'overview') {
    updateOverviewDashboard();
  }
  if (name === 'settings') {
    renderSettingsAccounts();
    renderSettingsWxAccounts();
    renderSettingsQqAccounts();
    renderSettingsDtAccounts();
    renderSettingsMailAccounts();
    renderSettingsGmailAccounts();
    loadAppSettings();
    loadSyncConfig();
  }
  if (name === 'wechat') {
    if (!wxState.loadedOnce) loadWxStatus();
  }
  if (name === 'qq') {
    if (!qqState.loadedOnce) loadQqStatus();
  }
  if (name === 'dingtalk') {
    if (!dtState.loadedOnce) loadDtStatus();
  }
  if (name === 'mail') {
    if (!mailState.loadedOnce) {
      loadMailStatus(true);
    } else if (mailState.accounts.length > 0 && !mailState.dataLoaded && !mailState.loading) {
      refreshMailView();
    }
  }
  if (name === 'gmail') {
    if (!gmailState.loadedOnce) {
      loadGmailStatus(true);
    } else if (gmailState.accounts.length > 0 && !gmailState.dataLoaded && !gmailState.loading) {
      refreshGmailView();
    }
  }
  if (name === 'ai') {
    loadAiStatus();
  }
}

function focusOmniSearch() {
  switchView('overview');
  const inp = document.getElementById('omniSearchInput');
  if (inp) {
    inp.focus();
    inp.select();
  }
}

document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    focusOmniSearch();
  }
});

function formatTime(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  const now = new Date();
  const hhmm = d.toLocaleTimeString('zh-CN', {hour: '2-digit', minute: '2-digit'});
  if (d.toDateString() === now.toDateString()) return hhmm;
  return d.toLocaleDateString('zh-CN', {year: 'numeric', month: '2-digit', day: '2-digit'}) + ' ' + hhmm;
}

function typeLabel(t) {
  return {group:'群聊', single:'单聊', private:'单聊', wechat_contact:'微信', app:'应用', system:'系统', other:'其他'}[t] || t || '会话';
}

function activeAccount() {
  return state.accounts.find(a => a.uid === state.activeUid) || null;
}

function updateWxworkStatus(running) {
  state.wxworkRunning = running;
  const pill = document.getElementById('wxworkStatus');
  const txt = document.getElementById('wxworkStatusText');
  pill.classList.toggle('online', !!running);
  txt.textContent = running ? '企微运行中 · WAL' : '企微未运行';
  updateSidebarAndOverviewIndicators();
}

/* ==================== OVERVIEW & OMNI-SEARCH ==================== */
function updateSidebarAndOverviewIndicators() {
  const wcAcc = activeAccount();
  const wcReady = !!(wcAcc && wcAcc.has_decrypted);
  const dotWc = document.getElementById('navDotWecom');
  if (dotWc) {
    dotWc.className = 'status-dot' + (wcReady ? ' live' : (state.accounts.length ? ' warn' : ''));
    dotWc.title = wcReady ? '已解密可用' : (state.accounts.length ? '已检测到账号，尚未解密' : '未检测到账号');
  }

  const wxAcc = wxActiveAccount();
  const wxReady = !!(wxAcc && wxAcc.has_decrypted);
  const dotWx = document.getElementById('navDotWechat');
  if (dotWx) {
    dotWx.className = 'status-dot' + (wxReady ? ' live' : (wxState.accounts.length ? ' warn' : ''));
    dotWx.title = wxReady ? '已解密可用' : (wxState.accounts.length ? '已检测到微信目录，尚未解密' : '未检测到微信目录');
  }

  const qqAcc = qqActiveAccount();
  const qqReady = !!(qqAcc && qqAcc.has_decrypted);
  const dotQq = document.getElementById('navDotQq');
  if (dotQq) {
    dotQq.className = 'status-dot' + (qqReady ? ' live' : (qqState.accounts.length ? ' warn' : ''));
    dotQq.title = qqReady ? '已解密可用' : (qqState.accounts.length ? '已检测到 NTQQ 目录，尚未解密' : '未检测到 QQ 目录');
  }

  const dtAcc = dtActiveAccount();
  const dtReady = !!(dtAcc && dtAcc.has_decrypted);
  const dotDt = document.getElementById('navDotDingtalk');
  if (dotDt) {
    dotDt.className = 'status-dot' + (dtReady ? ' live' : (dtState.accounts.length ? ' warn' : ''));
    dotDt.title = dtReady ? '已解密可用' : (dtState.accounts.length ? '已检测到目录，尚未解密' : '未检测到钉钉目录');
  }

  const mlReady = mailState.accounts.length > 0;
  const dotMl = document.getElementById('navDotMail');
  if (dotMl) {
    dotMl.className = 'status-dot' + (mlReady ? ' live' : '');
    dotMl.title = mlReady ? 'IMAP 已连接' : '未连接邮箱';
  }

  const gmReady = gmailState.accounts.length > 0;
  const dotGm = document.getElementById('navDotGmail');
  if (dotGm) {
    dotGm.className = 'status-dot' + (gmReady ? ' live' : '');
    dotGm.title = gmReady ? 'Gmail 已连接' : '未连接 Gmail';
  }

  if (state.platforms && state.platforms.length) {
    const avail = state.platforms.filter(p => p.status === 'available').length;
    const ratioEl = document.getElementById('navPlatformRatio');
    if (ratioEl) ratioEl.textContent = `${avail}/${state.platforms.length}`;
  }

  const mcpDot = document.getElementById('navMcpDot');
  const mcpText = document.getElementById('navMcpStatusText');
  const mcpAddr = document.getElementById('navMcpAddr');
  const mcpToolsMeta = document.getElementById('navMcpToolsMeta');
  const toolBadge = document.getElementById('navAiToolBadge');
  if (mcpDot) mcpDot.className = 'status-dot' + (aiState.enabled ? ' live' : '');
  if (mcpText) mcpText.textContent = aiState.enabled ? t('MCP 服务在线', 'MCP Online') : t('MCP 服务已停用', 'MCP Paused');
  if (mcpAddr && aiState.mcpUrl) mcpAddr.textContent = aiState.mcpUrl.replace(/^https?:\/\//, '');
  if (mcpToolsMeta) mcpToolsMeta.textContent = isEn() ? `${aiState.tools.length || 23} Tools` : `${aiState.tools.length || 23} 工具`;
  if (toolBadge) toolBadge.textContent = String(aiState.tools.length || 23);

  updateOverviewDashboard();
}

function updateOverviewDashboard() {
  const wcAcc = activeAccount();
  const wcReady = !!(wcAcc && wcAcc.has_decrypted);
  const wxAcc = wxActiveAccount();
  const wxReady = !!(wxAcc && wxAcc.has_decrypted);
  const qqAcc = qqActiveAccount();
  const qqReady = !!(qqAcc && qqAcc.has_decrypted);
  const dtAcc = dtActiveAccount();
  const dtReady = !!(dtAcc && dtAcc.has_decrypted);
  const mlReady = mailState.accounts.length > 0;
  const gmReady = gmailState.accounts.length > 0;

  const readyCount = (wcReady ? 1 : 0) + (wxReady ? 1 : 0) + (qqReady ? 1 : 0) + (dtReady ? 1 : 0) + (mlReady ? 1 : 0) + (gmReady ? 1 : 0);
  const totalPlatforms = (state.platforms && state.platforms.length) || 7;

  const kpiReadyVal = document.getElementById('kpiReadyVal');
  const kpiReadyBadge = document.getElementById('kpiReadyBadge');
  const kpiReadySub = document.getElementById('kpiReadySub');
  if (kpiReadyVal) {
    kpiReadyVal.innerHTML = `${readyCount} <span style="font-size:12px;font-weight:500;color:var(--subtle);">/ ${totalPlatforms} ${t('架构平台', 'Platforms')}</span>`;
    kpiReadyBadge.className = 'pill ' + (readyCount > 0 ? 'online' : 'amber');
    kpiReadyBadge.textContent = readyCount > 0 ? t('就绪可用', 'Ready') : t('待配置', 'Setup');
    const names = [];
    if (wcReady) names.push(t('企微', 'WeCom'));
    if (wxReady) names.push(t('微信', 'WeChat'));
    if (qqReady) names.push('QQ');
    if (dtReady) names.push(t('钉钉', 'DingTalk'));
    if (mlReady) names.push(t('QQ邮箱', 'QQ Mail'));
    if (gmReady) names.push('Gmail');
    kpiReadySub.textContent = names.length ? (t('已接入：', 'Connected: ') + names.join(' · ')) : t('请在左侧解密或连接数据源', 'Decrypt or connect a data source on the left');
  }

  const kpiDataVal = document.getElementById('kpiDataVal');
  const kpiDataSub = document.getElementById('kpiDataSub');
  if (kpiDataVal) {
    const accTotal = state.accounts.length + wxState.accounts.length + qqState.accounts.length + dtState.accounts.length + mailState.accounts.length + gmailState.accounts.length;
    kpiDataVal.textContent = isEn() ? `${accTotal} Accounts` : `${accTotal} 账号`;
    kpiDataSub.textContent = isEn()
      ? `WeCom ${state.sessions.length} · WeChat ${wxState.sessionsCount} · QQ ${qqState.sessionsCount} · DingTalk ${dtState.conversationsCount} chats`
      : `企微 ${state.sessions.length} · 微信 ${wxState.sessionsCount} · QQ ${qqState.sessionsCount} · 钉钉 ${dtState.conversationsCount} 会话`;
  }

  const kpiSyncVal = document.getElementById('kpiSyncVal');
  const kpiSyncBadge = document.getElementById('kpiSyncBadge');
  const kpiSyncSub = document.getElementById('kpiSyncSub');
  if (kpiSyncVal && state.syncData) {
    const cfg = state.syncData.config || {};
    const st = state.syncData.status || {};
    kpiSyncBadge.textContent = cfg.enabled
      ? (isEn() ? `Every ${cfg.interval_minutes || 60}m` : `每 ${cfg.interval_minutes || 60} 分钟`)
      : t('已停用', 'Off');
    kpiSyncBadge.className = 'pill ' + (cfg.enabled ? 'blue' : '');
    kpiSyncVal.textContent = st.last_sync_at
      ? formatTime(st.last_sync_at).split(' ').pop()
      : (st.last_check_at ? formatTime(st.last_check_at).split(' ').pop() : t('待检测', 'Pending'));
    const winStr = `${String(cfg.start_hour ?? 8).padStart(2, '0')}:00–${String(cfg.end_hour ?? 22).padStart(2, '0')}:00`;
    kpiSyncSub.textContent = isEn()
      ? `Window ${winStr} · Auto-skip when unchanged`
      : `生效 ${winStr} · ${st.last_result || '无变更自动跳过'}`;
  }

  const kpiMcpVal = document.getElementById('kpiMcpVal');
  const kpiMcpBadge = document.getElementById('kpiMcpBadge');
  const kpiMcpSub = document.getElementById('kpiMcpSub');
  if (kpiMcpVal) {
    const portMatch = (aiState.mcpUrl || '').match(/:(\d+)/);
    kpiMcpVal.textContent = portMatch ? (':' + portMatch[1]) : ':18765';
    kpiMcpBadge.textContent = aiState.enabled
      ? (isEn() ? `${aiState.tools.length || 23} Tools` : `${aiState.tools.length || 23} 工具`)
      : t('已停用', 'Off');
    kpiMcpSub.textContent = aiState.enabled
      ? t('127.0.0.1 在线 · Bearer 鉴权', '127.0.0.1 Online · Bearer Auth')
      : t('本地 AI 服务已暂停', 'Local AI service paused');
  }

  const platEl = document.getElementById('overviewPlatformList');
  if (platEl) {
    const wcDesc = wcAcc ? `${wcAcc.display_name} · ${wcReady ? (isEn() ? state.sessions.length + ' chats decrypted' : '已解密 ' + state.sessions.length + ' 会话') : t('尚未解密', 'Not decrypted')}` : t('未检测到本地企业微信数据目录', 'No local WeCom data found');
    const wxDesc = wxAcc ? `${wxAcc.display_name} · ${wxReady ? (isEn() ? wxState.sessionsCount + ' chats decrypted' : '已解密 ' + wxState.sessionsCount + ' 会话') : t('尚未解密', 'Not decrypted')}` : t('未检测到本地微信 3.x/4.x 目录', 'No local WeChat 3.x/4.x data found');
    const qqDesc = qqAcc ? `${qqAcc.display_name} · ${qqReady ? (isEn() ? qqState.sessionsCount + ' chats decrypted' : '已解密 ' + qqState.sessionsCount + ' 会话') : (qqAcc.has_key ? t('密钥就绪', 'Key ready') : t('待配密钥', 'Key needed'))}` : t('未检测到本地 NTQQ 目录', 'No local NTQQ data found');
    const dtDesc = dtAcc ? `${dtAcc.display_name} · ${dtReady ? ('V' + dtAcc.version + (isEn() ? ' decrypted' : ' 已解密')) : t('尚未解密', 'Not decrypted')}` : t('未检测到本地钉钉数据目录', 'No local DingTalk data found');
    const mlAcc = mailState.accounts.find(a => a.id === mailState.activeId) || mailState.accounts[0];
    const mlDesc = mlAcc ? `${mlAcc.email} · ${t('DPAPI 本地加密凭据 · 只读', 'DPAPI encrypted · Read-only')}` : t('尚未连接 QQ 邮箱 / IMAP 账号', 'No QQ Mail / IMAP account connected');
    const gmAcc = gmailState.accounts.find(a => a.id === gmailState.activeId) || gmailState.accounts[0];
    const gmModeTag = gmAcc ? (gmAcc.auth_mode === 'oauth' ? 'OAuth API' : 'IMAP SSL') : '';
    const gmDesc = gmAcc ? `${gmAcc.email} · ${gmModeTag} · ${t('DPAPI 加密 · 只读', 'DPAPI encrypted · Read-only')}` : t('尚未连接谷歌邮箱（支持应用专用密码 / OAuth 2.0）', 'No Gmail account connected (App Password / OAuth 2.0)');

    platEl.innerHTML = `
      <div class="plat-row">
        <div class="plat-ico" style="background:linear-gradient(135deg,#2b7cff,#155ee5);">${t('企', 'W')}</div>
        <div class="plat-info">
          <div class="plat-name">${t('企业微信', 'WeCom')} ${wcReady ? `<span class="pill online">${t('WAL 就绪', 'WAL Ready')}</span>` : `<span class="pill amber">${t('待解密', 'Locked')}</span>`}</div>
          <div class="plat-meta">${escapeHtml(wcDesc)}</div>
        </div>
        <button class="btn btn-sm" onclick="switchView('wecom')">${wcReady ? t('浏览', 'Open') : t('去解密', 'Decrypt')}</button>
      </div>
      <div class="plat-row">
        <div class="plat-ico" style="background:linear-gradient(135deg,#10b981,#059669);">${t('微', 'C')}</div>
        <div class="plat-info">
          <div class="plat-name">${t('微信 WeChat', 'WeChat')} ${wxReady ? `<span class="pill online">${t('已解密', 'Decrypted')}</span>` : `<span class="pill amber">${t('待解密', 'Locked')}</span>`}</div>
          <div class="plat-meta">${escapeHtml(wxDesc)}</div>
        </div>
        <button class="btn btn-sm" onclick="switchView('wechat')">${wxReady ? t('浏览', 'Open') : t('去配置', 'Setup')}</button>
      </div>
      <div class="plat-row">
        <div class="plat-ico" style="background:linear-gradient(135deg,#3b82f6,#1d4ed8);">Q</div>
        <div class="plat-info">
          <div class="plat-name">QQ (NTQQ) ${qqReady ? `<span class="pill online">${t('已解密', 'Decrypted')}</span>` : `<span class="pill amber">${t('待解密', 'Locked')}</span>`}</div>
          <div class="plat-meta">${escapeHtml(qqDesc)}</div>
        </div>
        <button class="btn btn-sm" onclick="switchView('qq')">${qqReady ? t('浏览', 'Open') : t('去配置', 'Setup')}</button>
      </div>
      <div class="plat-row">
        <div class="plat-ico" style="background:linear-gradient(135deg,#0095ff,#0066e6);">${t('钉', 'D')}</div>
        <div class="plat-info">
          <div class="plat-name">${t('钉钉', 'DingTalk')} ${dtReady ? `<span class="pill online">${t('已解密', 'Decrypted')}</span>` : `<span class="pill amber">${t('待解密', 'Locked')}</span>`}</div>
          <div class="plat-meta">${escapeHtml(dtDesc)}</div>
        </div>
        <button class="btn btn-sm" onclick="switchView('dingtalk')">${dtReady ? t('浏览', 'Open') : t('去配置', 'Setup')}</button>
      </div>
      <div class="plat-row">
        <div class="plat-ico" style="background:linear-gradient(135deg,#f59e0b,#d97706);">${t('邮', 'M')}</div>
        <div class="plat-info">
          <div class="plat-name">${t('QQ 邮箱', 'QQ Mail')} ${mlReady ? '<span class="pill online">IMAP SSL</span>' : `<span class="pill">${t('未连接', 'Offline')}</span>`}</div>
          <div class="plat-meta">${escapeHtml(mlDesc)}</div>
        </div>
        <button class="btn btn-sm" onclick="switchView('mail')">${mlReady ? t('浏览', 'Open') : t('去登录', 'Sign In')}</button>
      </div>
      <div class="plat-row">
        <div class="plat-ico" style="background:linear-gradient(135deg,#ea4335,#c5221f);">G</div>
        <div class="plat-info">
          <div class="plat-name">${t('谷歌邮箱 Gmail', 'Gmail')} ${gmReady ? `<span class="pill online">${escapeHtml(gmModeTag)}</span>` : `<span class="pill">${t('未连接', 'Offline')}</span>`}</div>
          <div class="plat-meta">${escapeHtml(gmDesc)}</div>
        </div>
        <button class="btn btn-sm" onclick="switchView('gmail')">${gmReady ? t('浏览', 'Open') : t('去登录', 'Sign In')}</button>
      </div>
    `;
  }

  if (!omniState.hasSearched && state.sessions && state.sessions.length) {
    const panelTitle = document.getElementById('omniPanelTitle');
    const countTag = document.getElementById('omniCountTag');
    const resEl = document.getElementById('omniResults');
    if (panelTitle) panelTitle.textContent = t('最近活跃会话（输入关键词开启全平台联合检索）', 'Recent Active Chats (Enter a keyword for cross-platform search)');
    if (countTag) countTag.textContent = isEn() ? `WeCom ${state.sessions.length} chats` : `企微 ${state.sessions.length} 会话`;
    if (resEl) {
      resEl.innerHTML = state.sessions.slice(0, 7).map(s => `
        <div class="result-item" data-id="${escapeHtml(s.id)}" data-name="${escapeHtml(s.name || s.id)}" data-type="${escapeHtml(s.type || '')}" onclick="jumpToWecomSessionEl(this)">
          <div class="result-top">
            <span class="src-tag wecom">${t('企业微信', 'WeCom')}</span>
            <span class="result-title">${escapeHtml(s.name || s.id)}</span>
            <span class="result-time">${s.last_message_time ? formatTime(s.last_message_time) : ''}</span>
          </div>
          <div class="result-snippet" style="color:var(--muted);">${typeLabel(s.type)} · ${t('点击直接进入该会话浏览或导出', 'Click to open chat or export')}</div>
        </div>
      `).join('');
    }
  }
}

async function triggerOverviewRefresh() {
  const btn = document.getElementById('overviewSyncBtn');
  if (btn) { btn.disabled = true; btn.textContent = '检测中...'; }
  try {
    await Promise.all([
      runSyncCheckNow(),
      loadAiStatus(),
      loadWxStatus(),
      loadQqStatus(),
      loadDtStatus(),
      loadMailStatus(false),
      loadGmailStatus(false),
    ]);
    updateSidebarAndOverviewIndicators();
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '检测全部变更'; }
  }
}

function setOmniSourceFilter(src, btn) {
  omniState.sourceFilter = src;
  document.querySelectorAll('.omni-chips .chip[data-src]').forEach(c => c.classList.remove('active'));
  if (btn) btn.classList.add('active');
  if (omniState.hasSearched) renderOmniResults();
}

function clearOmniSearch() {
  omniState.keyword = '';
  omniState.items = [];
  omniState.warnings = [];
  omniState.hasSearched = false;
  document.getElementById('omniSearchInput').value = '';
  document.getElementById('omniWarnings').innerHTML = '';
  document.getElementById('omniClearBtn').style.display = 'none';
  document.getElementById('omniPanelTitle').textContent = '跨平台联合检索';
  document.getElementById('omniCountTag').textContent = '等待检索';
  document.getElementById('omniResults').innerHTML = `
    <div style="padding:26px 14px;text-align:center;color:var(--muted);font-size:12.5px;line-height:1.8;">
      在上方输入任意关键词并按回车，即可一键并发检索<strong>企业微信</strong>、<strong>微信</strong>、<strong>QQ</strong>、<strong>钉钉</strong>与<strong>QQ 邮箱</strong>。
    </div>`;
  updateOverviewDashboard();
}

async function runOmniSearch() {
  const kw = document.getElementById('omniSearchInput').value.trim();
  if (!kw) {
    clearOmniSearch();
    return;
  }
  omniState.keyword = kw;
  omniState.loading = true;
  omniState.hasSearched = true;
  document.getElementById('omniClearBtn').style.display = 'inline-block';
  const btn = document.getElementById('omniSearchBtn');
  btn.disabled = true;
  btn.textContent = '检索中...';
  document.getElementById('omniPanelTitle').textContent = `联合检索「${kw}」`;
  document.getElementById('omniCountTag').textContent = '检索中...';
  document.getElementById('omniResults').innerHTML = '<div style="padding:24px;text-align:center;color:var(--subtle);">正在并发检索企微、微信、QQ、钉钉与 QQ 邮箱...</div>';

  try {
    const resp = await fetch('/api/search-all?keyword=' + encodeURIComponent(kw) + '&limit_per_source=15');
    const data = await resp.json();
    omniState.items = data.items || [];
    omniState.warnings = data.warnings || [];
    renderOmniResults();
  } catch (e) {
    document.getElementById('omniResults').innerHTML = `<div style="padding:18px;color:var(--danger);">检索失败：${escapeHtml(e.message || e)}</div>`;
  } finally {
    omniState.loading = false;
    btn.disabled = false;
    btn.textContent = '联合检索';
  }
}

function renderOmniResults() {
  const warnEl = document.getElementById('omniWarnings');
  if (omniState.warnings && omniState.warnings.length) {
    warnEl.innerHTML = '<div class="omni-warn-bar">' + omniState.warnings.map(w => '• ' + escapeHtml(w)).join('<br>') + '</div>';
  } else {
    warnEl.innerHTML = '';
  }

  const filtered = omniState.items.filter(it => omniState.sourceFilter === 'all' || it.source === omniState.sourceFilter);
  document.getElementById('omniCountTag').textContent = `${filtered.length} 条命中`;
  const el = document.getElementById('omniResults');
  if (!filtered.length) {
    el.innerHTML = `<div style="padding:26px;text-align:center;color:var(--subtle);">未找到与「${escapeHtml(omniState.keyword)}」匹配的记录</div>`;
    return;
  }

  const srcLabelMap = {wecom: '企业微信', wechat: '微信', qq: 'QQ', dingtalk: '钉钉', qq_mail: 'QQ 邮箱', gmail: 'Gmail'};
  el.innerHTML = filtered.map((item, idx) => {
    const label = srcLabelMap[item.source] || item.source;
    const titleStr = item.sender ? `${item.title} · ${item.sender}` : item.title;
    const timeStr = (item.source === 'qq_mail' || item.source === 'gmail') ? formatIsoDate(item.time) : (item.time || formatTime(item.timestamp));
    return `
      <div class="result-item" onclick="jumpFromOmniResult(${idx})">
        <div class="result-top">
          <span class="src-tag ${escapeHtml(item.source)}">${escapeHtml(label)}</span>
          <span class="result-title">${escapeHtml(titleStr)}</span>
          <span class="result-time">${escapeHtml(timeStr)}</span>
        </div>
        <div class="result-snippet">${highlightHtml(item.snippet || '', omniState.keyword)}</div>
      </div>`;
  }).join('');
}

async function jumpToWecomSessionEl(el) {
  switchView('wecom');
  await selectSession(el.dataset.id, el.dataset.name, el.dataset.type);
}

async function jumpFromOmniResult(filteredIdx) {
  const filtered = omniState.items.filter(it => omniState.sourceFilter === 'all' || it.source === omniState.sourceFilter);
  const item = filtered[filteredIdx];
  if (!item) return;
  const ref = item.ref || {};
  if (item.source === 'wecom' && ref.session_id) {
    switchView('wecom');
    await selectSession(ref.session_id, item.title || ref.session_id, '');
    if (omniState.keyword) {
      document.getElementById('msgSearchInput').value = omniState.keyword;
      await runMsgSearch();
    }
  } else if (item.source === 'wechat' && ref.talker) {
    switchView('wechat');
    if (!wxState.loadedOnce) await loadWxStatus();
    await selectWxSession(ref.talker, item.title || ref.talker, '');
    if (omniState.keyword) {
      document.getElementById('wxMsgSearchInput').value = omniState.keyword;
      await runWxMsgSearch();
    }
  } else if (item.source === 'qq' && ref.session_id) {
    switchView('qq');
    if (!qqState.loadedOnce) await loadQqStatus();
    await selectQqSession(ref.session_id, item.title || ref.session_id, '');
    if (omniState.keyword) {
      document.getElementById('qqMsgSearchInput').value = omniState.keyword;
      await runQqMsgSearch();
    }
  } else if (item.source === 'dingtalk' && ref.cid) {
    switchView('dingtalk');
    if (!dtState.loadedOnce) await loadDtStatus();
    await selectDtSession(ref.cid, item.title || ref.cid, '');
    if (omniState.keyword) {
      document.getElementById('dtMsgSearchInput').value = omniState.keyword;
      await runDtMsgSearch();
    }
  } else if (item.source === 'qq_mail' && ref.message_id) {
    switchView('mail');
    if (!mailState.loadedOnce) await loadMailStatus(true);
    openMailSetup(false);
    await openMailDetail(ref.message_id);
  } else if (item.source === 'gmail' && ref.message_id) {
    switchView('gmail');
    if (!gmailState.loadedOnce) await loadGmailStatus(true);
    openGmailSetup(false);
    await openGmailDetail(ref.message_id);
  }
}

/* ==================== WECOM ACCOUNTS & SETTINGS ==================== */
function renderAccountSelector() {
  const sel = document.getElementById('accountSelect');
  if (!state.accounts.length) {
    sel.innerHTML = '<option value="">未检测到企业微信账号（点击右侧 + 目录）</option>';
  } else {
    sel.innerHTML = state.accounts.map(a => {
      const cur = a.is_current ? ' [当前登录]' : '';
      const dec = a.has_decrypted ? '' : ' (未解密)';
      return `<option value="${escapeHtml(a.uid)}" ${a.uid === state.activeUid ? 'selected' : ''}>${escapeHtml(a.display_name)}${cur}${dec}</option>`;
    }).join('');
  }
  const acc = activeAccount();
  const btn = document.getElementById('decryptBtn');
  const rescanBtn = document.getElementById('rescanKeyBtn');
  if (!acc) {
    btn.disabled = true;
    rescanBtn.disabled = true;
    document.getElementById('decryptedTimeTag').textContent = '';
  } else {
    btn.disabled = false;
    rescanBtn.disabled = false;
    btn.textContent = acc.has_decrypted ? '刷新最新数据' : '一键提取并解密';
    document.getElementById('decryptedTimeTag').textContent = acc.decrypted_mtime
      ? ('更新: ' + formatTime(acc.decrypted_mtime))
      : '未解密';
  }
  renderSettingsAccounts();
  updateSidebarAndOverviewIndicators();
}

function renderSettingsAccounts() {
  const container = document.getElementById('settingsAccountList');
  document.getElementById('dataDirPath').textContent = state.dataDir || '-';
  const expEl = document.getElementById('exportsDirPath');
  if (expEl) expEl.textContent = state.exportsDir || '-';
  if (!state.accounts.length) {
    container.innerHTML = '<div style="font-size:12.5px;color:var(--muted);">暂未检测到本地企业微信账号，请点击上方“+ 添加自定义目录”。</div>';
    return;
  }
  container.innerHTML = state.accounts.map(a => {
    const isAct = a.uid === state.activeUid;
    const tags = [];
    if (a.is_current) tags.push('<span class="tag blue">当前登录</span>');
    if (a.has_decrypted) tags.push(`<span class="tag green">已解密 · ${formatTime(a.decrypted_mtime)}</span>`);
    else tags.push('<span class="tag amber">未解密</span>');
    if (a.has_cached_key) tags.push('<span class="tag green">已缓存密钥</span>');
    if (a.size_mb) tags.push(`<span class="tag">消息库 ${a.size_mb} MB</span>`);
    if (a.wal_kb > 4) tags.push(`<span class="tag">WAL ${Math.round(a.wal_kb)} KB</span>`);
    return `
      <div class="acc-row ${isAct ? 'active-acc' : ''}">
        <div class="acc-info">
          <div class="acc-title">${escapeHtml(a.display_name)}</div>
          <div class="acc-sub">账号ID: ${escapeHtml(a.uid)} &nbsp;|&nbsp; ${escapeHtml(a.data_dir)}</div>
          <div class="acc-tags">${tags.join('')}</div>
        </div>
        <div class="acc-btns">
          <button class="btn btn-sm ${isAct ? 'btn-primary' : ''}" onclick="selectAndGo('${escapeHtml(a.uid)}')">${isAct ? '当前查看' : '切换'}</button>
          <button class="btn btn-sm" onclick="startDecryptFor('${escapeHtml(a.uid)}', false)">解密/刷新</button>
          ${(a.has_decrypted || a.has_cached_key) ? `<button class="btn btn-sm btn-danger" onclick="clearAccountCache('${escapeHtml(a.uid)}')">清缓存</button>` : ''}
        </div>
      </div>
    `;
  }).join('');
}

function renderEmptyOrChat() {
  const acc = activeAccount();
  const empty = document.getElementById('emptyPanel');
  const chat = document.getElementById('chatPanel');
  if (!acc) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    empty.innerHTML = `
      <div class="onboarding-card">
        <h3>未自动检测到企业微信数据目录</h3>
        <p>如果你修改过企业微信的文件存储位置，请点击下方按钮选择你的账号目录或 <code>Data</code> 文件夹。</p>
        <div class="onboarding-actions">
          <button class="btn btn-primary" onclick="addCustomFolder()">选择企业微信目录</button>
          <button class="btn" onclick="scanAccounts()">重新探测</button>
        </div>
      </div>`;
    return;
  }
  if (!acc.has_decrypted) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    if (state.isDecrypting) {
      empty.innerHTML = `
        <div class="onboarding-card">
          <div style="display:flex;align-items:center;gap:10px;margin-bottom:10px;">
            <div class="spinner"></div>
            <h3 style="margin:0;">正在初始化 ${escapeHtml(acc.display_name)}</h3>
          </div>
          <p>首次打开正在提取密钥并解密本地数据库（同时补全其他关联企业名称），完成后将自动加载聊天记录；以后再打开本软件直接秒开，无需重复解密。</p>
        </div>`;
      return;
    }
    const walTip = state.wxworkRunning
      ? '检测到企业微信正在运行：无需退出企微，程序将自动提取密钥并按 SQLite WAL 协议安全合并实时最新消息（自带完整性校验）。'
      : (acc.has_cached_key ? '已检测到本地缓存密钥，无需开启企业微信，直接点击即可解密。' : '未检测到运行中的企业微信：请先打开并登录对应企微账号，再点击下方按钮提取密钥并解密。');
    empty.innerHTML = `
      <div class="onboarding-card">
        <h3>${escapeHtml(acc.display_name)} 尚未解密</h3>
        <p>${walTip}</p>
        <div class="onboarding-actions">
          <button class="btn btn-primary" onclick="startDecrypt(false)">立即提取密钥并解密</button>
          <button class="btn" onclick="scanAccounts()">刷新状态</button>
        </div>
      </div>`;
    return;
  }
  if (!state.currentSession) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    empty.innerHTML = '<div style="font-size:13.5px;color:var(--subtle);">← 从左侧选择一个会话查看聊天记录</div>';
  } else {
    empty.style.display = 'none';
    chat.style.display = 'flex';
  }
}

async function bootstrap() {
  const resp = await fetch('/api/bootstrap');
  const data = await resp.json();
  state.accounts = data.accounts || [];
  state.activeUid = data.active_uid;
  state.hasNativeDialogs = !!data.has_native_dialogs;
  state.dataDir = data.data_dir || '';
  state.exportsDir = data.exports_dir || '';
  state.platforms = data.platforms || [];
  if (data.desktop_shell) renderAppSettings(data.desktop_shell);
  updateWxworkStatus(data.wxwork_running);
  renderAccountSelector();
  await reloadActiveAccountUI();

  if (data.task && data.task.running) {
    showProgress(data.task.message, 'running');
    pollTask();
  } else {
    const acc = activeAccount();
    if (acc && !acc.has_decrypted && (acc.has_cached_key || state.wxworkRunning)) {
      state.didAutoResolve = true;
      await startDecryptFor(acc.uid, false);
    } else if (!state.didAutoResolve && state.accounts.length >= 2) {
      const missing = state.accounts.some(a => !a.corp_name || !a.user_name);
      if (missing) {
        state.didAutoResolve = true;
        triggerResolveNames(true);
      }
    }
  }
  await Promise.all([
    loadWxStatus(),
    loadQqStatus(),
    loadDtStatus(),
    loadMailStatus(true),
    loadGmailStatus(true),
    loadAiStatus(),
    loadSyncConfig(),
  ]);
  updateSidebarAndOverviewIndicators();
}

async function reloadActiveAccountUI() {
  state.currentSession = null;
  document.getElementById('sessionSearch').value = '';
  document.getElementById('msgSearchInput').value = '';
  const acc = activeAccount();
  if (acc && acc.has_decrypted) {
    await loadSessions('');
  } else {
    state.sessions = [];
    document.getElementById('sessionList').innerHTML = '';
    document.getElementById('sessionCount').textContent = '0 个会话';
  }
  renderEmptyOrChat();
  updateOverviewDashboard();
}

async function onAccountChange(uid) {
  if (!uid) return;
  const resp = await fetch('/api/accounts/select', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({uid}),
  });
  const data = await resp.json();
  if (data.success) {
    state.accounts = data.accounts;
    state.activeUid = data.active_uid;
    updateWxworkStatus(data.wxwork_running);
    renderAccountSelector();
    await reloadActiveAccountUI();
  }
}

async function selectAndGo(uid) {
  await onAccountChange(uid);
  switchView('wecom');
}

async function scanAccounts() {
  const resp = await fetch('/api/accounts/scan', {method: 'POST'});
  const data = await resp.json();
  state.accounts = data.accounts || [];
  state.activeUid = data.active_uid;
  updateWxworkStatus(data.wxwork_running);
  renderAccountSelector();
  await reloadActiveAccountUI();
  showToast(`已探测到 ${state.accounts.length} 个企业微信账号`);
}

async function triggerResolveNames(silent = false) {
  const resp = await fetch('/api/accounts/resolve-names', {method: 'POST'});
  const data = await resp.json();
  if (data.started) {
    showProgress(data.task.message || '正在优先读取活跃账号企业列表...', 'running');
    pollTask();
  } else if (!silent) {
    showToast(data.message || '无需补全');
  }
}

async function addCustomFolder() {
  if (state.hasNativeDialogs) {
    const resp = await fetch('/api/accounts/browse', {method: 'POST'});
    const data = await resp.json();
    if (data.cancelled) return;
    if (data.success) {
      state.accounts = data.accounts;
      state.activeUid = data.active_uid;
      renderAccountSelector();
      await reloadActiveAccountUI();
      showToast(data.message || '目录添加成功');
      switchView('wecom');
    } else {
      showToast(data.message || '添加失败');
    }
  } else {
    document.getElementById('customPathInput').value = '';
    document.getElementById('pathModal').classList.add('show');
  }
}

function closePathModal() {
  document.getElementById('pathModal').classList.remove('show');
}

async function submitCustomPath() {
  const path = document.getElementById('customPathInput').value.trim();
  if (!path) return;
  const resp = await fetch('/api/accounts/add', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({path}),
  });
  const data = await resp.json();
  if (data.success) {
    closePathModal();
    state.accounts = data.accounts;
    state.activeUid = data.active_uid;
    renderAccountSelector();
    await reloadActiveAccountUI();
    showToast(data.message || '添加成功');
    switchView('wecom');
  } else {
    showToast(data.message || '目录无效');
  }
}

async function clearAccountCache(uid) {
  if (!confirm('确认清除该账号的本地已解密数据库和缓存密钥吗？（不会影响企业微信原始数据）')) return;
  const resp = await fetch('/api/accounts/clear-cache', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({uid, clear_key: true, clear_decrypted: true}),
  });
  const data = await resp.json();
  if (data.success) {
    state.accounts = data.accounts;
    renderAccountSelector();
    if (uid === state.activeUid) await reloadActiveAccountUI();
    showToast('已清除本地缓存');
  }
}

async function openDataDir() {
  const resp = await fetch('/api/open-data-dir', {method: 'POST'});
  const data = await resp.json();
  if (!data.success) showToast('打开目录失败：' + (data.error || ''));
}

async function openExportDir(platform = '') {
  const resp = await fetch('/api/open-export-dir', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({platform}),
  });
  const data = await resp.json();
  if (!data.success) showToast('打开导出目录失败：' + (data.error || ''));
}

function showProgress(msg, mode = 'running') {
  const bar = document.getElementById('progressBar');
  const sp = document.getElementById('progressSpinner');
  const txt = document.getElementById('progressMsg');
  bar.classList.remove('error', 'success');
  if (mode === 'error') bar.classList.add('error');
  if (mode === 'success') bar.classList.add('success');
  sp.style.display = mode === 'running' ? 'block' : 'none';
  txt.textContent = msg;
  bar.classList.add('show');
}

function hideProgress() {
  document.getElementById('progressBar').classList.remove('show');
}

async function startDecrypt(forceRescan = false) {
  if (!state.activeUid) return;
  await startDecryptFor(state.activeUid, forceRescan);
}

async function startDecryptFor(uid, forceRescan = false) {
  const resp = await fetch('/api/decrypt', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({uid, force_rescan: forceRescan}),
  });
  const data = await resp.json();
  if (!data.started) {
    showToast(data.message || '无法启动解密');
    return;
  }
  switchView('wecom');
  state.isDecrypting = true;
  renderEmptyOrChat();
  showProgress(data.task.message || '正在解密...', 'running');
  pollTask();
}

function pollTask() {
  clearInterval(state.taskPolling);
  state.taskPolling = setInterval(async () => {
    try {
      const resp = await fetch('/api/task');
      const data = await resp.json();
      updateWxworkStatus(data.wxwork_running);
      const t = data.task;
      if (t.running) {
        if (t.kind === 'mail_export') {
          showMailProgress(t.message || '正在导出邮件...', 'running');
        } else if (t.kind === 'gmail_export') {
          showGmailProgress(t.message || '正在导出 Gmail 邮件...', 'running');
        } else if (t.kind === 'dingtalk_decrypt' || t.kind === 'dingtalk_export') {
          showDtProgress(t.message || '正在处理钉钉数据...', 'running');
        } else if (t.kind === 'wechat_decrypt' || t.kind === 'wechat_export') {
          showWxProgress(t.message || '正在处理微信数据...', 'running');
        } else if (t.kind === 'qq_decrypt' || t.kind === 'qq_export' || t.kind === 'qq_extract_key') {
          showQqProgress(t.message || '正在处理 QQ 数据...', 'running');
        } else {
          showProgress(t.message || '正在处理...', 'running');
        }
      } else {
        clearInterval(state.taskPolling);
        state.isDecrypting = false;
        if (data.accounts) {
          state.accounts = data.accounts;
          renderAccountSelector();
        }
        if (data.dingtalk) {
          dtState.accounts = data.dingtalk.accounts || [];
          dtState.activeId = data.dingtalk.active_id || '';
          renderDtHeader();
        }
        if (data.wechat) {
          wxState.accounts = data.wechat.accounts || [];
          wxState.activeId = data.wechat.active_id || '';
          wxState.process = data.wechat.process || {};
          renderWxHeader();
        }
        if (data.qq) {
          qqState.accounts = data.qq.accounts || [];
          qqState.activeId = data.qq.active_id || '';
          qqState.install = data.qq.install || {};
          renderQqHeader();
        }
        if (t.error) {
          if (t.kind === 'mail_export') showMailProgress(t.error, 'error');
          else if (t.kind === 'gmail_export') showGmailProgress(t.error, 'error');
          else if (t.kind === 'dingtalk_decrypt' || t.kind === 'dingtalk_export') {
            showDtProgress(t.error, 'error');
            renderDtEmptyOrChat();
          } else if (t.kind === 'wechat_decrypt' || t.kind === 'wechat_export') {
            showWxProgress(t.error, 'error');
            renderWxEmptyOrChat();
          } else if (t.kind === 'qq_decrypt' || t.kind === 'qq_export' || t.kind === 'qq_extract_key') {
            showQqProgress(t.error, 'error');
            renderQqEmptyOrChat();
          } else {
            showProgress(t.error, 'error');
            renderEmptyOrChat();
          }
        } else {
          if (t.kind === 'mail_export') {
            showMailProgress(t.message || '邮件导出完成', 'success');
            if (t.result && t.result.out_dir) showToast('已导出到：' + t.result.out_dir);
            setTimeout(() => {
              if (!document.getElementById('mailProgressBar').classList.contains('error')) hideMailProgress();
            }, 5000);
          } else if (t.kind === 'gmail_export') {
            showGmailProgress(t.message || 'Gmail 导出完成', 'success');
            if (t.result && t.result.out_dir) showToast('Gmail 已导出到：' + t.result.out_dir);
            setTimeout(() => {
              if (!document.getElementById('gmailProgressBar').classList.contains('error')) hideGmailProgress();
            }, 5000);
          } else if (t.kind === 'dingtalk_decrypt') {
            showDtProgress(t.message || '钉钉解密完成', 'success');
            await reloadDtActiveAccountUI();
            setTimeout(() => {
              if (!document.getElementById('dtProgressBar').classList.contains('error')) hideDtProgress();
            }, 4000);
          } else if (t.kind === 'dingtalk_export') {
            showDtProgress(t.message || '钉钉导出完成', 'success');
            if (t.result && (t.result.zip_path || t.result.out_dir)) {
              showToast('已导出到：' + (t.result.zip_path || t.result.out_dir));
            }
            setTimeout(() => {
              if (!document.getElementById('dtProgressBar').classList.contains('error')) hideDtProgress();
            }, 5000);
          } else if (t.kind === 'wechat_decrypt') {
            showWxProgress(t.message || '微信解密完成', 'success');
            await reloadWxActiveAccountUI();
            setTimeout(() => {
              if (!document.getElementById('wxProgressBar').classList.contains('error')) hideWxProgress();
            }, 4000);
          } else if (t.kind === 'wechat_export') {
            showWxProgress(t.message || '微信导出完成', 'success');
            if (t.result && (t.result.zip_path || t.result.output_dir)) {
              showToast('已导出到：' + (t.result.zip_path || t.result.output_dir));
            }
            setTimeout(() => {
              if (!document.getElementById('wxProgressBar').classList.contains('error')) hideWxProgress();
            }, 5000);
          } else if (t.kind === 'qq_extract_key') {
            showQqProgress(t.message || 'QQ 密钥提取成功，正在解密...', 'success');
            renderQqHeader();
            renderQqEmptyOrChat();
            showToast('已成功捕获并缓存 NTQQ 密钥，现在可点击【解密 / 刷新】');
            setTimeout(() => {
              if (!document.getElementById('qqProgressBar').classList.contains('error')) hideQqProgress();
            }, 4000);
          } else if (t.kind === 'qq_decrypt') {
            showQqProgress(t.message || 'QQ 解密完成', 'success');
            await reloadQqActiveAccountUI();
            setTimeout(() => {
              if (!document.getElementById('qqProgressBar').classList.contains('error')) hideQqProgress();
            }, 4000);
          } else if (t.kind === 'qq_export') {
            showQqProgress(t.message || 'QQ 导出完成', 'success');
            if (t.result && (t.result.zip_path || t.result.output_dir)) {
              showToast('已导出到：' + (t.result.zip_path || t.result.output_dir));
            }
            setTimeout(() => {
              if (!document.getElementById('qqProgressBar').classList.contains('error')) hideQqProgress();
            }, 5000);
          } else {
            showProgress(t.message || '处理完成', 'success');
            if (t.kind === 'decrypt' && t.uid === state.activeUid) {
              await loadSessions(document.getElementById('sessionSearch').value);
              renderEmptyOrChat();
              if (state.currentSession) {
                await loadMessages(state.currentSession, true);
              }
            }
            setTimeout(() => {
              if (!document.getElementById('progressBar').classList.contains('error')) hideProgress();
            }, 4000);
          }
        }
        updateSidebarAndOverviewIndicators();
      }
    } catch (e) {
      clearInterval(state.taskPolling);
    }
  }, 450);
}

/* ==================== WECOM SESSIONS & MESSAGES ==================== */
let sessionReqSeq = 0;

function setWecomTypeFilter(t) {
  state.wecomTypeFilter = t;
  document.getElementById('wcFilterAll').classList.toggle('active', t === '');
  document.getElementById('wcFilterGroup').classList.toggle('active', t === 'group');
  document.getElementById('wcFilterSingle').classList.toggle('active', t === 'single');
  renderWecomSessionList(document.getElementById('sessionSearch').value);
}

function debounceSessionSearch() {
  clearTimeout(sessionTimer);
  sessionTimer = setTimeout(() => loadSessions(document.getElementById('sessionSearch').value), 200);
}

async function loadSessions(keyword = '') {
  const reqSeq = ++sessionReqSeq;
  const kw = (keyword || '').trim();
  const params = new URLSearchParams({limit: 500});
  if (kw) params.set('keyword', kw);
  const resp = await fetch('/api/sessions?' + params);
  const data = await resp.json();
  if (reqSeq !== sessionReqSeq) return;
  state.sessions = data.sessions || [];
  renderWecomSessionList(kw);
  updateOverviewDashboard();
}

function renderWecomSessionList(kw = '') {
  const list = document.getElementById('sessionList');
  const filtered = state.sessions.filter(s => {
    if (!state.wecomTypeFilter) return true;
    if (state.wecomTypeFilter === 'group') return s.type === 'group';
    if (state.wecomTypeFilter === 'single') return s.type === 'single' || s.type === 'wechat_contact';
    return true;
  });
  document.getElementById('sessionCount').textContent = `${filtered.length} 个会话`;
  if (!filtered.length) {
    list.innerHTML = kw
      ? `<div style="text-align:center;padding:24px;color:var(--subtle);font-size:12.5px;">未找到包含 “${escapeHtml(kw)}” 的会话</div>`
      : '<div style="text-align:center;padding:24px;color:var(--subtle);font-size:12.5px;">暂无会话</div>';
    return;
  }
  list.innerHTML = filtered.map(s => {
    const label = s.name || s.id;
    return `
      <div class="session-item ${s.id === state.currentSession ? 'active' : ''}"
           data-id="${escapeHtml(s.id)}"
           data-name="${escapeHtml(label)}"
           data-type="${escapeHtml(s.type || '')}"
           onclick="selectSessionEl(this)">
        <div class="avatar" style="background:${hashColor(label)};">${escapeHtml(avatarChar(label))}</div>
        <div class="session-body">
          <div class="session-name">${escapeHtml(label)}</div>
          <div class="session-meta">
            <span class="session-type">${typeLabel(s.type)}</span>
            <span class="session-time">${s.last_message_time ? formatTime(s.last_message_time) : ''}</span>
          </div>
        </div>
      </div>`;
  }).join('');
}

function selectSessionEl(el) {
  selectSession(el.dataset.id, el.dataset.name, el.dataset.type);
}

async function selectSession(id, name, type) {
  state.currentSession = id;
  state.currentSessionName = name || id;
  state.currentSessionType = type || '';
  state.currentOffset = 0;
  document.getElementById('msgSearchInput').value = '';
  document.querySelectorAll('#sessionList .session-item').forEach(el => el.classList.toggle('active', el.dataset.id === id));
  document.getElementById('chatTitle').textContent = state.currentSessionName;
  document.getElementById('chatBadge').textContent = typeLabel(type) + ' · ' + id;
  renderEmptyOrChat();
  document.getElementById('messageArea').innerHTML = '<div style="text-align:center;color:var(--subtle);padding:20px;">加载中...</div>';
  await loadMessages(id, true);
}

function getFileIconSpec(fileName) {
  const low = (fileName || '').toLowerCase();
  if (/\.(zip|rar|7z|tar|gz|tgz|bz2|xz)$/.test(low)) {
    return { cls: 'zip', label: 'ZIP', svg: '<svg viewBox="0 0 24 24"><path d="M4 4h16v16H4z"/><path d="M12 4v16"/><path d="M10 8h4"/><path d="M10 12h4"/><path d="M10 16h4"/></svg>' };
  }
  if (/\.pdf$/.test(low)) {
    return { cls: 'pdf', label: 'PDF', svg: '<svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="9" y1="15" x2="15" y2="15"/></svg>' };
  }
  if (/\.(doc|docx|rtf)$/.test(low)) {
    return { cls: 'doc', label: 'DOC', svg: '<svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="14" y2="17"/></svg>' };
  }
  if (/\.(xls|xlsx|csv)$/.test(low)) {
    return { cls: 'xls', label: 'XLS', svg: '<svg viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="3" y1="15" x2="21" y2="15"/><line x1="9" y1="3" x2="9" y2="21"/></svg>' };
  }
  if (/\.(ppt|pptx)$/.test(low)) {
    return { cls: 'ppt', label: 'PPT', svg: '<svg viewBox="0 0 24 24"><rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>' };
  }
  if (/\.(ps1|sh|bat|cmd|py|js|ts|json|yaml|yml|xml|html|css|sql|md|txt|log)$/.test(low)) {
    return { cls: 'code', label: 'CODE', svg: '<svg viewBox="0 0 24 24"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>' };
  }
  return { cls: 'other', label: 'FILE', svg: '<svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>' };
}

function renderFileCardHtml(fileName, fileSize, mediaPath, source, available) {
  const name = fileName || (mediaPath ? mediaPath.split(/[\\/]/).pop() : '未知文件');
  const spec = getFileIconSpec(name);
  const sizeStr = fileSize ? formatBytes(fileSize) : '';
  if (available && mediaPath) {
    return `<div class="file-card clickable"
                 data-path="${escapeHtml(mediaPath)}"
                 data-name="${escapeHtml(name)}"
                 data-source="${escapeHtml(source)}"
                 onclick="saveLocalMediaEl(this)"
                 title="点击下载 / 另存为：${escapeHtml(name)}">
      <div class="file-card-info">
        <div class="file-card-name">${escapeHtml(name)}</div>
        <div class="file-card-meta">
          ${sizeStr ? `<span>${escapeHtml(sizeStr)}</span>` : ''}
          <span class="dl-hint">${spec.cls === 'zip' ? '⬇ 保存 ZIP 包' : '⬇ 点击下载 / 另存为'}</span>
        </div>
      </div>
      <div class="file-card-icon ${spec.cls}" title="${spec.label}">${spec.svg}</div>
    </div>`;
  }
  return `<div class="file-card" title="该文件尚未缓存到本地">
    <div class="file-card-info">
      <div class="file-card-name">${escapeHtml(name)}</div>
      <div class="file-card-meta">
        ${sizeStr ? `<span>${escapeHtml(sizeStr)}</span>` : ''}
        <span class="miss-hint">未缓存到本地（请先在客户端点击下载）</span>
      </div>
    </div>
    <div class="file-card-icon ${spec.cls}" title="${spec.label}">${spec.svg}</div>
  </div>`;
}

async function saveLocalMediaEl(el) {
  const path = el.dataset.path;
  const name = el.dataset.name;
  const source = el.dataset.source || 'wecom';
  if (!path) return;
  const resp = await fetch('/api/media-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({path, name, source}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast('文件已保存：' + data.path);
    return;
  }
  if (data.fallback_download) {
    const base = source === 'dingtalk' ? '/api/dingtalk/media' : (source === 'wechat' ? '/api/wechat/media' : (source === 'qq' ? '/api/qq/media' : '/media'));
    const dlUrl = base + '?path=' + encodeURIComponent(path) + '&download=1&name=' + encodeURIComponent(name || '');
    await downloadWithSessionToken(dlUrl, name || 'file');
    return;
  }
  showToast(data.error || '文件下载失败');
}

let forwardRecordsCache = {};
let forwardRecordSeq = 0;

function linkifyText(text) {
  const escaped = escapeHtml(text || '');
  return escaped.replace(/(https?:\/\/[^\s<>"']+)/g, '<a href="javascript:void(0)" class="file-link" onclick="openExternalUrl(\'$1\')">$1</a>');
}

function renderQuoteBoxHtml(q) {
  if (!q || (!q.text && !q.file)) return '';
  let contentHtml = '';
  if (q.file && q.file.file_name) {
    contentHtml = renderFileCardHtml(
      q.file.file_name,
      q.file.file_size || 0,
      q.file.media_path || '',
      'wecom',
      !!(q.file.media_path && q.file.local_available !== false)
    );
  } else {
    contentHtml = `<div>${linkifyText(q.text || '')}</div>`;
  }
  return `<div class="quote-box"><div class="quote-sender">${escapeHtml(q.sender || '')}：</div>${contentHtml}</div>`;
}

function openForwardModal(fid) {
  const rec = forwardRecordsCache[fid];
  if (!rec) return;
  document.getElementById('forwardModalTitle').textContent = rec.title || '聊天记录';
  const body = document.getElementById('forwardModalBody');
  body.innerHTML = (rec.items || []).map(it => {
    const parts = [];
    if (it.quote && (it.quote.text || it.quote.file)) {
      parts.push(renderQuoteBoxHtml(it.quote));
    }
    for (const lk of (it.links || [])) {
      parts.push(`<div><a href="javascript:void(0)" class="forward-doc-link" onclick="openExternalUrl('${escapeHtml(lk.url)}')">📄 ${escapeHtml(lk.title || lk.url)}</a></div>`);
    }
    if (it.text) {
      parts.push(`<div class="forward-item-text">${linkifyText(it.text)}</div>`);
    }
    if (it.images && it.images.length) {
      parts.push('<div class="msg-images-grid">' + it.images.map(p => renderAuthImgTag(`/media?path=${encodeURIComponent(p)}`, 'style="max-width:220px;max-height:220px;border-radius:6px;cursor:zoom-in;" onclick="openLightbox(this.src)"')).join('') + '</div>');
    }
    for (const f of (it.files || [])) {
      parts.push(renderFileCardHtml(f.file_name, f.file_size || 0, f.media_path || '', 'wecom', !!(f.media_path && f.local_available !== false)));
    }
    return `<div class="forward-item">
      <div class="forward-item-meta">
        <strong>${escapeHtml(it.sender_name || '未知成员')}</strong>
        <span>${it.send_time ? formatTime(it.send_time) : ''}</span>
      </div>
      ${parts.join('') || '<div style="color:var(--subtle);font-size:12.5px;">[空消息]</div>'}
    </div>`;
  }).join('');
  document.getElementById('forwardModal').classList.add('show');
}

function closeForwardModal() {
  document.getElementById('forwardModal').classList.remove('show');
}

function renderMessageHtml(m) {
  const sender = m.sender_name || (m.sender_id != null ? String(m.sender_id) : '');
  const content = m.content || '';
  const tname = m.type_name || '';
  const typeClass = {image:'image', voice:'voice', 'image/file':'file', file:'file', mixed:'file', forward:'file', '聊天记录':'file', status:'system', meeting:'system', call:'system', app_message:'file'}[tname] || '';
  const hideTag = !tname || tname === 'text' || tname === 'image/file' || tname === 'file' || tname === 'mixed' || tname === '聊天记录' || tname.startsWith('type_');
  const tag = hideTag ? '' : `<span class="msg-type-tag ${typeClass}">${escapeHtml(tname)}</span>`;
  const avHtml = `<div class="msg-avatar" style="background:${hashColor(sender || 'S')};">${escapeHtml(avatarChar(sender || '系'))}</div>`;

  if (m.forward_record && m.forward_record.items && m.forward_record.items.length) {
    const fid = 'fwd_' + (++forwardRecordSeq);
    forwardRecordsCache[fid] = m.forward_record;
    const prevHtml = m.forward_record.items.slice(0, 3).map(it => {
      const seg = it.text
        || (it.links && it.links[0] ? it.links[0].title : '')
        || (it.images && it.images.length ? '[图片]' : '')
        || (it.files && it.files.length ? ((it.files[0].is_image ? '[图片] ' : '[文件] ') + (it.files[0].file_name || '')) : '')
        || '[消息]';
      return `<div>${escapeHtml(it.sender_name || '')}: ${escapeHtml(seg)}</div>`;
    }).join('');
    return `<div class="msg-row">
      ${avHtml}
      <div class="msg">
        <div class="msg-meta">${sender ? `<span class="msg-sender">${escapeHtml(sender)}</span>` : ''}<span class="msg-time">${formatTime(m.send_time)}</span></div>
        <div class="forward-card" onclick="openForwardModal('${fid}')">
          <div class="forward-card-title">${escapeHtml(m.forward_record.title || '聊天记录')}</div>
          <div class="forward-card-preview">${prevHtml}</div>
          <div class="forward-card-foot">
            <span>聊天记录 · 共 ${m.forward_record.count || m.forward_record.items.length} 条</span>
            <span>点击查看详情 →</span>
          </div>
        </div>
      </div>
    </div>`;
  }

  const blocks = [];
  if (m.quote && (m.quote.text || m.quote.file)) {
    blocks.push(renderQuoteBoxHtml(m.quote));
  }

  let hasImage = false;
  if (m.images && m.images.length) {
    hasImage = true;
    blocks.push('<div class="msg-images-grid">' + m.images.map(p => renderAuthImgTag(`/media?path=${encodeURIComponent(p)}`, 'loading="lazy" onclick="openLightbox(this.src)" title="点击放大查看"')).join('') + '</div>');
  } else if (m.image_url) {
    hasImage = true;
    blocks.push(`<img src="${escapeHtml(m.image_url)}" loading="lazy" onclick="openLightbox(this.src)" title="点击放大查看">`);
  } else if (m.media_path && m.media_kind === 'image') {
    hasImage = true;
    blocks.push(renderAuthImgTag(`/media?path=${encodeURIComponent(m.media_path)}`, 'loading="lazy" onclick="openLightbox(this.src)" title="点击放大查看"'));
  }

  let hasFileCard = false;
  if (m.files && m.files.length) {
    hasFileCard = true;
    for (const f of m.files) {
      blocks.push(renderFileCardHtml(f.file_name, f.file_size || 0, f.media_path || '', 'wecom', !!(f.media_path && f.local_available !== false)));
    }
  } else if (m.media_kind === 'file' || m.file_name) {
    hasFileCard = true;
    blocks.push(renderFileCardHtml(m.file_name || content.replace(/^\[文件\]\s*/, ''), m.file_size || 0, m.media_path || '', 'wecom', !!(m.media_path && m.local_available !== false)));
  }

  const cleanText = (content || '').trim();
  const isRedundantMarker = (hasImage && cleanText === '[图片]') || (hasFileCard && cleanText.startsWith('[文件]'));
  if (cleanText && !isRedundantMarker) {
    blocks.push(`<div>${linkifyText(cleanText)}</div>`);
  }

  const body = blocks.join('') || '<i style="color:var(--subtle)">[空消息]</i>';
  const onlyFileCard = hasFileCard && !m.quote && !hasImage && (!cleanText || isRedundantMarker);
  const bubbleStyle = onlyFileCard ? ' style="padding:0;background:transparent;border:none;box-shadow:none;"' : '';
  return `<div class="msg-row">
    ${avHtml}
    <div class="msg">
      <div class="msg-meta">${sender ? `<span class="msg-sender">${escapeHtml(sender)}</span>` : ''}<span class="msg-time">${formatTime(m.send_time)}</span></div>
      <div class="msg-bubble"${bubbleStyle}>${body}${tag}</div>
    </div>
  </div>`;
}

async function loadMessages(sessionId, reset = false) {
  if (reset) state.currentOffset = 0;
  const params = new URLSearchParams({session_id: sessionId, limit: 50, offset: state.currentOffset});
  const resp = await fetch('/api/messages?' + params);
  const data = await resp.json();
  const area = document.getElementById('messageArea');
  if (reset) area.innerHTML = '';
  const html = data.messages.map(renderMessageHtml).join('');
  if (data.messages.length === 0 && state.currentOffset === 0) {
    area.innerHTML = '<div style="text-align:center;color:var(--subtle);padding:24px;">暂无消息</div>';
  } else {
    const oldLoadMore = area.querySelector('.load-more');
    if (oldLoadMore) oldLoadMore.remove();
    if (state.currentOffset === 0) area.innerHTML = html;
    else area.insertAdjacentHTML('afterbegin', html);
    if (data.messages.length >= 50) {
      area.insertAdjacentHTML('afterbegin', '<div class="load-more"><button class="btn btn-sm" onclick="loadMore()">加载更早消息</button></div>');
    }
  }
  if (reset) area.scrollTop = area.scrollHeight;
  state.currentOffset += data.messages.length;
}

function loadMore() {
  if (state.currentSession) loadMessages(state.currentSession, false);
}

function debounceMsgSearch() {
  clearTimeout(msgSearchTimer);
  msgSearchTimer = setTimeout(runMsgSearch, 300);
}

async function runMsgSearch() {
  if (!state.currentSession) return;
  const q = document.getElementById('msgSearchInput').value.trim();
  if (!q) {
    await loadMessages(state.currentSession, true);
    return;
  }
  const params = new URLSearchParams({q, session_id: state.currentSession, limit: 100});
  const resp = await fetch('/api/search?' + params);
  const data = await resp.json();
  const area = document.getElementById('messageArea');
  if (!data.results.length) {
    area.innerHTML = `<div style="text-align:center;color:var(--subtle);padding:24px;">未找到包含 “${escapeHtml(q)}” 的消息</div>`;
    return;
  }
  area.innerHTML = `<div style="font-size:12px;color:var(--muted);margin-bottom:4px;">找到 ${data.count} 条匹配消息</div>`
    + data.results.map(renderMessageHtml).join('');
}

function openLightbox(src) {
  if (!src || src === AUTH_IMG_PLACEHOLDER) return;
  document.getElementById('lightboxImg').src = src;
  document.getElementById('lightbox').classList.add('show');
}

async function exportCurrentSession() {
  if (!state.currentSession) return;
  const resp = await fetch('/api/export-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({session_id: state.currentSession, name: state.currentSessionName}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast('已导出至：' + data.path);
    return;
  }
  if (data.fallback_download) {
    const dlUrl = '/api/export?session_id=' + encodeURIComponent(state.currentSession)
      + '&name=' + encodeURIComponent(state.currentSessionName);
    await downloadWithSessionToken(dlUrl, (state.currentSessionName || 'chat') + '.csv');
    return;
  }
  showToast(data.error || '导出失败');
}

async function exportCurrentSessionZip() {
  if (!state.currentSession) return;
  showToast('正在打包会话记录与本地附件为 ZIP...');
  const resp = await fetch('/api/export-zip-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({session_id: state.currentSession, name: state.currentSessionName}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast(`ZIP 包已保存（${data.messages} 条消息，${data.files} 个文件，${data.images} 张图片）：${data.path}`);
    return;
  }
  if (data.fallback_download) {
    const dlUrl = '/api/export-zip?session_id=' + encodeURIComponent(state.currentSession)
      + '&name=' + encodeURIComponent(state.currentSessionName);
    await downloadWithSessionToken(dlUrl, (state.currentSessionName || 'chat') + '.zip');
    return;
  }
  showToast(data.error || 'ZIP 导出失败');
}

/* ================================================================
   WeChat (微信 3.x / 4.x — WeFlow-style Export & Analytics)
   ================================================================ */
let wxState = {
  loadedOnce: false,
  accounts: [],
  activeId: '',
  process: {},
  typeFilter: '',
  sessionsCount: 0,
  currentTalker: '',
  currentName: '',
  currentType: '',
  currentOffset: 0,
  sessionTimer: null,
  msgSearchTimer: null,
};

function wxActiveAccount() {
  return wxState.accounts.find(a => a.id === wxState.activeId) || null;
}

function showWxProgress(msg, type = 'running') {
  const bar = document.getElementById('wxProgressBar');
  const sp = document.getElementById('wxProgressSpinner');
  const text = document.getElementById('wxProgressMsg');
  bar.className = 'progress-bar-wrap show' + (type === 'success' ? ' success' : type === 'error' ? ' error' : '');
  sp.style.display = type === 'running' ? 'block' : 'none';
  text.textContent = msg;
}

function hideWxProgress() {
  document.getElementById('wxProgressBar').classList.remove('show');
}

function renderWxHeader() {
  const sel = document.getElementById('wxAccountSelect');
  if (!wxState.accounts.length) {
    sel.innerHTML = '<option value="">未检测到微信目录（点击 + 目录添加）</option>';
  } else {
    sel.innerHTML = wxState.accounts.map(a => {
      const dec = a.has_decrypted ? '' : ' (未解密)';
      return `<option value="${escapeHtml(a.id)}" ${a.id === wxState.activeId ? 'selected' : ''}>${escapeHtml(a.display_name)}${dec}</option>`;
    }).join('');
  }
  const proc = wxState.process || {};
  const pill = document.getElementById('wxProcStatus');
  const ptxt = document.getElementById('wxProcStatusText');
  pill.classList.toggle('online', !!proc.running);
  if (proc.v4_running && proc.v3_running) ptxt.textContent = '微信 3.x/4.x 运行中';
  else if (proc.v4_running) ptxt.textContent = '微信 4.x 运行中';
  else if (proc.v3_running) ptxt.textContent = '微信 3.x 运行中';
  else ptxt.textContent = '微信未运行';

  const acc = wxActiveAccount();
  document.getElementById('wxDecryptBtn').disabled = !acc;
  document.getElementById('wxRescanBtn').disabled = !acc;
  document.getElementById('wxExportAllBtn').disabled = !(acc && acc.has_decrypted);
  if (acc) {
    document.getElementById('wxDecryptBtn').textContent = acc.has_decrypted ? '刷新最新数据' : '一键提取并解密';
    document.getElementById('wxDecryptedTag').textContent = acc.decrypted_mtime
      ? ('更新: ' + formatTime(acc.decrypted_mtime))
      : '未解密';
  } else {
    document.getElementById('wxDecryptedTag').textContent = '';
  }
  renderSettingsWxAccounts();
  updateSidebarAndOverviewIndicators();
}

function renderSettingsWxAccounts() {
  const el = document.getElementById('settingsWxAccountList');
  if (!el) return;
  if (!wxState.accounts.length) {
    el.innerHTML = '<div style="font-size:12.5px;color:var(--muted);">暂未检测到本地微信 3.x / 4.x 数据目录，请点击上方“+ 添加微信目录”。</div>';
    return;
  }
  el.innerHTML = wxState.accounts.map(a => {
    const isAct = a.id === wxState.activeId;
    const tags = [`<span class="tag blue">微信 ${escapeHtml(a.version || '3')}.x</span>`];
    if (a.has_decrypted) tags.push(`<span class="tag green">已解密 · ${formatTime(a.decrypted_mtime)}</span>`);
    else tags.push('<span class="tag amber">未解密</span>');
    if (a.has_cached_key) tags.push('<span class="tag green">已缓存密钥</span>');
    return `
      <div class="acc-row ${isAct ? 'active-acc' : ''}">
        <div class="acc-info">
          <div class="acc-title">${escapeHtml(a.display_name)}</div>
          <div class="acc-sub">目录: ${escapeHtml(a.data_dir || a.id)}</div>
          <div class="acc-tags">${tags.join('')}</div>
        </div>
        <div class="acc-btns">
          <button class="btn btn-sm ${isAct ? 'btn-primary' : ''}" onclick="selectWxAndGo('${escapeHtml(a.id)}')">${isAct ? '当前查看' : '切换'}</button>
          <button class="btn btn-sm" onclick="startWxDecryptFor('${escapeHtml(a.id)}')">解密/刷新</button>
          ${a.has_decrypted ? `<button class="btn btn-sm btn-danger" onclick="clearWxCache('${escapeHtml(a.id)}')">清缓存</button>` : ''}
        </div>
      </div>`;
  }).join('');
}

async function selectWxAndGo(aid) {
  await onWxAccountChange(aid);
  switchView('wechat');
}

async function scanWxAccounts() {
  const resp = await fetch('/api/wechat/scan', {method: 'POST'});
  const data = await resp.json();
  wxState.accounts = data.accounts || [];
  wxState.activeId = data.active_id || '';
  wxState.process = data.process || {};
  renderWxHeader();
  await reloadWxActiveAccountUI();
  showToast(`已探测到 ${wxState.accounts.length} 个微信账号目录`);
}

async function startWxDecryptFor(aid) {
  await onWxAccountChange(aid);
  switchView('wechat');
  await startWxDecrypt(false);
}

async function clearWxCache(aid) {
  if (!confirm('确认清除该微信账号的本地已解密数据库与缓存吗？（不影响微信原始数据）')) return;
  const resp = await fetch('/api/wechat/accounts/clear-cache', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: aid}),
  });
  const data = await resp.json();
  if (data.success) {
    wxState.accounts = data.accounts || [];
    wxState.activeId = data.active_id || '';
    renderWxHeader();
    await reloadWxActiveAccountUI();
    showToast('已清除微信解密缓存');
  }
}

function renderWxEmptyOrChat() {
  const acc = wxActiveAccount();
  const empty = document.getElementById('wxEmptyPanel');
  const chat = document.getElementById('wxChatPanel');
  if (!acc) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    empty.innerHTML = `
      <div class="onboarding-card">
        <h3>未检测到本地微信数据目录</h3>
        <p>请确认本机已安装微信 PC 版（支持 3.x <code>WeChat Files</code> 与 4.x <code>xwechat_files</code>），或点击顶部【+ 目录】手动选择微信账号目录。</p>
        <div class="onboarding-actions">
          <button class="btn btn-primary" onclick="addWxFolder()">选择微信目录</button>
          <button class="btn" onclick="scanWxAccounts()">重新探测</button>
        </div>
      </div>`;
    return;
  }
  if (!acc.has_decrypted) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    const verTip = acc.version === 4
      ? '微信 4.x（Weixin.exe）采用 SQLCipher 4 加密，保持微信登录状态后点击一键提取，或在右上角【密钥设置】导入 WeFlow keys.json。'
      : '微信 3.x（WeChat.exe）保持登录状态即可在 1 秒内自动提取密钥，只读解密并实时合并 WAL 增量消息。';
    empty.innerHTML = `
      <div class="onboarding-card">
        <h3>${escapeHtml(acc.display_name)}</h3>
        <p>${verTip}</p>
        <div class="onboarding-actions">
          <button class="btn btn-primary" onclick="startWxDecrypt(false)">一键提取并解密</button>
          <button class="btn" onclick="openWxKeyModal()">手动输入密钥</button>
        </div>
      </div>`;
    return;
  }
  if (!wxState.currentTalker) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    empty.innerHTML = '<div style="font-size:13.5px;color:var(--subtle);">← 从左侧选择一个微信会话查看消息或导出（支持 HTML / Markdown / JSON / CSV / TXT / ZIP）</div>';
    return;
  }
  empty.style.display = 'none';
  chat.style.display = 'flex';
}

async function loadWxStatus() {
  wxState.loadedOnce = true;
  try {
    const resp = await fetch('/api/wechat/status');
    const data = await resp.json();
    wxState.accounts = data.accounts || [];
    wxState.activeId = data.active_id || '';
    wxState.process = data.process || {};
    renderWxHeader();
    await reloadWxActiveAccountUI();
  } catch (e) {
    console.error(e);
  }
}

async function reloadWxActiveAccountUI() {
  wxState.currentTalker = '';
  wxState.currentName = '';
  wxState.currentOffset = 0;
  renderWxHeader();
  const acc = wxActiveAccount();
  if (acc && acc.has_decrypted) {
    await loadWxSessions();
  } else {
    wxState.sessionsCount = 0;
    document.getElementById('wxSessionList').innerHTML = '';
    document.getElementById('wxSessionCount').textContent = '0 个会话';
  }
  renderWxEmptyOrChat();
  updateOverviewDashboard();
}

async function onWxAccountChange(aid) {
  if (!aid) return;
  const resp = await fetch('/api/wechat/accounts/select', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: aid}),
  });
  const data = await resp.json();
  wxState.accounts = data.accounts || [];
  wxState.activeId = data.active_id || '';
  wxState.process = data.process || {};
  await reloadWxActiveAccountUI();
}

async function addWxFolder() {
  if (state.hasNativeDialogs) {
    const resp = await fetch('/api/wechat/accounts/browse', {method: 'POST'});
    const data = await resp.json();
    if (data.cancelled) return;
    if (data.success) {
      wxState.accounts = data.accounts || [];
      wxState.activeId = data.active_id || '';
      wxState.process = data.process || {};
      showToast(data.message);
      await reloadWxActiveAccountUI();
      switchView('wechat');
    } else {
      showToast(data.message || '添加失败');
    }
  } else {
    document.getElementById('wxCustomPathInput').value = '';
    document.getElementById('wxCustomPathModal').classList.add('show');
    setTimeout(() => document.getElementById('wxCustomPathInput').focus(), 50);
  }
}

function closeWxCustomPathModal() {
  document.getElementById('wxCustomPathModal').classList.remove('show');
}

async function submitWxCustomPath() {
  const p = document.getElementById('wxCustomPathInput').value.trim();
  if (!p) return;
  const resp = await fetch('/api/wechat/accounts/add', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({path: p}),
  });
  const data = await resp.json();
  if (data.success) {
    closeWxCustomPathModal();
    wxState.accounts = data.accounts || [];
    wxState.activeId = data.active_id || '';
    wxState.process = data.process || {};
    showToast(data.message);
    await reloadWxActiveAccountUI();
    switchView('wechat');
  } else {
    showToast(data.message || '路径无效');
  }
}

function openWxKeyModal() {
  document.getElementById('wxManualKeyInput').value = '';
  document.getElementById('wxImageKeyInput').value = '';
  document.getElementById('wxKeyModal').classList.add('show');
}

function closeWxKeyModal() {
  document.getElementById('wxKeyModal').classList.remove('show');
}

async function submitWxManualKey() {
  const key = document.getElementById('wxManualKeyInput').value.trim();
  const image_key = document.getElementById('wxImageKeyInput').value.trim();
  const resp = await fetch('/api/wechat/accounts/key', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: wxState.activeId, key, image_key}),
  });
  const data = await resp.json();
  showToast(data.message || (data.success ? '已保存' : '保存失败'));
  if (data.success) {
    closeWxKeyModal();
    wxState.accounts = data.accounts || [];
    wxState.activeId = data.active_id || '';
    renderWxHeader();
  }
}

async function startWxDecrypt(forceRescan = false) {
  const acc = wxActiveAccount();
  if (!acc) return;
  const resp = await fetch('/api/wechat/decrypt', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: acc.id, force_rescan: forceRescan}),
  });
  const data = await resp.json();
  if (!data.started) {
    showToast(data.message || '无法启动解密');
    return;
  }
  showWxProgress(data.task.message || '正在解密微信数据库...', 'running');
  pollTask();
}

function setWxTypeFilter(t) {
  wxState.typeFilter = t;
  document.getElementById('wxFilterAll').classList.toggle('active', t === '');
  document.getElementById('wxFilterPrivate').classList.toggle('active', t === 'private');
  document.getElementById('wxFilterGroup').classList.toggle('active', t === 'group');
  loadWxSessions();
}

function debounceWxSessionSearch() {
  clearTimeout(wxState.sessionTimer);
  wxState.sessionTimer = setTimeout(loadWxSessions, 220);
}

let wxSessionReqSeq = 0;
async function loadWxSessions() {
  const seq = ++wxSessionReqSeq;
  const kw = document.getElementById('wxSessionSearch').value.trim();
  const params = new URLSearchParams({limit: 500});
  if (kw) params.set('keyword', kw);
  if (wxState.typeFilter) params.set('type', wxState.typeFilter);
  const resp = await fetch('/api/wechat/sessions?' + params);
  const data = await resp.json();
  if (seq !== wxSessionReqSeq) return;
  const list = document.getElementById('wxSessionList');
  const sessions = data.sessions || [];
  if (!kw && !wxState.typeFilter) wxState.sessionsCount = data.total || sessions.length;
  document.getElementById('wxSessionCount').textContent = `${data.total || sessions.length} 个会话`;
  if (!sessions.length) {
    list.innerHTML = '<div style="text-align:center;padding:24px;color:var(--subtle);font-size:12.5px;">暂无微信会话</div>';
    return;
  }
  list.innerHTML = sessions.map(s => {
    const label = s.name || s.username;
    return `
      <div class="session-item ${s.username === wxState.currentTalker ? 'active' : ''}"
           data-talker="${escapeHtml(s.username)}"
           data-name="${escapeHtml(label)}"
           data-type="${escapeHtml(s.type || '')}"
           onclick="selectWxSessionEl(this)">
        <div class="avatar" style="background:${hashColor(label)};">${escapeHtml(avatarChar(label))}</div>
        <div class="session-body">
          <div class="session-name">${escapeHtml(label)}</div>
          <div class="session-meta">
            <span class="session-type">${s.type === 'group' ? '群聊' : '单聊'}</span>
            <span class="session-time">${s.last_time ? formatTime(s.last_time) : ''}</span>
          </div>
        </div>
      </div>`;
  }).join('');
  updateOverviewDashboard();
}

function selectWxSessionEl(el) {
  selectWxSession(el.dataset.talker, el.dataset.name, el.dataset.type);
}

async function selectWxSession(talker, name, type) {
  wxState.currentTalker = talker;
  wxState.currentName = name || talker;
  wxState.currentType = type || '';
  wxState.currentOffset = 0;
  document.getElementById('wxMsgSearchInput').value = '';
  document.querySelectorAll('#wxSessionList .session-item').forEach(el => el.classList.toggle('active', el.dataset.talker === talker));
  document.getElementById('wxChatTitle').textContent = wxState.currentName;
  document.getElementById('wxChatBadge').textContent = (type === 'group' ? '群聊' : '单聊') + ' · ' + talker;
  renderWxEmptyOrChat();
  document.getElementById('wxMessageArea').innerHTML = '<div style="text-align:center;color:var(--subtle);padding:20px;">加载中...</div>';
  await loadWxMessages(talker, true);
}

function renderWxMessageHtml(m) {
  const sender = m.sender_name || (m.is_sender ? '我' : '');
  const tname = m.type_name || '';
  const hideTag = !tname || tname === '文本' || tname === '引用消息' || tname === '文件' || tname === '聊天记录';
  const tag = hideTag ? '' : `<span class="msg-type-tag">${escapeHtml(tname)}</span>`;
  const avHtml = `<div class="msg-avatar" style="background:${hashColor(sender || 'W')};">${escapeHtml(avatarChar(sender || '微'))}</div>`;

  if (m.forward_record && m.forward_record.items && m.forward_record.items.length) {
    const fid = 'fwd_' + (++forwardRecordSeq);
    forwardRecordsCache[fid] = m.forward_record;
    const prevHtml = m.forward_record.items.slice(0, 3).map(it => {
      const seg = it.text || (it.files && it.files[0] ? ('[文件] ' + it.files[0].file_name) : '[消息]');
      return `<div>${escapeHtml(it.sender_name || '')}: ${escapeHtml(seg)}</div>`;
    }).join('');
    return `<div class="msg-row">
      ${avHtml}
      <div class="msg">
        <div class="msg-meta">${sender ? `<span class="msg-sender">${escapeHtml(sender)}</span>` : ''}<span class="msg-time">${escapeHtml(m.time || '')}</span></div>
        <div class="forward-card" onclick="openForwardModal('${fid}')">
          <div class="forward-card-title">${escapeHtml(m.forward_record.title || '聊天记录')}</div>
          <div class="forward-card-preview">${prevHtml}</div>
          <div class="forward-card-foot">
            <span>聊天记录 · 共 ${m.forward_record.count || m.forward_record.items.length} 条</span>
            <span>点击查看详情 →</span>
          </div>
        </div>
      </div>
    </div>`;
  }

  const blocks = [];
  if (m.quote && m.quote.text) {
    blocks.push(`<div class="quote-box"><div class="quote-sender">${escapeHtml(m.quote.sender || '')}：</div><div>${linkifyText(m.quote.text)}</div></div>`);
  }
  if (m.media_kind === 'image' && m.media_path) {
    const src = '/api/wechat/media?path=' + encodeURIComponent(m.media_path);
    blocks.push(renderAuthImgTag(src, 'loading="lazy" onclick="openLightbox(this.src)" title="点击放大查看"'));
  } else if (m.media_kind === 'file' || m.file_name) {
    blocks.push(renderFileCardHtml(m.file_name || '未知文件', m.file_size || 0, m.media_path || '', 'wechat', !!(m.local_available && m.media_path)));
  } else if (m.link && m.link.url) {
    blocks.push(`<div><a href="javascript:void(0)" class="forward-doc-link" onclick="openExternalUrl('${escapeHtml(m.link.url)}')">🔗 ${escapeHtml(m.link.title || m.link.url)}</a></div>`);
    if (m.link.desc) blocks.push(`<div style="font-size:12px;color:var(--muted);">${escapeHtml(m.link.desc)}</div>`);
  } else if (m.content) {
    blocks.push(`<div>${linkifyText(m.content)}</div>`);
  }

  const body = blocks.join('') || '<i style="color:var(--subtle)">[空消息]</i>';
  return `<div class="msg-row">
    ${avHtml}
    <div class="msg">
      <div class="msg-meta">${sender ? `<span class="msg-sender">${escapeHtml(sender)}</span>` : ''}<span class="msg-time">${escapeHtml(m.time || '')}</span></div>
      <div class="msg-bubble ${m.is_sender ? 'self-wx' : ''}">${body}${tag}</div>
    </div>
  </div>`;
}

async function loadWxMessages(talker, reset = false) {
  if (reset) wxState.currentOffset = 0;
  const params = new URLSearchParams({talker, limit: 50, offset: wxState.currentOffset});
  const resp = await fetch('/api/wechat/messages?' + params);
  const data = await resp.json();
  const area = document.getElementById('wxMessageArea');
  if (reset) area.innerHTML = '';
  const msgs = data.messages || [];
  const html = msgs.map(renderWxMessageHtml).join('');
  if (msgs.length === 0 && wxState.currentOffset === 0) {
    area.innerHTML = '<div style="text-align:center;color:var(--subtle);padding:24px;">暂无消息</div>';
  } else {
    const oldLoadMore = area.querySelector('.load-more');
    if (oldLoadMore) oldLoadMore.remove();
    if (wxState.currentOffset === 0) area.innerHTML = html;
    else area.insertAdjacentHTML('afterbegin', html);
    if (wxState.currentOffset + msgs.length < (data.total || 0)) {
      area.insertAdjacentHTML('afterbegin', '<div class="load-more"><button class="btn btn-sm" onclick="loadWxMore()">加载更早消息</button></div>');
    }
  }
  if (reset) area.scrollTop = area.scrollHeight;
  wxState.currentOffset += msgs.length;
}

function loadWxMore() {
  if (wxState.currentTalker) loadWxMessages(wxState.currentTalker, false);
}

function debounceWxMsgSearch() {
  clearTimeout(wxState.msgSearchTimer);
  wxState.msgSearchTimer = setTimeout(runWxMsgSearch, 300);
}

async function runWxMsgSearch() {
  if (!wxState.currentTalker) return;
  const q = document.getElementById('wxMsgSearchInput').value.trim();
  if (!q) {
    await loadWxMessages(wxState.currentTalker, true);
    return;
  }
  const params = new URLSearchParams({q, talker: wxState.currentTalker, limit: 100});
  const resp = await fetch('/api/wechat/search?' + params);
  const data = await resp.json();
  const area = document.getElementById('wxMessageArea');
  const results = data.results || [];
  if (!results.length) {
    area.innerHTML = `<div style="text-align:center;color:var(--subtle);padding:24px;">未找到包含 “${escapeHtml(q)}” 的消息</div>`;
    return;
  }
  area.innerHTML = `<div style="font-size:12px;color:var(--muted);margin-bottom:4px;">找到 ${results.length} 条匹配消息</div>`
    + results.map(renderWxMessageHtml).join('');
}

async function exportWxCurrent() {
  if (!wxState.currentTalker) return;
  const fmt = document.getElementById('wxExportFormat').value || 'zip';
  showToast('正在生成 ' + fmt.toUpperCase() + ' 导出文件...');
  const resp = await fetch('/api/wechat/export-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({talker: wxState.currentTalker, name: wxState.currentName, format: fmt}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast('已导出至：' + data.path);
    return;
  }
  if (data.fallback_download) {
    const dlUrl = '/api/wechat/export?talker=' + encodeURIComponent(wxState.currentTalker)
      + '&name=' + encodeURIComponent(wxState.currentName)
      + '&format=' + encodeURIComponent(fmt);
    const ext = fmt === 'markdown' ? 'md' : fmt;
    await downloadWithSessionToken(dlUrl, (wxState.currentName || 'wechat') + '.' + ext);
    return;
  }
  showToast(data.error || '导出失败');
}

async function exportWxBundle(currentOnly = false) {
  const payload = {
    formats: ['json', 'csv', 'html', 'markdown'],
    include_media: true,
    create_zip: true,
  };
  if (currentOnly) {
    if (!wxState.currentTalker) return;
    payload.talkers = [wxState.currentTalker];
  }
  const resp = await fetch('/api/wechat/export-bundle', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (!data.started) {
    showToast(data.message || data.error || '无法启动导出');
    return;
  }
  showWxProgress(data.task.message || '正在批量导出微信聊天记录...', 'running');
  pollTask();
}

function renderStatsModalBody(st, barColor) {
  const sendersHtml = (st.top_senders || []).map(x => `<div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid var(--border);"><span>${escapeHtml(x.name)}</span><strong>${x.count} 条</strong></div>`).join('');
  const typesHtml = (st.type_distribution || []).map(x => `<span class="tag">${escapeHtml(x.type)} ${x.count}</span>`).join(' ');
  const maxHr = Math.max(1, ...(st.hourly_distribution || [1]));
  const barsHtml = (st.hourly_distribution || []).map((v, h) => {
    const pct = Math.round((v / maxHr) * 100);
    return `<div title="${h}时: ${v}条" style="flex:1;display:flex;flex-direction:column;align-items:center;gap:2px;">
      <div style="width:100%;height:64px;display:flex;align-items:flex-end;">
        <div style="width:100%;height:${Math.max(2, pct)}%;background:${barColor};border-radius:3px 3px 0 0;"></div>
      </div>
      <span style="font-size:10px;color:var(--subtle);">${h % 3 === 0 ? h : ''}</span>
    </div>`;
  }).join('');
  return `
    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px;">
      <div class="forward-item"><div style="font-size:11.5px;color:var(--muted);">总消息数</div><div style="font-size:20px;font-weight:700;margin-top:4px;color:var(--text);">${st.total_messages}</div></div>
      <div class="forward-item"><div style="font-size:11.5px;color:var(--muted);">活跃天数</div><div style="font-size:20px;font-weight:700;margin-top:4px;color:var(--text);">${st.active_days} 天</div></div>
      <div class="forward-item"><div style="font-size:11.5px;color:var(--muted);">最活跃时段</div><div style="font-size:15px;font-weight:700;margin-top:6px;color:var(--text);">${escapeHtml(st.peak_hour || '-')}</div></div>
      <div class="forward-item"><div style="font-size:11.5px;color:var(--muted);">最热闹的一天</div><div style="font-size:12.5px;font-weight:700;margin-top:6px;color:var(--text);">${st.busiest_day ? (escapeHtml(st.busiest_day.date) + ' (' + st.busiest_day.count + '条)') : '-'}</div></div>
    </div>
    <div class="forward-item">
      <div style="font-weight:600;margin-bottom:4px;color:var(--text);">时间跨度</div>
      <div style="font-size:12.5px;color:var(--muted);">${escapeHtml(st.first_time || '-')} 至 ${escapeHtml(st.last_time || '-')}</div>
    </div>
    <div class="forward-item">
      <div style="font-weight:600;margin-bottom:8px;color:var(--text);">24 小时活跃分布</div>
      <div style="display:flex;gap:3px;align-items:flex-end;">${barsHtml}</div>
    </div>
    <div class="forward-item">
      <div style="font-weight:600;margin-bottom:8px;color:var(--text);">消息类型分布</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;">${typesHtml}</div>
    </div>
    <div class="forward-item">
      <div style="font-weight:600;margin-bottom:6px;color:var(--text);">发言排行 Top 15</div>
      <div style="font-size:12.5px;color:var(--text-2);">${sendersHtml || '暂无数据'}</div>
    </div>`;
}

async function openWxStatsModal() {
  if (!wxState.currentTalker) return;
  document.getElementById('wxStatsTitle').textContent = '微信统计报告 · ' + wxState.currentName;
  document.getElementById('wxStatsBody').innerHTML = '<div style="text-align:center;padding:24px;color:var(--subtle);">正在统计分析全部消息...</div>';
  document.getElementById('wxStatsModal').classList.add('show');
  try {
    const resp = await fetch('/api/wechat/stats?talker=' + encodeURIComponent(wxState.currentTalker));
    const data = await resp.json();
    if (!data.success) {
      document.getElementById('wxStatsBody').innerHTML = `<div style="color:var(--danger);">${escapeHtml(data.error || '统计失败')}</div>`;
      return;
    }
    document.getElementById('wxStatsBody').innerHTML = renderStatsModalBody(data.stats, '#10b981');
  } catch (e) {
    document.getElementById('wxStatsBody').innerHTML = `<div style="color:var(--danger);">统计异常：${escapeHtml(String(e))}</div>`;
  }
}

function closeWxStatsModal() {
  document.getElementById('wxStatsModal').classList.remove('show');
}

/* ================================================================
   QQ (NTQQ) Decryption, Browsing, Stats & Multi-format Export
   ================================================================ */
let qqState = {
  loadedOnce: false,
  accounts: [],
  activeId: '',
  install: {},
  typeFilter: '',
  sessionsCount: 0,
  currentSessionId: '',
  currentName: '',
  currentType: '',
  currentOffset: 0,
  sessionTimer: null,
  msgSearchTimer: null,
};

function qqActiveAccount() {
  return qqState.accounts.find(a => a.id === qqState.activeId) || null;
}

function showQqProgress(msg, type = 'running') {
  const bar = document.getElementById('qqProgressBar');
  const sp = document.getElementById('qqProgressSpinner');
  const text = document.getElementById('qqProgressMsg');
  bar.className = 'progress-bar-wrap show' + (type === 'success' ? ' success' : type === 'error' ? ' error' : '');
  sp.style.display = type === 'running' ? 'block' : 'none';
  text.textContent = msg;
}

function hideQqProgress() {
  document.getElementById('qqProgressBar').classList.remove('show');
}

function renderQqHeader() {
  const sel = document.getElementById('qqAccountSelect');
  if (!qqState.accounts.length) {
    sel.innerHTML = '<option value="">未检测到 NTQQ 目录（点击 + 目录添加）</option>';
  } else {
    sel.innerHTML = qqState.accounts.map(a => {
      const dec = a.has_decrypted ? '' : (a.has_key ? ' (已配密钥)' : ' (待配密钥)');
      return `<option value="${escapeHtml(a.id)}" ${a.id === qqState.activeId ? 'selected' : ''}>${escapeHtml(a.display_name)}${dec}</option>`;
    }).join('');
  }
  const inst = qqState.install || {};
  const pill = document.getElementById('qqStatusPill');
  const ptxt = document.getElementById('qqStatusPillText');
  pill.classList.toggle('online', !!(inst.running || inst.ntqq_installed));
  if (inst.running) ptxt.textContent = 'QQ 运行中';
  else if (inst.ntqq_installed) ptxt.textContent = '已检测到 QQNT';
  else ptxt.textContent = '离线模式(可输密钥)';

  const acc = qqActiveAccount();
  document.getElementById('qqDecryptBtn').disabled = !acc;
  document.getElementById('qqExtractKeyBtn').disabled = !acc;
  document.getElementById('qqExportAllBtn').disabled = !(acc && acc.has_decrypted);
  if (acc) {
    document.getElementById('qqDecryptBtn').textContent = acc.has_decrypted ? '刷新最新数据' : '解密数据库';
    document.getElementById('qqDecryptedTag').textContent = acc.decrypted_mtime
      ? ('更新: ' + formatTime(acc.decrypted_mtime))
      : (acc.has_key ? '密钥就绪' : '未解密');
  } else {
    document.getElementById('qqDecryptedTag').textContent = '';
  }
  renderSettingsQqAccounts();
  updateSidebarAndOverviewIndicators();
}

function renderSettingsQqAccounts() {
  const el = document.getElementById('settingsQqAccountList');
  if (!el) return;
  if (!qqState.accounts.length) {
    el.innerHTML = '<div style="font-size:12.5px;color:var(--muted);">暂未检测到本地 NTQQ 数据目录，请点击上方“+ 添加 QQ 目录”。</div>';
    return;
  }
  el.innerHTML = qqState.accounts.map(a => {
    const isAct = a.id === qqState.activeId;
    const tags = ['<span class="tag blue">NTQQ</span>'];
    if (a.has_decrypted) tags.push(`<span class="tag green">已解密 · ${formatTime(a.decrypted_mtime)}</span>`);
    else tags.push('<span class="tag amber">未解密</span>');
    if (a.has_key) tags.push('<span class="tag green">已缓存密钥</span>');
    return `
      <div class="acc-row ${isAct ? 'active-acc' : ''}">
        <div class="acc-info">
          <div class="acc-title">${escapeHtml(a.display_name)}</div>
          <div class="acc-sub">目录: ${escapeHtml(a.data_dir || a.id)}</div>
          <div class="acc-tags">${tags.join('')}</div>
        </div>
        <div class="acc-btns">
          <button class="btn btn-sm ${isAct ? 'btn-primary' : ''}" onclick="selectQqAndGo('${escapeHtml(a.id)}')">${isAct ? '当前查看' : '切换'}</button>
          <button class="btn btn-sm" onclick="startQqDecryptFor('${escapeHtml(a.id)}')">解密/刷新</button>
          ${a.has_decrypted ? `<button class="btn btn-sm btn-danger" onclick="clearQqCache('${escapeHtml(a.id)}')">清缓存</button>` : ''}
        </div>
      </div>`;
  }).join('');
}

async function selectQqAndGo(aid) {
  await onQqAccountChange(aid);
  switchView('qq');
}

async function scanQqAccounts() {
  const resp = await fetch('/api/qq/scan', {method: 'POST'});
  const data = await resp.json();
  qqState.accounts = data.accounts || [];
  qqState.activeId = data.active_id || '';
  qqState.install = data.install || {};
  renderQqHeader();
  await reloadQqActiveAccountUI();
  showToast(`已探测到 ${qqState.accounts.length} 个 QQ 账号目录`);
}

async function startQqDecryptFor(aid) {
  await onQqAccountChange(aid);
  switchView('qq');
  await startQqDecrypt();
}

async function clearQqCache(aid) {
  if (!confirm('确认清除该 QQ 账号的本地已解密数据库与缓存吗？（不影响 QQ 原始数据）')) return;
  const resp = await fetch('/api/qq/accounts/clear-cache', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: aid}),
  });
  const data = await resp.json();
  if (data.success) {
    qqState.accounts = data.accounts || [];
    qqState.activeId = data.active_id || '';
    renderQqHeader();
    await reloadQqActiveAccountUI();
    showToast('已清除 QQ 解密缓存');
  }
}

function renderQqEmptyOrChat() {
  const acc = qqActiveAccount();
  const empty = document.getElementById('qqEmptyPanel');
  const chat = document.getElementById('qqChatPanel');
  if (!acc) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    empty.innerHTML = `
      <div class="onboarding-card">
        <h3>未检测到本地 NTQQ 数据库</h3>
        <p>请确认本机 <code>Documents\\Tencent Files\\&lt;QQ号&gt;\\nt_qq\\nt_db\\nt_msg.db</code> 存在，或点击顶部【+ 目录】选择 QQ 数据目录（也支持直接导入已解密的明文 <code>nt_msg.db</code> 目录）。</p>
        <div class="onboarding-actions">
          <button class="btn btn-primary" onclick="addQqFolder()">选择 QQ 目录</button>
          <button class="btn" onclick="scanQqAccounts()">重新探测</button>
        </div>
      </div>`;
    return;
  }
  if (!acc.has_decrypted) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    const walInfo = acc.wal_kb > 4 ? `（含 ${Math.round(acc.wal_kb)} KB WAL 增量）` : '';
    const keyTip = acc.has_key
      ? `已检测到本地密钥或明文库${walInfo}，点击下方【解密数据库】即可去除 1024 字节头、合并 WAL 并解析 40800 消息体。`
      : t(
        `NTQQ 数据库（${escapeHtml(acc.hmac_algorithm || 'HMAC_SHA1')}${walInfo}）需要密钥：保持当前账号在 QQ 登录即可点击【自动提取密钥】秒速扫描内存（无需重启 QQ），或点击【手动输入密钥】粘贴 16 位密钥后解密。`,
        `NTQQ database (${escapeHtml(acc.hmac_algorithm || 'HMAC_SHA1')}${walInfo}) requires a key: keep QQ signed in and click [Auto Extract Key] for instant read-only memory scan (no restart), or paste your 16-char key manually.`
      );
    empty.innerHTML = `
      <div class="onboarding-card">
        <h3>${escapeHtml(acc.display_name)}</h3>
        <p>${keyTip}</p>
        <div class="onboarding-actions">
          ${acc.has_key ? '<button class="btn btn-primary" onclick="startQqDecrypt()">立即解密数据库</button>' : ''}
          <button class="btn ${acc.has_key ? '' : 'btn-primary'}" onclick="openQqKeyModal()">手动输入密钥</button>
          <button class="btn" onclick="startQqExtractKey()">自动提取密钥 (QQNT)</button>
        </div>
      </div>`;
    return;
  }
  if (!qqState.currentSessionId) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    empty.innerHTML = '<div style="font-size:13.5px;color:var(--subtle);">← 从左侧选择一个 QQ 会话查看消息或导出（支持 HTML / Markdown / JSON / CSV / TXT / ZIP）</div>';
    return;
  }
  empty.style.display = 'none';
  chat.style.display = 'flex';
}

async function loadQqStatus() {
  qqState.loadedOnce = true;
  try {
    const resp = await fetch('/api/qq/status');
    const data = await resp.json();
    qqState.accounts = data.accounts || [];
    qqState.activeId = data.active_id || '';
    qqState.install = data.install || {};
    renderQqHeader();
    await reloadQqActiveAccountUI();
  } catch (e) {
    console.error(e);
  }
}

async function reloadQqActiveAccountUI() {
  qqState.currentSessionId = '';
  qqState.currentName = '';
  qqState.currentOffset = 0;
  renderQqHeader();
  const acc = qqActiveAccount();
  if (acc && acc.has_decrypted) {
    await loadQqSessions();
  } else {
    qqState.sessionsCount = 0;
    document.getElementById('qqSessionList').innerHTML = '';
    document.getElementById('qqSessionCount').textContent = '0 个会话';
  }
  renderQqEmptyOrChat();
  updateOverviewDashboard();
}

async function onQqAccountChange(aid) {
  if (!aid) return;
  const resp = await fetch('/api/qq/accounts/select', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: aid}),
  });
  const data = await resp.json();
  qqState.accounts = data.accounts || [];
  qqState.activeId = data.active_id || '';
  qqState.install = data.install || {};
  await reloadQqActiveAccountUI();
}

async function addQqFolder() {
  if (state.hasNativeDialogs) {
    const resp = await fetch('/api/qq/accounts/browse', {method: 'POST'});
    const data = await resp.json();
    if (data.cancelled) return;
    if (data.success) {
      qqState.accounts = data.accounts || [];
      qqState.activeId = data.active_id || '';
      qqState.install = data.install || {};
      showToast(data.message);
      await reloadQqActiveAccountUI();
      switchView('qq');
    } else {
      showToast(data.message || '添加失败');
    }
  } else {
    document.getElementById('qqCustomPathInput').value = '';
    document.getElementById('qqCustomPathModal').classList.add('show');
    setTimeout(() => document.getElementById('qqCustomPathInput').focus(), 50);
  }
}

function closeQqCustomPathModal() {
  document.getElementById('qqCustomPathModal').classList.remove('show');
}

async function submitQqCustomPath() {
  const p = document.getElementById('qqCustomPathInput').value.trim();
  if (!p) return;
  const resp = await fetch('/api/qq/accounts/add', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({path: p}),
  });
  const data = await resp.json();
  if (data.success) {
    closeQqCustomPathModal();
    qqState.accounts = data.accounts || [];
    qqState.activeId = data.active_id || '';
    qqState.install = data.install || {};
    showToast(data.message);
    await reloadQqActiveAccountUI();
    switchView('qq');
  } else {
    showToast(data.message || '路径无效');
  }
}

function openQqKeyModal() {
  document.getElementById('qqManualKeyInput').value = '';
  document.getElementById('qqKeyModal').classList.add('show');
  setTimeout(() => document.getElementById('qqManualKeyInput').focus(), 50);
}

function closeQqKeyModal() {
  document.getElementById('qqKeyModal').classList.remove('show');
}

async function submitQqKey() {
  const key = document.getElementById('qqManualKeyInput').value.trim();
  if (!key) return;
  const resp = await fetch('/api/qq/accounts/key', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: qqState.activeId, key}),
  });
  const data = await resp.json();
  showToast(data.message || (data.success ? '密钥校验通过并已保存' : '密钥无效'));
  if (data.success) {
    closeQqKeyModal();
    qqState.accounts = data.accounts || [];
    qqState.activeId = data.active_id || '';
    renderQqHeader();
    renderQqEmptyOrChat();
  }
}

async function startQqExtractKey() {
  const acc = qqActiveAccount();
  if (!acc) return;
  const resp = await fetch('/api/qq/extract-key', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: acc.id}),
  });
  const data = await resp.json();
  if (!data.started) {
    showToast(data.message || '无法启动提取');
    return;
  }
  showQqProgress(data.task.message || '正在从运行中的 QQ 进程只读扫描密钥...', 'running');
  pollTask();
}

async function startQqDecrypt() {
  const acc = qqActiveAccount();
  if (!acc) return;
  const resp = await fetch('/api/qq/decrypt', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: acc.id}),
  });
  const data = await resp.json();
  if (!data.started) {
    showToast(data.message || '无法启动解密');
    return;
  }
  showQqProgress(data.task.message || '正在解密 NTQQ 数据库...', 'running');
  pollTask();
}

function setQqTypeFilter(t) {
  qqState.typeFilter = t;
  document.getElementById('qqFilterAll').classList.toggle('active', t === '');
  document.getElementById('qqFilterPrivate').classList.toggle('active', t === 'private');
  document.getElementById('qqFilterGroup').classList.toggle('active', t === 'group');
  loadQqSessions();
}

function debounceQqSessionSearch() {
  clearTimeout(qqState.sessionTimer);
  qqState.sessionTimer = setTimeout(loadQqSessions, 220);
}

let qqSessionReqSeq = 0;
async function loadQqSessions() {
  const seq = ++qqSessionReqSeq;
  const kw = document.getElementById('qqSessionSearch').value.trim();
  const params = new URLSearchParams({limit: 500});
  if (kw) params.set('keyword', kw);
  if (qqState.typeFilter) params.set('type', qqState.typeFilter);
  const resp = await fetch('/api/qq/sessions?' + params);
  const data = await resp.json();
  if (seq !== qqSessionReqSeq) return;
  const list = document.getElementById('qqSessionList');
  const sessions = data.sessions || [];
  if (!kw && !qqState.typeFilter) qqState.sessionsCount = data.total || sessions.length;
  document.getElementById('qqSessionCount').textContent = `${data.total || sessions.length} 个会话`;
  if (!sessions.length) {
    list.innerHTML = '<div style="text-align:center;padding:24px;color:var(--subtle);font-size:12.5px;">暂无 QQ 会话</div>';
    return;
  }
  list.innerHTML = sessions.map(s => {
    const label = s.name || s.peer_id;
    return `
      <div class="session-item ${s.session_id === qqState.currentSessionId ? 'active' : ''}"
           data-sid="${escapeHtml(s.session_id)}"
           data-name="${escapeHtml(label)}"
           data-type="${escapeHtml(s.type || '')}"
           onclick="selectQqSessionEl(this)">
        <div class="avatar" style="background:${hashColor(label)};">${escapeHtml(avatarChar(label))}</div>
        <div class="session-body">
          <div class="session-name">${escapeHtml(label)}</div>
          <div class="session-meta">
            <span class="session-type">${s.type === 'group' ? '群聊' : '单聊'} · ${s.message_count || 0}条</span>
            <span class="session-time">${s.last_time ? formatTime(s.last_time) : ''}</span>
          </div>
        </div>
      </div>`;
  }).join('');
  updateOverviewDashboard();
}

function selectQqSessionEl(el) {
  selectQqSession(el.dataset.sid, el.dataset.name, el.dataset.type);
}

async function selectQqSession(sid, name, type) {
  qqState.currentSessionId = sid;
  qqState.currentName = name || sid;
  qqState.currentType = type || '';
  qqState.currentOffset = 0;
  document.getElementById('qqMsgSearchInput').value = '';
  document.querySelectorAll('#qqSessionList .session-item').forEach(el => el.classList.toggle('active', el.dataset.sid === sid));
  document.getElementById('qqChatTitle').textContent = qqState.currentName;
  document.getElementById('qqChatBadge').textContent = (type === 'group' ? '群聊' : '单聊') + ' · ' + sid;
  renderQqEmptyOrChat();
  document.getElementById('qqMessageArea').innerHTML = '<div style="text-align:center;color:var(--subtle);padding:20px;">加载中...</div>';
  await loadQqMessages(sid, true);
}

function renderQqMessageHtml(m) {
  const sender = m.sender_name || (m.is_sender ? '我' : '');
  const tname = m.type_name || '';
  const hideTag = !tname || tname === '文本' || tname === '消息' || tname === '文件' || tname === '聊天记录';
  const tag = hideTag ? '' : `<span class="msg-type-tag">${escapeHtml(tname)}</span>`;
  const avHtml = `<div class="msg-avatar" style="background:${hashColor(sender || 'Q')};">${escapeHtml(avatarChar(sender || 'Q'))}</div>`;

  if (m.forward_record && m.forward_record.items && m.forward_record.items.length) {
    const fid = 'fwd_' + (++forwardRecordSeq);
    forwardRecordsCache[fid] = m.forward_record;
    const prevHtml = m.forward_record.items.slice(0, 3).map(it => `<div>${escapeHtml(it.text || '[消息]')}</div>`).join('');
    return `<div class="msg-row">
      ${avHtml}
      <div class="msg">
        <div class="msg-meta">${sender ? `<span class="msg-sender">${escapeHtml(sender)}</span>` : ''}<span class="msg-time">${escapeHtml(m.time || '')}</span></div>
        <div class="forward-card" onclick="openForwardModal('${fid}')">
          <div class="forward-card-title">${escapeHtml(m.forward_record.title || '聊天记录')}</div>
          <div class="forward-card-preview">${prevHtml}</div>
          <div class="forward-card-foot">
            <span>聊天记录 · 共 ${m.forward_record.count || m.forward_record.items.length} 条</span>
            <span>点击查看详情 →</span>
          </div>
        </div>
      </div>
    </div>`;
  }

  const blocks = [];
  if (m.quote && m.quote.text) {
    blocks.push(`<div class="quote-box"><div class="quote-sender">${escapeHtml(m.quote.sender || '回复')}：</div><div>${linkifyText(m.quote.text)}</div></div>`);
  }
  if (m.images && m.images.length) {
    blocks.push('<div class="msg-images-grid">' + m.images.map(p => renderAuthImgTag(`/api/qq/media?path=${encodeURIComponent(p)}`, 'loading="lazy" onclick="openLightbox(this.src)" title="点击放大查看"')).join('') + '</div>');
  }
  for (const f of (m.files || [])) {
    blocks.push(renderFileCardHtml(f.file_name, f.file_size || 0, f.media_path || '', 'qq', !!(f.local_available && f.media_path)));
  }
  const cleanText = (m.content || '').trim();
  const redundant = (m.images && m.images.length && cleanText === '[图片]') || (m.files && m.files.length && cleanText.startsWith('[文件]'));
  if (cleanText && !redundant) {
    blocks.push(`<div>${linkifyText(cleanText)}</div>`);
  }

  const body = blocks.join('') || '<i style="color:var(--subtle)">[空消息]</i>';
  return `<div class="msg-row">
    ${avHtml}
    <div class="msg">
      <div class="msg-meta">${sender ? `<span class="msg-sender">${escapeHtml(sender)}</span>` : ''}<span class="msg-time">${escapeHtml(m.time || '')}</span></div>
      <div class="msg-bubble ${m.is_sender ? 'self-qq' : ''}">${body}${tag}</div>
    </div>
  </div>`;
}

async function loadQqMessages(sid, reset = false) {
  if (reset) qqState.currentOffset = 0;
  const params = new URLSearchParams({session_id: sid, limit: 50, offset: qqState.currentOffset});
  const resp = await fetch('/api/qq/messages?' + params);
  const data = await resp.json();
  const area = document.getElementById('qqMessageArea');
  if (reset) area.innerHTML = '';
  const msgs = data.messages || [];
  const html = msgs.map(renderQqMessageHtml).join('');
  if (msgs.length === 0 && qqState.currentOffset === 0) {
    area.innerHTML = '<div style="text-align:center;color:var(--subtle);padding:24px;">暂无消息</div>';
  } else {
    const oldLoadMore = area.querySelector('.load-more');
    if (oldLoadMore) oldLoadMore.remove();
    if (qqState.currentOffset === 0) area.innerHTML = html;
    else area.insertAdjacentHTML('afterbegin', html);
    if (qqState.currentOffset + msgs.length < (data.total || 0)) {
      area.insertAdjacentHTML('afterbegin', '<div class="load-more"><button class="btn btn-sm" onclick="loadQqMore()">加载更早消息</button></div>');
    }
  }
  if (reset) area.scrollTop = area.scrollHeight;
  qqState.currentOffset += msgs.length;
}

function loadQqMore() {
  if (qqState.currentSessionId) loadQqMessages(qqState.currentSessionId, false);
}

function debounceQqMsgSearch() {
  clearTimeout(qqState.msgSearchTimer);
  qqState.msgSearchTimer = setTimeout(runQqMsgSearch, 300);
}

async function runQqMsgSearch() {
  if (!qqState.currentSessionId) return;
  const q = document.getElementById('qqMsgSearchInput').value.trim();
  if (!q) {
    await loadQqMessages(qqState.currentSessionId, true);
    return;
  }
  const params = new URLSearchParams({q, session_id: qqState.currentSessionId, limit: 100});
  const resp = await fetch('/api/qq/search?' + params);
  const data = await resp.json();
  const area = document.getElementById('qqMessageArea');
  const results = data.results || [];
  if (!results.length) {
    area.innerHTML = `<div style="text-align:center;color:var(--subtle);padding:24px;">未找到包含 “${escapeHtml(q)}” 的消息</div>`;
    return;
  }
  area.innerHTML = `<div style="font-size:12px;color:var(--muted);margin-bottom:4px;">找到 ${results.length} 条匹配消息</div>`
    + results.map(renderQqMessageHtml).join('');
}

async function exportQqCurrent() {
  if (!qqState.currentSessionId) return;
  const fmt = document.getElementById('qqExportFormat').value || 'zip';
  showToast('正在生成 QQ ' + fmt.toUpperCase() + ' 导出文件...');
  const resp = await fetch('/api/qq/export-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({session_id: qqState.currentSessionId, name: qqState.currentName, format: fmt}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast('已导出至：' + data.path);
    return;
  }
  if (data.fallback_download) {
    const dlUrl = '/api/qq/export?session_id=' + encodeURIComponent(qqState.currentSessionId)
      + '&name=' + encodeURIComponent(qqState.currentName)
      + '&format=' + encodeURIComponent(fmt);
    const ext = fmt === 'markdown' ? 'md' : fmt;
    await downloadWithSessionToken(dlUrl, (qqState.currentName || 'qq') + '.' + ext);
    return;
  }
  showToast(data.error || '导出失败');
}

async function exportQqBundle(currentOnly = false) {
  const payload = {
    formats: ['json', 'csv', 'html', 'markdown'],
    include_media: true,
    create_zip: true,
  };
  if (currentOnly) {
    if (!qqState.currentSessionId) return;
    payload.session_ids = [qqState.currentSessionId];
  }
  const resp = await fetch('/api/qq/export-bundle', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (!data.started) {
    showToast(data.message || data.error || '无法启动导出');
    return;
  }
  showQqProgress(data.task.message || '正在批量导出 QQ 聊天记录...', 'running');
  pollTask();
}

async function openQqStatsModal() {
  if (!qqState.currentSessionId) return;
  document.getElementById('wxStatsTitle').textContent = 'QQ 会话统计 · ' + qqState.currentName;
  document.getElementById('wxStatsBody').innerHTML = '<div style="text-align:center;padding:24px;color:var(--subtle);">正在统计分析全部消息...</div>';
  document.getElementById('wxStatsModal').classList.add('show');
  try {
    const resp = await fetch('/api/qq/stats?session_id=' + encodeURIComponent(qqState.currentSessionId));
    const data = await resp.json();
    if (!data.success) {
      document.getElementById('wxStatsBody').innerHTML = `<div style="color:var(--danger);">${escapeHtml(data.error || '统计失败')}</div>`;
      return;
    }
    document.getElementById('wxStatsBody').innerHTML = renderStatsModalBody(data.stats, '#2563eb');
  } catch (e) {
    document.getElementById('wxStatsBody').innerHTML = `<div style="color:var(--danger);">统计异常：${escapeHtml(String(e))}</div>`;
  }
}

/* ================================================================
   QQ Mail Workbench Logic (IMAP4_SSL)
   ================================================================ */
let mailState = {
  loadedOnce: false,
  dataLoaded: false,
  loading: false,
  accounts: [],
  activeId: '',
  dpapiProtected: true,
  showingSetup: true,
  folders: [],
  currentFolderId: 'INBOX',
  currentFolderLabel: '收件箱',
  messages: [],
  nextLink: '',
  currentMsgId: '',
  currentDetail: null,
  detailCache: {},
  detailReqSeq: 0,
  bodyMode: 'html',
  searchTimer: null,
};

function formatIsoDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const now = new Date();
  const hhmm = d.toLocaleTimeString('zh-CN', {hour: '2-digit', minute: '2-digit'});
  if (d.toDateString() === now.toDateString()) return hhmm;
  return d.toLocaleDateString('zh-CN', {year: 'numeric', month: '2-digit', day: '2-digit'}) + ' ' + hhmm;
}

function formatBytes(sz) {
  if (!sz) return '0 B';
  if (sz < 1024) return sz + ' B';
  if (sz < 1024 * 1024) return (sz / 1024).toFixed(1) + ' KB';
  return (sz / 1024 / 1024).toFixed(1) + ' MB';
}

async function openExternalUrl(url) {
  if (!url) return;
  await fetch('/api/open-url', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({url}),
  });
}

function showMailProgress(msg, mode = 'running') {
  const bar = document.getElementById('mailProgressBar');
  const sp = document.getElementById('mailProgressSpinner');
  const txt = document.getElementById('mailProgressMsg');
  bar.classList.remove('error', 'success');
  if (mode === 'error') bar.classList.add('error');
  if (mode === 'success') bar.classList.add('success');
  sp.style.display = mode === 'running' ? 'block' : 'none';
  txt.textContent = msg;
  bar.classList.add('show');
}

function hideMailProgress() {
  document.getElementById('mailProgressBar').classList.remove('show');
}

function renderMailHeader() {
  const sel = document.getElementById('mailAccountSelect');
  const pill = document.getElementById('mailAuthPill');
  const pillTxt = document.getElementById('mailAuthPillText');
  const hasAcc = mailState.accounts.length > 0;

  if (!hasAcc) {
    sel.innerHTML = '<option value="">未连接 QQ 邮箱</option>';
    pill.classList.remove('online');
    pillTxt.textContent = '未连接';
  } else {
    sel.innerHTML = mailState.accounts.map(a =>
      `<option value="${escapeHtml(a.id)}" ${a.id === mailState.activeId ? 'selected' : ''}>${escapeHtml(a.display_name)} (${escapeHtml(a.email)})</option>`
    ).join('');
    pill.classList.add('online');
    pillTxt.textContent = 'IMAP SSL · 只读';
  }
  document.getElementById('mailRefreshBtn').disabled = !hasAcc;
  document.getElementById('mailCsvBtn').disabled = !hasAcc;
  document.getElementById('mailBatchBtn').disabled = !hasAcc;
  document.getElementById('backToMailBtn').style.display = hasAcc ? 'inline-flex' : 'none';
  renderSettingsMailAccounts();
  updateSidebarAndOverviewIndicators();
}

function renderSettingsMailAccounts() {
  const el = document.getElementById('settingsMailAccountList');
  if (!el) return;
  if (!mailState.accounts.length) {
    el.innerHTML = '<div style="font-size:12.5px;color:var(--muted);">尚未连接任何 QQ 邮箱。点击右上角“+ 添加 QQ 邮箱”或切换至左侧【QQ 邮箱 / IMAP】页登录。</div>';
    return;
  }
  el.innerHTML = mailState.accounts.map(a => {
    const isAct = a.id === mailState.activeId;
    const encTag = mailState.dpapiProtected ? '<span class="tag green">Windows DPAPI 加密存储</span>' : '<span class="tag">本地存储</span>';
    const hostTag = `<span class="tag blue">${escapeHtml(a.imap_host || 'imap.qq.com')}:${a.imap_port || 993}</span>`;
    return `
      <div class="acc-row ${isAct ? 'active-acc' : ''}">
        <div class="acc-info">
          <div class="acc-title">${escapeHtml(a.display_name)}</div>
          <div class="acc-sub">${escapeHtml(a.email)} &nbsp;|&nbsp; 添加于 ${formatTime(a.authorized_at)}</div>
          <div class="acc-tags">${encTag}${hostTag}</div>
        </div>
        <div class="acc-btns">
          <button class="btn btn-sm ${isAct ? 'btn-primary' : ''}" onclick="selectMailAndGo('${escapeHtml(a.id)}')">${isAct ? '当前邮箱' : '切换查看'}</button>
          <button class="btn btn-sm btn-danger" onclick="logoutMailAccount('${escapeHtml(a.id)}')">移除账号</button>
        </div>
      </div>
    `;
  }).join('');
}

function openMailSetup(show) {
  if (!show && !mailState.accounts.length) return;
  mailState.showingSetup = !!show;
  document.getElementById('mailSetupPanel').style.display = show ? 'block' : 'none';
  document.getElementById('mailClientPanel').style.display = show ? 'none' : 'flex';
}

function onQqMailPresetChange() {
  const preset = document.getElementById('qqMailPreset').value;
  document.getElementById('qqCustomImapRow').style.display = preset === 'custom' ? 'grid' : 'none';
}

async function copyText(txt) {
  try {
    await navigator.clipboard.writeText(txt);
    showToast('已复制到剪贴板');
  } catch (e) {
    showToast('请手动选中复制：' + txt);
  }
}

async function loadMailStatus(loadDataIfAuthorized = true) {
  try {
    const resp = await fetch('/api/mail/status');
    const data = await resp.json();
    mailState.loadedOnce = true;
    mailState.accounts = data.accounts || [];
    mailState.activeId = data.active_account_id || '';
    mailState.dpapiProtected = !!data.dpapi_protected;

    renderMailHeader();
    if (data.authorized) {
      openMailSetup(false);
      if (loadDataIfAuthorized) {
        await refreshMailView(true);
      }
    } else {
      openMailSetup(true);
    }
  } catch (e) {
    console.error(e);
  }
}

async function loginQqMail() {
  const email = document.getElementById('qqMailEmail').value.trim();
  const auth_code = document.getElementById('qqMailAuthCode').value.trim();
  const display_name = document.getElementById('qqMailDisplayName').value.trim();
  const preset = document.getElementById('qqMailPreset').value || 'qq';
  const imap_host = document.getElementById('qqImapHost').value.trim();
  const imap_port = parseInt(document.getElementById('qqImapPort').value || '993', 10);

  const box = document.getElementById('mailAuthStatusArea');
  const btn = document.getElementById('btnQqMailLogin');
  if (!email || !auth_code) {
    showToast('请填写邮箱地址和 16 位 IMAP 授权码');
    return;
  }

  btn.disabled = true;
  btn.textContent = '正在测试 IMAP 连接...';
  box.style.display = 'block';
  box.innerHTML = '<div class="device-code-box"><div style="display:flex;align-items:center;gap:10px;color:var(--primary-text);font-size:12.5px;"><div class="spinner"></div><span>正在连接 QQ 邮箱 IMAP 服务器并验证授权码...</span></div></div>';

  try {
    const resp = await fetch('/api/mail/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({email, auth_code, display_name, preset, imap_host, imap_port}),
    });
    const data = await resp.json();
    if (!data.success) {
      box.innerHTML = `<div class="device-code-box" style="background:var(--danger-soft);color:var(--danger-text);font-size:12.5px;">${escapeHtml(data.error || '登录失败')}</div>`;
      return;
    }
    document.getElementById('qqMailAuthCode').value = '';
    mailState.accounts = (data.status && data.status.accounts) || [];
    mailState.activeId = (data.status && data.status.active_account_id) || '';
    mailState.detailCache = {};
    mailState.dataLoaded = false;
    box.innerHTML = `<div class="device-code-box" style="background:var(--success-soft);color:var(--success-text);font-size:12.5px;">连接成功：${escapeHtml(email)}</div>`;
    renderMailHeader();
    showToast('QQ 邮箱连接成功：' + email);
    openMailSetup(false);
    await refreshMailView(false);
  } catch (e) {
    box.innerHTML = `<div class="device-code-box" style="background:var(--danger-soft);color:var(--danger-text);font-size:12.5px;">网络错误：${escapeHtml(e.message || e)}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = '测试连接并登录 QQ 邮箱';
  }
}

async function onMailAccountChange(accountId) {
  if (!accountId) return;
  const resp = await fetch('/api/mail/accounts/select', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: accountId}),
  });
  const data = await resp.json();
  if (data.success) {
    mailState.accounts = data.status.accounts || [];
    mailState.activeId = data.status.active_account_id || '';
    mailState.detailCache = {};
    mailState.dataLoaded = false;
    renderMailHeader();
    openMailSetup(false);
    await refreshMailView(true);
  }
}

async function selectMailAndGo(accountId) {
  switchView('mail');
  await onMailAccountChange(accountId);
}

async function logoutMailAccount(accountId) {
  if (!confirm('确认移除该 QQ 邮箱账号及本地加密授权码吗？')) return;
  const resp = await fetch('/api/mail/accounts/logout', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: accountId}),
  });
  const data = await resp.json();
  if (data.success) {
    mailState.accounts = data.status.accounts || [];
    mailState.activeId = data.status.active_account_id || '';
    renderMailHeader();
    showToast('已移除该邮箱授权');
    if (mailState.accounts.length) {
      await refreshMailView();
    } else {
      mailState.dataLoaded = false;
      openMailSetup(true);
    }
  }
}

async function refreshMailView(preferCache = false) {
  if (!mailState.accounts.length || mailState.loading) return;
  mailState.loading = true;
  if (!preferCache) {
    mailState.detailCache = {};
  }
  mailState.currentMsgId = '';
  mailState.currentDetail = null;
  document.getElementById('mailEmptyReader').style.display = 'flex';
  document.getElementById('mailReaderContent').style.display = 'none';

  try {
    if (preferCache) {
      const cfResp = await fetch('/api/mail/folders?cached=1');
      const cfData = await cfResp.json();
      if (cfData.success && cfData.folders && cfData.folders.length) {
        mailState.folders = cfData.folders;
        if (!mailState.folders.some(f => f.id === mailState.currentFolderId)) {
          mailState.currentFolderId = mailState.folders[0].id;
          mailState.currentFolderLabel = mailState.folders[0].label;
        }
        renderMailFolders();
        await loadMailMessages(true, true);
        mailState.dataLoaded = true;
      }
    }

    showMailProgress('正在同步最新 QQ 邮箱邮件...', 'running');
    const fResp = await fetch('/api/mail/folders');
    const fData = await fResp.json();
    if (!fData.success) throw new Error(fData.error || '加载文件夹失败');
    mailState.folders = fData.folders || [];
    if (mailState.folders.length && !mailState.folders.some(f => f.id === mailState.currentFolderId)) {
      mailState.currentFolderId = mailState.folders[0].id;
      mailState.currentFolderLabel = mailState.folders[0].label;
    }
    renderMailFolders();
    await loadMailMessages(true, false);
    mailState.dataLoaded = true;
    hideMailProgress();
  } catch (e) {
    showMailProgress(e.message || '同步失败', 'error');
  } finally {
    mailState.loading = false;
  }
}

function renderMailFolders() {
  const el = document.getElementById('mailFolderList');
  el.innerHTML = mailState.folders.map(f => `
    <div class="folder-item ${f.id === mailState.currentFolderId ? 'active' : ''}"
         onclick="selectMailFolder('${escapeHtml(f.id)}', '${escapeHtml(f.label)}')">
      <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(f.label)}</span>
      ${f.unread_count > 0 ? `<span class="folder-badge">${f.unread_count}</span>` : `<span style="font-size:11px;color:var(--subtle);">${f.total_count}</span>`}
    </div>
  `).join('');
  document.getElementById('mailFolderTitle').textContent = mailState.currentFolderLabel;
}

async function selectMailFolder(folderId, label) {
  mailState.currentFolderId = folderId;
  mailState.currentFolderLabel = label;
  document.getElementById('mailSearchInput').value = '';
  renderMailFolders();
  await loadMailMessages(true);
}

function debounceMailSearch() {
  clearTimeout(mailState.searchTimer);
  mailState.searchTimer = setTimeout(() => loadMailMessages(true), 450);
}

function searchMailNow() {
  clearTimeout(mailState.searchTimer);
  loadMailMessages(true);
}

async function loadMailMessages(reset = true, useCache = false) {
  const q = document.getElementById('mailSearchInput').value.trim();
  const params = new URLSearchParams({top: 30});
  if (!reset && mailState.nextLink) {
    params.set('next_link', mailState.nextLink);
  } else {
    params.set('folder_id', mailState.currentFolderId);
    if (q) params.set('q', q);
    if (useCache && !q) params.set('cached', '1');
  }
  const listEl = document.getElementById('mailList');
  if (reset && !useCache && !mailState.messages.length) {
    listEl.innerHTML = '<div style="text-align:center;padding:24px;color:var(--subtle);font-size:12.5px;">正在加载邮件...</div>';
  }
  if (reset && !useCache) {
    mailState.nextLink = '';
  }

  const resp = await fetch('/api/mail/messages?' + params);
  const data = await resp.json();
  if (!data.success) {
    listEl.innerHTML = `<div style="padding:18px;color:var(--danger);font-size:12.5px;">${escapeHtml(data.error || '加载失败')}</div>`;
    return;
  }

  mailState.messages = reset ? data.messages : mailState.messages.concat(data.messages);
  mailState.nextLink = data.next_link || '';
  document.getElementById('mailListCount').textContent = `${mailState.messages.length} 封邮件`;
  document.getElementById('mailFolderTitle').textContent = q ? `搜索: ${q}` : mailState.currentFolderLabel;

  if (!mailState.messages.length) {
    listEl.innerHTML = '<div style="text-align:center;padding:28px;color:var(--subtle);font-size:12.5px;">暂无邮件</div>';
    return;
  }

  listEl.innerHTML = mailState.messages.map(m => `
    <div class="mail-item ${m.is_read ? '' : 'unread'} ${m.id === mailState.currentMsgId ? 'active' : ''}"
         data-id="${escapeHtml(m.id)}" onclick="openMailDetail(this.dataset.id)">
      <div class="mail-item-top">
        <div class="mail-sender">
          ${m.is_read ? '' : '<span class="unread-dot"></span>'}
          <span>${escapeHtml(m.from_name)}</span>
          ${m.has_attachments ? '<span title="含附件" style="color:var(--muted);">📎</span>' : ''}
        </div>
        <span class="mail-date">${formatIsoDate(m.received_at)}</span>
      </div>
      <div class="mail-subj">${escapeHtml(m.subject)}</div>
      <div class="mail-preview">${escapeHtml(m.preview)}</div>
    </div>
  `).join('') + (mailState.nextLink
    ? '<div class="load-more"><button class="btn btn-sm" onclick="loadMailMessages(false)">加载更多邮件</button></div>'
    : '');
}

function applyMailDetailToReader(m) {
  mailState.currentDetail = m;
  mailState.bodyMode = m.body_type === 'html' ? 'html' : 'plain';
  document.getElementById('mailDetailSubj').textContent = m.subject;
  document.getElementById('mailWebLinkBtn').style.display = m.web_link ? 'inline-flex' : 'none';
  document.getElementById('mailDetailMeta').innerHTML =
    `<div><strong>发件人：</strong>${escapeHtml(m.from_text || m.from_name)}</div>` +
    (m.to_text ? `<div><strong>收件人：</strong>${escapeHtml(m.to_text)}</div>` : '') +
    (m.cc_text ? `<div><strong>抄送：</strong>${escapeHtml(m.cc_text)}</div>` : '') +
    `<div><strong>时间：</strong>${formatIsoDate(m.received_at)}</div>`;

  const attStrip = document.getElementById('mailAttStrip');
  const visibleAtts = (m.attachments || []).filter(a => !a.is_inline);
  if (visibleAtts.length) {
    attStrip.style.display = 'flex';
    attStrip.innerHTML = '<span style="font-size:11.5px;color:var(--muted);">附件：</span>' + visibleAtts.map(a =>
      `<button class="att-chip" data-mid="${escapeHtml(m.id)}" data-aid="${escapeHtml(a.id)}" data-name="${escapeHtml(a.name)}" onclick="saveMailAttachment(this)">
        <span>📎 ${escapeHtml(a.name)}</span>
        <span style="color:var(--subtle);font-size:11px;">(${formatBytes(a.size)})</span>
      </button>`
    ).join('');
  } else {
    attStrip.style.display = 'none';
    attStrip.innerHTML = '';
  }

  renderMailBody();
}

async function openMailDetail(msgId) {
  const reqSeq = ++mailState.detailReqSeq;
  mailState.currentMsgId = msgId;
  document.querySelectorAll('.mail-item').forEach(el => el.classList.toggle('active', el.dataset.id === msgId));
  document.getElementById('mailEmptyReader').style.display = 'none';
  document.getElementById('mailReaderContent').style.display = 'flex';

  if (mailState.detailCache[msgId]) {
    document.getElementById('mailBodyPlain').style.color = '';
    applyMailDetailToReader(mailState.detailCache[msgId]);
    return;
  }

  mailState.currentDetail = null;
  document.getElementById('mailDetailSubj').textContent = '加载邮件中...';
  document.getElementById('mailDetailMeta').innerHTML = '';
  document.getElementById('mailAttStrip').style.display = 'none';
  document.getElementById('mailAttStrip').innerHTML = '';

  const frame = document.getElementById('mailBodyFrame');
  const plain = document.getElementById('mailBodyPlain');
  frame.style.display = 'none';
  frame.srcdoc = '';
  plain.style.display = 'block';
  plain.style.color = 'var(--subtle)';
  plain.textContent = '正在加载邮件正文与图片...';

  const resp = await fetch('/api/mail/message?id=' + encodeURIComponent(msgId));
  const data = await resp.json();
  if (reqSeq !== mailState.detailReqSeq) return;

  plain.style.color = '';
  if (!data.success) {
    document.getElementById('mailDetailSubj').textContent = '加载失败';
    document.getElementById('mailDetailMeta').textContent = data.error || '';
    plain.textContent = data.error || '';
    return;
  }

  mailState.detailCache[msgId] = data.message;
  applyMailDetailToReader(data.message);
}

function renderMailBody() {
  const m = mailState.currentDetail;
  if (!m) return;
  const frame = document.getElementById('mailBodyFrame');
  const plain = document.getElementById('mailBodyPlain');
  const toggleBtn = document.getElementById('mailToggleModeBtn');

  if (mailState.bodyMode === 'html' && m.body_type === 'html') {
    toggleBtn.textContent = '切换纯文本';
    plain.style.display = 'none';
    frame.style.display = 'block';
    const baseStyle = '<style>body{font-family:-apple-system,"Microsoft YaHei UI",sans-serif;font-size:14px;line-height:1.65;color:#1f2937;background:#ffffff;padding:16px 20px;margin:0;word-break:break-word;}img{max-width:100%;height:auto;}table{max-width:100%;}</style>';
    frame.srcdoc = baseStyle + (m.body_content || '');
  } else {
    toggleBtn.textContent = m.body_type === 'html' ? '切换 HTML' : '纯文本';
    frame.style.display = 'none';
    plain.style.display = 'block';
    if (m.body_type === 'html') {
      const tmp = document.createElement('div');
      tmp.innerHTML = m.body_content || '';
      plain.textContent = (tmp.innerText || tmp.textContent || m.preview || '').trim();
    } else {
      plain.textContent = m.body_content || m.preview || '';
    }
  }
}

function toggleMailBodyMode() {
  if (!mailState.currentDetail || mailState.currentDetail.body_type !== 'html') return;
  mailState.bodyMode = mailState.bodyMode === 'html' ? 'plain' : 'html';
  renderMailBody();
}

function openCurrentMailWeb() {
  if (mailState.currentDetail && mailState.currentDetail.web_link) {
    openExternalUrl(mailState.currentDetail.web_link);
  }
}

async function saveCurrentEml() {
  const m = mailState.currentDetail;
  if (!m) return;
  const resp = await fetch('/api/mail/eml-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({id: m.id, subject: m.subject}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast('EML 原文已保存：' + data.path);
    return;
  }
  if (data.fallback_download) {
    const dlUrl = '/api/mail/eml?id=' + encodeURIComponent(m.id) + '&subject=' + encodeURIComponent(m.subject);
    await downloadWithSessionToken(dlUrl, (m.subject || 'email') + '.eml');
    return;
  }
  showToast(data.error || '保存失败');
}

async function saveMailAttachment(btn) {
  const message_id = btn.dataset.mid;
  const attachment_id = btn.dataset.aid;
  const name = btn.dataset.name;
  showToast('正在下载附件：' + name);
  const resp = await fetch('/api/mail/attachment-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({message_id, attachment_id, name}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast('附件已保存：' + data.path);
    return;
  }
  if (data.fallback_download) {
    const dlUrl = '/api/mail/attachment?message_id=' + encodeURIComponent(message_id)
      + '&attachment_id=' + encodeURIComponent(attachment_id);
    await downloadWithSessionToken(dlUrl, name || 'attachment');
    return;
  }
  showToast(data.error || '附件下载失败');
}

async function exportMailCsv() {
  const q = document.getElementById('mailSearchInput').value.trim();
  const payload = {
    folder_id: mailState.currentFolderId,
    folder_name: q ? ('search_' + q) : mailState.currentFolderLabel,
    q,
    limit: 200,
  };
  const resp = await fetch('/api/mail/export-csv-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast(`已导出 ${data.count} 封邮件至：${data.path}`);
    return;
  }
  if (data.fallback_download) {
    const params = new URLSearchParams({folder_id: payload.folder_id, folder_name: payload.folder_name, q});
    await downloadWithSessionToken('/api/mail/export-csv?' + params, (payload.folder_name || 'mail') + '.csv');
    return;
  }
  showToast(data.error || '导出失败');
}

async function exportMailBatch() {
  const q = document.getElementById('mailSearchInput').value.trim();
  const resp = await fetch('/api/mail/export-batch', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({folder_id: mailState.currentFolderId, q, limit: 50}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (!data.started) {
    showToast(data.message || '无法启动批量导出');
    return;
  }
  showMailProgress(data.task.message || '正在批量导出邮件...', 'running');
  pollTask();
}

/* ================================================================
   Gmail Workbench Logic (App Password IMAP4_SSL + Google OAuth 2.0)
   ================================================================ */
let gmailState = {
  loadedOnce: false,
  dataLoaded: false,
  loading: false,
  accounts: [],
  activeId: '',
  dpapiProtected: true,
  showingSetup: true,
  setupTab: 'imap',
  detectedProxy: '',
  oauthConfig: {},
  defaultCallbackUrl: '',
  oauthPollTimer: null,
  folders: [],
  currentFolderId: 'INBOX',
  currentFolderLabel: '收件箱',
  messages: [],
  nextLink: '',
  currentMsgId: '',
  currentDetail: null,
  detailCache: {},
  detailReqSeq: 0,
  bodyMode: 'html',
  searchTimer: null,
};

function showGmailProgress(msg, mode = 'running') {
  const bar = document.getElementById('gmailProgressBar');
  const sp = document.getElementById('gmailProgressSpinner');
  const txt = document.getElementById('gmailProgressMsg');
  bar.classList.remove('error', 'success');
  if (mode === 'error') bar.classList.add('error');
  if (mode === 'success') bar.classList.add('success');
  sp.style.display = mode === 'running' ? 'block' : 'none';
  txt.textContent = msg;
  bar.classList.add('show');
}

function hideGmailProgress() {
  document.getElementById('gmailProgressBar').classList.remove('show');
}

function switchGmailSetupTab(tab) {
  gmailState.setupTab = tab;
  document.getElementById('gmailTabImap').classList.toggle('active', tab === 'imap');
  document.getElementById('gmailTabOauth').classList.toggle('active', tab === 'oauth');
  document.getElementById('gmailSetupImapPane').style.display = tab === 'imap' ? 'block' : 'none';
  document.getElementById('gmailSetupOauthPane').style.display = tab === 'oauth' ? 'block' : 'none';
}

function fillGmailSystemProxy(inputId) {
  const inp = document.getElementById(inputId);
  if (!inp) return;
  if (gmailState.detectedProxy) {
    inp.value = gmailState.detectedProxy;
    showToast('已填入系统代理：' + gmailState.detectedProxy);
  } else {
    inp.value = 'http://127.0.0.1:7890';
    showToast('未检测到 Windows 系统代理，已填入常见端口 http://127.0.0.1:7890，请按实际修改');
  }
}

function renderGmailHeader() {
  const sel = document.getElementById('gmailAccountSelect');
  const pill = document.getElementById('gmailAuthPill');
  const pillTxt = document.getElementById('gmailAuthPillText');
  const footerHint = document.getElementById('gmailFooterHint');
  const hasAcc = gmailState.accounts.length > 0;
  const activeAcc = gmailState.accounts.find(a => a.id === gmailState.activeId) || gmailState.accounts[0];

  if (!hasAcc) {
    sel.innerHTML = '<option value="">未连接谷歌邮箱 Gmail</option>';
    pill.classList.remove('online');
    pillTxt.textContent = '未连接';
  } else {
    sel.innerHTML = gmailState.accounts.map(a => {
      const modeLbl = a.auth_mode === 'oauth' ? 'OAuth' : 'IMAP';
      return `<option value="${escapeHtml(a.id)}" ${a.id === gmailState.activeId ? 'selected' : ''}>${escapeHtml(a.display_name)} (${escapeHtml(a.email)}) · ${modeLbl}</option>`;
    }).join('');
    pill.classList.add('online');
    const isOauth = activeAcc && activeAcc.auth_mode === 'oauth';
    pillTxt.textContent = isOauth ? 'OAuth API · 只读' : 'IMAP SSL · 只读';
    if (footerHint) {
      footerHint.textContent = isOauth
        ? 'Gmail REST API v1 只读缓存 · 不会更改服务器未读状态'
        : 'Gmail IMAP4 SSL 只读缓存 · 不会更改服务器未读状态';
    }
  }
  document.getElementById('gmailRefreshBtn').disabled = !hasAcc;
  document.getElementById('gmailCsvBtn').disabled = !hasAcc;
  document.getElementById('gmailBatchBtn').disabled = !hasAcc;
  document.getElementById('backToGmailBtn').style.display = hasAcc ? 'inline-flex' : 'none';
  renderSettingsGmailAccounts();
  updateSidebarAndOverviewIndicators();
}

function renderSettingsGmailAccounts() {
  const el = document.getElementById('settingsGmailAccountList');
  if (!el) return;
  if (!gmailState.accounts.length) {
    el.innerHTML = '<div style="font-size:12.5px;color:var(--muted);">尚未连接任何 Gmail 账号。点击右上角“+ 添加 Gmail”或切换至左侧【谷歌邮箱 Gmail】页连接。</div>';
    return;
  }
  el.innerHTML = gmailState.accounts.map(a => {
    const isAct = a.id === gmailState.activeId;
    const encTag = gmailState.dpapiProtected ? '<span class="tag green">Windows DPAPI 加密</span>' : '<span class="tag">本地存储</span>';
    const modeTag = a.auth_mode === 'oauth'
      ? '<span class="tag blue">Google OAuth 2.0</span>'
      : '<span class="tag blue">IMAP4 SSL · 应用密码</span>';
    const proxyTag = a.proxy_url ? `<span class="tag">${escapeHtml(a.proxy_url)}</span>` : '';
    return `
      <div class="acc-row ${isAct ? 'active-acc' : ''}">
        <div class="acc-info">
          <div class="acc-title">${escapeHtml(a.display_name)}</div>
          <div class="acc-sub">${escapeHtml(a.email)} &nbsp;|&nbsp; 添加于 ${formatTime(a.authorized_at)}</div>
          <div class="acc-tags">${encTag}${modeTag}${proxyTag}</div>
        </div>
        <div class="acc-btns">
          <button class="btn btn-sm ${isAct ? 'btn-primary' : ''}" onclick="selectGmailAndGo('${escapeHtml(a.id)}')">${isAct ? '当前邮箱' : '切换查看'}</button>
          <button class="btn btn-sm btn-danger" onclick="logoutGmailAccount('${escapeHtml(a.id)}')">移除账号</button>
        </div>
      </div>
    `;
  }).join('');
}

function openGmailSetup(show) {
  if (!show && !gmailState.accounts.length) return;
  gmailState.showingSetup = !!show;
  document.getElementById('gmailSetupPanel').style.display = show ? 'block' : 'none';
  document.getElementById('gmailClientPanel').style.display = show ? 'none' : 'flex';
}

function populateGmailConfigInputs() {
  const cfg = gmailState.oauthConfig || {};
  const cidEl = document.getElementById('gmailOauthClientId');
  const cbEl = document.getElementById('gmailOauthCallbackPreview');
  const p1 = document.getElementById('gmailImapProxy');
  const p2 = document.getElementById('gmailOauthProxy');
  if (cidEl && !cidEl.value && cfg.client_id) cidEl.value = cfg.client_id;
  if (cbEl) cbEl.value = gmailState.defaultCallbackUrl || '';
  const defaultProxy = cfg.proxy_url || gmailState.detectedProxy || '';
  if (p1 && !p1.value && defaultProxy) p1.value = defaultProxy;
  if (p2 && !p2.value && defaultProxy) p2.value = defaultProxy;
}

async function loadGmailStatus(loadDataIfAuthorized = true) {
  try {
    const resp = await fetch('/api/gmail/status');
    const data = await resp.json();
    gmailState.loadedOnce = true;
    gmailState.accounts = data.accounts || [];
    gmailState.activeId = data.active_account_id || '';
    gmailState.dpapiProtected = !!data.dpapi_protected;
    gmailState.oauthConfig = data.oauth_config || {};
    gmailState.detectedProxy = data.detected_system_proxy || '';
    gmailState.defaultCallbackUrl = data.default_callback_url || '';

    populateGmailConfigInputs();
    renderGmailHeader();
    if (data.authorized) {
      openGmailSetup(false);
      if (loadDataIfAuthorized) {
        await refreshGmailView(true);
      }
    } else {
      openGmailSetup(true);
    }
  } catch (e) {
    console.error(e);
  }
}

async function loginGmailImap() {
  const email = document.getElementById('gmailImapEmail').value.trim();
  const app_password = document.getElementById('gmailImapPassword').value.trim();
  const display_name = document.getElementById('gmailImapDisplayName').value.trim();
  const proxy_url = document.getElementById('gmailImapProxy').value.trim();

  const box = document.getElementById('gmailAuthStatusArea');
  const btn = document.getElementById('btnGmailImapLogin');
  if (!email || !app_password) {
    showToast('请填写 Gmail 地址和 16 位应用专用密码');
    return;
  }

  btn.disabled = true;
  btn.textContent = '正在连接 imap.gmail.com...';
  box.style.display = 'block';
  box.innerHTML = '<div class="device-code-box"><div style="display:flex;align-items:center;gap:10px;color:var(--primary-text);font-size:12.5px;"><div class="spinner"></div><span>正在通过 SSL 连接 Gmail IMAP 服务器并验证应用专用密码...</span></div></div>';

  try {
    const resp = await fetch('/api/gmail/login-imap', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({email, app_password, display_name, proxy_url}),
    });
    const data = await resp.json();
    if (!data.success) {
      box.innerHTML = `<div class="device-code-box" style="background:var(--danger-soft);color:var(--danger-text);font-size:12.5px;">${escapeHtml(data.error || '登录失败')}</div>`;
      return;
    }
    document.getElementById('gmailImapPassword').value = '';
    gmailState.accounts = (data.status && data.status.accounts) || [];
    gmailState.activeId = (data.status && data.status.active_account_id) || '';
    gmailState.detailCache = {};
    gmailState.dataLoaded = false;
    box.innerHTML = `<div class="device-code-box" style="background:var(--success-soft);color:var(--success-text);font-size:12.5px;">连接成功：${escapeHtml(email)}</div>`;
    renderGmailHeader();
    showToast('Gmail 连接成功：' + email);
    openGmailSetup(false);
    await refreshGmailView(false);
  } catch (e) {
    box.innerHTML = `<div class="device-code-box" style="background:var(--danger-soft);color:var(--danger-text);font-size:12.5px;">网络错误：${escapeHtml(e.message || e)}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = '测试连接并登录 Gmail';
  }
}

async function saveGmailOauthConfig() {
  const credentials_json = document.getElementById('gmailCredentialsJson').value.trim();
  const client_id = document.getElementById('gmailOauthClientId').value.trim();
  const client_secret = document.getElementById('gmailOauthClientSecret').value.trim();
  const proxy_url = document.getElementById('gmailOauthProxy').value.trim();
  const box = document.getElementById('gmailAuthStatusArea');

  const resp = await fetch('/api/gmail/oauth/config', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({credentials_json, client_id, client_secret, proxy_url}),
  });
  const data = await resp.json();
  if (!data.success) {
    box.style.display = 'block';
    box.innerHTML = `<div class="device-code-box" style="background:var(--danger-soft);color:var(--danger-text);font-size:12.5px;">${escapeHtml(data.error || '保存失败')}</div>`;
    return false;
  }
  gmailState.oauthConfig = data.oauth_config || {};
  document.getElementById('gmailCredentialsJson').value = '';
  document.getElementById('gmailOauthClientId').value = gmailState.oauthConfig.client_id || '';
  document.getElementById('gmailOauthClientSecret').value = '';
  box.style.display = 'block';
  box.innerHTML = '<div class="device-code-box" style="background:var(--success-soft);color:var(--success-text);font-size:12.5px;">Google OAuth 凭据已加密保存，现在可以点击「浏览器一键授权 Google 账号」。</div>';
  showToast('Google OAuth 配置已保存');
  return true;
}

async function startGmailOauth() {
  const credJson = document.getElementById('gmailCredentialsJson').value.trim();
  const cid = document.getElementById('gmailOauthClientId').value.trim();
  const csec = document.getElementById('gmailOauthClientSecret').value.trim();
  const proxy_url = document.getElementById('gmailOauthProxy').value.trim();

  if (credJson || (cid && cid !== (gmailState.oauthConfig.client_id || '')) || csec) {
    const ok = await saveGmailOauthConfig();
    if (!ok) return;
  }

  const box = document.getElementById('gmailAuthStatusArea');
  box.style.display = 'block';
  box.innerHTML = '<div class="device-code-box"><div style="display:flex;align-items:center;gap:10px;color:var(--primary-text);font-size:12.5px;"><div class="spinner"></div><span>正在拉起系统浏览器进行 Google 授权...</span></div></div>';

  const resp = await fetch('/api/gmail/oauth/start', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({proxy_url, open_browser: true}),
  });
  const data = await resp.json();
  if (!data.success) {
    box.innerHTML = `<div class="device-code-box" style="background:var(--danger-soft);color:var(--danger-text);font-size:12.5px;">${escapeHtml(data.error || '启动授权失败')}</div>`;
    return;
  }
  document.getElementById('btnGmailOauthCancel').style.display = 'inline-flex';
  const authUrl = (data.auth_flow && data.auth_flow.auth_url) || '';
  box.innerHTML = `<div class="device-code-box"><div style="display:flex;align-items:center;gap:10px;color:var(--primary-text);font-size:12.5px;"><div class="spinner"></div><span>等待在浏览器中完成 Google 登录授权...</span></div>${authUrl ? `<div style="margin-top:8px;font-size:11.5px;color:var(--muted);">若浏览器未自动打开，可点击 <a href="javascript:void(0)" class="file-link" onclick="openExternalUrl('${escapeHtml(authUrl)}')">手动打开 Google 授权页</a></div>` : ''}</div>`;
  pollGmailOauthStatus();
}

function pollGmailOauthStatus() {
  clearInterval(gmailState.oauthPollTimer);
  gmailState.oauthPollTimer = setInterval(async () => {
    try {
      const resp = await fetch('/api/gmail/status');
      const data = await resp.json();
      const flow = data.auth_flow || {};
      const box = document.getElementById('gmailAuthStatusArea');
      if (flow.status === 'success') {
        clearInterval(gmailState.oauthPollTimer);
        document.getElementById('btnGmailOauthCancel').style.display = 'none';
        gmailState.accounts = data.accounts || [];
        gmailState.activeId = data.active_account_id || '';
        gmailState.detailCache = {};
        gmailState.dataLoaded = false;
        box.innerHTML = `<div class="device-code-box" style="background:var(--success-soft);color:var(--success-text);font-size:12.5px;">${escapeHtml(flow.message || 'Gmail 授权成功')}</div>`;
        renderGmailHeader();
        showToast(flow.message || 'Gmail 授权成功');
        openGmailSetup(false);
        await refreshGmailView(false);
      } else if (flow.status === 'error') {
        clearInterval(gmailState.oauthPollTimer);
        document.getElementById('btnGmailOauthCancel').style.display = 'none';
        box.innerHTML = `<div class="device-code-box" style="background:var(--danger-soft);color:var(--danger-text);font-size:12.5px;">${escapeHtml(flow.message || '授权失败')}</div>`;
      } else if (flow.status === 'idle') {
        clearInterval(gmailState.oauthPollTimer);
        document.getElementById('btnGmailOauthCancel').style.display = 'none';
      }
    } catch (e) {
      console.error(e);
    }
  }, 1500);
}

async function cancelGmailOauth() {
  clearInterval(gmailState.oauthPollTimer);
  await fetch('/api/gmail/oauth/cancel', {method: 'POST'});
  document.getElementById('btnGmailOauthCancel').style.display = 'none';
  document.getElementById('gmailAuthStatusArea').style.display = 'none';
  showToast('已取消 Google 授权');
}

async function onGmailAccountChange(accountId) {
  if (!accountId) return;
  const resp = await fetch('/api/gmail/accounts/select', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: accountId}),
  });
  const data = await resp.json();
  if (data.success) {
    gmailState.accounts = data.status.accounts || [];
    gmailState.activeId = data.status.active_account_id || '';
    gmailState.detailCache = {};
    gmailState.dataLoaded = false;
    gmailState.currentFolderId = 'INBOX';
    gmailState.currentFolderLabel = '收件箱';
    renderGmailHeader();
    openGmailSetup(false);
    await refreshGmailView(true);
  }
}

async function selectGmailAndGo(accountId) {
  switchView('gmail');
  await onGmailAccountChange(accountId);
}

async function logoutGmailAccount(accountId) {
  if (!confirm('确认移除该 Gmail 账号及本地加密凭据/令牌吗？')) return;
  const resp = await fetch('/api/gmail/accounts/logout', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: accountId}),
  });
  const data = await resp.json();
  if (data.success) {
    gmailState.accounts = data.status.accounts || [];
    gmailState.activeId = data.status.active_account_id || '';
    renderGmailHeader();
    showToast('已移除该 Gmail 账号');
    if (gmailState.accounts.length) {
      await refreshGmailView();
    } else {
      gmailState.dataLoaded = false;
      openGmailSetup(true);
    }
  }
}

async function refreshGmailView(preferCache = false) {
  if (!gmailState.accounts.length || gmailState.loading) return;
  gmailState.loading = true;
  if (!preferCache) {
    gmailState.detailCache = {};
  }
  gmailState.currentMsgId = '';
  gmailState.currentDetail = null;
  document.getElementById('gmailEmptyReader').style.display = 'flex';
  document.getElementById('gmailReaderContent').style.display = 'none';

  try {
    if (preferCache) {
      const cfResp = await fetch('/api/gmail/folders?cached=1');
      const cfData = await cfResp.json();
      if (cfData.success && cfData.folders && cfData.folders.length) {
        gmailState.folders = cfData.folders;
        if (!gmailState.folders.some(f => f.id === gmailState.currentFolderId)) {
          gmailState.currentFolderId = gmailState.folders[0].id;
          gmailState.currentFolderLabel = gmailState.folders[0].label;
        }
        renderGmailFolders();
        await loadGmailMessages(true, true);
        gmailState.dataLoaded = true;
      }
    }

    showGmailProgress('正在同步最新 Gmail 邮件...', 'running');
    const fResp = await fetch('/api/gmail/folders');
    const fData = await fResp.json();
    if (!fData.success) throw new Error(fData.error || '加载 Gmail 标签失败');
    gmailState.folders = fData.folders || [];
    if (gmailState.folders.length && !gmailState.folders.some(f => f.id === gmailState.currentFolderId)) {
      gmailState.currentFolderId = gmailState.folders[0].id;
      gmailState.currentFolderLabel = gmailState.folders[0].label;
    }
    renderGmailFolders();
    await loadGmailMessages(true, false);
    gmailState.dataLoaded = true;
    hideGmailProgress();
  } catch (e) {
    showGmailProgress(e.message || 'Gmail 同步失败', 'error');
  } finally {
    gmailState.loading = false;
  }
}

function renderGmailFolders() {
  const el = document.getElementById('gmailFolderList');
  el.innerHTML = gmailState.folders.map(f => `
    <div class="folder-item ${f.id === gmailState.currentFolderId ? 'active' : ''}"
         onclick="selectGmailFolder('${escapeHtml(f.id)}', '${escapeHtml(f.label)}')">
      <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(f.label)}</span>
      ${f.unread_count > 0 ? `<span class="folder-badge">${f.unread_count}</span>` : `<span style="font-size:11px;color:var(--subtle);">${f.total_count}</span>`}
    </div>
  `).join('');
  document.getElementById('gmailFolderTitle').textContent = gmailState.currentFolderLabel;
}

async function selectGmailFolder(folderId, label) {
  gmailState.currentFolderId = folderId;
  gmailState.currentFolderLabel = label;
  document.getElementById('gmailSearchInput').value = '';
  renderGmailFolders();
  await loadGmailMessages(true);
}

function debounceGmailSearch() {
  clearTimeout(gmailState.searchTimer);
  gmailState.searchTimer = setTimeout(() => loadGmailMessages(true), 450);
}

function searchGmailNow() {
  clearTimeout(gmailState.searchTimer);
  loadGmailMessages(true);
}

async function loadGmailMessages(reset = true, useCache = false) {
  const q = document.getElementById('gmailSearchInput').value.trim();
  const params = new URLSearchParams({top: 30, folder_id: gmailState.currentFolderId});
  if (q) params.set('q', q);
  if (!reset && gmailState.nextLink) {
    params.set('next_link', gmailState.nextLink);
  } else if (useCache && !q) {
    params.set('cached', '1');
  }

  const listEl = document.getElementById('gmailList');
  if (reset && !useCache && !gmailState.messages.length) {
    listEl.innerHTML = '<div style="text-align:center;padding:24px;color:var(--subtle);font-size:12.5px;">正在加载 Gmail 邮件...</div>';
  }
  if (reset && !useCache) {
    gmailState.nextLink = '';
  }

  const resp = await fetch('/api/gmail/messages?' + params);
  const data = await resp.json();
  if (!data.success) {
    listEl.innerHTML = `<div style="padding:18px;color:var(--danger);font-size:12.5px;">${escapeHtml(data.error || '加载失败')}</div>`;
    return;
  }

  gmailState.messages = reset ? data.messages : gmailState.messages.concat(data.messages);
  gmailState.nextLink = data.next_link || '';
  document.getElementById('gmailListCount').textContent = `${gmailState.messages.length} 封邮件`;
  document.getElementById('gmailFolderTitle').textContent = q ? `搜索: ${q}` : gmailState.currentFolderLabel;

  if (!gmailState.messages.length) {
    listEl.innerHTML = '<div style="text-align:center;padding:28px;color:var(--subtle);font-size:12.5px;">暂无邮件</div>';
    return;
  }

  listEl.innerHTML = gmailState.messages.map(m => `
    <div class="mail-item ${m.is_read ? '' : 'unread'} ${m.id === gmailState.currentMsgId ? 'active' : ''}"
         data-id="${escapeHtml(m.id)}" onclick="openGmailDetail(this.dataset.id)">
      <div class="mail-item-top">
        <div class="mail-sender">
          ${m.is_read ? '' : '<span class="unread-dot"></span>'}
          <span>${escapeHtml(m.from_name)}</span>
          ${m.has_attachments ? '<span title="含附件" style="color:var(--muted);">📎</span>' : ''}
        </div>
        <span class="mail-date">${formatIsoDate(m.received_at)}</span>
      </div>
      <div class="mail-subj">${escapeHtml(m.subject)}</div>
      <div class="mail-preview">${escapeHtml(m.preview || '')}</div>
    </div>
  `).join('') + (gmailState.nextLink
    ? '<div class="load-more"><button class="btn btn-sm" onclick="loadGmailMessages(false)">加载更多邮件</button></div>'
    : '');
}

function applyGmailDetailToReader(m) {
  gmailState.currentDetail = m;
  gmailState.bodyMode = m.body_type === 'html' ? 'html' : 'plain';
  document.getElementById('gmailDetailSubj').textContent = m.subject;
  document.getElementById('gmailWebLinkBtn').style.display = m.web_link ? 'inline-flex' : 'none';
  const labelsHtml = (m.labels && m.labels.length)
    ? `<div style="margin-top:4px;display:flex;gap:5px;flex-wrap:wrap;">${m.labels.slice(0, 8).map(l => `<span class="tag">${escapeHtml(l)}</span>`).join('')}</div>`
    : '';
  document.getElementById('gmailDetailMeta').innerHTML =
    `<div><strong>发件人：</strong>${escapeHtml(m.from_text || m.from_name)}</div>` +
    (m.to_text ? `<div><strong>收件人：</strong>${escapeHtml(m.to_text)}</div>` : '') +
    (m.cc_text ? `<div><strong>抄送：</strong>${escapeHtml(m.cc_text)}</div>` : '') +
    `<div><strong>时间：</strong>${formatIsoDate(m.received_at)}</div>` + labelsHtml;

  const attStrip = document.getElementById('gmailAttStrip');
  const visibleAtts = (m.attachments || []).filter(a => !a.is_inline);
  if (visibleAtts.length) {
    attStrip.style.display = 'flex';
    attStrip.innerHTML = '<span style="font-size:11.5px;color:var(--muted);">附件：</span>' + visibleAtts.map(a =>
      `<button class="att-chip" data-mid="${escapeHtml(m.id)}" data-aid="${escapeHtml(a.id)}" data-name="${escapeHtml(a.name)}" onclick="saveGmailAttachment(this)">
        <span>📎 ${escapeHtml(a.name)}</span>
        <span style="color:var(--subtle);font-size:11px;">(${formatBytes(a.size)})</span>
      </button>`
    ).join('');
  } else {
    attStrip.style.display = 'none';
    attStrip.innerHTML = '';
  }
  renderGmailBody();
}

async function openGmailDetail(msgId) {
  const reqSeq = ++gmailState.detailReqSeq;
  gmailState.currentMsgId = msgId;
  document.querySelectorAll('#gmailList .mail-item').forEach(el => el.classList.toggle('active', el.dataset.id === msgId));
  document.getElementById('gmailEmptyReader').style.display = 'none';
  document.getElementById('gmailReaderContent').style.display = 'flex';

  if (gmailState.detailCache[msgId]) {
    document.getElementById('gmailBodyPlain').style.color = '';
    applyGmailDetailToReader(gmailState.detailCache[msgId]);
    return;
  }

  gmailState.currentDetail = null;
  document.getElementById('gmailDetailSubj').textContent = '加载邮件中...';
  document.getElementById('gmailDetailMeta').innerHTML = '';
  document.getElementById('gmailAttStrip').style.display = 'none';
  document.getElementById('gmailAttStrip').innerHTML = '';

  const frame = document.getElementById('gmailBodyFrame');
  const plain = document.getElementById('gmailBodyPlain');
  frame.style.display = 'none';
  frame.srcdoc = '';
  plain.style.display = 'block';
  plain.style.color = 'var(--subtle)';
  plain.textContent = '正在加载 Gmail 正文与图片...';

  const resp = await fetch('/api/gmail/message?id=' + encodeURIComponent(msgId));
  const data = await resp.json();
  if (reqSeq !== gmailState.detailReqSeq) return;

  plain.style.color = '';
  if (!data.success) {
    document.getElementById('gmailDetailSubj').textContent = '加载失败';
    document.getElementById('gmailDetailMeta').textContent = data.error || '';
    plain.textContent = data.error || '';
    return;
  }
  gmailState.detailCache[msgId] = data.message;
  applyGmailDetailToReader(data.message);
}

function renderGmailBody() {
  const m = gmailState.currentDetail;
  if (!m) return;
  const frame = document.getElementById('gmailBodyFrame');
  const plain = document.getElementById('gmailBodyPlain');
  const toggleBtn = document.getElementById('gmailToggleModeBtn');

  if (gmailState.bodyMode === 'html' && m.body_type === 'html') {
    toggleBtn.textContent = '切换纯文本';
    plain.style.display = 'none';
    frame.style.display = 'block';
    const baseStyle = '<style>body{font-family:-apple-system,"Microsoft YaHei UI",sans-serif;font-size:14px;line-height:1.65;color:#1f2937;background:#ffffff;padding:16px 20px;margin:0;word-break:break-word;}img{max-width:100%;height:auto;}table{max-width:100%;}</style>';
    frame.srcdoc = baseStyle + (m.body_content || '');
  } else {
    toggleBtn.textContent = m.body_type === 'html' ? '切换 HTML' : '纯文本';
    frame.style.display = 'none';
    plain.style.display = 'block';
    if (m.body_type === 'html') {
      const tmp = document.createElement('div');
      tmp.innerHTML = m.body_content || '';
      plain.textContent = (tmp.innerText || tmp.textContent || m.preview || '').trim();
    } else {
      plain.textContent = m.body_content || m.preview || '';
    }
  }
}

function toggleGmailBodyMode() {
  if (!gmailState.currentDetail || gmailState.currentDetail.body_type !== 'html') return;
  gmailState.bodyMode = gmailState.bodyMode === 'html' ? 'plain' : 'html';
  renderGmailBody();
}

function openCurrentGmailWeb() {
  if (gmailState.currentDetail && gmailState.currentDetail.web_link) {
    openExternalUrl(gmailState.currentDetail.web_link);
  }
}

async function saveCurrentGmailEml() {
  const m = gmailState.currentDetail;
  if (!m) return;
  const resp = await fetch('/api/gmail/eml-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({id: m.id, subject: m.subject}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast('Gmail EML 原文已保存：' + data.path);
    return;
  }
  if (data.fallback_download) {
    const dlUrl = '/api/gmail/eml?id=' + encodeURIComponent(m.id) + '&subject=' + encodeURIComponent(m.subject);
    await downloadWithSessionToken(dlUrl, (m.subject || 'gmail') + '.eml');
    return;
  }
  showToast(data.error || '保存失败');
}

async function saveGmailAttachment(btn) {
  const message_id = btn.dataset.mid;
  const attachment_id = btn.dataset.aid;
  const name = btn.dataset.name;
  showToast('正在下载附件：' + name);
  const resp = await fetch('/api/gmail/attachment-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({message_id, attachment_id, name}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast('附件已保存：' + data.path);
    return;
  }
  if (data.fallback_download) {
    const dlUrl = '/api/gmail/attachment?message_id=' + encodeURIComponent(message_id)
      + '&attachment_id=' + encodeURIComponent(attachment_id)
      + '&name=' + encodeURIComponent(name);
    await downloadWithSessionToken(dlUrl, name || 'attachment');
    return;
  }
  showToast(data.error || '附件下载失败');
}

async function exportGmailCsv() {
  const q = document.getElementById('gmailSearchInput').value.trim();
  const payload = {
    folder_id: gmailState.currentFolderId,
    folder_name: q ? ('gmail_search_' + q) : ('gmail_' + gmailState.currentFolderLabel),
    q,
    limit: 200,
  };
  const resp = await fetch('/api/gmail/export-csv-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast(`已导出 ${data.count} 封 Gmail 邮件至：${data.path}`);
    return;
  }
  if (data.fallback_download) {
    const params = new URLSearchParams({folder_id: payload.folder_id, folder_name: payload.folder_name, q});
    await downloadWithSessionToken('/api/gmail/export-csv?' + params, (payload.folder_name || 'gmail') + '.csv');
    return;
  }
  showToast(data.error || '导出失败');
}

async function exportGmailBatch() {
  const q = document.getElementById('gmailSearchInput').value.trim();
  const resp = await fetch('/api/gmail/export-batch', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({folder_id: gmailState.currentFolderId, q, limit: 50}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (!data.started) {
    showToast(data.message || '无法启动批量导出');
    return;
  }
  showGmailProgress(data.task.message || '正在批量导出 Gmail 邮件...', 'running');
  pollTask();
}

/* ================================================================
   DingTalk (V2 / V3) Workbench Logic
   ================================================================ */
let dtState = {
  loadedOnce: false,
  accounts: [],
  activeId: '',
  typeFilter: '',
  conversationsCount: 0,
  currentCid: '',
  currentTitle: '',
  currentType: '',
  currentOffset: 0,
  sessionTimer: null,
  msgSearchTimer: null,
  sessionReqSeq: 0,
};

function dtActiveAccount() {
  return dtState.accounts.find(a => a.id === dtState.activeId) || null;
}

function showDtProgress(msg, mode = 'running') {
  const bar = document.getElementById('dtProgressBar');
  const sp = document.getElementById('dtProgressSpinner');
  const txt = document.getElementById('dtProgressMsg');
  bar.classList.remove('error', 'success');
  if (mode === 'error') bar.classList.add('error');
  if (mode === 'success') bar.classList.add('success');
  sp.style.display = mode === 'running' ? 'block' : 'none';
  txt.textContent = msg;
  bar.classList.add('show');
}

function hideDtProgress() {
  document.getElementById('dtProgressBar').classList.remove('show');
}

function renderDtHeader() {
  const sel = document.getElementById('dtAccountSelect');
  const uidInput = document.getElementById('dtUidInput');
  const decBtn = document.getElementById('dtDecryptBtn');
  const expAllBtn = document.getElementById('dtExportAllBtn');

  if (!dtState.accounts.length) {
    sel.innerHTML = '<option value="">未检测到钉钉目录（点击右侧 + 目录）</option>';
    uidInput.value = '';
    decBtn.disabled = true;
    expAllBtn.disabled = true;
    document.getElementById('dtDecryptedTag').textContent = '';
  } else {
    sel.innerHTML = dtState.accounts.map(a => {
      const dec = a.has_decrypted ? '' : ' (未解密)';
      return `<option value="${escapeHtml(a.id)}" ${a.id === dtState.activeId ? 'selected' : ''}>${escapeHtml(a.display_name)}${dec}</option>`;
    }).join('');
    const acc = dtActiveAccount();
    uidInput.value = (acc && acc.uid) || '';
    decBtn.disabled = !acc;
    decBtn.textContent = (acc && acc.has_decrypted) ? '重新解密 / 刷新' : '一键解密钉钉库';
    expAllBtn.disabled = !(acc && acc.has_decrypted);
    document.getElementById('dtDecryptedTag').textContent = (acc && acc.decrypted_mtime)
      ? ('更新: ' + formatTime(acc.decrypted_mtime))
      : '未解密';
  }
  renderSettingsDtAccounts();
  updateSidebarAndOverviewIndicators();
}

function renderSettingsDtAccounts() {
  const el = document.getElementById('settingsDtAccountList');
  if (!el) return;
  if (!dtState.accounts.length) {
    el.innerHTML = '<div style="font-size:12.5px;color:var(--muted);">暂未检测到本地钉钉数据目录，请点击上方“+ 添加钉钉目录”。</div>';
    return;
  }
  el.innerHTML = dtState.accounts.map(a => {
    const isAct = a.id === dtState.activeId;
    const tags = [`<span class="tag blue">V${a.version}</span>`];
    if (a.has_decrypted) tags.push(`<span class="tag green">已解密 · ${formatTime(a.decrypted_mtime)}</span>`);
    else tags.push('<span class="tag amber">未解密</span>');
    if (a.version === 3) {
      tags.push(a.has_salt ? '<span class="tag green">已读取 V3 salt</span>' : '<span class="tag amber">缺少 user_config</span>');
    }
    if (a.size_mb) tags.push(`<span class="tag">dingtalk.db ${a.size_mb} MB</span>`);
    return `
      <div class="acc-row ${isAct ? 'active-acc' : ''}">
        <div class="acc-info">
          <div class="acc-title">${escapeHtml(a.display_name)}</div>
          <div class="acc-sub">目录: ${escapeHtml(a.data_dir)}</div>
          <div class="acc-tags">${tags.join('')}</div>
        </div>
        <div class="acc-btns">
          <button class="btn btn-sm ${isAct ? 'btn-primary' : ''}" onclick="selectDtAndGo('${escapeHtml(a.id)}')">${isAct ? '当前查看' : '切换'}</button>
          <button class="btn btn-sm" onclick="startDtDecrypt('${escapeHtml(a.id)}')">解密</button>
          ${a.has_decrypted ? `<button class="btn btn-sm btn-danger" onclick="clearDtCache('${escapeHtml(a.id)}')">清缓存</button>` : ''}
        </div>
      </div>
    `;
  }).join('');
}

function renderDtEmptyOrChat() {
  const acc = dtActiveAccount();
  const empty = document.getElementById('dtEmptyPanel');
  const chat = document.getElementById('dtChatPanel');
  if (!acc) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    empty.innerHTML = `
      <div class="onboarding-card">
        <h3>未自动检测到钉钉本地数据目录</h3>
        <p>钉钉桌面端数据通常位于 <code>%APPDATA%\\DingTalk\\xxxx_v3</code>（或 <code>*_v2</code>）。如安装或存储在自定义目录，请点击下方按钮选择包含 <code>DBFiles\\dingtalk.db</code> 的目录。</p>
        <div class="onboarding-actions">
          <button class="btn btn-primary" onclick="addDtFolder()">选择钉钉目录</button>
          <button class="btn" onclick="scanDtAccounts()">重新探测</button>
        </div>
      </div>`;
    return;
  }
  if (!acc.has_decrypted) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    const v3Tip = acc.version === 3
      ? (acc.uid
          ? `检测到 <strong>钉钉 V3</strong> 数据库：已自动识别数字 UID（<code>${escapeHtml(acc.uid)}</code>）并读取 <code>user_config</code> 中的 salt，直接点击下方按钮即可一键解密。`
          : '检测到 <strong>钉钉 V3</strong> 数据库：未能自动识别 9-10 位数字 UID，请在顶部输入框手动填写后点击下方解密。')
      : '检测到 <strong>钉钉 V2</strong> 数据库：已自动识别 UID，直接点击下方按钮即可纯 Python 本地解密（只读复制，不影响钉钉运行）。';
    empty.innerHTML = `
      <div class="onboarding-card">
        <h3>${escapeHtml(acc.display_name)} 尚未解密</h3>
        <p>${v3Tip}</p>
        <div class="onboarding-actions">
          <button class="btn btn-primary" onclick="startDtDecrypt()">立即解密钉钉数据库</button>
          <button class="btn" onclick="scanDtAccounts()">刷新状态</button>
        </div>
      </div>`;
    return;
  }
  if (!dtState.currentCid) {
    chat.style.display = 'none';
    empty.style.display = 'flex';
    empty.innerHTML = '<div style="font-size:13.5px;color:var(--subtle);">← 从左侧选择一个钉钉会话查看聊天记录</div>';
  } else {
    empty.style.display = 'none';
    chat.style.display = 'flex';
  }
}

async function loadDtStatus() {
  try {
    const resp = await fetch('/api/dingtalk/status');
    const data = await resp.json();
    dtState.loadedOnce = true;
    dtState.accounts = data.accounts || [];
    dtState.activeId = data.active_id || '';
    renderDtHeader();
    await reloadDtActiveAccountUI();
  } catch (e) {
    console.error(e);
  }
}

async function reloadDtActiveAccountUI() {
  dtState.currentCid = '';
  document.getElementById('dtSessionSearch').value = '';
  document.getElementById('dtMsgSearchInput').value = '';
  const acc = dtActiveAccount();
  if (acc && acc.has_decrypted) {
    await loadDtSessions();
  } else {
    dtState.conversationsCount = 0;
    document.getElementById('dtSessionList').innerHTML = '';
    document.getElementById('dtSessionCount').textContent = '0 个会话';
  }
  renderDtEmptyOrChat();
  updateOverviewDashboard();
}

async function onDtAccountChange(accountId) {
  if (!accountId) return;
  const resp = await fetch('/api/dingtalk/accounts/select', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: accountId}),
  });
  const data = await resp.json();
  if (data.success) {
    dtState.accounts = data.accounts || [];
    dtState.activeId = data.active_id || '';
    renderDtHeader();
    await reloadDtActiveAccountUI();
  }
}

async function selectDtAndGo(accountId) {
  await onDtAccountChange(accountId);
  switchView('dingtalk');
}

async function scanDtAccounts() {
  const resp = await fetch('/api/dingtalk/scan', {method: 'POST'});
  const data = await resp.json();
  dtState.accounts = data.accounts || [];
  dtState.activeId = data.active_id || '';
  renderDtHeader();
  await reloadDtActiveAccountUI();
  showToast(`已探测到 ${dtState.accounts.length} 个钉钉账号目录`);
}

async function addDtFolder() {
  if (state.hasNativeDialogs) {
    const resp = await fetch('/api/dingtalk/accounts/browse', {method: 'POST'});
    const data = await resp.json();
    if (data.cancelled) return;
    if (data.success) {
      dtState.accounts = data.accounts || [];
      dtState.activeId = data.active_id || '';
      renderDtHeader();
      await reloadDtActiveAccountUI();
      showToast(data.message || '钉钉目录添加成功');
      switchView('dingtalk');
    } else {
      showToast(data.message || '添加失败');
    }
  } else {
    document.getElementById('dtCustomPathInput').value = '';
    document.getElementById('dtCustomUidInput').value = '';
    document.getElementById('dtPathModal').classList.add('show');
  }
}

function closeDtPathModal() {
  document.getElementById('dtPathModal').classList.remove('show');
}

async function submitDtCustomPath() {
  const path = document.getElementById('dtCustomPathInput').value.trim();
  const uid = document.getElementById('dtCustomUidInput').value.trim();
  if (!path) return;
  const resp = await fetch('/api/dingtalk/accounts/add', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({path, uid}),
  });
  const data = await resp.json();
  if (data.success) {
    closeDtPathModal();
    dtState.accounts = data.accounts || [];
    dtState.activeId = data.active_id || '';
    renderDtHeader();
    await reloadDtActiveAccountUI();
    showToast(data.message || '钉钉目录添加成功');
    switchView('dingtalk');
  } else {
    showToast(data.message || '目录无效');
  }
}

async function saveDtUid() {
  if (!dtState.activeId) return;
  const uid = document.getElementById('dtUidInput').value.trim();
  if (!uid) {
    showToast('请输入 9-10 位数字 UID');
    return;
  }
  const resp = await fetch('/api/dingtalk/accounts/uid', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: dtState.activeId, uid}),
  });
  const data = await resp.json();
  if (data.success) {
    dtState.accounts = data.accounts || [];
    dtState.activeId = data.active_id || '';
    renderDtHeader();
    showToast(data.message || 'UID 已保存');
  } else {
    showToast(data.message || '保存失败');
  }
}

async function startDtDecrypt(accountId = null) {
  const aid = accountId || dtState.activeId;
  if (!aid) return;
  const uid = document.getElementById('dtUidInput').value.trim();
  const resp = await fetch('/api/dingtalk/decrypt', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: aid, uid}),
  });
  const data = await resp.json();
  if (!data.started) {
    showToast(data.message || '无法启动解密');
    return;
  }
  switchView('dingtalk');
  showDtProgress(data.task.message || '正在解密钉钉数据库...', 'running');
  pollTask();
}

async function clearDtCache(accountId) {
  if (!confirm('确认清除该钉钉账号的本地已解密数据库吗？（不影响钉钉原始数据）')) return;
  const resp = await fetch('/api/dingtalk/accounts/clear-cache', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({account_id: accountId}),
  });
  const data = await resp.json();
  if (data.success) {
    dtState.accounts = data.accounts || [];
    dtState.activeId = data.active_id || '';
    renderDtHeader();
    await reloadDtActiveAccountUI();
    showToast('已清除钉钉解密缓存');
  }
}

function setDtTypeFilter(t) {
  dtState.typeFilter = t;
  document.getElementById('dtFilterAll').classList.toggle('active', t === '');
  document.getElementById('dtFilterGroup').classList.toggle('active', t === 'group');
  document.getElementById('dtFilterSingle').classList.toggle('active', t === 'single');
  loadDtSessions();
}

function debounceDtSessionSearch() {
  clearTimeout(dtState.sessionTimer);
  dtState.sessionTimer = setTimeout(() => loadDtSessions(), 220);
}

async function loadDtSessions() {
  const reqSeq = ++dtState.sessionReqSeq;
  const kw = document.getElementById('dtSessionSearch').value.trim();
  const params = new URLSearchParams({limit: 500});
  if (kw) params.set('keyword', kw);
  if (dtState.typeFilter) params.set('type', dtState.typeFilter);
  const resp = await fetch('/api/dingtalk/sessions?' + params);
  const data = await resp.json();
  if (reqSeq !== dtState.sessionReqSeq) return;
  const list = document.getElementById('dtSessionList');
  const convs = data.conversations || [];
  if (!kw && !dtState.typeFilter) dtState.conversationsCount = convs.length;
  document.getElementById('dtSessionCount').textContent = `${convs.length} 个会话`;
  if (!convs.length) {
    list.innerHTML = '<div style="text-align:center;padding:24px;color:var(--subtle);font-size:12.5px;">暂无钉钉会话</div>';
    return;
  }
  list.innerHTML = convs.map(c => {
    const label = c.title || c.cid;
    return `
      <div class="session-item ${c.cid === dtState.currentCid ? 'active' : ''}"
           data-cid="${escapeHtml(c.cid)}"
           data-title="${escapeHtml(label)}"
           data-type="${escapeHtml(c.type || '')}"
           onclick="selectDtSessionEl(this)">
        <div class="avatar" style="background:${hashColor(label)};">${escapeHtml(avatarChar(label))}</div>
        <div class="session-body">
          <div class="session-name">${c.is_top ? '📌 ' : ''}${escapeHtml(label)}</div>
          <div class="session-meta">
            <span class="session-type">${c.type === 'single' ? '单聊' : ('群聊' + (c.member_count ? ' · ' + c.member_count + '人' : ''))}</span>
            <span class="session-time">${c.last_message_time ? formatTime(c.last_message_time) : ''}</span>
          </div>
        </div>
      </div>`;
  }).join('');
  updateOverviewDashboard();
}

function selectDtSessionEl(el) {
  selectDtSession(el.dataset.cid, el.dataset.title, el.dataset.type);
}

async function selectDtSession(cid, title, type) {
  dtState.currentCid = cid;
  dtState.currentTitle = title || cid;
  dtState.currentType = type || '';
  dtState.currentOffset = 0;
  document.getElementById('dtMsgSearchInput').value = '';
  document.querySelectorAll('#dtSessionList .session-item').forEach(el => el.classList.toggle('active', el.dataset.cid === cid));
  document.getElementById('dtChatTitle').textContent = dtState.currentTitle;
  document.getElementById('dtChatBadge').textContent = (type === 'single' ? '单聊' : '群聊') + ' · ' + cid;
  renderDtEmptyOrChat();
  document.getElementById('dtMessageArea').innerHTML = '<div style="text-align:center;color:var(--subtle);padding:20px;">加载中...</div>';
  await loadDtMessages(cid, true);
}

function renderDtMessageHtml(m) {
  const sender = m.sender_name || (m.sender_id != null ? String(m.sender_id) : '');
  const tname = m.type_name || '';
  const tag = tname && tname !== '文本'
    ? `<span class="msg-type-tag ${m.content_type === 2 ? 'image' : (m.content_type === 501 ? 'file' : '')}">${escapeHtml(tname)}</span>`
    : '';
  const avHtml = `<div class="msg-avatar" style="background:${hashColor(sender || 'D')};">${escapeHtml(avatarChar(sender || '钉'))}</div>`;
  let parts = [];
  if (m.text && !(m.content_type === 2 && m.image_info && m.image_info.cached)) {
    parts.push(linkifyText(m.text));
  }
  const imgs = (m.image_info && m.image_info.images) || [];
  for (const im of imgs) {
    if (im.local_path) {
      const src = '/api/dingtalk/media?path=' + encodeURIComponent(im.local_path);
      parts.push(renderAuthImgTag(src, 'loading="lazy" onclick="openLightbox(this.src)" title="点击放大查看"'));
    }
  }
  for (const a of (m.attachments || [])) {
    if (a.filename) {
      parts.push(renderFileCardHtml(a.filename, a.file_size || a.size || 0, a.local_path || '', 'dingtalk', !!(a.local_available && a.local_path)));
    }
  }
  const body = parts.join('<br>') || '<i style="color:var(--subtle)">[空消息]</i>';
  return `<div class="msg-row">
    ${avHtml}
    <div class="msg">
      <div class="msg-meta">${sender ? `<span class="msg-sender">${escapeHtml(sender)}</span>` : ''}<span class="msg-time">${escapeHtml(m.created_at_str || '')}</span></div>
      <div class="msg-bubble">${body}${tag}</div>
    </div>
  </div>`;
}

async function loadDtMessages(cid, reset = false) {
  if (reset) dtState.currentOffset = 0;
  const params = new URLSearchParams({cid, limit: 50, offset: dtState.currentOffset});
  const resp = await fetch('/api/dingtalk/messages?' + params);
  const data = await resp.json();
  const area = document.getElementById('dtMessageArea');
  if (reset) area.innerHTML = '';
  const msgs = data.messages || [];
  const html = msgs.map(renderDtMessageHtml).join('');
  if (msgs.length === 0 && dtState.currentOffset === 0) {
    area.innerHTML = '<div style="text-align:center;color:var(--subtle);padding:24px;">暂无消息</div>';
  } else {
    const oldLoadMore = area.querySelector('.load-more');
    if (oldLoadMore) oldLoadMore.remove();
    if (dtState.currentOffset === 0) area.innerHTML = html;
    else area.insertAdjacentHTML('afterbegin', html);
    if (dtState.currentOffset + msgs.length < (data.total || 0)) {
      area.insertAdjacentHTML('afterbegin', '<div class="load-more"><button class="btn btn-sm" onclick="loadDtMore()">加载更早消息</button></div>');
    }
  }
  if (reset) area.scrollTop = area.scrollHeight;
  dtState.currentOffset += msgs.length;
}

function loadDtMore() {
  if (dtState.currentCid) loadDtMessages(dtState.currentCid, false);
}

function debounceDtMsgSearch() {
  clearTimeout(dtState.msgSearchTimer);
  dtState.msgSearchTimer = setTimeout(runDtMsgSearch, 300);
}

async function runDtMsgSearch() {
  if (!dtState.currentCid) return;
  const q = document.getElementById('dtMsgSearchInput').value.trim();
  if (!q) {
    await loadDtMessages(dtState.currentCid, true);
    return;
  }
  const params = new URLSearchParams({q, cid: dtState.currentCid, limit: 100});
  const resp = await fetch('/api/dingtalk/search?' + params);
  const data = await resp.json();
  const area = document.getElementById('dtMessageArea');
  const results = data.results || [];
  if (!results.length) {
    area.innerHTML = `<div style="text-align:center;color:var(--subtle);padding:24px;">未找到包含 “${escapeHtml(q)}” 的消息</div>`;
    return;
  }
  area.innerHTML = `<div style="font-size:12px;color:var(--muted);margin-bottom:4px;">找到 ${results.length} 条匹配消息</div>`
    + results.map(renderDtMessageHtml).join('');
}

async function exportDtCurrentCsv() {
  if (!dtState.currentCid) return;
  const resp = await fetch('/api/dingtalk/export-csv-save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({cid: dtState.currentCid, name: dtState.currentTitle}),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (data.success) {
    showToast('已导出至：' + data.path);
    return;
  }
  if (data.fallback_download) {
    const dlUrl = '/api/dingtalk/export-csv?cid=' + encodeURIComponent(dtState.currentCid)
      + '&name=' + encodeURIComponent(dtState.currentTitle);
    await downloadWithSessionToken(dlUrl, (dtState.currentTitle || 'dingtalk') + '.csv');
    return;
  }
  showToast(data.error || '导出失败');
}

async function exportDtBundle(currentOnly = false) {
  const payload = {create_zip: true};
  if (currentOnly) {
    if (!dtState.currentCid) return;
    payload.cids = [dtState.currentCid];
  }
  const resp = await fetch('/api/dingtalk/export-bundle', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  if (data.cancelled) return;
  if (!data.started) {
    showToast(data.message || '无法启动导出');
    return;
  }
  showDtProgress(data.task.message || '正在导出钉钉聊天记录...', 'running');
  pollTask();
}

/* ================================================================
   AI Integration Center (MCP + HTTP REST API)
   ================================================================ */
let aiState = {
  enabled: true,
  token: '',
  tokenVisible: false,
  mcpUrl: '',
  restUrl: '',
  openApiUrl: '',
  tools: [],
  activeTab: 'workbuddy',
  toolFilter: 'all',
};

async function loadAiStatus() {
  try {
    const resp = await fetch('/api/ai/status');
    const data = await resp.json();
    aiState.enabled = !!data.enabled;
    aiState.token = data.api_token || '';
    aiState.mcpUrl = data.mcp_url || '';
    aiState.restUrl = data.rest_base_url || '';
    aiState.openApiUrl = data.openapi_url || '';
    aiState.tools = data.tools || [];
    renderAiView();
    updateSidebarAndOverviewIndicators();
  } catch (e) {
    console.error(e);
  }
}

function filterAiTools(cat, btn) {
  aiState.toolFilter = cat;
  if (btn) {
    document.querySelectorAll('#aiToolFilterBar .chip').forEach(c => c.classList.remove('active'));
    btn.classList.add('active');
  }
  renderAiToolGrid();
}

function renderAiToolGrid() {
  const items = aiState.tools.filter(t => {
    if (aiState.toolFilter === 'all') return true;
    return (t.name || '').startsWith(aiState.toolFilter + '_');
  });
  document.getElementById('aiToolCount').textContent = aiState.tools.length;
  document.getElementById('aiToolGrid').innerHTML = items.map(tool => `
    <div class="tool-card">
      <div class="tool-head">
        <span class="tool-name">${escapeHtml(tool.name)}</span>
        <span class="tag">${t('只读', 'Read-Only')}</span>
      </div>
      <div class="tool-desc">${escapeHtml(tool.description)}</div>
    </div>
  `).join('');
}

function renderAiView() {
  const pill = document.getElementById('aiStatusPill');
  const txt = document.getElementById('aiStatusText');
  const btn = document.getElementById('aiToggleBtn');
  pill.classList.toggle('online', aiState.enabled);
  txt.textContent = aiState.enabled ? t('服务已开启', 'Service Running') : t('服务已停用', 'Service Stopped');
  btn.textContent = aiState.enabled ? t('停用服务', 'Disable') : t('开启服务', 'Enable');

  document.getElementById('aiMcpUrl').textContent = aiState.mcpUrl || '-';
  document.getElementById('aiRestUrl').textContent = aiState.restUrl || '-';
  document.getElementById('aiOpenApiUrl').textContent = aiState.openApiUrl || '-';
  document.getElementById('aiTokenVal').textContent = aiState.tokenVisible
    ? aiState.token
    : (aiState.token ? aiState.token.slice(0, 8) + '••••••••••••••••••••' : '-');
  document.getElementById('aiTokenVisBtn').textContent = aiState.tokenVisible ? t('隐藏', 'Hide') : t('显示', 'Show');

  renderAiToolGrid();
  renderAiSnippet();
}

function toggleAiTokenVis() {
  aiState.tokenVisible = !aiState.tokenVisible;
  renderAiView();
}

function switchAiSnippet(tab) {
  aiState.activeTab = tab;
  document.querySelectorAll('#aiSnippetTabs .tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
  renderAiSnippet();
}

function buildAiSnippet(tab) {
  const url = aiState.mcpUrl || 'http://127.0.0.1:18765/mcp';
  const rest = aiState.restUrl || 'http://127.0.0.1:18765/api/v1';
  const tok = aiState.token || 'YOUR_TOKEN';

  if (tab === 'workbuddy') {
    return {
      hint: t(
        '在 WorkBuddy 的 MCP 设置中添加 Streamable HTTP 服务并粘贴以下 JSON 配置（如界面不支持自定义请求头，URL 可填 ' + url + '?token=' + tok + '）：',
        'Add a Streamable HTTP MCP server in WorkBuddy settings using the JSON config below (if custom headers are unsupported, use URL ' + url + '?token=' + tok + '):'
      ),
      code: JSON.stringify({
        mcpServers: {
          chatspool: {
            type: 'streamableHttp',
            url: url,
            headers: {
              Authorization: 'Bearer ' + tok,
            },
          },
        },
      }, null, 2),
      extraHint: '',
      extraCode: '',
    };
  }
  if (tab === 'orca') {
    return {
      hint: t(
        '在 Orca 的 MCP 配置中添加 Streamable HTTP 服务并粘贴以下 JSON 配置（如界面不支持自定义请求头，URL 可填 ' + url + '?token=' + tok + '）：',
        'Add a Streamable HTTP MCP server in Orca MCP settings using the JSON config below (if custom headers are unsupported, use URL ' + url + '?token=' + tok + '):'
      ),
      code: JSON.stringify({
        mcpServers: {
          chatspool: {
            type: 'streamableHttp',
            url: url,
            headers: {
              Authorization: 'Bearer ' + tok,
            },
          },
        },
      }, null, 2),
      extraHint: '',
      extraCode: '',
    };
  }
  if (tab === 'codex') {
    return {
      hint: t(
        '追加到 Codex 配置文件 ~/.codex/config.toml 中（Windows 路径：C:\\Users\\<用户名>\\.codex\\config.toml）：',
        'Append to Codex config ~/.codex/config.toml (Windows: C:\\Users\\<user>\\.codex\\config.toml):'
      ),
      code: `[mcp_servers.chatspool]\nurl = "${url}"\nhttp_headers = { "Authorization" = "Bearer ${tok}" }`,
      extraHint: '',
      extraCode: '',
    };
  }
  return {
    hint: t(
      '适用于所有支持标准 Streamable HTTP 协议的 MCP 客户端（如界面不支持自定义请求头，URL 可填 ' + url + '?token=' + tok + '）：',
      'Works with any standard Streamable HTTP MCP client (if custom headers are unsupported, use URL ' + url + '?token=' + tok + '):'
    ),
    code: JSON.stringify({
      mcpServers: {
        chatspool: {
          type: 'streamableHttp',
          url: url,
          headers: {
            Authorization: 'Bearer ' + tok,
          },
        },
      },
    }, null, 2),
    extraHint: t(
      'HTTP / PowerShell 调用示例（使用 Bearer Token 直接请求本地 REST API 与 OpenAPI Schema）：',
      'HTTP / PowerShell example (call local REST API & OpenAPI Schema with Bearer Token):'
    ),
    extraCode: t(
      `# 1. 查看已接入平台状态\ncurl.exe -H "Authorization: Bearer ${tok}" "${rest}/status"\n\n# 2. 跨平台联合搜索\ncurl.exe -H "Authorization: Bearer ${tok}" "${rest}/search?keyword=培训"\n\n# 3. PowerShell 调用示例\nInvoke-RestMethod -Headers @{ Authorization = "Bearer ${tok}" } -Uri "${rest}/status"\n\n# 4. 获取 OpenAPI 3.0 Schema\ncurl.exe -H "Authorization: Bearer ${tok}" "${rest}/openapi.json"`,
      `# 1. Check connected platform status\ncurl.exe -H "Authorization: Bearer ${tok}" "${rest}/status"\n\n# 2. Cross-platform search\ncurl.exe -H "Authorization: Bearer ${tok}" "${rest}/search?keyword=meeting"\n\n# 3. PowerShell request\nInvoke-RestMethod -Headers @{ Authorization = "Bearer ${tok}" } -Uri "${rest}/status"\n\n# 4. Fetch OpenAPI 3.0 Schema\ncurl.exe -H "Authorization: Bearer ${tok}" "${rest}/openapi.json"`
    ),
  };
}

function renderAiSnippet() {
  const validTabs = ['workbuddy', 'orca', 'codex', 'standard'];
  if (!validTabs.includes(aiState.activeTab)) aiState.activeTab = 'workbuddy';
  document.querySelectorAll('#aiSnippetTabs .tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === aiState.activeTab));
  const s = buildAiSnippet(aiState.activeTab);
  document.getElementById('aiSnippetHint').textContent = s.hint;
  document.getElementById('aiSnippetCode').textContent = s.code;
  const extraWrap = document.getElementById('aiSnippetExtraWrap');
  if (extraWrap) {
    if (s.extraCode) {
      extraWrap.style.display = 'block';
      document.getElementById('aiSnippetExtraHint').textContent = s.extraHint || '';
      document.getElementById('aiSnippetExtraCode').textContent = s.extraCode;
      const extraBtn = document.getElementById('aiSnippetExtraCopyBtn');
      if (extraBtn) extraBtn.textContent = t('复制 HTTP 示例', 'Copy HTTP Example');
    } else {
      extraWrap.style.display = 'none';
    }
  }
}

function copyCurrentSnippet() {
  const s = buildAiSnippet(aiState.activeTab);
  copyText(s.code);
}

function copyExtraSnippet() {
  const s = buildAiSnippet(aiState.activeTab);
  if (s.extraCode) copyText(s.extraCode);
}

async function toggleAiService() {
  const resp = await fetch('/api/ai/toggle', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({enabled: !aiState.enabled}),
  });
  const data = await resp.json();
  if (data.success) {
    aiState.enabled = !!data.status.enabled;
    renderAiView();
    updateSidebarAndOverviewIndicators();
    showToast(aiState.enabled ? '本地 AI 服务已开启' : '本地 AI 服务已停用');
  }
}

async function regenerateAiToken() {
  if (!confirm(t(
    '重新生成 Token 后，旧配置将立即失效，需重新粘贴到 WorkBuddy / Orca / Codex / 标准 MCP 客户端。确认继续？',
    'Regenerating the token invalidates existing configs. You will need to update WorkBuddy / Orca / Codex / Standard MCP clients. Continue?'
  ))) return;
  const resp = await fetch('/api/ai/regenerate-token', {method: 'POST'});
  const data = await resp.json();
  if (data.success) {
    aiState.token = data.status.api_token;
    renderAiView();
    showToast('已生成新的 API Token');
  }
}

async function testAiService() {
  const out = document.getElementById('aiSelfTestResult');
  out.style.display = 'block';
  out.style.background = 'var(--primary-soft)';
  out.style.color = 'var(--primary-text)';
  out.textContent = '正在测试 MCP (/mcp) 与 REST API (/api/v1/status)...';
  try {
    const r1 = await fetch('/mcp', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + aiState.token,
      },
      body: JSON.stringify({
        jsonrpc: '2.0', id: 1, method: 'initialize',
        params: {protocolVersion: '2025-03-26', capabilities: {}, clientInfo: {name: 'self-test', version: '1.0'}},
      }),
    });
    if (!r1.ok) throw new Error('MCP initialize 返回 HTTP ' + r1.status);
    const j1 = await r1.json();
    const r2 = await fetch('/mcp', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + aiState.token,
      },
      body: JSON.stringify({jsonrpc: '2.0', id: 2, method: 'tools/list', params: {}}),
    });
    const j2 = await r2.json();
    const r3 = await fetch('/api/v1/status', {
      headers: {'Authorization': 'Bearer ' + aiState.token},
    });
    if (!r3.ok) throw new Error('REST /api/v1/status 返回 HTTP ' + r3.status);
    const count = (j2.result && j2.result.tools) ? j2.result.tools.length : 0;
    out.style.background = 'var(--success-soft)';
    out.style.color = 'var(--success-text)';
    out.textContent = `✓ 自检通过！MCP (${j1.result.protocolVersion}) 返回 ${count} 个工具，HTTP REST /api/v1/status 正常响应。`;
  } catch (e) {
    out.style.background = 'var(--danger-soft)';
    out.style.color = 'var(--danger-text)';
    out.textContent = '✕ 自检失败：' + (e.message || e);
  }
}

/* ================================================================
   Scheduled Read-Only Change-Detection Sync
   ================================================================ */
let syncHourOptsReady = false;

function ensureSyncHourOptions() {
  if (syncHourOptsReady) return;
  syncHourOptsReady = true;
  const startSel = document.getElementById('syncStartHour');
  const endSel = document.getElementById('syncEndHour');
  if (!startSel || !endSel) return;
  const startOpts = [];
  for (let h = 0; h <= 23; h++) {
    const label = String(h).padStart(2, '0') + ':00';
    startOpts.push(`<option value="${h}">${label}</option>`);
  }
  const endOpts = [];
  for (let h = 1; h <= 24; h++) {
    const label = String(h).padStart(2, '0') + ':00';
    endOpts.push(`<option value="${h}">${label}</option>`);
  }
  startSel.innerHTML = startOpts.join('');
  endSel.innerHTML = endOpts.join('');
}

function updateSyncTimelinePreview(shArg, ehArg) {
  const sh = shArg !== undefined ? Number(shArg) : parseInt(document.getElementById('syncStartHour').value || '8', 10);
  const eh = ehArg !== undefined ? Number(ehArg) : parseInt(document.getElementById('syncEndHour').value || '22', 10);
  const lbl = document.getElementById('syncWindowLabel');
  const fill = document.getElementById('syncTimelineFill');
  if (lbl) lbl.textContent = `${String(sh).padStart(2, '0')}:00 — ${String(eh).padStart(2, '0')}:00`;
  if (fill) {
    if (sh < eh) {
      fill.style.left = (sh / 24 * 100).toFixed(2) + '%';
      fill.style.width = ((eh - sh) / 24 * 100).toFixed(2) + '%';
    } else if (sh === eh) {
      fill.style.left = '0%';
      fill.style.width = '100%';
    } else {
      fill.style.left = (sh / 24 * 100).toFixed(2) + '%';
      fill.style.width = ((24 - sh) / 24 * 100).toFixed(2) + '%';
    }
  }
}

function renderSyncState(data) {
  ensureSyncHourOptions();
  state.syncData = data;
  const cfg = (data && data.config) || {enabled: true, interval_minutes: 60, start_hour: 8, end_hour: 22};
  const st = (data && data.status) || {};

  document.getElementById('syncEnabled').checked = !!cfg.enabled;
  document.getElementById('syncInterval').value = String(cfg.interval_minutes || 60);
  document.getElementById('syncStartHour').value = String(cfg.start_hour ?? 8);
  document.getElementById('syncEndHour').value = String(cfg.end_hour ?? 22);
  updateSyncTimelinePreview(cfg.start_hour ?? 8, cfg.end_hour ?? 22);

  const pill = document.getElementById('syncStatusPill');
  const pillTxt = document.getElementById('syncStatusPillText');
  const winStr = `${String(cfg.start_hour).padStart(2, '0')}:00 - ${String(cfg.end_hour).padStart(2, '0')}:00`;
  if (!cfg.enabled) {
    pill.classList.remove('online');
    pillTxt.textContent = t('已停用', 'Disabled');
  } else if (st.in_window) {
    pill.classList.add('online');
    pillTxt.textContent = isEn() ? `Active · Every ${cfg.interval_minutes}m` : `运行中 · 每 ${cfg.interval_minutes} 分钟`;
  } else {
    pill.classList.remove('online');
    pillTxt.textContent = isEn() ? `Paused (${winStr})` : `休眠中（${winStr}）`;
  }

  const lastCheck = st.last_check_at ? formatTime(st.last_check_at) : t('尚未检测', 'Not checked yet');
  const lastSync = st.last_sync_at ? formatTime(st.last_sync_at) : t('暂无自动同步记录', 'No auto-sync yet');
  const nextCheck = (cfg.enabled && st.next_check_at) ? formatTime(st.next_check_at) : '—';
  const pendingTag = st.has_pending_changes
    ? `<span class="tag amber">${t('发现新消息待同步', 'New messages pending')}</span>`
    : `<span class="tag green">${t('全部已解密平台均为最新', 'All decrypted platforms up to date')}</span>`;

  const platEnMap = {wecom: 'WeCom', wechat: 'WeChat', qq: 'QQ', dingtalk: 'DingTalk'};
  const plats = Array.isArray(st.platforms) ? st.platforms : [];
  const activePlats = plats.filter(p => p.ready > 0);
  const platBarHtml = activePlats.length
    ? `<div class="sync-plat-pills"><span style="font-size:11.5px;color:var(--muted);">${t('同步范围：', 'Covered:')}</span>` +
      activePlats.map(p => {
        const nm = isEn() ? (platEnMap[p.id] || p.name) : p.name;
        const cls = p.pending > 0 ? 'tag amber' : 'tag green';
        return `<span class="${cls}">${escapeHtml(nm)} (${p.ready})</span>`;
      }).join('') + '</div>'
    : `<div class="sync-plat-pills"><span style="font-size:11.5px;color:var(--muted);">${t('同步范围：暂未有已解密平台（完成任意平台解密后自动加入）', 'Covered: No decrypted platforms yet')}</span></div>`;

  document.getElementById('syncStatusDetail').innerHTML =
    platBarHtml +
    `<div><strong>${t('状态：', 'Status: ')}</strong>${escapeHtml(st.last_result || t('等待检测', 'Waiting'))} &nbsp; ${pendingTag}</div>` +
    `<div><strong>${t('上次检测：', 'Last Check: ')}</strong>${escapeHtml(lastCheck)} &nbsp;|&nbsp; <strong>${t('上次同步：', 'Last Sync: ')}</strong>${escapeHtml(lastSync)} &nbsp;|&nbsp; <strong>${t('下次检测：', 'Next Check: ')}</strong>${escapeHtml(nextCheck)}</div>`;

  updateOverviewDashboard();
}

async function loadSyncConfig() {
  try {
    const resp = await fetch('/api/sync/config');
    const data = await resp.json();
    renderSyncState(data);
  } catch (e) {
    console.error(e);
  }
}

async function saveSyncConfig() {
  const payload = {
    enabled: document.getElementById('syncEnabled').checked,
    interval_minutes: parseInt(document.getElementById('syncInterval').value, 10),
    start_hour: parseInt(document.getElementById('syncStartHour').value, 10),
    end_hour: parseInt(document.getElementById('syncEndHour').value, 10),
  };
  const resp = await fetch('/api/sync/config', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  if (data.success) {
    renderSyncState(data);
    showToast(t('定时同步设置已保存', 'Auto-sync settings saved'));
  } else {
    showToast(data.error || t('保存失败', 'Failed to save'));
  }
}

async function runSyncCheckNow() {
  const btn = document.getElementById('syncCheckNowBtn');
  if (btn) { btn.disabled = true; btn.textContent = t('检测中...', 'Checking...'); }
  try {
    const resp = await fetch('/api/sync/check-now', {method: 'POST'});
    const data = await resp.json();
    if (data.sync) renderSyncState(data.sync);
    if (data.accounts) {
      state.accounts = data.accounts;
      renderAccountSelector();
    }
    const syncedPlats = data.synced_platforms || [];
    if (data.synced) {
      if (!syncedPlats.length || syncedPlats.includes('wecom')) {
        await loadSessions(document.getElementById('sessionSearch').value);
      }
      if (syncedPlats.includes('wechat')) await loadWxStatus();
      if (syncedPlats.includes('qq')) await loadQqStatus();
      if (syncedPlats.includes('dingtalk')) await loadDtStatus();
    }
    showToast(data.message || t('检测完成', 'Check completed'));
  } catch (e) {
    showToast(t('检测失败', 'Check failed'));
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = t('立即检测变更', 'Check Now'); }
  }
}

if (currentLang === 'en') applyLang('en', true);
bootstrap();
</script>
</body>
</html>
"""
