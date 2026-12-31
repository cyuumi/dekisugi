"""Security, self-update reliability, FD isolation & headless hygiene suite.

Covers path safety, subprocess isolation, proxy restore, updater rollback,
headless zero-GTK isolation, fresh-install config.yaml bootstrap, and
clean release staging.

Fault-injection tests redirect APP_ERROR_LOG and LOG_DIR to a temporary
directory so live config/log/ files are never modified.
"""

import hashlib
import http.server
import importlib.util
import inspect
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from dekisugi_app.common import constants, system_linux
from dekisugi_app.core import compat, update_service
from dekisugi_app.core.clash_api import ProxyPreloadCache
from dekisugi_app.core.overrides import ensure_runtime_config_for_base
from dekisugi_app.core.update_service import UpdateService
from dekisugi_app.core.yaml_config import resolve_safe_provider_dest_path, save_subscription_urls_to_yaml
from dekisugi_app.core.yaml_merge import assemble_runtime_yaml

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _resolve_mihomo_bin():
    env_bin = (os.environ.get("DEKISUGI_MIHOMO_BIN") or "").strip()
    if env_bin:
        return env_bin if os.path.isfile(env_bin) else ""
    fallback = os.path.join(REPO_ROOT, "bin", "mihomo")
    return fallback if os.path.isfile(fallback) else ""


def _require_mihomo():
    return (os.environ.get("DEKISUGI_REQUIRE_MIHOMO") or "").strip().lower() in ("1", "true", "yes")


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest().lower()


