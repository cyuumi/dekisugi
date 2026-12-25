# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Aligned with `cyuumi/dekisugiwin v1.0.3` (`L-23`–`L-34`):

### Added
- **Non-destructive Overrides Engine & `runtime.yaml` (`L-23`, `L-26`, `L-30`)**:
  - Split user customizations into `config/overrides/{ports,dns,sniffer,hosts,rules,nodes}.yaml` assembled non-destructively into `config/runtime.yaml` while preserving anchors and LF line endings.
  - Added automatic migration from legacy single-file `config/override.yaml` and synced 38 binary `.mrs` rule sets; pinned `Mihomo Meta v1.19.34` as default stable core in release packaging.
  - Added 12-protocol URI parser, residential proxy shorthand, forgiving YAML importer (fenced/tab/drag-aligned/flow-map/type-first), and 3-state `Chain-Relay` role assembly (`DIRECT` / `RELAY_EXIT` / `RELAY_ENTRY`) with metadata stripping.
- **AdvancedView, Morandi YAML Editor & Offline Cairo Flags (`L-24`, `L-25`, `L-27`, `L-32`)**:
  - Added `AdvancedViewMixin` with port/controller/secret controls (`EyeToggle`), 2×2 dark slate-navy block override cards, native-mode lock, Repair Network action, left-aligned toast feedback, and custom-node count pill badge on the main panel.
  - Added `yaml_highlighter.py`, `MorandiCodeEditor`, 6×5 `FlagPickerPopover`, `YamlEditorDialog`, and 3-state `CustomNodesDialog` with responsive column layout.
  - Added 29-country offline Cairo vector flags plus globe icon in `flags.py` with offline-first zero-remote-fetch `BadgeWidget` rendering.
- **Automated Test Suite, Repository Hygiene & CI (`L-31`, `L-33`, `L-34`)**:
  - Added zero-pip `unittest`/`pytest`-compatible test suite (`tests/test_overrides_and_nodes.py` covering `C1`–`C15` and `tests/test_security_hardening.py` covering `P0-1`–`P2-3`, headless zero-GTK isolation, and offline `--panel-only` packaging).
  - Added `.gitattributes` (LF enforcement + binary rules), expanded `.gitignore` for overrides/runtime/backups, extended `package_release.py --check-only` to scan `tests/`, and added minimal-permission `.github/workflows/ci.yml`.
  - Updated `README.md` with CI badge, `cyuumi/dekisugiwin` dual-repo cross-link, advanced capabilities overview, and test command.

### Security & Reliability
- **Hardened Self-Updater & Lightweight `_panel.tar.gz` (`L-28`)**:
  - Enforced TLS 1.2+, Fail-Closed SHA-256 verification, ELF header validation, `.new`/`.old` atomic rollback, write-exclusion protecting user configs and `overrides/`, dynamic `mixed-port` probing, 4/2/1 multi-route failover with slow-speed switch, download cancelation, shell-free `--restart-wait`, and `run_startup_auto_heal_cleanup`.
  - Added `--panel-only` packaging and `PanelTar` release workflow integration.
- **Path Guards, FD Isolation & Transactional Proxy Restore (`L-29`)**:
  - Added `resolve_safe_provider_dest_path` (blocks traversal, absolute/UNC/drive paths, sibling-prefix bypass, symlink escapes, and core/override targets).
  - Added `resolve_system_tool`, timeout-safe dual-pipe `run_system_command_capture`, `start_process_with_log_fd` (`close_fds` + `pass_fds`), path-scoped `_list_mihomo_pids`, `terminate_process_with_confirm`, transactional external system proxy restore, thread-safe `ProxyPreloadCache`, and explicit `core_stopped` nodes state.

## [1.0.0] - 2026-12-18

### ✨ Highlights / 核心亮点

- **模块化零依赖架构 & 双界面全功能 GTK3 + Cairo 客户端**：
  - 将原先单文件按职责拆分为对称清晰的 [`dekisugi_app/`](dekisugi_app/) 包（`common/`、`core/`、`steam/`、`ui/`），完全基于 Linux 系统自带 Python3 + GTK3，**零外部 pip 依赖**（纯标准库 `/proc` 进程检测 + `AppIndicator3`/`AyatanaAppIndicator3` 自动回退）；无头后台模式按需加载，不引入 GTK 内存开销。
  - 采用暖米/陶土灰莫兰迪扁平矢量设计，同时提供 **桌面控制面板 / 系统托盘** 与 **GameMode 全屏沉浸式手柄界面**（支持方向键 + A/B 快捷键导航、外接屏 DRM 热插拔自适应缩放与悬浮节点冒泡提示 `NodeBubbleToolTip`）。
  - 集成开源 **zashboard** 本地 Web 仪表盘，轻量原生选节点与深度流量/规则分析无缝切换。
- **Zero-Overhead `systemd --user` 守护进程与热重载生命周期**：
  - 通过 `dekisugi-core.service`（`Type=notify` + `Before=graphical-session-pre.target gamescope-session.target`）托管 `bin/mihomo`，启动交接前完成端口就绪通知并在交接后实现 0 MB 额外 Python/Shell 常驻开销。
  - 全面支持 `PUT /configs?force=true` 原子配置热重载、`external-controller` / `secret` 安全读取与仅限本机回环的 Bearer 鉴权，退出面板与停止服务完全解耦。
- **SteamOS / Bazzite 开箱即用优化**：
  - 根目录提供便携启动器 `Dekisugi.desktop` 与 `Start_Dekisugi.sh`（自动修复解压后的可执行权限与文件夹搬迁后的快捷方式路径）。
  - 支持未设系统密码的 SteamOS 环境免密开箱使用**系统代理模式**；仅开启 **TUN 模式** 或 **禁用门户检测** 时在 GUI 内按需检测 `passwd` 状态、提供中英双语引导与一次 `pkexec` 授权（授权后自动重拉内核继承 `cap_net_admin` 能力）。
  - 桌面首启自动注册 Steam 非游戏快捷方式并生成 4 件套莫兰迪封面图（用户手动删除后尊重选择不再复活），补齐 `steamconnecttest.com` / `steamserver.net` 与国区更新 CDN 直连，消除开机 GameMode 卡登录转圈。

### 🚀 Features / 功能特性

- **精调 `config/default.yaml` 规则引擎（多订阅聚合 + 防泄露分流）**：
  - 内置 `Fake-IP` + `nameserver-policy` 防 DNS 自环与泄露架构（适配 `systemd-resolved`），支持 HTTP/TLS/QUIC 嗅探、`gvisor` TUN（含 IPv6 地址与 `2000::/3` 兼容配置）以及 `38` 个 `.mrs` 二进制规则集（含 `WebRTC_Rules` + 端口/域名共 7 条防泄露规则、`AI_Domain` 优先分流与 `myqnapcloud.com/io` 闭环直连）。
  - 支持最多 3 路订阅源（`1.Main` / `2.Back` / `3.Extra`）按需聚合：仅 0～1 路启用时自动隐藏 21 个分源地区分组与节点前缀，2 路以上自动展开。
- **原生模式 `mihomo -t` 校验 + 应用内双包自更新**：
  - 原生配置下载、服务拉起前强制经过 `bin/mihomo -t` 预检。
  - 切换代理组节点自动清理存量旧连接并自动刷新陈旧节点列表；启动时检测 CPU AVX2 与核心 `GOAMD64` 版本兼容性，`UpdateService` 支持 Standard（AVX2）/ Compatible（v1）自动匹配、SHA-256 校验与配置无损迁移。
