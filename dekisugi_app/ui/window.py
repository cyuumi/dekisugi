"""Dekisugi main window, tray integration, and GUI entrypoint."""

import argparse
import math
import os
import shutil
import signal
import subprocess
import sys
import threading

from dekisugi_app.common.constants import (
    BASE_DIR,
    MAIN_SCRIPT,
    _clean_subprocess_env,
    cleanup_leftover_update_artifacts,
    is_game_mode_active,
    is_real_gamescope_session,
    log_app_error,
    trim_memory,
)
from dekisugi_app.common.system_linux import (
    clear_system_proxy_completely,
    ensure_mihomo_executable,
    handle_restart_wait_arg,
    kill_old_gui,
    run_user_systemctl,
    sync_desktop_and_menu_shortcuts,
)
from dekisugi_app.common.theme import (
    CSS,
    CSS_GAME_MODE,
    SVG_ADVANCED,
    SVG_DASHBOARD,
    SVG_NODES,
    SVG_UPDATE,
    SVG_WEBUI,
    _hex_to_rgb,
)
from dekisugi_app.core.clash_api import ClashApiClient
from dekisugi_app.core.compat import build_core_incompatible_dialog_message, check_core_cpu_compatibility
from dekisugi_app.core.lifecycle import (
    cleanup_proxy_if_core_stopped,
    download_and_wash_config,
    graceful_stop_core,
    heal_after_system_resume,
    start_daemon_global,
    stop_daemon_global,
)
from dekisugi_app.core.update_service import UpdateService
from dekisugi_app.core.web_server import generate_session_token, start_web_server
from dekisugi_app.core.yaml_config import ensure_config_yaml_exists, get_active_yaml_path, load_settings_global
from dekisugi_app.steam.gamepad import GamepadController
from dekisugi_app.ui.advanced_mixin import AdvancedViewMixin
from dekisugi_app.ui.dashboard_mixin import DashboardMixin
from dekisugi_app.ui.dialogs import CenterMsgBox, ExitConfirmDialog, build_dekisugi_titlebar
from dekisugi_app.ui.gamemode_mixin import GameModeMixin
from dekisugi_app.ui.gtk_compat import (
    GLib,
    Gdk,
    GdkPixbuf,
    Gio,
    Gtk,
    HAS_APPINDICATOR,
    appindicator,
    cairo,
)
from dekisugi_app.ui.nodes_mixin import NodesViewMixin
from dekisugi_app.ui.widgets import (
    NavRailButton,
    NodeBubbleToolTip,
    _boxed_btn_icon_color,
    _get_ui_scale_factor,
    make_boxed_btn_image,
    render_svg_surface,
)

