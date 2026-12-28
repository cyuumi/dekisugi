"""Dekisugi UI mixin: NodesViewMixin."""

import time

from dekisugi_app.common.constants import log_app_error, trim_memory
from dekisugi_app.core.clash_api import (
    ProxyPreloadCache,
    are_string_lists_equal,
    extract_live_group_members,
    extract_provider_node_names,
    is_group_node_list_stale,
    is_single_group_node_stale,
)
from dekisugi_app.ui.gtk_compat import GLib, Gtk
from dekisugi_app.ui.widgets import (
    GroupIconHelper,
    NodeBadgeEngine,
    NodeBubbleToolTip,
    ProxyGroupHeaderCard,
    ProxyNodeCard,
    ProxyProviderCard,
    compute_provider_meta,
    extract_sorted_valid_groups,
    format_provider_update_time,
)

class NodesViewMixin:
    def _is_nodes_view_active(self):
        return bool(
            getattr(self, "is_game_mode", False)
            or (self.get_visible() and hasattr(self, "view_stack") and self.view_stack.get_visible_child_name() == "nodes")
        )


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
            if hasattr(self, "_preload_cache") and self._preload_cache is not None:
                self._preload_cache.reset()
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
            getattr(self, 'btn_nav_advanced', None),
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
        if hasattr(self, 'btn_nav_advanced') and self.btn_nav_advanced:
            self.btn_nav_advanced.set_active_state(False)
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
        self.btn_tab_groups.set_size_request(128, 34) if self.is_game_mode else self.btn_tab_groups.set_size_request(130, 34)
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
        self.btn_tab_providers.set_size_request(128, 34) if self.is_game_mode else self.btn_tab_providers.set_size_request(140, 34)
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
        if not self.is_game_mode:
            mode_box.set_size_request(216, 34)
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


    def _ensure_preload_cache(self):
        cache = getattr(self, "_preload_cache", None)
        if cache is None:
            cache = ProxyPreloadCache()
            self._preload_cache = cache
        return cache


    def _update_nodes_view_state(self):
        if not hasattr(self, "nodes_view"):
            return
        self._ensure_preload_cache()
        is_running = (getattr(self, "_core_status", "") == "running") or self._is_core_running()
        is_native = (self.settings.get("RunMode") == "native")
        if not is_running:
            self._nodes_empty_reason = "core_stopped"
            self._ensure_preload_cache().reset()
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

        self._nodes_empty_reason = ""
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
            nd = NodesViewMixin._resolve_effective_delay(proxies_dict, now_node, depth + 1)
            if 0 < nd < 5000:
                return nd
        all_nodes = item.get("all")
        if isinstance(all_nodes, list) and all_nodes:
            best = 0
            for sub_name in all_nodes:
                if not isinstance(sub_name, str) or not sub_name or sub_name == target_name:
                    continue
                sd = NodesViewMixin._resolve_effective_delay(proxies_dict, sub_name, depth + 1)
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
        self._ensure_preload_cache().set_proxies(proxies)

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
        valid_prov_cnt = sum(
            1 for k, p in providers.items()
            if isinstance(p, dict) and p.get("vehicleType") in ("HTTP", "File") and k not in ("default", "Compatible")
        )
        self._ensure_preload_cache().set_providers(providers, providers_count=valid_prov_cnt, completed=True)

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
