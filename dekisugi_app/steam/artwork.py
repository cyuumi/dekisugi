"""Dekisugi module: steam/artwork.py."""

import math
import os

from dekisugi_app.ui.gtk_compat import (
    Gdk,
    GdkPixbuf,
    Pango,
    PangoCairo,
    cairo,
)

def _ensure_cached_icon_256(base_dir: str) -> str:
    """Cache a crisp 256x256 PNG shortcut icon inside config/ and return its path."""
    src_png = os.path.join(base_dir, "dekisugi.png")
    cfg_dir = os.path.join(base_dir, "config")
    out_png = os.path.join(cfg_dir, "dekisugi_icon_256.png")
    try:
        if os.path.exists(out_png) and os.path.getsize(out_png) > 512:
            return out_png
        if not os.path.exists(src_png):
            return src_png
        os.makedirs(cfg_dir, exist_ok=True)
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(src_png, 256, 256, True)
        tmp_out = f"{out_png}.tmp.{os.getpid()}"
        pb.savev(tmp_out, "png", [], [])
        os.replace(tmp_out, out_png)
        return out_png
    except Exception:
        return src_png


def _draw_artwork_pango_text(cr, text, font_str, x, y, width, align_str, color_rgba, letter_spacing=0.0, shadow=False):
    """Render tracked Pango text cleanly via Cairo with optional soft dark shadow."""
    layout = PangoCairo.create_layout(cr)
    desc = Pango.FontDescription.from_string(font_str)
    layout.set_font_description(desc)
    layout.set_text(text, -1)
    if width and width > 0:
        layout.set_width(int(width * Pango.SCALE))
    if align_str == "center":
        layout.set_alignment(Pango.Alignment.CENTER)
    elif align_str == "right":
        layout.set_alignment(Pango.Alignment.RIGHT)
    else:
        layout.set_alignment(Pango.Alignment.LEFT)
    if letter_spacing:
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_letter_spacing_new(int(letter_spacing * Pango.SCALE)))
        layout.set_attributes(attrs)
    PangoCairo.update_layout(cr, layout)

    if shadow:
        cr.save()
        cr.move_to(x, y + 3.0)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.55)
        PangoCairo.show_layout(cr, layout)
        cr.restore()

    cr.save()
    cr.move_to(x, y)
    cr.set_source_rgba(*color_rgba)
    PangoCairo.show_layout(cr, layout)
    cr.restore()
    _, log_rect = layout.get_pixel_extents()
    return log_rect.height


def _draw_artwork_emblem(cr, icon_path, cx, cy, sz, glow_r):
    """Draw soft teal/berry Morandi halo + drop shadow + crisp scaled dekisugi.png emblem."""
    # Ambient teal glow
    glow = cairo.RadialGradient(cx, cy, sz * 0.18, cx, cy, glow_r)
    glow.add_color_stop_rgba(0.0, 0.17, 0.91, 0.84, 0.24)
    glow.add_color_stop_rgba(0.45, 0.57, 0.24, 0.30, 0.10)
    glow.add_color_stop_rgba(1.0, 0.05, 0.08, 0.12, 0.0)
    cr.set_source(glow)
    cr.arc(cx, cy, glow_r, 0, 2 * math.pi)
    cr.fill()

    # Outer ring
    cr.save()
    cr.arc(cx, cy, sz * 0.54, 0, 2 * math.pi)
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.10)
    cr.set_line_width(1.6)
    cr.stroke()
    cr.restore()

    # Drop shadow disc
    sh = cairo.RadialGradient(cx, cy + sz * 0.04, sz * 0.35, cx, cy + sz * 0.04, sz * 0.56)
    sh.add_color_stop_rgba(0.0, 0.0, 0.0, 0.0, 0.50)
    sh.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
    cr.set_source(sh)
    cr.arc(cx, cy + sz * 0.04, sz * 0.56, 0, 2 * math.pi)
    cr.fill()

    if icon_path and os.path.exists(icon_path):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(icon_path, sz, sz, True)
            cr.save()
            Gdk.cairo_set_source_pixbuf(cr, pb, cx - pb.get_width() / 2.0, cy - pb.get_height() / 2.0)
            cr.paint()
            cr.restore()
        except Exception:
            pass


def _draw_gradient_pill(cr, x, y, w, h):
    """Draw a sleek rounded teal-to-berry Morandi accent bar."""
    r = h / 2.0
    cr.save()
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, math.pi / 2)
    cr.arc(x + r, y + r, r, math.pi / 2, 3 * math.pi / 2)
    cr.close_path()
    pat = cairo.LinearGradient(x, y, x + w, y)
    pat.add_color_stop_rgba(0.0, 0.22, 0.90, 0.84, 0.95)
    pat.add_color_stop_rgba(0.55, 0.16, 0.72, 0.85, 0.90)
    pat.add_color_stop_rgba(1.0, 0.68, 0.27, 0.35, 0.95)
    cr.set_source(pat)
    cr.fill()
    cr.restore()


