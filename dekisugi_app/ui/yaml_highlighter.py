"""Morandi Light+ YAML / Proxy-URI syntax highlighter (pure stdlib, GTK-independent)."""

from enum import IntEnum
import re
from typing import Dict, List, NamedTuple


class YamlTokenKind(IntEnum):
    Plain = 0
    Comment = 1
    Key = 2
    OverrideKey = 3
    String = 4
    BoolNull = 5
    Number = 6
    Punct = 7
    Anchor = 8


class YamlHighlightSpan(NamedTuple):
    start: int
    length: int
    kind: YamlTokenKind


# Morandi Light+ color palette (aligned with dekisugiwin YamlEditorDialog Style B)
COL_EDITOR_BG = "#FFFFFF"
COL_GUTTER_BG = "#F5F3EE"
COL_GUTTER_BORDER = "#E2DDD2"
COL_LINE_NUM = "#999DA4"
COL_ACTIVE_LINE_BG = "#EAE5DA"
COL_ACTIVE_LINE_BAR = "#923D4D"
COL_ACTIVE_LINE_NUM = "#2D3339"

COL_PLAIN = "#2D3339"
COL_COMMENT = "#6A8759"
COL_KEY = "#2B5B84"
COL_OVERRIDE_KEY = "#923D4D"
COL_STRING = "#A65E2E"
COL_BOOL_NULL = "#7A4BA3"
COL_NUMBER = "#2E7D6B"
COL_PUNCT = "#7A828C"
COL_ANCHOR = "#B06A2B"

TOKEN_COLORS: Dict[YamlTokenKind, str] = {
    YamlTokenKind.Plain: COL_PLAIN,
    YamlTokenKind.Comment: COL_COMMENT,
    YamlTokenKind.Key: COL_KEY,
    YamlTokenKind.OverrideKey: COL_OVERRIDE_KEY,
    YamlTokenKind.String: COL_STRING,
    YamlTokenKind.BoolNull: COL_BOOL_NULL,
    YamlTokenKind.Number: COL_NUMBER,
    YamlTokenKind.Punct: COL_PUNCT,
    YamlTokenKind.Anchor: COL_ANCHOR,
}

TOKEN_TAG_NAMES: Dict[YamlTokenKind, str] = {
    YamlTokenKind.Plain: "yaml_plain",
    YamlTokenKind.Comment: "yaml_comment",
    YamlTokenKind.Key: "yaml_key",
    YamlTokenKind.OverrideKey: "yaml_override_key",
    YamlTokenKind.String: "yaml_string",
    YamlTokenKind.BoolNull: "yaml_bool_null",
    YamlTokenKind.Number: "yaml_number",
    YamlTokenKind.Punct: "yaml_punct",
    YamlTokenKind.Anchor: "yaml_anchor",
}

_URI_SCHEME_RE = re.compile(
    r"^(vless|vmess|trojan|ss|ssr|hysteria2|hysteria|hy2|tuic|socks5|socks|http|https|wireguard|wg)://",
    re.IGNORECASE,
)

_BOOL_NULL_WORDS = frozenset({
    "true", "false", "null", "none", "~", "yes", "no", "on", "off",
})

_NUMBER_LIKE_RE = re.compile(
    r"^(?:"
    r"[+-]?(?:\d+(?:\.\d+)?|0x[0-9a-fA-F]+)(?:[eE][+-]?\d+)?(?:ms|us|ns|s|m|h|d)?"
    r"|(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5}|/\d{1,2})?"
    r"|:[1-9]\d{0,4}"
    r")$"
)


def get_token_color(kind: YamlTokenKind) -> str:
    return TOKEN_COLORS.get(kind, COL_PLAIN)


