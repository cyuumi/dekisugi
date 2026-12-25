"""Dekisugi module: core/custom_nodes.py (12-protocol URI + residential shorthand + forgiving YAML parser & 3-state Chain-Relay model)."""

import base64
from enum import IntEnum
import json
import re
import urllib.parse

from dekisugi_app.core.yaml_merge import (
    YamlMapNode,
    YamlParseException,
    YamlQuoteStyle,
    YamlScalarNode,
    YamlSeqNode,
    has_effective_override_content,
    parse_fragment,
    parse_top_level_map,
    serialize_node_as_block_yaml,
    strip_bom,
)

CHAIN_RELAY_GROUP_NAME = "Chain-Relay"
DISABLED_META_KEY = "x-dekisugi-disabled"
RELAY_ENTRY_META_KEY = "x-dekisugi-relay-entry"

RESERVED_NAMES = {
    "🌐 direct",
    "⛔️ reject",
    "🌐 dns_hijack",
    "direct",
    "reject",
    "reject-drop",
    "pass",
    "compatible",
    "global",
    "main proxy",
    CHAIN_RELAY_GROUP_NAME.lower(),
}

_SCIENTIFIC_NUM_RE = re.compile(r"^\d+(?:[eE][+-]?\d+)?$")
_FENCE_START_RE = re.compile(r"^\s*```[A-Za-z0-9_-]*\s*$")
_FENCE_END_RE = re.compile(r"^\s*```\s*$")
_KEY_VAL_LINE_RE = re.compile(r"^[A-Za-z0-9_-]+\s*:\s*\S")
_YAML_DETECT_PATTERNS = (
    re.compile(r"(?m)^proxies\s*:"),
    re.compile(r"(?m)^-\s+(?:[A-Za-z0-9_-]+\s*:|\{)"),
    re.compile(r"""(?m)^\{\s*[A-Za-z0-9_"' -]+\s*:"""),
    re.compile(r"(?m)^type\s*:\s*\S"),
)
_TYPE_ALIASES = {
    "shadowsocks": "ss",
    "shadowsocksr": "ssr",
    "hy2": "hysteria2",
    "hy": "hysteria",
    "hy1": "hysteria",
    "wg": "wireguard",
    "socks": "socks5",
}


class CustomNodeRole(IntEnum):
    DIRECT = 0
    RELAY_ENTRY = 1
    RELAY_EXIT = 2


class CustomNodeEntry:
    """In-memory representation of a custom node persisted in config/overrides/nodes.yaml."""

    def __init__(
        self,
        name="",
        node_type="",
        server="",
        port="",
        enabled=True,
        role=CustomNodeRole.DIRECT,
        dialer_proxy="",
        udp_enabled=True,
        raw_yaml="",
    ):
        self.name = name
        self.type = node_type
        self.server = server
        self.port = port
        self.enabled = bool(enabled)
        self.role = CustomNodeRole(role)
        self.dialer_proxy = dialer_proxy
        self.udp_enabled = bool(udp_enabled)
        self.raw_yaml = raw_yaml

    @property
    def use_chain_relay(self):
        return self.role == CustomNodeRole.RELAY_EXIT

    @use_chain_relay.setter
    def use_chain_relay(self, value):
        if value:
            self.role = CustomNodeRole.RELAY_EXIT
        elif self.role == CustomNodeRole.RELAY_EXIT:
            self.role = CustomNodeRole.DIRECT

    @property
    def is_relay_entry(self):
        return self.role == CustomNodeRole.RELAY_ENTRY

    def clone(self):
        return CustomNodeEntry(
            name=self.name,
            node_type=self.type,
            server=self.server,
            port=self.port,
            enabled=self.enabled,
            role=self.role,
            dialer_proxy=self.dialer_proxy,
            udp_enabled=self.udp_enabled,
            raw_yaml=self.raw_yaml,
        )


def _decode_url_safe_base64(text):
    if not text or not text.strip():
        return None
    s = text.strip().replace("-", "+").replace("_", "/")
    mod = len(s) % 4
    if mod == 2:
        s += "=="
    elif mod == 3:
        s += "="
    elif mod == 1:
        return None
    try:
        return base64.b64decode(s).decode("utf-8", errors="strict")
    except Exception:
        return None


def _url_decode(s):
    if not s:
        return ""
    try:
        return urllib.parse.unquote_plus(s)
    except Exception:
        return s


def _parse_query_string(query):
    out = {}
    if not query:
        return out
    q = query[1:] if query.startswith("?") else query
    for pair in q.split("&"):
        if not pair:
            continue
        eq = pair.find("=")
        if eq < 0:
            k_only = _url_decode(pair).strip().lower()
            if k_only:
                out[k_only] = ""
        else:
            k = _url_decode(pair[:eq]).strip().lower()
            v = _url_decode(pair[eq + 1 :])
            if k:
                out[k] = v
    return out


def _get_query(q, key, fallback=""):
    if q and key.lower() in q and q[key.lower()] is not None:
        return q[key.lower()]
    return fallback


def _parse_bool_flag(raw, fallback):
    if not raw or not str(raw).strip():
        return fallback
    s = str(raw).strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off"):
        return False
    return fallback


def _try_parse_port(raw):
    if not raw or not str(raw).strip():
        return False, 0
    s = str(raw).strip()
    if not s.isdigit():
        return False, 0
    port = int(s)
    if 1 <= port <= 65535:
        return True, port
    return False, 0


def _try_split_host_port(host_port):
    if not host_port or not host_port.strip():
        return False, "", 0
    s = host_port.strip()
    if s.startswith("["):
        close = s.find("]")
        if close <= 1 or close + 2 >= len(s) or s[close + 1] != ":":
            return False, "", 0
        ok, port = _try_parse_port(s[close + 2 :])
        return ok, s[1:close], port
    colon = s.rfind(":")
    if colon <= 0 or colon + 1 >= len(s):
        return False, "", 0
    ok, port = _try_parse_port(s[colon + 1 :])
    return ok, s[:colon], port


