"""Dekisugi module: ui/dialogs.py."""

import math
import os
import shutil
import subprocess

from dekisugi_app.common.constants import BASE_DIR, _T, _clean_subprocess_env, is_game_mode_active, log_app_error
from dekisugi_app.common.system_linux import build_password_required_message
from dekisugi_app.common.theme import (
    SVG_WIN_CLOSE,
    SVG_WIN_MAXIMIZE,
    SVG_WIN_MINIMIZE,
    SVG_WIN_RESTORE,
    _hex_to_rgb,
)
from dekisugi_app.ui.gtk_compat import (
    GLib,
    Gdk,
    GdkPixbuf,
    Gtk,
    GtkSource,
    HAS_GTKSOURCE,
    Pango,
    cairo,
)
from dekisugi_app.ui.widgets import _get_ui_scale_factor, make_boxed_btn_image, render_svg_surface

class CodeEditorDialog(Gtk.Dialog):
    def __init__(self, parent, title, initial_text, restore_callback, save_callback):
        vis_parent = parent if (parent and parent.get_visible()) else None
        super().__init__(title=title, transient_for=vis_parent, flags=0)
        if vis_parent:
            self.set_destroy_with_parent(True)
            self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
        else:
            self.set_position(Gtk.WindowPosition.CENTER)
        self.set_modal(True)
        
        self.hb = build_dekisugi_titlebar(self, title, show_minimize=False, show_maximize=True, show_close=True)
        
        self.set_default_size(600, 500)
        self.set_border_width(4)
        self.get_style_context().add_class("editor-window")
        
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", False)
        self.restore_callback = restore_callback
        self.save_callback = save_callback

        content_area = self.get_content_area()
        content_area.set_spacing(0)

        overlay = Gtk.Overlay()
        content_area.pack_start(overlay, True, True, 0)

        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

        if HAS_GTKSOURCE:
            self.buffer = GtkSource.Buffer()
            manager = GtkSource.LanguageManager.get_default()
            language = manager.get_language("yaml")
            if language:
                self.buffer.set_language(language)

            style_manager = GtkSource.StyleSchemeManager.get_default()
            scheme = style_manager.get_scheme("classic")
            if scheme:
                self.buffer.set_style_scheme(scheme)

            self.textview = GtkSource.View.new_with_buffer(self.buffer)
            self.textview.set_show_line_numbers(True)
            self.textview.set_auto_indent(True)
            self.textview.set_highlight_current_line(True)
            self.textview.set_insert_spaces_instead_of_tabs(True)
            self.textview.set_tab_width(2)
        else:
            self.buffer = Gtk.TextBuffer()
            self.textview = Gtk.TextView.new_with_buffer(self.buffer)

        self.textview.set_wrap_mode(Gtk.WrapMode.NONE)
        font_desc = Pango.FontDescription.from_string("Monospace 11")
        self.textview.modify_font(font_desc)
        self.textview.get_style_context().add_class("editor-textview")

        self.buffer.set_text(initial_text)

        scrolled.add(self.textview)
        main_box.pack_start(scrolled, True, True, 0)

        btn_box = Gtk.Box(spacing=2)
        btn_box.set_halign(Gtk.Align.CENTER)

        sg = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)

        btn_save = Gtk.Button()
        btn_save.get_style_context().add_class("btn-primary")
        btn_save.set_size_request(104, 39)
        btn_save.connect("clicked", self._on_save)
        sg.add_widget(btn_save)

        box_save = Gtk.Box(spacing=3)
        box_save.set_halign(Gtk.Align.CENTER)
        box_save.pack_start(make_boxed_btn_image("document-save-symbolic", 18), False, False, 0)
        lbl_save = Gtk.Label(label=_T("保存", is_placeholder=True))
        lbl_save.set_margin_top(0)
        lbl_save.set_margin_bottom(0)
        box_save.pack_start(lbl_save, False, False, 0)
        btn_save.add(box_save)

        btn_restore = Gtk.Button()
        btn_restore.get_style_context().add_class("btn-danger")
        btn_restore.set_size_request(104, 39)
        btn_restore.connect("clicked", self._on_restore)
        sg.add_widget(btn_restore)

        box_restore = Gtk.Box(spacing=3)
        box_restore.set_halign(Gtk.Align.CENTER)
        box_restore.pack_start(make_boxed_btn_image("edit-undo-symbolic", 18), False, False, 0)
        lbl_restore = Gtk.Label(label=_T("还原", is_placeholder=True))
        lbl_restore.set_margin_top(0)
        lbl_restore.set_margin_bottom(0)
        box_restore.pack_start(lbl_restore, False, False, 0)
        btn_restore.add(box_restore)

        btn_box.pack_start(btn_save, False, False, 0)
        btn_box.pack_start(btn_restore, False, False, 0)

        main_box.pack_start(btn_box, False, False, 0)
        overlay.add(main_box)

        # 浮动气泡通知 (Toast)
        self.toast_revealer = Gtk.Revealer()
        self.toast_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        self.toast_revealer.set_halign(Gtk.Align.CENTER)
        self.toast_revealer.set_valign(Gtk.Align.END)
        self.toast_revealer.set_margin_bottom(48)

        toast_box = Gtk.Box()
        toast_box.get_style_context().add_class("toast-box")
        self.toast_label = Gtk.Label()
        self.toast_label.get_style_context().add_class("toast-label")
        toast_box.pack_start(self.toast_label, True, True, 0)
        self.toast_revealer.add(toast_box)
        self.toast_revealer.set_reveal_child(False)

        overlay.add_overlay(self.toast_revealer)
        self.show_all()

    def show_toast(self, msg):
        self.toast_label.set_text(msg)
        self.toast_revealer.set_reveal_child(True)
        GLib.timeout_add(2200, lambda: self.toast_revealer.set_reveal_child(False))

    def _on_restore(self, btn):
        text = self.restore_callback()
        if text is not None:
            self.buffer.set_text(text)
            self.show_toast("🔄 Default configuration restored")

    def _on_save(self, btn):
        text = self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), True)
        try:
            self.save_callback(text, dialog=self)
        except TypeError:
            self.save_callback(text)
            self.show_toast("✅ Configuration saved successfully")


