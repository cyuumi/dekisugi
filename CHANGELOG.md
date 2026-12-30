# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.1] - 2026-12-30

### Added
- **Linux ARM64 (`aarch64`) release packaging & architecture-aware updater**:
  - Added `dekisugi-linux-arm64-<ver>.tar.gz` (+ `.sha256`) bundling verified `mihomo-linux-arm64-<tag>.gz` with `EM_AARCH64` ELF header verification and host-runner `mihomo -t` config validation when cross-packaging on x86_64. Releases now ship 3 full archives (`amd64`, `amd64-compatible`, `arm64`) with no separate `_panel` tarball.
  - Added `get_host_arch_tag()` and `detect_elf_machine()` in `dekisugi_app/core/compat.py` (skipping x86 AVX2 checks on ARM64 and surfacing explicit `arch_mismatch` errors when a wrong-arch binary is present), and updated `UpdateService` to filter release assets strictly by host architecture so ARM64 hosts never fall back to `amd64-compatible` and x86_64 hosts never pick `arm64`.
- **System permission revocation (`Advanced` UI + `--revoke-permissions` CLI)**:
  - Split the Desktop `Advanced` bottom-right card into **Network & Permissions** (`网络与权限维护`), separating 1-click amber **Repair Network** (no confirm) on top from dark-red **Revoke System Auth** (secondary confirm dialog) on the bottom with a 1px divider.
  - Added headless `python3 dekisugi.py --revoke-permissions` to turn off TUN mode, switch back to System Proxy, run `setcap -r bin/mihomo`, and remove `/etc/polkit-1/rules.d/99-dekisugi-{resolved,nm-reload}.rules` and `/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf`.
  - Documented permission revocation/uninstall steps, the ARM64 release variant, and how to launch proxy-unaware apps/CLIs under System Proxy mode in bilingual `README.md`, alongside refreshed sanitized screenshots.

### Changed
- **Gamescope-gated Steam GameMode integration & Advanced card**:
  - Added pure-stdlib `is_gamescope_session_supported()` in `dekisugi_app/steam/vdf_shortcuts.py`: auto-registration into Steam now runs only on Gamescope-session hosts (SteamOS/Bazzite, etc.), never touching Steam on standard Ubuntu/Debian desktops.
  - Removed the `btn_nav_gamemode` entry from the left navigation rail in `window.py` and added a **Steam GameMode** (`游戏模式入库`) card with a single dynamic full-width **Add to GameMode / Remove from GameMode** button below **Ports & Controller** in the Desktop `Advanced` tab (shown only on Gamescope-session hosts with Steam userdata), evenly distributed the **Ports & Controller** vertical row spacing, and added real-time `shortcuts.vdf` `Gio.FileMonitor` watching (plus window map refresh) so status updates automatically.
  - Added `_remove_shortcut_from_vdf()` and `_shutdown_steam_client_gracefully()` (direct `SIGTERM` to Valve's `steam.pid`/`steam.pipe` master PID, never spawning `steam -shutdown`) with secondary confirmation to remove Dekisugi shortcuts and their 5 grid PNGs cleanly without losing other non-Steam entries, and guarded `_register_in_steam_sync()` against duplicates.
  - Ensured every Steam launch (Desktop Steam, Big Picture, or Gamescope) opens GameMode UI independently without killing the Desktop tray panel (`_is_steam_launched_env()`, `--gamemode` in `LaunchOptions`, `DEKISUGI_FORCE_GAMEMODE=1` separated from `DEKISUGI_TEST_GAMEMODE=1`, and clean windowed sizing when outside real Gamescope), and generated the missing 5th `<appid>_icon.png` (256×256) asset with direct VDF registration + `SIGTERM` close prompt on manual add so Steam never caches blank artwork.
  - Restyled all LAN QR subscription web UI pages (`do_GET`, `do_POST` result, and status/error views in `dekisugi_app/core/web_server.py`) with Dekisugi's warm Morandi palette (`#ECEAE4` canvas, `#FAF8F5` cards, `#D8D4C8` borders, `#923D4D` focus/accent, `#465463` tactile buttons, and inline brand/button SVGs).

### Security & Reliability
- **Hardened `pkexec` & minimal polkit rules**:
  - Replaced `tempfile.mktemp`, `0o755` world-readable helper scripts, `os.environ.get('USER')` interpolation, and `shell=True` cleanup in `dashboard_mixin.py` and `constants.py` (`START_SH`) with `0o700` private temp directories (`$XDG_RUNTIME_DIR` when owned & private), `pwd.getpwuid(os.getuid()).pw_name` validation, positional argv passing (`$1`/`$2`), and `chown --`.
  - Narrowed `99-dekisugi-resolved.rules` from `wheel` + wildcard `org.freedesktop.resolve1.*` down to the current user and the 5 required actions (`flush-caches`, `set-dns-servers`, `set-domains`, `set-default-route`, `revert`), fixing non-`wheel` Debian/Ubuntu hosts while minimizing privilege scope.
  - Added bilingual pre-authorization disclosure dialogs before first-time TUN and Portal Bypass `pkexec` prompts.
  - Replaced silent `except Exception: pass` blocks in critical proxy snapshot, PID listing, DNS flush, password check, mode persistence, intentional stop stamp, override migration/removal, updater chmod/restart, and web-server persistence/callback paths with `log_app_error`.
  - Added `test_pkexec_polkit_hardening_and_revoke_permissions` regression tests covering username validation, polkit rules, script hygiene, CLI flags, and headless zero-GTK isolation.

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
