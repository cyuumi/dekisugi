"""In-app updater with SHA-256 verification and atomic rollback."""

from dataclasses import dataclass
from enum import IntEnum
import hashlib
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from dekisugi_app.common.constants import APP_VERSION, BASE_DIR, MAIN_SCRIPT, format_http_error, log_app_error
from dekisugi_app.common.system_linux import CORE_LIFECYCLE_LOCK, _is_core_process_alive, run_user_systemctl
from dekisugi_app.core.clash_api import _http_request_with_fallback
from dekisugi_app.core.compat import check_core_cpu_compatibility, detect_core_goamd64, get_host_arch_tag, is_cpu_avx2_supported
from dekisugi_app.core.lifecycle import graceful_stop_core
from dekisugi_app.core.yaml_config import (
    apply_subscription_slots_state,
    extract_external_controller_from_yaml,
    extract_secret_from_yaml,
    extract_subscription_urls,
    get_configured_proxy_port,
    is_tun_enabled_in_yaml,
    update_yaml_external_controller,
    update_yaml_secret,
    update_yaml_tun_enable,
)


class UpdateInstallMode(IntEnum):
    CANCEL = 0
    PANEL_ONLY = 1
    FULL_BUNDLE = 2


@dataclass(frozen=True)
class DownloadRoute:
    url: str
    label: str
    proxy_address: str = ""
    force_direct: bool = False


SLOW_SWITCH_WARMUP_SEC = 6.0
SLOW_SWITCH_MIN_BYTES_PER_SEC = 81920.0  # 80 KB/s
SLOW_SWITCH_SKIP_RATIO = 0.85
MAX_RANGE_RESUMES = 4

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_CONTENT_RANGE_RE = re.compile(r"^bytes\s+(\d+)-(\d+)/(\d+|\*)$", re.IGNORECASE)
_PANEL_NAME_RE = re.compile(r"(?:^|[-_.])(panel|lite|light)(?:[-_.]|$)", re.IGNORECASE)
_COMPAT_NAME_RE = re.compile(r"(?:^|[-_.])(compatible|compat|no[-_]?avx\d*|goamd64[-_]?v1|v1(?!\.\d))(?:[-_.]|$)", re.IGNORECASE)
_ARM64_NAME_RE = re.compile(r"(?:^|[-_.])(arm64|aarch64)(?:[-_.]|$)", re.IGNORECASE)
_AMD64_NAME_RE = re.compile(r"(?:^|[-_.])(amd64|x86_64|x64)(?:[-_.]|$)", re.IGNORECASE)


def _make_tls12_context():
    ctx = ssl.create_default_context()
    if hasattr(ssl, "TLSVersion"):
        try:
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        except Exception:
            pass
    return ctx


def _compute_file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def _format_speed(bytes_per_sec):
    bps = max(0.0, float(bytes_per_sec or 0.0))
    if bps >= 1024.0 * 1024.0:
        return f"{bps / (1024.0 * 1024.0):.1f} MB/s"
    return f"{bps / 1024.0:.0f} KB/s"


def _strip_archive_exts(name):
    low = (name or "").lower()
    for ext in (".tar.gz", ".tgz", ".zip"):
        if low.endswith(ext):
            return name[: -len(ext)]
    return os.path.splitext(name or "")[0]


