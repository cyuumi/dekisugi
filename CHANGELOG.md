# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.2] - 2026-12-31

### Added / 新增
- **Ubuntu 22.04 LTS `.pkla` 兼容 & 精简桌面依赖预检**：按 `pkaction --version` 自动识别老版 Polkit（`< 0.106`），同步写入并可一键撤销 `.pkla` 授权规则；启动 GUI 前检测 GTK3（显式钉住 `Gdk 3.0`）与 `gi.require_foreign("cairo")`，缺包时给出对应发行版的一行安装命令（[`README.md`](README.md) 同步补充 Ubuntu / Debian 指引）。
  - **Ubuntu 22.04 `.pkla` support & GUI dependency preflight**: Added version-aware Polkit `< 0.106` `.pkla` rule generation and cleanup alongside `.rules`, plus pre-launch GTK3 (`Gdk 3.0` pinned) / `gi-cairo` detection with distro-specific install hints in dialogs, stderr, and [`README.md`](README.md).
- **蓝牙手柄热插拔与断连自动重连**：重写 `GamepadController` 轮询为 `select` + 断连复位重连循环，支持进入游戏模式后再连接手柄、蓝牙断连自动清理长按定时器并在重连后恢复操控。
  - **Bluetooth gamepad hotplug & auto-reconnect**: Switched `GamepadController` to interruptible `select` polling with automatic rescan, axis/hold-timer reset on disconnect, and clean `stop()` shutdown.

### Changed & Improved / 变更与优化
- **修复顶栏三开关状态竞争、关闭按钮红底残留与单节点测速崩溃**：
  - 隐藏/显示窗口时统一重置自定义标题栏控制按钮状态，修复从托盘恢复后右上角 `×` 一直卡红色 hover 的问题；
  - 确认弹窗前锁定 `_busy` 并通过 `GLib.idle_add` 脱离 `notify::active` 同步栈，同时同步 `set_active()` 与 `set_state()`，解决「禁用门户检测」滑块右移未变红与授权弹窗期间被轮询打断的问题；
  - `_update_tun_in_config()` 同步重建 `config/runtime.yaml`，修复首次授权 TUN 后拨杆被旧 `runtime.yaml` 打回关闭的问题；
  - 抽取 `ensure_user_systemd_units()` 并在启用开机自启前确保 unit 就绪、超时放宽至 15 秒且失败自动重载重试并记入 `app_error.log`；
  - 为 `NodesViewMixin._format_delay_text` 补齐 `@staticmethod`，修复节点页单个节点测速崩溃的 `TypeError`。
  - **UI & toggle reliability fixes**: Cleared stuck GTK3 `PRELIGHT`/icon state on titlebar buttons across hide/map; locked `_busy` flags and deferred modal prompts via `GLib.idle_add` while keeping `set_active()`/`set_state()` synchronized; rebuilt `config/runtime.yaml` when toggling TUN; extracted `ensure_user_systemd_units()` with 15s autostart timeout/retry and proper error logging; added missing `@staticmethod` to `NodesViewMixin._format_delay_text`.

### Security & Reliability / 安全与稳定性加固
- **修复 `GLib.idle_add` 弹窗死循环、`pkcheck`/`nmcli` 超时与环境清理及 AST 静态门禁**：为全部 5 处 `GLib.idle_add` 错误/警告弹窗补齐 `and False` 防止返回 `"ok"` 触发无限重弹；将 `_is_nm_ready()` 切至带 2 秒超时的 `_pkcheck_allows_action()`，4 处 `nmcli` 改走 `resolve_system_tool` 与干净环境；清理全部 7 处未用 `with` 的 `open()`；新增 AST 静态门禁测试校验方法签名、`GLib` 返回值、`open()`、UI `subprocess` 超时、Python 3.10 语法与 `DekisugiWindow` MRO 参数个数。
  - **Fix `GLib.idle_add` dialog loops, `pkcheck`/`nmcli` hygiene, file handles & AST gates**: Added `and False` to all 5 `GLib.idle_add` modal calls so truthy `"ok"` never re-triggers loops; switched `_is_nm_ready()` to timed `_pkcheck_allows_action()` and all 4 `nmcli` calls to `resolve_system_tool` with clean env; wrapped 7 unmanaged `open()` calls in `with`; added permanent AST static regression gates covering signatures, `GLib` return values, `open()`, UI `subprocess` timeouts, Python 3.10 syntax, and `DekisugiWindow` MRO arity.
