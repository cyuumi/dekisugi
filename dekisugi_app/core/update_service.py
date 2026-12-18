"""Dekisugi module: core/update_service.py."""

import hashlib
import json
import os
import re
import shutil
import ssl
import sys
import tarfile
import threading
import time
import urllib.request
import urllib.parse
import urllib.error
import zipfile

from dekisugi_app.common.constants import APP_VERSION, BASE_DIR, format_http_error, log_app_error
from dekisugi_app.common.system_linux import _is_core_process_alive, run_user_systemctl
from dekisugi_app.core.clash_api import _http_request_with_fallback
from dekisugi_app.core.compat import check_core_cpu_compatibility, detect_core_goamd64
from dekisugi_app.core.lifecycle import graceful_stop_core
from dekisugi_app.core.yaml_config import (
    apply_subscription_slots_state,
    extract_external_controller_from_yaml,
    extract_secret_from_yaml,
    extract_subscription_urls,
    get_configured_proxy_port,
    update_yaml_external_controller,
    update_yaml_secret,
    update_yaml_tun_enable,
)
from dekisugi_app.ui.dialogs import CenterMsgBox, _make_bilingual_dialog_btn, attach_dialog_to_parent, draw_vector_badge
from dekisugi_app.ui.gtk_compat import GLib, Gtk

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
