"""Dekisugi module: core/lifecycle.py."""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

from dekisugi_app.common.constants import (
    BASE_DIR,
    CONFIG_DIR,
    GSETTINGS_IGNORE_HOSTS,
    INTENTIONAL_STOP_STAMP,
    LOG_DIR,
    NO_PROXY_CSV,
    START_SH,
    _strip_bom,
    cleanup_leftover_update_artifacts,
    format_http_error,
    log_app_error,
)
from dekisugi_app.common.system_linux import (
    CORE_LIFECYCLE_LOCK,
    _flush_linux_dns_caches,
    _is_core_process_alive,
    _list_mihomo_pids,
    apply_system_proxy_port,
    authorize_tun_permissions,
    check_user_password_set,
    clear_system_proxy_completely,
    ensure_mihomo_executable,
    inspect_elevated_permissions,
    revoke_system_permissions,
    run_user_systemctl,
    start_process_with_log_fd,
    terminate_process_with_confirm,
)
from dekisugi_app.core.clash_api import _ctrl_api_simple, _http_request_with_fallback, _query_live_tun_state
from dekisugi_app.core.compat import test_yaml_config_with_core
from dekisugi_app.core.overrides import ensure_legacy_override_migrated, ensure_runtime_config_for_base
from dekisugi_app.core.yaml_config import (
    _is_tun_enabled_in_active_yaml,
    ensure_config_yaml_exists,
    get_configured_controller_port,
    get_configured_proxy_port,
    is_valid_http_url,
    load_settings_for_base,
    load_settings_global,
    sanitize_native_clash_yaml,
    save_settings_for_base,
    update_yaml_tun_enable,
    validate_native_clash_yaml,
)

def run_embedded_script(script_content, *args, detach=False, exec_replace=False):
    script_content = script_content.replace(
        'BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"',
        f'BASE_DIR="{BASE_DIR}"'
    )
    script_content = script_content.replace(
        'BIN_PATH="$(cd "$(dirname "$0")/.." && pwd)/bin/mihomo"',
        f'BIN_PATH="{BASE_DIR}/bin/mihomo"'
    )
    script_content = script_content.replace("__NO_PROXY_CSV__", NO_PROXY_CSV)
    script_content = script_content.replace("__GSETTINGS_IGNORE_HOSTS__", GSETTINGS_IGNORE_HOSTS)
    script_content = script_content.replace("__PROXY_PORT__", str(get_configured_proxy_port()))

    fd, path = tempfile.mkstemp(prefix="dekisugi_", suffix=".sh")
    with os.fdopen(fd, 'w') as f:
        f.write(script_content)
    os.chmod(path, 0o755)

    cmd = ["bash", path] + list(args)
    if exec_replace:
        sys.stdout.flush()
        sys.stderr.flush()
        bash_bin = shutil.which("bash") or "/bin/bash"
        try:
            os.execv(bash_bin, ["bash", path] + list(args))
        except Exception:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception:
                pass
            raise
    elif detach:
        os.makedirs(LOG_DIR, exist_ok=True)
        start_process_with_log_fd(
            cmd,
            os.path.join(LOG_DIR, "core_start.log"),
            cwd=BASE_DIR,
            detach_pgrp=True,
        )
    else:
        try:
            res = subprocess.run(cmd)
            return res.returncode
        finally:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception:
                pass


