"""Dekisugi module: core/yaml_config.py."""

import json
import os
import re
import threading
import urllib.request
import urllib.parse
import urllib.error

from dekisugi_app.common.constants import BASE_DIR, CONFIG_DIR, DEFAULT_TUN_BLOCK, _strip_bom
from dekisugi_app.core.yaml_merge import has_effective_override_content

BLOCK_OVERRIDE_PARTS = ("dns", "sniffer", "hosts", "rules")
_SETTINGS_LOCK = threading.Lock()
_YAML_WRITE_LOCK = threading.Lock()
_SECRET_CACHE_LOCK = threading.Lock()

_PROTECTED_CFG_ROOT_FILES = frozenset({
    "config.yaml",
    "original.yaml",
    "runtime.yaml",
    "default.yaml",
    "settings.json",
    "settings.xml",
    "override.yaml",
    "proxy_backup.json",
    "uwp_added.txt",
})


def resolve_safe_provider_dest_path(config_file_path, provider_name, sub_path):
    """Validate and resolve a proxy-provider fallback destination strictly inside config_dir.

    Blocks absolute/UNC/drive paths, '..', sibling-prefix bypasses, symlink escapes,
    unsafe provider_name, configFilePath itself, root core/config files, and overrides/*.
    Returns resolved absolute path or None if unsafe.
    """
    if not config_file_path:
        return None
    cfg_abs = os.path.abspath(config_file_path)
    cfg_real = os.path.realpath(os.path.dirname(cfg_abs))
    cfg_file_real = os.path.realpath(cfg_abs)

    raw_sub = str(sub_path or "").strip()
    raw_name = str(provider_name or "").strip()

    if "\x00" in raw_sub or "\x00" in raw_name:
        return None

    if not raw_sub:
        if not raw_name or raw_name in (".", "..") or any(ch in raw_name for ch in ("/", "\\", ":")):
            return None
        candidate_rel = os.path.join("proxies", f"{raw_name}.yaml")
    else:
        # Block Windows drive letters, UNC paths, and POSIX/Windows root paths upfront
        if (
            raw_sub.startswith(("/", "\\"))
            or raw_sub.startswith("\\\\")
            or bool(re.match(r"^[A-Za-z]:", raw_sub))
        ):
            return None
        norm_posix = raw_sub.replace("\\", "/")
        parts = [p for p in norm_posix.split("/") if p != ""]
        if any(p == ".." for p in parts):
            return None
        candidate_rel = os.path.join(*parts) if parts else ""
        if not candidate_rel:
            return None

    # Validate provider_name safety even when sub_path is given (blocks '../evil', 'a/b', 'C:evil')
    if raw_name and (raw_name in (".", "..") or any(ch in raw_name for ch in ("/", "\\", ":"))):
        return None

    dest_joined = os.path.join(cfg_real, candidate_rel)
    dest_real = os.path.realpath(dest_joined)

    # Reject sibling-prefix bypasses (e.g. config_evil) and symlink escapes
    if not dest_real.startswith(cfg_real + os.sep):
        return None

    if os.path.normcase(dest_real) == os.path.normcase(cfg_file_real):
        return None

    rel_from_cfg = os.path.relpath(dest_real, cfg_real).replace("\\", "/")
    rel_parts = rel_from_cfg.split("/")
    if not rel_parts or rel_parts[0] == "..":
        return None

    # Block everything under config/overrides/
    if rel_parts[0].lower() == "overrides":
        return None

    # Block protected files directly under config/ root (subdirs like ./proxies/config.yaml remain allowed)
    if len(rel_parts) == 1 and rel_parts[0].lower() in _PROTECTED_CFG_ROOT_FILES:
        return None

    return dest_real


_SECRET_CACHE = {"path": "", "mtime_ns": -1, "size": -1, "value": ""}