class DekisugiWindow(Gtk.ApplicationWindow, DashboardMixin, NodesViewMixin, AdvancedViewMixin, GameModeMixin):
    def __init__(self, minimized=False):
        super().__init__(title="Dekisugi Control Panel")
        self._started_minimized = bool(minimized)
        self._gamemode_add_busy = False
        self.is_game_mode = is_game_mode_active()

        if not self.is_game_mode:
            self.get_style_context().add_class("dekisugi-desktop-win")
            build_dekisugi_titlebar(
                self,
                "Dekisugi Control Panel",
                show_minimize=True,
                show_maximize=False,
                show_close=True,
                on_close=lambda: self._on_delete_event(self, None),
            )
        phys_w, phys_h, res_src = self._detect_active_resolution()
        self._log_hotplug(f"Window init: active resolution = {phys_w}x{phys_h} ({res_src}), game_mode={self.is_game_mode}")

        if self.is_game_mode:
            self.set_title("Dekisugi GameMode")
            is_real_gamescope = is_real_gamescope_session()

            if is_real_gamescope:
                # 同步 XRandR 分辨率到物理屏，避免 Xwayland 保留旧模式
                self._set_xrandr_resolution(phys_w, phys_h)

            display = Gdk.Display.get_default()
            if display:
                # 监听显示器热插拔
                display.connect("monitor-added", lambda d, m: self._schedule_screen_readapt())
                display.connect("monitor-removed", lambda d, m: self._schedule_screen_readapt())

            screen = Gdk.Screen.get_default()
            if screen:
                screen.connect("size-changed", lambda s: self._schedule_screen_readapt())
                screen.connect("monitors-changed", lambda s: self._schedule_screen_readapt())

            # 150ms DRM 轮询补偿 Gamescope 下不发 XRandR 事件的情况
            self._last_applied_res = (phys_w, phys_h)
            self._pending_readapt_res = None
            self._verify_adapt_timer = None
            self._screen_readapt_timer = None
            self._last_display_sig = self._get_display_signature()

            if is_real_gamescope:
                GLib.timeout_add(150, self._poll_drm_display_change)
                # 显式设置窗口物理尺寸，避免纵横比继承错误
                self.set_default_size(phys_w, phys_h)
                self.resize(phys_w, phys_h)
                self.fullscreen()
                self._is_fs = True
            else:
                win_w = min(1280, max(960, phys_w - 80))
                win_h = min(800, max(640, phys_h - 80))
                self.set_default_size(win_w, win_h)
                self.resize(win_w, win_h)
                self.set_resizable(True)
                self._is_fs = False
        else:
            self.set_resizable(False)
            
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_border_width(4)

        # 关闭时隐藏到托盘，并在失焦/隐藏时收起悬浮气泡
        self._last_win_geom = None
        self._win_is_visible = bool(not minimized or self.is_game_mode)
        self._monitor_wakeup = threading.Event()
        self._dbus_subs = []
        self._resume_heal_timer_id = None
        self.connect("delete-event", self._on_delete_event)
        self.connect("key-press-event", self._on_gm_key_press)
        self.connect("focus-out-event", lambda *_: NodeBubbleToolTip.get_instance().hide_tip() or False)
        self.connect("map-event", self._on_win_map_event)
        self.connect("unmap-event", self._on_win_unmap_event)
        self.connect("window-state-event", self._on_window_state_event)
        self.connect("configure-event", self._on_win_configure)

        self.base_dir = BASE_DIR
        self.config_dir = os.path.join(self.base_dir, "config")
        self.settings_file = os.path.join(self.config_dir, "settings.json")
        os.makedirs(self.config_dir, exist_ok=True)
        ensure_config_yaml_exists(self.config_dir)
        self.clash_api = ClashApiClient(self.base_dir)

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
        self._steam_shortcut_monitors = {}
        self._steam_vdf_debounce_id = None
        self._setup_system_event_monitors()

        self.settings = self._load_settings()

        # 按模式加载对应 CSS
        css_provider = Gtk.CssProvider()
        if self.is_game_mode:
            css_provider.load_from_data(CSS_GAME_MODE.encode('utf-8'))
            settings = Gtk.Settings.get_default()
            if settings:
                settings.set_property("gtk-application-prefer-dark-theme", True)
            self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
            
            # 仅真实 Gamescope/Big Picture 隐藏鼠标指针
            is_real_gamescope = is_real_gamescope_session()
            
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
                # 桌面 1x 屏幕字体渲染设置（仅作用于本进程）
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

        # 顶层 Overlay（承载 Toast）
        self.overlay = Gtk.Overlay()
        self.add(self.overlay)
        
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

        # 主布局：游戏模式用顶栏双标签，桌面模式用左侧导航栏
        self._toggle_engine_handler_id = None
        self.gm_topbar = None
        self.nav_rail = None
        if self.is_game_mode:
            self.root_hbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
            self.root_hbox.set_halign(Gtk.Align.FILL)
            self.root_hbox.set_valign(Gtk.Align.FILL)
            self.root_hbox.set_margin_start(20)
            self.root_hbox.set_margin_end(20)
            self.root_hbox.set_margin_top(16)
            self.root_hbox.set_margin_bottom(16)
            self.overlay.add(self.root_hbox)

            self.nav_rail = None
            self.btn_nav_advanced = None
            self.btn_nav_webui = None
            self.btn_nav_update = None

            self.gm_topbar = self._build_game_mode_header()
            self.root_hbox.pack_start(self.gm_topbar, False, False, 0)

            self.view_stack = Gtk.Stack()
            self.view_stack.set_homogeneous(True)
            self.view_stack.set_transition_type(Gtk.StackTransitionType.NONE)
            self.view_stack.set_hexpand(True)
            self.view_stack.set_vexpand(True)
            self.root_hbox.pack_start(self.view_stack, True, True, 0)
        else:
            self.root_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            self.overlay.add(self.root_hbox)

            self.nav_rail = self._build_nav_rail()
            self.root_hbox.pack_start(self.nav_rail, False, False, 0)

            self.view_stack = Gtk.Stack()
            self.root_hbox.set_size_request(812, 366)
            self.root_hbox.set_halign(Gtk.Align.FILL)
            self.root_hbox.set_valign(Gtk.Align.FILL)
            self.root_hbox.set_spacing(0)
            self.view_stack.set_transition_type(Gtk.StackTransitionType.NONE)
            self.root_hbox.pack_start(self.view_stack, True, True, 0)

        self._web_server = None
        self._web_token = generate_session_token() if self.is_game_mode else ""

        # 面板页
        if self.is_game_mode:
            self.home_view = self._build_game_mode_ui()
            self.home_view.set_hexpand(True)
            self.home_view.set_vexpand(True)
        else:
            self.home_view = self._build_home_view()
        self.view_stack.add_named(self.home_view, "panel")

        # 节点页
        self.nodes_view = self._build_nodes_view()
        if self.is_game_mode:
            self.nodes_view.set_hexpand(True)
            self.nodes_view.set_vexpand(True)
        self.view_stack.add_named(self.nodes_view, "nodes")

        # 仅桌面模式构建高级设置页
        if self.is_game_mode:
            self.advanced_view = None
        else:
            self.advanced_view = self._build_advanced_view()
            self.view_stack.add_named(self.advanced_view, "advanced")

        self._start_tab = os.environ.pop("DEKISUGI_START_TAB", None)
        self.view_stack.set_visible_child_name("panel")
        self.gm_stack = self.view_stack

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
        
        # 仅桌面模式创建托盘
        if not self.is_game_mode:
            self.init_tray()

        # 后台监控核心状态
        self._core_status = "stopped"
        self._cached_mihomo_pid = None
        self._last_core_running = self._is_core_running()
        self._update_core_status_ui("running" if self._last_core_running else "stopped")
        self._update_mode_labels()
        self._update_nodes_view_state()
        self._sync_all_files_from_disk(force_overwrite=True)
        self._sync_all_system_toggles()
        self._init_config_file_watcher()
        if not self.is_game_mode:
            self._init_steam_shortcuts_watcher()
        self._start_core_status_monitor()

        # 同步出站模式；托盘静默启动时延迟到打开面板或节点页再构建节点树
        if self._last_core_running:
            self.clash_api.get_configs_async(self._on_configs_loaded)
            if self.is_game_mode or (not self._started_minimized and hasattr(self, 'view_stack') and self.view_stack.get_visible_child_name() == "nodes"):
                self._load_nodes_data()
        self.connect("map-event", lambda *_: self._cancel_hide_release_timer() or False)

        # 仅在 GameMode 启动局域网扫码配置服务，退出/销毁时关闭
        if self.is_game_mode:
            self._web_server = start_web_server(
                token=self._web_token,
                on_config_applied=self._on_web_config_applied,
            )
        self.connect("destroy", lambda *_: self._stop_web_server())

        # 桌面首启自动注册 Steam 非游戏快捷方式（手动删除后不再重加）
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
                cur_tab = self.view_stack.get_visible_child_name() if hasattr(self, "view_stack") else None
                if cur_tab == "nodes" and self._is_core_running():
                    self._request_stale_structure_refresh()
                elif cur_tab == "advanced" and hasattr(self, "refresh_advanced_view"):
                    self.refresh_advanced_view()
                if hasattr(self, "refresh_custom_nodes_entry_state"):
                    self.refresh_custom_nodes_entry_state()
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


    def _wake_core_monitor(self):
        ev = getattr(self, "_monitor_wakeup", None)
        if ev is not None:
            ev.set()


    def _on_win_map_event(self, *_args):
        self._win_is_visible = True
        self._wake_core_monitor()
        def _bg_metrics():
            try:
                self._schedule_live_metrics_refresh(self._is_core_running())
                self._sync_all_system_toggles()
                if not self.is_game_mode:
                    GLib.idle_add(self._init_steam_shortcuts_watcher)
                    in_gm = self._is_in_gamemode()
                    GLib.idle_add(self._refresh_gamemode_entry_ui, in_gm)
            except Exception:
                pass
        threading.Thread(target=_bg_metrics, daemon=True).start()
        return False


    def _on_win_unmap_event(self, *_args):
        self._win_is_visible = False
        NodeBubbleToolTip.get_instance().hide_tip()
        return False


    def _setup_system_event_monitors(self):
        """Subscribe to login1 PrepareForSleep (resume heal) and systemd core unit PropertiesChanged."""
        def _on_prepare_for_sleep(_conn, _sender, _path, _iface, _signal, params, _user_data=None):
            try:
                unpacked = params.unpack()
                if not unpacked or unpacked[0] is not False:
                    return
                if getattr(self, "_resume_heal_timer_id", None):
                    try:
                        GLib.source_remove(self._resume_heal_timer_id)
                    except Exception:
                        pass
                    self._resume_heal_timer_id = None

                def _fire_resume_heal():
                    self._resume_heal_timer_id = None
                    def _worker():
                        try:
                            res = heal_after_system_resume(
                                base_dir=self.base_dir,
                                reload_fn=lambda: self._sync_clash_hot_reload(
                                    get_active_yaml_path(self.base_dir), timeout=15
                                ),
                            )
                            if res.get("reloaded"):
                                GLib.idle_add(lambda: self._toast("🔄 TUN restored after resume"))
                        except Exception as ex:
                            log_app_error("PrepareForSleep.heal", ex)
                        finally:
                            self._wake_core_monitor()
                    threading.Thread(target=_worker, daemon=True, name="ResumeHeal").start()
                    return False

                self._resume_heal_timer_id = GLib.timeout_add(1800, _fire_resume_heal)
            except Exception as ex:
                log_app_error("PrepareForSleep.handler", ex)

        def _on_unit_props_changed(*_args):
            self._wake_core_monitor()

        try:
            sys_bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            sub_id = sys_bus.signal_subscribe(
                "org.freedesktop.login1",
                "org.freedesktop.login1.Manager",
                "PrepareForSleep",
                "/org/freedesktop/login1",
                None,
                Gio.DBusSignalFlags.NONE,
                _on_prepare_for_sleep,
                None,
            )
            self._dbus_subs.append((sys_bus, sub_id))
        except Exception as ex:
            log_app_error("setup_dbus.login1", ex)

        try:
            sess_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            sub_id = sess_bus.signal_subscribe(
                "org.freedesktop.systemd1",
                "org.freedesktop.DBus.Properties",
                "PropertiesChanged",
                "/org/freedesktop/systemd1/unit/dekisugi_2dcore_2eservice",
                None,
                Gio.DBusSignalFlags.NONE,
                _on_unit_props_changed,
                None,
            )
            self._dbus_subs.append((sess_bus, sub_id))
        except Exception as ex:
            log_app_error("setup_dbus.systemd1", ex)


    def _cleanup_dbus_monitors(self):
        tid = getattr(self, "_resume_heal_timer_id", None)
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
            self._resume_heal_timer_id = None
        for bus, sub_id in list(getattr(self, "_dbus_subs", ())):
            try:
                bus.signal_unsubscribe(sub_id)
            except Exception:
                pass
        if hasattr(self, "_dbus_subs"):
            self._dbus_subs.clear()
        vdf_tid = getattr(self, "_steam_vdf_debounce_id", None)
        if vdf_tid:
            try:
                GLib.source_remove(vdf_tid)
            except Exception:
                pass
            self._steam_vdf_debounce_id = None
        for mon in list((getattr(self, "_steam_shortcut_monitors", None) or {}).values()):
            try:
                mon.cancel()
            except Exception:
                pass
        if hasattr(self, "_steam_shortcut_monitors") and isinstance(self._steam_shortcut_monitors, dict):
            self._steam_shortcut_monitors.clear()


    def _on_web_config_applied(self, mode, status):
        def _refresh():
            try:
                self._sync_all_files_from_disk(force_overwrite=False)
                if status == "reloaded":
                    if self._is_core_running():
                        cur_tab = self.view_stack.get_visible_child_name() if hasattr(self, "view_stack") else None
                        if cur_tab == "nodes" and hasattr(self, "_load_nodes_data"):
                            self._load_nodes_data()
                        elif hasattr(self, "_request_stale_structure_refresh"):
                            self._request_stale_structure_refresh()
                    if hasattr(self, "_toast"):
                        self._toast("✅ Saved & hot-reloaded from phone")
            except Exception:
                pass
            return False

        GLib.idle_add(_refresh)


    def _stop_web_server(self):
        srv = getattr(self, "_web_server", None)
        self._web_server = None
        if srv is not None:
            try:
                srv.stop()
            except Exception:
                pass


    def _on_delete_event(self, widget, event):
        NodeBubbleToolTip.get_instance().hide_tip()
        if self.is_game_mode:
            self._on_quit_app()
            return True
        self._win_is_visible = False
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
                    self._wake_core_monitor()
                    stopped_ok = graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=True, base_dir=self.base_dir)
                    if not stopped_ok:
                        self._core_monitor_active = True
                        self._user_stopping_or_restarting = False
                        self._last_core_running = self._is_core_running()
                        self._wake_core_monitor()
                        self._update_core_status_ui()
                        CenterMsgBox.show_error(
                            self,
                            "未能确认代理核心进程已完全退出，已保留当前代理状态并中止退出，请检查日志。\n\n"
                            "Failed to confirm the proxy core stopped cleanly. Exit aborted and system proxy state preserved.",
                            title="停止失败 / Stop Failed",
                        )
                        return
                    self._last_core_running = False
                    self._cached_mihomo_pid = None
        else:
            clear_system_proxy_completely()
        self._cleanup_dbus_monitors()
        self._stop_web_server()
        self._core_monitor_active = False
        self._user_stopping_or_restarting = True
        self._wake_core_monitor()
        app = self.get_application()
        if app:
            app.quit()
        sys.exit(0)


    def _apply_start_tab(self, tab_name):
        if not hasattr(self, 'view_stack'):
            return False
        if tab_name == "advanced" and (getattr(self, "is_game_mode", False) or not getattr(self, "advanced_view", None)):
            tab_name = "panel"
        self.view_stack.set_visible_child_name(tab_name)
        if tab_name == "nodes":
            if hasattr(self, 'btn_nav_panel') and self.btn_nav_panel:
                self.btn_nav_panel.set_active_state(False)
            if hasattr(self, 'btn_nav_nodes') and self.btn_nav_nodes:
                self.btn_nav_nodes.set_active_state(True)
            if hasattr(self, 'btn_nav_advanced') and self.btn_nav_advanced:
                self.btn_nav_advanced.set_active_state(False)
            if not self._group_cards and self._is_core_running():
                self._load_nodes_data()
            GLib.idle_add(self._auto_focus_nodes_view)
        elif tab_name == "advanced":
            if hasattr(self, 'btn_nav_panel') and self.btn_nav_panel:
                self.btn_nav_panel.set_active_state(False)
            if hasattr(self, 'btn_nav_nodes') and self.btn_nav_nodes:
                self.btn_nav_nodes.set_active_state(False)
            if hasattr(self, 'btn_nav_advanced') and self.btn_nav_advanced:
                self.btn_nav_advanced.set_active_state(True)
            if hasattr(self, 'refresh_advanced_view'):
                self.refresh_advanced_view()
        elif tab_name == "panel":
            if hasattr(self, 'btn_nav_panel') and self.btn_nav_panel:
                self.btn_nav_panel.set_active_state(True)
            if hasattr(self, 'btn_nav_nodes') and self.btn_nav_nodes:
                self.btn_nav_nodes.set_active_state(False)
            if hasattr(self, 'btn_nav_advanced') and self.btn_nav_advanced:
                self.btn_nav_advanced.set_active_state(False)
        return False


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
        btn.set_size_request(-1, 39)
        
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


    def _build_nav_rail(self):
        nav_rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        nav_rail.get_style_context().add_class("nav-rail-box")
        nav_rail.set_size_request(60, -1)

        self.btn_nav_panel = NavRailButton("面板", "Panel", SVG_DASHBOARD, self._on_nav_panel)
        self.btn_nav_nodes = NavRailButton("节点", "Nodes", SVG_NODES, self._on_nav_nodes)
        self.btn_nav_advanced = NavRailButton("高级", "Advanced", SVG_ADVANCED, self._on_nav_advanced)
        self.btn_nav_webui = NavRailButton("网页", "WebUI", SVG_WEBUI, lambda _: self._on_open_panel(None), is_action=True)
        self.btn_nav_update = NavRailButton("更新", "Update", SVG_UPDATE, lambda _: self._on_check_update(None), is_action=True)

        nav_rail.pack_start(self.btn_nav_panel, False, False, 0)
        nav_rail.pack_start(self.btn_nav_nodes, False, False, 0)
        nav_rail.pack_start(self.btn_nav_advanced, False, False, 0)

        spacer = Gtk.Box()
        nav_rail.pack_start(spacer, True, True, 0)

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
        if hasattr(self, 'btn_nav_advanced') and self.btn_nav_advanced:
            self.btn_nav_advanced.set_active_state(False)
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


    def _toast(self, msg, allow_system_notify=True, align="center"):
        """显示应用内沉浸式底部气泡 (Toast)"""
        if getattr(self, "_toast_tid", None):
            try:
                GLib.source_remove(self._toast_tid)
            except Exception:
                pass
            self._toast_tid = None
        if align == "left":
            self.toast_revealer.set_halign(Gtk.Align.START)
            self.toast_revealer.set_margin_start(78)
        else:
            self.toast_revealer.set_halign(Gtk.Align.CENTER)
            self.toast_revealer.set_margin_start(0)
        self.toast_label.set_text(msg)
        self.toast_revealer.set_reveal_child(True)
        self._toast_tid = GLib.timeout_add(2500, self._hide_toast)


    def _hide_toast(self):
        self._toast_tid = None
        self.toast_revealer.set_reveal_child(False)
        return False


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
            # Wayland 下先 hide 再 show 以便重新拿到焦点
            self.hide()
            self.deiconify()
            self.set_keep_above(True)
            self.show_all()
            self.present()
            from gi.repository import GLib
            GLib.timeout_add(500, lambda: self.set_keep_above(False) or False)
            self._try_present_pending_core_compat_warning(from_foreground_show=True)
            cur_tab = self.view_stack.get_visible_child_name() if hasattr(self, "view_stack") else None
            if cur_tab == "nodes":
                self._load_nodes_data()
                self._trigger_auto_proxy_delay_test(force=False)
            elif cur_tab == "advanced" and hasattr(self, "refresh_advanced_view"):
                self.refresh_advanced_view()
            if hasattr(self, "refresh_custom_nodes_entry_state"):
                self.refresh_custom_nodes_entry_state()
            def _refresh_on_open():
                try:
                    self._schedule_live_metrics_refresh(self._is_core_running())
                    in_gm = self._is_in_gamemode()
                    GLib.idle_add(self._refresh_gamemode_entry_ui, in_gm)
                except Exception:
                    pass
            threading.Thread(target=_refresh_on_open, daemon=True).start()

        # 顶部状态项（保持 sensitive=True 避免主题把图标去色）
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

        # Panel
        item_panel = Gtk.MenuItem(label="Panel")
        item_panel.connect("activate", _show_panel)
        menu.append(item_panel)

        # WebUI
        item_webui = Gtk.MenuItem(label="WebUI")
        item_webui.connect("activate", lambda _: self._on_open_panel(None))
        menu.append(item_webui)

        menu.append(Gtk.SeparatorMenuItem())

        # 按运行状态显示 Start 或 Restart/Stop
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


