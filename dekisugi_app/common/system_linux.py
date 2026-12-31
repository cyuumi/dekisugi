"""Dekisugi module: common/system_linux.py."""

import ctypes
import json
import os
import pwd
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

from dekisugi_app.common.constants import BASE_DIR, GSETTINGS_IGNORE_HOSTS, MAIN_SCRIPT, NO_PROXY_CSV, STOP_SH, _clean_subprocess_env, is_game_mode_active, log_app_error

_STD_TOOL_DIRS = ("/usr/bin", "/bin", "/usr/sbin", "/sbin", "/usr/local/bin")
_PROXY_BACKUP_LOCK = threading.Lock()
CORE_LIFECYCLE_LOCK = threading.RLock()
_SYSTEM_PROXY_LOCK = threading.Lock()

POLKIT_RESOLVED_RULE_PATH = "/etc/polkit-1/rules.d/99-dekisugi-resolved.rules"
POLKIT_NM_RELOAD_RULE_PATH = "/etc/polkit-1/rules.d/99-dekisugi-nm-reload.rules"
POLKIT_LOCALAUTHORITY_DIR = "/etc/polkit-1/localauthority"
POLKIT_PKLA_DIR = "/etc/polkit-1/localauthority/50-local.d"
POLKIT_RESOLVED_PKLA_PATH = "/etc/polkit-1/localauthority/50-local.d/99-dekisugi-resolved.pkla"
POLKIT_NM_RELOAD_PKLA_PATH = "/etc/polkit-1/localauthority/50-local.d/99-dekisugi-nm-reload.pkla"
NM_CONNECTIVITY_CONF_PATH = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
RESOLVED_ALLOWED_ACTIONS = (
    "org.freedesktop.resolve1.flush-caches",
    "org.freedesktop.resolve1.set-dns-servers",
    "org.freedesktop.resolve1.set-domains",
    "org.freedesktop.resolve1.set-default-route",
    "org.freedesktop.resolve1.revert",
)
_UNIX_USERNAME_RE = re.compile(r"^[a-z_][a-z0-9_.-]{0,31}$")


def resolve_system_tool(name):
    """Resolve a system command to an absolute path in standard directories first."""
    if not name:
        return ""
    if os.path.isabs(name):
        return name if (os.path.isfile(name) and os.access(name, os.X_OK)) else ""
    for d in _STD_TOOL_DIRS:
        candidate = os.path.join(d, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    found = shutil.which(name)
    return os.path.abspath(found) if found else ""


def run_system_command_capture(argv, timeout=8.0, env=None, cwd=None):
    """Run argv without shell, draining stdout/stderr concurrently to avoid pipe deadlocks.

    Returns (completed_ok, stdout_str, stderr_str, returncode).
    """
    if not argv:
        return False, "", "Empty command", -1
    cmd = list(argv)
    resolved = resolve_system_tool(cmd[0])
    if not resolved:
        return False, "", f"Command not found: {cmd[0]}", 127
    cmd[0] = resolved
    eff_env = env if env is not None else _clean_subprocess_env()
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=eff_env,
            cwd=cwd,
            close_fds=True,
            text=True,
            errors="replace",
        )
    except Exception as ex:
        return False, "", str(ex), -1

    try:
        out_s, err_s = proc.communicate(timeout=timeout)
        return True, out_s or "", err_s or "", int(proc.returncode if proc.returncode is not None else -1)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:
            pass
        try:
            out_s, err_s = proc.communicate(timeout=1.5)
        except Exception:
            out_s, err_s = "", ""
        return False, out_s or "", err_s or "", -1
    except Exception as ex:
        try:
            proc.kill()
            proc.communicate(timeout=1.0)
        except Exception:
            pass
        return False, "", str(ex), -1


def start_process_with_log_fd(argv, log_path, cwd=None, env=None, detach_pgrp=False, set_pdeathsig=False):
    """Launch argv with close_fds=True and pass_fds=(log_fd,) so unrelated host FDs never leak."""
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    log_fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)

    def _preexec():
        if detach_pgrp:
            os.setpgrp()
        if set_pdeathsig:
            try:
                libc = ctypes.CDLL("libc.so.6")
                libc.prctl(1, signal.SIGTERM, 0, 0, 0)  # PR_SET_PDEATHSIG = 1
            except Exception:
                pass

    preexec = _preexec if (detach_pgrp or set_pdeathsig) else None
    try:
        return subprocess.Popen(
            list(argv),
            stdin=subprocess.DEVNULL,
            stdout=log_fd,
            stderr=log_fd,
            cwd=cwd,
            env=env,
            close_fds=True,
            pass_fds=(log_fd,),
            preexec_fn=preexec,
        )
    finally:
        try:
            os.close(log_fd)
        except OSError:
            pass


def terminate_process_with_confirm(pid_or_proc, grace_sec=1.5, kill_sec=1.0):
    """Terminate a Popen object or numeric PID (SIGTERM -> wait -> SIGKILL -> wait) and confirm exit."""
    is_popen = hasattr(pid_or_proc, "poll") and hasattr(pid_or_proc, "terminate")
    if is_popen:
        proc = pid_or_proc
        if proc.poll() is not None:
            return True
        try:
            proc.terminate()
        except ProcessLookupError:
            return True
        except Exception:
            pass
        try:
            proc.wait(timeout=max(0.05, float(grace_sec)))
            return proc.poll() is not None
        except subprocess.TimeoutExpired:
            pass
        try:
            proc.kill()
        except ProcessLookupError:
            return True
        except Exception:
            pass
        try:
            proc.wait(timeout=max(0.05, float(kill_sec)))
        except subprocess.TimeoutExpired:
            return False
        return proc.poll() is not None

    try:
        pid = int(pid_or_proc)
    except (TypeError, ValueError):
        return True
    if pid <= 0:
        return True
    if not _is_proc_alive_and_not_zombie(pid):
        return True
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False

    deadline = time.monotonic() + max(0.05, float(grace_sec))
    while time.monotonic() < deadline:
        if not _is_proc_alive_and_not_zombie(pid):
            return True
        time.sleep(0.04)

    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False

    deadline2 = time.monotonic() + max(0.05, float(kill_sec))
    while time.monotonic() < deadline2:
        if not _is_proc_alive_and_not_zombie(pid):
            return True
        time.sleep(0.04)
    return not _is_proc_alive_and_not_zombie(pid)


def handle_restart_wait_arg(argv, timeout_sec=8.0):
    """Wait for a parent PID passed via --restart-wait / -RestartWait before acquiring single-instance lock."""
    args = list(argv or ())
    target_pid = None
    for idx, tok in enumerate(args):
        if tok in ("--restart-wait", "-RestartWait") and idx + 1 < len(args):
            try:
                target_pid = int(str(args[idx + 1]).strip())
            except ValueError:
                return False
            break
        if tok.startswith("--restart-wait="):
            try:
                target_pid = int(tok.split("=", 1)[1].strip())
            except ValueError:
                return False
            break
    if target_pid is None or target_pid <= 0 or target_pid == os.getpid():
        return False
    deadline = time.monotonic() + max(0.1, float(timeout_sec))
    while time.monotonic() < deadline and _is_proc_alive_and_not_zombie(target_pid):
        time.sleep(0.05)
    return not _is_proc_alive_and_not_zombie(target_pid)