- **提权逻辑单一事实源（`--auth-tun`）**：删除 `START_SH` 中重复手写的 `helper.sh` 与 Polkit action 列表，统一委托无头 CLI `python3 dekisugi.py --auth-tun` 调用 `system_linux.py` 生成器。
  - **Single source of truth for TUN authorization (`--auth-tun`)**: Replaced duplicated inline polkit/helper bash in `START_SH` with headless `--auth-tun` calling `authorize_tun_permissions()` directly.
- **LAN 扫码配置页洗掉 URL `?t=` 与会话 TTL**：首次扫码 `GET /?t=...` 种下 `HttpOnly; SameSite=Strict` Cookie 后立刻 `303` 重定向到 `/`，表单 `action="/"` 与返回链接 `href="/"` 不再携带 query token，并增加 30 分钟会话 TTL 过期校验。
  - **LAN QR server URL-token scrubbing & session TTL**: Added `303` redirect to `/` after initial `?t=` auth, removed `?t=` from form actions and back links, and enforced a 30-minute session TTL.
- **供应链信任锚点对齐 `dekisugiwin v1.0.6`**：`package_release.py` 对上游 `assets[].digest` 改为严格 Fail-Closed，并在打包脚本与 `ci.yml` 中固化 `Mihomo v1.19.34` 三架构 SHA-256 锚点。
  - **Pinned supply-chain SHA-256 anchors**: Made `package_release.py` Fail-Closed on missing/invalid API `digest` and pinned `Mihomo v1.19.34` Linux archive SHA-256 digests in both `package_release.py` and `ci.yml`.

## [1.0.1] - 2026-12-30

### Added / 新增
- **Linux ARM64（`aarch64`）发行包与跨架构自更新支持**：新增 `dekisugi-linux-arm64-<ver>.tar.gz`（与 `amd64`、`amd64-compatible` 组成三包发布，取消独立 `_panel` 包）；内置 `EM_AARCH64` ELF 校验与按架构筛选更新包，避免 ARM64 设备误选 `amd64-compatible`。
  - **Linux ARM64 (`aarch64`) release & arch-aware updater**: Added `dekisugi-linux-arm64-<ver>.tar.gz` (+ `.sha256`) alongside `amd64` and `amd64-compatible` (no separate `_panel` archive), with `EM_AARCH64` ELF validation and strict host-arch asset filtering.
- **一键撤销系统授权（高级页 + 无头 CLI）**：桌面「高级」页右下角拆分为**网络与权限维护**卡片（上方琥珀色「一键修复网络」+ 下方深红色「撤销系统授权」二次确认），并新增 `python3 dekisugi.py --revoke-permissions`；撤销时自动关闭 TUN 切回系统代理，回收 `bin/mihomo` 的 `setcap` 能力并清理单用户 polkit / NetworkManager 规则。
  - **One-click system permission revocation (`Advanced` UI + `--revoke-permissions` CLI)**: Split the bottom-right card into **Network & Permissions** (amber Repair Network on top, dark-red Revoke System Auth with confirmation below) and added headless `--revoke-permissions` to disable TUN, run `setcap -r`, and remove single-user polkit/NetworkManager rules.

### Changed & Improved / 变更与优化
- **更新弹窗日志排版升级 & Toast 提示统一纯英文**：对齐 `dekisugiwin` 莫兰迪卡片样式（顶部酒红闪电徽章、暖米色圆角日志卡片、富文本渲染标题/加粗/代码/缩进列表并自动隐藏底部校验和表格、移除闪烁光标）；将应用内全部 Toast 提示统一为纯英文。
  - **Polished update changelog dialog & English-only toasts**: Adopted `dekisugiwin`'s Morandi card style (burgundy lightning badge, rich-text Markdown headings/bold/code/indented bullets, hidden checksum provenance table, no blinking cursor) and unified all in-app toast notifications to pure English.