def main():
    # Wait for restarting parent process BEFORE auto-heal cleanup or single-instance lock
    handle_restart_wait_arg(sys.argv[1:])
    cleanup_leftover_update_artifacts()

    parser = argparse.ArgumentParser(description="dekisugi")
    parser.add_argument("--restart-wait", dest="restart_wait", default="", help="Wait for parent PID exit before startup")
    parser.add_argument("--start", action="store_true", help="Start the proxy engine")
    parser.add_argument("--start-foreground", action="store_true", help="Start the proxy engine in foreground")
    parser.add_argument("--stop", action="store_true", help="Stop the proxy engine")
    parser.add_argument("--cleanup-proxy", action="store_true", help="Clear system proxy if core is stopped")
    parser.add_argument("--update", action="store_true", help="Update and wash config from URL")
    parser.add_argument("--pull-native", action="store_true", help="Pull native config")
    parser.add_argument("--minimized", action="store_true", help="Start in background")
    parser.add_argument("--gamemode", "--game-mode", dest="gamemode", action="store_true", help="Launch in Steam Deck Game Mode UI")
    
    args = parser.parse_args()
    if args.gamemode:
        os.environ["DEKISUGI_FORCE_GAMEMODE"] = "1"
    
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
        
    if args.cleanup_proxy:
        cleanup_proxy_if_core_stopped()
        sys.exit(0)
    if args.stop:
        sys.exit(0 if stop_daemon_global() else 1)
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
OnFailure=dekisugi-core-cleanup.service

