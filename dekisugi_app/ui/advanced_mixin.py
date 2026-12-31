"""Dekisugi AdvancedView mixin: Ports/Controller, 2x2 Block Overrides, and Network Repair."""

import os
import threading

from dekisugi_app.common.constants import BASE_DIR
from dekisugi_app.common.system_linux import (
    _flush_linux_dns_caches,
    apply_system_proxy_port,
    check_user_password_set,
    clear_system_proxy_completely,
    detect_linux_tun_conflicts,
    inspect_elevated_permissions,
    revoke_system_permissions,
)
from dekisugi_app.common.theme import SVG_EYE_CLOSED, SVG_EYE_OPEN, SVG_GAMEPAD, SVG_SHIELD_OFF, SVG_TRASH, SVG_WRENCH
from dekisugi_app.core.clash_api import _ctrl_api_simple
from dekisugi_app.core.lifecycle import _disable_tun_and_switch_to_system_proxy
from dekisugi_app.steam.vdf_shortcuts import _get_steam_userdata_config_dirs, is_gamescope_session_supported
from dekisugi_app.core.overrides import (
    apply_override_part_and_reload,
    has_override_part,
    is_override_part_enabled,
    read_override_part_text,
    set_override_part_enabled_and_reload,
)
from dekisugi_app.core.yaml_config import (
    _is_tun_enabled_in_active_yaml,
    _parse_yaml_scalar,
    _try_get_top_level_scalar_raw,
    extract_external_controller_from_yaml,
    extract_secret_from_yaml,
    get_active_yaml_path,
    get_configured_controller_port,
    get_configured_proxy_port,
)
from dekisugi_app.core.yaml_merge import (
    OverridePortsModel,
    apply_ports_model_to_override,
    are_yaml_blocks_equivalent,
    extract_ports_model,
    extract_top_level_block_raw,
    get_section_template,
    has_effective_override_content,
    try_normalize_controller_input,
    try_normalize_port_input,
)
from dekisugi_app.ui.gtk_compat import Gdk, Gtk, Pango, GLib
from dekisugi_app.ui.dialogs import CenterMsgBox, show_password_required_dialog
from dekisugi_app.ui.code_editor import YamlEditorDialog
from dekisugi_app.ui.widgets import NodeBubbleToolTip, render_svg_surface


_BLOCK_CARDS_META = (
    ("dns", "DNS", "DNS 设置覆写", "fake-ip / nameserver / fallback 策略覆写"),
    ("sniffer", "Sniffer", "域名嗅探配置", "TLS / HTTP / QUIC 协议嗅探与绕过配置"),
    ("hosts", "Hosts", "自定义 Hosts", "静态域名映射与局域网服务解析记录"),
    ("rules", "Rules", "分流规则扩展", "支持 +rules / rules+ 追加或完整 rules: 覆写"),
)