def set_dekisugi_titlebar_text(window, text):
    lbl = getattr(window, "_titlebar_label", None)
    if lbl is not None:
        lbl.set_text(text or "")


def reset_titlebar_button_states(window):
    """Clear stuck GTK3 PRELIGHT/ACTIVE state and restore default close icon after hide/map."""
    if window is None:
        return False
    stuck_flags = Gtk.StateFlags.PRELIGHT | Gtk.StateFlags.ACTIVE | Gtk.StateFlags.FOCUSED
    for attr in ("_titlebar_btn_close", "_titlebar_btn_min", "_titlebar_btn_max"):
        btn = getattr(window, attr, None)
        if btn is None:
            continue
        try:
            if btn.get_sensitive():
                btn.set_sensitive(False)
                btn.set_sensitive(True)
            btn.unset_state_flags(stuck_flags)
            img_close = getattr(btn, "_img_close", None)
            surf_norm = getattr(btn, "_surf_close_norm", None)
            if img_close is not None and surf_norm is not None:
                img_close.set_from_surface(surf_norm)
            btn.queue_draw()
        except Exception:
            pass
    return False


def build_dekisugi_titlebar(window, title, show_minimize=False, show_maximize=False, show_close=True, on_close=None):
    """Build custom HeaderBar with edge-flush SVG window control buttons."""
    hb = Gtk.HeaderBar()
    hb.set_show_close_button(False)
    hb.set_has_subtitle(False)
    hb.set_property("spacing", 0)
    hb.set_custom_title(Gtk.Box())
    hb.get_style_context().add_class("titlebar")
    hb.get_style_context().add_class("dekisugi-titlebar")

    sf = _get_ui_scale_factor(window)
    title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    title_box.set_valign(Gtk.Align.CENTER)
    icon_path = os.path.join(BASE_DIR, "dekisugi.png")
    if os.path.exists(icon_path):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(icon_path, 16 * sf, 16 * sf, True)
            surf_ico = Gdk.cairo_surface_create_from_pixbuf(pb, sf, None)
            img_ico = Gtk.Image.new_from_surface(surf_ico)
            img_ico.set_valign(Gtk.Align.CENTER)
            title_box.pack_start(img_ico, False, False, 0)
        except Exception:
            pass
    lbl_title = Gtk.Label(label=title or "")
    lbl_title.get_style_context().add_class("dekisugi-titlebar-label")
    lbl_title.set_xalign(0.0)
    lbl_title.set_valign(Gtk.Align.CENTER)
    lbl_title.set_ellipsize(Pango.EllipsizeMode.END)
    title_box.pack_start(lbl_title, False, False, 0)
    hb.pack_start(title_box)
    window._titlebar_label = lbl_title

    if show_close:
        hb.get_style_context().add_class("has-close-btn")
        btn_close = Gtk.Button()
        btn_close.set_can_focus(False)
        btn_close.get_style_context().add_class("win-ctrl-btn")
        btn_close.get_style_context().add_class("win-ctrl-close")
        img_close = Gtk.Image()
        surf_close_norm = render_svg_surface(SVG_WIN_CLOSE, "#3A4149", 12, scale_factor=sf)
        surf_close_hov = render_svg_surface(SVG_WIN_CLOSE, "#FFFFFF", 12, scale_factor=sf)
        if surf_close_norm:
            img_close.set_from_surface(surf_close_norm)
        btn_close.add(img_close)
        btn_close._img_close = img_close
        btn_close._surf_close_norm = surf_close_norm
        btn_close._surf_close_hov = surf_close_hov
        btn_close.connect(
            "enter-notify-event",
            lambda *_: (surf_close_hov and img_close.set_from_surface(surf_close_hov)) or False,
        )
        btn_close.connect(
            "leave-notify-event",
            lambda *_: (surf_close_norm and img_close.set_from_surface(surf_close_norm)) or False,
        )

        def _handle_close(_btn):
            reset_titlebar_button_states(window)
            if on_close is not None:
                on_close()
            elif isinstance(window, Gtk.Dialog):
                window.response(Gtk.ResponseType.CANCEL)
            else:
                window.close()

        btn_close.connect("clicked", _handle_close)
        hb.pack_end(btn_close)
        window._titlebar_btn_close = btn_close

    if show_maximize:
        btn_max = Gtk.Button()
        btn_max.set_can_focus(False)
        btn_max.get_style_context().add_class("win-ctrl-btn")
        img_max = Gtk.Image()
        surf_max = render_svg_surface(SVG_WIN_MAXIMIZE, "#3A4149", 12, scale_factor=sf)
        surf_rest = render_svg_surface(SVG_WIN_RESTORE, "#3A4149", 12, scale_factor=sf)
        if surf_max:
            img_max.set_from_surface(surf_max)
        btn_max.add(img_max)

        def _sync_max_icon(_w, event):
            try:
                is_max = bool(event.new_window_state & Gdk.WindowState.MAXIMIZED)
                surf = surf_rest if is_max else surf_max
                if surf is not None:
                    img_max.set_from_surface(surf)
            except Exception:
                pass
            return False

        def _toggle_max(_btn):
            if window.is_maximized():
                window.unmaximize()
            else:
                window.maximize()

        btn_max.connect("clicked", _toggle_max)
        window.connect("window-state-event", _sync_max_icon)
        hb.pack_end(btn_max)
        window._titlebar_btn_max = btn_max

    if show_minimize:
        btn_min = Gtk.Button()
        btn_min.set_can_focus(False)
        btn_min.get_style_context().add_class("win-ctrl-btn")
        surf_min = render_svg_surface(SVG_WIN_MINIMIZE, "#3A4149", 12, scale_factor=sf)
        if surf_min:
            btn_min.add(Gtk.Image.new_from_surface(surf_min))
        btn_min.connect("clicked", lambda _btn: window.iconify())
        hb.pack_end(btn_min)
        window._titlebar_btn_min = btn_min

    hb.show_all()
    window.set_titlebar(hb)
    return hb


