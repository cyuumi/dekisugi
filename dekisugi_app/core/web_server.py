"""Dekisugi module: core/web_server.py."""

import http.server
import json
import os
import re
import socketserver
import urllib.request
import urllib.parse
import urllib.error

from dekisugi_app.common.constants import BASE_DIR, WEB_PORT, log_app_error
from dekisugi_app.core.lifecycle import download_and_wash_native_config
from dekisugi_app.core.yaml_config import extract_subscription_urls, save_subscription_urls_to_yaml

class SubscriptionConfigHandler(http.server.BaseHTTPRequestHandler):
    def get_config_yaml_path(self):
        base_dir = BASE_DIR
        return os.path.join(base_dir, "config", "config.yaml")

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
                except Exception:
                    pass
            return True
        except Exception as e:
            log_app_error("SubscriptionConfigHandler.write_urls", e)
            return False

    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type', 'text/html; charset=utf-8')
        self.end_headers()
        urls = self.read_urls()
        
        html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
    <title>Dekisugi 订阅配置 / Subscription Settings</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: #f3f4f6;
            margin: 0;
            padding: 24px 16px 40px 16px;
            color: #111827;
            -webkit-tap-highlight-color: transparent;
        }}
        .header {{
            max-width: 500px;
            margin: 0 auto 20px auto;
            text-align: center;
        }}
        .brand-title {{
            font-size: 24px;
            font-weight: 800;
            color: #4f46e5;
            letter-spacing: -0.5px;
            margin: 0;
        }}
        .brand-sub {{
            font-size: 13px;
            color: #6b7280;
            margin-top: 4px;
        }}
        .card {{
            background: #ffffff;
            padding: 22px 20px;
            border-radius: 14px;
            box-shadow: 0 1px 4px rgba(0,0,0,0.06), 0 4px 12px rgba(0,0,0,0.03);
            max-width: 500px;
            margin: 0 auto 20px auto;
            border: 1px solid #e5e7eb;
        }}
        .card-header {{
            margin-top: 0;
            margin-bottom: 16px;
            padding-bottom: 10px;
            border-bottom: 1px solid #f3f4f6;
        }}
        .header-zh {{
            font-size: 17px;
            font-weight: 700;
            color: #1f2937;
            display: block;
        }}
        .header-en {{
            font-size: 11px;
            font-weight: 500;
            color: #9ca3af;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            display: block;
            margin-top: 2px;
        }}
        label {{
            display: block;
            margin-top: 14px;
        }}
        .lbl-zh {{
            font-size: 14px;
            font-weight: 600;
            color: #374151;
            display: block;
        }}
        .lbl-en {{
            font-size: 11px;
            font-weight: 400;
            color: #9ca3af;
            display: block;
            margin-top: 1px;
        }}
        input[type="text"] {{
            width: 100%;
            padding: 12px 14px;
            margin-top: 6px;
            border: 1px solid #d1d5db;
            border-radius: 8px;
            font-size: 14px;
            background-color: #f9fafb;
            color: #111827;
            outline: none;
            transition: all 0.2s ease;
        }}
        input[type="text"]:focus {{
            background-color: #ffffff;
            border-color: #4f46e5;
            box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.15);
        }}
        button {{
            margin-top: 22px;
            width: 100%;
            padding: 12px 16px;
            background: linear-gradient(135deg, #4f46e5 0%, #4338ca 100%);
            color: #ffffff;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            box-shadow: 0 2px 6px rgba(79, 70, 229, 0.28);
            transition: all 0.15s ease;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
        }}
        button:active {{
            transform: scale(0.99);
            background: #3730a3;
        }}
        .btn-zh {{
            font-size: 15px;
            font-weight: 600;
            line-height: 1.2;
        }}
        .btn-en {{
            font-size: 11px;
            font-weight: 400;
            opacity: 0.85;
            margin-top: 2px;
            line-height: 1.2;
        }}
        .notice {{
            max-width: 500px;
            margin: 20px auto 0 auto;
            text-align: center;
            padding: 12px 16px;
            background: #eef2ff;
            border-radius: 10px;
            border: 1px solid #e0e7ff;
        }}
        .notice-zh {{
            font-size: 12px;
            font-weight: 600;
            color: #4338ca;
        }}
        .notice-en {{
            font-size: 11px;
            color: #6366f1;
            margin-top: 3px;
        }}
    </style>
</head>
<body>
    <div class="header">
        <h1 class="brand-title">Dekisugi</h1>
        <div class="brand-sub">节点订阅配置 / Subscription Settings</div>
    </div>

    <div class="card">
        <div class="card-header">
            <span class="header-zh">增强模式订阅地址修改</span>
            <span class="header-en">Enhanced Mode Subscription URLs</span>
        </div>
        <form method="POST">
            <input type="hidden" name="action" value="save_enhanced">
            
            <label>
                <span class="lbl-zh">主要地址 (1.Main)</span>
                <span class="lbl-en">1.Main url</span>
            </label>
            <input type="text" name="u1" value="{html.escape(urls[0], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">
            
            <label>
                <span class="lbl-zh">备用地址 (2.Back)</span>
                <span class="lbl-en">2.Back url</span>
            </label>
            <input type="text" name="u2" value="{html.escape(urls[1], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">
            
            <label>
                <span class="lbl-zh">额外地址 (3.Extra)</span>
                <span class="lbl-en">3.Extra url</span>
            </label>
            <input type="text" name="u3" value="{html.escape(urls[2], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">
            
            <button type="submit">
                <span class="btn-zh">保存地址修改</span>
                <span class="btn-en">Save URLs</span>
            </button>
        </form>
    </div>

    <div class="card">
        <div class="card-header">
            <span class="header-zh">原生模式地址拉取</span>
            <span class="header-en">Original Mode Subscription</span>
        </div>
        <form method="POST">
            <input type="hidden" name="action" value="pull_native">
            
            <label>
                <span class="lbl-zh">订阅地址</span>
                <span class="lbl-en">Subscription URL</span>
            </label>
            <input type="text" name="native" value="{html.escape(urls[3], quote=True)}" placeholder="请输入订阅链接 / Enter subscription URL">
            
            <button type="submit">
                <span class="btn-zh">拉取原生配置</span>
                <span class="btn-en">Pull Original Config</span>
            </button>
        </form>
    </div>

    <div class="notice">
        <div class="notice-zh">💡 提示：保存后请在设备（Steam Deck / PC）上面板中重启核心生效。</div>
        <div class="notice-en">Note: After saving, please restart the core service on your device to apply changes.</div>
    </div>
</body>
</html>'''
        self.wfile.write(html.encode("utf-8"))

    def do_POST(self):
        length = int(self.headers['Content-Length'])
        post_data = self.rfile.read(length).decode('utf-8')
        qs = urllib.parse.parse_qs(post_data)
        
        action = qs.get('action', [''])[0]
        
        u1 = qs.get('u1', [''])[0]
        u2 = qs.get('u2', [''])[0]
        u3 = qs.get('u3', [''])[0]
        native = qs.get('native', [''])[0]
        
        status_icon = "✅"
        if action == "save_enhanced":
            # We must preserve the old native url if they didn't submit it in this form
            old_urls = self.read_urls()
            old_native = old_urls[3] if len(old_urls) >= 4 else ""
            success = self.write_urls([u1, u2, u3, old_native])
            if success:
                msg_zh = "保存成功！请在设备上重启核心生效"
                msg_en = "Saved successfully! Please restart service on the device to apply."
                status_icon = "✅"
            else:
                msg_zh = "保存失败！请检查 config.yaml 文件权限"
                msg_en = "Failed to save! Please check file permissions of config.yaml."
                status_icon = "❌"
        elif action == "pull_native":
            old_urls = self.read_urls()
            old_u1 = old_urls[0] if len(old_urls) >= 1 else ""
            old_u2 = old_urls[1] if len(old_urls) >= 2 else ""
            old_u3 = old_urls[2] if len(old_urls) >= 3 else ""
            
            self.write_urls([old_u1, old_u2, old_u3, native])
            if native:
                success, err_detail = download_and_wash_native_config(native)
                if success:
                    msg_zh = "原生配置拉取并通过 mihomo -t 校验！请在设备上切换或重启生效"
                    msg_en = "Original config fetched and verified! Restart/switch on device to apply."
                    status_icon = "✅"
                else:
                    msg_zh = f"拉取或校验失败：{html.escape(err_detail)}"
                    msg_en = "Fetch or mihomo -t validation failed, please check network or URL."
                    status_icon = "⚠️"
            else:
                msg_zh = "订阅地址不能为空！"
                msg_en = "Subscription URL cannot be empty!"
                status_icon = "⚠️"
        else:
            success = self.write_urls([u1, u2, u3, native])
            if success:
                msg_zh = "保存成功！"
                msg_en = "Saved successfully!"
                status_icon = "✅"
            else:
                msg_zh = "保存失败！"
                msg_en = "Failed to save!"
                status_icon = "❌"
            
        self.send_response(200)
        self.send_header('Content-type', 'text/html; charset=utf-8')
        self.end_headers()
        
        html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
    <title>Dekisugi - 处理结果 / Result</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: #f3f4f6;
            margin: 0;
            padding: 40px 16px;
            color: #111827;
            text-align: center;
        }}
        .card {{
            background: #ffffff;
            padding: 32px 24px;
            border-radius: 14px;
            box-shadow: 0 1px 4px rgba(0,0,0,0.06), 0 4px 12px rgba(0,0,0,0.03);
            max-width: 460px;
            margin: 0 auto;
            border: 1px solid #e5e7eb;
        }}
        .status-icon {{
            font-size: 42px;
            margin-bottom: 16px;
            line-height: 1;
        }}
        .msg-zh {{
            font-size: 17px;
            font-weight: 700;
            color: #1f2937;
            margin-bottom: 6px;
        }}
        .msg-en {{
            font-size: 13px;
            color: #6b7280;
            margin-bottom: 24px;
            line-height: 1.4;
        }}
        .back-btn {{
            display: inline-flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 10px 36px;
            background: linear-gradient(135deg, #4f46e5 0%, #4338ca 100%);
            color: #ffffff;
            text-decoration: none;
            border-radius: 8px;
            box-shadow: 0 2px 6px rgba(79, 70, 229, 0.28);
            transition: all 0.15s ease;
        }}
        .back-btn:active {{
            transform: scale(0.98);
            background: #3730a3;
        }}
        .back-zh {{
            font-size: 15px;
            font-weight: 600;
            line-height: 1.2;
        }}
        .back-en {{
            font-size: 11px;
            font-weight: 400;
            opacity: 0.85;
            margin-top: 2px;
            line-height: 1.2;
        }}
    </style>
</head>
<body>
    <div class="card">
        <div class="status-icon">{status_icon}</div>
        <div class="msg-zh">{msg_zh}</div>
        <div class="msg-en">{msg_en}</div>
        <a href="/" class="back-btn">
            <span class="back-zh">返回配置页面</span>
            <span class="back-en">Back to Settings</span>
        </a>
    </div>
</body>
</html>'''
        self.wfile.write(html.encode("utf-8"))


def start_web_server():
    try:
        class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer): pass
        server = ThreadingHTTPServer(('0.0.0.0', WEB_PORT), SubscriptionConfigHandler)
        server.serve_forever()
    except OSError:
        # Address already in use
        pass
