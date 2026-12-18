"""Dekisugi module: steam/vdf_shortcuts.py."""

import os
import sys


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
