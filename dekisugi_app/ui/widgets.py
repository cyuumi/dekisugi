"""Dekisugi module: ui/widgets.py."""

import hashlib
import math
import os
import re
import threading

from dekisugi_app.common.constants import CONFIG_DIR, is_game_mode_active
from dekisugi_app.common.system_linux import _is_core_process_alive
from dekisugi_app.common.theme import (
    BOXED_BTN_ICON_SVGS,
    SVG_CHEVRON_DOWN,
    SVG_CHEVRON_UP,
    SVG_LIGHTNING,
    SVG_REFRESH,
    _hex_to_rgb,
)
from dekisugi_app.core.clash_api import _http_request_with_fallback
from dekisugi_app.core.yaml_config import get_configured_proxy_port, is_valid_http_url
from dekisugi_app.ui.gtk_compat import (
    GLib,
    Gdk,
    GdkPixbuf,
    Gtk,
    Pango,
    PangoCairo,
    cairo,
)

_SVG_PIXBUF_CACHE = {}


_SVG_SURFACE_CACHE = {}


def _get_ui_scale_factor(widget=None):
    """Resolve active integer UI scale factor (1 on 1x displays, >=2 on HiDPI) safely."""
    try:
        if widget is not None and hasattr(widget, "get_scale_factor"):
            sf = int(widget.get_scale_factor() or 1)
            if sf > 1:
                return sf
        disp = Gdk.Display.get_default()
        if disp is not None:
            mon = disp.get_primary_monitor() or (disp.get_monitor(0) if disp.get_n_monitors() > 0 else None)
            if mon is not None:
                return max(1, int(mon.get_scale_factor() or 1))
    except Exception:
        pass
    return 1


def get_svg_icon_color():
    settings = Gtk.Settings.get_default()
    if settings and settings.get_property("gtk-application-prefer-dark-theme"):
        return "#A0AAB6"
    return "#787E86"


def render_svg_pixbuf(svg_template, color_hex, size=21):
    key = (svg_template, color_hex, size)
    if key in _SVG_PIXBUF_CACHE:
        return _SVG_PIXBUF_CACHE[key]
    try:
        raw_svg = svg_template.replace("{COLOR}", color_hex)
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.set_size(size, size)
        loader.write(raw_svg.encode("utf-8"))
        loader.close()
        pix = loader.get_pixbuf()
        _SVG_PIXBUF_CACHE[key] = pix
        return pix
    except Exception:
        return None


def render_svg_surface(svg_template, color_hex, size=21, scale_factor=None):
    """Render SVG into a HiDPI-aware Cairo image surface at physical resolution (size * scale_factor)."""
    sf = max(1, int(scale_factor or _get_ui_scale_factor()))
    key = (svg_template, color_hex, size, sf)
    if key in _SVG_SURFACE_CACHE:
        return _SVG_SURFACE_CACHE[key]
    pix = render_svg_pixbuf(svg_template, color_hex, size * sf)
    if pix is None:
        return None
    try:
        surf = Gdk.cairo_surface_create_from_pixbuf(pix, sf, None)
        _SVG_SURFACE_CACHE[key] = surf
        return surf
    except Exception:
        return None


def _boxed_btn_icon_color(css_class):
    """Resolve foreground hex color matching the button's CSS class."""
    cls = css_class or ""
    if "btn-outline-dark" in cls:
        return "#2D3339"
    if "btn-outline" in cls:
        return "#465463"
    return "#FFFFFF"


def make_boxed_btn_image(icon_name, size=20, color="#FFFFFF"):
    """Build a Gtk.Image rendered from pixel-aligned boxed vector SVGs with HiDPI surface support."""
    svg = BOXED_BTN_ICON_SVGS.get(icon_name)
    if svg:
        surf = render_svg_surface(svg, color, size)
        if surf:
            img = Gtk.Image.new_from_surface(surf)
            img.set_valign(Gtk.Align.CENTER)
            return img
        pix = render_svg_pixbuf(svg, color, size)
        if pix:
            img = Gtk.Image.new_from_pixbuf(pix)
            img.set_valign(Gtk.Align.CENTER)
            return img
    img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
    img.set_pixel_size(size)
    img.set_valign(Gtk.Align.CENTER)
    return img


def set_boxed_btn_image(img_widget, icon_name, size=20, color="#FFFFFF"):
    """Update an existing button Gtk.Image with a pixel-aligned boxed vector SVG surface."""
    svg = BOXED_BTN_ICON_SVGS.get(icon_name)
    if svg:
        surf = render_svg_surface(svg, color, size, scale_factor=_get_ui_scale_factor(img_widget))
        if surf:
            img_widget.set_from_surface(surf)
            return
        pix = render_svg_pixbuf(svg, color, size)
        if pix:
            img_widget.set_from_pixbuf(pix)
            return
    img_widget.set_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
    img_widget.set_pixel_size(size)


class NodeBadgeEngine:
    _RE_EMOJI_1 = re.compile(r'[\U00010000-\U0010FFFF]')
    _RE_EMOJI_2 = re.compile(r'[\u2600-\u27BF\u2B50\u231A-\u23F3\u25A0-\u25FF\u2B05-\u2B07\u2934\u2935\u3297\u3299\u3030\u303D\u00A9\u00AE\u2122]')
    _RE_EMOJI_3 = re.compile(r'[\uFE00-\uFE0F\u200B-\u200D\u200E\u200F\u202A-\u202E]')
    _RE_SPACES = re.compile(r'\s+')
    _CLEAN_CACHE = {}

    @classmethod
    def clean_node_name(cls, name):
        if not name: return ""
        cached = cls._CLEAN_CACHE.get(name)
        if cached is not None:
            return cached
        s = name
        s = cls._RE_EMOJI_1.sub('', s)
        s = cls._RE_EMOJI_2.sub('', s)
        s = cls._RE_EMOJI_3.sub('', s)
        s = cls._RE_SPACES.sub(' ', s).strip()
        if len(cls._CLEAN_CACHE) < 2048:
            cls._CLEAN_CACHE[name] = s
        return s

    _DETECT_CACHE = {}

    @classmethod
    def detect_kind(cls, name, group_type=""):
        key = (name or "", group_type or "")
        cached = cls._DETECT_CACHE.get(key)
        if cached is not None:
            return cached
        t = (group_type or "").upper()
        n = (name or "").lower().strip()
        res = "default"
        if re.search(r'(?:^|[^a-z])jp(?:[^a-z]|$)', n) or any(x in n for x in ["日本", "japan", "tokyo", "osaka"]): res = "japan"
        elif re.search(r'(?:^|[^a-z])hk(?:[^a-z]|$)', n) or any(x in n for x in ["香港", "hongkong", "hong kong"]): res = "hongkong"
        elif re.search(r'(?:^|[^a-z])tw(?:[^a-z]|$)', n) or any(x in n for x in ["台湾", "台北", "taiwan", "taipei"]): res = "taiwan"
        elif re.search(r'(?:^|[^a-z])sg(?:[^a-z]|$)', n) or any(x in n for x in ["狮城", "新加坡", "singapore"]): res = "singapore"
        elif re.search(r'(?:^|[^a-z])us(?:[^a-z]|$)', n) or any(x in n for x in ["美国", "united states", "america"]): res = "unitedstates"
        elif re.search(r'(?:^|[^a-z])kr(?:[^a-z]|$)', n) or any(x in n for x in ["韩国", "首尔", "korea"]): res = "korea"
        elif re.search(r'(?:^|[^a-z])uk(?:[^a-z]|$)', n) or any(x in n for x in ["英国", "伦敦", "united kingdom"]): res = "unitedkingdom"
        elif re.search(r'(?:^|[^a-z])de(?:[^a-z]|$)', n) or any(x in n for x in ["德国", "法兰克福", "germany"]): res = "germany"
        elif re.search(r'(?:^|[^a-z])fr(?:[^a-z]|$)', n) or any(x in n for x in ["法国", "巴黎", "france"]): res = "france"
        elif re.search(r'(?:^|[^a-z])ca(?:[^a-z]|$)', n) or any(x in n for x in ["加拿大", "canada"]): res = "canada"
        elif re.search(r'(?:^|[^a-z])au(?:[^a-z]|$)', n) or any(x in n for x in ["澳大利亚", "澳洲", "悉尼", "australia"]): res = "australia"
        elif "youtube" in n: res = "youtube"
        elif "telegram" in n or re.search(r'(?:^|[^a-z])tg(?:[^a-z]|$)', n): res = "telegram"
        elif "github" in n: res = "github"
        elif "bilibili" in n or "b站" in n: res = "bilibili"
        elif "twitter" in n or n == "x" or "(x)" in n: res = "twitter"
        elif "discord" in n: res = "discord"
        elif "google" in n: res = "google"
        elif "spotify" in n: res = "spotify"
        elif "netflix" in n: res = "netflix"
        elif any(x in n for x in ["free nodes", "福利", "公益", "gift"]): res = "gift"
        elif re.search(r'(?:^|[^a-z])ai(?:[^a-z]|$)', n) or any(x in n for x in ["openai", "chatgpt", "claude"]): res = "ai"
        elif any(x in n for x in ["直连", "direct"]) or t == "DIRECT": res = "direct"
        elif any(x in n for x in ["拒绝", "reject"]) or t == "REJECT": res = "reject"
        elif any(x in n for x in ["sub update", "订阅更新", "延迟最低", "urltest", "auto", "自动"]) or t == "URLTEST": res = "urltest"
        elif any(x in n for x in ["负载均衡", "loadbalance", "load-balance"]) or t == "LOADBALANCE": res = "loadbalance"
        elif any(x in n for x in ["故障转移", "fallback"]) or t == "FALLBACK": res = "fallback"
        elif any(x in n for x in ["main proxy", "总模式"]) or t == "SELECTOR": res = "selector"

        if len(cls._DETECT_CACHE) < 2048:
            cls._DETECT_CACHE[key] = res
        return res

    @staticmethod
    def get_node_type(name, fallback="PROXY"):
        n = (name or "").lower().replace(" ", "")
        if "anytls" in n: return "ANYTLS"
        if "vless" in n or "reality" in n: return "VLESS"
        if "vmess" in n: return "VMESS"
        if "hy2" in n or "hysteria" in n: return "HY2"
        if "trojan" in n: return "TROJAN"
        if "shadowsocks" in n or "ss" in n: return "SS"
        if "tuic" in n: return "TUIC"
        if "wireguard" in n or "wg" in n: return "WG"
        if "snell" in n: return "SNELL"
        if "socks5" in n or "socks" in n: return "SOCKS5"
        if "http" in n: return "HTTP"
        if "urltest" in n or "自动" in n or "subupdate" in n or "auto" == n: return "URLTEST"
        if "loadbalance" in n: return "LOADBALANCE"
        if "fallback" in n: return "FALLBACK"
        if "selector" in n or "总模式" in n or "mainproxy" in n: return "SELECTOR"
        if "direct" in n or "直连" in n: return "DIRECT"
        if "reject" in n or "拒绝" in n: return "REJECT"
        fb = (fallback or "PROXY").upper()
        return fb if fb not in ["PROXY", "NODE"] else "PROXY"