def _get_scalar_string(m, key):
    if m is None:
        return ""
    sc = m.get_value(key)
    if not isinstance(sc, YamlScalarNode) or sc.is_explicit_null:
        return ""
    return sc.value or ""


def _set_scalar(m, key, value, force_double_quote=False):
    if m is None:
        return
    m.set_entry(
        key,
        YamlScalarNode("" if value is None else str(value), YamlQuoteStyle.DOUBLE if force_double_quote else YamlQuoteStyle.NONE, False),
    )


def _set_bool(m, key, value):
    m.set_entry(key, YamlScalarNode("true" if value else "false", YamlQuoteStyle.NONE, False))


def _set_int(m, key, value):
    m.set_entry(key, YamlScalarNode(str(int(value)), YamlQuoteStyle.NONE, False))


def _set_string_list(m, key, items):
    seq = YamlSeqNode()
    if items:
        for item in items:
            if item and item.strip():
                seq.items.append(YamlScalarNode(item.strip(), YamlQuoteStyle.NONE, False))
    if seq.items:
        m.set_entry(key, seq)


def _ensure_safe_string_scalars(m):
    if m is None:
        return
    ro = m.get_value("reality-opts")
    if not isinstance(ro, YamlMapNode):
        return
    sid = ro.get_value("short-id")
    if not isinstance(sid, YamlScalarNode) or sid.is_explicit_null or not sid.value:
        return
    if sid.quote_style == YamlQuoteStyle.NONE and _SCIENTIFIC_NUM_RE.match(sid.value):
        _set_scalar(ro, "short-id", sid.value, force_double_quote=True)


def _build_entry_from_map(m):
    _ensure_safe_string_scalars(m)
    is_enabled = not _parse_bool_flag(_get_scalar_string(m, DISABLED_META_KEY), False)
    marked_relay_entry = _parse_bool_flag(_get_scalar_string(m, RELAY_ENTRY_META_KEY), False)
    m.remove_key(DISABLED_META_KEY)
    m.remove_key(RELAY_ENTRY_META_KEY)

    raw_block = serialize_node_as_block_yaml(m, "\n").rstrip("\r\n")
    dialer = _get_scalar_string(m, "dialer-proxy").strip()
    udp_str = _get_scalar_string(m, "udp")
    udp_val = True if not udp_str else _parse_bool_flag(udp_str, True)

    if dialer.lower() == CHAIN_RELAY_GROUP_NAME.lower():
        role = CustomNodeRole.RELAY_EXIT
    elif dialer:
        role = CustomNodeRole.DIRECT
    elif marked_relay_entry:
        role = CustomNodeRole.RELAY_ENTRY
    else:
        role = CustomNodeRole.DIRECT

    return CustomNodeEntry(
        name=_get_scalar_string(m, "name").strip(),
        node_type=_get_scalar_string(m, "type").strip().lower(),
        server=_get_scalar_string(m, "server").strip(),
        port=_get_scalar_string(m, "port").strip(),
        enabled=is_enabled,
        role=role,
        dialer_proxy=dialer,
        udp_enabled=udp_val,
        raw_yaml=raw_block,
    )


def sync_flags_to_raw_yaml(entry):
    if entry is None:
        return
    preserved_enabled = entry.enabled
    preserved_role = entry.role
    m = parse_top_level_map(entry.raw_yaml or "")
    _ensure_safe_string_scalars(m)
    _set_bool(m, "udp", entry.udp_enabled)

    existing_dialer = _get_scalar_string(m, "dialer-proxy").strip()
    if preserved_role == CustomNodeRole.RELAY_EXIT:
        _set_scalar(m, "dialer-proxy", CHAIN_RELAY_GROUP_NAME, False)
    elif preserved_role == CustomNodeRole.RELAY_ENTRY:
        m.remove_key("dialer-proxy")
    elif existing_dialer.lower() == CHAIN_RELAY_GROUP_NAME.lower():
        m.remove_key("dialer-proxy")

    refreshed = _build_entry_from_map(m)
    entry.name = refreshed.name
    entry.type = refreshed.type
    entry.server = refreshed.server
    entry.port = refreshed.port
    entry.enabled = preserved_enabled
    entry.role = preserved_role
    entry.dialer_proxy = refreshed.dialer_proxy
    entry.udp_enabled = refreshed.udp_enabled
    entry.raw_yaml = refreshed.raw_yaml


def parse_nodes_yaml_file(nodes_yaml):
    result = []
    if not has_effective_override_content(nodes_yaml):
        return result
    try:
        root = parse_top_level_map(nodes_yaml)
        seq = root.get_value("proxies")
        if not isinstance(seq, YamlSeqNode):
            return result
        for m in seq.items:
            if not isinstance(m, YamlMapNode):
                continue
            entry = _build_entry_from_map(m)
            if entry.name and entry.type:
                result.append(entry)
    except Exception:
        pass
    return result


def serialize_nodes_yaml_file(entries):
    if not entries:
        return ""
    seq = YamlSeqNode()
    for entry in entries:
        if entry is None or not (entry.raw_yaml or "").strip():
            continue
        try:
            m = parse_top_level_map(entry.raw_yaml)
            if not _get_scalar_string(m, "name").strip() or not _get_scalar_string(m, "type").strip():
                continue
            _ensure_safe_string_scalars(m)
            m.remove_key(DISABLED_META_KEY)
            m.remove_key(RELAY_ENTRY_META_KEY)
            if not entry.enabled:
                _set_bool(m, DISABLED_META_KEY, True)
            if entry.role == CustomNodeRole.RELAY_EXIT:
                _set_scalar(m, "dialer-proxy", CHAIN_RELAY_GROUP_NAME, False)
            elif entry.role == CustomNodeRole.RELAY_ENTRY:
                m.remove_key("dialer-proxy")
                _set_bool(m, RELAY_ENTRY_META_KEY, True)
            seq.items.append(m)
        except Exception:
            pass
    if not seq.items:
        return ""
    root = YamlMapNode()
    root.set_entry("proxies", seq)
    return serialize_node_as_block_yaml(root, "\n")


