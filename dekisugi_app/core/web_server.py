"""LAN subscription config HTTP server for GameMode QR setup."""

import html as html_lib
import http.cookies
import http.server
import json
import os
import re
import secrets
import socketserver
import threading
import time
import urllib.parse

from dekisugi_app.common.constants import BASE_DIR, WEB_PORT, log_app_error
from dekisugi_app.common.system_linux import CORE_LIFECYCLE_LOCK
from dekisugi_app.common.theme import BOXED_BTN_ICON_SVGS
from dekisugi_app.core.clash_api import _controller_urlopen
from dekisugi_app.core.lifecycle import _is_core_process_alive, download_and_wash_native_config
from dekisugi_app.core.overrides import (
    ensure_legacy_override_migrated,
    ensure_runtime_config_for_base,
    reload_core_config_file,
)
from dekisugi_app.core.yaml_config import (
    extract_external_controller_from_yaml,
    extract_secret_from_yaml,
    extract_subscription_urls,
    get_effective_readable_config_path,
    load_settings_for_base,
    save_subscription_urls_to_yaml,
)

WEB_TOKEN_COOKIE = "dekisugi_lan_token"
MAX_POST_BODY_BYTES = 65536
DEFAULT_SESSION_TTL_SEC = 1800

_MORANDI_WEB_BASE_CSS = """
* { box-sizing: border-box; }
body {
    font-family: "Noto Sans", "Noto Sans CJK SC", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #ECEAE4;
    margin: 0;
    padding: 24px 16px 40px 16px;
    color: #22272D;
    -webkit-tap-highlight-color: transparent;
}
.card {
    background: #FAF8F5;
    border-radius: 12px;
    box-shadow: 0 2px 8px rgba(32, 28, 48, 0.05);
    border: 1px solid #D8D4C8;
    margin: 0 auto 18px auto;
}
.header {
    max-width: 500px;
    margin: 0 auto 18px auto;
    text-align: center;
}
.brand-lockup {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
}
.brand-title {
    font-size: 23px;
    font-weight: 800;
    color: #22272D;
    letter-spacing: -0.3px;
    margin: 0;
}
.brand-pill {
    width: 44px;
    height: 4px;
    border-radius: 999px;
    background: #923D4D;
    margin: 8px auto 7px auto;
}
.brand-sub {
    font-size: 12.5px;
    color: #636A72;
}
.card-form {
    padding: 20px;
    max-width: 500px;
}
.card-center {
    padding: 32px 24px;
    max-width: 460px;
    margin-top: 16px;
    text-align: center;
}
.card-header {
    margin: 0 0 14px 0;
    padding-bottom: 10px;
    border-bottom: 1px solid #E2DFD8;
}
.header-zh {
    font-size: 16px;
    font-weight: 700;
    color: #22272D;
    display: block;
}
.header-en {
    font-size: 11px;
    font-weight: 500;
    color: #636A72;
    text-transform: uppercase;
    letter-spacing: 0.45px;
    display: block;
    margin-top: 2px;
}
label {
    display: block;
    margin-top: 13px;
}
.lbl-zh {
    font-size: 13.5px;
    font-weight: 600;
    color: #22272D;
    display: block;
}
.lbl-en {
    font-size: 11px;
    font-weight: 400;
    color: #636A72;
    display: block;
    margin-top: 1px;
}
input[type="text"] {
    width: 100%;
    padding: 11px 12px;
    margin-top: 6px;
    border: 1px solid #D4CFBF;
    border-radius: 6px;
    font-size: 14px;
    background-color: #FFFFFF;
    color: #22272D;
    outline: none;
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
input[type="text"]::placeholder {
    color: #8C9198;
}
input[type="text"]:focus {
    border-color: #923D4D;
    box-shadow: 0 0 0 3px rgba(146, 61, 77, 0.14);
}
button[type="submit"],
.back-btn {
    width: 100%;
    padding: 10px 16px;
    background: #465463;
    color: #FFFFFF;
    border: 1px solid #201C30;
    border-radius: 8px;
    box-shadow: 2px 2px 0px #201C30;
    cursor: pointer;
    text-decoration: none;
    transition: background-color 80ms ease, transform 80ms ease, box-shadow 80ms ease;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 9px;
}
button[type="submit"] {
    margin-top: 20px;
}
.back-btn {
    display: inline-flex;
    width: auto;
    padding: 10px 34px;
}
button[type="submit"]:hover,
.back-btn:hover {
    background: #3A4755;
}
button[type="submit"]:active,
.back-btn:active {
    background: #3A4755;
    transform: translate(2px, 2px);
    box-shadow: none;
}
.btn-txt {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    text-align: left;
}
.btn-zh,
.back-zh {
    font-size: 14.5px;
    font-weight: 700;
    line-height: 1.2;
}
.btn-en,
.back-en {
    font-size: 11px;
    font-weight: 400;
    opacity: 0.88;
    margin-top: 1px;
    line-height: 1.2;
}
.status-icon {
    display: flex;
    justify-content: center;
    margin-bottom: 14px;
    line-height: 1;
}
.title-zh {
    font-size: 19px;
    font-weight: 700;
    color: #923D4D;
    margin-bottom: 4px;
}
.title-en {
    font-size: 13px;
    font-weight: 600;
    color: #636A72;
    margin-bottom: 14px;
}
.msg-zh {
    font-size: 16px;
    font-weight: 700;
    color: #22272D;
    margin-bottom: 6px;
    line-height: 1.45;
}
.msg-zh.status-error {
    color: #923D4D;
}
.msg-zh.desc {
    font-size: 14px;
    font-weight: 500;
}
.msg-en {
    font-size: 12.5px;
    color: #636A72;
    line-height: 1.45;
}
.msg-en.with-btn {
    margin-bottom: 22px;
}
"""