_BADGE_PIXBUF_CACHE = {}


_BADGE_SURFACE_CACHE = {}


def get_badge_pixbuf(kind, size=14):
    key = ((kind or "default").lower(), size)
    if key in _BADGE_PIXBUF_CACHE:
        return _BADGE_PIXBUF_CACHE[key]
    
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    cr = cairo.Context(surface)
    r = size / 2.0
    cx, cy = r, r
    cr.save()
    cr.arc(cx, cy, r, 0, 2*math.pi)
    cr.clip()
    k = key[0]

    if k == 'japan':
        cr.set_source_rgb(1.0, 1.0, 1.0); cr.paint()
        cr.set_source_rgb(0.74, 0.0, 0.18)
        cr.arc(cx, cy, r * 0.55, 0, 2*math.pi); cr.fill()
    elif k == 'hongkong':
        cr.set_source_rgb(0.85, 0.15, 0.11); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0); cr.set_line_width(1.2)
        for i in range(5):
            angle = i * (math.pi * 2 / 5) - math.pi / 2
            px = cx + math.cos(angle) * (r * 0.6)
            py = cy + math.sin(angle) * (r * 0.6)
            cr.move_to(cx, cy); cr.line_to(px, py)
        cr.stroke()
        cr.arc(cx, cy, 1.5, 0, 2*math.pi); cr.fill()
    elif k == 'taiwan':
        cr.set_source_rgb(0.86, 0.12, 0.18); cr.paint()
        cr.set_source_rgb(0.0, 0.16, 0.55)
        cr.rectangle(0, 0, size * 0.55, size * 0.55); cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(size*0.27, size*0.27, size*0.14, 0, 2*math.pi); cr.fill()
    elif k == 'singapore':
        cr.set_source_rgb(0.86, 0.12, 0.18)
        cr.rectangle(0, 0, size, size/2.0); cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, size/2.0, size, size/2.0); cr.fill()
        cr.arc(size*0.28, size*0.25, size*0.16, 0, 2*math.pi); cr.fill()
        cr.set_source_rgb(0.86, 0.12, 0.18)
        cr.arc(size*0.35, size*0.25, size*0.14, 0, 2*math.pi); cr.fill()
    elif k == 'unitedstates':
        cr.set_source_rgb(1.0, 1.0, 1.0); cr.paint()
        cr.set_source_rgb(0.70, 0.13, 0.20)
        st_h = size / 5.0
        cr.rectangle(0, 0, size, st_h); cr.fill()
        cr.rectangle(0, st_h*2, size, st_h); cr.fill()
        cr.rectangle(0, st_h*4, size, st_h); cr.fill()
        cr.set_source_rgb(0.24, 0.23, 0.43)
        cr.rectangle(0, 0, size * 0.52, size * 0.55); cr.fill()
    elif k == 'korea':
        cr.set_source_rgb(1.0, 1.0, 1.0); cr.paint()
        cr.set_source_rgb(0.80, 0.18, 0.23)
        cr.arc(cx, cy, r * 0.55, math.pi, 2*math.pi); cr.fill()
        cr.set_source_rgb(0.0, 0.28, 0.63)
        cr.arc(cx, cy, r * 0.55, 0, math.pi); cr.fill()
    elif k == 'selector':
        cr.set_source_rgb(0.29, 0.42, 0.97); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        sq = size * 0.24; o1 = size * 0.2; o2 = size * 0.56
        cr.rectangle(o1, o1, sq, sq); cr.fill()
        cr.rectangle(o2, o1, sq, sq); cr.fill()
        cr.rectangle(o1, o2, sq, sq); cr.fill()
        cr.rectangle(o2, o2, sq, sq); cr.fill()
    elif k == 'urltest':
        cr.set_source_rgb(0.98, 0.68, 0.08); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.move_to(size*0.55, size*0.15)
        cr.line_to(size*0.32, size*0.52)
        cr.line_to(size*0.50, size*0.52)
        cr.line_to(size*0.42, size*0.85)
        cr.line_to(size*0.72, size*0.44)
        cr.line_to(size*0.54, size*0.44)
        cr.close_path(); cr.fill()
    elif k == 'gift':
        cr.set_source_rgb(0.20, 0.70, 0.40); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(size*0.25, size*0.35, size*0.5, size*0.45); cr.fill()
        cr.set_source_rgb(0.20, 0.70, 0.40)
        cr.rectangle(size*0.45, size*0.35, size*0.1, size*0.45); cr.fill()
    elif k == 'bilibili':
        cr.set_source_rgb(0.96, 0.45, 0.60); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(size*0.25, size*0.3, size*0.5, size*0.4); cr.fill()
    elif k == 'ai':
        cr.set_source_rgb(0.50, 0.35, 0.84); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy, r*0.4, 0, 2*math.pi); cr.fill()
    elif k == 'discord':
        cr.set_source_rgb(0.35, 0.40, 0.95); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy, r*0.4, 0, 2*math.pi); cr.fill()
    elif k == 'github':
        cr.set_source_rgb(0.18, 0.16, 0.20); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy, r*0.45, 0, 2*math.pi); cr.fill()
    elif k == 'direct':
        cr.set_source_rgb(0.09, 0.56, 1.0); cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(cx, cy, r*0.6, 0, 2*math.pi); cr.set_line_width(1.0); cr.stroke()
        cr.move_to(2, cy); cr.line_to(size-2, cy); cr.stroke()
    elif k == 'running':
        cr.set_source_rgb(0.32, 0.48, 0.36); cr.paint()
    elif k == 'stopped':
        cr.set_source_rgb(0.57, 0.24, 0.30); cr.paint()
    else:
        cr.set_source_rgb(0.92, 0.93, 0.96); cr.paint()
        cr.set_source_rgb(0.47, 0.51, 0.56)
        cr.arc(cx, cy, r * 0.45, 0, 2*math.pi); cr.fill()

    cr.restore()
    cr.arc(cx, cy, max(0.5, r - 0.4), 0, 2*math.pi)
    cr.set_source_rgba(0, 0, 0, 0.15)
    cr.set_line_width(0.8)
    cr.stroke()

    pix = Gdk.pixbuf_get_from_surface(surface, 0, 0, size, size)
    _BADGE_PIXBUF_CACHE[key] = pix
    return pix


def get_badge_surface(kind, size=14, scale_factor=None):
    """Render a HiDPI-aware Cairo surface for the circular node/group badge."""
    sf = max(1, int(scale_factor or _get_ui_scale_factor()))
    key = ((kind or "default").lower(), size, sf)
    if key in _BADGE_SURFACE_CACHE:
        return _BADGE_SURFACE_CACHE[key]
    pix = get_badge_pixbuf(kind, size * sf)
    if pix is None:
        return None
    try:
        surf = Gdk.cairo_surface_create_from_pixbuf(pix, sf, None)
        _BADGE_SURFACE_CACHE[key] = surf
        return surf
    except Exception:
        return None


