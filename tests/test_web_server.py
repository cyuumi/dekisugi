"""Unit tests for the GameMode-only token-protected LAN config web server."""

import ast
import http.client
import json
import os
import shutil
import socket
import tempfile
import unittest
import urllib.parse
from unittest import mock

from dekisugi_app.common import constants
from dekisugi_app.common.theme import BOXED_BTN_ICON_SVGS
from dekisugi_app.core import web_server

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestLanConfigWebServer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dekisugi_web_test_")
        self.cfg_dir = os.path.join(self.tmp, "config")
        self.log_dir = os.path.join(self.tmp, "logs")
        os.makedirs(self.cfg_dir, exist_ok=True)
        self._p_log = mock.patch.object(constants, "LOG_DIR", self.log_dir)
        self._p_err = mock.patch.object(constants, "APP_ERROR_LOG", os.path.join(self.log_dir, "app_error.log"))
        self._p_log.start()
        self._p_err.start()

        self.yaml_path = os.path.join(self.cfg_dir, "config.yaml")
        self.settings_path = os.path.join(self.cfg_dir, "settings.json")
        with open(self.yaml_path, "w", encoding="utf-8") as f:
            f.write(
                "proxy-providers:\n"
                "  1.Main:\n"
                "    type: http\n"
                "    url: 'https://example.com/sub?a=1&b=\"x\"'\n"
                "  2.Back:\n"
                "    type: http\n"
                '    url: "https://example.org/backup"\n'
                "  3.Extra:\n"
                "    type: http\n"
                '    url: ""\n'
                "# [NATIVE_URL] https://example.net/native\n"
            )
        with open(self.settings_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "urls": ["https://example.com/sub", "https://example.org/backup", ""],
                    "NativeUrl": "https://example.net/native",
                },
                f,
                indent=4,
            )

        self.callbacks = []
        self._p_alive = mock.patch.object(web_server, "_is_core_process_alive", return_value=False)
        self._p_alive.start()
        self.token = web_server.generate_session_token()
        self.srv = web_server.LanConfigWebServer(
            host="127.0.0.1",
            port=0,
            token=self.token,
            base_dir=self.tmp,
            on_config_applied=lambda mode, st: self.callbacks.append((mode, st)),
        )
        self.assertTrue(self.srv.start())
        self.port = self.srv.actual_port

    def tearDown(self):
        self.srv.stop()
        self._p_alive.stop()
        self._p_err.stop()
        self._p_log.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read().decode("utf-8", errors="replace")
            return resp.status, dict(resp.getheaders()), data
        finally:
            conn.close()

    def _raw_post(self, raw_headers):
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
            s.sendall(raw_headers.encode("latin-1"))
            s.shutdown(socket.SHUT_WR)
            chunks = []
            while True:
                buf = s.recv(4096)
                if not buf:
                    break
                chunks.append(buf)
        return b"".join(chunks).decode("utf-8", errors="replace")

    def test_get_with_valid_query_token_renders_and_escapes(self):
        status, headers, redir_body = self._request("GET", f"/?t={urllib.parse.quote(self.token, safe='')}")
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/")
        self.assertEqual(redir_body, "")
        self.assertIn("no-store", headers.get("Cache-Control", ""))
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(headers.get("Referrer-Policy"), "no-referrer")
        cookie = headers.get("Set-Cookie", "")
        self.assertIn(f"{web_server.WEB_TOKEN_COOKIE}={self.token}", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("Max-Age=", cookie)

        status, headers, body = self._request(
            "GET",
            "/",
            headers={"Cookie": f"{web_server.WEB_TOKEN_COOKIE}={self.token}"},
        )
        self.assertEqual(status, 200)
        self.assertIn('action="/"', body)
        self.assertNotIn('action="/?t=', body)
        self.assertIn(f'<input type="hidden" name="t" value="{self.token}">', body)
        self.assertIn("&amp;", body)
        self.assertIn("&quot;", body)
        self.assertIn("https://example.net/native", body)
        self.assertNotIn('class="notice"', body)
        self.assertNotIn("重启核心生效", body)
        for token in ("#ECEAE4", "#FAF8F5", "#465463", "#923D4D"):
            self.assertIn(token, body)
        self.assertNotIn("#4f46e5", body)
        self.assertNotIn("#f3f4f6", body)
        self.assertIn(BOXED_BTN_ICON_SVGS["document-save-symbolic"].replace("{COLOR}", "#FFFFFF"), body)
        self.assertIn(BOXED_BTN_ICON_SVGS["folder-download-symbolic"].replace("{COLOR}", "#FFFFFF"), body)

    def test_get_with_valid_cookie_without_query(self):
        status, _, body = self._request(
            "GET",
            "/",
            headers={"Cookie": f"{web_server.WEB_TOKEN_COOKIE}={self.token}"},
        )
        self.assertEqual(status, 200)
        self.assertIn("https://example.org/backup", body)

    def test_get_missing_or_wrong_token_forbidden_no_leak(self):
        for path in ("/", "/?t=wrong-token-value"):
            status, _, body = self._request("GET", path)
            self.assertEqual(status, 403)
            self.assertNotIn("example.com", body)
            self.assertNotIn("example.org", body)
            self.assertNotIn("example.net", body)
            self.assertNotIn(self.token, body)
            self.assertIn("#ECEAE4", body)
            self.assertNotIn("#4f46e5", body)

    def test_get_favicon_and_not_found(self):
        status, _, _ = self._request("GET", "/favicon.ico")
        self.assertEqual(status, 204)
        status, _, _ = self._request("GET", f"/unknown?t={urllib.parse.quote(self.token, safe='')}")
        self.assertEqual(status, 404)

    def test_post_save_enhanced_with_body_token(self):
        form = urllib.parse.urlencode(
            {
                "t": self.token,
                "action": "save_enhanced",
                "u1": "https://example.com/new-main",
                "u2": "https://example.org/new-back",
                "u3": "https://example.net/new-extra",
            }
        ).encode("utf-8")
        status, _, body = self._request(
            "POST",
            "/",
            body=form,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(status, 200)
        self.assertIn('href="/"', body)
        self.assertNotIn("?t=", body)
        self.assertIn("#465463", body)
        self.assertNotIn("#4f46e5", body)
        self.assertIn('data-status="success"', body)
        self.assertIn(BOXED_BTN_ICON_SVGS["edit-undo-symbolic"].replace("{COLOR}", "#FFFFFF"), body)
        with open(self.yaml_path, "r", encoding="utf-8") as f:
            yaml_text = f.read()
        self.assertIn("https://example.com/new-main", yaml_text)
        self.assertIn("https://example.org/new-back", yaml_text)
        self.assertIn("https://example.net/new-extra", yaml_text)
        with open(self.settings_path, "r", encoding="utf-8") as f:
            settings = json.load(f)
        self.assertEqual(
            settings["urls"],
            [
                "https://example.com/new-main",
                "https://example.org/new-back",
                "https://example.net/new-extra",
            ],
        )
        self.assertEqual(settings["NativeUrl"], "https://example.net/native")

    def test_post_cookie_only_rejected_csrf_protection(self):
        with open(self.yaml_path, "r", encoding="utf-8") as f:
            before_yaml = f.read()
        form = urllib.parse.urlencode(
            {"action": "save_enhanced", "u1": "https://evil.example/sub", "u2": "", "u3": ""}
        ).encode("utf-8")
        status, _, _ = self._request(
            "POST",
            "/",
            body=form,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Cookie": f"{web_server.WEB_TOKEN_COOKIE}={self.token}",
            },
        )
        self.assertEqual(status, 403)
        with open(self.yaml_path, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), before_yaml)

    def test_post_missing_or_wrong_token_rejected(self):
        with open(self.yaml_path, "r", encoding="utf-8") as f:
            before_yaml = f.read()
        for tok in ("", "bad-token"):
            payload = {"action": "save_enhanced", "u1": "https://evil.example/sub"}
            if tok:
                payload["t"] = tok
            form = urllib.parse.urlencode(payload).encode("utf-8")
            status, _, _ = self._request(
                "POST",
                "/",
                body=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            self.assertEqual(status, 403)
        with open(self.yaml_path, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), before_yaml)

    def test_post_pull_native_escapes_error_detail(self):
        form = urllib.parse.urlencode(
            {"t": self.token, "action": "pull_native", "native": "https://example.net/bad"}
        ).encode("utf-8")
        with mock.patch.object(
            web_server,
            "download_and_wash_native_config",
            return_value=(False, "<script>err</script>&detail"),
        ):
            status, _, body = self._request(
                "POST",
                "/",
                body=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        self.assertEqual(status, 200)
        self.assertNotIn("<script>err</script>", body)
        self.assertIn("&lt;script&gt;err&lt;/script&gt;&amp;detail", body)

    def test_post_content_length_validation(self):
        resp_missing = self._raw_post("POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        self.assertIn(" 400 ", resp_missing.splitlines()[0])

        resp_invalid = self._raw_post(
            "POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: abc\r\nConnection: close\r\n\r\n"
        )
        self.assertIn(" 400 ", resp_invalid.splitlines()[0])

        resp_neg = self._raw_post(
            "POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: -5\r\nConnection: close\r\n\r\n"
        )
        self.assertIn(" 400 ", resp_neg.splitlines()[0])

        oversized = str(web_server.MAX_POST_BODY_BYTES + 1)
        resp_big = self._raw_post(
            f"POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {oversized}\r\nConnection: close\r\n\r\n"
        )
        self.assertIn(" 413 ", resp_big.splitlines()[0])

    def test_session_ttl_expiration_rejects_get_and_post(self):
        import time as _time
        self.srv._httpd.session_expires_at = _time.monotonic() - 1.0
        status_get, headers_get, _ = self._request(
            "GET",
            f"/?t={urllib.parse.quote(self.token, safe='')}",
        )
        self.assertEqual(status_get, 403)
        self.assertIn("Max-Age=0", headers_get.get("Set-Cookie", ""))

        status_cookie, _, _ = self._request(
            "GET",
            "/",
            headers={"Cookie": f"{web_server.WEB_TOKEN_COOKIE}={self.token}"},
        )
        self.assertEqual(status_cookie, 403)

        form = urllib.parse.urlencode(
            {"t": self.token, "action": "save_enhanced", "u1": "https://example.com/expired"}
        ).encode("utf-8")
        status_post, headers_post, _ = self._request(
            "POST",
            "/",
            body=form,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(status_post, 403)
        self.assertIn("Max-Age=0", headers_post.get("Set-Cookie", ""))

    def test_stop_closes_socket_and_allows_rebind(self):
        port = self.port
        self.assertTrue(self.srv.is_running)
        self.srv.stop()
        self.assertFalse(self.srv.is_running)
        with self.assertRaises(ConnectionRefusedError):
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass
        rebound = web_server.LanConfigWebServer(
            host="127.0.0.1",
            port=port,
            token=web_server.generate_session_token(),
            base_dir=self.tmp,
        )
        try:
            self.assertTrue(rebound.start())
            self.assertEqual(rebound.actual_port, port)
        finally:
            rebound.stop()

    def test_window_gates_web_server_strictly_to_gamemode(self):
        window_path = os.path.join(REPO_ROOT, "dekisugi_app", "ui", "window.py")
        with open(window_path, "r", encoding="utf-8") as f:
            src = f.read()
        tree = ast.parse(src, filename=window_path)

        win_cls = next(
            node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "DekisugiWindow"
        )
        init_fn = next(
            node for node in win_cls.body if isinstance(node, ast.FunctionDef) and node.name == "__init__"
        )
        quit_fn = next(
            node for node in win_cls.body if isinstance(node, ast.FunctionDef) and node.name == "_on_quit_app"
        )
        main_fn = next(
            node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main"
        )

        # Ensure every call to start_web_server inside __init__ is inside `if self.is_game_mode:`
        gated_calls = []
        ungated_calls = []

        def _is_self_game_mode(test):
            return (
                isinstance(test, ast.Attribute)
                and isinstance(test.value, ast.Name)
                and test.value.id == "self"
                and test.attr == "is_game_mode"
            )

        def _walk(node, in_gm_if=False):
            if isinstance(node, ast.If):
                if _is_self_game_mode(node.test):
                    for stmt in node.body:
                        _walk(stmt, True)
                    for stmt in node.orelse:
                        _walk(stmt, in_gm_if)
                    return
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "start_web_server":
                if in_gm_if:
                    gated_calls.append(node.lineno)
                else:
                    ungated_calls.append(node.lineno)
            for child in ast.iter_child_nodes(node):
                _walk(child, in_gm_if)

        _walk(init_fn)
        self.assertEqual(len(gated_calls), 1)
        self.assertEqual(ungated_calls, [])

        # Confirm _web_token is initialized before _build_game_mode_ui is called.
        init_src = ast.get_source_segment(src, init_fn)
        self.assertLess(init_src.index("self._web_token ="), init_src.index("self._build_game_mode_ui()"))
        self.assertIn('self.connect("destroy"', init_src)
        self.assertIn("self._stop_web_server()", init_src)

        quit_src = ast.get_source_segment(src, quit_fn)
        self.assertIn("self._stop_web_server()", quit_src)

        main_src = ast.get_source_segment(src, main_fn)
        self.assertIn("unix_signal_add", main_src)
        self.assertIn("_stop_web_server", main_src)

    def test_gamemode_ui_cleanup_constraints(self):
        gm_path = os.path.join(REPO_ROOT, "dekisugi_app", "ui", "gamemode_mixin.py")
        with open(gm_path, "r", encoding="utf-8") as f:
            gm_src = f.read()
        self.assertIn('qr_url = f"{display_url}/?t={token}" if token else display_url', gm_src)
        self.assertIn("qrcodegen.QrCode.encode_text(qr_url", gm_src)
        self.assertNotIn("Token: {", gm_src)
        self.assertIn("tun_ready = self._is_tun_ready()", gm_src)
        self.assertIn("self.gm_tun_switch.set_sensitive(tun_ready)", gm_src)
        self.assertIn("tun_box.set_sensitive(tun_ready)", gm_src)
        self.assertIn("tun_hint.set_no_show_all(True)", gm_src)
        self.assertIn("tun_hint.set_visible(not tun_ready)", gm_src)
        self.assertIn("需先在桌面模式授权 · Authorize in Desktop Mode first", gm_src)
        self.assertIn("topbar.pack_start(tab_box, False, False, 0)", gm_src)
        self.assertNotIn("right_col.pack_start(btn_exit", gm_src)

        dash_path = os.path.join(REPO_ROOT, "dekisugi_app", "ui", "dashboard_mixin.py")
        with open(dash_path, "r", encoding="utf-8") as f:
            dash_src = f.read()
        dash_tree = ast.parse(dash_src, filename=dash_path)
        dash_cls = next(
            node for node in dash_tree.body if isinstance(node, ast.ClassDef) and node.name == "DashboardMixin"
        )
        set_tun_fn = next(
            node for node in dash_cls.body if isinstance(node, ast.FunctionDef) and node.name == "_set_tun_switches_sensitive"
        )
        on_tun_fn = next(
            node for node in dash_cls.body if isinstance(node, ast.FunctionDef) and node.name == "_on_tun_switch_toggled"
        )
        set_tun_src = ast.get_source_segment(dash_src, set_tun_fn)
        on_tun_src = ast.get_source_segment(dash_src, on_tun_fn)
        self.assertIn("self._is_tun_ready()", set_tun_src)
        self.assertIn("self.gm_tun_switch._hint.set_visible(not cap_ready)", set_tun_src)
        self.assertNotIn("Desktop Authorization Required", on_tun_src)
        self.assertNotIn("CenterMsgBox.show_warning", on_tun_src)

        window_path = os.path.join(REPO_ROOT, "dekisugi_app", "ui", "window.py")
        with open(window_path, "r", encoding="utf-8") as f:
            win_src = f.read()
        tree = ast.parse(win_src, filename=window_path)
        win_cls = next(
            node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "DekisugiWindow"
        )
        init_fn = next(
            node for node in win_cls.body if isinstance(node, ast.FunctionDef) and node.name == "__init__"
        )
        init_src = ast.get_source_segment(win_src, init_fn)
        self.assertIn("self._build_game_mode_header()", init_src)
        self.assertIn("self.nav_rail = None", init_src)
        self.assertIn("self.btn_nav_advanced = None", init_src)
        self.assertIn("self.btn_nav_webui = None", init_src)
        self.assertIn("self.btn_nav_update = None", init_src)
        self.assertIn("self.advanced_view = None", init_src)

    def test_post_save_enhanced_hot_reloads_when_running(self):
        form = urllib.parse.urlencode(
            {
                "t": self.token,
                "action": "save_enhanced",
                "u1": "https://example.com/hot-main",
                "u2": "https://example.org/hot-back",
                "u3": "",
            }
        ).encode("utf-8")
        with (
            mock.patch.object(web_server, "_is_core_process_alive", return_value=True),
            mock.patch.object(web_server, "ensure_legacy_override_migrated") as m_mig,
            mock.patch.object(
                web_server,
                "ensure_runtime_config_for_base",
                return_value=(True, self.yaml_path, ""),
            ) as m_rt,
            mock.patch.object(
                web_server,
                "reload_core_config_file",
                return_value=(True, ""),
            ) as m_rel,
            mock.patch.object(
                web_server,
                "_refresh_providers_for_base",
                return_value=["1.Main", "2.Back"],
            ) as m_ref,
        ):
            status, _, body = self._request(
                "POST",
                "/",
                body=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        self.assertEqual(status, 200)
        self.assertIn("已热重载生效", body)
        self.assertIn("2 个订阅源", body)
        m_mig.assert_called_once_with(self.tmp)
        m_rt.assert_called_once()
        m_rel.assert_called_once()
        m_ref.assert_called_once()
        self.assertEqual(self.callbacks, [("enhanced", "reloaded")])

    def test_post_save_enhanced_skips_reload_in_native_mode(self):
        with open(self.settings_path, "r", encoding="utf-8") as f:
            s = json.load(f)
        s["RunMode"] = "native"
        with open(self.settings_path, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=4)

        form = urllib.parse.urlencode(
            {
                "t": self.token,
                "action": "save_enhanced",
                "u1": "https://example.com/nat-skip",
                "u2": "",
                "u3": "",
            }
        ).encode("utf-8")
        with (
            mock.patch.object(web_server, "_is_core_process_alive", return_value=True),
            mock.patch.object(web_server, "reload_core_config_file") as m_rel,
        ):
            status, _, body = self._request(
                "POST",
                "/",
                body=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        self.assertEqual(status, 200)
        self.assertIn("切回增强模式后生效", body)
        m_rel.assert_not_called()
        self.assertEqual(self.callbacks, [("enhanced", "other_mode")])

    def test_post_save_enhanced_reload_failure_escaped(self):
        form = urllib.parse.urlencode(
            {
                "t": self.token,
                "action": "save_enhanced",
                "u1": "https://example.com/fail",
                "u2": "",
                "u3": "",
            }
        ).encode("utf-8")
        with (
            mock.patch.object(web_server, "_is_core_process_alive", return_value=True),
            mock.patch.object(web_server, "ensure_legacy_override_migrated"),
            mock.patch.object(
                web_server,
                "ensure_runtime_config_for_base",
                return_value=(True, self.yaml_path, ""),
            ),
            mock.patch.object(
                web_server,
                "reload_core_config_file",
                return_value=(False, "<bad>&err"),
            ),
        ):
            status, _, body = self._request(
                "POST",
                "/",
                body=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        self.assertEqual(status, 200)
        self.assertIn('data-status="warning"', body)
        self.assertIn("#B87B3B", body)
        self.assertNotIn("<bad>&err", body)
        self.assertIn("&lt;bad&gt;&amp;err", body)
        self.assertEqual(self.callbacks, [("enhanced", "failed")])

        with mock.patch.object(web_server.SubscriptionConfigHandler, "write_urls", return_value=False):
            status_err, _, body_err = self._request(
                "POST",
                "/",
                body=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        self.assertEqual(status_err, 200)
        self.assertIn('data-status="error"', body_err)
        self.assertIn("#A33D4F", body_err)
        self.assertIn(BOXED_BTN_ICON_SVGS["edit-undo-symbolic"].replace("{COLOR}", "#FFFFFF"), body_err)

    def test_post_pull_native_hot_reloads_when_running_native(self):
        with open(self.settings_path, "r", encoding="utf-8") as f:
            s = json.load(f)
        s["RunMode"] = "native"
        with open(self.settings_path, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=4)

        form = urllib.parse.urlencode(
            {
                "t": self.token,
                "action": "pull_native",
                "native": "https://example.net/new-native",
            }
        ).encode("utf-8")
        orig_path = os.path.join(self.cfg_dir, "original.yaml")
        with (
            mock.patch.object(web_server, "download_and_wash_native_config", return_value=(True, "")),
            mock.patch.object(web_server, "_is_core_process_alive", return_value=True),
            mock.patch.object(web_server, "ensure_legacy_override_migrated") as m_mig,
            mock.patch.object(
                web_server,
                "ensure_runtime_config_for_base",
                return_value=(True, orig_path, ""),
            ) as m_rt,
            mock.patch.object(
                web_server,
                "reload_core_config_file",
                return_value=(True, ""),
            ) as m_rel,
        ):
            status, _, body = self._request(
                "POST",
                "/",
                body=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        self.assertEqual(status, 200)
        self.assertIn("已热重载生效", body)
        m_mig.assert_called_once_with(self.tmp)
        m_rt.assert_called_once()
        m_rel.assert_called_once()
        self.assertEqual(self.callbacks, [("native", "reloaded")])


if __name__ == "__main__":
    unittest.main()