_PROVENANCE_SPLIT_RE = re.compile(
    r"(?:(?:^|\n)[ \t]*---+[ \t]*\n+[ \t\n]*|(?<=\n)|^)#{1,6}[ \t]*Open-Source Build Provenance\b.*",
    re.IGNORECASE | re.DOTALL,
)
_MD_LINK_RE = re.compile(r"\[([^\[\]]+)\]\([^)\s]+(?:\s+\"[^\"]*\")?\)")
_MD_INLINE_RE = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`")
_MD_CODE_RE = re.compile(r"`([^`]+)`")
_MD_HEADING_RE = re.compile(r"^#{1,6}[ \t]+(.*)$")
_MD_BULLET_RE = re.compile(r"^([ \t]*)[-*•][ \t]+(.*)$")
_MD_QUOTE_RE = re.compile(r"^>[ \t]?(.*)$")


def extract_display_changelog(raw_notes):
    """Normalize line endings and strip trailing build provenance checksum tables."""
    text = (raw_notes or "").replace("\r\n", "\n").replace("\r", "\n")
    text = _PROVENANCE_SPLIT_RE.sub("", text).strip()
    if not text:
        return "- 问题修复与稳定性提升 / Bug fixes and stability improvements."
    return text


def parse_changelog_inline(text):
    """Unwrap Markdown links and tokenize **bold** and `code` spans cleanly."""
    cleaned = _MD_LINK_RE.sub(r"\1", text or "")
    runs = []
    pos = 0
    for m in _MD_INLINE_RE.finditer(cleaned):
        if m.start() > pos:
            runs.append(("text", cleaned[pos : m.start()]))
        if m.group(1) is not None:
            inner = m.group(1)
            ipos = 0
            for cm in _MD_CODE_RE.finditer(inner):
                if cm.start() > ipos:
                    runs.append(("bold", inner[ipos : cm.start()]))
                runs.append(("bold_code", cm.group(1)))
                ipos = cm.end()
            if ipos < len(inner):
                runs.append(("bold", inner[ipos:]))
        else:
            runs.append(("code", m.group(2)))
        pos = m.end()
    if pos < len(cleaned):
        runs.append(("text", cleaned[pos:]))
    return runs


def parse_changelog_blocks(raw_notes):
    """Parse release notes into structured (block_type, level, inline_runs) tuples."""
    text = extract_display_changelog(raw_notes)
    blocks = []
    for raw_line in text.split("\n"):
        if not raw_line.strip():
            if blocks and blocks[-1][0] != "blank":
                blocks.append(("blank", 0, []))
            continue
        hm = _MD_HEADING_RE.match(raw_line.strip())
        if hm:
            blocks.append(("heading", len(raw_line.lstrip()) - len(raw_line.lstrip().lstrip("#")), parse_changelog_inline(hm.group(1).strip())))
            continue
        bm = _MD_BULLET_RE.match(raw_line)
        if bm:
            indent_len = len(bm.group(1).replace("\t", "  "))
            level = 1 if indent_len >= 2 else 0
            blocks.append(("bullet", level, parse_changelog_inline(bm.group(2).strip())))
            continue
        qm = _MD_QUOTE_RE.match(raw_line.lstrip())
        if qm:
            blocks.append(("quote", 0, parse_changelog_inline(qm.group(1).strip())))
            continue
        blocks.append(("paragraph", 0, parse_changelog_inline(raw_line.strip())))
    while blocks and blocks[-1][0] == "blank":
        blocks.pop()
    return blocks


class UpdateService:
    """In-app self-updater with multi-arch (amd64 / amd64-compatible / arm64) selection, SHA-256 Fail-Closed, and atomic rollback."""

    RELEASES_PAGE_URL = "https://github.com/cyuumi/dekisugi/releases/latest"

    @staticmethod
    def get_host_arch_tag():
        return get_host_arch_tag()

    @staticmethod
    def is_cpu_avx2_supported():
        return is_cpu_avx2_supported()

    @staticmethod
    def should_prefer_compatible_package(base_dir=BASE_DIR):
        if get_host_arch_tag() != "amd64":
            return False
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
        nums = [int(x) for x in re.findall(r"\d+", str(ver_str or "0"))]
        while len(nums) < 3:
            nums.append(0)
        return tuple(nums[:4])

    @staticmethod
    def is_valid_elf_binary(path):
        """Return True if path is > 100 KB and begins with ELF magic bytes."""
        if not path or not os.path.isfile(path):
            return False
        try:
            if os.path.getsize(path) <= 102400:
                return False
            with open(path, "rb") as f:
                hdr = f.read(4)
            return hdr == b"\x7fELF"
        except Exception:
            return False

    @staticmethod
    def verify_file_sha256(path, expected):
        """Strict Fail-Closed SHA-256 verification requiring a 64-hex expected digest."""
        if not path or not os.path.isfile(path):
            return False
        clean = str(expected or "").strip().lower()
        if not _SHA256_RE.match(clean):
            return False
        try:
            return _compute_file_sha256(path) == clean
        except Exception:
            return False

    @staticmethod
    def select_release_assets(assets, prefer_compatible, target_arch=None):
        """Split release assets into (full_asset, panel_asset) for Linux matching target_arch."""
        arch = str(target_arch or get_host_arch_tag() or "amd64").strip().lower()
        if arch in ("aarch64", "arm64", "armv8l", "armv8b"):
            arch = "arm64"
        elif arch in ("x86_64", "amd64", "x64"):
            arch = "amd64"

        panel_assets = []
        compat_assets = []
        std_assets = []

        for a in assets or []:
            if not isinstance(a, dict):
                continue
            name = str(a.get("name") or "")
            url = str(a.get("browser_download_url") or "")
            if not name or not url:
                continue
            low = name.lower()
            if not (low.endswith(".tar.gz") or low.endswith(".tgz") or low.endswith(".zip")):
                continue
            if "win" in low and "linux" not in low:
                continue

            base_name = _strip_archive_exts(name)
            is_panel = bool(_PANEL_NAME_RE.search(base_name))
            is_arm64 = bool(_ARM64_NAME_RE.search(base_name))
            is_amd64 = bool(_AMD64_NAME_RE.search(base_name))

            score = 0
            if "linux" in low:
                score += 40
            if arch == "arm64":
                if is_amd64 or (not is_panel and not is_arm64):
                    continue
                if is_arm64:
                    score += 20
            elif arch == "amd64":
                if is_arm64:
                    continue
                if is_amd64:
                    score += 20
            if low.endswith((".tar.gz", ".tgz")):
                score += 5

            if is_panel:
                panel_assets.append((score, a))
            elif _COMPAT_NAME_RE.search(base_name):
                compat_assets.append((score, a))
            else:
                std_assets.append((score, a))

        panel_assets.sort(key=lambda x: x[0], reverse=True)
        compat_assets.sort(key=lambda x: x[0], reverse=True)
        std_assets.sort(key=lambda x: x[0], reverse=True)

        panel_asset = panel_assets[0][1] if panel_assets else None
        if arch == "arm64":
            full_asset = std_assets[0][1] if std_assets else None
        elif prefer_compatible:
            full_asset = compat_assets[0][1] if compat_assets else None
        else:
            full_asset = std_assets[0][1] if std_assets else None
        return full_asset, panel_asset

    @classmethod
    def _select_best_asset(cls, assets, avx2_supported):
        full_asset, _panel_asset = cls.select_release_assets(assets, prefer_compatible=(not avx2_supported))
        return full_asset

    @classmethod
    def can_use_local_panel_update(cls, panel_url, panel_sha, base_dir=BASE_DIR):
        """Return True iff _panel update has a valid SHA-256 and local core + Zashboard are intact."""
        if not panel_url or not _SHA256_RE.match(str(panel_sha or "").strip()):
            return False
        try:
            bin_path = os.path.join(base_dir, "bin", "mihomo")
            if not cls.is_valid_elf_binary(bin_path):
                return False
            zash_index = os.path.join(base_dir, "config", "Web", "Zash", "index.html")
            if not os.path.isfile(zash_index):
                return False
            compat = check_core_cpu_compatibility(base_dir, force_refresh=False)
            if compat and not compat.get("is_compatible", True):
                return False
            return True
        except Exception:
            return False

    @staticmethod
    def resolve_active_local_proxy_address(base_dir=BASE_DIR, timeout_sec=0.25):
        """Dynamically probe active mixed-port (honoring overrides/ports.yaml) via 250ms TCP connect."""
        try:
            if not _is_core_process_alive(base_dir):
                return ""
            port = int(get_configured_proxy_port(base_dir))
            if port <= 0 or port > 65535:
                return ""
            with socket.create_connection(("127.0.0.1", port), timeout=timeout_sec):
                return f"http://127.0.0.1:{port}"
        except Exception:
            return ""

    @staticmethod
    def build_download_routes(download_url, expected_sha256, local_proxy_address=""):
        """Order routes: LocalProxy -> Direct/SysProxy -> MirrorDirect -> MirrorProxy (mirror only w/ valid SHA-256)."""
        routes = []
        url = str(download_url or "").strip()
        if not url:
            return routes
        parsed = urllib.parse.urlparse(url)
        if parsed.hostname in ("127.0.0.1", "localhost", "::1"):
            routes.append(DownloadRoute(url=url, label="本地直连 / Local Direct", proxy_address="", force_direct=True))
            return routes

        proxy = str(local_proxy_address or "").strip()
        proxy_hp = ""
        if proxy:
            try:
                up = urllib.parse.urlparse(proxy)
                proxy_hp = f"{up.hostname}:{up.port}" if up.port else (up.hostname or proxy)
            except Exception:
                proxy_hp = proxy
            routes.append(DownloadRoute(url=url, label=f"本地代理 / Proxy {proxy_hp}", proxy_address=proxy, force_direct=False))

        routes.append(DownloadRoute(url=url, label="直连或系统代理 / Direct / SysProxy", proxy_address="", force_direct=False))

        clean_sha = str(expected_sha256 or "").strip()
        if _SHA256_RE.match(clean_sha) and "ghfast.top" not in url.lower():
            mirror_url = "https://ghfast.top/" + url
            routes.append(DownloadRoute(url=mirror_url, label="镜像直连 / Mirror Direct", proxy_address="", force_direct=True))
            if proxy:
                routes.append(DownloadRoute(url=mirror_url, label=f"镜像代理 / Mirror Proxy {proxy_hp}", proxy_address=proxy, force_direct=False))
        return routes

    @staticmethod
    def should_trigger_slow_speed_switch(elapsed_sec, window_bytes_per_sec, total_read, total_bytes, has_more_routes):
        """Trigger failover after 6s warmup if sliding speed < 80 KB/s, progress < 85%, and another route exists."""
        if not has_more_routes:
            return False
        if float(elapsed_sec) < SLOW_SWITCH_WARMUP_SEC:
            return False
        if total_bytes > 0 and (float(total_read) / float(total_bytes)) >= SLOW_SWITCH_SKIP_RATIO:
            return False
        return float(window_bytes_per_sec) < SLOW_SWITCH_MIN_BYTES_PER_SEC

    @classmethod
    def replace_file_safely_with_rollback(cls, src_file, target_path, is_critical=False, _move_fn=None):
        """Stage .new -> backup .old -> atomic os.replace -> rollback .old on any error.

        Returns (ok, error_message).
        """
        if not src_file or not os.path.isfile(src_file):
            return False, f"源文件不存在 / Source file missing: {src_file}"
        if not target_path:
            return False, "目标路径为空 / Target path is empty."

        target_name = os.path.basename(target_path)
        is_kernel_bin = (target_name == "mihomo")
        if is_kernel_bin and not cls.is_valid_elf_binary(src_file):
            return False, f"更新包中的内核文件无效或损坏 / Core binary invalid or corrupted: {src_file}"

        try:
            src_len = os.path.getsize(src_file)
            src_hash = _compute_file_sha256(src_file)
        except Exception as ex:
            return False, f"读取源文件失败 / Failed to read source file: {ex}"

        # Skip unchanged files without creating .old backups
        if os.path.isfile(target_path):
            try:
                if os.path.getsize(target_path) == src_len and _compute_file_sha256(target_path) == src_hash:
                    return True, ""
            except Exception:
                pass

        try:
            parent = os.path.dirname(os.path.abspath(target_path))
            os.makedirs(parent, exist_ok=True)
        except Exception as ex:
            return False, f"创建目录失败 / Failed to create directory: {ex}"

        new_path = target_path + ".new"
        old_path = target_path + ".old"
        mover = _move_fn if _move_fn is not None else os.replace

        # Step 1: stage copy to .new with retries
        staged = False
        last_ex = None
        for attempt in range(5):
            try:
                if os.path.exists(new_path):
                    os.remove(new_path)
                shutil.copy2(src_file, new_path)
                if os.path.getsize(new_path) != src_len or _compute_file_sha256(new_path) != src_hash:
                    raise IOError("Staged file size/SHA-256 mismatch.")
                staged = True
                break
            except Exception as ex:
                last_ex = ex
                if attempt < 4:
                    time.sleep(0.15)
        if not staged:
            try:
                if os.path.exists(new_path):
                    os.remove(new_path)
            except Exception:
                pass
            return False, f"暂存新文件失败 / Failed to stage file ({target_name}): {last_ex}"

        # Step 2: move existing target to .old (with retries)
        moved_old = False
        if os.path.exists(target_path):
            last_old_ex = None
            for attempt in range(5):
                try:
                    if os.path.exists(old_path):
                        os.remove(old_path)
                    mover(target_path, old_path)
                    moved_old = True
                    break
                except Exception as ex:
                    last_old_ex = ex
                    if attempt < 4:
                        time.sleep(0.15)
            if not moved_old:
                try:
                    if os.path.exists(new_path):
                        os.remove(new_path)
                except Exception:
                    pass
                return False, f"备份旧文件失败 / Failed to backup existing file ({target_name}): {last_old_ex}"

        # Step 3: promote .new -> target; roll back .old on failure
        promoted = False
        last_promote_ex = None
        for attempt in range(5):
            try:
                mover(new_path, target_path)
                promoted = True
                break
            except Exception as ex:
                last_promote_ex = ex
                if attempt < 4:
                    time.sleep(0.15)

        if not promoted:
            if moved_old and not os.path.exists(target_path) and os.path.exists(old_path):
                try:
                    os.replace(old_path, target_path)
                except Exception as rb_ex:
                    log_app_error(f"SelfUpdate.Rollback({target_name})", rb_ex)
            try:
                if os.path.exists(new_path):
                    os.remove(new_path)
            except Exception:
                pass
            return False, f"替换目标文件失败（已回滚） / Failed to replace file (rolled back) ({target_name}): {last_promote_ex}"

        if moved_old and not is_critical:
            try:
                if os.path.exists(old_path):
                    os.remove(old_path)
            except Exception:
                pass
        return True, ""

    @staticmethod
    def _resolve_expected_sha256(target_asset, assets, proxy_port):
        if not target_asset:
            return ""
        digest = str(target_asset.get("digest") or "")
        m = re.match(r"^sha256:([0-9a-fA-F]{64})$", digest.strip())
        if m:
            return m.group(1).lower()
        tname = str(target_asset.get("name") or "").lower()
        for a in assets or []:
            aname = str(a.get("name") or "").lower()
            aurl = str(a.get("browser_download_url") or "")
            if not aurl:
                continue
            if aname == tname + ".sha256" or aname in ("checksums.txt", "sha256sums.txt", "sha256sums"):
                try:
                    raw = _http_request_with_fallback(
                        aurl,
                        use_proxy_first=_is_core_process_alive(),
                        proxy_port=proxy_port,
                        headers={"Accept": "text/plain"},
                        timeout=10,
                    ).decode("utf-8", errors="ignore")
                except Exception:
                    continue
                for line in raw.splitlines():
                    hm = re.search(r"\b([0-9a-fA-F]{64})\b", line)
                    if hm and (aname == tname + ".sha256" or tname in line.lower()):
                        return hm.group(1).lower()
        return ""

    @staticmethod
    def _safe_extract_archive(archive_path, extract_root):
        if not archive_path or not os.path.isfile(archive_path):
            raise RuntimeError(
                "更新包文件缺失，可能被并发清理或尚未下载完成，请重试。\n"
                "Update archive is missing; please retry the update."
            )
        os.makedirs(extract_root, exist_ok=True)
        real_root = os.path.realpath(extract_root)
        low = archive_path.lower()
        try:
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
        except ValueError:
            raise
        except (tarfile.TarError, zipfile.BadZipFile, EOFError, OSError) as ex:
            log_app_error("UpdateService._safe_extract_archive", ex)
            raise RuntimeError(
                "解压更新包失败：压缩包损坏或读取异常，请重试。\n"
                "Failed to extract update archive: package is corrupted or unreadable, please retry."
            ) from ex

    @classmethod
    def _download_archive_with_routes(cls, routes, archive_path, expected_sha256, cancel_event=None, set_progress=None, opener_factory=None):
        """Download across ordered routes with sliding-window slow-speed failover, cancel support, and Fail-Closed SHA-256."""
        clean_sha = str(expected_sha256 or "").strip().lower()
        if not _SHA256_RE.match(clean_sha):
            raise RuntimeError("安全校验失败：官方发布未提供有效的 64 位 SHA-256 哈希，已中止更新！\nSecurity Check Failed: Missing valid SHA-256 digest! Update aborted.")

        if not routes:
            raise RuntimeError("No download routes available")

        os.makedirs(os.path.dirname(os.path.abspath(archive_path)), exist_ok=True)
        ctx = _make_tls12_context()
        last_ex = None
        hash_mismatch = False
        incomplete_download = False

        for idx, route in enumerate(routes):
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("更新已取消 / Update canceled by user.")
            has_more = idx < (len(routes) - 1)
            switched_slow = False
            try:
                if opener_factory is not None:
                    opener = opener_factory(route, ctx)
                else:
                    if route.force_direct:
                        proxy_handler = urllib.request.ProxyHandler({})
                    elif route.proxy_address:
                        proxy_handler = urllib.request.ProxyHandler({"http": route.proxy_address, "https": route.proxy_address})
                    else:
                        proxy_handler = urllib.request.ProxyHandler()
                    opener = urllib.request.build_opener(
                        proxy_handler,
                        urllib.request.HTTPSHandler(context=ctx),
                    )
                sha256 = hashlib.sha256()
                total_bytes = 0
                read_bytes = 0
                accept_ranges = ""
                resume_attempts = 0
                t_start = time.monotonic()
                win_start = t_start
                win_bytes = 0
                last_ui = 0.0

                while True:
                    is_resume = read_bytes > 0
                    hdrs = {"User-Agent": f"Dekisugi/{APP_VERSION}", "Accept-Encoding": "identity"}
                    if is_resume:
                        hdrs["Range"] = f"bytes={read_bytes}-"
                    req = urllib.request.Request(route.url, headers=hdrs)
                    chunk_got = 0

                    with opener.open(req, timeout=20) as resp:
                        if is_resume:
                            status = getattr(resp, "status", 200)
                            cr_raw = (resp.headers.get("Content-Range") or "").strip()
                            crm = _CONTENT_RANGE_RE.match(cr_raw)
                            if (
                                status != 206
                                or not crm
                                or int(crm.group(1)) != read_bytes
                                or (crm.group(3) != "*" and int(crm.group(3)) != total_bytes)
                            ):
                                break
                        else:
                            try:
                                total_bytes = int(resp.headers.get("Content-Length") or "0")
                            except Exception:
                                total_bytes = 0
                            accept_ranges = (resp.headers.get("Accept-Ranges") or "").strip().lower()

                        mode = "ab" if is_resume else "wb"
                        with open(archive_path, mode) as wf:
                            while True:
                                if cancel_event is not None and cancel_event.is_set():
                                    raise RuntimeError("更新已取消 / Update canceled by user.")
                                chunk = resp.read(65536)
                                if not chunk:
                                    break
                                wf.write(chunk)
                                sha256.update(chunk)
                                n = len(chunk)
                                chunk_got += n
                                read_bytes += n
                                win_bytes += n
                                now = time.monotonic()
                                elapsed = now - t_start
                                win_elapsed = now - win_start
                                if win_elapsed >= 1.0:
                                    win_speed = win_bytes / win_elapsed
                                    if cls.should_trigger_slow_speed_switch(elapsed, win_speed, read_bytes, total_bytes, has_more):
                                        switched_slow = True
                                        last_ex = RuntimeError(f"Low download speed ({_format_speed(win_speed)}) on {route.label}")
                                        break
                                    if set_progress and (now - last_ui) >= 0.25:
                                        pct = 5 + int((read_bytes / total_bytes) * 58) if total_bytes > 0 else 25
                                        dl_txt = (
                                            f"{read_bytes / (1024*1024):.1f} MB / {total_bytes / (1024*1024):.1f} MB"
                                            if total_bytes > 0 else f"{read_bytes / (1024*1024):.1f} MB"
                                        )
                                        set_progress(pct, f"正在下载... / Downloading... ({_format_speed(win_speed)})", f"{route.label}\n{dl_txt}")
                                        last_ui = now
                                    win_start = now
                                    win_bytes = 0
                                elif set_progress and total_bytes > 0 and (now - last_ui) >= 0.25:
                                    cur_speed = read_bytes / max(0.05, elapsed)
                                    pct = 5 + int((read_bytes / total_bytes) * 58)
                                    set_progress(pct, f"正在下载... / Downloading... ({_format_speed(cur_speed)})", f"{route.label}\n{read_bytes / (1024*1024):.1f} MB / {total_bytes / (1024*1024):.1f} MB")
                                    last_ui = now

                    if switched_slow:
                        break
                    if total_bytes <= 0 or read_bytes >= total_bytes:
                        break
                    if chunk_got <= 0 or accept_ranges == "none" or resume_attempts >= MAX_RANGE_RESUMES:
                        break
                    resume_attempts += 1
                    log_app_error(
                        "UpdateService._download_archive_with_routes.resume",
                        RuntimeError(
                            f"Premature EOF on {route.label} at {read_bytes}/{total_bytes} bytes; "
                            f"resuming ({resume_attempts}/{MAX_RANGE_RESUMES})"
                        ),
                    )
                    if set_progress:
                        pct = 5 + int((read_bytes / total_bytes) * 58)
                        set_progress(
                            pct,
                            "连接短暂中断，正在断点续传... / Resuming interrupted transfer...",
                            f"{route.label}\n{read_bytes / (1024*1024):.1f} MB / {total_bytes / (1024*1024):.1f} MB ({resume_attempts}/{MAX_RANGE_RESUMES})",
                        )

                if switched_slow:
                    try:
                        os.remove(archive_path)
                    except Exception:
                        pass
                    if set_progress:
                        set_progress(5, "线路较慢，正在切换备用通道... / Switching route...", str(last_ex))
                    continue

                if total_bytes > 0 and read_bytes != total_bytes:
                    try:
                        if os.path.exists(archive_path):
                            os.remove(archive_path)
                    except Exception:
                        pass
                    incomplete_download = True
                    log_app_error(
                        "UpdateService._download_archive_with_routes",
                        RuntimeError(f"Incomplete download on {route.label}: read {read_bytes}/{total_bytes} bytes"),
                    )
                    last_ex = RuntimeError(f"Incomplete download on {route.label}: {read_bytes}/{total_bytes} bytes")
                    if has_more and set_progress:
                        set_progress(5, "下载连接中断，正在切换备用通道... / Transfer interrupted, switching route...", str(last_ex))
                    continue

                actual_sha = sha256.hexdigest().lower()
                if actual_sha != clean_sha:
                    try:
                        if os.path.exists(archive_path):
                            os.remove(archive_path)
                    except Exception:
                        pass
                    hash_mismatch = True
                    log_app_error(
                        "UpdateService._download_archive_with_routes",
                        RuntimeError(
                            f"SHA-256 mismatch on {route.label}: expected={clean_sha[:12]} "
                            f"actual={actual_sha[:12]} bytes={read_bytes}/{total_bytes}"
                        ),
                    )
                    last_ex = RuntimeError(f"SHA-256 mismatch on {route.label}")
                    if has_more and set_progress:
                        set_progress(5, "完整性校验未通过，正在尝试备用通道... / Integrity check failed, trying next route...", str(last_ex))
                    continue
                return actual_sha, route.label
            except Exception as ex:
                try:
                    if os.path.exists(archive_path):
                        os.remove(archive_path)
                except Exception:
                    pass
                msg = str(ex)
                if (cancel_event is not None and cancel_event.is_set()) or "取消" in msg or "canceled" in msg.lower():
                    raise
                log_app_error(f"UpdateService._download_archive_with_routes({route.label})", ex)
                last_ex = ex
                if isinstance(ex, urllib.error.HTTPError) and ex.code in (403, 404) and not has_more:
                    raise
        if hash_mismatch:
            raise RuntimeError(
                "安全校验失败：下载包 SHA-256 哈希值与官方发布不一致，已中止更新！\n"
                "Security Check Failed: SHA-256 hash mismatch! Update aborted."
            )
        if incomplete_download:
            raise RuntimeError(
                "下载连接提前中断，未能获取完整更新包，请重试或切换代理节点。\n"
                "Download connection closed early before completing transfer; please retry or switch proxy node."
            )
        raise last_ex or RuntimeError("All download routes failed")

    @classmethod
    def _migrate_and_apply_files(cls, extract_root, base_dir, set_progress, panel_only=False):
        src_root = extract_root
        entries = [e for e in os.listdir(src_root) if e not in ("__MACOSX",)]
        if len(entries) == 1 and os.path.isdir(os.path.join(src_root, entries[0])):
            src_root = os.path.join(src_root, entries[0])

        cfg_dir = os.path.join(base_dir, "config")
        old_cfg_path = os.path.join(cfg_dir, "config.yaml")
        old_default_path = os.path.join(cfg_dir, "default.yaml")
        new_default_src = os.path.join(src_root, "config", "default.yaml")
        new_cfg_src = os.path.join(src_root, "config", "config.yaml")
        template_src = new_default_src if os.path.exists(new_default_src) else new_cfg_src

        # In panel_only mode, skip touching config.yaml if default.yaml template is unchanged
        skip_config_migration = False
        if panel_only and os.path.isfile(old_default_path) and os.path.isfile(new_default_src):
            try:
                if _compute_file_sha256(old_default_path) == _compute_file_sha256(new_default_src):
                    skip_config_migration = True
            except Exception:
                pass

        if not skip_config_migration and os.path.exists(old_cfg_path) and template_src and os.path.exists(template_src):
            set_progress(92, "正在迁移用户订阅与设置... / Migrating settings...", "正在保留订阅地址、TUN 状态与节点记忆...\nPreserving subscription URLs, TUN mode, and overrides...")
            shutil.copy2(old_cfg_path, old_cfg_path + ".bak")
            with open(old_cfg_path, "r", encoding="utf-8") as f:
                old_raw = f.read()
            saved_urls = extract_subscription_urls(old_raw)
            saved_secret = extract_secret_from_yaml(old_raw)
            saved_controller = extract_external_controller_from_yaml(old_raw)
            saved_tun = is_tun_enabled_in_yaml(old_raw)
            m_mode = re.search(r"(?im)^mode:\s*([^\s#]+)", old_raw)
            saved_mode = m_mode.group(1).strip() if m_mode else "rule"

            with open(template_src, "r", encoding="utf-8") as tf:
                merged = tf.read().replace("\r\n", "\n")
            merged = apply_subscription_slots_state(merged, saved_urls[0], saved_urls[1], saved_urls[2])
            merged = update_yaml_tun_enable(merged, saved_tun)
            merged = re.sub(r"(?im)^mode:\s*[^\s#]+", f"mode: {saved_mode}", merged, count=1)
            if saved_secret:
                merged = update_yaml_secret(merged, saved_secret)
            if saved_controller:
                merged = update_yaml_external_controller(merged, saved_controller)

            check_urls = extract_subscription_urls(merged)
            for idx in range(3):
                if saved_urls[idx] and check_urls[idx] != saved_urls[idx]:
                    raise RuntimeError("Aborting migration: non-empty subscription URL verification failed!")
            os.makedirs(cfg_dir, exist_ok=True)
            tmp_cfg = f"{old_cfg_path}.{os.getpid()}.tmp"
            with open(tmp_cfg, "w", encoding="utf-8", newline="\n") as wf:
                wf.write(merged)
            os.replace(tmp_cfg, old_cfg_path)

        set_progress(96, "正在更新组件... / Updating components...", "正在执行原子替换并保护用户配置与 overrides/...\nAtomically replacing files while preserving user configs & overrides/...")
        protected_rel = {
            os.path.normpath("config/config.yaml"),
            os.path.normpath("config/original.yaml"),
            os.path.normpath("config/runtime.yaml"),
            os.path.normpath("config/settings.json"),
            os.path.normpath("config/settings.xml"),
            os.path.normpath("config/override.yaml"),
            os.path.normpath("config/proxy_backup.json"),
            os.path.normpath("config/cache.db"),
        }
        protected_prefixes = (
            os.path.normpath("config/overrides") + os.sep,
            os.path.normpath("config/proxies") + os.sep,
            os.path.normpath("config/log") + os.sep,
            os.path.normpath("config/cache") + os.sep,
        )
        panel_skip_rel = {
            os.path.normpath("bin/mihomo"),
            os.path.normpath("config/geoip.metadb"),
            os.path.normpath("config/GeoSite.dat"),
        }
        panel_skip_prefixes = (
            os.path.normpath("config/Web/Zash") + os.sep,
        )

        for root, _dirs, files in os.walk(src_root):
            for fname in files:
                src_f = os.path.join(root, fname)
                rel = os.path.normpath(os.path.relpath(src_f, src_root))
                if rel in protected_rel or rel.startswith(protected_prefixes):
                    continue
                if panel_only and (rel in panel_skip_rel or rel.startswith(panel_skip_prefixes)):
                    continue
                dst_f = os.path.join(base_dir, rel)
                is_critical = (rel == os.path.normpath("bin/mihomo") or rel == "dekisugi.py")
                ok, err = cls.replace_file_safely_with_rollback(src_f, dst_f, is_critical=is_critical)
                if not ok:
                    raise RuntimeError(err)
                if rel.endswith((".py", ".sh", ".desktop")) or rel.startswith("bin" + os.sep):
                    try:
                        os.chmod(dst_f, 0o755)
                    except Exception as ex:
                        log_app_error(f"UpdateService.chmod({rel})", ex)

    @classmethod
    def check_for_updates(cls, win):
        from dekisugi_app.ui.dialogs import CenterMsgBox
        from dekisugi_app.ui.gtk_compat import GLib

        win._toast("⏳ Checking for updates...")

        def worker():
            try:
                api_url = cls.get_update_api_url()
                pport = get_configured_proxy_port(win.base_dir)
                raw = _http_request_with_fallback(
                    api_url,
                    use_proxy_first=_is_core_process_alive(win.base_dir),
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

                host_arch = cls.get_host_arch_tag()
                prefer_compat = cls.should_prefer_compatible_package(win.base_dir)
                avx2 = (host_arch == "amd64" and not prefer_compat)
                assets = release.get("assets") or []
                full_asset, panel_asset = cls.select_release_assets(assets, prefer_compatible=prefer_compat, target_arch=host_arch)
                if not full_asset and not panel_asset:
                    def _no_asset():
                        CenterMsgBox.show_warning(
                            win,
                            f"发现新版本 {remote_ver}，但未找到适配当前架构 ({host_arch}) 的下载包。\nNew version {remote_ver} found, but no compatible Linux ({host_arch}) archive asset is attached.",
                            title="检查更新 / Check Update",
                        )
                        return False
                    GLib.idle_add(_no_asset)
                    return

                full_url = full_asset.get("browser_download_url", "") if full_asset else ""
                full_sha = cls._resolve_expected_sha256(full_asset, assets, pport) if full_asset else ""
                full_name = full_asset.get("name", "") if full_asset else ""

                panel_url = panel_asset.get("browser_download_url", "") if panel_asset else ""
                panel_sha = cls._resolve_expected_sha256(panel_asset, assets, pport) if panel_asset else ""
                panel_name = panel_asset.get("name", "") if panel_asset else ""
                can_panel = cls.can_use_local_panel_update(panel_url, panel_sha, win.base_dir)

                GLib.idle_add(
                    lambda: cls._show_changelog_dialog(
                        win,
                        remote_ver,
                        notes,
                        full_url,
                        full_sha,
                        full_name,
                        avx2,
                        panel_url=panel_url,
                        panel_sha=panel_sha,
                        panel_name=panel_name,
                        can_panel=can_panel,
                        host_arch=host_arch,
                    ) or False
                )
            except Exception as ex:
                log_app_error("UpdateService.check_for_updates", ex)
                err_msg = format_http_error(ex)
                GLib.idle_add(
                    lambda: CenterMsgBox.show_error(
                        win,
                        f"检查更新失败：\nFailed to check for updates:\n\n{err_msg}",
                        title="检查更新失败 / Update Check Failed",
                    ) and False
                )

        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def _populate_changelog_buffer(buf, raw_notes):
        from dekisugi_app.ui.gtk_compat import Pango

        buf.set_text("")
        tt = buf.get_tag_table()
        tag_defs = {
            "h_first": {"weight": Pango.Weight.BOLD, "foreground": "#923D4D", "scale": 1.06, "pixels_above_lines": 0, "pixels_below_lines": 4},
            "h_section": {"weight": Pango.Weight.BOLD, "foreground": "#923D4D", "scale": 1.06, "pixels_above_lines": 10, "pixels_below_lines": 4},
            "bullet0": {"left_margin": 16, "indent": -12, "pixels_above_lines": 2, "pixels_below_lines": 4},
            "bullet1": {"left_margin": 30, "indent": -12, "pixels_above_lines": 1, "pixels_below_lines": 3},
            "bullet_mark": {"foreground": "#923D4D", "weight": Pango.Weight.BOLD},
            "bold": {"weight": Pango.Weight.BOLD, "foreground": "#201C30"},
            "code": {"family": "Monospace", "scale": 0.90, "foreground": "#6E3342", "background": "#ECE8DF"},
            "bold_code": {"family": "Monospace", "scale": 0.90, "weight": Pango.Weight.BOLD, "foreground": "#6E3342", "background": "#ECE8DF"},
            "quote": {"left_margin": 14, "foreground": "#6E747C", "style": Pango.Style.ITALIC},
            "para": {"pixels_above_lines": 2, "pixels_below_lines": 4},
        }
        tags = {}
        for name, props in tag_defs.items():
            tag = tt.lookup(name)
            if tag is None:
                tag = buf.create_tag(name, **props)
            tags[name] = tag

        blocks = parse_changelog_blocks(raw_notes)
        seen_heading = False
        rendered_any = False

        def _insert_runs(runs, base_tag=None):
            for kind, seg in runs:
                if not seg:
                    continue
                if kind == "text":
                    buf.insert_with_tags(buf.get_end_iter(), seg, base_tag) if base_tag else buf.insert(buf.get_end_iter(), seg)
                else:
                    inline_tag = tags.get(kind)
                    if base_tag and inline_tag:
                        buf.insert_with_tags(buf.get_end_iter(), seg, base_tag, inline_tag)
                    elif inline_tag:
                        buf.insert_with_tags(buf.get_end_iter(), seg, inline_tag)
                    elif base_tag:
                        buf.insert_with_tags(buf.get_end_iter(), seg, base_tag)
                    else:
                        buf.insert(buf.get_end_iter(), seg)

        for idx, (btype, level, runs) in enumerate(blocks):
            if btype == "blank":
                # Headings already carry top spacing; skip redundant blank lines before them
                if idx + 1 < len(blocks) and blocks[idx + 1][0] == "heading":
                    continue
                if rendered_any:
                    buf.insert(buf.get_end_iter(), "\n")
                continue
            if rendered_any:
                buf.insert(buf.get_end_iter(), "\n")
            if btype == "heading":
                htag = tags["h_section"] if seen_heading else tags["h_first"]
                seen_heading = True
                _insert_runs(runs, htag)
            elif btype == "bullet":
                btag = tags["bullet1"] if level >= 1 else tags["bullet0"]
                prefix = "◦ " if level >= 1 else "• "
                buf.insert_with_tags(buf.get_end_iter(), prefix, btag, tags["bullet_mark"])
                _insert_runs(runs, btag)
            elif btype == "quote":
                _insert_runs(runs, tags["quote"])
            else:
                _insert_runs(runs, tags["para"])
            rendered_any = True

    @classmethod
    def _show_changelog_dialog(
        cls,
        win,
        remote_ver,
        notes,
        dl_url,
        expected_sha,
        asset_name,
        avx2,
        panel_url="",
        panel_sha="",
        panel_name="",
        can_panel=False,
        host_arch="amd64",
    ):
        from dekisugi_app.ui.dialogs import _make_bilingual_dialog_btn, attach_dialog_to_parent, draw_vector_badge
        from dekisugi_app.ui.gtk_compat import Gtk, Pango

        dlg = Gtk.Dialog(title=f"发现新版本 / New Version {remote_ver}", modal=True)
        dlg.get_style_context().add_class("msgbox-dialog")
        attach_dialog_to_parent(dlg, win)
        dlg.set_default_size(520, 496 if can_panel else 456)
        dlg.set_resizable(False)

        ca = dlg.get_content_area()
        ca.set_spacing(0)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        top.get_style_context().add_class("update-header-box")
        badge = Gtk.DrawingArea()
        badge.set_size_request(44, 44)
        badge.connect("draw", lambda _w, cr: draw_vector_badge(cr, "update", 44))
        top.pack_start(badge, False, False, 0)

        hdr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        hdr.set_valign(Gtk.Align.CENTER)
        arch_tag = "ARM64 (aarch64)" if host_arch == "arm64" else ("Standard (AVX2)" if avx2 else "Compatible (v1)")
        l1 = Gtk.Label(label=f"发现新版本 / New Version {remote_ver}")
        l1.get_style_context().add_class("msgbox-body-title")
        l1.set_xalign(0.0)
        l2 = Gtk.Label(label=f"当前版本 / Installed: {APP_VERSION}  ·  {arch_tag}")
        l2.get_style_context().add_class("msgbox-body-desc")
        l2.set_xalign(0.0)
        l2.set_ellipsize(Pango.EllipsizeMode.END)
        hdr.pack_start(l1, False, False, 0)
        hdr.pack_start(l2, False, False, 0)
        top.pack_start(hdr, True, True, 0)
        ca.pack_start(top, False, False, 0)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.set_margin_start(20)
        body.set_margin_end(20)
        body.set_margin_top(12)
        body.set_margin_bottom(12)

        lbl_notes = Gtk.Label(label="更新日志 / Release Notes:")
        lbl_notes.get_style_context().add_class("update-notes-label")
        lbl_notes.set_xalign(0.0)
        body.pack_start(lbl_notes, False, False, 0)

        mode_var = {"mode": UpdateInstallMode.PANEL_ONLY if can_panel else UpdateInstallMode.FULL_BUNDLE}
        if can_panel:
            opt_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            rb_panel = Gtk.RadioButton.new_with_label(
                None, f"仅更新面板（不断网，推荐） / Panel Only ({panel_name})"
            )
            rb_panel.set_active(True)
            rb_panel.connect("toggled", lambda b: mode_var.__setitem__("mode", UpdateInstallMode.PANEL_ONLY) if b.get_active() else None)
            opt_box.pack_start(rb_panel, False, False, 0)
            if dl_url:
                rb_full = Gtk.RadioButton.new_with_label_from_widget(
                    rb_panel, f"完整更新（含内核与 Geo 数据） / Full Bundle ({asset_name})"
                )
                rb_full.connect("toggled", lambda b: mode_var.__setitem__("mode", UpdateInstallMode.FULL_BUNDLE) if b.get_active() else None)
                opt_box.pack_start(rb_full, False, False, 0)
            body.pack_start(opt_box, False, False, 0)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.get_style_context().add_class("update-changelog-card")
        sw = Gtk.ScrolledWindow()
        sw.get_style_context().add_class("update-changelog-scroll")
        sw.set_shadow_type(Gtk.ShadowType.NONE)
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_margin_start(4)
        sw.set_margin_end(4)
        sw.set_margin_top(4)
        sw.set_margin_bottom(4)
        sw.set_vexpand(True)
        sw.set_hexpand(True)
        tv = Gtk.TextView()
        tv.get_style_context().add_class("update-changelog-view")
        tv.set_editable(False)
        tv.set_cursor_visible(False)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        tv.set_left_margin(10)
        tv.set_right_margin(10)
        tv.set_top_margin(6)
        tv.set_bottom_margin(6)
        tv.set_pixels_inside_wrap(2)
        cls._populate_changelog_buffer(tv.get_buffer(), notes)
        sw.add(tv)
        card.pack_start(sw, True, True, 0)
        body.pack_start(card, True, True, 0)
        ca.pack_start(body, True, True, 0)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        footer.get_style_context().add_class("msgbox-footer")
        footer.pack_start(Gtk.Box(), True, True, 0)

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
        btn_now.grab_focus()
        dlg.run()
        dlg.destroy()

        if not choice["run"]:
            if hasattr(win, "btn_nav_update") and win.btn_nav_update:
                win.btn_nav_update.set_red_dot(True)
            return False

        if hasattr(win, "btn_nav_update") and win.btn_nav_update:
            win.btn_nav_update.set_red_dot(False)

        use_panel = (mode_var["mode"] == UpdateInstallMode.PANEL_ONLY) and can_panel
        if use_panel:
            cls._run_progress_update(win, panel_url, panel_sha, panel_name, panel_only=True)
        else:
            cls._run_progress_update(win, dl_url, expected_sha, asset_name, panel_only=False)
        return False

    @classmethod
    def _run_progress_update(cls, win, dl_url, expected_sha, asset_name, panel_only=False):
        from dekisugi_app.ui.dialogs import CenterMsgBox, _make_bilingual_dialog_btn, attach_dialog_to_parent
        from dekisugi_app.ui.gtk_compat import GLib, Gtk

        dlg = Gtk.Dialog(title="正在更新 / Updating Dekisugi", modal=True)
        dlg.get_style_context().add_class("msgbox-dialog")
        attach_dialog_to_parent(dlg, win, show_close=False)
        dlg.set_default_size(460, 195)
        dlg.set_deletable(False)

        cancel_event = threading.Event()

        ca = dlg.get_content_area()
        ca.set_spacing(10)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_start(22); box.set_margin_end(22); box.set_margin_top(18); box.set_margin_bottom(14)

        lbl_stage = Gtk.Label(label="正在探测最佳下载通道... / Probing download route...")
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

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.pack_start(Gtk.Box(), True, True, 0)
        btn_cancel = _make_bilingual_dialog_btn("取消", "Cancel", "btn-danger", 96, "window-close-symbolic")

        def _on_cancel(_b):
            cancel_event.set()
            btn_cancel.set_sensitive(False)
            lbl_stage.set_text("正在取消更新... / Canceling...")

        btn_cancel.connect("clicked", _on_cancel)
        btn_row.pack_end(btn_cancel, False, False, 0)
        box.pack_start(btn_row, False, False, 0)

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
            temp_root = ""
            lock_path = os.path.join(win.base_dir, ".update.lock")
            stopped_core = False
            was_running = False

            def _cleanup_staging():
                nonlocal temp_root
                if temp_root and os.path.isdir(temp_root):
                    try:
                        shutil.rmtree(temp_root, ignore_errors=True)
                    except Exception:
                        pass
                    temp_root = ""
                try:
                    if os.path.exists(lock_path):
                        os.remove(lock_path)
                except Exception:
                    pass

            try:
                temp_root = tempfile.mkdtemp(prefix="dekisugi_update_")
                archive_path = os.path.join(temp_root, asset_name or "update_pkg.tar.gz")
                extract_root = os.path.join(temp_root, "extracted")
                try:
                    with open(lock_path, "w", encoding="utf-8") as lf:
                        lf.write(str(os.getpid()))
                except Exception as lock_ex:
                    log_app_error("UpdateService.write_lock", lock_ex)

                local_proxy = cls.resolve_active_local_proxy_address(win.base_dir, timeout_sec=0.25)
                routes = cls.build_download_routes(dl_url, expected_sha, local_proxy)
                set_progress(4, "正在下载更新包... / Downloading...", routes[0].label if routes else "")

                cls._download_archive_with_routes(
                    routes, archive_path, expected_sha, cancel_event=cancel_event, set_progress=set_progress
                )
                GLib.idle_add(lambda: (btn_cancel.set_sensitive(False) or False))

                was_running = _is_core_process_alive(win.base_dir)
                if not panel_only and was_running:
                    set_progress(70, "正在停止核心进程... / Stopping core engine...", "正在释放端口与 TUN 设备并恢复系统代理...\nReleasing ports, TUN device, and system proxy...")
                    stopped_core = True
                    graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=True, base_dir=win.base_dir)
                elif panel_only:
                    set_progress(70, "轻量面板更新（不断网）... / Applying panel update...", "保持核心进程运行...\nKeeping core running...")

                set_progress(82, "正在解压更新包... / Extracting update package...", "正在校验路径并解压组件...\nVerifying archive paths and extracting...")
                cls._safe_extract_archive(archive_path, extract_root)
                cls._migrate_and_apply_files(extract_root, win.base_dir, set_progress, panel_only=panel_only)
                _cleanup_staging()
                set_progress(100, "更新完成，正在重启... / Update complete!", "全部就绪，即将自动重启面板...\nAll set, restarting application now...")
                time.sleep(0.3)

                def _restart_app():
                    dlg.destroy()
                    if not panel_only and was_running:
                        try:
                            with CORE_LIFECYCLE_LOCK:
                                run_user_systemctl(["start", "dekisugi-core"], check=False)
                        except Exception as ex:
                            log_app_error("UpdateService.restart_core", ex)
                    # Shell-free restart passing --restart-wait <pid> BEFORE single-instance lock acquisition
                    clean_args = []
                    skip_next = False
                    for tok in sys.argv[1:]:
                        if skip_next:
                            skip_next = False
                            continue
                        if tok in ("--restart-wait", "-RestartWait"):
                            skip_next = True
                            continue
                        if tok.startswith("--restart-wait="):
                            continue
                        clean_args.append(tok)
                    cmd = [sys.executable, MAIN_SCRIPT, "--restart-wait", str(os.getpid())] + clean_args
                    subprocess.Popen(cmd, cwd=win.base_dir, shell=False, close_fds=True, start_new_session=True)
                    app = win.get_application() if hasattr(win, "get_application") else None
                    if app is not None:
                        app.quit()
                    else:
                        win.destroy()
                    return False

                GLib.idle_add(_restart_app)
            except Exception as ex:
                if cancel_event.is_set():
                    GLib.idle_add(lambda: (dlg.destroy() or False))
                    GLib.idle_add(lambda: (win._toast("Update canceled", allow_system_notify=False) or False))
                    return
                if stopped_core and not _is_core_process_alive(win.base_dir):
                    try:
                        with CORE_LIFECYCLE_LOCK:
                            run_user_systemctl(["start", "dekisugi-core"], check=False)
                    except Exception as restart_ex:
                        log_app_error("UpdateService.recover_core_after_fail", restart_ex)
                log_app_error("UpdateService._run_progress_update", ex)
                err_msg = format_http_error(ex)

                def _fail():
                    dlg.destroy()
                    CenterMsgBox.show_error(win, f"更新失败 / Update Failed:\n\n{err_msg}", title="更新失败 / Update Failed")
                    return False

                GLib.idle_add(_fail)
            finally:
                _cleanup_staging()

        threading.Thread(target=worker, daemon=True).start()
        dlg.run()