class GroupIconHelper:
    """Async remote SVG/raster group icon downloader & disk/memory cache matching GdiRenderHelpers.GroupIconHelper."""
    _lock = threading.Lock()
    _mem_cache = {}
    _surface_cache = {}
    _in_flight = set()
    _name_to_url = {}
    _cache_dir = os.path.join(CONFIG_DIR, "cache", "icons")

    @classmethod
    def register_name_icon(cls, name, url):
        if not name or not url or not is_valid_http_url(url):
            return
        with cls._lock:
            cls._name_to_url[str(name)] = url.strip()

    @classmethod
    def get_url_for_name(cls, name):
        if not name:
            return ""
        with cls._lock:
            return cls._name_to_url.get(str(name), "")

    @classmethod
    def _disk_path(cls, url):
        digest = hashlib.md5(url.encode("utf-8")).hexdigest()
        return os.path.join(cls._cache_dir, f"{digest}.img")

    @classmethod
    def _decode_bytes(cls, raw_bytes, size):
        if not raw_bytes:
            return None
        try:
            prefix = raw_bytes[:160].decode("utf-8", errors="ignore").lstrip().lower()
            is_svg = ("<svg" in prefix)
            if is_svg:
                loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
                loader.set_size(size, size)
                loader.write(raw_bytes)
                loader.close()
                return loader.get_pixbuf()
            loader = GdkPixbuf.PixbufLoader()
            loader.write(raw_bytes)
            loader.close()
            pb = loader.get_pixbuf()
            if pb and (pb.get_width() != size or pb.get_height() != size):
                pb = pb.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
            return pb
        except Exception:
            return None

    @classmethod
    def get_cached_pixbuf(cls, url, size):
        if not url:
            return None
        key = (url, size)
        with cls._lock:
            pb = cls._mem_cache.get(key)
            if pb is not None:
                return pb
        disk_file = cls._disk_path(url)
        if os.path.exists(disk_file):
            try:
                with open(disk_file, "rb") as f:
                    raw = f.read()
                pb = cls._decode_bytes(raw, size)
                if pb is not None:
                    with cls._lock:
                        cls._mem_cache[key] = pb
                    return pb
            except Exception:
                pass
        return None

    @classmethod
    def get_cached_surface(cls, url, size, scale_factor=None):
        """Return a HiDPI-aware Cairo surface decoded at (size * scale_factor) for sharp rendering."""
        if not url:
            return None
        sf = max(1, int(scale_factor or _get_ui_scale_factor()))
        s_key = (url, size, sf)
        with cls._lock:
            surf = cls._surface_cache.get(s_key)
            if surf is not None:
                return surf
        pb = cls.get_cached_pixbuf(url, size * sf)
        if pb is None:
            return None
        try:
            surf = Gdk.cairo_surface_create_from_pixbuf(pb, sf, None)
            with cls._lock:
                cls._surface_cache[s_key] = surf
            return surf
        except Exception:
            return None

    @classmethod
    def load_icon_async(cls, url, size, widget):
        if not url or not is_valid_http_url(url) or widget is None:
            return
        sf = _get_ui_scale_factor(widget)
        cached_surf = cls.get_cached_surface(url, size, sf)
        if cached_surf is not None:
            if not getattr(widget, "_destroyed", False) and getattr(widget, "_icon_url", "") == url:
                widget.set_from_surface(cached_surf)
            return
        cached = cls.get_cached_pixbuf(url, size)
        if cached is not None:
            if not getattr(widget, "_destroyed", False) and getattr(widget, "_icon_url", "") == url:
                widget.set_from_pixbuf(cached)
            return
        with cls._lock:
            if url in cls._in_flight:
                cls._waiters = getattr(cls, "_waiters", {})
                cls._waiters.setdefault(url, []).append((widget, size))
                return
            cls._in_flight.add(url)
            cls._waiters = getattr(cls, "_waiters", {})
            cls._waiters.setdefault(url, []).append((widget, size))

        def _worker():
            raw = b""
            try:
                raw = _http_request_with_fallback(
                    url,
                    use_proxy_first=_is_core_process_alive(),
                    proxy_port=get_configured_proxy_port(),
                    headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"},
                    timeout=6,
                )
                if raw:
                    os.makedirs(cls._cache_dir, exist_ok=True)
                    with open(cls._disk_path(url), "wb") as f:
                        f.write(raw)
            except Exception:
                raw = b""
            finally:
                with cls._lock:
                    cls._in_flight.discard(url)
                    targets = cls._waiters.pop(url, [])

            if not raw or not targets:
                return

            def _apply_all():
                for w, sz in targets:
                    if getattr(w, "_destroyed", False) or getattr(w, "_icon_url", "") != url:
                        continue
                    surf = cls.get_cached_surface(url, sz, _get_ui_scale_factor(w))
                    if surf is not None:
                        w.set_from_surface(surf)
                    else:
                        pb = cls.get_cached_pixbuf(url, sz)
                        if pb is not None:
                            w.set_from_pixbuf(pb)
                return False

            GLib.idle_add(_apply_all)

        threading.Thread(target=_worker, daemon=True).start()


class BadgeWidget(Gtk.Image):
    def __init__(self, kind="default", size=14, icon_url=None, icon_name=None):
        super().__init__()
        self.size = size
        self.kind = kind
        self._destroyed = False
        self._icon_url = ""
        self.connect("destroy", lambda *_: setattr(self, "_destroyed", True))
        self.set_size_request(size, size)
        self.set_icon(kind, icon_url=icon_url, icon_name=icon_name)

    def set_kind(self, kind):
        self.set_icon(kind, icon_url=None, icon_name=None)

    def set_icon(self, kind, icon_url=None, icon_name=None):
        self.kind = kind
        resolved_url = (icon_url or "").strip() or GroupIconHelper.get_url_for_name(icon_name)
        self._icon_url = resolved_url
        sf = _get_ui_scale_factor(self)
        if resolved_url:
            cached_surf = GroupIconHelper.get_cached_surface(resolved_url, self.size, sf)
            if cached_surf is not None:
                self.set_from_surface(cached_surf)
                return
            cached = GroupIconHelper.get_cached_pixbuf(resolved_url, self.size)
            if cached is not None:
                self.set_from_pixbuf(cached)
                return
        surf = get_badge_surface(kind, self.size, sf)
        if surf is not None:
            self.set_from_surface(surf)
        else:
            pix = get_badge_pixbuf(kind, self.size)
            if pix:
                self.set_from_pixbuf(pix)
        if resolved_url:
            GroupIconHelper.load_icon_async(resolved_url, self.size, self)


class NavRailButton(Gtk.Button):
    def __init__(self, zh, en, svg_template, on_click=None, is_action=False):
        super().__init__()
        self.zh = zh
        self.en = en
        self.svg_template = svg_template
        self.on_click = on_click
        self.is_action = is_action
        self._active = False
        self.show_red_dot = False
        
        self.get_style_context().add_class("nav-rail-btn")
        self.set_size_request(48, 58)
        
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        vbox.set_valign(Gtk.Align.CENTER)
        vbox.set_halign(Gtk.Align.CENTER)
        
        self.img = Gtk.Image()
        vbox.pack_start(self.img, False, False, 0)
        
        self.lbl_zh = Gtk.Label(label=zh)
        self.lbl_zh.get_style_context().add_class("nav-lbl-zh")
        self.lbl_zh.set_xalign(0.5)
        vbox.pack_start(self.lbl_zh, False, False, 0)
        
        self.lbl_en = Gtk.Label(label=en)
        self.lbl_en.get_style_context().add_class("nav-lbl-en")
        self.lbl_en.set_xalign(0.5)
        vbox.pack_start(self.lbl_en, False, False, 0)
        
        self.add(vbox)
        self.set_active_state(False)
        self.connect_after("draw", self._on_draw_red_dot)
        
        if on_click:
            self.connect("clicked", lambda _: on_click(self))

    def set_red_dot(self, show: bool):
        self.show_red_dot = bool(show)
        self.queue_draw()

    def _on_draw_red_dot(self, widget, cr):
        if not getattr(self, "show_red_dot", False):
            return False
        alloc = self.get_allocation()
        w = max(40, alloc.width)
        cr.save()
        cx = w - 12.0
        cy = 11.0
        cr.arc(cx, cy, 4.8, 0, 2.0 * math.pi)
        cr.set_source_rgb(*_hex_to_rgb("#ECEAE4"))
        cr.fill()
        cr.arc(cx, cy, 3.6, 0, 2.0 * math.pi)
        cr.set_source_rgb(*_hex_to_rgb("#A33D4F"))
        cr.fill()
        cr.restore()
        return False

    def set_active_state(self, active):
        self._active = active
        ctx = self.get_style_context()
        scale = getattr(self, '_scale', 1.0)
        icon_sz = max(18, int(21 * scale))
        sf = _get_ui_scale_factor(self)
        if active and not self.is_action:
            if not ctx.has_class("nav-rail-btn-active"):
                ctx.add_class("nav-rail-btn-active")
            icon_color = "#FFFFFF"
        else:
            if ctx.has_class("nav-rail-btn-active"):
                ctx.remove_class("nav-rail-btn-active")
            icon_color = "#A0AAB6" if get_svg_icon_color() == "#A0AAB6" else "#6E747C"
        surf = render_svg_surface(self.svg_template, icon_color, icon_sz, scale_factor=sf)
        if surf is not None:
            self.img.set_from_surface(surf)
        else:
            pix = render_svg_pixbuf(self.svg_template, icon_color, icon_sz)
            if pix:
                self.img.set_from_pixbuf(pix)
        self.queue_draw()

    def update_scale(self, scale):
        self._scale = scale
        icon_sz = max(18, int(21 * scale))
        sf = _get_ui_scale_factor(self)
        icon_color = "#FFFFFF" if (self._active and not self.is_action) else ("#A0AAB6" if get_svg_icon_color() == "#A0AAB6" else "#6E747C")
        surf = render_svg_surface(self.svg_template, icon_color, icon_sz, scale_factor=sf)
        if surf is not None:
            self.img.set_from_surface(surf)
        else:
            pix = render_svg_pixbuf(self.svg_template, icon_color, icon_sz)
            if pix:
                self.img.set_from_pixbuf(pix)
        self.set_size_request(int(48 * scale), int(58 * scale))