def _tokenize_uri_line(line: str) -> List[YamlHighlightSpan]:
    spans: List[YamlHighlightSpan] = []
    n = len(line)
    i = 0
    while i < n and line[i] in (" ", "\t"):
        i += 1
    if i >= n:
        return spans

    m = _URI_SCHEME_RE.match(line, i)
    if not m:
        return [YamlHighlightSpan(i, n - i, YamlTokenKind.Plain)]

    scheme_end = m.end()
    spans.append(YamlHighlightSpan(i, scheme_end - i, YamlTokenKind.OverrideKey))
    i = scheme_end

    # Optional fragment (#Name)
    frag_idx = line.find("#", i)
    body_end = frag_idx if frag_idx >= 0 else n

    query_idx = line.find("?", i, body_end)
    auth_end = query_idx if query_idx >= 0 else body_end

    # Authority section: [userinfo@]host[:port][/path]
    at_idx = line.find("@", i, auth_end)
    if at_idx >= 0:
        if at_idx > i:
            spans.append(YamlHighlightSpan(i, at_idx - i, YamlTokenKind.Plain))
        spans.append(YamlHighlightSpan(at_idx, 1, YamlTokenKind.Punct))
        i = at_idx + 1

    if i < auth_end:
        path_idx = line.find("/", i, auth_end)
        host_port_end = path_idx if path_idx >= 0 else auth_end
        if host_port_end > i:
            # Split trailing :port if present outside IPv6 brackets
            colon_idx = line.rfind(":", i, host_port_end)
            bracket_idx = line.rfind("]", i, host_port_end)
            if colon_idx > bracket_idx and line[colon_idx + 1:host_port_end].isdigit():
                if colon_idx > i:
                    spans.append(YamlHighlightSpan(i, colon_idx - i, YamlTokenKind.Plain))
                spans.append(YamlHighlightSpan(colon_idx, 1, YamlTokenKind.Punct))
                spans.append(YamlHighlightSpan(colon_idx + 1, host_port_end - colon_idx - 1, YamlTokenKind.Number))
            else:
                spans.append(YamlHighlightSpan(i, host_port_end - i, YamlTokenKind.Plain))
        if path_idx >= 0 and path_idx < auth_end:
            spans.append(YamlHighlightSpan(path_idx, auth_end - path_idx, YamlTokenKind.String))

    # Query parameters: ?k=v&k2=v2
    if query_idx >= 0:
        spans.append(YamlHighlightSpan(query_idx, 1, YamlTokenKind.Punct))
        q_pos = query_idx + 1
        while q_pos < body_end:
            amp_idx = line.find("&", q_pos, body_end)
            seg_end = amp_idx if amp_idx >= 0 else body_end
            eq_idx = line.find("=", q_pos, seg_end)
            if eq_idx >= 0:
                if eq_idx > q_pos:
                    spans.append(YamlHighlightSpan(q_pos, eq_idx - q_pos, YamlTokenKind.Key))
                spans.append(YamlHighlightSpan(eq_idx, 1, YamlTokenKind.Punct))
                val_start = eq_idx + 1
                if seg_end > val_start:
                    val = line[val_start:seg_end]
                    if val.lower() in ("true", "false", "1", "0") and val.lower() in ("true", "false"):
                        vkind = YamlTokenKind.BoolNull
                    elif val.isdigit():
                        vkind = YamlTokenKind.Number
                    else:
                        vkind = YamlTokenKind.Plain
                    spans.append(YamlHighlightSpan(val_start, seg_end - val_start, vkind))
            elif seg_end > q_pos:
                spans.append(YamlHighlightSpan(q_pos, seg_end - q_pos, YamlTokenKind.Key))

            if amp_idx >= 0:
                spans.append(YamlHighlightSpan(amp_idx, 1, YamlTokenKind.Punct))
                q_pos = amp_idx + 1
            else:
                break

    if frag_idx >= 0:
        spans.append(YamlHighlightSpan(frag_idx, n - frag_idx, YamlTokenKind.String))

    return spans


def _find_mapping_colon(line: str, start: int) -> int:
    """Return index of YAML mapping ':' from start, or -1 if none."""
    n = len(line)
    if start >= n:
        return -1

    ch0 = line[start]
    if ch0 in ('"', "'"):
        quote = ch0
        j = start + 1
        while j < n:
            if quote == '"' and line[j] == "\\" and j + 1 < n:
                j += 2
                continue
            if line[j] == quote:
                j += 1
                break
            j += 1
        while j < n and line[j] in (" ", "\t"):
            j += 1
        if j < n and line[j] == ":" and (j + 1 == n or line[j + 1] in (" ", "\t", "#")):
            return j
        return -1

    if ch0 in ("#", "[", "{", "]", "}", "&", "*"):
        return -1

    j = start
    while j < n:
        c = line[j]
        if c == "#":
            return -1
        if c == ":":
            if j + 1 == n or line[j + 1] in (" ", "\t", "#"):
                return j
            # Could be host:port in a flow/list value; keep scanning? No, a key wouldn't have host:port before ':' unless URL
            return -1
        if c in (",", "{", "}", "[", "]"):
            return -1
        j += 1
    return -1


