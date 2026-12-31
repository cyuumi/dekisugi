"""GTK3, Cairo, and AppIndicator3/AyatanaAppIndicator3 runtime bindings."""

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GLib, Pango, PangoCairo, Gio, GdkPixbuf

try:
    gi.require_version("GtkSource", "3.0")
    from gi.repository import GtkSource
    HAS_GTKSOURCE = True
except (ValueError, ImportError):
    GtkSource = None
    HAS_GTKSOURCE = False

HAS_APPINDICATOR = False
appindicator = None
for _ind_ns in ("AppIndicator3", "AyatanaAppIndicator3"):
    try:
        gi.require_version(_ind_ns, "0.1")
        if _ind_ns == "AppIndicator3":
            from gi.repository import AppIndicator3 as appindicator
        else:
            from gi.repository import AyatanaAppIndicator3 as appindicator
        HAS_APPINDICATOR = True
        break
    except (ValueError, ImportError):
        continue