def get_provider_url_from_yaml(content, provider_name):
    """Extract url from a named block under proxy-providers in YAML content."""
    if not content or not provider_name:
        return ""
    block_indent = -1
    header_prefix = provider_name + ":"
    for line in content.splitlines():
        if not line.strip():
            continue
        trim_start = line.lstrip(" \t")
        if trim_start.startswith("#"):
            continue
        indent = len(line) - len(trim_start)
        if block_indent < 0:
            if trim_start.startswith(header_prefix):
                rest = trim_start[len(header_prefix):].strip()
                if not rest or rest.startswith("#"):
                    block_indent = indent
        else:
            if indent <= block_indent:
                break
            if re.match(r'^url\s*:', trim_start):
                val = trim_start.split(":", 1)[1].strip()
                if not val or val.startswith("#"):
                    return ""
                if val.startswith('"'):
                    m = re.match(r'^"([^"]*)"', val)
                    return (m.group(1) if m else val.strip('"')).strip()
                if val.startswith("'"):
                    m = re.match(r"^'([^']*)'", val)
                    return (m.group(1) if m else val.strip("'")).strip()
                return re.sub(r'\s+#.*$', '', val).strip()
    return ""


def extract_subscription_urls(content):
    """Read 1.Main, 2.Back, 3.Extra URLs from config.yaml (with legacy Chinese slot fallback)."""
    u1 = get_provider_url_from_yaml(content, "1.Main") or get_provider_url_from_yaml(content, "1.主要地址")
    u2 = get_provider_url_from_yaml(content, "2.Back") or get_provider_url_from_yaml(content, "2.备用地址")
    u3 = get_provider_url_from_yaml(content, "3.Extra") or get_provider_url_from_yaml(content, "3.额外地址")
    return [u1, u2, u3]


def set_provider_url_in_yaml(content, provider_name, new_url):
    """Update url inside a provider block in-place while preserving structure."""
    if not content or not provider_name:
        return content
    nl = "\r\n" if "\r\n" in content else "\n"
    esc = re.escape(provider_name)
    provider_pat = r'(?m)^([ \t]*)' + esc + r':[^\r\n]*(?:\r?\n\1[ \t]+[^\r\n]*)*'
    def repl_block(match):
        block = match.group(0)
        url_line_pat = r'(?m)^([ \t]+url:\s*)(?:"[^"\r\n]*"|\'[^\'\r\n]*\'|[^ \t\r\n#]+)?(.*)$'
        if re.search(url_line_pat, block):
            def repl_url(m):
                p = m.group(1)
                if not re.search(r'\s$', p):
                    p += " "
                s = m.group(2)
                if s and not s.startswith(" "):
                    s = " " + s
                return f'{p}"{new_url}"{s}'
            return re.sub(url_line_pat, repl_url, block, count=1)
        m_ind = re.search(r'(?m)\r?\n([ \t]+)\S', block)
        indent = m_ind.group(1) if m_ind else "    "
        return f'{block}{nl}{indent}url: "{new_url}"'
    return re.sub(provider_pat, repl_block, content)


def set_provider_additional_prefix(content, provider_name, new_prefix):
    """Update or restore override.additional-prefix inside a proxy-provider block."""
    if not content or not provider_name:
        return content
    nl = "\r\n" if "\r\n" in content else "\n"
    esc = re.escape(provider_name)
    escaped_prefix = (new_prefix or "").replace("\\", "\\\\").replace('"', '\\"')
    provider_pat = r'(?m)^([ \t]*)' + esc + r':[^\r\n]*(?:\r?\n\1[ \t]+[^\r\n]*)*'

    def repl_block(match):
        block = match.group(0)
        prefix_pat = r'(?m)^([ \t]+additional-prefix:[ \t]*)(?:"[^"\r\n]*"|\'[^\'\r\n]*\'|[^ \t\r\n#]+)?([^\r\n]*)(?=\r?$)'
        if re.search(prefix_pat, block):
            def repl_pref(m):
                key_part = m.group(1)
                if not key_part.endswith((" ", "\t")):
                    key_part += " "
                suffix = m.group(2)
                if suffix and not suffix.startswith((" ", "\t")):
                    suffix = " " + suffix
                return f'{key_part}"{escaped_prefix}"{suffix}'
            return re.sub(prefix_pat, repl_pref, block, count=1)
        if not escaped_prefix:
            return block
        override_pat = r'(?m)^([ \t]+)override:[ \t]*([^\r\n]*)(?=\r?$)'
        ov_m = re.search(override_pat, block)
        if ov_m:
            ov_rest = ov_m.group(2).strip()
            if not ov_rest or ov_rest.startswith("#"):
                ov_indent = ov_m.group(1)
                return re.sub(
                    override_pat,
                    lambda m: f'{m.group(0)}{nl}{ov_indent}  additional-prefix: "{escaped_prefix}"',
                    block,
                    count=1,
                )
        m_ind = re.search(r'(?m)\r?\n([ \t]+)\S', block)
        indent = m_ind.group(1) if m_ind else "    "
        return f'{block}{nl}{indent}override:{nl}{indent}  additional-prefix: "{escaped_prefix}"'

    return re.sub(provider_pat, repl_block, content)


