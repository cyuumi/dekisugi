"""Dekisugi module: steam/gamepad.py."""



class GamepadController:
    """A simple background thread to read /dev/input/js* and simulate GTK focus movements."""
    def __init__(self, window):
        self.window = window
        self.running = True
        
        # We need state to prevent continuous trigger when axis is held
        self.axis_state = {}
        import time
        self._last_btn_time = {}
        self._last_axis_time = 0.0
        
        # 连续长按加速度定时器与状态
        self._hold_timer = None
        self._held_direction = None
        self._hold_start_time = 0.0
        self._hold_step_delay = 0.20
        
        import threading
        self.thread = threading.Thread(target=self._poll_joystick, daemon=True)
        self.thread.start()

    def _start_hold_repeat(self, direction):
        import time
        self._held_direction = direction
        self._hold_start_time = time.time()
        self._hold_step_delay = 0.20
        self._schedule_next_hold_step()

    def _stop_hold_repeat(self):
        from gi.repository import GLib
        if self._hold_timer:
            GLib.source_remove(self._hold_timer)
            self._hold_timer = None
        self._held_direction = None

    def _schedule_next_hold_step(self):
        from gi.repository import GLib
        if not self._held_direction:
            return
        ms = int(max(25, self._hold_step_delay * 1000))
        self._hold_timer = GLib.timeout_add(ms, self._on_hold_step)

    def _on_hold_step(self):
        if not self._held_direction:
            return False
        import time
        self.window.navigate_focus(self._held_direction)
        # 加速度：延迟从 200ms 快速递减至 25ms (平滑加速)
        held_time = time.time() - self._hold_start_time
        self._hold_step_delay = max(0.025, 0.20 * (0.85 ** (held_time * 5)))
        self._schedule_next_hold_step()
        return False
        
    def _poll_joystick(self):
        import glob
        import struct
        from gi.repository import GLib, Gtk
        
        # Find first joystick
        js_devices = glob.glob('/dev/input/js*')
        if not js_devices:
            return
            
        try:
            with open(js_devices[0], 'rb') as f:
                while self.running:
                    evbuf = f.read(8)
                    if evbuf:
                        t, value, type_, number = struct.unpack('IhBB', evbuf)
                        
                        if type_ & 0x01: # button
                            if value == 1: # press
                                GLib.idle_add(self._handle_button, number, 1)
                            elif value == 0: # release
                                GLib.idle_add(self._handle_button, number, 0)
                                
                        elif type_ & 0x02: # axis
                            threshold = 16000
                            # Only trigger once per cross of threshold
                            is_active = abs(value) > threshold
                            last_state = self.axis_state.get(number, False)
                            
                            if is_active and not last_state:
                                self.axis_state[number] = True
                                GLib.idle_add(self._handle_axis, number, value, 1)
                            elif not is_active and last_state:
                                self.axis_state[number] = False
                                GLib.idle_add(self._handle_axis, number, value, 0)
        except Exception as e:
            pass

    def _handle_button(self, btn_num, state=1):
        if state == 0:
            if btn_num in (11, 12, 13, 14):
                self._stop_hold_repeat()
            return

        import time
        now = time.time()
        if now - self._last_btn_time.get(btn_num, 0.0) < 0.15:
            return
        self._last_btn_time[btn_num] = now

        # A button is usually 0, B is 1, X is 2, Y is 3
        if btn_num == 0:
            self.window.trigger_confirm()
        elif btn_num == 1:
            self.window.trigger_back()
        elif btn_num == 3: # Y button (Speed test)
            if hasattr(self.window, 'trigger_speed_test'):
                self.window.trigger_speed_test()
        elif btn_num == 4: # LB / L1
            if hasattr(self.window, '_on_nav_panel'):
                self.window._on_nav_panel(None)
        elif btn_num == 5: # RB / R1
            if hasattr(self.window, '_on_nav_nodes'):
                self.window._on_nav_nodes(None)
        elif btn_num == 11: # D-Pad Up
            self.window.navigate_focus('up')
            self._start_hold_repeat('up')
        elif btn_num == 12: # D-Pad Down
            self.window.navigate_focus('down')
            self._start_hold_repeat('down')
        elif btn_num == 13: # D-Pad Left
            self.window.navigate_focus('left')
        elif btn_num == 14: # D-Pad Right
            self.window.navigate_focus('right')

    def _handle_axis(self, axis_num, value, state=1):
        if state == 0:
            self._stop_hold_repeat()
            return

        import time
        now = time.time()
        if now - self._last_axis_time < 0.14:
            return
        self._last_axis_time = now

        direction = None
        if axis_num == 0: # L-Stick X
            direction = 'left' if value < -16000 else ('right' if value > 16000 else None)
        elif axis_num == 1: # L-Stick Y
            direction = 'up' if value < -16000 else ('down' if value > 16000 else None)
        elif axis_num == 6: # D-Pad Hat X
            direction = 'left' if value < 0 else ('right' if value > 0 else None)
        elif axis_num == 7: # D-Pad Hat Y
            direction = 'up' if value < 0 else ('down' if value > 0 else None)
            
        if direction:
            self.window.navigate_focus(direction)
            if direction in ('down', 'up'):
                self._start_hold_repeat(direction)