def attach_dialog_to_parent(dialog, parent, resizable=False, show_minimize=False, show_maximize=None, show_close=True):
    """Attach dialog transiently when parent is visible so dialogs follow main window."""
    vis_parent = None
    if parent is not None:
        try:
            if isinstance(parent, Gtk.Window) and parent.get_visible():
                vis_parent = parent
        except Exception:
            vis_parent = None
    if vis_parent is not None:
        dialog.set_transient_for(vis_parent)
        dialog.set_destroy_with_parent(True)
        dialog.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
    else:
        dialog.set_position(Gtk.WindowPosition.CENTER)
    dialog.set_modal(True)
    dialog.set_resizable(bool(resizable))
    if show_maximize is None:
        show_maximize = bool(resizable)
    try:
        build_dekisugi_titlebar(
            dialog,
            dialog.get_title() or "",
            show_minimize=show_minimize,
            show_maximize=show_maximize,
            show_close=show_close,
        )
    except Exception:
        pass
    return vis_parent


def draw_vector_badge(cr, icon_type, size=44):
    """Draw 44x44 circular vector badge using Cairo."""
    styles = {
        "warning": ("#FBF2E9", "#ECD8C5", "#B87B3B"),
        "power": ("#FBF2E9", "#ECD8C5", "#B87B3B"),
        "error": ("#F8EBEB", "#E5D0D0", "#A33D4F"),
        "question": ("#EEF2F6", "#D5DFE8", "#465463"),
        "info": ("#EBF3EE", "#D2E4D8", "#348A5D"),
        "update": ("#F5ECEE", "#E4CFD4", "#923D4D"),
    }
    bg_hex, border_hex, fg_hex = styles.get(icon_type or "info", styles["info"])
    scale = size / 44.0
    cr.save()
    cr.scale(scale, scale)

    # Outer 40x40 circle centered at (22, 22)
    cr.arc(22.0, 22.0, 20.0, 0, 2.0 * math.pi)
    cr.set_source_rgb(*_hex_to_rgb(bg_hex))
    cr.fill_preserve()
    cr.set_source_rgb(*_hex_to_rgb(border_hex))
    cr.set_line_width(1.2)
    cr.stroke()

    cr.set_source_rgb(*_hex_to_rgb(fg_hex))
    cx = 22.0
    if icon_type == "warning":
        cr.set_line_width(2.0)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(cx, 11.5)
        cr.line_to(cx - 10.5, 30.0)
        cr.line_to(cx + 10.5, 30.0)
        cr.close_path()
        cr.stroke()
        cr.move_to(cx, 17.5)
        cr.line_to(cx, 23.0)
        cr.stroke()
        cr.arc(cx, 27.15, 1.15, 0, 2.0 * math.pi)
        cr.fill()
    elif icon_type == "error":
        cr.set_line_width(2.2)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(16.0, 16.0)
        cr.line_to(28.0, 28.0)
        cr.move_to(28.0, 16.0)
        cr.line_to(16.0, 28.0)
        cr.stroke()
    elif icon_type == "question":
        cr.set_line_width(2.0)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.save()
        cr.translate(cx, 17.0)
        cr.scale(5.5, 5.0)
        cr.arc(0.0, 0.0, 1.0, math.pi, 2.0 * math.pi)
        cr.restore()
        cr.line_to(22.0, 20.5)
        cr.line_to(22.0, 23.0)
        cr.stroke()
        cr.arc(cx, 27.35, 1.15, 0, 2.0 * math.pi)
        cr.fill()
    elif icon_type == "power":
        cr.set_line_width(2.2)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.arc(cx, 22.5, 7.2, -52.0 * math.pi / 180.0, 232.0 * math.pi / 180.0)
        cr.stroke()
        cr.move_to(cx, 12.5)
        cr.line_to(cx, 20.0)
        cr.stroke()
    elif icon_type == "update":
        cr.set_line_width(1.2)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.move_to(23.5, 11.5)
        cr.line_to(15.5, 23.0)
        cr.line_to(21.5, 23.0)
        cr.line_to(20.0, 32.5)
        cr.line_to(28.5, 20.5)
        cr.line_to(22.5, 20.5)
        cr.close_path()
        cr.fill_preserve()
        cr.stroke()
    else:  # info / success checkmark
        cr.set_line_width(2.2)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.move_to(15.0, 22.5)
        cr.line_to(19.5, 27.0)
        cr.line_to(29.0, 16.5)
        cr.stroke()
    cr.restore()


