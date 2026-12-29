"""Fault-injection & concurrency tests for core lifecycle, proxy locks, TUN verification, and resume heal.

Pure headless unittest suite (zero GTK/Cairo imports). Redirects LOG_DIR,
APP_ERROR_LOG, CONFIG_DIR, and INTENTIONAL_STOP_STAMP into a temporary
directory so live runtime state is never touched.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from dekisugi_app.common import constants, system_linux
from dekisugi_app.core import lifecycle

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestLifecycleFaultInjection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dekisugi_lc_test_")
        self.cfg_dir = os.path.join(self.tmp, "config")
        self.log_dir = os.path.join(self.cfg_dir, "log")
        self.err_log = os.path.join(self.log_dir, "app_error.log")
        self.stamp = os.path.join(self.cfg_dir, ".last_intentional_stop")
        os.makedirs(self.log_dir, exist_ok=True)
        self._patches = [
            mock.patch.object(constants, "LOG_DIR", self.log_dir),
            mock.patch.object(constants, "APP_ERROR_LOG", self.err_log),
            mock.patch.object(constants, "CONFIG_DIR", self.cfg_dir),
            mock.patch.object(lifecycle, "CONFIG_DIR", self.cfg_dir),
            mock.patch.object(lifecycle, "INTENTIONAL_STOP_STAMP", self.stamp),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 1. Core refuses to exit -> truthful False, no proxy clear, no DNS flush, logged ----
    def test_01_graceful_stop_refuses_exit_preserves_proxy_and_logs(self):
        clear_mock = mock.MagicMock()
        flush_mock = mock.MagicMock()
        with (
            mock.patch.object(lifecycle, "_is_core_process_alive", return_value=True),
            mock.patch.object(lifecycle, "_query_live_tun_state", return_value=False),
            mock.patch.object(lifecycle, "_ctrl_api_simple", return_value=True),
            mock.patch.object(lifecycle, "_list_mihomo_pids", side_effect=[[4242], [4242]]),
            mock.patch.object(lifecycle, "terminate_process_with_confirm", return_value=False),
            mock.patch.object(lifecycle, "clear_system_proxy_completely", clear_mock),
            mock.patch.object(lifecycle, "_flush_linux_dns_caches", flush_mock),
        ):
            ok = lifecycle.graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=False, base_dir=self.tmp)
            self.assertFalse(ok)
            clear_mock.assert_not_called()
            flush_mock.assert_not_called()
            self.assertTrue(os.path.isfile(self.err_log))
            with open(self.err_log, "r", encoding="utf-8") as f:
                log_text = f.read()
            self.assertIn("graceful_stop_core.still_alive", log_text)
            self.assertIn("4242", log_text)

        # stop_daemon_global must propagate False truthfully
        with mock.patch.object(lifecycle, "graceful_stop_core", return_value=False):
            self.assertFalse(lifecycle.stop_daemon_global(base_dir=self.tmp))

    # ---- 2. Core exits cleanly -> returns True, clears proxy & flushes DNS ----
    def test_02_graceful_stop_clean_exit_clears_proxy_and_flushes_dns(self):
        clear_mock = mock.MagicMock()
        flush_mock = mock.MagicMock()
        with (
            mock.patch.object(lifecycle, "_is_core_process_alive", return_value=True),
            mock.patch.object(lifecycle, "_query_live_tun_state", return_value=False),
            mock.patch.object(lifecycle, "_ctrl_api_simple", return_value=True),
            mock.patch.object(lifecycle, "_list_mihomo_pids", side_effect=[[5151], []]),
            mock.patch.object(lifecycle, "terminate_process_with_confirm", return_value=True),
            mock.patch.object(lifecycle, "clear_system_proxy_completely", clear_mock),
            mock.patch.object(lifecycle, "_flush_linux_dns_caches", flush_mock),
        ):
            ok = lifecycle.graceful_stop_core(skip_delayed_dns_flush=True, stop_systemd_service=False, base_dir=self.tmp)
            self.assertTrue(ok)
            clear_mock.assert_called_once_with(base_dir=self.tmp)
            flush_mock.assert_called_once()

        with mock.patch.object(lifecycle, "graceful_stop_core", return_value=True):
            self.assertTrue(lifecycle.stop_daemon_global(base_dir=self.tmp))

    # ---- 3. Concurrent apply_system_proxy_port & clear_system_proxy_completely serialized ----
    def test_03_system_proxy_lock_serializes_concurrent_calls(self):
        state = {"in_flight": 0, "max_in_flight": 0}
        state_guard = threading.Lock()

        def fake_capture(_argv, timeout=8.0, env=None, cwd=None):
            with state_guard:
                state["in_flight"] += 1
                state["max_in_flight"] = max(state["max_in_flight"], state["in_flight"])
            time.sleep(0.05)
            with state_guard:
                state["in_flight"] -= 1
            return True, "", "", 0

        with (
            mock.patch.object(system_linux, "snapshot_external_system_proxy", return_value=False),
            mock.patch.object(system_linux, "restore_saved_system_proxy_transactional", return_value=(False, False)),
            mock.patch.object(system_linux, "run_system_command_capture", side_effect=fake_capture),
        ):
            results = []
            threads = [
                threading.Thread(target=lambda: results.append(system_linux.apply_system_proxy_port(7890, base_dir=self.tmp))),
                threading.Thread(target=lambda: results.append(system_linux.clear_system_proxy_completely(base_dir=self.tmp))),
                threading.Thread(target=lambda: results.append(system_linux.apply_system_proxy_port(7891, base_dir=self.tmp))),
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=5)
            self.assertEqual(len(results), 3)
            self.assertTrue(all(results))
            self.assertEqual(state["max_in_flight"], 1)

    # ---- 4. CORE_LIFECYCLE_LOCK serializes across threads & allows same-thread re-entry ----
    def test_04_core_lifecycle_lock_reentrant_and_mutually_exclusive(self):
        # Same-thread re-entry must not deadlock
        with system_linux.CORE_LIFECYCLE_LOCK:
            with lifecycle.CORE_LIFECYCLE_LOCK:
                self.assertIs(system_linux.CORE_LIFECYCLE_LOCK, lifecycle.CORE_LIFECYCLE_LOCK)

        state = {"in_flight": 0, "max_in_flight": 0}
        state_guard = threading.Lock()

        def worker():
            with system_linux.CORE_LIFECYCLE_LOCK:
                with state_guard:
                    state["in_flight"] += 1
                    state["max_in_flight"] = max(state["max_in_flight"], state["in_flight"])
                time.sleep(0.04)
                with state_guard:
                    state["in_flight"] -= 1

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
        self.assertEqual(state["max_in_flight"], 1)

    # ---- 5. verify_live_tun_state catches false positives & succeeds on retry ----
    def test_05_verify_live_tun_state_mismatch_and_retry(self):
        with (
            mock.patch.object(lifecycle, "get_configured_controller_port", return_value=9090),
            mock.patch.object(lifecycle, "_query_live_tun_state", return_value=False),
        ):
            ok, last_live = lifecycle.verify_live_tun_state(True, base_dir=self.tmp, attempts=3, interval_sec=0.0)
            self.assertFalse(ok)
            self.assertFalse(last_live)

        with (
            mock.patch.object(lifecycle, "get_configured_controller_port", return_value=9090),
            mock.patch.object(lifecycle, "_query_live_tun_state", side_effect=[False, None, True]),
        ):
            ok, last_live = lifecycle.verify_live_tun_state(True, base_dir=self.tmp, attempts=4, interval_sec=0.0)
            self.assertTrue(ok)
            self.assertTrue(last_live)

    # ---- 6. diagnose_tun_environment classifies all 3 failure codes ----
    def test_06_diagnose_tun_environment(self):
        fake_bin = os.path.join(self.tmp, "bin", "mihomo")
        os.makedirs(os.path.dirname(fake_bin), exist_ok=True)
        with open(fake_bin, "wb") as f:
            f.write(b"stub")

        orig_exists = os.path.exists
        with mock.patch("os.path.exists", side_effect=lambda p: False if p == "/dev/net/tun" else orig_exists(p)):
            code, msg = system_linux.diagnose_tun_environment(self.tmp)
            self.assertEqual(code, "no_tun_device")
            self.assertIn("/dev/net/tun", msg)

        with (
            mock.patch("os.path.exists", side_effect=lambda p: True if p == "/dev/net/tun" else orig_exists(p)),
            mock.patch.object(system_linux, "resolve_system_tool", return_value="/usr/sbin/getcap"),
            mock.patch.object(system_linux, "run_system_command_capture", return_value=(True, "", "", 0)),
        ):
            code, msg = system_linux.diagnose_tun_environment(self.tmp)
            self.assertEqual(code, "missing_capability")
            self.assertIn("cap_net_admin", msg)

        with (
            mock.patch("os.path.exists", side_effect=lambda p: True if p == "/dev/net/tun" else orig_exists(p)),
            mock.patch.object(system_linux, "resolve_system_tool", return_value="/usr/sbin/getcap"),
            mock.patch.object(
                system_linux,
                "run_system_command_capture",
                return_value=(True, f"{fake_bin} cap_net_admin,cap_net_bind_service=ep\n", "", 0),
            ),
        ):
            code, _ = system_linux.diagnose_tun_environment(self.tmp)
            self.assertEqual(code, "tun_activate_failed")

    # ---- 7. heal_after_system_resume: dropped TUN, healthy TUN, stopped core, concurrent busy ----
    def test_07_heal_after_system_resume_paths(self):
        flush_mock = mock.MagicMock()
        ctrl_mock = mock.MagicMock(return_value=True)

        # (a) Core stopped -> skip
        with (
            mock.patch.object(lifecycle, "_is_core_process_alive", return_value=False),
            mock.patch.object(lifecycle, "_ctrl_api_simple", ctrl_mock),
            mock.patch.object(lifecycle, "_flush_linux_dns_caches", flush_mock),
        ):
            res = lifecycle.heal_after_system_resume(base_dir=self.tmp)
            self.assertEqual(res["status"], "skipped_not_running")
            ctrl_mock.assert_not_called()
            flush_mock.assert_not_called()

        # (b) TUN expected & dropped -> reload + DELETE /connections + flush DNS
        reload_mock = mock.MagicMock(return_value=(True, ""))
        with (
            mock.patch.object(lifecycle, "_is_core_process_alive", return_value=True),
            mock.patch.object(lifecycle, "get_configured_controller_port", return_value=9090),
            mock.patch.object(lifecycle, "_is_tun_enabled_in_active_yaml", return_value=True),
            mock.patch.object(lifecycle, "_query_live_tun_state", return_value=False),
            mock.patch.object(lifecycle, "_ctrl_api_simple", ctrl_mock),
            mock.patch.object(lifecycle, "_flush_linux_dns_caches", flush_mock),
        ):
            res = lifecycle.heal_after_system_resume(base_dir=self.tmp, reload_fn=reload_mock)
            self.assertEqual(res["status"], "healed")
            self.assertTrue(res["reloaded"])
            self.assertTrue(res["cleared_conns"])
            reload_mock.assert_called_once()
            ctrl_mock.assert_called_once_with("DELETE", "/connections", 9090, timeout=1.0)
            flush_mock.assert_called_once()

        # (c) TUN healthy -> no reload, still clears connections & flushes DNS
        reload_mock.reset_mock()
        ctrl_mock.reset_mock()
        flush_mock.reset_mock()
        with (
            mock.patch.object(lifecycle, "_is_core_process_alive", return_value=True),
            mock.patch.object(lifecycle, "get_configured_controller_port", return_value=9090),
            mock.patch.object(lifecycle, "_is_tun_enabled_in_active_yaml", return_value=True),
            mock.patch.object(lifecycle, "_query_live_tun_state", return_value=True),
            mock.patch.object(lifecycle, "_ctrl_api_simple", ctrl_mock),
            mock.patch.object(lifecycle, "_flush_linux_dns_caches", flush_mock),
        ):
            res = lifecycle.heal_after_system_resume(base_dir=self.tmp, reload_fn=reload_mock)
            self.assertEqual(res["status"], "healed")
            self.assertFalse(res["reloaded"])
            reload_mock.assert_not_called()
            ctrl_mock.assert_called_once_with("DELETE", "/connections", 9090, timeout=1.0)
            flush_mock.assert_called_once()

        # (d) Concurrent re-entry -> returns busy without queueing duplicate heal
        entered = threading.Event()
        release = threading.Event()

        def blocking_flush():
            entered.set()
            release.wait(timeout=3)

        with (
            mock.patch.object(lifecycle, "_is_core_process_alive", return_value=True),
            mock.patch.object(lifecycle, "get_configured_controller_port", return_value=9090),
            mock.patch.object(lifecycle, "_is_tun_enabled_in_active_yaml", return_value=False),
            mock.patch.object(lifecycle, "_query_live_tun_state", return_value=False),
            mock.patch.object(lifecycle, "_ctrl_api_simple", return_value=True),
            mock.patch.object(lifecycle, "_flush_linux_dns_caches", side_effect=blocking_flush),
        ):
            t = threading.Thread(target=lifecycle.heal_after_system_resume, kwargs={"base_dir": self.tmp})
            t.start()
            self.assertTrue(entered.wait(timeout=2))
            res_busy = lifecycle.heal_after_system_resume(base_dir=self.tmp)
            self.assertEqual(res_busy["status"], "busy")
            release.set()
            t.join(timeout=3)

    # ---- 8. cleanup_proxy_if_core_stopped & headless --cleanup-proxy isolation ----
    def test_08_cleanup_proxy_and_headless_flag_isolation(self):
        clear_mock = mock.MagicMock(return_value=True)
        flush_mock = mock.MagicMock()

        with (
            mock.patch.object(lifecycle, "_is_core_process_alive", return_value=True),
            mock.patch.object(lifecycle, "clear_system_proxy_completely", clear_mock),
            mock.patch.object(lifecycle, "_flush_linux_dns_caches", flush_mock),
        ):
            self.assertFalse(lifecycle.cleanup_proxy_if_core_stopped(base_dir=self.tmp))
            clear_mock.assert_not_called()
            flush_mock.assert_not_called()

        with (
            mock.patch.object(lifecycle, "_is_core_process_alive", return_value=False),
            mock.patch.object(lifecycle, "clear_system_proxy_completely", clear_mock),
            mock.patch.object(lifecycle, "_flush_linux_dns_caches", flush_mock),
        ):
            self.assertTrue(lifecycle.cleanup_proxy_if_core_stopped(base_dir=self.tmp))
            clear_mock.assert_called_once_with(base_dir=self.tmp)
            flush_mock.assert_called_once()

        self.assertIn("--cleanup-proxy", lifecycle._HEADLESS_CLI_FLAGS)
        with open(os.path.join(REPO_ROOT, "dekisugi.py"), "r", encoding="utf-8") as f:
            entry_src = f.read()
        self.assertIn('"--cleanup-proxy"', entry_src)

        probe = (
            "import sys; sys.path.insert(0, %r); "
            "import dekisugi_app.core.lifecycle; "
            "bad = [m for m in ('gi', 'cairo', 'dekisugi_app.ui') if m in sys.modules]; "
            "assert not bad, f'Unexpected GUI imports: {bad}'"
        ) % REPO_ROOT
        res = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=10)
        self.assertEqual(res.returncode, 0, res.stderr or res.stdout)


if __name__ == "__main__":
    unittest.main()