class AdvancedViewMixin:
    """Mixin adding the 'Advanced' tab (L-24) matching dekisugiwin layout."""

    def _adv_base_dir(self):
        return getattr(self, "base_dir", BASE_DIR)

    def _on_nav_advanced(self, _btn):
        if getattr(self, "is_game_mode", False) or not getattr(self, "advanced_view", None):
            return
        if hasattr(self, "_cancel_hide_release_timer"):
            self._cancel_hide_release_timer()
        NodeBubbleToolTip.get_instance().hide_tip()
        if hasattr(self, "btn_nav_panel") and self.btn_nav_panel:
            self.btn_nav_panel.set_active_state(False)
        if hasattr(self, "btn_nav_nodes") and self.btn_nav_nodes:
            self.btn_nav_nodes.set_active_state(False)
        if hasattr(self, "btn_nav_advanced") and self.btn_nav_advanced:
            self.btn_nav_advanced.set_active_state(True)
        self.view_stack.set_visible_child_name("advanced")
        self.refresh_advanced_view()
        self.queue_resize()

    def _build_advanced_view(self):
        self._adv_busy = False
        self._adv_syncing_switches = False
        self._adv_secret_visible = False
        self._adv_gm_is_added = False
        self._adv_committed = ("7890", "", "", "127.0.0.1:9090", "")
        self._adv_block_widgets = {}

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        root.set_homogeneous(True)
        root.set_margin_start(12)
        root.set_margin_end(12)
        root.set_margin_top(6)
        root.set_margin_bottom(10)

        # 左栏：端口与控制接口（及 Gamescope 环境下的 Steam 游戏模式入库卡片）
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left_col.set_hexpand(True)
        self._adv_left_col = left_col

        overlay_ports, content_ports, _ = self._make_card_container("端口与控制接口 / Ports & Controller")
        content_ports.set_spacing(0)
        content_ports.set_margin_start(16)
        content_ports.set_margin_end(16)
        content_ports.set_margin_top(14)
        content_ports.set_margin_bottom(12)
        self._adv_content_ports = content_ports

        row_mixed, self._adv_entry_mixed = self._adv_make_inline_field_row("Mixed Port:", "")
        row_redir, self._adv_entry_redir = self._adv_make_inline_field_row("Redir Port:", "")
        row_tproxy, self._adv_entry_tproxy = self._adv_make_inline_field_row("TProxy Port:", "")
        row_ctrl, self._adv_entry_ctrl = self._adv_make_inline_field_row("UI Controller:", "")
        secret_row = self._adv_make_inline_secret_row()

        btn_row_ports = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_row_ports.set_homogeneous(True)
        self._adv_btn_save_ports = self._make_two_line_btn(
            "保存", "Save", "btn-success", self._adv_on_save_ports, "document-save-symbolic"
        )
        self._adv_btn_reset_ports = self._make_two_line_btn(
            "重置", "Reset", "btn-danger", self._adv_on_reset_ports, "edit-undo-symbolic"
        )
        btn_row_ports.pack_start(self._adv_btn_save_ports, True, True, 0)
        btn_row_ports.pack_start(self._adv_btn_reset_ports, True, True, 0)

        port_rows = (row_mixed, row_redir, row_tproxy, row_ctrl, secret_row, btn_row_ports)
        for idx, row_widget in enumerate(port_rows):
            if idx > 0:
                sp = Gtk.Box()
                sp.set_size_request(-1, 6)
                content_ports.pack_start(sp, True, True, 0)
            content_ports.pack_start(row_widget, False, False, 0)

        left_col.pack_start(overlay_ports, True, True, 0)

        overlay_gm, content_gm, _ = self._make_card_container("游戏模式入库 / Steam GameMode")
        self._adv_overlay_gamemode = overlay_gm
        content_gm.set_spacing(6)
        content_gm.set_margin_start(16)
        content_gm.set_margin_end(16)
        content_gm.set_margin_top(14)
        content_gm.set_margin_bottom(12)

        self._adv_btn_gm_action = self._adv_make_action_btn(
            "加入游戏模式",
            "Add to GameMode",
            "btn-success",
            SVG_GAMEPAD,
            self._adv_on_gm_action,
        )
        content_gm.pack_start(self._adv_btn_gm_action, False, False, 0)
        overlay_gm.set_no_show_all(True)
        overlay_gm.hide()
        left_col.pack_start(overlay_gm, False, False, 0)

        # 右栏：配置块覆写与网络修复
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right_col.set_hexpand(True)
        self._adv_right_col = right_col

        # 配置块覆写（2x2）
        overlay_blocks, content_blocks, lbl_blocks = self._make_card_container("配置块覆写 / Block Overrides")
        self._adv_overrides_card_box = overlay_blocks.get_child()
        self._adv_overrides_card_title = lbl_blocks
        content_blocks.set_margin_start(16)
        content_blocks.set_margin_end(16)
        content_blocks.set_margin_top(16)
        content_blocks.set_margin_bottom(14)

        grid = Gtk.Grid()
        grid.set_row_spacing(12)
        grid.set_column_spacing(12)
        grid.set_column_homogeneous(True)
        grid.set_margin_top(0)

        for idx, (part, short_title, _zh_title, desc_text) in enumerate(_BLOCK_CARDS_META):
            chip = self._adv_build_block_chip(part, short_title, desc_text)
            self._adv_block_widgets[part] = chip
            grid.attach(chip["box"], idx % 2, idx // 2, 1, 1)

        content_blocks.pack_start(grid, False, False, 0)
        right_col.pack_start(overlay_blocks, False, False, 0)

        # Bottom Card: Network Repair & System Auth Revocation
        overlay_repair, content_repair, _ = self._make_card_container("网络与权限维护 / Network & Permissions")
        content_repair.set_spacing(6)
        content_repair.set_margin_start(16)
        content_repair.set_margin_end(16)
        content_repair.set_margin_top(14)
        content_repair.set_margin_bottom(12)

        lbl_repair_desc = Gtk.Label(
            label="刷新 DNS、断开旧连接并校准代理（不断开 Wi-Fi）。\n"
            "Flush DNS, reset old connections, and recalibrate proxy."
        )
        lbl_repair_desc.get_style_context().add_class("field-label-en")
        lbl_repair_desc.set_xalign(0.0)
        lbl_repair_desc.set_valign(Gtk.Align.CENTER)
        lbl_repair_desc.set_line_wrap(True)
        lbl_repair_desc.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        lbl_repair_desc.set_width_chars(30)
        lbl_repair_desc.set_max_width_chars(44)
        content_repair.pack_start(lbl_repair_desc, False, False, 0)

        self._adv_btn_repair = self._adv_make_action_btn(
            "一键修复网络",
            "Repair Network",
            "btn-repair",
            SVG_WRENCH,
            self._adv_on_repair_network,
        )
        content_repair.pack_start(self._adv_btn_repair, False, False, 0)

        content_repair.pack_start(Gtk.Box(), True, True, 0)

        divider = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        divider.get_style_context().add_class("adv-section-divider")
        divider.set_size_request(-1, 1)
        content_repair.pack_start(divider, False, False, 2)

        content_repair.pack_start(Gtk.Box(), True, True, 0)

        lbl_revoke_desc = Gtk.Label(
            label="撤销 setcap 与 polkit/NM 规则，同时关闭 TUN 切回系统代理。\n"
            "Revoke setcap & polkit/NM rules and disable TUN mode."
        )
        lbl_revoke_desc.get_style_context().add_class("field-label-en")
        lbl_revoke_desc.set_xalign(0.0)
        lbl_revoke_desc.set_valign(Gtk.Align.CENTER)
        lbl_revoke_desc.set_line_wrap(True)
        lbl_revoke_desc.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        lbl_revoke_desc.set_width_chars(30)
        lbl_revoke_desc.set_max_width_chars(44)
        content_repair.pack_start(lbl_revoke_desc, False, False, 0)

        self._adv_btn_revoke = self._adv_make_action_btn(
            "撤销系统授权",
            "Revoke System Auth",
            "btn-danger",
            SVG_SHIELD_OFF,
            self._adv_on_revoke_permissions,
        )
        content_repair.pack_start(self._adv_btn_revoke, False, False, 0)

        adv_bottom_sg = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        adv_bottom_sg.add_widget(self._adv_btn_save_ports)
        adv_bottom_sg.add_widget(self._adv_btn_reset_ports)
        adv_bottom_sg.add_widget(self._adv_btn_gm_action)
        adv_bottom_sg.add_widget(self._adv_btn_repair)
        adv_bottom_sg.add_widget(self._adv_btn_revoke)

        right_col.pack_start(overlay_repair, True, True, 0)

        root.pack_start(left_col, True, True, 0)
        root.pack_start(right_col, True, True, 0)

        self.refresh_advanced_view()
        return root

    def _adv_make_action_btn(self, zh_text, en_text, style_class, svg_markup, handler):
        btn = Gtk.Button()
        btn.get_style_context().add_class(style_class)
        btn.set_size_request(-1, 39)
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        inner.set_halign(Gtk.Align.CENTER)
        surf = render_svg_surface(svg_markup, "#FFFFFF", 16)
        img = Gtk.Image.new_from_surface(surf) if surf is not None else Gtk.Image()
        inner.pack_start(img, False, False, 0)
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        lbl_zh = Gtk.Label(label=zh_text)
        lbl_zh.get_style_context().add_class("btn-lbl-zh")
        lbl_en = Gtk.Label(label=en_text)
        lbl_en.get_style_context().add_class("btn-lbl-en")
        txt.pack_start(lbl_zh, False, False, 0)
        txt.pack_start(lbl_en, False, False, 0)
        inner.pack_start(txt, False, False, 0)
        btn._icon_img = img
        btn._lbl_zh = lbl_zh
        btn._lbl_en = lbl_en
        btn.add(inner)
        btn.connect("clicked", handler)
        return btn

    def _adv_make_inline_field_row(self, label_text, placeholder=""):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label(label=label_text)
        lbl.get_style_context().add_class("adv-field-label")
        lbl.set_xalign(0.0)
        lbl.set_width_chars(11)
        lbl.set_size_request(92, -1)
        row.pack_start(lbl, False, False, 0)

        entry = Gtk.Entry()
        entry.set_placeholder_text(placeholder)
        entry.set_hexpand(True)
        self._adv_bind_port_entry_keys(entry)
        row.pack_start(entry, True, True, 0)
        return row, entry

    def _adv_add_inline_field(self, parent_box, label_text, placeholder=""):
        row, entry = self._adv_make_inline_field_row(label_text, placeholder)
        parent_box.pack_start(row, False, False, 0)
        return entry

    def _adv_bind_port_entry_keys(self, entry):
        def _on_key(_w, event):
            state = event.state & Gtk.accelerator_get_default_mod_mask()
            if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not state:
                self._adv_on_save_ports(None)
                return True
            if event.keyval == Gdk.KEY_Escape:
                self._adv_restore_ports_from_committed()
                return True
            return False

        entry.connect("key-press-event", _on_key)

    def _adv_restore_ports_from_committed(self):
        c_mixed, c_redir, c_tproxy, c_ctrl, c_secret = self._adv_committed
        self._adv_entry_mixed.set_text(c_mixed)
        self._adv_entry_redir.set_text(c_redir)
        self._adv_entry_tproxy.set_text(c_tproxy)
        self._adv_entry_ctrl.set_text(c_ctrl)
        self._adv_entry_secret.set_text(c_secret)

    def _adv_make_inline_secret_row(self):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label(label="Secret:")
        lbl.get_style_context().add_class("adv-field-label")
        lbl.set_xalign(0.0)
        lbl.set_width_chars(11)
        lbl.set_size_request(92, -1)
        row.pack_start(lbl, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._adv_entry_secret = Gtk.Entry()
        self._adv_entry_secret.set_visibility(False)
        self._adv_entry_secret.set_invisible_char("•")
        self._adv_entry_secret.set_hexpand(True)
        self._adv_entry_secret.set_valign(Gtk.Align.CENTER)
        self._adv_bind_port_entry_keys(self._adv_entry_secret)
        right.pack_start(self._adv_entry_secret, True, True, 0)

        self._adv_btn_eye = Gtk.Button()
        self._adv_btn_eye.set_size_request(34, 28)
        self._adv_btn_eye.set_valign(Gtk.Align.CENTER)
        self._adv_btn_eye.set_tooltip_text("显示或隐藏 Secret / Toggle visibility")
        self._adv_btn_eye.connect("clicked", self._adv_on_toggle_eye)
        right.pack_end(self._adv_btn_eye, False, False, 0)
        self._adv_update_eye_btn()

        row.pack_start(right, True, True, 0)
        return row

    def _adv_update_eye_btn(self):
        ctx = self._adv_btn_eye.get_style_context()
        ctx.remove_class("eye-btn-closed")
        ctx.remove_class("eye-btn-open")
        svg = SVG_EYE_OPEN if self._adv_secret_visible else SVG_EYE_CLOSED
        cls = "eye-btn-open" if self._adv_secret_visible else "eye-btn-closed"
        ctx.add_class(cls)
        surf = render_svg_surface(svg, "#FFFFFF", 14)
        if surf is not None:
            self._adv_btn_eye.set_image(Gtk.Image.new_from_surface(surf))

    def _adv_on_toggle_eye(self, _btn):
        self._adv_secret_visible = not self._adv_secret_visible
        self._adv_entry_secret.set_visibility(self._adv_secret_visible)
        self._adv_update_eye_btn()

    def _adv_build_block_chip(self, part, short_title, desc_text):
        chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        chip.get_style_context().add_class("override-block-chip")
        chip.set_tooltip_text(desc_text)

        btn_open = Gtk.Button()
        btn_open.set_relief(Gtk.ReliefStyle.NONE)
        btn_open.get_style_context().add_class("override-chip-open-btn")
        btn_open.set_hexpand(True)
        lbl = Gtk.Label(label=short_title)
        lbl.get_style_context().add_class("override-chip-lbl")
        lbl.set_xalign(0.0)
        btn_open.add(lbl)
        btn_open.connect("clicked", lambda *_, p=part: self._adv_on_open_block_editor(p))
        chip.pack_start(btn_open, True, True, 0)

        sw = Gtk.Switch()
        sw.set_valign(Gtk.Align.CENTER)
        sw.get_style_context().add_class("green-switch")
        sw.get_style_context().add_class("override-block-switch")
        sw.connect("notify::active", self._adv_on_block_switch, part)
        chip.pack_end(sw, False, False, 0)

        return {"box": chip, "btn_open": btn_open, "switch": sw}

    def _adv_read_base_ports_snapshot(self, base_dir):
        base_mixed = "7890"
        base_redir = ""
        base_tproxy = ""
        base_ctrl = "127.0.0.1:9090"
        base_secret = ""
        try:
            base_path = get_active_yaml_path(base_dir)
            cfg_fallback = os.path.join(base_dir, "config", "config.yaml")
            native_path = os.path.join(base_dir, "config", "original.yaml")
            if (
                not os.path.exists(base_path)
                and os.path.normpath(base_path) == os.path.normpath(native_path)
                and os.path.exists(cfg_fallback)
            ):
                base_path = cfg_fallback
            if not os.path.exists(base_path):
                return (base_mixed, base_redir, base_tproxy, base_ctrl, base_secret)

            with open(base_path, "r", encoding="utf-8") as f:
                raw = f.read()

            def _read_port(key_name):
                r = _try_get_top_level_scalar_raw(raw, key_name)
                if r is None:
                    return ""
                val = _parse_yaml_scalar(r).strip()
                return val if val.isdigit() and int(val) > 0 else ""

            mixed = _read_port("mixed-port") or _read_port("port")
            if mixed:
                base_mixed = mixed
            base_redir = _read_port("redir-port")
            base_tproxy = _read_port("tproxy-port")
            ctrl = extract_external_controller_from_yaml(raw)
            if ctrl:
                base_ctrl = ctrl
            base_secret = extract_secret_from_yaml(raw) or ""
        except Exception:
            pass
        return (base_mixed, base_redir, base_tproxy, base_ctrl, base_secret)

    def refresh_advanced_view(self):
        """Sync Ports form (effective override or base) and 4 Block chips from disk."""
        if not hasattr(self, "_adv_entry_mixed"):
            return
        base_dir = self._adv_base_dir()
        is_native = self.settings.get("RunMode") == "native"

        ports_raw = read_override_part_text("ports", base_dir)
        model = extract_ports_model(ports_raw)
        base_mixed, base_redir, base_tproxy, base_ctrl, base_secret = self._adv_read_base_ports_snapshot(base_dir)

        eff_mixed = model.mixed_port or base_mixed
        eff_redir = model.redir_port or base_redir
        eff_tproxy = model.tproxy_port or base_tproxy
        eff_ctrl = model.external_controller or base_ctrl
        eff_secret = model.secret if model.has_secret_override else base_secret

        self._adv_entry_mixed.set_text(eff_mixed)
        self._adv_entry_redir.set_text(eff_redir)
        self._adv_entry_tproxy.set_text(eff_tproxy)
        self._adv_entry_ctrl.set_text(eff_ctrl)
        self._adv_entry_secret.set_text(eff_secret)
        self._adv_committed = (eff_mixed, eff_redir, eff_tproxy, eff_ctrl, eff_secret)

        self._adv_syncing_switches = True
        try:
            ov_box = getattr(self, "_adv_overrides_card_box", None)
            ov_lbl = getattr(self, "_adv_overrides_card_title", None)
            if ov_box is not None:
                if is_native:
                    ov_box.get_style_context().add_class("card-panel-disabled")
                else:
                    ov_box.get_style_context().remove_class("card-panel-disabled")
            if ov_lbl is not None:
                if is_native:
                    ov_lbl.get_style_context().add_class("card-header-badge-disabled")
                else:
                    ov_lbl.get_style_context().remove_class("card-header-badge-disabled")
            for part, meta in self._adv_block_widgets.items():
                enabled = is_override_part_enabled(part, base_dir) if has_override_part(part, base_dir) else False
                box_ctx = meta["box"].get_style_context()
                meta["switch"].set_active(bool(enabled))
                if hasattr(meta["switch"], "set_state"):
                    meta["switch"].set_state(bool(enabled))
                if is_native:
                    meta["box"].set_sensitive(False)
                    box_ctx.add_class("override-block-chip-disabled")
                else:
                    meta["box"].set_sensitive(True)
                    box_ctx.remove_class("override-block-chip-disabled")
        finally:
            self._adv_syncing_switches = False

        if hasattr(self, "refresh_custom_nodes_entry_state"):
            self.refresh_custom_nodes_entry_state()
        self._adv_refresh_gamemode_card()

    def _adv_refresh_gamemode_card(self, in_gamemode=None):
        """Show the Steam GameMode card only on Gamescope-session devices with Steam userdata."""
        overlay = getattr(self, "_adv_overlay_gamemode", None)
        if overlay is None:
            return False
        supported = is_gamescope_session_supported() and bool(_get_steam_userdata_config_dirs())
        if not supported:
            overlay.hide()
            overlay.set_no_show_all(True)
            return False

        overlay.set_no_show_all(False)
        overlay.show_all()

        if in_gamemode is None:
            added = bool(self._is_in_gamemode()) if hasattr(self, "_is_in_gamemode") else False
        else:
            added = bool(in_gamemode)
        self._adv_gm_is_added = added
        busy = bool(getattr(self, "_adv_busy", False) or getattr(self, "_gamemode_add_busy", False))

        btn = getattr(self, "_adv_btn_gm_action", None)
        if btn is not None:
            ctx = btn.get_style_context()
            if added:
                ctx.remove_class("btn-success")
                ctx.add_class("btn-danger")
                icon_svg = SVG_TRASH
                lbl_zh, lbl_en = ("移出游戏模式", "Remove from GameMode")
            else:
                ctx.remove_class("btn-danger")
                ctx.add_class("btn-success")
                icon_svg = SVG_GAMEPAD
                lbl_zh, lbl_en = ("加入游戏模式", "Add to GameMode")
            if hasattr(btn, "_icon_img") and btn._icon_img is not None:
                surf = render_svg_surface(icon_svg, "#FFFFFF", 16)
                if surf is not None:
                    btn._icon_img.set_from_surface(surf)
            if busy:
                btn.set_sensitive(False)
                if hasattr(btn, "_lbl_zh"):
                    btn._lbl_zh.set_text("处理中...")
                if hasattr(btn, "_lbl_en"):
                    btn._lbl_en.set_text("Processing...")
            else:
                btn.set_sensitive(True)
                if hasattr(btn, "_lbl_zh"):
                    btn._lbl_zh.set_text(lbl_zh)
                if hasattr(btn, "_lbl_en"):
                    btn._lbl_en.set_text(lbl_en)
        return False

    def _adv_on_gm_action(self, _btn):
        if getattr(self, "_adv_busy", False) or getattr(self, "_gamemode_add_busy", False):
            return
        if getattr(self, "_adv_gm_is_added", False):
            if hasattr(self, "_on_remove_from_gamemode"):
                self._on_remove_from_gamemode(None)
        else:
            if hasattr(self, "_on_add_to_gamemode"):
                self._on_add_to_gamemode(None)

    def _adv_set_busy(self, busy, action=None):
        self._adv_busy = busy
        for w in (self._adv_btn_save_ports, self._adv_btn_reset_ports, self._adv_btn_repair, self._adv_btn_revoke):
            w.set_sensitive(not busy)
        self._adv_refresh_gamemode_card(in_gamemode=getattr(self, "_adv_gm_is_added", None))
        for entry in (
            self._adv_entry_mixed,
            self._adv_entry_redir,
            self._adv_entry_tproxy,
            self._adv_entry_ctrl,
            self._adv_entry_secret,
        ):
            entry.set_editable(not busy)
        if getattr(self._adv_btn_save_ports, "_lbl_zh", None) is not None:
            if busy and action == "save":
                self._adv_btn_save_ports._lbl_zh.set_text("保存中")
                self._adv_btn_save_ports._lbl_en.set_text("Saving")
            else:
                self._adv_btn_save_ports._lbl_zh.set_text("保存")
                self._adv_btn_save_ports._lbl_en.set_text("Save")
        if getattr(self._adv_btn_reset_ports, "_lbl_zh", None) is not None:
            if busy and action == "reset":
                self._adv_btn_reset_ports._lbl_zh.set_text("重置中")
                self._adv_btn_reset_ports._lbl_en.set_text("Resetting")
            else:
                self._adv_btn_reset_ports._lbl_zh.set_text("重置")
                self._adv_btn_reset_ports._lbl_en.set_text("Reset")

    def _adv_on_save_ports(self, _btn):
        if self._adv_busy:
            return
        base_dir = self._adv_base_dir()

        ok_m, norm_m, err_m = try_normalize_port_input(self._adv_entry_mixed.get_text())
        if not ok_m:
            CenterMsgBox.show_error(self, f"Mixed Port 格式错误：\n{err_m}")
            return
        ok_r, norm_r, err_r = try_normalize_port_input(self._adv_entry_redir.get_text())
        if not ok_r:
            CenterMsgBox.show_error(self, f"Redir Port 格式错误：\n{err_r}")
            return
        ok_t, norm_t, err_t = try_normalize_port_input(self._adv_entry_tproxy.get_text())
        if not ok_t:
            CenterMsgBox.show_error(self, f"TProxy Port 格式错误：\n{err_t}")
            return
        ok_c, norm_c, err_c = try_normalize_controller_input(self._adv_entry_ctrl.get_text())
        if not ok_c:
            CenterMsgBox.show_error(self, f"UI Controller 格式错误：\n{err_c}")
            return

        secret_val = self._adv_entry_secret.get_text() or ""
        c_mixed, c_redir, c_tproxy, c_ctrl, c_secret = self._adv_committed
        if (
            norm_m == c_mixed
            and norm_r == c_redir
            and norm_t == c_tproxy
            and norm_c.lower() == c_ctrl.lower()
            and secret_val == c_secret
        ):
            self._toast("No changes", allow_system_notify=False, align="left")
            return

        base_mixed, base_redir, base_tproxy, base_ctrl, base_secret = self._adv_read_base_ports_snapshot(base_dir)
        model = OverridePortsModel()
        model.mixed_port = norm_m if (norm_m and norm_m != base_mixed) else ""
        model.redir_port = norm_r if (norm_r and norm_r != base_redir) else ""
        model.tproxy_port = norm_t if (norm_t and norm_t != base_tproxy) else ""
        model.external_controller = norm_c if (norm_c and norm_c.lower() != base_ctrl.lower()) else ""
        if secret_val != base_secret:
            model.has_secret_override = True
            model.secret = secret_val
        else:
            model.has_secret_override = False
            model.secret = ""

        new_raw = apply_ports_model_to_override("", model)
        self._adv_set_busy(True, action="save")
        self._toast("⏳ Saving port settings...", allow_system_notify=False, align="left")

        def _worker():
            ok, err, restarted = apply_override_part_and_reload("ports", new_raw, base_dir)
            GLib.idle_add(self._adv_on_ports_applied, ok, err, restarted, False)

        threading.Thread(target=_worker, daemon=True).start()

    def _adv_on_reset_ports(self, _btn):
        if self._adv_busy:
            return
        base_dir = self._adv_base_dir()
        if not has_override_part("ports", base_dir):
            self.refresh_advanced_view()
            self._toast("Already at default", allow_system_notify=False, align="left")
            return

        self._adv_set_busy(True, action="reset")
        self._toast("⏳ Resetting port settings...", allow_system_notify=False, align="left")

        def _worker():
            ok, err, restarted = apply_override_part_and_reload("ports", "", base_dir)
            GLib.idle_add(self._adv_on_ports_applied, ok, err, restarted, True)

        threading.Thread(target=_worker, daemon=True).start()

    def _adv_on_ports_applied(self, ok, err, restarted, is_reset):
        self._adv_set_busy(False)
        if ok:
            self.refresh_advanced_view()
            if hasattr(self, "_schedule_live_metrics_refresh"):
                self._schedule_live_metrics_refresh(self._is_core_running())
            if is_reset:
                msg = "Ports reset to default"
            elif self._is_core_running():
                msg = "Ports saved & core restarted" if restarted else "Ports saved & reloaded"
            else:
                msg = "Ports saved (applies on next start)"
            self._toast(f"✅ {msg}", allow_system_notify=False, align="left")
        else:
            CenterMsgBox.show_error(self, err or "应用端口配置失败。\nFailed to apply ports override.")
        return False

    def _adv_on_block_switch(self, sw, _param, part):
        if self._adv_syncing_switches or self._adv_busy:
            return
        if self.settings.get("RunMode") == "native":
            return

        base_dir = self._adv_base_dir()
        want_enable = bool(sw.get_active())
        if want_enable and not has_override_part(part, base_dir):
            self._adv_syncing_switches = True
            sw.set_active(False)
            if hasattr(sw, "set_state"):
                sw.set_state(False)
            self._adv_syncing_switches = False
            GLib.idle_add(lambda p=part: (self._adv_on_open_block_editor(p) and False))
            return

        self._adv_set_busy(True)

        def _worker():
            ok, err, _restarted = set_override_part_enabled_and_reload(part, want_enable, base_dir)
            GLib.idle_add(self._adv_on_block_toggled_done, part, want_enable, ok, err)

        threading.Thread(target=_worker, daemon=True).start()

    def _adv_on_block_toggled_done(self, part, want_enable, ok, err):
        self._adv_set_busy(False)
        self.refresh_advanced_view()
        if ok:
            title = dict((m[0], m[1]) for m in _BLOCK_CARDS_META).get(part, part.upper())
            msg = f"{title} override enabled" if want_enable else f"{title} override disabled"
            self._toast(f"✅ {msg}", allow_system_notify=False, align="left")
        else:
            CenterMsgBox.show_error(self, err or f"切换 {part} 覆写状态失败。")
        return False

    def _adv_on_open_block_editor(self, part):
        if self._adv_busy:
            return
        if self.settings.get("RunMode") == "native":
            CenterMsgBox.show_warning(
                self,
                "原生模式下已全局禁用配置块覆写，请先切换回增强模式。\nBlock overrides are disabled in Original Mode.",
            )
            return

        base_dir = self._adv_base_dir()
        base_cfg = get_active_yaml_path(base_dir)
        base_raw = ""
        if os.path.exists(base_cfg):
            try:
                with open(base_cfg, "r", encoding="utf-8") as f:
                    base_raw = f.read()
            except Exception:
                pass

        default_yaml_path = os.path.join(base_dir, "config", "default.yaml")
        default_raw = ""
        if os.path.exists(default_yaml_path):
            try:
                with open(default_yaml_path, "r", encoding="utf-8") as f:
                    default_raw = f.read()
            except Exception:
                pass

        base_block = "" if part == "rules" else extract_top_level_block_raw(base_raw, part)
        cur_part_raw = read_override_part_text(part, base_dir)
        has_existing = has_effective_override_content(cur_part_raw)

        if has_existing:
            initial_text = cur_part_raw
        elif part == "rules":
            initial_text = ""
        else:
            initial_text = base_block or get_section_template(part)

        meta_map = {m[0]: m for m in _BLOCK_CARDS_META}
        _, short_title, zh_title, desc_text = meta_map[part]
        editor_mode = "rules" if part == "rules" else "block"
        if part == "rules":
            hint = "+rules: 前插 Prepend  |  rules+: 后插 Append  |  rules: 整表替换 Replace"
        else:
            hint = ""

        def _reset_cb():
            if part == "rules":
                return ""
            def_blk = extract_top_level_block_raw(default_raw, part) if default_raw else ""
            return base_block or def_blk or get_section_template(part)

        def _template_cb():
            return get_section_template(part)

        def _save_cb(new_text, dlg):
            effective = (new_text or "").strip()
            if part != "rules" and effective and base_block and are_yaml_blocks_equivalent(effective, base_block):
                effective = ""

            dlg.set_busy(True)

            def _worker():
                ok, err, _restarted = apply_override_part_and_reload(part, effective, base_dir)
                GLib.idle_add(_done, ok, err, bool(has_effective_override_content(effective)))

            def _done(ok, err, has_content):
                if not dlg.get_visible():
                    return False
                dlg.set_busy(False)
                if ok:
                    dlg.saved_ok = True
                    dlg.response(Gtk.ResponseType.OK)
                    self.refresh_advanced_view()
                    if has_content:
                        self._toast(f"✅ {short_title} override saved & applied", allow_system_notify=False, align="left")
                    else:
                        self._toast(f"✅ {short_title} restored to default", allow_system_notify=False, align="left")
                else:
                    dlg.set_status(err or "校验失败 / Validation failed", is_error=True)
                return False

            threading.Thread(target=_worker, daemon=True).start()
            return None

        dlg = YamlEditorDialog(
            self,
            title=f"编辑 {short_title} 覆写 / Edit {short_title} Override",
            initial_text=initial_text,
            save_callback=_save_cb,
            reset_callback=_reset_cb if editor_mode == "block" else None,
            template_callback=_template_cb if editor_mode == "rules" else None,
            mode=editor_mode,
            hint_text=hint,
            placeholder_text="",
        )
        dlg.run()
        dlg.destroy()
        self.refresh_advanced_view()

    def _adv_on_repair_network(self, _btn):
        if self._adv_busy:
            return
        base_dir = self._adv_base_dir()
        self._adv_set_busy(True)
        self._toast("⏳ Flushing DNS & checking network...", allow_system_notify=False, align="left")

        def _worker():
            _flush_linux_dns_caches()
            running = self._is_core_running()
            closed_ok = False
            if running:
                ctrl_port = get_configured_controller_port(base_dir)
                closed_ok = _ctrl_api_simple("DELETE", "/connections", ctrl_port, timeout=1.5)
                if self.settings.get("TunMode", False):
                    clear_system_proxy_completely()
                else:
                    apply_system_proxy_port(get_configured_proxy_port(base_dir))
            else:
                clear_system_proxy_completely()
            tun_diag = detect_linux_tun_conflicts()
            GLib.idle_add(self._adv_on_repair_done, running, closed_ok, tun_diag)

        threading.Thread(target=_worker, daemon=True).start()

    def _adv_on_repair_done(self, running, closed_ok, tun_diag):
        self._adv_set_busy(False)
        if running:
            suffix = " (connections closed & proxy recalibrated)" if closed_ok else " (proxy recalibrated)"
        else:
            suffix = " (stale proxy & DNS cache cleared)"
        self._toast(f"✅ Network repaired{suffix}", allow_system_notify=False, align="left")

        if isinstance(tun_diag, dict) and tun_diag.get("has_conflict"):
            ifaces = ", ".join(tun_diag.get("conflict_ifaces") or [])
            CenterMsgBox.show_warning(
                self,
                f"检测到当前开启了 IP 转发且存在可能竞争路由的虚拟网卡：\n{ifaces}\n\n"
                "若开启 TUN 后仍出现部分网页无法打开，请检查 Tailscale / Docker / WireGuard 等虚拟网卡是否抢占默认路由。\n"
                f"Detected active virtual interfaces with IP forwarding enabled: {ifaces}.",
                title="网络接口冲突提示 / Virtual NIC Notice",
            )
        return False

    def _adv_on_revoke_permissions(self, _btn):
        if self._adv_busy:
            return
        base_dir = self._adv_base_dir()
        info = inspect_elevated_permissions(base_dir)
        if not info.get("has_any"):
            CenterMsgBox.show_info(
                self,
                "当前未检测到已授予的系统权限或规则文件（setcap / polkit / NetworkManager）。\n\n"
                "No elevated permissions or system rule files are currently installed.",
                title="无需撤销 / Nothing to Revoke",
            )
            return

        bullet_list = "\n".join(f"• {p}" for p in info.get("present_paths", []))
        choice = CenterMsgBox.show_ok_cancel(
            self,
            "将通过一次管理员授权（pkexec）移除以下系统权限与规则：\n"
            f"{bullet_list}\n\n"
            "如果当前开启了 TUN 模式，会先自动关闭并切回系统代理模式；之后的系统代理模式仍可正常使用。\n\n"
            "The following elevated permissions and rules will be removed via pkexec:\n"
            f"{bullet_list}\n\n"
            "TUN Mode (if active) will be disabled and switched to System Proxy mode first.",
            title="确认撤销系统授权 / Confirm Revoke Auth",
            icon="warning",
        )
        if choice != "ok":
            return

        if not check_user_password_set():
            show_password_required_dialog(self, "撤销系统授权", "Revoke System Auth")
            return

        self._adv_set_busy(True)
        self._toast("⏳ Revoking system permissions...")

        def _worker():
            tun_was_on = bool(self.settings.get("TunMode", False)) or _is_tun_enabled_in_active_yaml(base_dir)
            if tun_was_on:
                _disable_tun_and_switch_to_system_proxy(base_dir)
            ok = revoke_system_permissions(base_dir=base_dir)
            GLib.idle_add(self._adv_on_revoke_done, ok, tun_was_on)

        threading.Thread(target=_worker, daemon=True).start()

    def _adv_on_revoke_done(self, ok, tun_was_on):
        self._adv_set_busy(False)
        if tun_was_on:
            self.settings["TunMode"] = False
            if hasattr(self, "_save_settings"):
                self._save_settings()
            if hasattr(self, "_safe_sync_tun_switches"):
                self._safe_sync_tun_switches(False)
        if hasattr(self, "_set_tun_switches_sensitive"):
            self._set_tun_switches_sensitive(True)
        if ok:
            if hasattr(self, "_safe_sync_portal_switches"):
                self._safe_sync_portal_switches(False)
            if hasattr(self, "_set_portal_switches_sensitive"):
                self._set_portal_switches_sensitive(True)
            if hasattr(self, "_update_core_status_ui"):
                self._update_core_status_ui()
            self._toast("✅ System permissions revoked (TUN & Portal Bypass cleared)", allow_system_notify=False, align="left")
        else:
            self._toast("❌ Permission revocation cancelled or failed", allow_system_notify=False, align="left")
        return False