_SVG_BRAND_EMBLEM = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 64 64" aria-hidden="true">'
    '<defs><linearGradient id="dkg_bg" x1="0%" y1="0%" x2="100%" y2="100%">'
    '<stop offset="0%" stop-color="#8EF5E8"/><stop offset="55%" stop-color="#1FE0D6"/><stop offset="100%" stop-color="#00B7C7"/>'
    '</linearGradient></defs>'
    '<circle cx="32" cy="32" r="30" fill="url(#dkg_bg)"/>'
    '<path fill="none" stroke="#FFFFFF" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round" '
    'd="M20 26l12-11 12 11M18 36l14-12 14 12M15 47l17-14 17 14M32 45v7"/>'
    '</svg>'
)

_SVG_BTN_SAVE = BOXED_BTN_ICON_SVGS["document-save-symbolic"].replace("{COLOR}", "#FFFFFF")
_SVG_BTN_DOWNLOAD = BOXED_BTN_ICON_SVGS["folder-download-symbolic"].replace("{COLOR}", "#FFFFFF")
_SVG_BTN_BACK = BOXED_BTN_ICON_SVGS["edit-undo-symbolic"].replace("{COLOR}", "#FFFFFF")


def _build_status_badge_svg(kind: str) -> str:
    """Render a 48x48 circular Morandi status badge matching dialogs.py draw_vector_badge."""
    if kind == "warning":
        bg, border, fg = "#FBF2E9", "#ECD8C5", "#B87B3B"
        inner = (
            f'<path fill="none" stroke="{fg}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" '
            'd="M22 11.5L11.5 30h21z"/>'
            f'<path fill="none" stroke="{fg}" stroke-width="2" stroke-linecap="round" d="M22 17.5V23"/>'
            f'<circle cx="22" cy="27.15" r="1.15" fill="{fg}"/>'
        )
    elif kind == "error":
        bg, border, fg = "#F8EBEB", "#E5D0D0", "#A33D4F"
        inner = (
            f'<path fill="none" stroke="{fg}" stroke-width="2.2" stroke-linecap="round" '
            'd="M16 16l12 12M28 16L16 28"/>'
        )
    else:
        bg, border, fg = "#EBF3EE", "#D2E4D8", "#348A5D"
        inner = (
            f'<path fill="none" stroke="{fg}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" '
            'd="M15 22.5l4.5 4.5L29 16.5"/>'
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 44 44" aria-hidden="true">'
        f'<circle cx="22" cy="22" r="20" fill="{bg}" stroke="{border}" stroke-width="1.2"/>'
        f"{inner}</svg>"
    )


def generate_session_token(nbytes=12):
    """Generate a URL-safe random token scoped to one GameMode session."""
    return secrets.token_urlsafe(nbytes)