def set_subscription_slot_state(content, provider_name, prefix, url, show_group_labels=None):
    """Apply subscription slot state for url, provider hidden, and per-provider group comments."""
    clean_url = (url or "").strip()
    if show_group_labels is None:
        show_group_labels = bool(clean_url)
    content = set_provider_url_in_yaml(content, provider_name, clean_url)
    nl = "\r\n" if "\r\n" in content else "\n"
    p_esc = re.escape(provider_name)
    pref_esc = re.escape(prefix)

    if not clean_url:
        content = re.sub(r'(?m)(^[ \t]*' + p_esc + r':[ \t]*\r?\n)(?!^[ \t]*hidden: true\b)', r'\g<1>    hidden: true' + nl, content)
    else:
        content = re.sub(r'(?m)(^[ \t]*' + p_esc + r':[ \t]*\r?\n)^[ \t]*hidden: true\r?\n', r'\g<1>', content)

    if not show_group_labels:
        content = re.sub(r'(?m)(^[ \t]*- name: ' + pref_esc + r'[^\r\n]*\r?\n)(?!^[ \t]*hidden: true\b)', r'\g<1>    hidden: true' + nl, content)
        content = re.sub(r'(?m)(^[ \t]*)(?:# *)*- (' + pref_esc + r'[^\r\n]*(?:\r?\n|$))', r'\g<1># - \g<2>', content)
    else:
        content = re.sub(r'(?m)(^[ \t]*- name: ' + pref_esc + r'[^\r\n]*\r?\n)^[ \t]*hidden: true\r?\n', r'\g<1>', content)
        content = re.sub(r'(?m)(^[ \t]*)(?:# *)+- (' + pref_esc + r'[^\r\n]*(?:\r?\n|$))', r'\g<1>- \g<2>', content)
    return content


def apply_subscription_slots_state(content, url1, url2, url3):
    """Apply all three enhanced-mode subscription slots together (hide 21 groups & prefixes when <=1 URL active)."""
    u1 = (url1 or "").strip()
    u2 = (url2 or "").strip()
    u3 = (url3 or "").strip()
    active_count = (1 if u1 else 0) + (1 if u2 else 0) + (1 if u3 else 0)
    show_multi = (active_count >= 2)

    content = set_subscription_slot_state(content, "1.Main", "Main-", u1, show_multi and bool(u1))
    content = set_subscription_slot_state(content, "2.Back", "Back-", u2, show_multi and bool(u2))
    content = set_subscription_slot_state(content, "3.Extra", "Extra-", u3, show_multi and bool(u3))

    content = set_provider_additional_prefix(content, "1.Main", "Main: " if show_multi else "")
    content = set_provider_additional_prefix(content, "2.Back", "Back: " if show_multi else "")
    content = set_provider_additional_prefix(content, "3.Extra", "Extra: " if show_multi else "")
    return content


def is_tun_enabled_in_yaml(content, default=False):
    """Return bool if tun.enable is explicitly set in block or inline flow YAML; otherwise return default."""
    if not content:
        return default
    m_inline = re.search(r'(?m)^tun:[ \t]*\{([^\r\n]*)\}[ \t]*(?:#[^\r\n]*)?(?=\r?$)', content)
    if m_inline:
        em = re.search(r'(?i)\benable\s*:\s*(true|false)\b', m_inline.group(1))
        if em:
            return em.group(1).lower() == "true"
        return default
    in_tun = False
    for raw_line in content.splitlines():
        if not in_tun:
            if re.match(r'^tun:[ \t]*(?:#.*)?$', raw_line):
                in_tun = True
            continue
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not raw_line[0].isspace():
            break
        em = re.match(r'^[ \t]+enable[ \t]*:[ \t]*(true|false)\b', raw_line, re.IGNORECASE)
        if em:
            return em.group(1).lower() == "true"
    return default


