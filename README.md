<div align="center">

<img src="dekisugi.png" alt="Dekisugi Logo" width="128" height="128" />

# dekisugi

**面向 SteamOS、Bazzite 与 Linux 桌面的轻量、零 pip 依赖原生 GTK3 Mihomo 控制面板**  
*A lightweight, portable, zero-pip native GTK3 + Cairo GUI & systemd lifecycle controller for Mihomo (Clash.Meta) on SteamOS, Bazzite, and Linux.*

[![License: GPL-3.0](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![UI: Native GTK3 + Cairo](https://img.shields.io/badge/UI-Native%20GTK3%20%2B%20Cairo-purple.svg)](#english)
[![Core: Mihomo](https://img.shields.io/badge/Core-Mihomo%20(GPLv3)-green.svg)](https://github.com/MetaCubeX/mihomo)
[![Release](https://img.shields.io/github/v/release/cyuumi/dekisugi?color=brightgreen)](https://github.com/cyuumi/dekisugi/releases/latest)
[![CI](https://github.com/cyuumi/dekisugi/actions/workflows/ci.yml/badge.svg)](https://github.com/cyuumi/dekisugi/actions/workflows/ci.yml)
[![Platform](https://img.shields.io/badge/Platform-SteamOS%20%7C%20Bazzite%20%7C%20Linux-blue)](https://github.com/cyuumi/dekisugi)

[English](#english) | [简体中文](#简体中文) | [Screenshots / 界面预览](#screenshots)

</div>

---

<h2 id="english">English</h2>

### Overview

**dekisugi** is an open-source (GPL-3.0), zero-pip Linux control panel for Mihomo (Clash.Meta). It focuses on predictable core lifecycle management, reliable system network restoration, and native support for both Desktop Mode and SteamOS / Bazzite GameMode.

- **Zero-pip Native GTK3 + Cairo**: Uses only system Python 3, GTK3, Cairo, and `AppIndicator3`/`AyatanaAppIndicator3` fallback under [`dekisugi_app/`](dekisugi_app/). Headless CLI actions (`--start`, `--start-foreground`, `--stop`, `--cleanup-proxy`, `--update`, `--pull-native`) never import GTK or Cairo.
- **Desktop + Fullscreen GameMode UI**: Includes a compact desktop control panel with tray menu alongside a streamlined fullscreen GameMode interface (floating top bar with `LB/RB` Panel/Nodes switching, balanced 50/50 dual columns, DRM display hotplug rescaling, and GameMode-only token-protected QR subscription setup).
- **Predictable `systemd --user` Lifecycle**: Manages `bin/mihomo` via `dekisugi-core.service` (`Type=notify`), serializes core and system-proxy operations with `CORE_LIFECYCLE_LOCK` / `_SYSTEM_PROXY_LOCK`, refuses to report fake stop success when a process stays alive, and attaches `OnFailure=dekisugi-core-cleanup.service` for crash cleanup.
- **Suspend/Resume Recovery & Low Idle Overhead**: Subscribes to `org.freedesktop.login1` `PrepareForSleep` via `Gio.DBus` to verify TUN, drop stale connections, and flush DNS after waking up; stops `/proc` metric sampling and backs off polling while hidden in the tray.
- **Modular Overrides & Custom Nodes**: Keeps user customizations isolated inside `config/overrides/*.yaml`, merged non-destructively into `config/runtime.yaml` with a built-in syntax-highlighted YAML/URI editor, 3-state `Chain-Relay` assembly, and `mihomo -t` validation.
- **Sister Project (Windows)**: If you also use Windows, see [`cyuumi/dekisugiwin`](https://github.com/cyuumi/dekisugiwin).

---

### Core Features

- **Core Lifecycle & Network Safety**
  - Direct `systemd --user` hosting (`Before=graphical-session-pre.target gamescope-session.target`) with rotating error logs (`config/log/app_error.log`).
  - Graceful shutdown disables live TUN first, closes connections, confirms path-scoped process exit (`SIGTERM` -> `SIGKILL`), restores any previously backed-up external proxy transactionally, and flushes DNS caches.
  - Verifies live `tun.enable` state after `PUT /configs?force=true` hot reloads and diagnoses `no_tun_device` / `missing_capability` / `tun_activate_failed` before rolling back.
- **Native Node Switcher + Local Zashboard**
  - Built-in two-column group/provider view with 29 offline Cairo country flags plus globe icon (zero remote flag fetching), delay testing, and outbound mode switching (`Direct` / `Rule` / `Global`).
  - Ships local **zashboard** integration for traffic/connection inspection.
- **Modular Overrides & Chain-Relay Nodes**
  - Separate override blocks for `ports`, `dns`, `sniffer`, `hosts`, `rules` (`+rules` / `rules+` / replace), and `nodes`, plus automatic migration from legacy single-file `config/override.yaml`.
  - Supports 12 proxy URI schemes, residential shorthand, forgiving YAML import, and `DIRECT` / `RELAY_ENTRY` / `RELAY_EXIT` role cycling without leaking internal metadata into `runtime.yaml`.
- **GameMode-only LAN QR Subscription Setup (`18080`)**:
  - Opens port `18080` only while GameMode is running and closes it immediately on exit or `SIGTERM`/`SIGINT` (Desktop mode and tray residency never listen).
  - Embeds a per-session random token in the QR code URL (`HttpOnly; SameSite=Strict` cookie + non-cookie POST CSRF check), hot-reloads Mihomo and refreshes providers automatically on save/pull without restarting the core.
- **SteamOS / Bazzite Out-of-the-Box Support**
  - Portable `Dekisugi.desktop` + `Start_Dekisugi.sh` launcher (auto-fixes executable bits and updates menu/desktop/autostart/Steam paths when the folder is moved).
  - System proxy mode works without a SteamOS user password; password checks and one-time `pkexec` authorization run only when enabling TUN mode or Portal Bypass.
  - Registers a non-Steam shortcut with 4 artwork assets on first desktop launch and respects manual removal afterward.
- **Hardened Self-Updater**
  - Supports TLS 1.2+, fail-closed SHA-256 verification, ELF validation, `.new`/`.old` atomic rollback, multi-route download failover, download cancelation, and ~lightweight `_panel.tar.gz` updates without stopping the core.
- **Default Routing Rules**
  - [`config/default.yaml`](config/default.yaml) includes `Fake-IP` DNS policies compatible with `systemd-resolved`, HTTP/TLS/QUIC sniffing, `gvisor` TUN (IPv4 + IPv6), and 38 binary `.mrs` rule sets tuned mainly for Mainland China network environments.

---

### Installation & Quick Start

#### Release Variants
- **Standard (`dekisugi-linux-amd64-<ver>.tar.gz`)**: Bundles the AVX2 (`GOAMD64=v3`) Mihomo core for modern x86_64 CPUs (including Steam Deck and most Bazzite handhelds/desktops).
- **Compatible (`dekisugi-linux-amd64-<ver>-compatible.tar.gz`)**: Bundles the `GOAMD64=v1` (no-AVX2) core for older CPUs or VMs without AVX2.
- **Panel-only (`dekisugi-linux-amd64-<ver>_panel.tar.gz`)**: Lightweight incremental panel bundle (code, icon, `default.yaml`, `.mrs` rules, licenses) used for in-app updates without stopping the core.

#### Quick Steps
1. Download the matching `.tar.gz` archive (prefer `.tar.gz` to preserve executable bits) and extract it to a fixed directory (e.g., `~/Applications/dekisugi`).
2. Double-click **`Dekisugi.desktop`** (`Dekisugi (Start)`) in Dolphin or run `./Start_Dekisugi.sh` in a terminal. **Do not double-click `dekisugi.py`** directly, as file managers usually open `.py` files in a text editor.
3. Keep `Dekisugi.desktop` and `Start_Dekisugi.sh` together in the extracted folder. If you move or rename the folder later, launch `Dekisugi.desktop` once from the new location to refresh menu, desktop, autostart, and Steam shortcut paths. (If Steam is running during the move, exit Steam once before relaunching so `shortcuts.vdf` updates cleanly; if the core was left running in background, click **Restart Service** once.)
4. On first launch, paste 1–3 subscription URLs in **Enhanced Mode** and click **Save URLs** (or download and validate a native config in **Original Mode**), then start the core.
5. **Passwordless SteamOS note**: System proxy mode, subscriptions, delay tests, autostart, and GameMode shortcut creation do **not** require a user password. Only **TUN Mode** and **Portal Bypass** prompt for one-time authorization; if no password is set yet, the UI guides you to run `passwd` in `Konsole`.

---

### Proxy Modes & Network Restoration

- **TUN Mode (Recommended for GameMode)**: Uses a Layer-3 `Meta/tun` virtual interface to handle TCP, UDP, and DNS transparently, including native Steam login, friends, multiplayer, and downloads.
- **System Proxy Mode (Desktop)**: Configures GNOME GSettings, KDE `kioslaverc`, Flatpak user overrides, `systemd --user` environment variables, and `~/.dekisugi` to point at `127.0.0.1:7890` (no root required).
  - Running apps that do not watch desktop proxy changes (such as already-open terminals) pick up the proxy after restarting the app or enabling **Auto Start** and rebooting.
- **Stopping & Exiting**:
  - Closing the desktop window hides it to the tray without stopping the core.
  - Clicking **Exit** lets you choose between closing the UI only (keeping the core running) or stopping the core and restoring direct networking (or any previously saved external proxy) before exit.

---

### Common Commands & Testing

```bash
# Check background core service status
systemctl --user status dekisugi-core

# Follow core logs
journalctl --user -u dekisugi-core -f

# Stop core and restore direct networking
python3 dekisugi.py --stop

# Run the zero-pip automated test suite
python3 -m unittest discover -s tests -v
```

---

<h2 id="screenshots">Screenshots / 界面预览</h2>

| Control Panel / 控制面板 | Native Nodes / 原生节点页 |
| :---: | :---: |
| ![Control Panel](assets/screenshot_panel.png) | ![Native Nodes](assets/screenshot_nodes.png) |
| Advanced Settings / 高级设置 | Custom & Chain Relay Nodes / 自定义与链式节点 |
| ![Advanced Settings](assets/screenshot_advanced.png) | ![Custom & Chain Relay Nodes](assets/screenshot_custom_nodes.png) |
| GameMode Panel / 游戏模式面板 | GameMode Nodes / 游戏模式节点页 |
| ![GameMode Panel](assets/screenshot_gamemode_panel.png) | ![GameMode Nodes](assets/screenshot_gamemode_nodes.png) |

---

<h2 id="简体中文">简体中文</h2>

### 项目简介

**dekisugi** 是一款面向 SteamOS、Bazzite 与常规 Linux 桌面的开源（GPL-3.0）Mihomo 控制面板，强调低占用、稳定的生命周期管理和退出后的网络状态还原，同时提供桌面面板/托盘界面与掌机 GameMode 全屏手柄界面。

- **零 pip 依赖原生 GTK3 + Cairo**：源码位于 [`dekisugi_app/`](dekisugi_app/)，仅依赖系统自带 Python 3、GTK3、Cairo 与 `AppIndicator3`/`AyatanaAppIndicator3` 自动回退；无头 CLI 命令（`--start`、`--start-foreground`、`--stop`、`--cleanup-proxy`、`--update`、`--pull-native`）不加载 GTK/Cairo。
- **桌面 + GameMode 双界面**：桌面端提供紧凑面板与托盘菜单，GameMode 提供精简全屏手柄界面（悬浮顶栏 `LB/RB` 切换「面板 / 节点」、对称双列等高布局、外接屏 DRM 热插拔缩放以及仅 GameMode 启用的带令牌扫码订阅配置）。
- **稳定的 `systemd --user` 托管**：通过 `dekisugi-core.service`（`Type=notify`）运行 `bin/mihomo`，使用 `CORE_LIFECYCLE_LOCK` / `_SYSTEM_PROXY_LOCK` 串行化启停与代理操作；核心未能确认退出时不会假报成功，并配备 `OnFailure=dekisugi-core-cleanup.service` 处理崩溃后的残留代理清理。
- **休眠唤醒自愈与低后台占用**：通过 `Gio.DBus` 订阅 `org.freedesktop.login1` 的 `PrepareForSleep` 信号，唤醒后核验 TUN、清理旧连接并刷新 DNS；隐藏到托盘时跳过 `/proc` 内存采样并拉长轮询间隔。
- **模块化覆写与自定义节点**：个人定制保存在 `config/overrides/*.yaml`，动态合并到 `config/runtime.yaml`，内置高亮 YAML/URI 编辑器、三态 `Chain-Relay` 链式代理组装和 `mihomo -t` 校验。
- **Windows 姐妹仓库**：如果同时使用 Windows，见 [`cyuumi/dekisugiwin`](https://github.com/cyuumi/dekisugiwin)。

---

### 核心功能

- **生命周期与网络还原**
  - 通过 `systemd --user` 托管（`Before=graphical-session-pre.target gamescope-session.target`），提供线程安全的 2 MB 轮转错误日志（`config/log/app_error.log`）。
  - 停止时先关闭内核 TUN 并断开连接，确认路径作用域内进程退出（`SIGTERM` -> `SIGKILL`），按事务备份还原原有外部代理并刷新 DNS 缓存。
  - `PUT /configs?force=true` 热重载切换 TUN 后会再次核验内核 `tun.enable` 实态，失败时区分 `no_tun_device` / `missing_capability` / `tun_activate_failed` 并自动回滚。
- **原生节点管理 + 本地 Zashboard**
  - 双列代理组/代理集合视图，内置 29 个国家/地区离线 Cairo 矢量旗帜与地球图标（不请求远程旗帜图片），支持测速与 `直连 / 规则 / 全局` 出站模式切换。
  - 集成 **zashboard** 本地 Web 面板查看连接与流量详情。
- **模块化覆写与链式代理**
  - 独立管理 `ports`、`dns`、`sniffer`、`hosts`、`rules`（支持 `+rules` / `rules+` / 整表替换）和 `nodes`，自动兼容迁移旧版单文件 `config/override.yaml`。
  - 支持 12 种常见代理 URI、住宅代理简写与容错 YAML 导入，节点支持 `直连 Direct` / `前置 Entry` / `落地 Exit` 三态切换且不把内部元数据写入 `runtime.yaml`。
- **仅 GameMode 启用的扫码订阅配置（`18080`）**
  - 仅在 GameMode 打开时监听 `18080`，退出或收到 `SIGTERM`/`SIGINT` 立即关闭（桌面模式和托盘常驻完全不监听）。
  - 二维码内嵌会话级随机令牌（`HttpOnly; SameSite=Strict` Cookie + 非 Cookie POST 防 CSRF）；手机保存增强订阅或拉取原生配置后自动重建 `runtime.yaml` 并热重载内核，无需手动重启服务。
- **SteamOS / Bazzite 适配**
  - 自带便携启动器 `Dekisugi.desktop` 和 `Start_Dekisugi.sh`（自动修复可执行权限，搬移文件夹后可自动修正菜单、桌面、自启及 Steam 快捷方式路径）。
  - 系统代理模式无需设置 SteamOS 用户密码；仅开启 TUN 或禁用门户检测时按需检查密码并通过 `pkexec` 授权一次。
  - 桌面首启自动注册为 Steam 非游戏应用并生成 4 件套封面，手动删除后不再自动重加。
- **自更新与默认分流规则**
  - 支持 TLS 1.2+、SHA-256 校验、ELF 头检查、`.new`/`.old` 原子回滚、多路线切换与取消下载，以及不中断核心的轻量 `_panel.tar.gz` 更新。
  - [`config/default.yaml`](config/default.yaml) 内置适配 `systemd-resolved` 的 `Fake-IP` DNS 策略、协议嗅探、`gvisor` TUN（IPv4 + IPv6）和 38 个 `.mrs` 二进制规则集（主要面向中国大陆网络环境）。

---

### 安装与首次启动

#### 发行包说明
- **Standard（`dekisugi-linux-amd64-<ver>.tar.gz`）**：内置 AVX2（`GOAMD64=v3`）内核，适用于 Steam Deck 及大多数现代 x86_64 设备。
- **Compatible（`dekisugi-linux-amd64-<ver>-compatible.tar.gz`）**：内置 `GOAMD64=v1`（无 AVX2）内核，适用于老旧 CPU 或未透传 AVX2 的虚拟机。
- **Panel-only（`dekisugi-linux-amd64-<ver>_panel.tar.gz`）**：仅包含面板代码、图标、`default.yaml`、`.mrs` 规则和许可文件，用于应用内轻量更新（不停核心）。

#### 快速上手
1. 下载对应的 `.tar.gz` 发行包（推荐 `.tar.gz` 以保留可执行权限），解压到固定目录（如 `~/Applications/dekisugi`）。
2. 在 Dolphin 中双击 **`Dekisugi.desktop`**（显示为 `Dekisugi (Start)`），或在终端运行 `./Start_Dekisugi.sh`。**不要直接双击 `dekisugi.py`**，文件管理器通常会用文本编辑器打开它。
3. 请保持 `Dekisugi.desktop` 和 `Start_Dekisugi.sh` 位于同一目录。后续若移动或重命名整个文件夹，在新位置双击一次 `Dekisugi.desktop` 即可同步更新快捷方式、自启项与 Steam 路径（若移动时 Steam 正在运行，需先退出一次 Steam 再重开以刷新 `shortcuts.vdf`；若核心此前留在后台运行，重开面板后点一次 **重启服务** 即可切到新路径）。
4. 首次启动后，在 **增强模式** 填入 1–3 路订阅地址并点击 **保存地址**（或在 **原生模式** 下载并通过 `mihomo -t` 校验），再启动核心。
5. **免密码说明**：系统代理模式、订阅更新、测速、开机自启与入库 GameMode 均无需密码；仅开启 **TUN 模式** 或 **禁用门户检测** 时会检查系统密码，未设置时会引导在 `Konsole` 执行 `passwd`。

---

### 运行模式与网络还原说明

- **TUN 模式（GameMode 推荐）**：通过 `Meta/tun` 虚拟网卡在三层接管 TCP、UDP 与 DNS，覆盖 Steam 原生登录、好友、联机和下载。
- **系统代理模式（桌面推荐）**：配置 GNOME GSettings、KDE `kioslaverc`、Flatpak 用户覆盖层、`systemd --user` 环境变量与 `~/.dekisugi` 指向 `127.0.0.1:7890`（无需 root）。
  - 在开启代理前已启动且不监听桌面代理变更的应用（如终端工具），重启该应用或开启 **开机自启** 后重启系统即可生效。
- **关闭与退出**：
  - 点击窗口关闭按钮默认隐藏到托盘，不会停止后台核心。
  - 点击 **退出** 可选择仅退出前端界面（核心继续运行），或停止核心并还原直连（若启动前存在外部代理则按备份还原）后再退出。

---

### 常用命令与测试

```bash
# 查看后台核心服务状态
systemctl --user status dekisugi-core

# 查看实时日志
journalctl --user -u dekisugi-core -f

# 手动停止核心并还原直连
python3 dekisugi.py --stop

# 运行零依赖自动化测试
python3 -m unittest discover -s tests -v
```