def _refresh_providers_for_base(urls, base_dir, timeout=15):
    eff_path = get_effective_readable_config_path(base_dir)
    eff_raw = ""
    if os.path.exists(eff_path):
        try:
            with open(eff_path, "r", encoding="utf-8") as f:
                eff_raw = f.read()
        except Exception:
            pass
    ctrl = extract_external_controller_from_yaml(eff_raw) or "127.0.0.1:9090"
    pm = re.search(r"(\d+)$", ctrl)
    port = int(pm.group(1)) if pm else 9090
    secret = extract_secret_from_yaml(eff_raw)
    base_url = f"http://127.0.0.1:{port}"
    names = ["1.Main", "2.Back", "3.Extra"]
    updated = []
    for i in range(min(len(names), len(urls or []))):
        url = (urls[i] or "").strip()
        if not url:
            continue
        name = names[i]
        try:
            with _controller_urlopen(
                f"{base_url}/providers/proxies/{urllib.parse.quote(name)}",
                method="PUT",
                timeout=timeout,
                secret=secret,
                base_dir=base_dir,
            ) as resp:
                if resp.status in (200, 204):
                    updated.append(name)
        except Exception:
            pass
    return updated


def apply_config_hot_reload(config_path, target_mode, base_dir, refresh_urls=None, timeout=15):
    """Reassemble runtime.yaml and hot-reload Mihomo when core is running in target_mode.

    Returns (status, error_msg, updated_providers) where status is one of:
    'reloaded', 'stopped', 'other_mode', 'failed'.
    """
    cur_mode = load_settings_for_base(base_dir).get("RunMode", "enhanced")
    with CORE_LIFECYCLE_LOCK:
        if not _is_core_process_alive():
            return ("stopped", "", [])
        if cur_mode != target_mode:
            return ("other_mode", "", [])
        ensure_legacy_override_migrated(base_dir)
        ok_ov, eff_path, ov_err = ensure_runtime_config_for_base(config_path, base_dir)
        if not ok_ov:
            return ("failed", ov_err, [])
        ok_rel, rel_err = reload_core_config_file(eff_path, base_dir=base_dir, timeout=timeout)
        if not ok_rel:
            return ("failed", rel_err, [])
        if target_mode == "enhanced" and refresh_urls:
            updated = _refresh_providers_for_base(refresh_urls, base_dir, timeout=timeout)
            return ("reloaded", "", updated)
        return ("reloaded", "", [])


class SubscriptionConfigHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Suppress request logs so query tokens are not written to stdout/journal.
        return

    def get_config_yaml_path(self):
        base_dir = getattr(self.server, "base_dir", BASE_DIR)
        return os.path.join(base_dir, "config", "config.yaml")

    def _expected_token(self):
        return str(getattr(self.server, "session_token", "") or "")

    def _remaining_ttl_sec(self):
        exp = getattr(self.server, "session_expires_at", None)
        if exp is None:
            return DEFAULT_SESSION_TTL_SEC
        return int(max(0.0, float(exp) - time.monotonic()))

    def _is_session_expired(self):
        exp = getattr(self.server, "session_expires_at", None)
        return exp is not None and time.monotonic() >= float(exp)

    def _token_matches(self, candidate):
        if self._is_session_expired():
            return False
        expected = self._expected_token()
        cand = str(candidate or "")
        return bool(expected and cand and secrets.compare_digest(cand, expected))

    def _extract_query_token(self):
        parsed = urllib.parse.urlsplit(self.path)
        vals = urllib.parse.parse_qs(parsed.query).get("t")
        return vals[0].strip() if vals else ""

    def _extract_header_token(self):
        return (self.headers.get("X-Dekisugi-Token") or "").strip()

    def _extract_cookie_token(self):
        raw_cookie = self.headers.get("Cookie")
        if not raw_cookie:
            return ""
        try:
            jar = http.cookies.SimpleCookie()
            jar.load(raw_cookie)
            morsel = jar.get(WEB_TOKEN_COOKIE)
            return morsel.value.strip() if morsel else ""
        except Exception:
            return ""

    def _is_get_authorized(self):
        for cand in (
            self._extract_query_token(),
            self._extract_header_token(),
            self._extract_cookie_token(),
        ):
            if self._token_matches(cand):
                return True
        return False

    def _is_post_authorized(self, form_params):
        # Require an explicit token (body/query/header); cookie alone is rejected to prevent CSRF.
        body_vals = form_params.get("t")
        body_token = body_vals[0].strip() if body_vals else ""
        for cand in (
            body_token,
            self._extract_query_token(),
            self._extract_header_token(),
        ):
            if self._token_matches(cand):
                return True
        return False

    def _send_security_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")

    def _send_html(self, status, body_html, extra_headers=None):
        data = body_html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self._send_security_headers()
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _send_status_page(self, status, title_zh, title_en, desc_zh, desc_en, extra_headers=None):
        body_html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
    <title>Dekisugi - {html_lib.escape(title_en)}</title>
    <style>{_MORANDI_WEB_BASE_CSS}</style>
