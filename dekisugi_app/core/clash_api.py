"""Dekisugi module: core/clash_api.py."""

from dataclasses import dataclass
import json
import os
import re
import ssl
import threading
import time
import urllib.request
import urllib.parse
import urllib.error

from dekisugi_app.common.constants import BASE_DIR, log_app_error
from dekisugi_app.core.yaml_config import get_configured_controller_port, get_configured_secret


@dataclass(frozen=True)
class ProxyPreloadSnapshot:
    """Immutable snapshot of /proxies and /providers/proxies state for torn-read-free access."""
    proxies: object
    providers: object
    providers_count: int
    providers_fetch_completed: bool
    timestamp: float


class ProxyPreloadCache:
    """Thread-safe container publishing immutable ProxyPreloadSnapshot instances."""

    def __init__(self):
        self._lock = threading.Lock()
        self._snapshot = ProxyPreloadSnapshot({}, {}, 0, False, 0.0)

    def get_snapshot(self):
        with self._lock:
            return self._snapshot

    def set_proxies(self, proxies_dict):
        data = dict(proxies_dict) if isinstance(proxies_dict, dict) else {}
        with self._lock:
            cur = self._snapshot
            self._snapshot = ProxyPreloadSnapshot(
                proxies=data,
                providers=cur.providers,
                providers_count=cur.providers_count,
                providers_fetch_completed=cur.providers_fetch_completed,
                timestamp=time.time(),
            )

    def set_providers(self, providers_dict, providers_count=None, completed=True):
        data = dict(providers_dict) if isinstance(providers_dict, dict) else {}
        cnt = int(providers_count) if providers_count is not None else len(data)
        with self._lock:
            cur = self._snapshot
            self._snapshot = ProxyPreloadSnapshot(
                proxies=cur.proxies,
                providers=data,
                providers_count=max(0, cnt),
                providers_fetch_completed=bool(completed),
                timestamp=time.time(),
            )

    def reset(self):
        with self._lock:
            self._snapshot = ProxyPreloadSnapshot({}, {}, 0, False, 0.0)

def _is_loopback_url(url):
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


def _controller_urlopen(url, method="GET", data=None, timeout=3.0, secret=None, base_dir=BASE_DIR):
    """Send controller HTTP request bypassing system proxy and injecting Bearer secret ONLY for loopback URLs."""
    req = urllib.request.Request(url, method=method)
    eff_secret = secret if secret is not None else (get_configured_secret(base_dir) if _is_loopback_url(url) else "")
    if eff_secret and _is_loopback_url(url):
        req.add_header("Authorization", f"Bearer {eff_secret}")
    body = None
    if data is not None:
        req.add_header("Content-Type", "application/json")
        body = json.dumps(data).encode("utf-8")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return opener.open(req, data=body, timeout=timeout)


def _http_request_with_fallback(url, use_proxy_first=False, proxy_port=7890, headers=None, timeout=12):
    """Fetch bytes using strict default TLS cert verification with local proxy / direct fallback."""
    hdrs = dict(headers or {})
    if "User-Agent" not in hdrs:
        hdrs["User-Agent"] = "FlClash/v1.0.0 clash-verge clash-meta/alpha"
    proxy_url = f"http://127.0.0.1:{proxy_port}"
    strategies = (
        [{"http": proxy_url, "https": proxy_url}, {}]
        if use_proxy_first
        else [{}, {"http": proxy_url, "https": proxy_url}]
    )
    last_ex = None
    ctx = ssl.create_default_context()
    if hasattr(ssl, "TLSVersion"):
        try:
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        except Exception:
            pass
    for proxies in strategies:
        try:
            handler = urllib.request.ProxyHandler(proxies)
            https_handler = urllib.request.HTTPSHandler(context=ctx)
            opener = urllib.request.build_opener(handler, https_handler)
            req = urllib.request.Request(url, headers=hdrs)
            with opener.open(req, timeout=timeout) as resp:
                data = resp.read()
                if data is not None and len(data) > 0:
                    return data
        except Exception as ex:
            last_ex = ex
    if last_ex is not None:
        raise last_ex
    raise RuntimeError("Empty response")


def _query_live_tun_state(ctrl_port, timeout=0.5, base_dir=None):
    try:
        with _controller_urlopen(f"http://127.0.0.1:{ctrl_port}/configs", method="GET", timeout=timeout, base_dir=base_dir) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")
            tun = data.get("tun")
            if isinstance(tun, dict) and "enable" in tun:
                return bool(tun["enable"])
    except Exception:
        pass
    return None