class NodeBubbleToolTip:
    """对标 dekisugiwin NodeBubbleToolTip 的指针穿透式 Cairo 悬浮气泡单例"""
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = NodeBubbleToolTip()
        return cls._instance

    def __init__(self):
        self._overlay = None
        self._da = Gtk.DrawingArea()
        self._da.set_can_focus(False)
        self._da.set_halign(Gtk.Align.FILL)
        self._da.set_valign(Gtk.Align.FILL)
        self._da.set_hexpand(True)
        self._da.set_vexpand(True)
        self._da.connect("realize", self._on_realize)
        self._da.connect("size-allocate", lambda *_: self._da.queue_draw() if self._visible else None)
        self._da.connect("draw", self._on_draw)

        self._font_desc = Pango.FontDescription.from_string(
            "Noto Sans, Noto Sans CJK SC, Microsoft YaHei UI, Segoe UI 8.5"
        )
        self._pad_x = 9
        self._pad_y = 5
        self._badge_sz = 13
        self._badge_gap = 6
        self._arrow_h = 5
        self._arrow_w = 10
        self._radius = 6
        self._sh_l = 4
        self._sh_r = 4
        self._sh_t = 2
        self._sh_b = 5

        self.current_card = None
        self._tip_text = ""
        self._badge_pixbuf = None
        self._layout = None
        self._visible = False
        self._bx = 0.0
        self._by = 0.0
        self._card_cx = 0.0
        self._bubble_w = 0.0
        self._bubble_h = 0.0
        self._is_above = True
        self._arrow_cx = 20.0
        self._guard_timer_id = None

    def _on_realize(self, widget):
        try:
            widget.input_shape_combine_region(cairo.Region())
        except Exception:
            pass
        try:
            win = widget.get_window()
            if win is not None:
                win.set_pass_through(True)
        except Exception:
            pass

    def attach_to_overlay(self, overlay):
        if overlay is None:
            return
        if self._overlay is overlay:
            if not self._da.get_visible():
                self._da.show()
            return
        parent = self._da.get_parent()
        if parent is not None:
            parent.remove(self._da)
        overlay.add_overlay(self._da)
        overlay.set_overlay_pass_through(self._da, True)
        self._da.show()
        self._overlay = overlay

    def _attach_to_overlay(self, overlay):
        self.attach_to_overlay(overlay)

    def _ensure_guard_timer(self):
        if self._guard_timer_id:
            return

        def _tick():
            card = self.current_card
            if not card or not self._visible:
                self._guard_timer_id = None
                return False
            if (
                not card.get_mapped()
                or not card.get_visible()
                or not getattr(card, "_hover", False)
            ):
                self._guard_timer_id = None
                self.hide_tip()
                return False
            return True

        self._guard_timer_id = GLib.timeout_add(200, _tick)

    def show_for_card(self, card, node_name, node_type):
        if is_game_mode_active():
            return
        if not card or not card.get_visible() or not card.get_mapped() or not node_name:
            self.hide_tip()
            return

        toplevel = card.get_toplevel()
        overlay = getattr(toplevel, "overlay", None)
        if overlay is None:
            return

        clean_name = NodeBadgeEngine.clean_node_name(node_name) or node_name

        if (
            self._visible
            and self.current_card == card
            and self._tip_text == clean_name
            and self._overlay is overlay
        ):
            return

        self.attach_to_overlay(overlay)

        pb = None
        if hasattr(card, "badge") and card.badge is not None:
            try:
                cand = card.badge.get_pixbuf()
                if cand is not None and cand.get_width() <= 16 and cand.get_height() <= 16:
                    pb = cand
            except Exception:
                pb = None
        if pb is None:
            kind = NodeBadgeEngine.detect_kind(node_name, node_type)
            pb = get_badge_pixbuf(kind, self._badge_sz)

        layout = overlay.create_pango_layout(clean_name)
        layout.set_font_description(self._font_desc)
        ink, log = layout.get_pixel_extents()
        tw = max(log.width, ink.x + ink.width) + 2
        th = max(log.height, ink.y + ink.height)

        ov_alloc = overlay.get_allocation()
        ov_w = max(200, ov_alloc.width)
        ov_h = max(100, ov_alloc.height)

        pad_x = self._pad_x
        pad_y = self._pad_y
        badge_sz = self._badge_sz
        badge_gap = self._badge_gap
        arrow_h = self._arrow_h
        arrow_w = self._arrow_w
        radius = self._radius
        sh_l, sh_r, sh_t, sh_b = self._sh_l, self._sh_r, self._sh_t, self._sh_b

        icon_block = (badge_sz + badge_gap) if pb is not None else 0
        max_bubble_w = max(80, ov_w - (sh_l + sh_r + 8))
        bubble_w = pad_x + icon_block + tw + pad_x
        if bubble_w > max_bubble_w:
            avail_tw = max(20, max_bubble_w - (pad_x + icon_block + pad_x))
            layout.set_ellipsize(Pango.EllipsizeMode.END)
            layout.set_width(avail_tw * Pango.SCALE)
            ink, log = layout.get_pixel_extents()
            tw = max(log.width, ink.x + ink.width) + 2
            th = max(log.height, ink.y + ink.height)
            bubble_w = min(max_bubble_w, pad_x + icon_block + tw + pad_x)

        bubble_w = float(max(bubble_w, arrow_w + 20))
        bubble_h = float(max(th, badge_sz if pb is not None else 0) + pad_y * 2)

        coords = card.translate_coordinates(overlay, 0, 0)
        if not coords:
            self.hide_tip()
            return
        card_x, card_y = coords
        card_alloc = card.get_allocation()
        card_cx = card_x + card_alloc.width / 2.0

        min_bx = float(sh_l + 2)
        max_bx = max(min_bx, float(ov_w) - bubble_w - float(sh_r + 2))
        bx = max(min_bx, min(max_bx, card_cx - bubble_w / 2.0))

        min_by = float(sh_t + 2)
        by = card_y - (bubble_h + arrow_h) - 2.0
        is_above = True
        if by < min_by:
            by = card_y + card_alloc.height + 2.0
            is_above = False
        max_by = max(min_by, float(ov_h) - (bubble_h + arrow_h) - float(sh_b + 2))
        by = max(min_by, min(max_by, by))

        arrow_cx = max(
            radius + arrow_w / 2.0 + 3.0,
            min(bubble_w - radius - arrow_w / 2.0 - 3.0, card_cx - bx),
        )

        self.current_card = card
        self._tip_text = clean_name
        self._badge_pixbuf = pb
        self._layout = layout
        self._bx = float(bx)
        self._by = float(by)
        self._card_cx = float(card_cx)
        self._bubble_w = float(bubble_w)
        self._bubble_h = float(bubble_h)
        self._is_above = is_above
        self._arrow_cx = float(arrow_cx)
        self._visible = True

        self._da.queue_draw()
        self._ensure_guard_timer()

    def _trace_bubble_path(self, cr, x0, y0):
        w = float(self._bubble_w)
        h = float(self._bubble_h)
        r = float(self._radius)
        aw = float(self._arrow_w)
        ah = float(self._arrow_h)
        acx = float(self._arrow_cx)
        yb = y0 + h

        cr.new_path()
        if self._is_above:
            tip_y = yb + ah
            cr.move_to(x0 + r, y0)
            cr.arc(x0 + w - r, y0 + r, r, -math.pi / 2.0, 0.0)
            cr.arc(x0 + w - r, yb - r, r, 0.0, math.pi / 2.0)
            cr.line_to(x0 + acx + aw / 2.0, yb)
            cr.line_to(x0 + acx, tip_y)
            cr.line_to(x0 + acx - aw / 2.0, yb)
            cr.arc(x0 + r, yb - r, r, math.pi / 2.0, math.pi)
            cr.arc(x0 + r, y0 + r, r, math.pi, 1.5 * math.pi)
        else:
            tip_y = y0 - ah
            cr.move_to(x0 + r, y0)
            cr.line_to(x0 + acx - aw / 2.0, y0)
            cr.line_to(x0 + acx, tip_y)
            cr.line_to(x0 + acx + aw / 2.0, y0)
            cr.arc(x0 + w - r, y0 + r, r, -math.pi / 2.0, 0.0)
            cr.arc(x0 + w - r, yb - r, r, 0.0, math.pi / 2.0)
            cr.arc(x0 + r, yb - r, r, math.pi / 2.0, math.pi)
            cr.arc(x0 + r, y0 + r, r, math.pi, 1.5 * math.pi)
        cr.close_path()

    def _on_draw(self, widget, cr):
        if not self._visible or not self.current_card or self._bubble_w <= 0 or self._bubble_h <= 0:
            return False

        if self._layout is not None:
            PangoCairo.update_layout(cr, self._layout)
            ink, log = self._layout.get_pixel_extents()
            if self._layout.get_width() < 0:
                icon_block = (self._badge_sz + self._badge_gap) if self._badge_pixbuf is not None else 0
                tw_cr = max(log.width, ink.x + ink.width) + 2
                needed_w = float(self._pad_x + icon_block + tw_cr + self._pad_x)
                if needed_w > self._bubble_w:
                    alloc_w = widget.get_allocated_width()
                    if alloc_w <= 1 and self._overlay is not None:
                        alloc_w = self._overlay.get_allocated_width()
                    max_w = max(80.0, float(alloc_w) - (self._sh_l + self._sh_r + 8)) if alloc_w > 1 else needed_w
                    self._bubble_w = float(min(max_w, needed_w))
                    if alloc_w > 1:
                        min_bx = float(self._sh_l + 2)
                        max_bx = max(min_bx, float(alloc_w) - self._bubble_w - float(self._sh_r + 2))
                        self._bx = max(min_bx, min(max_bx, self._card_cx - self._bubble_w / 2.0))
                    r_c = float(self._radius)
                    aw_c = float(self._arrow_w)
                    self._arrow_cx = max(
                        r_c + aw_c / 2.0 + 3.0,
                        min(self._bubble_w - r_c - aw_c / 2.0 - 3.0, self._card_cx - self._bx),
                    )

        x0 = float(round(self._bx)) + 0.5
        y0 = float(round(self._by + (0 if self._is_above else self._arrow_h))) + 0.5

        cr.save()
        # Subtle 2-pass drop shadow
        for dy, alpha in ((3.0, 0.04), (2.0, 0.08)):
            self._trace_bubble_path(cr, x0, y0 + dy)
            cr.set_source_rgba(0.0, 0.0, 0.0, alpha)
            cr.fill()

        # Bubble body fill & 1px crisp border
        self._trace_bubble_path(cr, x0, y0)
        cr.set_source_rgb(*_hex_to_rgb("#FAF8F5"))
        cr.fill_preserve()
        cr.set_source_rgb(*_hex_to_rgb("#D8D4C8"))
        cr.set_line_width(1.0)
        cr.stroke()

        # Badge & text centered inside bubble body
        cur_x = x0 + self._pad_x
        if self._badge_pixbuf is not None:
            bh = self._badge_pixbuf.get_height()
            by_img = y0 + (self._bubble_h - bh) / 2.0
            Gdk.cairo_set_source_pixbuf(cr, self._badge_pixbuf, cur_x, by_img)
            cr.paint()
            cur_x += self._badge_sz + self._badge_gap

        if self._layout is not None:
            _, th = self._layout.get_pixel_size()
            ty = y0 + (self._bubble_h - th) / 2.0
            cr.move_to(cur_x, ty)
            cr.set_source_rgb(*_hex_to_rgb("#2D3339"))
            PangoCairo.show_layout(cr, self._layout)

        cr.restore()
        return False

    def hide_tip(self):
        if self._guard_timer_id:
            try:
                GLib.source_remove(self._guard_timer_id)
            except Exception:
                pass
            self._guard_timer_id = None
        self.current_card = None
        self._tip_text = ""
        self._layout = None
        if self._visible:
            self._visible = False
            if self._da.get_mapped():
                self._da.queue_draw()

    def is_visible_for(self, card):
        return self._visible and self.current_card == card

    def is_visible(self):
        return self._visible and self.current_card is not None