def _draw_morandi_backdrop(cr, w, h, focus_x=0.5, focus_y=0.38, include_network_lines=True):
    """Render atmospheric dark-slate Morandi background shared across Steam Grid assets."""
    max_r = math.hypot(w, h) * 0.75
    bg = cairo.RadialGradient(w * focus_x, h * focus_y, min(w, h) * 0.05, w * focus_x, h * focus_y, max_r)
    bg.add_color_stop_rgb(0.0, 0.125, 0.175, 0.235)
    bg.add_color_stop_rgb(0.45, 0.082, 0.106, 0.145)
    bg.add_color_stop_rgb(1.0, 0.043, 0.055, 0.078)
    cr.set_source(bg)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    # Bottom-right accent
    berry = cairo.RadialGradient(w * 0.88, h * 0.88, 10, w * 0.88, h * 0.88, max(w, h) * 0.55)
    berry.add_color_stop_rgba(0.0, 0.573, 0.239, 0.302, 0.18)
    berry.add_color_stop_rgba(1.0, 0.573, 0.239, 0.302, 0.0)
    cr.set_source(berry)
    cr.rectangle(0, 0, w, h)
    cr.fill()

    if include_network_lines:
        cr.save()
        cx, cy = w * focus_x, h * focus_y
        for radius, alpha in ((min(w, h) * 0.34, 0.06), (min(w, h) * 0.50, 0.045), (min(w, h) * 0.68, 0.03)):
            cr.arc(cx, cy, radius, 0, 2 * math.pi)
            cr.set_source_rgba(0.65, 0.85, 0.90, alpha)
            cr.set_line_width(1.2)
            cr.stroke()
        cr.restore()

    # Accent borders
    cr.save()
    cr.rectangle(0, 0, w, 3)
    top_bar = cairo.LinearGradient(0, 0, w, 0)
    top_bar.add_color_stop_rgba(0.0, 0.20, 0.88, 0.82, 0.0)
    top_bar.add_color_stop_rgba(0.5, 0.20, 0.88, 0.82, 0.45)
    top_bar.add_color_stop_rgba(1.0, 0.57, 0.24, 0.30, 0.45)
    cr.set_source(top_bar)
    cr.fill()
    cr.restore()