def _count_leading_spaces(s):
    n = 0
    length = len(s)
    while n < length and s[n] == " ":
        n += 1
    return n


def _trim_outer_blank_lines(lines):
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()


def _preprocess_yaml_or_import_text(raw):
    normalized = strip_bom(raw or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    _trim_outer_blank_lines(lines)
    if not lines:
        return ""

    if len(lines) >= 2 and _FENCE_START_RE.match(lines[0]) and _FENCE_END_RE.match(lines[-1]):
        lines.pop()
        lines.pop(0)
        _trim_outer_blank_lines(lines)
        if not lines:
            return ""

    for i, ln in enumerate(lines):
        if not ln.strip():
            lines[i] = ""
            continue
        pos = 0
        lead_tabs = 0
        while pos < len(ln) and ln[pos] in (" ", "\t"):
            if ln[pos] == "\t":
                lead_tabs += 1
            pos += 1
        if lead_tabs > 0:
            lines[i] = ln[:pos].replace("\t", "  ") + ln[pos:]

    non_empty_indents = [_count_leading_spaces(ln) for ln in lines if ln]
    if non_empty_indents:
        min_indent = min(non_empty_indents)
        if min_indent > 0:
            lines = [ln[min_indent:] if len(ln) >= min_indent else ln for ln in lines]

    # Fix drag-selected multi-node / single-node snippets where line 1 lost leading spaces
    if len(lines) >= 2 and lines[0] and _count_leading_spaces(lines[0]) == 0:
        if lines[0].startswith("- "):
            first_next = next((i for i in range(1, len(lines)) if lines[i]), -1)
            if first_next > 0:
                i1 = _count_leading_spaces(lines[first_next])
                t1 = lines[first_next][i1:]
                if i1 >= 4 and not t1.startswith("- "):
                    shift = i1 - 2
                    rest_min = 10**9
                    has_sibling_dash = False
                    dash_align_ok = True
                    for i in range(1, len(lines)):
                        if not lines[i]:
                            continue
                        ind = _count_leading_spaces(lines[i])
                        if ind < rest_min:
                            rest_min = ind
                        tr = lines[i][ind:]
                        if tr.startswith("- "):
                            has_sibling_dash = True
                            if ind != shift:
                                dash_align_ok = False
                    if rest_min >= 2 and rest_min >= shift and dash_align_ok and (has_sibling_dash or rest_min == i1):
                        lines = [lines[0]] + [ln[shift:] if len(ln) >= shift else ln for ln in lines[1:]]
        elif _KEY_VAL_LINE_RE.match(lines[0]):
            sub_indents = [_count_leading_spaces(ln) for ln in lines[1:] if ln]
            if sub_indents:
                sub_min = min(sub_indents)
                if sub_min >= 2:
                    lines = [lines[0]] + [ln[sub_min:] if len(ln) >= sub_min else ln for ln in lines[1:]]

    return "\n".join(lines)


def _normalize_node_type_alias(m):
    if m is None:
        return
    raw_type = _get_scalar_string(m, "type").strip()
    if not raw_type:
        return
    lower = raw_type.lower()
    canonical = _TYPE_ALIASES.get(lower, lower)
    if raw_type != canonical:
        _set_scalar(m, "type", canonical, False)


def validate_single_node_yaml(raw_yaml):
    """Return (ok, CustomNodeEntry | None, error_str)."""
    clean_yaml = _preprocess_yaml_or_import_text(raw_yaml)
    if not has_effective_override_content(clean_yaml):
        return False, None, "节点 YAML 不能为空。\nNode YAML cannot be empty."
    try:
        parsed = parse_fragment(clean_yaml)
        node_map = None
        if isinstance(parsed, YamlMapNode):
            nested_proxies = parsed.get_value("proxies")
            if isinstance(nested_proxies, YamlSeqNode) and len(parsed.entries) == 1:
                if len(nested_proxies.items) != 1:
                    return False, None, "单节点编辑器仅允许包含 1 个节点。\nSingle node editor expects exactly 1 node."
                node_map = nested_proxies.items[0] if isinstance(nested_proxies.items[0], YamlMapNode) else None
            else:
                node_map = parsed
        elif isinstance(parsed, YamlSeqNode):
            if len(parsed.items) != 1:
                return False, None, "单节点编辑器仅允许包含 1 个节点。\nSingle node editor expects exactly 1 node."
            node_map = parsed.items[0] if isinstance(parsed.items[0], YamlMapNode) else None

        if not isinstance(node_map, YamlMapNode):
            return False, None, "节点格式必须为 YAML 对象（mapping）。\nNode must be a YAML mapping."

        _normalize_node_type_alias(node_map)
        name = _get_scalar_string(node_map, "name").strip()
        node_type = _get_scalar_string(node_map, "type").strip()
        if not name:
            return False, None, "节点缺少必填字段：name\nNode is missing required field: name"
        if not node_type:
            return False, None, "节点缺少必填字段：type\nNode is missing required field: type"
        if name.lower() in RESERVED_NAMES:
            return False, None, f"节点名称 '{name}' 为系统保留名称，请更换其他名称。\nNode name '{name}' is reserved."

        return True, _build_entry_from_map(node_map), ""
    except YamlParseException as yex:
        return False, None, f"YAML 语法错误：\nYAML syntax error:\n{yex}"
    except Exception as ex:
        return False, None, str(ex)


def _make_unique_name(desired, used_names_lower):
    base_name = desired.strip() if desired and desired.strip() else "Custom-Node"
    if base_name.lower() in RESERVED_NAMES:
        base_name = base_name + "-Custom"
    candidate = base_name
    idx = 2
    while candidate.lower() in used_names_lower:
        candidate = f"{base_name}-{idx}"
        idx += 1
    used_names_lower.add(candidate.lower())
    return candidate


def _apply_defaults_to_parsed_node(m, default_role, used_names_lower, fallback_name):
    raw_name = _get_scalar_string(m, "name").strip()
    unique_name = _make_unique_name(raw_name if raw_name else fallback_name, used_names_lower)
    _set_scalar(m, "name", unique_name, False)
    if m.get_value("udp") is None:
        _set_bool(m, "udp", True)
    if m.get_value("dialer-proxy") is None and m.get_value(RELAY_ENTRY_META_KEY) is None:
        if default_role == CustomNodeRole.RELAY_EXIT:
            _set_scalar(m, "dialer-proxy", CHAIN_RELAY_GROUP_NAME, False)
        elif default_role == CustomNodeRole.RELAY_ENTRY:
            _set_bool(m, RELAY_ENTRY_META_KEY, True)


def parse_import_text(text, default_role=CustomNodeRole.DIRECT, existing_names=None):
    """Parse URI lines, residential proxies, or YAML fragments. Returns (ok, list[CustomNodeEntry], error_str)."""
    if isinstance(default_role, bool):
        role = CustomNodeRole.RELAY_EXIT if default_role else CustomNodeRole.DIRECT
    else:
        role = CustomNodeRole(default_role)

    clean = _preprocess_yaml_or_import_text(text)
    if not clean or not clean.strip():
        return False, [], "请先粘贴节点链接或 Clash YAML 配置。\nPlease paste node links or Clash YAML first."

    used_names = {n.strip().lower() for n in (existing_names or ()) if n and n.strip()}
    looks_like_yaml = any(pat.search(clean) for pat in _YAML_DETECT_PATTERNS)

    if looks_like_yaml:
        try:
            parsed = parse_fragment(clean)
            maps = []
            if isinstance(parsed, YamlSeqNode):
                maps = [it for it in parsed.items if isinstance(it, YamlMapNode)]
            elif isinstance(parsed, YamlMapNode):
                px = parsed.get_value("proxies")
                if isinstance(px, YamlSeqNode):
                    maps = [it for it in px.items if isinstance(it, YamlMapNode)]
                else:
                    maps = [parsed]
            if not maps:
                return False, [], "未在 YAML 中识别到有效节点。\nNo valid nodes found in YAML."

            added = []
            for idx, m in enumerate(maps, 1):
                _normalize_node_type_alias(m)
                node_type = _get_scalar_string(m, "type").strip()
                if not node_type:
                    return False, [], f"第 {idx} 个节点缺少必填字段 type。\nNode #{idx} is missing required field: type."
                srv = _get_scalar_string(m, "server").strip()
                prt = _get_scalar_string(m, "port").strip()
                fb_name = f"{node_type.upper()}-{srv}" + (f":{prt}" if prt else "") if srv else f"{node_type.upper()}-Node"
                _apply_defaults_to_parsed_node(m, role, used_names, fb_name)
                added.append(_build_entry_from_map(m))
            return True, added, ""
        except YamlParseException as yex:
            return False, [], f"YAML 解析失败：\nYAML parse failed:\n{yex}"

    added = []
    errors = []
    for line_no, raw_ln in enumerate(clean.split("\n"), 1):
        line = raw_ln.strip()
        if not line or line.startswith("#"):
            continue
        ok, node_map, fb_name, line_err = _try_parse_single_uri_line(line)
        if ok:
            _apply_defaults_to_parsed_node(node_map, role, used_names, fb_name)
            added.append(_build_entry_from_map(node_map))
        else:
            errors.append(f"第 {line_no} 行：{line_err}")

    if errors:
        return False, [], "\n".join(errors)
    if not added:
        return False, [], "未识别到有效的节点链接。\nNo valid node links recognized."
    return True, added, ""


def _split_uri_body(line):
    scheme_end = line.find("://")
    rest = line[scheme_end + 3 :] if scheme_end >= 0 else line
    fragment = ""
    hash_idx = rest.find("#")
    if hash_idx >= 0:
        fragment = _url_decode(rest[hash_idx + 1 :]).strip()
        rest = rest[:hash_idx]
    query = {}
    q_idx = rest.find("?")
    if q_idx >= 0:
        query = _parse_query_string(rest[q_idx + 1 :])
        rest = rest[:q_idx]
    slash_idx = rest.find("/")
    if slash_idx >= 0:
        rest = rest[:slash_idx]
    at_idx = rest.rfind("@")
    if at_idx >= 0:
        return rest[:at_idx], rest[at_idx + 1 :], query, fragment
    return "", rest, query, fragment


def _apply_tls_and_alpn(m, q, sni_fallback=""):
    sni = _get_query(q, "sni", _get_query(q, "peer", _get_query(q, "servername", sni_fallback)))
    if sni:
        _set_scalar(m, "servername", sni)
    fp = _get_query(q, "fp", _get_query(q, "client-fingerprint"))
    if fp:
        _set_scalar(m, "client-fingerprint", fp)
    alpn = _get_query(q, "alpn")
    if alpn:
        _set_string_list(m, "alpn", alpn.split(","))
    insec = _get_query(q, "allowInsecure", _get_query(q, "insecure", _get_query(q, "allow_insecure")))
    if _parse_bool_flag(insec, False):
        _set_bool(m, "skip-cert-verify", True)


def _apply_transport_opts(m, q, net_type):
    nt = (net_type or "").strip().lower()
    if nt == "ws":
        _set_scalar(m, "network", "ws")
        ws = YamlMapNode()
        path = _get_query(q, "path")
        host = _get_query(q, "host")
        if path:
            _set_scalar(ws, "path", path)
        if host:
            hdrs = YamlMapNode()
            _set_scalar(hdrs, "Host", host)
            ws.set_entry("headers", hdrs)
        if ws.entries:
            m.set_entry("ws-opts", ws)
    elif nt == "grpc":
        _set_scalar(m, "network", "grpc")
        svc = _get_query(q, "serviceName", _get_query(q, "grpc-service-name", _get_query(q, "path")))
        if svc:
            grpc = YamlMapNode()
            _set_scalar(grpc, "grpc-service-name", svc)
            m.set_entry("grpc-opts", grpc)
    elif nt == "httpupgrade":
        _set_scalar(m, "network", "ws")
        ws = YamlMapNode()
        path = _get_query(q, "path")
        host = _get_query(q, "host")
        if path:
            _set_scalar(ws, "path", path)
        if host:
            hdrs = YamlMapNode()
            _set_scalar(hdrs, "Host", host)
            ws.set_entry("headers", hdrs)
        _set_bool(ws, "v2ray-http-upgrade", True)
        m.set_entry("ws-opts", ws)
    elif nt in ("h2", "http"):
        _set_scalar(m, "network", nt)
    else:
        _set_scalar(m, "network", "tcp")


def _try_parse_ss(line):
    user_info, host_port, q, fragment = _split_uri_body(line)
    if user_info:
        decoded_user = _url_decode(user_info)
        colon = decoded_user.find(":")
        if colon < 0:
            b64 = _decode_url_safe_base64(decoded_user)
            if b64:
                colon = b64.find(":")
                decoded_user = b64
        if colon <= 0:
            return False, None, "SS-Node", "SS 链接缺少有效的加密方式和密码 / Invalid SS credentials"
        method = decoded_user[:colon].strip()
        password = decoded_user[colon + 1 :]
        ok_hp, server, port = _try_split_host_port(host_port)
        if not ok_hp:
            return False, None, "SS-Node", "SS 链接地址或端口无效 / Invalid SS host:port"
    else:
        decoded = _decode_url_safe_base64(host_port)
        if not decoded:
            return False, None, "SS-Node", "无法解码 SS Base64 链接 / Invalid Base64 SS URI"
        at_idx = decoded.rfind("@")
        if at_idx <= 0:
            return False, None, "SS-Node", "SS 链接缺少 '@' 分隔符 / Malformed SS URI"
        cred = decoded[:at_idx]
        hp = decoded[at_idx + 1 :]
        colon = cred.find(":")
        if colon <= 0:
            return False, None, "SS-Node", "SS 链接加密字段无效 / Invalid SS method:password"
        method = cred[:colon].strip()
        password = cred[colon + 1 :]
        ok_hp, server, port = _try_split_host_port(hp)
        if not ok_hp:
            return False, None, "SS-Node", "SS 链接地址或端口无效 / Invalid SS host:port"

    fb_name = f"SS-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", fragment or fb_name)
    _set_scalar(m, "type", "ss")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    _set_scalar(m, "cipher", method)
    _set_scalar(m, "password", password, True)
    _set_bool(m, "udp", True)

    plugin_raw = _get_query(q, "plugin")
    if plugin_raw:
        parts = plugin_raw.split(";")
        if parts and parts[0]:
            p_name = parts[0].strip()
            if p_name.lower() in ("obfs-local", "simple-obfs"):
                p_name = "obfs"
            _set_scalar(m, "plugin", p_name)
            opts = YamlMapNode()
            for kv in parts[1:]:
                eq = kv.find("=")
                if eq > 0:
                    ok = kv[:eq].strip()
                    ov = kv[eq + 1 :].strip()
                    if ok == "obfs":
                        ok = "mode"
                    elif ok == "obfs-host":
                        ok = "host"
                    _set_scalar(opts, ok, ov)
            if opts.entries:
                m.set_entry("plugin-opts", opts)
    return True, m, fb_name, ""