- **Steam 游戏模式入库重构与 Gamescope 精准识别**：仅在具备 `gamescope-session` 的设备（SteamOS / Bazzite 等）启用自动入库，普通 Ubuntu / Debian 桌面不再自动写入 Steam；移出左侧导航栏入口，改为在「高级 → 游戏模式入库」提供单按钮动态切换（加入 / 移出）并实时监听 `shortcuts.vdf` 变更；从桌面 Steam、大屏幕或 Gamescope 启动均固定进入游戏模式且不干扰桌面托盘；补齐全部 5 张封面与图标资产，改用直接向 Steam 主进程发送 `SIGTERM` 优雅关闭后再写 VDF，解决移出卡死与封面缓存空白问题。
  - **Gamescope-gated Steam GameMode integration**: Restricted auto-registration to Gamescope-session devices via `is_gamescope_session_supported()`, moved management from the left nav rail into a single dynamic Add/Remove button under **Advanced → Steam GameMode** with live `shortcuts.vdf` watching, made every Steam launch open GameMode independently, added the 5th `<appid>_icon.png` asset, and switched Steam shutdown to direct master-PID `SIGTERM`.
- **扫码订阅网页莫兰迪化与文档/截图更新**：局域网扫码配置页（主界面、保存结果与错误页）全面采用 Dekisugi 暖莫兰迪配色与内联矢量图标；中英文 [`README.md`](README.md) 补充系统代理模式下运行不读取系统代理应用的启动参数说明与 ARM64 说明，并刷新全部 6 张脱敏截图。
  - **Morandi LAN QR web UI, docs & screenshots**: Restyled all `18080` QR subscription web pages with Dekisugi's warm Morandi palette and inline vector icons; documented System Proxy per-app launch flags and the ARM64 variant in bilingual [`README.md`](README.md); refreshed all 6 sanitized screenshots.

### Security & Reliability / 安全与稳定性加固
- **修复自更新大包提前断流误报 SHA-256 校验失败**：在 `UpdateService` 中增加 `Content-Length` 完整性核验、`Accept-Ranges` / HTTP `Range` (`206`) 断点续传、截断或哈希不一致时自动切换备用线路、修正系统代理 `ProxyHandler` 行为，并记录诊断摘要到 `app_error.log`。
  - **Fix false SHA-256 mismatch on truncated self-update downloads**: Added `Content-Length` completeness checks, bounded HTTP `Range` (`206`) resume, multi-route failover on truncation or SHA-256 mismatch, proper system-proxy `ProxyHandler()` handling, and diagnostic logging in `UpdateService`.
- **Desktop ↔ GameMode 开关状态双向同步 & 冷启动 TUN DNS 刷新**：在文件监听、窗口显示与可见态 3 秒轮询中统一调用状态同步（覆盖实时 `tun.enable`、`cap_ready` 置灰/提示、禁用门户检测与开机自启），确保桌面与游戏模式切换即时一致；同时在 `START_SH` 冷启动开启 TUN 就绪后自动执行 `resolvectl flush-caches`（并在 1 秒后二次刷新），避免更新或冷启动后残留直连 DNS 缓存导致断网。
  - **Desktop ↔ GameMode toggle sync & cold-start TUN DNS flush**: Unified live toggle synchronization across file watching, window map, and visible 3s polling (covering real-time `tun.enable`, `cap_ready` sensitivity/hint, Portal Bypass, and AutoStart) so Desktop and GameMode stay consistent, and triggered `resolvectl flush-caches` (plus a 1s follow-up flush) in `START_SH` once cold-start TUN is ready to clear stale DNS entries.
- **修复自更新停止核心时并发误删更新包的竞态问题 & 双语 I/O 报错**：自更新改用独立的 `tempfile.mkdtemp` 暂存目录并加 `.update.lock` 互斥锁，同时跳过 `--stop` / `--cleanup-proxy` / `--revoke-permissions` 中的残留清理，更新失败时自动尝试拉起原核心，并将 `FileNotFoundError` / `PermissionError` / `OSError` 等异常翻译为清晰的中英双语提示。
  - **Self-update staging isolation & bilingual I/O errors**: Staged downloads outside `base_dir` via `tempfile.mkdtemp`, guarded artifact cleanup with `.update.lock`, skipped leftover cleanup during `--stop` / `--cleanup-proxy` / `--revoke-permissions` (preventing `ExecStop` from deleting downloaded archives mid-update), added best-effort core recovery on failure, and translated file/OS errors into bilingual messages.
