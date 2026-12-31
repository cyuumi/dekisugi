"""Dekisugi module: common/constants.py."""

import ctypes
import errno
import gc
import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import urllib.parse
import urllib.error


def _configure_glibc_allocator():
    """Constrain glibc per-thread malloc arenas and lower trim threshold to prevent [anon] heap bloat."""
    try:
        libc = ctypes.CDLL("libc.so.6")
        libc.mallopt.argtypes = [ctypes.c_int, ctypes.c_int]
        libc.mallopt.restype = ctypes.c_int
        libc.mallopt(-8, 2)            # M_ARENA_MAX = 2
        libc.mallopt(-1, 128 * 1024)   # M_TRIM_THRESHOLD = 128 KiB
    except Exception:
        pass


APP_VERSION = "v1.0.1"


def detect_distro_install_cmd(os_release_text=None):
    """Return a concise distro-appropriate package install command for GTK3/Cairo/AppIndicator."""
    if os_release_text is None:
        try:
            with open("/etc/os-release", "r", encoding="utf-8") as f:
                os_release_text = f.read()
        except OSError:
            os_release_text = ""
    low = (os_release_text or "").lower()
    if any(tok in low for tok in ("id=ubuntu", "id=debian", "id=linuxmint", "id=pop", "id_like=debian", "ubuntu", "debian")):
        return "sudo apt update && sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1"
    if any(tok in low for tok in ("id=fedora", "id=bazzite", "id=rhel", "fedora", "bazzite")):
        return "sudo dnf install -y python3-gobject gtk3 python3-cairo libayatana-appindicator-gtk3"
    if any(tok in low for tok in ("id=arch", "id=steamos", "arch", "steamos")):
        return "sudo pacman -S --needed python-gobject gtk3 python-cairo libayatana-appindicator"
    return "Install: PyGObject (gi), GTK 3 introspection, pycairo + gi-cairo bindings (and optional Ayatana AppIndicator3)"


def check_gui_dependencies():
    """Verify GTK3 and PyGObject foreign Cairo bindings are importable without crashing on draw."""
    missing = []
    try:
        import gi
    except Exception:
        return False, ["gi (PyGObject)", "gtk3 (gir1.2-gtk-3.0)", "gi-cairo (python3-gi-cairo)"]
    try:
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk, Gdk, GLib  # noqa: F401
    except Exception:
        missing.append("gtk3 (gir1.2-gtk-3.0)")
    try:
        import cairo  # noqa: F401
        if hasattr(gi, "require_foreign"):
            gi.require_foreign("cairo")
    except Exception:
        missing.append("gi-cairo (python3-gi-cairo)")
    return len(missing) == 0, missing


def format_missing_gui_deps_message(missing_items, os_release_text=None):
    """Build bilingual error text instructing users how to install missing GUI packages."""
    items = ", ".join(missing_items or [])
    cmd = detect_distro_install_cmd(os_release_text)
    return (
        f"缺少图形界面运行依赖：{items}\n"
        "请先执行以下命令安装后重新启动：\n"
        f"  {cmd}\n\n"
        f"Missing GUI dependencies: {items}\n"
        "Please install them and relaunch:\n"
        f"  {cmd}"
    )