def _try_parse_ssr(line):
    decoded = _decode_url_safe_base64(line[6:])
    if not decoded:
        return False, None, "SSR-Node", "无法解码 SSR 链接 / Invalid Base64 SSR URI"
    main_part = decoded
    q = {}
    q_idx = decoded.find("/?")
    if q_idx >= 0:
        main_part = decoded[:q_idx]
        q = _parse_query_string(decoded[q_idx + 2 :])
    segs = main_part.split(":")
    if len(segs) < 6:
        return False, None, "SSR-Node", "SSR 链接字段不完整 / Incomplete SSR URI"
    server = segs[0].strip()
    ok_p, port = _try_parse_port(segs[1])
    if not ok_p:
        return False, None, "SSR-Node", "SSR 端口无效 / Invalid SSR port"
    protocol = segs[2].strip()
    cipher = segs[3].strip()
    obfs = segs[4].strip()
    password = _decode_url_safe_base64(segs[5]) or segs[5]
    remarks = _decode_url_safe_base64(_get_query(q, "remarks")) or ""
    obfs_param = _decode_url_safe_base64(_get_query(q, "obfsparam")) or ""
    proto_param = _decode_url_safe_base64(_get_query(q, "protoparam")) or ""

    fb_name = f"SSR-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", remarks.strip() or fb_name)
    _set_scalar(m, "type", "ssr")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    _set_scalar(m, "cipher", cipher)
    _set_scalar(m, "password", password, True)
    _set_scalar(m, "protocol", protocol)
    _set_scalar(m, "obfs", obfs)
    if obfs_param:
        _set_scalar(m, "obfs-param", obfs_param)
    if proto_param:
        _set_scalar(m, "protocol-param", proto_param)
    _set_bool(m, "udp", True)
    return True, m, fb_name, ""


