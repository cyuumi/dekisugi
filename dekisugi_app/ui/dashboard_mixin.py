"""Dekisugi UI mixin: DashboardMixin."""

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import urllib.parse
import urllib.error

from dekisugi_app.common.constants import (
    BASE_DIR,
    DEFAULT_DNS_BLOCK,
    DEFAULT_TUN_BLOCK,
    GSETTINGS_IGNORE_HOSTS,
    MAIN_SCRIPT,
    NO_PROXY_CSV,
    _T,
    _clean_subprocess_env,
    is_game_mode_active,
    log_app_error,
    trim_memory,
)
from dekisugi_app.common.system_linux import (
    CORE_LIFECYCLE_LOCK,
    NM_CONNECTIVITY_CONF_PATH,
    POLKIT_NM_RELOAD_RULE_PATH,
    POLKIT_RESOLVED_RULE_PATH,
    _flush_linux_dns_caches,
    _is_proc_alive_and_not_zombie,
    _list_mihomo_pids,
    _pkcheck_allows_action,
    apply_system_proxy_port,
    authorize_portal_permissions,
    authorize_tun_permissions,
    check_user_password_set,
    clear_system_proxy_completely,
    detect_linux_tun_conflicts,
    diagnose_tun_environment,
    ensure_mihomo_executable,
    ensure_user_systemd_units,
    resolve_system_tool,
    run_user_systemctl,
    sync_desktop_and_menu_shortcuts,
)
from dekisugi_app.core.clash_api import _controller_urlopen, _ctrl_api_simple, _query_live_tun_state
from dekisugi_app.core.compat import check_core_cpu_compatibility, test_yaml_config_with_core
from dekisugi_app.core.overrides import (
    ensure_legacy_override_migrated,
    ensure_runtime_config_for_base,
    get_custom_nodes_summary,
)
from dekisugi_app.common.theme import SVG_LINK
from dekisugi_app.core.lifecycle import (
    _classify_core_stop,
    _mark_intentional_stop,
    _was_intentional_stop_recent,
    download_and_wash_config,
    download_and_wash_native_config,
    graceful_stop_core,
    heal_after_system_resume,
    verify_live_tun_state,
)
from dekisugi_app.core.update_service import UpdateService
from dekisugi_app.core.yaml_config import (
    _is_tun_enabled_in_active_yaml,
    ensure_config_yaml_exists,
    extract_subscription_urls,
    get_active_webui_url,
    get_active_yaml_path,
    get_configured_controller_port,
    get_configured_proxy_port,
    is_tun_enabled_in_yaml,
    is_valid_http_url,
    load_settings_for_base,
    load_settings_global,
    save_settings_for_base,
    save_subscription_urls_to_yaml,
    update_yaml_tun_enable,
)
from dekisugi_app.steam.artwork import _ensure_cached_icon_256, _generate_steam_grid_artwork
from dekisugi_app.steam.vdf_shortcuts import (
    _find_dekisugi_steam_shortcuts,
    _get_steam_userdata_config_dirs,
    _is_steam_client_running,
    _remove_shortcut_from_vdf,
    _shutdown_steam_client_gracefully,
    _sync_existing_steam_shortcut_paths,
    _write_shortcut_directly_to_vdf,
    is_gamescope_session_supported,
)
from dekisugi_app.ui.custom_nodes_dialog import CustomNodesDialog
from dekisugi_app.ui.dialogs import CenterMsgBox, CodeEditorDialog, show_password_required_dialog
from dekisugi_app.ui.gtk_compat import GLib, Gio, Gtk
from dekisugi_app.ui.widgets import NodeBubbleToolTip, make_boxed_btn_image, render_svg_surface, set_boxed_btn_image

