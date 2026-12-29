"""Morandi Light+ YAML/URI Code Editor, Flag Picker Popover, and YamlEditorDialog."""

from dekisugi_app.ui.gtk_compat import Gtk, Gdk, GLib, Pango, PangoCairo, HAS_GTKSOURCE, GtkSource
from dekisugi_app.ui.dialogs import (
    CenterMsgBox,
    _make_bilingual_dialog_btn,
    attach_dialog_to_parent,
    set_dekisugi_titlebar_text,
)
from dekisugi_app.ui.widgets import BadgeWidget, NodeBadgeEngine
from dekisugi_app.ui.flags import (
    FLAG_CATALOG,
    apply_flag_emoji_to_name_yaml,
    extract_name_from_single_node_yaml,
)
from dekisugi_app.ui.yaml_highlighter import (
    COL_ACTIVE_LINE_BAR,
    COL_ACTIVE_LINE_BG,
    COL_ACTIVE_LINE_NUM,
    COL_EDITOR_BG,
    COL_GUTTER_BG,
    COL_GUTTER_BORDER,
    COL_LINE_NUM,
    TOKEN_COLORS,
    TOKEN_TAG_NAMES,
    YamlTokenKind,
    tokenize_yaml_line,
)


def _hex_rgb(h):
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


DEFAULT_PLACEHOLDER_4LINE = (
    "粘贴分享链接 (vless://, ss://, hy2://...), 家宽 (ip:port:user:pass) 或 Clash YAML\n"
    "Paste URI links (vless://, ss://, hy2://...), ip:port:user:pass, or Clash YAML\n"
    "节点名含地区词 (如 US / JP / 香港) 将自动匹配国旗图标\n"
    "Region keywords in node name (e.g. US / JP / HK) auto-match flag badges"
)