def notify_missing_gui_deps_and_exit(missing_items):
    """Print missing-dependency guidance, show a desktop dialog when possible, and exit 1."""
    msg = format_missing_gui_deps_message(missing_items)
    print(msg, file=sys.stderr)
    for cmd in (
        ["zenity", "--error", "--title=Dekisugi", f"--text={msg}"],
        ["kdialog", "--error", msg],
        ["notify-send", "Dekisugi", msg],
    ):
        tool = shutil.which(cmd[0])
        if tool:
            try:
                subprocess.run([tool] + cmd[1:], timeout=15, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                break
            except Exception:
                pass
    sys.exit(1)


CAPTIVE_PORTAL_IGNORE_HOSTS = [
    "localhost",
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "::1",
    "*.local",
    "*.lan",
    "steamloopback.host",
    "steamconnecttest.com",
    "*.steamserver.net",
    "steamserver.net",
    "*.queniuqe.com",
    "queniuqe.com",
    "*.eccdnx.com",
    "eccdnx.com",
    "*.msftconnecttest.com",
    "*.msftncsi.com",
    "captive.apple.com",
    "connectivitycheck.gstatic.com",
    "detectportal.firefox.com",
    "nmcheck.gnome.org",
    "*.neverssl.com",
    "neverssl.com",
]


NO_PROXY_CSV = ",".join(CAPTIVE_PORTAL_IGNORE_HOSTS)


GSETTINGS_IGNORE_HOSTS = "[" + ", ".join(f"'{h}'" for h in CAPTIVE_PORTAL_IGNORE_HOSTS) + "]"


def _clean_subprocess_env():
    """Return a copy of os.environ without Steam's LD_PRELOAD overlay hooks so xprop/xrandr never crash or spam stderr."""
    env = os.environ.copy()
    env.pop("LD_PRELOAD", None)
    return env


def trim_memory():
    """主动触发 Python 垃圾回收并通知 glibc malloc 回收堆内存归还 Linux 操作系统内核"""
    try:
        gc.collect()
        libc = ctypes.CDLL("libc.so.6")
        libc.malloc_trim(0)
    except Exception:
        pass


I18N_DICT = {
    "增强配置模式": "Enhanced Mode",
    "原生配置模式": "Original Mode",
    "打开面板": "Open Panel",
    "检查更新": "Check Update",
    "增强配置控制": "Enhanced Config Control",
    "增强配置设置": "Enhanced Config Settings",
    "订阅地址修改": "Subscription Settings",
    "主要地址:": "1.Main Url:",
    "备用地址:": "2.Back Url:",
    "额外地址:": "3.Extra Url:",
    "主要地址": "1.Main Url",
    "备用地址": "2.Back Url",
    "额外地址": "3.Extra Url",
    "请输入订阅地址": "Enter subscription URL",
    "保存地址修改": "Save URLs",
    "高级增强控制": "Advanced Enhanced Control",
    "编辑Hosts": "Edit Hosts",
    "编辑DNS": "Edit DNS",
    "TUN模式 (重启生效)": "TUN Mode (Restart Req)",
    "初始化 TUN 权限": "Init TUN Permissions",
    "还原config": "Restore Config",
    "原生配置控制": "Original Config Control",
    "原生配置设置": "Original Config Settings",
    "基础配置设置": "Basic Settings",
    "订阅地址:": "Subscription URL:",
    "请输入原生订阅链接": "Enter original subscription URL",
    "请输入订阅地址": "Enter subscription URL",
    "拉取原生配置 (仅配置面板和端口)": "Fetch Original Config",
    "网络门户检测 (Captive Portal)": "Captive Portal Detection",
    "禁用门户检测": "Portal Bypass",
    "禁用门户检测:": "Portal Bypass:",
    "恢复默认检测": "Restore Default",
    "全局启停控制中心": "Global Service Control",
    "启动": "Start",
    "重启": "Restart",
    "停止": "Stop",
    "启动服务": "Start Service",
    "重启服务": "Restart Service",
    "停止服务": "Stop Service",
    "开机自启:": "Autostart:",
    "已开启": "Enabled",
    "已关闭": "Disabled",
    "设为自启": "Enable Autostart",
    "关闭自启": "Disable Autostart",
    "保存": "Save",
    "还原": "Restore",
    "操作成功": "Success",
    "正在操作": "Processing...",
    "添加至 GameMode": "Add to GameMode",
    "发生错误": "Error",
    "取消": "Cancel",
    "确认还原": "Confirm Restore",
    "退出": "Exit",
    "▶ 启动": "Start",
    "🔄 重启": "Restart",
    "⏹ 停止": "Stop",
    "保存地址": "Save URL",
    "拉取原生配置": "Fetch Original Config",
    "下载原生配置": "Download Config",
    "编辑 Hosts": "Edit Hosts",
    "编辑 DNS": "Edit DNS",
    "还原 config": "Restore config",
    "❌ 退出面板 (返回游戏)": "Exit Panel (Return to Game)",
    "原生模式": "Original",
    "关闭 = 增强模式, 开启 = 原生模式": "Off = Enhanced, On = Original",
    "TUN 模式": "TUN Mode",
    "全局透明代理 (重启服务后生效)": "Global Transparent Proxy (Restart req)",
    "开机自启": "Auto Start",
    "服务控制": "Service Control",
    "快捷开关": "Quick Toggles",
    "自定义订阅地址": "Custom Sub URLs",
    "原生订阅地址": "Original Sub URL",
    "原生订阅地址:": "Original Url:",
    "代理控制面板 (Dashboard)": "Proxy Control Panel",
    "关于 Dekisugi": "About Dekisugi",
    "地址设置：\n手机与机器在同一局域网访问：": "Address Settings:\nAccess via phone on same LAN:",
    "TUN模式": "TUN Mode",
    "增强模式": "Enhanced",
    "网络门户检测": "Captive Portal Detection",
    "服务状态": "Service Status",
    "状态": "Status",
    "核心状态": "Core Status",
}


def _T(text, is_placeholder=False):
    en_text = I18N_DICT.get(text, text)
    if en_text == text:
        return text
    if is_placeholder:
        return f"{text} ({en_text})"
    return f"{text}\n<span size='smaller' alpha='50000'>{en_text}</span>"


BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MAIN_SCRIPT = os.path.join(BASE_DIR, "dekisugi.py")


CONFIG_DIR = os.path.join(BASE_DIR, "config")


SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")


LOG_DIR = os.path.join(CONFIG_DIR, "log")


APP_ERROR_LOG = os.path.join(LOG_DIR, "app_error.log")


INTENTIONAL_STOP_STAMP = os.path.join(CONFIG_DIR, ".last_intentional_stop")


WEB_PORT = 18080


_STEAM_LAUNCH_ENV_KEYS = ("SteamGameId", "SteamOverlayGameId", "STEAM_COMPAT_APP_ID", "SteamAppId")


def _is_steam_launched_env(env_dict=None) -> bool:
    """Return True when launched from Desktop Steam, Big Picture, or Steam overlay."""
    eff_env = os.environ if env_dict is None else env_dict
    for key in _STEAM_LAUNCH_ENV_KEYS:
        val = str(eff_env.get(key) or "").strip()
        if val and val != "0":
            return True
    return False


def is_game_mode_active(env_dict=None):
    """Return True for Gamescope, Steam Big Picture, Desktop Steam launches, or --gamemode."""
    eff_env = os.environ if env_dict is None else env_dict
    return (
        eff_env.get("XDG_CURRENT_DESKTOP") == "gamescope"
        or eff_env.get("SteamTenfoot") == "1"
        or eff_env.get("DEKISUGI_FORCE_GAMEMODE") == "1"
        or eff_env.get("DEKISUGI_TEST_GAMEMODE") == "1"
        or _is_steam_launched_env(eff_env)
    )


def is_real_gamescope_session(env_dict=None) -> bool:
    """Return True only in real fullscreen Gamescope / Steam Big Picture (not desktop preview)."""
    eff_env = os.environ if env_dict is None else env_dict
    return (
        eff_env.get("XDG_CURRENT_DESKTOP") == "gamescope"
        or eff_env.get("SteamTenfoot") == "1"
    ) and eff_env.get("DEKISUGI_TEST_GAMEMODE") != "1"


START_SH = r'''#!/bin/bash
_SELF_SCRIPT="$0"
_cleanup_self_script() {
    if [ -n "$_SELF_SCRIPT" ] && [[ "$_SELF_SCRIPT" == /tmp/dekisugi_*.sh ]]; then
        rm -f "$_SELF_SCRIPT" 2>/dev/null || true
    fi
}
trap _cleanup_self_script EXIT

# 动态获取当前脚本所在目录的上级目录，避免写死路径
BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_PATH="$BASE_DIR/bin/mihomo"
CONFIG_FILE="${1:-config.yaml}"
CONFIG_PATH="$BASE_DIR/config/$CONFIG_FILE"

chmod +x "$BIN_PATH"

# 🔍 智能检查配置中 tun 下的 enable 状态（兼容标准缩进块与单行流式 tun: {enable: true}）
TUN_STATUS=$(awk '
    /^tun:[[:space:]]*\{/ {
        low = tolower($0)
        if (match(low, /enable:[[:space:]]*(true|false)/)) {
            s = substr(low, RSTART, RLENGTH)
            sub(/^enable:[[:space:]]*/, "", s)
            print s
            exit
        }
    }
    /^tun:[[:space:]]*(#.*)?$/ {flag=1; next}
    /^[^ \t]/ {flag=0}
    flag && /^[ \t]+enable:[[:space:]]*/ {
        line=$0
        sub(/^[ \t]+enable:[[:space:]]*/, "", line)
        sub(/#.*$/, "", line)
        gsub(/[[:space:]"\047]/, "", line)
        print tolower(line)
        exit
    }
' "$CONFIG_PATH")

# 检测使用 KDE 5 还是 KDE 6（非 KDE 桌面如 GNOME 下保持为空）
KWRITE_CMD=""
QDBUS_CMD=""
KDED_SRV=""
if command -v kwriteconfig6 &>/dev/null; then
    KWRITE_CMD="kwriteconfig6"
    if command -v qdbus-qt6 &>/dev/null; then
        QDBUS_CMD="qdbus-qt6"
    elif command -v qdbus6 &>/dev/null; then
        QDBUS_CMD="qdbus6"
    fi
    KDED_SRV="org.kde.kded6"
elif command -v kwriteconfig5 &>/dev/null; then
    KWRITE_CMD="kwriteconfig5"
    if command -v qdbus &>/dev/null; then
        QDBUS_CMD="qdbus"
    fi
    KDED_SRV="org.kde.kded5"
fi

if [ -n "$KWRITE_CMD" ]; then
    echo "【dekisugi】使用 $KWRITE_CMD 进行配置..."
fi

if [ "$TUN_STATUS" = "true" ]; then
    echo "【dekisugi】检测到已开启 TUN 模式，正在以全局虚拟网卡模式启动..."
    
    # 自动检测并修复 TUN 权限（仅在缺失时弹出密码框）
    if ! getcap "$BIN_PATH" | grep -q 'cap_net_admin'; then
        echo "【dekisugi】检测到 TUN 权限缺失，正在请求授权..."
        
        # 预检：SteamOS 默认无密码，直接 pkexec 会死锁或报错，需要提示用户先设置密码
        PW_STATUS=$(passwd -S 2>/dev/null | awk '{print $2}')
        if [ -z "$PW_STATUS" ]; then
            PW_STATUS=$(passwd -S "$(whoami)" 2>/dev/null | awk '{print $2}')
        fi
        if [ "$PW_STATUS" = "NP" ] || [ "$PW_STATUS" = "L" ] || [ "$PW_STATUS" = "LK" ]; then
            PW_MSG="未检测到系统登录密码，无法授予 TUN 权限。请在 Konsole 运行 passwd 设置密码后重试（默认系统代理模式无需密码也可正常使用）。"$'\n\n'"No Linux user password is set. Please run 'passwd' in Konsole before enabling TUN Mode (System Proxy mode works without a password)."
            if command -v kdialog &> /dev/null; then
                kdialog --error "$PW_MSG"
            elif command -v zenity &> /dev/null; then
                zenity --error --text="$PW_MSG"
            fi
            echo "❌ TUN 授权失败：系统未设置用户密码，无法提权"
            exit 1
        fi
        
        "$(command -v python3 || echo /usr/bin/python3)" "$BASE_DIR/dekisugi.py" --auth-tun || true
        # 验证授权是否成功
        if ! getcap "$BIN_PATH" | grep -q 'cap_net_admin'; then
            echo "❌ TUN 授权失败或被取消，无法启动 TUN 模式"
            exit 1
        fi
        echo "✅ TUN 权限已自动修复"
    fi
    
    # 1. TUN 模式下，关闭传统系统代理（ProxyType 0 代表直连），一切交给虚拟网卡
    # 注意：当前脚本由普通用户运行，不需要 sudo！
    for KWRITE_BIN in kwriteconfig6 kwriteconfig5; do
        if command -v "$KWRITE_BIN" &>/dev/null; then
            "$KWRITE_BIN" --file kioslaverc --group "Proxy Settings" --key ProxyType 0
            "$KWRITE_BIN" --file kioslaverc --group "Proxy Settings" --delete --key httpProxy 2>/dev/null || true
            "$KWRITE_BIN" --file kioslaverc --group "Proxy Settings" --delete --key httpsProxy 2>/dev/null || true
            "$KWRITE_BIN" --file kioslaverc --group "Proxy Settings" --delete --key socksProxy 2>/dev/null || true
            "$KWRITE_BIN" --file kioslaverc --group "Proxy Settings" --delete --key NoProxyFor 2>/dev/null || true
        fi
    done
    if command -v gsettings &> /dev/null; then
        gsettings set org.gnome.system.proxy mode 'none' 2>/dev/null || true
        gsettings reset org.gnome.system.proxy.http host 2>/dev/null || true
        gsettings reset org.gnome.system.proxy.http port 2>/dev/null || true
        gsettings reset org.gnome.system.proxy.https host 2>/dev/null || true
        gsettings reset org.gnome.system.proxy.https port 2>/dev/null || true
        gsettings reset org.gnome.system.proxy.socks host 2>/dev/null || true
        gsettings reset org.gnome.system.proxy.socks port 2>/dev/null || true
        gsettings reset org.gnome.system.proxy ignore-hosts 2>/dev/null || true
        gsettings reset org.gnome.system.proxy autoconfig-url 2>/dev/null || true
        gsettings reset org.gnome.system.proxy use-same-proxy 2>/dev/null || true
    fi
    for QDBUS_BIN in qdbus-qt6 qdbus6 qdbus; do
        if command -v "$QDBUS_BIN" &>/dev/null; then
            for KDED_SRV in org.kde.kded6 org.kde.kded5; do
                "$QDBUS_BIN" "$KDED_SRV" /kded "${KDED_SRV}.loadModule" proxy 2>/dev/null || true
                "$QDBUS_BIN" "$KDED_SRV" /kded "${KDED_SRV}.reconfigure" proxy 2>/dev/null || true
            done
        fi
    done
    
    # 清理残存的环境变量与配置文件
    ENV_FILE="$HOME/.dekisugi"
    rm -f "$ENV_FILE"
    for RC in "$HOME/.profile" "$HOME/.bashrc" "$HOME/.bash_profile" "$HOME/.zshrc"; do
        if [ -f "$RC" ]; then
            sed -i '/\.dekisugi/d' "$RC" 2>/dev/null || true
        fi
    done
    if command -v flatpak &>/dev/null; then
        flatpak override --user --unset-env=http_proxy --unset-env=https_proxy --unset-env=all_proxy --unset-env=HTTP_PROXY --unset-env=HTTPS_PROXY --unset-env=ALL_PROXY --unset-env=no_proxy --unset-env=NO_PROXY 2>/dev/null || true
    fi
    systemctl --user unset-environment http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY no_proxy NO_PROXY 2>/dev/null || true
else
    echo "【dekisugi】检测到 TUN 处于关闭状态，准备配置全局系统代理..."
    
    echo "【dekisugi】等待 mihomo 启动以确保代理可用..."
    # 为避免灾难断网，先等核心进程几秒看看端口通不通
    # 由于本脚本与 mihomo 同时启动，我们不能在这阻塞太久。
    # 更安全的方式是: 不设代理，仅拉起进程。代理应用实际上是由核心直接接管，或者通过服务延迟写入。
    # 注意: START_SH 只是设置环境，mihomo 是在脚本最后一句 exec 启动的。
    # 既然我们要验证，我们必须先后台启动 mihomo，或者在这里仅仅信任它能起得来。
    # 考虑到 START_SH 以 exec "$BIN_PATH" 结尾，此处无法做后置检查。
    
    PROXY_PORT="__PROXY_PORT__"
    if [ -n "$KWRITE_CMD" ]; then
        "$KWRITE_CMD" --file kioslaverc --group "Proxy Settings" --key ProxyType 1
        "$KWRITE_CMD" --file kioslaverc --group "Proxy Settings" --key httpProxy "http://127.0.0.1 $PROXY_PORT"
        "$KWRITE_CMD" --file kioslaverc --group "Proxy Settings" --key httpsProxy "http://127.0.0.1 $PROXY_PORT"
        "$KWRITE_CMD" --file kioslaverc --group "Proxy Settings" --key socksProxy "socks://127.0.0.1 $PROXY_PORT"
        "$KWRITE_CMD" --file kioslaverc --group "Proxy Settings" --key NoProxyFor "__NO_PROXY_CSV__"
    fi
    
    # 同步设置 GNOME (gsettings) 代理，很多 Flatpak 浏览器如 Chrome/Firefox 在 Wayland/Bazzite 下强依赖这个
    if command -v gsettings &> /dev/null; then
        gsettings set org.gnome.system.proxy mode 'manual'
        gsettings set org.gnome.system.proxy.http host '127.0.0.1'
        gsettings set org.gnome.system.proxy.http port $PROXY_PORT
        gsettings set org.gnome.system.proxy.https host '127.0.0.1'
        gsettings set org.gnome.system.proxy.https port $PROXY_PORT
        gsettings set org.gnome.system.proxy.socks host '127.0.0.1'
        gsettings set org.gnome.system.proxy.socks port $PROXY_PORT
        gsettings set org.gnome.system.proxy ignore-hosts "__GSETTINGS_IGNORE_HOSTS__"
    fi
    
    # 通知桌面网络组件立刻重载生效
    if [ -n "$QDBUS_CMD" ] && [ -n "$KDED_SRV" ]; then
        "$QDBUS_CMD" "$KDED_SRV" /kded "${KDED_SRV}.loadModule" proxy 2>/dev/null || "$QDBUS_CMD" "$KDED_SRV" /kded loadModule proxy 2>/dev/null || true
    fi
    for QDBUS_BIN in qdbus-qt6 qdbus6 qdbus; do
        if command -v "$QDBUS_BIN" &>/dev/null; then
            "$QDBUS_BIN" org.kde.klauncher6 /KIO/Scheduler org.kde.KIO.Scheduler.reparseConfiguration "" 2>/dev/null || \
            "$QDBUS_BIN" org.kde.kded6 /modules/kioscheduler org.kde.KIO.Scheduler.reparseConfiguration "" 2>/dev/null || true
        fi
    done
    # 注入一份环境变量备份（供终端和部分原生应用读取）
    ENV_FILE="$HOME/.dekisugi"
    echo "export http_proxy=\"http://127.0.0.1:$PROXY_PORT\"" > "$ENV_FILE"
    echo "export https_proxy=\"http://127.0.0.1:$PROXY_PORT\"" >> "$ENV_FILE"
    echo "export all_proxy=\"socks5://127.0.0.1:$PROXY_PORT\"" >> "$ENV_FILE"
    echo "export HTTP_PROXY=\"http://127.0.0.1:$PROXY_PORT\"" >> "$ENV_FILE"
    echo "export HTTPS_PROXY=\"http://127.0.0.1:$PROXY_PORT\"" >> "$ENV_FILE"
    echo "export ALL_PROXY=\"socks5://127.0.0.1:$PROXY_PORT\"" >> "$ENV_FILE"
    echo 'export no_proxy="__NO_PROXY_CSV__"' >> "$ENV_FILE"
    echo 'export NO_PROXY="__NO_PROXY_CSV__"' >> "$ENV_FILE"

    # 为所有 Flatpak 应用注入持久化代理环境变量 (全局生效)
    if command -v flatpak &> /dev/null; then
        flatpak override --user --env=http_proxy="http://127.0.0.1:$PROXY_PORT" 2>/dev/null || true
        flatpak override --user --env=https_proxy="http://127.0.0.1:$PROXY_PORT" 2>/dev/null || true
        flatpak override --user --env=all_proxy="socks5://127.0.0.1:$PROXY_PORT" 2>/dev/null || true
        flatpak override --user --env=no_proxy="__NO_PROXY_CSV__" 2>/dev/null || true
    fi

    # 不注入 systemd --user 环境变量，避免 plasmashell/gnome-shell 永久继承旧端口导致停止后仍走代理
fi

echo "Mihomo 内核正在拉起 ($CONFIG_FILE)..."
READY_PORT="__PROXY_PORT__"
if [ -n "${NOTIFY_SOCKET:-}" ] || [ "$TUN_STATUS" = "true" ]; then
    (
        for _i in $(seq 1 40); do
            if ! kill -0 $$ 2>/dev/null; then
                exit 1
            fi
            if (echo > "/dev/tcp/127.0.0.1/$READY_PORT") 2>/dev/null; then
                break
            fi
            sleep 0.1
        done
        if [ "$TUN_STATUS" = "true" ]; then
            sleep 0.35
            if command -v resolvectl &>/dev/null; then
                resolvectl flush-caches 2>/dev/null || true
            elif command -v systemd-resolve &>/dev/null; then
                systemd-resolve --flush-caches 2>/dev/null || true
            fi
        fi
        if [ -n "${NOTIFY_SOCKET:-}" ] && command -v systemd-notify &>/dev/null; then
            systemd-notify --ready 2>/dev/null || true
        fi
        if [ "$TUN_STATUS" = "true" ]; then
            sleep 1.0
            if kill -0 $$ 2>/dev/null; then
                if command -v resolvectl &>/dev/null; then
                    resolvectl flush-caches 2>/dev/null || true
                elif command -v systemd-resolve &>/dev/null; then
                    systemd-resolve --flush-caches 2>/dev/null || true
                fi
            fi
        fi
    ) </dev/null >/dev/null 2>&1 &
fi
# 为保证 TUN 模式能以普通用户身份启动，必须提前为 mihomo 设置过 setcap
_cleanup_self_script
exec "$BIN_PATH" -d "$BASE_DIR/config" -f "$CONFIG_PATH"
'''


STOP_SH = r'''#!/bin/bash
echo "【dekisugi】正在检查并彻底还原系统网络直连环境..."

# 1. 还原 KDE Plasma (kioslaverc) 网络管理器的全局代理设置
for KWRITE_BIN in kwriteconfig6 kwriteconfig5; do
    if command -v "$KWRITE_BIN" &>/dev/null; then
        "$KWRITE_BIN" --file kioslaverc --group "Proxy Settings" --key ProxyType 0
        "$KWRITE_BIN" --file kioslaverc --group "Proxy Settings" --delete --key httpProxy 2>/dev/null || true
        "$KWRITE_BIN" --file kioslaverc --group "Proxy Settings" --delete --key httpsProxy 2>/dev/null || true
        "$KWRITE_BIN" --file kioslaverc --group "Proxy Settings" --delete --key socksProxy 2>/dev/null || true
        "$KWRITE_BIN" --file kioslaverc --group "Proxy Settings" --delete --key NoProxyFor 2>/dev/null || true
    fi
done

# 2. 彻底重置 GNOME GSettings (Chromium, Electron, Antigravity, GTK)
if command -v gsettings &>/dev/null; then
    gsettings set org.gnome.system.proxy mode 'none' 2>/dev/null || true
    gsettings reset org.gnome.system.proxy.http host 2>/dev/null || true
    gsettings reset org.gnome.system.proxy.http port 2>/dev/null || true
    gsettings reset org.gnome.system.proxy.https host 2>/dev/null || true
    gsettings reset org.gnome.system.proxy.https port 2>/dev/null || true
    gsettings reset org.gnome.system.proxy.socks host 2>/dev/null || true
    gsettings reset org.gnome.system.proxy.socks port 2>/dev/null || true
    gsettings reset org.gnome.system.proxy ignore-hosts 2>/dev/null || true
    gsettings reset org.gnome.system.proxy autoconfig-url 2>/dev/null || true
    gsettings reset org.gnome.system.proxy use-same-proxy 2>/dev/null || true
fi

# 3. 通知 KDE KDED 与 KIO Scheduler 重载代理模块
for QDBUS_BIN in qdbus-qt6 qdbus6 qdbus; do
    if command -v "$QDBUS_BIN" &>/dev/null; then
        for KDED_SRV in org.kde.kded6 org.kde.kded5; do
            "$QDBUS_BIN" "$KDED_SRV" /kded "${KDED_SRV}.loadModule" proxy 2>/dev/null || true
            "$QDBUS_BIN" "$KDED_SRV" /kded "${KDED_SRV}.reconfigure" proxy 2>/dev/null || true
        done
        "$QDBUS_BIN" org.kde.klauncher6 /KIO/Scheduler org.kde.KIO.Scheduler.reparseConfiguration "" 2>/dev/null || \
        "$QDBUS_BIN" org.kde.kded6 /modules/kioscheduler org.kde.KIO.Scheduler.reparseConfiguration "" 2>/dev/null || true
    fi
done

# 4. 清理环境配置文件
ENV_FILE="$HOME/.dekisugi"
rm -f "$ENV_FILE"
for RC in "$HOME/.profile" "$HOME/.bashrc" "$HOME/.bash_profile" "$HOME/.zshrc"; do
    if [ -f "$RC" ]; then
        sed -i '/\.dekisugi/d' "$RC" 2>/dev/null || true
    fi
done

# 5. Flatpak 用户环境变量覆盖清理
if command -v flatpak &>/dev/null; then
    flatpak override --user --unset-env=http_proxy --unset-env=https_proxy --unset-env=all_proxy --unset-env=HTTP_PROXY --unset-env=HTTPS_PROXY --unset-env=ALL_PROXY --unset-env=no_proxy --unset-env=NO_PROXY 2>/dev/null || true
fi

# 6. systemd 用户会话环境变量清理 (彻底 unset，兼容清理旧版本可能注入的变量)
echo "【dekisugi】彻底清理 systemd 用户会话代理环境变量..."
systemctl --user unset-environment http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY no_proxy NO_PROXY 2>/dev/null || true

echo "【dekisugi】服务已安全关闭，系统网络直连已彻底还原！"
'''


_LOG_LOCK = threading.Lock()


def log_app_error(context_tag, err):
    """Lightweight rotating logger capped at 2 MB with 1 backup (.1)."""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with _LOG_LOCK:
            if os.path.exists(APP_ERROR_LOG) and os.path.getsize(APP_ERROR_LOG) > 2 * 1024 * 1024:
                backup = APP_ERROR_LOG + ".1"
                try:
                    os.replace(APP_ERROR_LOG, backup)
                except Exception:
                    pass
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            msg = "".join(traceback.format_exception(type(err), err, err.__traceback__)) if isinstance(err, BaseException) else str(err)
            with open(APP_ERROR_LOG, "a", encoding="utf-8") as f:
                f.write(f"[{ts}] [{context_tag}] {msg.rstrip()}\n")
    except Exception:
        pass


def _remove_old_artifact_path(path):
    """Remove a single leftover *.old file, symlink, or directory."""
    try:
        if os.path.islink(path) or os.path.isfile(path):
            os.remove(path)
        elif os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


def _heal_or_remove_old_file(old_path, base_dir):
    """Restore a missing or 0-byte target from its non-empty .old backup; otherwise delete stale .old."""
    try:
        orig_path = old_path[:-4]
        if os.path.isfile(old_path) and os.path.getsize(old_path) > 0:
            orig_missing = not os.path.exists(orig_path)
            orig_empty = os.path.isfile(orig_path) and os.path.getsize(orig_path) == 0
            if orig_missing or orig_empty:
                os.replace(old_path, orig_path)
                if orig_path.endswith((".py", ".sh", ".desktop")) or os.path.basename(orig_path) == "mihomo":
                    try:
                        os.chmod(orig_path, 0o755)
                    except Exception:
                        pass
                rel = os.path.relpath(orig_path, base_dir)
                log_app_error("startup_auto_heal", f"Restored missing/empty {rel} from .old")
                return "restored"
        _remove_old_artifact_path(old_path)
        return "removed"
    except Exception as e:
        log_app_error("_heal_or_remove_old_file", e)
        return "error"


def _is_pid_alive_for_lock(pid):
    try:
        pid_int = int(pid)
    except Exception:
        return False
    if pid_int <= 0:
        return False
    stat_path = f"/proc/{pid_int}/stat"
    if not os.path.exists(f"/proc/{pid_int}"):
        return False
    try:
        with open(stat_path, "r", encoding="utf-8", errors="ignore") as f:
            data = f.read()
        rparen = data.rfind(")")
        if rparen >= 0 and rparen + 2 < len(data):
            return data[rparen + 2] != "Z"
    except Exception:
        return False
    return True


def cleanup_leftover_update_artifacts(base_dir=BASE_DIR):
    """Auto-heal missing/empty files from .old backups, then remove stale temp_update/, *.old, and *.new artifacts."""
    result = {"restored": [], "removed": []}
    try:
        lock_paths = [
            os.path.join(base_dir, ".update.lock"),
            os.path.join(base_dir, "temp_update", ".update.lock"),
        ]
        for lp in lock_paths:
            if not os.path.exists(lp):
                continue
            raw_pid = ""
            try:
                with open(lp, "r", encoding="utf-8", errors="ignore") as lf:
                    raw_pid = lf.read().strip()
            except Exception:
                raw_pid = ""
            if _is_pid_alive_for_lock(raw_pid):
                return {"restored": [], "removed": [], "skipped": "update_in_progress"}
            _remove_old_artifact_path(lp)
            result["removed"].append(lp)

        temp_upd = os.path.join(base_dir, "temp_update")
        if os.path.isdir(temp_upd):
            shutil.rmtree(temp_upd, ignore_errors=True)
            result["removed"].append(temp_upd)

        for scan_dir in (base_dir, os.path.join(base_dir, "bin")):
            if os.path.isdir(scan_dir):
                for entry in sorted(os.listdir(scan_dir)):
                    full_p = os.path.join(scan_dir, entry)
                    if entry.endswith(".old"):
                        action = _heal_or_remove_old_file(full_p, base_dir)
                        if action in result:
                            result[action].append(full_p[:-4] if action == "restored" else full_p)
                    elif entry.endswith(".new"):
                        _remove_old_artifact_path(full_p)
                        result["removed"].append(full_p)

        walk_specs = [
            (os.path.join(base_dir, "dekisugi_app"), {"__pycache__"}),
            (os.path.join(base_dir, "config"), {"proxies", "log", "overrides"}),
        ]
        for root_dir, pruned_dirs in walk_specs:
            if not os.path.isdir(root_dir):
                continue
            for cur_root, dirs, files in os.walk(root_dir):
                for dname in list(dirs):
                    dpath = os.path.join(cur_root, dname)
                    if dname.endswith(".old") or dname.endswith(".new"):
                        _remove_old_artifact_path(dpath)
                        result["removed"].append(dpath)
                        dirs.remove(dname)
                    elif dname in pruned_dirs:
                        dirs.remove(dname)
                for fname in sorted(files):
                    fpath = os.path.join(cur_root, fname)
                    if fname.endswith(".old"):
                        action = _heal_or_remove_old_file(fpath, base_dir)
                        if action in result:
                            result[action].append(fpath[:-4] if action == "restored" else fpath)
                    elif fname.endswith(".new"):
                        _remove_old_artifact_path(fpath)
                        result["removed"].append(fpath)
    except Exception as e:
        log_app_error("cleanup_leftover_update_artifacts", e)
    return result


run_startup_auto_heal_cleanup = cleanup_leftover_update_artifacts


def format_http_error(ex):
    """Translate HTTP, TLS, DNS, and timeout exceptions into clean bilingual user messages."""
    if ex is None:
        return ""
    if isinstance(ex, urllib.error.HTTPError):
        code = ex.code
        reason = getattr(ex, "reason", "") or ""
        hints = {
            401: "身份验证失败或令牌无效 / Unauthorized or invalid token",
            403: "服务器拒绝访问或触发限流 / Forbidden or rate-limited",
            404: "请求地址或资源不存在 / Resource not found",
            429: "请求过于频繁，请稍后重试 / Too many requests",
            500: "远程服务器内部错误 / Remote server internal error",
            502: "网关错误 / Bad gateway",
            503: "服务暂时不可用 / Service unavailable",
        }
        detail = hints.get(code, str(reason))
        return f"HTTP {code} ({reason}) — {detail}"
    if isinstance(ex, urllib.error.URLError):
        r = ex.reason
        if isinstance(r, BaseException):
            return format_http_error(r)
        return f"网络请求失败 / Network error: {r}"
    if isinstance(ex, ssl.SSLError):
        return f"TLS/SSL 证书校验失败（请检查系统时间或证书链）\nSSL certificate verification failed: {ex}"
    if isinstance(ex, socket.gaierror):
        return f"DNS 域名解析失败，请检查网络连接\nDNS resolution failed: {ex}"
    if isinstance(ex, (TimeoutError, socket.timeout, subprocess.TimeoutExpired)):
        return f"请求或校验超时，请稍后重试\nOperation timed out: {ex}"
    if isinstance(ex, FileNotFoundError):
        fname = os.path.basename(getattr(ex, "filename", "") or "") or str(ex)
        return f"更新或配置文件不存在，请重试（{fname}）。\nRequired file not found, please retry ({fname})."
    if isinstance(ex, PermissionError):
        fname = os.path.basename(getattr(ex, "filename", "") or "") or str(ex)
        return f"文件访问权限不足，无法写入（{fname}）。\nPermission denied while accessing file ({fname})."
    if isinstance(ex, OSError):
        if ex.errno == errno.ENOSPC:
            return "磁盘空间不足，请清理后重试。\nNo space left on device, please free up disk space and retry."
        if ex.errno == errno.ECONNREFUSED:
            return "无法连接到服务器或本地代理端口。\nConnection refused by remote host or local proxy."
        detail = getattr(ex, "strerror", "") or str(ex)
        return f"文件读写或网络操作失败：{detail}\nSystem file or network I/O error: {detail}"
    msg = str(ex).strip()
    if "CERTIFICATE_VERIFY_FAILED" in msg:
        return f"TLS/SSL 证书校验失败（请检查系统时间或证书链）\nSSL certificate verification failed: {msg}"
    if "timed out" in msg.lower():
        return f"连接超时 / Connection timed out: {msg}"
    return msg


def _strip_bom(text):
    return text.lstrip("\ufeff") if text else ""


DEFAULT_TUN_BLOCK = """tun:
  enable: false
  device: Meta
  stack: gvisor
  dns-hijack:
    - any:53
    - tcp://any:53
  udp-timeout: 300
  auto-route: true
  auto-redirect: false
  auto-detect-interface: true
  inet6-address:
    - fdfe:dcba:9876::1/126
  exclude-interface:
    - vgate0
    - tun0
    - utun8
  route-exclude-address:
    - 172.30.0.0/15
    - 192.168.137.0/24
    - 169.254.0.0/16
    - 224.0.0.0/4
    - 255.255.255.255/32
    - 2000::/3
  exclude-package:
    - com.heytap.accessory
    - com.oplus.linker
    - com.coloros.oshare
    - com.oplus.pantanal.ums
    - com.heytap.mydevices
    - com.oplus.cast"""


DEFAULT_DNS_BLOCK = """dns:
  enable: true
  ipv6: false
  listen: 0.0.0.0:1053
  fake-ip-range: 198.18.0.0/16
  enhanced-mode: fake-ip
  fake-ip-filter:
    - "+.lan"
    - "+.local"
    - "+.msftconnecttest.com"
    - "+.msftncsi.com"
    - "captive.apple.com"
    - "connectivitycheck.gstatic.com"
    - "detectportal.firefox.com"
    - "nmcheck.gnome.org"
    - "+.neverssl.com"
    - "+.myqnapcloud.com"
    - "+.myqnapcloud.io"
    - "steamconnecttest.com"
    - "+.steamconnecttest.com"
    - "+.steamserver.net"
    - "+.queniuqe.com"
    - "+.eccdnx.com"
    - "rule-set:CN_Domain"
    - "rule-set:Private_Domain"
  proxy-server-nameserver:
    - https://223.5.5.5/dns-query#🌐 Direct
    - https://1.12.12.12/dns-query#🌐 Direct
  nameserver-policy:
    "+.msftconnecttest.com,+.msftncsi.com,captive.apple.com,connectivitycheck.gstatic.com,detectportal.firefox.com,nmcheck.gnome.org,+.neverssl.com,+.myqnapcloud.com,+.myqnapcloud.io,steamconnecttest.com,+.steamconnecttest.com,+.steamserver.net,+.queniuqe.com,+.eccdnx.com":
      - 223.5.5.5#🌐 Direct
      - 1.12.12.12#🌐 Direct
    "rule-set:CN_Domain,Private_Domain":
      - https://223.5.5.5/dns-query#🌐 Direct
      - https://1.12.12.12/dns-query#🌐 Direct
  nameserver:
    - https://8.8.8.8/dns-query#DNS Proxy
    - https://1.1.1.1/dns-query#DNS Proxy
  direct-nameserver:
    - 223.5.5.5
    - 119.29.29.29"""