class ProxyNodeCard(Gtk.Button):
    def __init__(self, node_name, node_type="URLTEST", delay_text="--", is_active=False, on_select=None, on_delay_click=None, icon_url=None):
        super().__init__()
        self.node_name = node_name
        self.cleaned_name = NodeBadgeEngine.clean_node_name(node_name)
        self.node_type = NodeBadgeEngine.get_node_type(node_name, node_type)
        self.delay_text = delay_text
        self.is_active = is_active
        self.on_select = on_select
        self.on_delay_click = on_delay_click

        self._hover = False
        self._delay_hover = False
        self._hover_timer_id = None
        self._destroyed = False
        self.connect("destroy", lambda *_: setattr(self, "_destroyed", True))

        self.set_can_focus(True)
        self.set_focus_on_click(True)
        self.get_style_context().add_class("proxy-node-card")
        if is_active:
            self.get_style_context().add_class("proxy-node-card-active")

        self.set_size_request(92, 44)
        self.set_hexpand(True)
        # 禁用系统默认 Tooltip，由对标 dekisugiwin 的 NodeBubbleToolTip 接管截断悬浮气泡
        self.set_has_tooltip(False)

        self.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK |
            Gdk.EventMask.ENTER_NOTIFY_MASK |
            Gdk.EventMask.LEAVE_NOTIFY_MASK
        )

        card_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        card_box.set_valign(Gtk.Align.CENTER)

        # Row 1: Badge + Name
        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        row1.set_valign(Gtk.Align.CENTER)

        kind = NodeBadgeEngine.detect_kind(self.node_name, self.node_type)
        self.badge = BadgeWidget(kind=kind, size=14, icon_url=icon_url, icon_name=self.node_name)
        self.badge.set_valign(Gtk.Align.CENTER)
        row1.pack_start(self.badge, False, False, 0)

        self.lbl_name = Gtk.Label(label=self.cleaned_name)
        self.lbl_name.get_style_context().add_class("proxy-node-name")
        self.lbl_name.set_ellipsize(Pango.EllipsizeMode.END)
        self.lbl_name.set_width_chars(1)
        self.lbl_name.set_max_width_chars(1)
        self.lbl_name.set_xalign(0.0)
        row1.pack_start(self.lbl_name, True, True, 0)

        card_box.pack_start(row1, False, False, 0)

        # Row 2: Protocol + Delay Pill
        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        row2.set_valign(Gtk.Align.CENTER)

        self.lbl_type = Gtk.Label(label=self.node_type)
        self.lbl_type.get_style_context().add_class("proxy-node-type-label")
        self.lbl_type.set_ellipsize(Pango.EllipsizeMode.END)
        self.lbl_type.set_width_chars(1)
        self.lbl_type.set_max_width_chars(1)
        self.lbl_type.set_xalign(0.0)
        row2.pack_start(self.lbl_type, True, True, 0)

        self.delay_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.delay_box.get_style_context().add_class("delay-pill")
        self.delay_box.set_valign(Gtk.Align.CENTER)
        self.lbl_delay = Gtk.Label(label=self.delay_text)
        self.lbl_delay.set_xalign(0.5)
        self.lbl_delay.set_halign(Gtk.Align.CENTER)
        self.lbl_delay.set_valign(Gtk.Align.CENTER)
        if is_game_mode_active():
            self.lbl_delay.set_margin_start(2)
            self.lbl_delay.set_margin_end(2)
            self.lbl_delay.set_margin_top(1)
            self.lbl_delay.set_margin_bottom(1)
        self.delay_box.pack_start(self.lbl_delay, True, True, 0)
        row2.pack_start(self.delay_box, False, False, 0)

        card_box.pack_start(row2, False, False, 0)
        self.add(card_box)

        self.connect("button-press-event", self._on_button_press)
        self.connect("clicked", self._on_card_click)
        self.connect("enter-notify-event", self._on_enter_notify)
        self.connect("leave-notify-event", self._on_leave_notify)
        self.connect("motion-notify-event", self._on_motion_notify)
        self.set_delay(self.delay_text)

    def is_text_truncated(self):
        """1:1 对标 dekisugiwin IsTextTruncated 动态排版测量"""
        if not self.node_name:
            return False
        try:
            layout = self.lbl_name.get_layout()
            if layout is not None and layout.is_ellipsized():
                return True
            layout_copy = layout.copy()
            layout_copy.set_width(-1)
            tw, _ = layout_copy.get_pixel_size()
            lw = self.lbl_name.get_allocation().width
            if lw > 1:
                return tw > lw
            card_w = self.get_allocation().width
            if card_w <= 1:
                card_w = 108
            return tw > (card_w - 30)
        except Exception:
            return False

    def _is_delay_hit(self, event_x, event_y):
        """检测鼠标位置是否落入右下角测速胶囊区域"""
        coords = self.delay_box.translate_coordinates(self, 0, 0)
        if coords:
            bx, by = coords
            alloc = self.delay_box.get_allocation()
            return (bx - 1) <= event_x <= (bx + alloc.width + 1) and (by - 1) <= event_y <= (by + alloc.height + 1)
        return False

    def _trigger_hover_timer(self, interval=60, restart=False):
        if is_game_mode_active():
            return
        if self._hover_timer_id:
            if not restart:
                return
            GLib.source_remove(self._hover_timer_id)
            self._hover_timer_id = None

        def _fire():
            self._hover_timer_id = None
            if not self.get_visible() or not self.get_mapped() or not self._hover:
                return False
            if self._delay_hover:
                if NodeBubbleToolTip.get_instance().current_card == self:
                    NodeBubbleToolTip.get_instance().hide_tip()
                return False
            if self.is_text_truncated():
                NodeBubbleToolTip.get_instance().show_for_card(self, self.node_name, self.node_type)
            else:
                if NodeBubbleToolTip.get_instance().current_card == self:
                    NodeBubbleToolTip.get_instance().hide_tip()
            return False

        self._hover_timer_id = GLib.timeout_add(interval, _fire)

    def _on_enter_notify(self, widget, event):
        ProxyNodeCard._current_hovered_card = self
        if is_game_mode_active():
            return False
        hit = self._is_delay_hit(event.x, event.y)
        self._hover = True
        self._delay_hover = hit
        if hit:
            if NodeBubbleToolTip.get_instance().current_card == self:
                NodeBubbleToolTip.get_instance().hide_tip()
        elif self.is_text_truncated():
            self._trigger_hover_timer(60, restart=True)
        return False

    def _on_leave_notify(self, widget, event):
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        if getattr(ProxyNodeCard, '_current_hovered_card', None) == self:
            ProxyNodeCard._current_hovered_card = None
        if is_game_mode_active():
            return False
        self._hover = False
        self._delay_hover = False
        if self._hover_timer_id:
            GLib.source_remove(self._hover_timer_id)
            self._hover_timer_id = None
        if NodeBubbleToolTip.get_instance().current_card == self:
            NodeBubbleToolTip.get_instance().hide_tip()
        return False

    def _on_motion_notify(self, widget, event):
        if is_game_mode_active():
            return False
        self._hover = True
        ProxyNodeCard._current_hovered_card = self
        hit = self._is_delay_hit(event.x, event.y)
        if hit != self._delay_hover:
            self._delay_hover = hit
            if hit:
                if self._hover_timer_id:
                    GLib.source_remove(self._hover_timer_id)
                    self._hover_timer_id = None
                if NodeBubbleToolTip.get_instance().current_card == self:
                    NodeBubbleToolTip.get_instance().hide_tip()
            elif self.is_text_truncated() and not NodeBubbleToolTip.get_instance().is_visible_for(self):
                self._trigger_hover_timer(60, restart=True)
        elif not hit and not NodeBubbleToolTip.get_instance().is_visible_for(self) and not self._hover_timer_id and self.is_text_truncated():
            self._trigger_hover_timer(60, restart=False)
        return False

    def _on_button_press(self, widget, event):
        NodeBubbleToolTip.get_instance().hide_tip()
        if event.button == 1:
            self.grab_focus()
            if self._is_delay_hit(event.x, event.y):
                if self.on_delay_click:
                    self.on_delay_click(self)
                return True  # 拦截点击，独立测速，不触发节点选择
        return False

    def _on_card_click(self, widget):
        NodeBubbleToolTip.get_instance().hide_tip()
        self.grab_focus()
        if self.on_select:
            self.on_select(self)

    def set_active_state(self, active):
        if self.is_active != active:
            self.is_active = active
            ctx = self.get_style_context()
            if active:
                ctx.add_class("proxy-node-card-active")
            else:
                ctx.remove_class("proxy-node-card-active")
            self.queue_draw()
            if self._hover and not self._delay_hover:
                if self.is_text_truncated():
                    self._trigger_hover_timer(60, restart=True)
                else:
                    if NodeBubbleToolTip.get_instance().current_card == self:
                        NodeBubbleToolTip.get_instance().hide_tip()

    def set_delay(self, text):
        self.delay_text = text or "--"
        self.lbl_delay.set_text(self.delay_text)
        ctx = self.delay_box.get_style_context()
        for cls in ("delay-good", "delay-medium", "delay-bad", "delay-testing"):
            ctx.remove_class(cls)
        t = self.delay_text.strip()
        if t == "...":
            ctx.add_class("delay-testing")
        elif t.lower() == "timeout":
            ctx.add_class("delay-bad")
        else:
            m = re.search(r'(\d+)\s*ms', t, re.IGNORECASE)
            if m:
                ms = int(m.group(1))
                if ms < 120:
                    ctx.add_class("delay-good")
                elif ms < 300:
                    ctx.add_class("delay-medium")
                else:
                    ctx.add_class("delay-bad")

    def set_node_type(self, node_type):
        self.node_type = node_type.upper()
        self.lbl_type.set_text(self.node_type)