def _make_bilingual_dialog_btn(zh_label, en_label, style_class, min_w=114, icon_name=None):
    btn = Gtk.Button()
    btn.get_style_context().add_class("msgbox-btn")
    btn.get_style_context().add_class(style_class)
    btn.set_size_request(min_w, 39)

    hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    hbox.set_halign(Gtk.Align.CENTER)
    hbox.set_valign(Gtk.Align.CENTER)

    if icon_name:
        img = make_boxed_btn_image(icon_name, 20)
        hbox.pack_start(img, False, False, 0)

    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    vbox.set_valign(Gtk.Align.CENTER)
    lz = Gtk.Label(label=zh_label)
    lz.get_style_context().add_class("btn-lbl-zh")
    lz.set_xalign(0.0)
    le = Gtk.Label(label=en_label)
    le.get_style_context().add_class("btn-lbl-en")
    le.set_xalign(0.0)
    vbox.pack_start(lz, False, False, 0)
    vbox.pack_start(le, False, False, 0)
    hbox.pack_start(vbox, False, False, 0)
    btn.add(hbox)
    return btn


class CenterMsgBox(Gtk.Dialog):
    """Morandi centered dialog with 4-state Cairo pure-vector badge and bilingual boxed buttons."""

    def __init__(self, parent, message, title="Notice", buttons="ok", icon_type="info"):
        super().__init__(title=title, flags=0)
        self.get_style_context().add_class("msgbox-dialog")
        attach_dialog_to_parent(self, parent)
        self.set_default_size(430, -1)
        self._result = "cancel"

        ca = self.get_content_area()
        ca.set_spacing(0)
        ca.set_border_width(0)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.set_margin_start(24)
        body.set_margin_end(24)
        body.set_margin_top(22)
        body.set_margin_bottom(22)

        badge_da = Gtk.DrawingArea()
        badge_da.set_size_request(44, 44)
        badge_da.set_valign(Gtk.Align.CENTER)
        badge_da.connect("draw", lambda _w, cr: draw_vector_badge(cr, icon_type, 44))
        body.pack_start(badge_da, False, False, 0)

        lbl = Gtk.Label(label=message or "")
        lbl.get_style_context().add_class("msgbox-body-title")
        lbl.set_xalign(0.0)
        lbl.set_line_wrap(True)
        lbl.set_max_width_chars(46)
        lbl.set_valign(Gtk.Align.CENTER)
        body.pack_start(lbl, True, True, 0)
        ca.pack_start(body, True, True, 0)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.get_style_context().add_class("msgbox-footer")
        spacer = Gtk.Box()
        footer.pack_start(spacer, True, True, 0)

        def _finish(val):
            self._result = val
            self.response(Gtk.ResponseType.OK if val in ("ok", "yes") else Gtk.ResponseType.CANCEL)

        if buttons == "yesno":
            btn_yes = _make_bilingual_dialog_btn("是", "Yes", "msgbox-btn-stop", 105, "object-select-symbolic")
            btn_yes.connect("clicked", lambda _: _finish("yes"))
            btn_no = _make_bilingual_dialog_btn("否", "No", "msgbox-btn-cancel", 105, "window-close-symbolic")
            btn_no.connect("clicked", lambda _: _finish("no"))
            footer.pack_start(btn_yes, False, False, 0)
            footer.pack_start(btn_no, False, False, 0)
            self._default_val = "no"
        elif buttons == "okcancel":
            btn_ok = _make_bilingual_dialog_btn("确定", "Confirm", "msgbox-btn-stop", 116, "object-select-symbolic")
            btn_ok.connect("clicked", lambda _: _finish("ok"))
            btn_cancel = _make_bilingual_dialog_btn("取消", "Cancel", "msgbox-btn-cancel", 116, "window-close-symbolic")
            btn_cancel.connect("clicked", lambda _: _finish("cancel"))
            footer.pack_start(btn_ok, False, False, 0)
            footer.pack_start(btn_cancel, False, False, 0)
            self._default_val = "cancel"
        else:
            btn_ok = _make_bilingual_dialog_btn("确定", "Confirm", "msgbox-btn-stop", 116, "object-select-symbolic")
            btn_ok.connect("clicked", lambda _: _finish("ok"))
            footer.pack_start(btn_ok, False, False, 0)
            self._result = "ok"
            self._default_val = "ok"

        def _on_key(_w, event):
            if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                _finish("yes" if buttons == "yesno" else "ok")
                return True
            if event.keyval == Gdk.KEY_Escape:
                _finish(self._default_val)
                return True
            return False

        ca.pack_start(footer, False, False, 0)
        self.connect("key-press-event", _on_key)
        self.connect("delete-event", lambda *_: (_finish(self._default_val), True)[1])
        self.show_all()

    @classmethod
    def show(cls, parent, message, title="Notice", buttons="ok", icon="info"):
        dlg = cls(parent, message, title=title, buttons=buttons, icon_type=icon)
        dlg.run()
        res = dlg._result
        dlg.destroy()
        return res

    @classmethod
    def show_info(cls, parent, message, title="成功 / Success"):
        return cls.show(parent, message, title=title, buttons="ok", icon="info")

    @classmethod
    def show_warning(cls, parent, message, title="提示 / Notice"):
        return cls.show(parent, message, title=title, buttons="ok", icon="warning")

    @classmethod
    def show_error(cls, parent, message, title="错误 / Error"):
        return cls.show(parent, message, title=title, buttons="ok", icon="error")

    @classmethod
    def show_ok_cancel(cls, parent, message, title="确认 / Confirm", icon="warning"):
        return cls.show(parent, message, title=title, buttons="okcancel", icon=icon)