- **最小权限 polkit 规则与关键异常日志加固**：将 `99-dekisugi-resolved.rules` 从 `wheel` 组通配符收窄为当前用户 + 5 项精确动作，消除 `mktemp` / `0o755` 临时提权脚本并改用 `0o700` 私有目录与位置参数传递；首次 TUN / 门户检测授权前增加中英双语明细确认弹窗；将核心代理备份、PID 检测、DNS 刷新与更新器关键路径中的静默异常统一接入 `app_error.log`。
  - **Least-privilege polkit rules & error logging**: Narrowed `99-dekisugi-resolved.rules` from `wheel` wildcard to the current user and 5 exact actions, replaced `mktemp` / `0o755` helpers with `0o700` private dirs and positional argv, added pre-auth disclosure dialogs before first-time TUN / Portal Bypass `pkexec`, and wired critical silent exceptions into `app_error.log`.

## [1.0.0] - 2026-12-29

### Added
- **Modular zero-pip GTK3 + Cairo client**:
  - Split codebase into [`dekisugi_app/`](dekisugi_app/) (`common/`, `core/`, `steam/`, `ui/`) using only system Python 3, GTK3, Cairo, stdlib `/proc` inspection, and `AppIndicator3`/`AyatanaAppIndicator3` fallback. Headless CLI flags (`--start`, `--start-foreground`, `--stop`, `--cleanup-proxy`, `--update`, `--pull-native`) never import GTK or Cairo.
  - Provides both a desktop control panel / tray menu and a fullscreen GameMode UI with gamepad/keyboard navigation, DRM hotplug rescaling, and local **zashboard** WebUI support.
- **`systemd --user` daemon & lifecycle safety**:
  - Runs `bin/mihomo` under `dekisugi-core.service` (`Type=notify`, `Before=graphical-session-pre.target gamescope-session.target`) with `OnFailure=dekisugi-core-cleanup.service` (`--cleanup-proxy`).
  - Serializes core lifecycle and system-proxy operations with `CORE_LIFECYCLE_LOCK` / `_SYSTEM_PROXY_LOCK`, refuses to report fake stop success when a process stays alive, verifies live `tun.enable` state after reloads, recovers cleanly after `PrepareForSleep` resume events via `Gio.DBus`, and reduces polling / `/proc` sampling overhead while hidden in the tray.
- **Modular overrides, custom nodes & offline Cairo flags**:
  - Split user customizations into `config/overrides/{ports,dns,sniffer,hosts,rules,nodes}.yaml`, merged non-destructively into `config/runtime.yaml` while preserving anchors and LF line endings, with automatic migration from legacy single-file `config/override.yaml`.
  - Added `AdvancedViewMixin`, `yaml_highlighter.py`, `MorandiCodeEditor`, 6×5 `FlagPickerPopover`, `YamlEditorDialog`, 3-state `CustomNodesDialog` (`DIRECT` / `RELAY_ENTRY` / `RELAY_EXIT`), 12-protocol URI parser, residential proxy shorthand, forgiving YAML importer, and 29 offline Cairo vector flags plus globe icon in `flags.py`.
  - Tuned `config/default.yaml` (`Fake-IP` + `nameserver-policy` DNS compatible with `systemd-resolved`, HTTP/TLS/QUIC sniffing, `gvisor` TUN with IPv6, 38 `.mrs` rule sets, and 3-slot subscription aggregation). Pinned `Mihomo Meta v1.19.34` as default stable core in release packaging.
- **SteamOS / Bazzite usability**:
  - Includes portable `Dekisugi.desktop` and `Start_Dekisugi.sh` (auto-fixes executable bits and refreshes desktop/menu/autostart/Steam paths when the folder is moved).
  - System proxy mode works without a SteamOS user password; password checks and one-time `pkexec` authorization run only when enabling TUN mode or Portal Bypass.
  - Registers a non-Steam shortcut with 4 artwork assets on first desktop launch and respects manual removal afterward.
- **Automated tests, CI & release packaging**:
  - Added zero-pip `unittest` suite (50 tests across `tests/test_overrides_and_nodes.py`, `tests/test_security_hardening.py`, `tests/test_lifecycle_fault_injection.py`, and `tests/test_web_server.py`).
  - Added `.gitattributes` (LF enforcement + binary rules), expanded `.gitignore`, extended `package_release.py --check-only`, and configured GitHub Actions workflows (`ci.yml` and `release.yml`, upgraded to `actions/checkout@v7` and `actions/setup-python@v7` on Node.js 24).
  - Added bilingual `README.md` with sanitized Desktop and GameMode screenshots.