class ProxyGroupHeaderCard(Gtk.Box):
    def __init__(self, group_name, group_type="SELECTOR", active_node="--", delay_text=None, on_speed_test=None, on_toggle=None, icon_url=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.group_name = group_name
        self.group_type = group_type
        self.active_node = active_node
        self.is_expanded = False
        self.on_speed_test = on_speed_test
        self.on_toggle = on_toggle
        self._destroyed = False
        self.connect("destroy", lambda *_: setattr(self, "_destroyed", True))
        
        is_gm = is_game_mode_active()
        self.get_style_context().add_class("proxy-group-card")
        
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6 if is_gm else 5)
        header_box.get_style_context().add_class("proxy-group-header")
        header_box.set_valign(Gtk.Align.CENTER)
        
        # 1. 可点击的信息区域 (徽标、组名、类型、活跃节点摘要) - 原生按钮支持触控点按与手柄聚焦
        self.btn_header = Gtk.Button()
        self.btn_header.get_style_context().add_class("group-header-btn")
        self.btn_header.set_can_focus(True)
        self.btn_header.set_focus_on_click(True)
        self.btn_header._group_card = self
        self.btn_header.set_valign(Gtk.Align.CENTER)
        
        info_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        info_box.set_valign(Gtk.Align.CENTER)
        
        kind = NodeBadgeEngine.detect_kind(group_name, group_type)
        badge = BadgeWidget(kind=kind, size=16, icon_url=icon_url, icon_name=group_name)
        badge.set_valign(Gtk.Align.CENTER)
        info_box.pack_start(badge, False, False, 0)
        
        lbl_gname = Gtk.Label(label=group_name)
        lbl_gname.get_style_context().add_class("proxy-group-title")
        lbl_gname.set_ellipsize(Pango.EllipsizeMode.END)
        lbl_gname.set_width_chars(1)
        lbl_gname.set_max_width_chars(11)
        info_box.pack_start(lbl_gname, False, False, 0)
        
        lbl_type = Gtk.Label(label=group_type)
        lbl_type.get_style_context().add_class("proxy-type-badge")
        lbl_type.set_valign(Gtk.Align.CENTER)
        info_box.pack_start(lbl_type, False, False, 0)
        
        spacer = Gtk.Box()
        info_box.pack_start(spacer, True, True, 0)
        
        self.node_summary_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.node_summary_box.set_valign(Gtk.Align.CENTER)
        
        node_kind = NodeBadgeEngine.detect_kind(active_node)
        self.node_badge = BadgeWidget(kind=node_kind, size=12, icon_name=active_node)
        self.node_badge.set_valign(Gtk.Align.CENTER)
        self.node_summary_box.pack_start(self.node_badge, False, False, 0)
        
        cleaned = NodeBadgeEngine.clean_node_name(active_node)
        self.lbl_active_node = Gtk.Label(label=cleaned)
        self.lbl_active_node.get_style_context().add_class("proxy-group-active-node")
        self.lbl_active_node.set_ellipsize(Pango.EllipsizeMode.END)
        self.lbl_active_node.set_width_chars(1)
        self.lbl_active_node.set_max_width_chars(8 if is_gm else 14)
        self.node_summary_box.pack_start(self.lbl_active_node, False, False, 0)
        
        info_box.pack_start(self.node_summary_box, False, False, 0)
        self.btn_header.add(info_box)
        self.btn_header._header_role = 'header'
        def _on_btn_header_clicked(_b):
            self.btn_header.grab_focus()
            if on_toggle:
                on_toggle(self)
        self.btn_header.connect("clicked", _on_btn_header_clicked)
        header_box.pack_start(self.btn_header, True, True, 0)
        
        mini_sz = 26 if is_gm else 24
        mini_icon_sz = 13 if is_gm else 12

        # 2. 独立测速按钮 (位于 btn_header 外部，互不干扰)
        self.btn_speed = Gtk.Button()
        self.btn_speed.get_style_context().add_class("mini-action-btn")
        self.btn_speed.set_valign(Gtk.Align.CENTER)
        self.btn_speed.set_size_request(mini_sz, mini_sz)
        self.btn_speed.set_can_focus(True)
        self.btn_speed.set_focus_on_click(True)
        self.btn_speed._group_card = self
        self.btn_speed._header_role = 'speed'
        surf_speed = render_svg_surface(SVG_LIGHTNING, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_speed))
        if surf_speed:
            self.btn_speed.set_image(Gtk.Image.new_from_surface(surf_speed))
        def _on_btn_speed_clicked(_b):
            self.btn_speed.grab_focus()
            if on_speed_test:
                on_speed_test(self)
        self.btn_speed.connect("clicked", _on_btn_speed_clicked)
        header_box.pack_start(self.btn_speed, False, False, 0)
        
        # 3. 独立折叠切换按钮
        self.btn_toggle = Gtk.Button()
        self.btn_toggle.get_style_context().add_class("mini-action-btn")
        self.btn_toggle.set_valign(Gtk.Align.CENTER)
        self.btn_toggle.set_size_request(mini_sz, mini_sz)
        self.btn_toggle.set_can_focus(True)
        self.btn_toggle.set_focus_on_click(True)
        self.btn_toggle._group_card = self
        self.btn_toggle._header_role = 'toggle'
        surf_down = render_svg_surface(SVG_CHEVRON_DOWN, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
        if surf_down:
            self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf_down))
        def _on_btn_toggle_clicked(_b):
            self.btn_toggle.grab_focus()
            if on_toggle:
                on_toggle(self)
        self.btn_toggle.connect("clicked", _on_btn_toggle_clicked)
        header_box.pack_start(self.btn_toggle, False, False, 0)
        
        self.pack_start(header_box, False, False, 0)
        
        self._node_grid_map = {}
        self._node_cards_list = []
        self._max_row = 0
        
        self.grid_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.grid_container.get_style_context().add_class("proxy-group-grid-wrap")
        self.grid_container.set_margin_start(0)
        self.grid_container.set_margin_end(0)
        self.grid_container.set_margin_bottom(0)
        self.grid = Gtk.Grid()
        if is_gm:
            self.grid.set_margin_start(6)
            self.grid.set_margin_end(6)
            self.grid.set_margin_top(2)
            self.grid.set_margin_bottom(6)
            self.grid.set_column_spacing(5)
            self.grid.set_row_spacing(5)
        else:
            self.grid.set_margin_start(8)
            self.grid.set_margin_end(8)
            self.grid.set_margin_top(5)
            self.grid.set_margin_bottom(8)
            self.grid.set_column_spacing(8)
            self.grid.set_row_spacing(8)
        self.grid.set_column_homogeneous(True)
        self.grid.set_row_homogeneous(True)
        self.grid.set_hexpand(True)
        self.grid_container.pack_start(self.grid, True, True, 0)
        self.grid_container.set_no_show_all(True)
        self.grid_container.hide()
        self.pack_start(self.grid_container, True, True, 0)

    def _on_header_clicked(self, widget, event=None):
        if self.on_toggle:
            self.on_toggle(self)
        return True

    def set_active_node(self, node_name, delay=None):
        self.active_node = node_name
        cleaned = NodeBadgeEngine.clean_node_name(node_name)
        self.lbl_active_node.set_text(cleaned)
        node_kind = NodeBadgeEngine.detect_kind(node_name)
        self.node_badge.set_icon(node_kind, icon_name=node_name)

    def set_expanded(self, expanded):
        self.is_expanded = expanded
        ctx = self.get_style_context()
        mini_icon_sz = 13 if is_game_mode_active() else 12
        if expanded:
            ctx.add_class("proxy-group-card-expanded")
            surf = render_svg_surface(SVG_CHEVRON_UP, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
            if surf:
                self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf))
            self.grid_container.set_no_show_all(False)
            self.grid_container.show_all()
        else:
            ctx.remove_class("proxy-group-card-expanded")
            surf = render_svg_surface(SVG_CHEVRON_DOWN, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
            if surf:
                self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf))
            self.grid_container.set_no_show_all(True)
            self.grid_container.hide()