def _dict_str(d, key):
    if not isinstance(d, dict) or key not in d or d[key] is None:
        return ""
    return str(d[key]).strip()


def _try_parse_vmess(line):
    json_text = _decode_url_safe_base64(line[8:])
    if not json_text:
        return False, None, "VMess-Node", "无法解码 VMess Base64 JSON / Invalid VMess URI"
    try:
        d = json.loads(json_text)
    except Exception:
        return False, None, "VMess-Node", "VMess JSON 格式无效 / Invalid VMess JSON"
    if not isinstance(d, dict):
        return False, None, "VMess-Node", "VMess 内容为空 / Empty VMess payload"

    server = _dict_str(d, "add")
    ok_p, port = _try_parse_port(_dict_str(d, "port"))
    if not server or not ok_p:
        return False, None, "VMess-Node", "VMess 地址或端口无效 / Invalid VMess server/port"
    uuid = _dict_str(d, "id")
    if not uuid:
        return False, None, "VMess-Node", "VMess 缺少 UUID / Missing VMess id"
    try:
        alter_id = int(_dict_str(d, "aid") or "0")
    except ValueError:
        alter_id = 0
    cipher = _dict_str(d, "scy") or "auto"
    ps = _dict_str(d, "ps")
    net = _dict_str(d, "net")
    tls = _dict_str(d, "tls")
    sni = _dict_str(d, "sni")
    host = _dict_str(d, "host")
    path = _dict_str(d, "path")
    fp = _dict_str(d, "fp")
    alpn = _dict_str(d, "alpn")

    fb_name = f"VMess-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", ps or fb_name)
    _set_scalar(m, "type", "vmess")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    _set_scalar(m, "uuid", uuid)
    _set_int(m, "alterId", alter_id)
    _set_scalar(m, "cipher", cipher)
    _set_bool(m, "udp", True)

    if tls.lower() == "tls":
        _set_bool(m, "tls", True)
        if sni:
            _set_scalar(m, "servername", sni)
        elif host:
            _set_scalar(m, "servername", host)
        if fp:
            _set_scalar(m, "client-fingerprint", fp)
        if alpn:
            _set_string_list(m, "alpn", alpn.split(","))

    q_sim = {}
    if host:
        q_sim["host"] = host
    if path:
        q_sim["path"] = path
    if net.lower() == "grpc":
        q_sim["servicename"] = path
    _apply_transport_opts(m, q_sim, net)
    return True, m, fb_name, ""


