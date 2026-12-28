"""Custom Nodes & 3-state Chain-Relay manager dialog (Direct / RelayEntry / RelayExit)."""

import threading

from dekisugi_app.common.constants import BASE_DIR
from dekisugi_app.common.theme import SVG_LINK
from dekisugi_app.core.custom_nodes import (
    CustomNodeEntry,
    CustomNodeRole,
    parse_import_text,
    parse_nodes_yaml_file,
    serialize_nodes_yaml_file,
    sync_flags_to_raw_yaml,
    validate_single_node_yaml,
)
from dekisugi_app.core.overrides import (
    apply_override_part_and_reload,
    read_override_part_text,
)
from dekisugi_app.ui.gtk_compat import Gtk, Gdk, GLib, Pango
from dekisugi_app.ui.dialogs import attach_dialog_to_parent, _make_bilingual_dialog_btn, CenterMsgBox
from dekisugi_app.ui.widgets import BadgeWidget, NodeBadgeEngine, render_svg_surface
from dekisugi_app.ui.code_editor import (
    DEFAULT_PLACEHOLDER_4LINE,
    MorandiCodeEditor,
    YamlEditorDialog,
)


_ROLE_META = {
    CustomNodeRole.DIRECT: ("#8C939B", "直连 Direct", "role-pill-direct", "独立节点 / Direct standalone proxy"),
    CustomNodeRole.RELAY_ENTRY: ("#2B5B84", "前置 Entry", "role-pill-entry", "链式代理前置跳 (进入 Chain-Relay 组)"),
    CustomNodeRole.RELAY_EXIT: ("#923D4D", "落地 Exit", "role-pill-exit", "链式代理落地节点 (dialer-proxy: Chain-Relay)"),
}


def _hex_rgb(h):
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


class RoleCyclePill(Gtk.Button):
    """3-state pill cycling Direct -> RelayEntry -> RelayExit."""

    def __init__(self, role, on_changed=None):
        super().__init__()
        self._role = CustomNodeRole(role)
        self._on_changed = on_changed
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.get_style_context().add_class("role-pill-btn")

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        box.set_halign(Gtk.Align.CENTER)
        self._dot = Gtk.DrawingArea()
        self._dot.set_size_request(8, 8)
        self._dot.connect("draw", self._on_draw_dot)
        box.pack_start(self._dot, False, False, 0)

        self._lbl = Gtk.Label()
        self._lbl.get_style_context().add_class("role-pill-lbl")
        box.pack_start(self._lbl, False, False, 0)
        self.add(box)

        self.connect("clicked", self._on_clicked)
        self.connect("button-press-event", self._on_button_press)
        self._apply_role()

    def _on_draw_dot(self, widget, cr):
        alloc = widget.get_allocation()
        cx = alloc.width / 2.0
        cy = alloc.height / 2.0
        color_hex = _ROLE_META[self._role][0] if self.get_sensitive() else "#B8BDC3"
        cr.arc(cx, cy, 3.6, 0, 6.283185307179586)
        cr.set_source_rgb(*_hex_rgb(color_hex))
        cr.fill()
        return False

    def _on_button_press(self, _widget, event):
        if event.button == 3 and self.get_sensitive():
            nxt = (int(self._role) + 2) % 3
            self._role = CustomNodeRole(nxt)
            self._apply_role()
            if self._on_changed:
                self._on_changed(self._role)
            return True
        return False

    def _apply_role(self):
        ctx = self.get_style_context()
        for _, _, cls_name, _ in _ROLE_META.values():
            ctx.remove_class(cls_name)
        _, text, cls_name, tip = _ROLE_META[self._role]
        ctx.add_class(cls_name)
        self._lbl.set_text(text)
        self.set_tooltip_text(f"{tip}\n点击切换：直连 -> 前置 Entry -> 落地 Exit")
        self._dot.queue_draw()

    def set_role(self, role):
        self._role = CustomNodeRole(role)
        self._apply_role()

    def _on_clicked(self, _btn):
        nxt = (int(self._role) + 1) % 3
        self._role = CustomNodeRole(nxt)
        self._apply_role()
        if self._on_changed:
            self._on_changed(self._role)


