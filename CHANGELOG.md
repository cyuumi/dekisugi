# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Modular overrides & `runtime.yaml`**:
  - Split user customizations into `config/overrides/{ports,dns,sniffer,hosts,rules,nodes}.yaml`, merged non-destructively into `config/runtime.yaml` while preserving anchors and LF line endings.
  - Added automatic migration from legacy single-file `config/override.yaml` and synced 38 binary `.mrs` rule sets; pinned `Mihomo Meta v1.19.34` as default stable core in release packaging.
  - Added 12-protocol URI parser, residential proxy shorthand, forgiving YAML importer, and 3-state `Chain-Relay` role assembly (`DIRECT` / `RELAY_EXIT` / `RELAY_ENTRY`) with internal metadata stripped before output.
- **AdvancedView, YAML editor & offline Cairo flags**:
  - Added `AdvancedViewMixin` with port/controller/secret controls, 2×2 block override cards, native-mode lock, Repair Network action, and custom-node count badge on the main panel.
  - Added `yaml_highlighter.py`, `MorandiCodeEditor`, 6×5 `FlagPickerPopover`, `YamlEditorDialog`, and 3-state `CustomNodesDialog`.
  - Added 29-country offline Cairo vector flags plus globe icon in `flags.py` with offline-first `BadgeWidget` rendering.
- **Automated tests & CI**:
  - Added zero-pip `unittest` suite (`tests/test_overrides_and_nodes.py`, `tests/test_security_hardening.py`, and `tests/test_lifecycle_fault_injection.py`) covering overrides, custom nodes, updater safety, headless zero-GTK isolation, offline `--panel-only` packaging, and lifecycle fault injection.
  - Added `.gitattributes` (LF enforcement + binary rules), expanded `.gitignore`, extended `package_release.py --check-only`, and added minimal-permission `.github/workflows/ci.yml`.
  - Updated `README.md` with CI badge, `cyuumi/dekisugiwin` link, advanced features summary, and test command.

### Security & Reliability
- **Hardened self-updater & lightweight `_panel.tar.gz`**:
  - Enforced TLS 1.2+, fail-closed SHA-256 verification, ELF header validation, `.new`/`.old` atomic rollback, write-exclusion protecting user configs and `overrides/`, dynamic `mixed-port` probing, multi-route download failover with slow-speed switching, download cancelation, shell-free `--restart-wait`, and startup cleanup/auto-heal.
  - Added `--panel-only` packaging and release workflow integration.
- **Path guards, FD isolation & proxy/lifecycle safety**:
  - Added `resolve_safe_provider_dest_path` to block traversal, absolute/UNC/drive paths, sibling-prefix bypass, symlink escapes, and protected core/override files.
  - Added `resolve_system_tool`, timeout-safe dual-pipe `run_system_command_capture`, `start_process_with_log_fd` (`close_fds` + `pass_fds`), path-scoped `_list_mihomo_pids`, `terminate_process_with_confirm`, transactional external proxy restore, thread-safe `ProxyPreloadCache`, and explicit `core_stopped` nodes state.
  - Serialized core lifecycle and system proxy operations with `CORE_LIFECYCLE_LOCK` / `_SYSTEM_PROXY_LOCK`, enforced truthful stop status when core refuses to exit, added live `tun.enable` verification and diagnostics, added D-Bus `PrepareForSleep` resume recovery and `OnFailure=dekisugi-core-cleanup.service` (`--cleanup-proxy`), and reduced tray-hidden monitor overhead.

## [1.0.0] - 2026-12-18

### Highlights
- **Modular zero-pip GTK3 + Cairo client**:
  - Split codebase into [`dekisugi_app/`](dekisugi_app/) (`common/`, `core/`, `steam/`, `ui/`) using only system Python3 + GTK3 (stdlib `/proc` inspection and `AppIndicator3`/`AyatanaAppIndicator3` fallback). Headless CLI flags skip importing GTK/Cairo.
  - Provides both a desktop control panel / tray menu and a fullscreen GameMode UI with gamepad/keyboard navigation, DRM hotplug rescaling, and `NodeBubbleToolTip`.
  - Bundles local **zashboard** WebUI support alongside the native node switcher.
- **`systemd --user` daemon & hot reload**:
  - Runs `bin/mihomo` under `dekisugi-core.service` (`Type=notify`, `Before=graphical-session-pre.target gamescope-session.target`) with readiness notification before handoff and no lingering Python wrapper.
  - Supports `PUT /configs?force=true` hot reload and loopback-only Bearer auth; closing the GUI panel does not stop the core service.
- **SteamOS / Bazzite usability**:
  - Includes portable `Dekisugi.desktop` and `Start_Dekisugi.sh` (auto-fixes executable bits and icon path when the folder moves).
  - System proxy mode works without setting a SteamOS password; password checks and one-time `pkexec` authorization run only when enabling TUN mode or Portal Bypass.
  - Registers a non-Steam shortcut with 4 artwork assets on first desktop launch (respects manual removal afterward), and bypasses Steam login/CDN endpoints in `NO_PROXY` as configured.

### Features
- **Tuned `config/default.yaml`**:
  - Uses `Fake-IP` + `nameserver-policy` DNS layout compatible with `systemd-resolved`, HTTP/TLS/QUIC sniffing, `gvisor` TUN (with IPv6 support), and 38 `.mrs` binary rule sets.
  - Aggregates up to 3 subscription slots (`1.Main` / `2.Back` / `3.Extra`): hides per-provider region groups and prefixes when 0–1 slots are enabled, expands them when 2+ slots are enabled.
- **Native config validation & in-app updater**:
  - Validates downloaded native configs and startup configs with `bin/mihomo -t`.
  - Clears existing connections on group switch, checks CPU AVX2 vs `GOAMD64` compatibility, and supports Standard (AVX2) / Compatible (v1) updates with SHA-256 verification and config preservation.
