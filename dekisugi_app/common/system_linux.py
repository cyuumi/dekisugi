"""Dekisugi module: common/system_linux.py."""

import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time

from dekisugi_app.common.constants import BASE_DIR, GSETTINGS_IGNORE_HOSTS, NO_PROXY_CSV, STOP_SH, _clean_subprocess_env, log_app_error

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
        res = subprocess.run(["ip", "-j", "link", "show", "up"], env=env, capture_output=True, text=True, timeout=2.0)
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            if isinstance(data, list):
                up_ifaces = [str(item.get("ifname") or "") for item in data if item.get("ifname")]
    except Exception:
        pass
    if not up_ifaces:
        try:
            for name in os.listdir("/sys/class/net"):
                try:
                    st = open(f"/sys/class/net/{name}/operstate", "r").read().strip().lower()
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


def _list_mihomo_pids():
    pids = []
    try:
        for pid_dir in os.listdir("/proc"):
            if not pid_dir.isdigit():
                continue
            comm_file = f"/proc/{pid_dir}/comm"
            try:
                if os.path.exists(comm_file):
                    with open(comm_file, "r") as f:
                        if "mihomo" in f.read():
                            pids.append(int(pid_dir))
            except Exception:
                pass
    except Exception:
        pass
    return pids


def _is_core_process_alive():
    return len(_list_mihomo_pids()) > 0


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
    cmd = ["systemctl", "--user"] + list(args)
    return subprocess.run(cmd, check=check, capture_output=capture_output, text=text, env=env, timeout=timeout)


def apply_system_proxy_port(proxy_port):
    """Apply GNOME/KDE/Flatpak/systemd desktop manual proxy pointing to 127.0.0.1:<proxy_port>."""
    cmd_enable = (
        f'PROXY_PORT="{int(proxy_port)}"\n'
        f'NO_PROXY_CSV="{NO_PROXY_CSV}"\n'
        f'GSETTINGS_IGNORE_HOSTS="{GSETTINGS_IGNORE_HOSTS}"\n'
    ) + r'''
if command -v kwriteconfig6 &> /dev/null; then
    KWRITE_CMD="kwriteconfig6"
    if command -v qdbus-qt6 &> /dev/null; then QDBUS_CMD="qdbus-qt6"; else QDBUS_CMD="qdbus6"; fi
    KDED_SRV="org.kde.kded6"
else
    KWRITE_CMD="kwriteconfig5"
    QDBUS_CMD="qdbus"
    KDED_SRV="org.kde.kded5"
fi

$KWRITE_CMD --file kioslaverc --group "Proxy Settings" --key ProxyType 1
$KWRITE_CMD --file kioslaverc --group "Proxy Settings" --key httpProxy "http://127.0.0.1 $PROXY_PORT"
$KWRITE_CMD --file kioslaverc --group "Proxy Settings" --key httpsProxy "http://127.0.0.1 $PROXY_PORT"
$KWRITE_CMD --file kioslaverc --group "Proxy Settings" --key socksProxy "socks://127.0.0.1 $PROXY_PORT"
$KWRITE_CMD --file kioslaverc --group "Proxy Settings" --key NoProxyFor "$NO_PROXY_CSV"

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

$QDBUS_CMD $KDED_SRV /kded ${KDED_SRV}.loadModule proxy || $QDBUS_CMD $KDED_SRV /kded loadModule proxy 2>/dev/null || true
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

systemctl --user set-environment http_proxy="http://127.0.0.1:$PROXY_PORT" https_proxy="http://127.0.0.1:$PROXY_PORT" all_proxy="socks5://127.0.0.1:$PROXY_PORT" HTTP_PROXY="http://127.0.0.1:$PROXY_PORT" HTTPS_PROXY="http://127.0.0.1:$PROXY_PORT" ALL_PROXY="socks5://127.0.0.1:$PROXY_PORT" no_proxy="$NO_PROXY_CSV" NO_PROXY="$NO_PROXY_CSV" 2>/dev/null || true
'''
    try:
        subprocess.run(["bash", "-c", cmd_enable], check=False)
    except Exception as e:
        log_app_error("apply_system_proxy_port", e)


def clear_system_proxy_completely():
    """彻底还原 GNOME/KDE 系统代理、桌面环境变量、Flatpak 及 KIO/NetworkManager 栈，确保直连无残留。"""
    try:
        subprocess.run(["bash", "-c", STOP_SH], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        log_app_error("clear_system_proxy_completely", e)
    for var in ["http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "no_proxy", "NO_PROXY"]:
        os.environ.pop(var, None)


def _flush_linux_dns_caches():
    """Silently flush systemd-resolved DNS caches if available."""
    try:
        env = os.environ.copy()
        env.pop("LD_LIBRARY_PATH", None)
        env.pop("LD_PRELOAD", None)
        if shutil.which("resolvectl"):
            subprocess.run(["resolvectl", "flush-caches"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, timeout=1.5)
    except Exception:
        pass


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
        res = subprocess.run(["passwd", "-S"], capture_output=True, text=True, timeout=3)
        out = (res.stdout or "").strip()
        if res.returncode != 0 or not out:
            user = os.environ.get("USER") or ""
            if not user:
                try:
                    import getpass
                    user = getpass.getuser()
                except Exception:
                    user = ""
            if user:
                res = subprocess.run(["passwd", "-S", user], capture_output=True, text=True, timeout=3)
                out = (res.stdout or "").strip()
        if out:
            parts = out.split()
            if len(parts) >= 2 and parts[1].upper() in ("NP", "L", "LK"):
                return False
    except Exception:
        pass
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
        d = subprocess.check_output(["xdg-user-dir", "DESKTOP"], text=True).strip()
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
    return (
        env_dict.get("XDG_CURRENT_DESKTOP") == "gamescope"
        or env_dict.get("SteamTenfoot") == "1"
        or env_dict.get("DEKISUGI_TEST_GAMEMODE") == "1"
    )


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

            is_p_game_mode = _is_gamemode_env(env)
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
    import subprocess
    try:
        # 尝试通过 ip 命令获取所有 IPv4 地址
        output = subprocess.check_output("ip -4 addr show", shell=True, text=True)
        import re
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