class UdpPillButton(Gtk.Button):
    """Compact UDP toggle pill button."""

    def __init__(self, enabled=True, on_toggled=None):
        super().__init__()
        self._enabled = bool(enabled)
        self._on_toggled = on_toggled
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.get_style_context().add_class("udp-pill-btn")

        self._lbl = Gtk.Label()
        self.add(self._lbl)
        self.connect("clicked", self._on_clicked)
        self._apply_state()

    def _apply_state(self):
        ctx = self.get_style_context()
        ctx.remove_class("udp-pill-on")
        ctx.remove_class("udp-pill-off")
        if self._enabled:
            ctx.add_class("udp-pill-on")
            self._lbl.set_text("UDP ON")
            self.set_tooltip_text("UDP 已开启 / UDP enabled (click to disable)")
        else:
            ctx.add_class("udp-pill-off")
            self._lbl.set_text("UDP OFF")
            self.set_tooltip_text("UDP 已关闭 / UDP disabled (click to enable)")

    def _on_clicked(self, _btn):
        self._enabled = not self._enabled
        self._apply_state()
        if self._on_toggled:
            self._on_toggled(self._enabled)


class ImportRoleSelector(Gtk.Box):
    """Wine-red segmented control selecting default role for newly imported nodes."""

    def __init__(self, initial_role=CustomNodeRole.DIRECT, on_changed=None):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.get_style_context().add_class("role-seg-box")
        self.set_homogeneous(True)
        self.set_size_request(276, 26)
        self._role = CustomNodeRole(initial_role)
        self._on_changed = on_changed
        self._buttons = {}

        items = [
            (CustomNodeRole.DIRECT, "直连 Direct"),
            (CustomNodeRole.RELAY_ENTRY, "前置 Entry"),
            (CustomNodeRole.RELAY_EXIT, "落地 Exit"),
        ]
        for role, label_text in items:
            btn = Gtk.Button(label=label_text)
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.get_style_context().add_class("role-seg-btn")
            btn.connect("clicked", self._on_btn_click, role)
            self._buttons[role] = btn
            self.pack_start(btn, True, True, 0)

        self._sync_styles()

    @property
    def role(self):
        return self._role

    def _sync_styles(self):
        for role, btn in self._buttons.items():
            ctx = btn.get_style_context()
            if role == self._role:
                ctx.add_class("role-seg-active")
            else:
                ctx.remove_class("role-seg-active")

    def _on_btn_click(self, _btn, role):
        self._role = CustomNodeRole(role)
        self._sync_styles()
        if self._on_changed:
            self._on_changed(self._role)