class ExitConfirmDialog(Gtk.Dialog):
    """3-choice bilingual exit confirmation matching ExitConfirmDialog.cs."""

    def __init__(self, parent):
        super().__init__(title="退出确认 / Exit Confirmation", flags=0)
        self.get_style_context().add_class("msgbox-dialog")
        attach_dialog_to_parent(self, parent)
        self.set_default_size(460, -1)
        self._action = "cancel"

        ca = self.get_content_area()
        ca.set_spacing(0)
        ca.set_border_width(0)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.set_margin_start(24)
        body.set_margin_end(24)
        body.set_margin_top(22)
        body.set_margin_bottom(20)

        badge_da = Gtk.DrawingArea()
        badge_da.set_size_request(46, 46)
        badge_da.set_valign(Gtk.Align.CENTER)
        badge_da.connect("draw", lambda _w, cr: draw_vector_badge(cr, "power", 46))
        body.pack_start(badge_da, False, False, 0)

        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        lbl_title = Gtk.Label(label="代理核心正在运行 / Proxy Core is Active")
        lbl_title.get_style_context().add_class("msgbox-body-title")
        lbl_title.set_xalign(0.0)
        lbl_desc = Gtk.Label(label="退出前是否停止代理服务，还是保持其在后台继续运行？\nStop the proxy service before exiting, or keep it running?")
        lbl_desc.get_style_context().add_class("msgbox-body-desc")
        lbl_desc.set_xalign(0.0)
        lbl_desc.set_line_wrap(True)
        tbox.pack_start(lbl_title, False, False, 0)
        tbox.pack_start(lbl_desc, False, False, 0)
        body.pack_start(tbox, True, True, 0)
        ca.pack_start(body, True, True, 0)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        footer.get_style_context().add_class("msgbox-footer")
        footer.set_homogeneous(False)

        inner_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        inner_btns.set_halign(Gtk.Align.CENTER)

        def _pick(act):
            self._action = act
            self.response(Gtk.ResponseType.OK)

        btn_stop = _make_bilingual_dialog_btn("停止退出", "Stop & Exit", "msgbox-btn-stop", 134, "media-playback-stop-symbolic")
        btn_stop.connect("clicked", lambda _: _pick("stop_and_exit"))
        btn_keep = _make_bilingual_dialog_btn("保持运行", "Keep Running", "msgbox-btn-keep", 136, "media-playback-start-symbolic")
        btn_keep.connect("clicked", lambda _: _pick("keep_and_exit"))
        btn_cancel = _make_bilingual_dialog_btn("取消", "Cancel", "msgbox-btn-cancel", 122, "window-close-symbolic")
        btn_cancel.connect("clicked", lambda _: _pick("cancel"))

        inner_btns.pack_start(btn_stop, False, False, 0)
        inner_btns.pack_start(btn_keep, False, False, 0)
        inner_btns.pack_start(btn_cancel, False, False, 0)
        footer.pack_start(inner_btns, True, False, 0)
        ca.pack_start(footer, False, False, 0)

        def _on_key(_w, event):
            if event.keyval == Gdk.KEY_Escape:
                _pick("cancel")
                return True
            return False

        self.connect("key-press-event", _on_key)
        self.connect("delete-event", lambda *_: (_pick("cancel"), True)[1])
        self.show_all()

    @classmethod
    def show(cls, parent):
        dlg = cls(parent)
        dlg.run()
        act = dlg._action
        dlg.destroy()
        return act


def show_password_required_dialog(parent, feature_zh, feature_en):
    """Show bilingual password setup guidance and optionally open Konsole to run passwd."""
    in_gm = is_game_mode_active()
    konsole_bin = None if in_gm else shutil.which("konsole")
    msg = build_password_required_message(feature_zh, feature_en, can_open_konsole=bool(konsole_bin))
    if konsole_bin:
        choice = CenterMsgBox.show_ok_cancel(
            parent,
            msg,
            title="需要设置系统密码 / Password Required",
            icon="warning",
        )
        if choice == "ok":
            try:
                subprocess.Popen(
                    [
                        konsole_bin,
                        "-e",
                        "bash",
                        "-c",
                        'echo "=== 设置系统登录密码 / Set Linux User Password (passwd) ==="; '
                        "passwd; echo ''; read -p '按回车关闭 / Press Enter to close...'",
                    ],
                    env=_clean_subprocess_env(),
                    start_new_session=True,
                )
            except Exception as e:
                log_app_error("show_password_required_dialog", e)
    else:
        CenterMsgBox.show_warning(
            parent,
            msg,
            title="需要设置系统密码 / Password Required",
        )