def _try_parse_vless(line):
    user_info, host_port, q, fragment = _split_uri_body(line)
    ok_hp, server, port = _try_split_host_port(host_port)
    if not user_info or not ok_hp:
        return False, None, "VLESS-Node", "VLESS 链接格式无效 / Invalid VLESS URI"
    uuid = _url_decode(user_info).strip()
    security = _get_query(q, "security", "none").lower()
    flow = _get_query(q, "flow")
    net_type = _get_query(q, "type", "tcp")

    fb_name = f"VLESS-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", fragment or fb_name)
    _set_scalar(m, "type", "vless")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    _set_scalar(m, "uuid", uuid)
    _set_bool(m, "udp", True)
    _apply_transport_opts(m, q, net_type)

    if security == "reality":
        _set_bool(m, "tls", True)
        if flow:
            _set_scalar(m, "flow", flow)
        _set_scalar(m, "packet-encoding", _get_query(q, "packetEncoding", "xudp"))
        _apply_tls_and_alpn(m, q)
        if m.get_value("client-fingerprint") is None:
            _set_scalar(m, "client-fingerprint", "chrome")
        pbk = _get_query(q, "pbk")
        sid = _get_query(q, "sid")
        if pbk:
            ro = YamlMapNode()
            _set_scalar(ro, "public-key", pbk)
            if sid:
                _set_scalar(ro, "short-id", sid, True)
            m.set_entry("reality-opts", ro)
    elif security == "tls":
        _set_bool(m, "tls", True)
        if flow:
            _set_scalar(m, "flow", flow)
        pe = _get_query(q, "packetEncoding")
        if pe:
            _set_scalar(m, "packet-encoding", pe)
        _apply_tls_and_alpn(m, q)
    else:
        _set_bool(m, "tls", False)
    return True, m, fb_name, ""


def _try_parse_trojan(line):
    user_info, host_port, q, fragment = _split_uri_body(line)
    ok_hp, server, port = _try_split_host_port(host_port)
    if not user_info or not ok_hp:
        return False, None, "Trojan-Node", "Trojan 链接格式无效 / Invalid Trojan URI"
    fb_name = f"Trojan-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", fragment or fb_name)
    _set_scalar(m, "type", "trojan")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    _set_scalar(m, "password", _url_decode(user_info), True)
    _set_bool(m, "udp", True)

    sni = _get_query(q, "sni", _get_query(q, "peer"))
    if sni:
        _set_scalar(m, "sni", sni)
    fp = _get_query(q, "fp", _get_query(q, "client-fingerprint"))
    if fp:
        _set_scalar(m, "client-fingerprint", fp)
    alpn = _get_query(q, "alpn")
    if alpn:
        _set_string_list(m, "alpn", alpn.split(","))
    if _parse_bool_flag(_get_query(q, "allowInsecure", _get_query(q, "insecure")), False):
        _set_bool(m, "skip-cert-verify", True)
    net_type = _get_query(q, "type")
    if net_type and net_type.lower() != "tcp":
        _apply_transport_opts(m, q, net_type)
    return True, m, fb_name, ""


def _try_parse_hysteria2(line):
    user_info, host_port, q, fragment = _split_uri_body(line)
    ok_hp, server, port = _try_split_host_port(host_port)
    if not user_info or not ok_hp:
        return False, None, "Hy2-Node", "Hysteria2 链接格式无效 / Invalid Hysteria2 URI"
    fb_name = f"Hy2-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", fragment or fb_name)
    _set_scalar(m, "type", "hysteria2")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    _set_scalar(m, "password", _url_decode(user_info), True)
    _set_bool(m, "udp", True)

    mport = _get_query(q, "mport")
    if mport:
        _set_scalar(m, "ports", mport)
    sni = _get_query(q, "sni", _get_query(q, "peer"))
    if sni:
        _set_scalar(m, "sni", sni)
    if _parse_bool_flag(_get_query(q, "insecure", _get_query(q, "allowInsecure")), False):
        _set_bool(m, "skip-cert-verify", True)
    obfs = _get_query(q, "obfs")
    if obfs and obfs.lower() != "none":
        _set_scalar(m, "obfs", obfs)
        obfs_pwd = _get_query(q, "obfs-password")
        if obfs_pwd:
            _set_scalar(m, "obfs-password", obfs_pwd, True)
    pin = _get_query(q, "pinSHA256")
    if pin:
        _set_scalar(m, "fingerprint", pin)
    alpn = _get_query(q, "alpn")
    if alpn:
        _set_string_list(m, "alpn", alpn.split(","))
    return True, m, fb_name, ""