class CustomNodeCard(Gtk.Frame):
    """Card representing one custom proxy node with enable/role/UDP/edit/delete."""

    def __init__(self, entry, on_changed=None, on_edit=None, on_delete=None):
        super().__init__()
        self.entry = entry
        self._on_changed = on_changed
        self._on_edit = on_edit
        self._on_delete = on_delete
        self.set_shadow_type(Gtk.ShadowType.NONE)
        self.get_style_context().add_class("custom-node-card")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        root.set_border_width(8)

        # Row 1: Flag badge + Clean Name (no duplicate emoji) + Enable switch
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        kind = NodeBadgeEngine.detect_kind(entry.name)
        self._badge = BadgeWidget(kind=kind, size=14)
        top.pack_start(self._badge, False, False, 0)

        clean_name = NodeBadgeEngine.clean_node_name(entry.name) or entry.name
        self._lbl_name = Gtk.Label(label=clean_name)
        self._lbl_name.get_style_context().add_class("custom-node-name")
        self._lbl_name.set_xalign(0.0)
        self._lbl_name.set_ellipsize(Pango.EllipsizeMode.END)
        self._lbl_name.set_max_width_chars(20)
        self._lbl_name.set_tooltip_text(entry.name)
        top.pack_start(self._lbl_name, True, True, 0)

        self._sw_enable = Gtk.Switch()
        self._sw_enable.set_active(bool(entry.enabled))
        self._sw_enable.set_valign(Gtk.Align.CENTER)
        self._sw_enable.get_style_context().add_class("green-switch")
        self._sw_enable.get_style_context().add_class("card-mini-switch")
        self._sw_enable.connect("notify::active", self._on_switch_changed)
        top.pack_end(self._sw_enable, False, False, 0)
        root.pack_start(top, False, False, 0)

        # Row 2: Protocol + server:port
        proto = (entry.type or "PROXY").upper()
        endpoint = f"{entry.server}:{entry.port}" if entry.server and entry.port else (entry.server or "-")
        lbl_sub = Gtk.Label(label=f"{proto}  ·  {endpoint}")
        lbl_sub.get_style_context().add_class("custom-node-sub")
        lbl_sub.set_xalign(0.0)
        lbl_sub.set_ellipsize(Pango.EllipsizeMode.END)
        lbl_sub.set_tooltip_text(f"{proto} {endpoint}")
        root.pack_start(lbl_sub, False, False, 0)

        divider = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        divider.get_style_context().add_class("custom-card-divider")
        root.pack_start(divider, False, False, 0)

        # Row 3: Role pill + UDP pill
        pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self._role_pill = RoleCyclePill(entry.role, on_changed=self._on_role_changed)
        pills.pack_start(self._role_pill, True, True, 0)

        self._udp_pill = UdpPillButton(entry.udp_enabled, on_toggled=self._on_udp_changed)
        pills.pack_end(self._udp_pill, False, False, 0)
        root.pack_start(pills, False, False, 0)

        # Row 4: Bottom Slate-Navy Edit + Wine-Red Delete (homogeneous side-by-side)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        actions.set_homogeneous(True)

        btn_edit = Gtk.Button(label="编辑 Edit")
        btn_edit.get_style_context().add_class("btn-primary")
        btn_edit.get_style_context().add_class("custom-card-action-btn")
        btn_edit.set_tooltip_text("编辑节点 YAML / Edit YAML")
        btn_edit.connect("clicked", lambda *_: self._on_edit and self._on_edit(self.entry))
        actions.pack_start(btn_edit, True, True, 0)

        btn_del = Gtk.Button(label="删除 Del")
        btn_del.get_style_context().add_class("btn-danger")
        btn_del.get_style_context().add_class("custom-card-action-btn")
        btn_del.set_tooltip_text("删除此节点 / Delete node")
        btn_del.connect("clicked", lambda *_: self._on_delete and self._on_delete(self.entry))
        actions.pack_start(btn_del, True, True, 0)

        root.pack_start(actions, False, False, 0)
        self.add(root)
        self._sync_disabled_style()

    def _sync_disabled_style(self):
        ctx = self.get_style_context()
        enabled = bool(self.entry.enabled)
        if enabled:
            ctx.remove_class("custom-node-card-disabled")
        else:
            ctx.add_class("custom-node-card-disabled")
        self._role_pill.set_sensitive(enabled)
        self._udp_pill.set_sensitive(enabled)
        self._role_pill._dot.queue_draw()

    def _on_switch_changed(self, sw, _param):
        self.entry.enabled = bool(sw.get_active())
        sync_flags_to_raw_yaml(self.entry)
        self._sync_disabled_style()
        if self._on_changed:
            self._on_changed()

    def _on_role_changed(self, role):
        self.entry.role = role
        sync_flags_to_raw_yaml(self.entry)
        if self._on_changed:
            self._on_changed()

    def _on_udp_changed(self, udp_enabled):
        self.entry.udp_enabled = bool(udp_enabled)
        sync_flags_to_raw_yaml(self.entry)
        if self._on_changed:
            self._on_changed()