def download_and_wash_native_config(url, tun_enabled=None):
    """Download, validate structure, sanitize, stage, run mihomo -t, and atomically write original.yaml."""
    if not is_valid_http_url(url):
        return False, "请输入有效的 http:// 或 https:// 订阅地址！\nPlease enter a valid http/https URL!"
    settings = load_settings_global()
    if tun_enabled is None:
        tun_enabled = bool(settings.get("TunMode", False))
    staging_path = os.path.join(CONFIG_DIR, "original.yaml.staging.tmp")
    target_path = os.path.join(CONFIG_DIR, "original.yaml")
    try:
        raw_bytes = _http_request_with_fallback(
            url.strip(),
            use_proxy_first=_is_core_process_alive(),
            proxy_port=get_configured_proxy_port(),
            timeout=15,
        )
        raw_text = _strip_bom(raw_bytes.decode("utf-8", errors="replace"))
        ok_struct, struct_err = validate_native_clash_yaml(raw_text)
        if not ok_struct:
            return False, struct_err
        sanitized = sanitize_native_clash_yaml(raw_text)
        ui_block = (settings.get("OriginalUi") or "").strip()
        if not ui_block:
            ui_block = (
                "mixed-port: 7890\nredir-port: 7891\ntproxy-port: 1536\n"
                "external-controller: 127.0.0.1:9090\n"
                'external-ui-url: "https://github.com/Zephyruso/zashboard/releases/latest/download/dist.zip"\n'
                'external-ui: "./Web/Zash/"\nsecret: ""\nallow-lan: true'
            )
        merged = ui_block + "\n" + sanitized.rstrip()
        merged = update_yaml_tun_enable(merged, tun_enabled, settings)
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(staging_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(merged.replace("\r\n", "\n"))
        ok_core, core_err = test_yaml_config_with_core(BASE_DIR, staging_path, timeout_sec=12)
        if not ok_core:
            return False, "配置未能通过 mihomo -t 内核校验：\nConfiguration failed mihomo -t validation:\n\n" + core_err
        os.replace(staging_path, target_path)
        return True, ""
    except Exception as ex:
        log_app_error("download_and_wash_native_config", ex)
        return False, format_http_error(ex)
    finally:
        if os.path.exists(staging_path):
            try:
                os.remove(staging_path)
            except Exception:
                pass


def download_and_wash_config(url, filename="config.yaml"):
    if filename == "original.yaml":
        ok, err = download_and_wash_native_config(url)
        if not ok:
            print(f"[dekisugi] 原生配置拉取/校验失败: {err}")
        return ok
    try:
        raw_bytes = _http_request_with_fallback(
            url.strip(),
            use_proxy_first=_is_core_process_alive(),
            proxy_port=get_configured_proxy_port(),
            timeout=12,
        )
        content = _strip_bom(raw_bytes.decode("utf-8", errors="replace"))
        target_path = os.path.join(CONFIG_DIR, filename)
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp_path = f"{target_path}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content.replace("\r\n", "\n"))
        os.replace(tmp_path, target_path)
        return True
    except Exception as e:
        log_app_error("download_and_wash_config", e)
        print(f"[dekisugi] 拉取或清洗配置失败: {format_http_error(e)}")
        return False


def _mark_intentional_stop():
    """Record a cross-process timestamp when any Dekisugi component intentionally stops/restarts core."""
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = INTENTIONAL_STOP_STAMP + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(f"{time.time():.6f}\n")
        os.replace(tmp, INTENTIONAL_STOP_STAMP)
    except Exception as ex:
        log_app_error("_mark_intentional_stop", ex)


def _clear_intentional_stop():
    try:
        if os.path.exists(INTENTIONAL_STOP_STAMP):
            os.remove(INTENTIONAL_STOP_STAMP)
    except Exception:
        pass


def _was_intentional_stop_recent(window_sec=15.0):
    try:
        if not os.path.exists(INTENTIONAL_STOP_STAMP):
            return False
        with open(INTENTIONAL_STOP_STAMP, "r", encoding="utf-8") as f:
            raw = f.read().strip()
        if not raw:
            return False
        ts = float(raw)
        return 0.0 <= (time.time() - ts) <= float(window_sec)
    except Exception:
        return False


def _classify_core_stop(systemd_show_stdout, intentional_recent=False):
    """Classify systemd/core exit state as intentional, transitioning, clean_stop, sigill_crash, or crash."""
    if intentional_recent:
        return "intentional", ""
    raw = (systemd_show_stdout or "").strip()
    kv = {}
    for line in raw.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    result_val = kv.get("Result", "")
    status_val = kv.get("ExecMainStatus", "")
    active_val = kv.get("ActiveState", "").lower()
    parts = []
    if result_val:
        parts.append(f"Result={result_val}")
    if status_val:
        parts.append(f"ExecMainStatus={status_val}")
    exit_info = ", ".join(parts) if parts else raw.replace("\n", ", ")
    if active_val == "deactivating":
        return "transitioning", exit_info
    if result_val.lower() == "success" and status_val == "0":
        return "clean_stop", exit_info
    if status_val in ("4", "132") or "SIGILL" in raw.upper():
        return "sigill_crash", exit_info
    return "crash", exit_info


_RESUME_HEAL_LOCK = threading.Lock()


def graceful_stop_core(skip_delayed_dns_flush=False, stop_systemd_service=True, base_dir=BASE_DIR):
    """Graceful shutdown: PATCH tun=false + DELETE /connections -> wait TUN release -> scoped stop w/ confirm -> transactional proxy restore -> DNS flush.

    Returns True iff no mihomo process scoped to base_dir remains alive. Only clears system proxy & flushes DNS when stopped.
    """
    with CORE_LIFECYCLE_LOCK:
        _mark_intentional_stop()
        had_running = _is_core_process_alive(base_dir)
        was_tun = False
        confirmed_stopped = True
        try:
            if had_running:
                cport = get_configured_controller_port(base_dir)
                live_tun = _query_live_tun_state(cport, timeout=0.3)
                was_tun = live_tun if live_tun is not None else _is_tun_enabled_in_active_yaml(base_dir)
                if live_tun is True:
                    patched = _ctrl_api_simple("PATCH", "/configs", cport, {"tun": {"enable": False}}, timeout=0.6)
                    _ctrl_api_simple("DELETE", "/connections", cport, timeout=0.4)
                    if patched:
                        for _ in range(10):
                            if _query_live_tun_state(cport, timeout=0.15) is not True:
                                break
                            time.sleep(0.04)
                        time.sleep(0.2)
                else:
                    _ctrl_api_simple("DELETE", "/connections", cport, timeout=0.4)

            if stop_systemd_service:
                try:
                    run_user_systemctl(["stop", "dekisugi-core"], timeout=8)
                except Exception as e:
                    log_app_error("graceful_stop_core.systemd", e)

            # Stop any remaining mihomo processes scoped to base_dir
            pids = _list_mihomo_pids(base_dir)
            for pid in pids:
                if not terminate_process_with_confirm(pid, grace_sec=1.5, kill_sec=1.0):
                    confirmed_stopped = False

            remaining_pids = _list_mihomo_pids(base_dir)
            if remaining_pids or not confirmed_stopped:
                confirmed_stopped = False
                log_app_error(
                    "graceful_stop_core.still_alive",
                    f"mihomo PIDs remained alive after SIGTERM/SIGKILL: {remaining_pids}",
                )
                return False

            clear_system_proxy_completely(base_dir=base_dir)
            _flush_linux_dns_caches()

            if had_running and not skip_delayed_dns_flush:
                if was_tun:
                    time.sleep(0.25)
                    _flush_linux_dns_caches()
                def _delayed_flush():
                    time.sleep(0.8 if was_tun else 0.4)
                    if not _is_core_process_alive(base_dir):
                        _flush_linux_dns_caches()
                threading.Thread(target=_delayed_flush, daemon=True).start()
        except Exception as e:
            log_app_error("graceful_stop_core", e)
            confirmed_stopped = not _is_core_process_alive(base_dir)
        return confirmed_stopped


def stop_daemon_global(base_dir=BASE_DIR):
    print("[dekisugi] 准备优雅停止核心引擎...")
    # Called by `dekisugi.py --stop` (also systemd ExecStop): avoid recursive systemctl stop
    ok = graceful_stop_core(skip_delayed_dns_flush=False, stop_systemd_service=False, base_dir=base_dir)
    if ok:
        print("[dekisugi] 引擎已完全停止，系统网络已彻底还原直连！")
        return True
    print("[dekisugi] 警告：未能确认核心进程已完全退出，保留当前代理状态以便排查。", file=sys.stderr)
    return False


def cleanup_proxy_if_core_stopped(base_dir=BASE_DIR):
    """OnFailure cleanup helper: clear system proxy & flush DNS only when scoped core is dead."""
    with CORE_LIFECYCLE_LOCK:
        if _is_core_process_alive(base_dir):
            return False
        clear_system_proxy_completely(base_dir=base_dir)
        _flush_linux_dns_caches()
        return True


def verify_live_tun_state(expected_enabled, base_dir=BASE_DIR, attempts=6, interval_sec=0.25):
    """Poll Mihomo controller until live tun.enable matches expected_enabled or attempts run out."""
    cport = get_configured_controller_port(base_dir)
    last_live = None
    total = max(1, int(attempts))
    for i in range(total):
        live = _query_live_tun_state(cport, timeout=0.5)
        last_live = live
        if live is not None and bool(live) == bool(expected_enabled):
            return True, bool(live)
        if i + 1 < total and interval_sec > 0:
            time.sleep(interval_sec)
    return False, last_live


def heal_after_system_resume(base_dir=BASE_DIR, reload_fn=None):
    """Event-driven post-resume recovery: verify TUN, drop stale connections, and flush DNS."""
    if not _RESUME_HEAL_LOCK.acquire(blocking=False):
        return {"status": "busy"}
    try:
        with CORE_LIFECYCLE_LOCK:
            if not _is_core_process_alive(base_dir):
                return {"status": "skipped_not_running"}
            cport = get_configured_controller_port(base_dir)
            tun_expected = _is_tun_enabled_in_active_yaml(base_dir)
            live_tun = _query_live_tun_state(cport, timeout=1.0)
            reloaded = False
            if tun_expected and live_tun is not True:
                ok_reload = False
                if reload_fn is not None:
                    try:
                        res = reload_fn()
                        ok_reload = bool(res[0] if isinstance(res, tuple) else res)
                    except Exception as ex:
                        log_app_error("heal_after_system_resume.reload", ex)
                if not ok_reload:
                    _ctrl_api_simple("PATCH", "/configs", cport, {"tun": {"enable": True}}, timeout=2.0)
                reloaded = True
            cleared_conns = bool(_ctrl_api_simple("DELETE", "/connections", cport, timeout=1.0))
            _flush_linux_dns_caches()
            return {
                "status": "healed",
                "tun_expected": tun_expected,
                "live_tun_before": live_tun,
                "reloaded": reloaded,
                "cleared_conns": cleared_conns,
            }
    finally:
        _RESUME_HEAL_LOCK.release()


def start_daemon_global(foreground=False):
    print("[dekisugi] 准备拉起核心引擎...")
    ensure_mihomo_executable(BASE_DIR)
    settings = load_settings_global()
    mode = settings.get("RunMode", "enhanced")
    config_file = "original.yaml" if mode == "native" else "config.yaml"

    bin_path = os.path.join(BASE_DIR, "bin", "mihomo")
    config_path = os.path.join(CONFIG_DIR, config_file)
    if config_file == "config.yaml":
        ensure_config_yaml_exists(CONFIG_DIR)
    ensure_legacy_override_migrated(BASE_DIR)
    ok_ov, effective_path, ov_err = ensure_runtime_config_for_base(config_path, BASE_DIR)
    if not ok_ov:
        print(f"[dekisugi] 覆写配置组装失败: {ov_err}", file=sys.stderr)
        log_app_error("start_daemon_global.overrides", ov_err)
        raise RuntimeError(ov_err)
    effective_file = os.path.basename(effective_path)

    if os.path.exists(bin_path) and os.path.exists(effective_path):
        print(f"[dekisugi] 正在校验配置文件: {effective_file}...")
        ok_cfg, error_msg = test_yaml_config_with_core(BASE_DIR, effective_path, timeout_sec=12)
        if not ok_cfg:
            print(f"[dekisugi] 配置文件校验失败: {error_msg}", file=sys.stderr)
            log_app_error("start_daemon_global", error_msg)
            raise RuntimeError(error_msg)

    _clear_intentional_stop()
    if foreground:
        print(f"[dekisugi] 引擎正在交接给 Mihomo 内核前台运行 (模式: {mode}, 配置: {effective_file})！", flush=True)
        run_embedded_script(START_SH, effective_file, detach=False, exec_replace=True)
        return 0
    rc = run_embedded_script(START_SH, effective_file, detach=True)
    print(f"[dekisugi] 引擎启动命令已下发 (模式: {mode}, 配置: {effective_file}, 前台: {foreground})！")
    return rc


def _disable_tun_and_switch_to_system_proxy(base_dir=BASE_DIR):
    """Persist TunMode=false, rewrite active YAMLs, and switch a live core back to system proxy."""
    cfg_dir = os.path.join(base_dir, "config")
    settings = load_settings_for_base(base_dir)
    settings["TunMode"] = False
    save_settings_for_base(settings, base_dir)
    for yaml_name in ("original.yaml", "config.yaml"):
        yaml_file = os.path.join(cfg_dir, yaml_name)
        if not os.path.exists(yaml_file):
            continue
        try:
            with open(yaml_file, "r", encoding="utf-8") as f:
                content = f.read()
            updated = update_yaml_tun_enable(content, False, settings)
            with open(yaml_file, "w", encoding="utf-8", newline="\n") as f:
                f.write(updated)
        except Exception as ex:
            log_app_error("revoke_permissions.update_yaml", ex)

    mode = settings.get("RunMode", "enhanced")
    active_yaml = os.path.join(cfg_dir, "original.yaml" if mode == "native" else "config.yaml")
    if os.path.exists(active_yaml):
        ensure_runtime_config_for_base(active_yaml, base_dir)

    if _is_core_process_alive(base_dir):
        with CORE_LIFECYCLE_LOCK:
            cport = get_configured_controller_port(base_dir)
            _ctrl_api_simple("PATCH", "/configs", cport, {"tun": {"enable": False}}, timeout=2.0)
            tun_off, _ = verify_live_tun_state(False, base_dir=base_dir, attempts=4, interval_sec=0.25)
            if not tun_off and os.path.normpath(os.path.abspath(base_dir)) == os.path.normpath(os.path.abspath(BASE_DIR)):
                _mark_intentional_stop()
                run_user_systemctl(["restart", "dekisugi-core"], check=False, timeout=12)
                verify_live_tun_state(False, base_dir=base_dir, attempts=6, interval_sec=0.25)
            apply_system_proxy_port(get_configured_proxy_port(base_dir), base_dir=base_dir)
            _flush_linux_dns_caches()


def revoke_permissions_global(base_dir=BASE_DIR) -> bool:
    """Headless helper: disable TUN if active, then revoke setcap and polkit/NM system files."""
    info = inspect_elevated_permissions(base_dir)
    if not info.get("has_any"):
        print("[dekisugi] 未检测到已授予的系统权限或规则文件 / No elevated permissions found.")
        return True
    print("[dekisugi] 即将撤销以下系统授权 / Revoking elevated permissions:")
    for item in info.get("present_paths", []):
        print(f"  - {item}")
    settings = load_settings_for_base(base_dir)
    if settings.get("TunMode", False) or _is_tun_enabled_in_active_yaml(base_dir):
        print("[dekisugi] 正在关闭 TUN 模式并切回系统代理...")
        _disable_tun_and_switch_to_system_proxy(base_dir)
    ok = revoke_system_permissions(base_dir=base_dir)
    if ok:
        print("[dekisugi] 系统授权已撤销 / Elevated permissions revoked.")
    else:
        print("[dekisugi] 撤销授权失败或已取消 / Revocation failed or cancelled.", file=sys.stderr)
    return ok


def _run_headless_cli(argv):
    """Execute non-GUI subcommands (--start-foreground, --start, --stop, --cleanup-proxy, --auth-tun, --revoke-permissions, --update, --pull-native) without importing GTK3/Cairo."""
    parser = argparse.ArgumentParser(description="dekisugi")
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--start-foreground", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--cleanup-proxy", action="store_true")
    parser.add_argument("--auth-tun", action="store_true")
    parser.add_argument("--revoke-permissions", action="store_true")
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--pull-native", action="store_true")
    args, _ = parser.parse_known_args(argv)
    if not (args.stop or args.cleanup_proxy or args.revoke_permissions or args.auth_tun):
        cleanup_leftover_update_artifacts()

    if args.update:
        settings = load_settings_global()
        url = settings.get("urls", [""])[0]
        sys.exit(0 if (url and download_and_wash_config(url, "config.yaml")) else 1)
    elif args.pull_native:
        settings = load_settings_global()
        url = settings.get("NativeUrl", "")
        sys.exit(0 if (url and download_and_wash_config(url, "original.yaml")) else 1)
    elif args.cleanup_proxy:
        cleanup_proxy_if_core_stopped()
        sys.exit(0)
    elif args.auth_tun:
        if not check_user_password_set():
            print("[dekisugi] 未检测到系统登录密码，无法授予 TUN 权限 / No Linux user password set.", file=sys.stderr)
            sys.exit(2)
        sys.exit(0 if authorize_tun_permissions() else 1)
    elif args.revoke_permissions:
        sys.exit(0 if revoke_permissions_global() else 1)
    elif args.stop:
        sys.exit(0 if stop_daemon_global() else 1)
    elif args.start:
        start_daemon_global()
        sys.exit(0)
    elif args.start_foreground:
        def _handle_fg_signal(signum, _frame):
            graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=False)
            sys.exit(0)
        for _sig_name in ("SIGTERM", "SIGINT", "SIGHUP"):
            _sig = getattr(signal, _sig_name, None)
            if _sig is not None:
                try:
                    signal.signal(_sig, _handle_fg_signal)
                except Exception:
                    pass
        rc = start_daemon_global(foreground=True)
        sys.exit(rc if isinstance(rc, int) else 0)


_HEADLESS_CLI_FLAGS = {
    "--start",
    "--start-foreground",
    "--stop",
    "--cleanup-proxy",
    "--auth-tun",
    "--revoke-permissions",
    "--update",
    "--pull-native",
}