def _try_parse_hysteria1(line):
    user_info, host_port, q, fragment = _split_uri_body(line)
    ok_hp, server, port = _try_split_host_port(host_port)
    if not ok_hp:
        return False, None, "Hysteria-Node", "Hysteria 链接格式无效 / Invalid Hysteria URI"
    fb_name = f"Hysteria-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", fragment or fb_name)
    _set_scalar(m, "type", "hysteria")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)

    auth = _get_query(q, "auth", _url_decode(user_info))
    if auth:
        _set_scalar(m, "auth-str", auth, True)
    obfs = _get_query(q, "obfsParam", _get_query(q, "obfs"))
    if obfs:
        _set_scalar(m, "obfs", obfs)
    protocol = _get_query(q, "protocol")
    if protocol:
        _set_scalar(m, "protocol", protocol)
    up = _get_query(q, "upmbps")
    if up:
        _set_scalar(m, "up", up if up.lower().endswith("mbps") else f"{up} Mbps")
    down = _get_query(q, "downmbps")
    if down:
        _set_scalar(m, "down", down if down.lower().endswith("mbps") else f"{down} Mbps")
    sni = _get_query(q, "peer", _get_query(q, "sni"))
    if sni:
        _set_scalar(m, "sni", sni)
    if _parse_bool_flag(_get_query(q, "insecure"), False):
        _set_bool(m, "skip-cert-verify", True)
    alpn = _get_query(q, "alpn")
    if alpn:
        _set_string_list(m, "alpn", alpn.split(","))
    _set_bool(m, "udp", True)
    return True, m, fb_name, ""


def _try_parse_tuic(line):
    user_info, host_port, q, fragment = _split_uri_body(line)
    ok_hp, server, port = _try_split_host_port(host_port)
    if not user_info or not ok_hp:
        return False, None, "TUIC-Node", "TUIC 链接格式无效 / Invalid TUIC URI"
    decoded = _url_decode(user_info)
    colon = decoded.find(":")
    if colon <= 0:
        return False, None, "TUIC-Node", "TUIC 链接缺少 uuid:password / Missing TUIC uuid:password"
    uuid = decoded[:colon].strip()
    pwd = decoded[colon + 1 :]

    fb_name = f"TUIC-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", fragment or fb_name)
    _set_scalar(m, "type", "tuic")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    _set_scalar(m, "uuid", uuid)
    _set_scalar(m, "password", pwd, True)
    _set_bool(m, "udp", True)

    sni = _get_query(q, "sni")
    if sni:
        _set_scalar(m, "sni", sni)
    alpn = _get_query(q, "alpn")
    if alpn:
        _set_string_list(m, "alpn", alpn.split(","))
    cc = _get_query(q, "congestion_control", _get_query(q, "congestion-controller"))
    if cc:
        _set_scalar(m, "congestion-controller", cc)
    urm = _get_query(q, "udp_relay_mode", _get_query(q, "udp-relay-mode"))
    if urm:
        _set_scalar(m, "udp-relay-mode", urm)
    if _parse_bool_flag(_get_query(q, "allow_insecure", _get_query(q, "insecure")), False):
        _set_bool(m, "skip-cert-verify", True)
    if _parse_bool_flag(_get_query(q, "disable_sni"), False):
        _set_bool(m, "disable-sni", True)
    return True, m, fb_name, ""


def _try_parse_anytls(line):
    user_info, host_port, q, fragment = _split_uri_body(line)
    ok_hp, server, port = _try_split_host_port(host_port)
    if not user_info or not ok_hp:
        return False, None, "AnyTLS-Node", "AnyTLS 链接格式无效 / Invalid AnyTLS URI"
    fb_name = f"AnyTLS-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", fragment or fb_name)
    _set_scalar(m, "type", "anytls")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    _set_scalar(m, "password", _url_decode(user_info), True)
    _set_bool(m, "udp", True)

    sni = _get_query(q, "sni", _get_query(q, "peer"))
    if sni:
        _set_scalar(m, "sni", sni)
    fp = _get_query(q, "fp", _get_query(q, "client-fingerprint"))
    if fp:
        _set_scalar(m, "client-fingerprint", fp)
    alpn = _get_query(q, "alpn")
    if alpn:
        _set_string_list(m, "alpn", alpn.split(","))
    if _parse_bool_flag(_get_query(q, "insecure", _get_query(q, "allowInsecure")), False):
        _set_bool(m, "skip-cert-verify", True)
    return True, m, fb_name, ""


def _try_parse_socks(line):
    user_info, host_port, q, fragment = _split_uri_body(line)
    ok_hp, server, port = _try_split_host_port(host_port)
    if not ok_hp:
        return False, None, "SOCKS5-Node", "SOCKS5 链接地址或端口无效 / Invalid SOCKS5 host:port"
    user = ""
    pwd = ""
    if user_info:
        decoded_user = _url_decode(user_info)
        colon = decoded_user.find(":")
        if colon < 0:
            b64 = _decode_url_safe_base64(decoded_user)
            if b64 and ":" in b64:
                decoded_user = b64
                colon = decoded_user.find(":")
        if colon >= 0:
            user = decoded_user[:colon]
            pwd = decoded_user[colon + 1 :]
        else:
            user = decoded_user

    fb_name = f"SOCKS5-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", fragment or fb_name)
    _set_scalar(m, "type", "socks5")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    if user:
        _set_scalar(m, "username", user, True)
    if pwd:
        _set_scalar(m, "password", pwd, True)
    if _parse_bool_flag(_get_query(q, "tls"), False):
        _set_bool(m, "tls", True)
    if _parse_bool_flag(_get_query(q, "skip-cert-verify", _get_query(q, "insecure")), False):
        _set_bool(m, "skip-cert-verify", True)
    _set_bool(m, "udp", True)
    return True, m, fb_name, ""