</head>
<body>
    <div class="card card-center">
        <div class="status-icon" data-status="error">{_build_status_badge_svg("error")}</div>
        <div class="title-zh">{html_lib.escape(title_zh)}</div>
        <div class="title-en">{html_lib.escape(title_en)}</div>
        <div class="msg-zh desc">{html_lib.escape(desc_zh)}</div>
        <div class="msg-en">{html_lib.escape(desc_en)}</div>
    </div>
</body>
</html>'''
        self._send_html(status, body_html, extra_headers=extra_headers)

    def _send_forbidden(self):
        extra = []
        if self._is_session_expired():
            extra.append(("Set-Cookie", f"{WEB_TOKEN_COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"))
        self._send_status_page(
            403,
            "访问受限",
            "Access Denied",
            "请扫描游戏模式面板中的二维码打开此页面，或检查会话令牌是否已失效。",
            "Please scan the QR code shown in GameMode to open this page, or verify the session token.",
            extra_headers=extra,
        )

    def read_urls(self):
        urls = ["", "", "", ""]
        cfg_dir = os.path.dirname(self.get_config_yaml_path())
        yaml_file = self.get_config_yaml_path()
        if os.path.exists(yaml_file):
            try:
                with open(yaml_file, "r", encoding="utf-8") as f:
                    content = f.read()
                u3 = extract_subscription_urls(content)
                urls[0], urls[1], urls[2] = u3[0], u3[1], u3[2]
                m_native = re.search(r'# \[NATIVE_URL\]\s*(.*)', content)
                if m_native:
                    urls[3] = m_native.group(1).strip()
            except Exception:
                pass
        if not urls[3]:
            try:
                sp = os.path.join(cfg_dir, "settings.json")
                if os.path.exists(sp):
                    with open(sp, "r", encoding="utf-8") as f:
                        urls[3] = (json.load(f).get("NativeUrl") or "").strip()
            except Exception:
                pass
        return urls

    def write_urls(self, urls):
        yaml_file = self.get_config_yaml_path()
        cfg_dir = os.path.dirname(yaml_file)
        if not os.path.exists(yaml_file):
            return False
        try:
            u3 = [
                (urls[0] if len(urls) > 0 else "").strip(),
                (urls[1] if len(urls) > 1 else "").strip(),
                (urls[2] if len(urls) > 2 else "").strip(),
            ]
            if not save_subscription_urls_to_yaml(cfg_dir, u3):
                return False
            sp = os.path.join(cfg_dir, "settings.json")
            if os.path.exists(sp):
                try:
                    with open(sp, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    data["urls"] = u3
                    if len(urls) > 3 and urls[3] is not None:
                        data["NativeUrl"] = urls[3].strip()
                    with open(sp, "w", encoding="utf-8") as f:
                        json.dump(data, f, indent=4, ensure_ascii=False)
                except Exception as ex:
                    log_app_error("SubscriptionConfigHandler.write_urls.settings", ex)
            return True
        except Exception as e:
            log_app_error("SubscriptionConfigHandler.write_urls", e)
            return False

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/favicon.ico":
            self.send_response(204)
            self._send_security_headers()
            self.end_headers()
            return

        if not self._is_get_authorized():
            self._send_forbidden()
            return

        if parsed.path != "/":
            self._send_status_page(
                404,
                "页面不存在",
                "Not Found",
                "请求的路径不存在。",
                "The requested path does not exist.",
            )
            return

        expected = self._expected_token()
        query_tok = self._extract_query_token()
        ttl = self._remaining_ttl_sec()
        cookie_val = f"{WEB_TOKEN_COOKIE}={expected}; HttpOnly; SameSite=Strict; Path=/; Max-Age={ttl}"
        if self._token_matches(query_tok):
            # Redirect via 303 to scrub ?t= from the browser address bar, history, and Referer.
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self._send_security_headers()
            self.send_header("Set-Cookie", cookie_val)
            self.end_headers()
            return

        token_attr = html_lib.escape(expected, quote=True)
        urls = self.read_urls()

        body_html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
    <title>Dekisugi 订阅配置 / Subscription Settings</title>
    <style>{_MORANDI_WEB_BASE_CSS}</style>
</head>
<body>
    <div class="header">
        <div class="brand-lockup">
            {_SVG_BRAND_EMBLEM}
            <h1 class="brand-title">Dekisugi</h1>
        </div>
        <div class="brand-pill"></div>
        <div class="brand-sub">节点订阅配置 / Subscription Settings</div>
    </div>

    <div class="card card-form">
        <div class="card-header">
            <span class="header-zh">增强模式订阅地址修改</span>
            <span class="header-en">Enhanced Mode Subscription URLs</span>
        </div>
        <form method="POST" action="/">
            <input type="hidden" name="t" value="{token_attr}">
            <input type="hidden" name="action" value="save_enhanced">

            <label>
                <span class="lbl-zh">主要地址 (1.Main)</span>
                <span class="lbl-en">1.Main url</span>
            </label>
            <input type="text" name="u1" value="{html_lib.escape(urls[0], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">

            <label>
                <span class="lbl-zh">备用地址 (2.Back)</span>
                <span class="lbl-en">2.Back url</span>
            </label>
            <input type="text" name="u2" value="{html_lib.escape(urls[1], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">

            <label>
                <span class="lbl-zh">额外地址 (3.Extra)</span>
                <span class="lbl-en">3.Extra url</span>
            </label>
            <input type="text" name="u3" value="{html_lib.escape(urls[2], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">

            <button type="submit">
                {_SVG_BTN_SAVE}
                <span class="btn-txt">
                    <span class="btn-zh">保存地址修改</span>
                    <span class="btn-en">Save URLs</span>
                </span>
            </button>
        </form>
    </div>

    <div class="card card-form">
        <div class="card-header">
            <span class="header-zh">原生模式地址拉取</span>
            <span class="header-en">Original Mode Subscription</span>
        </div>
        <form method="POST" action="/">
            <input type="hidden" name="t" value="{token_attr}">
            <input type="hidden" name="action" value="pull_native">

            <label>
                <span class="lbl-zh">订阅地址</span>
                <span class="lbl-en">Subscription URL</span>
            </label>
            <input type="text" name="native" value="{html_lib.escape(urls[3], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">

            <button type="submit">
                {_SVG_BTN_DOWNLOAD}
                <span class="btn-txt">
                    <span class="btn-zh">拉取原生配置</span>
                    <span class="btn-en">Pull Original Config</span>
                </span>
            </button>
        </form>
    </div>
</body>
</html>'''
        self._send_html(200, body_html, extra_headers=[("Set-Cookie", cookie_val)])

    def do_POST(self):
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self._send_status_page(400, "请求无效", "Bad Request", "缺少 Content-Length 请求头。", "Missing Content-Length header.")
            return
        try:
            length = int(raw_len.strip())
        except ValueError:
            self._send_status_page(400, "请求无效", "Bad Request", "Content-Length 格式无效。", "Invalid Content-Length header.")
            return
        if length < 0:
            self._send_status_page(400, "请求无效", "Bad Request", "Content-Length 不能为负数。", "Content-Length cannot be negative.")
            return
        if length > MAX_POST_BODY_BYTES:
            self._send_status_page(413, "请求体过大", "Payload Too Large", "提交内容超出大小限制。", "Request body exceeds size limit.")
            return

        post_data = self.rfile.read(length).decode("utf-8", errors="replace")
        qs = urllib.parse.parse_qs(post_data)

        if not self._is_post_authorized(qs):
            self._send_forbidden()
            return

        action = qs.get("action", [""])[0]
        u1 = qs.get("u1", [""])[0]
        u2 = qs.get("u2", [""])[0]
        u3 = qs.get("u3", [""])[0]
        native = qs.get("native", [""])[0]

        base_dir = getattr(self.server, "base_dir", BASE_DIR)
        cfg_dir = os.path.join(base_dir, "config")
        cb = getattr(self.server, "on_config_applied", None)

        def _notify(mode, st):
            if callable(cb):
                try:
                    cb(mode, st)
                except Exception as ex:
                    log_app_error("SubscriptionConfigHandler.on_config_applied", ex)

        status_kind = "success"
        if action == "save_enhanced":
            # Preserve the existing native URL when saving enhanced slots.
            old_urls = self.read_urls()
            old_native = old_urls[3] if len(old_urls) >= 4 else ""
            success = self.write_urls([u1, u2, u3, old_native])
            if success:
                st, err_msg, updated = apply_config_hot_reload(
                    self.get_config_yaml_path(),
                    "enhanced",
                    base_dir,
                    refresh_urls=[u1, u2, u3],
                )
                _notify("enhanced", st)
                if st == "reloaded":
                    if updated:
                        msg_zh = f"保存成功并已热重载生效（已刷新 {len(updated)} 个订阅源）"
                        msg_en = f"Saved and hot-reloaded ({len(updated)} source(s) refreshed)."
                    else:
                        msg_zh = "保存成功并已热重载生效！"
                        msg_en = "Saved and hot-reloaded successfully!"
                    status_kind = "success"
                elif st == "stopped":
                    msg_zh = "保存成功！核心当前未运行，启动后自动生效"
                    msg_en = "Saved successfully! Changes apply when the core starts."
                    status_kind = "success"
                elif st == "other_mode":
                    msg_zh = "保存成功！当前处于原生模式，切回增强模式后生效"
                    msg_en = "Saved! Currently in Original mode; applies after switching to Enhanced."
                    status_kind = "success"
                else:
                    msg_zh = f"已保存，但热重载失败：{html_lib.escape(str(err_msg))}"
                    msg_en = "Saved, but hot reload failed. Please restart the core on your device."
                    status_kind = "warning"
            else:
                msg_zh = "保存失败！请检查 config.yaml 文件权限"
                msg_en = "Failed to save! Please check file permissions of config.yaml."
                status_kind = "error"
        elif action == "pull_native":
            old_urls = self.read_urls()
            old_u1 = old_urls[0] if len(old_urls) >= 1 else ""
            old_u2 = old_urls[1] if len(old_urls) >= 2 else ""
            old_u3 = old_urls[2] if len(old_urls) >= 3 else ""

            self.write_urls([old_u1, old_u2, old_u3, native])
            if native:
                success, err_detail = download_and_wash_native_config(native)
                if success:
                    st, err_msg, _ = apply_config_hot_reload(
                        os.path.join(cfg_dir, "original.yaml"),
                        "native",
                        base_dir,
                    )
                    _notify("native", st)
                    if st == "reloaded":
                        msg_zh = "原生配置拉取并通过校验，已热重载生效！"
                        msg_en = "Original config fetched, verified, and hot-reloaded!"
                        status_kind = "success"
                    elif st == "stopped":
                        msg_zh = "原生配置拉取并通过 mihomo -t 校验！启动核心后生效"
                        msg_en = "Original config fetched and verified! Applies when core starts."
                        status_kind = "success"
                    elif st == "other_mode":
                        msg_zh = "原生配置拉取并通过校验！当前为增强模式，切至原生模式后生效"
                        msg_en = "Original config verified! Applies after switching to Original mode."
                        status_kind = "success"
                    else:
                        msg_zh = f"原生配置已拉取并校验，但热重载失败：{html_lib.escape(str(err_msg))}"
                        msg_en = "Fetched and verified, but hot reload failed. Restart core on device."
                        status_kind = "warning"
                else:
                    msg_zh = f"拉取或校验失败：{html_lib.escape(str(err_detail))}"
                    msg_en = "Fetch or mihomo -t validation failed, please check network or URL."
                    status_kind = "warning"
            else:
                msg_zh = "订阅地址不能为空！"
                msg_en = "Subscription URL cannot be empty!"
                status_kind = "warning"
        else:
            success = self.write_urls([u1, u2, u3, native])
            if success:
                st, err_msg, _ = apply_config_hot_reload(
                    self.get_config_yaml_path(),
                    "enhanced",
                    base_dir,
                    refresh_urls=[u1, u2, u3],
                )
                _notify("enhanced", st)
                if st == "reloaded":
                    msg_zh = "保存成功并已热重载生效！"
                    msg_en = "Saved and hot-reloaded successfully!"
                    status_kind = "success"
                elif st == "failed":
                    msg_zh = f"已保存，但热重载失败：{html_lib.escape(str(err_msg))}"
                    msg_en = "Saved, but hot reload failed. Please restart core on device."
                    status_kind = "warning"
                else:
                    msg_zh = "保存成功！"
                    msg_en = "Saved successfully!"
                    status_kind = "success"
            else:
                msg_zh = "保存失败！"
                msg_en = "Failed to save!"
                status_kind = "error"

        msg_zh_cls = "msg-zh status-error" if status_kind == "error" else "msg-zh"
        body_html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
    <title>Dekisugi - 处理结果 / Result</title>
    <style>{_MORANDI_WEB_BASE_CSS}</style>