class DashboardMixin:
    def _read_enhanced_urls_from_config(self):
        yaml_file = os.path.join(self.config_dir, "config.yaml")
        if not os.path.exists(yaml_file):
            return ["", "", ""]
        try:
            with open(yaml_file, "r", encoding="utf-8") as f:
                content = f.read()
            if "1.Main" not in content and "1.主要地址" not in content:
                saved = list(self.settings.get("urls", ["", "", ""]))
                while len(saved) < 3:
                    saved.append("")
                return [(u or "").strip() for u in saved[:3]]
            return extract_subscription_urls(content)
        except Exception:
            return ["", "", ""]


    def _write_enhanced_urls_to_config(self, urls):
        try:
            return bool(save_subscription_urls_to_yaml(self.config_dir, urls))
        except Exception as e:
            log_app_error("_write_enhanced_urls_to_config", e)
            print(f"Error writing proxy-providers: {e}")
            return False


    def _load_settings(self):
        default_settings = {
            "RunMode": "enhanced",
            "TunMode": False,
            "GameModeRegistered": False,
            "DesktopShortcutCreated": False,
            "DisabledOverrides": "",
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
            disk = load_settings_for_base(self.base_dir)
            if "DisabledOverrides" in disk and not self.settings.get("_override_disabled_dirty"):
                self.settings["DisabledOverrides"] = disk.get("DisabledOverrides", "")
            save_settings_for_base(self.settings, self.base_dir)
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


    def _init_steam_shortcuts_watcher(self):
        """Watch Steam userdata/<uid>/config directories for shortcuts.vdf changes in real time."""
        if getattr(self, "is_game_mode", False) or not is_gamescope_session_supported():
            return
        if not hasattr(self, "_steam_shortcut_monitors") or self._steam_shortcut_monitors is None:
            self._steam_shortcut_monitors = {}
        try:
            for cfg_dir in _get_steam_userdata_config_dirs():
                if cfg_dir in self._steam_shortcut_monitors:
                    continue
                gdir = Gio.File.new_for_path(cfg_dir)
                mon = gdir.monitor_directory(Gio.FileMonitorFlags.NONE, None)

                def _on_steam_dir_changed(_mon, gfile, other_file, _event_type):
                    bname = gfile.get_basename() if gfile else ""
                    oname = other_file.get_basename() if other_file else ""
                    if bname != "shortcuts.vdf" and oname != "shortcuts.vdf":
                        return
                    old_id = getattr(self, "_steam_vdf_debounce_id", None)
                    if old_id:
                        try:
                            GLib.source_remove(old_id)
                        except Exception:
                            pass

                    def _debounced():
                        self._steam_vdf_debounce_id = None
                        def _probe():
                            try:
                                in_gm = self._is_in_gamemode()
                                GLib.idle_add(self._refresh_gamemode_entry_ui, in_gm)
                            except Exception as ex:
                                log_app_error("_steam_shortcuts_watcher.probe", ex)
                        threading.Thread(target=_probe, daemon=True).start()
                        return False

                    self._steam_vdf_debounce_id = GLib.timeout_add(250, _debounced)

                mon.connect("changed", _on_steam_dir_changed)
                self._steam_shortcut_monitors[cfg_dir] = mon
        except Exception as e:
            log_app_error("_init_steam_shortcuts_watcher", e)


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
            if hasattr(self, "refresh_custom_nodes_entry_state"):
                self.refresh_custom_nodes_entry_state()
            self._sync_all_system_toggles()
        except Exception as e:
            log_app_error("_sync_all_files_from_disk", e)


    def _sync_all_system_toggles(self):
        """Probe physical TUN state, capability readiness, and autostart state without mutating system config."""
        def _probe():
            try:
                live_tun = _query_live_tun_state(get_configured_controller_port(self.base_dir), timeout=0.6, base_dir=self.base_dir) if self._is_core_running() else None
                real_tun = live_tun if live_tun is not None else _is_tun_enabled_in_active_yaml(self.base_dir)
                cap_ready = self._is_tun_ready()
                real_auto = self._is_autostart_enabled()
                real_portal = self._is_portal_disabled()
                def _apply():
                    if not getattr(self, "_tun_busy", False):
                        self.settings["TunMode"] = bool(real_tun)
                        if hasattr(self, "gm_tun_switch") and self.gm_tun_switch:
                            self.gm_tun_switch.set_sensitive(bool(cap_ready))
                            if hasattr(self.gm_tun_switch, "_card") and self.gm_tun_switch._card:
                                self.gm_tun_switch._card.set_sensitive(bool(cap_ready))
                            if hasattr(self.gm_tun_switch, "_hint") and self.gm_tun_switch._hint:
                                self.gm_tun_switch._hint.set_visible(not cap_ready)
                        self._safe_sync_tun_switches(bool(real_tun), gm_active=bool(real_tun and cap_ready))
                    if not getattr(self, "_autostart_busy", False):
                        self._safe_sync_autostart_switches(real_auto)
                    if not getattr(self, "_portal_busy", False):
                        self._safe_sync_portal_switches(real_portal)
                    return False
                GLib.idle_add(_apply)
            except Exception:
                pass
        threading.Thread(target=_probe, daemon=True).start()


    def _set_run_mode(self, new_mode):
        if self.settings.get("RunMode") == new_mode:
            return
        if getattr(self, '_is_restarting', False):
            self._toast("⏳ Core is restarting, please wait...")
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

        mode_en = "Original Mode" if new_mode == "native" else "Enhanced Mode"
        is_running = (getattr(self, '_core_status', '') == "running") or self._is_core_running()
        if is_running:
            self._toast(f"🔄 Switched to {mode_en}, restarting core...")
            self._on_restart_engine(None)
        else:
            self._toast(f"✅ Switched to {mode_en} (Core not running)")
            if self._is_nodes_view_active():
                self._load_nodes_data()
            else:
                self._release_nodes_widgets(clear_cache=True)


    def _build_top_bar(self):
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.set_margin_bottom(2)

        # 运行模式切换器
        is_native = self.settings.get("RunMode") == "native"
        
        seg_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        seg_box.set_homogeneous(True)
        seg_box.get_style_context().add_class("segmented-box")
        seg_box.set_valign(Gtk.Align.CENTER)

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

        # 顶栏竖分割线
        divider = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        divider.get_style_context().add_class("topbar-divider")
        divider.set_valign(Gtk.Align.CENTER)
        bar.pack_start(divider, False, False, 0)

        # 开关 + 双行标签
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

        self.tun_switch = Gtk.Switch()
        if self.settings.get("TunMode", False):
            self.tun_switch.set_active(True)
        self.tun_switch.connect("notify::active", self._on_tun_switch_toggled)
        bar.pack_start(_make_switch_item(self.tun_switch, "TUN模式", "TUN Mode"), False, False, 0)

        spacer = Gtk.Box()
        bar.pack_start(spacer, True, True, 0)

        self.portal_switch = Gtk.Switch()
        if self._is_portal_disabled():
            self.portal_switch.set_active(True)
        self.portal_switch.connect("notify::active", self._on_portal_switch_toggled)
        bar.pack_start(_make_switch_item(self.portal_switch, "禁用门户检测", "Portal Bypass"), False, False, 0)

        self.autostart_switch = Gtk.Switch()
        if self._is_autostart_enabled():
            self.autostart_switch.set_active(True)
        self.autostart_switch.connect("notify::active", self._on_autostart_switch_toggled)
        bar.pack_start(_make_switch_item(self.autostart_switch, "开机自启", "Auto Start"), False, False, 0)

        sw_sg = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.BOTH)
        sw_sg.add_widget(self.tun_switch)
        sw_sg.add_widget(self.portal_switch)
        sw_sg.add_widget(self.autostart_switch)

        return bar


    def _build_left_col(self):
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        overlay, content, lbl_title = self._make_card_container("增强模式设置")
        self._enhanced_card_box = overlay.get_child()
        self._enhanced_card_title = lbl_title

        lbl_en = Gtk.Label(label="Enhanced Mode Settings")
        lbl_en.get_style_context().add_class("card-title-en")
        lbl_en.set_xalign(0.0)
        lbl_en.set_margin_bottom(6)
        content.pack_start(lbl_en, False, False, 0)
        self._enhanced_card_subtitle = lbl_en

        urls = self._read_enhanced_urls_from_config()
        fields = [
            ("主要地址:", "Main URL:", 0, "请输入主要地址 (Enter Main URL)"),
            ("备用地址:", "Back URL:", 1, "请输入备用地址 (Enter Back URL)"),
            ("额外地址:", "Extra URL:", 2, "请输入额外地址 (Enter Extra URL)"),
        ]
        for lbl_zh_text, lbl_en_text, idx, placeholder in fields:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            
            lbl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            lbl_zh = Gtk.Label(label=lbl_zh_text)
            lbl_zh.get_style_context().add_class("field-label-zh")
            lbl_zh.set_xalign(0.0)
            lbl_en_f = Gtk.Label(label=lbl_en_text)
            lbl_en_f.get_style_context().add_class("field-label-en")
            lbl_en_f.set_xalign(0.0)
            lbl_box.pack_start(lbl_zh, False, False, 0)
            lbl_box.pack_start(lbl_en_f, False, False, 0)
            if idx == 0:
                lbl_box.set_margin_top(2)
                hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                hdr_row.set_margin_bottom(3)
                hdr_row.pack_start(lbl_box, True, True, 0)
                self.btn_custom_nodes = self._build_custom_nodes_btn()
                hdr_row.pack_end(self.btn_custom_nodes, False, False, 0)
                row.pack_start(hdr_row, False, False, 0)
            else:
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
                row.set_margin_bottom(10)
            content.pack_start(row, False, False, 0)

        # 推齐底部按钮与右侧卡片基线
        spacer_left = Gtk.Box()
        content.pack_start(spacer_left, True, True, 0)

        # 底部操作栏：保存 + 还原
        row_btn = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_btn.set_margin_top(4)
        self.row_btn_left = row_btn
        self.btn_save = self._make_two_line_btn("保存地址", "Save URLs", "btn-primary", self._on_save_enhanced, "document-save-symbolic")
        self.btn_restore = self._make_two_line_btn("还原", "Restore", "btn-danger", self._on_restore_config, "edit-undo-symbolic")
        self.btn_restore.set_size_request(90, 39)
        self.btn_save.set_hexpand(True)
        row_btn.pack_start(self.btn_save, True, True, 0)
        row_btn.pack_start(self.btn_restore, False, False, 0)
        content.pack_start(row_btn, False, False, 0)

        self.refresh_custom_nodes_entry_state()
        col.pack_start(overlay, True, True, 0)
        return col


    def _build_custom_nodes_btn(self):
        btn = Gtk.Button()
        btn.get_style_context().add_class("btn-custom-nodes")
        btn.set_valign(Gtk.Align.START)
        btn.set_size_request(158, 30)
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        surf = render_svg_surface(SVG_LINK, "#FFFFFF", 14)
        if surf is not None:
            inner.pack_start(Gtk.Image.new_from_surface(surf), False, False, 0)
        lbl = Gtk.Label(label="自定义 / Custom")
        lbl.get_style_context().add_class("custom-btn-zh")
        inner.pack_start(lbl, False, False, 0)

        self.lbl_custom_count = Gtk.Label(label="0")
        self.lbl_custom_count.get_style_context().add_class("custom-count-badge")
        self.lbl_custom_count.set_valign(Gtk.Align.CENTER)
        inner.pack_end(self.lbl_custom_count, False, False, 0)

        btn.add(inner)
        btn.connect("clicked", self._on_open_custom_nodes)
        return btn


    def _sync_enhanced_panel_state(self, is_native):
        if hasattr(self, "enhanced_box") and self.enhanced_box is not None:
            self.enhanced_box.set_sensitive(not is_native)
            self.enhanced_box.set_opacity(1.0)
        if hasattr(self, "_enhanced_card_box") and self._enhanced_card_box is not None:
            ctx = self._enhanced_card_box.get_style_context()
            if is_native:
                ctx.add_class("card-panel-disabled")
            else:
                ctx.remove_class("card-panel-disabled")
        if hasattr(self, "_enhanced_card_title") and self._enhanced_card_title is not None:
            tctx = self._enhanced_card_title.get_style_context()
            if is_native:
                tctx.add_class("card-header-badge-disabled")
            else:
                tctx.remove_class("card-header-badge-disabled")
        if hasattr(self, "native_box") and self.native_box is not None:
            self.native_box.set_sensitive(True)
            self.native_box.set_opacity(1.0)


    def refresh_custom_nodes_entry_state(self):
        if not hasattr(self, "btn_custom_nodes") or self.btn_custom_nodes is None:
            return
        is_native = self.settings.get("RunMode") == "native"
        self._sync_enhanced_panel_state(is_native)
        self.btn_custom_nodes.set_sensitive(not is_native)
        try:
            enabled_total, _enabled_exits = get_custom_nodes_summary(self.base_dir)
        except Exception:
            enabled_total = 0
        if hasattr(self, "lbl_custom_count") and self.lbl_custom_count is not None:
            self.lbl_custom_count.set_text(str(enabled_total))
            self.lbl_custom_count.show()


    def _on_open_custom_nodes(self, _btn):
        if self.settings.get("RunMode") == "native":
            CenterMsgBox.show_warning(self, "原生模式下已禁用自定义节点，请先切换回增强模式。\nCustom nodes are disabled in Original Mode.")
            return

        def _after_saved(restarted):
            self.refresh_custom_nodes_entry_state()
            if hasattr(self, "refresh_advanced_view"):
                self.refresh_advanced_view()
            if self._is_core_running():
                if hasattr(self, "_load_nodes_data"):
                    self._load_nodes_data()
                if hasattr(self, "_request_stale_structure_refresh"):
                    self._request_stale_structure_refresh()
            self._toast(
                "✅ Custom nodes saved & applied" + (" (Core reloaded)" if restarted else ""),
                allow_system_notify=False,
            )

        dlg = CustomNodesDialog(self, BASE_DIR, on_saved=_after_saved)
        dlg.run()
        dlg.destroy()
        self.refresh_custom_nodes_entry_state()


    def _build_right_col(self):
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        # 原生模式设置
        overlay_native, content_native, lbl_title_native = self._make_card_container("原生模式设置")

        lbl_nat_en = Gtk.Label(label="Original Mode Settings")
        lbl_nat_en.get_style_context().add_class("card-title-en")
        lbl_nat_en.set_xalign(0.0)
        lbl_nat_en.set_margin_bottom(6)
        content_native.pack_start(lbl_nat_en, False, False, 0)

        lbl_nat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        lbl_nat_box.set_margin_top(2)
        lbl_nat_box.set_margin_bottom(3)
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
        self.btn_pull_native.set_margin_top(6)
        content_native.pack_start(self.btn_pull_native, False, False, 0)
        col.pack_start(overlay_native, False, False, 0)

        # 启停控制
        is_running = self._is_core_running()
        overlay_ctrl, content_ctrl, lbl_title_ctrl = self._make_card_container("启停控制")

        lbl_ctrl_en = Gtk.Label(label="Service Control")
        lbl_ctrl_en.get_style_context().add_class("card-title-en")
        lbl_ctrl_en.set_xalign(0.0)
        lbl_ctrl_en.set_margin_bottom(2)
        content_ctrl.pack_start(lbl_ctrl_en, False, False, 0)

        # 上下居中状态区
        spacer_ctrl_top = Gtk.Box()
        content_ctrl.pack_start(spacer_ctrl_top, True, True, 0)

        # 核心状态与 2x3 指标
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

        # 推齐底部按钮基线
        spacer_ctrl_bottom = Gtk.Box()
        content_ctrl.pack_start(spacer_ctrl_bottom, True, True, 0)

        row_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row_ctrl.set_margin_top(1)
        self.row_ctrl = row_ctrl

        self.btn_restart = self._make_two_line_btn("重启", "Restart", "btn-warning", self._on_restart_engine, "view-refresh-symbolic")
        row_ctrl.pack_start(self.btn_restart, True, True, 0)

        self.btn_toggle_engine = Gtk.Button()
        self.btn_toggle_engine.set_size_request(-1, 39)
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

        # 对齐左右卡片底部按钮高度与基线
        if hasattr(self, 'btn_save') and hasattr(self, 'btn_restore'):
            bottom_btn_sg = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
            bottom_btn_sg.add_widget(self.btn_save)
            bottom_btn_sg.add_widget(self.btn_restore)
            bottom_btn_sg.add_widget(self.btn_restart)
            bottom_btn_sg.add_widget(self.btn_toggle_engine)

        col.pack_start(overlay_ctrl, True, True, 0)

        return col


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


    def _is_tun_ready(self):
        bin_path = os.path.join(self.base_dir, "bin", "mihomo")
        if not os.path.exists(bin_path):
            return False
        getcap_bin = resolve_system_tool("getcap") or "getcap"
        try:
            result = subprocess.run(
                [getcap_bin, bin_path],
                capture_output=True,
                text=True,
                env=_clean_subprocess_env(),
                timeout=2,
            )
            if "cap_net_admin" in (result.stdout or "").lower():
                return True
        except Exception:
            pass
        return False


    def _is_nm_ready(self):
        target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
        has_file = os.path.exists(target) and os.access(target, os.W_OK)
        has_polkit = _pkcheck_allows_action("org.freedesktop.NetworkManager.reload")
        return has_file and has_polkit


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

        # 原生模式下禁用并置灰左侧增强模式设置区块；右侧原生模式设置保持可用，避免死锁
        self._sync_enhanced_panel_state(is_native)

        if hasattr(self, "refresh_custom_nodes_entry_state"):
            self.refresh_custom_nodes_entry_state()
        if hasattr(self, "refresh_advanced_view"):
            self.refresh_advanced_view()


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

        # 同步游戏模式启停按钮状态与焦点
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


    def _on_open_panel(self, btn):
        url = get_active_webui_url(self.base_dir)
        subprocess.Popen(["xdg-open", url], env=_clean_subprocess_env())


    def _on_check_update(self, btn):
        UpdateService.check_for_updates(self)


    def _refresh_gamemode_entry_ui(self, in_gamemode=None):
        """Sync Steam GameMode card state in the Desktop Advanced tab."""
        if getattr(self, "is_game_mode", False):
            return False
        if hasattr(self, "_adv_refresh_gamemode_card"):
            self._adv_refresh_gamemode_card(in_gamemode)
        return False


    def _write_steam_gamemode_desktop_entry(self, icon_256: str) -> str:
        """Write a dedicated config/Dekisugi-Steam.desktop entry with --gamemode and 256px icon."""
        desktop_path = os.path.join(self.config_dir, "Dekisugi-Steam.desktop")
        os.makedirs(self.config_dir, exist_ok=True)
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Dekisugi\n"
            "Comment=Dekisugi Proxy Manager (GameMode)\n"
            f'Exec={sys.executable} "{MAIN_SCRIPT}" --gamemode\n'
            f"Icon={icon_256}\n"
            "Terminal=false\n"
            "Categories=Network;\n"
        )
        with open(desktop_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        os.chmod(desktop_path, 0o755)
        return desktop_path


    def _register_in_steam_sync(self, show_toast_on_done=True, allow_shutdown_steam=False):
        """Register Dekisugi (--gamemode) into Steam with all 5 grid/icon assets."""
        if getattr(self, "_gamemode_add_busy", False):
            return False
        self._gamemode_add_busy = True
        GLib.idle_add(self._refresh_gamemode_entry_ui)
        try:
            script_path = MAIN_SCRIPT
            icon_256 = _ensure_cached_icon_256(self.base_dir)

            if allow_shutdown_steam and _is_steam_client_running():
                if not _shutdown_steam_client_gracefully(timeout_sec=12.0):
                    log_app_error("_register_in_steam_sync", "Steam did not exit within timeout")
                    if show_toast_on_done:
                        GLib.idle_add(
                            lambda: self._toast("❌ Failed to close Steam automatically, please exit Steam manually")
                        )
                    return False

            steam_running = _is_steam_client_running()
            existing = _find_dekisugi_steam_shortcuts()
            if existing:
                if not steam_running:
                    for cfg_dir in {d for d, _, _ in existing}:
                        try:
                            _sync_existing_steam_shortcut_paths(cfg_dir, script_path, icon_256)
                        except Exception as e:
                            log_app_error("_sync_existing_steam_shortcut_paths", e)
                for cfg_dir, appid, _ in existing:
                    try:
                        _generate_steam_grid_artwork(self.base_dir, os.path.join(cfg_dir, "grid"), appid, force=True)
                    except Exception as e:
                        log_app_error("_generate_steam_grid_artwork", e)
                self.settings["GameModeRegistered"] = True
                self._save_settings()
                GLib.idle_add(self._refresh_gamemode_entry_ui, True)
                if show_toast_on_done:
                    GLib.idle_add(lambda: self._toast("✅ Already in Steam GameMode"))
                return True

            self._ensure_desktop_shortcut()
            steam_desktop_file = ""
            registered = []
            if steam_running:
                clean_env = _clean_subprocess_env()
                launched = False
                steam_desktop_file = self._write_steam_gamemode_desktop_entry(icon_256)
                if os.path.exists(steam_desktop_file):
                    try:
                        subprocess.Popen(["steamos-add-to-steam", steam_desktop_file], env=clean_env)
                        launched = True
                    except FileNotFoundError:
                        try:
                            encoded = urllib.parse.quote(steam_desktop_file, safe="")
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
                    GLib.idle_add(lambda: self._toast("✅ Added to Steam GameMode"))
                return True

            if show_toast_on_done:
                if steam_desktop_file and os.path.exists(steam_desktop_file):
                    GLib.idle_add(lambda: self._toast("⚠️ Sent add request to Steam, please refresh library"))
                else:
                    GLib.idle_add(lambda: self._toast("❌ Failed to register in Steam"))
            GLib.idle_add(self._refresh_gamemode_entry_ui)
            return False
        finally:
            self._gamemode_add_busy = False
            GLib.idle_add(self._refresh_gamemode_entry_ui)


    def _unregister_from_steam_sync(self, show_toast_on_done=True) -> bool:
        """Close Steam gracefully if running, remove Dekisugi from shortcuts.vdf and clean its 5 grid PNGs."""
        if getattr(self, "_gamemode_add_busy", False):
            return False
        self._gamemode_add_busy = True
        GLib.idle_add(self._refresh_gamemode_entry_ui)
        try:
            if _is_steam_client_running():
                if not _shutdown_steam_client_gracefully(timeout_sec=12.0):
                    log_app_error("_unregister_from_steam_sync", "Steam did not exit within timeout")
                    if show_toast_on_done:
                        GLib.idle_add(
                            lambda: self._toast("❌ Failed to close Steam automatically, please exit Steam manually")
                        )
                    return False

            for cfg_dir in _get_steam_userdata_config_dirs():
                try:
                    _remove_shortcut_from_vdf(cfg_dir)
                except Exception as e:
                    log_app_error("_unregister_from_steam_sync_vdf", e)

            remaining = _find_dekisugi_steam_shortcuts()
            if remaining:
                log_app_error("_unregister_from_steam_sync", f"Shortcut still present after removal: {len(remaining)}")
                GLib.idle_add(self._refresh_gamemode_entry_ui, True)
                if show_toast_on_done:
                    GLib.idle_add(lambda: self._toast("❌ Removal failed, shortcut still present"))
                return False

            self.settings["GameModeRegistered"] = True
            self._save_settings()
            GLib.idle_add(self._refresh_gamemode_entry_ui, False)
            if show_toast_on_done:
                GLib.idle_add(lambda: self._toast("✅ Removed from Steam GameMode"))
            return True
        finally:
            self._gamemode_add_busy = False
            GLib.idle_add(self._refresh_gamemode_entry_ui)


    def _auto_setup_gamemode_bg(self):
        """Sync desktop shortcut; auto-register into Steam only on Gamescope-session devices."""
        def run():
            try:
                self._ensure_desktop_shortcut()
                if not is_gamescope_session_supported():
                    GLib.idle_add(self._refresh_gamemode_entry_ui, False)
                    return
                cfg_dirs = _get_steam_userdata_config_dirs()
                if not cfg_dirs:
                    GLib.idle_add(self._refresh_gamemode_entry_ui, False)
                    return

                existing = _find_dekisugi_steam_shortcuts()
                if existing:
                    if not _is_steam_client_running():
                        script_path = MAIN_SCRIPT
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
        """Add Dekisugi (--gamemode) as a non-Steam app with all 5 grid/icon assets."""
        if getattr(self, "_gamemode_add_busy", False):
            self._toast("⏳ Adding to GameMode, please wait...")
            return
        if _is_steam_client_running():
            choice = CenterMsgBox.show_ok_cancel(
                self,
                "检测到 Steam 正在运行，加入游戏模式需要先关闭 Steam，完成后重新打开 Steam 即可生效。\n"
                "是否继续？\n\n"
                "Steam is currently running and will be closed first before adding Dekisugi to GameMode. "
                "Reopen Steam afterward to apply.\n"
                "Continue?",
                title="加入游戏模式 / Add to GameMode",
                icon="warning",
            )
            if choice != "ok":
                return
        self._toast("⏳ Adding to Steam GameMode...")
        threading.Thread(
            target=lambda: self._register_in_steam_sync(show_toast_on_done=True, allow_shutdown_steam=True),
            daemon=True,
        ).start()


    def _on_remove_from_gamemode(self, btn=None):
        """Confirm removal of Dekisugi non-Steam shortcut and artwork (closing Steam first if running)."""
        if getattr(self, "_gamemode_add_busy", False):
            self._toast("⏳ Processing Steam GameMode action, please wait...")
            return
        if not self._is_in_gamemode():
            self._refresh_gamemode_entry_ui(False)
            return

        if _is_steam_client_running():
            msg = (
                "检测到 Steam 正在运行，移出游戏模式需要先关闭 Steam。\n"
                "移出后下次启动不会自动重新添加，是否继续？\n\n"
                "Steam is currently running and will be closed first before removing Dekisugi from GameMode.\n"
                "It will not be auto-re-added on launch. Continue?"
            )
        else:
            msg = (
                "确认从 Steam 移出 Dekisugi？\n"
                "移出后下次启动不会自动重新添加，可随时在此手动加回。\n\n"
                "Remove Dekisugi from Steam GameMode?\n"
                "It will not be auto-re-added on launch."
            )
        choice = CenterMsgBox.show_ok_cancel(
            self,
            msg,
            title="移出游戏模式 / Remove from GameMode",
            icon="warning",
        )
        if choice != "ok":
            return

        self._toast("⏳ Removing from Steam GameMode...")
        threading.Thread(target=lambda: self._unregister_from_steam_sync(show_toast_on_done=True), daemon=True).start()


    def _is_core_running(self):
        # 优先检查缓存 PID
        cached_pid = getattr(self, '_cached_mihomo_pid', None)
        if cached_pid:
            try:
                if _is_proc_alive_and_not_zombie(cached_pid):
                    comm_file = f"/proc/{cached_pid}/comm"
                    if os.path.exists(comm_file):
                        with open(comm_file, "r", encoding="utf-8", errors="ignore") as f:
                            if "mihomo" in f.read():
                                return True
            except Exception:
                pass
            self._cached_mihomo_pid = None

        # 回退到路径作用域 /proc 扫描（不 fork 子进程）
        pids = _list_mihomo_pids(self.base_dir)
        if pids:
            self._cached_mihomo_pid = pids[0]
            return True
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

            # 桌面端状态与指标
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

            # 游戏模式状态与指标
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

            # 托盘状态与菜单项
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

        if not hasattr(self, "_monitor_wakeup"):
            self._monitor_wakeup = threading.Event()

        def monitor_worker():
            last_trim_ts = time.monotonic()
            last_toggle_sync_ts = time.monotonic()
            while getattr(self, '_core_monitor_active', True):
                visible = bool(getattr(self, "_win_is_visible", False) or getattr(self, "is_game_mode", False))
                wait_sec = 2.5 if visible else 8.0
                self._monitor_wakeup.wait(timeout=wait_sec)
                self._monitor_wakeup.clear()
                if not getattr(self, '_core_monitor_active', True):
                    break
                now_ts = time.monotonic()
                if now_ts - last_trim_ts >= 300.0:  # 每 5 分钟回收一次堆内存
                    last_trim_ts = now_ts
                    trim_memory()

                if (getattr(self, '_core_status', '') == "processing" or 
                    getattr(self, '_tun_busy', False) or 
                    getattr(self, '_is_restarting', False) or 
                    getattr(self, '_is_starting', False) or 
                    getattr(self, '_is_stopping', False)):
                    continue
                try:
                    visible = bool(getattr(self, "_win_is_visible", False) or getattr(self, "is_game_mode", False))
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

                        # 意外退出后清理残留代理、刷新 DNS 并区分 SIGILL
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
                        self._sync_all_system_toggles()
                        last_toggle_sync_ts = now_ts
                    elif visible:
                        self._schedule_live_metrics_refresh(running)
                        if (now_ts - last_toggle_sync_ts) >= 3.0:
                            self._sync_all_system_toggles()
                            last_toggle_sync_ts = now_ts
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
        apply_system_proxy_port(get_configured_proxy_port(self.base_dir))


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
            cap_ready = self._is_tun_ready()
            gm_ready = tun_ready and cap_ready
            self.gm_tun_switch.set_sensitive(gm_ready)
            if hasattr(self.gm_tun_switch, '_card') and self.gm_tun_switch._card:
                self.gm_tun_switch._card.set_sensitive(gm_ready)
            if hasattr(self.gm_tun_switch, '_lbl') and self.gm_tun_switch._lbl:
                self.gm_tun_switch._lbl.set_markup(_T("TUN模式") if sensitive else "<span foreground='#F59E0B'>处理中\nprocessing</span>")
            if hasattr(self.gm_tun_switch, '_hint') and self.gm_tun_switch._hint:
                self.gm_tun_switch._hint.set_visible(not cap_ready)


    def _authorize_tun_with_pkexec(self) -> bool:
        """Grant cap_net_admin,cap_net_bind_service on bin/mihomo and minimal resolved polkit rule via pkexec."""
        return authorize_tun_permissions(self.base_dir)


    def _hot_toggle_tun_worker(self, is_enable, force_restart=False):
        try:
            with CORE_LIFECYCLE_LOCK:
                cport = get_configured_controller_port(self.base_dir)
                # 开启 TUN 时关闭系统代理，反之恢复
                self._sync_system_proxy(enable_proxy=not is_enable)

                active_yaml = get_active_yaml_path(self.base_dir)
                is_active = False
                live_tun = None

                if force_restart:
                    _mark_intentional_stop()
                    run_user_systemctl(["restart", "dekisugi-core"], check=True)
                    svc_ok = False
                    for _ in range(20):
                        time.sleep(0.25)
                        res = run_user_systemctl(["is-active", "dekisugi-core"])
                        if res.stdout.strip() == "active":
                            svc_ok = True
                            break
                    if svc_ok:
                        tun_ok, live_tun = verify_live_tun_state(is_enable, base_dir=self.base_dir, attempts=6, interval_sec=0.25)
                        if tun_ok:
                            is_active = True
                            _flush_linux_dns_caches()
                else:
                    # 优先整块 PUT /configs?force=true，避免局部 PATCH 重置参数
                    ok, err = self._sync_clash_hot_reload(active_yaml, timeout=15)
                    if ok:
                        tun_ok, live_tun = verify_live_tun_state(is_enable, base_dir=self.base_dir, attempts=6, interval_sec=0.25)
                        if tun_ok:
                            is_active = True
                            _ctrl_api_simple("DELETE", "/connections", cport, timeout=1.0)
                            _flush_linux_dns_caches()
                        else:
                            log_app_error("_hot_toggle_tun.VerifyAfterReload", f"expected={is_enable}, live={live_tun}")
                    else:
                        log_app_error("_hot_toggle_tun.ReloadCoreConfig", err)

                    if not is_active:
                        _ctrl_api_simple("PATCH", "/configs", cport, {"tun": {"enable": is_enable}}, timeout=2.0)
                        tun_ok, live_tun = verify_live_tun_state(is_enable, base_dir=self.base_dir, attempts=6, interval_sec=0.25)
                        if tun_ok:
                            is_active = True
                            _ctrl_api_simple("DELETE", "/connections", cport, timeout=1.0)
                            _flush_linux_dns_caches()
                        else:
                            _mark_intentional_stop()
                            run_user_systemctl(["restart", "dekisugi-core"], check=True)
                            svc_ok = False
                            for _ in range(15):
                                time.sleep(0.3)
                                res = run_user_systemctl(["is-active", "dekisugi-core"])
                                if res.stdout.strip() == "active":
                                    svc_ok = True
                                    break
                            if svc_ok:
                                tun_ok, live_tun = verify_live_tun_state(is_enable, base_dir=self.base_dir, attempts=6, interval_sec=0.25)
                                if tun_ok:
                                    is_active = True
                                    _flush_linux_dns_caches()

                if is_active:
                    self._update_core_status_ui("running")
                    if is_enable:
                        GLib.idle_add(lambda: self._toast("✅ TUN mode enabled (Global virtual NIC)"))
                    else:
                        GLib.idle_add(lambda: self._toast("✅ TUN mode disabled (Switched to system proxy)"))
                else:
                    fail_code, fail_msg = ("", "")
                    if is_enable:
                        fail_code, fail_msg = diagnose_tun_environment(self.base_dir)
                        log_app_error("_hot_toggle_tun.verify_failed", f"{fail_code}: live_tun={live_tun} ({fail_msg})")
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
                    if is_enable and fail_code:
                        GLib.idle_add(lambda fc=fail_code: self._toast(f"❌ TUN failed ({fc}), reverted"))
                        if fail_code in ("missing_capability", "no_tun_device"):
                            GLib.idle_add(
                                lambda m=fail_msg: CenterMsgBox.show_error(self, m, title="TUN 启用失败 / TUN Enable Failed") and False
                            )
                    else:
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
        target_path = config_path
        if os.path.basename(config_path) in ("config.yaml", "original.yaml"):
            ensure_legacy_override_migrated(self.base_dir)
            ok_ov, eff_path, ov_err = ensure_runtime_config_for_base(config_path, self.base_dir)
            if not ok_ov:
                return False, ov_err
            target_path = eff_path

        base_url, secret = self.clash_api.get_api_info()
        try:
            with _controller_urlopen(
                f"{base_url}/configs?force=true",
                method="PUT",
                data={"path": target_path},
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
            with CORE_LIFECYCLE_LOCK:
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


    @staticmethod
    def _set_switch_state(sw, active):
        if not sw:
            return
        val = bool(active)
        sw.set_active(val)
        if hasattr(sw, "set_state"):
            sw.set_state(val)

    def _safe_sync_tun_switches(self, is_active, gm_active=None):
        self._tun_updating = True
        if hasattr(self, 'tun_switch') and self.tun_switch:
            self._set_switch_state(self.tun_switch, bool(is_active))
        if hasattr(self, 'gm_tun_switch') and self.gm_tun_switch:
            self._set_switch_state(self.gm_tun_switch, bool(is_active if gm_active is None else gm_active))
        self._tun_updating = False


    def _on_tun_switch_toggled(self, switch, gparam):
        if getattr(self, "_tun_updating", False) or getattr(self, "_tun_busy", False):
            return
        is_enable = switch.get_active()
        self._tun_busy = True
        self._set_tun_switches_sensitive(False)
        self._safe_sync_tun_switches(is_enable)

        if not is_enable:
            self.settings["TunMode"] = False
            self._save_settings()
            self._update_tun_in_config(False)
            if self._is_core_running():
                self._hot_toggle_tun(False)
            else:
                self._toast("✅ TUN settings saved (Core not running)")
                def _unlock_off():
                    self._tun_busy = False
                    self._set_tun_switches_sensitive(True)
                    return False
                GLib.timeout_add(800, _unlock_off)
            return

        def _revert_and_unlock(toast_msg=None):
            self._safe_sync_tun_switches(False)
            if toast_msg:
                self._toast(toast_msg)
            self._tun_busy = False
            self._set_tun_switches_sensitive(True)

        def _continue_enable():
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
                    _revert_and_unlock()
                    return False

            if not self._is_tun_ready():
                if is_game_mode_active():
                    _revert_and_unlock("⚠️ Authorize TUN in Desktop Mode first")
                    return False
                if not check_user_password_set():
                    _revert_and_unlock()
                    show_password_required_dialog(self, "TUN 模式", "TUN Mode")
                    return False

                bin_path = os.path.join(self.base_dir, "bin", "mihomo")
                choice = CenterMsgBox.show_ok_cancel(
                    self,
                    "即将请求一次管理员授权（pkexec），用于以下最小权限变更：\n"
                    f"• 为内核赋予网络能力：setcap cap_net_admin,cap_net_bind_service=+ep {bin_path}\n"
                    f"• 写入仅限当前用户及 5 项 resolve1 操作的规则：{POLKIT_RESOLVED_RULE_PATH}\n\n"
                    "之后可随时在「高级 → 撤销系统授权」或执行 python3 dekisugi.py --revoke-permissions 一键收回。\n\n"
                    "One-time administrator authorization (pkexec) will apply:\n"
                    f"• Grant net capabilities: setcap cap_net_admin,cap_net_bind_service=+ep {bin_path}\n"
                    f"• Write a single-user, 5-action resolved polkit rule: {POLKIT_RESOLVED_RULE_PATH}\n\n"
                    "Revoke anytime via Advanced → Revoke System Auth or --revoke-permissions.",
                    title="TUN 授权说明 / TUN Authorization Notice",
                    icon="warning",
                )
                if choice != "ok":
                    _revert_and_unlock()
                    return False

                self._toast("⏳ Requesting one-time TUN authorization...")

                def _auth_and_enable():
                    auth_ok = self._authorize_tun_with_pkexec()
                    if not auth_ok:
                        def _on_auth_fail():
                            _revert_and_unlock("❌ TUN authorization cancelled or failed")
                            return False
                        GLib.idle_add(_on_auth_fail)
                        return

                    def _apply_enabled_after_auth():
                        self.settings["TunMode"] = True
                        self._save_settings()
                        self._update_tun_in_config(True)
                        self._safe_sync_tun_switches(True)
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
                        return False
                    GLib.idle_add(_apply_enabled_after_auth)

                threading.Thread(target=_auth_and_enable, daemon=True).start()
                return False

            self.settings["TunMode"] = True
            self._save_settings()
            self._update_tun_in_config(True)
            self._safe_sync_tun_switches(True)
            if self._is_core_running():
                self._hot_toggle_tun(True)
            else:
                self._toast("✅ TUN settings saved (Core not running)")
                def _unlock_on():
                    self._tun_busy = False
                    self._set_tun_switches_sensitive(True)
                    return False
                GLib.timeout_add(800, _unlock_on)
            return False

        GLib.idle_add(_continue_enable)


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
            write_ok = False
            reload_ok = False
            reload_err = ""
            updated_sources = []
            was_running_enh = False
            was_running_native = False
            try:
                write_ok = self._write_enhanced_urls_to_config(norm_urls)
                if write_ok:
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
                if not write_ok:
                    self._toast("❌ Failed to save config.yaml")
                    CenterMsgBox.show_error(
                        self,
                        "保存失败：无法写入 config/config.yaml，请检查 config/default.yaml 是否存在及目录权限。\n\nFailed to save config/config.yaml. Check that config/default.yaml exists and is writable.",
                    )
                    return False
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
                with CORE_LIFECYCLE_LOCK:
                    graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=True, base_dir=self.base_dir)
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
        """检查当前桌面（KDE kioslaverc / GNOME gsettings）系统代理是否已指向目标端口，避免重复重载。"""
        checked = False
        try:
            has_kde = bool(resolve_system_tool("kwriteconfig6") or resolve_system_tool("kwriteconfig5"))
            if has_kde:
                checked = True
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

            if resolve_system_tool("gsettings"):
                checked = True
                m_res = subprocess.run(
                    ["gsettings", "get", "org.gnome.system.proxy", "mode"],
                    capture_output=True, text=True, timeout=2,
                )
                p_res = subprocess.run(
                    ["gsettings", "get", "org.gnome.system.proxy.http", "port"],
                    capture_output=True, text=True, timeout=2,
                )
                if m_res.returncode != 0 or p_res.returncode != 0:
                    return False
                if m_res.stdout.strip().strip("'\"") != "manual":
                    return False
                if p_res.stdout.strip() != str(proxy_port):
                    return False
            return checked
        except Exception:
            return False


    def _ensure_core_ready_bg(self):
        """桌面托盘自启动 (--minimized) 时平滑确认核心就绪：核心已在运行则绝不停止或重启，避免打断其他桌面自启应用连接。"""
        def run_ensure():
            try:
                with CORE_LIFECYCLE_LOCK:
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
        mode = self.settings.get("RunMode", "enhanced")
        active_yaml = os.path.join(self.config_dir, "original.yaml" if mode == "native" else "config.yaml")
        runtime_yaml = os.path.join(self.config_dir, "runtime.yaml")
        if os.path.exists(active_yaml) and (os.path.exists(runtime_yaml) or os.path.isdir(os.path.join(self.config_dir, "overrides"))):
            try:
                ensure_legacy_override_migrated(self.base_dir)
                ensure_runtime_config_for_base(active_yaml, self.base_dir)
            except Exception as e:
                log_app_error("_update_tun_in_config.runtime", e)


    def _preflight_active_config_test(self):
        compat = check_core_cpu_compatibility(self.base_dir, force_refresh=False)
        if not compat.get("is_compatible", True):
            GLib.idle_add(lambda c=compat: self._show_core_incompatible_dialog(c) and False)
            return False
        mode = self.settings.get("RunMode", "enhanced")
        config_file = "original.yaml" if mode == "native" else "config.yaml"
        config_path = os.path.join(self.config_dir, config_file)
        if config_file == "config.yaml":
            ensure_config_yaml_exists(self.config_dir)
        ensure_legacy_override_migrated(self.base_dir)
        ok_ov, eff_path, ov_err = ensure_runtime_config_for_base(config_path, self.base_dir)
        if not ok_ov:
            GLib.idle_add(lambda: self._toast("❌ Override assembly error"))
            GLib.idle_add(lambda full_err=ov_err: CenterMsgBox.show_error(self, full_err, title="覆写组装失败 / Override Error") and False)
            return False
        ok, err = test_yaml_config_with_core(self.base_dir, eff_path, timeout_sec=12)
        if not ok:
            first_line = (err or "Unknown config error").splitlines()[0]
            if len(first_line) > 75:
                first_line = first_line[:72] + "..."
            GLib.idle_add(lambda fl=first_line: self._toast(f"❌ Config Error: {fl}"))
            GLib.idle_add(lambda full_err=err: CenterMsgBox.show_error(self, full_err, title="配置校验失败 / Config Error") and False)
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
                with CORE_LIFECYCLE_LOCK:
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
                with CORE_LIFECYCLE_LOCK:
                    if not self._preflight_active_config_test():
                        return

                    GLib.idle_add(lambda: self._toast("⏳ Restarting core service..."))
                    try:
                        graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=True, base_dir=self.base_dir)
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
                with CORE_LIFECYCLE_LOCK:
                    GLib.idle_add(lambda: self._toast("⏳ Stopping core service..."))
                    stopped_ok = graceful_stop_core(skip_delayed_dns_flush=False, stop_systemd_service=True, base_dir=self.base_dir)
                    if stopped_ok:
                        self._cached_mihomo_pid = None
                        self._last_core_running = False
                        trim_memory()
                        GLib.idle_add(lambda: self._update_core_status_ui("stopped"))
                        GLib.idle_add(lambda: self._toast("⏹ Core stopped successfully (Direct mode)"))
                    else:
                        actual_running = self._is_core_running()
                        self._last_core_running = actual_running
                        real_status = "running" if actual_running else "stopped"
                        GLib.idle_add(lambda rs=real_status: self._update_core_status_ui(rs))
                        GLib.idle_add(lambda: self._toast("❌ Failed to stop core cleanly"))
                        GLib.idle_add(
                            lambda: CenterMsgBox.show_error(
                                self,
                                "未能确认代理核心进程已完全退出，已保留当前系统代理状态，请查看日志排查。\n\n"
                                "Failed to confirm the proxy core stopped cleanly. System proxy state was preserved; check logs for details.",
                                title="停止失败 / Stop Failed",
                            ) and False
                        )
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
        # 剥离粘贴时带的顶级 key
        if lines and lines[0].strip() == f"{block_name}:":
            lines = lines[1:]

        # 去除公共前导缩进
        raw_dedented = textwrap.dedent("\n".join(lines)).split("\n")

        # 若删除顶级 key 后仍保留了整体前导缩进，按非注释最小缩进对齐
        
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
        if hasattr(self, "_adv_on_open_block_editor"):
            self._adv_on_open_block_editor("hosts")
            return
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
        if hasattr(self, "_adv_on_open_block_editor"):
            self._adv_on_open_block_editor("dns")
            return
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
            is_enable = is_tun_enabled_in_yaml(content, default=None)
            if is_enable is not None:
                self._safe_sync_tun_switches(is_enable)


    def _confirm_portal_auth_if_needed(self) -> bool:
        if self._is_nm_ready():
            return True
        if is_game_mode_active():
            CenterMsgBox.show_warning(
                self,
                "「禁用门户检测」需要一次性管理员授权（仅桌面模式可弹出授权框）。\n"
                "请先切回桌面模式点击授权一次，默认系统代理模式不受影响。\n\n"
                "Portal Bypass requires a one-time administrator authorization in Desktop Mode.\n"
                "Please switch to Desktop Mode to authorize once first; System Proxy mode still works normally.",
                title="需要桌面模式授权 / Desktop Authorization Required",
            )
            return False
        if not check_user_password_set():
            show_password_required_dialog(self, "禁用门户检测", "Portal Bypass")
            return False
        choice = CenterMsgBox.show_ok_cancel(
            self,
            "即将请求一次管理员授权（pkexec），用于以下最小权限变更：\n"
            f"• 创建并归属当前用户：{NM_CONNECTIVITY_CONF_PATH}\n"
            f"• 写入仅限当前用户重载 NetworkManager 的规则：{POLKIT_NM_RELOAD_RULE_PATH}\n\n"
            "之后可随时在「高级 → 撤销系统授权」或执行 python3 dekisugi.py --revoke-permissions 一键收回。\n\n"
            "One-time administrator authorization (pkexec) will apply:\n"
            f"• Create user-owned file: {NM_CONNECTIVITY_CONF_PATH}\n"
            f"• Write a single-user NetworkManager.reload rule: {POLKIT_NM_RELOAD_RULE_PATH}\n\n"
            "Revoke anytime via Advanced → Revoke System Auth or --revoke-permissions.",
            title="门户检测授权说明 / Portal Bypass Authorization",
            icon="warning",
        )
        return choice == "ok"


    def _ensure_nm_permissions(self):
        if self._is_nm_ready():
            return True

        if is_game_mode_active():
            GLib.idle_add(lambda: CenterMsgBox.show_warning(
                self,
                "「禁用门户检测」需要一次性管理员授权（仅桌面模式可弹出授权框）。\n"
                "请先切回桌面模式点击授权一次，默认系统代理模式不受影响。\n\n"
                "Portal Bypass requires a one-time administrator authorization in Desktop Mode.\n"
                "Please switch to Desktop Mode to authorize once first; System Proxy mode still works normally.",
                title="需要桌面模式授权 / Desktop Authorization Required",
            ) and False)
            return False

        if not check_user_password_set():
            GLib.idle_add(lambda: show_password_required_dialog(self, "禁用门户检测", "Portal Bypass") and False)
            return False

        GLib.idle_add(lambda: self._toast("⏳ Requesting one-time Portal Bypass authorization..."))
        ok = authorize_portal_permissions()
        if not ok:
            GLib.idle_add(lambda: self._toast("❌ Authorization cancelled or failed"))
        return ok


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
            self._set_switch_state(self.portal_switch, is_active)
        if hasattr(self, 'gm_portal_switch') and self.gm_portal_switch:
            self._set_switch_state(self.gm_portal_switch, is_active)
        self._update_portal_status_label(is_active)
        self._portal_updating = False


    def _safe_sync_autostart_switches(self, is_active):
        self._autostart_updating = True
        if hasattr(self, 'autostart_switch') and self.autostart_switch:
            self._set_switch_state(self.autostart_switch, is_active)
        if hasattr(self, 'gm_autostart_switch') and self.gm_autostart_switch:
            self._set_switch_state(self.gm_autostart_switch, is_active)
        self._update_autostart_status_label(is_active)
        self._autostart_updating = False


    def _on_portal_switch_toggled(self, switch, pspec):
        if getattr(self, "_portal_updating", False) or getattr(self, "_portal_busy", False):
            return
        is_disabled = switch.get_active()
        self._portal_busy = True
        self._set_portal_switches_sensitive(False)
        self._update_portal_status_label("processing")

        def _continue_portal():
            if not self._confirm_portal_auth_if_needed():
                self._safe_sync_portal_switches(not is_disabled)
                self._portal_busy = False
                self._set_portal_switches_sensitive(True)
                return False

            def run():
                try:
                    if is_disabled:
                        if not self._ensure_nm_permissions():
                            GLib.idle_add(lambda: (self._safe_sync_portal_switches(False) or False))
                            return
                        target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
                        try:
                            with open(target, "w", encoding="utf-8") as f:
                                f.write("[connectivity]\nuri=\ninterval=0\n")
                            subprocess.run([resolve_system_tool("nmcli") or "nmcli", "general", "reload"], check=True, timeout=8, env=_clean_subprocess_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            GLib.idle_add(lambda: (self._toast("✅ Network check disabled (fixed)") or False))
                            GLib.idle_add(lambda: (self._safe_sync_portal_switches(True) or False))
                        except Exception as e:
                            err_msg = str(e)
                            log_app_error("PortalBypass.disable", e)
                            GLib.idle_add(lambda m=err_msg: (self._toast(f"❌ Fix failed: {m}") or False))
                            GLib.idle_add(lambda: (self._safe_sync_portal_switches(False) or False))
                    else:
                        if not self._ensure_nm_permissions():
                            GLib.idle_add(lambda: (self._safe_sync_portal_switches(True) or False))
                            return
                        target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
                        try:
                            with open(target, "w", encoding="utf-8") as f:
                                f.write("\n")
                            subprocess.run([resolve_system_tool("nmcli") or "nmcli", "general", "reload"], check=True, timeout=8, env=_clean_subprocess_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            GLib.idle_add(lambda: (self._toast("✅ Default network check restored") or False))
                            GLib.idle_add(lambda: (self._safe_sync_portal_switches(False) or False))
                        except Exception as e:
                            err_msg = str(e)
                            log_app_error("PortalBypass.restore", e)
                            GLib.idle_add(lambda m=err_msg: (self._toast(f"❌ Restore failed: {m}") or False))
                            GLib.idle_add(lambda: (self._safe_sync_portal_switches(True) or False))
                finally:
                    time.sleep(0.8)
                    def unlock():
                        self._portal_busy = False
                        self._set_portal_switches_sensitive(True)
                        return False
                    GLib.idle_add(unlock)

            threading.Thread(target=run, daemon=True).start()
            return False

        GLib.idle_add(_continue_portal)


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
                    GLib.idle_add(lambda: (self._toast("⏳ Enabling autostart...") or False))
                    try:
                        ensure_user_systemd_units(main_script=MAIN_SCRIPT, python_exe=sys.executable)
                        try:
                            run_user_systemctl(["enable", "dekisugi-core"], check=True, timeout=15)
                        except Exception as first_err:
                            log_app_error("Autostart.enable.retry", first_err)
                            run_user_systemctl(["daemon-reload"], timeout=15)
                            run_user_systemctl(["enable", "dekisugi-core"], check=True, timeout=15)
                    except Exception as e:
                        log_app_error("Autostart.enable", e)
                        err_msg = str(e)[:60]
                        GLib.idle_add(lambda m=err_msg: (self._toast(f"❌ Autostart failed: {m}") or False))
                        GLib.idle_add(lambda: (self._safe_sync_autostart_switches(False) or False))
                        return
                    try:
                        os.makedirs(autostart_dir, exist_ok=True)
                        script_path = MAIN_SCRIPT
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
                        GLib.idle_add(lambda: (self._toast("✅ Autostart enabled (Systemd + Tray)") or False))
                        GLib.idle_add(lambda: (self._safe_sync_autostart_switches(True) or False))
                    except Exception as e:
                        log_app_error("Autostart.desktop", e)
                        err_msg = str(e)[:60]
                        GLib.idle_add(lambda m=err_msg: (self._toast(f"❌ Autostart failed: {m}") or False))
                        GLib.idle_add(lambda: (self._safe_sync_autostart_switches(False) or False))
                else:
                    GLib.idle_add(lambda: (self._toast("⏳ Disabling autostart...") or False))
                    try:
                        run_user_systemctl(["disable", "dekisugi-core"], timeout=15)
                    except Exception as e:
                        log_app_error("Autostart.disable", e)
                    if os.path.exists(desktop_file):
                        try:
                            os.remove(desktop_file)
                        except Exception as e:
                            log_app_error("Autostart.remove_desktop", e)
                    GLib.idle_add(lambda: (self._toast("🚫 Autostart disabled") or False))
                    GLib.idle_add(lambda: (self._safe_sync_autostart_switches(False) or False))
            finally:
                time.sleep(0.8)
                def unlock():
                    self._autostart_busy = False
                    self._set_autostart_switches_sensitive(True)
                    return False
                GLib.idle_add(unlock)

        threading.Thread(target=run, daemon=True).start()


    def _on_fix_conn(self, btn=None):
        if not self._confirm_portal_auth_if_needed():
            return
        def run():
            if not self._ensure_nm_permissions():
                return
            target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
            try:
                with open(target, "w") as f:
                    f.write("[connectivity]\nuri=\ninterval=0\n")
                subprocess.run([resolve_system_tool("nmcli") or "nmcli", "general", "reload"], check=True, timeout=8, env=_clean_subprocess_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                GLib.idle_add(lambda: self._toast("✅ Network check fixed"))
                GLib.idle_add(lambda: self._safe_sync_portal_switches(True))
            except Exception as e:
                err_msg = str(e)
                GLib.idle_add(lambda: self._toast(f"❌ Fix failed: {err_msg}"))
        threading.Thread(target=run, daemon=True).start()


    def _on_restore_conn(self, btn=None):
        if not self._confirm_portal_auth_if_needed():
            return
        def run():
            if not self._ensure_nm_permissions():
                return
            target = "/etc/NetworkManager/conf.d/99-dekisugi-connectivity.conf"
            try:
                with open(target, "w") as f:
                    f.write("\n")  # 清空文件即可恢复默认的 20-connectivity.conf 配置
                subprocess.run([resolve_system_tool("nmcli") or "nmcli", "general", "reload"], check=True, timeout=8, env=_clean_subprocess_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
                ensure_user_systemd_units(main_script=MAIN_SCRIPT, python_exe=sys.executable)
                try:
                    run_user_systemctl(["enable", "dekisugi-core"], check=True, timeout=15)
                except Exception as first_err:
                    log_app_error("Autostart.enable.retry", first_err)
                    run_user_systemctl(["daemon-reload"], timeout=15)
                    run_user_systemctl(["enable", "dekisugi-core"], check=True, timeout=15)
            except Exception as e:
                log_app_error("Autostart.enable", e)
                err_msg = str(e)[:60]
                GLib.idle_add(lambda m=err_msg: self._toast(f"❌ Autostart failed: {m}"))
                GLib.idle_add(lambda: self._safe_sync_autostart_switches(False))
                return

            os.makedirs(autostart_dir, exist_ok=True)
            
            script_path = MAIN_SCRIPT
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
                run_user_systemctl(["disable", "dekisugi-core"], timeout=15)
            except Exception as e:
                log_app_error("Autostart.disable", e)

            if os.path.exists(desktop_file):
                os.remove(desktop_file)
            GLib.idle_add(lambda: self._toast("🚫 Autostart disabled"))
            GLib.idle_add(lambda: self._safe_sync_autostart_switches(False))
        threading.Thread(target=run, daemon=True).start()
