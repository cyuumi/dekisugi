"""Dekisugi module: core/compat.py."""

import os
import platform
import re
import struct
import subprocess
import threading

from dekisugi_app.common.constants import BASE_DIR, _clean_subprocess_env, log_app_error
from dekisugi_app.core.yaml_config import extract_core_error_message

_CORE_COMPAT_LOCK = threading.Lock()


_CORE_COMPAT_CACHE = {"path": "", "mtime_ns": -1, "size": -1, "result": None}


def get_host_arch_tag():
    """Return normalized host CPU architecture tag ('amd64' or 'arm64')."""
    mach = (platform.machine() or "").strip().lower()
    if mach in ("aarch64", "arm64", "armv8l", "armv8b"):
        return "arm64"
    if mach in ("x86_64", "amd64", "x64"):
        return "amd64"
    return mach or "amd64"


def detect_elf_machine(exe_path):
    """Return normalized ELF e_machine architecture ('amd64', 'arm64', or '')."""
    if not exe_path or not os.path.isfile(exe_path):
        return ""
    try:
        with open(exe_path, "rb") as f:
            hdr = f.read(20)
        if len(hdr) < 20 or hdr[:4] != b"\x7fELF":
            return ""
        ei_data = hdr[5]
        endian = "<" if ei_data == 1 else (">" if ei_data == 2 else "")
        if not endian:
            return ""
        e_machine = struct.unpack(endian + "H", hdr[18:20])[0]
        if e_machine == 62:
            return "amd64"
        if e_machine == 183:
            return "arm64"
        return ""
    except Exception:
        return ""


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
    host_arch = get_host_arch_tag()
    bin_arch = detect_elf_machine(bin_path)
    if host_arch in ("amd64", "arm64") and bin_arch in ("amd64", "arm64") and bin_arch != host_arch:
        return {
            "is_compatible": False,
            "core_goamd64": bin_arch,
            "reason_code": "arch_mismatch",
            "detail_message": f"Host={host_arch} Binary={bin_arch}",
        }
    if host_arch != "amd64":
        return {
            "is_compatible": True,
            "core_goamd64": bin_arch or host_arch,
            "reason_code": "compat_core",
            "detail_message": "",
        }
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
    if (compat or {}).get("reason_code") == "arch_mismatch":
        detail = (compat or {}).get("detail_message") or ""
        host_arch = get_host_arch_tag()
        bin_arch = (compat or {}).get("core_goamd64") or "unknown"
        return (
            f"当前设备架构（{host_arch}）与内置内核架构（{bin_arch}）不匹配，代理核心无法运行。\n"
            f"{detail}\n\n"
            f"请前往发布页下载对应架构的安装包（dekisugi-linux-{host_arch}-*.tar.gz）。\n\n"
            f"是否立即在浏览器中打开发布页？\n\n"
            f"Bundled core architecture ({bin_arch}) does not match this device ({host_arch}).\n"
            f"Please download dekisugi-linux-{host_arch}-*.tar.gz from GitHub Releases.\n"
            f"Open the Releases download page now?"
        )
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
    if (compat or {}).get("reason_code") == "arch_mismatch":
        host_arch = get_host_arch_tag()
        bin_arch = (compat or {}).get("core_goamd64") or "unknown"
        return (
            f"当前设备架构（{host_arch}）与内置内核架构（{bin_arch}）不匹配，代理核心无法运行。\n"
            f"请前往发布页下载 dekisugi-linux-{host_arch}-*.tar.gz。\n\n"
            f"Bundled core architecture ({bin_arch}) does not match this device ({host_arch}).\n"
            f"Please download dekisugi-linux-{host_arch}-*.tar.gz from GitHub Releases."
        )
    arch = (compat or {}).get("core_goamd64") or "v3"
    return (
        f"当前设备 CPU 不支持标准版内核所需的指令集（GOAMD64={arch} / AVX2），代理核心无法运行。\n"
        f"请前往发布页下载兼容版（GOAMD64=v1 无 AVX2 内核）。\n\n"
        f"Your CPU does not support the instruction set required by the Standard core (GOAMD64={arch} / AVX2).\n"
        f"Please download the Compatible build (GOAMD64=v1) from GitHub Releases."
    )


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
