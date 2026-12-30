"""Dekisugi module: steam/vdf_shortcuts.py."""

import glob
import os
import shutil
import signal
import sys
import time


_GAMESCOPE_SESSION_BINS = (
    "gamescope-session",
    "gamescope-session-plus",
    "steamos-session-select",
    "steamos-add-to-steam",
)
_DEFAULT_BIN_DIRS = ("/usr/bin", "/usr/local/bin", "/bin")


def is_gamescope_session_supported(
    env=None,
    wayland_sessions_dir="/usr/share/wayland-sessions",
    bin_dirs=_DEFAULT_BIN_DIRS,
) -> bool:
    """Return True only on SteamOS/Bazzite-style Gamescope session environments (pure stdlib)."""
    eff_env = os.environ if env is None else env
    if eff_env.get("XDG_CURRENT_DESKTOP") == "gamescope" or eff_env.get("DEKISUGI_TEST_GAMEMODE") == "1":
        return True
    for marker in _GAMESCOPE_SESSION_BINS:
        for d in bin_dirs:
            candidate = os.path.join(d, marker)
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return True
        if bin_dirs == _DEFAULT_BIN_DIRS and shutil.which(marker):
            return True
    if wayland_sessions_dir and glob.glob(os.path.join(wayland_sessions_dir, "gamescope-session*.desktop")):
        return True
    return False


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


def _is_pid_alive_and_not_zombie(pid: int) -> bool:
    """Return True if /proc/<pid>/status exists and the process is not a zombie."""
    try:
        with open(f"/proc/{pid}/status", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("State:"):
                    return not line.split(":", 1)[1].strip().startswith("Z")
        return True
    except (FileNotFoundError, ProcessLookupError, OSError):
        return False


def _pid_holds_path(pid: int, target_real: str) -> bool:
    """Return True if any open FD symlink of pid resolves to target_real."""
    fd_dir = f"/proc/{pid}/fd"
    try:
        for fd in os.listdir(fd_dir):
            try:
                if os.path.realpath(os.readlink(os.path.join(fd_dir, fd))) == target_real:
                    return True
            except OSError:
                pass
    except OSError:
        pass
    return False


def _get_running_steam_master_pid(steam_dir=None):
    """Return the master Steam client PID via ~/.steam/steam.pid & steam.pipe (matches steam.sh)."""
    base = steam_dir if steam_dir is not None else os.path.expanduser("~/.steam")
    pid_file = os.path.join(base, "steam.pid")
    pipe_path = os.path.join(base, "steam.pipe")

    if os.path.exists(pipe_path):
        pipe_real = os.path.realpath(pipe_path)
        if os.path.exists(pid_file):
            try:
                with open(pid_file, "r", encoding="utf-8", errors="ignore") as f:
                    pid = int((f.read() or "").strip())
                if pid > 0 and _is_pid_alive_and_not_zombie(pid) and _pid_holds_path(pid, pipe_real):
                    return pid
            except (OSError, ValueError):
                pass
        my_pid = os.getpid()
        try:
            for entry in os.listdir("/proc"):
                if not entry.isdigit():
                    continue
                pid = int(entry)
                if pid == my_pid:
                    continue
                if _is_pid_alive_and_not_zombie(pid) and _pid_holds_path(pid, pipe_real):
                    return pid
        except OSError:
            pass
        return None

    # Fallback only when steam.pipe does not exist: match steam client excluding -shutdown helpers.
    try:
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            pid = int(entry)
            if not _is_pid_alive_and_not_zombie(pid):
                continue
            try:
                with open(f"/proc/{pid}/comm", "r", encoding="utf-8", errors="ignore") as f:
                    if f.read().strip() != "steam":
                        continue
                with open(f"/proc/{pid}/cmdline", "rb") as cf:
                    cmdline = cf.read().decode("utf-8", errors="ignore")
                if "-shutdown" in cmdline:
                    continue
                return pid
            except OSError:
                pass
    except OSError:
        pass
    return None


def _is_steam_client_running() -> bool:
    """Check via Valve's steam.pid/steam.pipe contract whether a real Steam client is running."""
    return _get_running_steam_master_pid() is not None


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
        "LaunchOptions": f'"{script_path}" --gamemode',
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
    target_opts = f'"{script_path}" --gamemode'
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


def _remove_shortcut_from_vdf(config_dir: str) -> list:
    """Remove Dekisugi entries from shortcuts.vdf and clean their 5 grid PNGs; return removed appids."""
    vdf_path = os.path.join(config_dir, "shortcuts.vdf")
    if not os.path.exists(vdf_path):
        return []
    with open(vdf_path, "rb") as f:
        entries = _parse_shortcuts_vdf(f.read())
    kept = []
    removed_appids = []
    for entry in entries:
        if _is_dekisugi_shortcut(entry):
            appid = entry.get("appid")
            if not isinstance(appid, int) or appid <= 0:
                appid = _compute_steam_shortcut_appid(
                    str(entry.get("Exe") or ""),
                    str(entry.get("AppName") or entry.get("appname") or "Dekisugi"),
                )
            removed_appids.append(int(appid) & 0xFFFFFFFF)
        else:
            kept.append(entry)
    if not removed_appids:
        return []
    tmp_path = f"{vdf_path}.tmp.{os.getpid()}"
    with open(tmp_path, "wb") as f:
        f.write(_serialize_shortcuts_vdf(kept))
    os.replace(tmp_path, vdf_path)

    grid_dir = os.path.join(config_dir, "grid")
    for appid in removed_appids:
        for suffix in ("p.png", ".png", "_hero.png", "_logo.png", "_icon.png"):
            art_path = os.path.join(grid_dir, f"{appid}{suffix}")
            try:
                os.remove(art_path)
            except FileNotFoundError:
                pass
    return removed_appids


def _shutdown_steam_client_gracefully(timeout_sec: float = 12.0) -> bool:
    """Send SIGTERM to the running Steam master PID and wait for clean exit (never SIGKILL or respawn)."""
    master_pid = _get_running_steam_master_pid()
    if master_pid is None:
        return True
    try:
        os.kill(master_pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except PermissionError:
        return False
    deadline = time.monotonic() + max(0.5, float(timeout_sec))
    while time.monotonic() < deadline:
        if _get_running_steam_master_pid() is None:
            time.sleep(0.3)
            return True
        time.sleep(0.25)
    return _get_running_steam_master_pid() is None
