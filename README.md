# ChatSpool（语脉）

[![GitHub Stars](https://img.shields.io/github/stars/LinChunQ/chatspool?style=flat-square&logo=github&label=Stars)](https://github.com/LinChunQ/chatspool/stargazers)
[![GitHub Downloads](https://img.shields.io/github/downloads/LinChunQ/chatspool/total?style=flat-square&logo=github&label=Downloads)](https://github.com/LinChunQ/chatspool/releases)
[![GitHub Release](https://img.shields.io/github/v/release/LinChunQ/chatspool?style=flat-square&logo=github&label=Release)](https://github.com/LinChunQ/chatspool/releases/latest)
[![License: MIT](https://img.shields.io/github/license/LinChunQ/chatspool?style=flat-square&label=License)](./LICENSE)

> **AI 时代，打通你本地聊天与邮件工具的最后一步。**
> *The last mile connecting your local chat and email tools to AI — 100% local, read-only, and privacy-first.*

在 AI 时代，你的代码、文档与笔记早已接入 Agent，唯独每天承载最多上下文与决策的聊天记录和邮件，仍被锁在各自封闭的本地客户端里。

**ChatSpool（语脉）** 致力于补齐个人 AI 工作流的**最后一公里**：纯本地、只读解析你本人有权访问的 **微信、企业微信、QQ、钉钉、QQ 邮箱、Gmail** 数据，支持多格式规范导出，并通过标准 **MCP Streamable HTTP**（`/mcp`）与 **HTTP REST API**（`/api/v1/*`）安全接入 WorkBuddy、Orca、Codex 及任意 MCP 客户端——让 AI 真正读懂你的日常沟通，自动完成跨平台检索、每日/每周工作总结与事项梳理，且**数据全程不出本机**。

## 界面预览

| 微信 (WeChat 3.x / 4.x) | QQ (NTQQ) |
| :---: | :---: |
| ![微信本地解密与图片解码预览](./assets/screenshots/01-wechat.jpg) | ![QQ NTQQ 本地解密与群聊导出预览](./assets/screenshots/02-qq.jpg) |
| **钉钉 (DingTalk V2 / V3)** | **谷歌邮箱 (Gmail IMAP / OAuth 2.0)** |
| ![钉钉本地解密与文件附件预览](./assets/screenshots/03-dingtalk.jpg) | ![Gmail 只读缓存与 HTML 富文本预览](./assets/screenshots/04-gmail.jpg) |

## 支持平台一览

| 平台 | 目录 | 状态 | 支持能力 | 导出格式 |
| --- | --- | --- | --- | --- |
| **企业微信 (WeCom)** | `chatmcp/platforms/wecom/` | 已支持 | 进程内存提取密钥、wxSQLite3 AES-128-CBC 解密、SQLite WAL 实时合并、定时变更同步、MCP 检索 | CSV / JSON+图片+附件 ZIP |
| **钉钉 (DingTalk)** | `chatmcp/platforms/dingtalk/` | 已支持 | V2/V3 自动探测与本地解密、本地图片与附件浏览、单会话与批量导出、MCP 检索 | CSV / JSON+图片+附件 ZIP |
| **邮箱 (QQ 邮箱 / IMAP)** | `chatmcp/platforms/mail/` | 已支持 | QQ 邮箱 / 腾讯企业邮 / 自定义 IMAP 只读接入（DPAPI 本地加密凭据）、含 Outlook Graph 模块 | EML / CSV / 批量归档 |
| **谷歌邮箱 (Gmail)** | `chatmcp/platforms/gmail/` | 已支持 | 支持 16 位应用专用密码（IMAP4_SSL）与 Google OAuth 2.0（Gmail REST API v1）双模式只读接入、内置 HTTP/SOCKS5 代理隧道、DPAPI 加密凭据、Gmail 语法检索与 MCP 接入 | EML / CSV / JSON / Markdown / 批量归档 |
| **飞书 (Feishu / Lark)** | `chatmcp/platforms/feishu/` | 规划中 | 预留标准平台包、数据目录与导出目录规范 | CSV / JSON / ZIP |
| **微信 (WeChat)** | `chatmcp/platforms/wechat/` | 已支持 | 适配 PC 微信 3.x / 4.x 密钥提取与 SQLCipher 3/4 + WAL 解密、图片 `.dat` 实时解码、参考 WeFlow 多格式导出与会话统计、MCP 检索 | CSV / JSON / HTML / Markdown / TXT / ZIP |
| **QQ (NTQQ / PC QQ)** | `chatmcp/platforms/qq/` | 已支持 | 自动探测 NTQQ `nt_db`、去 1024B 头 + SQLCipher 4 + WAL 解密、运行中 QQ 进程只读内存密钥扫描与手动密钥、`40800` Protobuf 解析、统计与 MCP 检索 | CSV / JSON / HTML / Markdown / TXT / ZIP |

## 项目源码结构

每个平台的解密、读取、导出与独立命令行工具均严格隔离在 `chatmcp/platforms/<平台>/` 下，共享层仅负责工作台、统一存储规范与 MCP/REST 服务：

```text
.
├── pyproject.toml                   # Python 包元数据（包名 chatspool，内部模块保持 chatmcp）
├── chatmcp_desktop.py               # 桌面工作台 + 本地 MCP 服务主入口（pywebview + Flask）
├── build_exe.py                     # PyInstaller 打包脚本 -> dist/ChatSpool/ChatSpool.exe
└── chatmcp/
    ├── __init__.py
    ├── __main__.py                  # 支持 python -m chatmcp
    ├── paths.py                     # 统一本地数据 & 分平台导出目录规范 + 旧版自动迁移
    ├── desktop_app.py               # 桌面端 Flask 后端与任务调度
    ├── desktop_ui.py                # 桌面端前端 UI
    ├── ai_tools.py                  # 面向 AI 的跨平台工具注册表与 OpenAPI Schema
    ├── mcp/
    │   └── http_server.py           # MCP Streamable HTTP (JSON-RPC 2.0) 服务端
    └── platforms/
        ├── base.py                  # 平台规范基类（PlatformSpec / ExportResult / PlatformAdapter）
        ├── wecom/                   # 企业微信（crypto / db / reader / exporter / cli / web / launcher / find_key / decrypt_cli）
        ├── dingtalk/                # 钉钉（decrypt / reader / manager）
        ├── mail/                    # 邮箱（qqmail / outlook）
        ├── gmail/                   # 谷歌邮箱 Gmail（应用专用密码 IMAP4_SSL + Google OAuth 2.0 REST API）
        ├── feishu/                  # 飞书（预留骨架）
        ├── wechat/                  # 微信（decrypt / reader / exporter / manager，适配 3.x/4.x & WeFlow 风格导出）
        └── qq/                      # QQ（NTQQ decrypt / 40800 reader / exporter / manager）
```

## 本地数据与分平台导出目录规范

运行期数据默认持久化保存在 `%LOCALAPPDATA%\ChatMCP\data`（设置环境变量 `CHATMCP_PORTABLE=1` 可切换为程序同级 `data/` 便携模式；首次启动会自动无损兼容迁移旧版 `%LOCALAPPDATA%\WeComChatViewer\data`）：

```text
%LOCALAPPDATA%\ChatMCP\data\
├── config\
│   ├── ai_service.json              # 本地 MCP/REST 开关与 Bearer Token
│   └── sync_config.json             # 定时只读变更同步配置
├── logs\
│   └── app.log                      # 运行日志
├── platforms\                       # 各平台独立的密钥、解密库与本地缓存
│   ├── wecom\
│   │   ├── custom_accounts.json
│   │   └── <uid>\{key.txt, sync_fingerprint.json, decrypted\}
│   ├── dingtalk\
│   │   ├── accounts.json
│   │   └── <account_id>\decrypted\dingtalk.db
│   ├── mail\
│   │   ├── qqmail\{qqmail_accounts.dpapi, qqmail_cache.db}
│   │   └── outlook\{mail_config.json, mail_tokens.dpapi, mail_cache.db}
│   ├── gmail\                       # gmail_accounts.dpapi / gmail_oauth_config.dpapi / gmail_cache.db
│   ├── feishu\                      # 预留
│   ├── wechat\                      # 预留
│   └── qq\                          # 预留
└── exports\                         # 各平台规范的分目录导出路径
    ├── wecom\                       # 企微默认导出目录（CSV / ZIP）
    ├── dingtalk\                    # 钉钉默认导出目录（CSV / bundle_<时间>）
    ├── mail\                        # 邮箱默认导出目录（EML / CSV / batch_<时间>）
    ├── gmail\                       # Gmail 默认导出目录（EML / CSV / JSON / Markdown / batch_<时间>）
    ├── feishu\                      # 预留
    ├── wechat\                      # 预留
    └── qq\                          # 预留
```

> 即使导出时通过系统弹窗选择了自定义目标文件夹，批量/打包导出也会自动在目标目录下按 `<平台>/<前缀>_<时间戳>` 分目录落盘，避免不同平台导出文件混杂。

## 快速开始

### 1. 克隆仓库并安装依赖

```powershell
git clone https://github.com/LinChunQ/chatspool.git
cd chatspool
pip install pycryptodomex flask requests click pywebview
# 或以可编辑模式安装（提供 chatspool 命令行入口）：
pip install -e .
# 如需打包为 Windows 独立 .exe：
pip install pyinstaller
```

### 2. 启动桌面工作台 & 本地 MCP 服务

```powershell
python .\chatmcp_desktop.py
# 或以模块 / 命令行方式启动：
python -m chatmcp
chatspool
# 仅启动后台服务（无桌面窗口，适合纯 MCP/测试）：
python .\chatmcp_desktop.py --serve-only
```

启动后默认在 `http://127.0.0.1:18765` 暴露：
- **MCP Streamable HTTP**：`http://127.0.0.1:18765/mcp`（可在桌面端【AI 接入】页一键复制以下 4 类接入配置，Server Key 统一为 `chatspool`）
  1. **WorkBuddy** / **Orca** / **标准 MCP（Standard MCP）**：Streamable HTTP MCP JSON 配置：
     ```json
     {
       "mcpServers": {
         "chatspool": {
           "type": "streamableHttp",
           "url": "http://127.0.0.1:18765/mcp",
           "headers": {
             "Authorization": "Bearer YOUR_TOKEN"
           }
         }
       }
     }
     ```
  2. **Codex**：追加至 `~/.codex/config.toml`：
     ```toml
     [mcp_servers.chatspool]
     url = "http://127.0.0.1:18765/mcp"
     http_headers = { "Authorization" = "Bearer YOUR_TOKEN" }
     ```
  3. **标准 MCP / HTTP REST**：同时附带 `curl` / PowerShell 调用示例，可直接调用 `/api/v1/*` 与 OpenAPI Schema。
- **HTTP REST API**：`http://127.0.0.1:18765/api/v1/*` 与 OpenAPI Schema `/api/v1/openapi.json`

### 3. 一键打包为 `.exe`

```powershell
# 生成绿色免安装桌面版（推荐）
python .\build_exe.py --clean
# 产物：dist\ChatSpool\ChatSpool.exe 与 dist\ChatSpool-win64.zip

# 单文件桌面版 .exe
python .\build_exe.py --onefile --clean
```

### 4. 企微独立命令行工具（可选）

原根目录的企微专用脚本已规范归位至 `chatmcp/platforms/wecom/`：

```powershell
# 提取企微数据库密钥
python -m chatmcp.platforms.wecom.find_key --db "$env:USERPROFILE\Documents\WXWork\<uid>\Data\message.db"

# 解密单个企微数据库（支持 --wal）
python -m chatmcp.platforms.wecom.decrypt_cli --input "...\message.db" --key <32位hex密钥> --output .\Decrypted\message.db

# 企微独立 Web 查看器 / 命令行向导 / JSON CLI
python -m chatmcp.platforms.wecom.web --db-dir "...\Data" --decrypted-dir ".\Decrypted" --port 8765
python -m chatmcp.platforms.wecom.launcher
python -m chatmcp.platforms.wecom.cli --help
```

## 接入新平台开发规范（以飞书 / 微信 / QQ 为例）

1. 在 `chatmcp/platforms/<platform_id>/` 下实现 `decrypt.py`（如加密）、`reader.py`、`manager.py`、`exporter.py`。
2. 在 `chatmcp/platforms/<platform_id>/__init__.py` 中将 `PLATFORM_SPEC.status` 更新为 `"available"`。
3. 所有本地缓存与解密产物统一通过 `layout.platform_data_dir("<platform_id>")` 读写；所有导出产物统一通过 `layout.platform_export_dir("<platform_id>")` / `layout.make_export_run_dir("<platform_id>", ...)` 输出。
4. 在 `chatmcp/ai_tools.py` 中按 `<platform_id>_*` 前缀注册 MCP/REST 工具，并接入 `comm_search_all` 跨平台聚合检索。

## 合规与隐私说明

- 所有解析与解密操作均为只读源数据，不改动任何 IM 客户端原始文件，也不向任何外部服务器上传数据。
- 请仅用于访问与总结你本人或经合法授权的本机聊天与邮件数据。

## 开源协议

本项目采用标准 [MIT License](./LICENSE) 协议开源。

## 免责声明 / Disclaimer

本项目唯一官方仓库为 [`https://github.com/LinChunQ/chatspool`](https://github.com/LinChunQ/chatspool)。本项目基于 MIT 协议“按现状（AS IS）”免费开源，仅供个人学习与本地研究参考，作者不提供任何担保，亦不对使用行为及结果承担责任，请自行遵守适用法律法规与相关平台协议。提及的第三方产品名称与商标均归各自权利人所有，本项目为独立个人开源工具，与相关方及任何同名域名、同名站点或第三方软件均无任何官方隶属、授权、赞助或背书关系。

The sole official repository of this project is [`https://github.com/LinChunQ/chatspool`](https://github.com/LinChunQ/chatspool). Provided "AS IS" under the MIT License for personal and research use only, without warranty or liability of any kind; users are solely responsible for complying with applicable laws and third-party terms. All third-party product names and trademarks belong to their respective owners; this independent open-source project is not affiliated with, authorized by, endorsed by, or sponsored by any of them, nor with any same-name domain, website, or third-party software.