def update_yaml_tun_enable(content, enable, settings=None):
    """Update tun.enable boolean in YAML content (block or inline flow), inserting modern default tun block if absent."""
    enable_str = "true" if enable else "false"
    nl = "\r\n" if "\r\n" in content else "\n"
    m_inline = re.search(r'(?m)^tun:[ \t]*\{([^\r\n]*)\}([ \t]*(?:#[^\r\n]*)?)(?=\r?$)', content)
    if m_inline:
        inner = m_inline.group(1)
        trailing = m_inline.group(2) or ""
        if re.search(r'(?i)\benable\s*:\s*(?:true|false)\b', inner):
            new_inner = re.sub(
                r'(?i)(\benable\s*:\s*)(?:true|false)\b',
                r'\g<1>' + enable_str,
                inner,
                count=1,
            )
        else:
            stripped = inner.strip()
            new_inner = f"enable: {enable_str}, {stripped}" if stripped else f"enable: {enable_str}"
        return content[:m_inline.start()] + f"tun: {{{new_inner}}}{trailing}" + content[m_inline.end():]
    m = re.search(r'(?m)^tun:[ \t]*(?:#[^\r\n]*)?\r?\n((?:[ \t]+.*\r?\n?)*)', content)
    if m:
        tun_body = m.group(1)
        if re.search(r'(?im)^([ \t]*enable:\s*)(true|false)\b', tun_body):
            new_tun_body = re.sub(r'(?im)^([ \t]*enable:\s*)(true|false)\b', r'\g<1>' + enable_str, tun_body, count=1)
            return content[:m.start()] + f"tun:{nl}" + new_tun_body + content[m.end():]
        return content[:m.start()] + f"tun:{nl}  enable: {enable_str}{nl}" + tun_body + content[m.end():]
    tun_block = (settings or {}).get("OriginalTun", "")
    if not tun_block or ("192.168.0.0/16" in tun_block and "inet6-address" not in tun_block):
        tun_block = DEFAULT_TUN_BLOCK
    tun_block = re.sub(r'(?im)(^[ \t]*enable:\s*)(true|false)\b', r'\g<1>' + enable_str, tun_block)
    return content.rstrip() + nl + nl + tun_block.strip().replace("\r\n", "\n").replace("\n", nl) + nl


def ensure_config_yaml_exists(config_dir):
    """Bootstrap config/config.yaml from config/default.yaml if missing."""
    if not config_dir:
        return False
    yaml_file = os.path.join(config_dir, "config.yaml")
    if os.path.isfile(yaml_file):
        return True
    default_yaml = os.path.join(config_dir, "default.yaml")
    if not os.path.isfile(default_yaml):
        return False
    try:
        os.makedirs(config_dir, exist_ok=True)
        with open(default_yaml, "r", encoding="utf-8") as df:
            raw = df.read()
        tmp_file = f"{yaml_file}.{os.getpid()}.{threading.get_ident()}.tmp"
        with _YAML_WRITE_LOCK:
            if os.path.isfile(yaml_file):
                return True
            with open(tmp_file, "w", encoding="utf-8", newline="\n") as wf:
                wf.write(raw.replace("\r\n", "\n"))
            os.replace(tmp_file, yaml_file)
        return True
    except Exception:
        return False