</head>
<body>
    <div class="card card-center">
        <div class="status-icon" data-status="{status_kind}">{_build_status_badge_svg(status_kind)}</div>
        <div class="{msg_zh_cls}">{msg_zh}</div>
        <div class="msg-en with-btn">{msg_en}</div>
        <a href="/" class="back-btn">
            {_SVG_BTN_BACK}
            <span class="btn-txt">
                <span class="back-zh">返回配置页面</span>
                <span class="back-en">Back to Settings</span>
            </span>
        </a>
    </div>
</body>
</html>'''
        ttl = self._remaining_ttl_sec()
        cookie_val = f"{WEB_TOKEN_COOKIE}={self._expected_token()}; HttpOnly; SameSite=Strict; Path=/; Max-Age={ttl}"
        self._send_html(200, body_html, extra_headers=[("Set-Cookie", cookie_val)])


class _ReusableThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class LanConfigWebServer:
    """Managed HTTP server for LAN QR subscription setup with explicit shutdown."""

    def __init__(
        self,
        host="0.0.0.0",
        port=WEB_PORT,
        token=None,
        base_dir=None,
        on_config_applied=None,
        session_ttl_sec=DEFAULT_SESSION_TTL_SEC,
    ):
        self.host = host
        self.port = port
        self.token = generate_session_token() if token is None else str(token)
        self.base_dir = BASE_DIR if base_dir is None else base_dir
        self.on_config_applied = on_config_applied
        self.session_ttl_sec = session_ttl_sec
        self.actual_port = port
        self._lock = threading.Lock()
        self._httpd = None
        self._thread = None

    @property
    def is_running(self):
        with self._lock:
            return self._httpd is not None and self._thread is not None and self._thread.is_alive()

    def build_url(self, ip):
        token_q = urllib.parse.quote(self.token, safe="")
        return f"http://{ip}:{self.actual_port}/?t={token_q}"

    def start(self):
        with self._lock:
            if self._httpd is not None:
                return True
            try:
                httpd = _ReusableThreadingHTTPServer((self.host, self.port), SubscriptionConfigHandler)
            except OSError as e:
                log_app_error("LanConfigWebServer.start", e)
                return False
            httpd.session_token = self.token
            httpd.session_expires_at = (
                time.monotonic() + float(self.session_ttl_sec)
                if self.session_ttl_sec is not None and float(self.session_ttl_sec) > 0
                else None
            )
            httpd.base_dir = self.base_dir
            httpd.on_config_applied = self.on_config_applied
            self.actual_port = httpd.server_address[1]
            self._httpd = httpd
            thread = threading.Thread(
                target=httpd.serve_forever,
                kwargs={"poll_interval": 0.2},
                name="dekisugi-lan-web",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            return True

    def stop(self):
        with self._lock:
            httpd = self._httpd
            thread = self._thread
            self._httpd = None
            self._thread = None
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:
                pass
            try:
                httpd.server_close()
            except Exception:
                pass
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.5)


def start_web_server(
    token=None,
    host="0.0.0.0",
    port=WEB_PORT,
    base_dir=None,
    on_config_applied=None,
    session_ttl_sec=DEFAULT_SESSION_TTL_SEC,
):
    srv = LanConfigWebServer(
        host=host,
        port=port,
        token=token,
        base_dir=base_dir,
        on_config_applied=on_config_applied,
        session_ttl_sec=session_ttl_sec,
    )
    if srv.start():
        return srv
    return None