def extract_sorted_valid_groups(proxies):
    """Filter empty/hidden/COMPATIBLE-only groups, follow GLOBAL.all declaration order, and pin Main Proxy first."""
    if not isinstance(proxies, dict):
        return []
    valid_names = []
    for k, v in proxies.items():
        if not isinstance(v, dict):
            continue
        if k.upper() == "GLOBAL":
            continue
        if bool(v.get("hidden", False)):
            continue
        all_arr = v.get("all")
        if not isinstance(all_arr, list) or len(all_arr) == 0:
            continue
        if not any(obj is not None and str(obj).upper() != "COMPATIBLE" for obj in all_arr):
            continue
        valid_names.append(k)

    valid_set = set(valid_names)
    ordered = []
    seen = set()
    global_item = proxies.get("GLOBAL")
    if isinstance(global_item, dict) and isinstance(global_item.get("all"), list):
        for gn in global_item["all"]:
            if gn in valid_set and gn not in seen:
                ordered.append(gn)
                seen.add(gn)
    for rem in valid_names:
        if rem not in seen:
            ordered.append(rem)
            seen.add(rem)

    for primary_name in ("Main Proxy", "总模式"):
        if primary_name in seen:
            ordered = [primary_name] + [g for g in ordered if g != primary_name]
            break
    return ordered