def _try_parse_http(line, is_https):
    user_info, host_port, q, fragment = _split_uri_body(line)
    ok_hp, server, port = _try_split_host_port(host_port)
    if not ok_hp:
        return False, None, "HTTPS-Node" if is_https else "HTTP-Node", "HTTP 链接地址或端口无效 / Invalid HTTP host:port"
    user = ""
    pwd = ""
    if user_info:
        decoded_user = _url_decode(user_info)
        colon = decoded_user.find(":")
        if colon >= 0:
            user = decoded_user[:colon]
            pwd = decoded_user[colon + 1 :]
        else:
            user = decoded_user

    fb_name = f"{'HTTPS' if is_https else 'HTTP'}-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", fragment or fb_name)
    _set_scalar(m, "type", "http")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    if user:
        _set_scalar(m, "username", user, True)
    if pwd:
        _set_scalar(m, "password", pwd, True)
    if is_https or _parse_bool_flag(_get_query(q, "tls"), False):
        _set_bool(m, "tls", True)
    if _parse_bool_flag(_get_query(q, "skip-cert-verify", _get_query(q, "insecure")), False):
        _set_bool(m, "skip-cert-verify", True)
    _set_bool(m, "udp", False)
    return True, m, fb_name, ""


def _try_parse_wireguard(line):
    user_info, host_port, q, fragment = _split_uri_body(line)
    ok_hp, server, port = _try_split_host_port(host_port)
    if not user_info or not ok_hp:
        return False, None, "WG-Node", "WireGuard 链接格式无效 / Invalid WireGuard URI"
    fb_name = f"WG-{server}:{port}"
    m = YamlMapNode()
    _set_scalar(m, "name", fragment or fb_name)
    _set_scalar(m, "type", "wireguard")
    _set_scalar(m, "server", server)
    _set_int(m, "port", port)
    _set_scalar(m, "private-key", _url_decode(user_info))

    pub_key = _get_query(q, "publickey", _get_query(q, "public-key"))
    if pub_key:
        _set_scalar(m, "public-key", pub_key)

    addr_raw = _get_query(q, "address", _get_query(q, "ip"))
    if addr_raw:
        for a in addr_raw.split(","):
            a = a.strip()
            if "/" in a:
                a = a.split("/", 1)[0]
            if ":" in a:
                _set_scalar(m, "ipv6", a)
            elif a:
                _set_scalar(m, "ip", a)

    mtu_raw = _get_query(q, "mtu")
    try:
        mtu_val = int(mtu_raw)
        if mtu_val >= 576:
            _set_int(m, "mtu", mtu_val)
    except ValueError:
        pass

    reserved = _get_query(q, "reserved")
    if reserved:
        r_seq = YamlSeqNode()
        for rp in reserved.split(","):
            try:
                rv = int(rp.strip())
                r_seq.items.append(YamlScalarNode(str(rv), YamlQuoteStyle.NONE, False))
            except ValueError:
                pass
        if r_seq.items:
            m.set_entry("reserved", r_seq)

    _set_bool(m, "udp", True)
    return True, m, fb_name, ""


def _try_parse_raw_socks_line(line):
    body = line
    name = ""
    hash_idx = body.find("#")
    if hash_idx >= 0:
        name = _url_decode(body[hash_idx + 1 :]).strip()
        body = body[:hash_idx].strip()

    at_idx = body.rfind("@")
    if at_idx > 0:
        cred = body[:at_idx]
        hp = body[at_idx + 1 :]
        ok_hp, server, port = _try_split_host_port(hp)
        if ok_hp:
            colon = cred.find(":")
            user = cred[:colon] if colon >= 0 else cred
            pwd = cred[colon + 1 :] if colon >= 0 else ""
            fb_name = f"SOCKS5-{server}:{port}"
            m = YamlMapNode()
            _set_scalar(m, "name", name or fb_name)
            _set_scalar(m, "type", "socks5")
            _set_scalar(m, "server", server)
            _set_int(m, "port", port)
            if user:
                _set_scalar(m, "username", user, True)
            if pwd:
                _set_scalar(m, "password", pwd, True)
            _set_bool(m, "udp", True)
            return True, m, fb_name, ""

    parts = body.split(":")
    if len(parts) >= 4:
        server = parts[0].strip()
        ok_p, port = _try_parse_port(parts[1])
        if server and ok_p:
            user = parts[2]
            pwd = ":".join(parts[3:])
            fb_name = f"SOCKS5-{server}:{port}"
            m = YamlMapNode()
            _set_scalar(m, "name", name or fb_name)
            _set_scalar(m, "type", "socks5")
            _set_scalar(m, "server", server)
            _set_int(m, "port", port)
            if user:
                _set_scalar(m, "username", user, True)
            if pwd:
                _set_scalar(m, "password", pwd, True)
            _set_bool(m, "udp", True)
            return True, m, fb_name, ""

    return False, None, "SOCKS5-Node", "无法识别的节点格式 / Unrecognized node format"


def _try_parse_single_uri_line(line):
    scheme_end = line.find("://")
    if scheme_end > 0:
        scheme = line[:scheme_end].strip().lower()
        if scheme == "ss":
            return _try_parse_ss(line)
        if scheme == "ssr":
            return _try_parse_ssr(line)
        if scheme == "vmess":
            return _try_parse_vmess(line)
        if scheme == "vless":
            return _try_parse_vless(line)
        if scheme == "trojan":
            return _try_parse_trojan(line)
        if scheme in ("hysteria2", "hy2"):
            return _try_parse_hysteria2(line)
        if scheme == "hysteria":
            return _try_parse_hysteria1(line)
        if scheme == "tuic":
            return _try_parse_tuic(line)
        if scheme == "anytls":
            return _try_parse_anytls(line)
        if scheme in ("socks5", "socks", "socks5h"):
            return _try_parse_socks(line)
        if scheme in ("http", "https"):
            return _try_parse_http(line, scheme == "https")
        if scheme in ("wireguard", "wg"):
            return _try_parse_wireguard(line)
        return False, None, "Custom-Node", f"不支持的协议 / Unsupported scheme: {scheme}://"
    return _try_parse_raw_socks_line(line)