class TestSecurityHardening(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dekisugi_sec_test_")
        self.log_dir = os.path.join(self.tmp, "logs")
        self.err_log = os.path.join(self.log_dir, "app_error.log")
        self._p_log_dir = mock.patch.object(constants, "LOG_DIR", self.log_dir)
        self._p_err_log = mock.patch.object(constants, "APP_ERROR_LOG", self.err_log)
        self._p_log_dir.start()
        self._p_err_log.start()

    def tearDown(self):
        self._p_err_log.stop()
        self._p_log_dir.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run_mihomo_test(self, file_name, yaml_text):
        mihomo_bin = _resolve_mihomo_bin()
        if not mihomo_bin:
            if _require_mihomo():
                self.fail("DEKISUGI_REQUIRE_MIHOMO=1 but mihomo binary was not found.")
            self.skipTest("mihomo binary not provided")
        cfg_path = os.path.join(self.tmp, file_name)
        with open(cfg_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(yaml_text)
        res = subprocess.run(
            [mihomo_bin, "-d", self.tmp, "-f", cfg_path, "-t"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return res.returncode, (res.stdout + "\n" + res.stderr).strip()

    # Safe provider destination path & symlink guard
    def test_p0_1_safe_provider_dest_paths(self):
        cfg_dir = os.path.join(self.tmp, "p0_1", "config")
        os.makedirs(os.path.join(cfg_dir, "proxies"), exist_ok=True)
        os.makedirs(os.path.join(cfg_dir, "overrides"), exist_ok=True)
        cfg_file = os.path.join(cfg_dir, "config.yaml")

        blocked = [
            ("p1", "/etc/passwd"),
            ("p1", "C:\\Windows\\Temp\\evil.yaml"),
            ("p1", "\\\\server\\share\\evil.yaml"),
            ("p1", "\\evil.yaml"),
            ("p1", "..\\..\\evil.yaml"),
            ("p1", "../../evil.yaml"),
            ("p1", "../config_evil/sub.yaml"),
            ("p1", "..\\config_evil\\sub.yaml"),
            ("../evil", ""),
            ("a/b", ""),
            ("C:evil", ""),
            ("p1", "./config.yaml"),
            ("p1", "./original.yaml"),
            ("p1", "./runtime.yaml"),
            ("p1", "./default.yaml"),
            ("p1", "./settings.json"),
            ("p1", "./settings.xml"),
            ("p1", "./override.yaml"),
            ("p1", "./proxy_backup.json"),
            ("p1", "./uwp_added.txt"),
            ("p1", "./overrides/rules.yaml"),
        ]
        for pname, sub in blocked:
            self.assertIsNone(
                resolve_safe_provider_dest_path(cfg_file, pname, sub),
                f"Failed to block pname={pname!r}, sub={sub!r}",
            )

        outside_dir = os.path.join(self.tmp, "p0_1_outside")
        os.makedirs(outside_dir, exist_ok=True)
        os.symlink(outside_dir, os.path.join(cfg_dir, "proxies", "escape"))
        self.assertIsNone(resolve_safe_provider_dest_path(cfg_file, "sym", "./proxies/escape/evil.yaml"))

        allowed = {
            ("main", "./proxies/main.yaml"): os.path.realpath(os.path.join(cfg_dir, "proxies", "main.yaml")),
            ("subcfg", "./proxies/config.yaml"): os.path.realpath(os.path.join(cfg_dir, "proxies", "config.yaml")),
            ("subroot", "./sub.yaml"): os.path.realpath(os.path.join(cfg_dir, "sub.yaml")),
            ("sub", "proxies/sub.yaml"): os.path.realpath(os.path.join(cfg_dir, "proxies", "sub.yaml")),
            ("MainSub", ""): os.path.realpath(os.path.join(cfg_dir, "proxies", "MainSub.yaml")),
        }
        for (pname, sub), expected in allowed.items():
            self.assertEqual(resolve_safe_provider_dest_path(cfg_file, pname, sub), expected)

    # Shell-free --restart-wait handling
    def test_p0_2_restart_wait(self):
        self.assertFalse(system_linux.handle_restart_wait_arg([]))
        t0 = time.monotonic()
        self.assertFalse(system_linux.handle_restart_wait_arg(["--restart-wait", str(os.getpid())]))
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertTrue(system_linux.handle_restart_wait_arg(["--restart-wait", "9999999"]))

        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.35)"])
        t1 = time.monotonic()
        ok = system_linux.handle_restart_wait_arg(["--restart-wait", str(child.pid)], timeout_sec=4.0)
        elapsed = time.monotonic() - t1
        child.wait(timeout=1.0)
        self.assertTrue(ok)
        self.assertGreaterEqual(elapsed, 0.25)
        self.assertLess(elapsed, 3.5)

    # Tool resolution, timeout handling, and dual-pipe capture
    def test_p0_3_and_p1_1_subprocess_capture(self):
        for tool in ("bash", "ip", "systemctl"):
            resolved = system_linux.resolve_system_tool(tool)
            self.assertTrue(resolved and os.path.isabs(resolved) and os.access(resolved, os.X_OK), f"tool={tool}")

        t0 = time.monotonic()
        ok_to, _o, _e, rc_to = system_linux.run_system_command_capture(
            [sys.executable, "-c", "import time; time.sleep(5)"],
            timeout=0.45,
        )
        dt_to = time.monotonic() - t0
        self.assertFalse(ok_to)
        self.assertEqual(rc_to, -1)
        self.assertLess(dt_to, 2.5)

        dual_py = (
            "import sys; b='A'*200\n"
            "for i in range(130): sys.stdout.write(f'O{i}{b}\\n'); sys.stderr.write(f'E{i}{b}\\n')"
        )
        ok_d, out_d, err_d, rc_d = system_linux.run_system_command_capture(
            [sys.executable, "-c", dual_py],
            timeout=8.0,
        )
        self.assertTrue(ok_d)
        self.assertEqual(rc_d, 0)
        self.assertGreater(len(out_d), 25000)
        self.assertGreater(len(err_d), 25000)

    # Subprocess FD isolation
    def test_p0_4_start_process_with_log_fd_isolation(self):
        log_file = os.path.join(self.tmp, "p0_4.log")
        r_fd, w_fd = os.pipe()
        os.set_inheritable(r_fd, True)
        os.set_inheritable(w_fd, True)
        try:
            child_code = (
                "import os\n"
                "print('HANDLE_LIST_OK')\n"
                f"print('LEAKED_W=' + str(os.path.exists('/proc/self/fd/{w_fd}')))\n"
            )
            proc = system_linux.start_process_with_log_fd(
                [sys.executable, "-c", child_code],
                log_file,
                cwd=self.tmp,
            )
            proc.wait(timeout=5.0)
            self.assertEqual(proc.returncode, 0)
        finally:
            os.close(r_fd)
            os.close(w_fd)
        with open(log_file, "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("HANDLE_LIST_OK", txt)
        self.assertIn("LEAKED_W=False", txt)

    # Transactional external proxy restore
    def test_p0_5_transactional_proxy_restore(self):
        self.assertTrue(system_linux.is_loopback_proxy_host("127.0.0.1:7890"))
        self.assertTrue(system_linux.is_loopback_proxy_host("localhost"))
        self.assertTrue(system_linux.is_loopback_proxy_host("[::1]:8080"))
        self.assertFalse(system_linux.is_loopback_proxy_host("198.51.100.40:8080"))
        self.assertFalse(system_linux.is_loopback_proxy_host("proxy.corp.local:8080"))

        tx_root = os.path.join(self.tmp, "p0_5")
        bak = {"gnome": {"mode": "manual", "http": {"host": "198.51.100.40", "port": 8080}}}
        system_linux.save_external_system_proxy_backup(bak, base_dir=tx_root)

        # (a) callback returns False -> backup survives
        ok_a, had_a = system_linux.restore_saved_system_proxy_transactional(apply_fn=lambda _b: False, base_dir=tx_root)
        self.assertFalse(ok_a)
        self.assertTrue(had_a)
        self.assertEqual(system_linux.try_read_saved_system_proxy(tx_root), bak)

        # (b) callback throws -> backup survives
        def _boom(_b):
            raise RuntimeError("simulated dbus error")

        ok_b, had_b = system_linux.restore_saved_system_proxy_transactional(apply_fn=_boom, base_dir=tx_root)
        self.assertFalse(ok_b)
        self.assertTrue(had_b)
        self.assertEqual(system_linux.try_read_saved_system_proxy(tx_root), bak)

        # (c) callback returns True -> backup cleared
        seen = {}

        def _good(b):
            seen["bak"] = b
            return True

        ok_c, had_c = system_linux.restore_saved_system_proxy_transactional(apply_fn=_good, base_dir=tx_root)
        self.assertTrue(ok_c)
        self.assertTrue(had_c)
        self.assertEqual(seen["bak"], bak)
        self.assertIsNone(system_linux.try_read_saved_system_proxy(tx_root))

    # Chain-Relay sync, DIRECT fallback, and indentation
    def test_p1_2_chain_relay_existing_group_direct_fallback_and_same_indent(self):
        base_existing = (
            "mixed-port: 7890\nproxies: []\nproxy-groups:\n"
            '  - name: Main Proxy\n    type: select\n    proxies:\n      - "🌐 Direct"\n'
            '  - name: Chain-Relay\n    type: select\n    proxies:\n      - "🌐 Direct"\n'
            '  - name: "🌐 Direct"\n    type: select\n    proxies:\n      - DIRECT\n'
            "rules:\n  - MATCH,Main Proxy\n"
        )
        nodes = (
            "proxies:\n"
            "  - name: Entry-New\n    type: ss\n    server: 198.51.100.1\n    port: 8388\n"
            "    cipher: aes-128-gcm\n    password: testpass-entry\n    udp: true\n"
            "    x-dekisugi-relay-entry: true\n"
            "  - name: Exit-1\n    type: ss\n    server: 198.51.100.2\n    port: 8388\n"
            "    cipher: aes-128-gcm\n    password: testpass-exit\n    udp: true\n"
            "    dialer-proxy: Chain-Relay\n"
        )
        rt1 = assemble_runtime_yaml(base_existing, nodes_yaml=nodes)
        cr1 = re.search(r"(?ms)(-\s*name:\s*Chain-Relay.*?)(?=^\s*-\s*name:|\Z)", rt1).group(1)
        self.assertEqual(len(re.findall("Entry-New", cr1)), 1)
        self.assertNotIn("Exit-1", cr1)

        rt1_again = assemble_runtime_yaml(rt1, nodes_yaml=nodes)
        cr1b = re.search(r"(?ms)(-\s*name:\s*Chain-Relay.*?)(?=^\s*-\s*name:|\Z)", rt1_again).group(1)
        self.assertEqual(len(re.findall("Entry-New", cr1b)), 1)

        base_no_emoji = (
            "mixed-port: 7890\nproxies: []\nproxy-groups:\n"
            "  - name: Main Proxy\n    type: select\n    proxies:\n      - DIRECT\n"
            "rules:\n  - MATCH,Main Proxy\n"
        )
        rt2 = assemble_runtime_yaml(base_no_emoji, nodes_yaml=nodes)
        cr2 = re.search(r"(?ms)(-\s*name:\s*Chain-Relay.*?)(?=^\s*-\s*name:|\Z)", rt2).group(1)
        self.assertRegex(cr2, r"-\s*DIRECT")
        self.assertNotIn("🌐 Direct", cr2)

        base_same_indent = (
            "mixed-port: 7890\nproxies: []\nproxy-groups:\n"
            '  - name: Main Proxy\n    type: select\n    proxies:\n    - "🌐 Direct"\n'
            '  - name: Chain-Relay\n    type: select\n    proxies:\n    - Entry-New\n    - "🌐 Direct"\n'
            '  - name: "🌐 Direct"\n    type: select\n    proxies:\n    - DIRECT\n'
            "rules:\n  - MATCH,Main Proxy\n"
        )
        nodes_same_indent = (
            nodes
            + "  - name: Entry-Two\n    type: ss\n    server: 198.51.100.3\n    port: 8388\n"
            "    cipher: aes-128-gcm\n    password: testpass-entry2\n    udp: true\n"
            "    x-dekisugi-relay-entry: true\n"
        )
        rt3 = assemble_runtime_yaml(base_same_indent, nodes_yaml=nodes_same_indent)
        mp3 = re.search(r"(?ms)(-\s*name:\s*Main Proxy.*?)(?=^\s*-\s*name:|\Z)", rt3).group(1)
        cr3 = re.search(r"(?ms)(-\s*name:\s*Chain-Relay.*?)(?=^\s*-\s*name:|\Z)", rt3).group(1)
        self.assertRegex(mp3, r"(?m)^    - Exit-1$")
        self.assertRegex(mp3, r"(?m)^    - Entry-Two$")
        self.assertLess(mp3.index("Entry-Two"), mp3.index("Direct"))
        self.assertEqual(len(re.findall("Entry-New", cr3)), 1)
        self.assertEqual(len(re.findall("Entry-Two", cr3)), 1)
        self.assertLess(cr3.index("Entry-Two"), cr3.index("Direct"))

        for fname, txt in (("p1_2a.yaml", rt1), ("p1_2b.yaml", rt2), ("p1_2c.yaml", rt3)):
            rc, out = self._run_mihomo_test(fname, txt)
            self.assertEqual(rc, 0, f"{fname} failed: {out}")

    # Process termination and scoped PID lookup
    def test_p1_4_terminate_and_scoped_pids(self):
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
        self.assertTrue(system_linux.terminate_process_with_confirm(sleeper, grace_sec=1.5, kill_sec=1.0))
        self.assertIsNotNone(sleeper.poll())

        fake_base = os.path.join(self.tmp, "foreign_scope")
        os.makedirs(os.path.join(fake_base, "bin"), exist_ok=True)
        self.assertEqual(system_linux._list_mihomo_pids(fake_base), [])

    # Updater asset selection, rollback, routes, SHA-256, cancel, and exclusions
    def test_p0_6_updater_rollback_routes_and_write_exclusion(self):
        assets = [
            {"name": "dekisugi-linux-amd64-v1.0.3_panel.tar.gz", "browser_download_url": "https://example.invalid/panel.tar.gz"},
            {"name": "dekisugi-linux-amd64-v1.0.3-compatible.tar.gz", "browser_download_url": "https://example.invalid/cmp.tar.gz"},
            {"name": "dekisugi-linux-amd64-v1.0.3.tar.gz", "browser_download_url": "https://example.invalid/std.tar.gz"},
            {"name": "dekisugiwin-v1.0.3.zip", "browser_download_url": "https://example.invalid/win.zip"},
        ]
        std_f, std_p = UpdateService.select_release_assets(assets, prefer_compatible=False)
        cmp_f, cmp_p = UpdateService.select_release_assets(assets, prefer_compatible=True)
        self.assertEqual(std_f["name"], "dekisugi-linux-amd64-v1.0.3.tar.gz")
        self.assertEqual(cmp_f["name"], "dekisugi-linux-amd64-v1.0.3-compatible.tar.gz")
        self.assertEqual(std_p["name"], "dekisugi-linux-amd64-v1.0.3_panel.tar.gz")
        self.assertEqual(cmp_p["name"], "dekisugi-linux-amd64-v1.0.3_panel.tar.gz")
        self.assertLess("dekisugi-linux-amd64-v1.0.3.tar.gz", "dekisugi-linux-amd64-v1.0.3_panel.tar.gz")

        dual_only = [
            {"name": "dekisugi-linux-amd64-v1.0.0-compatible.tar.gz", "browser_download_url": "https://example.invalid/cmp.tar.gz"},
            {"name": "dekisugi-linux-amd64-v1.0.0.tar.gz", "browser_download_url": "https://example.invalid/std.tar.gz"},
        ]
        d_std, d_std_p = UpdateService.select_release_assets(dual_only, prefer_compatible=False)
        d_cmp, d_cmp_p = UpdateService.select_release_assets(dual_only, prefer_compatible=True)
        self.assertEqual(d_std["name"], "dekisugi-linux-amd64-v1.0.0.tar.gz")
        self.assertEqual(d_cmp["name"], "dekisugi-linux-amd64-v1.0.0-compatible.tar.gz")
        self.assertIsNone(d_std_p)
        self.assertIsNone(d_cmp_p)

        rep_dir = os.path.join(self.tmp, "p0_6b")
        os.makedirs(rep_dir, exist_ok=True)
        kernel_dst = os.path.join(rep_dir, "mihomo")
        orig_elf = b"\x7fELF" + b"\x11" * 120000
        new_elf = b"\x7fELF" + b"\x22" * 121000
        with open(kernel_dst, "wb") as f:
            f.write(orig_elf)

        bad_src = os.path.join(rep_dir, "bad.bin")
        with open(bad_src, "wb") as f:
            f.write(b"not an elf")
        ok_bad, _ = UpdateService.replace_file_safely_with_rollback(bad_src, kernel_dst, is_critical=True)
        self.assertFalse(ok_bad)
        with open(kernel_dst, "rb") as f:
            self.assertEqual(f.read(), orig_elf)

        same_src = os.path.join(rep_dir, "same.bin")
        with open(same_src, "wb") as f:
            f.write(orig_elf)
        ok_same, _ = UpdateService.replace_file_safely_with_rollback(same_src, kernel_dst, is_critical=True)
        self.assertTrue(ok_same)
        self.assertFalse(os.path.exists(kernel_dst + ".old"))

        new_src = os.path.join(rep_dir, "new.bin")
        with open(new_src, "wb") as f:
            f.write(new_elf)

        def _fail_promote(src, dst):
            if src.endswith(".new"):
                raise OSError("simulated promote lock")
            os.replace(src, dst)

        ok_rb, _ = UpdateService.replace_file_safely_with_rollback(
            new_src,
            kernel_dst,
            is_critical=True,
            _move_fn=_fail_promote,
        )
        self.assertFalse(ok_rb)
        with open(kernel_dst, "rb") as f:
            self.assertEqual(f.read(), orig_elf)
        self.assertFalse(os.path.exists(kernel_dst + ".new"))

        ok_new, err_new = UpdateService.replace_file_safely_with_rollback(new_src, kernel_dst, is_critical=True)
        self.assertTrue(ok_new, err_new)
        self.assertEqual(os.path.getsize(kernel_dst), len(new_elf))
        self.assertTrue(os.path.exists(kernel_dst + ".old"))

        # Startup auto-heal cleanup
        heal_root = os.path.join(self.tmp, "p0_6c")
        os.makedirs(os.path.join(heal_root, "bin"), exist_ok=True)
        os.makedirs(os.path.join(heal_root, "config", "overrides"), exist_ok=True)
        missing_bin = os.path.join(heal_root, "bin", "mihomo")
        with open(missing_bin + ".old", "wb") as f:
            f.write(orig_elf)
        empty_py = os.path.join(heal_root, "dekisugi.py")
        with open(empty_py, "wb") as f:
            f.write(b"")
        with open(empty_py + ".old", "wb") as f:
            f.write(b"# valid\n")
        healthy = os.path.join(heal_root, "healthy.dat")
        for suffix, blob in (("", b"ok"), (".old", b"stale"), (".new", b"partial")):
            with open(healthy + suffix, "wb") as f:
                f.write(blob)
        ov_keep = os.path.join(heal_root, "config", "overrides", "keep.old")
        with open(ov_keep, "wb") as f:
            f.write(b"user")

        res = constants.run_startup_auto_heal_cleanup(heal_root)
        self.assertEqual(os.path.getsize(missing_bin), len(orig_elf))
        self.assertFalse(os.path.exists(missing_bin + ".old"))
        with open(empty_py, "rb") as f:
            self.assertEqual(f.read(), b"# valid\n")
        self.assertTrue(os.path.exists(healthy))
        self.assertFalse(os.path.exists(healthy + ".old"))
        self.assertFalse(os.path.exists(healthy + ".new"))
        self.assertTrue(os.path.exists(ov_keep))
        self.assertEqual(len(res["restored"]), 2)

        # Routes & slow-speed switch
        sha_dummy = "a" * 64
        r_wp = UpdateService.build_download_routes("https://github.com/example/pkg.tar.gz", sha_dummy, "http://127.0.0.1:7890")
        r_np = UpdateService.build_download_routes("https://github.com/example/pkg.tar.gz", sha_dummy, "")
        r_nosha = UpdateService.build_download_routes("https://github.com/example/pkg.tar.gz", "", "http://127.0.0.1:7890")
        r_lb = UpdateService.build_download_routes("http://127.0.0.1:12345/pkg.tar.gz", sha_dummy, "http://127.0.0.1:7890")
        self.assertEqual(len(r_wp), 4)
        self.assertEqual(r_wp[0].proxy_address, "http://127.0.0.1:7890")
        self.assertTrue(r_wp[2].force_direct)
        self.assertEqual(len(r_np), 2)
        self.assertTrue(r_np[1].force_direct)
        self.assertEqual(len(r_nosha), 2)
        self.assertEqual(len(r_lb), 1)
        self.assertTrue(r_lb[0].force_direct)

        self.assertFalse(UpdateService.should_trigger_slow_speed_switch(3.0, 10000.0, 30000, 1000000, True))
        self.assertTrue(UpdateService.should_trigger_slow_speed_switch(8.0, 20000.0, 160000, 1000000, True))
        self.assertFalse(UpdateService.should_trigger_slow_speed_switch(8.0, 500000.0, 500000, 1000000, True))
        self.assertFalse(UpdateService.should_trigger_slow_speed_switch(12.0, 20000.0, 900000, 1000000, True))
        self.assertFalse(UpdateService.should_trigger_slow_speed_switch(12.0, 20000.0, 160000, 1000000, False))

        # Loopback HTTP server for SHA-256 verification and cancel test
        payload = b"dekisugi-panel-archive-bytes" * 100
        good_sha = _sha256_bytes(payload)

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{port}/pkg.tar.gz"
            routes = UpdateService.build_download_routes(url, good_sha, "")
            dl_out = os.path.join(self.tmp, "dl_test.tar.gz")
            with self.assertRaises(RuntimeError) as ctx_bad:
                UpdateService._download_archive_with_routes(routes, dl_out, "b" * 64)
            self.assertIn("SHA-256", str(ctx_bad.exception))
            self.assertFalse(os.path.exists(dl_out))

            ev = threading.Event()
            ev.set()
            with self.assertRaises(RuntimeError) as ctx_can:
                UpdateService._download_archive_with_routes(routes, dl_out, good_sha, cancel_event=ev)
            self.assertTrue("cancel" in str(ctx_can.exception).lower() or "取消" in str(ctx_can.exception))

            got_sha, _lbl = UpdateService._download_archive_with_routes(routes, dl_out, good_sha)
            self.assertEqual(got_sha, good_sha)
            self.assertTrue(os.path.isfile(dl_out))
        finally:
            srv.shutdown()
            srv.server_close()

        # _migrate_and_apply_files(panel_only=True) write-exclusion protection
        mig_src = os.path.join(self.tmp, "mig_src", "pkg")
        mig_dst = os.path.join(self.tmp, "mig_dst")
        for d in (mig_src, mig_dst):
            os.makedirs(os.path.join(d, "config", "overrides"), exist_ok=True)
            os.makedirs(os.path.join(d, "bin"), exist_ok=True)
        for rel, content in (
            ("dekisugi.py", "# new\n"),
            ("config/default.yaml", "mixed-port: 7890\n"),
            ("config/config.yaml", "SHOULD_NOT_OVERWRITE\n"),
            ("config/runtime.yaml", "SHOULD_NOT_OVERWRITE\n"),
            ("config/settings.json", "{}\n"),
            ("config/overrides/nodes.yaml", "EVIL\n"),
        ):
            with open(os.path.join(mig_src, rel), "w", encoding="utf-8") as f:
                f.write(content)
        with open(os.path.join(mig_src, "bin", "mihomo"), "wb") as f:
            f.write(new_elf)

        for rel, content in (
            ("dekisugi.py", "# old\n"),
            ("config/default.yaml", "mixed-port: 7890\n"),
            ("config/config.yaml", "USER_CONFIG\n"),
            ("config/runtime.yaml", "USER_RUNTIME\n"),
            ("config/settings.json", '{"RunMode":"enhanced"}\n'),
            ("config/overrides/nodes.yaml", "USER_NODES\n"),
        ):
            with open(os.path.join(mig_dst, rel), "w", encoding="utf-8") as f:
                f.write(content)
        with open(os.path.join(mig_dst, "bin", "mihomo"), "wb") as f:
            f.write(orig_elf)

        UpdateService._migrate_and_apply_files(os.path.join(self.tmp, "mig_src"), mig_dst, lambda *_a: None, panel_only=True)
        with open(os.path.join(mig_dst, "dekisugi.py"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "# new\n")
        with open(os.path.join(mig_dst, "bin", "mihomo"), "rb") as f:
            self.assertEqual(f.read(), orig_elf)
        for rel, expected in (
            ("config/config.yaml", "USER_CONFIG\n"),
            ("config/runtime.yaml", "USER_RUNTIME\n"),
            ("config/settings.json", '{"RunMode":"enhanced"}\n'),
            ("config/overrides/nodes.yaml", "USER_NODES\n"),
        ):
            with open(os.path.join(mig_dst, rel), "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), expected)

        # Full-bundle migration also preserves existing config/config.yaml even when bundle ships default config.yaml
        full_src = os.path.join(self.tmp, "full_src", "pkg")
        full_dst = os.path.join(self.tmp, "full_dst")
        for d in (full_src, full_dst):
            os.makedirs(os.path.join(d, "config", "overrides"), exist_ok=True)
            os.makedirs(os.path.join(d, "bin"), exist_ok=True)
        sample_tmpl = (
            "mixed-port: 7890\n"
            "mode: rule\n"
            "tun:\n"
            "  enable: false\n"
            "proxy-providers:\n"
            "  1.Main:\n"
            "    type: http\n"
            "    url: \"\"\n"
            "  2.Back:\n"
            "    type: http\n"
            "    url: \"\"\n"
            "  3.Extra:\n"
            "    type: http\n"
            "    url: \"\"\n"
        )
        user_cfg = sample_tmpl.replace('url: ""', 'url: "https://example.com/user-main"', 1)
        for rel, content in (
            ("dekisugi.py", "# full\n"),
            ("config/default.yaml", sample_tmpl),
            ("config/config.yaml", sample_tmpl),
        ):
            with open(os.path.join(full_src, rel), "w", encoding="utf-8") as f:
                f.write(content)
        with open(os.path.join(full_src, "bin", "mihomo"), "wb") as f:
            f.write(new_elf)
        for rel, content in (
            ("dekisugi.py", "# old\n"),
            ("config/default.yaml", sample_tmpl),
            ("config/config.yaml", user_cfg),
        ):
            with open(os.path.join(full_dst, rel), "w", encoding="utf-8") as f:
                f.write(content)
        with open(os.path.join(full_dst, "bin", "mihomo"), "wb") as f:
            f.write(orig_elf)
        UpdateService._migrate_and_apply_files(os.path.join(self.tmp, "full_src"), full_dst, lambda *_a: None, panel_only=False)
        with open(os.path.join(full_dst, "config", "config.yaml"), "r", encoding="utf-8") as f:
            migrated_cfg = f.read()
        self.assertIn("https://example.com/user-main", migrated_cfg)

    # Preload cache concurrency
    def test_p2_3_preload_cache_concurrent_stress(self):
        cache = ProxyPreloadCache()
        errors = []
        lock = threading.Lock()

        def _worker(tid):
            try:
                for i in range(400):
                    if tid % 3 == 0:
                        cache.set_proxies({"v": i})
                        cache.set_providers({"p": i}, providers_count=(i % 5), completed=(i % 2 == 0))
                    elif tid % 3 == 1:
                        cache.reset()
                    else:
                        snap = cache.get_snapshot()
                        if not (isinstance(snap.proxies, dict) and isinstance(snap.providers, dict)):
                            raise AssertionError("corrupt dict type")
                        if not (0 <= snap.providers_count <= 5):
                            raise AssertionError(f"corrupt count: {snap.providers_count}")
            except Exception as ex:
                with lock:
                    errors.append(ex)

        threads = [threading.Thread(target=_worker, args=(t,)) for t in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
        self.assertEqual(errors, [])

    # Headless zero-GTK isolation
    def test_headless_lifecycle_zero_gtk_isolation(self):
        code = (
            "import sys; sys.path.insert(0, %r); "
            "import dekisugi_app.core.lifecycle; "
            "leaked = [m for m in ('gi', 'cairo', 'dekisugi_app.ui') if m in sys.modules]; "
            "assert not leaked, f'GUI modules leaked: {leaked}'"
        ) % REPO_ROOT
        res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=10)
        self.assertEqual(res.returncode, 0, res.stderr or res.stdout)

    # Fresh-install config.yaml bootstrap and clean release staging
    def test_fresh_install_config_bootstrap_and_release_staging(self):
        pkg_script = os.path.join(REPO_ROOT, ".github", "scripts", "package_release.py")
        spec = importlib.util.spec_from_file_location("package_release", pkg_script)
        pkg_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pkg_mod)

        stage = os.path.join(self.tmp, "stage")
        pkg_mod._copy_base_tree(REPO_ROOT, stage)
        for rel in (
            "dekisugi.py",
            "dekisugi_app",
            "config/default.yaml",
            "config/config.yaml",
            "config/rules/WebRTC.mrs",
            "Start_Dekisugi.sh",
            "Dekisugi.desktop",
            "licenses",
        ):
            self.assertTrue(os.path.exists(os.path.join(stage, rel)), f"missing staged path: {rel}")
        with open(os.path.join(stage, "config", "default.yaml"), "r", encoding="utf-8") as df:
            default_txt = df.read()
        with open(os.path.join(stage, "config", "config.yaml"), "r", encoding="utf-8") as cf:
            config_txt = cf.read()
        self.assertEqual(config_txt, default_txt)
        self.assertFalse(os.path.exists(os.path.join(stage, "config", "cache.db")))

        # Bootstrap from default.yaml when saving URLs on a fresh config dir
        fresh_cfg1 = os.path.join(self.tmp, "fresh1", "config")
        os.makedirs(fresh_cfg1, exist_ok=True)
        shutil.copy2(os.path.join(REPO_ROOT, "config", "default.yaml"), os.path.join(fresh_cfg1, "default.yaml"))
        self.assertTrue(save_subscription_urls_to_yaml(fresh_cfg1, ["https://example.com/fresh-sub", "", ""]))
        self.assertTrue(os.path.isfile(os.path.join(fresh_cfg1, "config.yaml")))
        with open(os.path.join(fresh_cfg1, "config.yaml"), "r", encoding="utf-8") as f:
            self.assertIn("https://example.com/fresh-sub", f.read())

        # Bootstrap from default.yaml when assembling runtime config
        fresh_root2 = os.path.join(self.tmp, "fresh2")
        fresh_cfg2 = os.path.join(fresh_root2, "config")
        os.makedirs(fresh_cfg2, exist_ok=True)
        shutil.copy2(os.path.join(REPO_ROOT, "config", "default.yaml"), os.path.join(fresh_cfg2, "default.yaml"))
        ok_ov, eff_path, ov_err = ensure_runtime_config_for_base(os.path.join(fresh_cfg2, "config.yaml"), base_dir=fresh_root2)
        self.assertTrue(ok_ov, ov_err)
        self.assertTrue(os.path.isfile(os.path.join(fresh_cfg2, "config.yaml")))
        self.assertTrue(os.path.isfile(eff_path))

    # Proxy cleanup hygiene, non-KDE guards, slot self-heal, and Custom badge constraints
    def test_proxy_scripts_hygiene_and_custom_badge_constraints(self):
        self.assertNotIn("nmcli general reload", constants.STOP_SH)
        clear_src = inspect.getsource(system_linux._clear_dekisugi_env_only)
        self.assertNotIn("nmcli general reload", clear_src)

        apply_src = inspect.getsource(system_linux.apply_system_proxy_port)
        self.assertNotIn("systemctl --user set-environment", constants.START_SH)
        self.assertNotIn("systemctl --user set-environment", apply_src)
        self.assertIn("systemctl --user unset-environment", constants.STOP_SH)
        self.assertIn("systemctl --user unset-environment", clear_src)

        self.assertIn('[ -n "$KWRITE_CMD" ]', constants.START_SH)
        self.assertIn('[ -n "$KWRITE_CMD" ]', apply_src)
        self.assertNotIn("\n$KWRITE_CMD ", constants.START_SH)
        self.assertNotIn("\n$KWRITE_CMD ", apply_src)

        # Non-template config.yaml self-heals from default.yaml preserving TUN state
        heal_cfg = os.path.join(self.tmp, "heal_slot", "config")
        os.makedirs(heal_cfg, exist_ok=True)
        shutil.copy2(os.path.join(REPO_ROOT, "config", "default.yaml"), os.path.join(heal_cfg, "default.yaml"))
        with open(os.path.join(heal_cfg, "config.yaml"), "w", encoding="utf-8") as f:
            f.write("mixed-port: 7890\nmode: global\ntun:\n  enable: true\nproxies:\n  - name: p1\n")
        self.assertTrue(save_subscription_urls_to_yaml(heal_cfg, ["https://example.com/healed", "", ""]))
        with open(os.path.join(heal_cfg, "config.yaml"), "r", encoding="utf-8") as f:
            healed = f.read()
        self.assertIn("1.Main:", healed)
        self.assertIn("https://example.com/healed", healed)
        self.assertIn("enable: true", healed)

        # Custom button always shows numeric count (including 0) and has no hover tooltip
        import ast
        dash_path = os.path.join(REPO_ROOT, "dekisugi_app", "ui", "dashboard_mixin.py")
        with open(dash_path, "r", encoding="utf-8") as f:
            dash_src = f.read()
        tree = ast.parse(dash_src, filename=dash_path)
        cls_node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "DashboardMixin")
        build_fn = next(n for n in cls_node.body if isinstance(n, ast.FunctionDef) and n.name == "_build_custom_nodes_btn")
        ref_fn = next(n for n in cls_node.body if isinstance(n, ast.FunctionDef) and n.name == "refresh_custom_nodes_entry_state")
        build_src = ast.get_source_segment(dash_src, build_fn)
        ref_src = ast.get_source_segment(dash_src, ref_fn)
        self.assertNotIn("set_tooltip_text", build_src)
        self.assertNotIn("set_tooltip_text", ref_src)
        self.assertNotIn("lbl_custom_count.hide()", ref_src)
        self.assertIn("lbl_custom_count.show()", ref_src)

    def test_pkexec_polkit_hardening_and_revoke_permissions(self):
        # Unix username validation rejects shell/JS injection patterns
        for ok_name in ("deck", "tobise-claw8", "user_1.a", "_svc"):
            self.assertEqual(system_linux.validate_unix_username(ok_name), ok_name)
        for bad_name in ("", "root;id", "a b", "$(whoami)", "-bad", "UPPER", "a" * 40, 'x"y'):
            with self.assertRaises(ValueError):
                system_linux.validate_unix_username(bad_name)

        # Minimal resolved polkit rule: single user + exact 5 actions, no wheel or wildcard prefix
        res_rule = system_linux.build_resolved_polkit_rule("deck")
        self.assertNotIn("wheel", res_rule)
        self.assertNotIn('indexOf("org.freedesktop.resolve1.")', res_rule)
        self.assertIn('subject.user == "deck"', res_rule)
        for act in system_linux.RESOLVED_ALLOWED_ACTIONS:
            self.assertIn(f'"{act}"', res_rule)
        self.assertEqual(len(system_linux.RESOLVED_ALLOWED_ACTIONS), 5)

        nm_rule = system_linux.build_nm_reload_polkit_rule("deck")
        self.assertIn('"org.freedesktop.NetworkManager.reload"', nm_rule)
        self.assertIn('subject.user == "deck"', nm_rule)
        self.assertNotIn("wheel", nm_rule)

        # Helper scripts pass paths/user via positional argv and harden permissions
        tun_script = system_linux.build_tun_auth_script("deck")
        self.assertIn('BIN="${1:-}"', tun_script)
        self.assertIn('setcap cap_net_admin,cap_net_bind_service=+ep "$BIN"', tun_script)
        self.assertIn("chmod 0644 /etc/polkit-1/rules.d/99-dekisugi-resolved.rules", tun_script)
        self.assertNotIn("wheel", tun_script)
        self.assertNotIn('indexOf("org.freedesktop.resolve1.")', tun_script)

        portal_script = system_linux.build_portal_auth_script("deck")
        self.assertIn('TARGET="${1:-}"', portal_script)
        self.assertIn('TARGET_USER="${2:-}"', portal_script)
        self.assertIn(system_linux.NM_CONNECTIVITY_CONF_PATH, portal_script)
        self.assertIn('chown -- "$TARGET_USER" "$TARGET"', portal_script)
        self.assertIn("chmod 0644 /etc/polkit-1/rules.d/99-dekisugi-nm-reload.rules", portal_script)

        revoke_script = system_linux.build_revoke_permissions_script()
        self.assertIn('setcap -r "$BIN"', revoke_script)
        for path in (
            system_linux.POLKIT_RESOLVED_RULE_PATH,
            system_linux.POLKIT_NM_RELOAD_RULE_PATH,
            system_linux.NM_CONNECTIVITY_CONF_PATH,
        ):
            self.assertIn(path, revoke_script)
        self.assertIn("timeout 8 nmcli general reload", revoke_script)

        # START_SH delegates TUN auth to the headless --auth-tun CLI (single source of truth)
        self.assertNotIn("wheel", constants.START_SH)
        self.assertNotIn("polkit.addRule", constants.START_SH)
        self.assertNotIn("mktemp -d", constants.START_SH)
        self.assertIn('"$BASE_DIR/dekisugi.py" --auth-tun', constants.START_SH)

        # dashboard_mixin.py must be free of deprecated/unsafe pkexec patterns
        dash_path = os.path.join(REPO_ROOT, "dekisugi_app", "ui", "dashboard_mixin.py")
        with open(dash_path, "r", encoding="utf-8") as f:
            dash_src = f.read()
        self.assertNotIn("tempfile.mktemp", dash_src)
        self.assertNotIn("os.environ.get('USER')", dash_src)
        self.assertNotIn('os.environ.get("USER")', dash_src)
        self.assertNotIn("shell=True", dash_src)

        # --auth-tun and --revoke-permissions wired into both _HEADLESS_CLI_FLAGS sets
        entry_path = os.path.join(REPO_ROOT, "dekisugi.py")
        lifecycle_path = os.path.join(REPO_ROOT, "dekisugi_app", "core", "lifecycle.py")
        with open(entry_path, "r", encoding="utf-8") as f:
            entry_src = f.read()
            self.assertIn('"--revoke-permissions"', entry_src)
            self.assertIn('"--auth-tun"', entry_src)
        with open(lifecycle_path, "r", encoding="utf-8") as f:
            lc_src = f.read()
            self.assertIn('"--revoke-permissions"', lc_src)
            self.assertIn('"--auth-tun"', lc_src)

        # Headless import of lifecycle never leaks GTK, Cairo, or dekisugi_app.ui
        probe = (
            "import sys; "
            "import dekisugi_app.core.lifecycle as lc; "
            "assert '--revoke-permissions' in lc._HEADLESS_CLI_FLAGS; "
            "assert '--auth-tun' in lc._HEADLESS_CLI_FLAGS; "
            "bad = [m for m in sys.modules if m == 'gi' or m.startswith('gi.') or m == 'cairo' or m.startswith('cairo.') or m.startswith('dekisugi_app.ui')]; "
            "assert not bad, f'Unexpected GUI imports: {bad}'"
        )
        res = subprocess.run([sys.executable, "-c", probe], cwd=REPO_ROOT, capture_output=True, text=True, timeout=15)
        self.assertEqual(res.returncode, 0, f"stderr={res.stderr}\nstdout={res.stdout}")

    def test_gamemode_gamescope_gate_and_vdf_remove(self):
        from dekisugi_app.steam import vdf_shortcuts

        # Empty env/dirs simulate Ubuntu/Debian without gamescope-session -> False
        empty_sessions = os.path.join(self.tmp, "empty_sessions")
        empty_bins = os.path.join(self.tmp, "empty_bins")
        os.makedirs(empty_sessions, exist_ok=True)
        os.makedirs(empty_bins, exist_ok=True)
        self.assertFalse(
            vdf_shortcuts.is_gamescope_session_supported(
                env={}, wayland_sessions_dir=empty_sessions, bin_dirs=(empty_bins,)
            )
        )
        # XDG_CURRENT_DESKTOP=gamescope -> True
        self.assertTrue(
            vdf_shortcuts.is_gamescope_session_supported(
                env={"XDG_CURRENT_DESKTOP": "gamescope"},
                wayland_sessions_dir=empty_sessions,
                bin_dirs=(empty_bins,),
            )
        )
        # gamescope-session*.desktop marker -> True
        sess_dir = os.path.join(self.tmp, "gs_sessions")
        os.makedirs(sess_dir, exist_ok=True)
        with open(os.path.join(sess_dir, "gamescope-session-steam.desktop"), "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nName=GameMode\n")
        self.assertTrue(
            vdf_shortcuts.is_gamescope_session_supported(
                env={}, wayland_sessions_dir=sess_dir, bin_dirs=(empty_bins,)
            )
        )
        # steamos-session-select executable marker -> True
        bin_dir = os.path.join(self.tmp, "gs_bins")
        os.makedirs(bin_dir, exist_ok=True)
        marker_path = os.path.join(bin_dir, "steamos-session-select")
        with open(marker_path, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n")
        os.chmod(marker_path, 0o755)
        self.assertTrue(
            vdf_shortcuts.is_gamescope_session_supported(
                env={}, wayland_sessions_dir=empty_sessions, bin_dirs=(bin_dir,)
            )
        )

        # VDF write + remove deletes Dekisugi & its 4 grid PNGs while preserving unrelated shortcuts
        cfg_dir = os.path.join(self.tmp, "steam_cfg")
        grid_dir = os.path.join(cfg_dir, "grid")
        os.makedirs(grid_dir, exist_ok=True)
        other_entry = {
            "appid": 1234567890,
            "AppName": "OtherGame",
            "Exe": '"/usr/bin/other"',
            "StartDir": '"/usr/bin"',
            "LaunchOptions": "",
        }
        vdf_path = os.path.join(cfg_dir, "shortcuts.vdf")
        with open(vdf_path, "wb") as f:
            f.write(vdf_shortcuts._serialize_shortcuts_vdf([other_entry]))

        dek_appid = vdf_shortcuts._write_shortcut_directly_to_vdf(cfg_dir, "/tmp/dekisugi/dekisugi.py", "/tmp/dek.png")
        with open(vdf_path, "rb") as f:
            added_entries = vdf_shortcuts._parse_shortcuts_vdf(f.read())
        dek_entry = next(e for e in added_entries if vdf_shortcuts._is_dekisugi_shortcut(e))
        self.assertIn("--gamemode", dek_entry.get("LaunchOptions", ""))
        for suffix in ("p.png", ".png", "_hero.png", "_logo.png", "_icon.png"):
            with open(os.path.join(grid_dir, f"{dek_appid}{suffix}"), "wb") as f:
                f.write(b"PNG")
        unrelated_art = os.path.join(grid_dir, "1234567890p.png")
        with open(unrelated_art, "wb") as f:
            f.write(b"KEEP")

        removed = vdf_shortcuts._remove_shortcut_from_vdf(cfg_dir)
        self.assertEqual(removed, [dek_appid])
        with open(vdf_path, "rb") as f:
            remaining = vdf_shortcuts._parse_shortcuts_vdf(f.read())
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["AppName"], "OtherGame")
        for suffix in ("p.png", ".png", "_hero.png", "_logo.png", "_icon.png"):
            self.assertFalse(os.path.exists(os.path.join(grid_dir, f"{dek_appid}{suffix}")))
        self.assertTrue(os.path.exists(unrelated_art))

        # Steam launches always open GameMode; only real Gamescope/Tenfoot triggers fullscreen mode
        self.assertFalse(constants.is_game_mode_active({"XDG_CURRENT_DESKTOP": "KDE"}))
        self.assertFalse(constants.is_game_mode_active({"XDG_CURRENT_DESKTOP": "KDE", "SteamAppId": "0"}))
        self.assertTrue(constants.is_game_mode_active({"XDG_CURRENT_DESKTOP": "KDE", "SteamGameId": "11744658813351886848"}))
        self.assertTrue(constants.is_game_mode_active({"XDG_CURRENT_DESKTOP": "KDE", "SteamAppId": "2734516471"}))
        self.assertTrue(constants.is_game_mode_active({"XDG_CURRENT_DESKTOP": "KDE", "DEKISUGI_FORCE_GAMEMODE": "1"}))
        self.assertTrue(constants.is_game_mode_active({"XDG_CURRENT_DESKTOP": "gamescope"}))
        self.assertTrue(constants.is_game_mode_active({"SteamTenfoot": "1"}))
        self.assertTrue(constants.is_real_gamescope_session({"XDG_CURRENT_DESKTOP": "gamescope", "DEKISUGI_FORCE_GAMEMODE": "1"}))
        self.assertFalse(constants.is_real_gamescope_session({"XDG_CURRENT_DESKTOP": "KDE", "SteamGameId": "2734516471", "DEKISUGI_FORCE_GAMEMODE": "1"}))
        self.assertFalse(constants.is_real_gamescope_session({"XDG_CURRENT_DESKTOP": "gamescope", "DEKISUGI_TEST_GAMEMODE": "1"}))

        # Left nav rail must no longer contain btn_nav_gamemode
        window_path = os.path.join(REPO_ROOT, "dekisugi_app", "ui", "window.py")
        with open(window_path, "r", encoding="utf-8") as f:
            win_src = f.read()
        self.assertNotIn("btn_nav_gamemode", win_src)
        self.assertIn("_init_steam_shortcuts_watcher", win_src)
        self.assertIn("_steam_shortcut_monitors", win_src)

        # Single dynamic GameMode button & live shortcuts.vdf watcher wiring
        adv_path = os.path.join(REPO_ROOT, "dekisugi_app", "ui", "advanced_mixin.py")
        with open(adv_path, "r", encoding="utf-8") as f:
            adv_src = f.read()
        self.assertIn("_adv_btn_gm_action", adv_src)
        self.assertNotIn("_adv_btn_gm_add", adv_src)
        self.assertNotIn("_adv_btn_gm_remove", adv_src)

        dash_path = os.path.join(REPO_ROOT, "dekisugi_app", "ui", "dashboard_mixin.py")
        with open(dash_path, "r", encoding="utf-8") as f:
            self.assertIn("def _init_steam_shortcuts_watcher", f.read())

        # Graceful shutdown must never spawn `steam -shutdown` and must rely on steam.pipe ownership
        self.assertNotIn("-shutdown", inspect.getsource(vdf_shortcuts._shutdown_steam_client_gracefully))
        tmp_steam = os.path.join(self.tmp, "dot_steam")
        os.makedirs(tmp_steam, exist_ok=True)
        with open(os.path.join(tmp_steam, "steam.pipe"), "wb") as f:
            f.write(b"")
        with open(os.path.join(tmp_steam, "steam.pid"), "w", encoding="utf-8") as f:
            f.write("999999\n")
        self.assertIsNone(vdf_shortcuts._get_running_steam_master_pid(steam_dir=tmp_steam))
        with open(os.path.join(tmp_steam, "steam.pid"), "w", encoding="utf-8") as f:
            f.write(f"{os.getpid()}\n")
        self.assertIsNone(vdf_shortcuts._get_running_steam_master_pid(steam_dir=tmp_steam))

        import signal as _sig
        with mock.patch.object(vdf_shortcuts, "_get_running_steam_master_pid", side_effect=[999999, None]), \
             mock.patch.object(vdf_shortcuts.os, "kill") as mock_kill, \
             mock.patch.object(vdf_shortcuts.time, "sleep"):
            self.assertTrue(vdf_shortcuts._shutdown_steam_client_gracefully(timeout_sec=2.0))
            mock_kill.assert_called_once_with(999999, _sig.SIGTERM)

    def test_arm64_asset_selection_and_elf_compat(self):
        import struct

        triple_assets = [
            {"name": "dekisugi-linux-amd64-v1.0.1.tar.gz", "browser_download_url": "https://example.invalid/amd64.tar.gz"},
            {"name": "dekisugi-linux-amd64-v1.0.1-compatible.tar.gz", "browser_download_url": "https://example.invalid/compat.tar.gz"},
            {"name": "dekisugi-linux-arm64-v1.0.1.tar.gz", "browser_download_url": "https://example.invalid/arm64.tar.gz"},
            {"name": "dekisugi-linux-arm64-v1.0.1.tar.gz.sha256", "browser_download_url": "https://example.invalid/arm64.sha256"},
        ]
        f_std, p_std = UpdateService.select_release_assets(triple_assets, prefer_compatible=False, target_arch="amd64")
        f_cmp, p_cmp = UpdateService.select_release_assets(triple_assets, prefer_compatible=True, target_arch="amd64")
        f_arm, p_arm = UpdateService.select_release_assets(triple_assets, prefer_compatible=False, target_arch="arm64")
        f_arm_c, p_arm_c = UpdateService.select_release_assets(triple_assets, prefer_compatible=True, target_arch="arm64")
        self.assertEqual(f_std["name"], "dekisugi-linux-amd64-v1.0.1.tar.gz")
        self.assertEqual(f_cmp["name"], "dekisugi-linux-amd64-v1.0.1-compatible.tar.gz")
        self.assertEqual(f_arm["name"], "dekisugi-linux-arm64-v1.0.1.tar.gz")
        self.assertEqual(f_arm_c["name"], "dekisugi-linux-arm64-v1.0.1.tar.gz")
        self.assertIsNone(p_std)
        self.assertIsNone(p_cmp)
        self.assertIsNone(p_arm)
        self.assertIsNone(p_arm_c)

        # amd64 must never fall back to an arm64-only asset list
        arm_only = [
            {"name": "dekisugi-linux-arm64-v1.0.1.tar.gz", "browser_download_url": "https://example.invalid/arm64.tar.gz"},
        ]
        self.assertEqual(UpdateService.select_release_assets(arm_only, prefer_compatible=False, target_arch="amd64"), (None, None))
        self.assertEqual(UpdateService.select_release_assets(arm_only, prefer_compatible=True, target_arch="amd64"), (None, None))

        # ARM64 hosts lack AVX2 in /proc/cpuinfo and must not ask for -compatible
        with mock.patch.object(update_service, "get_host_arch_tag", return_value="arm64"), \
             mock.patch.object(update_service, "is_cpu_avx2_supported", return_value=False):
            self.assertFalse(UpdateService.should_prefer_compatible_package(self.tmp))

        # ELF e_machine detection & cross-arch mismatch reporting
        def _fake_elf(path, e_machine):
            hdr = bytearray(20)
            hdr[0:4] = b"\x7fELF"
            hdr[4] = 2  # ELFCLASS64
            hdr[5] = 1  # ELFDATA2LSB
            hdr[18:20] = struct.pack("<H", e_machine)
            with open(path, "wb") as f:
                f.write(bytes(hdr) + b"\x00" * 1024)

        amd64_bin = os.path.join(self.tmp, "mihomo_amd64")
        arm64_bin = os.path.join(self.tmp, "mihomo_arm64")
        _fake_elf(amd64_bin, 62)
        _fake_elf(arm64_bin, 183)
        self.assertEqual(compat.detect_elf_machine(amd64_bin), "amd64")
        self.assertEqual(compat.detect_elf_machine(arm64_bin), "arm64")

        with mock.patch.object(compat, "get_host_arch_tag", return_value="arm64"):
            ok_arm = compat.check_core_cpu_compatibility_for_path(arm64_bin)
            bad_x86 = compat.check_core_cpu_compatibility_for_path(amd64_bin)
            self.assertTrue(ok_arm["is_compatible"])
            self.assertFalse(bad_x86["is_compatible"])
            self.assertEqual(bad_x86["reason_code"], "arch_mismatch")
            self.assertIn("arm64", compat.build_core_incompatible_error_message(bad_x86))
            self.assertIn("amd64", compat.build_core_incompatible_dialog_message(bad_x86))

    def test_changelog_markdown_extraction_and_parsing(self):
        self.assertIn("Bug fixes", update_service.extract_display_changelog("   \r\n  "))

        raw = (
            "### Added / 新增\r\n"
            "- **支持 `ARM64` 包**：详见 [`README.md`](README.md)。\r\n"
            "  - 次级条目 `em_aarch64`\r\n"
            "\r\n"
            "---\r\n"
            "\r\n"
            "### Open-Source Build Provenance & Checksums\r\n"
            "| Artifact | SHA-256 |\r\n"
            "| --- | --- |\r\n"
            "| foo | deadbeef |\r\n"
        )
        cleaned = update_service.extract_display_changelog(raw)
        self.assertNotIn("Provenance", cleaned)
        self.assertNotIn("deadbeef", cleaned)
        self.assertIn("### Added / 新增", cleaned)

        standalone = "### Open-Source Build Provenance & Checksums\n| a | b |\n"
        self.assertIn("Bug fixes", update_service.extract_display_changelog(standalone))

        blocks = update_service.parse_changelog_blocks(raw)
        self.assertEqual(blocks[0][0], "heading")
        self.assertEqual(blocks[0][2], [("text", "Added / 新增")])
        self.assertEqual(blocks[1][0], "bullet")
        self.assertEqual(blocks[1][1], 0)
        self.assertEqual(
            blocks[1][2],
            [
                ("bold", "支持 "),
                ("bold_code", "ARM64"),
                ("bold", " 包"),
                ("text", "：详见 "),
                ("code", "README.md"),
                ("text", "。"),
            ],
        )
        self.assertEqual(blocks[2][0], "bullet")
        self.assertEqual(blocks[2][1], 1)
        self.assertEqual(
            blocks[2][2],
            [("text", "次级条目 "), ("code", "em_aarch64")],
        )
        for _bt, _lvl, runs in blocks:
            for _kind, seg in runs:
                self.assertNotIn("**", seg)
                self.assertNotIn("`", seg)
                self.assertNotIn("](README.md)", seg)

    def test_all_toast_messages_are_english_only(self):
        import ast

        cjk_re = re.compile(r"[\u4e00-\u9fff]")
        py_files = [os.path.join(REPO_ROOT, "dekisugi.py")]
        pkg_root = os.path.join(REPO_ROOT, "dekisugi_app")
        for cur, dirs, files in os.walk(pkg_root):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fn in sorted(files):
                if fn.endswith(".py"):
                    py_files.append(os.path.join(cur, fn))

        checked_funcs = {
            "_adv_on_ports_applied": {"msg"},
            "_adv_on_block_toggled_done": {"msg"},
            "_adv_on_repair_done": {"suffix"},
            "_set_run_mode": {"mode_en", "mode_zh"},
        }
        offenders = []
        for path in py_files:
            rel = os.path.relpath(path, REPO_ROOT)
            with open(path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("_toast", "show_toast"):
                    arg_src = ast.unparse(node)
                    if cjk_re.search(arg_src):
                        offenders.append(f"{rel}:{node.lineno}: {arg_src}")
                if isinstance(node, ast.FunctionDef) and node.name in checked_funcs:
                    target_vars = checked_funcs[node.name]
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Assign):
                            for tgt in sub.targets:
                                if isinstance(tgt, ast.Name) and tgt.id in target_vars:
                                    val_src = ast.unparse(sub.value)
                                    if cjk_re.search(val_src):
                                        offenders.append(f"{rel}:{sub.lineno} ({node.name}.{tgt.id}): {val_src}")
        self.assertEqual(offenders, [], "Non-English toast messages found:\n" + "\n".join(offenders))

    def test_update_lock_and_stop_cli_preserve_temp_update_and_bilingual_errors(self):
        import errno
        from dekisugi_app.core import lifecycle

        tmp_base = os.path.join(self.tmp, "upd_lock_base")
        tmp_upd = os.path.join(tmp_base, "temp_update")
        os.makedirs(tmp_upd, exist_ok=True)
        pkg = os.path.join(tmp_upd, "pkg.tar.gz")
        old_f = os.path.join(tmp_base, "dekisugi.py.old")
        new_f = os.path.join(tmp_base, "dekisugi.py.new")
        for p in (pkg, old_f, new_f):
            with open(p, "wb") as f:
                f.write(b"data")
        lock_f = os.path.join(tmp_base, ".update.lock")
        with open(lock_f, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))

        res_skip = constants.cleanup_leftover_update_artifacts(tmp_base)
        self.assertEqual(res_skip.get("skipped"), "update_in_progress")
        self.assertTrue(os.path.exists(pkg))
        self.assertTrue(os.path.exists(old_f))
        self.assertTrue(os.path.exists(new_f))

        # Stale dead PID lock must be removed together with temp_update/
        with open(lock_f, "w", encoding="utf-8") as f:
            f.write("9999999")
        constants.cleanup_leftover_update_artifacts(tmp_base)
        self.assertFalse(os.path.exists(lock_f))
        self.assertFalse(os.path.exists(tmp_upd))

        # --stop, --cleanup-proxy, and --revoke-permissions must never invoke cleanup_leftover_update_artifacts
        for flag in ("--stop", "--cleanup-proxy", "--revoke-permissions"):
            with mock.patch.object(lifecycle, "cleanup_leftover_update_artifacts") as mock_clean, \
                 mock.patch.object(lifecycle, "stop_daemon_global", return_value=True), \
                 mock.patch.object(lifecycle, "cleanup_proxy_if_core_stopped", return_value=True), \
                 mock.patch.object(lifecycle, "revoke_permissions_global", return_value=True), \
                 mock.patch.object(lifecycle.sys, "exit", side_effect=SystemExit(0)):
                with self.assertRaises(SystemExit):
                    lifecycle._run_headless_cli([flag])
                mock_clean.assert_not_called()

        # Bilingual I/O error formatting
        fnf_msg = constants.format_http_error(
            FileNotFoundError(errno.ENOENT, "没有那个文件或目录", "/tmp/dekisugi-linux-amd64-v1.0.1.tar.gz")
        )
        self.assertIn("Required file not found", fnf_msg)
        self.assertIn("dekisugi-linux-amd64-v1.0.1.tar.gz", fnf_msg)
        self.assertIn("不存在", fnf_msg)

        perm_msg = constants.format_http_error(PermissionError(errno.EACCES, "Permission denied", "/tmp/x"))
        self.assertIn("Permission denied", perm_msg)
        self.assertIn("权限不足", perm_msg)

        nospc_msg = constants.format_http_error(OSError(errno.ENOSPC, "No space left on device"))
        self.assertIn("No space left on device", nospc_msg)
        self.assertIn("磁盘空间不足", nospc_msg)

        with self.assertRaises(RuntimeError) as ctx_miss:
            UpdateService._safe_extract_archive(os.path.join(self.tmp, "missing.tar.gz"), os.path.join(self.tmp, "ext"))
        self.assertIn("Update archive is missing", str(ctx_miss.exception))
        self.assertIn("更新包文件缺失", str(ctx_miss.exception))

    def test_gamemode_toggle_sync_and_start_sh_tun_dns_flush(self):
        from dekisugi_app.core import clash_api

        # START_SH must remain valid bash and flush resolved caches after TUN startup
        start_sh = constants.START_SH
        sh_tmp = os.path.join(self.tmp, "start_check.sh")
        with open(sh_tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(start_sh)
        res = subprocess.run(["bash", "-n", sh_tmp], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn('if [ "$TUN_STATUS" = "true" ]; then', start_sh)
        self.assertIn("resolvectl flush-caches", start_sh)

        # _query_live_tun_state must forward base_dir to _controller_urlopen
        class _FakeResp:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return b'{"tun": {"enable": true}}'

        with mock.patch.object(clash_api, "_controller_urlopen", return_value=_FakeResp()) as mock_open:
            self.assertTrue(clash_api._query_live_tun_state(9090, timeout=0.6, base_dir="/tmp/x"))
            mock_open.assert_called_once_with(
                "http://127.0.0.1:9090/configs", method="GET", timeout=0.6, base_dir="/tmp/x"
            )

        # Verify Desktop/GameMode bidirectional toggle sync hooks
        with open(os.path.join(REPO_ROOT, "dekisugi_app", "ui", "dashboard_mixin.py"), "r", encoding="utf-8") as f:
            dash_src = f.read()
        with open(os.path.join(REPO_ROOT, "dekisugi_app", "ui", "window.py"), "r", encoding="utf-8") as f:
            win_src = f.read()
        self.assertIn("self._sync_all_system_toggles()", dash_src.split("def _sync_all_files_from_disk", 1)[1].split("def _sync_all_system_toggles", 1)[0])
        self.assertIn("self._sync_all_system_toggles()", win_src.split("def _on_win_map_event", 1)[1].split("def _on_win_unmap_event", 1)[0])
        self.assertIn("last_toggle_sync_ts", dash_src.split("def _start_core_status_monitor", 1)[1].split("def _periodic_check_core_status", 1)[0])
        self.assertIn("gm_active=bool(real_tun and cap_ready)", dash_src)

    def test_updater_range_resume_truncation_and_route_failover(self):
        from dekisugi_app.core.update_service import DownloadRoute

        payload = os.urandom(150000)
        corrupt_payload = bytes([b ^ 0xFF for b in payload])
        good_sha = _sha256_bytes(payload)
        state = {"resumable_hits": 0, "range_headers": []}

        class _RangeHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                rng = self.headers.get("Range")
                if self.path == "/truncated-resumable":
                    state["resumable_hits"] += 1
                    if rng:
                        state["range_headers"].append(rng)
                        m = re.match(r"^bytes=(\d+)-$", rng.strip())
                        start = int(m.group(1)) if m else 0
                        tail = payload[start:]
                        self.send_response(206)
                        self.send_header("Content-Range", f"bytes {start}-{len(payload) - 1}/{len(payload)}")
                        self.send_header("Content-Length", str(len(tail)))
                        self.send_header("Accept-Ranges", "bytes")
                        self.end_headers()
                        self.wfile.write(tail)
                    else:
                        cut = int(len(payload) * 0.6)
                        self.send_response(200)
                        self.send_header("Content-Length", str(len(payload)))
                        self.send_header("Accept-Ranges", "bytes")
                        self.end_headers()
                        self.wfile.write(payload[:cut])
                elif self.path == "/truncated-no-range":
                    cut = int(len(payload) * 0.5)
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("Accept-Ranges", "none")
                    self.end_headers()
                    self.wfile.write(payload[:cut])
                elif self.path == "/corrupt":
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(corrupt_payload)))
                    self.send_header("Accept-Ranges", "bytes")
                    self.end_headers()
                    self.wfile.write(corrupt_payload)
                elif self.path == "/good":
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("Accept-Ranges", "bytes")
                    self.end_headers()
                    self.wfile.write(payload)
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *_a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RangeHandler)
        port = srv.server_address[1]
        base = f"http://127.0.0.1:{port}"
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            # 1) Truncated stream with Accept-Ranges: bytes resumes via HTTP 206
            dl_1 = os.path.join(self.tmp, "resume.tar.gz")
            r_resume = [DownloadRoute(url=f"{base}/truncated-resumable", label="r-resume", force_direct=True)]
            got_sha, got_lbl = UpdateService._download_archive_with_routes(r_resume, dl_1, good_sha)
            self.assertEqual(got_sha, good_sha)
            self.assertEqual(got_lbl, "r-resume")
            self.assertEqual(state["resumable_hits"], 2)
            self.assertTrue(state["range_headers"])
            with open(dl_1, "rb") as f:
                self.assertEqual(f.read(), payload)

            # 2) Truncated stream without range support fails as incomplete, NOT SHA-256 mismatch
            dl_2 = os.path.join(self.tmp, "trunc.tar.gz")
            r_trunc = [DownloadRoute(url=f"{base}/truncated-no-range", label="r-trunc", force_direct=True)]
            with self.assertRaises(RuntimeError) as ctx_trunc:
                UpdateService._download_archive_with_routes(r_trunc, dl_2, good_sha)
            msg_trunc = str(ctx_trunc.exception)
            self.assertIn("中断", msg_trunc)
            self.assertIn("closed early", msg_trunc)
            self.assertNotIn("SHA-256", msg_trunc)
            self.assertFalse(os.path.exists(dl_2))

            # 3) Failover from truncated route -> good route
            dl_3 = os.path.join(self.tmp, "failover_trunc.tar.gz")
            r_ft = [
                DownloadRoute(url=f"{base}/truncated-no-range", label="r-bad-trunc", force_direct=True),
                DownloadRoute(url=f"{base}/good", label="r-good-1", force_direct=True),
            ]
            got_sha, got_lbl = UpdateService._download_archive_with_routes(r_ft, dl_3, good_sha)
            self.assertEqual((got_sha, got_lbl), (good_sha, "r-good-1"))
            with open(dl_3, "rb") as f:
                self.assertEqual(f.read(), payload)

            # 4) Failover from corrupt full-length SHA-256 mismatch route -> good route
            dl_4 = os.path.join(self.tmp, "failover_sha.tar.gz")
            r_fs = [
                DownloadRoute(url=f"{base}/corrupt", label="r-bad-sha", force_direct=True),
                DownloadRoute(url=f"{base}/good", label="r-good-2", force_direct=True),
            ]
            got_sha, got_lbl = UpdateService._download_archive_with_routes(r_fs, dl_4, good_sha)
            self.assertEqual((got_sha, got_lbl), (good_sha, "r-good-2"))
            with open(dl_4, "rb") as f:
                self.assertEqual(f.read(), payload)

            # 5) All routes corrupt raises SHA-256 error and cleans up file
            dl_5 = os.path.join(self.tmp, "all_corrupt.tar.gz")
            r_cc = [
                DownloadRoute(url=f"{base}/corrupt", label="r-c1", force_direct=True),
                DownloadRoute(url=f"{base}/corrupt", label="r-c2", force_direct=True),
            ]
            with self.assertRaises(RuntimeError) as ctx_sha:
                UpdateService._download_archive_with_routes(r_cc, dl_5, good_sha)
            self.assertIn("SHA-256", str(ctx_sha.exception))
            self.assertFalse(os.path.exists(dl_5))

            # 6) ProxyHandler uses system proxy (no args) for force_direct=False without proxy_address, and {} for force_direct=True
            dl_6 = os.path.join(self.tmp, "proxy_check.tar.gz")
            fake_opener = mock.MagicMock()
            fake_opener.open.side_effect = OSError("stop after handler check")
            routes_ph = [
                DownloadRoute(url="https://example.invalid/a.tar.gz", label="sys-proxy", proxy_address="", force_direct=False),
                DownloadRoute(url="https://example.invalid/b.tar.gz", label="direct", proxy_address="", force_direct=True),
            ]
            with mock.patch("urllib.request.ProxyHandler") as mock_ph, \
                 mock.patch("urllib.request.build_opener", return_value=fake_opener):
                with self.assertRaises(OSError):
                    UpdateService._download_archive_with_routes(routes_ph, dl_6, good_sha)
            self.assertEqual(mock_ph.call_args_list, [mock.call(), mock.call({})])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_v102_pkla_gui_preflight_supply_chain_ui_and_gamepad(self):
        import importlib.util
        import struct
        import types

        # 1) Ubuntu 22.04 Polkit < 0.106 version parsing & .pkla generation/cleanup
        self.assertEqual(system_linux.parse_polkit_version("pkaction version 0.105"), (0, 105))
        self.assertEqual(system_linux.parse_polkit_version("pkaction version 124"), (124,))
        self.assertEqual(system_linux.parse_polkit_version("unknown"), ())
        pkla_res = system_linux.build_resolved_pkla_rule("deck")
        self.assertIn("Identity=unix-user:deck", pkla_res)
        for act in system_linux.RESOLVED_ALLOWED_ACTIONS:
            self.assertIn(act, pkla_res)
        pkla_nm = system_linux.build_nm_reload_pkla_rule("deck")
        self.assertIn("Action=org.freedesktop.NetworkManager.reload", pkla_nm)
        self.assertIn(system_linux.POLKIT_RESOLVED_PKLA_PATH, system_linux.build_tun_auth_script("deck", include_pkla=True))
        self.assertNotIn(system_linux.POLKIT_RESOLVED_PKLA_PATH, system_linux.build_tun_auth_script("deck", include_pkla=False))
        self.assertIn(system_linux.POLKIT_NM_RELOAD_PKLA_PATH, system_linux.build_portal_auth_script("deck", include_pkla=True))
        self.assertNotIn(system_linux.POLKIT_NM_RELOAD_PKLA_PATH, system_linux.build_portal_auth_script("deck", include_pkla=False))
        rev = system_linux.build_revoke_permissions_script()
        self.assertIn(system_linux.POLKIT_RESOLVED_PKLA_PATH, rev)
        self.assertIn(system_linux.POLKIT_NM_RELOAD_PKLA_PATH, rev)

        # 2) GUI dependency preflight & distro commands
        self.assertIn("python3-gi-cairo", constants.detect_distro_install_cmd("ID=ubuntu\nVERSION_ID=\"24.04\"\n"))
        self.assertIn("dnf install", constants.detect_distro_install_cmd("ID=bazzite\n"))
        self.assertIn("pacman -S", constants.detect_distro_install_cmd("ID=steamos\n"))
        msg = constants.format_missing_gui_deps_message(["gi-cairo (python3-gi-cairo)"], "ID=ubuntu\n")
        self.assertIn("python3-gi-cairo", msg)
        self.assertIn("Missing GUI dependencies", msg)
        with open(os.path.join(REPO_ROOT, "dekisugi.py"), "r", encoding="utf-8") as f:
            entry_src = f.read()
        self.assertLess(entry_src.index("_run_headless_cli(_argv)"), entry_src.index("check_gui_dependencies()"))
        with open(os.path.join(REPO_ROOT, "dekisugi_app", "common", "constants.py"), "r", encoding="utf-8") as f:
            const_src = f.read()
        self.assertIn('gi.require_version("Gtk", "3.0")', const_src)
        self.assertIn('gi.require_version("Gdk", "3.0")', const_src)
        detect_gui = (
            "try:\n"
            "    import gi\n"
            "    gi.require_version('Gtk', '3.0')\n"
            "    gi.require_version('Gdk', '3.0')\n"
            "    import cairo\n"
            "    gi.require_foreign('cairo')\n"
            "except Exception:\n"
            "    raise SystemExit(10)\n"
        )
        has_gui = subprocess.run([sys.executable, "-c", detect_gui], cwd=REPO_ROOT, capture_output=True, text=True, timeout=15).returncode == 0
        if has_gui:
            res_gui = subprocess.run(
                [sys.executable, "-c", "from dekisugi_app.common.constants import check_gui_dependencies; ok, m = check_gui_dependencies(); assert ok and not m, (ok, m)"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(res_gui.returncode, 0, f"stderr={res_gui.stderr}\nstdout={res_gui.stdout}")

        # 3) Supply-chain Fail-Closed & pinned Mihomo v1.19.34 hashes
        pkg_path = os.path.join(REPO_ROOT, ".github", "scripts", "package_release.py")
        spec = importlib.util.spec_from_file_location("dekisugi_pkg_rel", pkg_path)
        pkg_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pkg_mod)
        std_pin = pkg_mod.PINNED_MIHOMO_SHA256["v1.19.34"]["mihomo-linux-amd64-v1.19.34.gz"]
        with open(os.path.join(REPO_ROOT, ".github", "workflows", "ci.yml"), "r", encoding="utf-8") as f:
            self.assertIn(std_pin, f.read())
        dl_dest = os.path.join(self.tmp, "asset.bin")
        with self.assertRaises(RuntimeError):
            pkg_mod._download_asset({"name": "x.gz", "browser_download_url": "https://example.invalid/x.gz"}, dl_dest)
        with self.assertRaises(RuntimeError):
            pkg_mod._download_asset(
                {"name": "x.gz", "browser_download_url": "https://example.invalid/x.gz", "digest": "sha256:" + ("0" * 64)},
                dl_dest,
                pinned_sha256=std_pin,
            )

        # 4) UI bug regressions: @staticmethod, titlebar reset, switch set_state, runtime.yaml rebuild, systemd units
        with open(os.path.join(REPO_ROOT, "dekisugi_app", "ui", "nodes_mixin.py"), "r", encoding="utf-8") as f:
            nodes_src = f.read()
        self.assertIn("@staticmethod\n    def _format_delay_text(delay_val):", nodes_src)
        with open(os.path.join(REPO_ROOT, "dekisugi_app", "ui", "dialogs.py"), "r", encoding="utf-8") as f:
            self.assertIn("def reset_titlebar_button_states(window):", f.read())
        with open(os.path.join(REPO_ROOT, "dekisugi_app", "ui", "window.py"), "r", encoding="utf-8") as f:
            win_src = f.read()
        self.assertIn("reset_titlebar_button_states(self)", win_src)
        self.assertIn("ensure_user_systemd_units(", win_src)
        self.assertIn("gp.stop()", win_src)
        with open(os.path.join(REPO_ROOT, "dekisugi_app", "ui", "dashboard_mixin.py"), "r", encoding="utf-8") as f:
            dash_src = f.read()
        self.assertIn("sw.set_state(val)", dash_src)
        self.assertIn("ensure_runtime_config_for_base(active_yaml, self.base_dir)", dash_src)
        self.assertIn("GLib.idle_add(_continue_enable)", dash_src)
        self.assertIn("GLib.idle_add(_continue_portal)", dash_src)

        fake_home = os.path.join(self.tmp, "home")
        os.makedirs(fake_home, exist_ok=True)
        with mock.patch.dict(os.environ, {"HOME": fake_home}), \
             mock.patch.object(system_linux, "run_user_systemctl") as mock_sc:
            self.assertTrue(system_linux.ensure_user_systemd_units(main_script="/opt/dk/dekisugi.py", python_exe="/usr/bin/python3"))
            self.assertEqual(mock_sc.call_count, 1)
            self.assertTrue(system_linux.ensure_user_systemd_units(main_script="/opt/dk/dekisugi.py", python_exe="/usr/bin/python3"))
            self.assertEqual(mock_sc.call_count, 1)  # idempotent, no redundant reload

        # 5) GamepadController reconnects after EOF and exits cleanly on stop()
        from dekisugi_app.steam.gamepad import GamepadController

        events = []
        r1, w1 = os.pipe()
        r2, w2 = os.pipe()
        fake_dev1 = os.path.join(self.tmp, "js0")
        fake_dev2 = os.path.join(self.tmp, "js1")
        # Close w1 immediately to simulate Bluetooth disconnect EOF; send button 0 press on pipe 2
        os.close(w1)
        os.write(w2, struct.pack("IhBB", 0, 1, 0x01, 0))
        os.close(w2)

        gp = object.__new__(GamepadController)
        gp.window = types.SimpleNamespace(trigger_confirm=lambda: events.append("confirm"), trigger_back=lambda: None, navigate_focus=lambda *_: None)
        gp.running = True
        gp.axis_state = {}
        gp._last_btn_time = {}
        gp._last_axis_time = 0.0
        gp._hold_timer = None
        gp._held_direction = None
        gp._hold_start_time = 0.0
        gp._hold_step_delay = 0.20

        hits = {"n": 0}
        def _fake_glob(_pat):
            hits["n"] += 1
            if hits["n"] == 1:
                return [fake_dev1]
            if hits["n"] == 2:
                return [fake_dev2]
            gp.running = False
            return []

        def _fake_open(path, _mode="rb", buffering=0):
            fd = r1 if path == fake_dev1 else r2
            return os.fdopen(fd, "rb", buffering=buffering)

        fake_glib = types.SimpleNamespace(
            idle_add=lambda fn, *args: (fn(*args) if callable(fn) else None) or False,
            source_remove=lambda _id: True,
        )
        fake_gi = types.ModuleType("gi")
        fake_repo = types.ModuleType("gi.repository")
        fake_repo.GLib = fake_glib
        with mock.patch.dict(sys.modules, {"gi": fake_gi, "gi.repository": fake_repo}), \
             mock.patch("glob.glob", side_effect=_fake_glob), \
             mock.patch("builtins.open", side_effect=_fake_open):
            gp._poll_joystick(poll_interval=0.01, select_timeout=0.05)

        self.assertGreaterEqual(hits["n"], 3)
        self.assertEqual(events, ["confirm"])

    def test_static_ast_gates_methods_glib_open_subprocess_and_py310(self):
        import ast
        import inspect

        py_files = [os.path.join(REPO_ROOT, "dekisugi.py")]
        pkg_root = os.path.join(REPO_ROOT, "dekisugi_app")
        for cur, dirs, files in os.walk(pkg_root):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fn in sorted(files):
                if fn.endswith(".py"):
                    py_files.append(os.path.join(cur, fn))

        bad_methods = []
        bad_glib = []
        bad_opens = []
        bad_subproc = []
        bad_py310 = []
        truthy_callees = {"show_error", "show_warning", "show_info", "show_ok_cancel", "show_password_required_dialog"}

        for path in py_files:
            rel = os.path.relpath(path, REPO_ROOT)
            with open(path, "r", encoding="utf-8") as f:
                src = f.read()
            try:
                tree = ast.parse(src, filename=rel, feature_version=(3, 10))
            except SyntaxError as ex:
                bad_py310.append(f"{rel}:{ex.lineno}: {ex.msg}")
                continue

            parent = {}
            for p in ast.walk(tree):
                for ch in ast.iter_child_nodes(p):
                    parent[ch] = p

            for node in ast.walk(tree):
                # 1) Every class method must declare self/cls or @staticmethod/@classmethod
                if isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef):
                            decs = [ast.unparse(d) for d in item.decorator_list]
                            is_static = any("staticmethod" in d for d in decs)
                            is_cls = any("classmethod" in d for d in decs)
                            args = [a.arg for a in item.args.args]
                            if not is_static:
                                if not args:
                                    bad_methods.append(f"{rel}:{item.lineno} {node.name}.{item.name}()")
                                elif is_cls and args[0] != "cls":
                                    bad_methods.append(f"{rel}:{item.lineno} {node.name}.{item.name}({args[0]})")
                                elif not is_cls and args[0] not in ("self", "cls"):
                                    bad_methods.append(f"{rel}:{item.lineno} {node.name}.{item.name}({args[0]})")

                if isinstance(node, ast.Call):
                    fn = ast.unparse(node.func)
                    # 2) GLib.idle_add / timeout_add lambdas calling truthy dialog helpers must append `and False`
                    if fn in ("GLib.idle_add", "GLib.timeout_add") and node.args and isinstance(node.args[0], ast.Lambda):
                        body = node.args[0].body
                        body_src = ast.unparse(body)
                        has_guard = isinstance(body, ast.BoolOp) and isinstance(body.op, ast.And) and isinstance(body.values[-1], ast.Constant) and body.values[-1].value is False
                        if not has_guard:
                            for sub in ast.walk(body):
                                if isinstance(sub, ast.Call):
                                    cname = sub.func.attr if isinstance(sub.func, ast.Attribute) else (sub.func.id if isinstance(sub.func, ast.Name) else "")
                                    if cname in truthy_callees:
                                        bad_glib.append(f"{rel}:{node.lineno}: {body_src[:100]}")
                                        break
                    # 3) Every open() must be managed inside a `with` statement
                    if isinstance(node.func, ast.Name) and node.func.id == "open":
                        if not isinstance(parent.get(node), ast.withitem):
                            bad_opens.append(f"{rel}:{node.lineno}: {ast.unparse(node)[:80]}")
                    # 4) UI subprocess.run/check_output/check_call must specify timeout=
                    if rel.startswith(os.path.join("dekisugi_app", "ui") + os.sep) and fn in ("subprocess.run", "subprocess.check_output", "subprocess.check_call"):
                        if "timeout" not in {k.arg for k in node.keywords}:
                            bad_subproc.append(f"{rel}:{node.lineno}: {fn}")

        self.assertEqual(bad_py310, [], f"Python 3.10 syntax errors: {bad_py310}")
        self.assertEqual(bad_methods, [], f"Methods missing self/cls/@staticmethod: {bad_methods}")
        self.assertEqual(bad_glib, [], f"GLib callbacks missing 'and False': {bad_glib}")
        self.assertEqual(bad_opens, [], f"Unmanaged open() calls: {bad_opens}")
        self.assertEqual(bad_subproc, [], f"UI subprocess calls missing timeout=: {bad_subproc}")

        # 6) Check DekisugiWindow MRO method existence & call arity when GTK3 is available
        gui_ok, _ = constants.check_gui_dependencies()
        if gui_ok:
            from dekisugi_app.ui.window import DekisugiWindow

            mixin_files = [
                "dekisugi_app/ui/window.py",
                "dekisugi_app/ui/dashboard_mixin.py",
                "dekisugi_app/ui/nodes_mixin.py",
                "dekisugi_app/ui/advanced_mixin.py",
                "dekisugi_app/ui/gamemode_mixin.py",
            ]
            assigned_attrs = set()
            parsed_mixins = []
            for rel in mixin_files:
                with open(os.path.join(REPO_ROOT, rel), "r", encoding="utf-8") as f:
                    tree = ast.parse(f.read(), filename=rel)
                parsed_mixins.append((rel, tree))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Assign):
                        for tgt in node.targets:
                            if isinstance(tgt, ast.Attribute) and isinstance(tgt.value, ast.Name) and tgt.value.id == "self":
                                assigned_attrs.add(tgt.attr)

            missing_mro = []
            bad_arity = []
            for rel, tree in parsed_mixins:
                top_classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and (n.name.endswith("Mixin") or n.name == "DekisugiWindow")]
                for cls_node in top_classes:
                    for node in ast.walk(cls_node):
                        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                            if isinstance(node.func.value, ast.Name) and node.func.value.id == "self":
                                mname = node.func.attr
                                if not hasattr(DekisugiWindow, mname):
                                    if mname not in assigned_attrs:
                                        missing_mro.append(f"{rel}:{node.lineno}: self.{mname}()")
                                else:
                                    raw_attr = inspect.getattr_static(DekisugiWindow, mname, None)
                                    if raw_attr is not None and not isinstance(raw_attr, property):
                                        func = raw_attr.__func__ if isinstance(raw_attr, (staticmethod, classmethod)) else raw_attr
                                        if inspect.isfunction(func):
                                            has_star = any(isinstance(a, ast.Starred) for a in node.args)
                                            has_kwstar = any(k.arg is None for k in node.keywords)
                                            if not has_star and not has_kwstar:
                                                pos = [object()] * len(node.args)
                                                if not isinstance(raw_attr, staticmethod):
                                                    pos = [object()] + pos
                                                kw = {k.arg: object() for k in node.keywords}
                                                try:
                                                    inspect.signature(func).bind(*pos, **kw)
                                                except TypeError as te:
                                                    bad_arity.append(f"{rel}:{node.lineno}: self.{mname} -> {te}")
            self.assertEqual(missing_mro, [], f"Missing DekisugiWindow MRO methods: {missing_mro}")
            self.assertEqual(bad_arity, [], f"DekisugiWindow call arity mismatches: {bad_arity}")


if __name__ == "__main__":
    unittest.main()