[Service]
Type=notify
NotifyAccess=all
TimeoutStartSec=15
Environment=MALLOC_ARENA_MAX=2
ExecStart={sys.executable} {MAIN_SCRIPT} --start-foreground
ExecStop={sys.executable} {MAIN_SCRIPT} --stop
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
ExecStart={sys.executable} {MAIN_SCRIPT} --cleanup-proxy
"""
    units_changed = False
    for unit_path, unit_body in (
        (service_file, service_content),
        (cleanup_service_file, cleanup_service_content),
    ):
        if not os.path.exists(unit_path) or open(unit_path, "r", encoding="utf-8").read() != unit_body:
            with open(unit_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(unit_body)
            units_changed = True
    if units_changed:
        run_user_systemctl(["daemon-reload"])

    is_game_mode = is_game_mode_active()

    if is_game_mode and args.minimized:
        # 游戏模式无托盘，不支持静默后台启动
        sys.exit(0)

    ensure_mihomo_executable(BASE_DIR)
    threading.Thread(target=sync_desktop_and_menu_shortcuts, args=(BASE_DIR,), daemon=True).start()

    Gtk.Window.set_default_icon_from_file(os.path.join(BASE_DIR, "dekisugi.png"))
    GLib.set_prgname('Dekisugi')

    # 游戏模式禁用 D-Bus 单实例，避免 Steam 启动态丢失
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

    def _on_unix_signal():
        for win in list(app.get_windows()):
            if hasattr(win, "_stop_web_server"):
                win._stop_web_server()
        app.quit()
        return False

    for _sig in (signal.SIGTERM, signal.SIGINT):
        try:
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, _sig, _on_unix_signal)
        except Exception:
            pass

    app.connect("activate", on_activate)
    app.run(None)