def tokenize_yaml_line(line: str) -> List[YamlHighlightSpan]:
    """Tokenize one line of YAML or proxy URI into sorted non-overlapping spans."""
    if not line:
        return []

    n = len(line)
    i = 0
    while i < n and line[i] in (" ", "\t"):
        i += 1
    if i >= n:
        return []

    # Direct proxy URI line
    if _URI_SCHEME_RE.match(line, i):
        return _tokenize_uri_line(line)

    # Pure comment line
    if line[i] == "#":
        return [YamlHighlightSpan(i, n - i, YamlTokenKind.Comment)]

    spans: List[YamlHighlightSpan] = []

    # Leading YAML sequence indicator '- '
    if line[i] == "-" and (i + 1 == n or line[i + 1] in (" ", "\t")):
        spans.append(YamlHighlightSpan(i, 1, YamlTokenKind.Punct))
        i += 1
        while i < n and line[i] in (" ", "\t"):
            i += 1
        if i >= n:
            return spans
        if line[i] == "#":
            spans.append(YamlHighlightSpan(i, n - i, YamlTokenKind.Comment))
            return spans

    # Check if starts with YAML mapping key ('key:' / '+key:' / 'key+:' / '!key:')
    colon_idx = _find_mapping_colon(line, i)
    if colon_idx > i:
        key_text = line[i:colon_idx].rstrip(" \t")
        key_len = len(key_text)
        if key_len > 0:
            if key_text.startswith(("+", "!")) or key_text.endswith("+"):
                key_kind = YamlTokenKind.OverrideKey
            else:
                key_kind = YamlTokenKind.Key
            spans.append(YamlHighlightSpan(i, key_len, key_kind))
        spans.append(YamlHighlightSpan(colon_idx, 1, YamlTokenKind.Punct))
        i = colon_idx + 1

    # Inline value scanning
    while i < n:
        while i < n and line[i] in (" ", "\t"):
            i += 1
        if i >= n:
            break

        c = line[i]

        # Comment from '#' (at start of value or preceded by whitespace)
        if c == "#" and (i == 0 or line[i - 1] in (" ", "\t")):
            spans.append(YamlHighlightSpan(i, n - i, YamlTokenKind.Comment))
            break

        # Quoted string
        if c in ('"', "'"):
            quote = c
            j = i + 1
            while j < n:
                if quote == '"' and line[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if quote == "'" and line[j] == "'" and j + 1 < n and line[j + 1] == "'":
                    j += 2
                    continue
                if line[j] == quote:
                    j += 1
                    break
                j += 1
            spans.append(YamlHighlightSpan(i, j - i, YamlTokenKind.String))
            i = j
            continue

        # YAML anchors / aliases / merge key
        if c in ("&", "*"):
            j = i + 1
            while j < n and line[j] not in (" ", "\t", ",", "{", "}", "[", "]", "#"):
                j += 1
            spans.append(YamlHighlightSpan(i, j - i, YamlTokenKind.Anchor))
            i = j
            continue
        if line.startswith("<<", i) and (i + 2 == n or line[i + 2] in (" ", "\t", ":")):
            spans.append(YamlHighlightSpan(i, 2, YamlTokenKind.Anchor))
            i += 2
            continue

        # Flow / block punctuation
        if c in ("{", "}", "[", "]", ",", ":", "|", ">"):
            spans.append(YamlHighlightSpan(i, 1, YamlTokenKind.Punct))
            i += 1
            continue

        # Unquoted token up to whitespace, flow delimiters, or inline comment
        j = i
        while j < n:
            ch = line[j]
            if ch in (" ", "\t", ",", "{", "}", "[", "]"):
                break
            if ch == "#" and j > i and line[j - 1] in (" ", "\t"):
                break
            # Stop before inline flow ':' only when followed by space (flow mapping { k: v })
            if ch == ":" and j > i and (j + 1 == n or line[j + 1] in (" ", "\t")):
                # Check if inside flow key vs trailing colon
                break
            j += 1

        if j == i:
            spans.append(YamlHighlightSpan(i, 1, YamlTokenKind.Punct))
            i += 1
            continue

        tok = line[i:j]
        # Peek ahead if this unquoted token is immediately followed by ': ' in flow map `{ k: v }`
        if j < n and line[j] == ":" and (j + 1 == n or line[j + 1] in (" ", "\t")):
            kind = YamlTokenKind.OverrideKey if tok.startswith(("+", "!")) or tok.endswith("+") else YamlTokenKind.Key
        elif tok.lower() in _BOOL_NULL_WORDS:
            kind = YamlTokenKind.BoolNull
        elif _NUMBER_LIKE_RE.match(tok):
            kind = YamlTokenKind.Number
        elif tok.startswith("!") and len(tok) > 1:
            kind = YamlTokenKind.Anchor
        else:
            kind = YamlTokenKind.Plain

        spans.append(YamlHighlightSpan(i, j - i, kind))
        i = j

    return spans