class CustomNodesDialog(Gtk.Dialog):
    """Manage custom proxy nodes and 3-state Chain-Relay roles."""

    def __init__(self, parent, base_dir=BASE_DIR, on_saved=None):
        super().__init__(
            title="自定义与链式节点管理 / Custom & Chain Relay Nodes",
            transient_for=parent if isinstance(parent, Gtk.Window) else None,
            modal=True,
            destroy_with_parent=True,
        )
        attach_dialog_to_parent(self, parent, resizable=True, show_minimize=False, show_maximize=True)
        self.set_default_size(790, 545)
        self.set_size_request(700, 480)
        self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
        self.get_style_context().add_class("morandi-dialog")

        self._base_dir = base_dir
        self._on_saved = on_saved
        self._busy = False
        self.saved_ok = False
        self._last_cols = 3

        raw_nodes = read_override_part_text("nodes", base_dir)
        self._entries = parse_nodes_yaml_file(raw_nodes)

        content = self.get_content_area()
        content.set_border_width(0)
        content.set_spacing(0)

        # Full-bleed Header with bottom 1px divider
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hdr.get_style_context().add_class("custom-dlg-header")
        link_surf = render_svg_surface(SVG_LINK, "#22272D", 18)
        if link_surf is not None:
            img_link = Gtk.Image.new_from_surface(link_surf)
            img_link.set_valign(Gtk.Align.START)
            img_link.set_margin_top(2)
            hdr.pack_start(img_link, False, False, 0)

        hdr_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        lbl_t = Gtk.Label(label="自定义与链式节点")
        lbl_t.get_style_context().add_class("editor-header-title")
        lbl_t.set_xalign(0.0)
        hdr_text.pack_start(lbl_t, False, False, 0)

        lbl_sub = Gtk.Label(label="Custom Single Nodes & Chain Relay Manager")
        lbl_sub.get_style_context().add_class("editor-header-hint")
        lbl_sub.set_xalign(0.0)
        hdr_text.pack_start(lbl_sub, False, False, 0)
        hdr.pack_start(hdr_text, True, True, 0)
        content.pack_start(hdr, False, False, 0)

        # Padded Body
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.set_margin_start(16)
        body.set_margin_end(16)
        body.set_margin_top(6)
        body.set_margin_bottom(6)

        # Quick Import Card using Morandi overlay title on top border
        imp_overlay = Gtk.Overlay()
        imp_overlay.set_margin_top(2)
        imp_card_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        imp_card_frame.get_style_context().add_class("card-frame-box")
        imp_card_frame.set_margin_top(8)

        imp_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        imp_card.set_margin_start(12)
        imp_card.set_margin_end(12)
        imp_card.set_margin_top(12)
        imp_card.set_margin_bottom(10)

        lbl_sup = Gtk.Label(
            label="支持 / Support: SS / SSR / VLESS / VMess / Trojan / Hy2 / TUIC / AnyTLS / SOCKS5 / HTTP / WG / YAML"
        )
        lbl_sup.get_style_context().add_class("editor-header-hint")
        lbl_sup.set_xalign(0.0)
        imp_card.pack_start(lbl_sup, False, False, 0)

        self._import_editor = MorandiCodeEditor(
            initial_text="",
            placeholder_text=DEFAULT_PLACEHOLDER_4LINE,
            min_height=92,
            gutter_width=36,
        )
        imp_card.pack_start(self._import_editor, False, False, 0)

        # Action bar below editor
        imp_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        imp_bar.set_margin_top(2)
        lbl_role = Gtk.Label(label="导入角色 / Role:")
        lbl_role.get_style_context().add_class("field-label-zh")
        lbl_role.set_valign(Gtk.Align.CENTER)
        imp_bar.pack_start(lbl_role, False, False, 0)

        self._role_selector = ImportRoleSelector(CustomNodeRole.DIRECT)
        self._role_selector.set_valign(Gtk.Align.CENTER)
        imp_bar.pack_start(self._role_selector, False, False, 0)

        imp_bar.pack_start(Gtk.Box(), True, True, 0)

        self._btn_add = Gtk.Button(label="+ 解析添加 / Add")
        self._btn_add.get_style_context().add_class("btn-success")
        self._btn_add.get_style_context().add_class("btn-import-add")
        self._btn_add.set_size_request(142, 39)
        self._btn_add.set_valign(Gtk.Align.CENTER)
        self._btn_add.connect("clicked", self._on_import_add)
        imp_bar.pack_end(self._btn_add, False, False, 0)
        imp_card.pack_start(imp_bar, False, False, 0)

        imp_card_frame.pack_start(imp_card, True, True, 0)
        imp_overlay.add(imp_card_frame)

        lbl_imp_badge = Gtk.Label(label="快速导入 / Quick Import (URI / YAML)")
        lbl_imp_badge.get_style_context().add_class("card-header-badge")
        lbl_imp_badge.set_halign(Gtk.Align.START)
        lbl_imp_badge.set_valign(Gtk.Align.START)
        lbl_imp_badge.set_margin_start(14)
        lbl_imp_badge.set_margin_top(0)
        imp_overlay.add_overlay(lbl_imp_badge)
        body.pack_start(imp_overlay, False, False, 0)

        # Added Nodes header
        list_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl_nodes_hdr = Gtk.Label(label="已添加节点 / Added Nodes")
        lbl_nodes_hdr.get_style_context().add_class("field-label-zh")
        lbl_nodes_hdr.set_xalign(0.0)
        list_bar.pack_start(lbl_nodes_hdr, True, True, 0)

        self._lbl_stats = Gtk.Label()
        self._lbl_stats.get_style_context().add_class("custom-stats-lbl")
        self._lbl_stats.set_xalign(1.0)
        list_bar.pack_end(self._lbl_stats, False, False, 0)
        body.pack_start(list_bar, False, False, 0)

        # Cards FlowBox inside ScrolledWindow
        self._scrolled = Gtk.ScrolledWindow()
        self._scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._scrolled.set_hexpand(True)
        self._scrolled.set_vexpand(True)
        self._scrolled.set_min_content_height(150)
        self._scrolled.get_style_context().add_class("custom-cards-scroll")

        self._cards_stack = Gtk.Stack()
        self._flow = Gtk.FlowBox()
        self._flow.set_valign(Gtk.Align.START)
        self._flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self._flow.set_homogeneous(True)
        self._flow.set_row_spacing(8)
        self._flow.set_column_spacing(8)
        self._flow.set_min_children_per_line(3)
        self._flow.set_max_children_per_line(3)

        empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        empty_box.set_valign(Gtk.Align.CENTER)
        empty_box.set_halign(Gtk.Align.CENTER)
        lbl_e1 = Gtk.Label(label="暂无自定义节点")
        lbl_e1.get_style_context().add_class("custom-empty-zh")
        lbl_e2 = Gtk.Label(label="No custom nodes yet. Paste proxy URIs or YAML above and click Add.")
        lbl_e2.get_style_context().add_class("custom-empty-en")
        empty_box.pack_start(lbl_e1, False, False, 0)
        empty_box.pack_start(lbl_e2, False, False, 0)

        self._cards_stack.add_named(self._flow, "cards")
        self._cards_stack.add_named(empty_box, "empty")
        self._scrolled.add(self._cards_stack)
        self._scrolled.connect("size-allocate", self._on_scroll_resize)
        body.pack_start(self._scrolled, True, True, 0)
        content.pack_start(body, True, True, 0)

        # Full-bleed bottom footer with top 1px divider
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.get_style_context().add_class("custom-dlg-footer")
        self._lbl_status = Gtk.Label(label="")
        self._lbl_status.get_style_context().add_class("editor-status-msg")
        self._lbl_status.set_xalign(0.0)
        self._lbl_status.set_ellipsize(Pango.EllipsizeMode.END)
        footer.pack_start(self._lbl_status, True, True, 0)

        self._btn_apply = _make_bilingual_dialog_btn("保存并生效", "Save & Apply", "btn-success", min_w=166, icon_name="document-save-symbolic")
        self._btn_apply.connect("clicked", self._on_save_apply)
        footer.pack_start(self._btn_apply, False, False, 0)

        self._btn_cancel = _make_bilingual_dialog_btn("取消", "Cancel", "btn-danger", min_w=102, icon_name="window-close-symbolic")
        self._btn_cancel.connect("clicked", lambda *_: (None if self._busy else self.response(Gtk.ResponseType.CANCEL)))
        footer.pack_start(self._btn_cancel, False, False, 0)
        content.pack_start(footer, False, False, 0)

        self.connect("key-press-event", self._on_dialog_key_press)
        self.connect("delete-event", self._on_dialog_delete_event)
        self._rebuild_cards()
        content.show_all()

    def _on_dialog_key_press(self, _widget, event):
        if event.keyval == Gdk.KEY_Escape:
            if self._busy:
                return True
            self.response(Gtk.ResponseType.CANCEL)
            return True
        return False

    def _on_dialog_delete_event(self, _widget, _event):
        return bool(self._busy)

    def _on_scroll_resize(self, _widget, alloc):
        cols = 2
        if alloc.width >= 980:
            cols = 4
        elif alloc.width >= 680:
            cols = 3
        if cols != self._last_cols:
            self._last_cols = cols
            self._flow.set_min_children_per_line(cols)
            self._flow.set_max_children_per_line(cols)

    def _set_status(self, msg, is_error=False):
        ctx = self._lbl_status.get_style_context()
        ctx.remove_class("editor-status-error")
        ctx.remove_class("editor-status-ok")
        if msg:
            ctx.add_class("editor-status-error" if is_error else "editor-status-ok")
        self._lbl_status.set_text(msg or "")

    def _update_stats(self):
        total = len(self._entries)
        entries = sum(1 for e in self._entries if e.enabled and e.role == CustomNodeRole.RELAY_ENTRY)
        exits = sum(1 for e in self._entries if e.enabled and e.role == CustomNodeRole.RELAY_EXIT)
        self._lbl_stats.set_text(f"Total {total} · Entry {entries} · Exit {exits}")

    def _rebuild_cards(self):
        for child in self._flow.get_children():
            self._flow.remove(child)
        for entry in self._entries:
            card = CustomNodeCard(
                entry,
                on_changed=self._update_stats,
                on_edit=self._on_edit_entry,
                on_delete=self._on_delete_entry,
            )
            self._flow.add(card)
        self._flow.show_all()
        self._cards_stack.set_visible_child_name("cards" if self._entries else "empty")
        self._update_stats()

    def _on_import_add(self, _btn):
        if self._busy:
            return
        raw = self._import_editor.get_text()
        existing_names = [e.name for e in self._entries]
        ok, new_entries, err = parse_import_text(raw, default_role=self._role_selector.role, existing_names=existing_names)
        if not ok or not new_entries:
            self._set_status((err or "解析失败").replace("\n", " · "), is_error=True)
            return

        self._entries.extend(new_entries)
        self._import_editor.set_text("", clear_undo=False)
        self._rebuild_cards()
        self._set_status(f"已解析添加 {len(new_entries)} 个节点（记得点击「保存并生效」）", is_error=False)

    def _on_edit_entry(self, entry):
        if self._busy:
            return
        idx = self._entries.index(entry)
        other_names = {e.name.strip().lower() for i, e in enumerate(self._entries) if i != idx and e.name}

        def _reset_cb():
            return entry.raw_yaml

        def _save_cb(new_yaml, _dlg):
            ok, parsed_entry, err = validate_single_node_yaml(new_yaml)
            if not ok or parsed_entry is None:
                return (False, (err or "YAML 格式无效").replace("\n", " · "))
            if parsed_entry.name.strip().lower() in other_names:
                return (False, f"节点名称 '{parsed_entry.name}' 已存在 / Duplicate node name")
            parsed_entry.enabled = entry.enabled
            if entry.role == CustomNodeRole.RELAY_ENTRY and parsed_entry.role == CustomNodeRole.DIRECT:
                parsed_entry.role = CustomNodeRole.RELAY_ENTRY
            sync_flags_to_raw_yaml(parsed_entry)
            self._entries[idx] = parsed_entry
            return (True, "")

        clean_title_name = NodeBadgeEngine.clean_node_name(entry.name) or entry.name
        dlg = YamlEditorDialog(
            self,
            title=f"编辑节点 / Edit Node: {clean_title_name}",
            initial_text=entry.raw_yaml,
            save_callback=_save_cb,
            reset_callback=_reset_cb,
            mode="single_node",
            hint_text="",
            header_badge_source=entry.name,
        )
        res = dlg.run()
        dlg.destroy()
        if res == Gtk.ResponseType.OK:
            self._rebuild_cards()
            self._set_status(f"已更新节点 {self._entries[idx].name}（点击「保存并生效」写入）", is_error=False)

    def _on_delete_entry(self, entry):
        if self._busy:
            return
        self._entries = [e for e in self._entries if e is not entry]
        self._rebuild_cards()
        self._set_status(f"已移除 {entry.name}（点击「保存并生效」生效）", is_error=False)

    def _set_apply_btn_labels(self, zh, en):
        child = self._btn_apply.get_child()
        if isinstance(child, Gtk.Box):
            for c in child.get_children():
                if isinstance(c, Gtk.Box):
                    lbls = [w for w in c.get_children() if isinstance(w, Gtk.Label)]
                    if len(lbls) >= 2:
                        lbls[0].set_text(zh)
                        lbls[1].set_text(en)
                        return

    def _set_busy(self, busy):
        self._busy = busy
        for w in (self._btn_add, self._btn_apply, self._btn_cancel):
            w.set_sensitive(not busy)
        btn_close = getattr(self, "_titlebar_btn_close", None)
        if btn_close is not None:
            btn_close.set_sensitive(not busy)
        if busy:
            self._set_apply_btn_labels("保存中", "Saving")
        else:
            self._set_apply_btn_labels("保存并生效", "Save & Apply")

    def _on_save_apply(self, _btn):
        if self._busy:
            return
        serialized = serialize_nodes_yaml_file(self._entries) if self._entries else ""
        self._set_busy(True)
        self._set_status("⏳ 正在保存覆写配置并重载内核... / Saving and reloading core...", is_error=False)

        def _worker():
            ok, err, restarted = apply_override_part_and_reload("nodes", serialized, self._base_dir)
            GLib.idle_add(self._on_apply_done, ok, err, restarted)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_apply_done(self, ok, err, restarted):
        if not self.get_visible():
            return False
        self._set_busy(False)
        if ok:
            self.saved_ok = True
            if self._on_saved:
                try:
                    self._on_saved(restarted)
                except Exception:
                    pass
            self.response(Gtk.ResponseType.OK)
        else:
            msg = (err or "保存或重载失败 / Failed to apply custom nodes").replace("\n", " · ")
            self._set_status(msg, is_error=True)
            CenterMsgBox.show_error(self, err or "保存或热重载失败。\nFailed to save or reload custom nodes.")
        return False
