#!/usr/bin/env python3
"""
dekisugi - Dekisugi 单文件代理管理器 (GTK3 原生版)
零依赖：仅使用 SteamOS/Bazzite 系统自带的 Python3 + GTK3。
双击即可运行，无需 venv，无需 pip install。
包含: GUI 面板 + 核心引擎 + 嵌入式脚本 (setup/start/stop)
"""
import sys
import os
import json
import subprocess
import socket
import signal
import time
import hashlib
import shutil
import ssl
import tarfile
import zipfile
import traceback
import html
import argparse
import webbrowser
import threading
import re
import tempfile
import urllib.request
import urllib.parse
import urllib.error
import math
import ctypes
import gc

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

_configure_glibc_allocator()

APP_VERSION = "v1.0.0"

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

# --- I18N ---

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

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(BASE_DIR, "config")

def is_game_mode_active():
    """检测当前是否处于 SteamOS/Bazzite 掌机游戏模式或仿真游戏模式环境"""
    return (
        os.environ.get("XDG_CURRENT_DESKTOP") == "gamescope" or 
        os.environ.get("SteamTenfoot") == "1" or 
        os.environ.get("DEKISUGI_TEST_GAMEMODE") == "1"
    )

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

# 检测使用 KDE 5 还是 KDE 6
if command -v kwriteconfig6 &> /dev/null; then
    KWRITE_CMD="kwriteconfig6"
    if command -v qdbus-qt6 &> /dev/null; then
        QDBUS_CMD="qdbus-qt6"
    else
        QDBUS_CMD="qdbus6"
    fi
    KDED_SRV="org.kde.kded6"
else
    KWRITE_CMD="kwriteconfig5"
    QDBUS_CMD="qdbus"
    KDED_SRV="org.kde.kded5"
fi

echo "【dekisugi】使用 $KWRITE_CMD 进行配置..."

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
        
        HELPER=$(mktemp /tmp/dekisugi_tun_XXXXXX.sh)
        cat > "$HELPER" << 'EOFHELPER'
#!/bin/bash
BIN="$1"
setcap cap_net_admin,cap_net_bind_service=+ep "$BIN"
mkdir -p /etc/polkit-1/rules.d/ 2>/dev/null || true
cat > /etc/polkit-1/rules.d/99-dekisugi-resolved.rules << 'EOFRULE'
polkit.addRule(function(action, subject) {
    if (action.id.indexOf("org.freedesktop.resolve1.") == 0 && subject.isInGroup("wheel")) {
        return polkit.Result.YES;
    }
});
EOFRULE
EOFHELPER
        chmod +x "$HELPER"
        pkexec bash "$HELPER" "$BIN_PATH"
        rm -f "$HELPER"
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
    $KWRITE_CMD --file kioslaverc --group "Proxy Settings" --key ProxyType 1
    $KWRITE_CMD --file kioslaverc --group "Proxy Settings" --key httpProxy "http://127.0.0.1 $PROXY_PORT"
    $KWRITE_CMD --file kioslaverc --group "Proxy Settings" --key httpsProxy "http://127.0.0.1 $PROXY_PORT"
    $KWRITE_CMD --file kioslaverc --group "Proxy Settings" --key socksProxy "socks://127.0.0.1 $PROXY_PORT"
    $KWRITE_CMD --file kioslaverc --group "Proxy Settings" --key NoProxyFor "__NO_PROXY_CSV__"
    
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
    $QDBUS_CMD $KDED_SRV /kded ${KDED_SRV}.loadModule proxy || $QDBUS_CMD $KDED_SRV /kded loadModule proxy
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


    # 注入 systemd 用户会话环境变量（使切回 GameMode 后的 Steam 与后续新应用生效）
    echo "【dekisugi】注入 systemd 用户会话代理环境变量..."
    systemctl --user set-environment http_proxy="http://127.0.0.1:$PROXY_PORT" https_proxy="http://127.0.0.1:$PROXY_PORT" all_proxy="socks5://127.0.0.1:$PROXY_PORT" HTTP_PROXY="http://127.0.0.1:$PROXY_PORT" HTTPS_PROXY="http://127.0.0.1:$PROXY_PORT" ALL_PROXY="socks5://127.0.0.1:$PROXY_PORT" no_proxy="__NO_PROXY_CSV__" NO_PROXY="__NO_PROXY_CSV__" 2>/dev/null || true
fi

echo "Mihomo 内核正在拉起 ($CONFIG_FILE)..."
READY_PORT="__PROXY_PORT__"
if [ -n "${NOTIFY_SOCKET:-}" ] && command -v systemd-notify &>/dev/null; then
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
        systemd-notify --ready 2>/dev/null || true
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

# 6. systemd 用户会话环境变量清理 (彻底 unset，绝不使用 dbus-update-activation-environment --systemd 以免反向注入空值)
echo "【dekisugi】彻底清理 systemd 用户会话代理环境变量..."
systemctl --user unset-environment http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY no_proxy NO_PROXY 2>/dev/null || true

# 7. 无论如何都重启网络栈，确保 DNS/网络彻底恢复直连
echo "【dekisugi】重启网络栈以还原系统直连..."
nmcli general reload 2>/dev/null || true

echo "【dekisugi】服务已安全关闭，系统网络直连已彻底还原！"
'''

LOG_DIR = os.path.join(CONFIG_DIR, "log")
APP_ERROR_LOG = os.path.join(LOG_DIR, "app_error.log")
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


def cleanup_leftover_update_artifacts(base_dir=BASE_DIR):
    """Remove leftover temp_update/ directories and *.old backup files on cold startup."""
    try:
        temp_upd = os.path.join(base_dir, "temp_update")
        if os.path.isdir(temp_upd):
            shutil.rmtree(temp_upd, ignore_errors=True)
        for scan_dir in (base_dir, os.path.join(base_dir, "bin"), CONFIG_DIR):
            if os.path.isdir(scan_dir):
                for entry in os.listdir(scan_dir):
                    if entry.endswith(".old"):
                        try:
                            p = os.path.join(scan_dir, entry)
                            if os.path.isfile(p) or os.path.islink(p):
                                os.remove(p)
                            elif os.path.isdir(p):
                                shutil.rmtree(p, ignore_errors=True)
                        except Exception:
                            pass
    except Exception as e:
        log_app_error("cleanup_leftover_update_artifacts", e)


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
    msg = str(ex).strip()
    if "CERTIFICATE_VERIFY_FAILED" in msg:
        return f"TLS/SSL 证书校验失败（请检查系统时间或证书链）\nSSL certificate verification failed: {msg}"
    if "timed out" in msg.lower():
        return f"连接超时 / Connection timed out: {msg}"
    return msg


def _strip_bom(text):
    return text.lstrip("\ufeff") if text else ""


def get_provider_url_from_yaml(content, provider_name):
    """Extract url from a named block under proxy-providers in YAML content."""
    if not content or not provider_name:
        return ""
    block_indent = -1
    header_prefix = provider_name + ":"
    for line in content.splitlines():
        if not line.strip():
            continue
        trim_start = line.lstrip(" \t")
        if trim_start.startswith("#"):
            continue
        indent = len(line) - len(trim_start)
        if block_indent < 0:
            if trim_start.startswith(header_prefix):
                rest = trim_start[len(header_prefix):].strip()
                if not rest or rest.startswith("#"):
                    block_indent = indent
        else:
            if indent <= block_indent:
                break
            if re.match(r'^url\s*:', trim_start):
                val = trim_start.split(":", 1)[1].strip()
                if not val or val.startswith("#"):
                    return ""
                if val.startswith('"'):
                    m = re.match(r'^"([^"]*)"', val)
                    return (m.group(1) if m else val.strip('"')).strip()
                if val.startswith("'"):
                    m = re.match(r"^'([^']*)'", val)
                    return (m.group(1) if m else val.strip("'")).strip()
                return re.sub(r'\s+#.*$', '', val).strip()
    return ""


def extract_subscription_urls(content):
    """Read 1.Main, 2.Back, 3.Extra URLs from config.yaml (with legacy Chinese slot fallback)."""
    u1 = get_provider_url_from_yaml(content, "1.Main") or get_provider_url_from_yaml(content, "1.主要地址")
    u2 = get_provider_url_from_yaml(content, "2.Back") or get_provider_url_from_yaml(content, "2.备用地址")
    u3 = get_provider_url_from_yaml(content, "3.Extra") or get_provider_url_from_yaml(content, "3.额外地址")
    return [u1, u2, u3]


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


def set_provider_url_in_yaml(content, provider_name, new_url):
    """Update url inside a provider block in-place while preserving structure."""
    if not content or not provider_name:
        return content
    nl = "\r\n" if "\r\n" in content else "\n"
    esc = re.escape(provider_name)
    provider_pat = r'(?m)^([ \t]*)' + esc + r':[^\r\n]*(?:\r?\n\1[ \t]+[^\r\n]*)*'
    def repl_block(match):
        block = match.group(0)
        url_line_pat = r'(?m)^([ \t]+url:\s*)(?:"[^"\r\n]*"|\'[^\'\r\n]*\'|[^ \t\r\n#]+)?(.*)$'
        if re.search(url_line_pat, block):
            def repl_url(m):
                p = m.group(1)
                if not re.search(r'\s$', p):
                    p += " "
                s = m.group(2)
                if s and not s.startswith(" "):
                    s = " " + s
                return f'{p}"{new_url}"{s}'
            return re.sub(url_line_pat, repl_url, block, count=1)
        m_ind = re.search(r'(?m)\r?\n([ \t]+)\S', block)
        indent = m_ind.group(1) if m_ind else "    "
        return f'{block}{nl}{indent}url: "{new_url}"'
    return re.sub(provider_pat, repl_block, content)


def set_provider_additional_prefix(content, provider_name, new_prefix):
    """Update or restore override.additional-prefix inside a proxy-provider block."""
    if not content or not provider_name:
        return content
    nl = "\r\n" if "\r\n" in content else "\n"
    esc = re.escape(provider_name)
    escaped_prefix = (new_prefix or "").replace("\\", "\\\\").replace('"', '\\"')
    provider_pat = r'(?m)^([ \t]*)' + esc + r':[^\r\n]*(?:\r?\n\1[ \t]+[^\r\n]*)*'

    def repl_block(match):
        block = match.group(0)
        prefix_pat = r'(?m)^([ \t]+additional-prefix:[ \t]*)(?:"[^"\r\n]*"|\'[^\'\r\n]*\'|[^ \t\r\n#]+)?([^\r\n]*)(?=\r?$)'
        if re.search(prefix_pat, block):
            def repl_pref(m):
                key_part = m.group(1)
                if not key_part.endswith((" ", "\t")):
                    key_part += " "
                suffix = m.group(2)
                if suffix and not suffix.startswith((" ", "\t")):
                    suffix = " " + suffix
                return f'{key_part}"{escaped_prefix}"{suffix}'
            return re.sub(prefix_pat, repl_pref, block, count=1)
        if not escaped_prefix:
            return block
        override_pat = r'(?m)^([ \t]+)override:[ \t]*([^\r\n]*)(?=\r?$)'
        ov_m = re.search(override_pat, block)
        if ov_m:
            ov_rest = ov_m.group(2).strip()
            if not ov_rest or ov_rest.startswith("#"):
                ov_indent = ov_m.group(1)
                return re.sub(
                    override_pat,
                    lambda m: f'{m.group(0)}{nl}{ov_indent}  additional-prefix: "{escaped_prefix}"',
                    block,
                    count=1,
                )
        m_ind = re.search(r'(?m)\r?\n([ \t]+)\S', block)
        indent = m_ind.group(1) if m_ind else "    "
        return f'{block}{nl}{indent}override:{nl}{indent}  additional-prefix: "{escaped_prefix}"'

    return re.sub(provider_pat, repl_block, content)


def set_subscription_slot_state(content, provider_name, prefix, url, show_group_labels=None):
    """Apply subscription slot state for url, provider hidden, and per-provider group comments."""
    clean_url = (url or "").strip()
    if show_group_labels is None:
        show_group_labels = bool(clean_url)
    content = set_provider_url_in_yaml(content, provider_name, clean_url)
    nl = "\r\n" if "\r\n" in content else "\n"
    p_esc = re.escape(provider_name)
    pref_esc = re.escape(prefix)

    if not clean_url:
        content = re.sub(r'(?m)(^[ \t]*' + p_esc + r':[ \t]*\r?\n)(?!^[ \t]*hidden: true\b)', r'\g<1>    hidden: true' + nl, content)
    else:
        content = re.sub(r'(?m)(^[ \t]*' + p_esc + r':[ \t]*\r?\n)^[ \t]*hidden: true\r?\n', r'\g<1>', content)

    if not show_group_labels:
        content = re.sub(r'(?m)(^[ \t]*- name: ' + pref_esc + r'[^\r\n]*\r?\n)(?!^[ \t]*hidden: true\b)', r'\g<1>    hidden: true' + nl, content)
        content = re.sub(r'(?m)(^[ \t]*)(?:# *)*- (' + pref_esc + r'[^\r\n]*(?:\r?\n|$))', r'\g<1># - \g<2>', content)
    else:
        content = re.sub(r'(?m)(^[ \t]*- name: ' + pref_esc + r'[^\r\n]*\r?\n)^[ \t]*hidden: true\r?\n', r'\g<1>', content)
        content = re.sub(r'(?m)(^[ \t]*)(?:# *)+- (' + pref_esc + r'[^\r\n]*(?:\r?\n|$))', r'\g<1>- \g<2>', content)
    return content


def apply_subscription_slots_state(content, url1, url2, url3):
    """Apply all three enhanced-mode subscription slots together (hide 21 groups & prefixes when <=1 URL active)."""
    u1 = (url1 or "").strip()
    u2 = (url2 or "").strip()
    u3 = (url3 or "").strip()
    active_count = (1 if u1 else 0) + (1 if u2 else 0) + (1 if u3 else 0)
    show_multi = (active_count >= 2)

    content = set_subscription_slot_state(content, "1.Main", "Main-", u1, show_multi and bool(u1))
    content = set_subscription_slot_state(content, "2.Back", "Back-", u2, show_multi and bool(u2))
    content = set_subscription_slot_state(content, "3.Extra", "Extra-", u3, show_multi and bool(u3))

    content = set_provider_additional_prefix(content, "1.Main", "Main: " if show_multi else "")
    content = set_provider_additional_prefix(content, "2.Back", "Back: " if show_multi else "")
    content = set_provider_additional_prefix(content, "3.Extra", "Extra: " if show_multi else "")
    return content


def update_yaml_tun_enable(content, enable, settings=None):
    """Update tun.enable boolean in YAML content (block or inline flow), inserting modern default tun block if absent."""
    enable_str = "true" if enable else "false"
    nl = "\r\n" if "\r\n" in content else "\n"
    m_inline = re.search(r'(?m)^tun:[ \t]*\{([^\r\n]*)\}([ \t]*(?:#[^\r\n]*)?)(?=\r?$)', content)
    if m_inline:
        inner = m_inline.group(1)
        trailing = m_inline.group(2) or ""
        if re.search(r'(?i)\benable\s*:\s*(?:true|false)\b', inner):
            new_inner = re.sub(
                r'(?i)(\benable\s*:\s*)(?:true|false)\b',
                r'\g<1>' + enable_str,
                inner,
                count=1,
            )
        else:
            stripped = inner.strip()
            new_inner = f"enable: {enable_str}, {stripped}" if stripped else f"enable: {enable_str}"
        return content[:m_inline.start()] + f"tun: {{{new_inner}}}{trailing}" + content[m_inline.end():]
    m = re.search(r'(?m)^tun:[ \t]*(?:#[^\r\n]*)?\r?\n((?:[ \t]+.*\r?\n?)*)', content)
    if m:
        tun_body = m.group(1)
        if re.search(r'(?im)^([ \t]*enable:\s*)(true|false)\b', tun_body):
            new_tun_body = re.sub(r'(?im)^([ \t]*enable:\s*)(true|false)\b', r'\g<1>' + enable_str, tun_body, count=1)
            return content[:m.start()] + f"tun:{nl}" + new_tun_body + content[m.end():]
        return content[:m.start()] + f"tun:{nl}  enable: {enable_str}{nl}" + tun_body + content[m.end():]
    tun_block = (settings or {}).get("OriginalTun", "")
    if not tun_block or ("192.168.0.0/16" in tun_block and "inet6-address" not in tun_block):
        tun_block = DEFAULT_TUN_BLOCK
    tun_block = re.sub(r'(?im)(^[ \t]*enable:\s*)(true|false)\b', r'\g<1>' + enable_str, tun_block)
    return content.rstrip() + nl + nl + tun_block.strip().replace("\r\n", "\n").replace("\n", nl) + nl


def save_subscription_urls_to_yaml(config_dir, urls):
    """Save [url1, url2, url3] into config/config.yaml using 1.Main / 2.Back / 3.Extra."""
    yaml_file = os.path.join(config_dir, "config.yaml")
    if not os.path.exists(yaml_file):
        return False
    with open(yaml_file, "r", encoding="utf-8") as f:
        content = f.read()
    norm_urls = [(urls[i].strip() if i < len(urls) and urls[i] else "") for i in range(3)]
    slots = [
        ("1.Main", "1.主要地址"),
        ("2.Back", "2.备用地址"),
        ("3.Extra", "3.额外地址"),
    ]
    for i, (slot_name, legacy_name) in enumerate(slots):
        url = norm_urls[i]
        if slot_name not in content and legacy_name in content:
            default_yaml = os.path.join(config_dir, "default.yaml")
            if os.path.exists(default_yaml):
                tun_m = re.search(r'(?m)^tun:\s*\r?\n((?:[ \t]+.*\r?\n?)*)', content)
                saved_tun = bool(tun_m and re.search(r'(?im)^[ \t]*enable:\s*true\b', tun_m.group(1)))
                with open(default_yaml, "r", encoding="utf-8") as df:
                    content = df.read()
                content = update_yaml_tun_enable(content, saved_tun)
        if not url:
            proxy_cache = os.path.join(config_dir, "proxies", f"{slot_name}.yaml")
            if os.path.exists(proxy_cache):
                try:
                    os.remove(proxy_cache)
                except Exception:
                    pass
    content = apply_subscription_slots_state(content, norm_urls[0], norm_urls[1], norm_urls[2])
    with open(yaml_file, "w", encoding="utf-8", newline="\n") as f:
        f.write(content.replace("\r\n", "\n"))
    return True


def is_valid_http_url(url, allow_local_http=True):
    if not url:
        return False
    try:
        parsed = urllib.parse.urlparse(url.strip())
        if parsed.scheme in ("http", "https") and bool(parsed.netloc):
            return True
    except Exception:
        pass
    return False


def validate_native_clash_yaml(raw_content):
    """Return (ok, error_reason) rejecting empty, HTML, plain URI lists, or Base64 blobs."""
    if not raw_content or not raw_content.strip():
        return False, "配置内容为空，无法作为原生 Clash 配置使用。\nConfiguration content is empty."
    trimmed = _strip_bom(raw_content).strip()
    if len(trimmed) < 20:
        return False, "下载内容过短（不足 20 字节），不是有效的 Clash 配置文件。\nDownloaded content is too short (< 20 bytes) to be a valid Clash YAML."
    if re.search(r'(?is)^\s*(?:<!doctype|<html\b|<head\b|<title\b|<script\b)|<html[\s>]', trimmed):
        return False, "订阅链接返回了网页拦截或错误页 (HTML)，请检查链接有效性或网络环境。\nThe subscription URL returned an HTML page instead of a Clash YAML config."
    if re.search(r'(?im)^\s*(?:vmess|vless|ss|ssr|trojan|hy2|hysteria2|tuic)://', trimmed):
        return False, "该链接返回的是明文节点列表而非完整 Clash YAML，原生模式仅支持 Clash YAML 配置文件。\nPlain node links are not supported; Original Mode requires a full Clash YAML config."
    has_sections = re.search(r'(?m)^(?:proxies|proxy-providers|proxy-groups)[ \t]*:(?:[ \t#]|$|\r)', trimmed)
    if not has_sections:
        compact = re.sub(r'\s+', '', trimmed)
        if len(compact) >= 16 and re.match(r'^[A-Za-z0-9+/=_-]+$', compact):
            return False, "该链接返回的是通用 Base64 节点订阅而非 Clash YAML 配置！请使用 Clash 转换参数或使用增强模式。\nBase64 subscription detected; Original Mode requires a full Clash YAML config."
        return False, "下载内容缺少有效的 proxies / proxy-providers / proxy-groups 段，不是有效的 Clash YAML 配置。\nMissing valid proxies, proxy-providers, or proxy-groups sections."
    return True, ""


def sanitize_native_clash_yaml(raw_content):
    """Strip conflicting top-level blocks/keys (matching CoreLifecycleEngine.SanitizeNativeClashYaml)."""
    if not raw_content:
        return ""
    conflict_keys = {
        "external-controller", "external-ui", "external-ui-url", "secret",
        "mixed-port", "port", "socks-port", "redir-port", "tproxy-port",
        "allow-lan", "tun",
    }
    clean = _strip_bom(raw_content)
    lines = clean.splitlines()
    kept = []
    skipping_block = False
    for line in lines:
        if not line.strip():
            if not skipping_block:
                kept.append("")
            continue
        trim_start = line.lstrip(" \t")
        indent = len(line) - len(trim_start)
        is_comment = trim_start.startswith("#")
        if indent == 0 and not is_comment and not trim_start.startswith("-"):
            colon_idx = trim_start.find(":")
            if colon_idx > 0:
                key = trim_start[:colon_idx].strip().lower()
                if key in conflict_keys:
                    skipping_block = True
                    continue
            skipping_block = False
            kept.append(line)
        else:
            if not skipping_block:
                kept.append(line)
    return "\n".join(kept).strip()


def extract_core_error_message(raw_output):
    if not raw_output or not raw_output.strip():
        return ""
    lines = [l.strip() for l in raw_output.splitlines() if l.strip()]
    err_lines = []
    for l in lines:
        low = l.lower()
        if "level=error" in low or "level=fatal" in low or "test failed" in low or low.startswith("fata[") or low.startswith("erro["):
            m = re.search(r'msg="((?:\\.|[^"])*)"', l)
            if m:
                err_lines.append(m.group(1).replace('\\"', '"').replace('\\\\', '\\'))
            else:
                l_clean = re.sub(r'^(?:FATA|ERRO|INFO|WARN)\[[^\]]*\]\s*', '', l)
                err_lines.append(l_clean)
    if err_lines:
        return "\n".join(err_lines[:4])
    return "\n".join(lines[-4:])


_CORE_COMPAT_LOCK = threading.Lock()
_CORE_COMPAT_CACHE = {"path": "", "mtime_ns": -1, "size": -1, "result": None}
_SECRET_CACHE_LOCK = threading.Lock()
_SECRET_CACHE = {"path": "", "mtime_ns": -1, "size": -1, "value": ""}


def is_cpu_avx2_supported():
    """Return True if /proc/cpuinfo reports avx2 flag."""
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.lower().startswith("flags") and "avx2" in line.lower().split():
                    return True
    except Exception:
        pass
    return False


def detect_core_goamd64(exe_path):
    """Streaming scan Go binary buildinfo for GOAMD64=vX or GOARCH=amd64."""
    if not exe_path or not os.path.exists(exe_path):
        return ""
    try:
        needle_goamd64 = b"GOAMD64="
        needle_goarch = b"GOARCH=amd64"
        buf_size = 1024 * 1024
        overlap = 48
        carry = b""
        saw_amd64 = False
        with open(exe_path, "rb") as f:
            while True:
                chunk = f.read(buf_size)
                data = carry + chunk
                if not data:
                    break
                is_eof = len(chunk) < buf_size
                limit = len(data) if is_eof else max(0, len(data) - overlap)
                idx = data.find(needle_goamd64, 0, limit)
                if idx >= 0:
                    k = idx + len(needle_goamd64)
                    val_bytes = bytearray()
                    while k < len(data) and len(val_bytes) < 16:
                        c = data[k]
                        if 0x21 <= c <= 0x7E:
                            val_bytes.append(c)
                            k += 1
                        else:
                            break
                    if val_bytes:
                        return val_bytes.decode("ascii", errors="ignore")
                if not saw_amd64 and data.find(needle_goarch, 0, limit) >= 0:
                    saw_amd64 = True
                if is_eof:
                    break
                carry = data[-overlap:]
        return "v1" if saw_amd64 else ""
    except Exception:
        return ""


def is_cpu_microarch_error_text(text):
    if not text or not text.strip():
        return False
    low = text.lower()
    return (
        "microarchitecture support" in low
        or "only be run on amd64 processors with v" in low
        or "requires avx2" in low
        or "illegal instruction" in low
    )


def requires_elevated_goamd64(core_goamd64):
    if not core_goamd64 or not str(core_goamd64).strip():
        return False
    return bool(re.match(r'^v([2-9]|[1-9]\d+)$', str(core_goamd64).strip(), re.IGNORECASE))


def _extract_microarch_error_detail(probe_output):
    if not probe_output or not probe_output.strip():
        return ""
    lines = [l.strip() for l in probe_output.splitlines() if l.strip()]
    for line in lines:
        if is_cpu_microarch_error_text(line):
            return line
    return lines[0] if lines else ""


def evaluate_core_compatibility(core_goamd64, has_avx2, probe_ran, probe_returncode, probe_output):
    arch = str(core_goamd64 or "").strip()
    if not requires_elevated_goamd64(arch):
        return {
            "is_compatible": True,
            "core_goamd64": arch,
            "reason_code": "compat_core",
            "detail_message": "",
        }
    if probe_ran and probe_returncode == 0:
        return {
            "is_compatible": True,
            "core_goamd64": arch,
            "reason_code": "ok",
            "detail_message": "",
        }
    if probe_ran and probe_returncode in (-4, 132):
        return {
            "is_compatible": False,
            "core_goamd64": arch,
            "reason_code": "illegal_instruction",
            "detail_message": f"ExitCode={probe_returncode} (SIGILL)",
        }
    if probe_ran and probe_returncode != 0 and is_cpu_microarch_error_text(probe_output):
        return {
            "is_compatible": False,
            "core_goamd64": arch,
            "reason_code": "unsupported_cpu_probe",
            "detail_message": _extract_microarch_error_detail(probe_output),
        }
    if has_avx2 is False and arch.lower() in ("v3", "v4"):
        return {
            "is_compatible": False,
            "core_goamd64": arch,
            "reason_code": "no_avx2_cpuinfo",
            "detail_message": "/proc/cpuinfo flags missing avx2 for GOAMD64=" + arch,
        }
    return {
        "is_compatible": True,
        "core_goamd64": arch,
        "reason_code": "probe_inconclusive",
        "detail_message": probe_output or "",
    }


def check_core_cpu_compatibility_for_path(bin_path):
    if not bin_path or not os.path.exists(bin_path):
        return {"is_compatible": True, "core_goamd64": "", "reason_code": "core_missing", "detail_message": ""}
    core_arch = detect_core_goamd64(bin_path)
    if not requires_elevated_goamd64(core_arch):
        return evaluate_core_compatibility(core_arch, None, False, 0, "")
    has_avx2 = is_cpu_avx2_supported()
    probe_ran = False
    probe_rc = 0
    probe_out = ""
    try:
        res = subprocess.run(
            [bin_path, "-v"],
            cwd=os.path.dirname(bin_path) or BASE_DIR,
            env=_clean_subprocess_env(),
            capture_output=True,
            text=True,
            timeout=2.5,
        )
        probe_ran = True
        probe_rc = res.returncode
        probe_out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    except Exception as ex:
        probe_out = str(ex)
    return evaluate_core_compatibility(core_arch, has_avx2, probe_ran, probe_rc, probe_out)


def check_core_cpu_compatibility(base_dir=BASE_DIR, force_refresh=False):
    bin_path = os.path.join(base_dir, "bin", "mihomo")
    with _CORE_COMPAT_LOCK:
        if not os.path.exists(bin_path):
            _CORE_COMPAT_CACHE.update({"path": "", "mtime_ns": -1, "size": -1, "result": None})
            return {"is_compatible": True, "core_goamd64": "", "reason_code": "core_missing", "detail_message": ""}
        try:
            st = os.stat(bin_path)
            mtime_ns, size = st.st_mtime_ns, st.st_size
        except Exception:
            mtime_ns, size = -1, -1
        if (
            not force_refresh
            and _CORE_COMPAT_CACHE["result"] is not None
            and _CORE_COMPAT_CACHE["path"] == bin_path
            and _CORE_COMPAT_CACHE["mtime_ns"] == mtime_ns
            and _CORE_COMPAT_CACHE["size"] == size
        ):
            return _CORE_COMPAT_CACHE["result"]
        res = check_core_cpu_compatibility_for_path(bin_path)
        _CORE_COMPAT_CACHE.update({"path": bin_path, "mtime_ns": mtime_ns, "size": size, "result": res})
        return res


def _cache_incompatible_compat_result(base_dir, reason_code, detail):
    bin_path = os.path.join(base_dir, "bin", "mihomo")
    with _CORE_COMPAT_LOCK:
        try:
            st = os.stat(bin_path)
            mtime_ns, size = st.st_mtime_ns, st.st_size
        except Exception:
            mtime_ns, size = -1, -1
        res = {
            "is_compatible": False,
            "core_goamd64": detect_core_goamd64(bin_path),
            "reason_code": reason_code,
            "detail_message": detail or "",
        }
        _CORE_COMPAT_CACHE.update({"path": bin_path, "mtime_ns": mtime_ns, "size": size, "result": res})
        return res


def build_core_incompatible_dialog_message(compat):
    arch = (compat or {}).get("core_goamd64") or "v3"
    return (
        f"当前设备 CPU 不支持标准版内核所需的指令集（GOAMD64={arch} / AVX2），代理核心无法运行。\n\n"
        f"请改用「兼容版」安装包：\n"
        f"dekisugi-linux-*-compatible.*（内置 GOAMD64=v1 无 AVX2 内核）\n\n"
        f"是否立即在浏览器中打开发布页下载兼容版？\n\n"
        f"Your CPU does not support the instruction set required by the Standard core (GOAMD64={arch} / AVX2), so the proxy core cannot run.\n"
        f"Please download the Compatible build (GOAMD64=v1 without AVX2).\n"
        f"Open the Releases download page now?"
    )


def build_core_incompatible_error_message(compat):
    arch = (compat or {}).get("core_goamd64") or "v3"
    return (
        f"当前设备 CPU 不支持标准版内核所需的指令集（GOAMD64={arch} / AVX2），代理核心无法运行。\n"
        f"请前往发布页下载兼容版（GOAMD64=v1 无 AVX2 内核）。\n\n"
        f"Your CPU does not support the instruction set required by the Standard core (GOAMD64={arch} / AVX2).\n"
        f"Please download the Compatible build (GOAMD64=v1) from GitHub Releases."
    )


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


def test_yaml_config_with_core(base_dir, yaml_path, timeout_sec=12):
    """Run `./bin/mihomo -d ./config -f <yaml_path> -t` and return (ok, error_summary)."""
    try:
        if not yaml_path or not os.path.exists(yaml_path):
            return False, "配置文件不存在。\nConfiguration file not found."
        if os.path.getsize(yaml_path) < 20:
            return False, "配置文件内容过短（不足 20 字节）。\nConfiguration file is too short (< 20 bytes)."
        bin_path = os.path.join(base_dir, "bin", "mihomo")
        cfg_dir = os.path.join(base_dir, "config")
        if not os.path.exists(bin_path):
            return False, "未找到 mihomo 内核可执行文件。\nmihomo binary not found."
        compat = check_core_cpu_compatibility(base_dir, force_refresh=False)
        if not compat.get("is_compatible", True):
            log_app_error("test_yaml_config_with_core.CpuCompat", f"Reason={compat.get('reason_code')} Arch={compat.get('core_goamd64')} Detail={compat.get('detail_message')}")
            return False, build_core_incompatible_error_message(compat)
        res = subprocess.run(
            [bin_path, "-d", cfg_dir, "-f", yaml_path, "-t"],
            cwd=base_dir,
            env=_clean_subprocess_env(),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        if res.returncode == 0:
            return True, ""
        combined = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
        if res.returncode in (-4, 132) or is_cpu_microarch_error_text(combined):
            refreshed = check_core_cpu_compatibility(base_dir, force_refresh=True)
            if refreshed.get("is_compatible", True):
                refreshed = _cache_incompatible_compat_result(
                    base_dir,
                    "illegal_instruction" if res.returncode in (-4, 132) else "unsupported_cpu_probe",
                    combined or f"ExitCode={res.returncode}",
                )
            return False, build_core_incompatible_error_message(refreshed)
        summary = extract_core_error_message(combined)
        if not summary:
            summary = f"mihomo -t 校验失败（退出码 {res.returncode}）。\nmihomo -t validation failed (exit code {res.returncode})."
        return False, summary
    except subprocess.TimeoutExpired as e:
        log_app_error("test_yaml_config_with_core", e)
        return False, "mihomo -t 校验超时。\nmihomo -t validation timed out."
    except Exception as e:
        log_app_error("test_yaml_config_with_core", e)
        return False, str(e)


def _strip_inline_yaml_comment(s):
    if not s:
        return ""
    if s[0] == "#":
        return ""
    for i in range(1, len(s)):
        if s[i] == "#" and s[i - 1] in (" ", "\t"):
            return s[:i].rstrip()
    return s.strip()


def _parse_yaml_scalar(raw_val):
    if not raw_val:
        return ""
    s = raw_val.strip()
    if not s or s[0] == "#":
        return ""
    if s[0] == '"':
        out = []
        i = 1
        closed = False
        while i < len(s):
            c = s[i]
            if c == "\\" and i + 1 < len(s):
                nxt = s[i + 1]
                out.append({"n": "\n", "r": "\r", "t": "\t"}.get(nxt, nxt))
                i += 2
            elif c == '"':
                closed = True
                break
            else:
                out.append(c)
                i += 1
        return "".join(out) if closed else _strip_inline_yaml_comment(s[1:])
    if s[0] == "'":
        out = []
        i = 1
        closed = False
        while i < len(s):
            c = s[i]
            if c == "'" and i + 1 < len(s) and s[i + 1] == "'":
                out.append("'")
                i += 2
            elif c == "'":
                closed = True
                break
            else:
                out.append(c)
                i += 1
        return "".join(out) if closed else _strip_inline_yaml_comment(s[1:])
    return _strip_inline_yaml_comment(s)


def _format_yaml_double_quoted(val):
    escaped = (
        str(val or "")
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _try_get_top_level_scalar_raw(raw, key_name):
    if not raw or not key_name:
        return None
    pat = re.compile(r'(?m)^' + re.escape(key_name) + r'[ \t]*:(.*)$')
    m = pat.search(raw)
    return m.group(1) if m else None


def _update_yaml_top_level_scalar(yaml_content, key_name, formatted_val):
    content = yaml_content or ""
    nl = "\r\n" if "\r\n" in content else "\n"
    pat = re.compile(r'(?m)^' + re.escape(key_name) + r'[ \t]*:[^\r\n]*')
    new_line = f"{key_name}: {formatted_val}"
    if pat.search(content):
        return pat.sub(lambda _m: new_line, content, count=1)
    clean = content.lstrip("\r\n")
    return new_line + nl + clean


def extract_secret_from_yaml(raw):
    raw_val = _try_get_top_level_scalar_raw(raw, "secret")
    return _parse_yaml_scalar(raw_val) if raw_val is not None else ""


def update_yaml_secret(yaml_content, secret):
    return _update_yaml_top_level_scalar(yaml_content, "secret", _format_yaml_double_quoted(secret))


def extract_external_controller_from_yaml(raw):
    raw_val = _try_get_top_level_scalar_raw(raw, "external-controller")
    return _parse_yaml_scalar(raw_val) if raw_val is not None else ""


def update_yaml_external_controller(yaml_content, controller):
    trimmed = str(controller or "").strip()
    if not trimmed:
        return yaml_content
    safe_unquoted = bool(re.match(r'^[A-Za-z0-9._-]+:\d+$', trimmed))
    formatted = trimmed if safe_unquoted else _format_yaml_double_quoted(trimmed)
    return _update_yaml_top_level_scalar(yaml_content, "external-controller", formatted)


def get_active_yaml_path(base_dir=BASE_DIR):
    cfg_dir = os.path.join(base_dir, "config")
    sp = os.path.join(cfg_dir, "settings.json")
    mode = "enhanced"
    if os.path.exists(sp):
        try:
            with open(sp, "r", encoding="utf-8") as f:
                mode = json.load(f).get("RunMode", "enhanced")
        except Exception:
            pass
    return os.path.join(cfg_dir, "original.yaml" if mode == "native" else "config.yaml")


def get_configured_secret(base_dir=BASE_DIR):
    try:
        active_cfg = get_active_yaml_path(base_dir)
        if not os.path.exists(active_cfg):
            with _SECRET_CACHE_LOCK:
                _SECRET_CACHE.update({"path": "", "mtime_ns": -1, "size": -1, "value": ""})
            return ""
        st = os.stat(active_cfg)
        with _SECRET_CACHE_LOCK:
            if (
                _SECRET_CACHE["path"] == active_cfg
                and _SECRET_CACHE["mtime_ns"] == st.st_mtime_ns
                and _SECRET_CACHE["size"] == st.st_size
            ):
                return _SECRET_CACHE["value"]
        with open(active_cfg, "r", encoding="utf-8") as f:
            raw = f.read()
        parsed = extract_secret_from_yaml(raw)
        with _SECRET_CACHE_LOCK:
            _SECRET_CACHE.update({"path": active_cfg, "mtime_ns": st.st_mtime_ns, "size": st.st_size, "value": parsed})
        return parsed
    except Exception:
        return ""


def get_configured_proxy_port(base_dir=BASE_DIR):
    try:
        active_cfg = get_active_yaml_path(base_dir)
        if os.path.exists(active_cfg):
            with open(active_cfg, "r", encoding="utf-8") as f:
                raw = f.read()
            m = re.search(r'(?m)^\s*(?:mixed-port|port)\s*:\s*(\d+)', raw)
            if m:
                return int(m.group(1))
    except Exception:
        pass
    return 7890


def get_configured_controller_port(base_dir=BASE_DIR):
    try:
        active_cfg = get_active_yaml_path(base_dir)
        if os.path.exists(active_cfg):
            with open(active_cfg, "r", encoding="utf-8") as f:
                raw = f.read()
            val = extract_external_controller_from_yaml(raw)
            if val:
                pm = re.search(r'(\d+)$', val)
                if pm:
                    return int(pm.group(1))
    except Exception:
        pass
    return 9090


def get_active_webui_url(base_dir=BASE_DIR):
    port = get_configured_controller_port(base_dir)
    secret = get_configured_secret(base_dir)
    if not secret:
        return f"http://127.0.0.1:{port}/ui"
    return f"http://127.0.0.1:{port}/ui/#/setup?http=true&hostname=127.0.0.1&port={port}&secret={urllib.parse.quote(secret, safe='')}"


def _is_loopback_url(url):
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


def _controller_urlopen(url, method="GET", data=None, timeout=3.0, secret=None, base_dir=BASE_DIR):
    """Send controller HTTP request bypassing system proxy and injecting Bearer secret ONLY for loopback URLs."""
    req = urllib.request.Request(url, method=method)
    eff_secret = secret if secret is not None else (get_configured_secret(base_dir) if _is_loopback_url(url) else "")
    if eff_secret and _is_loopback_url(url):
        req.add_header("Authorization", f"Bearer {eff_secret}")
    body = None
    if data is not None:
        req.add_header("Content-Type", "application/json")
        body = json.dumps(data).encode("utf-8")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return opener.open(req, data=body, timeout=timeout)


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


def _http_request_with_fallback(url, use_proxy_first=False, proxy_port=7890, headers=None, timeout=12):
    """Fetch bytes using strict default TLS cert verification with local proxy / direct fallback."""
    hdrs = dict(headers or {})
    if "User-Agent" not in hdrs:
        hdrs["User-Agent"] = "FlClash/v1.0.0 clash-verge clash-meta/alpha"
    proxy_url = f"http://127.0.0.1:{proxy_port}"
    strategies = (
        [{"http": proxy_url, "https": proxy_url}, {}]
        if use_proxy_first
        else [{}, {"http": proxy_url, "https": proxy_url}]
    )
    last_ex = None
    ctx = ssl.create_default_context()
    for proxies in strategies:
        try:
            handler = urllib.request.ProxyHandler(proxies)
            https_handler = urllib.request.HTTPSHandler(context=ctx)
            opener = urllib.request.build_opener(handler, https_handler)
            req = urllib.request.Request(url, headers=hdrs)
            with opener.open(req, timeout=timeout) as resp:
                data = resp.read()
                if data is not None and len(data) > 0:
                    return data
        except Exception as ex:
            last_ex = ex
    if last_ex is not None:
        raise last_ex
    raise RuntimeError("Empty response")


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
        log_file = open(os.path.join(LOG_DIR, "core_start.log"), "a")
        subprocess.Popen(cmd, stdout=log_file, stderr=log_file, preexec_fn=os.setpgrp)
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


def load_settings_global():
    settings_file = os.path.join(CONFIG_DIR, "settings.json")
    default_s = {
        "RunMode": "enhanced",
        "urls": ["", "", ""],
        "NativeUrl": "",
        "TunMode": False,
        "GameModeRegistered": False,
        "DesktopShortcutCreated": False,
        "OriginalUi": "mixed-port: 7890\nredir-port: 7891\ntproxy-port: 1536\nexternal-controller: 127.0.0.1:9090\nexternal-ui-url: \"https://github.com/Zephyruso/zashboard/releases/latest/download/dist.zip\"\nexternal-ui: \"./Web/Zash/\"\nsecret: \"\"\nallow-lan: true",
        "OriginalTun": DEFAULT_TUN_BLOCK,
    }
    if not os.path.exists(settings_file):
        return default_s
    try:
        with open(settings_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        default_s.update(data)
    except Exception:
        pass
    return default_s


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
        with open(target_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content.replace("\r\n", "\n"))
        return True
    except Exception as e:
        log_app_error("download_and_wash_config", e)
        print(f"[dekisugi] 拉取或清洗配置失败: {format_http_error(e)}")
        return False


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


def _query_live_tun_state(ctrl_port, timeout=0.3):
    try:
        with _controller_urlopen(f"http://127.0.0.1:{ctrl_port}/configs", method="GET", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")
            tun = data.get("tun")
            if isinstance(tun, dict) and "enable" in tun:
                return bool(tun["enable"])
    except Exception:
        pass
    return None


def _is_tun_enabled_in_active_yaml(base_dir=BASE_DIR):
    try:
        p = get_active_yaml_path(base_dir)
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                raw = f.read()
            m = re.search(r'(?m)^tun:\s*\r?\n((?:[ \t]+.*\r?\n?)*)', raw)
            if m:
                em = re.search(r'(?im)^[ \t]*enable:\s*(true|false)\b', m.group(1))
                if em:
                    return em.group(1).lower() == "true"
    except Exception:
        pass
    return False


def _ctrl_api_simple(method, path, ctrl_port, data=None, timeout=0.5):
    try:
        with _controller_urlopen(f"http://127.0.0.1:{ctrl_port}{path}", method=method, data=data, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


INTENTIONAL_STOP_STAMP = os.path.join(CONFIG_DIR, ".last_intentional_stop")


def _mark_intentional_stop():
    """Record a cross-process timestamp when any Dekisugi component intentionally stops/restarts core."""
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = INTENTIONAL_STOP_STAMP + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(f"{time.time():.6f}\n")
        os.replace(tmp, INTENTIONAL_STOP_STAMP)
    except Exception:
        pass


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


def graceful_stop_core(skip_delayed_dns_flush=False, stop_systemd_service=True):
    """Graceful shutdown: PATCH tun=false + DELETE /connections -> wait TUN release -> stop/SIGTERM/SIGKILL -> clear proxy -> 2-stage DNS flush."""
    _mark_intentional_stop()
    had_running = _is_core_process_alive()
    was_tun = False
    try:
        if had_running:
            cport = get_configured_controller_port()
            live_tun = _query_live_tun_state(cport, timeout=0.3)
            was_tun = live_tun if live_tun is not None else _is_tun_enabled_in_active_yaml()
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

        # Terminate any remaining mihomo processes cleanly (SIGTERM -> wait 800ms -> SIGKILL)
        pids = _list_mihomo_pids()
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except Exception:
                pass
        if pids:
            deadline = time.monotonic() + 0.8
            while time.monotonic() < deadline and _list_mihomo_pids():
                time.sleep(0.05)
            for pid in _list_mihomo_pids():
                try:
                    os.kill(pid, signal.SIGKILL)
                except Exception:
                    pass

        clear_system_proxy_completely()
        _flush_linux_dns_caches()

        if had_running and not skip_delayed_dns_flush:
            if was_tun:
                time.sleep(0.25)
                _flush_linux_dns_caches()
            def _delayed_flush():
                time.sleep(0.8 if was_tun else 0.4)
                if not _is_core_process_alive():
                    _flush_linux_dns_caches()
            threading.Thread(target=_delayed_flush, daemon=True).start()
    except Exception as e:
        log_app_error("graceful_stop_core", e)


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


def show_password_required_dialog(parent, feature_zh, feature_en):
    """Show bilingual password setup guidance and optionally open Konsole to run passwd."""
    in_gm = is_game_mode_active()
    konsole_bin = None if in_gm else shutil.which("konsole")
    msg = build_password_required_message(feature_zh, feature_en, can_open_konsole=bool(konsole_bin))
    if konsole_bin:
        choice = CenterMsgBox.show_ok_cancel(
            parent,
            msg,
            title="需要设置系统密码 / Password Required",
            icon="warning",
        )
        if choice == "ok":
            try:
                subprocess.Popen(
                    [
                        konsole_bin,
                        "-e",
                        "bash",
                        "-c",
                        'echo "=== 设置系统登录密码 / Set Linux User Password (passwd) ==="; '
                        "passwd; echo ''; read -p '按回车关闭 / Press Enter to close...'",
                    ],
                    env=_clean_subprocess_env(),
                    start_new_session=True,
                )
            except Exception as e:
                log_app_error("show_password_required_dialog", e)
    else:
        CenterMsgBox.show_warning(
            parent,
            msg,
            title="需要设置系统密码 / Password Required",
        )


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
    script_path = os.path.join(base_dir, os.path.basename(__file__))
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


def stop_daemon_global():
    print("[dekisugi] 准备优雅停止核心引擎...")
    # Called by `dekisugi.py --stop` (also systemd ExecStop): avoid recursive systemctl stop
    graceful_stop_core(skip_delayed_dns_flush=False, stop_systemd_service=False)
    print("[dekisugi] 引擎已完全停止，系统网络已彻底还原直连！")

def start_daemon_global(foreground=False):
    print("[dekisugi] 准备拉起核心引擎...")
    ensure_mihomo_executable(BASE_DIR)
    settings = load_settings_global()
    mode = settings.get("RunMode", "enhanced")
    config_file = "original.yaml" if mode == "native" else "config.yaml"

    bin_path = os.path.join(BASE_DIR, "bin", "mihomo")
    config_path = os.path.join(CONFIG_DIR, config_file)
    if os.path.exists(bin_path) and os.path.exists(config_path):
        print(f"[dekisugi] 正在校验配置文件: {config_file}...")
        ok_cfg, error_msg = test_yaml_config_with_core(BASE_DIR, config_path, timeout_sec=12)
        if not ok_cfg:
            print(f"[dekisugi] 配置文件校验失败: {error_msg}", file=sys.stderr)
            log_app_error("start_daemon_global", error_msg)
            raise RuntimeError(error_msg)

    _clear_intentional_stop()
    if foreground:
        print(f"[dekisugi] 引擎正在交接给 Mihomo 内核前台运行 (模式: {mode}, 配置: {config_file})！", flush=True)
        run_embedded_script(START_SH, config_file, detach=False, exec_replace=True)
        return 0
    rc = run_embedded_script(START_SH, config_file, detach=True)
    print(f"[dekisugi] 引擎启动命令已下发 (模式: {mode}, 配置: {config_file}, 前台: {foreground})！")
    return rc
SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")

def _run_headless_cli(argv):
    """Execute non-GUI subcommands (--start-foreground, --start, --stop, --update, --pull-native) without importing GTK3/Cairo."""
    cleanup_leftover_update_artifacts()
    parser = argparse.ArgumentParser(description="dekisugi")
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--start-foreground", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--pull-native", action="store_true")
    args, _ = parser.parse_known_args(argv)

    if args.update:
        settings = load_settings_global()
        url = settings.get("urls", [""])[0]
        sys.exit(0 if (url and download_and_wash_config(url, "config.yaml")) else 1)
    elif args.pull_native:
        settings = load_settings_global()
        url = settings.get("NativeUrl", "")
        sys.exit(0 if (url and download_and_wash_config(url, "original.yaml")) else 1)
    elif args.stop:
        stop_daemon_global()
        sys.exit(0)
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

_HEADLESS_CLI_FLAGS = {"--start", "--start-foreground", "--stop", "--update", "--pull-native"}
if __name__ == "__main__":
    _argv = sys.argv[1:]
    if not any(f in _argv for f in ("-h", "--help")) and any(f in _HEADLESS_CLI_FLAGS for f in _argv):
        _run_headless_cli(_argv)

import cairo
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GLib, Pango, PangoCairo, Gio, GdkPixbuf

try:
    gi.require_version('GtkSource', '3.0')
    from gi.repository import GtkSource
    HAS_GTKSOURCE = True
except (ValueError, ImportError):
    HAS_GTKSOURCE = False

HAS_APPINDICATOR = False
appindicator = None
for _ind_ns in ("AppIndicator3", "AyatanaAppIndicator3"):
    try:
        gi.require_version(_ind_ns, "0.1")
        if _ind_ns == "AppIndicator3":
            from gi.repository import AppIndicator3 as appindicator
        else:
            from gi.repository import AyatanaAppIndicator3 as appindicator
        HAS_APPINDICATOR = True
        break
    except (ValueError, ImportError):
        continue

# ============================================================
#  全局 CSS 样式 (1:1 还原 Windows Dekisugiwin Morandi Retro 调色体系)
# ============================================================
CSS = """
*:focus { outline-width: 0px; outline-style: none; outline-color: transparent; }
window.dekisugi-desktop-win.csd {
    background-color: #ECEAE4;
    background-image: none;
    border-radius: 0px 0px 8px 8px;
}
window.dekisugi-desktop-win.csd > decoration {
    background-color: #ECEAE4;
    background-image: none;
    border-radius: 8px;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.22), 0 0 0 1px rgba(32, 28, 48, 0.16);
    transition: none;
}
window.dekisugi-desktop-win.csd:backdrop > decoration {
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.11), 0 0 0 1px rgba(32, 28, 48, 0.11);
    transition: none;
}
window.dekisugi-desktop-win .game-mode-wrapper,
window.dekisugi-desktop-win scrolledwindow,
window.dekisugi-desktop-win viewport {
    background-color: transparent;
}
window.dekisugi-desktop-win .nav-rail-box {
    border-radius: 0px 0px 0px 8px;
}
headerbar.dekisugi-titlebar,
headerbar.dekisugi-titlebar:backdrop {
    background-color: #ECEAE4;
    background-image: none;
    color: #22272D;
    border: none;
    border-bottom: none;
    border-bottom-width: 0px;
    border-bottom-color: transparent;
    border-radius: 8px 8px 0px 0px;
    box-shadow: none;
    min-height: 30px;
    padding: 0px 0px 0px 10px;
    margin: 0px;
}
headerbar.dekisugi-titlebar .dekisugi-titlebar-label {
    font-size: 12px;
    font-weight: 500;
    color: #22272D;
}
headerbar.dekisugi-titlebar:backdrop .dekisugi-titlebar-label {
    color: #636A72;
}
headerbar.dekisugi-titlebar button.win-ctrl-btn {
    min-width: 38px;
    min-height: 30px;
    padding: 0px;
    margin: 0px;
    border: none;
    border-radius: 0px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    transition: background-color 100ms ease;
}
headerbar.dekisugi-titlebar button.win-ctrl-btn:hover {
    background-color: #DFDDD5;
}
headerbar.dekisugi-titlebar button.win-ctrl-btn:active {
    background-color: #D5D2C8;
}
headerbar.dekisugi-titlebar button.win-ctrl-close {
    border-radius: 0px 8px 0px 0px;
}
headerbar.dekisugi-titlebar button.win-ctrl-close:hover {
    background-color: #923D4D;
}
headerbar.dekisugi-titlebar button.win-ctrl-close:active {
    background-color: #7D3241;
}
window.dekisugi-desktop-win.maximized,
window.dekisugi-desktop-win.maximized > decoration,
window.dekisugi-desktop-win.maximized .nav-rail-box,
window.dekisugi-desktop-win.maximized headerbar.dekisugi-titlebar,
window.dekisugi-desktop-win.maximized headerbar.dekisugi-titlebar button.win-ctrl-close {
    border-radius: 0px;
}
headerbar, headerbar:backdrop,
headerbar.titlebar, headerbar.titlebar:backdrop,
.titlebar, .titlebar:backdrop {
    background-color: #ECEAE4;
    background-image: none;
    color: #2D3339;
    border: none;
    border-bottom: none;
    border-bottom-width: 0px;
    border-bottom-color: transparent;
    box-shadow: none;
    min-height: 30px;
    padding: 0px 4px;
}
window.csd > decoration {
    background-color: #ECEAE4;
    background-image: none;
    border-radius: 8px;
    color: #2D3339;
}
headerbar button.titlebutton, .titlebar button.titlebutton {
    border-radius: 6px;
    border: none;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    transition: all 120ms ease;
}
headerbar button.titlebutton.close:hover, .titlebar button.titlebutton.close:hover {
    background-color: #923D4D;
    color: #FFFFFF;
}
headerbar button.titlebutton.close:hover image, .titlebar button.titlebutton.close:hover image {
    color: #FFFFFF;
}
headerbar label, headerbar label.title {
    color: #22272D;
}
headerbar label.title {
    font-size: 12px;
    font-weight: 500;
}

/* === 全局 (莫兰迪复古暖奶灰 Oatmeal Cream，防御 SteamOS Breeze-Dark 覆盖) === */
window, dialog, .dialog-vbox, .game-mode-wrapper {
    background-color: #ECEAE4;
    background-image: none;
}
* {
    font-family: "Noto Sans", "Noto Sans CJK SC", "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 12px;
    color: #22272D;
    text-shadow: none;
    -gtk-icon-shadow: none;
    -gtk-icon-effect: none;
}
button, button:hover, button:active, button:focus, button:checked, button:backdrop, button:disabled,
image, button image, button:hover image, button:active image, button:focus image, button:checked image, button:backdrop image, button:disabled image {
    -gtk-icon-shadow: none;
    -gtk-icon-effect: none;
}
/* 防止暗黑主题污染弹窗和 Popover */
popover, popover > *, messagedialog, messagedialog > * {
    background-color: #FAF8F5;
    color: #22272D;
}

/* === 全局 Tooltip 悬浮气泡 (防暗黑主题污染，对标 dekisugiwin 浅灰陶土规范) === */
tooltip,
tooltip.background,
tooltip.csd,
tooltip window,
window.background.tooltip,
.tooltip {
    background-color: #FAF8F5;
    background-image: none;
    color: #22272D;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
    padding: 6px 10px;
}
tooltip.csd > decoration {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
}
tooltip * {
    background-color: transparent;
    color: #22272D;
}
tooltip label {
    background-color: transparent;
    color: #22272D;
    font-size: 11px;
    padding: 2px 4px;
}

/* 强制开关保持复古风格 (圆角胶囊开关: 开启复古浆果红 #923D4D, 关闭柔和燕麦米灰 #D2CEC2) */
switch, switch:focus, switch slider, switch:focus slider {
    outline: none;
    outline-width: 0px;
    outline-style: none;
    outline-color: transparent;
    -gtk-outline-radius: 0px;
}
switch {
    background-color: #D2CEC2;
    border-radius: 12px;
    min-width: 38px;
    min-height: 20px;
    border: 1px solid #CEC9BD;
    font-size: 0;
    color: transparent;
    -gtk-icon-source: none;
    transition: all 150ms ease;
}
switch:checked {
    background-color: #923D4D;
    border-color: #7D3241;
}
switch image {
    -gtk-icon-source: none;
    color: transparent;
}
switch slider {
    background-color: #FFFFFF;
    border-radius: 10px;
    min-width: 16px;
    min-height: 16px;
    margin: 1px;
    border: 1px solid #D2CEC2;
    box-shadow: 0 1px 2px rgba(0,0,0,0.15);
    font-size: 0;
    color: transparent;
    -gtk-icon-source: none;
    transition: all 150ms ease;
}
switch slider:active {
    background-color: #FAF8F5;
}

button label {
    margin-bottom: 0px;
}

/* === Logitech K380 Style Chiclet Button: Primary (莫兰迪板岩深灰蓝 Muted Slate Navy - 实体像素硬阴影) === */
button.btn-primary {
    background-image: none;
    background-color: #465463;
    border: 1px solid #201C30;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-primary label {
    color: #FFFFFF;
    font-size: 12px;
    font-weight: bold;
}
button.btn-primary image {
    color: #FFFFFF;
}
button.btn-primary:hover {
    background-image: none;
    background-color: #3A4755;
    border-color: #201C30;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-primary:hover label, button.btn-primary:hover image {
    color: #FFFFFF;
}
button.btn-primary:active {
    background-image: none;
    background-color: #3A4755;
    border-color: #201C30;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
    padding: 2px 12px;
}
button.btn-primary:active label, button.btn-primary:active image {
    color: #FFFFFF;
}

/* === CrispyButton Danger (莫兰迪复古浆果酒红 Vintage Berry Burgundy - 实体像素硬阴影) === */
button.btn-danger {
    background-image: none;
    background-color: #923D4D;
    border: 1px solid #201C30;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-danger label {
    color: #FFFFFF;
    font-size: 12px;
    font-weight: bold;
}
button.btn-danger image {
    color: #FFFFFF;
}
button.btn-danger:hover {
    background-image: none;
    background-color: #7D3241;
    border-color: #201C30;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-danger:hover label, button.btn-danger:hover image {
    color: #FFFFFF;
}
button.btn-danger:active {
    background-image: none;
    background-color: #7D3241;
    border-color: #201C30;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
    padding: 2px 12px;
}
button.btn-danger:active label, button.btn-danger:active image {
    color: #FFFFFF;
}

/* === CrispyButton Outline (空心暖底边框 - 实体像素硬阴影) === */
button.btn-outline {
    background-image: none;
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
    -gtk-icon-shadow: none;
}
button.btn-outline label {
    color: #465463;
    font-size: 12px;
    font-weight: bold;
}
button.btn-outline image {
    color: #465463;
}
button.btn-outline:hover { 
    background-image: none;
    background-color: #E3E0D6;
    border-color: #B2ADA0;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-outline:hover label, button.btn-outline:hover image {
    color: #3A4755;
}
button.btn-outline:active {
    background-image: none;
    background-color: #E3E0D6;
    border: 1px solid #C8C4B8;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
    padding: 2px 12px;
}
button.btn-outline:active label, button.btn-outline:active image {
    color: #2C3640;
}

/* === CrispyButton Outline Dark === */
button.btn-outline-dark {
    background-image: none;
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
    -gtk-icon-shadow: none;
}
button.btn-outline-dark label, button.btn-outline-dark image {
    color: #2D3339;
    font-size: 12px;
    font-weight: bold;
}
button.btn-outline-dark:hover { 
    background-image: none;
    background-color: #E3E0D6;
    border-color: #B2ADA0;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-outline-dark:hover label, button.btn-outline-dark:hover image {
    color: #1E2328;
}
button.btn-outline-dark:active {
    background-image: none;
    background-color: #E3E0D6;
    border: 1px solid #C8C4B8;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
    padding: 2px 12px;
}
button.btn-outline-dark:active label, button.btn-outline-dark:active image {
    color: #161A1D;
}

/* === CrispyButton Warning (莫兰迪暖焦糖琥珀 Warm Caramel Amber - 实体像素硬阴影) === */
button.btn-warning {
    background-image: none;
    background-color: #B87B3B;
    border: 1px solid #201C30;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-warning label {
    color: #FFFFFF;
    font-size: 12px;
    font-weight: bold;
}
button.btn-warning image {
    color: #FFFFFF;
}
button.btn-warning:hover {
    background-image: none;
    background-color: #9F682F;
    border-color: #201C30;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-warning:hover label, button.btn-warning:hover image {
    color: #FFFFFF;
}
button.btn-warning:active {
    background-image: none;
    background-color: #9F682F;
    border: 1px solid #201C30;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
button.btn-warning:active label, button.btn-warning:active image {
    color: #FFFFFF;
}

/* === CrispyButton Success (莫兰迪鼠尾草复古绿 Sage Olive Green - 实体像素硬阴影) === */
button.btn-success {
    background-image: none;
    background-color: #527B5C;
    border: 1px solid #201C30;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-success label {
    color: #FFFFFF;
    font-size: 12px;
    font-weight: bold;
}
button.btn-success image {
    color: #FFFFFF;
}
button.btn-success:hover {
    background-image: none;
    background-color: #44694D;
    border-color: #201C30;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-success:hover label, button.btn-success:hover image {
    color: #FFFFFF;
}
button.btn-success:active {
    background-image: none;
    background-color: #44694D;
    border: 1px solid #201C30;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
button.btn-success:active label, button.btn-success:active image {
    color: #FFFFFF;
}

/* === CrispyButton Outline Primary (检查更新: 板岩深灰蓝细边框暖白底 - 实体像素硬阴影) === */
button.btn-outline-primary {
    background-image: none;
    background-color: #FAF8F5;
    border: 1px solid #465463;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-outline-primary label {
    color: #465463;
    font-size: 12px;
    font-weight: bold;
}
button.btn-outline-primary image {
    color: #465463;
}
button.btn-outline-primary:hover {
    background-image: none;
    background-color: #E3E0D6;
    border-color: #3A4755;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-outline-primary:hover label, button.btn-outline-primary:hover image {
    color: #3A4755;
}
button.btn-outline-primary:active {
    background-image: none;
    background-color: #E3E0D6;
    border: 1px solid #3A4755;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
button.btn-outline-primary:active label, button.btn-outline-primary:active image {
    color: #2C3640;
}

/* === Mode Segmented Switcher (Morandi Retro 纯色浆果红胶囊选择器，与节点页出站模式滑块同色同高) === */
.segmented-box {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 7px;
    padding: 2px;
}
.segmented-btn {
    border-radius: 6px;
    border: none;
    background-image: none;
    box-shadow: none;
    padding: 1px 10px;
    min-width: 62px;
    min-height: 22px;
    transition: all 120ms ease;
}
.segmented-btn:focus {
    outline: none;
    box-shadow: none;
}
.segmented-btn-active, .segmented-btn-active:hover {
    background-image: none;
    background-color: #923D4D;
    box-shadow: 0 1px 2px rgba(146, 61, 77, 0.25);
}
.segmented-btn-active .seg-zh {
    color: #FFFFFF;
    font-weight: bold;
    font-size: 10px;
}
.segmented-btn-active .seg-en {
    color: #FDE8EC;
    font-size: 8px;
}
.segmented-btn-inactive {
    background-color: transparent;
}
.segmented-btn-inactive .seg-zh {
    color: #22272D;
    font-weight: 600;
    font-size: 10px;
}
.segmented-btn-inactive .seg-en {
    color: #636A72;
    font-size: 8px;
}
.segmented-btn-inactive:hover {
    background-color: rgba(232, 228, 219, 0.85);
}

/* === Top Bar Switch Labels & Divider === */
.topbar-switch-lbl-zh {
    font-size: 11px;
    font-weight: 600;
    color: #22272D;
}
.topbar-switch-lbl-en {
    font-size: 9px;
    color: #636A72;
}
separator.topbar-divider {
    background-color: #D8D4C8;
    min-width: 1px;
    min-height: 24px;
    margin: 0px 4px;
}

/* === Button 2-Line Labels === */
.btn-lbl-zh,
button.btn-primary label.btn-lbl-zh,
button.btn-danger label.btn-lbl-zh,
button.btn-warning label.btn-lbl-zh,
button.btn-success label.btn-lbl-zh,
button.btn-outline label.btn-lbl-zh,
button.btn-outline-dark label.btn-lbl-zh,
button.btn-outline-primary label.btn-lbl-zh,
button.msgbox-btn label.btn-lbl-zh {
    font-weight: bold;
    font-size: 12px;
}
.btn-lbl-en,
button.btn-primary label.btn-lbl-en,
button.btn-danger label.btn-lbl-en,
button.btn-warning label.btn-lbl-en,
button.btn-success label.btn-lbl-en,
button.btn-outline label.btn-lbl-en,
button.btn-outline-dark label.btn-lbl-en,
button.btn-outline-primary label.btn-lbl-en,
button.msgbox-btn label.btn-lbl-en {
    font-weight: normal;
    font-size: 9px;
    opacity: 0.90;
}

/* === Card Titles === */
.card-title-zh {
    font-weight: 600;
    font-size: 12px;
    color: #22272D;
}
.card-title-en {
    font-size: 9px;
    color: #636A72;
    font-weight: normal;
    margin-left: 8px;
}

/* === Solid Milk Warm White Card Box (#FAF8F5) === */
.card-frame-box {
    border: 1px solid #D8D4C8;
    border-radius: 12px;
    background-color: #FAF8F5;
    background-image: none;
    box-shadow: 0 1px 3px rgba(0,0,0,0.03);
}

.card-header-badge {
    font-weight: 600;
    font-size: 12px;
    color: #22272D;
    background: linear-gradient(to bottom, #ECEAE4 50%, #FAF8F5 50%);
    padding: 0 5px;
}

.card-status-label {
    background-color: transparent;
    padding: 0px 4px;
}

/* === GroupBox 外框 (RoundedPanel) === */
.group-frame {
    background-color: transparent;
    padding: 0px;
    margin: 2px;
}
.group-frame > border {
    border: 1px solid #D8D4C8;
    border-radius: 12px;
    background-color: #FAF8F5;
    background-image: none;
    box-shadow: 0 1px 3px rgba(0,0,0,0.03);
}
.group-frame > label {
    font-weight: normal;
    padding: 0 4px;
}
.group-frame > label,
.group-title {
    font-weight: 600;
    font-size: 12px;
    color: #22272D;
    background-color: transparent;
    padding: 0 5px;
}

/* === 子 GroupBox === */
.sub-group-frame {
    background-color: transparent;
    padding: 6px;
}
.sub-group-frame > border {
    border: 1px solid #D8D4C8;
    border-radius: 4px;
    background-color: #FAF8F5;
    background-image: none;
}
.sub-group-frame > label {
    font-weight: normal;
    font-size: 12px;
    color: #22272D;
    background-color: transparent;
    padding: 0 4px;
}

/* === Pill Box === */
box.pill-box button {
    min-height: 24px;
    padding: 2px 12px;
    border-radius: 4px;
    background-image: none;
    border: 1px solid #D8D4C8;
    border-bottom: 3px solid #CEC9BD;
    border-right: 3px solid #CEC9BD;
    transition: background 150ms ease;
    margin-bottom: 2px;
    margin-right: 2px;
}
box.pill-box button:checked {
    background-color: #923D4D;
    color: white;
    border: 1px solid #7D3241;
    border-bottom: 1px solid #7D3241;
    border-right: 1px solid #7D3241;
    border-top: 3px solid #682935;
    border-left: 3px solid #682935;
    margin-bottom: 0px;
    margin-right: 0px;
    margin-top: 2px;
    margin-left: 2px;
}
box.pill-box button:checked label {
    color: white;
    font-weight: bold;
    text-shadow: none;
}

/* === Purple Switch (TUN / Portal / Autostart) === */
switch.purple-switch:checked {
    background-color: #923D4D;
    border-color: #7D3241;
}
.btn-label-en {
    font-size: 10px;
    opacity: 0.55;
}
switch.purple-switch-dual {
    background-color: #923D4D;
    border-color: #7D3241;
}
switch.purple-switch-dual:checked {
    background-color: #923D4D;
    border-color: #7D3241;
}

/* === 禁用 / 锁定状态 === */
switch:disabled,
switch:disabled:checked,
switch.purple-switch:disabled,
switch.purple-switch:disabled:checked,
switch.purple-switch-dual:disabled,
switch.purple-switch-dual:disabled:checked {
    background-color: #E2DFD6;
    background-image: none;
    border-color: #D2CEC2;
    opacity: 0.6;
}
switch:disabled slider,
switch:disabled:checked slider,
switch.purple-switch:disabled slider,
switch.purple-switch:disabled:checked slider,
switch.purple-switch-dual:disabled slider,
switch.purple-switch-dual:disabled:checked slider {
    background-color: #CEC9BD;
    border-color: #B2ADA0;
    box-shadow: none;
}
.topbar-switch-lbl-zh:disabled {
    color: #B87B3B;
}
.topbar-switch-lbl-en:disabled {
    color: #9F682F;
}
.topbar-switch-item:disabled {
    opacity: 1.0;
}
button:disabled,
button.btn-secondary:disabled,
button.btn-pill:disabled {
    background-color: #E2DFD6;
    background-image: none;
    border-color: #D2CEC2;
    color: #888E94;
    box-shadow: none;
    opacity: 0.65;
}
button:disabled label,
button.btn-secondary:disabled label,
button.btn-pill:disabled label {
    color: #888E94;
}
button:disabled image {
    color: #888E94;
}
button.btn-primary:disabled,
button.btn-danger:disabled,
button.btn-warning:disabled,
button.btn-success:disabled,
button.btn-outline:disabled,
button.btn-outline-dark:disabled,
button.btn-outline-primary:disabled,
button.msgbox-btn:disabled {
    background-color: #D1D5DB;
    background-image: none;
    border-color: #A0A5AF;
    color: #9CA3AF;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px rgba(32, 28, 48, 0.24);
    opacity: 1.0;
}
button.btn-primary:disabled label,
button.btn-danger:disabled label,
button.btn-warning:disabled label,
button.btn-success:disabled label,
button.btn-outline:disabled label,
button.btn-outline-dark:disabled label,
button.btn-outline-primary:disabled label,
button.msgbox-btn:disabled label,
button.btn-primary:disabled image,
button.btn-danger:disabled image,
button.btn-warning:disabled image,
button.btn-success:disabled image,
button.btn-outline:disabled image,
button.btn-outline-dark:disabled image,
button.btn-outline-primary:disabled image,
button.msgbox-btn:disabled image {
    color: #9CA3AF;
}

/* === 编辑器 === */
.editor-window {
    background-color: #ECEAE4;
}
.editor-textview {
    background-color: #FFFFFF;
    color: #22272D;
}

/* === 输入框 === */
entry {
    border: 1px solid #D4CFBF;
    border-radius: 4px;
    padding: 2px 6px;
    min-height: 22px;
    background-color: #FFFFFF;
    background-image: none;
    color: #22272D;
    font-size: 12px;
    transition: all 150ms ease;
}
entry:focus {
    border-color: #923D4D;
    box-shadow: 0 0 0 2px rgba(146, 61, 77, 0.15);
}

/* === 标签 === */
.field-label {
    font-size: 12px;
    color: #22272D;
}
.field-label-zh {
    font-size: 12px;
    font-weight: normal;
    color: #22272D;
}
.field-label-en {
    font-size: 10px;
    color: #636A72;
    font-weight: normal;
}
.title-label {
    font-weight: 600;
    font-size: 12px;
}
.title-active {
    font-weight: bold;
    font-size: 12px;
    color: #465463;
}
.title-inactive {
    font-weight: bold;
    font-size: 12px;
    color: #888E94;
}

/* 强制编辑器文本框为亮色主题 */
textview, textview text {
    background-color: #FFFFFF;
    color: #22272D;
}

/* === 自定义胶囊开关 (ToggleButton) === */
.pill-toggle {
    min-width: 40px;
    min-height: 22px;
    border-radius: 11px;
    background-color: #D2CEC2;
    background-image: none;
    border: 1px solid #CEC9BD;
    padding: 0;
    box-shadow: inset 0 1px 2px rgba(0,0,0,0.10);
    font-size: 15px;
    color: rgba(255,255,255,0.85);
    text-shadow: 0 1px 1px rgba(0,0,0,0.15);
    outline: none;
}
.pill-toggle:checked {
    background-color: #923D4D;
    border-color: #7D3241;
    color: #ffffff;
}
.pill-toggle:hover {
    box-shadow: inset 0 1px 2px rgba(0,0,0,0.10), 0 0 0 2px rgba(146,61,77,0.25);
}

/* 模式开关：双向都是酒红色 */
.pill-toggle-dual {
    min-width: 40px;
    min-height: 22px;
    border-radius: 11px;
    background-color: #923D4D;
    background-image: none;
    border: 1px solid #7D3241;
    padding: 0;
    font-size: 15px;
    color: #ffffff;
    text-shadow: 0 1px 1px rgba(0,0,0,0.15);
    outline: none;
    box-shadow: none;
}
.pill-toggle-dual:hover {
    box-shadow: 0 0 0 2px rgba(146,61,77,0.3);
}

/* === Toast 提示 === */
.toast-box {
    background-color: rgba(45, 51, 57, 0.95);
    border: 1px solid #505F70;
    border-radius: 20px;
    padding: 8px 24px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.25);
}
.toast-box label {
    color: #FFFFFF;
    font-weight: bold;
    font-size: 12px;
}

/* === 节点名称悬浮气泡 (对标 dekisugiwin NodeBubbleToolTip) === */
popover.node-bubble-popover {
    background-color: #FAF8F5;
    color: #22272D;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
    padding: 3px 6px;
}
popover.node-bubble-popover > * {
    background-color: transparent;
}
.node-bubble-label {
    font-size: 11px;
    font-weight: 500;
    color: #22272D;
}

/* === 导航轨 (Navigation Rail) === */
.nav-rail-box {
    background-color: #EEECE6;
    border-right: 1px solid #D8D4C8;
    padding: 8px 5px;
}
.nav-rail-btn {
    border: none;
    border-radius: 7px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    padding: 4px 2px;
    min-width: 48px;
    min-height: 58px;
}
.nav-rail-btn:hover {
    background-color: #E6E4DE;
    background-image: none;
    box-shadow: none;
}
.nav-rail-btn-active, .nav-rail-btn-active:hover {
    background-color: #923D4D;
    background-image: none;
    box-shadow: none;
}
.nav-rail-btn .nav-lbl-zh {
    font-size: 11px;
    font-weight: 600;
    color: #5A6169;
}
.nav-rail-btn .nav-lbl-en {
    font-size: 9px;
    font-weight: 600;
    color: #757C85;
}
.nav-rail-btn:hover .nav-lbl-zh {
    color: #22272D;
}
.nav-rail-btn:hover .nav-lbl-en {
    color: #646C73;
}
.nav-rail-btn-active .nav-lbl-zh, .nav-rail-btn-active:hover .nav-lbl-zh {
    color: #FFFFFF;
    font-weight: bold;
}
.nav-rail-btn-active .nav-lbl-en, .nav-rail-btn-active:hover .nav-lbl-en {
    color: #F5EBEB;
}

/* === 节点视图顶部操作条 === */
.nodes-top-bar {
    padding: 8px 14px 8px 14px;
}
button.pill-tab-btn, .pill-tab-btn {
    border: 1px solid #D8D4C8;
    border-radius: 7px;
    background-color: #FAF8F5;
    background-image: none;
    box-shadow: none;
    padding: 1px 12px;
    min-height: 24px;
}
button.pill-tab-btn:hover, .pill-tab-btn:hover {
    background-color: #F0EDE6;
    border-color: #C8C4BC;
}
button.pill-tab-btn.pill-tab-btn-active, .pill-tab-btn-active,
button.pill-tab-btn.pill-tab-btn-active:hover, .pill-tab-btn-active:hover {
    background-color: #923D4D;
    background-image: none;
    border-color: #923D4D;
    box-shadow: 0 1px 2px rgba(146, 61, 77, 0.25);
}
button.pill-tab-btn .pill-zh, .pill-tab-btn .pill-zh {
    font-size: 10px;
    font-weight: 600;
    color: #22272D;
}
button.pill-tab-btn .pill-en, .pill-tab-btn .pill-en {
    font-size: 8px;
    font-weight: normal;
    color: #636A72;
}
button.pill-tab-btn.pill-tab-btn-active .pill-zh, .pill-tab-btn-active .pill-zh,
button.pill-tab-btn.pill-tab-btn-active:hover .pill-zh, .pill-tab-btn-active:hover .pill-zh {
    color: #FFFFFF;
    font-weight: bold;
}
button.pill-tab-btn.pill-tab-btn-active .pill-en, .pill-tab-btn-active .pill-en,
button.pill-tab-btn.pill-tab-btn-active:hover .pill-en, .pill-tab-btn-active:hover .pill-en {
    color: #F5EBEB;
}
.pill-tab-badge {
    background-color: rgba(0, 0, 0, 0.08);
    color: #6E747C;
    border-radius: 8px;
    padding: 0px 6px;
    min-width: 18px;
    min-height: 15px;
    font-size: 10px;
    font-weight: 600;
}
button.pill-tab-btn.pill-tab-btn-active .pill-tab-badge, .pill-tab-btn-active .pill-tab-badge {
    background-color: rgba(255, 255, 255, 0.25);
    color: #FFFFFF;
}

/* === 出站模式开关 === */
.outbound-mode-box {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 7px;
    padding: 2px;
}
.outbound-mode-btn {
    border: none;
    border-radius: 6px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    padding: 1px 10px;
    min-width: 49px;
    min-height: 22px;
}
.outbound-mode-btn:hover {
    background-color: rgba(232, 228, 219, 0.85);
}
.outbound-mode-btn-active, .outbound-mode-btn-active:hover {
    background-color: #923D4D;
    background-image: none;
    box-shadow: 0 1px 2px rgba(146, 61, 77, 0.25);
}
.outbound-mode-btn .mode-zh {
    font-size: 10px;
    font-weight: 600;
    color: #22272D;
}
.outbound-mode-btn .mode-en {
    font-size: 8px;
    color: #636A72;
}
.outbound-mode-btn-active .mode-zh {
    color: #FFFFFF;
    font-weight: bold;
}
.outbound-mode-btn-active .mode-en {
    color: #F5EBEB;
}

/* === 代理组卡片 === */
.proxy-group-card {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 9px;
    margin-bottom: 0px;
}
.proxy-group-card:hover {
    background-color: #FFFFFF;
    border-color: #C3BEB4;
}
.proxy-group-card-expanded, .proxy-group-card-expanded:hover {
    background-color: #FFFFFF;
    border-color: #A09B91;
    box-shadow: none;
}
.proxy-group-header {
    min-height: 42px;
    padding: 0px 8px;
}
button.group-header-btn, .group-header-btn {
    background: transparent;
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    padding: 2px 4px;
    border-radius: 4px;
}
button.group-header-btn:hover, .group-header-btn:hover {
    background: transparent;
    background-color: rgba(0, 0, 0, 0.03);
    border: none;
    box-shadow: none;
}
button.group-header-btn:active, .group-header-btn:active {
    background: transparent;
    background-color: rgba(0, 0, 0, 0.06);
    border: none;
    box-shadow: none;
}
button.group-header-btn:focus, .group-header-btn:focus {
    outline: none;
    box-shadow: none;
    border: none;
}
.proxy-group-title {
    font-size: 12px;
    font-weight: 600;
    color: #22272D;
}
.proxy-group-active-node {
    font-size: 10px;
    font-weight: normal;
    color: #3D434B;
}
.proxy-type-badge {
    background-color: #EBEEF4;
    color: #557489;
    font-size: 9px;
    font-weight: 600;
    border-radius: 7px;
    padding: 1px 6px;
}
.mini-action-btn {
    border: 1px solid #D8D5CC;
    border-radius: 5px;
    background-color: #F6F5F2;
    background-image: none;
    box-shadow: none;
    padding: 0;
    min-width: 22px;
    min-height: 22px;
    outline: none;
    transition: all 80ms ease;
}
.mini-action-btn:hover {
    background-color: #EEEBE4;
    border-color: #B4AFA5;
    box-shadow: none;
}
.mini-action-btn:active {
    background-color: #E2DFD8;
    box-shadow: inset 0 1px 2px rgba(0,0,0,0.1);
}

/* === 代理节点卡片 === */
button.proxy-node-card {
    background-color: #FAF8F5;
    background-image: none;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
    box-shadow: none;
    padding: 2px 5px 2px 6px;
    min-height: 0px;
    min-width: 0px;
    outline: none;
    transition: all 80ms ease;
}
button.proxy-node-card:focus {
    outline: none;
}
button.proxy-node-card:hover {
    background-color: #FFFFFF;
    background-image: none;
    border-color: #C8C4BC;
    box-shadow: none;
}
button.proxy-node-card.proxy-node-card-active,
button.proxy-node-card.proxy-node-card-active:hover {
    background-color: #923D4D;
    background-image: none;
    border-color: #923D4D;
    box-shadow: none;
}
button.proxy-node-card .proxy-node-name {
    font-size: 11px;
    font-weight: 600;
    color: #22272D;
}
button.proxy-node-card.proxy-node-card-active .proxy-node-name {
    color: #FFFFFF;
    font-weight: bold;
}
button.proxy-node-card .proxy-node-type-label {
    font-size: 9px;
    color: #707780;
}
button.proxy-node-card.proxy-node-card-active .proxy-node-type-label {
    color: #F0DEE2;
}
.delay-pill {
    background-color: #F2F4F6;
    border: 1px solid transparent;
    border-radius: 999px;
    padding: 0px 5px;
    min-height: 14px;
    min-width: 20px;
    font-size: 9px;
    font-weight: 600;
}
.delay-pill:hover {
    border-color: rgba(120, 126, 134, 0.35);
}
.delay-pill label {
    font-size: 9px;
    font-weight: 600;
    color: #787E86;
}
.delay-pill.delay-good {
    background-color: #E8F7EE;
    border-color: transparent;
}
.delay-pill.delay-good:hover {
    border-color: rgba(25, 135, 84, 0.35);
}
.delay-pill.delay-good label {
    color: #198754;
}
.delay-pill.delay-medium {
    background-color: #FFF8E1;
    border-color: transparent;
}
.delay-pill.delay-medium:hover {
    border-color: rgba(180, 115, 0, 0.35);
}
.delay-pill.delay-medium label {
    color: #B47300;
}
.delay-pill.delay-bad {
    background-color: #FEEDEE;
    border-color: transparent;
}
.delay-pill.delay-bad:hover {
    border-color: rgba(220, 53, 69, 0.35);
}
.delay-pill.delay-bad label {
    color: #DC3545;
}
.delay-pill.delay-testing {
    background-color: #EBEEF4;
    border-color: transparent;
}
.delay-pill.delay-testing:hover {
    border-color: rgba(85, 116, 137, 0.35);
}
.delay-pill.delay-testing label {
    color: #557489;
}
button.proxy-node-card.proxy-node-card-active .delay-pill {
    background-color: #FFFFFF;
    border-color: transparent;
}
button.proxy-node-card.proxy-node-card-active .delay-pill:hover {
    background-color: #FFFFFF;
    border-color: rgba(255, 255, 255, 0.55);
}
button.proxy-node-card.proxy-node-card-active .delay-pill label {
    color: #923D4D;
    font-weight: bold;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-good label {
    color: #198754;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-medium label {
    color: #B47300;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-bad label {
    color: #DC3545;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-testing label {
    color: #557489;
}

/* === 代理集合 Provider 卡片 === */
.proxy-provider-card {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 10px;
    padding: 6px 10px;
    margin-bottom: 0px;
}
.proxy-provider-card:hover {
    background-color: #FFFFFF;
    border-color: #C3BEB4;
}
.proxy-provider-card-expanded, .proxy-provider-card-expanded:hover {
    background-color: #FFFFFF;
    border-color: #A09B91;
    box-shadow: none;
}
.provider-traffic-label {
    font-size: 11px;
    color: #557489;
}
.provider-expire-label {
    font-size: 11px;
    color: #AA6E32;
}
.provider-traffic-bar {
    border-radius: 2px;
    min-height: 5px;
}
.provider-traffic-bar trough {
    background-color: #E8E5DC;
    border-radius: 2px;
}
.provider-traffic-bar progress {
    background-color: #557489;
    border-radius: 2px;
}
.provider-traffic-bar.provider-traffic-bar-high progress {
    background-color: #B43C3C;
}
.metrics-vdivider {
    background-color: #DDD9CE;
    min-width: 1px;
}

/* === 运行指标标签 === */
.metric-label {
    font-size: 10px;
    color: #5C636B;
}
.metric-value {
    font-size: 10px;
    font-weight: 600;
    color: #22272D;
}
.proxy-group-grid-wrap {
    background-color: #FFFFFF;
    border-bottom-left-radius: 8px;
    border-bottom-right-radius: 8px;
}
.nodes-empty-box {
    background-color: transparent;
}
.nodes-empty-title {
    font-size: 13px;
    font-weight: bold;
    color: #923D4D;
}
.nodes-empty-sub {
    font-size: 11px;
    color: #6E747C;
}
dialog.msgbox-dialog, .msgbox-dialog {
    background-color: #ECEAE4;
}
.msgbox-body-title {
    font-size: 13px;
    font-weight: 600;
    color: #22272D;
}
.msgbox-body-desc {
    font-size: 12px;
    color: #464C53;
}
.msgbox-footer {
    background-color: #ECEAE4;
    border-top: none;
}
button.msgbox-btn {
    border-radius: 8px;
    padding: 4px 12px;
    min-height: 34px;
    margin: 0px 2px 2px 0px;
    background-image: none;
    border: 1px solid #201C30;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.msgbox-btn:active {
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
button.msgbox-btn label {
    color: #FFFFFF;
    font-weight: bold;
    font-size: 12px;
}
button.msgbox-btn label.btn-lbl-en {
    opacity: 0.85;
}
button.msgbox-btn image,
button.msgbox-btn:hover image,
button.msgbox-btn:active image,
button.msgbox-btn:hover label,
button.msgbox-btn:active label {
    color: #FFFFFF;
}
button.msgbox-btn-stop {
    background-color: #923D4D;
    border: 1px solid #201C30;
}
button.msgbox-btn-stop:hover, button.msgbox-btn-stop:active {
    background-color: #7D3241;
    border-color: #201C30;
}
button.msgbox-btn-keep {
    background-color: #527B5C;
    border: 1px solid #201C30;
}
button.msgbox-btn-keep:hover, button.msgbox-btn-keep:active {
    background-color: #44694D;
    border-color: #201C30;
}
button.msgbox-btn-cancel {
    background-color: #B87B3B;
    border: 1px solid #201C30;
}
button.msgbox-btn-cancel:hover, button.msgbox-btn-cancel:active {
    background-color: #9F682F;
    border-color: #201C30;
}
progressbar.update-progress-bar trough {
    background-color: #E2DFD6;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    min-height: 10px;
}
progressbar.update-progress-bar progress {
    background-color: #527B5C;
    border-radius: 6px;
    min-height: 10px;
}
.card-status-zh {
    font-size: 13px;
    font-weight: 600;
}
.card-status-en {
    font-size: 10px;
}
"""

# ============================================================
#  游戏模式 CSS (SteamOS 原生暗色主题)
# ============================================================
CSS_GAME_MODE = """
/* === 全局暗色基底 === */
*:focus { outline-width: 0px; outline-style: none; outline-color: transparent; outline: none; }
window, dialog, .dialog-vbox {
    background-color: #171A1E;
    background-image: none;
}
* {
    font-family: "Noto Sans CJK SC", "Microsoft YaHei UI", sans-serif;
    font-size: 14px;
    color: #C6D0DB;
    text-shadow: none;
    -gtk-icon-shadow: none;
    -gtk-icon-effect: none;
}
button, button:hover, button:active, button:focus, button:checked, button:backdrop, button:disabled,
image, button image, button:hover image, button:active image, button:focus image, button:checked image, button:backdrop image, button:disabled image {
    -gtk-icon-shadow: none;
    -gtk-icon-effect: none;
}

/* === 侧栏 === */
.gm-sidebar {
    background-color: #13161A;
    padding: 16px 0;
}
.gm-sidebar-btn {
    background-image: none;
    background-color: transparent;
    border: none;
    border-radius: 0;
    padding: 12px 20px;
    min-height: 36px;
    box-shadow: none;
    border-left: 3px solid transparent;
    transition: all 150ms ease;
}
.gm-sidebar-btn label {
    color: #76808C;
    font-size: 14px;
    font-weight: normal;
    text-shadow: none;
}
.gm-sidebar-btn:hover {
    background-color: #1F242B;
}
.gm-sidebar-btn:hover label {
    color: #C6D0DB;
}
.gm-sidebar-btn.active {
    background-color: #1F242B;
    border-left: 3px solid #8B3647;
}
.gm-sidebar-btn.active label {
    color: #FFFFFF;
    font-weight: bold;
}
/* 焦点光晕 (手柄导航时) */
.gm-sidebar-btn:focus {
    box-shadow: inset 0 0 0 2px rgba(139, 54, 71, 0.6);
    outline: none;
}

/* === 顶栏 === */
.gm-topbar {
    background-color: #13161A;
    padding: 12px 24px;
}
.gm-topbar label.gm-title {
    color: #FFFFFF;
    font-size: 20px;
    font-weight: bold;
}
.gm-topbar label.gm-hint {
    color: #76808C;
    font-size: 13px;
}

/* === 内容区 === */
.gm-content {
    background-color: #171A1E;
    padding: 20px 32px;
}

/* === 卡片容器 (莫兰迪暗色精致微边框 + 投影) === */
.gm-card {
    background-color: #1F242B;
    border: 1px solid #2B333E;
    border-radius: 12px;
    padding: 16px 20px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.28);
}
.gm-card label.gm-card-title {
    color: #FFFFFF;
    font-size: 15px;
    font-weight: bold;
}
.gm-card label.gm-card-desc {
    color: #76808C;
    font-size: 12px;
}

/* === 常规按钮 (检查更新 / 启动服务 / 重启服务 - 石墨暗灰质感) === */
button.gm-btn {
    background-image: linear-gradient(to bottom, #363F4B 0%, #2B333E 100%);
    background-color: #2B333E;
    border: 1px solid #232A33;
    border-bottom: 2px solid #1A2027;
    border-radius: 8px;
    padding: 8px 16px;
    min-height: 36px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.12), 0 2px 4px rgba(0,0,0,0.25);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn label {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn:hover {
    background-image: linear-gradient(to bottom, #404B59 0%, #343E4B 100%);
    background-color: #343E4B;
}
button.gm-btn:active {
    background-image: linear-gradient(to bottom, #232A33 0%, #1D232B 100%);
    background-color: #1D232B;
    border: 1px solid #1D232B;
    border-top: 2px solid #14181E;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
    padding: 8px 16px;
}
button.gm-btn:focus {
    box-shadow: 0 0 0 2px #5E7A99, 0 0 8px rgba(94, 122, 153, 0.4);
    outline: none;
}
button.gm-btn-update {
    border-radius: 12px;
}

/* === 主要按钮 (打开面板 / WebUI - 莫兰迪板岩蓝) === */
button.gm-btn-primary {
    background-image: linear-gradient(to bottom, #4A5D70 0%, #3B4B5B 100%);
    background-color: #3B4B5B;
    border: 1px solid #2F3D4A;
    border-bottom: 2px solid #232D37;
    border-radius: 8px;
    padding: 8px 16px;
    min-height: 36px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.18), 0 2px 4px rgba(0,0,0,0.3);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn-primary label {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn-primary:hover {
    background-image: linear-gradient(to bottom, #576D83 0%, #445668 100%);
    background-color: #445668;
}
button.gm-btn-primary:active {
    background-image: linear-gradient(to bottom, #2F3D4A 0%, #25303B 100%);
    background-color: #25303B;
    border: 1px solid #25303B;
    border-top: 2px solid #1A232B;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
    padding: 8px 16px;
}
button.gm-btn-primary:focus {
    box-shadow: 0 0 0 2px #7A9AB8, 0 0 8px rgba(122, 154, 184, 0.5);
    outline: none;
}

/* === 危险/停止按钮 (停止服务 - 莫兰迪复古酒红) === */
button.gm-btn-danger {
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    background-color: #762D3C;
    border: 1px solid #5F212D;
    border-bottom: 2px solid #481721;
    border-radius: 8px;
    padding: 8px 16px;
    min-height: 36px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.18), 0 2px 4px rgba(0,0,0,0.3);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn-danger label {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn-danger:hover {
    background-image: linear-gradient(to bottom, #9E4053 0%, #863444 100%);
    background-color: #863444;
}
button.gm-btn-danger:active {
    background-image: linear-gradient(to bottom, #5F212D 0%, #4E1924 100%);
    background-color: #4E1924;
    border: 1px solid #4E1924;
    border-top: 2px solid #381018;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
    padding: 8px 16px;
}
button.gm-btn-danger:focus {
    box-shadow: 0 0 0 2px #B85065, 0 0 8px rgba(184, 80, 101, 0.5);
    outline: none;
}

/* === 启动按钮 (暗色莫兰迪鼠尾草绿) === */
button.gm-btn-success {
    background-image: linear-gradient(to bottom, #547F5E 0%, #446A4D 100%);
    background-color: #446A4D;
    border: 1px solid #36553E;
    border-bottom: 2px solid #273E2D;
    border-radius: 8px;
    padding: 8px 16px;
    min-height: 36px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.18), 0 2px 4px rgba(0,0,0,0.3);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn-success label {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn-success:hover {
    background-image: linear-gradient(to bottom, #60906C 0%, #4E7958 100%);
    background-color: #4E7958;
}
button.gm-btn-success:active {
    background-image: linear-gradient(to bottom, #36553E 0%, #2B4431 100%);
    background-color: #2B4431;
    border: 1px solid #2B4431;
    border-top: 2px solid #1E3223;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
    padding: 8px 16px;
}
button.gm-btn-success:focus {
    box-shadow: 0 0 0 2px #6AA078, 0 0 8px rgba(106, 160, 120, 0.5);
    outline: none;
}

/* === 重启按钮 (暗色莫兰迪琥珀橙) === */
button.gm-btn-warning {
    background-image: linear-gradient(to bottom, #BC7F3F 0%, #A26A30 100%);
    background-color: #A26A30;
    border: 1px solid #845524;
    border-bottom: 2px solid #66401A;
    border-radius: 8px;
    padding: 8px 16px;
    min-height: 36px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.18), 0 2px 4px rgba(0,0,0,0.3);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn-warning label {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn-warning:hover {
    background-image: linear-gradient(to bottom, #CA8C4B 0%, #B07436 100%);
    background-color: #B07436;
}
button.gm-btn-warning:active {
    background-image: linear-gradient(to bottom, #845524 0%, #6D451C 100%);
    background-color: #6D451C;
    border: 1px solid #6D451C;
    border-top: 2px solid #523313;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
    padding: 8px 16px;
}
button.gm-btn-warning:focus {
    box-shadow: 0 0 0 2px #D69856, 0 0 8px rgba(214, 152, 86, 0.5);
    outline: none;
}

/* === 退出面板大按钮 (中性深板岩蓝) === */
button.gm-btn-exit {
    background-image: linear-gradient(to bottom, #4A5D70 0%, #3B4B5B 100%);
    background-color: #3B4B5B;
    border: 1px solid #2F3D4A;
    border-bottom: 3px solid #232D37;
    border-radius: 10px;
    padding: 12px 24px;
    min-height: 48px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.2), 0 2px 6px rgba(0,0,0,0.35);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn-exit label {
    color: #FFFFFF;
    font-size: 16px;
    font-weight: bold;
}
button.gm-btn-exit:hover {
    background-image: linear-gradient(to bottom, #576D83 0%, #445668 100%);
    background-color: #445668;
}
button.gm-btn-exit:active {
    background-image: linear-gradient(to bottom, #2F3D4A 0%, #25303B 100%);
    background-color: #25303B;
    border: 1px solid #25303B;
    border-top: 3px solid #1A232B;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
}
button.gm-btn-exit:focus {
    box-shadow: 0 0 0 2px #7A9AB8, 0 0 8px rgba(122, 154, 184, 0.5);
    outline: none;
}

/* === GameMode 胶囊选择器 === */
.gm-segmented-box {
    background-color: #16191E;
    border: 1px solid #2B333E;
    border-radius: 18px;
    padding: 3px;
}
.gm-segmented-btn {
    border-radius: 15px;
    border: none;
    background-image: none;
    box-shadow: none;
    padding: 4px 16px;
    min-height: 32px;
}
.gm-segmented-btn:focus {
    outline: none;
    box-shadow: 0 0 0 2px #5E7A99;
}
.gm-segmented-btn.segmented-btn-active {
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    background-color: #8B3647;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
}
.gm-segmented-btn.segmented-btn-active .seg-zh {
    color: #FFFFFF;
    font-weight: bold;
    font-size: 13px;
}
.gm-segmented-btn.segmented-btn-active .seg-en {
    color: #FCE7EC;
    font-size: 10px;
}
.gm-segmented-btn.segmented-btn-inactive {
    background-color: transparent;
}
.gm-segmented-btn.segmented-btn-inactive .seg-zh {
    color: #8B949E;
    font-weight: bold;
    font-size: 13px;
}
.gm-segmented-btn.segmented-btn-inactive .seg-en {
    color: #555E68;
    font-size: 10px;
}
.gm-segmented-btn.segmented-btn-inactive:hover {
    background-color: rgba(255, 255, 255, 0.06);
}

/* === GameMode 双行左对齐按钮标签 === */
button.gm-btn .gm-btn-lbl-zh,
button.gm-btn-primary .gm-btn-lbl-zh,
button.gm-btn-danger .gm-btn-lbl-zh {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn .gm-btn-lbl-en,
button.gm-btn-primary .gm-btn-lbl-en,
button.gm-btn-danger .gm-btn-lbl-en {
    color: rgba(255, 255, 255, 0.75);
    font-size: 10px;
    font-weight: normal;
}
button.gm-btn-exit .gm-btn-lbl-zh {
    color: #FFFFFF;
    font-size: 16px;
    font-weight: bold;
}
button.gm-btn-exit .gm-btn-lbl-en {
    color: rgba(255, 255, 255, 0.8);
    font-size: 11px;
    font-weight: normal;
}

/* === GameMode 状态卡片指示器 === */
.gm-status-dot {
    font-size: 15px;
}
.gm-status-zh {
    font-size: 13px;
    font-weight: bold;
}
.gm-status-en {
    font-size: 10px;
}

/* === 开关 (Switch) - GUI 莫兰迪圆角滑块风格 === */
switch, switch:focus, switch slider, switch:focus slider {
    outline: none;
    outline-width: 0px;
    outline-style: none;
    outline-color: transparent;
    -gtk-outline-radius: 0px;
}
switch, switch *, switch label, switch image {
    font-size: 0px;
    color: transparent;
    -gtk-icon-source: none;
    text-shadow: none;
}
switch, switch.gm-tun-switch {
    background-color: #262D36;
    border: 1px solid #36404E;
    border-radius: 13px;
    min-width: 44px;
    min-height: 22px;
    font-size: 0;
    color: transparent;
    -gtk-icon-source: none;
    transition: all 150ms ease;
}
switch:checked, switch.gm-tun-switch:checked {
    background-color: #8B3647;
    border-color: #722B39;
}
switch slider, switch:checked slider, switch.gm-tun-switch slider, switch.gm-tun-switch:checked slider {
    background-color: #FFFFFF;
    background-image: none;
    border-radius: 11px;
    min-width: 18px;
    min-height: 18px;
    margin: 1px;
    border: 1px solid #B0BAC6;
    box-shadow: 0 1px 3px rgba(0,0,0,0.3);
    outline: none;
    -gtk-outline-radius: 0px;
}
switch:focus, switch.gm-tun-switch:focus {
    box-shadow: 0 0 0 2px #5E7A99, 0 0 8px rgba(94, 122, 153, 0.4);
    outline: none;
}
switch:disabled,
switch:disabled:checked,
switch.gm-tun-switch:disabled,
switch.gm-tun-switch:disabled:checked {
    background-color: #20262E;
    background-image: none;
    border-color: #2D3540;
    opacity: 0.45;
}
switch:disabled slider,
switch:disabled:checked slider,
switch.gm-tun-switch:disabled slider,
switch.gm-tun-switch:disabled:checked slider {
    background-color: #555E6B;
    border-color: #3B4450;
    box-shadow: none;
}
.gm-card:disabled {
    opacity: 0.5;
}
.gm-row-title:disabled {
    color: #6B7280;
}
button.gm-btn:disabled,
button.gm-btn-primary:disabled,
button.gm-btn-success:disabled,
button.gm-btn-warning:disabled,
button.gm-btn-danger:disabled {
    background-color: #1F242B;
    background-image: none;
    border-color: #2B333E;
    color: #555E6B;
    opacity: 0.5;
    box-shadow: none;
}
button.gm-btn:disabled label,
button.gm-btn-primary:disabled label,
button.gm-btn-success:disabled label,
button.gm-btn-warning:disabled label,
button.gm-btn-danger:disabled label {
    color: #555E6B;
}

/* === 输入框 === */
entry {
    background-color: #262D36;
    background-image: none;
    color: #C6D0DB;
    border: 1px solid #36404E;
    border-radius: 6px;
    padding: 6px 10px;
    min-height: 28px;
    font-size: 13px;
}
entry:focus {
    border-color: #5E7A99;
    box-shadow: 0 0 0 2px rgba(94, 122, 153, 0.4);
}
entry placeholder {
    color: #76808C;
}

/* === 分割线 === */
separator {
    background-color: #2B333E;
    min-height: 1px;
}

/* === 底部提示栏 === */
.gm-bottombar {
    background-color: #13161A;
    padding: 8px 24px;
}
.gm-bottombar label {
    color: #76808C;
    font-size: 12px;
}
.gm-bottombar label.gm-key-hint {
    color: #C6D0DB;
    font-weight: bold;
    font-size: 12px;
}

/* === Toast (莫兰迪暗色板岩蓝风格) === */
.toast-box {
    background-color: rgba(59, 75, 91, 0.95);
    border: 1px solid #4A5D70;
    border-radius: 20px;
    padding: 8px 24px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.4);
}
.toast-box label {
    color: white;
    font-weight: bold;
    font-size: 13px;
}

/* === 节点名称悬浮气泡 (对标 dekisugiwin NodeBubbleToolTip) === */
popover.node-bubble-popover {
    background-color: #FAF8F5;
    color: #2D3339;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
    padding: 3px 6px;
}
popover.node-bubble-popover > * {
    background-color: transparent;
}
.node-bubble-label {
    font-size: 11px;
    font-weight: 500;
    color: #2D3339;
}

/* === 状态指示器 === */
.gm-status-dot-running {
    color: #3CB371;
}
.gm-status-dot-stopped {
    color: #DC3545;
}

/* === 行项目 (设置项行) === */
.gm-row {
    padding: 8px 0;
}
.gm-row label.gm-row-label {
    color: #C6D0DB;
    font-size: 14px;
}
.gm-row label.gm-row-desc {
    color: #76808C;
    font-size: 12px;
}

/* 防止 popover/dialog 主题污染 */
popover, popover > *, messagedialog, messagedialog > * {
    background-color: #23282E;
    color: #C6D0DB;
}

/* === 全局 Tooltip 悬浮气泡 (游戏模式暗色基底，清晰高对比度) === */
tooltip,
tooltip.background,
tooltip.csd,
tooltip window,
window.background.tooltip,
.tooltip {
    background-color: #23282E;
    background-image: none;
    color: #C6D0DB;
    border: 1px solid #3A424D;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.35);
    padding: 6px 10px;
}
tooltip.csd > decoration {
    background-color: #23282E;
    border: 1px solid #3A424D;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.35);
}
tooltip * {
    background-color: transparent;
    color: #C6D0DB;
}
tooltip label {
    background-color: transparent;
    color: #C6D0DB;
    font-size: 12px;
    padding: 2px 4px;
}

/* 编辑器弹窗 (游戏模式) */
.editor-window {
    background-color: #1A1F24;
}
.editor-textview, textview, textview text {
    background-color: #23282E;
    color: #C6D0DB;
}

button label {
    margin-bottom: 0;
}

/* === 游戏模式顶栏 (Game Mode Topbar) === */
.gm-topbar {
    background-color: #13161A;
    border-bottom: 1px solid #23282E;
    padding: 6px 20px;
    min-height: 48px;
}
.gm-topbar-title {
    color: #FFFFFF;
    font-size: 16px;
    font-weight: bold;
    letter-spacing: 0.5px;
}
.gm-topbar-badge {
    background-color: #1A1F26;
    border: 1px solid #28323F;
    border-radius: 6px;
    padding: 2px 8px;
}
.gm-topbar-badge label {
    font-size: 11px;
    font-weight: bold;
}
.gm-topbar-tabs {
    background-color: #16191E;
    border: 1px solid #2B333E;
    border-radius: 20px;
    padding: 3px;
}
.gm-topbar-tab-btn {
    background-image: none;
    background-color: transparent;
    border: none;
    border-radius: 17px;
    box-shadow: none;
    padding: 3px 18px;
    min-height: 32px;
    transition: all 120ms ease;
}
.gm-topbar-tab-btn:hover {
    background-color: rgba(255, 255, 255, 0.05);
}
.gm-topbar-tab-btn.active {
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    background-color: #8B3647;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
}
.gm-topbar-tab-btn .tab-zh {
    font-size: 12px;
    font-weight: bold;
    color: #8B949E;
}
.gm-topbar-tab-btn .tab-en {
    font-size: 9px;
    color: #555E68;
}
.gm-topbar-tab-btn.active .tab-zh {
    color: #FFFFFF;
}
.gm-topbar-tab-btn.active .tab-en {
    color: #FCE7EC;
}
.gm-key-badge {
    background-color: #262D36;
    border: 1px solid #36414E;
    border-radius: 4px;
    padding: 0 5px;
    font-size: 9px;
    font-weight: bold;
    color: #8B949E;
}
.gm-topbar-tab-btn.active .gm-key-badge {
    background-color: rgba(255, 255, 255, 0.2);
    border-color: rgba(255, 255, 255, 0.3);
    color: #FFFFFF;
}
button.gm-btn-top-exit {
    padding: 4px 14px;
    min-height: 32px;
    border-radius: 6px;
}

/* === 游戏模式暗色导航轨 (Dark Navigation Rail - Card Style) === */
.nav-rail-box {
    background-color: #1F242B;
    border: 1px solid #2B333E;
    border-radius: 12px;
    padding: 8px 4px;
}
.nav-rail-btn {
    border: none;
    border-radius: 8px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    padding: 6px 4px;
    min-width: 52px;
    min-height: 60px;
}
.nav-rail-btn:hover {
    background-color: rgba(255, 255, 255, 0.08);
    background-image: none;
    box-shadow: none;
}
.nav-rail-btn:focus {
    box-shadow: 0 0 0 2px #5E7A99, 0 0 8px rgba(94, 122, 153, 0.4);
    outline: none;
}
.nav-rail-btn-active, .nav-rail-btn-active:hover {
    background-color: #8B3647;
    background-image: none;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.4);
}
.nav-rail-btn .nav-lbl-zh {
    font-size: 11.5px;
    font-weight: bold;
    color: #8B949E;
}
.nav-rail-btn .nav-lbl-en {
    font-size: 9px;
    font-weight: bold;
    color: #555E68;
}
.nav-rail-btn:hover .nav-lbl-zh {
    color: #C9D1D9;
}
.nav-rail-btn:hover .nav-lbl-en {
    color: #8B949E;
}
.nav-rail-btn-active .nav-lbl-zh, .nav-rail-btn-active:hover .nav-lbl-zh {
    color: #FFFFFF;
}
.nav-rail-btn-active .nav-lbl-en, .nav-rail-btn-active:hover .nav-lbl-en {
    color: #FCE7EC;
}

/* === 状态指标样式 (Game Mode Status Metrics) === */
.gm-metric-label {
    font-size: 12px;
    color: #8B949E;
    font-weight: normal;
}
.gm-metric-value {
    font-size: 12px;
    font-weight: bold;
    color: #E6EDF3;
}

/* === 游戏模式暗色节点管理视图 (Dark Nodes View) === */
.nodes-top-bar {
    padding: 8px 16px;
    border-bottom: 1px solid #23282E;
    margin-bottom: 8px;
}

.pill-tab-btn {
    background-color: #16191E;
    border: 1px solid #2B333E;
    border-radius: 8px;
    padding: 3px 14px;
    min-height: 36px;
    transition: all 120ms ease;
}
.pill-tab-btn:hover {
    background-color: #202630;
    border-color: #384250;
}
.pill-tab-btn-active, .pill-tab-btn-active:hover {
    background-color: #8B3647;
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    border-color: #8B3647;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
}
.pill-tab-btn .pill-zh {
    font-size: 11px;
    font-weight: bold;
    color: #8B949E;
}
.pill-tab-btn .pill-en {
    font-size: 8.5px;
    color: #555E68;
}
.pill-tab-btn-active .pill-zh {
    color: #FFFFFF;
}
.pill-tab-btn-active .pill-en {
    color: #FCE7EC;
}
.pill-tab-badge {
    background-color: #232A33;
    color: #8B949E;
    border-radius: 5px;
    padding: 1px 5px;
    min-width: 14px;
    min-height: 16px;
    font-size: 10px;
    font-weight: bold;
}
button.pill-tab-btn.pill-tab-btn-active .pill-tab-badge, .pill-tab-btn-active .pill-tab-badge {
    background-color: rgba(255, 255, 255, 0.25);
    color: #FFFFFF;
}
button.pill-tab-btn:focus, .pill-tab-btn:focus {
    outline: none;
    border-color: #E5A93C;
    box-shadow: 0 0 0 2px #E5A93C, 0 0 10px rgba(229, 169, 60, 0.6);
}

/* 出站模式开关 */
.outbound-mode-box {
    background-color: #16191E;
    border: 1px solid #2B333E;
    border-radius: 8px;
    padding: 2px;
}
.outbound-mode-btn {
    border: none;
    border-radius: 6px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    padding: 2px 16px;
    min-width: 64px;
    min-height: 28px;
}
.outbound-mode-btn:hover {
    background-color: #232A33;
}
.outbound-mode-btn-active, .outbound-mode-btn-active:hover {
    background-color: #8B3647;
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
}
button.outbound-mode-btn:focus, .outbound-mode-btn:focus {
    outline: none;
    border-color: #E5A93C;
    box-shadow: 0 0 0 2px #E5A93C, 0 0 10px rgba(229, 169, 60, 0.6);
}
.outbound-mode-btn .mode-zh {
    font-size: 11px;
    font-weight: bold;
    color: #8B949E;
}
.outbound-mode-btn .mode-en {
    font-size: 8.5px;
    color: #555E68;
}
.outbound-mode-btn-active .mode-zh {
    color: #FFFFFF;
}
.outbound-mode-btn-active .mode-en {
    color: #FCE7EC;
}

/* 代理组卡片 */
.proxy-group-card {
    background-color: #1F242B;
    border: 1px solid #2B333E;
    border-radius: 8px;
    margin-bottom: 8px;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.25);
}
.proxy-group-card-expanded {
    background-color: #252C35;
    border-color: #3D4857;
}
.proxy-group-header {
    min-height: 36px;
    padding: 4px 10px;
}
button.group-header-btn, .group-header-btn {
    background: transparent;
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    padding: 2px 4px;
    border-radius: 4px;
}
button.group-header-btn:hover, .group-header-btn:hover {
    background: transparent;
    background-color: rgba(255, 255, 255, 0.05);
    border: none;
    box-shadow: none;
}
button.group-header-btn:active, .group-header-btn:active {
    background: transparent;
    background-color: rgba(255, 255, 255, 0.08);
    border: none;
    box-shadow: none;
}
button.group-header-btn:focus, .group-header-btn:focus {
    outline: none;
    border: 1px solid #E5A93C;
    box-shadow: 0 0 0 2px #E5A93C, 0 0 10px rgba(229, 169, 60, 0.6);
    background-color: rgba(229, 169, 60, 0.1);
}
.proxy-group-title {
    font-size: 12.5px;
    font-weight: bold;
    color: #FFFFFF;
}
.proxy-group-active-node {
    font-size: 11px;
    font-weight: bold;
    color: #C6D0DB;
}
.proxy-type-badge {
    background-color: #262D36;
    color: #7A9AB8;
    font-size: 9px;
    font-weight: bold;
    border-radius: 4px;
    padding: 1px 5px;
}
.mini-action-btn {
    border: 1px solid #2B333E;
    border-radius: 4px;
    background-color: #28303B;
    background-image: none;
    box-shadow: none;
    padding: 0;
    min-width: 24px;
    min-height: 24px;
    transition: all 80ms ease;
}
.mini-action-btn:hover {
    background-color: #343E4B;
    border-color: #404B59;
}
.mini-action-btn:active {
    background-color: #1D232B;
}
button.mini-action-btn:focus, .mini-action-btn:focus {
    outline: none;
    border-color: #E5A93C;
    box-shadow: 0 0 0 2px #E5A93C, 0 0 10px rgba(229, 169, 60, 0.6);
}

/* 代理节点卡片 */
button.proxy-node-card {
    background-color: #171B20;
    background-image: none;
    border: 1px solid #28303B;
    border-radius: 6px;
    box-shadow: none;
    padding: 4px 8px;
    min-height: 44px;
    transition: all 80ms ease;
}
button.proxy-node-card:hover {
    background-color: #222831;
    border-color: #36414E;
}
button.proxy-node-card.proxy-node-card-active,
button.proxy-node-card.proxy-node-card-active:hover {
    background-color: #8B3647;
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    border-color: #8B3647;
    box-shadow: 0 2px 6px rgba(139, 54, 71, 0.4);
}
button.proxy-node-card:focus,
button.proxy-node-card.proxy-node-card-active:focus,
.proxy-node-card:focus {
    outline: none;
    border-color: #E5A93C;
    box-shadow: 0 0 0 3px #E5A93C, 0 0 14px rgba(229, 169, 60, 0.7);
}
button.proxy-node-card .proxy-node-name {
    font-size: 11px;
    font-weight: bold;
    color: #C6D0DB;
}
button.proxy-node-card.proxy-node-card-active .proxy-node-name {
    color: #FFFFFF;
}
button.proxy-node-card .proxy-node-type-label {
    font-size: 9px;
    color: #76808C;
}
button.proxy-node-card.proxy-node-card-active .proxy-node-type-label {
    color: #E0B0B8;
}
.delay-pill {
    background-color: #23282F;
    border: 1px solid #303742;
    border-radius: 8px;
    padding: 1px 6px;
    font-size: 9px;
    font-weight: bold;
}
.delay-pill:hover {
    background-color: #333A44;
    border-color: #444E5C;
}
.delay-pill label {
    font-size: 9px;
    font-weight: bold;
    color: #8B949E;
}
.delay-pill.delay-good {
    background-color: rgba(25, 135, 84, 0.22);
    border-color: rgba(52, 211, 153, 0.35);
}
.delay-pill.delay-good label {
    color: #34D399;
}
.delay-pill.delay-medium {
    background-color: rgba(245, 158, 11, 0.22);
    border-color: rgba(251, 191, 36, 0.35);
}
.delay-pill.delay-medium label {
    color: #FBBF24;
}
.delay-pill.delay-bad {
    background-color: rgba(220, 53, 69, 0.24);
    border-color: rgba(248, 113, 113, 0.40);
}
.delay-pill.delay-bad label {
    color: #F87171;
}
.delay-pill.delay-testing {
    background-color: rgba(85, 116, 137, 0.25);
    border-color: rgba(137, 164, 184, 0.35);
}
.delay-pill.delay-testing label {
    color: #89A4B8;
}
button.proxy-node-card.proxy-node-card-active .delay-pill {
    background-color: #FFFFFF;
    border-color: #FFFFFF;
}
button.proxy-node-card.proxy-node-card-active .delay-pill:hover {
    background-color: #F8EDEF;
    border-color: #F8EDEF;
}
button.proxy-node-card.proxy-node-card-active .delay-pill label {
    color: #8B3647;
    font-weight: bold;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-good label {
    color: #198754;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-medium label {
    color: #B47300;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-bad label {
    color: #DC3545;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-testing label {
    color: #557489;
}

/* 代理集合卡片 */
.proxy-provider-card {
    background-color: #1F242B;
    border: 1px solid #2B333E;
    border-radius: 8px;
    padding: 8px 12px;
    margin-bottom: 8px;
}
.proxy-provider-card-expanded {
    background-color: #252C35;
    border-color: #3D4857;
}
.provider-traffic-label {
    font-size: 10.5px;
    color: #89A4B8;
}
.provider-expire-label {
    font-size: 10.5px;
    color: #E5A93C;
}
.provider-traffic-bar trough {
    background-color: #262D36;
    border-radius: 3px;
}
.provider-traffic-bar progress {
    background-color: #557489;
    border-radius: 3px;
}
.provider-traffic-bar.provider-traffic-bar-high progress {
    background-color: #DC3545;
}

/* 运行指标标签 (暗色) */
.metric-label {
    font-size: 11px;
    color: #8B949E;
}
.metric-value {
    font-size: 11px;
    font-weight: bold;
    color: #FFFFFF;
}

/* 暗色滚动条 */
scrollbar trough {
    background-color: #171A1E;
}
scrollbar slider {
    background-color: #2F3946;
    border-radius: 4px;
}
scrollbar slider:hover {
    background-color: #435163;
}
.proxy-group-grid-wrap {
    background-color: #252C35;
    border-bottom-left-radius: 8px;
    border-bottom-right-radius: 8px;
}
.nodes-empty-box {
    background-color: transparent;
}
.nodes-empty-title {
    font-size: 16px;
    font-weight: bold;
    color: #EF4444;
}
.nodes-empty-sub {
    font-size: 13px;
    color: #8B949E;
}
dialog.msgbox-dialog, .msgbox-dialog, dialog.msgbox-dialog .dialog-vbox {
    background-color: #ECEAE4;
}
.msgbox-body-title {
    font-size: 13px;
    font-weight: bold;
    color: #2D3339;
}
.msgbox-body-desc {
    font-size: 12px;
    color: #52585E;
}
.msgbox-footer {
    background-color: #ECEAE4;
    border-top: none;
}
button.msgbox-btn {
    border-radius: 10px;
    padding: 4px 12px;
    min-height: 36px;
    background-image: none;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12);
}
button.msgbox-btn label {
    color: #FFFFFF;
    font-weight: bold;
    font-size: 12px;
}
button.msgbox-btn label.btn-lbl-en {
    opacity: 0.85;
}
button.msgbox-btn image,
button.msgbox-btn:hover image,
button.msgbox-btn:active image,
button.msgbox-btn:hover label,
button.msgbox-btn:active label {
    color: #FFFFFF;
}
button.msgbox-btn-stop {
    background-color: #923D4D;
    border: 1px solid #752E3B;
}
button.msgbox-btn-stop:hover {
    background-color: #A24557;
}
button.msgbox-btn-keep {
    background-color: #527B5C;
    border: 1px solid #3F6146;
}
button.msgbox-btn-keep:hover {
    background-color: #5D8B68;
}
button.msgbox-btn-cancel {
    background-color: #B87B3B;
    border: 1px solid #94602B;
}
button.msgbox-btn-cancel:hover {
    background-color: #C78744;
}
"""

# ============================================================
#  代码编辑器弹窗 (用于 DNS / Hosts)
# ============================================================

# ============================================================
#  微型 Web 服务器 (用于手机端扫码配置)
# ============================================================
import http.server
import socketserver

WEB_PORT = 18080

class SubscriptionConfigHandler(http.server.BaseHTTPRequestHandler):
    def get_config_yaml_path(self):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(base_dir, "config", "config.yaml")

    def read_urls(self):
        urls = ["", "", "", ""]
        cfg_dir = os.path.dirname(self.get_config_yaml_path())
        yaml_file = self.get_config_yaml_path()
        if os.path.exists(yaml_file):
            try:
                with open(yaml_file, "r", encoding="utf-8") as f:
                    content = f.read()
                u3 = extract_subscription_urls(content)
                urls[0], urls[1], urls[2] = u3[0], u3[1], u3[2]
                m_native = re.search(r'# \[NATIVE_URL\]\s*(.*)', content)
                if m_native:
                    urls[3] = m_native.group(1).strip()
            except Exception:
                pass
        if not urls[3]:
            try:
                sp = os.path.join(cfg_dir, "settings.json")
                if os.path.exists(sp):
                    with open(sp, "r", encoding="utf-8") as f:
                        urls[3] = (json.load(f).get("NativeUrl") or "").strip()
            except Exception:
                pass
        return urls

    def write_urls(self, urls):
        yaml_file = self.get_config_yaml_path()
        cfg_dir = os.path.dirname(yaml_file)
        if not os.path.exists(yaml_file):
            return False
        try:
            u3 = [
                (urls[0] if len(urls) > 0 else "").strip(),
                (urls[1] if len(urls) > 1 else "").strip(),
                (urls[2] if len(urls) > 2 else "").strip(),
            ]
            if not save_subscription_urls_to_yaml(cfg_dir, u3):
                return False
            sp = os.path.join(cfg_dir, "settings.json")
            if os.path.exists(sp):
                try:
                    with open(sp, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    data["urls"] = u3
                    if len(urls) > 3 and urls[3] is not None:
                        data["NativeUrl"] = urls[3].strip()
                    with open(sp, "w", encoding="utf-8") as f:
                        json.dump(data, f, indent=4, ensure_ascii=False)
                except Exception:
                    pass
            return True
        except Exception as e:
            log_app_error("SubscriptionConfigHandler.write_urls", e)
            return False

    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type', 'text/html; charset=utf-8')
        self.end_headers()
        urls = self.read_urls()
        
        html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
    <title>Dekisugi 订阅配置 / Subscription Settings</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: #f3f4f6;
            margin: 0;
            padding: 24px 16px 40px 16px;
            color: #111827;
            -webkit-tap-highlight-color: transparent;
        }}
        .header {{
            max-width: 500px;
            margin: 0 auto 20px auto;
            text-align: center;
        }}
        .brand-title {{
            font-size: 24px;
            font-weight: 800;
            color: #4f46e5;
            letter-spacing: -0.5px;
            margin: 0;
        }}
        .brand-sub {{
            font-size: 13px;
            color: #6b7280;
            margin-top: 4px;
        }}
        .card {{
            background: #ffffff;
            padding: 22px 20px;
            border-radius: 14px;
            box-shadow: 0 1px 4px rgba(0,0,0,0.06), 0 4px 12px rgba(0,0,0,0.03);
            max-width: 500px;
            margin: 0 auto 20px auto;
            border: 1px solid #e5e7eb;
        }}
        .card-header {{
            margin-top: 0;
            margin-bottom: 16px;
            padding-bottom: 10px;
            border-bottom: 1px solid #f3f4f6;
        }}
        .header-zh {{
            font-size: 17px;
            font-weight: 700;
            color: #1f2937;
            display: block;
        }}
        .header-en {{
            font-size: 11px;
            font-weight: 500;
            color: #9ca3af;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            display: block;
            margin-top: 2px;
        }}
        label {{
            display: block;
            margin-top: 14px;
        }}
        .lbl-zh {{
            font-size: 14px;
            font-weight: 600;
            color: #374151;
            display: block;
        }}
        .lbl-en {{
            font-size: 11px;
            font-weight: 400;
            color: #9ca3af;
            display: block;
            margin-top: 1px;
        }}
        input[type="text"] {{
            width: 100%;
            padding: 12px 14px;
            margin-top: 6px;
            border: 1px solid #d1d5db;
            border-radius: 8px;
            font-size: 14px;
            background-color: #f9fafb;
            color: #111827;
            outline: none;
            transition: all 0.2s ease;
        }}
        input[type="text"]:focus {{
            background-color: #ffffff;
            border-color: #4f46e5;
            box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.15);
        }}
        button {{
            margin-top: 22px;
            width: 100%;
            padding: 12px 16px;
            background: linear-gradient(135deg, #4f46e5 0%, #4338ca 100%);
            color: #ffffff;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            box-shadow: 0 2px 6px rgba(79, 70, 229, 0.28);
            transition: all 0.15s ease;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
        }}
        button:active {{
            transform: scale(0.99);
            background: #3730a3;
        }}
        .btn-zh {{
            font-size: 15px;
            font-weight: 600;
            line-height: 1.2;
        }}
        .btn-en {{
            font-size: 11px;
            font-weight: 400;
            opacity: 0.85;
            margin-top: 2px;
            line-height: 1.2;
        }}
        .notice {{
            max-width: 500px;
            margin: 20px auto 0 auto;
            text-align: center;
            padding: 12px 16px;
            background: #eef2ff;
            border-radius: 10px;
            border: 1px solid #e0e7ff;
        }}
        .notice-zh {{
            font-size: 12px;
            font-weight: 600;
            color: #4338ca;
        }}
        .notice-en {{
            font-size: 11px;
            color: #6366f1;
            margin-top: 3px;
        }}
    </style>
</head>
<body>
    <div class="header">
        <h1 class="brand-title">Dekisugi</h1>
        <div class="brand-sub">节点订阅配置 / Subscription Settings</div>
    </div>

    <div class="card">
        <div class="card-header">
            <span class="header-zh">增强模式订阅地址修改</span>
            <span class="header-en">Enhanced Mode Subscription URLs</span>
        </div>
        <form method="POST">
            <input type="hidden" name="action" value="save_enhanced">
            
            <label>
                <span class="lbl-zh">主要地址 (1.Main)</span>
                <span class="lbl-en">1.Main url</span>
            </label>
            <input type="text" name="u1" value="{html.escape(urls[0], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">
            
            <label>
                <span class="lbl-zh">备用地址 (2.Back)</span>
                <span class="lbl-en">2.Back url</span>
            </label>
            <input type="text" name="u2" value="{html.escape(urls[1], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">
            
            <label>
                <span class="lbl-zh">额外地址 (3.Extra)</span>
                <span class="lbl-en">3.Extra url</span>
            </label>
            <input type="text" name="u3" value="{html.escape(urls[2], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">
            
            <button type="submit">
                <span class="btn-zh">保存地址修改</span>
                <span class="btn-en">Save URLs</span>
            </button>
        </form>
    </div>

    <div class="card">
        <div class="card-header">
            <span class="header-zh">原生模式地址拉取</span>
            <span class="header-en">Original Mode Subscription</span>
        </div>
        <form method="POST">
            <input type="hidden" name="action" value="pull_native">
            
            <label>
                <span class="lbl-zh">订阅地址</span>
                <span class="lbl-en">Subscription URL</span>
            </label>
            <input type="text" name="native" value="{html.escape(urls[3], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">
            
            <button type="submit">
                <span class="btn-zh">拉取原生配置</span>
                <span class="btn-en">Pull Original Config</span>
            </button>
        </form>
    </div>

    <div class="notice">
        <div class="notice-zh">💡 提示：保存后请在设备（Steam Deck / PC）上面板中重启核心生效。</div>
        <div class="notice-en">Note: After saving, please restart the core service on your device to apply changes.</div>
    </div>
</body>
</html>'''
        self.wfile.write(html.encode("utf-8"))

    def do_POST(self):
        length = int(self.headers['Content-Length'])
        post_data = self.rfile.read(length).decode('utf-8')
        qs = urllib.parse.parse_qs(post_data)
        
        action = qs.get('action', [''])[0]
        
        u1 = qs.get('u1', [''])[0]
        u2 = qs.get('u2', [''])[0]
        u3 = qs.get('u3', [''])[0]
        native = qs.get('native', [''])[0]
        
        status_icon = "✅"
        if action == "save_enhanced":
            # We must preserve the old native url if they didn't submit it in this form
            old_urls = self.read_urls()
            old_native = old_urls[3] if len(old_urls) >= 4 else ""
            success = self.write_urls([u1, u2, u3, old_native])
            if success:
                msg_zh = "保存成功！请在设备上重启核心生效"
                msg_en = "Saved successfully! Please restart service on the device to apply."
                status_icon = "✅"
            else:
                msg_zh = "保存失败！请检查 config.yaml 文件权限"
                msg_en = "Failed to save! Please check file permissions of config.yaml."
                status_icon = "❌"
        elif action == "pull_native":
            old_urls = self.read_urls()
            old_u1 = old_urls[0] if len(old_urls) >= 1 else ""
            old_u2 = old_urls[1] if len(old_urls) >= 2 else ""
            old_u3 = old_urls[2] if len(old_urls) >= 3 else ""
            
            self.write_urls([old_u1, old_u2, old_u3, native])
            if native:
                success, err_detail = download_and_wash_native_config(native)
                if success:
                    msg_zh = "原生配置拉取并通过 mihomo -t 校验！请在设备上切换或重启生效"
                    msg_en = "Original config fetched and verified! Restart/switch on device to apply."
                    status_icon = "✅"
                else:
                    msg_zh = f"拉取或校验失败：{html.escape(err_detail)}"
                    msg_en = "Fetch or mihomo -t validation failed, please check network or URL."
                    status_icon = "⚠️"
            else:
                msg_zh = "订阅地址不能为空！"
                msg_en = "Subscription URL cannot be empty!"
                status_icon = "⚠️"
        else:
            success = self.write_urls([u1, u2, u3, native])
            if success:
                msg_zh = "保存成功！"
                msg_en = "Saved successfully!"
                status_icon = "✅"
            else:
                msg_zh = "保存失败！"
                msg_en = "Failed to save!"
                status_icon = "❌"
            
        self.send_response(200)
        self.send_header('Content-type', 'text/html; charset=utf-8')
        self.end_headers()
        
        html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
    <title>Dekisugi - 处理结果 / Result</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: #f3f4f6;
            margin: 0;
            padding: 40px 16px;
            color: #111827;
            text-align: center;
        }}
        .card {{
            background: #ffffff;
            padding: 32px 24px;
            border-radius: 14px;
            box-shadow: 0 1px 4px rgba(0,0,0,0.06), 0 4px 12px rgba(0,0,0,0.03);
            max-width: 460px;
            margin: 0 auto;
            border: 1px solid #e5e7eb;
        }}
        .status-icon {{
            font-size: 42px;
            margin-bottom: 16px;
            line-height: 1;
        }}
        .msg-zh {{
            font-size: 17px;
            font-weight: 700;
            color: #1f2937;
            margin-bottom: 6px;
        }}
        .msg-en {{
            font-size: 13px;
            color: #6b7280;
            margin-bottom: 24px;
            line-height: 1.4;
        }}
        .back-btn {{
            display: inline-flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 10px 36px;
            background: linear-gradient(135deg, #4f46e5 0%, #4338ca 100%);
            color: #ffffff;
            text-decoration: none;
            border-radius: 8px;
            box-shadow: 0 2px 6px rgba(79, 70, 229, 0.28);
            transition: all 0.15s ease;
        }}
        .back-btn:active {{
            transform: scale(0.98);
            background: #3730a3;
        }}
        .back-zh {{
            font-size: 15px;
            font-weight: 600;
            line-height: 1.2;
        }}
        .back-en {{
            font-size: 11px;
            font-weight: 400;
            opacity: 0.85;
            margin-top: 2px;
            line-height: 1.2;
        }}
    </style>
</head>
<body>
    <div class="card">
        <div class="status-icon">{status_icon}</div>
        <div class="msg-zh">{msg_zh}</div>
        <div class="msg-en">{msg_en}</div>
        <a href="/" class="back-btn">
            <span class="back-zh">返回配置页面</span>
            <span class="back-en">Back to Settings</span>
        </a>
    </div>
</body>
</html>'''
        self.wfile.write(html.encode("utf-8"))

def start_web_server():
    try:
        class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer): pass
        server = ThreadingHTTPServer(('0.0.0.0', WEB_PORT), SubscriptionConfigHandler)
        server.serve_forever()
    except OSError:
        # Address already in use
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


class CodeEditorDialog(Gtk.Dialog):
    def __init__(self, parent, title, initial_text, restore_callback, save_callback):
        vis_parent = parent if (parent and parent.get_visible()) else None
        super().__init__(title=title, transient_for=vis_parent, flags=0)
        if vis_parent:
            self.set_destroy_with_parent(True)
            self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
        else:
            self.set_position(Gtk.WindowPosition.CENTER)
        self.set_modal(True)
        
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.set_title(title)
        hb.get_style_context().add_class("titlebar")
        self.set_titlebar(hb)
        self.hb = hb
        hb.show_all()
        
        self.set_default_size(600, 500)
        self.set_border_width(4)
        self.get_style_context().add_class("editor-window")
        
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", False)
        self.restore_callback = restore_callback
        self.save_callback = save_callback

        content_area = self.get_content_area()
        content_area.set_spacing(0)

        overlay = Gtk.Overlay()
        content_area.pack_start(overlay, True, True, 0)

        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

        if HAS_GTKSOURCE:
            self.buffer = GtkSource.Buffer()
            manager = GtkSource.LanguageManager.get_default()
            language = manager.get_language("yaml")
            if language:
                self.buffer.set_language(language)

            style_manager = GtkSource.StyleSchemeManager.get_default()
            scheme = style_manager.get_scheme("classic")
            if scheme:
                self.buffer.set_style_scheme(scheme)

            self.textview = GtkSource.View.new_with_buffer(self.buffer)
            self.textview.set_show_line_numbers(True)
            self.textview.set_auto_indent(True)
            self.textview.set_highlight_current_line(True)
            self.textview.set_insert_spaces_instead_of_tabs(True)
            self.textview.set_tab_width(2)
        else:
            self.buffer = Gtk.TextBuffer()
            self.textview = Gtk.TextView.new_with_buffer(self.buffer)

        self.textview.set_wrap_mode(Gtk.WrapMode.NONE)
        font_desc = Pango.FontDescription.from_string("Monospace 11")
        self.textview.modify_font(font_desc)
        self.textview.get_style_context().add_class("editor-textview")

        self.buffer.set_text(initial_text)

        scrolled.add(self.textview)
        main_box.pack_start(scrolled, True, True, 0)

        btn_box = Gtk.Box(spacing=2)
        btn_box.set_halign(Gtk.Align.CENTER)

        sg = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)

        btn_save = Gtk.Button()
        btn_save.get_style_context().add_class("btn-primary")
        btn_save.connect("clicked", self._on_save)
        sg.add_widget(btn_save)

        box_save = Gtk.Box(spacing=3)
        box_save.set_halign(Gtk.Align.CENTER)
        box_save.pack_start(make_boxed_btn_image("document-save-symbolic", 18), False, False, 0)
        lbl_save = Gtk.Label(label=_T("保存", is_placeholder=True))
        lbl_save.set_margin_top(0)
        lbl_save.set_margin_bottom(0)
        box_save.pack_start(lbl_save, False, False, 0)
        btn_save.add(box_save)

        btn_restore = Gtk.Button()
        btn_restore.get_style_context().add_class("btn-danger")
        btn_restore.connect("clicked", self._on_restore)
        sg.add_widget(btn_restore)

        box_restore = Gtk.Box(spacing=3)
        box_restore.set_halign(Gtk.Align.CENTER)
        box_restore.pack_start(make_boxed_btn_image("edit-undo-symbolic", 18), False, False, 0)
        lbl_restore = Gtk.Label(label=_T("还原", is_placeholder=True))
        lbl_restore.set_margin_top(0)
        lbl_restore.set_margin_bottom(0)
        box_restore.pack_start(lbl_restore, False, False, 0)
        btn_restore.add(box_restore)

        btn_box.pack_start(btn_save, False, False, 0)
        btn_box.pack_start(btn_restore, False, False, 0)

        main_box.pack_start(btn_box, False, False, 0)
        overlay.add(main_box)

        # 浮动气泡通知 (Toast)
        self.toast_revealer = Gtk.Revealer()
        self.toast_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        self.toast_revealer.set_halign(Gtk.Align.CENTER)
        self.toast_revealer.set_valign(Gtk.Align.END)
        self.toast_revealer.set_margin_bottom(48)

        toast_box = Gtk.Box()
        toast_box.get_style_context().add_class("toast-box")
        self.toast_label = Gtk.Label()
        self.toast_label.get_style_context().add_class("toast-label")
        toast_box.pack_start(self.toast_label, True, True, 0)
        self.toast_revealer.add(toast_box)
        self.toast_revealer.set_reveal_child(False)

        overlay.add_overlay(self.toast_revealer)
        self.show_all()

    def show_toast(self, msg):
        self.toast_label.set_text(msg)
        self.toast_revealer.set_reveal_child(True)
        GLib.timeout_add(2200, lambda: self.toast_revealer.set_reveal_child(False))

    def _on_restore(self, btn):
        text = self.restore_callback()
        if text is not None:
            self.buffer.set_text(text)
            self.show_toast("🔄 Default configuration restored")

    def _on_save(self, btn):
        text = self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), True)
        try:
            self.save_callback(text, dialog=self)
        except TypeError:
            self.save_callback(text)
            self.show_toast("✅ Configuration saved successfully")


def _hex_to_rgb(hex_str):
    h = hex_str.lstrip("#")
    return tuple(int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4))


def attach_dialog_to_parent(dialog, parent):
    """Attach dialog transiently when parent is visible so dialogs follow main window."""
    vis_parent = None
    if parent is not None:
        try:
            if isinstance(parent, Gtk.Window) and parent.get_visible():
                vis_parent = parent
        except Exception:
            vis_parent = None
    if vis_parent is not None:
        dialog.set_transient_for(vis_parent)
        dialog.set_destroy_with_parent(True)
        dialog.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
    else:
        dialog.set_position(Gtk.WindowPosition.CENTER)
    dialog.set_modal(True)
    dialog.set_resizable(False)
    try:
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.set_title(dialog.get_title() or "")
        hb.get_style_context().add_class("titlebar")
        hb.show_all()
        dialog.set_titlebar(hb)
    except Exception:
        pass
    return vis_parent


def draw_vector_badge(cr, icon_type, size=44):
    """Draw 44x44 Morandi circular pure-vector badge using Cairo geometry matching CenterMsgBox.cs."""
    styles = {
        "warning": ("#FBF2E9", "#ECD8C5", "#B87B3B"),
        "error": ("#F8EBEB", "#E5D0D0", "#A33D4F"),
        "question": ("#EEF2F6", "#D5DFE8", "#465463"),
        "info": ("#EBF3EE", "#D2E4D8", "#348A5D"),
    }
    bg_hex, border_hex, fg_hex = styles.get(icon_type or "info", styles["info"])
    scale = size / 44.0
    cr.save()
    cr.scale(scale, scale)

    # Outer 40x40 circle centered at (22, 22)
    cr.arc(22.0, 22.0, 20.0, 0, 2.0 * math.pi)
    cr.set_source_rgb(*_hex_to_rgb(bg_hex))
    cr.fill_preserve()
    cr.set_source_rgb(*_hex_to_rgb(border_hex))
    cr.set_line_width(1.2)
    cr.stroke()

    cr.set_source_rgb(*_hex_to_rgb(fg_hex))
    cx = 22.0
    if icon_type == "warning":
        cr.set_line_width(2.0)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(cx, 11.5)
        cr.line_to(cx - 10.5, 30.0)
        cr.line_to(cx + 10.5, 30.0)
        cr.close_path()
        cr.stroke()
        cr.move_to(cx, 17.5)
        cr.line_to(cx, 23.0)
        cr.stroke()
        cr.arc(cx, 27.15, 1.15, 0, 2.0 * math.pi)
        cr.fill()
    elif icon_type == "error":
        cr.set_line_width(2.2)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(16.0, 16.0)
        cr.line_to(28.0, 28.0)
        cr.move_to(28.0, 16.0)
        cr.line_to(16.0, 28.0)
        cr.stroke()
    elif icon_type == "question":
        cr.set_line_width(2.0)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.save()
        cr.translate(cx, 17.0)
        cr.scale(5.5, 5.0)
        cr.arc(0.0, 0.0, 1.0, math.pi, 2.0 * math.pi)
        cr.restore()
        cr.line_to(22.0, 20.5)
        cr.line_to(22.0, 23.0)
        cr.stroke()
        cr.arc(cx, 27.35, 1.15, 0, 2.0 * math.pi)
        cr.fill()
    else:  # info / success checkmark
        cr.set_line_width(2.2)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.move_to(15.0, 22.5)
        cr.line_to(19.5, 27.0)
        cr.line_to(29.0, 16.5)
        cr.stroke()
    cr.restore()


def _make_bilingual_dialog_btn(zh_label, en_label, style_class, min_w=114, icon_name=None):
    btn = Gtk.Button()
    btn.get_style_context().add_class("msgbox-btn")
    btn.get_style_context().add_class(style_class)
    btn.set_size_request(min_w, 38)

    hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    hbox.set_halign(Gtk.Align.CENTER)
    hbox.set_valign(Gtk.Align.CENTER)

    if icon_name:
        img = make_boxed_btn_image(icon_name, 20)
        hbox.pack_start(img, False, False, 0)

    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    vbox.set_valign(Gtk.Align.CENTER)
    lz = Gtk.Label(label=zh_label)
    lz.get_style_context().add_class("btn-lbl-zh")
    lz.set_xalign(0.0)
    le = Gtk.Label(label=en_label)
    le.get_style_context().add_class("btn-lbl-en")
    le.set_xalign(0.0)
    vbox.pack_start(lz, False, False, 0)
    vbox.pack_start(le, False, False, 0)
    hbox.pack_start(vbox, False, False, 0)
    btn.add(hbox)
    return btn


class CenterMsgBox(Gtk.Dialog):
    """Morandi centered dialog with 4-state Cairo pure-vector badge and bilingual boxed buttons."""

    def __init__(self, parent, message, title="Notice", buttons="ok", icon_type="info"):
        super().__init__(title=title, flags=0)
        self.get_style_context().add_class("msgbox-dialog")
        attach_dialog_to_parent(self, parent)
        self.set_default_size(430, -1)
        self._result = "cancel"

        ca = self.get_content_area()
        ca.set_spacing(0)
        ca.set_border_width(0)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.set_margin_start(24)
        body.set_margin_end(24)
        body.set_margin_top(22)
        body.set_margin_bottom(22)

        badge_da = Gtk.DrawingArea()
        badge_da.set_size_request(44, 44)
        badge_da.set_valign(Gtk.Align.CENTER)
        badge_da.connect("draw", lambda _w, cr: draw_vector_badge(cr, icon_type, 44))
        body.pack_start(badge_da, False, False, 0)

        lbl = Gtk.Label(label=message or "")
        lbl.get_style_context().add_class("msgbox-body-title")
        lbl.set_xalign(0.0)
        lbl.set_line_wrap(True)
        lbl.set_max_width_chars(46)
        lbl.set_valign(Gtk.Align.CENTER)
        body.pack_start(lbl, True, True, 0)
        ca.pack_start(body, True, True, 0)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.get_style_context().add_class("msgbox-footer")
        footer.set_margin_top(8)
        footer.set_margin_bottom(10)
        footer.set_margin_start(16)
        footer.set_margin_end(16)
        spacer = Gtk.Box()
        footer.pack_start(spacer, True, True, 0)

        def _finish(val):
            self._result = val
            self.response(Gtk.ResponseType.OK if val in ("ok", "yes") else Gtk.ResponseType.CANCEL)

        if buttons == "yesno":
            btn_yes = _make_bilingual_dialog_btn("是", "Yes", "msgbox-btn-stop", 105, "object-select-symbolic")
            btn_yes.connect("clicked", lambda _: _finish("yes"))
            btn_no = _make_bilingual_dialog_btn("否", "No", "msgbox-btn-cancel", 105, "window-close-symbolic")
            btn_no.connect("clicked", lambda _: _finish("no"))
            footer.pack_start(btn_yes, False, False, 0)
            footer.pack_start(btn_no, False, False, 0)
            self._default_val = "no"
        elif buttons == "okcancel":
            btn_ok = _make_bilingual_dialog_btn("确定", "Confirm", "msgbox-btn-stop", 116, "object-select-symbolic")
            btn_ok.connect("clicked", lambda _: _finish("ok"))
            btn_cancel = _make_bilingual_dialog_btn("取消", "Cancel", "msgbox-btn-cancel", 116, "window-close-symbolic")
            btn_cancel.connect("clicked", lambda _: _finish("cancel"))
            footer.pack_start(btn_ok, False, False, 0)
            footer.pack_start(btn_cancel, False, False, 0)
            self._default_val = "cancel"
        else:
            btn_ok = _make_bilingual_dialog_btn("确定", "Confirm", "msgbox-btn-stop", 116, "object-select-symbolic")
            btn_ok.connect("clicked", lambda _: _finish("ok"))
            footer.pack_start(btn_ok, False, False, 0)
            self._result = "ok"
            self._default_val = "ok"

        ca.pack_start(footer, False, False, 0)
        self.connect("delete-event", lambda *_: (_finish(self._default_val), True)[1])
        self.show_all()

    @classmethod
    def show(cls, parent, message, title="Notice", buttons="ok", icon="info"):
        dlg = cls(parent, message, title=title, buttons=buttons, icon_type=icon)
        dlg.run()
        res = dlg._result
        dlg.destroy()
        return res

    @classmethod
    def show_info(cls, parent, message, title="成功 / Success"):
        return cls.show(parent, message, title=title, buttons="ok", icon="info")

    @classmethod
    def show_warning(cls, parent, message, title="提示 / Notice"):
        return cls.show(parent, message, title=title, buttons="ok", icon="warning")

    @classmethod
    def show_error(cls, parent, message, title="错误 / Error"):
        return cls.show(parent, message, title=title, buttons="ok", icon="error")

    @classmethod
    def show_ok_cancel(cls, parent, message, title="确认 / Confirm", icon="warning"):
        return cls.show(parent, message, title=title, buttons="okcancel", icon=icon)


class ExitConfirmDialog(Gtk.Dialog):
    """3-choice bilingual exit confirmation matching ExitConfirmDialog.cs."""

    def __init__(self, parent):
        super().__init__(title="退出确认 / Exit Confirmation", flags=0)
        self.get_style_context().add_class("msgbox-dialog")
        attach_dialog_to_parent(self, parent)
        self.set_default_size(486, -1)
        self._action = "cancel"

        ca = self.get_content_area()
        ca.set_spacing(0)
        ca.set_border_width(0)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.set_margin_start(24)
        body.set_margin_end(24)
        body.set_margin_top(22)
        body.set_margin_bottom(20)

        badge_da = Gtk.DrawingArea()
        badge_da.set_size_request(44, 44)
        badge_da.set_valign(Gtk.Align.CENTER)
        badge_da.connect("draw", lambda _w, cr: draw_vector_badge(cr, "question", 44))
        body.pack_start(badge_da, False, False, 0)

        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        lbl_title = Gtk.Label(label="代理核心正在运行 / Proxy Core is Active")
        lbl_title.get_style_context().add_class("msgbox-body-title")
        lbl_title.set_xalign(0.0)
        lbl_desc = Gtk.Label(label="退出前是否停止代理服务，还是保持其在后台继续运行？\nStop the proxy service before exiting, or keep it running?")
        lbl_desc.get_style_context().add_class("msgbox-body-desc")
        lbl_desc.set_xalign(0.0)
        lbl_desc.set_line_wrap(True)
        tbox.pack_start(lbl_title, False, False, 0)
        tbox.pack_start(lbl_desc, False, False, 0)
        body.pack_start(tbox, True, True, 0)
        ca.pack_start(body, True, True, 0)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.get_style_context().add_class("msgbox-footer")
        footer.set_homogeneous(True)
        footer.set_margin_top(8)
        footer.set_margin_bottom(10)
        footer.set_margin_start(20)
        footer.set_margin_end(20)

        def _pick(act):
            self._action = act
            self.response(Gtk.ResponseType.OK)

        btn_stop = _make_bilingual_dialog_btn("停止退出", "Stop & Exit", "msgbox-btn-stop", 138, "media-playback-stop-symbolic")
        btn_stop.connect("clicked", lambda _: _pick("stop_and_exit"))
        btn_keep = _make_bilingual_dialog_btn("保持运行", "Keep Running", "msgbox-btn-keep", 142, "media-playback-start-symbolic")
        btn_keep.connect("clicked", lambda _: _pick("keep_and_exit"))
        btn_cancel = _make_bilingual_dialog_btn("取消", "Cancel", "msgbox-btn-cancel", 122, "window-close-symbolic")
        btn_cancel.connect("clicked", lambda _: _pick("cancel"))

        footer.pack_start(btn_stop, True, True, 0)
        footer.pack_start(btn_keep, True, True, 0)
        footer.pack_start(btn_cancel, True, True, 0)
        ca.pack_start(footer, False, False, 0)
        self.connect("delete-event", lambda *_: (_pick("cancel"), True)[1])
        self.show_all()

    @classmethod
    def show(cls, parent):
        dlg = cls(parent)
        dlg.run()
        act = dlg._action
        dlg.destroy()
        return act


class UpdateService:
    """In-app self-updater with AVX2 dual-package selection, SHA-256 verification, and non-destructive config migration."""

    RELEASES_PAGE_URL = "https://github.com/cyuumi/dekisugi/releases/latest"

    @staticmethod
    def is_cpu_avx2_supported():
        return is_cpu_avx2_supported()

    @staticmethod
    def should_prefer_compatible_package(base_dir=BASE_DIR):
        if not is_cpu_avx2_supported():
            return True
        bin_path = os.path.join(base_dir, "bin", "mihomo")
        if detect_core_goamd64(bin_path) == "v1":
            return True
        compat = check_core_cpu_compatibility(base_dir, force_refresh=False)
        if compat and not compat.get("is_compatible", True):
            return True
        return False

    @staticmethod
    def get_update_api_url():
        override = (os.environ.get("DEKISUGI_UPDATE_URL") or os.environ.get("DEKISUGIWIN_UPDATE_URL") or "").strip()
        if override:
            parsed = urllib.parse.urlparse(override)
            is_local = parsed.hostname in ("127.0.0.1", "localhost", "::1")
            if parsed.scheme == "https" or (parsed.scheme == "http" and is_local):
                return override
            raise ValueError("Invalid update URL scheme (HTTPS required for remote hosts)")
        return "https://api.github.com/repos/cyuumi/dekisugi/releases/latest"

    @staticmethod
    def _parse_ver_tuple(ver_str):
        nums = [int(x) for x in re.findall(r'\d+', str(ver_str or "0"))]
        while len(nums) < 3:
            nums.append(0)
        return tuple(nums[:4])

    @staticmethod
    def _select_best_asset(assets, avx2_supported):
        candidates = []
        for a in assets or []:
            if not isinstance(a, dict):
                continue
            name = (a.get("name") or "")
            url = (a.get("browser_download_url") or "")
            if not name or not url:
                continue
            low = name.lower()
            if not (low.endswith(".tar.gz") or low.endswith(".tgz") or low.endswith(".zip")):
                continue
            score = 0
            if "linux" in low:
                score += 40
            elif "win" in low:
                score -= 100
            if "amd64" in low or "x86_64" in low:
                score += 20
            is_compat = ("compatible" in low or "v1" in low)
            if avx2_supported:
                score += (-25 if is_compat else 25)
            else:
                score += (30 if is_compat else -25)
            candidates.append((score, a))
        if not candidates:
            return None
        candidates.sort(key=lambda x: x[0], reverse=True)
        return candidates[0][1]

    @staticmethod
    def _resolve_expected_sha256(target_asset, assets, proxy_port):
        digest = str(target_asset.get("digest") or "")
        m = re.match(r'^sha256:([0-9a-fA-F]{64})$', digest.strip())
        if m:
            return m.group(1).lower()
        tname = (target_asset.get("name") or "").lower()
        for a in assets or []:
            aname = (a.get("name") or "").lower()
            aurl = a.get("browser_download_url") or ""
            if not aurl:
                continue
            if aname == tname + ".sha256" or aname in ("checksums.txt", "sha256sums.txt", "sha256sums"):
                raw = _http_request_with_fallback(
                    aurl,
                    use_proxy_first=_is_core_process_alive(),
                    proxy_port=proxy_port,
                    headers={"Accept": "text/plain"},
                    timeout=10,
                ).decode("utf-8", errors="ignore")
                for line in raw.splitlines():
                    hm = re.search(r'\b([0-9a-fA-F]{64})\b', line)
                    if hm and (aname == tname + ".sha256" or tname in line.lower()):
                        return hm.group(1).lower()
        return ""

    @staticmethod
    def _safe_extract_archive(archive_path, extract_root):
        os.makedirs(extract_root, exist_ok=True)
        real_root = os.path.realpath(extract_root)
        low = archive_path.lower()
        if low.endswith(".zip"):
            with zipfile.ZipFile(archive_path, "r") as zf:
                for member in zf.infolist():
                    dest = os.path.realpath(os.path.join(real_root, member.filename))
                    if not (dest == real_root or dest.startswith(real_root + os.sep)):
                        raise ValueError(f"Unsafe archive path detected: {member.filename}")
                zf.extractall(real_root)
        elif low.endswith(".tar.gz") or low.endswith(".tgz"):
            with tarfile.open(archive_path, "r:gz") as tf:
                for member in tf.getmembers():
                    dest = os.path.realpath(os.path.join(real_root, member.name))
                    if not (dest == real_root or dest.startswith(real_root + os.sep)):
                        raise ValueError(f"Unsafe tar path detected: {member.name}")
                tf.extractall(real_root)
        else:
            raise ValueError("Unsupported package format (expected .tar.gz or .zip)")

    @staticmethod
    def _migrate_and_apply_files(extract_root, base_dir, set_progress):
        src_root = extract_root
        entries = [e for e in os.listdir(src_root) if e not in ("__MACOSX",)]
        if len(entries) == 1 and os.path.isdir(os.path.join(src_root, entries[0])):
            src_root = os.path.join(src_root, entries[0])

        set_progress(92, "正在迁移用户订阅与设置... / Migrating settings...", "正在保留订阅地址、TUN 状态与节点记忆...\nPreserving subscription URLs, TUN mode, and cache.db...")
        cfg_dir = os.path.join(base_dir, "config")
        old_cfg_path = os.path.join(cfg_dir, "config.yaml")
        new_default_src = os.path.join(src_root, "config", "default.yaml")
        new_cfg_src = os.path.join(src_root, "config", "config.yaml")
        template_src = new_default_src if os.path.exists(new_default_src) else new_cfg_src

        if os.path.exists(old_cfg_path) and template_src and os.path.exists(template_src):
            shutil.copy2(old_cfg_path, old_cfg_path + ".bak")
            with open(old_cfg_path, "r", encoding="utf-8") as f:
                old_raw = f.read()
            saved_urls = extract_subscription_urls(old_raw)
            saved_secret = extract_secret_from_yaml(old_raw)
            saved_controller = extract_external_controller_from_yaml(old_raw)
            m_tun = re.search(r'(?m)^tun:\s*\r?\n((?:[ \t]+.*\r?\n?)*)', old_raw)
            saved_tun = bool(m_tun and re.search(r'(?im)^[ \t]*enable:\s*true\b', m_tun.group(1)))
            m_mode = re.search(r'(?im)^mode:\s*([^\s#]+)', old_raw)
            saved_mode = m_mode.group(1).strip() if m_mode else "rule"

            with open(template_src, "r", encoding="utf-8") as tf:
                merged = tf.read().replace("\r\n", "\n")
            merged = apply_subscription_slots_state(merged, saved_urls[0], saved_urls[1], saved_urls[2])
            merged = update_yaml_tun_enable(merged, saved_tun)
            merged = re.sub(r'(?im)^mode:\s*[^\s#]+', f"mode: {saved_mode}", merged, count=1)
            if saved_secret:
                merged = update_yaml_secret(merged, saved_secret)
            if saved_controller:
                merged = update_yaml_external_controller(merged, saved_controller)

            # Non-empty guard: never overwrite user config if any previously non-empty URL went missing
            check_urls = extract_subscription_urls(merged)
            for idx in range(3):
                if saved_urls[idx] and check_urls[idx] != saved_urls[idx]:
                    raise RuntimeError("Aborting migration: non-empty subscription URL verification failed!")
            os.makedirs(cfg_dir, exist_ok=True)
            with open(old_cfg_path, "w", encoding="utf-8", newline="\n") as wf:
                wf.write(merged)

        set_progress(96, "正在更新核心与静态组件... / Updating components...", "正在替换脚本、规则集与 WebUI（保留 cache.db / original.yaml / settings.json）...\nUpdating files while preserving user data...")
        protected_rel = {
            os.path.normpath("config/config.yaml"),
            os.path.normpath("config/original.yaml"),
            os.path.normpath("config/settings.json"),
            os.path.normpath("config/cache.db"),
        }
        protected_prefixes = (
            os.path.normpath("config/proxies") + os.sep,
            os.path.normpath("config/log") + os.sep,
        )
        for root, _dirs, files in os.walk(src_root):
            for fname in files:
                src_f = os.path.join(root, fname)
                rel = os.path.normpath(os.path.relpath(src_f, src_root))
                if rel in protected_rel or rel.startswith(protected_prefixes):
                    continue
                dst_f = os.path.join(base_dir, rel)
                os.makedirs(os.path.dirname(dst_f), exist_ok=True)
                if os.path.exists(dst_f):
                    try:
                        os.replace(dst_f, dst_f + ".old")
                    except Exception:
                        pass
                shutil.copy2(src_f, dst_f)
                if rel.endswith(".py") or rel.startswith("bin" + os.sep):
                    os.chmod(dst_f, 0o755)

    @classmethod
    def check_for_updates(cls, win):
        win._toast("⏳ Checking for updates...")
        def worker():
            try:
                api_url = cls.get_update_api_url()
                pport = get_configured_proxy_port(win.base_dir)
                raw = _http_request_with_fallback(
                    api_url,
                    use_proxy_first=_is_core_process_alive(),
                    proxy_port=pport,
                    headers={"Accept": "application/vnd.github+json", "User-Agent": f"Dekisugi/{APP_VERSION}"},
                    timeout=10,
                )
                release = json.loads(raw.decode("utf-8", errors="ignore"))
                remote_ver = (release.get("tag_name") or "").strip()
                notes = (release.get("body") or "No release notes provided.").strip()
                if not remote_ver or cls._parse_ver_tuple(remote_ver) <= cls._parse_ver_tuple(APP_VERSION):
                    def _up_to_date():
                        if hasattr(win, "btn_nav_update") and win.btn_nav_update:
                            win.btn_nav_update.set_red_dot(False)
                        CenterMsgBox.show_info(
                            win,
                            f"当前已是最新版本 ({APP_VERSION})。\n\nYou are already using the latest version ({APP_VERSION}).",
                            title="已是最新版 / Up to Date",
                        )
                        return False
                    GLib.idle_add(_up_to_date)
                    return

                avx2 = not cls.should_prefer_compatible_package(win.base_dir)
                assets = release.get("assets") or []
                asset = cls._select_best_asset(assets, avx2)
                if not asset:
                    def _no_asset():
                        CenterMsgBox.show_warning(
                            win,
                            f"发现新版本 {remote_ver}，但未找到适配当前架构的下载包。\nNew version {remote_ver} found, but no compatible Linux archive asset is attached.",
                            title="检查更新 / Check Update",
                        )
                        return False
                    GLib.idle_add(_no_asset)
                    return

                dl_url = asset.get("browser_download_url", "")
                expected_sha = cls._resolve_expected_sha256(asset, assets, pport)
                GLib.idle_add(lambda: cls._show_changelog_dialog(win, remote_ver, notes, dl_url, expected_sha, asset.get("name", ""), avx2) or False)
            except Exception as ex:
                log_app_error("UpdateService.check_for_updates", ex)
                err_msg = format_http_error(ex)
                GLib.idle_add(lambda: CenterMsgBox.show_error(win, f"检查更新失败：\nFailed to check for updates:\n\n{err_msg}", title="检查更新失败 / Update Check Failed") and False)

        threading.Thread(target=worker, daemon=True).start()

    @classmethod
    def _show_changelog_dialog(cls, win, remote_ver, notes, dl_url, expected_sha, asset_name, avx2):
        dlg = Gtk.Dialog(title=f"发现新版本 / New Version {remote_ver}", flags=0)
        dlg.get_style_context().add_class("msgbox-dialog")
        attach_dialog_to_parent(dlg, win)
        dlg.set_default_size(480, 340)

        ca = dlg.get_content_area()
        ca.set_spacing(10)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        top.set_margin_start(20); top.set_margin_end(20); top.set_margin_top(16)
        badge = Gtk.DrawingArea()
        badge.set_size_request(44, 44)
        badge.connect("draw", lambda _w, cr: draw_vector_badge(cr, "info", 44))
        top.pack_start(badge, False, False, 0)

        hdr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        arch_tag = "Standard (AVX2)" if avx2 else "Compatible (v1)"
        l1 = Gtk.Label(label=f"发现新版本 {remote_ver} (当前 {APP_VERSION}) / New Version {remote_ver}")
        l1.get_style_context().add_class("msgbox-body-title")
        l1.set_xalign(0.0)
        l2 = Gtk.Label(label=f"目标架构 / Target Package: {arch_tag} · {asset_name}")
        l2.get_style_context().add_class("msgbox-body-desc")
        l2.set_xalign(0.0)
        hdr.pack_start(l1, False, False, 0)
        hdr.pack_start(l2, False, False, 0)
        top.pack_start(hdr, True, True, 0)
        ca.pack_start(top, False, False, 0)

        sw = Gtk.ScrolledWindow()
        sw.set_margin_start(20); sw.set_margin_end(20)
        sw.set_vexpand(True)
        tv = Gtk.TextView()
        tv.set_editable(False)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        tv.get_buffer().set_text(notes)
        sw.add(tv)
        ca.pack_start(sw, True, True, 0)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        footer.get_style_context().add_class("msgbox-footer")
        footer.set_margin_start(20); footer.set_margin_end(20); footer.set_margin_top(6); footer.set_margin_bottom(12)
        spacer = Gtk.Box()
        footer.pack_start(spacer, True, True, 0)

        choice = {"run": False}
        btn_later = _make_bilingual_dialog_btn("稍后", "Remind later", "msgbox-btn-cancel", 136, "appointment-soon-symbolic")
        btn_later.connect("clicked", lambda _: dlg.response(Gtk.ResponseType.CANCEL))
        btn_now = _make_bilingual_dialog_btn("立即更新", "Update & Restart", "msgbox-btn-keep", 158, "software-update-available-symbolic")
        def _accept(_b):
            choice["run"] = True
            dlg.response(Gtk.ResponseType.OK)
        btn_now.connect("clicked", _accept)
        footer.pack_start(btn_later, False, False, 0)
        footer.pack_start(btn_now, False, False, 0)
        ca.pack_start(footer, False, False, 0)
        dlg.show_all()
        dlg.run()
        dlg.destroy()

        if not choice["run"]:
            if hasattr(win, "btn_nav_update") and win.btn_nav_update:
                win.btn_nav_update.set_red_dot(True)
            return False

        if hasattr(win, "btn_nav_update") and win.btn_nav_update:
            win.btn_nav_update.set_red_dot(False)
        cls._run_progress_update(win, dl_url, expected_sha, asset_name)
        return False

    @classmethod
    def _run_progress_update(cls, win, dl_url, expected_sha, asset_name):
        dlg = Gtk.Dialog(title="正在更新 / Updating Dekisugi", flags=0)
        dlg.get_style_context().add_class("msgbox-dialog")
        attach_dialog_to_parent(dlg, win)
        dlg.set_default_size(440, 175)
        dlg.set_deletable(False)

        ca = dlg.get_content_area()
        ca.set_spacing(10)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_start(22); box.set_margin_end(22); box.set_margin_top(18); box.set_margin_bottom(18)

        lbl_stage = Gtk.Label(label="正在连接更新服务器... / Connecting to server...")
        lbl_stage.get_style_context().add_class("msgbox-body-title")
        lbl_stage.set_xalign(0.0)
        box.pack_start(lbl_stage, False, False, 0)

        pbar = Gtk.ProgressBar()
        pbar.get_style_context().add_class("update-progress-bar")
        pbar.set_fraction(0.02)
        box.pack_start(pbar, False, False, 0)

        lbl_sub = Gtk.Label(label="准备下载更新包...\nPreparing package download...")
        lbl_sub.get_style_context().add_class("msgbox-body-desc")
        lbl_sub.set_xalign(0.0)
        lbl_sub.set_line_wrap(True)
        box.pack_start(lbl_sub, False, False, 0)
        ca.pack_start(box, True, True, 0)
        dlg.show_all()

        def set_progress(pct, main_txt, sub_txt):
            def _apply():
                pbar.set_fraction(max(0.0, min(1.0, pct / 100.0)))
                lbl_stage.set_text(main_txt)
                lbl_sub.set_text(sub_txt)
                return False
            GLib.idle_add(_apply)

        def worker():
            temp_root = os.path.join(win.base_dir, "temp_update")
            archive_path = os.path.join(temp_root, asset_name or "update_pkg.tar.gz")
            extract_root = os.path.join(temp_root, "extracted")
            try:
                if os.path.exists(temp_root):
                    shutil.rmtree(temp_root, ignore_errors=True)
                os.makedirs(temp_root, exist_ok=True)
                set_progress(4, "正在下载最新更新包... / Downloading update package...", "正在建立安全 TLS 连接...\nEstablishing TLS connection...")

                pport = get_configured_proxy_port(win.base_dir)
                proxy_url = f"http://127.0.0.1:{pport}"
                strategies = ([{"http": proxy_url, "https": proxy_url}, {}] if _is_core_process_alive() else [{}, {"http": proxy_url, "https": proxy_url}])
                ctx = ssl.create_default_context()
                downloaded = False
                last_ex = None
                for proxies in strategies:
                    try:
                        opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies), urllib.request.HTTPSHandler(context=ctx))
                        req = urllib.request.Request(dl_url, headers={"User-Agent": f"Dekisugi/{APP_VERSION}"})
                        sha256 = hashlib.sha256()
                        total_bytes = 0
                        with opener.open(req, timeout=30) as resp:
                            try:
                                total_bytes = int(resp.headers.get("Content-Length") or "0")
                            except Exception:
                                total_bytes = 0
                            read_bytes = 0
                            with open(archive_path, "wb") as wf:
                                while True:
                                    chunk = resp.read(65536)
                                    if not chunk:
                                        break
                                    wf.write(chunk)
                                    sha256.update(chunk)
                                    read_bytes += len(chunk)
                                    if total_bytes > 0:
                                        pct = 5 + int((read_bytes / total_bytes) * 58)
                                        set_progress(pct, "正在下载最新更新包... / Downloading...", f"已下载 / Downloaded: {read_bytes / (1024*1024):.1f} MB / {total_bytes / (1024*1024):.1f} MB")
                        actual_sha = sha256.hexdigest().lower()
                        downloaded = True
                        break
                    except Exception as ex:
                        last_ex = ex
                if not downloaded:
                    raise last_ex or RuntimeError("Download failed")

                set_progress(64, "正在校验更新包完整性... / Verifying integrity...", "正在核对 SHA-256 校验和...\nChecking SHA-256 checksum...")
                if not expected_sha:
                    try:
                        os.remove(archive_path)
                    except Exception:
                        pass
                    raise RuntimeError("安全校验失败：官方发布未提供 SHA-256 哈希，已中止更新！\nSecurity Check Failed: Missing SHA-256 digest! Update aborted.")
                if actual_sha != expected_sha.lower():
                    try:
                        os.remove(archive_path)
                    except Exception:
                        pass
                    raise RuntimeError("安全校验失败：下载包 SHA-256 哈希值与官方发布不一致，已中止更新！\nSecurity Check Failed: SHA-256 hash mismatch! Update aborted.")

                set_progress(70, "正在停止核心进程... / Stopping core engine...", "正在释放端口与 TUN 设备并恢复系统代理...\nReleasing ports, TUN device, and system proxy...")
                was_running = _is_core_process_alive()
                if was_running:
                    graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=True)

                set_progress(82, "正在解压更新包... / Extracting update package...", "正在校验路径并解压核心组件...\nVerifying archive paths and extracting...")
                cls._safe_extract_archive(archive_path, extract_root)
                cls._migrate_and_apply_files(extract_root, win.base_dir, set_progress)
                set_progress(100, "更新完成，正在重启... / Update complete!", "全部就绪，即将自动重启应用...\nAll set, restarting application now...")
                time.sleep(0.4)

                def _restart_app():
                    dlg.destroy()
                    if was_running:
                        try:
                            run_user_systemctl(["start", "dekisugi-core"], check=False)
                        except Exception:
                            pass
                    os.execv(sys.executable, [sys.executable] + sys.argv)
                GLib.idle_add(_restart_app)
            except Exception as ex:
                log_app_error("UpdateService._run_progress_update", ex)
                err_msg = format_http_error(ex)
                def _fail():
                    dlg.destroy()
                    CenterMsgBox.show_error(win, f"更新失败 / Update Failed:\n\n{err_msg}", title="更新失败 / Update Failed")
                    return False
                GLib.idle_add(_fail)

        threading.Thread(target=worker, daemon=True).start()
        dlg.run()

# ============================================================
#  主窗口
# ============================================================

class GamepadController:
    """A simple background thread to read /dev/input/js* and simulate GTK focus movements."""
    def __init__(self, window):
        self.window = window
        self.running = True
        
        # We need state to prevent continuous trigger when axis is held
        self.axis_state = {}
        import time
        self._last_btn_time = {}
        self._last_axis_time = 0.0
        
        # 连续长按加速度定时器与状态
        self._hold_timer = None
        self._held_direction = None
        self._hold_start_time = 0.0
        self._hold_step_delay = 0.20
        
        import threading
        self.thread = threading.Thread(target=self._poll_joystick, daemon=True)
        self.thread.start()

    def _start_hold_repeat(self, direction):
        import time
        self._held_direction = direction
        self._hold_start_time = time.time()
        self._hold_step_delay = 0.20
        self._schedule_next_hold_step()

    def _stop_hold_repeat(self):
        from gi.repository import GLib
        if self._hold_timer:
            GLib.source_remove(self._hold_timer)
            self._hold_timer = None
        self._held_direction = None

    def _schedule_next_hold_step(self):
        from gi.repository import GLib
        if not self._held_direction:
            return
        ms = int(max(25, self._hold_step_delay * 1000))
        self._hold_timer = GLib.timeout_add(ms, self._on_hold_step)

    def _on_hold_step(self):
        if not self._held_direction:
            return False
        import time
        self.window.navigate_focus(self._held_direction)
        # 加速度：延迟从 200ms 快速递减至 25ms (平滑加速)
        held_time = time.time() - self._hold_start_time
        self._hold_step_delay = max(0.025, 0.20 * (0.85 ** (held_time * 5)))
        self._schedule_next_hold_step()
        return False
        
    def _poll_joystick(self):
        import glob
        import struct
        from gi.repository import GLib, Gtk
        
        # Find first joystick
        js_devices = glob.glob('/dev/input/js*')
        if not js_devices:
            return
            
        try:
            with open(js_devices[0], 'rb') as f:
                while self.running:
                    evbuf = f.read(8)
                    if evbuf:
                        t, value, type_, number = struct.unpack('IhBB', evbuf)
                        
                        if type_ & 0x01: # button
                            if value == 1: # press
                                GLib.idle_add(self._handle_button, number, 1)
                            elif value == 0: # release
                                GLib.idle_add(self._handle_button, number, 0)
                                
                        elif type_ & 0x02: # axis
                            threshold = 16000
                            # Only trigger once per cross of threshold
                            is_active = abs(value) > threshold
                            last_state = self.axis_state.get(number, False)
                            
                            if is_active and not last_state:
                                self.axis_state[number] = True
                                GLib.idle_add(self._handle_axis, number, value, 1)
                            elif not is_active and last_state:
                                self.axis_state[number] = False
                                GLib.idle_add(self._handle_axis, number, value, 0)
        except Exception as e:
            pass

    def _handle_button(self, btn_num, state=1):
        if state == 0:
            if btn_num in (11, 12, 13, 14):
                self._stop_hold_repeat()
            return

        import time
        now = time.time()
        if now - self._last_btn_time.get(btn_num, 0.0) < 0.15:
            return
        self._last_btn_time[btn_num] = now

        # A button is usually 0, B is 1, X is 2, Y is 3
        if btn_num == 0:
            self.window.trigger_confirm()
        elif btn_num == 1:
            self.window.trigger_back()
        elif btn_num == 3: # Y button (Speed test)
            if hasattr(self.window, 'trigger_speed_test'):
                self.window.trigger_speed_test()
        elif btn_num == 4: # LB / L1
            if hasattr(self.window, '_on_nav_panel'):
                self.window._on_nav_panel(None)
        elif btn_num == 5: # RB / R1
            if hasattr(self.window, '_on_nav_nodes'):
                self.window._on_nav_nodes(None)
        elif btn_num == 11: # D-Pad Up
            self.window.navigate_focus('up')
            self._start_hold_repeat('up')
        elif btn_num == 12: # D-Pad Down
            self.window.navigate_focus('down')
            self._start_hold_repeat('down')
        elif btn_num == 13: # D-Pad Left
            self.window.navigate_focus('left')
        elif btn_num == 14: # D-Pad Right
            self.window.navigate_focus('right')

    def _handle_axis(self, axis_num, value, state=1):
        if state == 0:
            self._stop_hold_repeat()
            return

        import time
        now = time.time()
        if now - self._last_axis_time < 0.14:
            return
        self._last_axis_time = now

        direction = None
        if axis_num == 0: # L-Stick X
            direction = 'left' if value < -16000 else ('right' if value > 16000 else None)
        elif axis_num == 1: # L-Stick Y
            direction = 'up' if value < -16000 else ('down' if value > 16000 else None)
        elif axis_num == 6: # D-Pad Hat X
            direction = 'left' if value < 0 else ('right' if value > 0 else None)
        elif axis_num == 7: # D-Pad Hat Y
            direction = 'up' if value < 0 else ('down' if value > 0 else None)
            
        if direction:
            self.window.navigate_focus(direction)
            if direction in ('down', 'up'):
                self._start_hold_repeat(direction)

# ============================================================
#  节点管理面板辅助组件与引擎 (Bazzite / Linux GTK3)
# ============================================================

SVG_DASHBOARD = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2 5a2 2 0 0 1 2-2h6v18H4a2 2 0 0 1-2-2zm12-2h6a2 2 0 0 1 2 2v5h-8zm0 11h8v5a2 2 0 0 1-2 2h-6z"/></svg>'
SVG_NODES = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 36 36"><path fill="{COLOR}" d="M10.5 34.29L2 29.39v-9.81l8.5-4.9l8.5 4.9v9.81ZM4 28.23L10.5 32l6.5-3.77v-7.49L10.5 17L4 20.74Z"/><path fill="{COLOR}" d="m25.5 34.29l-8.5-4.9v-9.81l8.5-4.9l8.5 4.9v9.81ZM19 28.23L25.5 32l6.5-3.77v-7.49L25.5 17L19 20.74Z"/><path fill="{COLOR}" d="m18 21.32l-8.5-4.9V6.61l8.5-4.9l8.5 4.9v9.81Zm-6.5-6.06L18 19l6.5-3.75V7.77L18 4l-6.5 3.77Z"/><path fill="none" d="M0 0h36v36H0z"/></svg>'
SVG_WEBUI = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 6H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6m-7 1l9-9m-5 0h5v5"/></svg>'
SVG_UPDATE = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M20 11A8.1 8.1 0 0 0 4.5 9M4 5v4h4m-4 4a8.1 8.1 0 0 0 15.5 2m.5 4v-4h-4"/></svg>'
SVG_GAMEPAD = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 12h4m-2-2v4m7-1h.01M18 11h.01M5.5 7h13A3.5 3.5 0 0 1 22 10.5l-1 6A3 3 0 0 1 18 19a2.8 2.8 0 0 1-2.2-1.1l-1.3-1.4h-5l-1.3 1.4A2.8 2.8 0 0 1 6 19a3 3 0 0 1-3-2.5l-1-6A3.5 3.5 0 0 1 5.5 7Z"/></svg>'
SVG_LIGHTNING = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24"><path fill="{COLOR}" d="M13 2L3 14h8l-2 8l10-12h-8z"/></svg>'
SVG_CHEVRON_DOWN = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="m6 9 6 6 6-6"/></svg>'
SVG_CHEVRON_UP = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="m18 15-6-6-6 6"/></svg>'
SVG_REFRESH = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M20 11A8.1 8.1 0 0 0 4.5 9M4 5v4h4m-4 4a8.1 8.1 0 0 0 15.5 2m.5 4v-4h-4"/></svg>'
SVG_WIN_MINIMIZE = '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12"><path fill="none" stroke="{COLOR}" stroke-width="1.2" stroke-linecap="round" d="M2 6.5h8"/></svg>'
SVG_WIN_CLOSE = '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12"><path fill="none" stroke="{COLOR}" stroke-width="1.2" stroke-linecap="round" d="M2.5 2.5l7 7m0-7l-7 7"/></svg>'

_SVG_PIXBUF_CACHE = {}
_SVG_SURFACE_CACHE = {}

def _get_ui_scale_factor(widget=None):
    """Resolve active integer UI scale factor (1 on 1x displays, >=2 on HiDPI) safely."""
    try:
        if widget is not None and hasattr(widget, "get_scale_factor"):
            sf = int(widget.get_scale_factor() or 1)
            if sf > 1:
                return sf
        disp = Gdk.Display.get_default()
        if disp is not None:
            mon = disp.get_primary_monitor() or (disp.get_monitor(0) if disp.get_n_monitors() > 0 else None)
            if mon is not None:
                return max(1, int(mon.get_scale_factor() or 1))
    except Exception:
        pass
    return 1

def get_svg_icon_color():
    settings = Gtk.Settings.get_default()
    if settings and settings.get_property("gtk-application-prefer-dark-theme"):
        return "#A0AAB6"
    return "#787E86"

def render_svg_pixbuf(svg_template, color_hex, size=21):
    key = (svg_template, color_hex, size)
    if key in _SVG_PIXBUF_CACHE:
        return _SVG_PIXBUF_CACHE[key]
    try:
        raw_svg = svg_template.replace("{COLOR}", color_hex)
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.set_size(size, size)
        loader.write(raw_svg.encode("utf-8"))
        loader.close()
        pix = loader.get_pixbuf()
        _SVG_PIXBUF_CACHE[key] = pix
        return pix
    except Exception:
        return None

def render_svg_surface(svg_template, color_hex, size=21, scale_factor=None):
    """Render SVG into a HiDPI-aware Cairo image surface at physical resolution (size * scale_factor)."""
    sf = max(1, int(scale_factor or _get_ui_scale_factor()))
    key = (svg_template, color_hex, size, sf)
    if key in _SVG_SURFACE_CACHE:
        return _SVG_SURFACE_CACHE[key]
    pix = render_svg_pixbuf(svg_template, color_hex, size * sf)
    if pix is None:
        return None
    try:
        surf = Gdk.cairo_surface_create_from_pixbuf(pix, sf, None)
        _SVG_SURFACE_CACHE[key] = surf
        return surf
    except Exception:
        return None


# ============================================================
#  Steam GameMode 快捷方式管理 & 莫兰迪 4 件套封面生成 (零外部依赖)
# ============================================================

def _get_steam_userdata_config_dirs():
    """Return existing Steam userdata/<uid>/config directories for non-zero numeric Steam users."""
    import glob
    dirs = []
    root = os.path.expanduser("~/.local/share/Steam/userdata")
    if not os.path.isdir(root):
        return dirs
    for uid_dir in sorted(glob.glob(os.path.join(root, "*"))):
        uid = os.path.basename(uid_dir)
        if uid.isdigit() and uid != "0":
            cfg = os.path.join(uid_dir, "config")
            if os.path.isdir(cfg):
                dirs.append(cfg)
    return dirs

def _parse_vdf_map(data: bytes, idx: int):
    """Parse a binary VDF map starting at idx until 0x08 terminator."""
    import struct
    out = {}
    n = len(data)
    while idx < n:
        tag = data[idx]
        idx += 1
        if tag == 0x08:
            break
        end_k = data.find(b"\x00", idx)
        if end_k < 0:
            break
        key = data[idx:end_k].decode("utf-8", errors="replace")
        idx = end_k + 1
        if tag == 0x00:
            val, idx = _parse_vdf_map(data, idx)
            out[key] = val
        elif tag == 0x01:
            end_v = data.find(b"\x00", idx)
            if end_v < 0:
                val = data[idx:].decode("utf-8", errors="replace")
                idx = n
            else:
                val = data[idx:end_v].decode("utf-8", errors="replace")
                idx = end_v + 1
            out[key] = val
        elif tag == 0x02:
            if idx + 4 <= n:
                out[key] = struct.unpack_from("<I", data, idx)[0]
                idx += 4
            else:
                idx = n
        elif tag == 0x03:
            if idx + 4 <= n:
                out[key] = struct.unpack_from("<f", data, idx)[0]
                idx += 4
            else:
                idx = n
        elif tag == 0x07:
            if idx + 8 <= n:
                out[key] = struct.unpack_from("<Q", data, idx)[0]
                idx += 8
            else:
                idx = n
        else:
            break
    return out, idx

def _parse_shortcuts_vdf(data: bytes) -> list:
    """Parse Steam shortcuts.vdf binary bytes into a list of shortcut dicts."""
    if not data:
        return []
    root_map, _ = _parse_vdf_map(data, 0)
    sc_map = root_map.get("shortcuts")
    if not isinstance(sc_map, dict):
        return []
    items = []
    def _sort_key(k):
        return (0, int(k)) if str(k).isdigit() else (1, str(k))
    for k in sorted(sc_map.keys(), key=_sort_key):
        v = sc_map[k]
        if isinstance(v, dict):
            items.append(v)
    return items

def _serialize_vdf_entries(mapping: dict) -> bytes:
    """Serialize a dict recursively to Steam binary VDF payload (without trailing 0x08)."""
    import struct
    chunks = []
    for key, val in mapping.items():
        kbytes = str(key).encode("utf-8", errors="replace") + b"\x00"
        if isinstance(val, dict):
            chunks.append(b"\x00" + kbytes + _serialize_vdf_entries(val) + b"\x08")
        elif isinstance(val, int):
            chunks.append(b"\x02" + kbytes + struct.pack("<I", int(val) & 0xFFFFFFFF))
        elif isinstance(val, float):
            chunks.append(b"\x03" + kbytes + struct.pack("<f", val))
        else:
            vbytes = str("" if val is None else val).encode("utf-8", errors="replace") + b"\x00"
            chunks.append(b"\x01" + kbytes + vbytes)
    return b"".join(chunks)

def _serialize_shortcuts_vdf(shortcuts: list) -> bytes:
    """Serialize a list of shortcut dicts back to Steam shortcuts.vdf binary format."""
    sc_map = {str(i): entry for i, entry in enumerate(shortcuts)}
    return _serialize_vdf_entries({"shortcuts": sc_map}) + b"\x08"

def _is_dekisugi_shortcut(entry: dict) -> bool:
    """Return True if a shortcuts.vdf entry represents Dekisugi."""
    if not isinstance(entry, dict):
        return False
    app_name = str(entry.get("AppName") or entry.get("appname") or "").strip().lower()
    if app_name in ("dekisugi", "dekisugi proxy") or app_name.startswith("dekisugi"):
        return True
    for field in ("Exe", "LaunchOptions", "StartDir"):
        val = str(entry.get(field) or "").lower()
        if "dekisugi.py" in val:
            return True
    return False

def _compute_steam_shortcut_appid(exe: str, app_name: str) -> int:
    """Compute unsigned 32-bit Steam shortcut AppID from Exe and AppName."""
    import zlib
    return (zlib.crc32((exe + app_name).encode("utf-8")) | 0x80000000) & 0xFFFFFFFF

def _find_dekisugi_steam_shortcuts() -> list:
    """Return [(config_dir, unsigned_appid, entry)] for all matching Dekisugi entries across Steam users."""
    found = []
    for cfg_dir in _get_steam_userdata_config_dirs():
        vdf_path = os.path.join(cfg_dir, "shortcuts.vdf")
        if not os.path.exists(vdf_path):
            continue
        try:
            with open(vdf_path, "rb") as f:
                entries = _parse_shortcuts_vdf(f.read())
            for entry in entries:
                if _is_dekisugi_shortcut(entry):
                    appid = entry.get("appid")
                    if not isinstance(appid, int) or appid <= 0:
                        appid = _compute_steam_shortcut_appid(
                            str(entry.get("Exe") or ""),
                            str(entry.get("AppName") or entry.get("appname") or "Dekisugi"),
                        )
                    found.append((cfg_dir, int(appid) & 0xFFFFFFFF, entry))
        except Exception:
            pass
    return found

def _is_steam_client_running() -> bool:
    """Check via /proc whether the Steam desktop/GameMode client process is currently alive."""
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/comm", "r", errors="ignore") as f:
                if f.read().strip() == "steam":
                    return True
        except OSError:
            pass
    return False

def _write_shortcut_directly_to_vdf(config_dir: str, script_path: str, icon_path: str) -> int:
    """Add Dekisugi shortcut directly to shortcuts.vdf when Steam is offline; return unsigned appid."""
    vdf_path = os.path.join(config_dir, "shortcuts.vdf")
    entries = []
    if os.path.exists(vdf_path):
        try:
            with open(vdf_path, "rb") as f:
                entries = _parse_shortcuts_vdf(f.read())
        except Exception:
            entries = []
    for entry in entries:
        if _is_dekisugi_shortcut(entry):
            appid = entry.get("appid")
            if isinstance(appid, int) and appid > 0:
                return int(appid) & 0xFFFFFFFF
            return _compute_steam_shortcut_appid(
                str(entry.get("Exe") or ""),
                str(entry.get("AppName") or entry.get("appname") or "Dekisugi"),
            )

    exe_val = f'"{sys.executable}"'
    app_name = "Dekisugi"
    appid = _compute_steam_shortcut_appid(exe_val, app_name)
    new_entry = {
        "appid": appid,
        "AppName": app_name,
        "Exe": exe_val,
        "StartDir": f'"{os.path.dirname(script_path)}"',
        "icon": icon_path,
        "ShortcutPath": "",
        "LaunchOptions": f'"{script_path}"',
        "IsHidden": 0,
        "AllowDesktopConfig": 1,
        "AllowOverlay": 1,
        "openvr": 0,
        "Devkit": 0,
        "DevkitGameID": "",
        "DevkitOverrideAppID": 0,
        "LastPlayTime": 0,
        "FlatpakAppID": "",
        "sortas": "",
        "tags": {},
    }
    entries.append(new_entry)
    os.makedirs(config_dir, exist_ok=True)
    tmp_path = f"{vdf_path}.tmp.{os.getpid()}"
    with open(tmp_path, "wb") as f:
        f.write(_serialize_shortcuts_vdf(entries))
    os.replace(tmp_path, vdf_path)
    return appid


def _sync_existing_steam_shortcut_paths(config_dir: str, script_path: str, icon_path: str) -> bool:
    """Update StartDir/LaunchOptions/icon of an existing Dekisugi entry after folder move without creating a new one."""
    vdf_path = os.path.join(config_dir, "shortcuts.vdf")
    if not os.path.exists(vdf_path):
        return False
    try:
        with open(vdf_path, "rb") as f:
            entries = _parse_shortcuts_vdf(f.read())
    except Exception:
        return False
    changed = False
    target_exe = f'"{sys.executable}"'
    target_dir = f'"{os.path.dirname(script_path)}"'
    target_opts = f'"{script_path}"'
    for entry in entries:
        if _is_dekisugi_shortcut(entry):
            if (
                str(entry.get("Exe") or "") != target_exe
                or str(entry.get("StartDir") or "") != target_dir
                or str(entry.get("LaunchOptions") or "") != target_opts
                or str(entry.get("icon") or "") != icon_path
            ):
                entry["Exe"] = target_exe
                entry["StartDir"] = target_dir
                entry["LaunchOptions"] = target_opts
                entry["icon"] = icon_path
                changed = True
    if not changed:
        return False
    tmp_path = f"{vdf_path}.tmp.{os.getpid()}"
    with open(tmp_path, "wb") as f:
        f.write(_serialize_shortcuts_vdf(entries))
    os.replace(tmp_path, vdf_path)
    return True

def _ensure_cached_icon_256(base_dir: str) -> str:
    """Cache a crisp 256x256 PNG shortcut icon inside config/ and return its path."""
    src_png = os.path.join(base_dir, "dekisugi.png")
    cfg_dir = os.path.join(base_dir, "config")
    out_png = os.path.join(cfg_dir, "dekisugi_icon_256.png")
    try:
        if os.path.exists(out_png) and os.path.getsize(out_png) > 512:
            return out_png
        if not os.path.exists(src_png):
            return src_png
        os.makedirs(cfg_dir, exist_ok=True)
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(src_png, 256, 256, True)
        tmp_out = f"{out_png}.tmp.{os.getpid()}"
        pb.savev(tmp_out, "png", [], [])
        os.replace(tmp_out, out_png)
        return out_png
    except Exception:
        return src_png

def _draw_artwork_pango_text(cr, text, font_str, x, y, width, align_str, color_rgba, letter_spacing=0.0, shadow=False):
    """Render tracked Pango text cleanly via Cairo with optional soft dark shadow."""
    layout = PangoCairo.create_layout(cr)
    desc = Pango.FontDescription.from_string(font_str)
    layout.set_font_description(desc)
    layout.set_text(text, -1)
    if width and width > 0:
        layout.set_width(int(width * Pango.SCALE))
    if align_str == "center":
        layout.set_alignment(Pango.Alignment.CENTER)
    elif align_str == "right":
        layout.set_alignment(Pango.Alignment.RIGHT)
    else:
        layout.set_alignment(Pango.Alignment.LEFT)
    if letter_spacing:
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_letter_spacing_new(int(letter_spacing * Pango.SCALE)))
        layout.set_attributes(attrs)
    PangoCairo.update_layout(cr, layout)

    if shadow:
        cr.save()
        cr.move_to(x, y + 3.0)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.55)
        PangoCairo.show_layout(cr, layout)
        cr.restore()

    cr.save()
    cr.move_to(x, y)
    cr.set_source_rgba(*color_rgba)
    PangoCairo.show_layout(cr, layout)
    cr.restore()
    _, log_rect = layout.get_pixel_extents()
    return log_rect.height

def _draw_artwork_emblem(cr, icon_path, cx, cy, sz, glow_r):
    """Draw soft teal/berry Morandi halo + drop shadow + crisp scaled dekisugi.png emblem."""
    # Ambient teal glow
    glow = cairo.RadialGradient(cx, cy, sz * 0.18, cx, cy, glow_r)
    glow.add_color_stop_rgba(0.0, 0.17, 0.91, 0.84, 0.24)
    glow.add_color_stop_rgba(0.45, 0.57, 0.24, 0.30, 0.10)
    glow.add_color_stop_rgba(1.0, 0.05, 0.08, 0.12, 0.0)
    cr.set_source(glow)
    cr.arc(cx, cy, glow_r, 0, 2 * math.pi)
    cr.fill()

    # Subtle outer translucent ring
    cr.save()
    cr.arc(cx, cy, sz * 0.54, 0, 2 * math.pi)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.10)
    cr.set_line_width(1.6)
    cr.stroke()
    cr.restore()

    # Drop shadow disc
    sh = cairo.RadialGradient(cx, cy + sz * 0.04, sz * 0.35, cx, cy + sz * 0.04, sz * 0.56)
    sh.add_color_stop_rgba(0.0, 0.0, 0.0, 0.0, 0.50)
    sh.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
    cr.set_source(sh)
    cr.arc(cx, cy + sz * 0.04, sz * 0.56, 0, 2 * math.pi)
    cr.fill()

    if icon_path and os.path.exists(icon_path):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(icon_path, sz, sz, True)
            cr.save()
            Gdk.cairo_set_source_pixbuf(cr, pb, cx - pb.get_width() / 2.0, cy - pb.get_height() / 2.0)
            cr.paint()
            cr.restore()
        except Exception:
            pass

def _draw_gradient_pill(cr, x, y, w, h):
    """Draw a sleek rounded teal-to-berry Morandi accent bar."""
    r = h / 2.0
    cr.save()
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, math.pi / 2)
    cr.arc(x + r, y + r, r, math.pi / 2, 3 * math.pi / 2)
    cr.close_path()
    pat = cairo.LinearGradient(x, y, x + w, y)
    pat.add_color_stop_rgba(0.0, 0.22, 0.90, 0.84, 0.95)
    pat.add_color_stop_rgba(0.55, 0.16, 0.72, 0.85, 0.90)
    pat.add_color_stop_rgba(1.0, 0.68, 0.27, 0.35, 0.95)
    cr.set_source(pat)
    cr.fill()
    cr.restore()

def _draw_morandi_backdrop(cr, w, h, focus_x=0.5, focus_y=0.38, include_network_lines=True):
    """Render atmospheric dark-slate Morandi background shared across Steam Grid assets."""
    max_r = math.hypot(w, h) * 0.75
    bg = cairo.RadialGradient(w * focus_x, h * focus_y, min(w, h) * 0.05, w * focus_x, h * focus_y, max_r)
    bg.add_color_stop_rgb(0.0, 0.125, 0.175, 0.235)
    bg.add_color_stop_rgb(0.45, 0.082, 0.106, 0.145)
    bg.add_color_stop_rgb(1.0, 0.043, 0.055, 0.078)
    cr.set_source(bg)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    # Subtle bottom-right berry warmth
    berry = cairo.RadialGradient(w * 0.88, h * 0.88, 10, w * 0.88, h * 0.88, max(w, h) * 0.55)
    berry.add_color_stop_rgba(0.0, 0.573, 0.239, 0.302, 0.18)
    berry.add_color_stop_rgba(1.0, 0.573, 0.239, 0.302, 0.0)
    cr.set_source(berry)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    if include_network_lines:
        cr.save()
        cx, cy = w * focus_x, h * focus_y
        for radius, alpha in ((min(w, h) * 0.34, 0.06), (min(w, h) * 0.50, 0.045), (min(w, h) * 0.68, 0.03)):
            cr.arc(cx, cy, radius, 0, 2 * math.pi)
            cr.set_source_rgba(0.65, 0.85, 0.90, alpha)
            cr.set_line_width(1.2)
            cr.stroke()
        cr.restore()

    # Hairline subtle accent borders
    cr.save()
    cr.rectangle(0, 0, w, 3)
    top_bar = cairo.LinearGradient(0, 0, w, 0)
    top_bar.add_color_stop_rgba(0.0, 0.20, 0.88, 0.82, 0.0)
    top_bar.add_color_stop_rgba(0.5, 0.20, 0.88, 0.82, 0.45)
    top_bar.add_color_stop_rgba(1.0, 0.57, 0.24, 0.30, 0.45)
    cr.set_source(top_bar)
    cr.fill()
    cr.restore()

def _generate_steam_grid_artwork(base_dir: str, grid_dir: str, appid: int, force: bool = False) -> list:
    """Render and atomically write the 4 Steam GameMode Grid assets for the given appid."""
    os.makedirs(grid_dir, exist_ok=True)
    icon_src = os.path.join(base_dir, "dekisugi.png")
    targets = {
        "portrait": os.path.join(grid_dir, f"{appid}p.png"),
        "wide": os.path.join(grid_dir, f"{appid}.png"),
        "hero": os.path.join(grid_dir, f"{appid}_hero.png"),
        "logo": os.path.join(grid_dir, f"{appid}_logo.png"),
    }
    if not force and all(os.path.exists(p) and os.path.getsize(p) > 512 for p in targets.values()):
        return []

    written = []

    def _save_surface(surf, path):
        tmp = f"{path}.tmp.{os.getpid()}.png"
        surf.write_to_png(tmp)
        os.replace(tmp, path)
        written.append(path)

    # 1. Portrait Capsule (600x900)
    if force or not (os.path.exists(targets["portrait"]) and os.path.getsize(targets["portrait"]) > 512):
        w, h = 600, 900
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(surf)
        _draw_morandi_backdrop(cr, w, h, focus_x=0.5, focus_y=0.37, include_network_lines=True)
        _draw_artwork_emblem(cr, icon_src, w * 0.5, 336, 248, 220)
        _draw_artwork_pango_text(cr, "DEKISUGI", "Noto Sans Bold 54px", 0, 520, w, "center", (0.97, 0.98, 0.99, 1.0), letter_spacing=6.5, shadow=True)
        _draw_gradient_pill(cr, (w - 84) / 2.0, 600, 84, 5)
        _draw_artwork_pango_text(cr, "PROXY MANAGER", "Noto Sans SemiBold 19px", 0, 624, w, "center", (0.64, 0.71, 0.78, 0.95), letter_spacing=5.0, shadow=False)
        _save_surface(surf, targets["portrait"])

    # 2. Wide Capsule (920x430)
    if force or not (os.path.exists(targets["wide"]) and os.path.getsize(targets["wide"]) > 512):
        w, h = 920, 430
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(surf)
        _draw_morandi_backdrop(cr, w, h, focus_x=0.25, focus_y=0.5, include_network_lines=True)
        _draw_artwork_emblem(cr, icon_src, 226, h * 0.5, 192, 180)
        tx = 370
        _draw_artwork_pango_text(cr, "DEKISUGI", "Noto Sans Bold 64px", tx, 134, w - tx - 40, "left", (0.97, 0.98, 0.99, 1.0), letter_spacing=6.0, shadow=True)
        _draw_gradient_pill(cr, tx + 2, 224, 92, 5)
        _draw_artwork_pango_text(cr, "STEAMOS PROXY MANAGER", "Noto Sans SemiBold 18px", tx + 2, 248, w - tx - 40, "left", (0.65, 0.72, 0.80, 0.96), letter_spacing=4.2, shadow=False)
        _save_surface(surf, targets["wide"])

    # 3. Hero Banner (1920x620) - pure atmospheric art on right, clean dark space on left for logo overlay
    if force or not (os.path.exists(targets["hero"]) and os.path.getsize(targets["hero"]) > 512):
        w, h = 1920, 620
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(surf)
        _draw_morandi_backdrop(cr, w, h, focus_x=0.76, focus_y=0.48, include_network_lines=True)
        # Additional right-side ambient glow & stylized network constellation nodes
        rx, ry = w * 0.76, h * 0.48
        halo = cairo.RadialGradient(rx, ry, 20, rx, ry, 420)
        halo.add_color_stop_rgba(0.0, 0.17, 0.91, 0.84, 0.20)
        halo.add_color_stop_rgba(0.5, 0.14, 0.45, 0.62, 0.08)
        halo.add_color_stop_rgba(1.0, 0.05, 0.08, 0.12, 0.0)
        cr.set_source(halo)
        cr.arc(rx, ry, 420, 0, 2 * math.pi)
        cr.fill()

        # Network mesh lines & soft glowing nodes on right side (drawn behind the emblem)
        nodes = [(1160, 430), (1280, 145), (1460, 300), (1665, 140), (1775, 425), (1295, 495)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 0), (1, 3), (2, 4)]
        cr.save()
        cr.set_line_width(1.5)
        for a, b in edges:
            x1, y1 = nodes[a]
            x2, y2 = nodes[b]
            cr.move_to(x1, y1)
            cr.line_to(x2, y2)
            cr.set_source_rgba(0.32, 0.92, 0.86, 0.18)
            cr.stroke()
        for nx, ny in nodes:
            if (nx, ny) == (1460, 300):
                continue
            cr.arc(nx, ny, 9.0, 0, 2 * math.pi)
            cr.set_source_rgba(0.35, 0.94, 0.88, 0.12)
            cr.fill()
            cr.arc(nx, ny, 4.5, 0, 2 * math.pi)
            cr.set_source_rgba(0.55, 0.97, 0.92, 0.42)
            cr.fill()
        cr.restore()

        # Crisp, full-opacity Dekisugi emblem in front of the constellation
        _draw_artwork_emblem(cr, icon_src, rx, ry, 288, 260)
        _save_surface(surf, targets["hero"])

    # 4. Transparent Hero Logo (960x260)
    if force or not (os.path.exists(targets["logo"]) and os.path.getsize(targets["logo"]) > 512):
        w, h = 960, 260
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(surf)
        # Soft emblem on left + bold crisp title for overlay legibility
        _draw_artwork_emblem(cr, icon_src, 114, h * 0.5, 148, 110)
        tx = 216
        _draw_artwork_pango_text(cr, "DEKISUGI", "Noto Sans Bold 76px", tx, 56, w - tx - 24, "left", (0.98, 0.99, 1.0, 1.0), letter_spacing=7.0, shadow=True)
        _draw_gradient_pill(cr, tx + 4, 162, 84, 5)
        _draw_artwork_pango_text(cr, "PROXY MANAGER", "Noto Sans SemiBold 21px", tx + 4, 180, w - tx - 24, "left", (0.82, 0.88, 0.94, 0.96), letter_spacing=5.0, shadow=True)
        _save_surface(surf, targets["logo"])

    return written


_SVG_BTN_BOX_FRAME = '<rect x="2.25" y="2.25" width="15.5" height="15.5" rx="3.2" fill="none" stroke="{COLOR}" stroke-width="1.5"/>'

def _boxed_btn_svg(inner_markup):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20">{_SVG_BTN_BOX_FRAME}{inner_markup}</svg>'

BOXED_BTN_ICON_SVGS = {
    "document-save-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M6.0 10.3l2.8 2.8 5.4-5.8"/>'),
    "object-select-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M6.0 10.3l2.8 2.8 5.4-5.8"/>'),
    "edit-undo-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" d="M8.5 6.2L5.7 8.8l2.8 2.6"/><path fill="none" stroke="{COLOR}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" d="M6.2 8.8h5.3a2.6 2.6 0 1 1 0 5.2H8.0"/>'),
    "folder-download-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M10.0 5.6v8.2m-3.5-3.5L10.0 14.0l3.5-3.7"/>'),
    "view-refresh-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" d="M14.0 9.3A4.1 4.1 0 0 0 6.8 7.3M6.3 5.7v2.2h2.2M6.0 10.7a4.1 4.1 0 0 0 7.2 2.0m.5 1.6v-2.2h-2.2"/>'),
    "media-playback-stop-symbolic": _boxed_btn_svg('<rect x="7" y="7" width="6" height="6" rx="1" fill="{COLOR}"/>'),
    "media-playback-start-symbolic": _boxed_btn_svg('<path fill="{COLOR}" d="M8.0 6.3l6.0 3.7-6.0 3.7z"/>'),
    "window-close-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.8" stroke-linecap="round" d="M6.8 6.8l6.4 6.4m0-6.4l-6.4 6.4"/>'),
    "appointment-soon-symbolic": _boxed_btn_svg('<circle cx="10" cy="10" r="4.3" fill="none" stroke="{COLOR}" stroke-width="1.5"/><path fill="none" stroke="{COLOR}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" d="M10 7.5v2.6l1.8 1.1"/>'),
    "software-update-available-symbolic": _boxed_btn_svg('<path fill="{COLOR}" d="M11.0 5.2L6.5 10.8h3.3l-0.8 4.0 4.5-5.6h-3.3z"/>'),
    "application-exit-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" d="M9.2 6.3H6.8v7.4h2.4M11.3 7.8l2.4 2.2-2.4 2.2M13.5 10H8.8"/>'),
}

def _boxed_btn_icon_color(css_class):
    """Resolve foreground hex color matching the button's CSS class."""
    cls = css_class or ""
    if "btn-outline-dark" in cls:
        return "#2D3339"
    if "btn-outline" in cls:
        return "#465463"
    return "#FFFFFF"

def make_boxed_btn_image(icon_name, size=20, color="#FFFFFF"):
    """Build a Gtk.Image rendered from pixel-aligned boxed vector SVGs with HiDPI surface support."""
    svg = BOXED_BTN_ICON_SVGS.get(icon_name)
    if svg:
        surf = render_svg_surface(svg, color, size)
        if surf:
            img = Gtk.Image.new_from_surface(surf)
            img.set_valign(Gtk.Align.CENTER)
            return img
        pix = render_svg_pixbuf(svg, color, size)
        if pix:
            img = Gtk.Image.new_from_pixbuf(pix)
            img.set_valign(Gtk.Align.CENTER)
            return img
    img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
    img.set_pixel_size(size)
    img.set_valign(Gtk.Align.CENTER)
    return img

def set_boxed_btn_image(img_widget, icon_name, size=20, color="#FFFFFF"):
    """Update an existing button Gtk.Image with a pixel-aligned boxed vector SVG surface."""
    svg = BOXED_BTN_ICON_SVGS.get(icon_name)
    if svg:
        surf = render_svg_surface(svg, color, size, scale_factor=_get_ui_scale_factor(img_widget))
        if surf:
            img_widget.set_from_surface(surf)
            return
        pix = render_svg_pixbuf(svg, color, size)
        if pix:
            img_widget.set_from_pixbuf(pix)
            return
    img_widget.set_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
    img_widget.set_pixel_size(size)

class NodeBadgeEngine:
    _RE_EMOJI_1 = re.compile(r'[\U00010000-\U0010FFFF]')
    _RE_EMOJI_2 = re.compile(r'[\u2600-\u27BF\u2B50\u231A-\u23F3\u25A0-\u25FF\u2B05-\u2B07\u2934\u2935\u3297\u3299\u3030\u303D\u00A9\u00AE\u2122]')
    _RE_EMOJI_3 = re.compile(r'[\uFE00-\uFE0F\u200B-\u200D\u200E\u200F\u202A-\u202E]')
    _RE_SPACES = re.compile(r'\s+')
    _CLEAN_CACHE = {}

    @classmethod
    def clean_node_name(cls, name):
        if not name: return ""
        cached = cls._CLEAN_CACHE.get(name)
        if cached is not None:
            return cached
        s = name
        s = cls._RE_EMOJI_1.sub('', s)
        s = cls._RE_EMOJI_2.sub('', s)
        s = cls._RE_EMOJI_3.sub('', s)
        s = cls._RE_SPACES.sub(' ', s).strip()
        if len(cls._CLEAN_CACHE) < 2048:
            cls._CLEAN_CACHE[name] = s
        return s

    _DETECT_CACHE = {}

    @classmethod
    def detect_kind(cls, name, group_type=""):
        key = (name or "", group_type or "")
        cached = cls._DETECT_CACHE.get(key)
        if cached is not None:
            return cached
        t = (group_type or "").upper()
        n = (name or "").lower().strip()
        res = "default"
        if re.search(r'(?:^|[^a-z])jp(?:[^a-z]|$)', n) or any(x in n for x in ["日本", "japan", "tokyo", "osaka"]): res = "japan"
        elif re.search(r'(?:^|[^a-z])hk(?:[^a-z]|$)', n) or any(x in n for x in ["香港", "hongkong", "hong kong"]): res = "hongkong"
        elif re.search(r'(?:^|[^a-z])tw(?:[^a-z]|$)', n) or any(x in n for x in ["台湾", "台北", "taiwan", "taipei"]): res = "taiwan"
        elif re.search(r'(?:^|[^a-z])sg(?:[^a-z]|$)', n) or any(x in n for x in ["狮城", "新加坡", "singapore"]): res = "singapore"
        elif re.search(r'(?:^|[^a-z])us(?:[^a-z]|$)', n) or any(x in n for x in ["美国", "united states", "america"]): res = "unitedstates"
        elif re.search(r'(?:^|[^a-z])kr(?:[^a-z]|$)', n) or any(x in n for x in ["韩国", "首尔", "korea"]): res = "korea"
        elif re.search(r'(?:^|[^a-z])uk(?:[^a-z]|$)', n) or any(x in n for x in ["英国", "伦敦", "united kingdom"]): res = "unitedkingdom"
        elif re.search(r'(?:^|[^a-z])de(?:[^a-z]|$)', n) or any(x in n for x in ["德国", "法兰克福", "germany"]): res = "germany"
        elif re.search(r'(?:^|[^a-z])fr(?:[^a-z]|$)', n) or any(x in n for x in ["法国", "巴黎", "france"]): res = "france"
        elif re.search(r'(?:^|[^a-z])ca(?:[^a-z]|$)', n) or any(x in n for x in ["加拿大", "canada"]): res = "canada"
        elif re.search(r'(?:^|[^a-z])au(?:[^a-z]|$)', n) or any(x in n for x in ["澳大利亚", "澳洲", "悉尼", "australia"]): res = "australia"
        elif "youtube" in n: res = "youtube"
        elif "telegram" in n or re.search(r'(?:^|[^a-z])tg(?:[^a-z]|$)', n): res = "telegram"
        elif "github" in n: res = "github"
        elif "bilibili" in n or "b站" in n: res = "bilibili"
        elif "twitter" in n or n == "x" or "(x)" in n: res = "twitter"
        elif "discord" in n: res = "discord"
        elif "google" in n: res = "google"
        elif "spotify" in n: res = "spotify"
        elif "netflix" in n: res = "netflix"
        elif any(x in n for x in ["free nodes", "福利", "公益", "gift"]): res = "gift"
        elif re.search(r'(?:^|[^a-z])ai(?:[^a-z]|$)', n) or any(x in n for x in ["openai", "chatgpt", "claude"]): res = "ai"
        elif any(x in n for x in ["直连", "direct"]) or t == "DIRECT": res = "direct"
        elif any(x in n for x in ["拒绝", "reject"]) or t == "REJECT": res = "reject"
        elif any(x in n for x in ["sub update", "订阅更新", "延迟最低", "urltest", "auto", "自动"]) or t == "URLTEST": res = "urltest"
        elif any(x in n for x in ["负载均衡", "loadbalance", "load-balance"]) or t == "LOADBALANCE": res = "loadbalance"
        elif any(x in n for x in ["故障转移", "fallback"]) or t == "FALLBACK": res = "fallback"
        elif any(x in n for x in ["main proxy", "总模式"]) or t == "SELECTOR": res = "selector"

        if len(cls._DETECT_CACHE) < 2048:
            cls._DETECT_CACHE[key] = res
        return res

    @staticmethod
    def get_node_type(name, fallback="PROXY"):
        n = (name or "").lower().replace(" ", "")
        if "anytls" in n: return "ANYTLS"
        if "vless" in n or "reality" in n: return "VLESS"
        if "vmess" in n: return "VMESS"
        if "hy2" in n or "hysteria" in n: return "HY2"
        if "trojan" in n: return "TROJAN"
        if "shadowsocks" in n or "ss" in n: return "SS"
        if "tuic" in n: return "TUIC"
        if "wireguard" in n or "wg" in n: return "WG"
        if "snell" in n: return "SNELL"
        if "socks5" in n or "socks" in n: return "SOCKS5"
        if "http" in n: return "HTTP"
        if "urltest" in n or "自动" in n or "subupdate" in n or "auto" == n: return "URLTEST"
        if "loadbalance" in n: return "LOADBALANCE"
        if "fallback" in n: return "FALLBACK"
        if "selector" in n or "总模式" in n or "mainproxy" in n: return "SELECTOR"
        if "direct" in n or "直连" in n: return "DIRECT"
        if "reject" in n or "拒绝" in n: return "REJECT"
        fb = (fallback or "PROXY").upper()
        return fb if fb not in ["PROXY", "NODE"] else "PROXY"

_BADGE_PIXBUF_CACHE = {}
_BADGE_SURFACE_CACHE = {}

def get_badge_pixbuf(kind, size=14):
    key = ((kind or "default").lower(), size)
    if key in _BADGE_PIXBUF_CACHE:
        return _BADGE_PIXBUF_CACHE[key]
    
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    cr = cairo.Context(surface)
    r = size / 2.0
    cx, cy = r, r
    cr.save()
    cr.arc(cx, cy, r, 0, 2*math.pi)
    cr.clip()
    k = key[0]

    if k == 'japan':
        cr.set_source_rgb(1.0, 1.0, 1.0); cr.paint()
        cr.set_source_rgb(0.74, 0.0, 0.18)
        cr.arc(cx, cy, r * 0.55, 0, 2*math.pi); cr.fill()
    elif k == 'hongkong':
        cr.set_source_rgb(0.85, 0.15, 0.11); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0); cr.set_line_width(1.2)
        for i in range(5):
            angle = i * (math.pi * 2 / 5) - math.pi / 2
            px = cx + math.cos(angle) * (r * 0.6)
            py = cy + math.sin(angle) * (r * 0.6)
            cr.move_to(cx, cy); cr.line_to(px, py)
        cr.stroke()
        cr.arc(cx, cy, 1.5, 0, 2*math.pi); cr.fill()
    elif k == 'taiwan':
        cr.set_source_rgb(0.86, 0.12, 0.18); cr.paint()
        cr.set_source_rgb(0.0, 0.16, 0.55)
        cr.rectangle(0, 0, size * 0.55, size * 0.55); cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(size*0.27, size*0.27, size*0.14, 0, 2*math.pi); cr.fill()
    elif k == 'singapore':
        cr.set_source_rgb(0.86, 0.12, 0.18)
        cr.rectangle(0, 0, size, size/2.0); cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, size/2.0, size, size/2.0); cr.fill()
        cr.arc(size*0.28, size*0.25, size*0.16, 0, 2*math.pi); cr.fill()
        cr.set_source_rgb(0.86, 0.12, 0.18)
        cr.arc(size*0.35, size*0.25, size*0.14, 0, 2*math.pi); cr.fill()
    elif k == 'unitedstates':
        cr.set_source_rgb(1.0, 1.0, 1.0); cr.paint()
        cr.set_source_rgb(0.70, 0.13, 0.20)
        st_h = size / 5.0
        cr.rectangle(0, 0, size, st_h); cr.fill()
        cr.rectangle(0, st_h*2, size, st_h); cr.fill()
        cr.rectangle(0, st_h*4, size, st_h); cr.fill()
        cr.set_source_rgb(0.24, 0.23, 0.43)
        cr.rectangle(0, 0, size * 0.52, size * 0.55); cr.fill()
    elif k == 'korea':
        cr.set_source_rgb(1.0, 1.0, 1.0); cr.paint()
        cr.set_source_rgb(0.80, 0.18, 0.23)
        cr.arc(cx, cy, r * 0.55, math.pi, 2*math.pi); cr.fill()
        cr.set_source_rgb(0.0, 0.28, 0.63)
        cr.arc(cx, cy, r * 0.55, 0, math.pi); cr.fill()
    elif k == 'selector':
        cr.set_source_rgb(0.29, 0.42, 0.97); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        sq = size * 0.24; o1 = size * 0.2; o2 = size * 0.56
        cr.rectangle(o1, o1, sq, sq); cr.fill()
        cr.rectangle(o2, o1, sq, sq); cr.fill()
        cr.rectangle(o1, o2, sq, sq); cr.fill()
        cr.rectangle(o2, o2, sq, sq); cr.fill()
    elif k == 'urltest':
        cr.set_source_rgb(0.98, 0.68, 0.08); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.move_to(size*0.55, size*0.15)
        cr.line_to(size*0.32, size*0.52)
        cr.line_to(size*0.50, size*0.52)
        cr.line_to(size*0.42, size*0.85)
        cr.line_to(size*0.72, size*0.44)
        cr.line_to(size*0.54, size*0.44)
        cr.close_path(); cr.fill()
    elif k == 'gift':
        cr.set_source_rgb(0.20, 0.70, 0.40); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(size*0.25, size*0.35, size*0.5, size*0.45); cr.fill()
        cr.set_source_rgb(0.20, 0.70, 0.40)
        cr.rectangle(size*0.45, size*0.35, size*0.1, size*0.45); cr.fill()
    elif k == 'bilibili':
        cr.set_source_rgb(0.96, 0.45, 0.60); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(size*0.25, size*0.3, size*0.5, size*0.4); cr.fill()
    elif k == 'ai':
        cr.set_source_rgb(0.50, 0.35, 0.84); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy, r*0.4, 0, 2*math.pi); cr.fill()
    elif k == 'discord':
        cr.set_source_rgb(0.35, 0.40, 0.95); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy, r*0.4, 0, 2*math.pi); cr.fill()
    elif k == 'github':
        cr.set_source_rgb(0.18, 0.16, 0.20); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy, r*0.45, 0, 2*math.pi); cr.fill()
    elif k == 'direct':
        cr.set_source_rgb(0.09, 0.56, 1.0); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy, r*0.6, 0, 2*math.pi); cr.set_line_width(1.0); cr.stroke()
        cr.move_to(2, cy); cr.line_to(size-2, cy); cr.stroke()
    elif k == 'running':
        cr.set_source_rgb(0.32, 0.48, 0.36); cr.paint()
    elif k == 'stopped':
        cr.set_source_rgb(0.57, 0.24, 0.30); cr.paint()
    else:
        cr.set_source_rgb(0.92, 0.93, 0.96); cr.paint()
        cr.set_source_rgb(0.47, 0.51, 0.56)
        cr.arc(cx, cy, r * 0.45, 0, 2*math.pi); cr.fill()

    cr.restore()
    cr.arc(cx, cy, max(0.5, r - 0.4), 0, 2*math.pi)
    cr.set_source_rgba(0, 0, 0, 0.15)
    cr.set_line_width(0.8)
    cr.stroke()

    pix = Gdk.pixbuf_get_from_surface(surface, 0, 0, size, size)
    _BADGE_PIXBUF_CACHE[key] = pix
    return pix

def get_badge_surface(kind, size=14, scale_factor=None):
    """Render a HiDPI-aware Cairo surface for the circular node/group badge."""
    sf = max(1, int(scale_factor or _get_ui_scale_factor()))
    key = ((kind or "default").lower(), size, sf)
    if key in _BADGE_SURFACE_CACHE:
        return _BADGE_SURFACE_CACHE[key]
    pix = get_badge_pixbuf(kind, size * sf)
    if pix is None:
        return None
    try:
        surf = Gdk.cairo_surface_create_from_pixbuf(pix, sf, None)
        _BADGE_SURFACE_CACHE[key] = surf
        return surf
    except Exception:
        return None

class GroupIconHelper:
    """Async remote SVG/raster group icon downloader & disk/memory cache matching GdiRenderHelpers.GroupIconHelper."""
    _lock = threading.Lock()
    _mem_cache = {}
    _surface_cache = {}
    _in_flight = set()
    _name_to_url = {}
    _cache_dir = os.path.join(CONFIG_DIR, "cache", "icons")

    @classmethod
    def register_name_icon(cls, name, url):
        if not name or not url or not is_valid_http_url(url):
            return
        with cls._lock:
            cls._name_to_url[str(name)] = url.strip()

    @classmethod
    def get_url_for_name(cls, name):
        if not name:
            return ""
        with cls._lock:
            return cls._name_to_url.get(str(name), "")

    @classmethod
    def _disk_path(cls, url):
        digest = hashlib.md5(url.encode("utf-8")).hexdigest()
        return os.path.join(cls._cache_dir, f"{digest}.img")

    @classmethod
    def _decode_bytes(cls, raw_bytes, size):
        if not raw_bytes:
            return None
        try:
            prefix = raw_bytes[:160].decode("utf-8", errors="ignore").lstrip().lower()
            is_svg = ("<svg" in prefix)
            if is_svg:
                loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
                loader.set_size(size, size)
                loader.write(raw_bytes)
                loader.close()
                return loader.get_pixbuf()
            loader = GdkPixbuf.PixbufLoader()
            loader.write(raw_bytes)
            loader.close()
            pb = loader.get_pixbuf()
            if pb and (pb.get_width() != size or pb.get_height() != size):
                pb = pb.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
            return pb
        except Exception:
            return None

    @classmethod
    def get_cached_pixbuf(cls, url, size):
        if not url:
            return None
        key = (url, size)
        with cls._lock:
            pb = cls._mem_cache.get(key)
            if pb is not None:
                return pb
        disk_file = cls._disk_path(url)
        if os.path.exists(disk_file):
            try:
                with open(disk_file, "rb") as f:
                    raw = f.read()
                pb = cls._decode_bytes(raw, size)
                if pb is not None:
                    with cls._lock:
                        cls._mem_cache[key] = pb
                    return pb
            except Exception:
                pass
        return None

    @classmethod
    def get_cached_surface(cls, url, size, scale_factor=None):
        """Return a HiDPI-aware Cairo surface decoded at (size * scale_factor) for sharp rendering."""
        if not url:
            return None
        sf = max(1, int(scale_factor or _get_ui_scale_factor()))
        s_key = (url, size, sf)
        with cls._lock:
            surf = cls._surface_cache.get(s_key)
            if surf is not None:
                return surf
        pb = cls.get_cached_pixbuf(url, size * sf)
        if pb is None:
            return None
        try:
            surf = Gdk.cairo_surface_create_from_pixbuf(pb, sf, None)
            with cls._lock:
                cls._surface_cache[s_key] = surf
            return surf
        except Exception:
            return None

    @classmethod
    def load_icon_async(cls, url, size, widget):
        if not url or not is_valid_http_url(url) or widget is None:
            return
        sf = _get_ui_scale_factor(widget)
        cached_surf = cls.get_cached_surface(url, size, sf)
        if cached_surf is not None:
            if not getattr(widget, "_destroyed", False) and getattr(widget, "_icon_url", "") == url:
                widget.set_from_surface(cached_surf)
            return
        cached = cls.get_cached_pixbuf(url, size)
        if cached is not None:
            if not getattr(widget, "_destroyed", False) and getattr(widget, "_icon_url", "") == url:
                widget.set_from_pixbuf(cached)
            return
        with cls._lock:
            if url in cls._in_flight:
                cls._waiters = getattr(cls, "_waiters", {})
                cls._waiters.setdefault(url, []).append((widget, size))
                return
            cls._in_flight.add(url)
            cls._waiters = getattr(cls, "_waiters", {})
            cls._waiters.setdefault(url, []).append((widget, size))

        def _worker():
            raw = b""
            try:
                raw = _http_request_with_fallback(
                    url,
                    use_proxy_first=_is_core_process_alive(),
                    proxy_port=get_configured_proxy_port(),
                    headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"},
                    timeout=6,
                )
                if raw:
                    os.makedirs(cls._cache_dir, exist_ok=True)
                    with open(cls._disk_path(url), "wb") as f:
                        f.write(raw)
            except Exception:
                raw = b""
            finally:
                with cls._lock:
                    cls._in_flight.discard(url)
                    targets = cls._waiters.pop(url, [])

            if not raw or not targets:
                return

            def _apply_all():
                for w, sz in targets:
                    if getattr(w, "_destroyed", False) or getattr(w, "_icon_url", "") != url:
                        continue
                    surf = cls.get_cached_surface(url, sz, _get_ui_scale_factor(w))
                    if surf is not None:
                        w.set_from_surface(surf)
                    else:
                        pb = cls.get_cached_pixbuf(url, sz)
                        if pb is not None:
                            w.set_from_pixbuf(pb)
                return False

            GLib.idle_add(_apply_all)

        threading.Thread(target=_worker, daemon=True).start()


class BadgeWidget(Gtk.Image):
    def __init__(self, kind="default", size=14, icon_url=None, icon_name=None):
        super().__init__()
        self.size = size
        self.kind = kind
        self._destroyed = False
        self._icon_url = ""
        self.connect("destroy", lambda *_: setattr(self, "_destroyed", True))
        self.set_size_request(size, size)
        self.set_icon(kind, icon_url=icon_url, icon_name=icon_name)

    def set_kind(self, kind):
        self.set_icon(kind, icon_url=None, icon_name=None)

    def set_icon(self, kind, icon_url=None, icon_name=None):
        self.kind = kind
        resolved_url = (icon_url or "").strip() or GroupIconHelper.get_url_for_name(icon_name)
        self._icon_url = resolved_url
        sf = _get_ui_scale_factor(self)
        if resolved_url:
            cached_surf = GroupIconHelper.get_cached_surface(resolved_url, self.size, sf)
            if cached_surf is not None:
                self.set_from_surface(cached_surf)
                return
            cached = GroupIconHelper.get_cached_pixbuf(resolved_url, self.size)
            if cached is not None:
                self.set_from_pixbuf(cached)
                return
        surf = get_badge_surface(kind, self.size, sf)
        if surf is not None:
            self.set_from_surface(surf)
        else:
            pix = get_badge_pixbuf(kind, self.size)
            if pix:
                self.set_from_pixbuf(pix)
        if resolved_url:
            GroupIconHelper.load_icon_async(resolved_url, self.size, self)

def select_connection_ids_for_group_switch(connections_data, group_name, target_node):
    """Select active connection IDs in group_name that are not yet using target_node."""
    if not isinstance(connections_data, dict) or not group_name:
        return []
    conns = connections_data.get("connections") or []
    result = []
    for conn in conns:
        if not isinstance(conn, dict):
            continue
        cid = str(conn.get("id") or "")
        if not cid:
            continue
        chains = conn.get("chains") or []
        if not chains:
            continue
        has_group = any(str(c) == group_name for c in chains if c is not None)
        has_target = bool(target_node) and any(str(c) == target_node for c in chains if c is not None)
        if has_group and not has_target:
            result.append(cid)
    return result


def are_string_lists_equal(a, b):
    la = list(a) if a is not None else []
    lb = list(b) if b is not None else []
    return la == lb


def extract_live_group_members(proxies_dict, group_name):
    if not isinstance(proxies_dict, dict) or not group_name or group_name not in proxies_dict:
        return None
    grp = proxies_dict.get(group_name)
    if not isinstance(grp, dict):
        return None
    raw_all = grp.get("all")
    if not isinstance(raw_all, list):
        return []
    return [str(x) for x in raw_all if x is not None]


def is_group_node_list_stale(proxies_dict, group_name, rendered_card_names):
    if not isinstance(proxies_dict, dict) or not proxies_dict or not group_name:
        return False
    live = extract_live_group_members(proxies_dict, group_name)
    if live is None:
        return True
    if rendered_card_names is None:
        return len(live) > 0
    return not are_string_lists_equal(rendered_card_names, live)


def is_single_group_node_stale(proxies_dict, group_name, node_name):
    if not isinstance(proxies_dict, dict) or not proxies_dict or not group_name or not node_name:
        return False
    live = extract_live_group_members(proxies_dict, group_name)
    if live is None:
        return True
    return node_name not in live


def extract_provider_node_names(proxies_list):
    if not isinstance(proxies_list, list):
        return []
    return [str(p["name"]) for p in proxies_list if isinstance(p, dict) and p.get("name") is not None]


class ClashApiClient:
    def __init__(self, base_dir):
        self.base_dir = base_dir

    def get_api_info(self):
        port = get_configured_controller_port(self.base_dir)
        secret = get_configured_secret(self.base_dir)
        return f"http://127.0.0.1:{port}", secret

    def request_json(self, method, path, data=None, timeout=3):
        base_url, secret = self.get_api_info()
        url = f"{base_url}{path}"
        try:
            with _controller_urlopen(url, method=method, data=data, timeout=timeout, secret=secret, base_dir=self.base_dir) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
                return json.loads(raw) if raw else {}
        except Exception:
            return None

    def close_group_connections(self, group_name, target_node, timeout=1.5, max_count=200, total_budget_sec=3.0):
        """Close active connections still bound to an old node in group_name within count/time budget."""
        if not group_name:
            return 0
        conns_json = self.request_json("GET", "/connections", timeout=timeout)
        ids = select_connection_ids_for_group_switch(conns_json, group_name, target_node)
        if not ids:
            return 0
        base_url, secret = self.get_api_info()
        t0 = time.monotonic()
        closed = 0
        for cid in ids:
            if closed >= max_count or (time.monotonic() - t0) >= total_budget_sec:
                break
            del_url = f"{base_url}/connections/{urllib.parse.quote(cid, safe='')}"
            try:
                with _controller_urlopen(del_url, method="DELETE", timeout=timeout, secret=secret, base_dir=self.base_dir) as resp:
                    if 200 <= resp.status < 300:
                        closed += 1
            except urllib.error.HTTPError as he:
                if he.code == 404:
                    continue
            except Exception:
                pass
        return closed

    def get_proxies_async(self, callback):
        def worker():
            res = self.request_json("GET", "/proxies", timeout=3)
            GLib.idle_add(callback, res)
        threading.Thread(target=worker, daemon=True).start()

    def change_proxy_async(self, group_name, node_name, callback=None, close_stale_check=None):
        def worker():
            esc = urllib.parse.quote(group_name, safe='')
            res = self.request_json("PUT", f"/proxies/{esc}", data={"name": node_name}, timeout=3)
            ok = res is not None
            if ok and (close_stale_check is None or close_stale_check()):
                try:
                    self.close_group_connections(group_name, node_name)
                except Exception:
                    pass
            if callback:
                GLib.idle_add(callback, ok)
        threading.Thread(target=worker, daemon=True).start()

    def test_delay_async(self, node_name, callback, timeout_ms=2500, test_url="http://www.gstatic.com/generate_204"):
        def worker():
            esc = urllib.parse.quote(node_name, safe='')
            q_url = urllib.parse.quote(test_url, safe='')
            res = self.request_json("GET", f"/proxies/{esc}/delay?timeout={timeout_ms}&url={q_url}", timeout=int(timeout_ms/1000)+2)
            delay = res.get("delay") if (res and "delay" in res) else None
            GLib.idle_add(callback, node_name, delay)
        threading.Thread(target=worker, daemon=True).start()

    def test_group_delay_async(self, group_name, callback, timeout_ms=3500, test_url="http://www.gstatic.com/generate_204", include_proxies=False):
        def worker():
            esc = urllib.parse.quote(group_name, safe='')
            q_url = urllib.parse.quote(test_url, safe='')
            http_timeout = max(5.0, (timeout_ms / 1000.0) + 4.5)
            res = self.request_json("GET", f"/group/{esc}/delay?url={q_url}&timeout={timeout_ms}", timeout=http_timeout)
            delays = res if isinstance(res, dict) else {}
            if include_proxies:
                fresh_proxies = self.request_json("GET", "/proxies", timeout=3)
                GLib.idle_add(callback, group_name, delays, fresh_proxies)
            else:
                GLib.idle_add(callback, group_name, delays)
        threading.Thread(target=worker, daemon=True).start()

    def get_configs_async(self, callback):
        def worker():
            res = self.request_json("GET", "/configs", timeout=2)
            GLib.idle_add(callback, res)
        threading.Thread(target=worker, daemon=True).start()

    def patch_mode_async(self, mode, callback=None):
        def worker():
            res = self.request_json("PATCH", "/configs", data={"mode": mode}, timeout=2)
            try:
                settings_file = os.path.join(self.base_dir, "config", "settings.json")
                cur_mode = "native"
                if os.path.exists(settings_file):
                    with open(settings_file, "r", encoding="utf-8") as f:
                        cur_mode = json.load(f).get("RunMode", "native")
                cfg_file = os.path.join(self.base_dir, "config", "original.yaml" if cur_mode == "native" else "config.yaml")
                if os.path.exists(cfg_file):
                    with open(cfg_file, "r", encoding="utf-8") as f:
                        raw = f.read()
                    new_raw = re.sub(r'(?m)^\s*mode\s*:\s*.*$', f"mode: {mode}", raw)
                    if new_raw != raw:
                        with open(cfg_file, "w", encoding="utf-8") as f:
                            f.write(new_raw)
            except: pass
            if callback:
                GLib.idle_add(callback, res is not None)
        threading.Thread(target=worker, daemon=True).start()

    def get_providers_async(self, callback):
        def worker():
            res = self.request_json("GET", "/providers/proxies", timeout=10)
            GLib.idle_add(callback, res)
        threading.Thread(target=worker, daemon=True).start()

    def update_provider_async(self, provider_name, callback=None):
        def worker():
            esc = urllib.parse.quote(provider_name, safe='')
            res = self.request_json("PUT", f"/providers/proxies/{esc}", timeout=15)
            if callback:
                GLib.idle_add(callback, res is not None)
        threading.Thread(target=worker, daemon=True).start()

    def healthcheck_provider_async(self, provider_name, callback=None):
        def worker():
            esc = urllib.parse.quote(provider_name, safe='')
            res = self.request_json("GET", f"/providers/proxies/{esc}/healthcheck", timeout=15)
            if callback:
                GLib.idle_add(callback, res is not None)
        threading.Thread(target=worker, daemon=True).start()

    def get_mihomo_process_info(self):
        fallback_pid = None
        try:
            for pid_str in os.listdir("/proc"):
                if not pid_str.isdigit():
                    continue
                comm_file = f"/proc/{pid_str}/comm"
                if not os.path.exists(comm_file):
                    continue
                try:
                    with open(comm_file, "r", encoding="utf-8", errors="ignore") as f:
                        comm = f.read().strip()
                    if comm != "mihomo" and "mihomo" not in comm:
                        continue
                    if "dekisugi" in comm:
                        continue
                    pid = int(pid_str)
                    status_file = f"/proc/{pid_str}/status"
                    mem_mb = 0
                    state_dead = False
                    if os.path.exists(status_file):
                        with open(status_file, "r", encoding="utf-8", errors="ignore") as sf:
                            for line in sf:
                                if line.startswith("State:"):
                                    parts = line.split()
                                    if len(parts) >= 2 and parts[1][:1] in ("Z", "X"):
                                        state_dead = True
                                        break
                                elif line.startswith("VmRSS:"):
                                    parts = line.split()
                                    if len(parts) >= 2:
                                        mem_mb = round(int(parts[1]) / 1024)
                    if state_dead:
                        continue
                    if mem_mb > 0:
                        return str(pid), f"{mem_mb}MB"
                    if fallback_pid is None:
                        fallback_pid = str(pid)
                except Exception:
                    pass
        except Exception:
            pass
        if fallback_pid is not None:
            return fallback_pid, "--"
        return "--", "--"

class NavRailButton(Gtk.Button):
    def __init__(self, zh, en, svg_template, on_click=None, is_action=False):
        super().__init__()
        self.zh = zh
        self.en = en
        self.svg_template = svg_template
        self.on_click = on_click
        self.is_action = is_action
        self._active = False
        self.show_red_dot = False
        
        self.get_style_context().add_class("nav-rail-btn")
        self.set_size_request(48, 58)
        
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        vbox.set_valign(Gtk.Align.CENTER)
        vbox.set_halign(Gtk.Align.CENTER)
        
        self.img = Gtk.Image()
        vbox.pack_start(self.img, False, False, 0)
        
        self.lbl_zh = Gtk.Label(label=zh)
        self.lbl_zh.get_style_context().add_class("nav-lbl-zh")
        self.lbl_zh.set_xalign(0.5)
        vbox.pack_start(self.lbl_zh, False, False, 0)
        
        self.lbl_en = Gtk.Label(label=en)
        self.lbl_en.get_style_context().add_class("nav-lbl-en")
        self.lbl_en.set_xalign(0.5)
        vbox.pack_start(self.lbl_en, False, False, 0)
        
        self.add(vbox)
        self.set_active_state(False)
        self.connect_after("draw", self._on_draw_red_dot)
        
        if on_click:
            self.connect("clicked", lambda _: on_click(self))

    def set_red_dot(self, show: bool):
        self.show_red_dot = bool(show)
        self.queue_draw()

    def _on_draw_red_dot(self, widget, cr):
        if not getattr(self, "show_red_dot", False):
            return False
        alloc = self.get_allocation()
        w = max(40, alloc.width)
        cr.save()
        cx = w - 12.0
        cy = 11.0
        cr.arc(cx, cy, 4.8, 0, 2.0 * math.pi)
        cr.set_source_rgb(*_hex_to_rgb("#ECEAE4"))
        cr.fill()
        cr.arc(cx, cy, 3.6, 0, 2.0 * math.pi)
        cr.set_source_rgb(*_hex_to_rgb("#A33D4F"))
        cr.fill()
        cr.restore()
        return False

    def set_active_state(self, active):
        self._active = active
        ctx = self.get_style_context()
        scale = getattr(self, '_scale', 1.0)
        icon_sz = max(18, int(21 * scale))
        sf = _get_ui_scale_factor(self)
        if active and not self.is_action:
            if not ctx.has_class("nav-rail-btn-active"):
                ctx.add_class("nav-rail-btn-active")
            icon_color = "#FFFFFF"
        else:
            if ctx.has_class("nav-rail-btn-active"):
                ctx.remove_class("nav-rail-btn-active")
            icon_color = "#A0AAB6" if get_svg_icon_color() == "#A0AAB6" else "#6E747C"
        surf = render_svg_surface(self.svg_template, icon_color, icon_sz, scale_factor=sf)
        if surf is not None:
            self.img.set_from_surface(surf)
        else:
            pix = render_svg_pixbuf(self.svg_template, icon_color, icon_sz)
            if pix:
                self.img.set_from_pixbuf(pix)
        self.queue_draw()

    def update_scale(self, scale):
        self._scale = scale
        icon_sz = max(18, int(21 * scale))
        sf = _get_ui_scale_factor(self)
        icon_color = "#FFFFFF" if (self._active and not self.is_action) else ("#A0AAB6" if get_svg_icon_color() == "#A0AAB6" else "#6E747C")
        surf = render_svg_surface(self.svg_template, icon_color, icon_sz, scale_factor=sf)
        if surf is not None:
            self.img.set_from_surface(surf)
        else:
            pix = render_svg_pixbuf(self.svg_template, icon_color, icon_sz)
            if pix:
                self.img.set_from_pixbuf(pix)
        self.set_size_request(int(48 * scale), int(58 * scale))

class NodeBubbleToolTip:
    """对标 dekisugiwin NodeBubbleToolTip 的指针穿透式 Cairo 悬浮气泡单例"""
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = NodeBubbleToolTip()
        return cls._instance

    def __init__(self):
        self._overlay = None
        self._da = Gtk.DrawingArea()
        self._da.set_can_focus(False)
        self._da.set_halign(Gtk.Align.FILL)
        self._da.set_valign(Gtk.Align.FILL)
        self._da.set_hexpand(True)
        self._da.set_vexpand(True)
        self._da.connect("realize", self._on_realize)
        self._da.connect("size-allocate", lambda *_: self._da.queue_draw() if self._visible else None)
        self._da.connect("draw", self._on_draw)

        self._font_desc = Pango.FontDescription.from_string(
            "Noto Sans, Noto Sans CJK SC, Microsoft YaHei UI, Segoe UI 8.5"
        )
        self._pad_x = 9
        self._pad_y = 5
        self._badge_sz = 13
        self._badge_gap = 6
        self._arrow_h = 5
        self._arrow_w = 10
        self._radius = 6
        self._sh_l = 4
        self._sh_r = 4
        self._sh_t = 2
        self._sh_b = 5

        self.current_card = None
        self._tip_text = ""
        self._badge_pixbuf = None
        self._layout = None
        self._visible = False
        self._bx = 0.0
        self._by = 0.0
        self._card_cx = 0.0
        self._bubble_w = 0.0
        self._bubble_h = 0.0
        self._is_above = True
        self._arrow_cx = 20.0
        self._guard_timer_id = None

    def _on_realize(self, widget):
        try:
            widget.input_shape_combine_region(cairo.Region())
        except Exception:
            pass
        try:
            win = widget.get_window()
            if win is not None:
                win.set_pass_through(True)
        except Exception:
            pass

    def attach_to_overlay(self, overlay):
        if overlay is None:
            return
        if self._overlay is overlay:
            if not self._da.get_visible():
                self._da.show()
            return
        parent = self._da.get_parent()
        if parent is not None:
            parent.remove(self._da)
        overlay.add_overlay(self._da)
        overlay.set_overlay_pass_through(self._da, True)
        self._da.show()
        self._overlay = overlay

    def _attach_to_overlay(self, overlay):
        self.attach_to_overlay(overlay)

    def _ensure_guard_timer(self):
        if self._guard_timer_id:
            return

        def _tick():
            card = self.current_card
            if not card or not self._visible:
                self._guard_timer_id = None
                return False
            if (
                not card.get_mapped()
                or not card.get_visible()
                or not getattr(card, "_hover", False)
            ):
                self._guard_timer_id = None
                self.hide_tip()
                return False
            return True

        self._guard_timer_id = GLib.timeout_add(200, _tick)

    def show_for_card(self, card, node_name, node_type):
        if is_game_mode_active():
            return
        if not card or not card.get_visible() or not card.get_mapped() or not node_name:
            self.hide_tip()
            return

        toplevel = card.get_toplevel()
        overlay = getattr(toplevel, "overlay", None)
        if overlay is None:
            return

        clean_name = NodeBadgeEngine.clean_node_name(node_name) or node_name

        if (
            self._visible
            and self.current_card == card
            and self._tip_text == clean_name
            and self._overlay is overlay
        ):
            return

        self.attach_to_overlay(overlay)

        pb = None
        if hasattr(card, "badge") and card.badge is not None:
            try:
                cand = card.badge.get_pixbuf()
                if cand is not None and cand.get_width() <= 16 and cand.get_height() <= 16:
                    pb = cand
            except Exception:
                pb = None
        if pb is None:
            kind = NodeBadgeEngine.detect_kind(node_name, node_type)
            pb = get_badge_pixbuf(kind, self._badge_sz)

        layout = overlay.create_pango_layout(clean_name)
        layout.set_font_description(self._font_desc)
        ink, log = layout.get_pixel_extents()
        tw = max(log.width, ink.x + ink.width) + 2
        th = max(log.height, ink.y + ink.height)

        ov_alloc = overlay.get_allocation()
        ov_w = max(200, ov_alloc.width)
        ov_h = max(100, ov_alloc.height)

        pad_x = self._pad_x
        pad_y = self._pad_y
        badge_sz = self._badge_sz
        badge_gap = self._badge_gap
        arrow_h = self._arrow_h
        arrow_w = self._arrow_w
        radius = self._radius
        sh_l, sh_r, sh_t, sh_b = self._sh_l, self._sh_r, self._sh_t, self._sh_b

        icon_block = (badge_sz + badge_gap) if pb is not None else 0
        max_bubble_w = max(80, ov_w - (sh_l + sh_r + 8))
        bubble_w = pad_x + icon_block + tw + pad_x
        if bubble_w > max_bubble_w:
            avail_tw = max(20, max_bubble_w - (pad_x + icon_block + pad_x))
            layout.set_ellipsize(Pango.EllipsizeMode.END)
            layout.set_width(avail_tw * Pango.SCALE)
            ink, log = layout.get_pixel_extents()
            tw = max(log.width, ink.x + ink.width) + 2
            th = max(log.height, ink.y + ink.height)
            bubble_w = min(max_bubble_w, pad_x + icon_block + tw + pad_x)

        bubble_w = float(max(bubble_w, arrow_w + 20))
        bubble_h = float(max(th, badge_sz if pb is not None else 0) + pad_y * 2)

        coords = card.translate_coordinates(overlay, 0, 0)
        if not coords:
            self.hide_tip()
            return
        card_x, card_y = coords
        card_alloc = card.get_allocation()
        card_cx = card_x + card_alloc.width / 2.0

        min_bx = float(sh_l + 2)
        max_bx = max(min_bx, float(ov_w) - bubble_w - float(sh_r + 2))
        bx = max(min_bx, min(max_bx, card_cx - bubble_w / 2.0))

        min_by = float(sh_t + 2)
        by = card_y - (bubble_h + arrow_h) - 2.0
        is_above = True
        if by < min_by:
            by = card_y + card_alloc.height + 2.0
            is_above = False
        max_by = max(min_by, float(ov_h) - (bubble_h + arrow_h) - float(sh_b + 2))
        by = max(min_by, min(max_by, by))

        arrow_cx = max(
            radius + arrow_w / 2.0 + 3.0,
            min(bubble_w - radius - arrow_w / 2.0 - 3.0, card_cx - bx),
        )

        self.current_card = card
        self._tip_text = clean_name
        self._badge_pixbuf = pb
        self._layout = layout
        self._bx = float(bx)
        self._by = float(by)
        self._card_cx = float(card_cx)
        self._bubble_w = float(bubble_w)
        self._bubble_h = float(bubble_h)
        self._is_above = is_above
        self._arrow_cx = float(arrow_cx)
        self._visible = True

        self._da.queue_draw()
        self._ensure_guard_timer()

    def _trace_bubble_path(self, cr, x0, y0):
        w = float(self._bubble_w)
        h = float(self._bubble_h)
        r = float(self._radius)
        aw = float(self._arrow_w)
        ah = float(self._arrow_h)
        acx = float(self._arrow_cx)
        yb = y0 + h

        cr.new_path()
        if self._is_above:
            tip_y = yb + ah
            cr.move_to(x0 + r, y0)
            cr.arc(x0 + w - r, y0 + r, r, -math.pi / 2.0, 0.0)
            cr.arc(x0 + w - r, yb - r, r, 0.0, math.pi / 2.0)
            cr.line_to(x0 + acx + aw / 2.0, yb)
            cr.line_to(x0 + acx, tip_y)
            cr.line_to(x0 + acx - aw / 2.0, yb)
            cr.arc(x0 + r, yb - r, r, math.pi / 2.0, math.pi)
            cr.arc(x0 + r, y0 + r, r, math.pi, 1.5 * math.pi)
        else:
            tip_y = y0 - ah
            cr.move_to(x0 + r, y0)
            cr.line_to(x0 + acx - aw / 2.0, y0)
            cr.line_to(x0 + acx, tip_y)
            cr.line_to(x0 + acx + aw / 2.0, y0)
            cr.arc(x0 + w - r, y0 + r, r, -math.pi / 2.0, 0.0)
            cr.arc(x0 + w - r, yb - r, r, 0.0, math.pi / 2.0)
            cr.arc(x0 + r, yb - r, r, math.pi / 2.0, math.pi)
            cr.arc(x0 + r, y0 + r, r, math.pi, 1.5 * math.pi)
        cr.close_path()

    def _on_draw(self, widget, cr):
        if not self._visible or not self.current_card or self._bubble_w <= 0 or self._bubble_h <= 0:
            return False

        if self._layout is not None:
            PangoCairo.update_layout(cr, self._layout)
            ink, log = self._layout.get_pixel_extents()
            if self._layout.get_width() < 0:
                icon_block = (self._badge_sz + self._badge_gap) if self._badge_pixbuf is not None else 0
                tw_cr = max(log.width, ink.x + ink.width) + 2
                needed_w = float(self._pad_x + icon_block + tw_cr + self._pad_x)
                if needed_w > self._bubble_w:
                    alloc_w = widget.get_allocated_width()
                    if alloc_w <= 1 and self._overlay is not None:
                        alloc_w = self._overlay.get_allocated_width()
                    max_w = max(80.0, float(alloc_w) - (self._sh_l + self._sh_r + 8)) if alloc_w > 1 else needed_w
                    self._bubble_w = float(min(max_w, needed_w))
                    if alloc_w > 1:
                        min_bx = float(self._sh_l + 2)
                        max_bx = max(min_bx, float(alloc_w) - self._bubble_w - float(self._sh_r + 2))
                        self._bx = max(min_bx, min(max_bx, self._card_cx - self._bubble_w / 2.0))
                    r_c = float(self._radius)
                    aw_c = float(self._arrow_w)
                    self._arrow_cx = max(
                        r_c + aw_c / 2.0 + 3.0,
                        min(self._bubble_w - r_c - aw_c / 2.0 - 3.0, self._card_cx - self._bx),
                    )

        x0 = float(round(self._bx)) + 0.5
        y0 = float(round(self._by + (0 if self._is_above else self._arrow_h))) + 0.5

        cr.save()
        # Subtle 2-pass drop shadow
        for dy, alpha in ((3.0, 0.04), (2.0, 0.08)):
            self._trace_bubble_path(cr, x0, y0 + dy)
            cr.set_source_rgba(0.0, 0.0, 0.0, alpha)
            cr.fill()

        # Bubble body fill & 1px crisp border
        self._trace_bubble_path(cr, x0, y0)
        cr.set_source_rgb(*_hex_to_rgb("#FAF8F5"))
        cr.fill_preserve()
        cr.set_source_rgb(*_hex_to_rgb("#D8D4C8"))
        cr.set_line_width(1.0)
        cr.stroke()

        # Badge & text centered inside bubble body
        cur_x = x0 + self._pad_x
        if self._badge_pixbuf is not None:
            bh = self._badge_pixbuf.get_height()
            by_img = y0 + (self._bubble_h - bh) / 2.0
            Gdk.cairo_set_source_pixbuf(cr, self._badge_pixbuf, cur_x, by_img)
            cr.paint()
            cur_x += self._badge_sz + self._badge_gap

        if self._layout is not None:
            _, th = self._layout.get_pixel_size()
            ty = y0 + (self._bubble_h - th) / 2.0
            cr.move_to(cur_x, ty)
            cr.set_source_rgb(*_hex_to_rgb("#2D3339"))
            PangoCairo.show_layout(cr, self._layout)

        cr.restore()
        return False

    def hide_tip(self):
        if self._guard_timer_id:
            try:
                GLib.source_remove(self._guard_timer_id)
            except Exception:
                pass
            self._guard_timer_id = None
        self.current_card = None
        self._tip_text = ""
        self._layout = None
        if self._visible:
            self._visible = False
            if self._da.get_mapped():
                self._da.queue_draw()

    def is_visible_for(self, card):
        return self._visible and self.current_card == card

    def is_visible(self):
        return self._visible and self.current_card is not None

class ProxyNodeCard(Gtk.Button):
    def __init__(self, node_name, node_type="URLTEST", delay_text="--", is_active=False, on_select=None, on_delay_click=None, icon_url=None):
        super().__init__()
        self.node_name = node_name
        self.cleaned_name = NodeBadgeEngine.clean_node_name(node_name)
        self.node_type = NodeBadgeEngine.get_node_type(node_name, node_type)
        self.delay_text = delay_text
        self.is_active = is_active
        self.on_select = on_select
        self.on_delay_click = on_delay_click

        self._hover = False
        self._delay_hover = False
        self._hover_timer_id = None
        self._destroyed = False
        self.connect("destroy", lambda *_: setattr(self, "_destroyed", True))

        self.set_can_focus(True)
        self.set_focus_on_click(True)
        self.get_style_context().add_class("proxy-node-card")
        if is_active:
            self.get_style_context().add_class("proxy-node-card-active")

        self.set_size_request(92, 44)
        self.set_hexpand(True)
        # 禁用系统默认 Tooltip，由对标 dekisugiwin 的 NodeBubbleToolTip 接管截断悬浮气泡
        self.set_has_tooltip(False)

        self.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK |
            Gdk.EventMask.ENTER_NOTIFY_MASK |
            Gdk.EventMask.LEAVE_NOTIFY_MASK
        )

        card_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        card_box.set_valign(Gtk.Align.CENTER)

        # Row 1: Badge + Name
        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        row1.set_valign(Gtk.Align.CENTER)

        kind = NodeBadgeEngine.detect_kind(self.node_name, self.node_type)
        self.badge = BadgeWidget(kind=kind, size=14, icon_url=icon_url, icon_name=self.node_name)
        self.badge.set_valign(Gtk.Align.CENTER)
        row1.pack_start(self.badge, False, False, 0)

        self.lbl_name = Gtk.Label(label=self.cleaned_name)
        self.lbl_name.get_style_context().add_class("proxy-node-name")
        self.lbl_name.set_ellipsize(Pango.EllipsizeMode.END)
        self.lbl_name.set_width_chars(1)
        self.lbl_name.set_max_width_chars(1)
        self.lbl_name.set_xalign(0.0)
        row1.pack_start(self.lbl_name, True, True, 0)

        card_box.pack_start(row1, False, False, 0)

        # Row 2: Protocol + Delay Pill
        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        row2.set_valign(Gtk.Align.CENTER)

        self.lbl_type = Gtk.Label(label=self.node_type)
        self.lbl_type.get_style_context().add_class("proxy-node-type-label")
        self.lbl_type.set_ellipsize(Pango.EllipsizeMode.END)
        self.lbl_type.set_width_chars(1)
        self.lbl_type.set_max_width_chars(1)
        self.lbl_type.set_xalign(0.0)
        row2.pack_start(self.lbl_type, True, True, 0)

        self.delay_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.delay_box.get_style_context().add_class("delay-pill")
        self.delay_box.set_valign(Gtk.Align.CENTER)
        self.lbl_delay = Gtk.Label(label=self.delay_text)
        self.lbl_delay.set_xalign(0.5)
        self.lbl_delay.set_halign(Gtk.Align.CENTER)
        self.lbl_delay.set_valign(Gtk.Align.CENTER)
        if is_game_mode_active():
            self.lbl_delay.set_margin_start(2)
            self.lbl_delay.set_margin_end(2)
            self.lbl_delay.set_margin_top(1)
            self.lbl_delay.set_margin_bottom(1)
        self.delay_box.pack_start(self.lbl_delay, True, True, 0)
        row2.pack_start(self.delay_box, False, False, 0)

        card_box.pack_start(row2, False, False, 0)
        self.add(card_box)

        self.connect("button-press-event", self._on_button_press)
        self.connect("clicked", self._on_card_click)
        self.connect("enter-notify-event", self._on_enter_notify)
        self.connect("leave-notify-event", self._on_leave_notify)
        self.connect("motion-notify-event", self._on_motion_notify)
        self.set_delay(self.delay_text)

    def is_text_truncated(self):
        """1:1 对标 dekisugiwin IsTextTruncated 动态排版测量"""
        if not self.node_name:
            return False
        try:
            layout = self.lbl_name.get_layout()
            if layout is not None and layout.is_ellipsized():
                return True
            layout_copy = layout.copy()
            layout_copy.set_width(-1)
            tw, _ = layout_copy.get_pixel_size()
            lw = self.lbl_name.get_allocation().width
            if lw > 1:
                return tw > lw
            card_w = self.get_allocation().width
            if card_w <= 1:
                card_w = 108
            return tw > (card_w - 30)
        except Exception:
            return False

    def _is_delay_hit(self, event_x, event_y):
        """检测鼠标位置是否落入右下角测速胶囊区域"""
        coords = self.delay_box.translate_coordinates(self, 0, 0)
        if coords:
            bx, by = coords
            alloc = self.delay_box.get_allocation()
            return (bx - 1) <= event_x <= (bx + alloc.width + 1) and (by - 1) <= event_y <= (by + alloc.height + 1)
        return False

    def _trigger_hover_timer(self, interval=60, restart=False):
        if is_game_mode_active():
            return
        if self._hover_timer_id:
            if not restart:
                return
            GLib.source_remove(self._hover_timer_id)
            self._hover_timer_id = None

        def _fire():
            self._hover_timer_id = None
            if not self.get_visible() or not self.get_mapped() or not self._hover:
                return False
            if self._delay_hover:
                if NodeBubbleToolTip.get_instance().current_card == self:
                    NodeBubbleToolTip.get_instance().hide_tip()
                return False
            if self.is_text_truncated():
                NodeBubbleToolTip.get_instance().show_for_card(self, self.node_name, self.node_type)
            else:
                if NodeBubbleToolTip.get_instance().current_card == self:
                    NodeBubbleToolTip.get_instance().hide_tip()
            return False

        self._hover_timer_id = GLib.timeout_add(interval, _fire)

    def _on_enter_notify(self, widget, event):
        ProxyNodeCard._current_hovered_card = self
        if is_game_mode_active():
            return False
        hit = self._is_delay_hit(event.x, event.y)
        self._hover = True
        self._delay_hover = hit
        if hit:
            if NodeBubbleToolTip.get_instance().current_card == self:
                NodeBubbleToolTip.get_instance().hide_tip()
        elif self.is_text_truncated():
            self._trigger_hover_timer(60, restart=True)
        return False

    def _on_leave_notify(self, widget, event):
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        if getattr(ProxyNodeCard, '_current_hovered_card', None) == self:
            ProxyNodeCard._current_hovered_card = None
        if is_game_mode_active():
            return False
        self._hover = False
        self._delay_hover = False
        if self._hover_timer_id:
            GLib.source_remove(self._hover_timer_id)
            self._hover_timer_id = None
        if NodeBubbleToolTip.get_instance().current_card == self:
            NodeBubbleToolTip.get_instance().hide_tip()
        return False

    def _on_motion_notify(self, widget, event):
        if is_game_mode_active():
            return False
        self._hover = True
        ProxyNodeCard._current_hovered_card = self
        hit = self._is_delay_hit(event.x, event.y)
        if hit != self._delay_hover:
            self._delay_hover = hit
            if hit:
                if self._hover_timer_id:
                    GLib.source_remove(self._hover_timer_id)
                    self._hover_timer_id = None
                if NodeBubbleToolTip.get_instance().current_card == self:
                    NodeBubbleToolTip.get_instance().hide_tip()
            elif self.is_text_truncated() and not NodeBubbleToolTip.get_instance().is_visible_for(self):
                self._trigger_hover_timer(60, restart=True)
        elif not hit and not NodeBubbleToolTip.get_instance().is_visible_for(self) and not self._hover_timer_id and self.is_text_truncated():
            self._trigger_hover_timer(60, restart=False)
        return False

    def _on_button_press(self, widget, event):
        NodeBubbleToolTip.get_instance().hide_tip()
        if event.button == 1:
            self.grab_focus()
            if self._is_delay_hit(event.x, event.y):
                if self.on_delay_click:
                    self.on_delay_click(self)
                return True  # 拦截点击，独立测速，不触发节点选择
        return False

    def _on_card_click(self, widget):
        NodeBubbleToolTip.get_instance().hide_tip()
        self.grab_focus()
        if self.on_select:
            self.on_select(self)

    def set_active_state(self, active):
        if self.is_active != active:
            self.is_active = active
            ctx = self.get_style_context()
            if active:
                ctx.add_class("proxy-node-card-active")
            else:
                ctx.remove_class("proxy-node-card-active")
            self.queue_draw()
            if self._hover and not self._delay_hover:
                if self.is_text_truncated():
                    self._trigger_hover_timer(60, restart=True)
                else:
                    if NodeBubbleToolTip.get_instance().current_card == self:
                        NodeBubbleToolTip.get_instance().hide_tip()

    def set_delay(self, text):
        self.delay_text = text or "--"
        self.lbl_delay.set_text(self.delay_text)
        ctx = self.delay_box.get_style_context()
        for cls in ("delay-good", "delay-medium", "delay-bad", "delay-testing"):
            ctx.remove_class(cls)
        t = self.delay_text.strip()
        if t == "...":
            ctx.add_class("delay-testing")
        elif t.lower() == "timeout":
            ctx.add_class("delay-bad")
        else:
            m = re.search(r'(\d+)\s*ms', t, re.IGNORECASE)
            if m:
                ms = int(m.group(1))
                if ms < 120:
                    ctx.add_class("delay-good")
                elif ms < 300:
                    ctx.add_class("delay-medium")
                else:
                    ctx.add_class("delay-bad")

    def set_node_type(self, node_type):
        self.node_type = node_type.upper()
        self.lbl_type.set_text(self.node_type)

class ProxyGroupHeaderCard(Gtk.Box):
    def __init__(self, group_name, group_type="SELECTOR", active_node="--", delay_text=None, on_speed_test=None, on_toggle=None, icon_url=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.group_name = group_name
        self.group_type = group_type
        self.active_node = active_node
        self.is_expanded = False
        self.on_speed_test = on_speed_test
        self.on_toggle = on_toggle
        self._destroyed = False
        self.connect("destroy", lambda *_: setattr(self, "_destroyed", True))
        
        is_gm = is_game_mode_active()
        self.get_style_context().add_class("proxy-group-card")
        
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6 if is_gm else 5)
        header_box.get_style_context().add_class("proxy-group-header")
        header_box.set_valign(Gtk.Align.CENTER)
        
        # 1. 可点击的信息区域 (徽标、组名、类型、活跃节点摘要) - 原生按钮支持触控点按与手柄聚焦
        self.btn_header = Gtk.Button()
        self.btn_header.get_style_context().add_class("group-header-btn")
        self.btn_header.set_can_focus(True)
        self.btn_header.set_focus_on_click(True)
        self.btn_header._group_card = self
        self.btn_header.set_valign(Gtk.Align.CENTER)
        
        info_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        info_box.set_valign(Gtk.Align.CENTER)
        
        kind = NodeBadgeEngine.detect_kind(group_name, group_type)
        badge = BadgeWidget(kind=kind, size=16, icon_url=icon_url, icon_name=group_name)
        badge.set_valign(Gtk.Align.CENTER)
        info_box.pack_start(badge, False, False, 0)
        
        lbl_gname = Gtk.Label(label=group_name)
        lbl_gname.get_style_context().add_class("proxy-group-title")
        lbl_gname.set_ellipsize(Pango.EllipsizeMode.END)
        lbl_gname.set_width_chars(1)
        lbl_gname.set_max_width_chars(11)
        info_box.pack_start(lbl_gname, False, False, 0)
        
        lbl_type = Gtk.Label(label=group_type)
        lbl_type.get_style_context().add_class("proxy-type-badge")
        lbl_type.set_valign(Gtk.Align.CENTER)
        info_box.pack_start(lbl_type, False, False, 0)
        
        spacer = Gtk.Box()
        info_box.pack_start(spacer, True, True, 0)
        
        self.node_summary_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.node_summary_box.set_valign(Gtk.Align.CENTER)
        
        node_kind = NodeBadgeEngine.detect_kind(active_node)
        self.node_badge = BadgeWidget(kind=node_kind, size=12, icon_name=active_node)
        self.node_badge.set_valign(Gtk.Align.CENTER)
        self.node_summary_box.pack_start(self.node_badge, False, False, 0)
        
        cleaned = NodeBadgeEngine.clean_node_name(active_node)
        self.lbl_active_node = Gtk.Label(label=cleaned)
        self.lbl_active_node.get_style_context().add_class("proxy-group-active-node")
        self.lbl_active_node.set_ellipsize(Pango.EllipsizeMode.END)
        self.lbl_active_node.set_width_chars(1)
        self.lbl_active_node.set_max_width_chars(8 if is_gm else 14)
        self.node_summary_box.pack_start(self.lbl_active_node, False, False, 0)
        
        info_box.pack_start(self.node_summary_box, False, False, 0)
        self.btn_header.add(info_box)
        self.btn_header._header_role = 'header'
        def _on_btn_header_clicked(_b):
            self.btn_header.grab_focus()
            if on_toggle:
                on_toggle(self)
        self.btn_header.connect("clicked", _on_btn_header_clicked)
        header_box.pack_start(self.btn_header, True, True, 0)
        
        mini_sz = 26 if is_gm else 24
        mini_icon_sz = 13 if is_gm else 12

        # 2. 独立测速按钮 (位于 btn_header 外部，互不干扰)
        self.btn_speed = Gtk.Button()
        self.btn_speed.get_style_context().add_class("mini-action-btn")
        self.btn_speed.set_valign(Gtk.Align.CENTER)
        self.btn_speed.set_size_request(mini_sz, mini_sz)
        self.btn_speed.set_can_focus(True)
        self.btn_speed.set_focus_on_click(True)
        self.btn_speed._group_card = self
        self.btn_speed._header_role = 'speed'
        surf_speed = render_svg_surface(SVG_LIGHTNING, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_speed))
        if surf_speed:
            self.btn_speed.set_image(Gtk.Image.new_from_surface(surf_speed))
        def _on_btn_speed_clicked(_b):
            self.btn_speed.grab_focus()
            if on_speed_test:
                on_speed_test(self)
        self.btn_speed.connect("clicked", _on_btn_speed_clicked)
        header_box.pack_start(self.btn_speed, False, False, 0)
        
        # 3. 独立折叠切换按钮
        self.btn_toggle = Gtk.Button()
        self.btn_toggle.get_style_context().add_class("mini-action-btn")
        self.btn_toggle.set_valign(Gtk.Align.CENTER)
        self.btn_toggle.set_size_request(mini_sz, mini_sz)
        self.btn_toggle.set_can_focus(True)
        self.btn_toggle.set_focus_on_click(True)
        self.btn_toggle._group_card = self
        self.btn_toggle._header_role = 'toggle'
        surf_down = render_svg_surface(SVG_CHEVRON_DOWN, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
        if surf_down:
            self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf_down))
        def _on_btn_toggle_clicked(_b):
            self.btn_toggle.grab_focus()
            if on_toggle:
                on_toggle(self)
        self.btn_toggle.connect("clicked", _on_btn_toggle_clicked)
        header_box.pack_start(self.btn_toggle, False, False, 0)
        
        self.pack_start(header_box, False, False, 0)
        
        self._node_grid_map = {}
        self._node_cards_list = []
        self._max_row = 0
        
        self.grid_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.grid_container.get_style_context().add_class("proxy-group-grid-wrap")
        self.grid_container.set_margin_start(0)
        self.grid_container.set_margin_end(0)
        self.grid_container.set_margin_bottom(0)
        self.grid = Gtk.Grid()
        if is_gm:
            self.grid.set_margin_start(6)
            self.grid.set_margin_end(6)
            self.grid.set_margin_top(2)
            self.grid.set_margin_bottom(6)
            self.grid.set_column_spacing(5)
            self.grid.set_row_spacing(5)
        else:
            self.grid.set_margin_start(8)
            self.grid.set_margin_end(8)
            self.grid.set_margin_top(5)
            self.grid.set_margin_bottom(8)
            self.grid.set_column_spacing(8)
            self.grid.set_row_spacing(8)
        self.grid.set_column_homogeneous(True)
        self.grid.set_row_homogeneous(True)
        self.grid.set_hexpand(True)
        self.grid_container.pack_start(self.grid, True, True, 0)
        self.grid_container.set_no_show_all(True)
        self.grid_container.hide()
        self.pack_start(self.grid_container, True, True, 0)

    def _on_header_clicked(self, widget, event=None):
        if self.on_toggle:
            self.on_toggle(self)
        return True

    def set_active_node(self, node_name, delay=None):
        self.active_node = node_name
        cleaned = NodeBadgeEngine.clean_node_name(node_name)
        self.lbl_active_node.set_text(cleaned)
        node_kind = NodeBadgeEngine.detect_kind(node_name)
        self.node_badge.set_icon(node_kind, icon_name=node_name)

    def set_expanded(self, expanded):
        self.is_expanded = expanded
        ctx = self.get_style_context()
        mini_icon_sz = 13 if is_game_mode_active() else 12
        if expanded:
            ctx.add_class("proxy-group-card-expanded")
            surf = render_svg_surface(SVG_CHEVRON_UP, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
            if surf:
                self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf))
            self.grid_container.set_no_show_all(False)
            self.grid_container.show_all()
        else:
            ctx.remove_class("proxy-group-card-expanded")
            surf = render_svg_surface(SVG_CHEVRON_DOWN, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
            if surf:
                self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf))
            self.grid_container.set_no_show_all(True)
            self.grid_container.hide()

def extract_sorted_valid_groups(proxies):
    """Filter empty/hidden/COMPATIBLE-only groups, follow GLOBAL.all declaration order, and pin Main Proxy first."""
    if not isinstance(proxies, dict):
        return []
    valid_names = []
    for k, v in proxies.items():
        if not isinstance(v, dict):
            continue
        if k.upper() == "GLOBAL":
            continue
        if bool(v.get("hidden", False)):
            continue
        all_arr = v.get("all")
        if not isinstance(all_arr, list) or len(all_arr) == 0:
            continue
        if not any(obj is not None and str(obj).upper() != "COMPATIBLE" for obj in all_arr):
            continue
        valid_names.append(k)

    valid_set = set(valid_names)
    ordered = []
    seen = set()
    global_item = proxies.get("GLOBAL")
    if isinstance(global_item, dict) and isinstance(global_item.get("all"), list):
        for gn in global_item["all"]:
            if gn in valid_set and gn not in seen:
                ordered.append(gn)
                seen.add(gn)
    for rem in valid_names:
        if rem not in seen:
            ordered.append(rem)
            seen.add(rem)

    for primary_name in ("Main Proxy", "总模式"):
        if primary_name in seen:
            ordered = [primary_name] + [g for g in ordered if g != primary_name]
            break
    return ordered


def format_provider_update_time(updated_at_str):
    if not updated_at_str:
        return "Never"
    try:
        from datetime import datetime
        iso_str = updated_at_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_str).astimezone()
        if dt.year <= 1970:
            return "Never"
        now = datetime.now(dt.tzinfo)
        diff = (now - dt).total_seconds()
        time_exact = dt.strftime("%H:%M:%S")
        if 0 <= diff < 60:
            return f"Just now ({time_exact})"
        if diff < 3600:
            mins = max(1, int(diff // 60))
            return f"{mins}m ago ({time_exact})"
        if diff < 86400:
            hrs = max(1, int(diff // 3600))
            return f"{hrs}h ago ({time_exact})"
        return dt.strftime("%Y/%m/%d %H:%M")
    except Exception:
        return "Never"


def compute_provider_meta(pdata, fallback_entry=None):
    """Return (traffic_text, expire_text, traffic_ratio) matching the 5-case Used: N/A / Expires: N/A matrix."""
    from datetime import datetime
    proxies_list = pdata.get("proxies", []) if isinstance(pdata, dict) else []
    node_count = len(proxies_list)
    sub_info = (pdata.get("subscriptionInfo") or {}) if isinstance(pdata, dict) else {}
    try:
        upload = int(sub_info.get("Upload", 0) or 0)
        download = int(sub_info.get("Download", 0) or 0)
        total = int(sub_info.get("Total", 0) or 0)
        expire = int(sub_info.get("Expire", 0) or 0)
    except Exception:
        upload = download = total = expire = 0

    if (upload + download) <= 0 and total <= 0 and expire <= 0 and isinstance(fallback_entry, dict):
        upload = int(fallback_entry.get("Upload", 0) or 0)
        download = int(fallback_entry.get("Download", 0) or 0)
        total = int(fallback_entry.get("Total", 0) or 0)
        expire = int(fallback_entry.get("Expire", 0) or 0)

    used = upload + download
    if used > 0 or total > 0 or expire > 0:
        if total > 0:
            u_gb = round(used / (1024.0 ** 3), 2)
            one_tb = 1024.0 ** 4
            one_gb = 1024.0 ** 3
            t_str = f"{round(total / one_tb, 1)} TB" if total >= one_tb else f"{int(round(total / one_gb))} GB"
            traf_text = f"Used: {u_gb:.2f} GB / {t_str}"
            ratio = min(1.0, max(0.0, float(used) / float(total)))
        elif used > 0:
            u_gb = round(used / (1024.0 ** 3), 2)
            traf_text = f"Used: {u_gb:.2f} GB / Unlimited"
            ratio = 0.0
        else:
            traf_text = "Used: N/A"
            ratio = 0.0

        if expire > 0:
            try:
                exp_dt = datetime.fromtimestamp(expire)
                exp_text = f"Expires: {exp_dt.strftime('%Y/%m/%d')}"
            except Exception:
                exp_text = "Expires: Never"
        else:
            exp_text = "Expires: Never"
        return traf_text, exp_text, ratio

    if node_count > 0:
        return "Used: N/A", "Expires: N/A", 0.0
    return "Used: --", "Not configured", 0.0

class ProxyProviderCard(Gtk.Box):
    def __init__(self, provider_name, vehicle_type="HTTP", node_count=0, traffic_text="Used: N/A", traffic_ratio=0.0, expire_text="Expires: N/A", update_time="Never", on_healthcheck=None, on_update=None, on_toggle=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.provider_name = provider_name
        self.is_expanded = False
        self.on_healthcheck = on_healthcheck
        self.on_update = on_update
        self.on_toggle = on_toggle
        self._destroyed = False
        self.connect("destroy", lambda *_: setattr(self, "_destroyed", True))
        
        is_gm = is_game_mode_active()
        self.get_style_context().add_class("proxy-provider-card")
        
        # Row 1: 集合信息头 (btn_header 原生按钮支持触控与手柄聚焦高亮) + 操作按钮 (健康检查/更新/折叠)
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6 if is_gm else 4)
        header_box.set_valign(Gtk.Align.CENTER)
        
        self.btn_header = Gtk.Button()
        self.btn_header.get_style_context().add_class("group-header-btn")
        self.btn_header.set_can_focus(True)
        self.btn_header.set_focus_on_click(True)
        self.btn_header._group_card = self
        self.btn_header._header_role = 'header'
        self.btn_header.set_valign(Gtk.Align.CENTER)
        
        info_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        info_box.set_valign(Gtk.Align.CENTER)
        
        # 集合图标徽标
        badge = BadgeWidget(kind="clash", size=15)
        badge.set_valign(Gtk.Align.CENTER)
        info_box.pack_start(badge, False, False, 0)
        
        lbl_pname = Gtk.Label(label=provider_name)
        lbl_pname.get_style_context().add_class("proxy-group-title")
        lbl_pname.set_ellipsize(Pango.EllipsizeMode.END)
        info_box.pack_start(lbl_pname, False, False, 0)
        
        self.lbl_vtype = Gtk.Label(label=vehicle_type.upper())
        self.lbl_vtype.get_style_context().add_class("proxy-type-badge")
        self.lbl_vtype.set_valign(Gtk.Align.CENTER)
        info_box.pack_start(self.lbl_vtype, False, False, 0)
        
        spacer = Gtk.Box()
        info_box.pack_start(spacer, True, True, 0)
        
        self.lbl_header_summary = Gtk.Label(label=f"{node_count} nodes")
        self.lbl_header_summary.get_style_context().add_class("proxy-group-active-node")
        self.lbl_header_summary.set_valign(Gtk.Align.CENTER)
        info_box.pack_start(self.lbl_header_summary, False, False, 0)
        
        self.btn_header.add(info_box)
        def _on_btn_header_clicked(_b):
            self.btn_header.grab_focus()
            if on_toggle:
                on_toggle(self)
        self.btn_header.connect("clicked", _on_btn_header_clicked)
        header_box.pack_start(self.btn_header, True, True, 0)
        
        mini_sz = 26 if is_gm else 24
        mini_icon_sz = 13 if is_gm else 12

        # 独立按钮：健康检查 / 更新 / 折叠
        self.btn_hc = Gtk.Button()
        self.btn_hc.get_style_context().add_class("mini-action-btn")
        self.btn_hc.set_valign(Gtk.Align.CENTER)
        self.btn_hc.set_size_request(mini_sz, mini_sz)
        self.btn_hc.set_can_focus(True)
        self.btn_hc.set_focus_on_click(True)
        self.btn_hc._group_card = self
        self.btn_hc._header_role = 'hc'
        surf_lightning = render_svg_surface(SVG_LIGHTNING, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_hc))
        if surf_lightning:
            self.btn_hc.set_image(Gtk.Image.new_from_surface(surf_lightning))
        self.btn_hc.set_has_tooltip(False)
        if on_healthcheck:
            self.btn_hc.connect("clicked", lambda _: on_healthcheck(self))
        header_box.pack_start(self.btn_hc, False, False, 0)
        
        self.btn_up = Gtk.Button()
        self.btn_up.get_style_context().add_class("mini-action-btn")
        self.btn_up.set_valign(Gtk.Align.CENTER)
        self.btn_up.set_size_request(mini_sz, mini_sz)
        self.btn_up.set_can_focus(True)
        self.btn_up.set_focus_on_click(True)
        self.btn_up._group_card = self
        self.btn_up._header_role = 'up'
        surf_refresh = render_svg_surface(SVG_REFRESH, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_up))
        if surf_refresh:
            self.btn_up.set_image(Gtk.Image.new_from_surface(surf_refresh))
        self.btn_up.set_has_tooltip(False)
        if on_update:
            self.btn_up.connect("clicked", lambda _: on_update(self))
        header_box.pack_start(self.btn_up, False, False, 0)
        
        self.btn_toggle = Gtk.Button()
        self.btn_toggle.get_style_context().add_class("mini-action-btn")
        self.btn_toggle.set_valign(Gtk.Align.CENTER)
        self.btn_toggle.set_size_request(mini_sz, mini_sz)
        self.btn_toggle.set_can_focus(True)
        self.btn_toggle.set_focus_on_click(True)
        self.btn_toggle._group_card = self
        self.btn_toggle._header_role = 'toggle'
        surf_down = render_svg_surface(SVG_CHEVRON_DOWN, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
        if surf_down:
            self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf_down))
        self.btn_toggle.set_has_tooltip(False)
        if on_toggle:
            self.btn_toggle.connect("clicked", lambda _: on_toggle(self))
        header_box.pack_start(self.btn_toggle, False, False, 0)
        
        self.pack_start(header_box, False, False, 0)
        
        # Row 2: 更新时间与节点数 (对标 dekisugiwin)
        self.lbl_sub = Gtk.Label(label=f"Updated: {update_time}   ·   Nodes: {node_count}")
        self.lbl_sub.get_style_context().add_class("metric-label")
        self.lbl_sub.set_xalign(0.0)
        self.lbl_sub.set_ellipsize(Pango.EllipsizeMode.END)
        self.pack_start(self.lbl_sub, False, False, 0)
        
        # Row 3: 流量与到期
        mid_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.lbl_traf = Gtk.Label(label=traffic_text)
        self.lbl_traf.get_style_context().add_class("provider-traffic-label")
        self.lbl_traf.set_xalign(0.0)
        self.lbl_traf.set_ellipsize(Pango.EllipsizeMode.END)
        mid_box.pack_start(self.lbl_traf, False, False, 0)
        
        spacer2 = Gtk.Box()
        mid_box.pack_start(spacer2, True, True, 0)
        
        self.lbl_exp = Gtk.Label(label=expire_text)
        self.lbl_exp.get_style_context().add_class("provider-expire-label")
        self.lbl_exp.set_xalign(1.0)
        self.lbl_exp.set_ellipsize(Pango.EllipsizeMode.END)
        mid_box.pack_start(self.lbl_exp, False, False, 0)
        self.pack_start(mid_box, False, False, 0)
        
        # Row 4: 进度条
        self.progress = Gtk.ProgressBar()
        self.progress.get_style_context().add_class("provider-traffic-bar")
        self._apply_traffic_bar_style(traffic_ratio)
        self.pack_start(self.progress, False, False, 0)
        
        self.grid_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.grid_container.get_style_context().add_class("proxy-group-grid-wrap")
        self.grid_container.set_margin_top(6)
        self.grid = Gtk.Grid()
        if is_gm:
            self.grid.set_column_spacing(5)
            self.grid.set_row_spacing(5)
        else:
            self.grid.set_column_spacing(8)
            self.grid.set_row_spacing(8)
            self.grid.set_margin_bottom(2)
        self.grid.set_column_homogeneous(True)
        self.grid.set_row_homogeneous(True)
        self.grid.set_hexpand(True)
        self.grid_container.pack_start(self.grid, True, True, 0)
        self.grid_container.set_no_show_all(True)
        self.grid_container.hide()
        self.pack_start(self.grid_container, True, True, 0)

    def on_speed_test(self, _card=None):
        if self.on_healthcheck:
            self.on_healthcheck(self)

    def _apply_traffic_bar_style(self, traffic_ratio):
        r = max(0.0, min(1.0, float(traffic_ratio)))
        self.progress.set_fraction(r)
        pctx = self.progress.get_style_context()
        if r > 0.85:
            pctx.add_class("provider-traffic-bar-high")
        else:
            pctx.remove_class("provider-traffic-bar-high")

    def update_info(self, vehicle_type="HTTP", node_count=0, traffic_text="Used: N/A", traffic_ratio=0.0, expire_text="Expires: N/A", update_time="Never"):
        self.lbl_vtype.set_text(vehicle_type.upper())
        if hasattr(self, 'lbl_header_summary'):
            self.lbl_header_summary.set_text(f"{node_count} nodes")
        self.lbl_sub.set_text(f"Updated: {update_time}   ·   Nodes: {node_count}")
        self.lbl_traf.set_text(traffic_text)
        self.lbl_exp.set_text(expire_text)
        self._apply_traffic_bar_style(traffic_ratio)

    def set_expanded(self, expanded):
        self.is_expanded = expanded
        ctx = self.get_style_context()
        mini_icon_sz = 13 if is_game_mode_active() else 12
        if expanded:
            ctx.add_class("proxy-provider-card-expanded")
            surf = render_svg_surface(SVG_CHEVRON_UP, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
            if surf:
                self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf))
            self.grid_container.set_no_show_all(False)
            self.grid_container.show_all()
        else:
            ctx.remove_class("proxy-provider-card-expanded")
            surf = render_svg_surface(SVG_CHEVRON_DOWN, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
            if surf:
                self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf))
            self.grid_container.set_no_show_all(True)
            self.grid_container.hide()

class DekisugiWindow(Gtk.Window):
    def __init__(self, minimized=False):
        super().__init__(title="Dekisugi Control Panel")
        self._started_minimized = bool(minimized)
        self._gamemode_add_busy = False
        self.is_game_mode = is_game_mode_active()

        if not self.is_game_mode:
            self.get_style_context().add_class("dekisugi-desktop-win")
            hb = Gtk.HeaderBar()
            hb.set_show_close_button(False)
            hb.set_custom_title(Gtk.Box())
            hb.get_style_context().add_class("titlebar")
            hb.get_style_context().add_class("dekisugi-titlebar")

            sf = _get_ui_scale_factor(self)
            title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            title_box.set_valign(Gtk.Align.CENTER)
            icon_path = os.path.join(BASE_DIR, "dekisugi.png")
            if os.path.exists(icon_path):
                try:
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(icon_path, 16 * sf, 16 * sf, True)
                    surf_ico = Gdk.cairo_surface_create_from_pixbuf(pb, sf, None)
                    img_ico = Gtk.Image.new_from_surface(surf_ico)
                    img_ico.set_valign(Gtk.Align.CENTER)
                    title_box.pack_start(img_ico, False, False, 0)
                except Exception:
                    pass
            lbl_title = Gtk.Label(label="Dekisugi Control Panel")
            lbl_title.get_style_context().add_class("dekisugi-titlebar-label")
            lbl_title.set_valign(Gtk.Align.CENTER)
            title_box.pack_start(lbl_title, False, False, 0)
            hb.pack_start(title_box)

            btn_close = Gtk.Button()
            btn_close.set_can_focus(False)
            btn_close.get_style_context().add_class("win-ctrl-btn")
            btn_close.get_style_context().add_class("win-ctrl-close")
            img_close = Gtk.Image()
            surf_close_norm = render_svg_surface(SVG_WIN_CLOSE, "#3A4149", 12, scale_factor=sf)
            surf_close_hov = render_svg_surface(SVG_WIN_CLOSE, "#FFFFFF", 12, scale_factor=sf)
            if surf_close_norm:
                img_close.set_from_surface(surf_close_norm)
            btn_close.add(img_close)
            btn_close.connect("enter-notify-event", lambda *_: (surf_close_hov and img_close.set_from_surface(surf_close_hov)) or False)
            btn_close.connect("leave-notify-event", lambda *_: (surf_close_norm and img_close.set_from_surface(surf_close_norm)) or False)
            btn_close.connect("clicked", lambda _: self._on_delete_event(self, None))

            btn_min = Gtk.Button()
            btn_min.set_can_focus(False)
            btn_min.get_style_context().add_class("win-ctrl-btn")
            surf_min = render_svg_surface(SVG_WIN_MINIMIZE, "#3A4149", 12, scale_factor=sf)
            if surf_min:
                btn_min.add(Gtk.Image.new_from_surface(surf_min))
            btn_min.connect("clicked", lambda _: self.iconify())

            hb.pack_end(btn_close)
            hb.pack_end(btn_min)

            self.set_titlebar(hb)
            hb.show_all()
        phys_w, phys_h, res_src = self._detect_active_resolution()
        self._log_hotplug(f"Window init: active resolution = {phys_w}x{phys_h} ({res_src}), game_mode={self.is_game_mode}")

        if self.is_game_mode:
            self.set_title("Dekisugi GameMode")

            # 强制同步 XRandR 分辨率到物理屏幕真实分辨率 (确保 Gamescope/Xwayland 视口不被旧模式锁死)
            self._set_xrandr_resolution(phys_w, phys_h)

            display = Gdk.Display.get_default()
            if display:
                # 监听显示器热插拔（拔掉外接屏幕、接入外接屏幕自适应）
                display.connect("monitor-added", lambda d, m: self._schedule_screen_readapt())
                display.connect("monitor-removed", lambda d, m: self._schedule_screen_readapt())

            screen = Gdk.Screen.get_default()
            if screen:
                screen.connect("size-changed", lambda s: self._schedule_screen_readapt())
                screen.connect("monitors-changed", lambda s: self._schedule_screen_readapt())

            # 记录初始物理显示器硬件指纹并启动 150ms 轻量 DRM 心跳检测（快速响应拔插，彻底解决 Gamescope 下不发 XRandR 信号的问题）
            self._last_applied_res = (phys_w, phys_h)
            self._pending_readapt_res = None
            self._verify_adapt_timer = None
            self._screen_readapt_timer = None
            self._last_display_sig = self._get_display_signature()
            GLib.timeout_add(150, self._poll_drm_display_change)

            # 无论是否真实 Gamescope，均显式设置目标物理尺寸，避免 surface 继承错误纵横比
            self.set_default_size(phys_w, phys_h)
            self.resize(phys_w, phys_h)

            # 真实游戏模式(Gamescope)下全屏；桌面预览调试时根据屏幕分辨率自适应
            if (os.environ.get("XDG_CURRENT_DESKTOP") == "gamescope" or os.environ.get("SteamTenfoot") == "1") and os.environ.get("DEKISUGI_TEST_GAMEMODE") != "1":
                self.fullscreen()
                self._is_fs = True
            else:
                self.set_resizable(True)
                self._is_fs = False
        else:
            self.set_resizable(False)
            
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_border_width(4)

        # 隐藏而非退出，并在失焦/移动/最小化/隐藏时强力收敛悬浮气泡
        self._last_win_geom = None
        self.connect("delete-event", self._on_delete_event)
        self.connect("key-press-event", self._on_gm_key_press)
        self.connect("focus-out-event", lambda *_: NodeBubbleToolTip.get_instance().hide_tip() or False)
        self.connect("unmap-event", lambda *_: NodeBubbleToolTip.get_instance().hide_tip() or False)
        self.connect("window-state-event", self._on_window_state_event)
        self.connect("configure-event", self._on_win_configure)

        # 确保配置目录存在
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.config_dir = os.path.join(self.base_dir, "config")
        self.settings_file = os.path.join(self.config_dir, "settings.json")
        os.makedirs(self.config_dir, exist_ok=True)
        self.clash_api = ClashApiClient(self.base_dir)

        # 节点状态及缓存
        self._current_nodes_tab = "groups"
        self._current_outbound_mode = "rule"
        self._group_cards = {}
        self._provider_cards = {}
        self._node_cards = {}
        self._cached_proxies = {}
        self._cached_providers = {}
        self._fallback_sub_info = {}
        self._expanded_groups = set()
        self._expanded_providers = set()
        self._hide_release_timer_id = None
        self._last_auto_delay_test_ts = 0.0
        self._testing_groups = set()
        self._testing_providers = set()
        self._group_select_seq_lock = threading.Lock()
        self._group_select_seq = {}
        self._group_node_names_cache = {}
        self._last_stale_reload_ts = 0.0
        self._core_compat_lock = threading.Lock()
        self._core_compat_warning_shown = False
        self._core_compat_notify_shown = False
        self._pending_core_compat_result = None
        self._synced_urls_snapshot = ["", "", ""]
        self._synced_native_snapshot = ""
        self._user_stopping_or_restarting = False
        self._last_core_running = False
        self._config_debounce_id = None

        # 初始化设置
        self.settings = self._load_settings()

        # 加载 CSS (游戏模式使用暗色主题，桌面模式使用亮色主题)
        css_provider = Gtk.CssProvider()
        if self.is_game_mode:
            css_provider.load_from_data(CSS_GAME_MODE.encode('utf-8'))
            settings = Gtk.Settings.get_default()
            if settings:
                settings.set_property("gtk-application-prefer-dark-theme", True)
            self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
            
            # 仅在真实掌机游戏模式 (Gamescope/Steam Big Picture) 下隐藏鼠标指针，桌面测试环境保留正常鼠标指针
            is_real_gamescope = (
                os.environ.get("XDG_CURRENT_DESKTOP") == "gamescope" or 
                os.environ.get("SteamTenfoot") == "1"
            ) and os.environ.get("DEKISUGI_TEST_GAMEMODE") != "1"
            
            if is_real_gamescope:
                def _apply_blank_cursor(widget, *args):
                    gdk_win = widget.get_window()
                    if gdk_win:
                        try:
                            display = widget.get_display()
                            blank_cursor = Gdk.Cursor.new_for_display(display, Gdk.CursorType.BLANK_CURSOR) or Gdk.Cursor.new_from_name(display, "none")
                            gdk_win.set_cursor(blank_cursor)
                        except Exception:
                            pass
                self.connect("realize", _apply_blank_cursor)
                self.connect("map-event", _apply_blank_cursor)
                self.connect("enter-notify-event", _apply_blank_cursor)
        else:
            css_provider.load_from_data(CSS.encode('utf-8'))
            settings = Gtk.Settings.get_default()
            if settings:
                settings.set_property("gtk-application-prefer-dark-theme", False)
                # 桌面模式 1x 低分屏锐度优化：仅作用于本进程，不改动系统配置且不影响游戏模式
                for _prop, _val in (
                    ("gtk-xft-antialias", 1),
                    ("gtk-xft-hinting", 1),
                    ("gtk-xft-hintstyle", "hintmedium"),
                    ("gtk-xft-rgba", "rgb"),
                ):
                    try:
                        settings.set_property(_prop, _val)
                    except Exception:
                        pass
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_USER
        )

        # 主容器 Overlay (用于 Toast 覆盖)
        self.overlay = Gtk.Overlay()
        self.add(self.overlay)
        
        # --- Toast 覆盖层 ---
        self.toast_revealer = Gtk.Revealer()
        self.toast_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        self.toast_revealer.set_halign(Gtk.Align.CENTER)
        self.toast_revealer.set_valign(Gtk.Align.END)
        self.toast_revealer.set_margin_bottom(20)
        
        toast_box = Gtk.Box()
        toast_box.get_style_context().add_class("toast-box")
        
        self.toast_label = Gtk.Label()
        toast_box.pack_start(self.toast_label, True, True, 0)
        
        self.toast_revealer.add(toast_box)
        self.toast_revealer.set_reveal_child(False)

        # ===== 统一布局架构：左侧导航轨 + 右侧多视图容器 (全屏饱满铺满，无大黑边) =====
        self._toggle_engine_handler_id = None
        self.root_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.overlay.add(self.root_hbox)

        # 1. 侧边栏导航轨 (桌面 60px / 游戏模式 68px，包含：面板、节点、打开WebUI、检查更新)
        self.nav_rail = self._build_nav_rail()
        self.root_hbox.pack_start(self.nav_rail, False, False, 0)

        # 2. 多视图容器
        self.view_stack = Gtk.Stack()
        if self.is_game_mode:
            self.root_hbox.set_halign(Gtk.Align.FILL)
            self.root_hbox.set_valign(Gtk.Align.FILL)
            self.root_hbox.set_margin_start(20)
            self.root_hbox.set_margin_end(20)
            self.root_hbox.set_margin_top(16)
            self.root_hbox.set_margin_bottom(16)
            self.root_hbox.set_spacing(18)
            self.nav_rail.set_valign(Gtk.Align.FILL)
            self.view_stack.set_homogeneous(True)
            self.view_stack.set_transition_type(Gtk.StackTransitionType.NONE)
            self.view_stack.set_hexpand(True)
            self.view_stack.set_vexpand(True)
            self.root_hbox.pack_start(self.view_stack, True, True, 0)
        else:
            self.root_hbox.set_size_request(812, 366)
            self.root_hbox.set_halign(Gtk.Align.FILL)
            self.root_hbox.set_valign(Gtk.Align.FILL)
            self.root_hbox.set_spacing(0)
            self.view_stack.set_transition_type(Gtk.StackTransitionType.NONE)
            self.root_hbox.pack_start(self.view_stack, True, True, 0)

        # Tab 1: 主面板视图 (游戏模式下为 _build_game_mode_ui，桌面模式下为 _build_home_view)
        if self.is_game_mode:
            self.home_view = self._build_game_mode_ui()
            self.home_view.set_hexpand(True)
            self.home_view.set_vexpand(True)
        else:
            self.home_view = self._build_home_view()
        self.view_stack.add_named(self.home_view, "panel")

        # Tab 2: 节点管理视图 (暗/亮主题自适应)
        self.nodes_view = self._build_nodes_view()
        if self.is_game_mode:
            self.nodes_view.set_hexpand(True)
            self.nodes_view.set_vexpand(True)
        self.view_stack.add_named(self.nodes_view, "nodes")

        self._start_tab = os.environ.pop("DEKISUGI_START_TAB", None)
        self.view_stack.set_visible_child_name("panel")
        self.gm_stack = self.view_stack  # 兼容引用

        if self.is_game_mode:
            try:
                self.gamepad = GamepadController(self)
            except Exception:
                pass
        
        self.overlay.add_overlay(self.toast_revealer)
        if not self.is_game_mode:
            NodeBubbleToolTip.get_instance().attach_to_overlay(self.overlay)
        self.overlay.show_all()
        
        if self._start_tab in ("panel", "nodes"):
            self._apply_start_tab(self._start_tab)
            GLib.idle_add(lambda: self._apply_start_tab(self._start_tab) or False)
        
        # 桌面模式才需要托盘
        if not self.is_game_mode:
            self.init_tray()

        # 初始化核心服务状态并在后台持续监控 (单守护线程长驻，0 堆栈震荡)
        self._core_status = "stopped"
        self._cached_mihomo_pid = None
        self._last_core_running = self._is_core_running()
        self._update_core_status_ui("running" if self._last_core_running else "stopped")
        self._update_mode_labels()
        self._update_nodes_view_state()
        self._sync_all_files_from_disk(force_overwrite=True)
        self._sync_all_system_toggles()
        self._init_config_file_watcher()
        self._start_core_status_monitor()

        # 启动时同步出站模式；仅在窗口可见且处于节点页或游戏模式时加载节点树，托盘静默启动延迟到打开面板/节点页再建树
        if self._last_core_running:
            self.clash_api.get_configs_async(self._on_configs_loaded)
            if self.is_game_mode or (not self._started_minimized and hasattr(self, 'view_stack') and self.view_stack.get_visible_child_name() == "nodes"):
                self._load_nodes_data()
        self.connect("map-event", lambda *_: self._cancel_hide_release_timer() or False)

        # 后台启动扫码配置服务
        threading.Thread(target=start_web_server, daemon=True).start()

        # 桌面模式下首启自动注册到 Steam/GameMode 并补齐封面（用户主动删除后不再强行复活）
        if not self.is_game_mode:
            self._auto_setup_gamemode_bg()
        self._start_core_compat_check_async()

    def _on_window_state_event(self, widget, event):
        NodeBubbleToolTip.get_instance().hide_tip()
        try:
            changed = getattr(event, "changed_mask", 0)
            new_st = getattr(event, "new_window_state", 0)
            uniconified = bool((changed & Gdk.WindowState.ICONIFIED) and not (new_st & Gdk.WindowState.ICONIFIED))
            if uniconified and self.get_visible():
                self._try_present_pending_core_compat_warning(from_foreground_show=True)
                if hasattr(self, "view_stack") and self.view_stack.get_visible_child_name() == "nodes" and self._is_core_running():
                    self._request_stale_structure_refresh()
        except Exception:
            pass
        return False

    def _show_core_incompatible_dialog(self, compat):
        with self._core_compat_lock:
            self._core_compat_warning_shown = True
            self._pending_core_compat_result = None
        msg = build_core_incompatible_dialog_message(compat)
        choice = CenterMsgBox.show_yes_no(
            self,
            msg,
            title="CPU 不兼容 / Incompatible CPU",
            icon="warning",
        )
        if choice == "yes":
            try:
                subprocess.Popen(["xdg-open", UpdateService.RELEASES_PAGE_URL], env=_clean_subprocess_env())
            except Exception as ex:
                CenterMsgBox.show_info(
                    self,
                    f"无法自动打开浏览器，请手动访问发布页下载兼容版：\n{UpdateService.RELEASES_PAGE_URL}\n\n{ex}",
                    title="打开链接失败 / Open URL Failed",
                )

    def _try_present_pending_core_compat_warning(self, from_foreground_show=False):
        try:
            if not self.get_visible() and not from_foreground_show:
                with self._core_compat_lock:
                    should_notify = bool(
                        getattr(self, "_started_minimized", False)
                        and not self._core_compat_warning_shown
                        and not self._core_compat_notify_shown
                        and self._pending_core_compat_result is not None
                    )
                    if should_notify:
                        self._core_compat_notify_shown = True
                if should_notify:
                    try:
                        if shutil.which("notify-send"):
                            subprocess.Popen(
                                [
                                    "notify-send",
                                    "-u", "critical",
                                    "Dekisugi — Incompatible CPU",
                                    "CPU lacks AVX2 (GOAMD64=v3). Please switch to the GOAMD64=v1 compatible build.",
                                ],
                                env=_clean_subprocess_env(),
                            )
                    except Exception:
                        pass
                return False

            with self._core_compat_lock:
                if self._core_compat_warning_shown or self._pending_core_compat_result is None:
                    return False
                pending = self._pending_core_compat_result
                self._pending_core_compat_result = None
                self._core_compat_warning_shown = True

            if self.get_visible():
                GLib.idle_add(lambda c=pending: self._show_core_incompatible_dialog(c) and False)
        except Exception:
            pass
        return False

    def _start_core_compat_check_async(self):
        def worker():
            try:
                compat = check_core_cpu_compatibility(self.base_dir, force_refresh=False)
                if not compat or compat.get("is_compatible", True):
                    return
                log_app_error(
                    "StartupCoreCompatCheck",
                    f"Reason={compat.get('reason_code')} Arch={compat.get('core_goamd64')} Detail={compat.get('detail_message')}",
                )
                with self._core_compat_lock:
                    if self._core_compat_warning_shown:
                        return
                    self._pending_core_compat_result = compat
                GLib.idle_add(lambda: self._try_present_pending_core_compat_warning(from_foreground_show=False) and False)
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True, name="CoreCpuCompatCheck").start()

    def _on_win_configure(self, widget, event):
        geom = (event.x, event.y, event.width, event.height)
        if self._last_win_geom is not None and geom != self._last_win_geom:
            NodeBubbleToolTip.get_instance().hide_tip()
        self._last_win_geom = geom
        return False

    def _is_nodes_view_active(self):
        return bool(
            getattr(self, "is_game_mode", False)
            or (self.get_visible() and hasattr(self, "view_stack") and self.view_stack.get_visible_child_name() == "nodes")
        )

    def _cancel_hide_release_timer(self):
        tid = getattr(self, "_hide_release_timer_id", None)
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
            self._hide_release_timer_id = None

    def _schedule_hide_release(self):
        self._cancel_hide_release_timer()
        if not getattr(self, "is_game_mode", False):
            self._hide_release_timer_id = GLib.timeout_add_seconds(10, self._on_hidden_idle_release)

    def _on_hidden_idle_release(self):
        self._hide_release_timer_id = None
        if not getattr(self, "is_game_mode", False) and not self.get_visible():
            self._release_nodes_widgets(clear_cache=True)
        return False

    def _release_group_children(self, g_card, gname):
        if g_card is None or getattr(g_card, "_destroyed", False):
            return
        grid = getattr(g_card, "grid", None)
        if grid is not None:
            for child in list(grid.get_children()):
                grid.remove(child)
                child.destroy()
        for k in [k for k in list(self._node_cards.keys()) if k[0] == gname]:
            self._node_cards.pop(k, None)
        g_card._node_grid_map = {}
        g_card._node_cards_list = []
        g_card._max_row = 0

    def _release_provider_children(self, p_card):
        if p_card is None or getattr(p_card, "_destroyed", False):
            return
        grid = getattr(p_card, "grid", None)
        if grid is not None:
            for child in list(grid.get_children()):
                grid.remove(child)
                child.destroy()
        p_card._node_grid_map = {}
        p_card._node_cards_list = []
        p_card._max_row = 0

    def _release_nodes_widgets(self, clear_cache=True):
        """释放节点管理页繁重的 GTK3 控件树及内存缓存，保留已展开分组记录以便下次无感重建。"""
        NodeBubbleToolTip.get_instance().hide_tip()
        for col_attr in ("groups_col_left", "groups_col_right", "providers_col_left", "providers_col_right"):
            col = getattr(self, col_attr, None)
            if col is not None:
                for child in list(col.get_children()):
                    col.remove(child)
                    child.destroy()
        self._group_cards.clear()
        self._node_cards.clear()
        self._provider_cards.clear()
        if hasattr(self, "_group_node_names_cache"):
            self._group_node_names_cache.clear()
        self._nodes_data_initialized = False
        if clear_cache:
            self._cached_proxies = {}
            self._cached_providers = {}
            try:
                with GroupIconHelper._lock:
                    GroupIconHelper._mem_cache.clear()
                    GroupIconHelper._surface_cache.clear()
            except Exception:
                pass
        trim_memory()
        try:
            GLib.timeout_add(300, lambda: trim_memory() or False)
        except Exception:
            pass

    def _on_delete_event(self, widget, event):
        NodeBubbleToolTip.get_instance().hide_tip()
        if self.is_game_mode:
            self._on_quit_app()
            return True
        widget.hide()
        trim_memory()
        self._schedule_hide_release()
        return True

    def _on_quit_app(self):
        NodeBubbleToolTip.get_instance().hide_tip()
        if self._is_core_running():
            if not self.is_game_mode:
                action = ExitConfirmDialog.show(self)
                if action == "cancel":
                    return
                if action == "stop_and_exit":
                    self._core_monitor_active = False
                    self._user_stopping_or_restarting = True
                    self._last_core_running = False
                    self._cached_mihomo_pid = None
                    graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=True)
        else:
            clear_system_proxy_completely()
        self._core_monitor_active = False
        self._user_stopping_or_restarting = True
        app = self.get_application()
        if app:
            app.quit()
        sys.exit(0)

    def _apply_start_tab(self, tab_name):
        if not hasattr(self, 'view_stack'):
            return False
        self.view_stack.set_visible_child_name(tab_name)
        if tab_name == "nodes":
            if hasattr(self, 'btn_nav_panel') and self.btn_nav_panel:
                self.btn_nav_panel.set_active_state(False)
            if hasattr(self, 'btn_nav_nodes') and self.btn_nav_nodes:
                self.btn_nav_nodes.set_active_state(True)
            if not self._group_cards and self._is_core_running():
                self._load_nodes_data()
            GLib.idle_add(self._auto_focus_nodes_view)
        elif tab_name == "panel":
            if hasattr(self, 'btn_nav_panel') and self.btn_nav_panel:
                self.btn_nav_panel.set_active_state(True)
            if hasattr(self, 'btn_nav_nodes') and self.btn_nav_nodes:
                self.btn_nav_nodes.set_active_state(False)
        return False

    def _log_hotplug(self, msg):
        try:
            import time
            os.makedirs(LOG_DIR, exist_ok=True)
            log_file = os.path.join(LOG_DIR, "hotplug_debug.log")
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            line = f"[{ts}] {msg}\n"
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(line)
            print(f"[ScreenHotplug] {msg}")
        except Exception:
            pass

    def _detect_active_resolution(self):
        """综合 DRM 物理显卡接口 (真实 EDID/连接/启用状态)、XRandR 与 GDK 监视器，权威识别当前生效的物理屏幕分辨率"""
        import re, subprocess, glob

        # 1. 优先从 Linux DRM 硬件层探查（最真实、最不受 Xwayland 缓存干扰）
        ext_enabled = None
        ext_connected = None
        builtin_enabled = None
        builtin_connected = None
        try:
            for p in sorted(glob.glob('/sys/class/drm/card*-*')):
                name = os.path.basename(p)
                st_file = os.path.join(p, 'status')
                en_file = os.path.join(p, 'enabled')
                modes_file = os.path.join(p, 'modes')
                edid_file = os.path.join(p, 'edid')

                status = open(st_file).read().strip() if os.path.exists(st_file) else ''
                enabled = open(en_file).read().strip() if os.path.exists(en_file) else ''
                mode = ''
                if os.path.exists(modes_file):
                    lines = open(modes_file).read().splitlines()
                    if lines:
                        mode = lines[0]
                edid_len = 0
                if os.path.exists(edid_file):
                    try:
                        with open(edid_file, 'rb') as ef:
                            edid_len = len(ef.read())
                    except Exception:
                        pass

                m_dim = None
                if mode and 'x' in mode:
                    parts = mode.split('x')
                    try:
                        m_dim = (int(parts[0]), int(parts[1]))
                    except Exception:
                        pass

                if 'eDP' in name:
                    if status == 'connected' and m_dim:
                        item = (m_dim[0], m_dim[1], f'{name}:{enabled}:{status}')
                        if enabled == 'enabled':
                            builtin_enabled = item
                        else:
                            builtin_connected = item
                else:
                    if status == 'connected' and edid_len > 0 and m_dim:
                        item = (m_dim[0], m_dim[1], f'{name}:{enabled}:{status}')
                        if enabled == 'enabled':
                            ext_enabled = item
                        else:
                            ext_connected = item

            if ext_enabled:
                return (ext_enabled[0], ext_enabled[1], f'drm_ext({ext_enabled[2]})')
            if builtin_enabled:
                return (builtin_enabled[0], builtin_enabled[1], f'drm_builtin({builtin_enabled[2]})')
            if ext_connected:
                return (ext_connected[0], ext_connected[1], f'drm_ext({ext_connected[2]})')
            if builtin_connected:
                return (builtin_connected[0], builtin_connected[1], f'drm_builtin({builtin_connected[2]})')
        except Exception:
            pass

        # 2. 备选：从 XRandR 获取
        try:
            w, h = self._get_xrandr_current_size()
            if w > 0 and h > 0:
                return (w, h, 'xrandr')
        except Exception:
            pass

        # 3. 备选：从 GDK 监视器获取
        try:
            display = Gdk.Display.get_default()
            if display:
                n_mons = display.get_n_monitors() if hasattr(display, 'get_n_monitors') else 0
                mon = display.get_primary_monitor() or (display.get_monitor(0) if n_mons > 0 else None)
                if mon:
                    geom = mon.get_geometry()
                    if geom.width > 0 and geom.height > 0:
                        return (geom.width, geom.height, 'gdk')
        except Exception:
            pass

        return (1920, 1200, 'fallback')

    def _get_display_signature(self):
        """纯 DRM 物理显示器硬件指纹 (连接/启用/主模式/EDID长度)，无子进程且不受自身 Xwayland resize 反向触发"""
        import glob

        drm_state = []
        for p in sorted(glob.glob('/sys/class/drm/card*-*')):
            name = os.path.basename(p)
            def r(fn):
                f = os.path.join(p, fn)
                if not os.path.exists(f):
                    return ''
                try:
                    with open(f, 'r', errors='ignore') as fp:
                        return fp.read().strip()
                except Exception:
                    return ''
            edid_f = os.path.join(p, 'edid')
            edid_len = 0
            if os.path.exists(edid_f):
                try:
                    with open(edid_f, 'rb') as fp:
                        edid_len = len(fp.read())
                except Exception:
                    pass
            drm_state.append((name, r('status'), r('enabled'), tuple(r('modes').splitlines()[:1]), edid_len))

        return tuple(drm_state)

    def _is_real_gamescope_session(self):
        return (
            os.environ.get("XDG_CURRENT_DESKTOP") == "gamescope"
            or os.environ.get("SteamTenfoot") == "1"
        ) and os.environ.get("DEKISUGI_TEST_GAMEMODE") != "1"

    def _get_xrandr_current_size(self):
        """查询当前 XRandR 视口分辨率（剥离 Steam LD_PRELOAD 以防核心转储或告警刷屏）"""
        try:
            out = subprocess.check_output(
                ["xrandr", "--current"],
                env=_clean_subprocess_env(),
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=0.5,
            )
            m = re.search(r"current\s+(\d+)\s*x\s*(\d+)", out)
            if m:
                w, h = int(m.group(1)), int(m.group(2))
                if w > 0 and h > 0:
                    return (w, h)
        except Exception:
            pass
        return (0, 0)

    def _get_gamescope_xwayland_server_id(self):
        """读取当前 Xwayland 实例的 Gamescope Server ID (X11 根窗口属性 GAMESCOPE_XWAYLAND_SERVER_ID)"""
        try:
            r = subprocess.run(
                ["xprop", "-root", "GAMESCOPE_XWAYLAND_SERVER_ID"],
                env=_clean_subprocess_env(),
                capture_output=True,
                text=True,
                timeout=0.4,
            )
            if r.returncode == 0:
                m = re.search(r"=\s*(\d+)", r.stdout or "")
                if m:
                    return int(m.group(1))
        except Exception:
            pass
        disp = os.environ.get("DISPLAY", "")
        m = re.search(r":(\d+)", disp)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass
        return 1

    def _request_gamescope_xwayland_mode(self, target_w, target_h):
        """通过 Gamescope 原生 X11 Atom (GAMESCOPE_XWAYLAND_MODE_CONTROL) 动态调整当前 Xwayland 实例分辨率（单次生效不重复提交）"""
        clean_env = _clean_subprocess_env()
        server_id = self._get_gamescope_xwayland_server_id()
        target_size = (int(target_w), int(target_h))
        payload = f"{server_id}, {target_size[0]}, {target_size[1]}, 0"

        def _send_and_wait(cmd):
            try:
                r = subprocess.run(cmd, env=clean_env, capture_output=True, text=True, timeout=0.5)
                if r.returncode == 0:
                    self._log_hotplug(f"Gamescope mode control sent ({' '.join(cmd[:3])}): {payload}")
                    deadline = time.time() + 0.25
                    while time.time() < deadline:
                        if self._get_xrandr_current_size() == target_size:
                            self._log_hotplug(f"Gamescope Xwayland #{server_id} resized to {target_size[0]}x{target_size[1]}")
                            return True, True
                        time.sleep(0.03)
                    return True, False
                else:
                    self._log_hotplug(f"Gamescope mode control rc={r.returncode}: {(r.stderr or '').strip()}")
            except Exception as e:
                self._log_hotplug(f"Gamescope mode control error: {e}")
            return False, False

        cmd_root = ["xprop", "-root", "-f", "GAMESCOPE_XWAYLAND_MODE_CONTROL", "32c", "-set", "GAMESCOPE_XWAYLAND_MODE_CONTROL", payload]
        ok, resized = _send_and_wait(cmd_root)
        if resized:
            return True

        cur_disp = os.environ.get("DISPLAY", "")
        if cur_disp != ":0" and os.path.exists("/tmp/.X11-unix/X0"):
            cmd_d0 = ["xprop", "-display", ":0", "-root", "-f", "GAMESCOPE_XWAYLAND_MODE_CONTROL", "32c", "-set", "GAMESCOPE_XWAYLAND_MODE_CONTROL", payload]
            ok0, resized0 = _send_and_wait(cmd_d0)
            ok = ok or ok0
            if resized0:
                return True
        return ok

    def _set_xrandr_resolution(self, target_w, target_h):
        """通过 Gamescope Xwayland Mode Control 及 XRandR 协议更新渲染视口尺寸"""
        try:
            target_w = int(target_w)
            target_h = int(target_h)
            target_mode = f"{target_w}x{target_h}"
            clean_env = _clean_subprocess_env()

            if self._get_xrandr_current_size() == (target_w, target_h):
                self._log_hotplug(f"XRandR already at {target_mode}, skipping switch")
                return True

            self._log_hotplug(f"Requesting XRandR resolution switch to {target_mode}...")

            is_real_gamescope = self._is_real_gamescope_session()
            if is_real_gamescope:
                self._request_gamescope_xwayland_mode(target_w, target_h)
                if self._get_xrandr_current_size() == (target_w, target_h):
                    return True

            # 1. 尝试直接通过 -s / --size 设置 (Xwayland 标准 emulation)
            r = subprocess.run(["xrandr", "-s", target_mode], env=clean_env, capture_output=True, text=True, timeout=0.5)
            if r.returncode == 0:
                self._log_hotplug(f"xrandr -s {target_mode} succeeded")
                return True
            else:
                self._log_hotplug(f"xrandr -s {target_mode} returned {r.returncode}: {r.stderr.strip() or 'failed'}")

            # 2. 定位当前 connected 的 output 并在已有 mode 中显式切换
            out = subprocess.check_output(["xrandr", "--current"], env=clean_env, text=True, stderr=subprocess.DEVNULL, timeout=0.5)
            output_name = None
            current_modes = []
            capture = False
            for line in out.splitlines():
                m = re.match(r'^(\S+)\s+connected', line)
                if m:
                    if output_name is None:
                        output_name = m.group(1)
                        capture = True
                    else:
                        capture = False
                elif capture and line.startswith('   '):
                    mode_name = line.strip().split()[0]
                    current_modes.append(mode_name)
                elif not line.startswith('   '):
                    capture = False

            if not output_name:
                output_name = "XWAYLAND0"

            if any(target_mode == m or target_mode in m for m in current_modes):
                r = subprocess.run(["xrandr", "--output", output_name, "--mode", target_mode], env=clean_env, capture_output=True, text=True, timeout=0.5)
                if r.returncode == 0:
                    self._log_hotplug(f"xrandr --output {output_name} --mode {target_mode} succeeded")
                    return True
                else:
                    self._log_hotplug(f"xrandr --output {output_name} --mode {target_mode} failed: {r.stderr.strip()}")

            # Gamescope / Xwayland 不支持传统 modeline 注入，跳过 --newmode 以免 xrandr SIGSEGV
            is_xwayland = is_real_gamescope or "xwayland" in output_name.lower() or "gamescope" in output_name.lower()
            if is_xwayland:
                return self._get_xrandr_current_size() == (target_w, target_h)

            # 3. 物理 X11 输出动态 modeline 切换
            modeline_defs = {
                (1920, 1200): ["1920x1200", "193.25", "1920", "2056", "2256", "2592", "1200", "1203", "1209", "1245", "-hsync", "+vsync"],
                (2560, 1080): ["2560x1080", "230.00", "2560", "2720", "2992", "3424", "1080", "1083", "1093", "1120", "-hsync", "+vsync"],
                (1920, 1080): ["1920x1080", "173.00", "1920", "2048", "2248", "2576", "1080", "1083", "1088", "1120", "-hsync", "+vsync"],
                (2560, 1440): ["2560x1440", "312.25", "2560", "2752", "3024", "3488", "1440", "1443", "1448", "1493", "-hsync", "+vsync"],
            }
            if (target_w, target_h) in modeline_defs:
                params = modeline_defs[(target_w, target_h)]
                mode_lbl = params[0]
                subprocess.run(["xrandr", "--newmode"] + params, env=clean_env, capture_output=True, timeout=0.5)
                subprocess.run(["xrandr", "--addmode", output_name, mode_lbl], env=clean_env, capture_output=True, timeout=0.5)
                r = subprocess.run(["xrandr", "--output", output_name, "--mode", mode_lbl], env=clean_env, capture_output=True, text=True, timeout=0.5)
                if r.returncode == 0:
                    self._log_hotplug(f"xrandr dynamic mode {mode_lbl} succeeded")
                    return True
                else:
                    self._log_hotplug(f"xrandr dynamic mode {mode_lbl} failed: {r.stderr.strip()}")
        except Exception as e:
            self._log_hotplug(f"Error in _set_xrandr_resolution: {e}")
        return False

    def _poll_drm_display_change(self):
        """心跳轮询物理显示器 DRM 热插拔事件（快速感知拔插，无子进程开销）"""
        if not getattr(self, 'is_game_mode', False):
            return True
        try:
            current_sig = self._get_display_signature()
            last_sig = getattr(self, '_last_display_sig', None)
            if last_sig is None:
                self._last_display_sig = current_sig
                return True
            if current_sig != last_sig:
                self._last_display_sig = current_sig
                sw, sh, src = self._detect_active_resolution()
                alloc = self.get_allocation()
                if getattr(self, '_last_applied_res', None) == (sw, sh) and alloc.width == sw and alloc.height == sh:
                    return True
                self._log_hotplug(f"Display hardware change detected! target={sw}x{sh} ({src})")
                self._schedule_screen_readapt()
        except Exception as e:
            self._log_hotplug(f"Display poll error: {e}")
        return True

    def _schedule_screen_readapt(self):
        """100ms 去抖动自适应显示器分辨率变动，若同目标已在调度或已完成则不重复触发"""
        if not getattr(self, 'is_game_mode', False):
            return
        sw, sh, _ = self._detect_active_resolution()
        alloc = self.get_allocation()
        if getattr(self, '_last_applied_res', None) == (sw, sh) and alloc.width == sw and alloc.height == sh:
            return
        if getattr(self, '_screen_readapt_timer', None) and getattr(self, '_pending_readapt_res', None) == (sw, sh):
            return
        if getattr(self, '_verify_adapt_timer', None):
            try:
                GLib.source_remove(self._verify_adapt_timer)
            except Exception:
                pass
            self._verify_adapt_timer = None
        if getattr(self, '_screen_readapt_timer', None):
            try:
                GLib.source_remove(self._screen_readapt_timer)
            except Exception:
                pass
            self._screen_readapt_timer = None
        self._pending_readapt_res = (sw, sh)
        self._screen_readapt_timer = GLib.timeout_add(100, lambda: self._apply_screen_readapt(0))

    def _apply_screen_readapt(self, kms_wait_count=0):
        try:
            self._screen_readapt_timer = None
            self._pending_readapt_res = None
            if getattr(self, '_verify_adapt_timer', None):
                try:
                    GLib.source_remove(self._verify_adapt_timer)
                except Exception:
                    pass
                self._verify_adapt_timer = None

            sw, sh, src = self._detect_active_resolution()
            is_real_gamescope = self._is_real_gamescope_session()

            # 若内核 DRM 尚在切换中间态 (enabled 未就绪)，短暂退避 100ms 待 Gamescope 输出切换完再调整，防止尺寸被钳位
            if is_real_gamescope and ":enabled:" not in src and kms_wait_count < 4:
                self._pending_readapt_res = (sw, sh)
                self._screen_readapt_timer = GLib.timeout_add(100, lambda: self._apply_screen_readapt(kms_wait_count + 1))
                return False

            alloc = self.get_allocation()
            if (
                self._get_xrandr_current_size() == (sw, sh)
                and alloc.width == sw
                and alloc.height == sh
                and getattr(self, '_gm_last_w', 0) == sw
                and getattr(self, '_gm_last_h', 0) == sh
            ):
                self._last_applied_res = (sw, sh)
                return False

            self._log_hotplug(f"Applying in-place screen readapt to {sw}x{sh} (source: {src})")

            # 1. 优先通过 Gamescope Mode Control + XRandR 更新底层 Xwayland 渲染尺寸
            if getattr(self, 'is_game_mode', False):
                self._set_xrandr_resolution(sw, sh)

            # 2. 保持全屏连续性，不在此处 unfullscreen() 以避免产生 1~3 帧的非全屏拉伸闪屏
            self._last_applied_res = (sw, sh)
            self._gm_last_w = 0
            self._gm_last_h = 0

            self.set_default_size(sw, sh)
            self.resize(sw, sh)
            if is_real_gamescope and not getattr(self, '_is_fs', False):
                self.fullscreen()
                self._is_fs = True

            self.queue_resize()
            self.queue_draw()

            # 3. 延迟 450ms 校验实际窗口尺寸；若首次未生效再 fallback 触发 unfullscreen/fullscreen 或受保护地 os.execv
            if is_real_gamescope:
                def _verify_adaptation(attempt=1):
                    self._verify_adapt_timer = None
                    try:
                        alloc = self.get_allocation()
                        sw_cur, sh_cur, _ = self._detect_active_resolution()
                        self._log_hotplug(f"Adaptation check (attempt {attempt}): alloc={alloc.width}x{alloc.height}, target={sw_cur}x{sh_cur}")
                        if alloc.width == sw_cur and alloc.height == sh_cur:
                            self._last_applied_res = (sw_cur, sh_cur)
                            self._log_hotplug(f"Adaptation verified: {alloc.width}x{alloc.height}")
                            return False
                        if attempt == 1:
                            self._request_gamescope_xwayland_mode(sw_cur, sh_cur)
                            self._last_applied_res = (sw_cur, sh_cur)
                            self._gm_last_w = 0
                            self._gm_last_h = 0
                            self.set_default_size(sw_cur, sh_cur)
                            self.unfullscreen()
                            self.resize(sw_cur, sh_cur)
                            self.fullscreen()
                            self._is_fs = True
                            self.queue_resize()
                            self.queue_draw()
                            self._verify_adapt_timer = GLib.timeout_add(550, lambda: _verify_adaptation(attempt=2))
                            return False
                        last_execv = os.environ.get("DEKISUGI_HOTPLUG_LAST_EXECV", "")
                        if last_execv:
                            try:
                                l_res, l_ts = last_execv.rsplit(":", 1)
                                if l_res == f"{sw_cur}x{sh_cur}" and (time.time() - float(l_ts)) < 10.0:
                                    self._log_hotplug(f"Skipping os.execv loop guard for {l_res}")
                                    return False
                            except Exception:
                                pass
                        self._log_hotplug(f"In-place resize incomplete ({alloc.width}x{alloc.height} != {sw_cur}x{sh_cur}), executing os.execv restart fallback...")
                        self._do_hotplug_restart()
                    except Exception as err:
                        self._log_hotplug(f"Adaptation verify error: {err}")
                    return False

                self._verify_adapt_timer = GLib.timeout_add(450, lambda: _verify_adaptation(attempt=1))
        except Exception as e:
            self._log_hotplug(f"Error in _apply_screen_readapt: {e}")
        return False

    def _do_hotplug_restart(self):
        try:
            self._hotplug_restart_timer = None
            cur_tab = self.view_stack.get_visible_child_name() if hasattr(self, 'view_stack') else 'panel'
            os.environ["DEKISUGI_START_TAB"] = cur_tab or 'panel'

            is_real_gamescope = self._is_real_gamescope_session()

            phys_w, phys_h, res_src = self._detect_active_resolution()
            self._log_hotplug(
                f"Display change settled. Detected active physical resolution: {phys_w}x{phys_h} ({res_src}), tab={cur_tab}, gamescope={is_real_gamescope}"
            )

            if is_real_gamescope:
                self._set_xrandr_resolution(phys_w, phys_h)
                os.environ["DEKISUGI_HOTPLUG_LAST_EXECV"] = f"{phys_w}x{phys_h}:{int(time.time())}"
                self._log_hotplug("Restarting UI process via os.execv to rebuild Gamescope surface...")
                main_script = os.path.abspath(__file__)
                args = [sys.executable, main_script]
                for a in sys.argv[1:]:
                    if os.path.abspath(a) != main_script:
                        args.append(a)

                sys.stdout.flush()
                sys.stderr.flush()
                try:
                    os.execv(sys.executable, args)
                except Exception as e:
                    self._log_hotplug(f"os.execv failed: {e}, falling back to in-place readapt")
                    self._apply_screen_readapt()
            else:
                self._log_hotplug("Desktop environment: applying smooth in-place screen readapt...")
                self._apply_screen_readapt()
        except Exception as err:
            import traceback
            self._log_hotplug(f"CRITICAL in _do_hotplug_restart: {err}\n{traceback.format_exc()}")
        return False

    def _read_enhanced_urls_from_config(self):
        yaml_file = os.path.join(self.config_dir, "config.yaml")
        if not os.path.exists(yaml_file):
            return ["", "", ""]
        try:
            with open(yaml_file, "r", encoding="utf-8") as f:
                content = f.read()
            return extract_subscription_urls(content)
        except Exception:
            return ["", "", ""]

    def _write_enhanced_urls_to_config(self, urls):
        try:
            save_subscription_urls_to_yaml(self.config_dir, urls)
        except Exception as e:
            log_app_error("_write_enhanced_urls_to_config", e)
            print(f"Error writing proxy-providers: {e}")

    def _load_settings(self):
        default_settings = {
            "RunMode": "enhanced",
            "TunMode": False,
            "GameModeRegistered": False,
            "DesktopShortcutCreated": False,
            "NativeUrl": "",
            "urls": ["", "", ""],
            "OriginalHosts": "hosts:\n  services.googleapis.cn: services.googleapis.com",
            "OriginalDns": DEFAULT_DNS_BLOCK,
            "OriginalUi": "mixed-port: 7890\nredir-port: 7891\ntproxy-port: 1536\nexternal-controller: 127.0.0.1:9090\nexternal-ui-url: \"https://github.com/Zephyruso/zashboard/releases/latest/download/dist.zip\"\nexternal-ui: \"./Web/Zash/\"\nsecret: \"\"\nallow-lan: true",
            "OriginalTun": DEFAULT_TUN_BLOCK
        }
        if os.path.exists(self.settings_file):
            try:
                with open(self.settings_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if "mode" in data and "RunMode" not in data:
                        data["RunMode"] = data.pop("mode")
                    if "tun_mode" in data and "TunMode" not in data:
                        data["TunMode"] = data.pop("tun_mode")
                    if "native_url" in data and "NativeUrl" not in data:
                        data["NativeUrl"] = data.pop("native_url")
                    default_settings.update(data)
            except Exception as e:
                print(f"Error loading settings: {e}")
        return default_settings

    def _save_settings(self):
        try:
            with open(self.settings_file, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=4, ensure_ascii=False)
        except Exception as e:
            log_app_error("_save_settings", e)
            print(f"Error saving settings: {e}")

    def _init_config_file_watcher(self):
        try:
            if getattr(self, "_config_monitor", None):
                return
            cfg_gfile = Gio.File.new_for_path(self.config_dir)
            self._config_monitor = cfg_gfile.monitor_directory(Gio.FileMonitorFlags.NONE, None)
            watched_names = {"config.yaml", "original.yaml", "settings.json"}

            def _on_dir_changed(_mon, gfile, other_file, event_type):
                bname = gfile.get_basename() if gfile else ""
                oname = other_file.get_basename() if other_file else ""
                if bname not in watched_names and oname not in watched_names:
                    return
                if getattr(self, "_config_debounce_id", None):
                    try:
                        GLib.source_remove(self._config_debounce_id)
                    except Exception:
                        pass
                def _debounced():
                    self._config_debounce_id = None
                    self._sync_all_files_from_disk(force_overwrite=False)
                    return False
                self._config_debounce_id = GLib.timeout_add(300, _debounced)

            self._config_monitor.connect("changed", _on_dir_changed)
        except Exception as e:
            log_app_error("_init_config_file_watcher", e)

    def _apply_disk_url_to_entry(self, entry, new_val, snapshot_idx, force_overwrite):
        if not entry:
            return
        safe_new = new_val or ""
        cur_text = entry.get_text().strip()
        old_snap = self._synced_urls_snapshot[snapshot_idx] if snapshot_idx >= 0 else self._synced_native_snapshot
        user_editing_draft = entry.has_focus() and cur_text != old_snap
        if force_overwrite or not user_editing_draft:
            if cur_text != safe_new:
                entry.set_text(safe_new)
            if snapshot_idx >= 0:
                self._synced_urls_snapshot[snapshot_idx] = safe_new
            else:
                self._synced_native_snapshot = safe_new

    def _sync_all_files_from_disk(self, force_overwrite=False):
        try:
            disk_urls = self._read_enhanced_urls_from_config()
            entries = [
                getattr(self, "entry_url_main", None),
                getattr(self, "entry_url_sub1", None),
                getattr(self, "entry_url_sub2", None),
            ]
            for i, e in enumerate(entries):
                self._apply_disk_url_to_entry(e, disk_urls[i] if i < len(disk_urls) else "", i, force_overwrite)
            if hasattr(self, "_gm_url_entries") and self._gm_url_entries:
                for i, e in enumerate(self._gm_url_entries):
                    self._apply_disk_url_to_entry(e, disk_urls[i] if i < len(disk_urls) else "", i, force_overwrite)

            if os.path.exists(self.settings_file):
                try:
                    with open(self.settings_file, "r", encoding="utf-8") as f:
                        disk_s = json.load(f)
                    if "RunMode" in disk_s and disk_s["RunMode"] != self.settings.get("RunMode"):
                        self.settings["RunMode"] = disk_s["RunMode"]
                        self._update_mode_labels()
                        self._update_nodes_view_state()
                    nat_url = (disk_s.get("NativeUrl") or "").strip()
                    self.settings["NativeUrl"] = nat_url
                    self._apply_disk_url_to_entry(getattr(self, "native_entry", None), nat_url, -1, force_overwrite)
                    self._apply_disk_url_to_entry(getattr(self, "gm_native_entry", None), nat_url, -1, force_overwrite)
                except Exception:
                    pass
        except Exception as e:
            log_app_error("_sync_all_files_from_disk", e)

    def _sync_all_system_toggles(self):
        """Probe physical TUN state and autostart state without mutating system config."""
        def _probe():
            try:
                live_tun = _query_live_tun_state(get_configured_controller_port(self.base_dir), timeout=0.3) if self._is_core_running() else None
                real_tun = live_tun if live_tun is not None else _is_tun_enabled_in_active_yaml(self.base_dir)
                real_auto = self._is_autostart_enabled()
                real_portal = self._is_portal_disabled()
                def _apply():
                    if not getattr(self, "_tun_busy", False):
                        self.settings["TunMode"] = real_tun
                        self._safe_sync_tun_switches(real_tun)
                    if not getattr(self, "_autostart_busy", False):
                        self._safe_sync_autostart_switches(real_auto)
                    if not getattr(self, "_portal_busy", False):
                        self._safe_sync_portal_switches(real_portal)
                    return False
                GLib.idle_add(_apply)
            except Exception:
                pass
        threading.Thread(target=_probe, daemon=True).start()

    def _rebuild_ui(self):
        for child in self.main_box.get_children():
            self.main_box.remove(child)
        self.main_box.pack_start(self._build_top_bar(), False, False, 0)
        main_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        main_hbox.set_homogeneous(True)
        self.enhanced_box = self._build_left_col()
        self.native_box = self._build_right_col()
        main_hbox.pack_start(self.enhanced_box, True, True, 0)
        main_hbox.pack_start(self.native_box, True, True, 0)
        self.main_box.pack_start(main_hbox, True, True, 0)
        self.overlay.show_all()
        self._update_mode_labels()
        self._update_core_status_ui()
        self._sync_all_files_from_disk(force_overwrite=True)

    def _set_run_mode(self, new_mode):
        if self.settings.get("RunMode") == new_mode:
            return
        if getattr(self, '_is_restarting', False):
            self._toast("⏳ 核心正在重启中，请稍候...")
            return

        if new_mode == "native":
            nat_path = os.path.join(self.base_dir, "config", "original.yaml")
            if not os.path.exists(nat_path) or os.path.getsize(nat_path) < 20:
                CenterMsgBox.show_warning(
                    self,
                    "未找到有效的原生配置文件 original.yaml！\n\n请先在右侧面板点击【下载原生配置】成功后再切换模式。\nOriginal config original.yaml not found, please fetch it first.",
                    title="提示 / Notice",
                )
                self._update_mode_labels()
                return
            ok, err = test_yaml_config_with_core(self.base_dir, nat_path, timeout_sec=12)
            if not ok:
                CenterMsgBox.show_error(
                    self,
                    "原生配置文件 original.yaml 未通过 mihomo -t 校验：\nOriginal config original.yaml failed mihomo -t validation:\n\n" +
                    (err or "请检查配置语法或重新下载配置。\nPlease check the config syntax or re-download it."),
                    title="原生配置无效 / Invalid Config",
                )
                self._update_mode_labels()
                return

        self.settings["RunMode"] = new_mode
        self._save_settings()
        self._update_mode_labels()
        self._update_nodes_view_state()

        self._cached_proxies = {}
        self._cached_providers = {}
        self._expanded_groups.clear()
        self._expanded_providers.clear()
        self._last_auto_delay_test_ts = 0.0
        self._testing_groups.clear()
        self._testing_providers.clear()
        NodeBubbleToolTip.get_instance().hide_tip()

        mode_zh = "原生模式" if new_mode == "native" else "增强模式"
        is_running = (getattr(self, '_core_status', '') == "running") or self._is_core_running()
        if is_running:
            self._toast(f"🔄 已切换至{mode_zh}，正在自动重启核心...")
            self._on_restart_engine(None)
        else:
            self._toast(f"✅ 已切换至{mode_zh} (核心未运行)")
            if self._is_nodes_view_active():
                self._load_nodes_data()
            else:
                self._release_nodes_widgets(clear_cache=True)

    def _make_card_container(self, zh):
        overlay = Gtk.Overlay()
        overlay.set_margin_top(2)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.get_style_context().add_class("card-frame-box")
        card.set_margin_top(8)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        content.set_margin_start(10)
        content.set_margin_end(10)
        content.set_margin_top(6)
        content.set_margin_bottom(8)
        card.pack_start(content, True, True, 0)
        overlay.add(card)

        lbl_title = Gtk.Label(label=zh)
        lbl_title.get_style_context().add_class("card-header-badge")
        lbl_title.set_halign(Gtk.Align.START)
        lbl_title.set_valign(Gtk.Align.START)
        lbl_title.set_margin_start(14)
        lbl_title.set_margin_top(0)
        overlay.add_overlay(lbl_title)

        return overlay, content, lbl_title

    def _make_card_frame(self, zh):
        f = Gtk.Frame()
        f.get_style_context().add_class("group-frame")
        f.set_margin_top(8)

        lbl_zh = Gtk.Label(label=zh)
        lbl_zh.get_style_context().add_class("card-title-zh")
        lbl_zh.set_margin_start(10)
        lbl_zh.set_margin_end(6)
        f.set_label_widget(lbl_zh)
        return f

    def _make_two_line_btn(self, zh, en, css_class, callback, icon_name=None):
        btn = Gtk.Button()
        btn.get_style_context().add_class(css_class)
        
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        
        if icon_name:
            img = make_boxed_btn_image(icon_name, 20, _boxed_btn_icon_color(css_class))
            box.pack_start(img, False, False, 0)
            
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        vbox.set_valign(Gtk.Align.CENTER)
        
        lbl_zh = Gtk.Label(label=zh)
        lbl_zh.get_style_context().add_class("btn-lbl-zh")
        lbl_zh.set_xalign(0.0)
        
        lbl_en = Gtk.Label(label=en)
        lbl_en.get_style_context().add_class("btn-lbl-en")
        lbl_en.set_xalign(0.0)
        
        vbox.pack_start(lbl_zh, False, False, 0)
        vbox.pack_start(lbl_en, False, False, 0)
        
        box.pack_start(vbox, False, False, 0)
        btn.add(box)
        btn._lbl_zh = lbl_zh
        btn._lbl_en = lbl_en
        
        if callback:
            btn.connect("clicked", callback)
        return btn

    def _make_two_line_label(self, zh, en, xalign=0.5):
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        vbox.set_valign(Gtk.Align.CENTER)
        lbl_zh = Gtk.Label(label=zh)
        lbl_zh.set_xalign(xalign)
        lbl_zh.get_style_context().add_class("topbar-switch-lbl-zh")
        lbl_en = Gtk.Label(label=en)
        lbl_en.set_xalign(xalign)
        lbl_en.get_style_context().add_class("topbar-switch-lbl-en")
        vbox.pack_start(lbl_zh, False, False, 0)
        vbox.pack_start(lbl_en, False, False, 0)
        return vbox

    # ============================================================
    #  侧边栏导航与多视图构建 (Bazzite Desktop)
    # ============================================================
    def _build_nav_rail(self):
        nav_rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        nav_rail.get_style_context().add_class("nav-rail-box")
        width = 54 if getattr(self, 'is_game_mode', False) else 60
        nav_rail.set_size_request(width, -1)

        self.btn_nav_panel = NavRailButton("面板", "Panel", SVG_DASHBOARD, self._on_nav_panel)
        self.btn_nav_nodes = NavRailButton("节点", "Nodes", SVG_NODES, self._on_nav_nodes)
        self.btn_nav_webui = NavRailButton("网页", "WebUI", SVG_WEBUI, lambda _: self._on_open_panel(None), is_action=True)
        self.btn_nav_update = NavRailButton("更新", "Update", SVG_UPDATE, lambda _: self._on_check_update(None), is_action=True)

        nav_rail.pack_start(self.btn_nav_panel, False, False, 0)
        nav_rail.pack_start(self.btn_nav_nodes, False, False, 0)

        spacer = Gtk.Box()
        nav_rail.pack_start(spacer, True, True, 0)

        if not getattr(self, 'is_game_mode', False):
            self.btn_nav_gamemode = NavRailButton("游戏模式", "Steam", SVG_GAMEPAD, lambda _: self._on_add_to_gamemode(None), is_action=True)
            self.btn_nav_gamemode.set_no_show_all(True)
            self.btn_nav_gamemode.hide()
            nav_rail.pack_start(self.btn_nav_gamemode, False, False, 0)

        nav_rail.pack_start(self.btn_nav_webui, False, False, 0)
        nav_rail.pack_start(self.btn_nav_update, False, False, 0)

        self.btn_nav_panel.set_active_state(True)
        return nav_rail

    def _on_nav_panel(self, btn):
        NodeBubbleToolTip.get_instance().hide_tip()
        if hasattr(self, 'btn_nav_panel') and self.btn_nav_panel:
            self.btn_nav_panel.set_active_state(True)
        if hasattr(self, 'btn_nav_nodes') and self.btn_nav_nodes:
            self.btn_nav_nodes.set_active_state(False)
        self.view_stack.set_visible_child_name("panel")
        self.queue_resize()
        trim_memory()

    def _ensure_widget_visible(self, widget):
        """自动调整滚动条让聚焦控件滚入视野 (保护性平滑位移，防止反复振荡)"""
        if not widget:
            return
        parent = widget.get_parent()
        while parent and not isinstance(parent, Gtk.ScrolledWindow):
            parent = parent.get_parent()
        if parent and isinstance(parent, Gtk.ScrolledWindow):
            adj = parent.get_vadjustment()
            if adj:
                pt_scr = widget.translate_coordinates(parent, 0, 0)
                if pt_scr:
                    by = pt_scr[1]
                    bh = widget.get_allocation().height
                    ph = parent.get_allocation().height
                    if by < 20:
                        adj.set_value(max(0, adj.get_value() + by - 30))
                    elif by + bh > ph - 20:
                        adj.set_value(min(adj.get_upper() - adj.get_page_size(), adj.get_value() + (by + bh - ph) + 30))

    def _attach_touch_drag_scroll(self, scrolled_win):
        """为 ScrolledWindow 挂载触摸屏拖拽滑屏手势 (Capture 阶段拦截微小拖动并平滑推移滚动条)"""
        scrolled_win.set_kinetic_scrolling(True)
        scrolled_win.set_capture_button_press(True)
        try:
            gesture = Gtk.GestureDrag.new(scrolled_win)
            gesture.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            
            drag_state = {'start_val': 0.0, 'dragging': False}
            
            def _on_drag_begin(g, x, y):
                adj = scrolled_win.get_vadjustment()
                if adj:
                    drag_state['start_val'] = adj.get_value()
                drag_state['dragging'] = False
                
            def _on_drag_update(g, offset_x, offset_y):
                # 拖拽位移超过 6px 即判定为触控滑屏，直接推移滚动条
                if abs(offset_y) > 6 or abs(offset_x) > 6:
                    drag_state['dragging'] = True
                    adj = scrolled_win.get_vadjustment()
                    if adj:
                        new_val = max(0.0, min(adj.get_upper() - adj.get_page_size(), drag_state['start_val'] - offset_y))
                        adj.set_value(new_val)
                        
            def _on_drag_end(g, offset_x, offset_y):
                if drag_state['dragging']:
                    # 触控拖拽完成，认领事件以防误触触发子卡片点击
                    g.set_state(Gtk.EventSequenceState.CLAIMED)
                    NodeBubbleToolTip.get_instance().hide_tip()
                    
            gesture.connect("drag-begin", _on_drag_begin)
            gesture.connect("drag-update", _on_drag_update)
            gesture.connect("drag-end", _on_drag_end)
            scrolled_win._touch_gesture = gesture
        except Exception as e:
            print(f"[TouchScroll] Gesture setup error: {e}")

    def _auto_focus_nodes_view(self):
        """进入节点管理页或节点数据载入完成时，手柄焦点自动平滑下沉至当前节点卡片或代理集合"""
        current_view = self.view_stack.get_visible_child_name() if hasattr(self, 'view_stack') else 'panel'
        if current_view != 'nodes':
            return False

        cur = self.get_focus()
        all_w = self.find_focusable_widgets()
        # 如果当前焦点已经在具体的卡片控件上（不是侧边栏按钮也不是顶部Tab按钮），则保持用户现有焦点
        if cur and cur in all_w and cur not in (
            getattr(self, 'btn_nav_panel', None),
            getattr(self, 'btn_nav_nodes', None),
            getattr(self, 'btn_nav_webui', None),
            getattr(self, 'btn_nav_update', None),
            getattr(self, 'btn_tab_groups', None),
            getattr(self, 'btn_tab_providers', None)
        ):
            self._ensure_widget_visible(cur)
            return False

        # 若当前处于代理集合 Tab，优先聚焦代理集合首卡
        if getattr(self, '_current_nodes_tab', 'groups') == 'providers':
            for p_card in self._provider_cards.values():
                if p_card.get_visible() and hasattr(p_card, 'btn_header'):
                    p_card.btn_header.grab_focus()
                    self._ensure_widget_visible(p_card.btn_header)
                    return False
            if hasattr(self, 'btn_tab_providers') and self.btn_tab_providers.get_visible():
                self.btn_tab_providers.grab_focus()
                return False

        # 1. 优先聚焦当前已展开策略组中已选中的活跃节点卡片
        for card in self._node_cards.values():
            if card.get_visible() and getattr(card, 'is_active', False):
                card.grab_focus()
                self._ensure_widget_visible(card)
                return False

        # 2. 其次聚焦首个可见的节点卡片
        for card in self._node_cards.values():
            if card.get_visible():
                card.grab_focus()
                self._ensure_widget_visible(card)
                return False

        # 3. 再次聚焦首个策略组头部按钮
        for g_card in self._group_cards.values():
            if g_card.get_visible() and hasattr(g_card, 'btn_header'):
                g_card.btn_header.grab_focus()
                self._ensure_widget_visible(g_card.btn_header)
                return False

        # 4. 保底聚焦代理组标签按钮
        if hasattr(self, 'btn_tab_groups'):
            self.btn_tab_groups.grab_focus()
        return False

    def _on_nav_nodes(self, btn):
        self._cancel_hide_release_timer()
        NodeBubbleToolTip.get_instance().hide_tip()
        if hasattr(self, 'btn_nav_panel') and self.btn_nav_panel:
            self.btn_nav_panel.set_active_state(False)
        if hasattr(self, 'btn_nav_nodes') and self.btn_nav_nodes:
            self.btn_nav_nodes.set_active_state(True)
        self.view_stack.set_visible_child_name("nodes")
        if hasattr(self, 'nodes_view'):
            self.nodes_view.show_all()
            for card in self._group_cards.values():
                if not card.is_expanded:
                    card.grid_container.set_no_show_all(True)
                    card.grid_container.hide()
            for card in self._provider_cards.values():
                if not card.is_expanded:
                    card.grid_container.set_no_show_all(True)
                    card.grid_container.hide()
            self._update_nodes_view_state()
        self.queue_resize()
        self._load_nodes_data()
        self._trigger_auto_proxy_delay_test(force=False)
        GLib.idle_add(self._auto_focus_nodes_view)

    def _build_home_view(self):
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        wrapper.get_style_context().add_class("game-mode-wrapper")
        wrapper.set_margin_start(14)
        wrapper.set_margin_end(14)
        wrapper.set_margin_top(8)
        wrapper.set_margin_bottom(6)

        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        wrapper.pack_start(main_box, True, True, 0)
        self.main_box = main_box

        main_box.pack_start(self._build_top_bar(), False, False, 0)

        main_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        main_hbox.set_homogeneous(True)

        self.enhanced_box = self._build_left_col()
        self.native_box = self._build_right_col()

        main_hbox.pack_start(self.enhanced_box, True, True, 0)
        main_hbox.pack_start(self.native_box, True, True, 0)
        main_box.pack_start(main_hbox, True, True, 0)
        return wrapper

    def _build_nodes_view(self):
        nodes_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # 1. 顶部操作栏
        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_bar.get_style_context().add_class("nodes-top-bar")
        self.nodes_top_bar = top_bar

        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6 if self.is_game_mode else 8)
        tab_box.set_homogeneous(False)
        tab_box.set_valign(Gtk.Align.CENTER)

        # 代理组 Tab
        self.btn_tab_groups = Gtk.Button()
        self.btn_tab_groups.get_style_context().add_class("pill-tab-btn")
        self.btn_tab_groups.get_style_context().add_class("pill-tab-btn-active")
        self.btn_tab_groups.set_size_request(128, 34) if self.is_game_mode else self.btn_tab_groups.set_size_request(130, 32)
        box_g = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box_g.set_halign(Gtk.Align.CENTER)
        box_g.set_valign(Gtk.Align.CENTER)
        vbox_g = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        vbox_g.set_valign(Gtk.Align.CENTER)
        l1 = Gtk.Label(label="代理组"); l1.get_style_context().add_class("pill-zh")
        l2 = Gtk.Label(label="Groups"); l2.get_style_context().add_class("pill-en")
        vbox_g.pack_start(l1, False, False, 0)
        vbox_g.pack_start(l2, False, False, 0)
        self.badge_groups = Gtk.Label(label="0")
        self.badge_groups.get_style_context().add_class("pill-tab-badge")
        self.badge_groups.set_xalign(0.5)
        self.badge_groups.set_yalign(0.5)
        self.badge_groups.set_justify(Gtk.Justification.CENTER)
        self.badge_groups.set_valign(Gtk.Align.CENTER)
        box_g.pack_start(vbox_g, False, False, 0)
        box_g.pack_start(self.badge_groups, False, False, 0)
        self.btn_tab_groups.add(box_g)
        self.btn_tab_groups.connect("clicked", lambda _: self._switch_nodes_subtab("groups"))
        tab_box.pack_start(self.btn_tab_groups, False, False, 0)

        # 代理集合 Tab
        self.btn_tab_providers = Gtk.Button()
        self.btn_tab_providers.get_style_context().add_class("pill-tab-btn")
        self.btn_tab_providers.set_size_request(128, 34) if self.is_game_mode else self.btn_tab_providers.set_size_request(140, 32)
        box_p = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box_p.set_halign(Gtk.Align.CENTER)
        box_p.set_valign(Gtk.Align.CENTER)
        vbox_p = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        vbox_p.set_valign(Gtk.Align.CENTER)
        lp1 = Gtk.Label(label="代理集合"); lp1.get_style_context().add_class("pill-zh")
        lp2 = Gtk.Label(label="Providers"); lp2.get_style_context().add_class("pill-en")
        vbox_p.pack_start(lp1, False, False, 0)
        vbox_p.pack_start(lp2, False, False, 0)
        self.badge_providers = Gtk.Label(label="0")
        self.badge_providers.get_style_context().add_class("pill-tab-badge")
        self.badge_providers.set_xalign(0.5)
        self.badge_providers.set_yalign(0.5)
        self.badge_providers.set_justify(Gtk.Justification.CENTER)
        self.badge_providers.set_valign(Gtk.Align.CENTER)
        box_p.pack_start(vbox_p, False, False, 0)
        box_p.pack_start(self.badge_providers, False, False, 0)
        self.btn_tab_providers.add(box_p)
        self.btn_tab_providers.connect("clicked", lambda _: self._switch_nodes_subtab("providers"))
        tab_box.pack_start(self.btn_tab_providers, False, False, 0)

        top_bar.pack_start(tab_box, False, False, 0)
        self.tab_box = tab_box

        spacer_t = Gtk.Box()
        top_bar.pack_start(spacer_t, True, True, 0)

        # 右侧: 出站模式三段式开关 (Direct / Rule / Global)
        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        mode_box.get_style_context().add_class("outbound-mode-box")
        mode_box.set_valign(Gtk.Align.CENTER)
        self.nodes_mode_box = mode_box

        modes = [("直连", "Direct", "direct"), ("规则", "Rule", "rule"), ("全局", "Global", "global")]
        self.mode_btns = {}
        for zh_m, en_m, key_m in modes:
            b = Gtk.Button()
            b.get_style_context().add_class("outbound-mode-btn")
            if key_m == "rule":
                b.get_style_context().add_class("outbound-mode-btn-active")
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            lz = Gtk.Label(label=zh_m); lz.get_style_context().add_class("mode-zh")
            le = Gtk.Label(label=en_m); le.get_style_context().add_class("mode-en")
            vb.pack_start(lz, False, False, 0); vb.pack_start(le, False, False, 0)
            b.add(vb)
            b.connect("clicked", lambda _, m=key_m: self._on_switch_outbound_mode(m))
            mode_box.pack_start(b, False, False, 0)
            self.mode_btns[key_m] = b

        top_bar.pack_start(mode_box, False, False, 0)
        nodes_box.pack_start(top_bar, False, False, 0)

        # 1b. 核心未启动统一空状态 (对标 dekisugiwin NodesView Empty State)
        self.nodes_empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.nodes_empty_box.get_style_context().add_class("nodes-empty-box")
        self.nodes_empty_box.set_valign(Gtk.Align.CENTER)
        self.nodes_empty_box.set_halign(Gtk.Align.CENTER)
        self.nodes_empty_box.set_vexpand(True)
        self.nodes_empty_box.set_hexpand(True)
        lbl_empty_title = Gtk.Label(label="● Core service is not running")
        lbl_empty_title.get_style_context().add_class("nodes-empty-title")
        lbl_empty_sub = Gtk.Label(label="Please start the proxy service on [Panel] before managing nodes")
        lbl_empty_sub.get_style_context().add_class("nodes-empty-sub")
        self.nodes_empty_box.pack_start(lbl_empty_title, False, False, 0)
        self.nodes_empty_box.pack_start(lbl_empty_sub, False, False, 0)
        self.nodes_empty_box.set_no_show_all(True)
        self.nodes_empty_box.hide()
        nodes_box.pack_start(self.nodes_empty_box, True, True, 0)

        # 2. 内容区域 (双 ScrolledWindow 切换)
        margin_h = 10 if self.is_game_mode else 14
        self.scrolled_groups = Gtk.ScrolledWindow()
        self.scrolled_groups.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scrolled_groups.set_margin_start(margin_h)
        self.scrolled_groups.set_margin_end(margin_h)
        self.scrolled_groups.set_margin_bottom(6)
        self._attach_touch_drag_scroll(self.scrolled_groups)

        col_gap = 10 if self.is_game_mode else 12
        card_gap = 6 if self.is_game_mode else 10

        self.cols_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=col_gap)
        self.cols_box.set_homogeneous(True)
        self.cols_box.set_margin_bottom(20)
        self.groups_col_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=card_gap)
        self.groups_col_right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=card_gap)
        self.cols_box.pack_start(self.groups_col_left, True, True, 0)
        self.cols_box.pack_start(self.groups_col_right, True, True, 0)
        self.scrolled_groups.add(self.cols_box)
        self.scrolled_groups.get_vadjustment().connect("value-changed", lambda *_: NodeBubbleToolTip.get_instance().hide_tip())
        nodes_box.pack_start(self.scrolled_groups, True, True, 0)

        self.scrolled_prov = Gtk.ScrolledWindow()
        self.scrolled_prov.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scrolled_prov.set_margin_start(margin_h)
        self.scrolled_prov.set_margin_end(margin_h)
        self.scrolled_prov.set_margin_bottom(6)
        self._attach_touch_drag_scroll(self.scrolled_prov)

        self.cols_prov_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=col_gap)
        self.cols_prov_box.set_homogeneous(True)
        self.cols_prov_box.set_margin_bottom(20)
        self.providers_col_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=card_gap)
        self.providers_col_right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=card_gap)
        self.cols_prov_box.pack_start(self.providers_col_left, True, True, 0)
        self.cols_prov_box.pack_start(self.providers_col_right, True, True, 0)
        self.scrolled_prov.add(self.cols_prov_box)
        self.scrolled_prov.get_vadjustment().connect("value-changed", lambda *_: NodeBubbleToolTip.get_instance().hide_tip())
        self.scrolled_prov.set_no_show_all(True)
        self.scrolled_prov.hide()
        nodes_box.pack_start(self.scrolled_prov, True, True, 0)

        return nodes_box

    def _update_nodes_view_state(self):
        if not hasattr(self, "nodes_view"):
            return
        is_running = (getattr(self, "_core_status", "") == "running") or self._is_core_running()
        is_native = (self.settings.get("RunMode") == "native")
        if not is_running:
            if hasattr(self, "nodes_top_bar"):
                self.nodes_top_bar.set_no_show_all(True)
                self.nodes_top_bar.hide()
            if hasattr(self, "scrolled_groups"):
                self.scrolled_groups.set_no_show_all(True)
                self.scrolled_groups.hide()
            if hasattr(self, "scrolled_prov"):
                self.scrolled_prov.set_no_show_all(True)
                self.scrolled_prov.hide()
            if hasattr(self, "nodes_empty_box"):
                self.nodes_empty_box.set_no_show_all(False)
                self.nodes_empty_box.show_all()
            return

        if hasattr(self, "nodes_empty_box"):
            self.nodes_empty_box.set_no_show_all(True)
            self.nodes_empty_box.hide()
        if hasattr(self, "nodes_top_bar"):
            self.nodes_top_bar.set_no_show_all(False)
            self.nodes_top_bar.show_all()

        if hasattr(self, "btn_tab_providers") and self.btn_tab_providers:
            if is_native:
                self.btn_tab_providers.set_no_show_all(True)
                self.btn_tab_providers.hide()
                if getattr(self, "_current_nodes_tab", "groups") == "providers":
                    self._current_nodes_tab = "groups"
            else:
                self.btn_tab_providers.set_no_show_all(False)
                self.btn_tab_providers.show_all()

        cur_tab = getattr(self, "_current_nodes_tab", "groups")
        if cur_tab == "groups":
            self.btn_tab_groups.get_style_context().add_class("pill-tab-btn-active")
            self.btn_tab_providers.get_style_context().remove_class("pill-tab-btn-active")
            self.scrolled_prov.set_no_show_all(True)
            self.scrolled_prov.hide()
            self.scrolled_groups.set_no_show_all(False)
            self.scrolled_groups.show_all()
            for c in self._group_cards.values():
                if not c.is_expanded:
                    c.grid_container.set_no_show_all(True)
                    c.grid_container.hide()
        else:
            self.btn_tab_groups.get_style_context().remove_class("pill-tab-btn-active")
            self.btn_tab_providers.get_style_context().add_class("pill-tab-btn-active")
            self.scrolled_groups.set_no_show_all(True)
            self.scrolled_groups.hide()
            self.scrolled_prov.set_no_show_all(False)
            self.scrolled_prov.show_all()
            for c in self._provider_cards.values():
                if not c.is_expanded:
                    c.grid_container.set_no_show_all(True)
                    c.grid_container.hide()

    def _switch_nodes_subtab(self, tab):
        NodeBubbleToolTip.get_instance().hide_tip()
        if tab == "providers" and (self.settings.get("RunMode") == "native" or not self.btn_tab_providers.get_visible()):
            tab = "groups"
        self._current_nodes_tab = tab
        self._update_nodes_view_state()
        self.queue_resize()
        self._trigger_auto_proxy_delay_test(force=False)
        GLib.idle_add(self._auto_focus_nodes_view)

    def _on_switch_outbound_mode(self, mode):
        self._update_outbound_mode_ui(mode)
        self.clash_api.patch_mode_async(mode)

    def _update_outbound_mode_ui(self, mode):
        mode_lower = mode.lower() if mode else "rule"
        self._current_outbound_mode = mode_lower
        for k, b in self.mode_btns.items():
            ctx = b.get_style_context()
            if k == mode_lower:
                ctx.add_class("outbound-mode-btn-active")
            else:
                ctx.remove_class("outbound-mode-btn-active")
            b.queue_draw()

    def _load_nodes_data(self):
        is_running = (getattr(self, '_core_status', '') == "running") or self._is_core_running()
        self._update_nodes_view_state()
        if not is_running:
            return False
        self.clash_api.get_configs_async(self._on_configs_loaded)
        self.clash_api.get_proxies_async(self._on_proxies_loaded)
        self.clash_api.get_providers_async(self._on_providers_loaded)
        return False

    @staticmethod
    def _format_delay_text(delay_val):
        try:
            d = int(delay_val) if delay_val is not None else 0
        except Exception:
            d = 0
        if 0 < d < 5000:
            return f"{d} ms"
        return "Timeout"

    @staticmethod
    def _resolve_effective_delay(proxies_dict, target_name, depth=0):
        """Recursively resolve effective latency (ms) across leaf nodes and nested sub-groups."""
        if not proxies_dict or not isinstance(proxies_dict, dict) or not target_name or depth > 4:
            return 0
        item = proxies_dict.get(target_name)
        if not isinstance(item, dict):
            return 0
        hist = item.get("history")
        if isinstance(hist, list) and hist:
            try:
                last_delay = hist[-1].get("delay") if isinstance(hist[-1], dict) else None
                d = int(last_delay) if last_delay is not None else 0
                if 0 < d < 5000:
                    return d
            except Exception:
                pass
        now_node = item.get("now")
        if isinstance(now_node, str) and now_node and now_node != target_name:
            nd = DekisugiWindow._resolve_effective_delay(proxies_dict, now_node, depth + 1)
            if 0 < nd < 5000:
                return nd
        all_nodes = item.get("all")
        if isinstance(all_nodes, list) and all_nodes:
            best = 0
            for sub_name in all_nodes:
                if not isinstance(sub_name, str) or not sub_name or sub_name == target_name:
                    continue
                sd = DekisugiWindow._resolve_effective_delay(proxies_dict, sub_name, depth + 1)
                if 0 < sd < 5000 and (best == 0 or sd < best):
                    best = sd
            if best > 0:
                return best
        return 0

    def _next_group_select_seq(self, group_name):
        with self._group_select_seq_lock:
            seq = self._group_select_seq.get(group_name, 0) + 1
            self._group_select_seq[group_name] = seq
            return seq

    def _is_latest_group_select_seq(self, group_name, seq):
        with self._group_select_seq_lock:
            return self._group_select_seq.get(group_name, 0) == seq

    def _request_stale_structure_refresh(self):
        if getattr(self, "_destroyed", False):
            return False
        now = time.monotonic()
        last = getattr(self, "_last_stale_reload_ts", 0.0)
        if last > 0 and (now - last) < 1.5:
            return False
        self._last_stale_reload_ts = now
        self._load_nodes_data()
        return True

    def _apply_group_delay_results(self, g_card, gname, delays, fresh_proxies=None):
        if isinstance(fresh_proxies, dict) and isinstance(fresh_proxies.get("proxies"), dict):
            live_proxies = fresh_proxies["proxies"]
            rendered_names = [
                c.node_name for c in (getattr(g_card, "_node_cards_list", []) or [])
                if not getattr(c, "_destroyed", False) and getattr(c, "node_name", None)
            ]
            if rendered_names and is_group_node_list_stale(live_proxies, gname, rendered_names):
                self._request_stale_structure_refresh()
                return
            for pk, pv in live_proxies.items():
                if not isinstance(pv, dict):
                    continue
                old_v = self._cached_proxies.get(pk)
                if isinstance(old_v, dict) and old_v.get("type") and not pv.get("type"):
                    merged = dict(pv)
                    merged["type"] = old_v["type"]
                    self._cached_proxies[pk] = merged
                else:
                    self._cached_proxies[pk] = pv
        dmap = delays if isinstance(delays, dict) else {}
        for nn, d in dmap.items():
            if nn in self._cached_proxies and isinstance(self._cached_proxies[nn], dict):
                try:
                    di = int(d) if d is not None else 0
                except Exception:
                    di = 0
                if 0 < di < 5000:
                    self._cached_proxies[nn].setdefault("history", []).append({"delay": di})
        for (gn, nn), c in list(self._node_cards.items()):
            if gn == gname and not getattr(c, "_destroyed", False):
                try:
                    raw_d = int(dmap.get(nn)) if dmap.get(nn) is not None else 0
                except Exception:
                    raw_d = 0
                if 0 < raw_d < 5000:
                    d_str = f"{raw_d} ms"
                else:
                    eff = self._resolve_effective_delay(self._cached_proxies, nn)
                    d_str = f"{eff} ms" if 0 < eff < 5000 else "Timeout"
                c.set_delay(d_str)
        if self._group_cards.get(gname) is g_card and not getattr(g_card, "_destroyed", False):
            g_card.set_active_node(g_card.active_node)

    def _start_group_delay_test(self, g_card, gname, timeout_ms=3500, show_testing=True):
        """Deduplicated group latency test matching Windows ProxyGroupDelayHelper.StartGroupDelayTest."""
        if not self._is_core_running() or not gname or gname in self._testing_groups:
            return False
        self._testing_groups.add(gname)
        if show_testing:
            for (gn, _nn), c in self._node_cards.items():
                if gn == gname:
                    c.set_delay("...")

        def on_delays(gn, delays, fresh_proxies=None):
            self._testing_groups.discard(gname)
            if gn == gname:
                self._apply_group_delay_results(g_card, gname, delays, fresh_proxies=fresh_proxies)
            return False

        self.clash_api.test_group_delay_async(gname, on_delays, timeout_ms=timeout_ms, include_proxies=True)
        return True

    def _check_and_start_group_delay_test(self, g_card, gname):
        """Auto-test an expanded proxy group when any of its node cards lack a cached delay."""
        if not self._is_core_running() or not g_card or gname in self._testing_groups:
            return False
        cards = getattr(g_card, "_node_cards_list", []) or []
        if any(getattr(c, "delay_text", "--") in ("--", "", None) for c in cards):
            return self._start_group_delay_test(g_card, gname, timeout_ms=3500, show_testing=True)
        return False

    def _start_provider_healthcheck_silent(self, pname, p_card, only_untested=False, on_complete=None):
        """Deduplicated provider healthcheck refreshing expanded provider node cards."""
        if not self._is_core_running() or not pname or not p_card or pname in self._testing_providers:
            return False
        cards = getattr(p_card, "_node_cards_list", []) or []
        targets = [c for c in cards if (not only_untested or getattr(c, "delay_text", "--") in ("--", "", None))]
        if only_untested and not targets:
            return False
        self._testing_providers.add(pname)
        for c in targets:
            c.set_delay("...")

        def on_hc_done(_ok):
            if on_complete:
                on_complete()
            def on_provs(res):
                self._testing_providers.discard(pname)
                return self._on_providers_loaded(res)
            self.clash_api.get_providers_async(on_provs)

        self.clash_api.healthcheck_provider_async(pname, on_hc_done)
        return True

    def _trigger_auto_proxy_delay_test(self, force=False):
        try:
            if not self._is_core_running():
                return
            cur_tab = getattr(self, "_current_nodes_tab", "groups")
            if cur_tab == "groups" and not self._group_cards:
                return
            if cur_tab == "providers" and not self._provider_cards:
                return
            now = time.monotonic()
            if not force and self._last_auto_delay_test_ts > 0 and (now - self._last_auto_delay_test_ts) < 25.0:
                return
            tested = 0
            if cur_tab == "groups":
                for gname, g_card in self._group_cards.items():
                    if getattr(g_card, "is_expanded", False):
                        if self._start_group_delay_test(g_card, gname, timeout_ms=3500, show_testing=True):
                            tested += 1
                if tested == 0:
                    for gname, g_card in self._group_cards.items():
                        if self._start_group_delay_test(g_card, gname, timeout_ms=3500, show_testing=True):
                            tested += 1
                        break
            elif cur_tab == "providers":
                for pname, p_card in self._provider_cards.items():
                    if getattr(p_card, "is_expanded", False):
                        if self._start_provider_healthcheck_silent(pname, p_card, only_untested=False):
                            tested += 1
            if tested > 0:
                self._last_auto_delay_test_ts = now
        except Exception as e:
            log_app_error("_trigger_auto_proxy_delay_test", e)

    def _preserve_scroll_after_toggle(self, scrolled_win):
        if not scrolled_win:
            return
        adj = scrolled_win.get_vadjustment()
        if not adj:
            return
        saved_val = adj.get_value()
        def _restore():
            try:
                max_val = max(0.0, adj.get_upper() - adj.get_page_size())
                adj.set_value(min(max_val, max(0.0, saved_val)))
            except Exception:
                pass
            return False
        GLib.idle_add(_restore)
        GLib.timeout_add(30, _restore)

    def _on_configs_loaded(self, res):
        if res and isinstance(res, dict) and "mode" in res:
            self._update_outbound_mode_ui(res["mode"])
        return False

    def _on_proxies_loaded(self, res):
        if not self._is_nodes_view_active():
            return False
        if not res or not isinstance(res, dict) or "proxies" not in res:
            return False
        proxies = res.get("proxies") or {}
        if not isinstance(proxies, dict):
            return False
        self._cached_proxies = proxies

        # 合并已缓存的 provider 真实节点进 _cached_proxies
        if hasattr(self, '_cached_providers') and isinstance(self._cached_providers, dict):
            for pname, pdata in self._cached_providers.items():
                if isinstance(pdata, dict):
                    for p in pdata.get("proxies", []):
                        if isinstance(p, dict):
                            pk = p.get("name")
                            if pk and pk not in self._cached_proxies:
                                self._cached_proxies[pk] = p

        # 注册来自 Mihomo 配置的远程策略组 SVG/PNG 图标
        for p_key, p_val in proxies.items():
            if isinstance(p_val, dict) and p_val.get("icon"):
                GroupIconHelper.register_name_icon(p_key, p_val.get("icon"))

        # 筛选并按 GLOBAL.all 声明序排序，过滤空组/隐藏组/仅含 COMPATIBLE 的占位组，Main Proxy 置顶
        group_keys = extract_sorted_valid_groups(proxies)
        if hasattr(self, 'badge_groups') and self.badge_groups:
            self.badge_groups.set_text(str(len(group_keys)))

        if not self._expanded_groups and group_keys:
            self._expanded_groups.add(group_keys[0])

        # 原地增量刷新：必须同时确认组顺序、缓存成员序列、以及已展开卡片序列完全一致（防止改名/等数量替换漏重绘）
        structure_match = are_string_lists_equal(list(self._group_cards.keys()), group_keys)
        if structure_match:
            for gname in group_keys:
                live_nodes = extract_live_group_members(proxies, gname) or []
                cached_nodes = self._group_node_names_cache.get(gname, [])
                if not are_string_lists_equal(cached_nodes, live_nodes):
                    structure_match = False
                    break
                gc = self._group_cards.get(gname)
                if gc and gc.is_expanded and getattr(gc, "_node_cards_list", None):
                    rendered_cards = [
                        c.node_name for c in gc._node_cards_list
                        if not getattr(c, "_destroyed", False)
                    ]
                    if rendered_cards and not are_string_lists_equal(rendered_cards, live_nodes):
                        structure_match = False
                        break

        if structure_match:
            for gname in group_keys:
                gdata = proxies.get(gname, {})
                now_node = gdata.get("now", "")
                gc = self._group_cards.get(gname)
                if gc:
                    gc.set_active_node(now_node)
                    if gc.is_expanded and gc.grid.get_children():
                        for (gn, nn), nc in self._node_cards.items():
                            if gn == gname:
                                nc.set_active_state(nn == now_node)
                                if gname not in self._testing_groups:
                                    eff = self._resolve_effective_delay(self._cached_proxies, nn)
                                    if 0 < eff < 5000:
                                        nc.set_delay(f"{eff} ms")
            if hasattr(self, 'nodes_view') and self.view_stack.get_visible_child_name() == "nodes":
                self._update_nodes_view_state()
                self._trigger_auto_proxy_delay_test(force=False)
                for gname, gc in self._group_cards.items():
                    if getattr(gc, "is_expanded", False):
                        self._check_and_start_group_delay_test(gc, gname)
                GLib.idle_add(self._auto_focus_nodes_view)
            return False

        for child in self.groups_col_left.get_children():
            self.groups_col_left.remove(child)
            child.destroy()
        for child in self.groups_col_right.get_children():
            self.groups_col_right.remove(child)
            child.destroy()
        self._group_cards.clear()
        self._node_cards.clear()
        self._group_node_names_cache.clear()

        for idx, gname in enumerate(group_keys):
            gdata = proxies[gname]
            self._group_node_names_cache[gname] = extract_live_group_members(proxies, gname) or []
            gtype = gdata.get("type", "Selector").upper()
            now_node = gdata.get("now", "")

            g_card = ProxyGroupHeaderCard(
                gname,
                gtype,
                now_node,
                delay_text=None,
                on_speed_test=lambda c, gn=gname: self._test_group_delay(c, gn),
                on_toggle=lambda c, gn=gname: self._toggle_group_card(c, gn),
                icon_url=gdata.get("icon"),
            )
            self._group_cards[gname] = g_card

            if idx % 2 == 0:
                self.groups_col_left.pack_start(g_card, False, False, 0)
            else:
                self.groups_col_right.pack_start(g_card, False, False, 0)

            should_expand = (gname in self._expanded_groups) or (idx == 0 and not self._expanded_groups)
            if should_expand:
                self._expanded_groups.add(gname)
                self._populate_group_nodes(g_card, gname)
                g_card.set_expanded(True)

        self.cols_box.show_all()
        for gn, c in self._group_cards.items():
            if not c.is_expanded:
                c.grid_container.set_no_show_all(True)
                c.grid_container.hide()
        self._update_nodes_view_state()
        self.queue_resize()
        self._preserve_scroll_after_toggle(getattr(self, "scrolled_groups", None))
        trim_memory()
        if self.view_stack.get_visible_child_name() == "nodes":
            self._trigger_auto_proxy_delay_test(force=False)
            for gname, gc in self._group_cards.items():
                if getattr(gc, "is_expanded", False):
                    self._check_and_start_group_delay_test(gc, gname)
        GLib.idle_add(self._auto_focus_nodes_view)
        return False

    def _toggle_group_card(self, g_card, gname, auto_test=True):
        NodeBubbleToolTip.get_instance().hide_tip()
        new_state = not g_card.is_expanded
        if new_state:
            self._expanded_groups.add(gname)
        else:
            self._expanded_groups.discard(gname)
        g_card.set_expanded(new_state)
        if new_state:
            if not g_card.grid.get_children():
                self._populate_group_nodes(g_card, gname)
            if auto_test:
                self._check_and_start_group_delay_test(g_card, gname)
        else:
            self._release_group_children(g_card, gname)
            trim_memory()
        self.queue_resize()
        self._preserve_scroll_after_toggle(getattr(self, "scrolled_groups", None))

    def _populate_group_nodes(self, g_card, gname):
        proxies = self._cached_proxies
        gdata = proxies.get(gname, {})
        all_nodes = gdata.get("all", [])
        now_node = gdata.get("now", "")

        g_card._node_grid_map = {}
        g_card._node_cards_list = []
        g_card._max_row = 0

        for i, nname in enumerate(all_nodes):
            ndata = proxies.get(nname, {})
            # 判断是否为策略组 (在 _cached_proxies 且有 'all' 字段)
            is_sub_group = ('all' in ndata)
            if is_sub_group:
                ntype = ndata.get("type", "SELECTOR").upper()
            else:
                # 真实节点：优先从 ndata 获取 type；若无，遍历 _cached_providers 寻找
                ntype = ndata.get("type")
                if not ntype and hasattr(self, '_cached_providers') and isinstance(self._cached_providers, dict):
                    for pdata in self._cached_providers.values():
                        if isinstance(pdata, dict):
                            for p in pdata.get("proxies", []):
                                if isinstance(p, dict) and p.get("name") == nname and p.get("type"):
                                    ntype = p.get("type")
                                    self._cached_proxies[nname] = p
                                    ndata = p
                                    break
                        if ntype:
                            break
                if ntype:
                    ntype = ntype.upper()
                else:
                    # 尝试从名称推断协议，但决不回退为 URLTEST
                    ntype = NodeBadgeEngine.get_node_type(nname, fallback="PROXY")
                    if ntype in ("URLTEST", "SELECTOR", "FALLBACK"):
                        ntype = "PROXY"

            eff_delay = self._resolve_effective_delay(proxies, nname)
            delay_str = f"{eff_delay} ms" if 0 < eff_delay < 5000 else "--"
            is_active = (nname == now_node)

            card = ProxyNodeCard(
                nname,
                ntype,
                delay_text=delay_str,
                is_active=is_active,
                on_select=lambda c, gn=gname, gc=g_card: self._on_node_selected(gn, gc, c),
                on_delay_click=lambda c, gn=gname: self._on_single_node_speed_test(c, gn),
                icon_url=ndata.get("icon") or GroupIconHelper.get_url_for_name(nname),
            )
            row = i // 3
            col = i % 3
            card._group_card = g_card
            card._row = row
            card._col = col
            self._node_cards[(gname, nname)] = card
            g_card.grid.attach(card, col, row, 1, 1)
            g_card._node_grid_map[(row, col)] = card
            g_card._node_cards_list.append(card)
            g_card._max_row = max(g_card._max_row, row)
        g_card.grid.show_all()

    def _on_node_selected(self, gname, g_card, card):
        now_node = card.node_name
        old_node = g_card.active_node
        if now_node == old_node:
            if now_node in self._group_cards:
                target_gc = self._group_cards[now_node]
                if not target_gc.is_expanded:
                    self._toggle_group_card(target_gc, now_node)
            return

        my_seq = self._next_group_select_seq(gname)
        gdata = self._cached_proxies.get(gname, {})
        for n in gdata.get("all", []):
            c = self._node_cards.get((gname, n))
            if c:
                c.set_active_state(n == now_node)
        g_card.set_active_node(now_node, card.delay_text if card.delay_text != "--" else None)

        def on_switch_done(ok):
            if ok:
                if gname in self._cached_proxies and isinstance(self._cached_proxies[gname], dict):
                    self._cached_proxies[gname]["now"] = now_node
            else:
                if self._is_latest_group_select_seq(gname, my_seq) and not getattr(g_card, "_destroyed", False):
                    for n in gdata.get("all", []):
                        c = self._node_cards.get((gname, n))
                        if c and not getattr(c, "_destroyed", False):
                            c.set_active_state(n == old_node)
                    g_card.set_active_node(old_node)
                    self._toast("❌ Node switch failed (reverted)")
            return False

        self.clash_api.change_proxy_async(
            gname,
            now_node,
            callback=on_switch_done,
            close_stale_check=lambda gn=gname, sq=my_seq: self._is_latest_group_select_seq(gn, sq),
        )

        # 联动体验：如果选中的节点是一个包含真实节点的代理组，自动展开该组卡片以便用户查看/选择
        if now_node in self._group_cards:
            target_gc = self._group_cards[now_node]
            if not target_gc.is_expanded:
                self._toggle_group_card(target_gc, now_node)

    def _check_single_node_stale_after_timeout(self, node_name, group_name):
        def on_proxies(res):
            if not isinstance(res, dict) or not isinstance(res.get("proxies"), dict):
                return False
            live_proxies = res["proxies"]
            if group_name:
                if is_single_group_node_stale(live_proxies, group_name, node_name):
                    self._request_stale_structure_refresh()
            elif node_name and node_name not in live_proxies:
                self._request_stale_structure_refresh()
            return False
        self.clash_api.get_proxies_async(on_proxies)

    def _on_single_node_speed_test(self, card, gname=None):
        nname = card.node_name
        card.set_delay("...")

        # 检查是否为策略组 (在 _cached_proxies 且有 'all' 字段，或者在 _group_cards 中)
        is_group = False
        if nname in self._cached_proxies and 'all' in self._cached_proxies[nname]:
            is_group = True
        elif nname in self._group_cards:
            is_group = True

        if is_group:
            def on_group_delays(gn, delays):
                d_str = "Timeout"
                if delays:
                    gdata = self._cached_proxies.get(nname, {})
                    now_n = gdata.get("now")
                    if now_n and now_n in delays and delays[now_n] and 0 < delays[now_n] < 5000:
                        d_str = f"{delays[now_n]} ms"
                    else:
                        valid = [v for v in delays.values() if v and 0 < v < 5000]
                        if valid:
                            d_str = f"{min(valid)} ms"
                if not getattr(card, "_destroyed", False):
                    card.set_delay(d_str)
                gc = self._group_cards.get(nname)
                if gc and not getattr(gc, "_destroyed", False):
                    now_node = self._cached_proxies.get(nname, {}).get("now", "")
                    gc.set_active_node(now_node)
                if d_str == "Timeout":
                    self._check_single_node_stale_after_timeout(nname, gname)
            self.clash_api.test_group_delay_async(nname, on_group_delays)
        else:
            def on_tested(name, delay):
                if name == nname and delay is not None:
                    delay_str = self._format_delay_text(delay)
                    if not getattr(card, "_destroyed", False):
                        card.set_delay(delay_str)
                    for (gn, nn), c in list(self._node_cards.items()):
                        if nn == name and not getattr(c, "_destroyed", False):
                            c.set_delay(delay_str)
                            if c.is_active:
                                gc = self._group_cards.get(gn)
                                if gc and not getattr(gc, "_destroyed", False):
                                    gc.set_active_node(name)
                    if delay_str == "Timeout":
                        self._check_single_node_stale_after_timeout(nname, gname)
                elif gname:
                    # 若直接测速 404 (Provider 节点)，自动通过父组测速获取延迟
                    def on_group_delays(gn, delays):
                        d = (delays or {}).get(nname)
                        d_str = self._format_delay_text(d)
                        if not getattr(card, "_destroyed", False):
                            card.set_delay(d_str)
                        for (gn2, nn2), c2 in list(self._node_cards.items()):
                            if nn2 == nname and not getattr(c2, "_destroyed", False):
                                c2.set_delay(d_str)
                                if c2.is_active:
                                    gc = self._group_cards.get(gn2)
                                    if gc and not getattr(gc, "_destroyed", False):
                                        gc.set_active_node(nname)
                        if d_str == "Timeout":
                            self._check_single_node_stale_after_timeout(nname, gname)
                    self.clash_api.test_group_delay_async(gname, on_group_delays)
                else:
                    if not getattr(card, "_destroyed", False):
                        card.set_delay("Timeout")
                    self._check_single_node_stale_after_timeout(nname, gname)
            self.clash_api.test_delay_async(nname, on_tested)

    def _test_group_delay(self, g_card, gname):
        if not g_card.is_expanded:
            self._toggle_group_card(g_card, gname, auto_test=False)
        self._start_group_delay_test(g_card, gname, timeout_ms=3500, show_testing=True)

    def _on_providers_loaded(self, res):
        if not self._is_nodes_view_active():
            return False
        if not res or not isinstance(res, dict) or "providers" not in res:
            return False
        providers = res.get("providers") or {}
        if not isinstance(providers, dict):
            return False
        self._cached_providers = providers

        # 将所有来自 proxy-providers 的真实节点注入并合并到 _cached_proxies 中
        if not hasattr(self, '_cached_proxies') or not isinstance(self._cached_proxies, dict):
            self._cached_proxies = {}
        for pname, pdata in providers.items():
            if isinstance(pdata, dict):
                for p in pdata.get("proxies", []):
                    if isinstance(p, dict):
                        pname_key = p.get("name")
                        if pname_key:
                            self._cached_proxies[pname_key] = p

        # 实时回填已渲染的节点卡片协议与历史延迟
        if hasattr(self, '_node_cards') and isinstance(self._node_cards, dict):
            for (gn, nn), nc in self._node_cards.items():
                nd = self._cached_proxies.get(nn, {})
                if isinstance(nd, dict):
                    real_t = nd.get("type")
                    if real_t:
                        if 'all' not in nd and real_t.upper() in ("URLTEST", "SELECTOR", "FALLBACK"):
                            real_t = "PROXY"
                        nc.set_node_type(real_t.upper())
                    hist = nd.get("history", [])
                    if hist and nc.delay_text == "--":
                        last_d = hist[-1].get("delay")
                        if last_d:
                            nc.set_delay(f"{last_d} ms")

        valid_keys = [
            k for k, p in providers.items()
            if isinstance(p, dict) and p.get("vehicleType") in ("HTTP", "File") and k not in ("default", "Compatible")
        ]
        valid_keys.sort()
        prov_count = len(valid_keys)
        if hasattr(self, 'badge_providers') and self.badge_providers:
            self.badge_providers.set_text(str(prov_count))

        self._update_nodes_view_state()

        # 当无 provider 时，清理现有卡片
        if prov_count == 0:
            if hasattr(self, 'providers_col_left') and hasattr(self, 'providers_col_right'):
                for child in self.providers_col_left.get_children():
                    self.providers_col_left.remove(child)
                    child.destroy()
                for child in self.providers_col_right.get_children():
                    self.providers_col_right.remove(child)
                    child.destroy()
            self._provider_cards.clear()
            if hasattr(self, 'scrolled_prov'):
                self.scrolled_prov.set_no_show_all(True)
                self.scrolled_prov.hide()
            self.queue_resize()
            return False

        # 原地增量刷新：检查 provider 列表顺序以及每个 provider 的有序节点名序列是否完全一致
        if are_string_lists_equal(list(self._provider_cards.keys()), valid_keys):
            layout_dirty = False
            for pname in valid_keys:
                pdata = providers.get(pname)
                if not isinstance(pdata, dict) or pname not in self._provider_cards:
                    continue
                vtype = pdata.get("vehicleType", "HTTP")
                proxies_list = pdata.get("proxies", [])
                node_count = len(proxies_list)
                update_time_str = format_provider_update_time(pdata.get("updatedAt"))
                traf_text, exp_text, ratio = compute_provider_meta(pdata, self._fallback_sub_info.get(pname))
                p_card = self._provider_cards[pname]
                p_card.update_info(vtype, node_count, traf_text, ratio, exp_text, update_time=update_time_str)

                new_names = extract_provider_node_names(proxies_list)
                old_names = getattr(p_card, "_cached_node_names", [])
                node_cards = getattr(p_card, "_node_cards_list", []) or []
                rendered_names = [c.node_name for c in node_cards if not getattr(c, "_destroyed", False)]
                nodes_changed = (not are_string_lists_equal(old_names, new_names)) or (
                    bool(rendered_names) and not are_string_lists_equal(rendered_names, new_names)
                )

                if nodes_changed:
                    p_card._cached_node_names = new_names
                    if p_card.is_expanded:
                        self._release_provider_children(p_card)
                        self._populate_provider_nodes(pname, p_card)
                        layout_dirty = True
                elif node_cards and pname not in self._testing_providers:
                    pmap = {p.get("name"): p for p in proxies_list if isinstance(p, dict) and p.get("name")}
                    for nc in node_cards:
                        nd = pmap.get(nc.node_name)
                        if not nd:
                            continue
                        hist = nd.get("history", [])
                        if isinstance(hist, list) and hist:
                            d = hist[-1].get("delay") if isinstance(hist[-1], dict) else 0
                            nc.set_delay(self._format_delay_text(d))
            if layout_dirty:
                self.queue_resize()
                self._preserve_scroll_after_toggle(getattr(self, "scrolled_prov", None))
            return False

        for child in self.providers_col_left.get_children():
            self.providers_col_left.remove(child)
            child.destroy()
        for child in self.providers_col_right.get_children():
            self.providers_col_right.remove(child)
            child.destroy()
        self._provider_cards.clear()

        for i, pname in enumerate(valid_keys):
            pdata = providers.get(pname, {})
            vtype = pdata.get("vehicleType", "HTTP")
            proxies_list = pdata.get("proxies", [])
            node_count = len(proxies_list)
            update_time_str = format_provider_update_time(pdata.get("updatedAt"))
            traf_text, exp_text, ratio = compute_provider_meta(pdata, self._fallback_sub_info.get(pname))

            p_card = ProxyProviderCard(
                pname,
                vehicle_type=vtype,
                node_count=node_count,
                traffic_text=traf_text,
                traffic_ratio=ratio,
                expire_text=exp_text,
                update_time=update_time_str,
                on_healthcheck=lambda c, pn=pname: self._on_provider_healthcheck(pn, c),
                on_update=lambda c, pn=pname: self._on_provider_update(pn, c),
                on_toggle=lambda c, pn=pname: self._on_provider_toggle(pn, c)
            )
            p_card._cached_node_names = extract_provider_node_names(proxies_list)
            if i % 2 == 0:
                self.providers_col_left.pack_start(p_card, False, False, 0)
            else:
                self.providers_col_right.pack_start(p_card, False, False, 0)
            self._provider_cards[pname] = p_card
            if pname in self._expanded_providers:
                self._populate_provider_nodes(pname, p_card)
                p_card.set_expanded(True)

        self._update_nodes_view_state()
        trim_memory()
        return False

    def _populate_provider_nodes(self, pname, p_card):
        p_card._node_grid_map = {}
        p_card._node_cards_list = []
        p_card._max_row = 0
        pdata = self._cached_providers.get(pname, {})
        proxies_list = pdata.get("proxies", [])
        for i, ndata in enumerate(proxies_list):
            nname = ndata.get("name", "")
            ntype = ndata.get("type", "PROXY").upper()
            if ntype in ("URLTEST", "SELECTOR", "FALLBACK"):
                ntype = "PROXY"
            hist = ndata.get("history", [])
            delay = hist[-1].get("delay") if hist else None
            delay_str = f"{delay} ms" if delay else "--"
            c = ProxyNodeCard(
                nname,
                ntype,
                delay_text=delay_str,
                is_active=False,
                on_delay_click=lambda card: self._on_single_node_speed_test(card)
            )
            row = i // 3
            col = i % 3
            c._group_card = p_card
            c._row = row
            c._col = col
            p_card.grid.attach(c, col, row, 1, 1)
            p_card._node_grid_map[(row, col)] = c
            p_card._node_cards_list.append(c)
            p_card._max_row = max(p_card._max_row, row)
        p_card.grid.show_all()

    def _on_provider_healthcheck(self, pname, p_card):
        self._toast(f"⚡ Testing {pname}...")
        if p_card and not p_card.is_expanded:
            self._expanded_providers.add(pname)
            p_card.set_expanded(True)
            if not p_card.grid.get_children():
                self._populate_provider_nodes(pname, p_card)
            self.queue_resize()
            self._preserve_scroll_after_toggle(getattr(self, "scrolled_prov", None))
        self._start_provider_healthcheck_silent(
            pname, p_card, only_untested=False,
            on_complete=lambda: self._toast(f"✅ {pname} healthcheck complete"),
        )

    def _on_provider_update(self, pname, p_card):
        # 清空旧 Fallback 缓存，防止机场不再返回 subscription-userinfo 时继续显示陈旧流量/到期信息
        self._fallback_sub_info.pop(pname, None)
        self._toast(f"🔄 Updating {pname}...")
        if hasattr(p_card, 'btn_up'):
            p_card.btn_up.set_sensitive(False)
        def after_update(ok):
            if not getattr(p_card, "_destroyed", False) and hasattr(p_card, 'btn_up'):
                p_card.btn_up.set_sensitive(True)
            if ok:
                self._toast(f"✅ {pname} updated")
                if self._is_nodes_view_active():
                    self._load_nodes_data()
                else:
                    self._release_nodes_widgets(clear_cache=True)
            else:
                self._toast(f"❌ Failed to update {pname}")
        self.clash_api.update_provider_async(pname, after_update)

    def _on_provider_toggle(self, pname, p_card):
        NodeBubbleToolTip.get_instance().hide_tip()
        new_state = not p_card.is_expanded
        if new_state:
            self._expanded_providers.add(pname)
        else:
            self._expanded_providers.discard(pname)
        p_card.set_expanded(new_state)
        if new_state:
            if not p_card.grid.get_children():
                self._populate_provider_nodes(pname, p_card)
            self._start_provider_healthcheck_silent(pname, p_card, only_untested=True)
        else:
            self._release_provider_children(p_card)
            trim_memory()
        self.queue_resize()
        self._preserve_scroll_after_toggle(getattr(self, "scrolled_prov", None))

    # ---- 顶部栏 ----
    def _build_top_bar(self):
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.set_margin_bottom(2)

        # 1. 模式切换分段按钮 [ 增强模式 / Enhanced | 原生模式 / Native ]
        is_native = self.settings.get("RunMode") == "native"
        
        seg_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        seg_box.set_homogeneous(True)
        seg_box.get_style_context().add_class("segmented-box")
        seg_box.set_valign(Gtk.Align.CENTER)

        # 增强模式按钮
        self.btn_mode_enh = Gtk.Button()
        self.btn_mode_enh.get_style_context().add_class("segmented-btn")
        self.btn_mode_enh.get_style_context().add_class("segmented-btn-active" if not is_native else "segmented-btn-inactive")
        vbox_enh = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        vbox_enh.set_valign(Gtk.Align.CENTER)
        vbox_enh.set_halign(Gtk.Align.CENTER)
        lbl_enh_zh = Gtk.Label(label="增强模式")
        lbl_enh_zh.set_xalign(0.5)
        lbl_enh_zh.get_style_context().add_class("seg-zh")
        lbl_enh_en = Gtk.Label(label="Enhanced")
        lbl_enh_en.set_xalign(0.5)
        lbl_enh_en.get_style_context().add_class("seg-en")
        vbox_enh.pack_start(lbl_enh_zh, False, False, 0)
        vbox_enh.pack_start(lbl_enh_en, False, False, 0)
        self.btn_mode_enh.add(vbox_enh)
        self.btn_mode_enh.connect("clicked", lambda _: self._set_run_mode("enhanced"))
        seg_box.pack_start(self.btn_mode_enh, False, False, 0)

        # 原生模式按钮
        self.btn_mode_nat = Gtk.Button()
        self.btn_mode_nat.get_style_context().add_class("segmented-btn")
        self.btn_mode_nat.get_style_context().add_class("segmented-btn-active" if is_native else "segmented-btn-inactive")
        vbox_nat = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        vbox_nat.set_valign(Gtk.Align.CENTER)
        vbox_nat.set_halign(Gtk.Align.CENTER)
        lbl_nat_zh = Gtk.Label(label="原生模式")
        lbl_nat_zh.set_xalign(0.5)
        lbl_nat_zh.get_style_context().add_class("seg-zh")
        lbl_nat_en = Gtk.Label(label="Original")
        lbl_nat_en.set_xalign(0.5)
        lbl_nat_en.get_style_context().add_class("seg-en")
        vbox_nat.pack_start(lbl_nat_zh, False, False, 0)
        vbox_nat.pack_start(lbl_nat_en, False, False, 0)
        self.btn_mode_nat.add(vbox_nat)
        self.btn_mode_nat.connect("clicked", lambda _: self._set_run_mode("native"))
        seg_box.pack_start(self.btn_mode_nat, False, False, 0)

        bar.pack_start(seg_box, False, False, 0)

        # 垂直分割线 (划分运行模式与扩展功能，1:1 复刻 Win 版 HeaderVerticalDivider)
        divider = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        divider.get_style_context().add_class("topbar-divider")
        divider.set_valign(Gtk.Align.CENTER)
        bar.pack_start(divider, False, False, 0)

        # 辅助构建开关与两行标签项 (Switch 左, 标签 右)
        def _make_switch_item(sw, zh, en):
            item_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            item_box.set_valign(Gtk.Align.CENTER)
            item_box.get_style_context().add_class("topbar-switch-item")
            sw.set_valign(Gtk.Align.CENTER)
            sw.get_style_context().add_class("purple-switch")
            item_box.pack_start(sw, False, False, 0)

            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            vbox.set_valign(Gtk.Align.CENTER)
            lbl_zh = Gtk.Label(label=zh)
            lbl_zh.get_style_context().add_class("topbar-switch-lbl-zh")
            lbl_zh.set_xalign(0.0)
            lbl_en = Gtk.Label(label=en)
            lbl_en.get_style_context().add_class("topbar-switch-lbl-en")
            lbl_en.set_xalign(0.0)
            vbox.pack_start(lbl_zh, False, False, 0)
            vbox.pack_start(lbl_en, False, False, 0)
            item_box.pack_start(vbox, False, False, 0)
            sw._item_box = item_box
            sw._lbl_zh = lbl_zh
            sw._lbl_en = lbl_en
            sw._orig_zh = zh
            sw._orig_en = en
            return item_box

        # 2. TUN 模式 开关
        self.tun_switch = Gtk.Switch()
        if self.settings.get("TunMode", False):
            self.tun_switch.set_active(True)
        self.tun_switch.connect("notify::active", self._on_tun_switch_toggled)
        bar.pack_start(_make_switch_item(self.tun_switch, "TUN模式", "TUN Mode"), False, False, 0)

        # 弹性留白：将禁用门户检测和开机自启右对齐
        spacer = Gtk.Box()
        bar.pack_start(spacer, True, True, 0)

        # 3. 禁用门户检测 (Portal Bypass) 开关
        self.portal_switch = Gtk.Switch()
        if self._is_portal_disabled():
            self.portal_switch.set_active(True)
        self.portal_switch.connect("notify::active", self._on_portal_switch_toggled)
        bar.pack_start(_make_switch_item(self.portal_switch, "禁用门户检测", "Portal Bypass"), False, False, 0)

        # 4. 开机自启 (Auto Start) 开关
        self.autostart_switch = Gtk.Switch()
        if self._is_autostart_enabled():
            self.autostart_switch.set_active(True)
        self.autostart_switch.connect("notify::active", self._on_autostart_switch_toggled)
        bar.pack_start(_make_switch_item(self.autostart_switch, "开机自启", "Auto Start"), False, False, 0)

        # 统一三个拨杆的尺寸
        sw_sg = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.BOTH)
        sw_sg.add_widget(self.tun_switch)
        sw_sg.add_widget(self.portal_switch)
        sw_sg.add_widget(self.autostart_switch)

        return bar

    # ---- 左列 (增强模式设置) ----
    def _build_left_col(self):
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        overlay, content, lbl_title = self._make_card_container("增强模式设置")

        lbl_en = Gtk.Label(label="Enhanced Mode Settings")
        lbl_en.get_style_context().add_class("card-title-en")
        lbl_en.set_xalign(0.0)
        lbl_en.set_margin_bottom(2)
        content.pack_start(lbl_en, False, False, 0)

        urls = self._read_enhanced_urls_from_config()
        fields = [
            ("主要地址:", "Main URL:", 0, "请输入主要地址 (Enter Main URL)"),
            ("备用地址:", "Back URL:", 1, "请输入备用地址 (Enter Back URL)"),
            ("额外地址:", "Extra URL:", 2, "请输入额外地址 (Enter Extra URL)"),
        ]
        for lbl_zh_text, lbl_en_text, idx, placeholder in fields:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            
            lbl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            lbl_zh = Gtk.Label(label=lbl_zh_text)
            lbl_zh.get_style_context().add_class("field-label-zh")
            lbl_zh.set_xalign(0.0)
            lbl_en_f = Gtk.Label(label=lbl_en_text)
            lbl_en_f.get_style_context().add_class("field-label-en")
            lbl_en_f.set_xalign(0.0)
            lbl_box.pack_start(lbl_zh, False, False, 0)
            lbl_box.pack_start(lbl_en_f, False, False, 0)
            row.pack_start(lbl_box, False, False, 0)

            entry = Gtk.Entry()
            entry.set_placeholder_text(placeholder)
            if idx < len(urls) and urls[idx]:
                entry.set_text(urls[idx])
            entry.set_hexpand(True)
            if idx == 0: self.entry_url_main = entry
            elif idx == 1: self.entry_url_sub1 = entry
            elif idx == 2: self.entry_url_sub2 = entry
            row.pack_start(entry, False, False, 0)
            if idx < 2:
                row.set_margin_bottom(3)
            content.pack_start(row, False, False, 0)

        # 弹性间距：将底部操作按钮推至卡片底部，与右侧启停控制按钮绝对对齐
        spacer_left = Gtk.Box()
        content.pack_start(spacer_left, True, True, 0)

        # 底部按钮栏: 保存地址 (主宽) + 还原 (紧凑)
        row_btn = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_btn.set_margin_top(4)
        self.row_btn_left = row_btn
        self.btn_save = self._make_two_line_btn("保存地址", "Save URLs", "btn-primary", self._on_save_enhanced, "document-save-symbolic")
        self.btn_restore = self._make_two_line_btn("还原", "Restore", "btn-danger", self._on_restore_config, "edit-undo-symbolic")
        self.btn_save.set_hexpand(True)
        row_btn.pack_start(self.btn_save, True, True, 0)
        row_btn.pack_start(self.btn_restore, False, False, 0)
        content.pack_start(row_btn, False, False, 0)

        col.pack_start(overlay, True, True, 0)
        return col

    # ---- 右列 (原生模式设置 + 启停控制) ----
    def _build_right_col(self):
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        # 1. 原生模式设置
        overlay_native, content_native, lbl_title_native = self._make_card_container("原生模式设置")

        lbl_nat_en = Gtk.Label(label="Original Mode Settings")
        lbl_nat_en.get_style_context().add_class("card-title-en")
        lbl_nat_en.set_xalign(0.0)
        lbl_nat_en.set_margin_bottom(2)
        content_native.pack_start(lbl_nat_en, False, False, 0)

        lbl_nat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        lbl_nat = Gtk.Label(label="原生订阅地址:")
        lbl_nat.get_style_context().add_class("field-label-zh")
        lbl_nat.set_xalign(0.0)
        lbl_nat_en_f = Gtk.Label(label="Original URL:")
        lbl_nat_en_f.get_style_context().add_class("field-label-en")
        lbl_nat_en_f.set_xalign(0.0)
        lbl_nat_box.pack_start(lbl_nat, False, False, 0)
        lbl_nat_box.pack_start(lbl_nat_en_f, False, False, 0)
        content_native.pack_start(lbl_nat_box, False, False, 0)

        self.native_entry = Gtk.Entry()
        self.native_entry.set_placeholder_text("请输入原生订阅地址 (Enter Original URL)")
        self.native_entry.set_text(self.settings.get("NativeUrl", ""))
        self.native_entry.set_hexpand(True)
        content_native.pack_start(self.native_entry, False, False, 0)

        self.btn_pull_native = self._make_two_line_btn("下载原生配置", "Download Config", "btn-primary", self._on_pull_native, "folder-download-symbolic")
        self.btn_pull_native.set_margin_top(4)
        content_native.pack_start(self.btn_pull_native, False, False, 0)
        col.pack_start(overlay_native, False, False, 0)

        # 2. 启停控制 (紧贴原生配置设置下方，无多余空隙)
        is_running = self._is_core_running()
        overlay_ctrl, content_ctrl, lbl_title_ctrl = self._make_card_container("启停控制")

        lbl_ctrl_en = Gtk.Label(label="Service Control")
        lbl_ctrl_en.get_style_context().add_class("card-title-en")
        lbl_ctrl_en.set_xalign(0.0)
        lbl_ctrl_en.set_margin_bottom(2)
        content_ctrl.pack_start(lbl_ctrl_en, False, False, 0)

        # 弹性间距 1：让状态标签在上方空白处上下居中
        spacer_ctrl_top = Gtk.Box()
        content_ctrl.pack_start(spacer_ctrl_top, True, True, 0)

        # 核心状态与运行指标：左侧状态指示，中间竖分割线，右侧 2x3 指标网格
        status_metrics_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.status_metrics_box = status_metrics_box
        status_metrics_box.set_valign(Gtk.Align.CENTER)
        status_metrics_box.set_margin_start(4)
        status_metrics_box.set_margin_end(4)

        status_left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status_left.set_valign(Gtk.Align.CENTER)
        self.lbl_desktop_status_dot = Gtk.Label(use_markup=True)
        self.lbl_desktop_status_dot.set_valign(Gtk.Align.CENTER)
        
        status_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        status_vbox.set_valign(Gtk.Align.CENTER)
        self.lbl_desktop_status_zh = Gtk.Label()
        self.lbl_desktop_status_zh.set_xalign(0.0)
        self.lbl_desktop_status_zh.get_style_context().add_class("card-status-zh")
        self.lbl_desktop_status_en = Gtk.Label()
        self.lbl_desktop_status_en.set_xalign(0.0)
        self.lbl_desktop_status_en.get_style_context().add_class("card-status-en")
        status_vbox.pack_start(self.lbl_desktop_status_zh, False, False, 0)
        status_vbox.pack_start(self.lbl_desktop_status_en, False, False, 0)
        
        status_left.pack_start(self.lbl_desktop_status_dot, False, False, 0)
        status_left.pack_start(status_vbox, False, False, 0)
        status_metrics_box.pack_start(status_left, False, False, 0)

        metrics_vsep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        metrics_vsep.get_style_context().add_class("metrics-vdivider")
        metrics_vsep.set_margin_top(2)
        metrics_vsep.set_margin_bottom(2)
        status_metrics_box.pack_start(metrics_vsep, False, False, 0)

        metrics_grid = Gtk.Grid()
        metrics_grid.set_column_spacing(12)
        metrics_grid.set_row_spacing(0)
        metrics_grid.set_valign(Gtk.Align.CENTER)

        # Row 0: Port, WebUI
        box_p = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        lp = Gtk.Label(label="Port:"); lp.get_style_context().add_class("metric-label")
        self.lbl_port_val = Gtk.Label(label="7890"); self.lbl_port_val.get_style_context().add_class("metric-value")
        box_p.pack_start(lp, False, False, 0); box_p.pack_start(self.lbl_port_val, False, False, 0)
        metrics_grid.attach(box_p, 0, 0, 1, 1)

        box_w = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        lw = Gtk.Label(label="WebUI:"); lw.get_style_context().add_class("metric-label")
        self.lbl_webui_val = Gtk.Label(label="9090"); self.lbl_webui_val.get_style_context().add_class("metric-value")
        box_w.pack_start(lw, False, False, 0); box_w.pack_start(self.lbl_webui_val, False, False, 0)
        metrics_grid.attach(box_w, 1, 0, 1, 1)

        # Row 1: Panel PID, Panel Mem
        box_pid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        lpid = Gtk.Label(label="Panel PID:"); lpid.get_style_context().add_class("metric-label")
        self.lbl_pid_val = Gtk.Label(label="--"); self.lbl_pid_val.get_style_context().add_class("metric-value")
        box_pid.pack_start(lpid, False, False, 0); box_pid.pack_start(self.lbl_pid_val, False, False, 0)
        metrics_grid.attach(box_pid, 0, 1, 1, 1)

        box_mem = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        lmem = Gtk.Label(label="Panel Mem:"); lmem.get_style_context().add_class("metric-label")
        self.lbl_mem_val = Gtk.Label(label="--"); self.lbl_mem_val.get_style_context().add_class("metric-value")
        box_mem.pack_start(lmem, False, False, 0); box_mem.pack_start(self.lbl_mem_val, False, False, 0)
        metrics_grid.attach(box_mem, 1, 1, 1, 1)

        # Row 2: Core PID, Core Mem
        box_cpid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        lcpid = Gtk.Label(label="Core PID:"); lcpid.get_style_context().add_class("metric-label")
        self.lbl_core_pid_val = Gtk.Label(label="--"); self.lbl_core_pid_val.get_style_context().add_class("metric-value")
        box_cpid.pack_start(lcpid, False, False, 0); box_cpid.pack_start(self.lbl_core_pid_val, False, False, 0)
        metrics_grid.attach(box_cpid, 0, 2, 1, 1)

        box_cmem = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        lcmem = Gtk.Label(label="Core Mem:"); lcmem.get_style_context().add_class("metric-label")
        self.lbl_core_mem_val = Gtk.Label(label="--"); self.lbl_core_mem_val.get_style_context().add_class("metric-value")
        box_cmem.pack_start(lcmem, False, False, 0); box_cmem.pack_start(self.lbl_core_mem_val, False, False, 0)
        metrics_grid.attach(box_cmem, 1, 2, 1, 1)

        status_metrics_box.pack_start(metrics_grid, True, True, 0)
        content_ctrl.pack_start(status_metrics_box, False, False, 0)
        self.lbl_desktop_core_status = self.lbl_desktop_status_zh

        # 弹性间距 2：平衡上下留白，并将底部按钮推至底部，与左侧卡片按钮基线绝对对齐
        spacer_ctrl_bottom = Gtk.Box()
        content_ctrl.pack_start(spacer_ctrl_bottom, True, True, 0)

        row_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_ctrl.set_margin_top(1)
        self.row_ctrl = row_ctrl

        self.btn_restart = self._make_two_line_btn("重启", "Restart", "btn-warning", self._on_restart_engine, "view-refresh-symbolic")
        row_ctrl.pack_start(self.btn_restart, True, True, 0)

        # 动态启动/停止按钮
        self.btn_toggle_engine = Gtk.Button()
        box_t = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box_t.set_halign(Gtk.Align.CENTER)
        box_t.set_valign(Gtk.Align.CENTER)

        vbox_t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        vbox_t.set_valign(Gtk.Align.CENTER)

        if is_running:
            self.btn_toggle_engine.get_style_context().add_class("btn-danger")
            self.btn_toggle_img = make_boxed_btn_image("media-playback-stop-symbolic", 20)
            self.btn_toggle_lbl_zh = Gtk.Label(label="停止")
            self.btn_toggle_lbl_en = Gtk.Label(label="Stop")
            self._toggle_engine_handler_id = self.btn_toggle_engine.connect("clicked", lambda _: self._on_stop_engine(None))
            row_ctrl.set_homogeneous(True)
            self.btn_restart.set_no_show_all(False)
        else:
            self.btn_toggle_engine.get_style_context().add_class("btn-success")
            self.btn_toggle_img = make_boxed_btn_image("media-playback-start-symbolic", 20)
            self.btn_toggle_lbl_zh = Gtk.Label(label="启动")
            self.btn_toggle_lbl_en = Gtk.Label(label="Start")
            self._toggle_engine_handler_id = self.btn_toggle_engine.connect("clicked", lambda _: self._on_start_engine(None))
            row_ctrl.set_homogeneous(False)
            self.btn_restart.set_no_show_all(True)
            self.btn_restart.hide()

        self.btn_toggle_lbl_zh.get_style_context().add_class("btn-lbl-zh")
        self.btn_toggle_lbl_zh.set_xalign(0.0)
        self.btn_toggle_lbl_en.get_style_context().add_class("btn-lbl-en")
        self.btn_toggle_lbl_en.set_xalign(0.0)

        box_t.pack_start(self.btn_toggle_img, False, False, 0)
        vbox_t.pack_start(self.btn_toggle_lbl_zh, False, False, 0)
        vbox_t.pack_start(self.btn_toggle_lbl_en, False, False, 0)
        box_t.pack_start(vbox_t, False, False, 0)
        self.btn_toggle_engine.add(box_t)

        row_ctrl.pack_start(self.btn_toggle_engine, True, True, 0)
        content_ctrl.pack_start(row_ctrl, False, False, 0)

        # 保证左右卡片底部4个按钮高度与基线永远一致
        if hasattr(self, 'btn_save') and hasattr(self, 'btn_restore'):
            bottom_btn_sg = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
            bottom_btn_sg.add_widget(self.btn_save)
            bottom_btn_sg.add_widget(self.btn_restore)
            bottom_btn_sg.add_widget(self.btn_restart)
            bottom_btn_sg.add_widget(self.btn_toggle_engine)

        col.pack_start(overlay_ctrl, True, True, 0)

        return col

    # ============================================================
    #  游戏模式 UI (侧栏导航 + 分页)
    # ============================================================


    def _is_tun_ready(self):
        import subprocess, os
        bin_path = os.path.join(self.base_dir, "bin", "mihomo")
        try:
            result = subprocess.run(["getcap", bin_path], capture_output=True, text=True)
            if "cap_net_admin" in result.stdout:
                return True
        except Exception:
            pass
        return False

    def _is_nm_ready(self):
        import os, subprocess
        target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
        has_file = os.path.exists(target) and os.access(target, os.W_OK)
        has_polkit = False
        try:
            subprocess.run(["pkcheck", "--action-id", "org.freedesktop.NetworkManager.reload", "--process", str(os.getpid())], 
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            has_polkit = True
        except Exception:
            pass
        return has_file and has_polkit

    def _build_game_mode_header(self):
        topbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        topbar.get_style_context().add_class("gm-topbar")
        topbar.set_valign(Gtk.Align.CENTER)
        
        # 1. Left: Brand & Core Status
        left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        left_box.set_valign(Gtk.Align.CENTER)
        
        lbl_title = Gtk.Label(label="<b>DEKISUGI</b>", use_markup=True)
        lbl_title.get_style_context().add_class("gm-topbar-title")
        left_box.pack_start(lbl_title, False, False, 0)
        
        self.lbl_gm_top_status = Gtk.Label(use_markup=True)
        self.lbl_gm_top_status.get_style_context().add_class("gm-topbar-badge")
        status_text = "● 已启动 Started" if self._is_core_running() else "● 已停止 Stopped"
        status_color = "#10B981" if self._is_core_running() else "#EF4444"
        self.lbl_gm_top_status.set_markup(f"<span foreground='{status_color}'>{status_text}</span>")
        left_box.pack_start(self.lbl_gm_top_status, False, False, 0)
        
        topbar.pack_start(left_box, False, False, 0)
        
        # Center spacer
        spacer_l = Gtk.Box()
        topbar.pack_start(spacer_l, True, True, 0)
        
        # 2. Center: Dual-tab switch [LB] [ ⚙ 控制面板 Dashboard ]  [ ⚡ 节点管理 Nodes ] [RB]
        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        tab_box.get_style_context().add_class("gm-topbar-tabs")
        tab_box.set_valign(Gtk.Align.CENTER)
        
        # Tab 1: Dashboard
        self.btn_gm_tab_dash = Gtk.Button()
        self.btn_gm_tab_dash.get_style_context().add_class("gm-topbar-tab-btn")
        self.btn_gm_tab_dash.get_style_context().add_class("active")
        
        hbox_dash = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl_lb = Gtk.Label(label="LB")
        lbl_lb.get_style_context().add_class("gm-key-badge")
        hbox_dash.pack_start(lbl_lb, False, False, 0)
        
        vbox_dash = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        lz_dash = Gtk.Label(label="控制面板"); lz_dash.get_style_context().add_class("tab-zh")
        le_dash = Gtk.Label(label="Dashboard"); le_dash.get_style_context().add_class("tab-en")
        vbox_dash.pack_start(lz_dash, False, False, 0)
        vbox_dash.pack_start(le_dash, False, False, 0)
        hbox_dash.pack_start(vbox_dash, False, False, 0)
        
        self.btn_gm_tab_dash.add(hbox_dash)
        self.btn_gm_tab_dash.connect("clicked", lambda _: self._switch_gm_view("dashboard"))
        tab_box.pack_start(self.btn_gm_tab_dash, False, False, 0)
        
        # Tab 2: Nodes
        self.btn_gm_tab_nodes = Gtk.Button()
        self.btn_gm_tab_nodes.get_style_context().add_class("gm-topbar-tab-btn")
        
        hbox_nodes = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        vbox_nodes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        lz_nodes = Gtk.Label(label="节点管理"); lz_nodes.get_style_context().add_class("tab-zh")
        le_nodes = Gtk.Label(label="Nodes"); le_nodes.get_style_context().add_class("tab-en")
        vbox_nodes.pack_start(lz_nodes, False, False, 0)
        vbox_nodes.pack_start(le_nodes, False, False, 0)
        hbox_nodes.pack_start(vbox_nodes, False, False, 0)
        
        lbl_rb = Gtk.Label(label="RB")
        lbl_rb.get_style_context().add_class("gm-key-badge")
        hbox_nodes.pack_start(lbl_rb, False, False, 0)
        
        self.btn_gm_tab_nodes.add(hbox_nodes)
        self.btn_gm_tab_nodes.connect("clicked", lambda _: self._switch_gm_view("nodes"))
        tab_box.pack_start(self.btn_gm_tab_nodes, False, False, 0)
        
        topbar.pack_start(tab_box, False, False, 0)
        
        # Right spacer
        spacer_r = Gtk.Box()
        topbar.pack_start(spacer_r, True, True, 0)
        
        # 3. Right: Exit Button (with B key hint)
        btn_top_exit = Gtk.Button()
        btn_top_exit.get_style_context().add_class("gm-btn-primary")
        btn_top_exit.get_style_context().add_class("gm-btn-top-exit")
        btn_top_exit.set_valign(Gtk.Align.CENTER)
        
        hbox_exit = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl_exit_zh = Gtk.Label(label="退出面板")
        lbl_exit_zh.get_style_context().add_class("gm-btn-lbl-zh")
        lbl_b = Gtk.Label(label="B")
        lbl_b.get_style_context().add_class("gm-key-badge")
        hbox_exit.pack_start(lbl_exit_zh, False, False, 0)
        hbox_exit.pack_start(lbl_b, False, False, 0)
        btn_top_exit.add(hbox_exit)
        btn_top_exit.connect("clicked", lambda _: self._on_quit_app())
        topbar.pack_end(btn_top_exit, False, False, 0)
        
        return topbar

    def _switch_gm_view(self, target_view):
        if target_view in ("dashboard", "panel"):
            self._on_nav_panel(None)
        elif target_view == "nodes":
            self._on_nav_nodes(None)

    def _build_game_mode_ui(self):
        """构建游戏模式极简 UI (横向布局)"""
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        root.set_valign(Gtk.Align.FILL)
        root.set_halign(Gtk.Align.FILL)
        root.set_hexpand(True)
        root.set_vexpand(True)
        
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        
        # 动态根据屏幕与窗口尺寸自适应缩放 (全屏饱满铺满，无大黑边)
        self._gm_last_w = 0
        self._gm_last_h = 0
        self._gm_scale = 1.0
        self._gm_left_w = 380
        self._gm_css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), 
            self._gm_css_provider, 
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
        )
        
        def _on_window_size_allocate(widget, allocation):
            w = allocation.width
            h = allocation.height
            if h > 0 and (abs(h - getattr(self, '_gm_last_h', 0)) > 20 or abs(w - getattr(self, '_gm_last_w', 0)) > 20):
                self._gm_last_w = w
                self._gm_last_h = h
                
                scale_h = h / 800.0
                scale_w = w / 1280.0
                scale = max(0.8, min(scale_w, scale_h * 1.15))
                self._gm_scale = scale
                
                margin_h = max(14, int(20 * scale))
                margin_v = max(12, int(16 * scale))
                gap = max(14, int(18 * scale))
                
                if hasattr(self, 'root_hbox'):
                    self.root_hbox.set_margin_start(margin_h)
                    self.root_hbox.set_margin_end(margin_h)
                    self.root_hbox.set_margin_top(margin_v)
                    self.root_hbox.set_margin_bottom(margin_v)
                    self.root_hbox.set_spacing(gap)
                
                nav_w = max(56, int(64 * scale))
                if hasattr(self, 'nav_rail'):
                    self.nav_rail.set_size_request(nav_w, -1)
                
                avail_w = max(600, w - 2 * margin_h - nav_w - gap)
                left_w = int((avail_w - gap) * 0.46)
                right_w = (avail_w - gap) - left_w
                self._gm_left_w = left_w
                
                left_col.set_hexpand(True)
                right_col.set_hexpand(True)
                right_col.set_vexpand(True)
                
                root.set_spacing(gap)
                left_col.set_spacing(max(8, int(12 * scale)))
                right_col.set_spacing(max(8, int(10 * scale)))
                
                if hasattr(self, 'home_view'):
                    self.home_view.set_size_request(-1, -1)
                    self.home_view.set_hexpand(True)
                    self.home_view.set_vexpand(True)
                if hasattr(self, 'nodes_view'):
                    self.nodes_view.set_size_request(-1, -1)
                    self.nodes_view.set_hexpand(True)
                    self.nodes_view.set_vexpand(True)
                
                for btn in [getattr(self, 'btn_nav_panel', None), getattr(self, 'btn_nav_nodes', None), getattr(self, 'btn_nav_webui', None), getattr(self, 'btn_nav_update', None)]:
                    if btn and hasattr(btn, 'update_scale'):
                        btn.update_scale(scale)
                
                # 动态自适应缩放 CSS 与手柄/按键发光焦点环
                dynamic_css = f"""
                /* === 手柄与键盘 2D 空间焦点高亮发光环 (金琥珀色 / Steam Deck 经典) === */
                .nav-rail-btn:focus,
                button.gm-btn:focus,
                button.gm-btn-primary:focus,
                button.gm-btn-success:focus,
                button.gm-btn-warning:focus,
                button.gm-btn-danger:focus,
                button.gm-btn-exit:focus,
                .gm-segmented-btn:focus,
                button.gm-segmented-btn:focus,
                switch:focus,
                button.proxy-node-card:focus,
                button.proxy-node-card.proxy-node-card-active:focus,
                .proxy-node-card:focus,
                button.pill-tab-btn:focus,
                .pill-tab-btn:focus,
                button.outbound-mode-btn:focus,
                .outbound-mode-btn:focus,
                button.group-header-btn:focus,
                .group-header-btn:focus,
                button.mini-action-btn:focus,
                .mini-action-btn:focus {{
                    outline: none;
                    border-color: #E5A93C;
                    box-shadow: 0 0 0 3px #E5A93C, 0 0 14px rgba(229, 169, 60, 0.7);
                }}
                button.group-header-btn {{
                    background: transparent;
                    border: none;
                    box-shadow: none;
                    padding: {int(2 * scale)}px {int(4 * scale)}px;
                    border-radius: {int(6 * scale)}px;
                }}
                button.group-header-btn:hover {{
                    background-color: rgba(255, 255, 255, 0.05);
                }}

                .gm-row-title {{
                    font-size: {int(15 * scale)}px;
                }}
                .gm-row-desc, .gm-card-desc {{
                    font-size: {int(12 * scale)}px;
                }}
                .gm-btn, .gm-btn-primary, .gm-btn-success, .gm-btn-warning, .gm-btn-danger {{
                    min-height: {int(38 * scale)}px;
                    padding: {int(6 * scale)}px {int(12 * scale)}px;
                }}
                .gm-btn .gm-btn-lbl-zh,
                .gm-btn-primary .gm-btn-lbl-zh,
                .gm-btn-success .gm-btn-lbl-zh,
                .gm-btn-warning .gm-btn-lbl-zh,
                .gm-btn-danger .gm-btn-lbl-zh {{
                    font-size: {int(14 * scale)}px;
                }}
                .gm-btn .gm-btn-lbl-en,
                .gm-btn-primary .gm-btn-lbl-en,
                .gm-btn-success .gm-btn-lbl-en,
                .gm-btn-warning .gm-btn-lbl-en,
                .gm-btn-danger .gm-btn-lbl-en {{
                    font-size: {int(10.5 * scale)}px;
                }}
                .gm-btn-exit {{
                    min-height: {int(50 * scale)}px;
                    padding: {int(10 * scale)}px {int(20 * scale)}px;
                }}
                .gm-btn-exit .gm-btn-lbl-zh {{
                    font-size: {int(17 * scale)}px;
                }}
                .gm-btn-exit .gm-btn-lbl-en {{
                    font-size: {int(12 * scale)}px;
                }}
                .gm-card {{
                    padding: {int(16 * scale)}px {int(20 * scale)}px;
                    border-radius: {int(14 * scale)}px;
                }}
                .gm-segmented-box {{
                    background-color: #16191E;
                    border: 1px solid #2B333E;
                    border-radius: {int(20 * scale)}px;
                    padding: {int(4 * scale)}px;
                }}
                .gm-segmented-btn {{
                    border-radius: {int(16 * scale)}px;
                    border: none;
                    background-image: none;
                    box-shadow: none;
                    padding: {int(5 * scale)}px {int(18 * scale)}px;
                }}
                .gm-segmented-btn.segmented-btn-active {{
                    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
                    background-color: #8B3647;
                    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
                }}
                .gm-segmented-btn.segmented-btn-active .seg-zh {{
                    color: #FFFFFF;
                    font-weight: bold;
                    font-size: {int(14 * scale)}px;
                }}
                .gm-segmented-btn.segmented-btn-active .seg-en {{
                    color: #FCE7EC;
                    font-size: {int(11 * scale)}px;
                }}
                .gm-segmented-btn.segmented-btn-inactive {{
                    background-color: transparent;
                }}
                .gm-segmented-btn.segmented-btn-inactive .seg-zh {{
                    color: #8B949E;
                    font-weight: bold;
                    font-size: {int(14 * scale)}px;
                }}
                .gm-segmented-btn.segmented-btn-inactive .seg-en {{
                    color: #555E68;
                    font-size: {int(11 * scale)}px;
                }}
                .gm-segmented-btn.segmented-btn-inactive:hover {{
                    background-color: rgba(255, 255, 255, 0.06);
                }}
                .gm-status-dot {{
                    font-size: {int(16 * scale)}px;
                }}
                .gm-status-zh {{
                    font-size: {int(15 * scale)}px;
                    font-weight: bold;
                }}
                .gm-status-en {{
                    font-size: {int(11 * scale)}px;
                }}
                .gm-metric-label {{
                    font-size: {int(11.5 * scale)}px;
                }}
                .gm-metric-value {{
                    font-size: {int(11.5 * scale)}px;
                }}
                switch, switch.gm-tun-switch {{
                    border-radius: {int(15 * scale)}px;
                    min-width: {int(48 * scale)}px;
                    min-height: {int(26 * scale)}px;
                }}
                switch slider, switch.gm-tun-switch slider {{
                    border-radius: {int(13 * scale)}px;
                    min-width: {int(22 * scale)}px;
                    min-height: {int(22 * scale)}px;
                }}
                .nav-rail-box {{
                    border-radius: {int(14 * scale)}px;
                    padding: {int(10 * scale)}px {int(6 * scale)}px;
                }}
                .nav-rail-btn {{
                    border-radius: {int(10 * scale)}px;
                    min-width: {int(52 * scale)}px;
                    min-height: {int(62 * scale)}px;
                    padding: {int(6 * scale)}px {int(4 * scale)}px;
                }}
                .nav-rail-btn .nav-lbl-zh {{
                    font-size: {int(13 * scale)}px;
                }}
                .nav-rail-btn .nav-lbl-en {{
                    font-size: {int(10 * scale)}px;
                }}

                /* === Nodes View 自适应缩放 === */
                .nodes-top-bar {{
                    padding: {int(8 * scale)}px {int(12 * scale)}px;
                }}
                button.pill-tab-btn, .pill-tab-btn {{
                    border-radius: {int(10 * scale)}px;
                    padding: {int(4 * scale)}px {int(18 * scale)}px;
                }}
                .pill-zh {{
                    font-size: {int(14 * scale)}px;
                }}
                .pill-en {{
                    font-size: {int(10 * scale)}px;
                }}
                .pill-tab-badge {{
                    font-size: {int(11 * scale)}px;
                    padding: {int(1 * scale)}px {int(6 * scale)}px;
                    border-radius: {int(6 * scale)}px;
                }}
                .outbound-mode-box {{
                    border-radius: {int(8 * scale)}px;
                    padding: {int(3 * scale)}px;
                }}
                .outbound-mode-btn {{
                    border-radius: {int(6 * scale)}px;
                    padding: {int(3 * scale)}px {int(14 * scale)}px;
                }}
                .mode-zh {{
                    font-size: {int(12 * scale)}px;
                }}
                .mode-en {{
                    font-size: {int(9 * scale)}px;
                }}
                .proxy-group-card {{
                    border-radius: {int(10 * scale)}px;
                    padding: {int(8 * scale)}px {int(10 * scale)}px;
                    margin-bottom: {int(8 * scale)}px;
                }}
                .proxy-group-title {{
                    font-size: {int(14 * scale)}px;
                }}
                .proxy-type-badge {{
                    font-size: {int(10 * scale)}px;
                    padding: {int(1 * scale)}px {int(5 * scale)}px;
                    border-radius: {int(4 * scale)}px;
                }}
                .proxy-node-card {{
                    border-radius: {int(8 * scale)}px;
                    padding: {int(4 * scale)}px {int(6 * scale)}px;
                    min-width: {int(110 * scale)}px;
                    min-height: {int(46 * scale)}px;
                }}
                .proxy-node-name {{
                    font-size: {int(12 * scale)}px;
                }}
                .proxy-node-type-label {{
                    font-size: {int(10 * scale)}px;
                }}
                .delay-pill label {{
                    font-size: {int(10 * scale)}px;
                }}
                """
                self._gm_css_provider.load_from_data(dynamic_css.encode('utf-8'))
                
                # Scale QR code if loaded
                if hasattr(self, '_scale_qr'):
                    self._scale_qr(scale)
                
        self.connect("size-allocate", _on_window_size_allocate)
        
        root.pack_start(left_col, True, True, 0)
        root.pack_start(right_col, True, True, 0)
        
        # ================= 左侧：核心服务状态 + 手机配置 =================        
        # 1. 核心服务状态展示 (Game Mode 扩大展示，带指标细节)
        gm_status_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        gm_status_card.get_style_context().add_class("gm-card")

        status_metrics_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.gm_status_metrics_box = status_metrics_box
        status_metrics_box.set_valign(Gtk.Align.CENTER)

        # 左侧：状态圆点 + 状态中英文
        status_left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        status_left.set_valign(Gtk.Align.CENTER)
        
        self.lbl_gm_status_dot = Gtk.Label(use_markup=True)
        self.lbl_gm_status_dot.get_style_context().add_class("gm-status-dot")
        self.lbl_gm_status_dot.set_valign(Gtk.Align.CENTER)
        status_left.pack_start(self.lbl_gm_status_dot, False, False, 0)

        status_text_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        status_text_vbox.set_valign(Gtk.Align.CENTER)

        self.lbl_gm_status_zh = Gtk.Label(use_markup=True)
        self.lbl_gm_status_zh.get_style_context().add_class("gm-status-zh")
        self.lbl_gm_status_zh.set_xalign(0.0)

        self.lbl_gm_status_en = Gtk.Label(use_markup=True)
        self.lbl_gm_status_en.get_style_context().add_class("gm-status-en")
        self.lbl_gm_status_en.set_xalign(0.0)

        status_text_vbox.pack_start(self.lbl_gm_status_zh, False, False, 0)
        status_text_vbox.pack_start(self.lbl_gm_status_en, False, False, 0)
        status_left.pack_start(status_text_vbox, False, False, 0)

        status_metrics_box.pack_start(status_left, False, False, 0)

        # 中间弹性间隔
        spacer_status = Gtk.Box()
        status_metrics_box.pack_start(spacer_status, True, True, 0)

        # 右侧：指标 3x2 网格 (Proxy Port, WebUI Port, Panel PID, Panel RSS, Core PID, Core RSS)
        metrics_grid = Gtk.Grid()
        metrics_grid.set_column_spacing(10)
        metrics_grid.set_row_spacing(2)
        metrics_grid.set_valign(Gtk.Align.CENTER)

        # Row 0: Port, WebUI
        box_p = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lp = Gtk.Label(label="Port:"); lp.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_port_val = Gtk.Label(label="7890"); self.lbl_gm_port_val.get_style_context().add_class("gm-metric-value")
        box_p.pack_start(lp, False, False, 0); box_p.pack_start(self.lbl_gm_port_val, False, False, 0)
        metrics_grid.attach(box_p, 0, 0, 1, 1)

        box_w = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lw = Gtk.Label(label="WebUI:"); lw.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_webui_val = Gtk.Label(label="9090"); self.lbl_gm_webui_val.get_style_context().add_class("gm-metric-value")
        box_w.pack_start(lw, False, False, 0); box_w.pack_start(self.lbl_gm_webui_val, False, False, 0)
        metrics_grid.attach(box_w, 1, 0, 1, 1)

        # Row 1: Panel PID, Panel Mem
        box_pid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lpid = Gtk.Label(label="Panel PID:"); lpid.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_pid_val = Gtk.Label(label="--"); self.lbl_gm_pid_val.get_style_context().add_class("gm-metric-value")
        box_pid.pack_start(lpid, False, False, 0); box_pid.pack_start(self.lbl_gm_pid_val, False, False, 0)
        metrics_grid.attach(box_pid, 0, 1, 1, 1)

        box_mem = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lmem = Gtk.Label(label="Panel Mem:"); lmem.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_mem_val = Gtk.Label(label="--"); self.lbl_gm_mem_val.get_style_context().add_class("gm-metric-value")
        box_mem.pack_start(lmem, False, False, 0); box_mem.pack_start(self.lbl_gm_mem_val, False, False, 0)
        metrics_grid.attach(box_mem, 1, 1, 1, 1)

        # Row 2: Core PID, Core Mem
        box_cpid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lcpid = Gtk.Label(label="Core PID:"); lcpid.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_core_pid_val = Gtk.Label(label="--"); self.lbl_gm_core_pid_val.get_style_context().add_class("gm-metric-value")
        box_cpid.pack_start(lcpid, False, False, 0); box_cpid.pack_start(self.lbl_gm_core_pid_val, False, False, 0)
        metrics_grid.attach(box_cpid, 0, 2, 1, 1)

        box_cmem = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lcmem = Gtk.Label(label="Core Mem:"); lcmem.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_core_mem_val = Gtk.Label(label="--"); self.lbl_gm_core_mem_val.get_style_context().add_class("gm-metric-value")
        box_cmem.pack_start(lcmem, False, False, 0); box_cmem.pack_start(self.lbl_gm_core_mem_val, False, False, 0)
        metrics_grid.attach(box_cmem, 1, 2, 1, 1)

        status_metrics_box.pack_start(metrics_grid, False, False, 0)
        gm_status_card.pack_start(status_metrics_box, True, True, 0)

        left_col.pack_start(gm_status_card, False, False, 0)

        # 2. 手机扫码配置
        ip = get_local_ip()
        url = f"http://{ip}:{WEB_PORT}"
        
        qr_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        qr_box.get_style_context().add_class("gm-card")
        
        lbl_title = Gtk.Label(label="手机与设备在同局域网扫码访问：\n<span size='smaller' alpha='50000'>Access via phone on same LAN:</span>", xalign=0, use_markup=True)
        lbl_title.get_style_context().add_class("gm-row-title")
        lbl_title.set_xalign(0)
        qr_box.pack_start(lbl_title, False, False, 0)
        
        lbl_url = Gtk.Label(label=url)
        lbl_url.get_style_context().add_class("gm-row-title")
        lbl_url.set_xalign(0)
        lbl_url.override_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0.48, 0.65, 0.85, 1.0))
        qr_box.pack_start(lbl_url, False, False, 0)
        
        img = Gtk.Image()
        img.set_halign(Gtk.Align.CENTER)
        img.set_valign(Gtk.Align.CENTER)
        qr_box.pack_start(img, True, True, 2)
        
        self._gm_qr_img = img

        def _render_qr_pixbuf(target_size):
            try:
                import sys
                base_dir = os.path.dirname(os.path.abspath(__file__))
                if base_dir not in sys.path:
                    sys.path.insert(0, base_dir)
                import qrcodegen
                qr = qrcodegen.QrCode.encode_text(url, qrcodegen.QrCode.Ecc.MEDIUM)
                qr_size = qr.get_size()
                border = 3
                total_modules = qr_size + border * 2
                scale = max(2, target_size // total_modules)
                total_dim = total_modules * scale
                
                surf = cairo.ImageSurface(cairo.FORMAT_RGB24, total_dim, total_dim)
                cr = cairo.Context(surf)
                cr.set_source_rgb(1.0, 1.0, 1.0)
                cr.paint()
                cr.set_source_rgb(0.0, 0.0, 0.0)
                for y in range(qr_size):
                    for x in range(qr_size):
                        if qr.get_module(x, y):
                            cr.rectangle((x + border) * scale, (y + border) * scale, scale, scale)
                cr.fill()
                return Gdk.pixbuf_get_from_surface(surf, 0, 0, total_dim, total_dim)
            except Exception as e:
                print(f"[QR] Offline QR generation error: {e}")
                return None

        def _scale_qr(scale_or_h):
            try:
                scale = scale_or_h if scale_or_h <= 10.0 else (scale_or_h / 800.0)
                left_w = getattr(self, '_gm_left_w', 380)
                target_size = min(int(260 * scale), int(left_w * 0.72))
                pixbuf = _render_qr_pixbuf(target_size)
                if pixbuf:
                    self._gm_qr_img.set_from_pixbuf(pixbuf)
            except Exception:
                pass
        self._scale_qr = _scale_qr
        
        # 初始立即离线生成，0毫秒呈现，永不白屏
        _scale_qr(1.0)
        
        left_col.pack_start(qr_box, True, True, 0)
        
        # 触控与点击辅助：轻触整行卡片即可切换对应开关
        def _bind_card_toggle(card_box, switch_widget):
            card_box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            def _on_card_press(w, event):
                if not switch_widget.get_sensitive():
                    return False
                alloc = switch_widget.get_allocation()
                pt = switch_widget.translate_coordinates(w, 0, 0)
                if pt:
                    sx, sy = pt
                    ex, ey = event.x, event.y
                    if sx <= ex <= sx + alloc.width and sy <= ey <= sy + alloc.height:
                        return False  # 点击的是滑块本身，交由滑块原生处理
                switch_widget.grab_focus()
                switch_widget.set_active(not switch_widget.get_active())
                return True
            card_box.connect("button-press-event", _on_card_press)

        # ================= 右侧：控制与启停 =================        
        # 1. 模式切换分段胶囊按钮 [ 增强模式 / Enhanced | 原生模式 / Original ]
        is_native = self.settings.get("RunMode") == "native"
        
        mode_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        mode_card.get_style_context().add_class("gm-card")
        
        seg_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        seg_box.get_style_context().add_class("segmented-box")
        seg_box.get_style_context().add_class("gm-segmented-box")
        seg_box.set_homogeneous(True)
        seg_box.set_hexpand(True)
        seg_box.set_valign(Gtk.Align.CENTER)

        # 增强模式按钮
        self.gm_btn_mode_enh = Gtk.Button()
        self.gm_btn_mode_enh.get_style_context().add_class("segmented-btn")
        self.gm_btn_mode_enh.get_style_context().add_class("gm-segmented-btn")
        self.gm_btn_mode_enh.get_style_context().add_class("segmented-btn-active" if not is_native else "segmented-btn-inactive")
        vbox_enh = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        vbox_enh.set_valign(Gtk.Align.CENTER)
        lbl_enh_zh = Gtk.Label(label="增强模式")
        lbl_enh_zh.get_style_context().add_class("seg-zh")
        lbl_enh_en = Gtk.Label(label="Enhanced")
        lbl_enh_en.get_style_context().add_class("seg-en")
        vbox_enh.pack_start(lbl_enh_zh, False, False, 0)
        vbox_enh.pack_start(lbl_enh_en, False, False, 0)
        self.gm_btn_mode_enh.add(vbox_enh)
        self.gm_btn_mode_enh.connect("clicked", lambda _: self._set_run_mode("enhanced"))
        seg_box.pack_start(self.gm_btn_mode_enh, True, True, 0)

        # 原生模式按钮
        self.gm_btn_mode_nat = Gtk.Button()
        self.gm_btn_mode_nat.get_style_context().add_class("segmented-btn")
        self.gm_btn_mode_nat.get_style_context().add_class("gm-segmented-btn")
        self.gm_btn_mode_nat.get_style_context().add_class("segmented-btn-active" if is_native else "segmented-btn-inactive")
        vbox_nat = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        vbox_nat.set_valign(Gtk.Align.CENTER)
        lbl_nat_zh = Gtk.Label(label="原生模式")
        lbl_nat_zh.get_style_context().add_class("seg-zh")
        lbl_nat_en = Gtk.Label(label="Original")
        lbl_nat_en.get_style_context().add_class("seg-en")
        vbox_nat.pack_start(lbl_nat_zh, False, False, 0)
        vbox_nat.pack_start(lbl_nat_en, False, False, 0)
        self.gm_btn_mode_nat.add(vbox_nat)
        self.gm_btn_mode_nat.connect("clicked", lambda _: self._set_run_mode("native"))
        seg_box.pack_start(self.gm_btn_mode_nat, True, True, 0)

        mode_card.pack_start(seg_box, True, True, 0)
        mode_card.set_hexpand(True)
        mode_card.set_halign(Gtk.Align.FILL)
        right_col.pack_start(mode_card, False, False, 0)
        
        # 2. TUN 模式控制区 (置灰并提示)
        tun_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        tun_box.get_style_context().add_class("gm-card")
        tun_box.set_hexpand(True)
        tun_box.set_halign(Gtk.Align.FILL)
        
        tun_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        tun_lbl = Gtk.Label(label=_T("TUN模式"), xalign=0, use_markup=True)
        tun_lbl.get_style_context().add_class("gm-row-title")
        tun_hbox.pack_start(tun_lbl, True, True, 0)
        
        self.gm_tun_switch = Gtk.Switch()
        self.gm_tun_switch.set_active(self.settings.get("TunMode", False))
        self.gm_tun_switch.set_valign(Gtk.Align.CENTER)
        self.gm_tun_switch.get_style_context().add_class("gm-tun-switch")
        self.gm_tun_switch._card = tun_box
        self.gm_tun_switch._lbl = tun_lbl
        tun_ready = self._is_tun_ready()
        self.gm_tun_switch.set_sensitive(True)
        tun_box.set_sensitive(True)
        self.gm_tun_switch.connect("notify::active", self._gm_on_tun_switch)
        tun_hbox.pack_end(self.gm_tun_switch, False, False, 0)
        tun_box.pack_start(tun_hbox, False, False, 0)

        if not tun_ready:
            tun_hint = Gtk.Label(
                label="* 需先在桌面模式开启一次 TUN 完成授权 / Authorize once in Desktop Mode",
                xalign=0,
                use_markup=True,
            )
            tun_hint.override_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0.9, 0.2, 0.2, 1))
            tun_box.pack_start(tun_hint, False, False, 0)
        
        _bind_card_toggle(tun_box, self.gm_tun_switch)
        right_col.pack_start(tun_box, False, False, 0)
        
        # 3. 网络门户检测 (Switch)
        portal_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        portal_box.get_style_context().add_class("gm-card")
        portal_box.set_hexpand(True)
        portal_box.set_halign(Gtk.Align.FILL)
        
        portal_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        portal_lbl = Gtk.Label(label=_T("禁用门户检测"), xalign=0, use_markup=True)
        portal_lbl.get_style_context().add_class("gm-row-title")
        portal_hbox.pack_start(portal_lbl, True, True, 0)
        
        self.gm_portal_switch = Gtk.Switch()
        if self._is_portal_disabled():
            self.gm_portal_switch.set_active(True)
        self.gm_portal_switch.set_valign(Gtk.Align.CENTER)
        self.gm_portal_switch.get_style_context().add_class("gm-tun-switch")
        self.gm_portal_switch._card = portal_box
        self.gm_portal_switch._lbl = portal_lbl
        nm_ready = self._is_nm_ready()
        self.gm_portal_switch.set_sensitive(nm_ready)
        portal_box.set_sensitive(nm_ready)
        self.gm_portal_switch.connect("notify::active", self._on_portal_switch_toggled)
        portal_hbox.pack_end(self.gm_portal_switch, False, False, 0)
        portal_box.pack_start(portal_hbox, False, False, 0)
        
        if not nm_ready:
            portal_hint = Gtk.Label(label="* Root privilege not available in GameMode. Configure in Desktop Mode", xalign=0, use_markup=True)
            portal_hint.override_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0.9, 0.2, 0.2, 1))
            portal_box.pack_start(portal_hint, False, False, 0)
        
        _bind_card_toggle(portal_box, self.gm_portal_switch)
        right_col.pack_start(portal_box, False, False, 0)
        
        # 4. 开机自启 (独立卡片区块，放到禁用门户检测下面)
        auto_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        auto_box.get_style_context().add_class("gm-card")
        auto_box.set_hexpand(True)
        auto_box.set_halign(Gtk.Align.FILL)
        
        auto_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        auto_lbl = Gtk.Label(label=_T("开机自启"), xalign=0, use_markup=True)
        auto_lbl.get_style_context().add_class("gm-row-title")
        auto_hbox.pack_start(auto_lbl, True, True, 0)
        
        self.gm_autostart_switch = Gtk.Switch()
        if self._is_autostart_enabled():
            self.gm_autostart_switch.set_active(True)
        self.gm_autostart_switch.set_valign(Gtk.Align.CENTER)
        self.gm_autostart_switch.get_style_context().add_class("gm-tun-switch")
        self.gm_autostart_switch._card = auto_box
        self.gm_autostart_switch._lbl = auto_lbl
        self.gm_autostart_switch.connect("notify::active", self._on_autostart_switch_toggled)
        auto_hbox.pack_end(self.gm_autostart_switch, False, False, 0)
        auto_box.pack_start(auto_hbox, False, False, 0)
        
        _bind_card_toggle(auto_box, self.gm_autostart_switch)
        right_col.pack_start(auto_box, False, False, 0)
        
        # 5. 服务控制 (独立卡片块 - 同步桌面按运行状态动态切换显示)
        ctrl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        ctrl_box.get_style_context().add_class("gm-card")
        ctrl_box.set_hexpand(True)
        ctrl_box.set_halign(Gtk.Align.FILL)
        
        is_running = self._is_core_running()
        srv_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        srv_box.set_hexpand(True)
        self.gm_srv_box = srv_box
        self.gm_btn_start = self._gm_make_two_line_btn("启动服务", "Start Service", "gm-btn-success", self._on_start_engine, "media-playback-start-symbolic", icon_size=24)
        self.gm_btn_restart = self._gm_make_two_line_btn("重启服务", "Restart Service", "gm-btn-warning", self._on_restart_engine, "view-refresh-symbolic", icon_size=24)
        self.gm_btn_stop = self._gm_make_two_line_btn("停止服务", "Stop Service", "gm-btn-danger", self._on_stop_engine, "media-playback-stop-symbolic", icon_size=24)
        srv_box.pack_start(self.gm_btn_start, True, True, 0)
        srv_box.pack_start(self.gm_btn_restart, True, True, 0)
        srv_box.pack_start(self.gm_btn_stop, True, True, 0)
        if is_running:
            srv_box.set_homogeneous(True)
            self.gm_btn_start.set_no_show_all(True)
            self.gm_btn_start.hide()
            self.gm_btn_start.set_sensitive(False)
            self.gm_btn_restart.set_no_show_all(False)
            self.gm_btn_restart.set_sensitive(True)
            self.gm_btn_stop.set_no_show_all(False)
            self.gm_btn_stop.set_sensitive(True)
        else:
            srv_box.set_homogeneous(False)
            self.gm_btn_start.set_no_show_all(False)
            self.gm_btn_start.set_sensitive(True)
            self.gm_btn_restart.set_no_show_all(True)
            self.gm_btn_restart.hide()
            self.gm_btn_restart.set_sensitive(False)
            self.gm_btn_stop.set_no_show_all(True)
            self.gm_btn_stop.hide()
            self.gm_btn_stop.set_sensitive(False)
        ctrl_box.pack_start(srv_box, True, True, 0)
        
        right_col.pack_start(ctrl_box, False, False, 0)
        
        # 统一游戏模式下 3 个拨杆开关的尺寸
        self.gm_switches_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.BOTH)
        self.gm_switches_group.add_widget(self.gm_tun_switch)
        self.gm_switches_group.add_widget(self.gm_portal_switch)
        self.gm_switches_group.add_widget(self.gm_autostart_switch)
        
        # 6. 退出面板按钮 (中性深板岩蓝，不带危险确认语义)
        btn_exit = self._gm_make_two_line_btn("退出面板", "Close Panel", "gm-btn-primary gm-btn-exit", lambda x: self._on_quit_app(), "application-exit-symbolic", icon_size=28)
        btn_exit.set_hexpand(True)
        btn_exit.set_halign(Gtk.Align.FILL)
        self.gm_btn_exit = btn_exit
        right_col.pack_start(btn_exit, False, False, 0)
        
        return root

    def find_focusable_widgets(self, container=None):
        """递归查找当前可见容器内所有可聚焦且启用的控件"""
        if container is None:
            container = self
        res = []
        if isinstance(container, Gtk.Stack):
            vis = container.get_visible_child()
            if vis:
                res.extend(self.find_focusable_widgets(vis))
            return res
        for child in container.get_children():
            if not child.get_visible() or not child.get_mapped():
                continue
            if child.get_can_focus() and child.get_sensitive():
                # 排除非叶子容器 (如 ScrolledWindow, Viewport, Box, Grid, Stack 等纯布局容器)
                if not isinstance(child, (Gtk.ScrolledWindow, Gtk.Viewport, Gtk.Box, Gtk.Grid, Gtk.Stack)):
                    res.append(child)
            if isinstance(child, Gtk.Container):
                res.extend(self.find_focusable_widgets(child))
        return res

    def _navigate_panel_view(self, cur, direction):
        """主面板 (Dashboard) 手柄/键盘严格屏幕几何与层级导航"""
        sidebar = [
            getattr(self, 'btn_nav_panel', None),
            getattr(self, 'btn_nav_nodes', None),
            getattr(self, 'btn_nav_webui', None),
            getattr(self, 'btn_nav_update', None)
        ]
        sidebar = [b for b in sidebar if b and b.get_visible() and b.get_sensitive()]
        
        r_modes = [getattr(self, 'gm_btn_mode_enh', None), getattr(self, 'gm_btn_mode_nat', None)]
        r_tun = getattr(self, 'gm_tun_switch', None)
        r_portal = getattr(self, 'gm_portal_switch', None)
        r_autostart = getattr(self, 'gm_autostart_switch', None)
        r_services = [
            b for b in (
                getattr(self, 'gm_btn_start', None),
                getattr(self, 'gm_btn_restart', None),
                getattr(self, 'gm_btn_stop', None),
            )
            if b and b.get_visible() and b.get_sensitive()
        ]
        r_exit = getattr(self, 'gm_btn_exit', None)
        
        # 1. 无焦点时默认聚焦增强模式
        if not cur:
            return r_modes[0] or (sidebar[0] if sidebar else None)
            
        # 2. 焦点在侧边栏 (Sidebar)
        if cur in sidebar:
            s_idx = sidebar.index(cur)
            if direction == 'down':
                if s_idx < len(sidebar) - 1:
                    return sidebar[s_idx + 1]
                return cur
            elif direction == 'up':
                if s_idx > 0:
                    return sidebar[s_idx - 1]
                return cur
            elif direction == 'left':
                return cur
            elif direction == 'right':
                if cur == getattr(self, 'btn_nav_panel', None):
                    return r_modes[0] # 右键是增强模式
                elif cur == getattr(self, 'btn_nav_nodes', None):
                    if r_tun and r_tun.get_sensitive():
                        return r_tun
                    return r_modes[0]
                elif cur == getattr(self, 'btn_nav_webui', None):
                    if r_portal and r_portal.get_sensitive():
                        return r_portal
                    return r_autostart or r_modes[0]
                elif cur == getattr(self, 'btn_nav_update', None):
                    return r_services[0] if r_services else (r_exit if r_exit and r_exit.get_visible() else r_autostart)
                return r_modes[0]

        # 3. 焦点在 增强模式 / 原生模式 (Row 0)
        if cur in r_modes:
            m_idx = r_modes.index(cur)
            if direction == 'left':
                if m_idx > 0:
                    return r_modes[m_idx - 1] # 原生模式左键是增强模式
                return sidebar[0] if sidebar else cur # 增强模式左键是侧边栏面板
            elif direction == 'right':
                if m_idx < len(r_modes) - 1:
                    return r_modes[m_idx + 1] # 增强模式右键是原生模式
                return cur # 再右键就没有了 (停留)
            elif direction == 'up':
                return cur
            elif direction == 'down':
                # 增强/原生模式下键是 TUN 模式（若 TUN 禁用则跳到门户检测）
                if r_tun and r_tun.get_sensitive():
                    return r_tun
                if r_portal and r_portal.get_sensitive():
                    return r_portal
                return r_autostart or cur

        # 4. 焦点在 TUN 模式开关 (Row 1)
        if cur == r_tun:
            if direction == 'up':
                return r_modes[0] # 上键是增强模式
            elif direction == 'down':
                if r_portal and r_portal.get_sensitive():
                    return r_portal
                return r_autostart or cur
            elif direction == 'left':
                return sidebar[0] if sidebar else cur # 返回侧边栏面板
            elif direction == 'right':
                return cur # 再右键没有了

        # 5. 焦点在 禁用门户检测开关 (Row 2)
        if cur == r_portal:
            if direction == 'up':
                if r_tun and r_tun.get_sensitive():
                    return r_tun
                return r_modes[0]
            elif direction == 'down':
                return r_autostart or (r_services[0] if r_services else (r_exit if r_exit and r_exit.get_visible() else cur))
            elif direction == 'left':
                return sidebar[0] if sidebar else cur # 返回侧边栏面板
            elif direction == 'right':
                return cur

        # 6. 焦点在 开机自启开关 (Row 3)
        if cur == r_autostart:
            if direction == 'up':
                if r_portal and r_portal.get_sensitive():
                    return r_portal
                if r_tun and r_tun.get_sensitive():
                    return r_tun
                return r_modes[0]
            elif direction == 'down':
                return r_services[0] if r_services else (r_exit if r_exit and r_exit.get_visible() else cur)
            elif direction == 'left':
                return sidebar[0] if sidebar else cur # 返回侧边栏面板
            elif direction == 'right':
                return cur

        # 7. 焦点在 服务控制按钮组 (Row 4)
        if cur in r_services:
            s_idx = r_services.index(cur)
            if direction == 'left':
                if s_idx > 0:
                    return r_services[s_idx - 1]
                return sidebar[0] if sidebar else cur # 最左侧按钮点左返回侧边栏面板
            elif direction == 'right':
                if s_idx < len(r_services) - 1:
                    return r_services[s_idx + 1]
                return cur
            elif direction == 'up':
                return r_autostart or (r_portal if r_portal and r_portal.get_sensitive() else r_modes[0])
            elif direction == 'down':
                if r_exit and r_exit.get_visible():
                    return r_exit
                return cur

        # 8. 焦点在 退出按钮
        if cur == r_exit:
            if direction == 'up':
                return r_services[0] if r_services else (r_autostart or cur)
            elif direction == 'left':
                return sidebar[0] if sidebar else cur # 返回侧边栏面板
            elif direction in ('right', 'down'):
                return cur

        return None

    def _navigate_nodes_view(self, cur, direction):
        """节点管理页 (Nodes) 手柄/键盘严格屏幕几何与层级导航"""
        sidebar = [
            getattr(self, 'btn_nav_panel', None),
            getattr(self, 'btn_nav_nodes', None),
            getattr(self, 'btn_nav_webui', None),
            getattr(self, 'btn_nav_update', None)
        ]
        sidebar = [b for b in sidebar if b and b.get_visible() and b.get_sensitive()]

        # 顶部栏元素：[ 代理组, (代理集合), 直连, 规则, 全局 ]
        top_bar_items = []
        if getattr(self, 'btn_tab_groups', None) and self.btn_tab_groups.get_visible():
            top_bar_items.append(self.btn_tab_groups)
        if getattr(self, 'btn_tab_providers', None) and self.btn_tab_providers.get_visible():
            top_bar_items.append(self.btn_tab_providers)
        for m in ("direct", "rule", "global"):
            btn_m = getattr(self, 'mode_btns', {}).get(m)
            if btn_m and btn_m.get_visible():
                top_bar_items.append(btn_m)

        # 获取左列与右列的所有策略组或代理集合
        is_prov_tab = (getattr(self, '_current_nodes_tab', 'groups') == "providers")
        left_g = []
        right_g = []
        if is_prov_tab:
            if hasattr(self, 'providers_col_left'):
                left_g = [c for c in self.providers_col_left.get_children() if isinstance(c, ProxyProviderCard) and c.get_visible()]
            if hasattr(self, 'providers_col_right'):
                right_g = [c for c in self.providers_col_right.get_children() if isinstance(c, ProxyProviderCard) and c.get_visible()]
        else:
            if hasattr(self, 'groups_col_left'):
                left_g = [c for c in self.groups_col_left.get_children() if isinstance(c, ProxyGroupHeaderCard) and c.get_visible()]
            if hasattr(self, 'groups_col_right'):
                right_g = [c for c in self.groups_col_right.get_children() if isinstance(c, ProxyGroupHeaderCard) and c.get_visible()]

        # 1. 无焦点时，默认对准激活节点，或首个代理组Tab
        if not cur:
            if is_prov_tab:
                if left_g: return left_g[0].btn_header
                return getattr(self, 'btn_tab_providers', top_bar_items[0] if top_bar_items else None)
            for card in getattr(self, '_node_cards', {}).values():
                if card.get_visible() and getattr(card, 'is_active', False):
                    return card
            return top_bar_items[0] if top_bar_items else (sidebar[1] if len(sidebar) > 1 else None)

        # 2. 焦点在侧边栏 (Sidebar)
        if cur in sidebar:
            s_idx = sidebar.index(cur)
            if direction == 'down':
                if s_idx < len(sidebar) - 1:
                    return sidebar[s_idx + 1]
                return cur
            elif direction == 'up':
                if s_idx > 0:
                    return sidebar[s_idx - 1]
                return cur
            elif direction == 'left':
                return cur
            elif direction == 'right':
                if is_prov_tab:
                    if left_g: return left_g[0].btn_header
                    return getattr(self, 'btn_tab_providers', top_bar_items[0] if top_bar_items else cur)
                # 从侧边栏右跳入：优先聚焦当前活跃节点；若无则聚焦当前展开的组或顶部Tab
                for card in getattr(self, '_node_cards', {}).values():
                    if card.get_visible() and getattr(card, 'is_active', False):
                        return card
                if left_g:
                    return left_g[0].btn_header
                return top_bar_items[0] if top_bar_items else cur

        # 3. 焦点在顶部栏 (代理组, 代理集合, 直连, 规则, 全局)
        if cur in top_bar_items:
            tb_idx = top_bar_items.index(cur)
            if direction == 'left':
                if tb_idx > 0:
                    return top_bar_items[tb_idx - 1]
                # 最左侧点左，返回侧边栏节点按钮
                return getattr(self, 'btn_nav_nodes', sidebar[1] if len(sidebar) > 1 else sidebar[0])
            elif direction == 'right':
                if tb_idx < len(top_bar_items) - 1:
                    return top_bar_items[tb_idx + 1]
                return cur # 全局按钮再按右没有了 (停留)
            elif direction == 'up':
                return cur # 顶部停留
            elif direction == 'down':
                if is_prov_tab:
                    if left_g: return left_g[0].btn_header
                    if right_g: return right_g[0].btn_header
                    return cur
                # 顶部栏按下键：左半区跳入左列首个组，右半区跳入右列首个组
                if tb_idx < 2 and left_g:
                    return left_g[0].btn_header
                elif right_g:
                    return right_g[0].btn_header
                elif left_g:
                    return left_g[0].btn_header
                return cur

        # 4. 焦点在策略组或代理集合头部按钮 (btn_header, 测速/健康检查, 更新, 展开收起)
        g_card = getattr(cur, '_group_card', None)
        if g_card and isinstance(g_card, (ProxyGroupHeaderCard, ProxyProviderCard)):
            if isinstance(g_card, ProxyProviderCard):
                h_btns = [getattr(g_card, 'btn_header', None), getattr(g_card, 'btn_hc', None), getattr(g_card, 'btn_up', None), getattr(g_card, 'btn_toggle', None)]
            else:
                h_btns = [getattr(g_card, 'btn_header', None), getattr(g_card, 'btn_speed', None), getattr(g_card, 'btn_toggle', None)]
            h_btns = [b for b in h_btns if b and b.get_visible()]
            if cur in h_btns:
                h_idx = h_btns.index(cur)
                in_left = (g_card in left_g)
                col_list = left_g if in_left else right_g
                other_col_list = right_g if in_left else left_g
                g_idx = col_list.index(g_card) if g_card in col_list else 0

                if direction == 'left':
                    if h_idx > 0:
                        return h_btns[h_idx - 1] # 水平向左轮转微型按钮
                    # 组头点左：如果在左列，返回侧边栏节点；如果在右列，跨列跳到左列对应组的展开按钮
                    if in_left:
                        return getattr(self, 'btn_nav_nodes', sidebar[1] if len(sidebar) > 1 else sidebar[0])
                    else:
                        if g_idx < len(other_col_list):
                            return getattr(other_col_list[g_idx], 'btn_toggle', other_col_list[g_idx].btn_header)
                        return other_col_list[-1].btn_header if other_col_list else cur

                elif direction == 'right':
                    if h_idx < len(h_btns) - 1:
                        return h_btns[h_idx + 1] # 水平向右轮转微型按钮
                    # 最右侧展开收起按钮点右：如果在左列，跨列跳到右列对应组的组头；如果在右列，再右键没有了
                    if in_left and other_col_list:
                        if g_idx < len(other_col_list):
                            return other_col_list[g_idx].btn_header
                        return other_col_list[-1].btn_header
                    return cur

                elif direction == 'up':
                    if g_idx == 0:
                        # 顶端首个策略组/集合点上，进入顶部栏！
                        if is_prov_tab:
                            return getattr(self, 'btn_tab_providers', None) or (top_bar_items[0] if top_bar_items else cur)
                        if in_left:
                            return top_bar_items[0] if top_bar_items else cur # 代理组
                        else:
                            # 右列顶端点上，对应出站模式 (规则/直连)
                            return getattr(self, 'mode_btns', {}).get('rule') or (top_bar_items[-1] if top_bar_items else cur)
                    # 否则跳到本列上一个组/集合
                    prev_g = col_list[g_idx - 1]
                    if prev_g.is_expanded and getattr(prev_g, '_node_cards_list', None):
                        # 上一个组若展开，跳到其最后一行第 0 列节点
                        last_row = getattr(prev_g, '_max_row', 0)
                        return prev_g._node_grid_map.get((last_row, 0), prev_g._node_cards_list[-1])
                    return prev_g.btn_header

                elif direction == 'down':
                    # 如果当前策略组/集合已展开，下键进入其第 0 排节点！
                    if g_card.is_expanded and getattr(g_card, '_node_cards_list', None):
                        # 优先聚焦该组已选中的活跃节点
                        for c in g_card._node_cards_list:
                            if getattr(c, 'is_active', False):
                                return c
                        return g_card._node_grid_map.get((0, 0), g_card._node_cards_list[0])
                    # 若未展开，跳到本列下一个组/集合
                    if g_idx < len(col_list) - 1:
                        return col_list[g_idx + 1].btn_header
                    return cur

        # 5. 焦点在节点卡片 (ProxyNodeCard)
        if isinstance(cur, ProxyNodeCard):
            g_card = getattr(cur, '_group_card', None)
            row = getattr(cur, '_row', 0)
            col = getattr(cur, '_col', 0)
            grid_map = getattr(g_card, '_node_grid_map', {})
            max_row = getattr(g_card, '_max_row', row)
            max_col_in_row = max([c for (r, c) in grid_map.keys() if r == row], default=col)
            
            in_left = (g_card in left_g) if g_card else True
            col_list = left_g if in_left else right_g
            g_idx = col_list.index(g_card) if (g_card and g_card in col_list) else 0

            if direction == 'up':
                if row > 0:
                    target_card = grid_map.get((row - 1, col))
                    if not target_card:
                        candidates = [(c_col, c_w) for (r, c_col), c_w in grid_map.items() if r == row - 1]
                        if candidates:
                            candidates.sort(key=lambda x: abs(x[0] - col))
                            target_card = candidates[0][1]
                    if target_card:
                        return target_card
                # 节点如果是最上面一行 (row == 0)，再点上就是节点组！
                if g_card and hasattr(g_card, 'btn_header'):
                    return g_card.btn_header
                return cur

            elif direction == 'down':
                if row < max_row:
                    target_card = grid_map.get((row + 1, col))
                    if not target_card:
                        candidates = [(c_col, c_w) for (r, c_col), c_w in grid_map.items() if r == row + 1]
                        if candidates:
                            candidates.sort(key=lambda x: abs(x[0] - col))
                            target_card = candidates[0][1]
                    if target_card:
                        return target_card
                # 如果是最后一行，向下跳到本列下一个组的组头
                if g_idx < len(col_list) - 1:
                    return col_list[g_idx + 1].btn_header
                return cur

            elif direction == 'left':
                if col > 0:
                    target_card = grid_map.get((row, col - 1))
                    if target_card:
                        return target_card
                # 最左列卡片点左：如果位于左列，返回侧边栏节点；若位于右列，跨列跳到左列对应组
                if in_left:
                    return getattr(self, 'btn_nav_nodes', sidebar[1] if len(sidebar) > 1 else sidebar[0])
                else:
                    if g_idx < len(left_g):
                        return left_g[g_idx].btn_header
                    return left_g[-1].btn_header if left_g else cur

            elif direction == 'right':
                if col < max_col_in_row:
                    target_card = grid_map.get((row, col + 1))
                    if target_card:
                        return target_card
                # 最右列点右：如果位于左列且右列有对应组，跨列跳到右列对应组组头
                if in_left and right_g:
                    if g_idx < len(right_g):
                        return right_g[g_idx].btn_header
                    return right_g[-1].btn_header
                # 右列最右侧再点右：停留（再右键就没有了）
                return cur

        return None

    def _navigate_geometric_fallback(self, cur, direction):
        all_w = self.find_focusable_widgets()
        if not all_w:
            return None
        if not cur or cur not in all_w:
            return all_w[0]

        c_alloc = cur.get_allocation()
        c_pt = cur.translate_coordinates(self, c_alloc.width / 2, c_alloc.height / 2)
        if not c_pt:
            return cur
        cx, cy = c_pt

        best = None
        best_score = float('inf')
        for w in all_w:
            if w is cur:
                continue
            w_alloc = w.get_allocation()
            w_pt = w.translate_coordinates(self, w_alloc.width / 2, w_alloc.height / 2)
            if not w_pt:
                continue
            wx, wy = w_pt
            dx = wx - cx
            dy = wy - cy

            if direction == 'right' and dx > 15:
                score = dx + 2.5 * abs(dy)
            elif direction == 'left' and dx < -15:
                score = (-dx) + 2.5 * abs(dy)
            elif direction == 'down' and dy > 15:
                score = dy + 2.5 * abs(dx)
            elif direction == 'up' and dy < -15:
                score = (-dy) + 2.5 * abs(dx)
            else:
                continue

            if score < best_score:
                best_score = score
                best = w

        if best:
            best.grab_focus()
            self._ensure_widget_visible(best)
            return best
        return cur

    def navigate_focus(self, direction):
        """手柄与键盘严格 2D 空间几何与层级焦点导航 (支持按住连续重力加速度滚动)"""
        cur = self.get_focus()
        import time
        now = time.time()
        last_t = getattr(self, '_last_nav_time', 0.0)
        last_d = getattr(self, '_last_nav_dir', None)

        # 连续长按同方向检测 (重力加速度平滑递增)
        is_held = (direction == last_d and (now - last_t) < 0.28)
        if is_held:
            hold_count = getattr(self, '_nav_hold_count', 0) + 1
            hold_start = getattr(self, '_nav_hold_start', now)
        else:
            hold_count = 0
            hold_start = now
        self._nav_hold_count = hold_count
        self._nav_hold_start = hold_start
        held_duration = now - hold_start

        # 动态防抖节流间隔：从初期的 140ms 随长按次数与时长平滑降至最低 25ms (毫秒级急速连点)
        min_interval = max(0.025, 0.14 - min(0.115, hold_count * 0.012))
        if direction == last_d and (now - last_t) < min_interval:
            return cur

        self._last_nav_time = now
        self._last_nav_dir = direction

        current_view = self.view_stack.get_visible_child_name() if hasattr(self, 'view_stack') else 'panel'
        target = None
        if current_view == 'panel':
            target = self._navigate_panel_view(cur, direction)
        elif current_view == 'nodes':
            target = self._navigate_nodes_view(cur, direction)
            # 重力加速度推移：在节点页按住下键超过 0.30 秒时，根据时长产生指数级加速度推移当前视口
            if direction == 'down' and held_duration > 0.30:
                is_prov = (getattr(self, '_current_nodes_tab', 'groups') == 'providers')
                scrolled = self.scrolled_prov if is_prov else getattr(self, 'scrolled_groups', None)
                if scrolled:
                    adj = scrolled.get_vadjustment()
                    if adj:
                        accel = min(12.0, 1.0 + (held_duration - 0.30) * 3.5)
                        step = 25.0 * accel
                        new_val = min(adj.get_upper() - adj.get_page_size(), adj.get_value() + step)
                        adj.set_value(new_val)

        if target is not None:
            if target is not cur and target.get_can_focus() and target.get_sensitive():
                target.grab_focus()
                self._ensure_widget_visible(target)
            return target

        fallback_target = self._navigate_geometric_fallback(cur, direction)
        if fallback_target:
            return fallback_target

        # 即使无法进一步移动焦点 (如到达列表最底部)，仍保持视口持续加速滚动
        if current_view == 'nodes' and direction == 'down' and held_duration > 0.30:
            is_prov = (getattr(self, '_current_nodes_tab', 'groups') == 'providers')
            scrolled = self.scrolled_prov if is_prov else getattr(self, 'scrolled_groups', None)
            if scrolled:
                adj = scrolled.get_vadjustment()
                if adj:
                    accel = min(12.0, 1.0 + (held_duration - 0.30) * 3.5)
                    step = 25.0 * accel
                    new_val = min(adj.get_upper() - adj.get_page_size(), adj.get_value() + step)
                    adj.set_value(new_val)
        return cur

    def trigger_confirm(self):
        """A 键 / Enter / 空格确认逻辑：切换拨杆开关或点击按钮"""
        focused = self.get_focus()
        if not focused:
            all_w = self.find_focusable_widgets()
            if all_w:
                all_w[0].grab_focus()
                self._ensure_widget_visible(all_w[0])
            return False
        if isinstance(focused, Gtk.Switch):
            if focused.get_sensitive():
                focused.set_active(not focused.get_active())
                return True
        elif hasattr(focused, 'clicked'):
            focused.clicked()
            return True
        elif hasattr(focused, 'activate'):
            focused.activate()
            return True
        return False

    def trigger_back(self):
        """B 键 / Esc / 退格返回逻辑：从节点页返回面板，在面板页退出应用"""
        current = self.view_stack.get_visible_child_name() if hasattr(self, 'view_stack') else 'panel'
        if current == 'nodes':
            self._on_nav_panel(None)
            if hasattr(self, 'btn_nav_panel'):
                self.btn_nav_panel.grab_focus()
            return "back_to_panel"
        else:
            self._on_quit_app()
            return "exit_app"

    def trigger_speed_test(self):
        """Y 键快捷测速：对当前焦点/鼠标悬停的单个节点或策略组触发测速"""
        target = self.get_focus()
        
        # 1. 若无焦点或焦点不在节点/组上，优先检查鼠标当前悬停的节点卡片
        if not target or not (isinstance(target, ProxyNodeCard) or hasattr(target, 'on_speed_test') or hasattr(target, '_group_card')):
            hovered = getattr(ProxyNodeCard, '_current_hovered_card', None)
            if hovered and hovered.get_visible():
                target = hovered

        # 2. 若仍无目标，检查当前展开策略组中的活跃节点卡片
        if not target or not (isinstance(target, ProxyNodeCard) or hasattr(target, 'on_speed_test') or hasattr(target, '_group_card')):
            for card in self._node_cards.values():
                if card.get_visible() and getattr(card, 'is_active', False):
                    target = card
                    break

        # 3. 若仍无目标，对首个可见的策略组触发整组测速
        if not target or not (isinstance(target, ProxyNodeCard) or hasattr(target, 'on_speed_test') or hasattr(target, '_group_card')):
            for g_card in self._group_cards.values():
                if g_card.get_visible():
                    target = g_card
                    break

        if not target:
            return False

        if isinstance(target, ProxyNodeCard) and getattr(target, 'on_delay_click', None):
            target.on_delay_click(target)
            return True
        gc = getattr(target, '_group_card', None)
        if gc and getattr(gc, 'on_speed_test', None):
            gc.on_speed_test(gc)
            return True
        if hasattr(target, 'on_speed_test') and callable(target.on_speed_test):
            target.on_speed_test(target)
            return True
        return False

    def _on_gm_key_press(self, widget, event):
        keyval = event.keyval
        focused = self.get_focus()
        is_entry = isinstance(focused, Gtk.Entry)
        
        # 1. 上下左右 2D 空间导航
        if keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up):
            self.navigate_focus('up')
            return True
        elif keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            self.navigate_focus('down')
            return True
        elif keyval in (Gdk.KEY_Left, Gdk.KEY_KP_Left):
            self.navigate_focus('left')
            return True
        elif keyval in (Gdk.KEY_Right, Gdk.KEY_KP_Right):
            self.navigate_focus('right')
            return True
            
        # 2. A 键 / Enter / 空格确认
        if not is_entry and keyval in (Gdk.KEY_A, Gdk.KEY_a):
            self.trigger_confirm()
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self.trigger_confirm()
            return True

        # 3. Y 键快捷测速 (在节点卡片或分组头部按 Y 触发测速)
        if not is_entry and keyval in (Gdk.KEY_Y, Gdk.KEY_y):
            if self.trigger_speed_test():
                return True

        # 4. B 键 / Esc / 退格返回或退出
        if not is_entry and keyval in (Gdk.KEY_B, Gdk.KEY_b):
            self.trigger_back()
            return True
        if keyval in (Gdk.KEY_Escape, Gdk.KEY_BackSpace):
            self.trigger_back()
            return True

        # 4. 标签页切换 (1/2, Tab, PageUp/Down, [ / ])
        if keyval in (Gdk.KEY_1, Gdk.KEY_bracketleft, Gdk.KEY_Page_Up):
            self._on_nav_panel(None)
            return True
        elif keyval in (Gdk.KEY_2, Gdk.KEY_bracketright, Gdk.KEY_Page_Down):
            self._on_nav_nodes(None)
            return True
        elif keyval == Gdk.KEY_Tab:
            current = self.view_stack.get_visible_child_name() if hasattr(self, 'view_stack') else "panel"
            if current == "panel":
                self._on_nav_nodes(None)
            else:
                self._on_nav_panel(None)
            return True

        # 5. 全屏切换 F11
        if keyval == Gdk.KEY_F11:
            win = self.get_window()
            if win and (win.get_state() & Gdk.WindowState.FULLSCREEN):
                self.unfullscreen()
            else:
                self.fullscreen()
            return True

        return False

    def _gm_make_card(self, title):
        """创建一个 Steam 风格的卡片容器"""
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.get_style_context().add_class("gm-card")
        card.set_margin_bottom(12)

        if title:
            lbl = Gtk.Label(label=title, xalign=0, use_markup=True)
            lbl.get_style_context().add_class("gm-card-title")
            card.pack_start(lbl, False, False, 0)

        return card

    def _gm_make_row(self, label_text, widget, desc_text=None):
        """创建一行设置项：左边标签(+描述) 右边控件"""
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.get_style_context().add_class("gm-row")

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        lbl = Gtk.Label(label=label_text, xalign=0, use_markup=True)
        lbl.get_style_context().add_class("gm-row-label")
        left.pack_start(lbl, False, False, 0)
        if desc_text:
            desc = Gtk.Label(label=desc_text, xalign=0)
            desc.get_style_context().add_class("gm-row-desc")
            left.pack_start(desc, False, False, 0)

        row.pack_start(left, True, True, 0)
        widget.set_valign(Gtk.Align.CENTER)
        row.pack_end(widget, False, False, 0)

        return row

    def _gm_make_two_line_btn(self, zh, en, css_class, callback, icon_name=None, icon_size=24):
        """游戏模式双行左对齐图文按钮"""
        btn = Gtk.Button()
        for c in css_class.split():
            btn.get_style_context().add_class(c)
        btn.set_can_focus(True)
        btn.set_valign(Gtk.Align.CENTER)
        
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        
        if icon_name:
            img = make_boxed_btn_image(icon_name, icon_size)
            box.pack_start(img, False, False, 0)
            
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        vbox.set_valign(Gtk.Align.CENTER)
        
        lbl_zh = Gtk.Label(label=zh)
        lbl_zh.get_style_context().add_class("gm-btn-lbl-zh")
        lbl_zh.set_xalign(0.0)
        
        lbl_en = Gtk.Label(label=en)
        lbl_en.get_style_context().add_class("gm-btn-lbl-en")
        lbl_en.set_xalign(0.0)
        
        vbox.pack_start(lbl_zh, False, False, 0)
        vbox.pack_start(lbl_en, False, False, 0)
        
        box.pack_start(vbox, False, False, 0)
        btn.add(box)
        btn._lbl_zh = lbl_zh
        btn._lbl_en = lbl_en
        
        if callback:
            btn.connect("clicked", callback)
        return btn

    def _gm_make_btn(self, label, css_class, callback, icon_name=None):
        """游戏模式按钮"""
        btn = Gtk.Button()
        for c in css_class.split():
            btn.get_style_context().add_class(c)
        btn.set_can_focus(True)
        btn.set_valign(Gtk.Align.CENTER)
        
        hbox = Gtk.Box(spacing=6)
        hbox.set_halign(Gtk.Align.CENTER)
        
        if icon_name:
            icon = make_boxed_btn_image(icon_name, 22 if "gm-btn-exit" in css_class else 20)
            hbox.pack_start(icon, False, False, 0)
            
        lbl = Gtk.Label(label=label, use_markup=True)
        lbl.set_justify(Gtk.Justification.CENTER)
        hbox.pack_start(lbl, False, False, 0)
        
        btn.add(hbox)
        btn._lbl = lbl
        btn.connect("clicked", callback)
        return btn

    def _gm_build_service_page(self):
        """页面 0：服务控制"""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(32)
        page.set_margin_end(32)
        page.set_margin_top(20)

        # 卡片 1：服务启停
        card1 = self._gm_make_card(_T("服务控制"))

        btn_row = Gtk.Box(spacing=8)
        btn_row.set_homogeneous(True)
        btn_row.pack_start(self._gm_make_btn(_T("▶ 启动"), "gm-btn-primary", self._on_start_engine), True, True, 0)
        btn_row.pack_start(self._gm_make_btn(_T("🔄 重启"), "gm-btn", self._on_restart_engine), True, True, 0)
        btn_row.pack_start(self._gm_make_btn(_T("⏹ 停止"), "gm-btn-danger", self._on_stop_engine), True, True, 0)
        card1.pack_start(btn_row, False, False, 0)

        page.pack_start(card1, False, False, 0)

        # 卡片 2：开关设置
        card2 = self._gm_make_card(_T("快捷开关"))

        # 模式切换
        is_native = self.settings.get("RunMode") == "native"
        self.gm_mode_switch = Gtk.Switch()
        self.gm_mode_switch.set_active(is_native)
        self.gm_mode_switch.connect("notify::active", self._gm_on_mode_switch)
        card2.pack_start(self._gm_make_row(
            _T("原生模式"),
            self.gm_mode_switch,
            _T("关闭 = 增强模式, 开启 = 原生模式")
        ), False, False, 0)

        card2.pack_start(Gtk.Separator(), False, False, 4)

        # TUN 开关
        is_tun = self.settings.get("TunMode", False)
        self.gm_tun_switch = Gtk.Switch()
        self.gm_tun_switch.set_active(is_tun)
        self.gm_tun_switch.connect("notify::active", self._gm_on_tun_switch)
        card2.pack_start(self._gm_make_row(
            _T("TUN 模式"),
            self.gm_tun_switch,
            _T("全局透明代理 (即时生效)")
        ), False, False, 0)

        card2.pack_start(Gtk.Separator(), False, False, 4)

        # 开机自启
        self.gm_autostart_switch = Gtk.Switch()
        if self._is_autostart_enabled():
            self.gm_autostart_switch.set_active(True)
        self.gm_autostart_switch.set_valign(Gtk.Align.CENTER)
        self.gm_autostart_switch.get_style_context().add_class("gm-tun-switch")
        self.gm_autostart_switch.connect("notify::active", self._on_autostart_switch_toggled)
        card2.pack_start(self._gm_make_row(
            _T("开机自启"),
            self.gm_autostart_switch,
            _T("系统启动时在后台运行")
        ), False, False, 0)

        page.pack_start(card2, False, False, 0)

        return page

    def _gm_on_mode_switch(self, switch, pspec):
        """游戏模式下的模式切换回调"""
        is_native = switch.get_active()
        self._set_run_mode("native" if is_native else "enhanced")

    def _gm_on_tun_switch(self, switch, pspec):
        """游戏模式下的 TUN 开关回调"""
        self._on_tun_switch_toggled(switch, pspec)

    def _gm_build_subscription_page(self):
        """页面 1：订阅管理"""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(32)
        page.set_margin_end(32)
        page.set_margin_top(20)

        # 自定义订阅
        card1 = self._gm_make_card(_T("自定义订阅地址"))

        urls = self._read_enhanced_urls_from_config()
        labels = ["主要地址 (1.Main Url)", "备用地址 (2.Back Url)", "额外地址 (3.Extra Url)"]
        self._gm_url_entries = []

        for i in range(3):
            entry = Gtk.Entry()
            entry.set_placeholder_text("请输入订阅地址")
            if i < len(urls) and urls[i]:
                entry.set_text(urls[i])
            entry.set_hexpand(True)
            self._gm_url_entries.append(entry)

            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            lbl = Gtk.Label(label=labels[i], xalign=0)
            lbl.get_style_context().add_class("gm-row-label")
            row.pack_start(lbl, False, False, 0)
            row.pack_start(entry, False, False, 0)
            card1.pack_start(row, False, False, 4)

        self.gm_btn_save = self._gm_make_btn(_T("保存地址"), "gm-btn-primary", self._gm_on_save_enhanced_urls)
        card1.pack_start(self.gm_btn_save, False, False, 4)

        page.pack_start(card1, False, False, 0)

        # 原生订阅
        card2 = self._gm_make_card(_T("原生订阅地址"))

        self.gm_native_entry = Gtk.Entry()
        self.gm_native_entry.set_placeholder_text(_T("请输入订阅地址"))
        self.gm_native_entry.set_text(self.settings.get("NativeUrl", ""))
        self.gm_native_entry.set_hexpand(True)

        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl = Gtk.Label(label="订阅地址", xalign=0)
        lbl.get_style_context().add_class("gm-row-label")
        row.pack_start(lbl, False, False, 0)
        row.pack_start(self.gm_native_entry, False, False, 0)
        card2.pack_start(row, False, False, 4)

        self.gm_btn_pull_native = self._gm_make_btn(_T("拉取原生配置"), "gm-btn-primary", self._gm_on_pull_native)
        card2.pack_start(self.gm_btn_pull_native, False, False, 4)

        page.pack_start(card2, False, False, 0)

        return page

    def _gm_on_save_enhanced_urls(self, btn):
        """游戏模式保存自定义订阅地址"""
        urls = [e.get_text().strip() for e in self._gm_url_entries]
        self._save_enhanced_urls_common(urls)

    def _gm_on_pull_native(self, btn):
        """游戏模式拉取原生配置"""
        self._on_pull_native(btn)

    def _gm_build_network_page(self):
        """页面 2：网络设置"""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(32)
        page.set_margin_end(32)
        page.set_margin_top(20)

        # 门户检测
        card1 = self._gm_make_card(_T("网络门户检测"))

        self.gm_portal_switch = Gtk.Switch()
        if self._is_portal_disabled():
            self.gm_portal_switch.set_active(True)
        self.gm_portal_switch.set_valign(Gtk.Align.CENTER)
        self.gm_portal_switch.get_style_context().add_class("gm-tun-switch")
        nm_ready = self._is_nm_ready()
        self.gm_portal_switch.set_sensitive(nm_ready)
        self.gm_portal_switch.connect("notify::active", self._on_portal_switch_toggled)
        card1.pack_start(self._gm_make_row(
            _T("禁用门户检测"),
            self.gm_portal_switch,
            _T("避免 SteamOS 在代理启动后显示 WiFi 叹号")
        ), False, False, 0)

        page.pack_start(card1, False, False, 0)

        # 控制面板
        card2 = self._gm_make_card(_T("代理控制面板 (Dashboard)"))

        desc2 = Gtk.Label(label=_T("在浏览器中打开 Zashboard Web 面板，查看流量和节点状态"), xalign=0, wrap=True, use_markup=True)
        desc2.get_style_context().add_class("gm-row-desc")
        card2.pack_start(desc2, False, False, 0)

        btn_panel = self._gm_make_btn(_T("打开面板"), "gm-btn-primary", self._on_open_panel)
        card2.pack_start(btn_panel, False, False, 0)

        page.pack_start(card2, False, False, 0)

        return page

    def _gm_build_advanced_page(self):
        """页面 3：高级配置"""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(32)
        page.set_margin_end(32)
        page.set_margin_top(20)

        card1 = self._gm_make_card(_T("高级增强控制"))

        desc = Gtk.Label(label="Editing via mouse and keyboard in Desktop Mode is recommended", xalign=0, wrap=True)
        desc.get_style_context().add_class("gm-row-desc")
        card1.pack_start(desc, False, False, 0)

        btn_row = Gtk.Box(spacing=8)
        btn_row.set_homogeneous(True)
        btn_row.pack_start(self._gm_make_btn(_T("编辑 Hosts"), "gm-btn", self._on_edit_hosts), True, True, 0)
        btn_row.pack_start(self._gm_make_btn(_T("编辑 DNS"), "gm-btn", self._on_edit_dns), True, True, 0)
        card1.pack_start(btn_row, False, False, 0)

        card1.pack_start(Gtk.Separator(), False, False, 8)

        btn_restore = self._gm_make_btn(_T("还原 config"), "gm-btn-danger", self._on_restore_config)
        card1.pack_start(btn_restore, False, False, 0)

        page.pack_start(card1, False, False, 0)


        return page

    def _gm_build_about_page(self):
        """页面 4：关于"""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(32)
        page.set_margin_end(32)
        page.set_margin_top(20)

        card = self._gm_make_card(_T("关于 Dekisugi"))

        info_lines = [
            ("项目", "Dekisugi - SteamOS 代理管理器"),
            ("架构", "零依赖单文件，Python3 + GTK3 原生"),
            ("特性", "桌面模式全功能面板 + 游戏模式原生控制台"),
            ("引擎", "Mihomo (Clash Meta) 内核"),
        ]

        for label, value in info_lines:
            row = Gtk.Box(spacing=12)
            row.set_margin_bottom(6)
            lbl = Gtk.Label(label=label, xalign=0)
            lbl.get_style_context().add_class("gm-row-label")
            lbl.set_size_request(60, -1)
            val = Gtk.Label(label=value, xalign=0, wrap=True)
            val.get_style_context().add_class("gm-row-desc")
            row.pack_start(lbl, False, False, 0)
            row.pack_start(val, True, True, 0)
            card.pack_start(row, False, False, 0)

        card.pack_start(Gtk.Separator(), False, False, 8)

        # 退出按钮
        exit_btn = self._gm_make_btn(_T("❌ 退出面板 (返回游戏)"), "gm-btn-danger", lambda w: self._on_quit_app())
        card.pack_start(exit_btn, False, False, 4)

        page.pack_start(card, False, False, 0)

        return page

    # ---- 工具方法 ----

    def _make_frame(self, markup_text):
        f = Gtk.Frame()
        lbl = Gtk.Label(label=f" {markup_text}", use_markup=True)
        lbl.set_margin_start(2)
        f.set_label_widget(lbl)
        return f
        
    def _make_btn(self, label, css_class, callback, icon_name=None):
        btn = Gtk.Button()
        btn.get_style_context().add_class(css_class)
        btn.set_size_request(-1, 24)
        btn.set_valign(Gtk.Align.CENTER)
        
        hbox = Gtk.Box(spacing=3)
        hbox.set_halign(Gtk.Align.CENTER)
        
        if icon_name:
            icon = make_boxed_btn_image(icon_name, 20, _boxed_btn_icon_color(css_class))
            hbox.pack_start(icon, False, False, 0)
            
        lbl = Gtk.Label(label=label, use_markup=True)
        lbl.set_justify(Gtk.Justification.CENTER)
        hbox.pack_start(lbl, False, False, 0)
        
        btn.add(hbox)
        btn.connect("clicked", callback)
        return btn

    def _make_dot_btn(self, text, dot_color, callback):
        """创建带状态圆点的按钮 (模拟 CrispyButton.ShowIcon)"""
        btn = Gtk.Button()
        btn.get_style_context().add_class("btn-outline-dark")
        btn.set_size_request(-1, 24)
        btn.set_valign(Gtk.Align.CENTER)
        
        hbox = Gtk.Box(spacing=3)
        hbox.set_halign(Gtk.Align.CENTER)

        # 用 DrawingArea 画圆点
        dot = Gtk.DrawingArea()
        dot.set_size_request(10, 10)
        dot.set_valign(Gtk.Align.CENTER)
        color = Gdk.RGBA()
        color.parse(dot_color)
        dot.connect("draw", lambda w, cr: (
            cr.set_source_rgba(color.red, color.green, color.blue, 1.0),
            cr.arc(5, 5, 5, 0, 3.14159 * 2),
            cr.fill()
        ))
        hbox.pack_start(dot, False, False, 0)
        
        lbl = Gtk.Label(label=text, use_markup=True)
        lbl.set_justify(Gtk.Justification.CENTER)
        lbl.set_valign(Gtk.Align.CENTER)
        hbox.pack_start(lbl, False, False, 0)

        btn.add(hbox)
        btn.connect("clicked", callback)
        return btn

    def _toast(self, msg, allow_system_notify=True):
        """显示应用内沉浸式底部气泡 (Toast)"""
        if getattr(self, "_toast_tid", None):
            try:
                GLib.source_remove(self._toast_tid)
            except Exception:
                pass
            self._toast_tid = None
        self.toast_label.set_text(msg)
        self.toast_revealer.set_reveal_child(True)
        self._toast_tid = GLib.timeout_add(2500, self._hide_toast)

    def _hide_toast(self):
        self._toast_tid = None
        self.toast_revealer.set_reveal_child(False)
        return False


    def _update_mode_labels(self):
        is_native = self.settings.get("RunMode") == "native"

        # 更新分段按钮高亮状态
        if hasattr(self, 'btn_mode_enh') and hasattr(self, 'btn_mode_nat'):
            enh_ctx = self.btn_mode_enh.get_style_context()
            nat_ctx = self.btn_mode_nat.get_style_context()
            if is_native:
                enh_ctx.remove_class("segmented-btn-active")
                enh_ctx.add_class("segmented-btn-inactive")
                nat_ctx.remove_class("segmented-btn-inactive")
                nat_ctx.add_class("segmented-btn-active")
            else:
                enh_ctx.remove_class("segmented-btn-inactive")
                enh_ctx.add_class("segmented-btn-active")
                nat_ctx.remove_class("segmented-btn-active")
                nat_ctx.add_class("segmented-btn-inactive")

        # 更新 GameMode 分段按钮高亮状态
        if hasattr(self, 'gm_btn_mode_enh') and hasattr(self, 'gm_btn_mode_nat'):
            gm_enh_ctx = self.gm_btn_mode_enh.get_style_context()
            gm_nat_ctx = self.gm_btn_mode_nat.get_style_context()
            if is_native:
                gm_enh_ctx.remove_class("segmented-btn-active")
                gm_enh_ctx.add_class("segmented-btn-inactive")
                gm_nat_ctx.remove_class("segmented-btn-inactive")
                gm_nat_ctx.add_class("segmented-btn-active")
            else:
                gm_enh_ctx.remove_class("segmented-btn-inactive")
                gm_enh_ctx.add_class("segmented-btn-active")
                gm_nat_ctx.remove_class("segmented-btn-active")
                gm_nat_ctx.add_class("segmented-btn-inactive")

        # 更新 GameMode 设置页 Switch
        if hasattr(self, 'gm_mode_switch') and self.gm_mode_switch:
            if self.gm_mode_switch.get_active() != is_native:
                try:
                    self.gm_mode_switch.handler_block_by_func(self._gm_on_mode_switch)
                    self.gm_mode_switch.set_active(is_native)
                    self.gm_mode_switch.handler_unblock_by_func(self._gm_on_mode_switch)
                except Exception:
                    self.gm_mode_switch.set_active(is_native)

        # 两种模式均保持可编辑与清晰可读（切换至原生模式不再置灰屏蔽左侧面板）
        if hasattr(self, 'enhanced_box') and hasattr(self, 'native_box'):
            self.enhanced_box.set_sensitive(True)
            self.enhanced_box.set_opacity(1.0)
            self.native_box.set_sensitive(True)
            self.native_box.set_opacity(1.0)

    def _set_engine_button_state(self, status):
        if hasattr(self, 'btn_toggle_engine') and self.btn_toggle_engine:
            if getattr(self, '_toggle_engine_handler_id', None) is not None:
                try:
                    self.btn_toggle_engine.disconnect(self._toggle_engine_handler_id)
                except Exception:
                    pass
                self._toggle_engine_handler_id = None

            ctx = self.btn_toggle_engine.get_style_context()

            if status == "running":
                ctx.remove_class("btn-success")
                ctx.remove_class("btn-warning")
                ctx.add_class("btn-danger")
                set_boxed_btn_image(self.btn_toggle_img, "media-playback-stop-symbolic", 20)
                self.btn_toggle_lbl_zh.set_text("停止")
                self.btn_toggle_lbl_en.set_text("Stop")
                self.btn_toggle_engine.set_sensitive(True)
                self._toggle_engine_handler_id = self.btn_toggle_engine.connect("clicked", lambda _: self._on_stop_engine(None))
                # Show restart button when running and enable it
                if hasattr(self, 'btn_restart') and self.btn_restart:
                    self.btn_restart.set_no_show_all(False)
                    self.btn_restart.show_all()
                    self.btn_restart.set_sensitive(True)
                if hasattr(self, 'row_ctrl') and self.row_ctrl:
                    self.row_ctrl.set_homogeneous(True)
            elif status == "processing":
                self.btn_toggle_engine.set_sensitive(False)
                if hasattr(self, 'btn_restart') and self.btn_restart:
                    self.btn_restart.set_sensitive(False)
            else:  # stopped
                ctx.remove_class("btn-danger")
                ctx.remove_class("btn-warning")
                ctx.add_class("btn-success")
                set_boxed_btn_image(self.btn_toggle_img, "media-playback-start-symbolic", 20)
                self.btn_toggle_lbl_zh.set_text("启动")
                self.btn_toggle_lbl_en.set_text("Start")
                self.btn_toggle_engine.set_sensitive(True)
                self._toggle_engine_handler_id = self.btn_toggle_engine.connect("clicked", lambda _: self._on_start_engine(None))
                # Hide restart button when stopped — only Start is shown
                if hasattr(self, 'btn_restart') and self.btn_restart:
                    self.btn_restart.set_no_show_all(True)
                    self.btn_restart.hide()
                    self.btn_restart.set_sensitive(False)
                if hasattr(self, 'row_ctrl') and self.row_ctrl:
                    self.row_ctrl.set_homogeneous(False)

        # 同步 GameMode 服务控制按钮状态 (与桌面端状态机一致，兼顾手柄焦点切换)
        if hasattr(self, 'gm_btn_start') and self.gm_btn_start:
            cur_focus = self.get_focus()
            btn_restart = getattr(self, 'gm_btn_restart', None)
            btn_stop = getattr(self, 'gm_btn_stop', None)
            srv_box = getattr(self, 'gm_srv_box', None)

            if status == "running":
                self.gm_btn_start.set_no_show_all(True)
                self.gm_btn_start.hide()
                self.gm_btn_start.set_sensitive(False)
                for b in (btn_restart, btn_stop):
                    if b:
                        b.set_no_show_all(False)
                        b.show_all()
                        b.set_sensitive(True)
                if srv_box:
                    srv_box.set_homogeneous(True)
                if cur_focus == self.gm_btn_start and btn_restart:
                    btn_restart.grab_focus()
            elif status == "processing":
                self.gm_btn_start.set_sensitive(False)
                if btn_restart:
                    btn_restart.set_sensitive(False)
                if btn_stop:
                    btn_stop.set_sensitive(False)
            else:  # stopped
                self.gm_btn_start.set_no_show_all(False)
                self.gm_btn_start.show_all()
                self.gm_btn_start.set_sensitive(True)
                for b in (btn_restart, btn_stop):
                    if b:
                        b.set_no_show_all(True)
                        b.hide()
                        b.set_sensitive(False)
                if srv_box:
                    srv_box.set_homogeneous(False)
                if cur_focus in (btn_restart, btn_stop):
                    self.gm_btn_start.grab_focus()

    # ---- 交互回调 ----
    def _on_open_panel(self, btn):
        url = get_active_webui_url(self.base_dir)
        subprocess.Popen(["xdg-open", url], env=_clean_subprocess_env())

    def _on_check_update(self, btn):
        UpdateService.check_for_updates(self)

    def _refresh_gamemode_entry_ui(self, in_gamemode=None):
        """根据当前是否已加入 Steam/GameMode，动态显隐桌面端“加入游戏模式”导航按钮。"""
        if getattr(self, "is_game_mode", False):
            return False
        if in_gamemode is None:
            in_gamemode = self._is_in_gamemode()
        has_steam = bool(_get_steam_userdata_config_dirs())
        should_show = (not in_gamemode) and has_steam

        btn = getattr(self, "btn_nav_gamemode", None)
        if btn:
            if should_show:
                btn.set_no_show_all(False)
                btn.show_all()
            else:
                btn.hide()
                btn.set_no_show_all(True)

        return False

    def _register_in_steam_sync(self, show_toast_on_done=True):
        """将 Dekisugi (Name=Dekisugi) 注册进 Steam 非游戏应用并生成 4 件套封面，返回是否成功。"""
        if getattr(self, "_gamemode_add_busy", False):
            return False
        self._gamemode_add_busy = True
        try:
            self._ensure_desktop_shortcut()
            script_path = os.path.abspath(__file__)
            icon_256 = _ensure_cached_icon_256(self.base_dir)
            desktop_file = os.path.expanduser("~/.local/share/applications/Dekisugi.desktop")

            registered = []
            if _is_steam_client_running():
                clean_env = _clean_subprocess_env()
                launched = False
                if os.path.exists(desktop_file):
                    try:
                        subprocess.Popen(["steamos-add-to-steam", desktop_file], env=clean_env)
                        launched = True
                    except FileNotFoundError:
                        try:
                            encoded = urllib.parse.quote(desktop_file, safe="")
                            subprocess.Popen(["xdg-open", f"steam://addnonsteamgame/{encoded}"], env=clean_env)
                            launched = True
                        except Exception as e:
                            log_app_error("_register_in_steam_sync", e)
                if launched:
                    deadline = time.time() + 8.0
                    while time.time() < deadline:
                        registered = _find_dekisugi_steam_shortcuts()
                        if registered:
                            break
                        time.sleep(0.4)
            else:
                for cfg_dir in _get_steam_userdata_config_dirs():
                    try:
                        appid = _write_shortcut_directly_to_vdf(cfg_dir, script_path, icon_256)
                        registered.append((cfg_dir, appid, {}))
                    except Exception as e:
                        log_app_error("_register_in_steam_sync_vdf", e)

            if registered:
                for cfg_dir, appid, _ in registered:
                    try:
                        _generate_steam_grid_artwork(self.base_dir, os.path.join(cfg_dir, "grid"), appid, force=True)
                    except Exception as e:
                        log_app_error("_generate_steam_grid_artwork", e)
                self.settings["GameModeRegistered"] = True
                self._save_settings()
                GLib.idle_add(self._refresh_gamemode_entry_ui, True)
                if show_toast_on_done:
                    GLib.idle_add(lambda: self._toast("✅ Added to GameMode (Dekisugi) with artwork"))
                return True

            if show_toast_on_done:
                if os.path.exists(desktop_file):
                    GLib.idle_add(lambda: self._toast("⚠️ Sent add request to Steam, please refresh library"))
                else:
                    GLib.idle_add(lambda: self._toast("❌ Failed to create desktop shortcut"))
            GLib.idle_add(self._refresh_gamemode_entry_ui)
            return False
        finally:
            self._gamemode_add_busy = False

    def _auto_setup_gamemode_bg(self):
        """解压后首次运行自动注册进 GameMode 并补齐封面；若用户曾在 GameMode 删掉则不再强行复活。"""
        def run():
            try:
                self._ensure_desktop_shortcut()
                cfg_dirs = _get_steam_userdata_config_dirs()
                if not cfg_dirs:
                    GLib.idle_add(self._refresh_gamemode_entry_ui, False)
                    return

                existing = _find_dekisugi_steam_shortcuts()
                if existing:
                    if not _is_steam_client_running():
                        script_path = os.path.abspath(__file__)
                        icon_256 = _ensure_cached_icon_256(self.base_dir)
                        for cfg_dir in {d for d, _, _ in existing}:
                            try:
                                _sync_existing_steam_shortcut_paths(cfg_dir, script_path, icon_256)
                            except Exception as e:
                                log_app_error("_sync_existing_steam_shortcut_paths", e)
                    for cfg_dir, appid, _ in existing:
                        try:
                            _generate_steam_grid_artwork(self.base_dir, os.path.join(cfg_dir, "grid"), appid, force=False)
                        except Exception as e:
                            log_app_error("_auto_setup_gamemode_artwork", e)
                    if not self.settings.get("GameModeRegistered", False):
                        self.settings["GameModeRegistered"] = True
                        self._save_settings()
                    GLib.idle_add(self._refresh_gamemode_entry_ui, True)
                    return

                if self.settings.get("GameModeRegistered", False):
                    GLib.idle_add(self._refresh_gamemode_entry_ui, False)
                    return

                self._register_in_steam_sync(show_toast_on_done=not getattr(self, "_started_minimized", False))
            except Exception as e:
                log_app_error("_auto_setup_gamemode_bg", e)
        threading.Thread(target=run, daemon=True).start()

    def _on_add_to_gamemode(self, btn):
        """将 Dekisugi 添加为 Steam 非游戏应用并生成 4 件套封面，以便在 GameMode 中启动"""
        if getattr(self, "_gamemode_add_busy", False):
            self._toast("⏳ Adding to GameMode, please wait...")
            return
        self._toast("⏳ Adding to GameMode & generating artwork...")
        threading.Thread(target=lambda: self._register_in_steam_sync(show_toast_on_done=True), daemon=True).start()

    def _is_core_running(self):
        # 0. 极速缓存 PID 检测（微秒级响应，0 子进程，0 内存与 CPU 开销）
        cached_pid = getattr(self, '_cached_mihomo_pid', None)
        if cached_pid:
            try:
                comm_file = f"/proc/{cached_pid}/comm"
                if os.path.exists(comm_file):
                    with open(comm_file, "r") as f:
                        if "mihomo" in f.read():
                            return True
            except Exception:
                pass
            self._cached_mihomo_pid = None

        # 1. 优先通过 systemctl --user 检测（带环境清洗，防止 GameMode 下 Steam 库路径干扰）
        try:
            res = run_user_systemctl(["is-active", "dekisugi-core"])
            if res.stdout.strip() == "active":
                try:
                    for pid_dir in os.listdir("/proc"):
                        if pid_dir.isdigit():
                            cf = f"/proc/{pid_dir}/comm"
                            if os.path.exists(cf):
                                with open(cf, "r") as f:
                                    if "mihomo" in f.read():
                                        self._cached_mihomo_pid = int(pid_dir)
                                        break
                except Exception:
                    pass
                return True
        except Exception:
            pass

        # 2. 强力纯 Python /proc 扫描（零外部子进程，完全免疫 Steam 运行库与环境变量污染）
        try:
            for pid_dir in os.listdir("/proc"):
                if not pid_dir.isdigit():
                    continue
                comm_file = f"/proc/{pid_dir}/comm"
                if os.path.exists(comm_file):
                    try:
                        with open(comm_file, "r") as f:
                            if "mihomo" in f.read():
                                self._cached_mihomo_pid = int(pid_dir)
                                return True
                    except Exception:
                        pass
        except Exception:
            pass

        # 3. 后备外部命令检测：干净环境下执行 pgrep
        try:
            clean_env = os.environ.copy()
            clean_env.pop("LD_LIBRARY_PATH", None)
            clean_env.pop("LD_PRELOAD", None)
            res = subprocess.run(["pgrep", "-f", "mihomo"], capture_output=True, text=True, env=clean_env)
            if res.returncode == 0 and res.stdout.strip():
                return True
        except Exception:
            pass

        # 4. 端口探测后备：检查 mihomo 默认端口 9090 或混合代理端口 7890 是否正常响应
        try:
            import socket
            for port in (9090, 7890):
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.15):
                        return True
                except Exception:
                    pass
        except Exception:
            pass

        return False

    def _get_process_metrics(self):
        panel_pid = os.getpid()
        panel_mem_mb = 0
        try:
            with open(f"/proc/{panel_pid}/smaps_rollup", "r") as rf:
                for line in rf:
                    if line.startswith("Pss:"):
                        panel_mem_mb = round(int(line.split()[1]) / 1024)
                        break
            if panel_mem_mb == 0:
                with open(f"/proc/{panel_pid}/status", "r") as sf:
                    for line in sf:
                        if line.startswith("VmRSS:"):
                            panel_mem_mb = round(int(line.split()[1]) / 1024)
                            break
        except Exception:
            pass
        panel_mem_str = f"{panel_mem_mb}MB" if panel_mem_mb > 0 else "--"
        core_pid, core_mem = self.clash_api.get_mihomo_process_info()
        return str(panel_pid), panel_mem_str, str(core_pid), str(core_mem)

    def _apply_live_metrics(self, panel_pid, panel_mem, core_pid, core_mem, proxy_port_str=None, webui_port=None):
        def _set_if_changed(attr_name, val):
            lbl = getattr(self, attr_name, None)
            if lbl is not None and val is not None:
                sval = str(val)
                if lbl.get_text() != sval:
                    lbl.set_text(sval)

        if proxy_port_str is not None:
            _set_if_changed("lbl_port_val", proxy_port_str)
            _set_if_changed("lbl_gm_port_val", proxy_port_str)
        if webui_port is not None:
            _set_if_changed("lbl_webui_val", webui_port)
            _set_if_changed("lbl_gm_webui_val", webui_port)

        _set_if_changed("lbl_pid_val", panel_pid)
        _set_if_changed("lbl_mem_val", panel_mem)
        _set_if_changed("lbl_core_pid_val", core_pid)
        _set_if_changed("lbl_core_mem_val", core_mem)

        _set_if_changed("lbl_gm_pid_val", panel_pid)
        _set_if_changed("lbl_gm_mem_val", panel_mem)
        _set_if_changed("lbl_gm_core_pid_val", core_pid)
        _set_if_changed("lbl_gm_core_mem_val", core_mem)
        return False

    def _schedule_live_metrics_refresh(self, running):
        """Sample process metrics on the caller background thread and schedule a main-loop UI update."""
        panel_pid, panel_mem, core_pid, core_mem = self._get_process_metrics()
        if running:
            api_url, _ = self.clash_api.get_api_info()
            webui_port = api_url.split(":")[-1] if api_url else str(get_configured_controller_port(self.base_dir))
            proxy_port_str = str(get_configured_proxy_port(self.base_dir))
            GLib.idle_add(self._apply_live_metrics, panel_pid, panel_mem, core_pid, core_mem, proxy_port_str, webui_port)
        else:
            GLib.idle_add(self._apply_live_metrics, panel_pid, panel_mem, "--", "--", None, None)

    def _update_core_status_ui(self, status=None):
        if status is None:
            status = "running" if self._is_core_running() else "stopped"
        self._core_status = status

        def apply_ui():
            panel_pid, panel_mem, core_pid, core_mem = self._get_process_metrics()
            api_url, _ = self.clash_api.get_api_info()
            webui_port = api_url.split(":")[-1] if api_url else str(get_configured_controller_port(self.base_dir))
            proxy_port_str = str(get_configured_proxy_port(self.base_dir))

            # 1. 桌面模式启停卡片状态与 6 项直接指标展示
            if hasattr(self, 'lbl_desktop_status_dot') and self.lbl_desktop_status_dot:
                if status == "running":
                    self.lbl_desktop_status_dot.set_markup("<span foreground='#527B5C' size='large'>●</span>")
                    self.lbl_desktop_status_zh.set_markup("<span foreground='#527B5C' weight='bold'>已启动</span>")
                    self.lbl_desktop_status_en.set_markup("<span foreground='#527B5C'>Started</span>")
                    if hasattr(self, 'lbl_port_val'): self.lbl_port_val.set_text(proxy_port_str)
                    if hasattr(self, 'lbl_webui_val'): self.lbl_webui_val.set_text(str(webui_port))
                    if hasattr(self, 'lbl_pid_val'): self.lbl_pid_val.set_text(panel_pid)
                    if hasattr(self, 'lbl_mem_val'): self.lbl_mem_val.set_text(panel_mem)
                    if hasattr(self, 'lbl_core_pid_val'): self.lbl_core_pid_val.set_text(str(core_pid))
                    if hasattr(self, 'lbl_core_mem_val'): self.lbl_core_mem_val.set_text(str(core_mem))
                elif status == "processing":
                    self.lbl_desktop_status_dot.set_markup("<span foreground='#B87B3B' size='large'>●</span>")
                    self.lbl_desktop_status_zh.set_markup("<span foreground='#B87B3B' weight='bold'>处理中</span>")
                    self.lbl_desktop_status_en.set_markup("<span foreground='#B87B3B'>Processing...</span>")
                else:
                    self.lbl_desktop_status_dot.set_markup("<span foreground='#923D4D' size='large'>●</span>")
                    self.lbl_desktop_status_zh.set_markup("<span foreground='#923D4D' weight='bold'>已停止</span>")
                    self.lbl_desktop_status_en.set_markup("<span foreground='#923D4D'>Stopped</span>")
                    if hasattr(self, 'lbl_port_val'): self.lbl_port_val.set_text("--")
                    if hasattr(self, 'lbl_webui_val'): self.lbl_webui_val.set_text("--")
                    if hasattr(self, 'lbl_pid_val'): self.lbl_pid_val.set_text(panel_pid)
                    if hasattr(self, 'lbl_mem_val'): self.lbl_mem_val.set_text(panel_mem)
                    if hasattr(self, 'lbl_core_pid_val'): self.lbl_core_pid_val.set_text("--")
                    if hasattr(self, 'lbl_core_mem_val'): self.lbl_core_mem_val.set_text("--")
            elif hasattr(self, 'lbl_desktop_core_status') and self.lbl_desktop_core_status:
                if status == "running":
                    self.lbl_desktop_core_status.set_markup(
                        "<span foreground='#527B5C' weight='bold'>● 已启动</span> <span foreground='#527B5C' size='small'>(Started)</span>"
                    )
                elif status == "processing":
                    self.lbl_desktop_core_status.set_markup(
                        "<span foreground='#B87B3B' weight='bold'>● 处理中</span> <span foreground='#B87B3B' size='small'>(Processing...)</span>"
                    )
                else:
                    self.lbl_desktop_core_status.set_markup(
                        "<span foreground='#923D4D' weight='bold'>● 已停止</span> <span foreground='#923D4D' size='small'>(Stopped)</span>"
                    )

            # 更新动态按钮状态 (停止 vs 启动)
            self._set_engine_button_state(status)

            # 2. 游戏模式左侧状态卡片与 6 项直接指标展示
            if hasattr(self, 'lbl_gm_status_dot') and self.lbl_gm_status_dot:
                if status == "running":
                    self.lbl_gm_status_dot.set_markup("<span foreground='#10B981' size='large'>●</span>")
                    self.lbl_gm_status_zh.set_markup("<span foreground='#10B981' weight='bold'>已启动</span>")
                    self.lbl_gm_status_en.set_markup("<span foreground='#10B981'>Started</span>")
                    if hasattr(self, 'lbl_gm_port_val') and self.lbl_gm_port_val: self.lbl_gm_port_val.set_text(proxy_port_str)
                    if hasattr(self, 'lbl_gm_webui_val') and self.lbl_gm_webui_val: self.lbl_gm_webui_val.set_text(str(webui_port))
                    if hasattr(self, 'lbl_gm_pid_val') and self.lbl_gm_pid_val: self.lbl_gm_pid_val.set_text(panel_pid)
                    if hasattr(self, 'lbl_gm_mem_val') and self.lbl_gm_mem_val: self.lbl_gm_mem_val.set_text(panel_mem)
                    if hasattr(self, 'lbl_gm_core_pid_val') and self.lbl_gm_core_pid_val: self.lbl_gm_core_pid_val.set_text(str(core_pid))
                    if hasattr(self, 'lbl_gm_core_mem_val') and self.lbl_gm_core_mem_val: self.lbl_gm_core_mem_val.set_text(str(core_mem))
                elif status == "processing":
                    self.lbl_gm_status_dot.set_markup("<span foreground='#F59E0B' size='large'>●</span>")
                    self.lbl_gm_status_zh.set_markup("<span foreground='#F59E0B' weight='bold'>处理中</span>")
                    self.lbl_gm_status_en.set_markup("<span foreground='#F59E0B'>Processing...</span>")
                else:
                    self.lbl_gm_status_dot.set_markup("<span foreground='#EF4444' size='large'>●</span>")
                    self.lbl_gm_status_zh.set_markup("<span foreground='#EF4444' weight='bold'>已停止</span>")
                    self.lbl_gm_status_en.set_markup("<span foreground='#EF4444'>Stopped</span>")
                    if hasattr(self, 'lbl_gm_port_val') and self.lbl_gm_port_val: self.lbl_gm_port_val.set_text("--")
                    if hasattr(self, 'lbl_gm_webui_val') and self.lbl_gm_webui_val: self.lbl_gm_webui_val.set_text("--")
                    if hasattr(self, 'lbl_gm_pid_val') and self.lbl_gm_pid_val: self.lbl_gm_pid_val.set_text(panel_pid)
                    if hasattr(self, 'lbl_gm_mem_val') and self.lbl_gm_mem_val: self.lbl_gm_mem_val.set_text(panel_mem)
                    if hasattr(self, 'lbl_gm_core_pid_val') and self.lbl_gm_core_pid_val: self.lbl_gm_core_pid_val.set_text("--")
                    if hasattr(self, 'lbl_gm_core_mem_val') and self.lbl_gm_core_mem_val: self.lbl_gm_core_mem_val.set_text("--")

            # 游戏模式顶栏状态指示
            if hasattr(self, 'lbl_gm_top_status') and self.lbl_gm_top_status:
                if status == "running":
                    self.lbl_gm_top_status.set_markup("<span foreground='#10B981'>● 已启动 Started</span>")
                elif status == "processing":
                    self.lbl_gm_top_status.set_markup("<span foreground='#F59E0B'>● 处理中 Processing...</span>")
                else:
                    self.lbl_gm_top_status.set_markup("<span foreground='#EF4444'>● 已停止 Stopped</span>")

            # 3. 托盘菜单最上方状态条目与条件启停项展示
            if hasattr(self, 'tray_status_running') and self.tray_status_running:
                self.tray_status_running.set_visible(status == "running")
            if hasattr(self, 'tray_status_processing') and self.tray_status_processing:
                self.tray_status_processing.set_visible(status == "processing")
            if hasattr(self, 'tray_status_stopped') and self.tray_status_stopped:
                self.tray_status_stopped.set_visible(status not in ("running", "processing"))
            if hasattr(self, 'tray_item_start') and self.tray_item_start:
                is_run = (status == "running")
                is_proc = (status == "processing")
                self.tray_item_start.set_visible((not is_run) and (not is_proc))
                self.tray_item_start.set_sensitive(not is_proc)
                if hasattr(self, 'tray_item_restart') and self.tray_item_restart:
                    self.tray_item_restart.set_visible(is_run)
                    self.tray_item_restart.set_sensitive(not is_proc)
                if hasattr(self, 'tray_item_stop') and self.tray_item_stop:
                    self.tray_item_stop.set_visible(is_run)
                    self.tray_item_stop.set_sensitive(not is_proc)

            self._update_nodes_view_state()

            if status == "running" and not getattr(self, '_nodes_data_initialized', False):
                if self._is_nodes_view_active():
                    self._nodes_data_initialized = True
                    self._load_nodes_data()
            elif status != "running":
                self._nodes_data_initialized = False
                self._last_auto_delay_test_ts = 0.0
                self._testing_groups.clear()
                self._testing_providers.clear()

            return False

        GLib.idle_add(apply_ui)

    def _start_core_status_monitor(self):
        if getattr(self, '_core_monitor_started', False):
            return
        self._core_monitor_started = True
        self._core_monitor_active = True

        def monitor_worker():
            loop_cnt = 0
            while getattr(self, '_core_monitor_active', True):
                time.sleep(2.5)
                if not getattr(self, '_core_monitor_active', True):
                    break
                loop_cnt += 1
                if loop_cnt % 120 == 0:  # 每 5 分钟轻量级主动回收一次堆内存
                    trim_memory()

                if (getattr(self, '_core_status', '') == "processing" or 
                    getattr(self, '_tun_busy', False) or 
                    getattr(self, '_is_restarting', False) or 
                    getattr(self, '_is_starting', False) or 
                    getattr(self, '_is_stopping', False)):
                    continue
                try:
                    was_running = getattr(self, '_last_core_running', False)
                    running = self._is_core_running()
                    self._last_core_running = running
                    if was_running and not running and not getattr(self, '_user_stopping_or_restarting', False):
                        intentional_recent = _was_intentional_stop_recent(15.0)
                        out_txt = ""
                        if not intentional_recent:
                            try:
                                sres = run_user_systemctl(
                                    ["show", "dekisugi-core", "-p", "ExecMainStatus,Result,ActiveState,SubState"],
                                    timeout=3,
                                )
                                out_txt = (sres.stdout or "").strip()
                            except Exception:
                                pass
                        stop_kind, exit_info = _classify_core_stop(out_txt, intentional_recent=intentional_recent)
                        if stop_kind == "transitioning":
                            self._last_core_running = True
                            continue
                        if stop_kind in ("intentional", "clean_stop"):
                            self._cached_mihomo_pid = None
                            GLib.idle_add(lambda: self._update_core_status_ui("stopped"))
                            continue

                        # 异常闪退自愈：立即清理残留系统代理、刷新 DNS、复位 PID 缓存并检测 SIGILL
                        self._cached_mihomo_pid = None
                        clear_system_proxy_completely()
                        _flush_linux_dns_caches()
                        sigill_hit = (stop_kind == "sigill_crash")
                        log_app_error("CoreMonitor.Crash", f"Unexpected core exit ({exit_info or 'unknown'})")
                        def _alert_crash(is_sigill=sigill_hit, detail=exit_info):
                            if not getattr(self, '_core_monitor_active', True) or getattr(self, '_user_stopping_or_restarting', False):
                                return False
                            self._update_core_status_ui("stopped")
                            if is_sigill:
                                msg = (
                                    "检测到代理核心发生非法指令崩溃 (SIGILL)，您的 CPU 可能不支持当前核心架构指令集。\n"
                                    "已自动清理系统代理并恢复直连！\n\n"
                                    "Proxy core crashed with SIGILL (Illegal Instruction). "
                                    "System proxy cleared and direct connection restored."
                                )
                            else:
                                tail = f" ({detail})" if detail else ""
                                msg = (
                                    f"代理核心进程意外退出{tail}，已自动清理系统代理、刷新 DNS 并恢复直连。\n"
                                    "请检查配置后重新启动。\n\n"
                                    f"Proxy core exited unexpectedly{tail}. System proxy & DNS cleaned."
                                )
                            self._toast("⚠️ Core crashed unexpectedly (Proxy cleaned)")
                            CenterMsgBox.show_error(self, msg, title="核心异常退出 / Core Crash Detected")
                            return False
                        GLib.idle_add(_alert_crash)
                        continue
                    new_status = "running" if running else "stopped"
                    if new_status != getattr(self, '_core_status', ''):
                        GLib.idle_add(lambda ns=new_status: self._update_core_status_ui(ns))
                    else:
                        self._schedule_live_metrics_refresh(running)
                except Exception:
                    pass

        threading.Thread(target=monitor_worker, daemon=True, name="CoreStatusMonitor").start()

    def _periodic_check_core_status(self):
        return False

    def _sync_system_proxy(self, enable_proxy: bool):
        """
        同步调整系统代理设置。
        当 TUN 模式开启时，流量全部由虚拟网卡接管，因此关闭传统系统代理 (enable_proxy=False)；
        当 TUN 模式关闭时，需要将系统代理指向 127.0.0.1:<port> (enable_proxy=True)。
        """
        if not enable_proxy:
            clear_system_proxy_completely()
            return

        proxy_port = get_configured_proxy_port(self.base_dir)
        cmd_enable = (
            f'PROXY_PORT="{proxy_port}"\n'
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
            print(f"Error syncing system proxy: {e}")

    def _set_tun_switches_sensitive(self, sensitive: bool):
        tun_ready = bool(sensitive)
        if hasattr(self, 'tun_switch') and self.tun_switch:
            self.tun_switch.set_sensitive(tun_ready)
            if hasattr(self.tun_switch, '_item_box') and self.tun_switch._item_box:
                self.tun_switch._item_box.set_sensitive(tun_ready)
            if hasattr(self.tun_switch, '_lbl_zh') and self.tun_switch._lbl_zh:
                self.tun_switch._lbl_zh.set_text(self.tun_switch._orig_zh if sensitive else "处理中")
            if hasattr(self.tun_switch, '_lbl_en') and self.tun_switch._lbl_en:
                self.tun_switch._lbl_en.set_text(self.tun_switch._orig_en if sensitive else "processing")
        if hasattr(self, 'gm_tun_switch') and self.gm_tun_switch:
            self.gm_tun_switch.set_sensitive(tun_ready)
            if hasattr(self.gm_tun_switch, '_card') and self.gm_tun_switch._card:
                self.gm_tun_switch._card.set_sensitive(tun_ready)
            if hasattr(self.gm_tun_switch, '_lbl') and self.gm_tun_switch._lbl:
                self.gm_tun_switch._lbl.set_markup(_T("TUN模式") if sensitive else "<span foreground='#F59E0B'>处理中\nprocessing</span>")

    def _authorize_tun_with_pkexec(self) -> bool:
        """Grant cap_net_admin,cap_net_bind_service on bin/mihomo and polkit rule for resolved once via pkexec."""
        ensure_mihomo_executable(self.base_dir)
        bin_path = os.path.join(self.base_dir, "bin", "mihomo")
        if not os.path.exists(bin_path):
            return False
        helper = tempfile.mktemp(prefix="dekisugi_tun_", suffix=".sh")
        try:
            with open(helper, "w", encoding="utf-8") as f:
                f.write(
                    "#!/bin/bash\n"
                    'BIN="$1"\n'
                    'setcap cap_net_admin,cap_net_bind_service=+ep "$BIN"\n'
                    "mkdir -p /etc/polkit-1/rules.d/ 2>/dev/null || true\n"
                    "cat > /etc/polkit-1/rules.d/99-dekisugi-resolved.rules << 'EOFRULE'\n"
                    "polkit.addRule(function(action, subject) {\n"
                    '    if (action.id.indexOf("org.freedesktop.resolve1.") == 0 && subject.isInGroup("wheel")) {\n'
                    "        return polkit.Result.YES;\n"
                    "    }\n"
                    "});\n"
                    "EOFRULE\n"
                )
            os.chmod(helper, 0o755)
            subprocess.run(["pkexec", "bash", helper, bin_path], env=_clean_subprocess_env(), check=True)
            return self._is_tun_ready()
        except Exception as e:
            log_app_error("_authorize_tun_with_pkexec", e)
            return False
        finally:
            if os.path.exists(helper):
                try:
                    os.remove(helper)
                except Exception:
                    pass

    def _hot_toggle_tun_worker(self, is_enable, force_restart=False):
        try:
            cport = get_configured_controller_port(self.base_dir)
            # 1. 同步系统代理设置 (开启 TUN 则彻底清理传统代理；关闭 TUN 则恢复系统代理)
            self._sync_system_proxy(enable_proxy=not is_enable)

            active_yaml = get_active_yaml_path(self.base_dir)
            is_active = False

            if force_restart:
                _mark_intentional_stop()
                run_user_systemctl(["restart", "dekisugi-core"], check=True)
                for _ in range(20):
                    time.sleep(0.25)
                    res = run_user_systemctl(["is-active", "dekisugi-core"])
                    if res.stdout.strip() == "active":
                        is_active = True
                        _flush_linux_dns_caches()
                        break
            else:
                # 2. 对齐 Windows PUT /configs?force=true 整块配置原子热切 (防 v1.19 残缺 PATCH 重置参数)
                ok, err = self._sync_clash_hot_reload(active_yaml, timeout=15)
                if ok:
                    is_active = True
                    _ctrl_api_simple("DELETE", "/connections", cport, timeout=1.0)
                    _flush_linux_dns_caches()
                else:
                    log_app_error("_hot_toggle_tun.ReloadCoreConfig", err)
                    _ctrl_api_simple("PATCH", "/configs", cport, {"tun": {"enable": is_enable}}, timeout=2.0)
                    live_state = _query_live_tun_state(cport, timeout=0.6)
                    if live_state is not None and bool(live_state) == bool(is_enable):
                        is_active = True
                        _ctrl_api_simple("DELETE", "/connections", cport, timeout=1.0)
                        _flush_linux_dns_caches()
                    else:
                        _mark_intentional_stop()
                        run_user_systemctl(["restart", "dekisugi-core"], check=True)
                        for _ in range(15):
                            time.sleep(0.3)
                            res = run_user_systemctl(["is-active", "dekisugi-core"])
                            if res.stdout.strip() == "active":
                                is_active = True
                                _flush_linux_dns_caches()
                                break

            if is_active:
                self._update_core_status_ui("running")
                if is_enable:
                    GLib.idle_add(lambda: self._toast("✅ TUN mode enabled (Global virtual NIC)"))
                else:
                    GLib.idle_add(lambda: self._toast("✅ TUN mode disabled (Switched to system proxy)"))
            else:
                revert_state = not is_enable
                self.settings["TunMode"] = revert_state
                self._save_settings()
                self._update_tun_in_config(revert_state)
                self._sync_system_proxy(enable_proxy=not revert_state)
                r_ok, _ = self._sync_clash_hot_reload(active_yaml, timeout=10)
                if not r_ok:
                    _mark_intentional_stop()
                    run_user_systemctl(["restart", "dekisugi-core"])
                self._update_core_status_ui()
                GLib.idle_add(lambda: self._safe_sync_tun_switches(revert_state))
                GLib.idle_add(lambda: self._toast("❌ Failed to switch TUN mode, reverted"))
        except Exception as e:
            print(f"Error toggling TUN: {e}")
            GLib.idle_add(lambda: self._toast(f"❌ TUN mode switch error: {str(e)[:40]}"))
        finally:
            def unlock():
                self._tun_busy = False
                self._set_tun_switches_sensitive(True)
                self._update_core_status_ui()
            GLib.idle_add(unlock)

    def _hot_toggle_tun(self, is_enable):
        self._tun_busy = True
        self._set_tun_switches_sensitive(False)
        self._toast("⏳ Switching TUN mode...")
        threading.Thread(target=self._hot_toggle_tun_worker, args=(is_enable, False), daemon=True).start()

    def _sync_clash_hot_reload(self, config_path, timeout=15):
        """Synchronous PUT /configs?force=true against configured controller port & secret (bypassing proxy)."""
        base_url, secret = self.clash_api.get_api_info()
        try:
            with _controller_urlopen(
                f"{base_url}/configs?force=true",
                method="PUT",
                data={"path": config_path},
                timeout=timeout,
                secret=secret,
                base_dir=self.base_dir,
            ) as resp:
                if resp.status in (200, 204):
                    return True, ""
                return False, f"HTTP {resp.status}"
        except urllib.error.HTTPError as e:
            err_text = e.read().decode("utf-8", errors="ignore")
            try:
                msg = json.loads(err_text).get("message", err_text)
            except Exception:
                msg = err_text or str(e)
            return False, msg
        except Exception as e:
            return False, str(e)

    def _hot_reload_mihomo(self, config_path=None, on_success_msg="✅ Configuration reloaded successfully", callback=None, silent=False):
        if config_path is None:
            mode = self.settings.get("RunMode", "enhanced")
            config_path = os.path.join(self.config_dir, "original.yaml" if mode == "native" else "config.yaml")

        def run():
            if not self._is_core_running():
                if not silent:
                    GLib.idle_add(lambda: self._toast("✅ Configuration saved (Core not running)"))
                if callback:
                    GLib.idle_add(lambda: callback(False, "Core not running"))
                return

            ok, err = self._sync_clash_hot_reload(config_path, timeout=15)
            if ok:
                if not silent:
                    GLib.idle_add(lambda: self._toast(on_success_msg))
                if callback:
                    GLib.idle_add(lambda: callback(True, on_success_msg))
            else:
                if not silent:
                    GLib.idle_add(lambda m=err[:60]: self._toast(f"❌ Hot reload failed: {m}"))
                if callback:
                    GLib.idle_add(lambda m=err: callback(False, m))

        threading.Thread(target=run, daemon=True).start()

    def _safe_sync_tun_switches(self, is_active):
        self._tun_updating = True
        if hasattr(self, 'tun_switch') and self.tun_switch:
            self.tun_switch.set_active(is_active)
        if hasattr(self, 'gm_tun_switch') and self.gm_tun_switch:
            self.gm_tun_switch.set_active(is_active)
        self._tun_updating = False

    def _on_tun_switch_toggled(self, switch, gparam):
        if getattr(self, "_tun_updating", False) or getattr(self, "_tun_busy", False):
            return
        is_enable = switch.get_active()
        if is_enable:
            ensure_mihomo_executable(self.base_dir)
            conflicts = detect_linux_tun_conflicts()
            if conflicts.get("has_conflict"):
                iface_list = ", ".join(conflicts.get("conflict_ifaces") or [])
                log_app_error(
                    "TunConflictProbe",
                    f"ipv4_forward={conflicts.get('ipv4_forward')} ipv6_forward={conflicts.get('ipv6_forward')} ifaces={iface_list}",
                )
                choice = CenterMsgBox.show_ok_cancel(
                    self,
                    f"检测到系统开启了 IP 转发 (ip_forward) 且存在并发虚拟网卡：{iface_list}\n"
                    "直接开启 TUN 可能导致多网卡路由冲突或回环（容器/Waydroid/热点用户可先核对 exclude-interface 排除接口）。\n\n"
                    f"System IP forwarding is active alongside concurrent virtual interface(s): {iface_list}.\n"
                    "Continue enabling TUN mode?",
                    title="TUN 路由冲突提示 / Potential TUN Conflict",
                    icon="warning",
                )
                if choice != "ok":
                    self._safe_sync_tun_switches(False)
                    return

            if not self._is_tun_ready():
                if is_game_mode_active():
                    self._safe_sync_tun_switches(False)
                    CenterMsgBox.show_warning(
                        self,
                        "首次开启「TUN 模式」需要一次管理员授权（仅桌面模式可弹出授权框）。\n"
                        "请先切回桌面模式点击开启一次 TUN 完成授权，之后在游戏模式即可一键免密切换。\n\n"
                        "Enabling TUN Mode for the first time requires a one-time administrator authorization in Desktop Mode.\n"
                        "Please switch to Desktop Mode to authorize once first; afterward it toggles seamlessly in GameMode.",
                        title="需要桌面模式授权 / Desktop Authorization Required",
                    )
                    return
                if not check_user_password_set():
                    self._safe_sync_tun_switches(False)
                    show_password_required_dialog(self, "TUN 模式", "TUN Mode")
                    return

                self._tun_busy = True
                self._set_tun_switches_sensitive(False)
                self._safe_sync_tun_switches(True)
                self._toast("⏳ 正在请求 TUN 一次性授权... / Requesting TUN authorization (one-time)...")

                def _auth_and_enable():
                    auth_ok = self._authorize_tun_with_pkexec()
                    if not auth_ok:
                        def _on_auth_fail():
                            self._safe_sync_tun_switches(False)
                            self._toast("❌ TUN 授权已取消或失败 / TUN authorization cancelled or failed")
                            self._tun_busy = False
                            self._set_tun_switches_sensitive(True)
                        GLib.idle_add(_on_auth_fail)
                        return

                    def _apply_enabled_after_auth():
                        self.settings["TunMode"] = True
                        self._save_settings()
                        self._update_tun_in_config(True)
                        if self._is_core_running():
                            self._toast("⏳ Switching TUN mode...")
                            # Running mihomo must restart once to inherit the newly applied cap_net_admin capability.
                            threading.Thread(
                                target=self._hot_toggle_tun_worker,
                                args=(True, True),
                                daemon=True,
                            ).start()
                        else:
                            self._toast("✅ TUN authorized & enabled (Start core to apply)")
                            self._tun_busy = False
                            self._set_tun_switches_sensitive(True)
                    GLib.idle_add(_apply_enabled_after_auth)

                threading.Thread(target=_auth_and_enable, daemon=True).start()
                return

        self._tun_busy = True
        self._set_tun_switches_sensitive(False)
        self._safe_sync_tun_switches(is_enable)
        self.settings["TunMode"] = is_enable
        self._save_settings()
        self._update_tun_in_config(is_enable)
        if self._is_core_running():
            self._hot_toggle_tun(is_enable)
        else:
            self._toast("✅ TUN settings saved (Core not running)")
            def unlock():
                self._tun_busy = False
                self._set_tun_switches_sensitive(True)
            GLib.timeout_add(800, unlock)

    def _is_in_gamemode(self):
        return bool(_find_dekisugi_steam_shortcuts())

    def _ensure_desktop_shortcut(self):
        """Sync app menu & existing shortcuts after folder move; create Desktop shortcut once unless deleted."""
        sync_desktop_and_menu_shortcuts(self.base_dir, self.settings, self._save_settings)


    def _set_save_urls_sensitive(self, sensitive: bool):
        if hasattr(self, 'btn_save') and self.btn_save:
            self.btn_save.set_sensitive(sensitive)
            if hasattr(self.btn_save, '_lbl_zh') and self.btn_save._lbl_zh:
                self.btn_save._lbl_zh.set_text("保存地址" if sensitive else "⏳ 保存生效中...")
            if hasattr(self.btn_save, '_lbl_en') and self.btn_save._lbl_en:
                self.btn_save._lbl_en.set_text("Save URLs" if sensitive else "Saving & Applying...")
        if hasattr(self, 'btn_restore') and self.btn_restore:
            self.btn_restore.set_sensitive(sensitive)
        if hasattr(self, 'gm_btn_save') and self.gm_btn_save:
            self.gm_btn_save.set_sensitive(sensitive)
            if hasattr(self.gm_btn_save, '_lbl') and self.gm_btn_save._lbl:
                self.gm_btn_save._lbl.set_text(_T("保存地址") if sensitive else _T("⏳ 保存生效中..."))

    def _set_pull_native_sensitive(self, sensitive: bool):
        if hasattr(self, 'btn_pull_native') and self.btn_pull_native:
            self.btn_pull_native.set_sensitive(sensitive)
            if hasattr(self.btn_pull_native, '_lbl_zh') and self.btn_pull_native._lbl_zh:
                self.btn_pull_native._lbl_zh.set_text("下载原生配置" if sensitive else "⏳ 下载并校验中...")
            if hasattr(self.btn_pull_native, '_lbl_en') and self.btn_pull_native._lbl_en:
                self.btn_pull_native._lbl_en.set_text("Download Config" if sensitive else "Downloading...")
        if hasattr(self, 'gm_btn_pull_native') and self.gm_btn_pull_native:
            self.gm_btn_pull_native.set_sensitive(sensitive)
            if hasattr(self.gm_btn_pull_native, '_lbl') and self.gm_btn_pull_native._lbl:
                self.gm_btn_pull_native._lbl.set_text(_T("拉取原生配置") if sensitive else _T("⏳ 下载并校验中..."))

    def _refresh_enhanced_providers_sync(self, urls):
        names = ["1.Main", "2.Back", "3.Extra"]
        base_url, secret = self.clash_api.get_api_info()
        updated = []
        for i in range(min(len(names), len(urls))):
            url = urls[i].strip()
            name = names[i]
            if url:
                try:
                    with _controller_urlopen(
                        f"{base_url}/providers/proxies/{urllib.parse.quote(name)}",
                        method="PUT",
                        timeout=15,
                        secret=secret,
                        base_dir=self.base_dir,
                    ) as resp:
                        if resp.status in (200, 204):
                            updated.append(name)
                except Exception as e:
                    print(f"Failed to refresh provider {name}: {e}")
        return updated

    def _refresh_enhanced_providers_async(self, urls, on_done=None):
        def run():
            updated = self._refresh_enhanced_providers_sync(urls)
            if updated:
                GLib.idle_add(lambda: self._toast(f"✅ Proxies updated ({len(updated)} source{'s' if len(updated) > 1 else ''})"))
            if on_done:
                GLib.idle_add(on_done)
        threading.Thread(target=run, daemon=True).start()

    def _save_enhanced_urls_common(self, urls):
        if getattr(self, "_save_urls_busy", False):
            return
        self._save_urls_busy = True
        self._set_save_urls_sensitive(False)

        norm_urls = [(u or "").strip() for u in (urls or [])]
        while len(norm_urls) < 3:
            norm_urls.append("")
        norm_urls = norm_urls[:3]

        # 双向同步 Desktop 与 GameMode 输入框
        if hasattr(self, 'entry_url_main') and self.entry_url_main:
            self.entry_url_main.set_text(norm_urls[0])
        if hasattr(self, 'entry_url_sub1') and self.entry_url_sub1:
            self.entry_url_sub1.set_text(norm_urls[1])
        if hasattr(self, 'entry_url_sub2') and self.entry_url_sub2:
            self.entry_url_sub2.set_text(norm_urls[2])
        if hasattr(self, '_gm_url_entries') and self._gm_url_entries:
            for idx, entry in enumerate(self._gm_url_entries):
                if idx < 3:
                    entry.set_text(norm_urls[idx])

        self._last_saved_urls = list(norm_urls)
        self.settings["urls"] = norm_urls
        yaml_file = os.path.join(self.config_dir, "config.yaml")

        def worker():
            reload_ok = False
            reload_err = ""
            updated_sources = []
            was_running_enh = False
            was_running_native = False
            try:
                self._write_enhanced_urls_to_config(norm_urls)
                self._save_settings()
                if self._is_core_running():
                    if self.settings.get("RunMode", "enhanced") == "enhanced":
                        was_running_enh = True
                        reload_ok, reload_err = self._sync_clash_hot_reload(yaml_file, timeout=15)
                        if reload_ok:
                            updated_sources = self._refresh_enhanced_providers_sync(norm_urls)
                            time.sleep(0.5)
                    else:
                        was_running_native = True
            except Exception as ex:
                log_app_error("_save_enhanced_urls_common", ex)
                reload_err = str(ex)

            def finish_ui():
                self._save_urls_busy = False
                self._set_save_urls_sensitive(True)
                if was_running_enh:
                    if reload_ok:
                        if updated_sources:
                            self._toast(f"✅ URLs saved & reloaded ({len(updated_sources)} source{'s' if len(updated_sources) > 1 else ''})")
                        else:
                            self._toast("✅ URLs saved and reloaded")
                        if self._is_nodes_view_active():
                            self._load_nodes_data()
                        else:
                            self._release_nodes_widgets(clear_cache=True)
                        CenterMsgBox.show_info(
                            self,
                            "订阅地址已保存至 config.yaml，并已热重载生效！\n\nSubscription URLs saved to config.yaml and hot-reloaded!",
                        )
                    else:
                        CenterMsgBox.show_warning(
                            self,
                            f"订阅地址已保存至 config.yaml，但热重载未成功：\n{reload_err}\n\nURLs saved, but hot-reload failed.",
                        )
                elif was_running_native:
                    self._toast("✅ URLs saved to config.yaml")
                    CenterMsgBox.show_info(
                        self,
                        "订阅地址已保存至 config.yaml。\n当前运行在原生模式，切回增强模式或重启核心后生效。\n\nSubscription URLs saved to config.yaml. Takes effect when switching back to Enhanced Mode.",
                    )
                else:
                    self._toast("✅ URLs saved (Core not running)")
                    CenterMsgBox.show_info(
                        self,
                        "订阅地址已保存至 config.yaml！\n启动核心服务后将自动生效。\n\nSubscription URLs saved to config.yaml! Will take effect when core starts.",
                    )
                return False

            GLib.idle_add(finish_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _on_save_enhanced(self, btn):
        urls = [
            self.entry_url_main.get_text().strip(),
            self.entry_url_sub1.get_text().strip(),
            self.entry_url_sub2.get_text().strip(),
        ]
        self._save_enhanced_urls_common(urls)

    def _restart_core_bg(self):
        def run_restart():
            self._user_stopping_or_restarting = True
            GLib.idle_add(lambda: self._update_core_status_ui("processing"))
            try:
                graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=True)
                self._cached_mihomo_pid = None
                run_user_systemctl(["start", "dekisugi-core"], timeout=10)
                for _ in range(12):
                    core_pid, _ = self.clash_api.get_mihomo_process_info()
                    if core_pid != "--":
                        break
                    time.sleep(0.2)
                self._last_core_running = self._is_core_running()
            finally:
                self._user_stopping_or_restarting = False
                GLib.idle_add(lambda: self._update_core_status_ui())
        threading.Thread(target=run_restart, daemon=True).start()

    def _is_desktop_proxy_already_synced(self, proxy_port: int) -> bool:
        """检查 KDE kioslaverc 与 systemd 用户会话代理环境变量是否已是目标状态，避免重复触发桌面代理重载"""
        try:
            kioslaverc = os.path.expanduser("~/.config/kioslaverc")
            if not os.path.exists(kioslaverc):
                return False
            kv = {}
            in_proxy_group = False
            with open(kioslaverc, "r", encoding="utf-8", errors="replace") as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if not line or line.startswith("#") or line.startswith(";"):
                        continue
                    if line.startswith("[") and line.endswith("]"):
                        in_proxy_group = (line == "[Proxy Settings]")
                        continue
                    if in_proxy_group and "=" in line:
                        k, v = line.split("=", 1)
                        kv[k.strip()] = v.strip()

            expected_http = f"http://127.0.0.1 {proxy_port}"
            if (
                kv.get("ProxyType") != "1"
                or kv.get("httpProxy") != expected_http
                or kv.get("httpsProxy") != expected_http
                or kv.get("NoProxyFor") != NO_PROXY_CSV
            ):
                return False

            res = run_user_systemctl(["show-environment"], timeout=3)
            if res.returncode != 0:
                return False
            env_map = {}
            for raw_line in (res.stdout or "").splitlines():
                if "=" not in raw_line:
                    continue
                k, v = raw_line.split("=", 1)
                v = v.strip()
                if v.startswith("$'") and v.endswith("'") and len(v) >= 3:
                    v = v[2:-1]
                elif len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                    v = v[1:-1]
                env_map[k.strip()] = v

            if env_map.get("http_proxy") != f"http://127.0.0.1:{proxy_port}":
                return False
            no_proxy_val = env_map.get("no_proxy") or env_map.get("NO_PROXY") or ""
            if no_proxy_val != NO_PROXY_CSV:
                return False
            if "steamconnecttest.com" not in no_proxy_val or "*.steamserver.net" not in no_proxy_val:
                return False
            return True
        except Exception:
            return False

    def _ensure_core_ready_bg(self):
        """桌面托盘自启动 (--minimized) 时平滑确认核心就绪：核心已在运行则绝不停止或重启，避免打断其他桌面自启应用连接。"""
        def run_ensure():
            try:
                svc_state = ""
                try:
                    svc_state = run_user_systemctl(["is-active", "dekisugi-core"], timeout=4).stdout.strip()
                except Exception:
                    pass
                already_running = self._is_core_running() or (svc_state == "active")

                if already_running:
                    if not _is_tun_enabled_in_active_yaml(self.base_dir):
                        proxy_port = get_configured_proxy_port(self.base_dir)
                        if not self._is_desktop_proxy_already_synced(proxy_port):
                            self._sync_system_proxy(True)
                    self._last_core_running = True
                    GLib.idle_add(lambda: self._update_core_status_ui("running"))
                    return

                if svc_state == "activating":
                    GLib.idle_add(lambda: self._update_core_status_ui("processing"))
                    for _ in range(20):
                        core_pid, _ = self.clash_api.get_mihomo_process_info()
                        if core_pid != "--":
                            break
                        time.sleep(0.2)
                    self._last_core_running = self._is_core_running()
                    GLib.idle_add(lambda: self._update_core_status_ui())
                    return

                # 核心未运行：直接拉起服务（不先 stop/清空代理）
                self._user_stopping_or_restarting = True
                GLib.idle_add(lambda: self._update_core_status_ui("processing"))
                try:
                    run_user_systemctl(["start", "dekisugi-core"], timeout=10)
                    for _ in range(20):
                        core_pid, _ = self.clash_api.get_mihomo_process_info()
                        if core_pid != "--":
                            break
                        time.sleep(0.2)
                    self._last_core_running = self._is_core_running()
                finally:
                    self._user_stopping_or_restarting = False
                    GLib.idle_add(lambda: self._update_core_status_ui())
            except Exception as e:
                log_app_error("_ensure_core_ready_bg", e)
        threading.Thread(target=run_ensure, daemon=True).start()

    def _on_pull_native(self, btn):
        if getattr(self, "_pulling_native_busy", False):
            return

        if btn == getattr(self, "gm_btn_pull_native", None) and hasattr(self, "gm_native_entry") and self.gm_native_entry:
            url = self.gm_native_entry.get_text().strip()
        elif hasattr(self, "native_entry") and self.native_entry:
            url = self.native_entry.get_text().strip()
        elif hasattr(self, "gm_native_entry") and self.gm_native_entry:
            url = self.gm_native_entry.get_text().strip()
        else:
            url = ""

        if hasattr(self, 'native_entry') and self.native_entry:
            self.native_entry.set_text(url)
        if hasattr(self, 'gm_native_entry') and self.gm_native_entry:
            self.gm_native_entry.set_text(url)

        if not is_valid_http_url(url):
            CenterMsgBox.show_warning(
                self,
                "请输入有效的 http:// 或 https:// 原生订阅地址！\nPlease enter a valid http/https subscription URL!",
            )
            return

        self._pulling_native_busy = True
        self.settings["NativeUrl"] = url
        self._save_settings()
        self._set_pull_native_sensitive(False)
        self._toast("⏳ Fetching & validating original configuration...")

        tun_enabled = bool(self.settings.get("TunMode", False))
        orig_yaml = os.path.join(self.config_dir, "original.yaml")

        def worker():
            ok, err = False, ""
            reloaded = False
            reload_err = ""
            running_native = False
            try:
                ok, err = download_and_wash_native_config(url, tun_enabled)
                if ok and self._is_core_running() and self.settings.get("RunMode", "enhanced") == "native":
                    running_native = True
                    reloaded, reload_err = self._sync_clash_hot_reload(orig_yaml, timeout=15)
            except Exception as ex:
                log_app_error("_on_pull_native", ex)
                ok, err = False, str(ex)

            def finish_ui():
                self._pulling_native_busy = False
                self._set_pull_native_sensitive(True)
                if not ok:
                    self._toast("❌ Native config download/validation failed")
                    CenterMsgBox.show_error(
                        self,
                        f"下载或校验原生配置失败：\nFailed to download or validate original config:\n\n{err}",
                    )
                elif running_native:
                    if reloaded:
                        self._toast("✅ Original config fetched, validated & reloaded")
                        if self._is_nodes_view_active():
                            self._load_nodes_data()
                        else:
                            self._release_nodes_widgets(clear_cache=True)
                        CenterMsgBox.show_info(
                            self,
                            "原生配置已成功下载并通过 mihomo -t 校验，已热重载生效！\n\nOriginal config downloaded, verified by mihomo -t, and hot-reloaded!",
                        )
                    else:
                        CenterMsgBox.show_warning(
                            self,
                            f"原生配置已下载并校验通过，但热重载未成功：\n{reload_err}\n\nOriginal config verified, but hot-reload failed.",
                        )
                else:
                    self._toast("✅ Original config fetched & validated")
                    CenterMsgBox.show_info(
                        self,
                        "原生配置已成功下载并通过 mihomo -t 校验！\n切换至原生模式或启动核心后生效。\n\nOriginal config downloaded and verified by mihomo -t!",
                    )
                return False

            GLib.idle_add(finish_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _run_core_update(self, native=False):
        def run_update():
            try:
                settings = load_settings_global()
                success = False
                if native:
                    url = settings.get("NativeUrl", "")
                    if url:
                        success, err = download_and_wash_native_config(url, bool(settings.get("TunMode", False)))
                        if not success:
                            GLib.idle_add(lambda e=err: self._toast(f"❌ {e[:60]}"))
                            return
                    else:
                        GLib.idle_add(lambda: self._toast("❌ Original config URL cannot be empty"))
                        return
                else:
                    url = settings.get("urls", [""])[0]
                    if url:
                        success = download_and_wash_config(url, "config.yaml")
                    else:
                        GLib.idle_add(lambda: self._toast("❌ Primary subscription URL cannot be empty"))
                        return
                if not success:
                    GLib.idle_add(lambda: self._toast("❌ Config download failed, check network or URL"))
                    return
                self._update_tun_in_config(self.settings.get("TunMode", False))
                GLib.idle_add(lambda: self._toast("✅ Configuration fetched successfully"))
            finally:
                time.sleep(0.8)
                self._pulling_native_busy = False
        threading.Thread(target=run_update, daemon=True).start()

    def _update_tun_in_config(self, enable):
        yaml_names = ["original.yaml", "config.yaml"]
        for yaml_name in yaml_names:
            yaml_file = os.path.join(self.config_dir, yaml_name)
            if not os.path.exists(yaml_file):
                continue
            try:
                with open(yaml_file, "r", encoding="utf-8") as f:
                    content = f.read()
                updated = update_yaml_tun_enable(content, enable, self.settings)
                with open(yaml_file, "w", encoding="utf-8", newline="\n") as f:
                    f.write(updated)
            except Exception as e:
                print(f"Error updating {yaml_name} tun mode: {e}")



    def _preflight_active_config_test(self):
        compat = check_core_cpu_compatibility(self.base_dir, force_refresh=False)
        if not compat.get("is_compatible", True):
            GLib.idle_add(lambda c=compat: self._show_core_incompatible_dialog(c) and False)
            return False
        mode = self.settings.get("RunMode", "enhanced")
        config_file = "original.yaml" if mode == "native" else "config.yaml"
        config_path = os.path.join(self.config_dir, config_file)
        ok, err = test_yaml_config_with_core(self.base_dir, config_path, timeout_sec=12)
        if not ok:
            first_line = (err or "Unknown config error").splitlines()[0]
            if len(first_line) > 75:
                first_line = first_line[:72] + "..."
            GLib.idle_add(lambda fl=first_line: self._toast(f"❌ Config Error: {fl}"))
            GLib.idle_add(lambda full_err=err: CenterMsgBox.show_error(self, full_err, title="配置校验失败 / Config Error"))
        return ok

    def _schedule_post_start_refresh(self):
        def _do_load():
            self._cached_mihomo_pid = None
            if hasattr(self, 'view_stack') and self.view_stack.get_visible_child_name() == "nodes":
                self._load_nodes_data()
            else:
                self.clash_api.get_configs_async(self._on_configs_loaded)
            trim_memory()
            return False
        def _sched():
            GLib.timeout_add(600, _do_load)
            return False
        GLib.idle_add(_sched)

    def _on_start_engine(self, btn):
        if getattr(self, '_is_starting', False):
            return
        self._is_starting = True
        self._update_core_status_ui("processing")

        def run():
            try:
                try:
                    res = run_user_systemctl(["is-active", "dekisugi-core"], timeout=3)
                    if res.stdout.strip() == "active":
                        self._last_core_running = True
                        GLib.idle_add(lambda: self._update_core_status_ui("running"))
                        GLib.idle_add(lambda: self._toast("⚠️ Service is already running"))
                        return
                except Exception:
                    pass

                if not self._preflight_active_config_test():
                    return

                GLib.idle_add(lambda: self._toast("⏳ Starting core service..."))
                try:
                    run_user_systemctl(["start", "dekisugi-core"], check=True, timeout=10)
                    time.sleep(1.2)
                    res = run_user_systemctl(["is-active", "dekisugi-core"], timeout=3)
                    if res.stdout.strip() == "active" or self._is_core_running():
                        self._last_core_running = True
                        GLib.idle_add(lambda: self._update_core_status_ui("running"))
                        GLib.idle_add(lambda: self._toast("▶ Core started successfully"))
                        self._schedule_post_start_refresh()
                    else:
                        self._last_core_running = False
                        GLib.idle_add(lambda: self._update_core_status_ui("stopped"))
                        j_res = subprocess.run(["journalctl", "--user", "-u", "dekisugi-core", "-n", "1", "--no-pager"], capture_output=True, text=True, timeout=3)
                        err = j_res.stdout.strip().split('\n')[-1] if j_res.stdout else "Unknown error"
                        if len(err) > 35: err = err[:32] + "..."
                        GLib.idle_add(lambda e=err: self._toast(f"❌ Start failed: {e}"))
                except Exception as e:
                    self._last_core_running = False
                    log_app_error("_on_start_engine", e)
                    GLib.idle_add(lambda: self._update_core_status_ui("stopped"))
                    err = str(e)
                    if len(err) > 35: err = err[:32] + "..."
                    GLib.idle_add(lambda m=err: self._toast(f"❌ Start failed: {m}"))
            finally:
                self._is_starting = False
                def _post():
                    if getattr(self, '_core_status', '') == "processing":
                        self._update_core_status_ui()
                    return False
                GLib.idle_add(_post)

        threading.Thread(target=run, daemon=True).start()

    def _on_restart_engine(self, btn):
        if getattr(self, '_is_restarting', False):
            return
        self._is_restarting = True
        self._user_stopping_or_restarting = True
        self._update_core_status_ui("processing")

        def run():
            try:
                if not self._preflight_active_config_test():
                    return

                GLib.idle_add(lambda: self._toast("⏳ Restarting core service..."))
                try:
                    graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=True)
                    self._cached_mihomo_pid = None
                    run_user_systemctl(["start", "dekisugi-core"], check=True, timeout=10)
                    time.sleep(1.2)
                    res = run_user_systemctl(["is-active", "dekisugi-core"], timeout=3)
                    if res.stdout.strip() == "active" or self._is_core_running():
                        self._last_core_running = True
                        GLib.idle_add(lambda: self._update_core_status_ui("running"))
                        GLib.idle_add(lambda: self._toast("🔄 Core restarted successfully"))
                        self._schedule_post_start_refresh()
                    else:
                        self._last_core_running = False
                        GLib.idle_add(lambda: self._update_core_status_ui("stopped"))
                        j_res = subprocess.run(["journalctl", "--user", "-u", "dekisugi-core", "-n", "1", "--no-pager"], capture_output=True, text=True, timeout=3)
                        err = j_res.stdout.strip().split('\n')[-1] if j_res.stdout else "Unknown error"
                        if len(err) > 35: err = err[:32] + "..."
                        GLib.idle_add(lambda e=err: self._toast(f"❌ Restart failed: {e}"))
                except Exception as e:
                    self._last_core_running = False
                    log_app_error("_on_restart_engine", e)
                    GLib.idle_add(lambda: self._update_core_status_ui("stopped"))
                    err = str(e)
                    if len(err) > 35: err = err[:32] + "..."
                    GLib.idle_add(lambda m=err: self._toast(f"❌ Restart failed: {m}"))
            finally:
                self._user_stopping_or_restarting = False
                self._is_restarting = False
                def _post():
                    if getattr(self, '_core_status', '') == "processing":
                        self._update_core_status_ui()
                    return False
                GLib.idle_add(_post)

        threading.Thread(target=run, daemon=True).start()

    def _on_stop_engine(self, btn):
        if getattr(self, '_is_stopping', False):
            return
        self._is_stopping = True
        self._user_stopping_or_restarting = True
        self._update_core_status_ui("processing")

        def run():
            try:
                GLib.idle_add(lambda: self._toast("⏳ Stopping core service..."))
                graceful_stop_core(skip_delayed_dns_flush=False, stop_systemd_service=True)
                self._cached_mihomo_pid = None
                self._last_core_running = False
                trim_memory()
                GLib.idle_add(lambda: self._update_core_status_ui("stopped"))
                GLib.idle_add(lambda: self._toast("⏹ Core stopped successfully (Direct mode)"))
            finally:
                self._user_stopping_or_restarting = False
                self._is_stopping = False
                def _post():
                    if getattr(self, '_core_status', '') == "processing":
                        self._update_core_status_ui()
                    return False
                GLib.idle_add(_post)

        threading.Thread(target=run, daemon=True).start()

    def _normalize_yaml_block_body(self, text, block_name):
        import textwrap
        lines = text.strip("\r\n").split("\n")
        # 1. 如果用户把顶级 key (如 dns: 或 hosts:) 一起粘贴进来了，自动剥离
        if lines and lines[0].strip() == f"{block_name}:":
            lines = lines[1:]

        # 2. 先使用 textwrap.dedent 处理基本的公共前导缩进
        raw_dedented = textwrap.dedent("\n".join(lines)).split("\n")

        # 3. 智能检测：用户复制整个区块并主动删除了 dns: 行时，下面内容很可能保留了原本的 2 空格前导缩进
        # 检查所有非注释、非空行，计算最小前导缩进量
        non_comment_indents = []
        for line in raw_dedented:
            s = line.strip()
            if s and not s.startswith("#"):
                indent = len(line) - len(line.lstrip(" "))
                non_comment_indents.append(indent)

        if non_comment_indents and min(non_comment_indents) >= 2:
            extra_indent = min(non_comment_indents)
            cleaned = []
            for line in raw_dedented:
                if line.startswith(" " * extra_indent):
                    cleaned.append(line[extra_indent:])
                else:
                    cleaned.append(line)
            raw_dedented = cleaned

        return "\n".join(raw_dedented)

    def _strip_yaml_block_header(self, raw_block, block_name):
        return self._normalize_yaml_block_body(raw_block, block_name)

    def _wrap_yaml_block_body(self, body_text, block_name):
        body_text = self._normalize_yaml_block_body(body_text, block_name)
        lines = body_text.strip("\r\n").split("\n")
        out = [f"{block_name}:"]
        for line in lines:
            if line.strip():
                out.append("  " + line)
            else:
                out.append("")
        return "\n".join(out) + "\n"

    def _extract_yaml_block(self, file_path, block_name, next_block_name):
        if not os.path.exists(file_path):
            return ""
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        m_start = re.search(rf'(?m)^{block_name}:\s*$', content)
        if not m_start:
            return ""
        start_pos = m_start.start()

        m_end = re.search(rf'(?m)^{next_block_name}:\s*$', content[start_pos:])
        if m_end:
            end_pos = start_pos + m_end.start()
            raw = content[start_pos:end_pos]
        else:
            raw = content[start_pos:]

        return self._strip_yaml_block_header(raw, block_name)

    def _save_yaml_block(self, file_path, block_name, next_block_name, user_body):
        if not os.path.exists(file_path):
            return
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        new_block = self._wrap_yaml_block_body(user_body, block_name)

        m_start = re.search(rf'(?m)^{block_name}:\s*$', content)
        if m_start:
            start_pos = m_start.start()
            m_end = re.search(rf'(?m)^{next_block_name}:\s*$', content[start_pos:])
            if m_end:
                end_pos = start_pos + m_end.start()
            else:
                end_pos = len(content)
            new_content = content[:start_pos] + new_block + content[end_pos:]
        else:
            m_next = re.search(rf'(?m)^{next_block_name}:\s*$', content)
            if m_next:
                insert_pos = m_next.start()
                new_content = content[:insert_pos] + new_block + content[insert_pos:]
            else:
                if not content.endswith("\n"):
                    content += "\n"
                new_content = content + new_block

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(new_content)

    def _on_edit_hosts(self, btn):
        yaml_file = os.path.join(self.config_dir, "config.yaml")
        initial_text = self._extract_yaml_block(yaml_file, "hosts", "dns")

        def restore_cb():
            raw = self.settings.get("OriginalHosts", "hosts:\n  services.googleapis.cn: services.googleapis.com")
            return self._strip_yaml_block_header(raw, "hosts")

        def save_cb(new_text, dialog=None):
            self._save_yaml_block(yaml_file, "hosts", "dns", new_text)
            if self.settings.get("RunMode", "enhanced") == "enhanced" and self._is_core_running():
                if dialog:
                    dialog.show_toast("⏳ Hot reloading Hosts...")
                def on_done(ok, msg):
                    if dialog:
                        if ok:
                            dialog.show_toast("✅ Saved and reloaded successfully")
                        else:
                            dialog.show_toast("⚠️ Saved, but hot reload failed")
                self._hot_reload_mihomo(yaml_file, on_success_msg="✅ Hosts reloaded successfully", callback=on_done, silent=True)
            else:
                if dialog:
                    dialog.show_toast("✅ Saved successfully")

        dialog = CodeEditorDialog(self, "Edit Hosts", initial_text, restore_cb, save_cb)
        dialog.run()
        dialog.destroy()

    def _on_edit_dns(self, btn):
        yaml_file = os.path.join(self.config_dir, "config.yaml")
        initial_text = self._extract_yaml_block(yaml_file, "dns", "proxies")

        def restore_cb():
            raw = self.settings.get("OriginalDns", "dns:\n")
            return self._strip_yaml_block_header(raw, "dns")

        def save_cb(new_text, dialog=None):
            self._save_yaml_block(yaml_file, "dns", "proxies", new_text)
            if self.settings.get("RunMode", "enhanced") == "enhanced" and self._is_core_running():
                if dialog:
                    dialog.show_toast("⏳ Hot reloading DNS...")
                def on_done(ok, msg):
                    if dialog:
                        if ok:
                            dialog.show_toast("✅ Saved and reloaded successfully")
                        else:
                            dialog.show_toast("⚠️ Saved, but hot reload failed")
                self._hot_reload_mihomo(yaml_file, on_success_msg="✅ DNS reloaded successfully", callback=on_done, silent=True)
            else:
                if dialog:
                    dialog.show_toast("✅ Saved successfully")

        dialog = CodeEditorDialog(self, "Edit DNS", initial_text, restore_cb, save_cb)
        dialog.run()
        dialog.destroy()

    def _on_restore_config(self, btn):
        choice = CenterMsgBox.show_ok_cancel(
            self,
            "确定要将增强配置文件 (config.yaml) 还原为出厂默认配置吗？\n"
            "当前保存的自定义订阅地址及修改将被覆盖（保留当前 TUN 开关状态）。\n\n"
            "Restore config.yaml to factory defaults? Custom subscription URLs will be overwritten (current TUN state preserved).",
            title="确认还原 / Confirm Restore",
            icon="warning",
        )
        if choice != "ok":
            return

        default_yaml = os.path.join(self.config_dir, "default.yaml")
        yaml_file = os.path.join(self.config_dir, "config.yaml")
        if not os.path.exists(default_yaml):
            self._toast("❌ default.yaml backup not found!")
            CenterMsgBox.show_error(self, "未找到出厂模板 config/default.yaml！\ndefault.yaml backup not found!")
            return

        try:
            with open(default_yaml, "r", encoding="utf-8") as f:
                content = f.read()
            tun_enabled = bool(self.settings.get("TunMode", False))
            content = update_yaml_tun_enable(content, tun_enabled, self.settings)
            with open(yaml_file, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)
            self._last_saved_urls = ["", "", ""]
            self.settings["urls"] = ["", "", ""]
            self._save_settings()
            self._sync_all_files_from_disk(force_overwrite=True)
            self._reload_enhanced_ui()
        except Exception as ex:
            log_app_error("_on_restore_config", ex)
            CenterMsgBox.show_error(self, f"还原失败：\n{ex}")
            return

        if self._is_core_running() and self.settings.get("RunMode", "enhanced") == "enhanced":
            def _reload_after_restore():
                ok, err = self._sync_clash_hot_reload(yaml_file, timeout=15)
                def _done():
                    if ok:
                        self._toast("✅ Config restored & reloaded")
                        if self._is_nodes_view_active():
                            self._load_nodes_data()
                        else:
                            self._release_nodes_widgets(clear_cache=True)
                        CenterMsgBox.show_info(
                            self,
                            "增强配置 (config.yaml) 已成功还原为出厂默认配置并已热重载生效！\n\n"
                            "config.yaml restored to factory defaults and hot-reloaded!",
                        )
                    else:
                        CenterMsgBox.show_warning(
                            self,
                            f"config.yaml 已还原为默认配置，但热重载未成功：\n{err}\n\n"
                            "config.yaml restored, but hot-reload failed.",
                        )
                    return False
                GLib.idle_add(_done)
            threading.Thread(target=_reload_after_restore, daemon=True).start()
        else:
            self._toast("✅ Config restored to default")
            CenterMsgBox.show_info(
                self,
                "增强配置 (config.yaml) 已成功还原为出厂默认配置！\n\n"
                "config.yaml restored to factory defaults!",
            )

    def _reload_enhanced_ui(self):
        urls = self._read_enhanced_urls_from_config()
        if hasattr(self, 'entry_url_main') and self.entry_url_main and len(urls) >= 1:
            self.entry_url_main.set_text(urls[0])
        if hasattr(self, 'entry_url_sub1') and self.entry_url_sub1 and len(urls) >= 2:
            self.entry_url_sub1.set_text(urls[1])
        if hasattr(self, 'entry_url_sub2') and self.entry_url_sub2 and len(urls) >= 3:
            self.entry_url_sub2.set_text(urls[2])
        if hasattr(self, '_gm_url_entries') and self._gm_url_entries:
            for idx, entry in enumerate(self._gm_url_entries):
                if idx < len(urls):
                    entry.set_text(urls[idx])

        yaml_file = os.path.join(self.config_dir, "config.yaml")
        if os.path.exists(yaml_file):
            with open(yaml_file, "r", encoding="utf-8") as f:
                content = f.read()
            match = re.search(r'(\n\s*tun:\s*\n(?:\s+.*\n)*?\s*enable:\s*)(true|false)', content, re.IGNORECASE)
            if match:
                is_enable = match.group(2).lower() == "true"
                self._safe_sync_tun_switches(is_enable)

    def _ensure_nm_permissions(self):
        target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
        has_file = os.path.exists(target) and os.access(target, os.W_OK)
        
        has_polkit = False
        try:
            # 检查当前进程是否已被允许免密重载 NetworkManager
            subprocess.run(["pkcheck", "--action-id", "org.freedesktop.NetworkManager.reload", "--process", str(os.getpid())], 
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            has_polkit = True
        except subprocess.CalledProcessError:
            pass

        if has_file and has_polkit:
            return True

        if is_game_mode_active():
            GLib.idle_add(lambda: CenterMsgBox.show_warning(
                self,
                "「禁用门户检测」需要一次性管理员授权（仅桌面模式可弹出授权框）。\n"
                "请先切回桌面模式点击授权一次，默认系统代理模式不受影响。\n\n"
                "Portal Bypass requires a one-time administrator authorization in Desktop Mode.\n"
                "Please switch to Desktop Mode to authorize once first; System Proxy mode still works normally.",
                title="需要桌面模式授权 / Desktop Authorization Required",
            ))
            return False

        if not check_user_password_set():
            GLib.idle_add(lambda: show_password_required_dialog(self, "禁用门户检测", "Portal Bypass"))
            return False

        # 清理之前的临时脚本（如果由于权限取消导致遗留）
        subprocess.run("rm -f /tmp/dekisugi_fixconn_*.sh", shell=True, stderr=subprocess.DEVNULL)

        # 使用 polkit 请求一次永久写入权限，仿照 TUN 模式
        GLib.idle_add(lambda: self._toast("⏳ 正在请求门户检测一次性授权... / Requesting Portal Bypass authorization (one-time)..."))
        helper = tempfile.mktemp(prefix="dekisugi_fixconn_", suffix=".sh")
        user = os.environ.get('USER')
        with open(helper, "w") as f:
            f.write(f"#!/bin/bash\n"
                    f"mkdir -p /etc/NetworkManager/conf.d\n"
                    f"touch {target}\n"
                    f"chown {user} {target}\n"
                    f"mkdir -p /etc/polkit-1/rules.d/ 2>/dev/null || true\n"
                    f"cat > /etc/polkit-1/rules.d/99-dekisugi-nm-reload.rules << 'EOFRULE'\n"
                    f"polkit.addRule(function(action, subject) {{\n"
                    f"    if (action.id == \"org.freedesktop.NetworkManager.reload\" && subject.user == \"{user}\") {{\n"
                    f"        return polkit.Result.YES;\n"
                    f"    }}\n"
                    f"}});\n"
                    f"EOFRULE\n")
        os.chmod(helper, 0o755)
        try:
            subprocess.run(["pkexec", "bash", helper], env=_clean_subprocess_env(), check=True)
            return True
        except subprocess.CalledProcessError:
            GLib.idle_add(lambda: self._toast("❌ 授权已取消或失败 / Authorization cancelled or failed"))
            return False
        finally:
            if os.path.exists(helper):
                os.remove(helper)

    def _is_portal_disabled(self):
        target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
        if not os.path.exists(target):
            return False
        try:
            with open(target, "r") as f:
                content = f.read()
                return "interval=0" in content or "uri=" in content
        except Exception:
            return False

    def _is_autostart_enabled(self):
        autostart_dir = os.path.expanduser("~/.config/autostart")
        desktop_file = os.path.join(autostart_dir, "dekisugi.desktop")
        wants_file = os.path.expanduser("~/.config/systemd/user/default.target.wants/dekisugi-core.service")
        if os.path.exists(wants_file):
            return True
        systemd_enabled = False
        try:
            res = run_user_systemctl(["is-enabled", "dekisugi-core"])
            if res.stdout.strip() == "enabled":
                systemd_enabled = True
        except Exception:
            pass
        return systemd_enabled or os.path.exists(desktop_file)

    def _update_portal_status_label(self, is_active):
        if hasattr(self, 'lbl_portal_status') and self.lbl_portal_status:
            if is_active == "processing":
                self.lbl_portal_status.set_markup("<span foreground='#F59E0B' weight='bold'>处理中...</span>\n<span foreground='#F59E0B' size='smaller'>Processing...</span>")
            elif is_active:
                self.lbl_portal_status.set_markup("<span foreground='#10B981' weight='bold'>已开启</span>\n<span foreground='#10B981' size='smaller'>Enabled</span>")
            else:
                self.lbl_portal_status.set_markup("<span foreground='#9CA3AF'>已关闭</span>\n<span foreground='#9CA3AF' size='smaller'>Disabled</span>")

    def _update_autostart_status_label(self, is_active):
        if hasattr(self, 'lbl_auto_status') and self.lbl_auto_status:
            if is_active == "processing":
                self.lbl_auto_status.set_markup("<span foreground='#F59E0B' weight='bold'>处理中...</span>\n<span foreground='#F59E0B' size='smaller'>Processing...</span>")
            elif is_active:
                self.lbl_auto_status.set_markup("<span foreground='#10B981' weight='bold'>已开启</span>\n<span foreground='#10B981' size='smaller'>Enabled</span>")
            else:
                self.lbl_auto_status.set_markup("<span foreground='#9CA3AF'>已关闭</span>\n<span foreground='#9CA3AF' size='smaller'>Disabled</span>")

    def _set_portal_switches_sensitive(self, sensitive: bool):
        if hasattr(self, 'portal_switch') and self.portal_switch:
            self.portal_switch.set_sensitive(sensitive)
            if hasattr(self.portal_switch, '_item_box') and self.portal_switch._item_box:
                self.portal_switch._item_box.set_sensitive(sensitive)
            if hasattr(self.portal_switch, '_lbl_zh') and self.portal_switch._lbl_zh:
                self.portal_switch._lbl_zh.set_text(self.portal_switch._orig_zh if sensitive else "处理中")
            if hasattr(self.portal_switch, '_lbl_en') and self.portal_switch._lbl_en:
                self.portal_switch._lbl_en.set_text(self.portal_switch._orig_en if sensitive else "processing")
        if hasattr(self, 'gm_portal_switch') and self.gm_portal_switch:
            ready = sensitive and self._is_nm_ready()
            self.gm_portal_switch.set_sensitive(ready)
            if hasattr(self.gm_portal_switch, '_card') and self.gm_portal_switch._card:
                self.gm_portal_switch._card.set_sensitive(ready)
            if hasattr(self.gm_portal_switch, '_lbl') and self.gm_portal_switch._lbl:
                self.gm_portal_switch._lbl.set_markup(_T("禁用门户检测") if sensitive else "<span foreground='#F59E0B'>处理中\nprocessing</span>")

    def _set_autostart_switches_sensitive(self, sensitive: bool):
        if hasattr(self, 'autostart_switch') and self.autostart_switch:
            self.autostart_switch.set_sensitive(sensitive)
            if hasattr(self.autostart_switch, '_item_box') and self.autostart_switch._item_box:
                self.autostart_switch._item_box.set_sensitive(sensitive)
            if hasattr(self.autostart_switch, '_lbl_zh') and self.autostart_switch._lbl_zh:
                self.autostart_switch._lbl_zh.set_text(self.autostart_switch._orig_zh if sensitive else "处理中")
            if hasattr(self.autostart_switch, '_lbl_en') and self.autostart_switch._lbl_en:
                self.autostart_switch._lbl_en.set_text(self.autostart_switch._orig_en if sensitive else "processing")
        if hasattr(self, 'gm_autostart_switch') and self.gm_autostart_switch:
            self.gm_autostart_switch.set_sensitive(sensitive)
            if hasattr(self.gm_autostart_switch, '_card') and self.gm_autostart_switch._card:
                self.gm_autostart_switch._card.set_sensitive(sensitive)
            if hasattr(self.gm_autostart_switch, '_lbl') and self.gm_autostart_switch._lbl:
                self.gm_autostart_switch._lbl.set_markup(_T("开机自启") if sensitive else "<span foreground='#F59E0B'>处理中\nprocessing</span>")

    def _safe_sync_portal_switches(self, is_active):
        self._portal_updating = True
        if hasattr(self, 'portal_switch') and self.portal_switch:
            self.portal_switch.set_active(is_active)
        if hasattr(self, 'gm_portal_switch') and self.gm_portal_switch:
            self.gm_portal_switch.set_active(is_active)
        self._update_portal_status_label(is_active)
        self._portal_updating = False

    def _safe_sync_autostart_switches(self, is_active):
        self._autostart_updating = True
        if hasattr(self, 'autostart_switch') and self.autostart_switch:
            self.autostart_switch.set_active(is_active)
        if hasattr(self, 'gm_autostart_switch') and self.gm_autostart_switch:
            self.gm_autostart_switch.set_active(is_active)
        self._update_autostart_status_label(is_active)
        self._autostart_updating = False

    def _on_portal_switch_toggled(self, switch, pspec):
        if getattr(self, "_portal_updating", False) or getattr(self, "_portal_busy", False):
            return
        self._portal_busy = True
        self._set_portal_switches_sensitive(False)
        self._update_portal_status_label("processing")
        is_disabled = switch.get_active()
        
        def run():
            try:
                if is_disabled:
                    if not self._ensure_nm_permissions():
                        GLib.idle_add(lambda: self._safe_sync_portal_switches(False))
                        return
                    target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
                    try:
                        with open(target, "w") as f:
                            f.write("[connectivity]\nuri=\ninterval=0\n")
                        subprocess.run(["nmcli", "general", "reload"], check=True)
                        GLib.idle_add(lambda: self._toast("✅ Network check disabled (fixed)"))
                        GLib.idle_add(lambda: self._safe_sync_portal_switches(True))
                    except Exception as e:
                        err_msg = str(e)
                        GLib.idle_add(lambda: self._toast(f"❌ Fix failed: {err_msg}"))
                        GLib.idle_add(lambda: self._safe_sync_portal_switches(False))
                else:
                    if not self._ensure_nm_permissions():
                        GLib.idle_add(lambda: self._safe_sync_portal_switches(True))
                        return
                    target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
                    try:
                        with open(target, "w") as f:
                            f.write("\n")
                        subprocess.run(["nmcli", "general", "reload"], check=True)
                        GLib.idle_add(lambda: self._toast("✅ Default network check restored"))
                        GLib.idle_add(lambda: self._safe_sync_portal_switches(False))
                    except Exception as e:
                        err_msg = str(e)
                        GLib.idle_add(lambda: self._toast(f"❌ Restore failed: {err_msg}"))
                        GLib.idle_add(lambda: self._safe_sync_portal_switches(True))
            finally:
                import time
                time.sleep(0.8)
                def unlock():
                    self._portal_busy = False
                    self._set_portal_switches_sensitive(True)
                GLib.idle_add(unlock)

        threading.Thread(target=run, daemon=True).start()

    def _on_autostart_switch_toggled(self, switch, pspec):
        if getattr(self, "_autostart_updating", False) or getattr(self, "_autostart_busy", False):
            return
        self._autostart_busy = True
        self._set_autostart_switches_sensitive(False)
        self._update_autostart_status_label("processing")
        is_enable = switch.get_active()
        
        def run():
            try:
                autostart_dir = os.path.expanduser("~/.config/autostart")
                desktop_file = os.path.join(autostart_dir, "dekisugi.desktop")
                if is_enable:
                    GLib.idle_add(lambda: self._toast("⏳ Enabling autostart..."))
                    try:
                        run_user_systemctl(["enable", "dekisugi-core"], check=True)
                    except Exception as e:
                        print(f"Failed to enable systemd service: {e}")
                    try:
                        os.makedirs(autostart_dir, exist_ok=True)
                        script_path = os.path.abspath(__file__)
                        content = f"""[Desktop Entry]
Type=Application
Name=Zashboard Dekisugi
Exec={sys.executable} {script_path} --minimized
Terminal=false
Icon={os.path.join(BASE_DIR, "dekisugi.png")}
OnlyShowIn=KDE;GNOME;X-Generic;
NotShowIn=gamescope;SteamOS;
"""
                        with open(desktop_file, "w", encoding="utf-8") as f:
                            f.write(content)
                        GLib.idle_add(lambda: self._toast("✅ Autostart enabled (Systemd + Tray)"))
                        GLib.idle_add(lambda: self._safe_sync_autostart_switches(True))
                    except Exception as e:
                        GLib.idle_add(lambda: self._toast(f"❌ Autostart failed: {e}"))
                        GLib.idle_add(lambda: self._safe_sync_autostart_switches(False))
                else:
                    GLib.idle_add(lambda: self._toast("⏳ Disabling autostart..."))
                    try:
                        run_user_systemctl(["disable", "dekisugi-core"])
                    except Exception as e:
                        print(f"Failed to disable systemd service: {e}")
                    if os.path.exists(desktop_file):
                        try:
                            os.remove(desktop_file)
                        except Exception as e:
                            print(f"Failed to remove desktop file: {e}")
                    GLib.idle_add(lambda: self._toast("🚫 Autostart disabled"))
                    GLib.idle_add(lambda: self._safe_sync_autostart_switches(False))
            finally:
                import time
                time.sleep(0.8)
                def unlock():
                    self._autostart_busy = False
                    self._set_autostart_switches_sensitive(True)
                GLib.idle_add(unlock)

        threading.Thread(target=run, daemon=True).start()

    def _on_fix_conn(self, btn=None):
        def run():
            if not self._ensure_nm_permissions():
                return
            target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
            try:
                with open(target, "w") as f:
                    f.write("[connectivity]\nuri=\ninterval=0\n")
                subprocess.run(["nmcli", "general", "reload"], check=True)
                GLib.idle_add(lambda: self._toast("✅ Network check fixed"))
                GLib.idle_add(lambda: self._safe_sync_portal_switches(True))
            except Exception as e:
                err_msg = str(e)
                GLib.idle_add(lambda: self._toast(f"❌ Fix failed: {err_msg}"))
        threading.Thread(target=run, daemon=True).start()

    def _on_restore_conn(self, btn=None):
        def run():
            if not self._ensure_nm_permissions():
                return
            target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
            try:
                with open(target, "w") as f:
                    f.write("\n")  # 清空文件即可恢复默认的 20-connectivity.conf 配置
                subprocess.run(["nmcli", "general", "reload"], check=True)
                GLib.idle_add(lambda: self._toast("✅ Default network check restored"))
                GLib.idle_add(lambda: self._safe_sync_portal_switches(False))
            except Exception as e:
                err_msg = str(e)
                GLib.idle_add(lambda: self._toast(f"❌ Restore failed: {err_msg}"))
        threading.Thread(target=run, daemon=True).start()

    def _on_enable_autostart(self, btn=None):
        def run():
            autostart_dir = os.path.expanduser("~/.config/autostart")
            desktop_file = os.path.join(autostart_dir, "dekisugi.desktop")
            
            systemd_enabled = False
            try:
                res = run_user_systemctl(["is-enabled", "dekisugi-core"])
                if res.stdout.strip() == "enabled":
                    systemd_enabled = True
            except Exception:
                pass
                
            if systemd_enabled or os.path.exists(desktop_file):
                GLib.idle_add(lambda: self._toast(f"⚠️ Autostart already enabled\n{desktop_file}"))
                GLib.idle_add(lambda: self._safe_sync_autostart_switches(True))
                return
                
            GLib.idle_add(lambda: self._toast("⏳ Enabling autostart..."))
            try:
                run_user_systemctl(["enable", "dekisugi-core"], check=True)
            except Exception as e:
                print(f"Failed to enable systemd service: {e}")

            os.makedirs(autostart_dir, exist_ok=True)
            
            script_path = os.path.abspath(__file__)
            content = f"""[Desktop Entry]
Type=Application
Name=Zashboard Dekisugi
Exec={sys.executable} {script_path} --minimized
Terminal=false
Icon={os.path.join(BASE_DIR, "dekisugi.png")}
"""
            with open(desktop_file, "w", encoding="utf-8") as f:
                f.write(content)
            
            import time
            time.sleep(0.5) # Give user a slight visual feedback delay
            GLib.idle_add(lambda: self._toast("✅ Autostart enabled (Systemd + Tray)"))
            GLib.idle_add(lambda: self._safe_sync_autostart_switches(True))
        threading.Thread(target=run, daemon=True).start()

    def _on_disable_autostart(self, btn=None):
        def run():
            autostart_dir = os.path.expanduser("~/.config/autostart")
            desktop_file = os.path.join(autostart_dir, "dekisugi.desktop")
            
            systemd_enabled = False
            try:
                res = run_user_systemctl(["is-enabled", "dekisugi-core"])
                if res.stdout.strip() == "enabled":
                    systemd_enabled = True
            except Exception:
                pass
                
            if not systemd_enabled and not os.path.exists(desktop_file):
                GLib.idle_add(lambda: self._toast("⚠️ No autostart entry to delete"))
                GLib.idle_add(lambda: self._safe_sync_autostart_switches(False))
                return
                
            GLib.idle_add(lambda: self._toast("⏳ Disabling autostart..."))
            import time
            time.sleep(0.5)
            try:
                run_user_systemctl(["disable", "dekisugi-core"])
            except Exception as e:
                print(f"Failed to disable systemd service: {e}")

            if os.path.exists(desktop_file):
                os.remove(desktop_file)
            GLib.idle_add(lambda: self._toast("🚫 Autostart disabled"))
            GLib.idle_add(lambda: self._safe_sync_autostart_switches(False))
        threading.Thread(target=run, daemon=True).start()

    # ============================================================
    #  托盘 (System Tray) 支持
    # ============================================================
    def init_tray(self):
        if not HAS_APPINDICATOR:
            print("System lacks AppIndicator3, tray disabled.")
            return

        self.indicator = appindicator.Indicator.new(
            "dekisugi-zashboard",
            os.path.join(BASE_DIR, "dekisugi.png"),
            appindicator.IndicatorCategory.APPLICATION_STATUS
        )
        self.indicator.set_status(appindicator.IndicatorStatus.ACTIVE)
        menu = self._build_tray_menu()
        self.indicator.set_menu(menu)

    def _make_tray_dot_pixbuf(self, fill_hex, border_hex, size=16):
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        cr = cairo.Context(surf)
        cx = size / 2.0
        cy = size / 2.0
        cr.arc(cx, cy, 5.0, 0, 2.0 * math.pi)
        cr.set_source_rgb(*_hex_to_rgb(fill_hex))
        cr.fill_preserve()
        cr.set_source_rgb(*_hex_to_rgb(border_hex))
        cr.set_line_width(0.9)
        cr.stroke()
        return Gdk.pixbuf_get_from_surface(surf, 0, 0, size, size)

    def _build_tray_menu(self):
        menu = Gtk.Menu()

        def _show_panel(_):
            self._cancel_hide_release_timer()
            # Wayland 下绕过焦点防窃取的终极 Trick：先彻底隐藏（Unmap），然后再重新显示
            self.hide()
            self.deiconify()
            self.set_keep_above(True)
            self.show_all()
            self.present()
            from gi.repository import GLib
            GLib.timeout_add(500, lambda: self.set_keep_above(False) or False)
            self._try_present_pending_core_compat_warning(from_foreground_show=True)
            if hasattr(self, "view_stack") and self.view_stack.get_visible_child_name() == "nodes":
                self._load_nodes_data()
                self._trigger_auto_proxy_delay_test(force=False)
            def _refresh_on_open():
                try:
                    self._schedule_live_metrics_refresh(self._is_core_running())
                    in_gm = self._is_in_gamemode()
                    GLib.idle_add(self._refresh_gamemode_entry_ui, in_gm)
                except Exception:
                    pass
            threading.Thread(target=_refresh_on_open, daemon=True).start()

        # 1. 最上方彩色状态指示项 (使用 RGBA PNG Pixbuf 并保持 sensitive=True，避免系统字体变灰或 Qt Disabled 去色)
        is_running = self._is_core_running()
        self._tray_dot_pixbufs = {
            "running": self._make_tray_dot_pixbuf("#42B86A", "#2E8B4E", 16),
            "processing": self._make_tray_dot_pixbuf("#E59A38", "#B8731E", 16),
            "stopped": self._make_tray_dot_pixbuf("#D94B5B", "#A63240", 16),
        }

        def _make_status_item(text, key):
            it = Gtk.ImageMenuItem(label=text)
            pb = self._tray_dot_pixbufs.get(key)
            if pb:
                it.set_image(Gtk.Image.new_from_pixbuf(pb))
            it.set_always_show_image(True)
            return it

        self.tray_status_running = _make_status_item("Started", "running")
        self.tray_status_processing = _make_status_item("Processing...", "processing")
        self.tray_status_stopped = _make_status_item("Stopped", "stopped")
        menu.append(self.tray_status_running)
        menu.append(self.tray_status_processing)
        menu.append(self.tray_status_stopped)

        menu.append(Gtk.SeparatorMenuItem())

        # 2. Panel (置于 WebUI 上方)
        item_panel = Gtk.MenuItem(label="Panel")
        item_panel.connect("activate", _show_panel)
        menu.append(item_panel)

        # 3. WebUI
        item_webui = Gtk.MenuItem(label="WebUI")
        item_webui.connect("activate", lambda _: self._on_open_panel(None))
        menu.append(item_webui)

        menu.append(Gtk.SeparatorMenuItem())

        # 4. 条件展示核心启停操作 (停止态显示 Start，运行态显示 Restart + Stop)
        self.tray_item_start = Gtk.MenuItem(label="Start")
        self.tray_item_start.connect("activate", lambda _: self._on_start_engine(None))
        menu.append(self.tray_item_start)

        self.tray_item_restart = Gtk.MenuItem(label="Restart")
        self.tray_item_restart.connect("activate", lambda _: self._on_restart_engine(None))
        menu.append(self.tray_item_restart)

        self.tray_item_stop = Gtk.MenuItem(label="Stop")
        self.tray_item_stop.connect("activate", lambda _: self._on_stop_engine(None))
        menu.append(self.tray_item_stop)

        menu.append(Gtk.SeparatorMenuItem())

        item_quit = Gtk.MenuItem(label="Exit")
        item_quit.connect("activate", lambda _: self._on_quit_app())
        menu.append(item_quit)

        menu.show_all()
        cur_status = getattr(self, "_core_status", "running" if is_running else "stopped")
        self.tray_status_running.set_visible(cur_status == "running")
        self.tray_status_processing.set_visible(cur_status == "processing")
        self.tray_status_stopped.set_visible(cur_status not in ("running", "processing"))
        self.tray_item_start.set_visible(not is_running)
        self.tray_item_restart.set_visible(is_running)
        self.tray_item_stop.set_visible(is_running)
        return menu






def _is_gamemode_env(env_dict):
    return (
        env_dict.get("XDG_CURRENT_DESKTOP") == "gamescope"
        or env_dict.get("SteamTenfoot") == "1"
        or env_dict.get("DEKISUGI_TEST_GAMEMODE") == "1"
    )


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
            while time.monotonic() < deadline and os.path.exists(f"/proc/{pid}"):
                time.sleep(0.05)
            if os.path.exists(f"/proc/{pid}"):
                os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, FileNotFoundError, PermissionError, OSError):
            pass

def main():
    cleanup_leftover_update_artifacts()

    parser = argparse.ArgumentParser(description="dekisugi")
    parser.add_argument("--start", action="store_true", help="Start the proxy engine")
    parser.add_argument("--start-foreground", action="store_true", help="Start the proxy engine in foreground")
    parser.add_argument("--stop", action="store_true", help="Stop the proxy engine")
    parser.add_argument("--update", action="store_true", help="Update and wash config from URL")
    parser.add_argument("--pull-native", action="store_true", help="Pull native config")
    parser.add_argument("--minimized", action="store_true", help="Start in background")
    parser.add_argument("--gamemode", "--game-mode", dest="gamemode", action="store_true", help="Launch in Steam Deck Game Mode UI")
    
    args = parser.parse_args()
    if args.gamemode:
        os.environ["DEKISUGI_TEST_GAMEMODE"] = "1"
    
    if args.update:
        settings = load_settings_global()
        url = settings.get("urls", [""])[0]
        if url and download_and_wash_config(url, "config.yaml"):
            sys.exit(0)
        sys.exit(1)
    elif args.pull_native:
        settings = load_settings_global()
        url = settings.get("NativeUrl", "")
        if url and download_and_wash_config(url, "original.yaml"):
            sys.exit(0)
        sys.exit(1)
        
    if args.stop:
        stop_daemon_global()
        return
    elif args.start:
        start_daemon_global()
        return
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
        
    kill_old_gui()

    systemd_dir = os.path.expanduser("~/.config/systemd/user")
    os.makedirs(systemd_dir, exist_ok=True)
    service_file = os.path.join(systemd_dir, "dekisugi-core.service")
    service_content = f"""[Unit]
Description=Dekisugi Proxy Core
After=network.target
Before=graphical-session-pre.target gamescope-session.target

[Service]
Type=notify
NotifyAccess=all
TimeoutStartSec=15
Environment=MALLOC_ARENA_MAX=2
ExecStart={sys.executable} {os.path.abspath(__file__)} --start-foreground
ExecStop={sys.executable} {os.path.abspath(__file__)} --stop
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
"""
    if not os.path.exists(service_file) or open(service_file).read() != service_content:
        with open(service_file, "w") as f:
            f.write(service_content)
        run_user_systemctl(["daemon-reload"])

    is_game_mode = is_game_mode_active()

    if is_game_mode and args.minimized:
        # 游戏模式下无系统托盘，禁止静默后台运行以防阻碍 Steam 调度
        sys.exit(0)

    ensure_mihomo_executable(BASE_DIR)
    sync_desktop_and_menu_shortcuts(BASE_DIR)

    Gtk.Window.set_default_icon_from_file(os.path.join(BASE_DIR, "dekisugi.png"))
    GLib.set_prgname('Dekisugi')

    # 游戏模式下作为独立进程运行（避免 D-Bus 单实例接管导致 Steam 启动状态丢失与反复转圈）
    if is_game_mode:
        app = Gtk.Application(application_id=None)
    else:
        app = Gtk.Application(application_id='xyz.dekisugi.app')
    
    def on_activate(app):
        windows = app.get_windows()
        if not windows:
            win = DekisugiWindow(minimized=args.minimized)
            app.add_window(win)
            if args.minimized:
                win._ensure_core_ready_bg()
            else:
                win.show_all()
                win.deiconify()
                win.set_keep_above(True)
                win.present()
                GLib.timeout_add(500, lambda: win.set_keep_above(False) or False)
        else:
            win = windows[0]
            win._cancel_hide_release_timer()
            win.deiconify()
            win.set_keep_above(True)
            win.show_all()
            win.present()
            win._try_present_pending_core_compat_warning(from_foreground_show=True)
            if hasattr(win, "view_stack") and win.view_stack.get_visible_child_name() == "nodes":
                win._load_nodes_data()
                win._trigger_auto_proxy_delay_test(force=False)
            threading.Thread(target=lambda: GLib.idle_add(win._refresh_gamemode_entry_ui, win._is_in_gamemode()), daemon=True).start()
            GLib.timeout_add(500, lambda: win.set_keep_above(False) or False)

    app.connect("activate", on_activate)
    app.run(None)

if __name__ == "__main__":
    main()