### Changed
- **GameMode UI streamline & top header layout**:
  - Replaced the left vertical navigation rail in GameMode with a floating rounded top bar (`Dekisugi` icon/title, left-aligned `[LB] Panel | Nodes [RB]` tab pill, and right `Close Panel [B]` button).
  - Hid Desktop-only `Advanced`, `WebUI`, and `Update` actions in GameMode (and stopped building `advanced_view` in GameMode); Desktop mode stays unchanged.
  - Balanced symmetric 50/50 dual columns (matched top `Status`/`Mode` card height and flush bottom `QR`/`Service` edges), removed the bottom exit button from the right column, hid the plaintext `Token:` label under the QR URL (token stays embedded inside the QR code), grayed out the TUN card with an inline bilingual authorization hint when TUN is not yet authorized in Desktop Mode (hiding the hint once authorized, without popping up a Desktop modal dialog), and updated gamepad/keyboard focus navigation.
- **Dialog window controls**:
  - Disabled maximize on `CustomNodesDialog` and removed minimize from `YamlEditorDialog` / `CodeEditorDialog`.

### Security & Reliability
- **GameMode-only token-protected LAN QR server (`18080`) with hot-reload**:
  - Restricted port `18080` strictly to GameMode sessions (Desktop mode and tray residency never listen) with explicit `shutdown()` / `server_close()` on `destroy`, quit, and `SIGTERM`/`SIGINT` plus `allow_reuse_address = True`.
  - Added per-session random token authentication (`?t=` / `X-Dekisugi-Token` / `HttpOnly; SameSite=Strict` cookie), rejected cookie-only POST requests (CSRF protection), fixed `html.escape` `UnboundLocalError` bugs in `do_GET` / `do_POST`, added `Content-Length` bounds (`400`/`413`), added `no-store`/`nosniff`/`DENY`/`no-referrer` headers, and suppressed request logging so tokens are never written to logs.
  - Wired automatic `runtime.yaml` rebuild + Mihomo hot-reload (`PUT /configs?force=true`) + enhanced provider refresh + GameMode UI sync callback on both Enhanced and Original submissions, and removed the obsolete bottom "restart core to apply" notice box.
- **Hardened self-updater & clean release packaging**:
  - Enforced TLS 1.2+, fail-closed SHA-256 verification, ELF header checks, `.new`/`.old` atomic rollback, write-exclusion protecting user configs and `overrides/`, dynamic `mixed-port` probing, multi-route download failover, download cancelation, shell-free `--restart-wait`, and startup cleanup/auto-heal.
  - Bootstraps `config/config.yaml` automatically from `config/default.yaml` on fresh installs and ships clean Standard (AVX2) and Compatible (non-AVX2) release archives without stray `cache.db`.
  - Removed unnecessary `nmcli general reload` from stop/cleanup scripts (eliminating unsolicited polkit prompts and 8s stop stalls on fresh GNOME/KDE installs) and added timeouts to Portal Bypass reloads.
  - Guarded KDE proxy tools (`kwriteconfig`/`qdbus`) with `command -v` checks for clean GNOME and non-KDE desktop compatibility.
  - Stopped injecting `http_proxy`/`HTTPS_PROXY` into `systemd --user` (preventing `plasmashell`/`gnome-shell` from inheriting sticky proxy vars that survive Stop), while keeping `unset-environment` on stop for legacy cleanup.
  - Self-heals non-template `config.yaml` from `default.yaml` when saving Enhanced Mode URLs, keeps the numeric count badge visible (including `0`) on the `Custom` button, and removed its hover tooltip.
- **Path guards, FD isolation & proxy restore**:
  - Added `resolve_safe_provider_dest_path`, `resolve_system_tool`, timeout-safe dual-pipe `run_system_command_capture`, `start_process_with_log_fd` (`close_fds` + `pass_fds`), path-scoped `_list_mihomo_pids`, `terminate_process_with_confirm`, transactional external proxy restore, thread-safe `ProxyPreloadCache`, and explicit `core_stopped` nodes state.