class MorandiCodeEditor(Gtk.Box):
    """Morandi Light+ YAML & URI editor with synchronized Cairo line-number gutter."""

    def __init__(
        self,
        initial_text="",
        placeholder_text="",
        on_cursor_changed=None,
        on_text_changed=None,
        on_save_shortcut=None,
        min_height=280,
        gutter_width=46,
    ):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.get_style_context().add_class("code-editor-shell")
        self._on_cursor_changed = on_cursor_changed
        self._on_text_changed = on_text_changed
        self._on_save_shortcut = on_save_shortcut
        self._highlight_idle_id = None
        self._cursor_idle_id = None
        self._min_gutter_width = int(gutter_width or 46)
        self._gutter_width = self._min_gutter_width
        self._fallback_undo = []
        self._fallback_redo = []
        self._suppress_undo = False

        if HAS_GTKSOURCE and GtkSource is not None:
            self.buffer = GtkSource.Buffer()
            self.buffer.set_highlight_syntax(False)
            self.buffer.set_highlight_matching_brackets(False)
            self.buffer.set_max_undo_levels(200)
            self.text_view = GtkSource.View.new_with_buffer(self.buffer)
            self.text_view.set_show_line_numbers(False)
            self.text_view.set_highlight_current_line(False)
            self.text_view.set_tab_width(2)
            self.text_view.set_insert_spaces_instead_of_tabs(True)
            self.text_view.set_auto_indent(False)
        else:
            self.buffer = Gtk.TextBuffer()
            self.text_view = Gtk.TextView.new_with_buffer(self.buffer)

        self.text_view.get_style_context().add_class("code-editor-view")
        self.text_view.set_monospace(True)
        self.text_view.set_wrap_mode(Gtk.WrapMode.NONE)
        self.text_view.set_left_margin(10)
        self.text_view.set_right_margin(10)
        self.text_view.set_top_margin(6)
        self.text_view.set_bottom_margin(6)

        self._init_tags()

        self.gutter = Gtk.DrawingArea()
        self.gutter.set_size_request(self._gutter_width, -1)
        self.gutter.connect("draw", self._on_draw_gutter)
        self.pack_start(self.gutter, False, False, 0)

        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.scrolled.set_hexpand(True)
        self.scrolled.set_vexpand(True)
        if min_height and min_height > 0:
            self.scrolled.set_size_request(-1, min_height)
        self.scrolled.add(self.text_view)
        self.scrolled.get_vadjustment().connect("value-changed", lambda *_: self.gutter.queue_draw())
        self.scrolled.get_hadjustment().connect("value-changed", lambda *_: self.gutter.queue_draw())

        self.overlay = Gtk.Overlay()
        self.overlay.set_hexpand(True)
        self.overlay.set_vexpand(True)
        self.overlay.add(self.scrolled)

        self.lbl_placeholder = Gtk.Label(label=placeholder_text or "")
        self.lbl_placeholder.get_style_context().add_class("code-editor-placeholder")
        self.lbl_placeholder.set_halign(Gtk.Align.START)
        self.lbl_placeholder.set_valign(Gtk.Align.START)
        self.lbl_placeholder.set_xalign(0.0)
        self.lbl_placeholder.set_yalign(0.0)
        self.lbl_placeholder.set_line_wrap(True)
        self.lbl_placeholder.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.lbl_placeholder.set_selectable(False)
        self.lbl_placeholder.set_can_focus(False)
        self.lbl_placeholder.set_no_show_all(True)
        self.overlay.add_overlay(self.lbl_placeholder)
        try:
            self.overlay.set_overlay_pass_through(self.lbl_placeholder, True)
        except Exception:
            pass
        self._placeholder_enabled = bool(placeholder_text)

        self.pack_start(self.overlay, True, True, 0)

        self.text_view.connect("key-press-event", self._on_key_press)
        self.buffer.connect("changed", self._on_buffer_changed)
        self.buffer.connect("mark-set", self._on_mark_set)
        self.text_view.connect("size-allocate", lambda *_: self.gutter.queue_draw())

        self.set_text(initial_text or "", clear_undo=True)

    def _init_tags(self):
        self._syntax_tags = {}
        for kind, name in TOKEN_TAG_NAMES.items():
            tag = self.buffer.create_tag(name, foreground=TOKEN_COLORS[kind])
            if kind in (YamlTokenKind.Key, YamlTokenKind.OverrideKey):
                tag.set_property("weight", Pango.Weight.SEMIBOLD)
            elif kind == YamlTokenKind.Comment:
                tag.set_property("style", Pango.Style.ITALIC)
            self._syntax_tags[kind] = tag

    def get_text(self):
        start, end = self.buffer.get_bounds()
        return self.buffer.get_text(start, end, True)

    def set_text(self, text, clear_undo=False):
        txt = text if text is not None else ""
        self._suppress_undo = True
        try:
            if HAS_GTKSOURCE and clear_undo and hasattr(self.buffer, "begin_not_undoable_action"):
                self.buffer.begin_not_undoable_action()
                self.buffer.set_text(txt)
                self.buffer.end_not_undoable_action()
            else:
                self.buffer.set_text(txt)
                if not HAS_GTKSOURCE and clear_undo:
                    self._fallback_undo = [txt]
                    self._fallback_redo = []
        finally:
            self._suppress_undo = False

        it = self.buffer.get_start_iter()
        self.buffer.place_cursor(it)
        self._update_placeholder_visibility()
        self._apply_highlighting_now()
        self._update_active_line_and_cursor()

    def set_placeholder_text(self, text):
        self._placeholder_enabled = bool(text)
        self.lbl_placeholder.set_text(text or "")
        self._update_placeholder_visibility()

    def _update_placeholder_visibility(self):
        if self._placeholder_enabled and self.buffer.get_char_count() == 0:
            self.lbl_placeholder.show()
        else:
            self.lbl_placeholder.hide()

    def get_cursor_position(self):
        mark = self.buffer.get_insert()
        it = self.buffer.get_iter_at_mark(mark)
        return (it.get_line() + 1, it.get_line_offset() + 1, self.buffer.get_line_count())

    def undo(self):
        if HAS_GTKSOURCE and hasattr(self.buffer, "can_undo") and self.buffer.can_undo():
            self.buffer.undo()
            return True
        if not HAS_GTKSOURCE and len(self._fallback_undo) > 1:
            cur = self._fallback_undo.pop()
            self._fallback_redo.append(cur)
            prev = self._fallback_undo[-1]
            self.set_text(prev, clear_undo=False)
            return True
        return False

    def redo(self):
        if HAS_GTKSOURCE and hasattr(self.buffer, "can_redo") and self.buffer.can_redo():
            self.buffer.redo()
            return True
        if not HAS_GTKSOURCE and self._fallback_redo:
            nxt = self._fallback_redo.pop()
            self._fallback_undo.append(nxt)
            self.set_text(nxt, clear_undo=False)
            return True
        return False

    def _on_buffer_changed(self, _buf):
        if not HAS_GTKSOURCE and not self._suppress_undo:
            txt = self.get_text()
            if not self._fallback_undo or self._fallback_undo[-1] != txt:
                self._fallback_undo.append(txt)
                if len(self._fallback_undo) > 100:
                    self._fallback_undo.pop(0)
                self._fallback_redo.clear()

        self._update_placeholder_visibility()
        self._update_gutter_width()
        self._schedule_highlight()
        self._schedule_cursor_update()
        if self._on_text_changed:
            self._on_text_changed(self.get_text())

    def _on_mark_set(self, _buf, _loc, mark):
        if mark is self.buffer.get_insert():
            self._schedule_cursor_update()

    def _update_gutter_width(self):
        digits = max(2, len(str(max(1, self.buffer.get_line_count()))))
        desired = max(self._min_gutter_width, 18 + digits * 9 + 12)
        if desired != self._gutter_width:
            self._gutter_width = desired
            self.gutter.set_size_request(desired, -1)

    def _schedule_highlight(self):
        if self._highlight_idle_id is not None:
            return
        self._highlight_idle_id = GLib.idle_add(self._apply_highlighting_now)

    def _apply_highlighting_now(self):
        self._highlight_idle_id = None
        if self.text_view.get_mapped() is False and self.buffer.get_char_count() == 0:
            self.gutter.queue_draw()
            return False

        start_all, end_all = self.buffer.get_bounds()
        for tag in self._syntax_tags.values():
            self.buffer.remove_tag(tag, start_all, end_all)

        full_text = self.buffer.get_text(start_all, end_all, True)
        lines = full_text.split("\n")
        for line_idx, line_str in enumerate(lines):
            if not line_str:
                continue
            spans = tokenize_yaml_line(line_str)
            if not spans:
                continue
            line_len = len(line_str)
            for sp in spans:
                s_off = max(0, min(line_len, sp.start))
                e_off = max(s_off, min(line_len, sp.start + sp.length))
                if e_off <= s_off:
                    continue
                it_s = self.buffer.get_iter_at_line_offset(line_idx, s_off)
                it_e = self.buffer.get_iter_at_line_offset(line_idx, e_off)
                tag = self._syntax_tags.get(sp.kind)
                if tag is not None:
                    self.buffer.apply_tag(tag, it_s, it_e)

        self.gutter.queue_draw()
        return False

    def _schedule_cursor_update(self):
        if self._cursor_idle_id is not None:
            return
        self._cursor_idle_id = GLib.idle_add(self._update_active_line_and_cursor)

    def _update_active_line_and_cursor(self):
        self._cursor_idle_id = None
        mark = self.buffer.get_insert()
        it = self.buffer.get_iter_at_mark(mark)
        line_idx = it.get_line()
        self.gutter.queue_draw()
        if self._on_cursor_changed:
            self._on_cursor_changed(line_idx + 1, it.get_line_offset() + 1, self.buffer.get_line_count())
        return False

    def _on_draw_gutter(self, widget, cr):
        alloc = widget.get_allocation()
        w = max(1, alloc.width)
        h = max(1, alloc.height)

        cr.set_source_rgb(*_hex_rgb(COL_GUTTER_BG))
        cr.rectangle(0, 0, w, h)
        cr.fill()

        visible_rect = self.text_view.get_visible_rect()
        start_y = visible_rect.y
        end_y = start_y + visible_rect.height

        cur_it = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        active_line = cur_it.get_line()
        line_count = max(1, self.buffer.get_line_count())

        start_it, _ = self.text_view.get_line_at_y(start_y)
        line_idx = start_it.get_line()

        layout = PangoCairo.create_layout(cr)
        font_desc = Pango.FontDescription.from_string("monospace 10")
        layout.set_font_description(font_desc)

        while line_idx < line_count:
            it = self.buffer.get_iter_at_line(line_idx)
            y_buf, line_h = self.text_view.get_line_yrange(it)
            _, y_win = self.text_view.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, 0, y_buf)
            if y_buf > end_y:
                break

            is_active = (line_idx == active_line)
            if is_active:
                cr.set_source_rgb(*_hex_rgb(COL_ACTIVE_LINE_BG))
                cr.rectangle(0, y_win, w - 1, max(1, line_h))
                cr.fill()
                cr.set_source_rgb(*_hex_rgb(COL_ACTIVE_LINE_BAR))
                cr.rectangle(0, y_win, 3.0, max(1, line_h))
                cr.fill()

            layout.set_text(str(line_idx + 1), -1)
            _ink, logical = layout.get_pixel_extents()
            tw = logical.width
            th = logical.height
            cr.set_source_rgb(*_hex_rgb(COL_ACTIVE_LINE_NUM if is_active else COL_LINE_NUM))
            tx = max(5, w - tw - 9)
            ty = y_win + max(0, (line_h - th) / 2.0)
            cr.move_to(tx, ty)
            PangoCairo.show_layout(cr, layout)

            if y_buf + line_h > end_y:
                break
            line_idx += 1

        cr.set_source_rgb(*_hex_rgb(COL_GUTTER_BORDER))
        cr.set_line_width(1.0)
        cr.move_to(w - 0.5, 0)
        cr.line_to(w - 0.5, h)
        cr.stroke()
        return False

    def _on_key_press(self, _widget, event):
        state = event.state & Gtk.accelerator_get_default_mod_mask()
        keyval = event.keyval

        if state & Gdk.ModifierType.CONTROL_MASK:
            # Guard against accidental Ctrl+S overwrite (matches dekisugiwin L108 spec)
            if keyval in (Gdk.KEY_s, Gdk.KEY_S):
                return True
            if keyval in (Gdk.KEY_z, Gdk.KEY_Z):
                if state & Gdk.ModifierType.SHIFT_MASK:
                    return self.redo()
                return self.undo()
            if keyval in (Gdk.KEY_y, Gdk.KEY_Y):
                return self.redo()

        if keyval in (Gdk.KEY_Tab, Gdk.KEY_KP_Tab, Gdk.KEY_ISO_Left_Tab):
            is_dedent = (keyval == Gdk.KEY_ISO_Left_Tab) or bool(state & Gdk.ModifierType.SHIFT_MASK)
            self._handle_tab(dedent=is_dedent)
            return True

        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not state:
            return self._handle_auto_indent_return()

        return False

    def _handle_tab(self, dedent=False):
        buf = self.buffer
        has_sel, sel_start, sel_end = buf.get_selection_bounds()
        if not has_sel and not dedent:
            buf.insert_at_cursor("  ")
            return

        if not has_sel:
            cur = buf.get_iter_at_mark(buf.get_insert())
            start_line = cur.get_line()
            end_line = start_line
        else:
            start_line = sel_start.get_line()
            end_line = sel_end.get_line()
            if sel_end.starts_line() and end_line > start_line:
                end_line -= 1

        if HAS_GTKSOURCE and hasattr(buf, "begin_user_action"):
            buf.begin_user_action()
        try:
            for ln in range(start_line, end_line + 1):
                it = buf.get_iter_at_line(ln)
                if dedent:
                    it_end = it.copy()
                    line_end = it.copy()
                    if not line_end.ends_line():
                        line_end.forward_to_line_end()
                    text = buf.get_text(it, line_end, True)
                    remove_n = 0
                    if text.startswith("  "):
                        remove_n = 2
                    elif text.startswith((" ", "\t")):
                        remove_n = 1
                    if remove_n > 0:
                        it_end.forward_chars(remove_n)
                        buf.delete(it, it_end)
                else:
                    buf.insert(it, "  ")
        finally:
            if HAS_GTKSOURCE and hasattr(buf, "end_user_action"):
                buf.end_user_action()

    def _handle_auto_indent_return(self):
        buf = self.buffer
        has_sel, sel_start, sel_end = buf.get_selection_bounds()
        if has_sel:
            buf.delete(sel_start, sel_end)
        cur = buf.get_iter_at_mark(buf.get_insert())
        line_start = buf.get_iter_at_line(cur.get_line())
        before_cursor = buf.get_text(line_start, cur, True)

        indent = ""
        for ch in before_cursor:
            if ch in (" ", "\t"):
                indent += ch
            else:
                break

        trimmed = before_cursor.rstrip(" \t")
        if trimmed.endswith(":") and not trimmed.lstrip(" \t").startswith("#"):
            indent += "  "

        buf.insert_at_cursor("\n" + indent)
        self.text_view.scroll_mark_onscreen(buf.get_insert())
        return True