def _ctrl_api_simple(method, path, ctrl_port, data=None, timeout=0.5):
    try:
        with _controller_urlopen(f"http://127.0.0.1:{ctrl_port}{path}", method=method, data=data, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def select_connection_ids_for_group_switch(connections_data, group_name, target_node):
    """Select active connection IDs in group_name that are not yet using target_node."""
    if not isinstance(connections_data, dict) or not group_name:
        return []
    conns = connections_data.get("connections") or []
    result = []
    for conn in conns:
        if not isinstance(conn, dict):
            continue
        cid = str(conn.get("id") or "")
        if not cid:
            continue
        chains = conn.get("chains") or []
        if not chains:
            continue
        has_group = any(str(c) == group_name for c in chains if c is not None)
        has_target = bool(target_node) and any(str(c) == target_node for c in chains if c is not None)
        if has_group and not has_target:
            result.append(cid)
    return result


def are_string_lists_equal(a, b):
    la = list(a) if a is not None else []
    lb = list(b) if b is not None else []
    return la == lb


def extract_live_group_members(proxies_dict, group_name):
    if not isinstance(proxies_dict, dict) or not group_name or group_name not in proxies_dict:
        return None
    grp = proxies_dict.get(group_name)
    if not isinstance(grp, dict):
        return None
    raw_all = grp.get("all")
    if not isinstance(raw_all, list):
        return []
    return [str(x) for x in raw_all if x is not None]


def is_group_node_list_stale(proxies_dict, group_name, rendered_card_names):
    if not isinstance(proxies_dict, dict) or not proxies_dict or not group_name:
        return False
    live = extract_live_group_members(proxies_dict, group_name)
    if live is None:
        return True
    if rendered_card_names is None:
        return len(live) > 0
    return not are_string_lists_equal(rendered_card_names, live)


def is_single_group_node_stale(proxies_dict, group_name, node_name):
    if not isinstance(proxies_dict, dict) or not proxies_dict or not group_name or not node_name:
        return False
    live = extract_live_group_members(proxies_dict, group_name)
    if live is None:
        return True
    return node_name not in live


def extract_provider_node_names(proxies_list):
    if not isinstance(proxies_list, list):
        return []
    return [str(p["name"]) for p in proxies_list if isinstance(p, dict) and p.get("name") is not None]


def _glib_idle_add(callback, *args):
    from gi.repository import GLib
    return GLib.idle_add(callback, *args)


class ClashApiClient:
    def __init__(self, base_dir):
        self.base_dir = base_dir

    def get_api_info(self):
        port = get_configured_controller_port(self.base_dir)
        secret = get_configured_secret(self.base_dir)
        return f"http://127.0.0.1:{port}", secret

    def request_json(self, method, path, data=None, timeout=3):
        base_url, secret = self.get_api_info()
        url = f"{base_url}{path}"
        try:
            with _controller_urlopen(url, method=method, data=data, timeout=timeout, secret=secret, base_dir=self.base_dir) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
                return json.loads(raw) if raw else {}
        except Exception:
            return None

    def close_group_connections(self, group_name, target_node, timeout=1.5, max_count=200, total_budget_sec=3.0):
        """Close active connections still bound to an old node in group_name within count/time budget."""
        if not group_name:
            return 0
        conns_json = self.request_json("GET", "/connections", timeout=timeout)
        ids = select_connection_ids_for_group_switch(conns_json, group_name, target_node)
        if not ids:
            return 0
        base_url, secret = self.get_api_info()
        t0 = time.monotonic()
        closed = 0
        for cid in ids:
            if closed >= max_count or (time.monotonic() - t0) >= total_budget_sec:
                break
            del_url = f"{base_url}/connections/{urllib.parse.quote(cid, safe='')}"
            try:
                with _controller_urlopen(del_url, method="DELETE", timeout=timeout, secret=secret, base_dir=self.base_dir) as resp:
                    if 200 <= resp.status < 300:
                        closed += 1
            except urllib.error.HTTPError as he:
                if he.code == 404:
                    continue
            except Exception:
                pass
        return closed

    def get_proxies_async(self, callback):
        def worker():
            res = self.request_json("GET", "/proxies", timeout=3)
            _glib_idle_add(callback, res)
        threading.Thread(target=worker, daemon=True).start()

    def change_proxy_async(self, group_name, node_name, callback=None, close_stale_check=None):
        def worker():
            esc = urllib.parse.quote(group_name, safe='')
            res = self.request_json("PUT", f"/proxies/{esc}", data={"name": node_name}, timeout=3)
            ok = res is not None
            if ok and (close_stale_check is None or close_stale_check()):
                try:
                    self.close_group_connections(group_name, node_name)
                except Exception:
                    pass
            if callback:
                _glib_idle_add(callback, ok)
        threading.Thread(target=worker, daemon=True).start()

    def test_delay_async(self, node_name, callback, timeout_ms=2500, test_url="http://www.gstatic.com/generate_204"):
        def worker():
            esc = urllib.parse.quote(node_name, safe='')
            q_url = urllib.parse.quote(test_url, safe='')
            res = self.request_json("GET", f"/proxies/{esc}/delay?timeout={timeout_ms}&url={q_url}", timeout=int(timeout_ms/1000)+2)
            delay = res.get("delay") if (res and "delay" in res) else None
            _glib_idle_add(callback, node_name, delay)
        threading.Thread(target=worker, daemon=True).start()

    def test_group_delay_async(self, group_name, callback, timeout_ms=3500, test_url="http://www.gstatic.com/generate_204", include_proxies=False):
        def worker():
            esc = urllib.parse.quote(group_name, safe='')
            q_url = urllib.parse.quote(test_url, safe='')
            http_timeout = max(5.0, (timeout_ms / 1000.0) + 4.5)
            res = self.request_json("GET", f"/group/{esc}/delay?url={q_url}&timeout={timeout_ms}", timeout=http_timeout)
            delays = res if isinstance(res, dict) else {}
            if include_proxies:
                fresh_proxies = self.request_json("GET", "/proxies", timeout=3)
                _glib_idle_add(callback, group_name, delays, fresh_proxies)
            else:
                _glib_idle_add(callback, group_name, delays)
        threading.Thread(target=worker, daemon=True).start()

    def get_configs_async(self, callback):
        def worker():
            res = self.request_json("GET", "/configs", timeout=2)
            _glib_idle_add(callback, res)
        threading.Thread(target=worker, daemon=True).start()

    def patch_mode_async(self, mode, callback=None):
        def worker():
            res = self.request_json("PATCH", "/configs", data={"mode": mode}, timeout=2)
            try:
                settings_file = os.path.join(self.base_dir, "config", "settings.json")
                cur_mode = "native"
                if os.path.exists(settings_file):
                    with open(settings_file, "r", encoding="utf-8") as f:
                        cur_mode = json.load(f).get("RunMode", "native")
                cfg_targets = [
                    os.path.join(self.base_dir, "config", "original.yaml" if cur_mode == "native" else "config.yaml"),
                    os.path.join(self.base_dir, "config", "runtime.yaml"),
                ]
                for cfg_file in cfg_targets:
                    if not os.path.exists(cfg_file):
                        continue
                    with open(cfg_file, "r", encoding="utf-8") as f:
                        raw = f.read()
                    if re.search(r'(?m)^[ \t]*mode\s*:', raw):
                        new_raw = re.sub(r'(?m)^[ \t]*mode\s*:\s*.*$', f"mode: {mode}", raw, count=1)
                    else:
                        nl = "\r\n" if "\r\n" in raw else "\n"
                        new_raw = f"mode: {mode}{nl}" + raw
                    if new_raw != raw:
                        tmp_f = f"{cfg_file}.{os.getpid()}.{threading.get_ident()}.tmp"
                        with open(tmp_f, "w", encoding="utf-8", newline="") as f:
                            f.write(new_raw)
                        os.replace(tmp_f, cfg_file)
            except Exception as ex:
                log_app_error("ClashApiClient.set_mode.persist", ex)
            if callback:
                _glib_idle_add(callback, res is not None)
        threading.Thread(target=worker, daemon=True).start()

    def get_providers_async(self, callback):
        def worker():
            res = self.request_json("GET", "/providers/proxies", timeout=10)
            _glib_idle_add(callback, res)
        threading.Thread(target=worker, daemon=True).start()

    def update_provider_async(self, provider_name, callback=None):
        def worker():
            esc = urllib.parse.quote(provider_name, safe='')
            res = self.request_json("PUT", f"/providers/proxies/{esc}", timeout=15)
            if callback:
                _glib_idle_add(callback, res is not None)
        threading.Thread(target=worker, daemon=True).start()

    def healthcheck_provider_async(self, provider_name, callback=None):
        def worker():
            esc = urllib.parse.quote(provider_name, safe='')
            res = self.request_json("GET", f"/providers/proxies/{esc}/healthcheck", timeout=15)
            if callback:
                _glib_idle_add(callback, res is not None)
        threading.Thread(target=worker, daemon=True).start()

    def get_mihomo_process_info(self):
        fallback_pid = None
        try:
            for pid_str in os.listdir("/proc"):
                if not pid_str.isdigit():
                    continue
                comm_file = f"/proc/{pid_str}/comm"
                if not os.path.exists(comm_file):
                    continue
                try:
                    with open(comm_file, "r", encoding="utf-8", errors="ignore") as f:
                        comm = f.read().strip()
                    if comm != "mihomo" and "mihomo" not in comm:
                        continue
                    if "dekisugi" in comm:
                        continue
                    pid = int(pid_str)
                    status_file = f"/proc/{pid_str}/status"
                    mem_mb = 0
                    state_dead = False
                    if os.path.exists(status_file):
                        with open(status_file, "r", encoding="utf-8", errors="ignore") as sf:
                            for line in sf:
                                if line.startswith("State:"):
                                    parts = line.split()
                                    if len(parts) >= 2 and parts[1][:1] in ("Z", "X"):
                                        state_dead = True
                                        break
                                elif line.startswith("VmRSS:"):
                                    parts = line.split()
                                    if len(parts) >= 2:
                                        mem_mb = round(int(parts[1]) / 1024)
                    if state_dead:
                        continue
                    if mem_mb > 0:
                        return str(pid), f"{mem_mb}MB"
                    if fallback_pid is None:
                        fallback_pid = str(pid)
                except Exception:
                    pass
        except Exception:
            pass
        if fallback_pid is not None:
            return fallback_pid, "--"
        return "--", "--"