def format_provider_update_time(updated_at_str):
    if not updated_at_str:
        return "Never"
    try:
        from datetime import datetime
        iso_str = updated_at_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_str).astimezone()
        if dt.year <= 1970:
            return "Never"
        now = datetime.now(dt.tzinfo)
        diff = (now - dt).total_seconds()
        time_exact = dt.strftime("%H:%M:%S")
        if 0 <= diff < 60:
            return f"Just now ({time_exact})"
        if diff < 3600:
            mins = max(1, int(diff // 60))
            return f"{mins}m ago ({time_exact})"
        if diff < 86400:
            hrs = max(1, int(diff // 3600))
            return f"{hrs}h ago ({time_exact})"
        return dt.strftime("%Y/%m/%d %H:%M")
    except Exception:
        return "Never"


def compute_provider_meta(pdata, fallback_entry=None):
    """Return (traffic_text, expire_text, traffic_ratio) matching the 5-case Used: N/A / Expires: N/A matrix."""
    from datetime import datetime
    proxies_list = pdata.get("proxies", []) if isinstance(pdata, dict) else []
    node_count = len(proxies_list)
    sub_info = (pdata.get("subscriptionInfo") or {}) if isinstance(pdata, dict) else {}
    try:
        upload = int(sub_info.get("Upload", 0) or 0)
        download = int(sub_info.get("Download", 0) or 0)
        total = int(sub_info.get("Total", 0) or 0)
        expire = int(sub_info.get("Expire", 0) or 0)
    except Exception:
        upload = download = total = expire = 0

    if (upload + download) <= 0 and total <= 0 and expire <= 0 and isinstance(fallback_entry, dict):
        upload = int(fallback_entry.get("Upload", 0) or 0)
        download = int(fallback_entry.get("Download", 0) or 0)
        total = int(fallback_entry.get("Total", 0) or 0)
        expire = int(fallback_entry.get("Expire", 0) or 0)

    used = upload + download
    if used > 0 or total > 0 or expire > 0:
        if total > 0:
            u_gb = round(used / (1024.0 ** 3), 2)
            one_tb = 1024.0 ** 4
            one_gb = 1024.0 ** 3
            t_str = f"{round(total / one_tb, 1)} TB" if total >= one_tb else f"{int(round(total / one_gb))} GB"
            traf_text = f"Used: {u_gb:.2f} GB / {t_str}"
            ratio = min(1.0, max(0.0, float(used) / float(total)))
        elif used > 0:
            u_gb = round(used / (1024.0 ** 3), 2)
            traf_text = f"Used: {u_gb:.2f} GB / Unlimited"
            ratio = 0.0
        else:
            traf_text = "Used: N/A"
            ratio = 0.0

        if expire > 0:
            try:
                exp_dt = datetime.fromtimestamp(expire)
                exp_text = f"Expires: {exp_dt.strftime('%Y/%m/%d')}"
            except Exception:
                exp_text = "Expires: Never"
        else:
            exp_text = "Expires: Never"
        return traf_text, exp_text, ratio

    if node_count > 0:
        return "Used: N/A", "Expires: N/A", 0.0
    return "Used: --", "Not configured", 0.0


class ProxyProviderCard(Gtk.Box):
    def __init__(self, provider_name, vehicle_type="HTTP", node_count=0, traffic_text="Used: N/A", traffic_ratio=0.0, expire_text="Expires: N/A", update_time="Never", on_healthcheck=None, on_update=None, on_toggle=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.provider_name = provider_name
        self.is_expanded = False
        self.on_healthcheck = on_healthcheck
        self.on_update = on_update
        self.on_toggle = on_toggle
        self._destroyed = False
        self.connect("destroy", lambda *_: setattr(self, "_destroyed", True))
        
        is_gm = is_game_mode_active()
        self.get_style_context().add_class("proxy-provider-card")
        
        # Row 1: 集合信息头 (btn_header 原生按钮支持触控与手柄聚焦高亮) + 操作按钮 (健康检查/更新/折叠)
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6 if is_gm else 4)
        header_box.set_valign(Gtk.Align.CENTER)
        
        self.btn_header = Gtk.Button()
        self.btn_header.get_style_context().add_class("group-header-btn")
        self.btn_header.set_can_focus(True)
        self.btn_header.set_focus_on_click(True)
        self.btn_header._group_card = self
        self.btn_header._header_role = 'header'
        self.btn_header.set_valign(Gtk.Align.CENTER)
        
        info_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        info_box.set_valign(Gtk.Align.CENTER)
        
        # 集合图标徽标
        badge = BadgeWidget(kind="clash", size=15)
        badge.set_valign(Gtk.Align.CENTER)
        info_box.pack_start(badge, False, False, 0)
        
        lbl_pname = Gtk.Label(label=provider_name)
        lbl_pname.get_style_context().add_class("proxy-group-title")
        lbl_pname.set_ellipsize(Pango.EllipsizeMode.END)
        info_box.pack_start(lbl_pname, False, False, 0)
        
        self.lbl_vtype = Gtk.Label(label=vehicle_type.upper())
        self.lbl_vtype.get_style_context().add_class("proxy-type-badge")
        self.lbl_vtype.set_valign(Gtk.Align.CENTER)
        info_box.pack_start(self.lbl_vtype, False, False, 0)
        
        spacer = Gtk.Box()
        info_box.pack_start(spacer, True, True, 0)
        
        self.lbl_header_summary = Gtk.Label(label=f"{node_count} nodes")
        self.lbl_header_summary.get_style_context().add_class("proxy-group-active-node")
        self.lbl_header_summary.set_valign(Gtk.Align.CENTER)
        info_box.pack_start(self.lbl_header_summary, False, False, 0)
        
        self.btn_header.add(info_box)
        def _on_btn_header_clicked(_b):
            self.btn_header.grab_focus()
            if on_toggle:
                on_toggle(self)
        self.btn_header.connect("clicked", _on_btn_header_clicked)
        header_box.pack_start(self.btn_header, True, True, 0)
        
        mini_sz = 26 if is_gm else 24
        mini_icon_sz = 13 if is_gm else 12

        # 独立按钮：健康检查 / 更新 / 折叠
        self.btn_hc = Gtk.Button()
        self.btn_hc.get_style_context().add_class("mini-action-btn")
        self.btn_hc.set_valign(Gtk.Align.CENTER)
        self.btn_hc.set_size_request(mini_sz, mini_sz)
        self.btn_hc.set_can_focus(True)
        self.btn_hc.set_focus_on_click(True)
        self.btn_hc._group_card = self
        self.btn_hc._header_role = 'hc'
        surf_lightning = render_svg_surface(SVG_LIGHTNING, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_hc))
        if surf_lightning:
            self.btn_hc.set_image(Gtk.Image.new_from_surface(surf_lightning))
        self.btn_hc.set_has_tooltip(False)
        if on_healthcheck:
            self.btn_hc.connect("clicked", lambda _: on_healthcheck(self))
        header_box.pack_start(self.btn_hc, False, False, 0)
        
        self.btn_up = Gtk.Button()
        self.btn_up.get_style_context().add_class("mini-action-btn")
        self.btn_up.set_valign(Gtk.Align.CENTER)
        self.btn_up.set_size_request(mini_sz, mini_sz)
        self.btn_up.set_can_focus(True)
        self.btn_up.set_focus_on_click(True)
        self.btn_up._group_card = self
        self.btn_up._header_role = 'up'
        surf_refresh = render_svg_surface(SVG_REFRESH, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_up))
        if surf_refresh:
            self.btn_up.set_image(Gtk.Image.new_from_surface(surf_refresh))
        self.btn_up.set_has_tooltip(False)
        if on_update:
            self.btn_up.connect("clicked", lambda _: on_update(self))
        header_box.pack_start(self.btn_up, False, False, 0)
        
        self.btn_toggle = Gtk.Button()
        self.btn_toggle.get_style_context().add_class("mini-action-btn")
        self.btn_toggle.set_valign(Gtk.Align.CENTER)
        self.btn_toggle.set_size_request(mini_sz, mini_sz)
        self.btn_toggle.set_can_focus(True)
        self.btn_toggle.set_focus_on_click(True)
        self.btn_toggle._group_card = self
        self.btn_toggle._header_role = 'toggle'
        surf_down = render_svg_surface(SVG_CHEVRON_DOWN, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
        if surf_down:
            self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf_down))
        self.btn_toggle.set_has_tooltip(False)
        if on_toggle:
            self.btn_toggle.connect("clicked", lambda _: on_toggle(self))
        header_box.pack_start(self.btn_toggle, False, False, 0)
        
        self.pack_start(header_box, False, False, 0)
        
        # Row 2: 更新时间与节点数 (对标 dekisugiwin)
        self.lbl_sub = Gtk.Label(label=f"Updated: {update_time}   ·   Nodes: {node_count}")
        self.lbl_sub.get_style_context().add_class("metric-label")
        self.lbl_sub.set_xalign(0.0)
        self.lbl_sub.set_ellipsize(Pango.EllipsizeMode.END)
        self.pack_start(self.lbl_sub, False, False, 0)
        
        # Row 3: 流量与到期
        mid_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.lbl_traf = Gtk.Label(label=traffic_text)
        self.lbl_traf.get_style_context().add_class("provider-traffic-label")
        self.lbl_traf.set_xalign(0.0)
        self.lbl_traf.set_ellipsize(Pango.EllipsizeMode.END)
        mid_box.pack_start(self.lbl_traf, False, False, 0)
        
        spacer2 = Gtk.Box()
        mid_box.pack_start(spacer2, True, True, 0)
        
        self.lbl_exp = Gtk.Label(label=expire_text)
        self.lbl_exp.get_style_context().add_class("provider-expire-label")
        self.lbl_exp.set_xalign(1.0)
        self.lbl_exp.set_ellipsize(Pango.EllipsizeMode.END)
        mid_box.pack_start(self.lbl_exp, False, False, 0)
        self.pack_start(mid_box, False, False, 0)
        
        # Row 4: 进度条
        self.progress = Gtk.ProgressBar()
        self.progress.get_style_context().add_class("provider-traffic-bar")
        self._apply_traffic_bar_style(traffic_ratio)
        self.pack_start(self.progress, False, False, 0)
        
        self.grid_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.grid_container.get_style_context().add_class("proxy-group-grid-wrap")
        self.grid_container.set_margin_top(6)
        self.grid = Gtk.Grid()
        if is_gm:
            self.grid.set_column_spacing(5)
            self.grid.set_row_spacing(5)
        else:
            self.grid.set_column_spacing(8)
            self.grid.set_row_spacing(8)
            self.grid.set_margin_bottom(2)
        self.grid.set_column_homogeneous(True)
        self.grid.set_row_homogeneous(True)
        self.grid.set_hexpand(True)
        self.grid_container.pack_start(self.grid, True, True, 0)
        self.grid_container.set_no_show_all(True)
        self.grid_container.hide()
        self.pack_start(self.grid_container, True, True, 0)

    def on_speed_test(self, _card=None):
        if self.on_healthcheck:
            self.on_healthcheck(self)

    def _apply_traffic_bar_style(self, traffic_ratio):
        r = max(0.0, min(1.0, float(traffic_ratio)))
        self.progress.set_fraction(r)
        pctx = self.progress.get_style_context()
        if r > 0.85:
            pctx.add_class("provider-traffic-bar-high")
        else:
            pctx.remove_class("provider-traffic-bar-high")

    def update_info(self, vehicle_type="HTTP", node_count=0, traffic_text="Used: N/A", traffic_ratio=0.0, expire_text="Expires: N/A", update_time="Never"):
        self.lbl_vtype.set_text(vehicle_type.upper())
        if hasattr(self, 'lbl_header_summary'):
            self.lbl_header_summary.set_text(f"{node_count} nodes")
        self.lbl_sub.set_text(f"Updated: {update_time}   ·   Nodes: {node_count}")
        self.lbl_traf.set_text(traffic_text)
        self.lbl_exp.set_text(expire_text)
        self._apply_traffic_bar_style(traffic_ratio)

    def set_expanded(self, expanded):
        self.is_expanded = expanded
        ctx = self.get_style_context()
        mini_icon_sz = 13 if is_game_mode_active() else 12
        if expanded:
            ctx.add_class("proxy-provider-card-expanded")
            surf = render_svg_surface(SVG_CHEVRON_UP, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
            if surf:
                self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf))
            self.grid_container.set_no_show_all(False)
            self.grid_container.show_all()
        else:
            ctx.remove_class("proxy-provider-card-expanded")
            surf = render_svg_surface(SVG_CHEVRON_DOWN, get_svg_icon_color(), mini_icon_sz, scale_factor=_get_ui_scale_factor(self.btn_toggle))
            if surf:
                self.btn_toggle.set_image(Gtk.Image.new_from_surface(surf))
            self.grid_container.set_no_show_all(True)
            self.grid_container.hide()