class FlagPickerPopover(Gtk.Popover):
    """6x5 offline Cairo circular flag & region picker popover."""

    def __init__(self, relative_to, on_pick):
        super().__init__(relative_to=relative_to)
        self._on_pick = on_pick
        self.get_style_context().add_class("flag-picker-popover")
        self.set_position(Gtk.PositionType.TOP)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        outer.set_border_width(8)

        title_lbl = Gtk.Label(label="选择国家/地区图标 · Pick Flag Badge")
        title_lbl.get_style_context().add_class("flag-picker-title")
        title_lbl.set_xalign(0.0)
        outer.pack_start(title_lbl, False, False, 0)

        grid = Gtk.Grid()
        grid.set_row_spacing(4)
        grid.set_column_spacing(4)
        grid.set_column_homogeneous(True)
        grid.set_row_homogeneous(True)

        self._footer_lbl = Gtk.Label(label="悬停查看代码 · Hover to preview")
        self._footer_lbl.get_style_context().add_class("flag-picker-footer")
        self._footer_lbl.set_xalign(0.0)

        for idx, (kind, code, emoji, zh, en) in enumerate(FLAG_CATALOG):
            btn = Gtk.Button()
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.get_style_context().add_class("flag-picker-cell")
            btn.set_size_request(36, 36)
            btn.set_tooltip_text(f"{code} · {zh} / {en}")

            badge = BadgeWidget(kind=kind, size=24)
            badge.set_halign(Gtk.Align.CENTER)
            badge.set_valign(Gtk.Align.CENTER)
            btn.add(badge)

            def _on_hover(_w, _ev, c=code, z=zh, e=en):
                self._footer_lbl.set_text(f"{c} · {z} / {e}")
                return False

            def _on_leave(_w, _ev):
                self._footer_lbl.set_text("点击应用国旗前缀 · Click to apply")
                return False

            def _on_click(_b, k=kind, c=code, em=emoji, z=zh, e=en):
                self.popdown()
                if self._on_pick:
                    self._on_pick(k, c, em, z, e)

            btn.connect("enter-notify-event", _on_hover)
            btn.connect("leave-notify-event", _on_leave)
            btn.connect("focus-in-event", _on_hover)
            btn.connect("clicked", _on_click)
            grid.attach(btn, idx % 6, idx // 6, 1, 1)

        outer.pack_start(grid, False, False, 0)
        outer.pack_start(self._footer_lbl, False, False, 0)
        outer.show_all()
        self.add(outer)


class YamlEditorDialog(Gtk.Dialog):
    """Morandi Light+ YAML editor dialog supporting block / rules / single_node modes."""

    def __init__(
        self,
        parent,
        title,
        initial_text="",
        save_callback=None,
        reset_callback=None,
        template_callback=None,
        mode="block",
        hint_text="",
        placeholder_text="",
        header_badge_source="",
    ):
        clean_win_title = NodeBadgeEngine.clean_node_name(title) if mode == "single_node" else title
        clean_win_title = clean_win_title or title
        super().__init__(
            title=clean_win_title,
            transient_for=parent if isinstance(parent, Gtk.Window) else None,
            modal=True,
            destroy_with_parent=True,
        )
        attach_dialog_to_parent(self, parent, resizable=True, show_minimize=False, show_maximize=True)
        self.set_default_size(680, 480)
        self.set_size_request(560, 380)
        self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
        self.get_style_context().add_class("morandi-dialog")

        self._mode = mode or "block"
        self._initial_text = initial_text or ""
        self._save_callback = save_callback
        self._reset_callback = reset_callback
        self._template_callback = template_callback
        self._toast_tid = None
        self._busy = False
        self._header_prefix = ""
        self.saved_ok = False
        self.result_text = None
        self._btn_reset = None
        self._btn_tpl = None
        self._btn_clear = None
        self._btn_flag = None

        content = self.get_content_area()
        content.set_border_width(0)
        content.set_spacing(0)

        # Full-bleed Header (border-bottom: 1px solid #D8D4C8)
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header_box.get_style_context().add_class("custom-dlg-header")
        if not hint_text:
            header_box.set_margin_top(0)
            header_box.set_margin_bottom(0)

        init_badge_src = header_badge_source or extract_name_from_single_node_yaml(self._initial_text) or title
        init_kind = NodeBadgeEngine.detect_kind(init_badge_src) if self._mode == "single_node" else "default"
        self._header_badge = BadgeWidget(kind=init_kind, size=18)

        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        if self._mode == "single_node":
            inline_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            inline_row.set_valign(Gtk.Align.CENTER)
            if ": " in (title or ""):
                prefix, _rest = title.split(": ", 1)
                self._header_prefix = prefix.strip() + ":"
                lbl_pre = Gtk.Label(label=self._header_prefix)
                lbl_pre.get_style_context().add_class("editor-header-prefix")
                lbl_pre.set_xalign(0.0)
                inline_row.pack_start(lbl_pre, False, False, 0)
            inline_row.pack_start(self._header_badge, False, False, 0)
            display_hdr = NodeBadgeEngine.clean_node_name(init_badge_src) or title
            self._lbl_title = Gtk.Label(label=display_hdr)
            self._lbl_title.get_style_context().add_class("editor-header-title")
            self._lbl_title.set_xalign(0.0)
            self._lbl_title.set_ellipsize(Pango.EllipsizeMode.END)
            inline_row.pack_start(self._lbl_title, True, True, 0)
            title_col.pack_start(inline_row, False, False, 0)
        else:
            self._lbl_title = Gtk.Label(label=title)
            self._lbl_title.get_style_context().add_class("editor-header-title")
            self._lbl_title.set_xalign(0.0)
            self._lbl_title.set_ellipsize(Pango.EllipsizeMode.END)
            title_col.pack_start(self._lbl_title, False, False, 0)

        if hint_text:
            lbl_hint = Gtk.Label(label=hint_text)
            lbl_hint.get_style_context().add_class("editor-header-hint")
            lbl_hint.set_xalign(0.0)
            lbl_hint.set_line_wrap(True)
            title_col.pack_start(lbl_hint, False, False, 0)

        header_box.pack_start(title_col, True, True, 0)
        content.pack_start(header_box, False, False, 0)

        # Padded Code Editor Body
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        body.set_margin_start(16)
        body.set_margin_end(16)
        body.set_margin_top(10)
        body.set_margin_bottom(10)

        self._lbl_pos = Gtk.Label(label="Ln 1, Col 1")
        self._lbl_pos.get_style_context().add_class("editor-status-pos")
        self._lbl_pos.set_valign(Gtk.Align.CENTER)
        self._lbl_pos.set_halign(Gtk.Align.END)

        self._lbl_status = Gtk.Label(label="")
        self._lbl_status.get_style_context().add_class("editor-status-msg")
        self._lbl_status.set_xalign(0.0)
        self._lbl_status.set_ellipsize(Pango.EllipsizeMode.END)
        self._lbl_status.set_no_show_all(True)

        self.editor = MorandiCodeEditor(
            initial_text=self._initial_text,
            placeholder_text=placeholder_text,
            on_cursor_changed=self._on_cursor_changed,
            on_text_changed=self._on_editor_text_changed,
            on_save_shortcut=self._on_save_clicked,
            min_height=310,
            gutter_width=40,
        )
        body.pack_start(self.editor, True, True, 0)
        content.pack_start(body, True, True, 0)

        # Full-bleed Bottom Footer: ALL buttons on LEFT (104x38), Ln X, Col Y on RIGHT (NO Cancel button)
        action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        action_row.get_style_context().add_class("custom-dlg-footer")

        self._btn_save = _make_bilingual_dialog_btn("保存", "Save", "btn-success", min_w=104, icon_name="document-save-symbolic")
        self._btn_save.connect("clicked", lambda *_: self._on_save_clicked())
        action_row.pack_start(self._btn_save, False, False, 0)

        if self._mode == "rules":
            if self._template_callback:
                self._btn_tpl = _make_bilingual_dialog_btn("模板", "Template", "btn-primary", min_w=104, icon_name="document-new-symbolic")
                self._btn_tpl.connect("clicked", self._on_template_clicked)
                action_row.pack_start(self._btn_tpl, False, False, 0)
            self._btn_clear = _make_bilingual_dialog_btn("清空", "Clear", "btn-danger", min_w=104, icon_name="edit-clear-symbolic")
            self._btn_clear.connect("clicked", self._on_clear_clicked)
            action_row.pack_start(self._btn_clear, False, False, 0)
        elif self._mode == "single_node":
            if self._reset_callback is not None:
                self._btn_reset = _make_bilingual_dialog_btn("重置", "Reset", "btn-danger", min_w=104, icon_name="edit-undo-symbolic")
                self._btn_reset.connect("clicked", self._on_reset_clicked)
                action_row.pack_start(self._btn_reset, False, False, 0)
            self._btn_flag = Gtk.Button()
            self._btn_flag.get_style_context().add_class("msgbox-btn")
            self._btn_flag.get_style_context().add_class("btn-primary")
            self._btn_flag.set_size_request(104, 39)
            fhbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            fhbox.set_halign(Gtk.Align.CENTER)
            fhbox.set_valign(Gtk.Align.CENTER)
            fhbox.pack_start(BadgeWidget(kind="unitedstates", size=16), False, False, 0)
            fvbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            fvbox.set_valign(Gtk.Align.CENTER)
            flz = Gtk.Label(label="旗帜")
            flz.get_style_context().add_class("btn-lbl-zh")
            flz.set_xalign(0.0)
            fle = Gtk.Label(label="Flag")
            fle.get_style_context().add_class("btn-lbl-en")
            fle.set_xalign(0.0)
            fvbox.pack_start(flz, False, False, 0)
            fvbox.pack_start(fle, False, False, 0)
            fhbox.pack_start(fvbox, False, False, 0)
            self._btn_flag.add(fhbox)
            self._flag_popover = FlagPickerPopover(self._btn_flag, self._on_flag_picked)
            self._btn_flag.connect("clicked", lambda *_: (None if self._busy else self._flag_popover.popup()))
            action_row.pack_start(self._btn_flag, False, False, 0)
        else:
            if self._reset_callback is not None:
                self._btn_reset = _make_bilingual_dialog_btn("重置", "Reset", "btn-danger", min_w=104, icon_name="edit-undo-symbolic")
                self._btn_reset.connect("clicked", self._on_reset_clicked)
                action_row.pack_start(self._btn_reset, False, False, 0)

        action_row.pack_start(Gtk.Box(), True, True, 0)
        action_row.pack_start(self._lbl_status, False, False, 0)

        ln, col, _total_lines = self.editor.get_cursor_position()
        self._lbl_pos.set_text(f"Ln {ln}, Col {col}")
        action_row.pack_end(self._lbl_pos, False, False, 0)

        content.pack_start(action_row, False, False, 0)
        self.connect("key-press-event", self._on_dialog_key_press)
        self.connect("delete-event", self._on_dialog_delete_event)
        self.connect("destroy", self._on_destroy)
        content.show_all()

    def _on_dialog_key_press(self, _widget, event):
        if event.keyval == Gdk.KEY_Escape:
            if self._busy:
                return True
            self.response(Gtk.ResponseType.CANCEL)
            return True
        return False

    def _on_dialog_delete_event(self, _widget, _event):
        if self._busy:
            return True
        return False

    def _set_save_btn_labels(self, zh, en):
        child = self._btn_save.get_child()
        if isinstance(child, Gtk.Box):
            for c in child.get_children():
                if isinstance(c, Gtk.Box):
                    lbls = [x for x in c.get_children() if isinstance(x, Gtk.Label)]
                    if len(lbls) >= 2:
                        lbls[0].set_text(zh)
                        lbls[1].set_text(en)
                        break

    def set_busy(self, busy):
        self._busy = bool(busy)
        self.editor.text_view.set_editable(not self._busy)
        for btn in (self._btn_save, self._btn_reset, self._btn_tpl, self._btn_clear, self._btn_flag):
            if btn is not None:
                btn.set_sensitive(not self._busy)
        close_btn = getattr(self, "_titlebar_btn_close", None)
        if close_btn is not None:
            close_btn.set_sensitive(not self._busy)
        if self._busy:
            self._set_save_btn_labels("校验中", "Validating")
        else:
            self._set_save_btn_labels("保存", "Save")

    def show_toast(self, msg, is_error=False):
        self.set_status(msg, is_error=is_error)

    def set_status(self, msg, is_error=False):
        if self._toast_tid is not None:
            try:
                GLib.source_remove(self._toast_tid)
            except Exception:
                pass
            self._toast_tid = None
        if is_error and msg:
            self.set_busy(False)
            CenterMsgBox.show_error(self, msg, title="校验失败 / Validation Failed")
            self.editor.text_view.grab_focus()
            return
        ctx = self._lbl_status.get_style_context()
        ctx.remove_class("editor-status-error")
        ctx.remove_class("editor-status-ok")
        if msg:
            ctx.add_class("editor-status-ok")
            self._lbl_status.set_text(msg)
            self._lbl_status.show()
            self._toast_tid = GLib.timeout_add(3000, lambda: (self._lbl_status.hide() or False))
        else:
            self._lbl_status.set_text("")
            self._lbl_status.hide()

    def _on_destroy(self, *_args):
        if self._toast_tid is not None:
            try:
                GLib.source_remove(self._toast_tid)
            except Exception:
                pass
            self._toast_tid = None

    def _on_cursor_changed(self, line, col, _total_lines):
        self._lbl_pos.set_text(f"Ln {line}, Col {col}")

    def _sync_single_node_title(self, raw_name):
        clean_nm = NodeBadgeEngine.clean_node_name(raw_name) or raw_name
        self._lbl_title.set_text(clean_nm)
        win_title = f"{self._header_prefix} {clean_nm}" if self._header_prefix else clean_nm
        self.set_title(win_title)
        set_dekisugi_titlebar_text(self, win_title)

    def _on_editor_text_changed(self, txt):
        if self._mode == "single_node":
            name = extract_name_from_single_node_yaml(txt)
            if name:
                self._header_badge.set_kind(NodeBadgeEngine.detect_kind(name))
                self._sync_single_node_title(name)

    def _on_flag_picked(self, kind, _code, emoji, _zh, _en):
        cur_txt = self.editor.get_text()
        updated_yaml, updated_name = apply_flag_emoji_to_name_yaml(cur_txt, emoji)
        self.editor.set_text(updated_yaml, clear_undo=False)
        if updated_name:
            self._header_badge.set_kind(kind)
            self._sync_single_node_title(updated_name)
        self.editor.text_view.grab_focus()

    def _confirm_replace_if_modified(self, target_text, is_reset):
        cur = (self.editor.get_text() or "").strip()
        tgt = (target_text or "").strip()
        if not cur or cur == tgt:
            return True
        if is_reset:
            msg = "当前编辑器已有修改，是否重置为初始内容？\nReset current editor content to its initial state?"
            title = "重置确认 / Confirm Reset"
        else:
            msg = "当前编辑器已有内容，是否用示例模板替换？\nReplace current editor content with template?"
            title = "插入模板 / Insert Template"
        return CenterMsgBox.show(self, msg, title=title, buttons="yesno", icon="question") == "yes"

    def _on_template_clicked(self, _btn):
        if self._busy or not self._template_callback:
            return
        tpl = self._template_callback() or ""
        if not self._confirm_replace_if_modified(tpl, is_reset=False):
            return
        self.editor.set_text(tpl, clear_undo=False)
        self.editor.text_view.grab_focus()

    def _on_clear_clicked(self, _btn):
        if self._busy:
            return
        self.editor.set_text("", clear_undo=False)
        self.editor.text_view.grab_focus()

    def _on_reset_clicked(self, _btn):
        if self._busy or not self._reset_callback:
            return
        val = self._reset_callback()
        if val is None:
            return
        if not self._confirm_replace_if_modified(val, is_reset=True):
            return
        self.editor.set_text(val, clear_undo=False)
        self.editor.text_view.grab_focus()

    def _on_save_clicked(self):
        if self._busy:
            return
        txt = self.editor.get_text()
        if not self._save_callback:
            self.saved_ok = True
            self.result_text = txt
            self.response(Gtk.ResponseType.OK)
            return

        res = self._save_callback(txt, self)
        if isinstance(res, tuple):
            ok = bool(res[0])
            err = str(res[1]) if len(res) > 1 and res[1] else ""
            if ok:
                self.saved_ok = True
                self.result_text = txt
                self.response(Gtk.ResponseType.OK)
            else:
                self.set_status(err or "校验失败 / Validation failed", is_error=True)
        elif res is False:
            return
        elif res is True:
            self.saved_ok = True
            self.result_text = txt
            self.response(Gtk.ResponseType.OK)
