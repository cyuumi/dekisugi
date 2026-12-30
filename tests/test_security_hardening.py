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


if __name__ == "__main__":
    unittest.main()
