"""Dekisugi UI mixin: GameModeMixin."""

import os
import re
import subprocess
import sys
import time

from dekisugi_app.common.constants import (
    BASE_DIR,
    LOG_DIR,
    MAIN_SCRIPT,
    WEB_PORT,
    _T,
    _clean_subprocess_env,
)
from dekisugi_app.common.system_linux import get_local_ip
from dekisugi_app.ui.gtk_compat import GLib, Gdk, Gtk, cairo
from dekisugi_app.ui.widgets import ProxyGroupHeaderCard, ProxyNodeCard, ProxyProviderCard, make_boxed_btn_image

class GameModeMixin:
    def _log_hotplug(self, msg):
        try:
            import time
            os.makedirs(LOG_DIR, exist_ok=True)
            log_file = os.path.join(LOG_DIR, "hotplug_debug.log")
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            line = f"[{ts}] {msg}\n"
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(line)
            print(f"[ScreenHotplug] {msg}")
        except Exception:
            pass


    def _detect_active_resolution(self):
        """综合 DRM 物理显卡接口 (真实 EDID/连接/启用状态)、XRandR 与 GDK 监视器，权威识别当前生效的物理屏幕分辨率"""
        import re, subprocess, glob

        # 1. 优先从 Linux DRM 硬件层探查（最真实、最不受 Xwayland 缓存干扰）
        ext_enabled = None
        ext_connected = None
        builtin_enabled = None
        builtin_connected = None
        try:
            for p in sorted(glob.glob('/sys/class/drm/card*-*')):
                name = os.path.basename(p)
                st_file = os.path.join(p, 'status')
                en_file = os.path.join(p, 'enabled')
                modes_file = os.path.join(p, 'modes')
                edid_file = os.path.join(p, 'edid')

                status = open(st_file).read().strip() if os.path.exists(st_file) else ''
                enabled = open(en_file).read().strip() if os.path.exists(en_file) else ''
                mode = ''
                if os.path.exists(modes_file):
                    lines = open(modes_file).read().splitlines()
                    if lines:
                        mode = lines[0]
                edid_len = 0
                if os.path.exists(edid_file):
                    try:
                        with open(edid_file, 'rb') as ef:
                            edid_len = len(ef.read())
                    except Exception:
                        pass

                m_dim = None
                if mode and 'x' in mode:
                    parts = mode.split('x')
                    try:
                        m_dim = (int(parts[0]), int(parts[1]))
                    except Exception:
                        pass

                if 'eDP' in name:
                    if status == 'connected' and m_dim:
                        item = (m_dim[0], m_dim[1], f'{name}:{enabled}:{status}')
                        if enabled == 'enabled':
                            builtin_enabled = item
                        else:
                            builtin_connected = item
                else:
                    if status == 'connected' and edid_len > 0 and m_dim:
                        item = (m_dim[0], m_dim[1], f'{name}:{enabled}:{status}')
                        if enabled == 'enabled':
                            ext_enabled = item
                        else:
                            ext_connected = item

            if ext_enabled:
                return (ext_enabled[0], ext_enabled[1], f'drm_ext({ext_enabled[2]})')
            if builtin_enabled:
                return (builtin_enabled[0], builtin_enabled[1], f'drm_builtin({builtin_enabled[2]})')
            if ext_connected:
                return (ext_connected[0], ext_connected[1], f'drm_ext({ext_connected[2]})')
            if builtin_connected:
                return (builtin_connected[0], builtin_connected[1], f'drm_builtin({builtin_connected[2]})')
        except Exception:
            pass

        # 2. 备选：从 XRandR 获取
        try:
            w, h = self._get_xrandr_current_size()
            if w > 0 and h > 0:
                return (w, h, 'xrandr')
        except Exception:
            pass

        # 3. 备选：从 GDK 监视器获取
        try:
            display = Gdk.Display.get_default()
            if display:
                n_mons = display.get_n_monitors() if hasattr(display, 'get_n_monitors') else 0
                mon = display.get_primary_monitor() or (display.get_monitor(0) if n_mons > 0 else None)
                if mon:
                    geom = mon.get_geometry()
                    if geom.width > 0 and geom.height > 0:
                        return (geom.width, geom.height, 'gdk')
        except Exception:
            pass

        return (1920, 1200, 'fallback')


    def _get_display_signature(self):
        """纯 DRM 物理显示器硬件指纹 (连接/启用/主模式/EDID长度)，无子进程且不受自身 Xwayland resize 反向触发"""
        import glob

        drm_state = []
        for p in sorted(glob.glob('/sys/class/drm/card*-*')):
            name = os.path.basename(p)
            def r(fn):
                f = os.path.join(p, fn)
                if not os.path.exists(f):
                    return ''
                try:
                    with open(f, 'r', errors='ignore') as fp:
                        return fp.read().strip()
                except Exception:
                    return ''
            edid_f = os.path.join(p, 'edid')
            edid_len = 0
            if os.path.exists(edid_f):
                try:
                    with open(edid_f, 'rb') as fp:
                        edid_len = len(fp.read())
                except Exception:
                    pass
            drm_state.append((name, r('status'), r('enabled'), tuple(r('modes').splitlines()[:1]), edid_len))

        return tuple(drm_state)


    def _is_real_gamescope_session(self):
        return (
            os.environ.get("XDG_CURRENT_DESKTOP") == "gamescope"
            or os.environ.get("SteamTenfoot") == "1"
        ) and os.environ.get("DEKISUGI_TEST_GAMEMODE") != "1"


    def _get_xrandr_current_size(self):
        """查询当前 XRandR 视口分辨率（剥离 Steam LD_PRELOAD 以防核心转储或告警刷屏）"""
        try:
            out = subprocess.check_output(
                ["xrandr", "--current"],
                env=_clean_subprocess_env(),
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=0.5,
            )
            m = re.search(r"current\s+(\d+)\s*x\s*(\d+)", out)
            if m:
                w, h = int(m.group(1)), int(m.group(2))
                if w > 0 and h > 0:
                    return (w, h)
        except Exception:
            pass
        return (0, 0)


    def _get_gamescope_xwayland_server_id(self):
        """读取当前 Xwayland 实例的 Gamescope Server ID (X11 根窗口属性 GAMESCOPE_XWAYLAND_SERVER_ID)"""
        try:
            r = subprocess.run(
                ["xprop", "-root", "GAMESCOPE_XWAYLAND_SERVER_ID"],
                env=_clean_subprocess_env(),
                capture_output=True,
                text=True,
                timeout=0.4,
            )
            if r.returncode == 0:
                m = re.search(r"=\s*(\d+)", r.stdout or "")
                if m:
                    return int(m.group(1))
        except Exception:
            pass
        disp = os.environ.get("DISPLAY", "")
        m = re.search(r":(\d+)", disp)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass
        return 1


    def _request_gamescope_xwayland_mode(self, target_w, target_h):
        """通过 Gamescope 原生 X11 Atom (GAMESCOPE_XWAYLAND_MODE_CONTROL) 动态调整当前 Xwayland 实例分辨率（单次生效不重复提交）"""
        clean_env = _clean_subprocess_env()
        server_id = self._get_gamescope_xwayland_server_id()
        target_size = (int(target_w), int(target_h))
        payload = f"{server_id}, {target_size[0]}, {target_size[1]}, 0"

        def _send_and_wait(cmd):
            try:
                r = subprocess.run(cmd, env=clean_env, capture_output=True, text=True, timeout=0.5)
                if r.returncode == 0:
                    self._log_hotplug(f"Gamescope mode control sent ({' '.join(cmd[:3])}): {payload}")
                    deadline = time.time() + 0.25
                    while time.time() < deadline:
                        if self._get_xrandr_current_size() == target_size:
                            self._log_hotplug(f"Gamescope Xwayland #{server_id} resized to {target_size[0]}x{target_size[1]}")
                            return True, True
                        time.sleep(0.03)
                    return True, False
                else:
                    self._log_hotplug(f"Gamescope mode control rc={r.returncode}: {(r.stderr or '').strip()}")
            except Exception as e:
                self._log_hotplug(f"Gamescope mode control error: {e}")
            return False, False

        cmd_root = ["xprop", "-root", "-f", "GAMESCOPE_XWAYLAND_MODE_CONTROL", "32c", "-set", "GAMESCOPE_XWAYLAND_MODE_CONTROL", payload]
        ok, resized = _send_and_wait(cmd_root)
        if resized:
            return True

        cur_disp = os.environ.get("DISPLAY", "")
        if cur_disp != ":0" and os.path.exists("/tmp/.X11-unix/X0"):
            cmd_d0 = ["xprop", "-display", ":0", "-root", "-f", "GAMESCOPE_XWAYLAND_MODE_CONTROL", "32c", "-set", "GAMESCOPE_XWAYLAND_MODE_CONTROL", payload]
            ok0, resized0 = _send_and_wait(cmd_d0)
            ok = ok or ok0
            if resized0:
                return True
        return ok


    def _set_xrandr_resolution(self, target_w, target_h):
        """通过 Gamescope Xwayland Mode Control 及 XRandR 协议更新渲染视口尺寸"""
        try:
            target_w = int(target_w)
            target_h = int(target_h)
            target_mode = f"{target_w}x{target_h}"
            clean_env = _clean_subprocess_env()

            if self._get_xrandr_current_size() == (target_w, target_h):
                self._log_hotplug(f"XRandR already at {target_mode}, skipping switch")
                return True

            self._log_hotplug(f"Requesting XRandR resolution switch to {target_mode}...")

            is_real_gamescope = self._is_real_gamescope_session()
            if is_real_gamescope:
                self._request_gamescope_xwayland_mode(target_w, target_h)
                if self._get_xrandr_current_size() == (target_w, target_h):
                    return True

            # 1. 尝试直接通过 -s / --size 设置 (Xwayland 标准 emulation)
            r = subprocess.run(["xrandr", "-s", target_mode], env=clean_env, capture_output=True, text=True, timeout=0.5)
            if r.returncode == 0:
                self._log_hotplug(f"xrandr -s {target_mode} succeeded")
                return True
            else:
                self._log_hotplug(f"xrandr -s {target_mode} returned {r.returncode}: {r.stderr.strip() or 'failed'}")

            # 2. 定位当前 connected 的 output 并在已有 mode 中显式切换
            out = subprocess.check_output(["xrandr", "--current"], env=clean_env, text=True, stderr=subprocess.DEVNULL, timeout=0.5)
            output_name = None
            current_modes = []
            capture = False
            for line in out.splitlines():
                m = re.match(r'^(\S+)\s+connected', line)
                if m:
                    if output_name is None:
                        output_name = m.group(1)
                        capture = True
                    else:
                        capture = False
                elif capture and line.startswith('   '):
                    mode_name = line.strip().split()[0]
                    current_modes.append(mode_name)
                elif not line.startswith('   '):
                    capture = False

            if not output_name:
                output_name = "XWAYLAND0"

            if any(target_mode == m or target_mode in m for m in current_modes):
                r = subprocess.run(["xrandr", "--output", output_name, "--mode", target_mode], env=clean_env, capture_output=True, text=True, timeout=0.5)
                if r.returncode == 0:
                    self._log_hotplug(f"xrandr --output {output_name} --mode {target_mode} succeeded")
                    return True
                else:
                    self._log_hotplug(f"xrandr --output {output_name} --mode {target_mode} failed: {r.stderr.strip()}")

            # Gamescope / Xwayland 不支持传统 modeline 注入，跳过 --newmode 以免 xrandr SIGSEGV
            is_xwayland = is_real_gamescope or "xwayland" in output_name.lower() or "gamescope" in output_name.lower()
            if is_xwayland:
                return self._get_xrandr_current_size() == (target_w, target_h)

            # 3. 物理 X11 输出动态 modeline 切换
            modeline_defs = {
                (1920, 1200): ["1920x1200", "193.25", "1920", "2056", "2256", "2592", "1200", "1203", "1209", "1245", "-hsync", "+vsync"],
                (2560, 1080): ["2560x1080", "230.00", "2560", "2720", "2992", "3424", "1080", "1083", "1093", "1120", "-hsync", "+vsync"],
                (1920, 1080): ["1920x1080", "173.00", "1920", "2048", "2248", "2576", "1080", "1083", "1088", "1120", "-hsync", "+vsync"],
                (2560, 1440): ["2560x1440", "312.25", "2560", "2752", "3024", "3488", "1440", "1443", "1448", "1493", "-hsync", "+vsync"],
            }
            if (target_w, target_h) in modeline_defs:
                params = modeline_defs[(target_w, target_h)]
                mode_lbl = params[0]
                subprocess.run(["xrandr", "--newmode"] + params, env=clean_env, capture_output=True, timeout=0.5)
                subprocess.run(["xrandr", "--addmode", output_name, mode_lbl], env=clean_env, capture_output=True, timeout=0.5)
                r = subprocess.run(["xrandr", "--output", output_name, "--mode", mode_lbl], env=clean_env, capture_output=True, text=True, timeout=0.5)
                if r.returncode == 0:
                    self._log_hotplug(f"xrandr dynamic mode {mode_lbl} succeeded")
                    return True
                else:
                    self._log_hotplug(f"xrandr dynamic mode {mode_lbl} failed: {r.stderr.strip()}")
        except Exception as e:
            self._log_hotplug(f"Error in _set_xrandr_resolution: {e}")
        return False


    def _poll_drm_display_change(self):
        """心跳轮询物理显示器 DRM 热插拔事件（快速感知拔插，无子进程开销）"""
        if not getattr(self, 'is_game_mode', False):
            return True
        try:
            current_sig = self._get_display_signature()
            last_sig = getattr(self, '_last_display_sig', None)
            if last_sig is None:
                self._last_display_sig = current_sig
                return True
            if current_sig != last_sig:
                self._last_display_sig = current_sig
                sw, sh, src = self._detect_active_resolution()
                alloc = self.get_allocation()
                if getattr(self, '_last_applied_res', None) == (sw, sh) and alloc.width == sw and alloc.height == sh:
                    return True
                self._log_hotplug(f"Display hardware change detected! target={sw}x{sh} ({src})")
                self._schedule_screen_readapt()
        except Exception as e:
            self._log_hotplug(f"Display poll error: {e}")
        return True


    def _schedule_screen_readapt(self):
        """100ms 去抖动自适应显示器分辨率变动，若同目标已在调度或已完成则不重复触发"""
        if not getattr(self, 'is_game_mode', False):
            return
        sw, sh, _ = self._detect_active_resolution()
        alloc = self.get_allocation()
        if getattr(self, '_last_applied_res', None) == (sw, sh) and alloc.width == sw and alloc.height == sh:
            return
        if getattr(self, '_screen_readapt_timer', None) and getattr(self, '_pending_readapt_res', None) == (sw, sh):
            return
        if getattr(self, '_verify_adapt_timer', None):
            try:
                GLib.source_remove(self._verify_adapt_timer)
            except Exception:
                pass
            self._verify_adapt_timer = None
        if getattr(self, '_screen_readapt_timer', None):
            try:
                GLib.source_remove(self._screen_readapt_timer)
            except Exception:
                pass
            self._screen_readapt_timer = None
        self._pending_readapt_res = (sw, sh)
        self._screen_readapt_timer = GLib.timeout_add(100, lambda: self._apply_screen_readapt(0))


    def _apply_screen_readapt(self, kms_wait_count=0):
        try:
            self._screen_readapt_timer = None
            self._pending_readapt_res = None
            if getattr(self, '_verify_adapt_timer', None):
                try:
                    GLib.source_remove(self._verify_adapt_timer)
                except Exception:
                    pass
                self._verify_adapt_timer = None

            sw, sh, src = self._detect_active_resolution()
            is_real_gamescope = self._is_real_gamescope_session()

            # 若内核 DRM 尚在切换中间态 (enabled 未就绪)，短暂退避 100ms 待 Gamescope 输出切换完再调整，防止尺寸被钳位
            if is_real_gamescope and ":enabled:" not in src and kms_wait_count < 4:
                self._pending_readapt_res = (sw, sh)
                self._screen_readapt_timer = GLib.timeout_add(100, lambda: self._apply_screen_readapt(kms_wait_count + 1))
                return False

            alloc = self.get_allocation()
            if (
                self._get_xrandr_current_size() == (sw, sh)
                and alloc.width == sw
                and alloc.height == sh
                and getattr(self, '_gm_last_w', 0) == sw
                and getattr(self, '_gm_last_h', 0) == sh
            ):
                self._last_applied_res = (sw, sh)
                return False

            self._log_hotplug(f"Applying in-place screen readapt to {sw}x{sh} (source: {src})")

            # 1. 优先通过 Gamescope Mode Control + XRandR 更新底层 Xwayland 渲染尺寸
            if getattr(self, 'is_game_mode', False):
                self._set_xrandr_resolution(sw, sh)

            # 2. 保持全屏连续性，不在此处 unfullscreen() 以避免产生 1~3 帧的非全屏拉伸闪屏
            self._last_applied_res = (sw, sh)
            self._gm_last_w = 0
            self._gm_last_h = 0

            self.set_default_size(sw, sh)
            self.resize(sw, sh)
            if is_real_gamescope and not getattr(self, '_is_fs', False):
                self.fullscreen()
                self._is_fs = True

            self.queue_resize()
            self.queue_draw()

            # 3. 延迟 450ms 校验实际窗口尺寸；若首次未生效再 fallback 触发 unfullscreen/fullscreen 或受保护地 os.execv
            if is_real_gamescope:
                def _verify_adaptation(attempt=1):
                    self._verify_adapt_timer = None
                    try:
                        alloc = self.get_allocation()
                        sw_cur, sh_cur, _ = self._detect_active_resolution()
                        self._log_hotplug(f"Adaptation check (attempt {attempt}): alloc={alloc.width}x{alloc.height}, target={sw_cur}x{sh_cur}")
                        if alloc.width == sw_cur and alloc.height == sh_cur:
                            self._last_applied_res = (sw_cur, sh_cur)
                            self._log_hotplug(f"Adaptation verified: {alloc.width}x{alloc.height}")
                            return False
                        if attempt == 1:
                            self._request_gamescope_xwayland_mode(sw_cur, sh_cur)
                            self._last_applied_res = (sw_cur, sh_cur)
                            self._gm_last_w = 0
                            self._gm_last_h = 0
                            self.set_default_size(sw_cur, sh_cur)
                            self.unfullscreen()
                            self.resize(sw_cur, sh_cur)
                            self.fullscreen()
                            self._is_fs = True
                            self.queue_resize()
                            self.queue_draw()
                            self._verify_adapt_timer = GLib.timeout_add(550, lambda: _verify_adaptation(attempt=2))
                            return False
                        last_execv = os.environ.get("DEKISUGI_HOTPLUG_LAST_EXECV", "")
                        if last_execv:
                            try:
                                l_res, l_ts = last_execv.rsplit(":", 1)
                                if l_res == f"{sw_cur}x{sh_cur}" and (time.time() - float(l_ts)) < 10.0:
                                    self._log_hotplug(f"Skipping os.execv loop guard for {l_res}")
                                    return False
                            except Exception:
                                pass
                        self._log_hotplug(f"In-place resize incomplete ({alloc.width}x{alloc.height} != {sw_cur}x{sh_cur}), executing os.execv restart fallback...")
                        self._do_hotplug_restart()
                    except Exception as err:
                        self._log_hotplug(f"Adaptation verify error: {err}")
                    return False

                self._verify_adapt_timer = GLib.timeout_add(450, lambda: _verify_adaptation(attempt=1))
        except Exception as e:
            self._log_hotplug(f"Error in _apply_screen_readapt: {e}")
        return False


    def _do_hotplug_restart(self):
        try:
            self._hotplug_restart_timer = None
            cur_tab = self.view_stack.get_visible_child_name() if hasattr(self, 'view_stack') else 'panel'
            os.environ["DEKISUGI_START_TAB"] = cur_tab or 'panel'

            is_real_gamescope = self._is_real_gamescope_session()

            phys_w, phys_h, res_src = self._detect_active_resolution()
            self._log_hotplug(
                f"Display change settled. Detected active physical resolution: {phys_w}x{phys_h} ({res_src}), tab={cur_tab}, gamescope={is_real_gamescope}"
            )

            if is_real_gamescope:
                self._set_xrandr_resolution(phys_w, phys_h)
                os.environ["DEKISUGI_HOTPLUG_LAST_EXECV"] = f"{phys_w}x{phys_h}:{int(time.time())}"
                self._log_hotplug("Restarting UI process via os.execv to rebuild Gamescope surface...")
                main_script = MAIN_SCRIPT
                args = [sys.executable, main_script]
                for a in sys.argv[1:]:
                    if os.path.abspath(a) != main_script:
                        args.append(a)

                sys.stdout.flush()
                sys.stderr.flush()
                try:
                    os.execv(sys.executable, args)
                except Exception as e:
                    self._log_hotplug(f"os.execv failed: {e}, falling back to in-place readapt")
                    self._apply_screen_readapt()
            else:
                self._log_hotplug("Desktop environment: applying smooth in-place screen readapt...")
                self._apply_screen_readapt()
        except Exception as err:
            import traceback
            self._log_hotplug(f"CRITICAL in _do_hotplug_restart: {err}\n{traceback.format_exc()}")
        return False


    def _build_game_mode_header(self):
        topbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        topbar.get_style_context().add_class("gm-topbar")
        topbar.set_valign(Gtk.Align.CENTER)
        
        # 1. Left: Brand & Core Status
        left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        left_box.set_valign(Gtk.Align.CENTER)
        
        lbl_title = Gtk.Label(label="<b>DEKISUGI</b>", use_markup=True)
        lbl_title.get_style_context().add_class("gm-topbar-title")
        left_box.pack_start(lbl_title, False, False, 0)
        
        self.lbl_gm_top_status = Gtk.Label(use_markup=True)
        self.lbl_gm_top_status.get_style_context().add_class("gm-topbar-badge")
        status_text = "● 已启动 Started" if self._is_core_running() else "● 已停止 Stopped"
        status_color = "#10B981" if self._is_core_running() else "#EF4444"
        self.lbl_gm_top_status.set_markup(f"<span foreground='{status_color}'>{status_text}</span>")
        left_box.pack_start(self.lbl_gm_top_status, False, False, 0)
        
        topbar.pack_start(left_box, False, False, 0)
        
        # Center spacer
        spacer_l = Gtk.Box()
        topbar.pack_start(spacer_l, True, True, 0)
        
        # 2. Center: Dual-tab switch [LB] [ ⚙ 控制面板 Dashboard ]  [ ⚡ 节点管理 Nodes ] [RB]
        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        tab_box.get_style_context().add_class("gm-topbar-tabs")
        tab_box.set_valign(Gtk.Align.CENTER)
        
        # Tab 1: Dashboard
        self.btn_gm_tab_dash = Gtk.Button()
        self.btn_gm_tab_dash.get_style_context().add_class("gm-topbar-tab-btn")
        self.btn_gm_tab_dash.get_style_context().add_class("active")
        
        hbox_dash = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl_lb = Gtk.Label(label="LB")
        lbl_lb.get_style_context().add_class("gm-key-badge")
        hbox_dash.pack_start(lbl_lb, False, False, 0)
        
        vbox_dash = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        lz_dash = Gtk.Label(label="控制面板"); lz_dash.get_style_context().add_class("tab-zh")
        le_dash = Gtk.Label(label="Dashboard"); le_dash.get_style_context().add_class("tab-en")
        vbox_dash.pack_start(lz_dash, False, False, 0)
        vbox_dash.pack_start(le_dash, False, False, 0)
        hbox_dash.pack_start(vbox_dash, False, False, 0)
        
        self.btn_gm_tab_dash.add(hbox_dash)
        self.btn_gm_tab_dash.connect("clicked", lambda _: self._switch_gm_view("dashboard"))
        tab_box.pack_start(self.btn_gm_tab_dash, False, False, 0)
        
        # Tab 2: Nodes
        self.btn_gm_tab_nodes = Gtk.Button()
        self.btn_gm_tab_nodes.get_style_context().add_class("gm-topbar-tab-btn")
        
        hbox_nodes = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        vbox_nodes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        lz_nodes = Gtk.Label(label="节点管理"); lz_nodes.get_style_context().add_class("tab-zh")
        le_nodes = Gtk.Label(label="Nodes"); le_nodes.get_style_context().add_class("tab-en")
        vbox_nodes.pack_start(lz_nodes, False, False, 0)
        vbox_nodes.pack_start(le_nodes, False, False, 0)
        hbox_nodes.pack_start(vbox_nodes, False, False, 0)
        
        lbl_rb = Gtk.Label(label="RB")
        lbl_rb.get_style_context().add_class("gm-key-badge")
        hbox_nodes.pack_start(lbl_rb, False, False, 0)
        
        self.btn_gm_tab_nodes.add(hbox_nodes)
        self.btn_gm_tab_nodes.connect("clicked", lambda _: self._switch_gm_view("nodes"))
        tab_box.pack_start(self.btn_gm_tab_nodes, False, False, 0)
        
        topbar.pack_start(tab_box, False, False, 0)
        
        # Right spacer
        spacer_r = Gtk.Box()
        topbar.pack_start(spacer_r, True, True, 0)
        
        # 3. Right: Exit Button (with B key hint)
        btn_top_exit = Gtk.Button()
        btn_top_exit.get_style_context().add_class("gm-btn-primary")
        btn_top_exit.get_style_context().add_class("gm-btn-top-exit")
        btn_top_exit.set_valign(Gtk.Align.CENTER)
        
        hbox_exit = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl_exit_zh = Gtk.Label(label="退出面板")
        lbl_exit_zh.get_style_context().add_class("gm-btn-lbl-zh")
        lbl_b = Gtk.Label(label="B")
        lbl_b.get_style_context().add_class("gm-key-badge")
        hbox_exit.pack_start(lbl_exit_zh, False, False, 0)
        hbox_exit.pack_start(lbl_b, False, False, 0)
        btn_top_exit.add(hbox_exit)
        btn_top_exit.connect("clicked", lambda _: self._on_quit_app())
        topbar.pack_end(btn_top_exit, False, False, 0)
        
        return topbar


    def _switch_gm_view(self, target_view):
        if target_view in ("dashboard", "panel"):
            self._on_nav_panel(None)
        elif target_view == "nodes":
            self._on_nav_nodes(None)


    def _build_game_mode_ui(self):
        """构建游戏模式极简 UI (横向布局)"""
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        root.set_valign(Gtk.Align.FILL)
        root.set_halign(Gtk.Align.FILL)
        root.set_hexpand(True)
        root.set_vexpand(True)
        
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        
        # 动态根据屏幕与窗口尺寸自适应缩放 (全屏饱满铺满，无大黑边)
        self._gm_last_w = 0
        self._gm_last_h = 0
        self._gm_scale = 1.0
        self._gm_left_w = 380
        self._gm_css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), 
            self._gm_css_provider, 
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
        )
        
        def _on_window_size_allocate(widget, allocation):
            w = allocation.width
            h = allocation.height
            if h > 0 and (abs(h - getattr(self, '_gm_last_h', 0)) > 20 or abs(w - getattr(self, '_gm_last_w', 0)) > 20):
                self._gm_last_w = w
                self._gm_last_h = h
                
                scale_h = h / 800.0
                scale_w = w / 1280.0
                scale = max(0.8, min(scale_w, scale_h * 1.15))
                self._gm_scale = scale
                
                margin_h = max(14, int(20 * scale))
                margin_v = max(12, int(16 * scale))
                gap = max(14, int(18 * scale))
                
                if hasattr(self, 'root_hbox'):
                    self.root_hbox.set_margin_start(margin_h)
                    self.root_hbox.set_margin_end(margin_h)
                    self.root_hbox.set_margin_top(margin_v)
                    self.root_hbox.set_margin_bottom(margin_v)
                    self.root_hbox.set_spacing(gap)
                
                nav_w = max(56, int(64 * scale))
                if hasattr(self, 'nav_rail'):
                    self.nav_rail.set_size_request(nav_w, -1)
                
                avail_w = max(600, w - 2 * margin_h - nav_w - gap)
                left_w = int((avail_w - gap) * 0.46)
                right_w = (avail_w - gap) - left_w
                self._gm_left_w = left_w
                
                left_col.set_hexpand(True)
                right_col.set_hexpand(True)
                right_col.set_vexpand(True)
                
                root.set_spacing(gap)
                left_col.set_spacing(max(8, int(12 * scale)))
                right_col.set_spacing(max(8, int(10 * scale)))
                
                if hasattr(self, 'home_view'):
                    self.home_view.set_size_request(-1, -1)
                    self.home_view.set_hexpand(True)
                    self.home_view.set_vexpand(True)
                if hasattr(self, 'nodes_view'):
                    self.nodes_view.set_size_request(-1, -1)
                    self.nodes_view.set_hexpand(True)
                    self.nodes_view.set_vexpand(True)
                
                for btn in [getattr(self, 'btn_nav_panel', None), getattr(self, 'btn_nav_nodes', None), getattr(self, 'btn_nav_advanced', None), getattr(self, 'btn_nav_webui', None), getattr(self, 'btn_nav_update', None)]:
                    if btn and hasattr(btn, 'update_scale'):
                        btn.update_scale(scale)
                
                # 动态自适应缩放 CSS 与手柄/按键发光焦点环
                dynamic_css = f"""
                /* === 手柄与键盘 2D 空间焦点高亮发光环 (金琥珀色 / Steam Deck 经典) === */
                .nav-rail-btn:focus,
                button.gm-btn:focus,
                button.gm-btn-primary:focus,
                button.gm-btn-success:focus,
                button.gm-btn-warning:focus,
                button.gm-btn-danger:focus,
                button.gm-btn-exit:focus,
                .gm-segmented-btn:focus,
                button.gm-segmented-btn:focus,
                switch:focus,
                button.proxy-node-card:focus,
                button.proxy-node-card.proxy-node-card-active:focus,
                .proxy-node-card:focus,
                button.pill-tab-btn:focus,
                .pill-tab-btn:focus,
                button.outbound-mode-btn:focus,
                .outbound-mode-btn:focus,
                button.group-header-btn:focus,
                .group-header-btn:focus,
                button.mini-action-btn:focus,
                .mini-action-btn:focus {{
                    outline: none;
                    border-color: #E5A93C;
                    box-shadow: 0 0 0 3px #E5A93C, 0 0 14px rgba(229, 169, 60, 0.7);
                }}
                button.group-header-btn {{
                    background: transparent;
                    border: none;
                    box-shadow: none;
                    padding: {int(2 * scale)}px {int(4 * scale)}px;
                    border-radius: {int(6 * scale)}px;
                }}
                button.group-header-btn:hover {{
                    background-color: rgba(255, 255, 255, 0.05);
                }}

                .gm-row-title {{
                    font-size: {int(15 * scale)}px;
                }}
                .gm-row-desc, .gm-card-desc {{
                    font-size: {int(12 * scale)}px;
                }}
                .gm-btn, .gm-btn-primary, .gm-btn-success, .gm-btn-warning, .gm-btn-danger {{
                    min-height: {int(38 * scale)}px;
                    padding: {int(6 * scale)}px {int(12 * scale)}px;
                }}
                .gm-btn .gm-btn-lbl-zh,
                .gm-btn-primary .gm-btn-lbl-zh,
                .gm-btn-success .gm-btn-lbl-zh,
                .gm-btn-warning .gm-btn-lbl-zh,
                .gm-btn-danger .gm-btn-lbl-zh {{
                    font-size: {int(14 * scale)}px;
                }}
                .gm-btn .gm-btn-lbl-en,
                .gm-btn-primary .gm-btn-lbl-en,
                .gm-btn-success .gm-btn-lbl-en,
                .gm-btn-warning .gm-btn-lbl-en,
                .gm-btn-danger .gm-btn-lbl-en {{
                    font-size: {int(10.5 * scale)}px;
                }}
                .gm-btn-exit {{
                    min-height: {int(50 * scale)}px;
                    padding: {int(10 * scale)}px {int(20 * scale)}px;
                }}
                .gm-btn-exit .gm-btn-lbl-zh {{
                    font-size: {int(17 * scale)}px;
                }}
                .gm-btn-exit .gm-btn-lbl-en {{
                    font-size: {int(12 * scale)}px;
                }}
                .gm-card {{
                    padding: {int(16 * scale)}px {int(20 * scale)}px;
                    border-radius: {int(14 * scale)}px;
                }}
                .gm-segmented-box {{
                    background-color: #16191E;
                    border: 1px solid #2B333E;
                    border-radius: {int(20 * scale)}px;
                    padding: {int(4 * scale)}px;
                }}
                .gm-segmented-btn {{
                    border-radius: {int(16 * scale)}px;
                    border: none;
                    background-image: none;
                    box-shadow: none;
                    padding: {int(5 * scale)}px {int(18 * scale)}px;
                }}
                .gm-segmented-btn.segmented-btn-active {{
                    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
                    background-color: #8B3647;
                    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
                }}
                .gm-segmented-btn.segmented-btn-active .seg-zh {{
                    color: #FFFFFF;
                    font-weight: bold;
                    font-size: {int(14 * scale)}px;
                }}
                .gm-segmented-btn.segmented-btn-active .seg-en {{
                    color: #FCE7EC;
                    font-size: {int(11 * scale)}px;
                }}
                .gm-segmented-btn.segmented-btn-inactive {{
                    background-color: transparent;
                }}
                .gm-segmented-btn.segmented-btn-inactive .seg-zh {{
                    color: #8B949E;
                    font-weight: bold;
                    font-size: {int(14 * scale)}px;
                }}
                .gm-segmented-btn.segmented-btn-inactive .seg-en {{
                    color: #555E68;
                    font-size: {int(11 * scale)}px;
                }}
                .gm-segmented-btn.segmented-btn-inactive:hover {{
                    background-color: rgba(255, 255, 255, 0.06);
                }}
                .gm-status-dot {{
                    font-size: {int(16 * scale)}px;
                }}
                .gm-status-zh {{
                    font-size: {int(15 * scale)}px;
                    font-weight: bold;
                }}
                .gm-status-en {{
                    font-size: {int(11 * scale)}px;
                }}
                .gm-metric-label {{
                    font-size: {int(11.5 * scale)}px;
                }}
                .gm-metric-value {{
                    font-size: {int(11.5 * scale)}px;
                }}
                switch, switch.gm-tun-switch {{
                    border-radius: {int(15 * scale)}px;
                    min-width: {int(48 * scale)}px;
                    min-height: {int(26 * scale)}px;
                }}
                switch slider, switch.gm-tun-switch slider {{
                    border-radius: {int(13 * scale)}px;
                    min-width: {int(22 * scale)}px;
                    min-height: {int(22 * scale)}px;
                }}
                .nav-rail-box {{
                    border-radius: {int(14 * scale)}px;
                    padding: {int(10 * scale)}px {int(6 * scale)}px;
                }}
                .nav-rail-btn {{
                    border-radius: {int(10 * scale)}px;
                    min-width: {int(52 * scale)}px;
                    min-height: {int(62 * scale)}px;
                    padding: {int(6 * scale)}px {int(4 * scale)}px;
                }}
                .nav-rail-btn .nav-lbl-zh {{
                    font-size: {int(13 * scale)}px;
                }}
                .nav-rail-btn .nav-lbl-en {{
                    font-size: {int(10 * scale)}px;
                }}

                /* === Nodes View 自适应缩放 === */
                .nodes-top-bar {{
                    padding: {int(8 * scale)}px {int(12 * scale)}px;
                }}
                button.pill-tab-btn, .pill-tab-btn {{
                    border-radius: {int(10 * scale)}px;
                    padding: {int(4 * scale)}px {int(18 * scale)}px;
                }}
                .pill-zh {{
                    font-size: {int(14 * scale)}px;
                }}
                .pill-en {{
                    font-size: {int(10 * scale)}px;
                }}
                .pill-tab-badge {{
                    font-size: {int(11 * scale)}px;
                    padding: {int(1 * scale)}px {int(6 * scale)}px;
                    border-radius: {int(6 * scale)}px;
                }}
                .outbound-mode-box {{
                    border-radius: {int(8 * scale)}px;
                    padding: {int(3 * scale)}px;
                }}
                .outbound-mode-btn {{
                    border-radius: {int(6 * scale)}px;
                    padding: {int(3 * scale)}px {int(14 * scale)}px;
                }}
                .mode-zh {{
                    font-size: {int(12 * scale)}px;
                }}
                .mode-en {{
                    font-size: {int(9 * scale)}px;
                }}
                .proxy-group-card {{
                    border-radius: {int(10 * scale)}px;
                    padding: {int(8 * scale)}px {int(10 * scale)}px;
                    margin-bottom: {int(8 * scale)}px;
                }}
                .proxy-group-title {{
                    font-size: {int(14 * scale)}px;
                }}
                .proxy-type-badge {{
                    font-size: {int(10 * scale)}px;
                    padding: {int(1 * scale)}px {int(5 * scale)}px;
                    border-radius: {int(4 * scale)}px;
                }}
                .proxy-node-card {{
                    border-radius: {int(8 * scale)}px;
                    padding: {int(4 * scale)}px {int(6 * scale)}px;
                    min-width: {int(110 * scale)}px;
                    min-height: {int(46 * scale)}px;
                }}
                .proxy-node-name {{
                    font-size: {int(12 * scale)}px;
                }}
                .proxy-node-type-label {{
                    font-size: {int(10 * scale)}px;
                }}
                .delay-pill label {{
                    font-size: {int(10 * scale)}px;
                }}
                """
                self._gm_css_provider.load_from_data(dynamic_css.encode('utf-8'))
                
                # Scale QR code if loaded
                if hasattr(self, '_scale_qr'):
                    self._scale_qr(scale)
                
        self.connect("size-allocate", _on_window_size_allocate)
        
        root.pack_start(left_col, True, True, 0)
        root.pack_start(right_col, True, True, 0)
        
        # ================= 左侧：核心服务状态 + 手机配置 =================        
        # 1. 核心服务状态展示 (Game Mode 扩大展示，带指标细节)
        gm_status_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        gm_status_card.get_style_context().add_class("gm-card")

        status_metrics_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.gm_status_metrics_box = status_metrics_box
        status_metrics_box.set_valign(Gtk.Align.CENTER)

        # 左侧：状态圆点 + 状态中英文
        status_left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        status_left.set_valign(Gtk.Align.CENTER)
        
        self.lbl_gm_status_dot = Gtk.Label(use_markup=True)
        self.lbl_gm_status_dot.get_style_context().add_class("gm-status-dot")
        self.lbl_gm_status_dot.set_valign(Gtk.Align.CENTER)
        status_left.pack_start(self.lbl_gm_status_dot, False, False, 0)

        status_text_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        status_text_vbox.set_valign(Gtk.Align.CENTER)

        self.lbl_gm_status_zh = Gtk.Label(use_markup=True)
        self.lbl_gm_status_zh.get_style_context().add_class("gm-status-zh")
        self.lbl_gm_status_zh.set_xalign(0.0)

        self.lbl_gm_status_en = Gtk.Label(use_markup=True)
        self.lbl_gm_status_en.get_style_context().add_class("gm-status-en")
        self.lbl_gm_status_en.set_xalign(0.0)

        status_text_vbox.pack_start(self.lbl_gm_status_zh, False, False, 0)
        status_text_vbox.pack_start(self.lbl_gm_status_en, False, False, 0)
        status_left.pack_start(status_text_vbox, False, False, 0)

        status_metrics_box.pack_start(status_left, False, False, 0)

        # 中间弹性间隔
        spacer_status = Gtk.Box()
        status_metrics_box.pack_start(spacer_status, True, True, 0)

        # 右侧：指标 3x2 网格 (Proxy Port, WebUI Port, Panel PID, Panel RSS, Core PID, Core RSS)
        metrics_grid = Gtk.Grid()
        metrics_grid.set_column_spacing(10)
        metrics_grid.set_row_spacing(2)
        metrics_grid.set_valign(Gtk.Align.CENTER)

        # Row 0: Port, WebUI
        box_p = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lp = Gtk.Label(label="Port:"); lp.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_port_val = Gtk.Label(label="7890"); self.lbl_gm_port_val.get_style_context().add_class("gm-metric-value")
        box_p.pack_start(lp, False, False, 0); box_p.pack_start(self.lbl_gm_port_val, False, False, 0)
        metrics_grid.attach(box_p, 0, 0, 1, 1)

        box_w = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lw = Gtk.Label(label="WebUI:"); lw.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_webui_val = Gtk.Label(label="9090"); self.lbl_gm_webui_val.get_style_context().add_class("gm-metric-value")
        box_w.pack_start(lw, False, False, 0); box_w.pack_start(self.lbl_gm_webui_val, False, False, 0)
        metrics_grid.attach(box_w, 1, 0, 1, 1)

        # Row 1: Panel PID, Panel Mem
        box_pid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lpid = Gtk.Label(label="Panel PID:"); lpid.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_pid_val = Gtk.Label(label="--"); self.lbl_gm_pid_val.get_style_context().add_class("gm-metric-value")
        box_pid.pack_start(lpid, False, False, 0); box_pid.pack_start(self.lbl_gm_pid_val, False, False, 0)
        metrics_grid.attach(box_pid, 0, 1, 1, 1)

        box_mem = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lmem = Gtk.Label(label="Panel Mem:"); lmem.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_mem_val = Gtk.Label(label="--"); self.lbl_gm_mem_val.get_style_context().add_class("gm-metric-value")
        box_mem.pack_start(lmem, False, False, 0); box_mem.pack_start(self.lbl_gm_mem_val, False, False, 0)
        metrics_grid.attach(box_mem, 1, 1, 1, 1)

        # Row 2: Core PID, Core Mem
        box_cpid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lcpid = Gtk.Label(label="Core PID:"); lcpid.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_core_pid_val = Gtk.Label(label="--"); self.lbl_gm_core_pid_val.get_style_context().add_class("gm-metric-value")
        box_cpid.pack_start(lcpid, False, False, 0); box_cpid.pack_start(self.lbl_gm_core_pid_val, False, False, 0)
        metrics_grid.attach(box_cpid, 0, 2, 1, 1)

        box_cmem = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        lcmem = Gtk.Label(label="Core Mem:"); lcmem.get_style_context().add_class("gm-metric-label")
        self.lbl_gm_core_mem_val = Gtk.Label(label="--"); self.lbl_gm_core_mem_val.get_style_context().add_class("gm-metric-value")
        box_cmem.pack_start(lcmem, False, False, 0); box_cmem.pack_start(self.lbl_gm_core_mem_val, False, False, 0)
        metrics_grid.attach(box_cmem, 1, 2, 1, 1)

        status_metrics_box.pack_start(metrics_grid, False, False, 0)
        gm_status_card.pack_start(status_metrics_box, True, True, 0)

        left_col.pack_start(gm_status_card, False, False, 0)

        # 2. 手机扫码配置
        ip = get_local_ip()
        url = f"http://{ip}:{WEB_PORT}"
        
        qr_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        qr_box.get_style_context().add_class("gm-card")
        
        lbl_title = Gtk.Label(label="手机与设备在同局域网扫码访问：\n<span size='smaller' alpha='50000'>Access via phone on same LAN:</span>", xalign=0, use_markup=True)
        lbl_title.get_style_context().add_class("gm-row-title")
        lbl_title.set_xalign(0)
        qr_box.pack_start(lbl_title, False, False, 0)
        
        lbl_url = Gtk.Label(label=url)
        lbl_url.get_style_context().add_class("gm-row-title")
        lbl_url.set_xalign(0)
        lbl_url.override_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0.48, 0.65, 0.85, 1.0))
        qr_box.pack_start(lbl_url, False, False, 0)
        
        img = Gtk.Image()
        img.set_halign(Gtk.Align.CENTER)
        img.set_valign(Gtk.Align.CENTER)
        qr_box.pack_start(img, True, True, 2)
        
        self._gm_qr_img = img

        def _render_qr_pixbuf(target_size):
            try:
                import sys
                base_dir = BASE_DIR
                if base_dir not in sys.path:
                    sys.path.insert(0, base_dir)
                import qrcodegen
                qr = qrcodegen.QrCode.encode_text(url, qrcodegen.QrCode.Ecc.MEDIUM)
                qr_size = qr.get_size()
                border = 3
                total_modules = qr_size + border * 2
                scale = max(2, target_size // total_modules)
                total_dim = total_modules * scale
                
                surf = cairo.ImageSurface(cairo.FORMAT_RGB24, total_dim, total_dim)
                cr = cairo.Context(surf)
                cr.set_source_rgb(1.0, 1.0, 1.0)
                cr.paint()
                cr.set_source_rgb(0.0, 0.0, 0.0)
                for y in range(qr_size):
                    for x in range(qr_size):
                        if qr.get_module(x, y):
                            cr.rectangle((x + border) * scale, (y + border) * scale, scale, scale)
                cr.fill()
                return Gdk.pixbuf_get_from_surface(surf, 0, 0, total_dim, total_dim)
            except Exception as e:
                print(f"[QR] Offline QR generation error: {e}")
                return None

        def _scale_qr(scale_or_h):
            try:
                scale = scale_or_h if scale_or_h <= 10.0 else (scale_or_h / 800.0)
                left_w = getattr(self, '_gm_left_w', 380)
                target_size = min(int(260 * scale), int(left_w * 0.72))
                pixbuf = _render_qr_pixbuf(target_size)
                if pixbuf:
                    self._gm_qr_img.set_from_pixbuf(pixbuf)
            except Exception:
                pass
        self._scale_qr = _scale_qr
        
        # 初始立即离线生成，0毫秒呈现，永不白屏
        _scale_qr(1.0)
        
        left_col.pack_start(qr_box, True, True, 0)
        
        # 触控与点击辅助：轻触整行卡片即可切换对应开关
        def _bind_card_toggle(card_box, switch_widget):
            card_box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            def _on_card_press(w, event):
                if not switch_widget.get_sensitive():
                    return False
                alloc = switch_widget.get_allocation()
                pt = switch_widget.translate_coordinates(w, 0, 0)
                if pt:
                    sx, sy = pt
                    ex, ey = event.x, event.y
                    if sx <= ex <= sx + alloc.width and sy <= ey <= sy + alloc.height:
                        return False  # 点击的是滑块本身，交由滑块原生处理
                switch_widget.grab_focus()
                switch_widget.set_active(not switch_widget.get_active())
                return True
            card_box.connect("button-press-event", _on_card_press)

        # ================= 右侧：控制与启停 =================        
        # 1. 模式切换分段胶囊按钮 [ 增强模式 / Enhanced | 原生模式 / Original ]
        is_native = self.settings.get("RunMode") == "native"
        
        mode_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        mode_card.get_style_context().add_class("gm-card")
        
        seg_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        seg_box.get_style_context().add_class("segmented-box")
        seg_box.get_style_context().add_class("gm-segmented-box")
        seg_box.set_homogeneous(True)
        seg_box.set_hexpand(True)
        seg_box.set_valign(Gtk.Align.CENTER)

        # 增强模式按钮
        self.gm_btn_mode_enh = Gtk.Button()
        self.gm_btn_mode_enh.get_style_context().add_class("segmented-btn")
        self.gm_btn_mode_enh.get_style_context().add_class("gm-segmented-btn")
        self.gm_btn_mode_enh.get_style_context().add_class("segmented-btn-active" if not is_native else "segmented-btn-inactive")
        vbox_enh = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        vbox_enh.set_valign(Gtk.Align.CENTER)
        lbl_enh_zh = Gtk.Label(label="增强模式")
        lbl_enh_zh.get_style_context().add_class("seg-zh")
        lbl_enh_en = Gtk.Label(label="Enhanced")
        lbl_enh_en.get_style_context().add_class("seg-en")
        vbox_enh.pack_start(lbl_enh_zh, False, False, 0)
        vbox_enh.pack_start(lbl_enh_en, False, False, 0)
        self.gm_btn_mode_enh.add(vbox_enh)
        self.gm_btn_mode_enh.connect("clicked", lambda _: self._set_run_mode("enhanced"))
        seg_box.pack_start(self.gm_btn_mode_enh, True, True, 0)

        # 原生模式按钮
        self.gm_btn_mode_nat = Gtk.Button()
        self.gm_btn_mode_nat.get_style_context().add_class("segmented-btn")
        self.gm_btn_mode_nat.get_style_context().add_class("gm-segmented-btn")
        self.gm_btn_mode_nat.get_style_context().add_class("segmented-btn-active" if is_native else "segmented-btn-inactive")
        vbox_nat = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        vbox_nat.set_valign(Gtk.Align.CENTER)
        lbl_nat_zh = Gtk.Label(label="原生模式")
        lbl_nat_zh.get_style_context().add_class("seg-zh")
        lbl_nat_en = Gtk.Label(label="Original")
        lbl_nat_en.get_style_context().add_class("seg-en")
        vbox_nat.pack_start(lbl_nat_zh, False, False, 0)
        vbox_nat.pack_start(lbl_nat_en, False, False, 0)
        self.gm_btn_mode_nat.add(vbox_nat)
        self.gm_btn_mode_nat.connect("clicked", lambda _: self._set_run_mode("native"))
        seg_box.pack_start(self.gm_btn_mode_nat, True, True, 0)

        mode_card.pack_start(seg_box, True, True, 0)
        mode_card.set_hexpand(True)
        mode_card.set_halign(Gtk.Align.FILL)
        right_col.pack_start(mode_card, False, False, 0)
        
        # 2. TUN 模式控制区 (置灰并提示)
        tun_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        tun_box.get_style_context().add_class("gm-card")
        tun_box.set_hexpand(True)
        tun_box.set_halign(Gtk.Align.FILL)
        
        tun_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        tun_lbl = Gtk.Label(label=_T("TUN模式"), xalign=0, use_markup=True)
        tun_lbl.get_style_context().add_class("gm-row-title")
        tun_hbox.pack_start(tun_lbl, True, True, 0)
        
        self.gm_tun_switch = Gtk.Switch()
        self.gm_tun_switch.set_active(self.settings.get("TunMode", False))
        self.gm_tun_switch.set_valign(Gtk.Align.CENTER)
        self.gm_tun_switch.get_style_context().add_class("gm-tun-switch")
        self.gm_tun_switch._card = tun_box
        self.gm_tun_switch._lbl = tun_lbl
        tun_ready = self._is_tun_ready()
        self.gm_tun_switch.set_sensitive(True)
        tun_box.set_sensitive(True)
        self.gm_tun_switch.connect("notify::active", self._gm_on_tun_switch)
        tun_hbox.pack_end(self.gm_tun_switch, False, False, 0)
        tun_box.pack_start(tun_hbox, False, False, 0)

        if not tun_ready:
            tun_hint = Gtk.Label(
                label="* 需先在桌面模式开启一次 TUN 完成授权 / Authorize once in Desktop Mode",
                xalign=0,
                use_markup=True,
            )
            tun_hint.override_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0.9, 0.2, 0.2, 1))
            tun_box.pack_start(tun_hint, False, False, 0)
        
        _bind_card_toggle(tun_box, self.gm_tun_switch)
        right_col.pack_start(tun_box, False, False, 0)
        
        # 3. 网络门户检测 (Switch)
        portal_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        portal_box.get_style_context().add_class("gm-card")
        portal_box.set_hexpand(True)
        portal_box.set_halign(Gtk.Align.FILL)
        
        portal_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        portal_lbl = Gtk.Label(label=_T("禁用门户检测"), xalign=0, use_markup=True)
        portal_lbl.get_style_context().add_class("gm-row-title")
        portal_hbox.pack_start(portal_lbl, True, True, 0)
        
        self.gm_portal_switch = Gtk.Switch()
        if self._is_portal_disabled():
            self.gm_portal_switch.set_active(True)
        self.gm_portal_switch.set_valign(Gtk.Align.CENTER)
        self.gm_portal_switch.get_style_context().add_class("gm-tun-switch")
        self.gm_portal_switch._card = portal_box
        self.gm_portal_switch._lbl = portal_lbl
        nm_ready = self._is_nm_ready()
        self.gm_portal_switch.set_sensitive(nm_ready)
        portal_box.set_sensitive(nm_ready)
        self.gm_portal_switch.connect("notify::active", self._on_portal_switch_toggled)
        portal_hbox.pack_end(self.gm_portal_switch, False, False, 0)
        portal_box.pack_start(portal_hbox, False, False, 0)
        
        if not nm_ready:
            portal_hint = Gtk.Label(label="* Root privilege not available in GameMode. Configure in Desktop Mode", xalign=0, use_markup=True)
            portal_hint.override_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0.9, 0.2, 0.2, 1))
            portal_box.pack_start(portal_hint, False, False, 0)
        
        _bind_card_toggle(portal_box, self.gm_portal_switch)
        right_col.pack_start(portal_box, False, False, 0)
        
        # 4. 开机自启 (独立卡片区块，放到禁用门户检测下面)
        auto_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        auto_box.get_style_context().add_class("gm-card")
        auto_box.set_hexpand(True)
        auto_box.set_halign(Gtk.Align.FILL)
        
        auto_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        auto_lbl = Gtk.Label(label=_T("开机自启"), xalign=0, use_markup=True)
        auto_lbl.get_style_context().add_class("gm-row-title")
        auto_hbox.pack_start(auto_lbl, True, True, 0)
        
        self.gm_autostart_switch = Gtk.Switch()
        if self._is_autostart_enabled():
            self.gm_autostart_switch.set_active(True)
        self.gm_autostart_switch.set_valign(Gtk.Align.CENTER)
        self.gm_autostart_switch.get_style_context().add_class("gm-tun-switch")
        self.gm_autostart_switch._card = auto_box
        self.gm_autostart_switch._lbl = auto_lbl
        self.gm_autostart_switch.connect("notify::active", self._on_autostart_switch_toggled)
        auto_hbox.pack_end(self.gm_autostart_switch, False, False, 0)
        auto_box.pack_start(auto_hbox, False, False, 0)
        
        _bind_card_toggle(auto_box, self.gm_autostart_switch)
        right_col.pack_start(auto_box, False, False, 0)
        
        # 5. 服务控制 (独立卡片块 - 同步桌面按运行状态动态切换显示)
        ctrl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        ctrl_box.get_style_context().add_class("gm-card")
        ctrl_box.set_hexpand(True)
        ctrl_box.set_halign(Gtk.Align.FILL)
        
        is_running = self._is_core_running()
        srv_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        srv_box.set_hexpand(True)
        self.gm_srv_box = srv_box
        self.gm_btn_start = self._gm_make_two_line_btn("启动服务", "Start Service", "gm-btn-success", self._on_start_engine, "media-playback-start-symbolic", icon_size=24)
        self.gm_btn_restart = self._gm_make_two_line_btn("重启服务", "Restart Service", "gm-btn-warning", self._on_restart_engine, "view-refresh-symbolic", icon_size=24)
        self.gm_btn_stop = self._gm_make_two_line_btn("停止服务", "Stop Service", "gm-btn-danger", self._on_stop_engine, "media-playback-stop-symbolic", icon_size=24)
        srv_box.pack_start(self.gm_btn_start, True, True, 0)
        srv_box.pack_start(self.gm_btn_restart, True, True, 0)
        srv_box.pack_start(self.gm_btn_stop, True, True, 0)
        if is_running:
            srv_box.set_homogeneous(True)
            self.gm_btn_start.set_no_show_all(True)
            self.gm_btn_start.hide()
            self.gm_btn_start.set_sensitive(False)
            self.gm_btn_restart.set_no_show_all(False)
            self.gm_btn_restart.set_sensitive(True)
            self.gm_btn_stop.set_no_show_all(False)
            self.gm_btn_stop.set_sensitive(True)
        else:
            srv_box.set_homogeneous(False)
            self.gm_btn_start.set_no_show_all(False)
            self.gm_btn_start.set_sensitive(True)
            self.gm_btn_restart.set_no_show_all(True)
            self.gm_btn_restart.hide()
            self.gm_btn_restart.set_sensitive(False)
            self.gm_btn_stop.set_no_show_all(True)
            self.gm_btn_stop.hide()
            self.gm_btn_stop.set_sensitive(False)
        ctrl_box.pack_start(srv_box, True, True, 0)
        
        right_col.pack_start(ctrl_box, False, False, 0)
        
        # 统一游戏模式下 3 个拨杆开关的尺寸
        self.gm_switches_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.BOTH)
        self.gm_switches_group.add_widget(self.gm_tun_switch)
        self.gm_switches_group.add_widget(self.gm_portal_switch)
        self.gm_switches_group.add_widget(self.gm_autostart_switch)
        
        # 6. 退出面板按钮 (中性深板岩蓝，不带危险确认语义)
        btn_exit = self._gm_make_two_line_btn("退出面板", "Close Panel", "gm-btn-primary gm-btn-exit", lambda x: self._on_quit_app(), "application-exit-symbolic", icon_size=28)
        btn_exit.set_hexpand(True)
        btn_exit.set_halign(Gtk.Align.FILL)
        self.gm_btn_exit = btn_exit
        right_col.pack_start(btn_exit, False, False, 0)
        
        return root


    def find_focusable_widgets(self, container=None):
        """递归查找当前可见容器内所有可聚焦且启用的控件"""
        if container is None:
            container = self
        res = []
        if isinstance(container, Gtk.Stack):
            vis = container.get_visible_child()
            if vis:
                res.extend(self.find_focusable_widgets(vis))
            return res
        for child in container.get_children():
            if not child.get_visible() or not child.get_mapped():
                continue
            if child.get_can_focus() and child.get_sensitive():
                # 排除非叶子容器 (如 ScrolledWindow, Viewport, Box, Grid, Stack 等纯布局容器)
                if not isinstance(child, (Gtk.ScrolledWindow, Gtk.Viewport, Gtk.Box, Gtk.Grid, Gtk.Stack)):
                    res.append(child)
            if isinstance(child, Gtk.Container):
                res.extend(self.find_focusable_widgets(child))
        return res


    def _navigate_panel_view(self, cur, direction):
        """主面板 (Dashboard) 手柄/键盘严格屏幕几何与层级导航"""
        sidebar = [
            getattr(self, 'btn_nav_panel', None),
            getattr(self, 'btn_nav_nodes', None),
            getattr(self, 'btn_nav_advanced', None),
            getattr(self, 'btn_nav_webui', None),
            getattr(self, 'btn_nav_update', None)
        ]
        sidebar = [b for b in sidebar if b and b.get_visible() and b.get_sensitive()]
        
        r_modes = [getattr(self, 'gm_btn_mode_enh', None), getattr(self, 'gm_btn_mode_nat', None)]
        r_tun = getattr(self, 'gm_tun_switch', None)
        r_portal = getattr(self, 'gm_portal_switch', None)
        r_autostart = getattr(self, 'gm_autostart_switch', None)
        r_services = [
            b for b in (
                getattr(self, 'gm_btn_start', None),
                getattr(self, 'gm_btn_restart', None),
                getattr(self, 'gm_btn_stop', None),
            )
            if b and b.get_visible() and b.get_sensitive()
        ]
        r_exit = getattr(self, 'gm_btn_exit', None)
        
        # 1. 无焦点时默认聚焦增强模式
        if not cur:
            return r_modes[0] or (sidebar[0] if sidebar else None)
            
        # 2. 焦点在侧边栏 (Sidebar)
        if cur in sidebar:
            s_idx = sidebar.index(cur)
            if direction == 'down':
                if s_idx < len(sidebar) - 1:
                    return sidebar[s_idx + 1]
                return cur
            elif direction == 'up':
                if s_idx > 0:
                    return sidebar[s_idx - 1]
                return cur
            elif direction == 'left':
                return cur
            elif direction == 'right':
                if cur == getattr(self, 'btn_nav_panel', None):
                    return r_modes[0] # 右键是增强模式
                elif cur == getattr(self, 'btn_nav_nodes', None):
                    if r_tun and r_tun.get_sensitive():
                        return r_tun
                    return r_modes[0]
                elif cur == getattr(self, 'btn_nav_advanced', None):
                    if r_tun and r_tun.get_sensitive():
                        return r_tun
                    return r_modes[0]
                elif cur == getattr(self, 'btn_nav_webui', None):
                    if r_portal and r_portal.get_sensitive():
                        return r_portal
                    return r_autostart or r_modes[0]
                elif cur == getattr(self, 'btn_nav_update', None):
                    return r_services[0] if r_services else (r_exit if r_exit and r_exit.get_visible() else r_autostart)
                return r_modes[0]

        # 3. 焦点在 增强模式 / 原生模式 (Row 0)
        if cur in r_modes:
            m_idx = r_modes.index(cur)
            if direction == 'left':
                if m_idx > 0:
                    return r_modes[m_idx - 1] # 原生模式左键是增强模式
                return sidebar[0] if sidebar else cur # 增强模式左键是侧边栏面板
            elif direction == 'right':
                if m_idx < len(r_modes) - 1:
                    return r_modes[m_idx + 1] # 增强模式右键是原生模式
                return cur # 再右键就没有了 (停留)
            elif direction == 'up':
                return cur
            elif direction == 'down':
                # 增强/原生模式下键是 TUN 模式（若 TUN 禁用则跳到门户检测）
                if r_tun and r_tun.get_sensitive():
                    return r_tun
                if r_portal and r_portal.get_sensitive():
                    return r_portal
                return r_autostart or cur

        # 4. 焦点在 TUN 模式开关 (Row 1)
        if cur == r_tun:
            if direction == 'up':
                return r_modes[0] # 上键是增强模式
            elif direction == 'down':
                if r_portal and r_portal.get_sensitive():
                    return r_portal
                return r_autostart or cur
            elif direction == 'left':
                return sidebar[0] if sidebar else cur # 返回侧边栏面板
            elif direction == 'right':
                return cur # 再右键没有了

        # 5. 焦点在 禁用门户检测开关 (Row 2)
        if cur == r_portal:
            if direction == 'up':
                if r_tun and r_tun.get_sensitive():
                    return r_tun
                return r_modes[0]
            elif direction == 'down':
                return r_autostart or (r_services[0] if r_services else (r_exit if r_exit and r_exit.get_visible() else cur))
            elif direction == 'left':
                return sidebar[0] if sidebar else cur # 返回侧边栏面板
            elif direction == 'right':
                return cur

        # 6. 焦点在 开机自启开关 (Row 3)
        if cur == r_autostart:
            if direction == 'up':
                if r_portal and r_portal.get_sensitive():
                    return r_portal
                if r_tun and r_tun.get_sensitive():
                    return r_tun
                return r_modes[0]
            elif direction == 'down':
                return r_services[0] if r_services else (r_exit if r_exit and r_exit.get_visible() else cur)
            elif direction == 'left':
                return sidebar[0] if sidebar else cur # 返回侧边栏面板
            elif direction == 'right':
                return cur

        # 7. 焦点在 服务控制按钮组 (Row 4)
        if cur in r_services:
            s_idx = r_services.index(cur)
            if direction == 'left':
                if s_idx > 0:
                    return r_services[s_idx - 1]
                return sidebar[0] if sidebar else cur # 最左侧按钮点左返回侧边栏面板
            elif direction == 'right':
                if s_idx < len(r_services) - 1:
                    return r_services[s_idx + 1]
                return cur
            elif direction == 'up':
                return r_autostart or (r_portal if r_portal and r_portal.get_sensitive() else r_modes[0])
            elif direction == 'down':
                if r_exit and r_exit.get_visible():
                    return r_exit
                return cur

        # 8. 焦点在 退出按钮
        if cur == r_exit:
            if direction == 'up':
                return r_services[0] if r_services else (r_autostart or cur)
            elif direction == 'left':
                return sidebar[0] if sidebar else cur # 返回侧边栏面板
            elif direction in ('right', 'down'):
                return cur

        return None


    def _navigate_nodes_view(self, cur, direction):
        """节点管理页 (Nodes) 手柄/键盘严格屏幕几何与层级导航"""
        sidebar = [
            getattr(self, 'btn_nav_panel', None),
            getattr(self, 'btn_nav_nodes', None),
            getattr(self, 'btn_nav_advanced', None),
            getattr(self, 'btn_nav_webui', None),
            getattr(self, 'btn_nav_update', None)
        ]
        sidebar = [b for b in sidebar if b and b.get_visible() and b.get_sensitive()]

        # 顶部栏元素：[ 代理组, (代理集合), 直连, 规则, 全局 ]
        top_bar_items = []
        if getattr(self, 'btn_tab_groups', None) and self.btn_tab_groups.get_visible():
            top_bar_items.append(self.btn_tab_groups)
        if getattr(self, 'btn_tab_providers', None) and self.btn_tab_providers.get_visible():
            top_bar_items.append(self.btn_tab_providers)
        for m in ("direct", "rule", "global"):
            btn_m = getattr(self, 'mode_btns', {}).get(m)
            if btn_m and btn_m.get_visible():
                top_bar_items.append(btn_m)

        # 获取左列与右列的所有策略组或代理集合
        is_prov_tab = (getattr(self, '_current_nodes_tab', 'groups') == "providers")
        left_g = []
        right_g = []
        if is_prov_tab:
            if hasattr(self, 'providers_col_left'):
                left_g = [c for c in self.providers_col_left.get_children() if isinstance(c, ProxyProviderCard) and c.get_visible()]
            if hasattr(self, 'providers_col_right'):
                right_g = [c for c in self.providers_col_right.get_children() if isinstance(c, ProxyProviderCard) and c.get_visible()]
        else:
            if hasattr(self, 'groups_col_left'):
                left_g = [c for c in self.groups_col_left.get_children() if isinstance(c, ProxyGroupHeaderCard) and c.get_visible()]
            if hasattr(self, 'groups_col_right'):
                right_g = [c for c in self.groups_col_right.get_children() if isinstance(c, ProxyGroupHeaderCard) and c.get_visible()]

        # 1. 无焦点时，默认对准激活节点，或首个代理组Tab
        if not cur:
            if is_prov_tab:
                if left_g: return left_g[0].btn_header
                return getattr(self, 'btn_tab_providers', top_bar_items[0] if top_bar_items else None)
            for card in getattr(self, '_node_cards', {}).values():
                if card.get_visible() and getattr(card, 'is_active', False):
                    return card
            return top_bar_items[0] if top_bar_items else (sidebar[1] if len(sidebar) > 1 else None)

        # 2. 焦点在侧边栏 (Sidebar)
        if cur in sidebar:
            s_idx = sidebar.index(cur)
            if direction == 'down':
                if s_idx < len(sidebar) - 1:
                    return sidebar[s_idx + 1]
                return cur
            elif direction == 'up':
                if s_idx > 0:
                    return sidebar[s_idx - 1]
                return cur
            elif direction == 'left':
                return cur
            elif direction == 'right':
                if is_prov_tab:
                    if left_g: return left_g[0].btn_header
                    return getattr(self, 'btn_tab_providers', top_bar_items[0] if top_bar_items else cur)
                # 从侧边栏右跳入：优先聚焦当前活跃节点；若无则聚焦当前展开的组或顶部Tab
                for card in getattr(self, '_node_cards', {}).values():
                    if card.get_visible() and getattr(card, 'is_active', False):
                        return card
                if left_g:
                    return left_g[0].btn_header
                return top_bar_items[0] if top_bar_items else cur

        # 3. 焦点在顶部栏 (代理组, 代理集合, 直连, 规则, 全局)
        if cur in top_bar_items:
            tb_idx = top_bar_items.index(cur)
            if direction == 'left':
                if tb_idx > 0:
                    return top_bar_items[tb_idx - 1]
                # 最左侧点左，返回侧边栏节点按钮
                return getattr(self, 'btn_nav_nodes', sidebar[1] if len(sidebar) > 1 else sidebar[0])
            elif direction == 'right':
                if tb_idx < len(top_bar_items) - 1:
                    return top_bar_items[tb_idx + 1]
                return cur # 全局按钮再按右没有了 (停留)
            elif direction == 'up':
                return cur # 顶部停留
            elif direction == 'down':
                if is_prov_tab:
                    if left_g: return left_g[0].btn_header
                    if right_g: return right_g[0].btn_header
                    return cur
                # 顶部栏按下键：左半区跳入左列首个组，右半区跳入右列首个组
                if tb_idx < 2 and left_g:
                    return left_g[0].btn_header
                elif right_g:
                    return right_g[0].btn_header
                elif left_g:
                    return left_g[0].btn_header
                return cur

        # 4. 焦点在策略组或代理集合头部按钮 (btn_header, 测速/健康检查, 更新, 展开收起)
        g_card = getattr(cur, '_group_card', None)
        if g_card and isinstance(g_card, (ProxyGroupHeaderCard, ProxyProviderCard)):
            if isinstance(g_card, ProxyProviderCard):
                h_btns = [getattr(g_card, 'btn_header', None), getattr(g_card, 'btn_hc', None), getattr(g_card, 'btn_up', None), getattr(g_card, 'btn_toggle', None)]
            else:
                h_btns = [getattr(g_card, 'btn_header', None), getattr(g_card, 'btn_speed', None), getattr(g_card, 'btn_toggle', None)]
            h_btns = [b for b in h_btns if b and b.get_visible()]
            if cur in h_btns:
                h_idx = h_btns.index(cur)
                in_left = (g_card in left_g)
                col_list = left_g if in_left else right_g
                other_col_list = right_g if in_left else left_g
                g_idx = col_list.index(g_card) if g_card in col_list else 0

                if direction == 'left':
                    if h_idx > 0:
                        return h_btns[h_idx - 1] # 水平向左轮转微型按钮
                    # 组头点左：如果在左列，返回侧边栏节点；如果在右列，跨列跳到左列对应组的展开按钮
                    if in_left:
                        return getattr(self, 'btn_nav_nodes', sidebar[1] if len(sidebar) > 1 else sidebar[0])
                    else:
                        if g_idx < len(other_col_list):
                            return getattr(other_col_list[g_idx], 'btn_toggle', other_col_list[g_idx].btn_header)
                        return other_col_list[-1].btn_header if other_col_list else cur

                elif direction == 'right':
                    if h_idx < len(h_btns) - 1:
                        return h_btns[h_idx + 1] # 水平向右轮转微型按钮
                    # 最右侧展开收起按钮点右：如果在左列，跨列跳到右列对应组的组头；如果在右列，再右键没有了
                    if in_left and other_col_list:
                        if g_idx < len(other_col_list):
                            return other_col_list[g_idx].btn_header
                        return other_col_list[-1].btn_header
                    return cur

                elif direction == 'up':
                    if g_idx == 0:
                        # 顶端首个策略组/集合点上，进入顶部栏！
                        if is_prov_tab:
                            return getattr(self, 'btn_tab_providers', None) or (top_bar_items[0] if top_bar_items else cur)
                        if in_left:
                            return top_bar_items[0] if top_bar_items else cur # 代理组
                        else:
                            # 右列顶端点上，对应出站模式 (规则/直连)
                            return getattr(self, 'mode_btns', {}).get('rule') or (top_bar_items[-1] if top_bar_items else cur)
                    # 否则跳到本列上一个组/集合
                    prev_g = col_list[g_idx - 1]
                    if prev_g.is_expanded and getattr(prev_g, '_node_cards_list', None):
                        # 上一个组若展开，跳到其最后一行第 0 列节点
                        last_row = getattr(prev_g, '_max_row', 0)
                        return prev_g._node_grid_map.get((last_row, 0), prev_g._node_cards_list[-1])
                    return prev_g.btn_header

                elif direction == 'down':
                    # 如果当前策略组/集合已展开，下键进入其第 0 排节点！
                    if g_card.is_expanded and getattr(g_card, '_node_cards_list', None):
                        # 优先聚焦该组已选中的活跃节点
                        for c in g_card._node_cards_list:
                            if getattr(c, 'is_active', False):
                                return c
                        return g_card._node_grid_map.get((0, 0), g_card._node_cards_list[0])
                    # 若未展开，跳到本列下一个组/集合
                    if g_idx < len(col_list) - 1:
                        return col_list[g_idx + 1].btn_header
                    return cur

        # 5. 焦点在节点卡片 (ProxyNodeCard)
        if isinstance(cur, ProxyNodeCard):
            g_card = getattr(cur, '_group_card', None)
            row = getattr(cur, '_row', 0)
            col = getattr(cur, '_col', 0)
            grid_map = getattr(g_card, '_node_grid_map', {})
            max_row = getattr(g_card, '_max_row', row)
            max_col_in_row = max([c for (r, c) in grid_map.keys() if r == row], default=col)
            
            in_left = (g_card in left_g) if g_card else True
            col_list = left_g if in_left else right_g
            g_idx = col_list.index(g_card) if (g_card and g_card in col_list) else 0

            if direction == 'up':
                if row > 0:
                    target_card = grid_map.get((row - 1, col))
                    if not target_card:
                        candidates = [(c_col, c_w) for (r, c_col), c_w in grid_map.items() if r == row - 1]
                        if candidates:
                            candidates.sort(key=lambda x: abs(x[0] - col))
                            target_card = candidates[0][1]
                    if target_card:
                        return target_card
                # 节点如果是最上面一行 (row == 0)，再点上就是节点组！
                if g_card and hasattr(g_card, 'btn_header'):
                    return g_card.btn_header
                return cur

            elif direction == 'down':
                if row < max_row:
                    target_card = grid_map.get((row + 1, col))
                    if not target_card:
                        candidates = [(c_col, c_w) for (r, c_col), c_w in grid_map.items() if r == row + 1]
                        if candidates:
                            candidates.sort(key=lambda x: abs(x[0] - col))
                            target_card = candidates[0][1]
                    if target_card:
                        return target_card
                # 如果是最后一行，向下跳到本列下一个组的组头
                if g_idx < len(col_list) - 1:
                    return col_list[g_idx + 1].btn_header
                return cur

            elif direction == 'left':
                if col > 0:
                    target_card = grid_map.get((row, col - 1))
                    if target_card:
                        return target_card
                # 最左列卡片点左：如果位于左列，返回侧边栏节点；若位于右列，跨列跳到左列对应组
                if in_left:
                    return getattr(self, 'btn_nav_nodes', sidebar[1] if len(sidebar) > 1 else sidebar[0])
                else:
                    if g_idx < len(left_g):
                        return left_g[g_idx].btn_header
                    return left_g[-1].btn_header if left_g else cur

            elif direction == 'right':
                if col < max_col_in_row:
                    target_card = grid_map.get((row, col + 1))
                    if target_card:
                        return target_card
                # 最右列点右：如果位于左列且右列有对应组，跨列跳到右列对应组组头
                if in_left and right_g:
                    if g_idx < len(right_g):
                        return right_g[g_idx].btn_header
                    return right_g[-1].btn_header
                # 右列最右侧再点右：停留（再右键就没有了）
                return cur

        return None


    def _navigate_geometric_fallback(self, cur, direction):
        all_w = self.find_focusable_widgets()
        if not all_w:
            return None
        if not cur or cur not in all_w:
            return all_w[0]

        c_alloc = cur.get_allocation()
        c_pt = cur.translate_coordinates(self, c_alloc.width / 2, c_alloc.height / 2)
        if not c_pt:
            return cur
        cx, cy = c_pt

        best = None
        best_score = float('inf')
        for w in all_w:
            if w is cur:
                continue
            w_alloc = w.get_allocation()
            w_pt = w.translate_coordinates(self, w_alloc.width / 2, w_alloc.height / 2)
            if not w_pt:
                continue
            wx, wy = w_pt
            dx = wx - cx
            dy = wy - cy

            if direction == 'right' and dx > 15:
                score = dx + 2.5 * abs(dy)
            elif direction == 'left' and dx < -15:
                score = (-dx) + 2.5 * abs(dy)
            elif direction == 'down' and dy > 15:
                score = dy + 2.5 * abs(dx)
            elif direction == 'up' and dy < -15:
                score = (-dy) + 2.5 * abs(dx)
            else:
                continue

            if score < best_score:
                best_score = score
                best = w

        if best:
            best.grab_focus()
            self._ensure_widget_visible(best)
            return best
        return cur


    def navigate_focus(self, direction):
        """手柄与键盘严格 2D 空间几何与层级焦点导航 (支持按住连续重力加速度滚动)"""
        cur = self.get_focus()
        import time
        now = time.time()
        last_t = getattr(self, '_last_nav_time', 0.0)
        last_d = getattr(self, '_last_nav_dir', None)

        # 连续长按同方向检测 (重力加速度平滑递增)
        is_held = (direction == last_d and (now - last_t) < 0.28)
        if is_held:
            hold_count = getattr(self, '_nav_hold_count', 0) + 1
            hold_start = getattr(self, '_nav_hold_start', now)
        else:
            hold_count = 0
            hold_start = now
        self._nav_hold_count = hold_count
        self._nav_hold_start = hold_start
        held_duration = now - hold_start

        # 动态防抖节流间隔：从初期的 140ms 随长按次数与时长平滑降至最低 25ms (毫秒级急速连点)
        min_interval = max(0.025, 0.14 - min(0.115, hold_count * 0.012))
        if direction == last_d and (now - last_t) < min_interval:
            return cur

        self._last_nav_time = now
        self._last_nav_dir = direction

        current_view = self.view_stack.get_visible_child_name() if hasattr(self, 'view_stack') else 'panel'
        target = None
        if current_view == 'panel':
            target = self._navigate_panel_view(cur, direction)
        elif current_view == 'nodes':
            target = self._navigate_nodes_view(cur, direction)
            # 重力加速度推移：在节点页按住下键超过 0.30 秒时，根据时长产生指数级加速度推移当前视口
            if direction == 'down' and held_duration > 0.30:
                is_prov = (getattr(self, '_current_nodes_tab', 'groups') == 'providers')
                scrolled = self.scrolled_prov if is_prov else getattr(self, 'scrolled_groups', None)
                if scrolled:
                    adj = scrolled.get_vadjustment()
                    if adj:
                        accel = min(12.0, 1.0 + (held_duration - 0.30) * 3.5)
                        step = 25.0 * accel
                        new_val = min(adj.get_upper() - adj.get_page_size(), adj.get_value() + step)
                        adj.set_value(new_val)

        if target is not None:
            if target is not cur and target.get_can_focus() and target.get_sensitive():
                target.grab_focus()
                self._ensure_widget_visible(target)
            return target

        fallback_target = self._navigate_geometric_fallback(cur, direction)
        if fallback_target:
            return fallback_target

        # 即使无法进一步移动焦点 (如到达列表最底部)，仍保持视口持续加速滚动
        if current_view == 'nodes' and direction == 'down' and held_duration > 0.30:
            is_prov = (getattr(self, '_current_nodes_tab', 'groups') == 'providers')
            scrolled = self.scrolled_prov if is_prov else getattr(self, 'scrolled_groups', None)
            if scrolled:
                adj = scrolled.get_vadjustment()
                if adj:
                    accel = min(12.0, 1.0 + (held_duration - 0.30) * 3.5)
                    step = 25.0 * accel
                    new_val = min(adj.get_upper() - adj.get_page_size(), adj.get_value() + step)
                    adj.set_value(new_val)
        return cur


    def trigger_confirm(self):
        """A 键 / Enter / 空格确认逻辑：切换拨杆开关或点击按钮"""
        focused = self.get_focus()
        if not focused:
            all_w = self.find_focusable_widgets()
            if all_w:
                all_w[0].grab_focus()
                self._ensure_widget_visible(all_w[0])
            return False
        if isinstance(focused, Gtk.Switch):
            if focused.get_sensitive():
                focused.set_active(not focused.get_active())
                return True
        elif hasattr(focused, 'clicked'):
            focused.clicked()
            return True
        elif hasattr(focused, 'activate'):
            focused.activate()
            return True
        return False


    def trigger_back(self):
        """B 键 / Esc / 退格返回逻辑：从节点页返回面板，在面板页退出应用"""
        current = self.view_stack.get_visible_child_name() if hasattr(self, 'view_stack') else 'panel'
        if current == 'nodes':
            self._on_nav_panel(None)
            if hasattr(self, 'btn_nav_panel'):
                self.btn_nav_panel.grab_focus()
            return "back_to_panel"
        else:
            self._on_quit_app()
            return "exit_app"


    def trigger_speed_test(self):
        """Y 键快捷测速：对当前焦点/鼠标悬停的单个节点或策略组触发测速"""
        target = self.get_focus()
        
        # 1. 若无焦点或焦点不在节点/组上，优先检查鼠标当前悬停的节点卡片
        if not target or not (isinstance(target, ProxyNodeCard) or hasattr(target, 'on_speed_test') or hasattr(target, '_group_card')):
            hovered = getattr(ProxyNodeCard, '_current_hovered_card', None)
            if hovered and hovered.get_visible():
                target = hovered

        # 2. 若仍无目标，检查当前展开策略组中的活跃节点卡片
        if not target or not (isinstance(target, ProxyNodeCard) or hasattr(target, 'on_speed_test') or hasattr(target, '_group_card')):
            for card in self._node_cards.values():
                if card.get_visible() and getattr(card, 'is_active', False):
                    target = card
                    break

        # 3. 若仍无目标，对首个可见的策略组触发整组测速
        if not target or not (isinstance(target, ProxyNodeCard) or hasattr(target, 'on_speed_test') or hasattr(target, '_group_card')):
            for g_card in self._group_cards.values():
                if g_card.get_visible():
                    target = g_card
                    break

        if not target:
            return False

        if isinstance(target, ProxyNodeCard) and getattr(target, 'on_delay_click', None):
            target.on_delay_click(target)
            return True
        gc = getattr(target, '_group_card', None)
        if gc and getattr(gc, 'on_speed_test', None):
            gc.on_speed_test(gc)
            return True
        if hasattr(target, 'on_speed_test') and callable(target.on_speed_test):
            target.on_speed_test(target)
            return True
        return False


    def _on_gm_key_press(self, widget, event):
        keyval = event.keyval
        focused = self.get_focus()
        is_entry = isinstance(focused, Gtk.Entry)
        
        # 1. 上下左右 2D 空间导航
        if keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up):
            self.navigate_focus('up')
            return True
        elif keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            self.navigate_focus('down')
            return True
        elif keyval in (Gdk.KEY_Left, Gdk.KEY_KP_Left):
            self.navigate_focus('left')
            return True
        elif keyval in (Gdk.KEY_Right, Gdk.KEY_KP_Right):
            self.navigate_focus('right')
            return True
            
        # 2. A 键 / Enter / 空格确认
        if not is_entry and keyval in (Gdk.KEY_A, Gdk.KEY_a):
            self.trigger_confirm()
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self.trigger_confirm()
            return True

        # 3. Y 键快捷测速 (在节点卡片或分组头部按 Y 触发测速)
        if not is_entry and keyval in (Gdk.KEY_Y, Gdk.KEY_y):
            if self.trigger_speed_test():
                return True

        # 4. B 键 / Esc / 退格返回或退出
        if not is_entry and keyval in (Gdk.KEY_B, Gdk.KEY_b):
            self.trigger_back()
            return True
        if keyval in (Gdk.KEY_Escape, Gdk.KEY_BackSpace):
            self.trigger_back()
            return True

        # 4. 标签页切换 (1/2, Tab, PageUp/Down, [ / ])
        if keyval in (Gdk.KEY_1, Gdk.KEY_bracketleft, Gdk.KEY_Page_Up):
            self._on_nav_panel(None)
            return True
        elif keyval in (Gdk.KEY_2, Gdk.KEY_bracketright, Gdk.KEY_Page_Down):
            self._on_nav_nodes(None)
            return True
        elif keyval == Gdk.KEY_Tab:
            current = self.view_stack.get_visible_child_name() if hasattr(self, 'view_stack') else "panel"
            if current == "panel":
                self._on_nav_nodes(None)
            else:
                self._on_nav_panel(None)
            return True

        # 5. 全屏切换 F11
        if keyval == Gdk.KEY_F11:
            win = self.get_window()
            if win and (win.get_state() & Gdk.WindowState.FULLSCREEN):
                self.unfullscreen()
            else:
                self.fullscreen()
            return True

        return False


    def _gm_make_card(self, title):
        """创建一个 Steam 风格的卡片容器"""
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.get_style_context().add_class("gm-card")
        card.set_margin_bottom(12)

        if title:
            lbl = Gtk.Label(label=title, xalign=0, use_markup=True)
            lbl.get_style_context().add_class("gm-card-title")
            card.pack_start(lbl, False, False, 0)

        return card


    def _gm_make_row(self, label_text, widget, desc_text=None):
        """创建一行设置项：左边标签(+描述) 右边控件"""
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.get_style_context().add_class("gm-row")

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        lbl = Gtk.Label(label=label_text, xalign=0, use_markup=True)
        lbl.get_style_context().add_class("gm-row-label")
        left.pack_start(lbl, False, False, 0)
        if desc_text:
            desc = Gtk.Label(label=desc_text, xalign=0)
            desc.get_style_context().add_class("gm-row-desc")
            left.pack_start(desc, False, False, 0)

        row.pack_start(left, True, True, 0)
        widget.set_valign(Gtk.Align.CENTER)
        row.pack_end(widget, False, False, 0)

        return row


    def _gm_make_two_line_btn(self, zh, en, css_class, callback, icon_name=None, icon_size=24):
        """游戏模式双行左对齐图文按钮"""
        btn = Gtk.Button()
        for c in css_class.split():
            btn.get_style_context().add_class(c)
        btn.set_can_focus(True)
        btn.set_valign(Gtk.Align.CENTER)
        
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        
        if icon_name:
            img = make_boxed_btn_image(icon_name, icon_size)
            box.pack_start(img, False, False, 0)
            
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        vbox.set_valign(Gtk.Align.CENTER)
        
        lbl_zh = Gtk.Label(label=zh)
        lbl_zh.get_style_context().add_class("gm-btn-lbl-zh")
        lbl_zh.set_xalign(0.0)
        
        lbl_en = Gtk.Label(label=en)
        lbl_en.get_style_context().add_class("gm-btn-lbl-en")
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


    def _gm_make_btn(self, label, css_class, callback, icon_name=None):
        """游戏模式按钮"""
        btn = Gtk.Button()
        for c in css_class.split():
            btn.get_style_context().add_class(c)
        btn.set_can_focus(True)
        btn.set_valign(Gtk.Align.CENTER)
        
        hbox = Gtk.Box(spacing=6)
        hbox.set_halign(Gtk.Align.CENTER)
        
        if icon_name:
            icon = make_boxed_btn_image(icon_name, 22 if "gm-btn-exit" in css_class else 20)
            hbox.pack_start(icon, False, False, 0)
            
        lbl = Gtk.Label(label=label, use_markup=True)
        lbl.set_justify(Gtk.Justification.CENTER)
        hbox.pack_start(lbl, False, False, 0)
        
        btn.add(hbox)
        btn._lbl = lbl
        btn.connect("clicked", callback)
        return btn


    def _gm_build_service_page(self):
        """页面 0：服务控制"""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(32)
        page.set_margin_end(32)
        page.set_margin_top(20)

        # 卡片 1：服务启停
        card1 = self._gm_make_card(_T("服务控制"))

        btn_row = Gtk.Box(spacing=8)
        btn_row.set_homogeneous(True)
        btn_row.pack_start(self._gm_make_btn(_T("▶ 启动"), "gm-btn-primary", self._on_start_engine), True, True, 0)
        btn_row.pack_start(self._gm_make_btn(_T("🔄 重启"), "gm-btn", self._on_restart_engine), True, True, 0)
        btn_row.pack_start(self._gm_make_btn(_T("⏹ 停止"), "gm-btn-danger", self._on_stop_engine), True, True, 0)
        card1.pack_start(btn_row, False, False, 0)

        page.pack_start(card1, False, False, 0)

        # 卡片 2：开关设置
        card2 = self._gm_make_card(_T("快捷开关"))

        # 模式切换
        is_native = self.settings.get("RunMode") == "native"
        self.gm_mode_switch = Gtk.Switch()
        self.gm_mode_switch.set_active(is_native)
        self.gm_mode_switch.connect("notify::active", self._gm_on_mode_switch)
        card2.pack_start(self._gm_make_row(
            _T("原生模式"),
            self.gm_mode_switch,
            _T("关闭 = 增强模式, 开启 = 原生模式")
        ), False, False, 0)

        card2.pack_start(Gtk.Separator(), False, False, 4)

        # TUN 开关
        is_tun = self.settings.get("TunMode", False)
        self.gm_tun_switch = Gtk.Switch()
        self.gm_tun_switch.set_active(is_tun)
        self.gm_tun_switch.connect("notify::active", self._gm_on_tun_switch)
        card2.pack_start(self._gm_make_row(
            _T("TUN 模式"),
            self.gm_tun_switch,
            _T("全局透明代理 (即时生效)")
        ), False, False, 0)

        card2.pack_start(Gtk.Separator(), False, False, 4)

        # 开机自启
        self.gm_autostart_switch = Gtk.Switch()
        if self._is_autostart_enabled():
            self.gm_autostart_switch.set_active(True)
        self.gm_autostart_switch.set_valign(Gtk.Align.CENTER)
        self.gm_autostart_switch.get_style_context().add_class("gm-tun-switch")
        self.gm_autostart_switch.connect("notify::active", self._on_autostart_switch_toggled)
        card2.pack_start(self._gm_make_row(
            _T("开机自启"),
            self.gm_autostart_switch,
            _T("系统启动时在后台运行")
        ), False, False, 0)

        page.pack_start(card2, False, False, 0)

        return page


    def _gm_on_mode_switch(self, switch, pspec):
        """游戏模式下的模式切换回调"""
        is_native = switch.get_active()
        self._set_run_mode("native" if is_native else "enhanced")


    def _gm_on_tun_switch(self, switch, pspec):
        """游戏模式下的 TUN 开关回调"""
        self._on_tun_switch_toggled(switch, pspec)


    def _gm_build_subscription_page(self):
        """页面 1：订阅管理"""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(32)
        page.set_margin_end(32)
        page.set_margin_top(20)

        # 自定义订阅
        card1 = self._gm_make_card(_T("自定义订阅地址"))

        urls = self._read_enhanced_urls_from_config()
        labels = ["主要地址 (1.Main Url)", "备用地址 (2.Back Url)", "额外地址 (3.Extra Url)"]
        self._gm_url_entries = []

        for i in range(3):
            entry = Gtk.Entry()
            entry.set_placeholder_text("请输入订阅地址")
            if i < len(urls) and urls[i]:
                entry.set_text(urls[i])
            entry.set_hexpand(True)
            self._gm_url_entries.append(entry)

            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            lbl = Gtk.Label(label=labels[i], xalign=0)
            lbl.get_style_context().add_class("gm-row-label")
            row.pack_start(lbl, False, False, 0)
            row.pack_start(entry, False, False, 0)
            card1.pack_start(row, False, False, 4)

        self.gm_btn_save = self._gm_make_btn(_T("保存地址"), "gm-btn-primary", self._gm_on_save_enhanced_urls)
        card1.pack_start(self.gm_btn_save, False, False, 4)

        page.pack_start(card1, False, False, 0)

        # 原生订阅
        card2 = self._gm_make_card(_T("原生订阅地址"))

        self.gm_native_entry = Gtk.Entry()
        self.gm_native_entry.set_placeholder_text(_T("请输入订阅地址"))
        self.gm_native_entry.set_text(self.settings.get("NativeUrl", ""))
        self.gm_native_entry.set_hexpand(True)

        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl = Gtk.Label(label="订阅地址", xalign=0)
        lbl.get_style_context().add_class("gm-row-label")
        row.pack_start(lbl, False, False, 0)
        row.pack_start(self.gm_native_entry, False, False, 0)
        card2.pack_start(row, False, False, 4)

        self.gm_btn_pull_native = self._gm_make_btn(_T("拉取原生配置"), "gm-btn-primary", self._gm_on_pull_native)
        card2.pack_start(self.gm_btn_pull_native, False, False, 4)

        page.pack_start(card2, False, False, 0)

        return page


    def _gm_on_save_enhanced_urls(self, btn):
        """游戏模式保存自定义订阅地址"""
        urls = [e.get_text().strip() for e in self._gm_url_entries]
        self._save_enhanced_urls_common(urls)


    def _gm_on_pull_native(self, btn):
        """游戏模式拉取原生配置"""
        self._on_pull_native(btn)


    def _gm_build_network_page(self):
        """页面 2：网络设置"""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(32)
        page.set_margin_end(32)
        page.set_margin_top(20)

        # 门户检测
        card1 = self._gm_make_card(_T("网络门户检测"))

        self.gm_portal_switch = Gtk.Switch()
        if self._is_portal_disabled():
            self.gm_portal_switch.set_active(True)
        self.gm_portal_switch.set_valign(Gtk.Align.CENTER)
        self.gm_portal_switch.get_style_context().add_class("gm-tun-switch")
        nm_ready = self._is_nm_ready()
        self.gm_portal_switch.set_sensitive(nm_ready)
        self.gm_portal_switch.connect("notify::active", self._on_portal_switch_toggled)
        card1.pack_start(self._gm_make_row(
            _T("禁用门户检测"),
            self.gm_portal_switch,
            _T("避免 SteamOS 在代理启动后显示 WiFi 叹号")
        ), False, False, 0)

        page.pack_start(card1, False, False, 0)

        # 控制面板
        card2 = self._gm_make_card(_T("代理控制面板 (Dashboard)"))

        desc2 = Gtk.Label(label=_T("在浏览器中打开 Zashboard Web 面板，查看流量和节点状态"), xalign=0, wrap=True, use_markup=True)
        desc2.get_style_context().add_class("gm-row-desc")
        card2.pack_start(desc2, False, False, 0)

        btn_panel = self._gm_make_btn(_T("打开面板"), "gm-btn-primary", self._on_open_panel)
        card2.pack_start(btn_panel, False, False, 0)

        page.pack_start(card2, False, False, 0)

        return page


    def _gm_build_advanced_page(self):
        """页面 3：高级配置"""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(32)
        page.set_margin_end(32)
        page.set_margin_top(20)

        card1 = self._gm_make_card(_T("高级增强控制"))

        desc = Gtk.Label(label="Editing via mouse and keyboard in Desktop Mode is recommended", xalign=0, wrap=True)
        desc.get_style_context().add_class("gm-row-desc")
        card1.pack_start(desc, False, False, 0)

        btn_row = Gtk.Box(spacing=8)
        btn_row.set_homogeneous(True)
        btn_row.pack_start(self._gm_make_btn(_T("编辑 Hosts"), "gm-btn", self._on_edit_hosts), True, True, 0)
        btn_row.pack_start(self._gm_make_btn(_T("编辑 DNS"), "gm-btn", self._on_edit_dns), True, True, 0)
        card1.pack_start(btn_row, False, False, 0)

        card1.pack_start(Gtk.Separator(), False, False, 8)

        btn_restore = self._gm_make_btn(_T("还原 config"), "gm-btn-danger", self._on_restore_config)
        card1.pack_start(btn_restore, False, False, 0)

        page.pack_start(card1, False, False, 0)


        return page


    def _gm_build_about_page(self):
        """页面 4：关于"""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(32)
        page.set_margin_end(32)
        page.set_margin_top(20)

        card = self._gm_make_card(_T("关于 Dekisugi"))

        info_lines = [
            ("项目", "Dekisugi - SteamOS 代理管理器"),
            ("架构", "零依赖单文件，Python3 + GTK3 原生"),
            ("特性", "桌面模式全功能面板 + 游戏模式原生控制台"),
            ("引擎", "Mihomo (Clash Meta) 内核"),
        ]

        for label, value in info_lines:
            row = Gtk.Box(spacing=12)
            row.set_margin_bottom(6)
            lbl = Gtk.Label(label=label, xalign=0)
            lbl.get_style_context().add_class("gm-row-label")
            lbl.set_size_request(60, -1)
            val = Gtk.Label(label=value, xalign=0, wrap=True)
            val.get_style_context().add_class("gm-row-desc")
            row.pack_start(lbl, False, False, 0)
            row.pack_start(val, True, True, 0)
            card.pack_start(row, False, False, 0)

        card.pack_start(Gtk.Separator(), False, False, 8)

        # 退出按钮
        exit_btn = self._gm_make_btn(_T("❌ 退出面板 (返回游戏)"), "gm-btn-danger", lambda w: self._on_quit_app())
        card.pack_start(exit_btn, False, False, 4)

        page.pack_start(card, False, False, 0)

        return page