def _generate_steam_grid_artwork(base_dir: str, grid_dir: str, appid: int, force: bool = False) -> list:
    """Render and atomically write the 5 Steam GameMode Grid assets (including _icon.png) for appid."""
    os.makedirs(grid_dir, exist_ok=True)
    icon_src = os.path.join(base_dir, "dekisugi.png")
    targets = {
        "portrait": os.path.join(grid_dir, f"{appid}p.png"),
        "wide": os.path.join(grid_dir, f"{appid}.png"),
        "hero": os.path.join(grid_dir, f"{appid}_hero.png"),
        "logo": os.path.join(grid_dir, f"{appid}_logo.png"),
        "icon": os.path.join(grid_dir, f"{appid}_icon.png"),
    }
    if not force and all(os.path.exists(p) and os.path.getsize(p) > 512 for p in targets.values()):
        return []

    written = []

    def _save_surface(surf, path):
        tmp = f"{path}.tmp.{os.getpid()}.png"
        surf.write_to_png(tmp)
        os.replace(tmp, path)
        written.append(path)

    # 1. Portrait Capsule (600x900)
    if force or not (os.path.exists(targets["portrait"]) and os.path.getsize(targets["portrait"]) > 512):
        w, h = 600, 900
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(surf)
        _draw_morandi_backdrop(cr, w, h, focus_x=0.5, focus_y=0.37, include_network_lines=True)
        _draw_artwork_emblem(cr, icon_src, w * 0.5, 336, 248, 220)
        _draw_artwork_pango_text(cr, "DEKISUGI", "Noto Sans Bold 54px", 0, 520, w, "center", (0.97, 0.98, 0.99, 1.0), letter_spacing=6.5, shadow=True)
        _draw_gradient_pill(cr, (w - 84) / 2.0, 600, 84, 5)
        _draw_artwork_pango_text(cr, "PROXY MANAGER", "Noto Sans SemiBold 19px", 0, 624, w, "center", (0.64, 0.71, 0.78, 0.95), letter_spacing=5.0, shadow=False)
        _save_surface(surf, targets["portrait"])

    # 2. Wide Capsule (920x430)
    if force or not (os.path.exists(targets["wide"]) and os.path.getsize(targets["wide"]) > 512):
        w, h = 920, 430
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(surf)
        _draw_morandi_backdrop(cr, w, h, focus_x=0.25, focus_y=0.5, include_network_lines=True)
        _draw_artwork_emblem(cr, icon_src, 226, h * 0.5, 192, 180)
        tx = 370
        _draw_artwork_pango_text(cr, "DEKISUGI", "Noto Sans Bold 64px", tx, 134, w - tx - 40, "left", (0.97, 0.98, 0.99, 1.0), letter_spacing=6.0, shadow=True)
        _draw_gradient_pill(cr, tx + 2, 224, 92, 5)
        _draw_artwork_pango_text(cr, "STEAMOS PROXY MANAGER", "Noto Sans SemiBold 18px", tx + 2, 248, w - tx - 40, "left", (0.65, 0.72, 0.80, 0.96), letter_spacing=4.2, shadow=False)
        _save_surface(surf, targets["wide"])

    # 3. Hero Banner (1920x620): emblem on right, blank left area for logo overlay
    if force or not (os.path.exists(targets["hero"]) and os.path.getsize(targets["hero"]) > 512):
        w, h = 1920, 620
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(surf)
        _draw_morandi_backdrop(cr, w, h, focus_x=0.76, focus_y=0.48, include_network_lines=True)
        # Right-side glow and network nodes
        rx, ry = w * 0.76, h * 0.48
        halo = cairo.RadialGradient(rx, ry, 20, rx, ry, 420)
        halo.add_color_stop_rgba(0.0, 0.17, 0.91, 0.84, 0.20)
        halo.add_color_stop_rgba(0.5, 0.14, 0.45, 0.62, 0.08)
        halo.add_color_stop_rgba(1.0, 0.05, 0.08, 0.12, 0.0)
        cr.set_source(halo)
        cr.arc(rx, ry, 420, 0, 2 * math.pi)
        cr.fill()

        # Mesh lines and nodes behind emblem
        nodes = [(1160, 430), (1280, 145), (1460, 300), (1665, 140), (1775, 425), (1295, 495)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 0), (1, 3), (2, 4)]
        cr.save()
        cr.set_line_width(1.5)
        for a, b in edges:
            x1, y1 = nodes[a]
            x2, y2 = nodes[b]
            cr.move_to(x1, y1)
            cr.line_to(x2, y2)
            cr.set_source_rgba(0.32, 0.92, 0.86, 0.18)
            cr.stroke()
        for nx, ny in nodes:
            if (nx, ny) == (1460, 300):
                continue
            cr.arc(nx, ny, 9.0, 0, 2 * math.pi)
            cr.set_source_rgba(0.35, 0.94, 0.88, 0.12)
            cr.fill()
            cr.arc(nx, ny, 4.5, 0, 2 * math.pi)
            cr.set_source_rgba(0.55, 0.97, 0.92, 0.42)
            cr.fill()
        cr.restore()

        # Dekisugi emblem
        _draw_artwork_emblem(cr, icon_src, rx, ry, 288, 260)
        _save_surface(surf, targets["hero"])

    # 4. Transparent Hero Logo (960x260)
    if force or not (os.path.exists(targets["logo"]) and os.path.getsize(targets["logo"]) > 512):
        w, h = 960, 260
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(surf)
        # Emblem + title
        _draw_artwork_emblem(cr, icon_src, 114, h * 0.5, 148, 110)
        tx = 216
        _draw_artwork_pango_text(cr, "DEKISUGI", "Noto Sans Bold 76px", tx, 56, w - tx - 24, "left", (0.98, 0.99, 1.0, 1.0), letter_spacing=7.0, shadow=True)
        _draw_gradient_pill(cr, tx + 4, 162, 84, 5)
        _draw_artwork_pango_text(cr, "PROXY MANAGER", "Noto Sans SemiBold 21px", tx + 4, 180, w - tx - 24, "left", (0.82, 0.88, 0.94, 0.96), letter_spacing=5.0, shadow=True)
        _save_surface(surf, targets["logo"])

    # 5. Square Shortcut Icon (256x256 RGBA PNG)
    if force or not (os.path.exists(targets["icon"]) and os.path.getsize(targets["icon"]) > 512):
        icon_written = False
        if icon_src and os.path.exists(icon_src):
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(icon_src, 256, 256, True)
                tmp = f"{targets['icon']}.tmp.{os.getpid()}.png"
                pb.savev(tmp, "png", [], [])
                os.replace(tmp, targets["icon"])
                written.append(targets["icon"])
                icon_written = True
            except Exception:
                icon_written = False
        if not icon_written:
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 256, 256)
            cr = cairo.Context(surf)
            _draw_artwork_emblem(cr, icon_src, 128, 128, 212, 124)
            _save_surface(surf, targets["icon"])

    return written