def save_subscription_urls_to_yaml(config_dir, urls):
    """Save [url1, url2, url3] into config/config.yaml using 1.Main / 2.Back / 3.Extra."""
    ensure_config_yaml_exists(config_dir)
    yaml_file = os.path.join(config_dir, "config.yaml")
    if not os.path.exists(yaml_file):
        return False
    with open(yaml_file, "r", encoding="utf-8") as f:
        content = f.read()
    norm_urls = [(urls[i].strip() if i < len(urls) and urls[i] else "") for i in range(3)]
    default_yaml = os.path.join(config_dir, "default.yaml")
    if "1.Main" not in content and os.path.isfile(default_yaml):
        saved_tun = is_tun_enabled_in_yaml(content)
        saved_secret = extract_secret_from_yaml(content)
        saved_controller = extract_external_controller_from_yaml(content)
        m_mode = re.search(r"(?im)^mode:\s*([^\s#]+)", content)
        saved_mode = m_mode.group(1).strip() if m_mode else ""
        with open(default_yaml, "r", encoding="utf-8") as df:
            content = df.read()
        content = update_yaml_tun_enable(content, saved_tun)
        if saved_mode:
            content = re.sub(r"(?im)^mode:\s*[^\s#]+", f"mode: {saved_mode}", content, count=1)
        if saved_secret:
            content = update_yaml_secret(content, saved_secret)
        if saved_controller:
            content = update_yaml_external_controller(content, saved_controller)
    slots = [
        ("1.Main", "1.主要地址"),
        ("2.Back", "2.备用地址"),
        ("3.Extra", "3.额外地址"),
    ]
    for i, (slot_name, _legacy_name) in enumerate(slots):
        url = norm_urls[i]
        if not url:
            proxy_cache = os.path.join(config_dir, "proxies", f"{slot_name}.yaml")
            if os.path.exists(proxy_cache):
                try:
                    os.remove(proxy_cache)
                except Exception:
                    pass
    content = apply_subscription_slots_state(content, norm_urls[0], norm_urls[1], norm_urls[2])
    tmp_file = f"{yaml_file}.{os.getpid()}.{threading.get_ident()}.tmp"
    with _YAML_WRITE_LOCK:
        with open(tmp_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(content.replace("\r\n", "\n"))
        os.replace(tmp_file, yaml_file)
    return True


def is_valid_http_url(url, allow_local_http=True):
    if not url:
        return False
    try:
        parsed = urllib.parse.urlparse(url.strip())
        if parsed.scheme in ("http", "https") and bool(parsed.netloc):
            return True
    except Exception:
        pass
    return False


def validate_native_clash_yaml(raw_content):
    """Return (ok, error_reason) rejecting empty, HTML, plain URI lists, or Base64 blobs."""
    if not raw_content or not raw_content.strip():
        return False, "配置内容为空，无法作为原生 Clash 配置使用。\nConfiguration content is empty."
    trimmed = _strip_bom(raw_content).strip()
    if len(trimmed) < 20:
        return False, "下载内容过短（不足 20 字节），不是有效的 Clash 配置文件。\nDownloaded content is too short (< 20 bytes) to be a valid Clash YAML."
    if re.search(r'(?is)^\s*(?:<!doctype|<html\b|<head\b|<title\b|<script\b)|<html[\s>]', trimmed):
        return False, "订阅链接返回了网页拦截或错误页 (HTML)，请检查链接有效性或网络环境。\nThe subscription URL returned an HTML page instead of a Clash YAML config."
    if re.search(r'(?im)^\s*(?:vmess|vless|ss|ssr|trojan|hy2|hysteria2|tuic)://', trimmed):
        return False, "该链接返回的是明文节点列表而非完整 Clash YAML，原生模式仅支持 Clash YAML 配置文件。\nPlain node links are not supported; Original Mode requires a full Clash YAML config."
    has_sections = re.search(r'(?m)^(?:proxies|proxy-providers|proxy-groups)[ \t]*:(?:[ \t#]|$|\r)', trimmed)
    if not has_sections:
        compact = re.sub(r'\s+', '', trimmed)
        if len(compact) >= 16 and re.match(r'^[A-Za-z0-9+/=_-]+$', compact):
            return False, "该链接返回的是通用 Base64 节点订阅而非 Clash YAML 配置！请使用 Clash 转换参数或使用增强模式。\nBase64 subscription detected; Original Mode requires a full Clash YAML config."
        return False, "下载内容缺少有效的 proxies / proxy-providers / proxy-groups 段，不是有效的 Clash YAML 配置。\nMissing valid proxies, proxy-providers, or proxy-groups sections."
    return True, ""


def sanitize_native_clash_yaml(raw_content):
    """Strip conflicting top-level blocks/keys (matching CoreLifecycleEngine.SanitizeNativeClashYaml)."""
    if not raw_content:
        return ""
    conflict_keys = {
        "external-controller", "external-ui", "external-ui-url", "secret",
        "mixed-port", "port", "socks-port", "redir-port", "tproxy-port",
        "allow-lan", "tun",
    }
    clean = _strip_bom(raw_content)
    lines = clean.splitlines()
    kept = []
    skipping_block = False
    for line in lines:
        if not line.strip():
            if not skipping_block:
                kept.append("")
            continue
        trim_start = line.lstrip(" \t")
        indent = len(line) - len(trim_start)
        is_comment = trim_start.startswith("#")
        if indent == 0 and not is_comment and not trim_start.startswith("-"):
            colon_idx = trim_start.find(":")
            if colon_idx > 0:
                key = trim_start[:colon_idx].strip().lower()
                if key in conflict_keys:
                    skipping_block = True
                    continue
            skipping_block = False
            kept.append(line)
        else:
            if not skipping_block:
                kept.append(line)
    return "\n".join(kept).strip()


def extract_core_error_message(raw_output):
    if not raw_output or not raw_output.strip():
        return ""
    lines = [l.strip() for l in raw_output.splitlines() if l.strip()]
    err_lines = []
    for l in lines:
        low = l.lower()
        if "level=error" in low or "level=fatal" in low or "test failed" in low or low.startswith("fata[") or low.startswith("erro["):
            m = re.search(r'msg="((?:\\.|[^"])*)"', l)
            if m:
                err_lines.append(m.group(1).replace('\\"', '"').replace('\\\\', '\\'))
            else:
                l_clean = re.sub(r'^(?:FATA|ERRO|INFO|WARN)\[[^\]]*\]\s*', '', l)
                err_lines.append(l_clean)
    if err_lines:
        return "\n".join(err_lines[:4])
    return "\n".join(lines[-4:])


def _strip_inline_yaml_comment(s):
    if not s:
        return ""
    if s[0] == "#":
        return ""
    for i in range(1, len(s)):
        if s[i] == "#" and s[i - 1] in (" ", "\t"):
            return s[:i].rstrip()
    return s.strip()


def _parse_yaml_scalar(raw_val):
    if not raw_val:
        return ""
    s = raw_val.strip()
    if not s or s[0] == "#":
        return ""
    if s[0] == '"':
        out = []
        i = 1
        closed = False
        while i < len(s):
            c = s[i]
            if c == "\\" and i + 1 < len(s):
                nxt = s[i + 1]
                out.append({"n": "\n", "r": "\r", "t": "\t"}.get(nxt, nxt))
                i += 2
            elif c == '"':
                closed = True
                break
            else:
                out.append(c)
                i += 1
        return "".join(out) if closed else _strip_inline_yaml_comment(s[1:])
    if s[0] == "'":
        out = []
        i = 1
        closed = False
        while i < len(s):
            c = s[i]
            if c == "'" and i + 1 < len(s) and s[i + 1] == "'":
                out.append("'")
                i += 2
            elif c == "'":
                closed = True
                break
            else:
                out.append(c)
                i += 1
        return "".join(out) if closed else _strip_inline_yaml_comment(s[1:])
    return _strip_inline_yaml_comment(s)


def _format_yaml_double_quoted(val):
    escaped = (
        str(val or "")
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _try_get_top_level_scalar_raw(raw, key_name):
    if not raw or not key_name:
        return None
    pat = re.compile(r'(?m)^' + re.escape(key_name) + r'[ \t]*:(.*)$')
    m = pat.search(raw)
    return m.group(1) if m else None


def _update_yaml_top_level_scalar(yaml_content, key_name, formatted_val):
    content = yaml_content or ""
    nl = "\r\n" if "\r\n" in content else "\n"
    pat = re.compile(r'(?m)^' + re.escape(key_name) + r'[ \t]*:[^\r\n]*')
    new_line = f"{key_name}: {formatted_val}"
    if pat.search(content):
        return pat.sub(lambda _m: new_line, content, count=1)
    clean = content.lstrip("\r\n")
    return new_line + nl + clean


def extract_secret_from_yaml(raw):
    raw_val = _try_get_top_level_scalar_raw(raw, "secret")
    return _parse_yaml_scalar(raw_val) if raw_val is not None else ""


def update_yaml_secret(yaml_content, secret):
    return _update_yaml_top_level_scalar(yaml_content, "secret", _format_yaml_double_quoted(secret))


def extract_external_controller_from_yaml(raw):
    raw_val = _try_get_top_level_scalar_raw(raw, "external-controller")
    return _parse_yaml_scalar(raw_val) if raw_val is not None else ""


def update_yaml_external_controller(yaml_content, controller):
    trimmed = str(controller or "").strip()
    if not trimmed:
        return yaml_content
    safe_unquoted = bool(re.match(r'^[A-Za-z0-9._-]+:\d+$', trimmed))
    formatted = trimmed if safe_unquoted else _format_yaml_double_quoted(trimmed)
    return _update_yaml_top_level_scalar(yaml_content, "external-controller", formatted)


def invalidate_secret_cache():
    """Clear the cached controller secret so changes in ports.yaml/runtime.yaml take effect immediately."""
    with _SECRET_CACHE_LOCK:
        _SECRET_CACHE.update({"path": "", "mtime_ns": -1, "size": -1, "value": ""})


def parse_disabled_overrides_csv(csv_str):
    """Parse DisabledOverrides CSV, keeping only dns/sniffer/hosts/rules (ignoring ports and unknown tokens)."""
    result = set()
    if not csv_str or not str(csv_str).strip():
        return result
    for token in re.split(r"[,;\s]+", str(csv_str).strip()):
        norm = token.strip().lower()
        if norm in BLOCK_OVERRIDE_PARTS:
            result.add(norm)
    return result


def format_disabled_overrides_csv(disabled_parts):
    """Format disabled block override names as canonical ordered CSV: dns,sniffer,hosts,rules."""
    norm_set = {(p or "").strip().lower() for p in (disabled_parts or ()) if (p or "").strip()}
    return ",".join(part for part in BLOCK_OVERRIDE_PARTS if part in norm_set)


def load_settings_for_base(base_dir=BASE_DIR):
    """Load config/settings.json for a specific base_dir with defaults filled."""
    settings_file = os.path.join(base_dir, "config", "settings.json")
    default_s = {
        "RunMode": "enhanced",
        "urls": ["", "", ""],
        "NativeUrl": "",
        "TunMode": False,
        "GameModeRegistered": False,
        "DesktopShortcutCreated": False,
        "DisabledOverrides": "",
        "OriginalUi": "mixed-port: 7890\nredir-port: 7891\ntproxy-port: 1536\nexternal-controller: 127.0.0.1:9090\nexternal-ui-url: \"https://github.com/Zephyruso/zashboard/releases/latest/download/dist.zip\"\nexternal-ui: \"./Web/Zash/\"\nsecret: \"\"\nallow-lan: true",
        "OriginalTun": DEFAULT_TUN_BLOCK,
    }
    with _SETTINGS_LOCK:
        if os.path.exists(settings_file):
            try:
                with open(settings_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    default_s.update(data)
            except Exception:
                pass
    return default_s


def save_settings_for_base(settings_dict, base_dir=BASE_DIR):
    """Atomically persist config/settings.json as UTF-8 without BOM under _SETTINGS_LOCK."""
    cfg_dir = os.path.join(base_dir, "config")
    os.makedirs(cfg_dir, exist_ok=True)
    settings_file = os.path.join(cfg_dir, "settings.json")
    tmp_file = f"{settings_file}.{os.getpid()}.{threading.get_ident()}.tmp"
    with _SETTINGS_LOCK:
        with open(tmp_file, "w", encoding="utf-8", newline="\n") as f:
            json.dump(settings_dict, f, indent=4, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp_file, settings_file)


def _has_effective_override_file(path):
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return has_effective_override_content(f.read())
    except Exception:
        pass
    return False


def get_active_yaml_path(base_dir=BASE_DIR):
    settings = load_settings_for_base(base_dir)
    mode = str(settings.get("RunMode", "enhanced") or "enhanced").strip().lower()
    return os.path.join(base_dir, "config", "original.yaml" if mode == "native" else "config.yaml")


def get_effective_readable_config_path(base_dir=BASE_DIR):
    """Return runtime.yaml when active overrides exist for the current mode and runtime.yaml is present; else base YAML."""
    cfg_dir = os.path.join(base_dir, "config")
    runtime_path = os.path.join(cfg_dir, "runtime.yaml")
    try:
        if os.path.exists(runtime_path):
            settings = load_settings_for_base(base_dir)
            mode = str(settings.get("RunMode", "enhanced") or "enhanced").strip().lower()
            ov_dir = os.path.join(cfg_dir, "overrides")
            has_ports = _has_effective_override_file(os.path.join(ov_dir, "ports.yaml"))
            if mode == "native":
                has_active = has_ports
            else:
                disabled = parse_disabled_overrides_csv(settings.get("DisabledOverrides", ""))
                has_active = (
                    has_ports
                    or _has_effective_override_file(os.path.join(ov_dir, "nodes.yaml"))
                    or any(
                        part not in disabled and _has_effective_override_file(os.path.join(ov_dir, f"{part}.yaml"))
                        for part in BLOCK_OVERRIDE_PARTS
                    )
                )
            if has_active:
                return runtime_path
    except Exception:
        pass
    return get_active_yaml_path(base_dir)


def get_configured_secret(base_dir=BASE_DIR):
    try:
        active_cfg = get_effective_readable_config_path(base_dir)
        if not os.path.exists(active_cfg):
            invalidate_secret_cache()
            return ""
        st = os.stat(active_cfg)
        with _SECRET_CACHE_LOCK:
            if (
                _SECRET_CACHE["path"] == active_cfg
                and _SECRET_CACHE["mtime_ns"] == st.st_mtime_ns
                and _SECRET_CACHE["size"] == st.st_size
            ):
                return _SECRET_CACHE["value"]
        with open(active_cfg, "r", encoding="utf-8") as f:
            raw = f.read()
        parsed = extract_secret_from_yaml(raw)
        with _SECRET_CACHE_LOCK:
            _SECRET_CACHE.update({"path": active_cfg, "mtime_ns": st.st_mtime_ns, "size": st.st_size, "value": parsed})
        return parsed
    except Exception:
        return ""


def get_configured_proxy_port(base_dir=BASE_DIR):
    try:
        active_cfg = get_effective_readable_config_path(base_dir)
        if os.path.exists(active_cfg):
            with open(active_cfg, "r", encoding="utf-8") as f:
                raw = f.read()
            m_mixed = re.search(r'(?m)^\s*mixed-port\s*:\s*(\d+)', raw)
            if m_mixed:
                port_val = int(m_mixed.group(1))
                if 1 <= port_val <= 65535:
                    return port_val
            m_port = re.search(r'(?m)^\s*port\s*:\s*(\d+)', raw)
            if m_port:
                port_val = int(m_port.group(1))
                if 1 <= port_val <= 65535:
                    return port_val
    except Exception:
        pass
    return 7890


def get_configured_controller_port(base_dir=BASE_DIR):
    try:
        active_cfg = get_effective_readable_config_path(base_dir)
        if os.path.exists(active_cfg):
            with open(active_cfg, "r", encoding="utf-8") as f:
                raw = f.read()
            val = extract_external_controller_from_yaml(raw)
            if val:
                pm = re.search(r'(\d+)$', val)
                if pm:
                    return int(pm.group(1))
    except Exception:
        pass
    return 9090


def get_active_webui_url(base_dir=BASE_DIR):
    port = get_configured_controller_port(base_dir)
    secret = get_configured_secret(base_dir)
    if not secret:
        return f"http://127.0.0.1:{port}/ui"
    return f"http://127.0.0.1:{port}/ui/#/setup?http=true&hostname=127.0.0.1&port={port}&secret={urllib.parse.quote(secret, safe='')}"


def _is_tun_enabled_in_active_yaml(base_dir=BASE_DIR):
    try:
        p = get_effective_readable_config_path(base_dir)
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                raw = f.read()
            return is_tun_enabled_in_yaml(raw, default=False)
    except Exception:
        pass
    return False


def load_settings_global():
    return load_settings_for_base(BASE_DIR)