def is_loopback_proxy_host(host_or_url):
    """Return True if host/URL/KDE proxy spec points to loopback or empty/wildcard local host."""
    raw = str(host_or_url or "").strip().strip("'\"")
    if not raw:
        return True
    # KDE kioslaverc stores values like "http://127.0.0.1 7890"
    if " " in raw:
        raw = raw.split(" ", 1)[0].strip()
    if "://" in raw:
        try:
            m = re.match(r"^[a-zA-Z0-9+.-]+://([^/:?#]+|\[[^\]]+\])", raw)
            host = (m.group(1) if m else raw).lower().strip("[]")
        except Exception:
            host = raw.lower().strip("[]")
    elif raw.startswith("["):
        end_b = raw.find("]")
        host = (raw[1:end_b] if end_b > 0 else raw.strip("[]")).lower()
    else:
        host = raw.split(":", 1)[0].lower().strip()
    return host in ("", "localhost", "::1", "0.0.0.0", "127.0.0.1") or host.startswith("127.")


def _proxy_backup_path(base_dir=BASE_DIR):
    return os.path.join(base_dir, "config", "proxy_backup.json")


def save_external_system_proxy_backup(backup_dict, base_dir=BASE_DIR):
    """Atomically write external system proxy backup JSON under _PROXY_BACKUP_LOCK."""
    path = _proxy_backup_path(base_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with _PROXY_BACKUP_LOCK:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(backup_dict, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)


def try_read_saved_system_proxy(base_dir=BASE_DIR):
    """Read saved external system proxy backup JSON, or None if missing/corrupt."""
    path = _proxy_backup_path(base_dir)
    with _PROXY_BACKUP_LOCK:
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except Exception:
            return None


def snapshot_external_system_proxy(base_dir=BASE_DIR):
    """Backup an active non-loopback GNOME/KDE external proxy once before Dekisugi overrides it."""
    if try_read_saved_system_proxy(base_dir) is not None:
        return False
    backup = {}
    try:
        if resolve_system_tool("gsettings"):
            ok_m, mode_out, _, rc_m = run_system_command_capture(
                ["gsettings", "get", "org.gnome.system.proxy", "mode"], timeout=2.0
            )
            mode = mode_out.strip().strip("'\"") if (ok_m and rc_m == 0) else "none"
            if mode in ("manual", "auto"):
                gnome = {"mode": mode}
                if mode == "auto":
                    ok_u, u_out, _, rc_u = run_system_command_capture(
                        ["gsettings", "get", "org.gnome.system.proxy", "autoconfig-url"], timeout=2.0
                    )
                    auto_url = u_out.strip().strip("'\"") if (ok_u and rc_u == 0) else ""
                    if auto_url and not is_loopback_proxy_host(auto_url):
                        gnome["autoconfig_url"] = auto_url
                        backup["gnome"] = gnome
                else:
                    has_external = False
                    for proto in ("http", "https", "socks"):
                        ok_h, h_out, _, rc_h = run_system_command_capture(
                            ["gsettings", "get", f"org.gnome.system.proxy.{proto}", "host"], timeout=2.0
                        )
                        ok_p, p_out, _, rc_p = run_system_command_capture(
                            ["gsettings", "get", f"org.gnome.system.proxy.{proto}", "port"], timeout=2.0
                        )
                        host = h_out.strip().strip("'\"") if (ok_h and rc_h == 0) else ""
                        try:
                            port = int(p_out.strip()) if (ok_p and rc_p == 0) else 0
                        except ValueError:
                            port = 0
                        gnome[proto] = {"host": host, "port": port}
                        if host and not is_loopback_proxy_host(host):
                            has_external = True
                    ok_ig, ig_out, _, rc_ig = run_system_command_capture(
                        ["gsettings", "get", "org.gnome.system.proxy", "ignore-hosts"], timeout=2.0
                    )
                    if ok_ig and rc_ig == 0 and ig_out.strip():
                        gnome["ignore_hosts"] = ig_out.strip()
                    if has_external:
                        backup["gnome"] = gnome
    except Exception as ex:
        log_app_error("snapshot_external_system_proxy.gnome", ex)

    try:
        kread = resolve_system_tool("kreadconfig6") or resolve_system_tool("kreadconfig5")
        if kread:
            ok_t, t_out, _, rc_t = run_system_command_capture(
                [kread, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "ProxyType"], timeout=2.0
            )
            ptype = t_out.strip() if (ok_t and rc_t == 0) else "0"
            if ptype in ("1", "2"):
                kde = {"ProxyType": ptype}
                has_external = False
                for key in ("httpProxy", "httpsProxy", "socksProxy", "NoProxyFor"):
                    ok_k, k_out, _, rc_k = run_system_command_capture(
                        [kread, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", key], timeout=2.0
                    )
                    val = k_out.strip() if (ok_k and rc_k == 0) else ""
                    if val:
                        kde[key] = val
                        if key != "NoProxyFor" and not is_loopback_proxy_host(val):
                            has_external = True
                if has_external:
                    backup["kde"] = kde
    except Exception as ex:
        log_app_error("snapshot_external_system_proxy.kde", ex)

    if not backup:
        return False
    save_external_system_proxy_backup(backup, base_dir=base_dir)
    return True


def apply_saved_system_proxy_backup(backup_dict):
    """Apply saved GNOME/KDE external proxy entries; returns True iff all applicable writes succeed."""
    if not isinstance(backup_dict, dict) or not backup_dict:
        return False
    all_ok = True
    gnome = backup_dict.get("gnome")
    if isinstance(gnome, dict) and resolve_system_tool("gsettings"):
        mode = str(gnome.get("mode") or "none")
        ok_m, _, _, rc_m = run_system_command_capture(
            ["gsettings", "set", "org.gnome.system.proxy", "mode", mode], timeout=3.0
        )
        if not ok_m or rc_m != 0:
            all_ok = False
        if mode == "auto" and gnome.get("autoconfig_url"):
            ok_u, _, _, rc_u = run_system_command_capture(
                ["gsettings", "set", "org.gnome.system.proxy", "autoconfig-url", str(gnome["autoconfig_url"])], timeout=3.0
            )
            if not ok_u or rc_u != 0:
                all_ok = False
        elif mode == "manual":
            for proto in ("http", "https", "socks"):
                pd = gnome.get(proto)
                if isinstance(pd, dict):
                    ok_h, _, _, rc_h = run_system_command_capture(
                        ["gsettings", "set", f"org.gnome.system.proxy.{proto}", "host", str(pd.get("host") or "")], timeout=3.0
                    )
                    ok_p, _, _, rc_p = run_system_command_capture(
                        ["gsettings", "set", f"org.gnome.system.proxy.{proto}", "port", str(int(pd.get("port") or 0))], timeout=3.0
                    )
                    if not (ok_h and rc_h == 0 and ok_p and rc_p == 0):
                        all_ok = False
            if gnome.get("ignore_hosts"):
                ok_ig, _, _, rc_ig = run_system_command_capture(
                    ["gsettings", "set", "org.gnome.system.proxy", "ignore-hosts", str(gnome["ignore_hosts"])], timeout=3.0
                )
                if not ok_ig or rc_ig != 0:
                    all_ok = False

    kde = backup_dict.get("kde")
    kwrite = resolve_system_tool("kwriteconfig6") or resolve_system_tool("kwriteconfig5")
    if isinstance(kde, dict) and kwrite:
        for key in ("ProxyType", "httpProxy", "httpsProxy", "socksProxy", "NoProxyFor"):
            if key in kde:
                ok_k, _, _, rc_k = run_system_command_capture(
                    [kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", key, str(kde[key])], timeout=3.0
                )
                if not ok_k or rc_k != 0:
                    all_ok = False
    return all_ok


def restore_saved_system_proxy_transactional(apply_fn=None, base_dir=BASE_DIR):
    """Transactionally restore saved external proxy: delete backup ONLY after apply_fn succeeds.

    Returns (restored_ok, had_backup).
    """
    path = _proxy_backup_path(base_dir)
    backup = try_read_saved_system_proxy(base_dir)
    if backup is None:
        return True, False
    fn = apply_fn if apply_fn is not None else apply_saved_system_proxy_backup
    try:
        applied = bool(fn(backup))
    except Exception as ex:
        log_app_error("restore_saved_system_proxy_transactional", ex)
        return False, True
    if not applied:
        return False, True
    with _PROXY_BACKUP_LOCK:
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception as ex:
            log_app_error("restore_saved_system_proxy_transactional.cleanup", ex)
    return True, True


def detect_linux_tun_conflicts():
    """Non-destructive check of Linux ip_forward and active concurrent virtual NICs (never modifies sysctl)."""
    ipv4_fwd = 0
    ipv6_fwd = 0
    try:
        with open("/proc/sys/net/ipv4/ip_forward", "r") as f:
            ipv4_fwd = int(f.read().strip() or "0")
    except Exception:
        pass
    try:
        with open("/proc/sys/net/ipv6/conf/all/forwarding", "r") as f:
            ipv6_fwd = int(f.read().strip() or "0")
    except Exception:
        pass

    up_ifaces = []
    try:
        env = _clean_subprocess_env()
        env["LANG"] = "C"
        env["LC_ALL"] = "C"
        ok_ip, out_ip, _, rc_ip = run_system_command_capture(
            ["ip", "-j", "link", "show", "up"], env=env, timeout=2.0
        )
        if ok_ip and rc_ip == 0 and out_ip.strip():
            data = json.loads(out_ip)
            if isinstance(data, list):
                up_ifaces = [str(item.get("ifname") or "") for item in data if item.get("ifname")]
    except Exception:
        pass
    if not up_ifaces:
        try:
            for name in os.listdir("/sys/class/net"):
                try:
                    with open(f"/sys/class/net/{name}/operstate", "r", encoding="utf-8") as sf:
                        st = sf.read().strip().lower()
                    if st in ("up", "unknown"):
                        up_ifaces.append(name)
                except Exception:
                    pass
        except Exception:
            pass

    risk_prefixes = ("docker", "podman", "cni-podman", "waydroid", "virbr", "tailscale", "utun", "wg", "tun")
    conflict_ifaces = []
    for name in up_ifaces:
        low = name.lower()
        if low in ("lo", "meta"):
            continue
        if any(low.startswith(p) for p in risk_prefixes):
            conflict_ifaces.append(name)
    return {
        "ipv4_forward": ipv4_fwd,
        "ipv6_forward": ipv6_fwd,
        "conflict_ifaces": conflict_ifaces,
        "has_conflict": bool((ipv4_fwd == 1 or ipv6_fwd == 1) and conflict_ifaces),
    }


def _list_mihomo_pids(base_dir=BASE_DIR):
    """List mihomo PIDs strictly scoped to base_dir/bin/mihomo via /proc/<pid>/exe (cmdline fallback)."""
    pids = []
    expected_bin = os.path.realpath(os.path.join(base_dir, "bin", "mihomo"))
    expected_root = os.path.realpath(base_dir)
    abs_root = os.path.abspath(base_dir)
    try:
        for pid_dir in os.listdir("/proc"):
            if not pid_dir.isdigit():
                continue
            pid = int(pid_dir)
            if not _is_proc_alive_and_not_zombie(pid):
                continue
            matched = False
            exe_matched_other = False
            try:
                raw_exe = os.readlink(f"/proc/{pid_dir}/exe")
                clean_exe = raw_exe[:-10] if raw_exe.endswith(" (deleted)") else raw_exe
                real_exe = os.path.realpath(clean_exe)
                if real_exe == expected_bin:
                    matched = True
                elif os.path.basename(real_exe).startswith("mihomo"):
                    exe_matched_other = True
            except OSError:
                pass
            if not matched and not exe_matched_other:
                try:
                    with open(f"/proc/{pid_dir}/comm", "r", encoding="utf-8", errors="ignore") as f_comm:
                        comm = f_comm.read().strip()
                    if "mihomo" in comm:
                        with open(f"/proc/{pid_dir}/cmdline", "rb") as f_cmd:
                            cmdline = f_cmd.read().decode("utf-8", errors="ignore")
                        if expected_root in cmdline or abs_root in cmdline:
                            matched = True
                except OSError:
                    pass
            if matched:
                pids.append(pid)
    except Exception as ex:
        log_app_error("_list_mihomo_pids", ex)
    return pids


def _is_core_process_alive(base_dir=BASE_DIR):
    return len(_list_mihomo_pids(base_dir)) > 0


def run_user_systemctl(args, check=False, capture_output=True, text=True, timeout=8):
    """在清洗过环境变量（剔除 Steam 运行库污染）的干净环境中执行 systemctl --user 命令"""
    env = os.environ.copy()
    uid = os.getuid()
    env.pop("LD_LIBRARY_PATH", None)
    env.pop("LD_PRELOAD", None)
    if "XDG_RUNTIME_DIR" not in env or not env["XDG_RUNTIME_DIR"]:
        env["XDG_RUNTIME_DIR"] = f"/run/user/{uid}"
    if "DBUS_SESSION_BUS_ADDRESS" not in env or not env["DBUS_SESSION_BUS_ADDRESS"]:
        bus_path = f"/run/user/{uid}/bus"
        if os.path.exists(bus_path):
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus_path}"
    sc_bin = resolve_system_tool("systemctl") or "systemctl"
    cmd = [sc_bin, "--user"] + list(args)
    if capture_output:
        ok, out_s, err_s, rc = run_system_command_capture(cmd, timeout=timeout, env=env)
        if not ok:
            if check:
                raise subprocess.TimeoutExpired(cmd, timeout, output=out_s, stderr=err_s)
            return subprocess.CompletedProcess(cmd, rc, out_s, err_s)
        cp = subprocess.CompletedProcess(cmd, rc, out_s, err_s)
        if check and rc != 0:
            raise subprocess.CalledProcessError(rc, cmd, output=out_s, stderr=err_s)
        return cp
    return subprocess.run(cmd, check=check, env=env, timeout=timeout, close_fds=True)


def apply_system_proxy_port(proxy_port, base_dir=BASE_DIR):
    """Snapshot any external proxy, then apply GNOME/KDE/Flatpak/systemd manual proxy to 127.0.0.1:<proxy_port>."""
    with _SYSTEM_PROXY_LOCK:
        try:
            snapshot_external_system_proxy(base_dir)
        except Exception as e:
            log_app_error("apply_system_proxy_port.snapshot", e)
        cmd_enable = (
            f'PROXY_PORT="{int(proxy_port)}"\n'
            f'NO_PROXY_CSV="{NO_PROXY_CSV}"\n'
            f'GSETTINGS_IGNORE_HOSTS="{GSETTINGS_IGNORE_HOSTS}"\n'
        ) + r'''
KWRITE_CMD=""
QDBUS_CMD=""
KDED_SRV=""
if command -v kwriteconfig6 &>/dev/null; then
    KWRITE_CMD="kwriteconfig6"
    if command -v qdbus-qt6 &>/dev/null; then QDBUS_CMD="qdbus-qt6"; elif command -v qdbus6 &>/dev/null; then QDBUS_CMD="qdbus6"; fi
    KDED_SRV="org.kde.kded6"
elif command -v kwriteconfig5 &>/dev/null; then
    KWRITE_CMD="kwriteconfig5"
    if command -v qdbus &>/dev/null; then QDBUS_CMD="qdbus"; fi
    KDED_SRV="org.kde.kded5"
fi

if [ -n "$KWRITE_CMD" ]; then
    "$KWRITE_CMD" --file kioslaverc --group "Proxy Settings" --key ProxyType 1
    "$KWRITE_CMD" --file kioslaverc --group "Proxy Settings" --key httpProxy "http://127.0.0.1 $PROXY_PORT"
    "$KWRITE_CMD" --file kioslaverc --group "Proxy Settings" --key httpsProxy "http://127.0.0.1 $PROXY_PORT"
    "$KWRITE_CMD" --file kioslaverc --group "Proxy Settings" --key socksProxy "socks://127.0.0.1 $PROXY_PORT"
    "$KWRITE_CMD" --file kioslaverc --group "Proxy Settings" --key NoProxyFor "$NO_PROXY_CSV"
fi

if command -v gsettings &> /dev/null; then
    gsettings set org.gnome.system.proxy mode 'manual'
    gsettings set org.gnome.system.proxy.http host '127.0.0.1'
    gsettings set org.gnome.system.proxy.http port $PROXY_PORT
    gsettings set org.gnome.system.proxy.https host '127.0.0.1'
    gsettings set org.gnome.system.proxy.https port $PROXY_PORT
    gsettings set org.gnome.system.proxy.socks host '127.0.0.1'
    gsettings set org.gnome.system.proxy.socks port $PROXY_PORT
    gsettings set org.gnome.system.proxy ignore-hosts "$GSETTINGS_IGNORE_HOSTS"
fi

if [ -n "$QDBUS_CMD" ] && [ -n "$KDED_SRV" ]; then
    "$QDBUS_CMD" "$KDED_SRV" /kded "${KDED_SRV}.loadModule" proxy 2>/dev/null || "$QDBUS_CMD" "$KDED_SRV" /kded loadModule proxy 2>/dev/null || true
fi
for QDBUS_BIN in qdbus-qt6 qdbus6 qdbus; do
    if command -v "$QDBUS_BIN" &>/dev/null; then
        "$QDBUS_BIN" org.kde.klauncher6 /KIO/Scheduler org.kde.KIO.Scheduler.reparseConfiguration "" 2>/dev/null || \
        "$QDBUS_BIN" org.kde.kded6 /modules/kioscheduler org.kde.KIO.Scheduler.reparseConfiguration "" 2>/dev/null || true
    fi
done

ENV_FILE="$HOME/.dekisugi"
echo "export http_proxy=\"http://127.0.0.1:$PROXY_PORT\"" > "$ENV_FILE"
echo "export https_proxy=\"http://127.0.0.1:$PROXY_PORT\"" >> "$ENV_FILE"
echo "export all_proxy=\"socks5://127.0.0.1:$PROXY_PORT\"" >> "$ENV_FILE"
echo "export HTTP_PROXY=\"http://127.0.0.1:$PROXY_PORT\"" >> "$ENV_FILE"
echo "export HTTPS_PROXY=\"http://127.0.0.1:$PROXY_PORT\"" >> "$ENV_FILE"
echo "export ALL_PROXY=\"socks5://127.0.0.1:$PROXY_PORT\"" >> "$ENV_FILE"
echo "export no_proxy=\"$NO_PROXY_CSV\"" >> "$ENV_FILE"
echo "export NO_PROXY=\"$NO_PROXY_CSV\"" >> "$ENV_FILE"

if command -v flatpak &> /dev/null; then
    flatpak override --user --env=http_proxy="http://127.0.0.1:$PROXY_PORT" --env=https_proxy="http://127.0.0.1:$PROXY_PORT" --env=all_proxy="socks5://127.0.0.1:$PROXY_PORT" --env=no_proxy="$NO_PROXY_CSV" 2>/dev/null || true
fi
'''
        try:
            bash_bin = resolve_system_tool("bash") or "/bin/bash"
            ok, _, err_s, rc = run_system_command_capture([bash_bin, "-c", cmd_enable], timeout=8.0)
            if not ok or rc != 0:
                log_app_error("apply_system_proxy_port", f"ok={ok}, rc={rc}, stderr={(err_s or '').strip()}")
                return False
            return True
        except Exception as e:
            log_app_error("apply_system_proxy_port", e)
            return False


def _clear_dekisugi_env_only():
    """Clean Dekisugi's env file, Flatpak overrides, and systemd proxy env without clobbering restored GNOME/KDE proxy."""
    env_cleanup = r'''
rm -f "$HOME/.dekisugi"
for RC in "$HOME/.profile" "$HOME/.bashrc" "$HOME/.bash_profile" "$HOME/.zshrc"; do
    if [ -f "$RC" ]; then
        sed -i '/\.dekisugi/d' "$RC" 2>/dev/null || true
    fi
done
if command -v flatpak &>/dev/null; then
    flatpak override --user --unset-env=http_proxy --unset-env=https_proxy --unset-env=all_proxy --unset-env=HTTP_PROXY --unset-env=HTTPS_PROXY --unset-env=ALL_PROXY --unset-env=no_proxy --unset-env=NO_PROXY 2>/dev/null || true
fi
systemctl --user unset-environment http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY no_proxy NO_PROXY 2>/dev/null || true
'''
    bash_bin = resolve_system_tool("bash") or "/bin/bash"
    run_system_command_capture([bash_bin, "-c", env_cleanup], timeout=5.0)


def clear_system_proxy_completely(base_dir=BASE_DIR):
    """Transactionally restore any backed-up external proxy; else clear GNOME/KDE/Flatpak/systemd proxy stacks."""
    ok = True
    with _SYSTEM_PROXY_LOCK:
        try:
            restored_ok, had_backup = restore_saved_system_proxy_transactional(base_dir=base_dir)
            if had_backup and restored_ok:
                _clear_dekisugi_env_only()
            else:
                bash_bin = resolve_system_tool("bash") or "/bin/bash"
                cap_ok, _, err_s, rc = run_system_command_capture([bash_bin, "-c", STOP_SH], timeout=8.0)
                if not cap_ok or rc != 0:
                    ok = False
                    log_app_error("clear_system_proxy_completely", f"ok={cap_ok}, rc={rc}, stderr={(err_s or '').strip()}")
        except Exception as e:
            ok = False
            log_app_error("clear_system_proxy_completely", e)
        for var in ["http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "no_proxy", "NO_PROXY"]:
            os.environ.pop(var, None)
    return ok


def validate_unix_username(username: str) -> str:
    """Validate a POSIX username before interpolating it into polkit rules or argv."""
    user = str(username or "").strip()
    if not _UNIX_USERNAME_RE.match(user):
        raise ValueError(f"Invalid Unix username: {user!r}")
    return user


def get_current_unix_username() -> str:
    """Resolve the current real UID username via passwd database (never trusts $USER)."""
    return validate_unix_username(pwd.getpwuid(os.getuid()).pw_name)


def ensure_user_systemd_units(main_script=None, python_exe=None) -> bool:
    """Create or update dekisugi-core user systemd units and reload daemon when changed."""
    eff_script = main_script or MAIN_SCRIPT
    eff_python = python_exe or sys.executable
    systemd_dir = os.path.expanduser("~/.config/systemd/user")
    os.makedirs(systemd_dir, exist_ok=True)
    service_file = os.path.join(systemd_dir, "dekisugi-core.service")
    service_content = f"""[Unit]
Description=Dekisugi Proxy Core
After=network.target
Before=graphical-session-pre.target gamescope-session.target
OnFailure=dekisugi-core-cleanup.service

[Service]
Type=notify
NotifyAccess=all
TimeoutStartSec=15
Environment=MALLOC_ARENA_MAX=2
ExecStart={eff_python} {eff_script} --start-foreground
ExecStop={eff_python} {eff_script} --stop
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
"""
    cleanup_service_file = os.path.join(systemd_dir, "dekisugi-core-cleanup.service")
    cleanup_service_content = f"""[Unit]
Description=Dekisugi Proxy Failure Cleanup

[Service]
Type=oneshot
ExecStart={eff_python} {eff_script} --cleanup-proxy
"""
    units_changed = False
    for unit_path, unit_body in (
        (service_file, service_content),
        (cleanup_service_file, cleanup_service_content),
    ):
        existing = None
        if os.path.exists(unit_path):
            with open(unit_path, "r", encoding="utf-8") as rf:
                existing = rf.read()
        if existing != unit_body:
            with open(unit_path, "w", encoding="utf-8", newline="\n") as wf:
                wf.write(unit_body)
            units_changed = True
    if units_changed:
        run_user_systemctl(["daemon-reload"], timeout=15)
    return os.path.isfile(service_file) and os.path.isfile(cleanup_service_file)


def parse_polkit_version(raw_text: str):
    """Parse `pkaction --version` output into an integer tuple (e.g. '0.105' -> (0, 105))."""
    m = re.search(r"(\d+(?:\.\d+)*)", str(raw_text or ""))
    if not m:
        return ()
    return tuple(int(part) for part in m.group(1).split("."))


def is_legacy_polkit_pkla_host(localauthority_dir: str = POLKIT_LOCALAUTHORITY_DIR) -> bool:
    """Return True on Debian/Ubuntu 22.04-era hosts using Polkit < 0.106 localauthority (.pkla)."""
    if not os.path.lexists(localauthority_dir):
        return False
    pkaction_bin = resolve_system_tool("pkaction")
    if not pkaction_bin:
        return False
    ok, out_s, err_s, rc = run_system_command_capture([pkaction_bin, "--version"], timeout=2.0)
    if not ok or rc != 0:
        return False
    ver = parse_polkit_version((out_s or "") + " " + (err_s or ""))
    return len(ver) >= 2 and ver[0] == 0 and ver[1] < 106


def build_resolved_pkla_rule(username: str) -> str:
    """Build single-user polkit 0.105 (.pkla) rule allowing only the 5 required resolve1 actions."""
    user = validate_unix_username(username)
    actions = ";".join(RESOLVED_ALLOWED_ACTIONS)
    return (
        "[Dekisugi systemd-resolved control]\n"
        f"Identity=unix-user:{user}\n"
        f"Action={actions}\n"
        "ResultAny=yes\n"
        "ResultInactive=yes\n"
        "ResultActive=yes\n"
    )


def build_nm_reload_pkla_rule(username: str) -> str:
    """Build single-user polkit 0.105 (.pkla) rule allowing only NetworkManager.reload."""
    user = validate_unix_username(username)
    return (
        "[Dekisugi NetworkManager reload]\n"
        f"Identity=unix-user:{user}\n"
        "Action=org.freedesktop.NetworkManager.reload\n"
        "ResultAny=yes\n"
        "ResultInactive=yes\n"
        "ResultActive=yes\n"
    )


def build_resolved_polkit_rule(username: str) -> str:
    """Build minimal single-user polkit rule allowing only the 5 required resolve1 actions."""
    user = validate_unix_username(username)
    actions_js = ",\n".join(f'        "{act}"' for act in RESOLVED_ALLOWED_ACTIONS)
    return (
        "polkit.addRule(function(action, subject) {\n"
        "    var allowed = [\n"
        f"{actions_js}\n"
        "    ];\n"
        f'    if (subject.user == "{user}" && allowed.indexOf(action.id) >= 0) {{\n'
        "        return polkit.Result.YES;\n"
        "    }\n"
        "});\n"
    )


def build_nm_reload_polkit_rule(username: str) -> str:
    """Build minimal single-user polkit rule allowing only NetworkManager.reload."""
    user = validate_unix_username(username)
    return (
        "polkit.addRule(function(action, subject) {\n"
        f'    if (action.id == "org.freedesktop.NetworkManager.reload" && subject.user == "{user}") {{\n'
        "        return polkit.Result.YES;\n"
        "    }\n"
        "});\n"
    )


def build_tun_auth_script(username: str, include_pkla=None) -> str:
    """Build root helper script invoked via pkexec with BIN passed as $1."""
    rule_text = build_resolved_polkit_rule(username)
    use_pkla = is_legacy_polkit_pkla_host() if include_pkla is None else bool(include_pkla)
    pkla_block = ""
    if use_pkla:
        pkla_text = build_resolved_pkla_rule(username)
        pkla_block = (
            f"mkdir -p {POLKIT_PKLA_DIR}\n"
            f"cat > {POLKIT_RESOLVED_PKLA_PATH} << 'EOFPKLA'\n"
            f"{pkla_text}"
            "EOFPKLA\n"
            f"chmod 0644 {POLKIT_RESOLVED_PKLA_PATH}\n"
        )
    return (
        "#!/bin/bash\n"
        "set -euo pipefail\n"
        'export PATH="/usr/sbin:/sbin:/usr/bin:/bin:${PATH:-}"\n'
        'BIN="${1:-}"\n'
        'if [ -z "$BIN" ] || [ ! -f "$BIN" ]; then\n'
        '    echo "Invalid mihomo binary path" >&2\n'
        "    exit 2\n"
        "fi\n"
        'setcap cap_net_admin,cap_net_bind_service=+ep "$BIN"\n'
        "mkdir -p /etc/polkit-1/rules.d\n"
        f"cat > {POLKIT_RESOLVED_RULE_PATH} << 'EOFRULE'\n"
        f"{rule_text}"
        "EOFRULE\n"
        f"chmod 0644 {POLKIT_RESOLVED_RULE_PATH}\n"
        f"{pkla_block}"
    )


def build_portal_auth_script(username: str, include_pkla=None) -> str:
    """Build root helper script invoked via pkexec with TARGET=$1 and TARGET_USER=$2."""
    user = validate_unix_username(username)
    rule_text = build_nm_reload_polkit_rule(user)
    use_pkla = is_legacy_polkit_pkla_host() if include_pkla is None else bool(include_pkla)
    pkla_block = ""
    if use_pkla:
        pkla_text = build_nm_reload_pkla_rule(user)
        pkla_block = (
            f"mkdir -p {POLKIT_PKLA_DIR}\n"
            f"cat > {POLKIT_NM_RELOAD_PKLA_PATH} << 'EOFPKLA'\n"
            f"{pkla_text}"
            "EOFPKLA\n"
            f"chmod 0644 {POLKIT_NM_RELOAD_PKLA_PATH}\n"
        )
    return (
        "#!/bin/bash\n"
        "set -euo pipefail\n"
        'export PATH="/usr/sbin:/sbin:/usr/bin:/bin:${PATH:-}"\n'
        'TARGET="${1:-}"\n'
        'TARGET_USER="${2:-}"\n'
        f'if [ "$TARGET" != "{NM_CONNECTIVITY_CONF_PATH}" ]; then\n'
        '    echo "Unexpected target path" >&2\n'
        "    exit 2\n"
        "fi\n"
        "if [[ ! \"$TARGET_USER\" =~ ^[a-z_][a-z0-9_.-]{0,31}$ ]]; then\n"
        '    echo "Invalid target user" >&2\n'
        "    exit 2\n"
        "fi\n"
        "mkdir -p /etc/NetworkManager/conf.d\n"
        'touch "$TARGET"\n'
        'chown -- "$TARGET_USER" "$TARGET"\n'
        "chmod 0644 \"$TARGET\"\n"
        "mkdir -p /etc/polkit-1/rules.d\n"
        f"cat > {POLKIT_NM_RELOAD_RULE_PATH} << 'EOFRULE'\n"
        f"{rule_text}"
        "EOFRULE\n"
        f"chmod 0644 {POLKIT_NM_RELOAD_RULE_PATH}\n"
        f"{pkla_block}"
    )


def build_revoke_permissions_script() -> str:
    """Build root helper script removing setcap (on $1 if present) and Dekisugi system rules."""
    return (
        "#!/bin/bash\n"
        "set -euo pipefail\n"
        'export PATH="/usr/sbin:/sbin:/usr/bin:/bin:${PATH:-}"\n'
        'BIN="${1:-}"\n'
        'if [ -n "$BIN" ] && [ -f "$BIN" ] && command -v setcap >/dev/null 2>&1; then\n'
        '    setcap -r "$BIN" 2>/dev/null || true\n'
        "fi\n"
        f"rm -f {POLKIT_RESOLVED_RULE_PATH} {POLKIT_NM_RELOAD_RULE_PATH} "
        f"{POLKIT_RESOLVED_PKLA_PATH} {POLKIT_NM_RELOAD_PKLA_PATH} {NM_CONNECTIVITY_CONF_PATH}\n"
        "if command -v nmcli >/dev/null 2>&1; then\n"
        "    timeout 8 nmcli general reload >/dev/null 2>&1 || true\n"
        "fi\n"
    )


def _pkcheck_allows_action(action_id: str) -> bool:
    pkcheck_bin = resolve_system_tool("pkcheck")
    if not pkcheck_bin:
        return False
    ok, _out, _err, rc = run_system_command_capture(
        [pkcheck_bin, "--action-id", action_id, "--process", str(os.getpid())],
        timeout=2.0,
    )
    return bool(ok and rc == 0)


def inspect_elevated_permissions(base_dir=BASE_DIR):
    """Inspect whether setcap capabilities or Dekisugi polkit/NM system files currently exist."""
    bin_path = os.path.join(base_dir, "bin", "mihomo")
    has_cap = False
    cap_detail = ""
    getcap_bin = resolve_system_tool("getcap")
    if getcap_bin and os.path.isfile(bin_path):
        ok, out_s, _, rc = run_system_command_capture([getcap_bin, bin_path], timeout=2.0)
        if ok and rc == 0:
            low = (out_s or "").lower()
            if "cap_net_admin" in low or "cap_net_bind_service" in low:
                has_cap = True
                cap_detail = (out_s or "").strip()

    rules_dir = os.path.dirname(POLKIT_RESOLVED_RULE_PATH)
    rules_dir_accessible = os.access(rules_dir, os.X_OK) if os.path.isdir(rules_dir) else True
    pkla_dir_restricted = os.path.lexists(POLKIT_LOCALAUTHORITY_DIR) and not os.access(POLKIT_LOCALAUTHORITY_DIR, os.X_OK)
    has_resolved_rule = os.path.lexists(POLKIT_RESOLVED_RULE_PATH)
    has_nm_reload_rule = os.path.lexists(POLKIT_NM_RELOAD_RULE_PATH)
    has_resolved_pkla = os.path.lexists(POLKIT_RESOLVED_PKLA_PATH) if not pkla_dir_restricted else False
    has_nm_reload_pkla = os.path.lexists(POLKIT_NM_RELOAD_PKLA_PATH) if not pkla_dir_restricted else False
    if not rules_dir_accessible or pkla_dir_restricted:
        if not (has_resolved_rule or has_resolved_pkla) and _pkcheck_allows_action("org.freedesktop.resolve1.flush-caches"):
            has_resolved_rule = True
        if not (has_nm_reload_rule or has_nm_reload_pkla) and _pkcheck_allows_action("org.freedesktop.NetworkManager.reload"):
            has_nm_reload_rule = True
    has_nm_conf = os.path.lexists(NM_CONNECTIVITY_CONF_PATH)

    present_paths = []
    if has_cap:
        present_paths.append(f"{bin_path} (setcap)")
    if has_resolved_rule:
        present_paths.append(POLKIT_RESOLVED_RULE_PATH)
    if has_nm_reload_rule:
        present_paths.append(POLKIT_NM_RELOAD_RULE_PATH)
    if has_resolved_pkla:
        present_paths.append(POLKIT_RESOLVED_PKLA_PATH)
    if has_nm_reload_pkla:
        present_paths.append(POLKIT_NM_RELOAD_PKLA_PATH)
    if has_nm_conf:
        present_paths.append(NM_CONNECTIVITY_CONF_PATH)

    return {
        "has_cap": has_cap,
        "cap_detail": cap_detail,
        "has_resolved_rule": has_resolved_rule or has_resolved_pkla,
        "has_nm_reload_rule": has_nm_reload_rule or has_nm_reload_pkla,
        "has_resolved_pkla": has_resolved_pkla,
        "has_nm_reload_pkla": has_nm_reload_pkla,
        "has_nm_conf": has_nm_conf,
        "rules_dir_accessible": rules_dir_accessible and not pkla_dir_restricted,
        "present_paths": present_paths,
        "has_any": bool(present_paths),
    }


def _select_private_runtime_parent():
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or ""
    if runtime_dir and os.path.isdir(runtime_dir):
        try:
            st = os.stat(runtime_dir)
            if st.st_uid == os.getuid() and (st.st_mode & 0o077) == 0:
                return runtime_dir
        except OSError:
            pass
    return None


def run_pkexec_helper_script(script_content, args=(), prefix="dekisugi_priv_"):
    """Run a temporary helper script via pkexec inside a 0o700 private directory and always clean up."""
    parent_dir = _select_private_runtime_parent()
    tmp_dir = tempfile.mkdtemp(prefix=prefix, dir=parent_dir)
    helper = ""
    try:
        os.chmod(tmp_dir, 0o700)
        fd, helper = tempfile.mkstemp(prefix="helper_", suffix=".sh", dir=tmp_dir)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(script_content)
        os.chmod(helper, 0o700)
        pkexec_bin = resolve_system_tool("pkexec") or "pkexec"
        bash_bin = resolve_system_tool("bash") or "/bin/bash"
        subprocess.run(
            [pkexec_bin, bash_bin, helper] + [str(a) for a in args],
            env=_clean_subprocess_env(),
            check=True,
            close_fds=True,
        )
    finally:
        if helper and os.path.exists(helper):
            try:
                os.remove(helper)
            except OSError:
                pass
        shutil.rmtree(tmp_dir, ignore_errors=True)


def authorize_tun_permissions(base_dir=BASE_DIR) -> bool:
    """Grant cap_net_admin,cap_net_bind_service on bin/mihomo and minimal resolved polkit rule via pkexec."""
    ensure_mihomo_executable(base_dir)
    bin_path = os.path.join(base_dir, "bin", "mihomo")
    if not os.path.isfile(bin_path):
        return False
    try:
        username = get_current_unix_username()
        script = build_tun_auth_script(username)
        run_pkexec_helper_script(script, args=(bin_path,), prefix="dekisugi_tun_")
        getcap_bin = resolve_system_tool("getcap") or "getcap"
        ok, out_s, _, rc = run_system_command_capture([getcap_bin, bin_path], timeout=2.0)
        return bool(ok and rc == 0 and "cap_net_admin" in (out_s or "").lower())
    except Exception as e:
        log_app_error("authorize_tun_permissions", e)
        return False


def authorize_portal_permissions() -> bool:
    """Create NM connectivity conf owned by current user and minimal NM reload polkit rule via pkexec."""
    try:
        username = get_current_unix_username()
        script = build_portal_auth_script(username)
        run_pkexec_helper_script(
            script,
            args=(NM_CONNECTIVITY_CONF_PATH, username),
            prefix="dekisugi_portal_",
        )
        return True
    except Exception as e:
        log_app_error("authorize_portal_permissions", e)
        return False


def revoke_system_permissions(base_dir=BASE_DIR) -> bool:
    """Remove setcap on bin/mihomo and delete Dekisugi polkit/NetworkManager system files via pkexec."""
    bin_path = os.path.join(base_dir, "bin", "mihomo")
    try:
        script = build_revoke_permissions_script()
        run_pkexec_helper_script(script, args=(bin_path,), prefix="dekisugi_revoke_")
        return True
    except Exception as e:
        log_app_error("revoke_system_permissions", e)
        return False


def diagnose_tun_environment(base_dir=BASE_DIR):
    """Diagnose why TUN activation failed and return (code, bilingual_message)."""
    if not os.path.exists("/dev/net/tun"):
        return (
            "no_tun_device",
            "系统缺少 /dev/net/tun 虚拟网卡设备 / Missing /dev/net/tun device",
        )
    bin_path = os.path.join(base_dir, "bin", "mihomo")
    getcap_bin = resolve_system_tool("getcap")
    if getcap_bin and os.path.exists(bin_path):
        ok, out_s, _, rc = run_system_command_capture([getcap_bin, bin_path], timeout=2.0)
        if ok and rc == 0 and "cap_net_admin" not in (out_s or "").lower():
            return (
                "missing_capability",
                "mihomo 缺少 cap_net_admin 权限，请重新授权 TUN / mihomo lacks cap_net_admin capability",
            )
    return (
        "tun_activate_failed",
        "内核未成功激活 TUN 虚拟网卡，请检查日志 / Core failed to activate TUN interface",
    )


def _flush_linux_dns_caches():
    """Silently flush systemd-resolved / nscd DNS caches using absolute tool paths."""
    try:
        env = _clean_subprocess_env()
        env.pop("LD_LIBRARY_PATH", None)
        if resolve_system_tool("resolvectl"):
            run_system_command_capture(["resolvectl", "flush-caches"], timeout=1.5, env=env)
        elif resolve_system_tool("systemd-resolve"):
            run_system_command_capture(["systemd-resolve", "--flush-caches"], timeout=1.5, env=env)
        if resolve_system_tool("nscd"):
            run_system_command_capture(["nscd", "-i", "hosts"], timeout=1.5, env=env)
    except Exception as ex:
        log_app_error("_flush_linux_dns_caches", ex)


def ensure_mihomo_executable(base_dir=BASE_DIR):
    """Ensure bin/mihomo keeps executable bits (e.g. after archive extraction)."""
    bin_path = os.path.join(base_dir, "bin", "mihomo")
    if not os.path.exists(bin_path):
        return False
    try:
        st = os.stat(bin_path)
        if not (st.st_mode & 0o111):
            os.chmod(bin_path, st.st_mode | 0o755)
        return True
    except Exception as e:
        log_app_error("ensure_mihomo_executable", e)
        return False


def check_user_password_set() -> bool:
    """Return False if the current Linux account has no password or locked password (e.g. SteamOS default)."""
    try:
        ok, out, _, rc = run_system_command_capture(["passwd", "-S"], timeout=3.0)
        out = (out or "").strip()
        if not ok or rc != 0 or not out:
            user = os.environ.get("USER") or ""
            if not user:
                try:
                    import getpass
                    user = getpass.getuser()
                except Exception:
                    user = ""
            if user:
                ok, out, _, rc = run_system_command_capture(["passwd", "-S", user], timeout=3.0)
                out = (out or "").strip()
        if out:
            parts = out.split()
            if len(parts) >= 2 and parts[1].upper() in ("NP", "L", "LK"):
                return False
    except Exception as ex:
        log_app_error("check_user_password_set", ex)
    return True


def build_password_required_message(feature_zh, feature_en, can_open_konsole=False) -> str:
    """Build a clear bilingual notice explaining passwd setup while System Proxy remains usable."""
    msg = (
        f"开启「{feature_zh}」需要一次管理员授权，但检测到当前系统账户尚未设置登录密码（SteamOS 默认状态）。\n"
        "请先设置用户密码后再试；如果不使用该高级功能，默认的「系统代理模式」无需密码即可正常使用。\n\n"
        "设置步骤：打开终端 (Konsole) → 输入 passwd → 按提示输入两次新密码。\n\n"
        f"Enabling {feature_en} requires a one-time administrator authorization, "
        "but no Linux user password is set on this account (default on SteamOS).\n"
        "You can continue using the default System Proxy mode without setting a password.\n\n"
        "Steps: Open Konsole → run 'passwd' → enter your new password twice."
    )
    if can_open_konsole:
        msg += "\n\n点击「确定 / OK」将自动打开 Konsole 终端以便立即设置密码。"
    return msg


def _resolve_desktop_dir():
    try:
        ok, out, _, rc = run_system_command_capture(["xdg-user-dir", "DESKTOP"], timeout=2.0)
        d = (out or "").strip() if (ok and rc == 0) else ""
        if d and os.path.exists(d):
            return d
    except Exception:
        pass
    fallback = os.path.expanduser("~/Desktop")
    return fallback if os.path.exists(fallback) else ""


def _write_text_if_changed(path, content, chmod_mode=None):
    old_txt = ""
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as rf:
                old_txt = rf.read()
        except Exception:
            old_txt = ""
    changed = (old_txt != content)
    if changed:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as wf:
            wf.write(content)
    if chmod_mode is not None and os.path.exists(path):
        os.chmod(path, chmod_mode)
    return changed


def sync_desktop_and_menu_shortcuts(
    base_dir=BASE_DIR,
    settings=None,
    save_settings_fn=None,
    desktop_dir=None,
    apps_dir=None,
    autostart_dir=None,
    icons_dir=None,
):
    """Sync app menu, portable launcher icon & existing shortcuts; create Desktop shortcut once unless deleted."""
    script_path = os.path.join(base_dir, "dekisugi.py")
    icon_path = os.path.join(base_dir, "dekisugi.png")

    # Sync ~/.local/share/icons/hicolor/256x256/apps/dekisugi.png for Icon=dekisugi themed fallback
    eff_icons_dir = icons_dir if icons_dir is not None else os.path.expanduser("~/.local/share/icons/hicolor/256x256/apps")
    try:
        if eff_icons_dir and os.path.exists(icon_path):
            os.makedirs(eff_icons_dir, exist_ok=True)
            cached_256 = os.path.join(base_dir, "config", "dekisugi_icon_256.png")
            src_icon = cached_256 if os.path.exists(cached_256) else icon_path
            dst_icon = os.path.join(eff_icons_dir, "dekisugi.png")
            if (not os.path.exists(dst_icon)) or os.path.getsize(dst_icon) != os.path.getsize(src_icon):
                shutil.copy2(src_icon, dst_icon)
    except Exception as e:
        log_app_error("sync_themed_icon", e)

    # Sync portable root Dekisugi.desktop Icon= line while preserving its portable Exec= line
    local_launcher = os.path.join(base_dir, "Dekisugi.desktop")
    try:
        if os.path.exists(local_launcher) and os.path.exists(icon_path):
            with open(local_launcher, "r", encoding="utf-8", errors="replace") as rf:
                launcher_txt = rf.read()
            new_launcher_txt = re.sub(r"(?m)^Icon=.*$", f"Icon={icon_path}", launcher_txt, count=1)
            if new_launcher_txt != launcher_txt:
                with open(local_launcher, "w", encoding="utf-8") as wf:
                    wf.write(new_launcher_txt)
    except Exception as e:
        log_app_error("sync_local_launcher_icon", e)

    desktop_entry_content = f"""[Desktop Entry]
Type=Application
Name=Dekisugi
Comment=Dekisugi Proxy Manager
Exec={sys.executable} {script_path}
Icon={icon_path}
Terminal=false
Categories=Network;
"""
    eff_apps_dir = apps_dir if apps_dir is not None else os.path.expanduser("~/.local/share/applications")
    try:
        if eff_apps_dir:
            _write_text_if_changed(os.path.join(eff_apps_dir, "Dekisugi.desktop"), desktop_entry_content)
    except Exception as e:
        log_app_error("sync_menu_shortcut", e)

    eff_autostart_dir = autostart_dir if autostart_dir is not None else os.path.expanduser("~/.config/autostart")
    try:
        autostart_file = os.path.join(eff_autostart_dir, "dekisugi.desktop") if eff_autostart_dir else ""
        if autostart_file and os.path.exists(autostart_file):
            autostart_content = f"""[Desktop Entry]
Type=Application
Name=Zashboard Dekisugi
Exec={sys.executable} {script_path} --minimized
Terminal=false
Icon={icon_path}
OnlyShowIn=KDE;GNOME;X-Generic;
NotShowIn=gamescope;SteamOS;
"""
            _write_text_if_changed(autostart_file, autostart_content)
    except Exception as e:
        log_app_error("sync_autostart_shortcut", e)

    if settings is None:
        settings_file = os.path.join(base_dir, "config", "settings.json")
        if os.path.exists(settings_file):
            try:
                with open(settings_file, "r", encoding="utf-8") as rf:
                    settings = json.load(rf)
            except Exception:
                settings = {}
        else:
            settings = {}
        if save_settings_fn is None:
            def _default_save():
                try:
                    os.makedirs(os.path.dirname(settings_file), exist_ok=True)
                    with open(settings_file, "w", encoding="utf-8") as wf:
                        json.dump(settings, wf, indent=4, ensure_ascii=False)
                except Exception as se:
                    log_app_error("sync_shortcut_save_settings", se)
            save_settings_fn = _default_save

    eff_desktop_dir = desktop_dir if desktop_dir is not None else _resolve_desktop_dir()
    if eff_desktop_dir and os.path.exists(eff_desktop_dir):
        desktop_file = os.path.join(eff_desktop_dir, "Dekisugi.desktop")
        already_created = bool(settings.get("DesktopShortcutCreated", False))
        exists_now = os.path.exists(desktop_file)
        if exists_now:
            try:
                _write_text_if_changed(desktop_file, desktop_entry_content, chmod_mode=0o755)
                if not already_created:
                    settings["DesktopShortcutCreated"] = True
                    if save_settings_fn:
                        save_settings_fn()
            except Exception as e:
                log_app_error("sync_desktop_shortcut_update", e)
        elif not already_created:
            try:
                _write_text_if_changed(desktop_file, desktop_entry_content, chmod_mode=0o755)
                settings["DesktopShortcutCreated"] = True
                if save_settings_fn:
                    save_settings_fn()
            except Exception as e:
                log_app_error("sync_desktop_shortcut_create", e)


def _is_gamemode_env(env_dict):
    return is_game_mode_active(env_dict)


def _is_proc_alive_and_not_zombie(pid):
    """Return True if /proc/<pid>/status exists and the process is not in Zombie ('Z') state."""
    try:
        with open(f"/proc/{pid}/status", "r", encoding="utf-8", errors="ignore") as sf:
            for line in sf:
                if line.startswith("State:"):
                    state_val = line.split(":", 1)[1].strip()
                    return not state_val.startswith("Z")
        return True
    except (FileNotFoundError, ProcessLookupError, OSError):
        return False


def kill_old_gui():
    """Terminate older GUI instances of the same session mode using stdlib /proc inspection (no psutil)."""
    current_pid = os.getpid()
    is_current_game_mode = _is_gamemode_env(os.environ)
    excluded_flags = {"--start-foreground", "--stop", "--update", "--pull-native", "--start"}

    try:
        pid_entries = os.listdir("/proc")
    except OSError:
        return

    for entry in pid_entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid == current_pid:
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as cf:
                raw_cmd = cf.read()
            if not raw_cmd:
                continue
            cmd = [arg.decode("utf-8", errors="ignore") for arg in raw_cmd.split(b"\x00") if arg]
            if len(cmd) <= 1 or "dekisugi" not in cmd[1] or ".py" not in cmd[1]:
                continue
            if any(flag in cmd for flag in excluded_flags):
                continue

            env = {}
            try:
                with open(f"/proc/{pid}/environ", "rb") as ef:
                    for item in ef.read().split(b"\x00"):
                        if b"=" in item:
                            k, v = item.split(b"=", 1)
                            env[k.decode("utf-8", errors="ignore")] = v.decode("utf-8", errors="ignore")
            except (OSError, PermissionError, FileNotFoundError):
                env = {}

            is_p_game_mode = _is_gamemode_env(env) or ("--gamemode" in cmd) or ("--game-mode" in cmd)
            if is_current_game_mode != is_p_game_mode:
                continue

            print(f"Killing old GUI instance PID {pid} (Game Mode: {is_p_game_mode})")
            os.kill(pid, signal.SIGTERM)
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and _is_proc_alive_and_not_zombie(pid):
                time.sleep(0.05)
            if _is_proc_alive_and_not_zombie(pid):
                os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, FileNotFoundError, PermissionError, OSError):
            pass


def get_local_ip():
    try:
        ok, output, _, rc = run_system_command_capture(["ip", "-4", "addr", "show"], timeout=2.0)
        if ok and rc == 0 and output:
            ips = re.findall(r'inet\s+([0-9.]+)', output)
            for ip in ips:
                if not ip.startswith('127.') and not ip.startswith('198.18.'):
                    return ip
    except Exception:
        pass

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"
