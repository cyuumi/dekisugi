"""Dekisugi module: core/yaml_merge.py (pure-stdlib YAML override parser, AST, and non-destructive runtime assembler)."""

from enum import IntEnum
import re

_PORT_KEYS = (
    "mixed-port",
    "redir-port",
    "tproxy-port",
    "external-controller",
    "secret",
)
_PORT_KEY_SET = set(_PORT_KEYS)
_CTRL_HOSTPORT_RE = re.compile(r"^[A-Za-z0-9._-]+:\d+$")
_CTRL_IPV6_RE = re.compile(r"^\[([^\]]+)\]:(\d+)$")
_DIGITS_RE = re.compile(r"^\d+$")
_GROUP_NAME_HDR_RE = re.compile(r"^-\s*name\s*:")
_GROUP_NAME_VAL_RE = re.compile(r"^-\s*name\s*:\s*(.+)$")
_HIDDEN_TRUE_RE = re.compile(r"^hidden\s*:\s*true\b", re.IGNORECASE)
_TOP_RULES_BANG_RE = re.compile(r"^rules!([ \t]*:.*)$")


class YamlParseException(Exception):
    """YAML syntax or override schema validation error with 1-based line number."""

    def __init__(self, line_number, message):
        self.line_number = int(line_number or 0)
        full_msg = f"Line {self.line_number}: {message}" if self.line_number > 0 else message
        super().__init__(full_msg)


class OverridePortsModel:
    """Port and controller override fields represented by config/overrides/ports.yaml."""

    def __init__(self):
        self.mixed_port = ""
        self.redir_port = ""
        self.tproxy_port = ""
        self.external_controller = ""
        self.has_secret_override = False
        self.secret = ""


class YamlQuoteStyle(IntEnum):
    NONE = 0
    SINGLE = 1
    DOUBLE = 2


class _OverrideOp(IntEnum):
    DEFAULT_MERGE = 0
    REPLACE = 1
    PREPEND = 2
    APPEND = 3


class YamlNode:
    def clone(self):
        raise NotImplementedError


class YamlScalarNode(YamlNode):
    def __init__(self, value, quote_style=YamlQuoteStyle.NONE, is_explicit_null=False):
        self.value = "" if value is None else str(value)
        self.quote_style = quote_style
        self.is_explicit_null = bool(is_explicit_null)

    def clone(self):
        return YamlScalarNode(self.value, self.quote_style, self.is_explicit_null)


class YamlMapEntry:
    def __init__(self, key, value, key_was_quoted=False, key_quote_style=YamlQuoteStyle.NONE):
        self.key = "" if key is None else str(key)
        self.value = value
        self.key_was_quoted = bool(key_was_quoted)
        self.key_quote_style = key_quote_style

    def clone(self):
        return YamlMapEntry(
            self.key,
            self.value.clone() if self.value is not None else None,
            self.key_was_quoted,
            self.key_quote_style,
        )


class YamlMapNode(YamlNode):
    def __init__(self):
        self.entries = []

    def index_of_key(self, key):
        for i, entry in enumerate(self.entries):
            if entry.key == key:
                return i
        return -1

    def get_value(self, key):
        idx = self.index_of_key(key)
        return self.entries[idx].value if idx >= 0 else None

    def set_entry(self, key, value, key_was_quoted=False, key_quote_style=YamlQuoteStyle.NONE):
        idx = self.index_of_key(key)
        if idx >= 0:
            self.entries[idx].value = value
            if key_was_quoted:
                self.entries[idx].key_was_quoted = True
                self.entries[idx].key_quote_style = key_quote_style
        else:
            self.entries.append(YamlMapEntry(key, value, key_was_quoted, key_quote_style))

    def remove_key(self, key):
        idx = self.index_of_key(key)
        if idx >= 0:
            self.entries.pop(idx)
            return True
        return False

    def clone(self):
        copy = YamlMapNode()
        copy.entries = [e.clone() for e in self.entries]
        return copy


class YamlSeqNode(YamlNode):
    def __init__(self):
        self.items = []

    def clone(self):
        copy = YamlSeqNode()
        copy.items = [it.clone() if it is not None else None for it in self.items]
        return copy


class YamlTopLevelBlock:
    def __init__(self, key="", key_was_quoted=False, key_quote_style=YamlQuoteStyle.NONE, raw_text="", start_line=1, is_trivia_only=False):
        self.key = key
        self.key_was_quoted = key_was_quoted
        self.key_quote_style = key_quote_style
        self.raw_text = raw_text
        self.start_line = start_line
        self.is_trivia_only = is_trivia_only


class _LineInfo:
    __slots__ = ("number", "raw", "indent", "trimmed", "is_blank_or_comment")

    def __init__(self, number, raw, indent, trimmed, is_blank_or_comment):
        self.number = number
        self.raw = raw
        self.indent = indent
        self.trimmed = trimmed
        self.is_blank_or_comment = is_blank_or_comment


def strip_bom(text):
    if not text:
        return ""
    if text[0] == "\ufeff":
        return text[1:]
    return text


def detect_line_ending(text):
    if not text:
        return "\n"
    return "\r\n" if "\r\n" in text else "\n"


def _normalize_to_lf(text):
    return strip_bom(text).replace("\r\n", "\n").replace("\r", "\n")


def _check_no_tab_indent(raw_line, line_number):
    for c in raw_line:
        if c == " ":
            continue
        if c == "\t":
            raise YamlParseException(line_number, "Tab character is not allowed for YAML indentation (use spaces).")
        break


def _count_leading_spaces(raw_line):
    n = 0
    length = len(raw_line)
    while n < length and raw_line[n] == " ":
        n += 1
    return n


def _is_blank_or_comment_line(raw_line):
    i = 0
    length = len(raw_line)
    while i < length and raw_line[i] in (" ", "\t"):
        i += 1
    return i >= length or raw_line[i] == "#"


def _parse_key_modifier(key, key_was_quoted):
    base_key = "" if key is None else key
    op = _OverrideOp.DEFAULT_MERGE
    if key_was_quoted or len(base_key) <= 1:
        return base_key, op
    if base_key.endswith("!"):
        return base_key[:-1], _OverrideOp.REPLACE
    if base_key.startswith("+"):
        return base_key[1:], _OverrideOp.PREPEND
    if base_key.endswith("+"):
        return base_key[:-1], _OverrideOp.APPEND
    return base_key, op


def split_top_level_blocks(yaml_text):
    blocks = []
    if not yaml_text:
        return blocks

    text = strip_bom(yaml_text)
    raw_lines = []
    pos = 0
    text_len = len(text)
    while pos < text_len:
        nl_idx = text.find("\n", pos)
        if nl_idx < 0:
            raw_lines.append(text[pos:])
            break
        raw_lines.append(text[pos : nl_idx + 1])
        pos = nl_idx + 1

    current = None
    current_buf = []

    for i, line in enumerate(raw_lines):
        no_nl = line.rstrip("\r\n")
        line_no = i + 1
        is_blank_or_comment = _is_blank_or_comment_line(no_nl)
        starts_top_key = False
        key = ""
        key_quoted = False
        key_quote_style = YamlQuoteStyle.NONE

        if not is_blank_or_comment and no_nl and no_nl[0] not in (" ", "\t", "-"):
            ok, k, kq, kqs, _rest = _try_split_mapping_line(no_nl, line_no)
            if ok:
                starts_top_key = True
                key, key_quoted, key_quote_style = k, kq, kqs
            elif no_nl in ("---", "..."):
                starts_top_key = False

        if starts_top_key:
            if current is not None:
                current.raw_text = "".join(current_buf)
                blocks.append(current)
            current = YamlTopLevelBlock(
                key=key,
                key_was_quoted=key_quoted,
                key_quote_style=key_quote_style,
                start_line=line_no,
                is_trivia_only=False,
            )
            current_buf = [line]
        else:
            if current is None:
                current = YamlTopLevelBlock(
                    key="",
                    start_line=line_no,
                    is_trivia_only=True,
                )
                current_buf = []
            current_buf.append(line)

    if current is not None:
        current.raw_text = "".join(current_buf)
        blocks.append(current)
    return blocks


def _strip_inline_comment(s, line_number):
    if not s:
        return ""
    in_single = False
    in_double = False
    i = 0
    length = len(s)
    while i < length:
        c = s[i]
        if in_single:
            if c == "'":
                if i + 1 < length and s[i + 1] == "'":
                    i += 1
                else:
                    in_single = False
        elif in_double:
            if c == "\\" and i + 1 < length:
                i += 1
            elif c == '"':
                in_double = False
        else:
            if c == "'":
                in_single = True
            elif c == '"':
                in_double = True
            elif c == "#" and (i == 0 or s[i - 1] in (" ", "\t")):
                return s[:i].rstrip()
        i += 1
    if in_single:
        raise YamlParseException(line_number, "Unclosed single-quoted string.")
    if in_double:
        raise YamlParseException(line_number, "Unclosed double-quoted string.")
    return s.rstrip()


def _parse_quoted_string(s, start_idx, line_number):
    quote = s[start_idx]
    style = YamlQuoteStyle.DOUBLE if quote == '"' else YamlQuoteStyle.SINGLE
    out = []
    closed = False
    i = start_idx + 1
    length = len(s)
    while i < length:
        c = s[i]
        if quote == '"':
            if c == "\\" and i + 1 < length:
                nxt = s[i + 1]
                if nxt == "n":
                    out.append("\n")
                elif nxt == "r":
                    out.append("\r")
                elif nxt == "t":
                    out.append("\t")
                elif nxt == "0":
                    out.append("\0")
                elif nxt == "u" and i + 5 < length:
                    hex_str = s[i + 2 : i + 6]
                    try:
                        code = int(hex_str, 16)
                        out.append(chr(code))
                        i += 4
                    except ValueError:
                        out.append("u")
                else:
                    out.append(nxt)
                i += 2
                continue
            if c == '"':
                closed = True
                i += 1
                break
            out.append(c)
            i += 1
        else:
            if c == "'":
                if i + 1 < length and s[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                closed = True
                i += 1
                break
            out.append(c)
            i += 1
    if not closed:
        raise YamlParseException(
            line_number,
            "Unclosed double-quoted string." if quote == '"' else "Unclosed single-quoted string.",
        )
    return "".join(out), i, style


def _try_split_mapping_line(trimmed, line_number):
    if not trimmed or trimmed[0] in ("#", "[", "{"):
        return False, "", False, YamlQuoteStyle.NONE, ""

    if trimmed[0] in ('"', "'"):
        parsed_key, after_quote, kqs = _parse_quoted_string(trimmed, 0, line_number)
        j = after_quote
        length = len(trimmed)
        while j < length and trimmed[j] in (" ", "\t"):
            j += 1
        if j >= length or trimmed[j] != ":":
            return False, "", False, YamlQuoteStyle.NONE, ""
        if j + 1 < length and trimmed[j + 1] not in (" ", "\t", "#"):
            return False, "", False, YamlQuoteStyle.NONE, ""
        value_part = trimmed[j + 1 :].strip() if j + 1 < length else ""
        return True, parsed_key, True, kqs, value_part

    if trimmed.startswith("- ") or trimmed == "-":
        return False, "", False, YamlQuoteStyle.NONE, ""

    in_single = False
    in_double = False
    i = 0
    length = len(trimmed)
    while i < length:
        c = trimmed[i]
        if in_single:
            if c == "'":
                if i + 1 < length and trimmed[i + 1] == "'":
                    i += 1
                else:
                    in_single = False
        elif in_double:
            if c == "\\" and i + 1 < length:
                i += 1
            elif c == '"':
                in_double = False
        else:
            if c == "'":
                in_single = True
            elif c == '"':
                in_double = True
            elif c == "#" and (i == 0 or trimmed[i - 1] in (" ", "\t")):
                return False, "", False, YamlQuoteStyle.NONE, ""
            elif c == ":" and (i + 1 == length or trimmed[i + 1] in (" ", "\t", "#")):
                if i == 0:
                    return False, "", False, YamlQuoteStyle.NONE, ""
                key = trimmed[:i].rstrip()
                value_part = trimmed[i + 1 :].strip() if i + 1 < length else ""
                return True, key, False, YamlQuoteStyle.NONE, value_part
        i += 1

    return False, "", False, YamlQuoteStyle.NONE, ""


def _tokenize_lines(yaml_text):
    normalized = _normalize_to_lf(yaml_text)
    result = []
    if not normalized:
        return result
    for idx, raw in enumerate(normalized.split("\n"), 1):
        if _is_blank_or_comment_line(raw):
            result.append(_LineInfo(idx, raw, 0, "", True))
            continue
        _check_no_tab_indent(raw, idx)
        indent = _count_leading_spaces(raw)
        trimmed = raw[indent:].rstrip()
        if indent == 0 and trimmed in ("---", "..."):
            result.append(_LineInfo(idx, raw, 0, "", True))
            continue
        result.append(_LineInfo(idx, raw, indent, trimmed, False))
    return result


def has_effective_override_content(override_yaml):
    if not override_yaml:
        return False
    normalized = _normalize_to_lf(override_yaml)
    for line in normalized.split("\n"):
        if not _is_blank_or_comment_line(line):
            return True
    return False


def parse_fragment(yaml_text):
    lines = _tokenize_lines(yaml_text)
    idx_ref = [0]
    _skip_trivia(lines, idx_ref)
    if idx_ref[0] >= len(lines):
        return YamlMapNode()
    node = _parse_node_at(lines, idx_ref, lines[idx_ref[0]].indent)
    _skip_trivia(lines, idx_ref)
    if idx_ref[0] < len(lines):
        cur = lines[idx_ref[0]]
        raise YamlParseException(cur.number, "Unexpected indentation or trailing content: " + cur.trimmed)
    return node


def parse_top_level_map(yaml_text):
    if not has_effective_override_content(yaml_text):
        return YamlMapNode()
    node = parse_fragment(yaml_text)
    if not isinstance(node, YamlMapNode):
        raise YamlParseException(1, "Top-level YAML must be a mapping (key: value).")
    return node


def _skip_trivia(lines, idx_ref):
    n = len(lines)
    while idx_ref[0] < n and lines[idx_ref[0]].is_blank_or_comment:
        idx_ref[0] += 1


def _parse_node_at(lines, idx_ref, _expected_indent):
    _skip_trivia(lines, idx_ref)
    if idx_ref[0] >= len(lines):
        return YamlScalarNode("", YamlQuoteStyle.NONE, True)

    cur = lines[idx_ref[0]]
    if cur.trimmed == "-" or cur.trimmed.startswith("- "):
        return _parse_sequence(lines, idx_ref, cur.indent)

    ok, _k, _kq, _kqs, _v = _try_split_mapping_line(cur.trimmed, cur.number)
    if ok:
        return _parse_mapping(lines, idx_ref, cur.indent)

    idx_ref[0] += 1
    return _parse_inline_value(cur.trimmed, cur.number)


def _parse_mapping(lines, idx_ref, base_indent):
    m = YamlMapNode()
    n = len(lines)
    while idx_ref[0] < n:
        _skip_trivia(lines, idx_ref)
        if idx_ref[0] >= n:
            break
        line = lines[idx_ref[0]]
        if line.indent < base_indent:
            break
        if line.indent > base_indent:
            raise YamlParseException(line.number, "Unexpected indentation.")

        ok, key, key_quoted, key_quote_style, rest = _try_split_mapping_line(line.trimmed, line.number)
        if not ok:
            raise YamlParseException(line.number, "Expected mapping entry 'key: value', got: " + line.trimmed)

        idx_ref[0] += 1
        stripped = _strip_inline_comment(rest, line.number).strip()

        if stripped in ("|", ">", "|-", ">-", "|+", ">+"):
            val_node = _parse_block_scalar(lines, idx_ref, base_indent, stripped[0] == "|", stripped.endswith("-"))
        elif not stripped:
            peek_ref = [idx_ref[0]]
            _skip_trivia(lines, peek_ref)
            peek = peek_ref[0]
            if peek < n and (
                lines[peek].indent > base_indent
                or (lines[peek].indent == base_indent and (lines[peek].trimmed == "-" or lines[peek].trimmed.startswith("- ")))
            ):
                idx_ref[0] = peek
                val_node = _parse_node_at(lines, idx_ref, lines[peek].indent)
            else:
                val_node = YamlScalarNode("", YamlQuoteStyle.NONE, True)
        else:
            if stripped.startswith(("[", "{")) and not _is_balanced_flow_collection(stripped):
                combined = stripped
                start_line = line.number
                while not _is_balanced_flow_collection(combined):
                    if idx_ref[0] >= n:
                        raise YamlParseException(start_line, "Unclosed flow collection.")
                    next_line = lines[idx_ref[0]]
                    idx_ref[0] += 1
                    if not next_line.is_blank_or_comment:
                        combined += " " + _strip_inline_comment(next_line.trimmed, next_line.number).strip()
                val_node = _parse_inline_value(combined, start_line)
            else:
                val_node = _parse_inline_value(stripped, line.number)

        m.entries.append(YamlMapEntry(key, val_node, key_quoted, key_quote_style))
    return m


def _parse_sequence(lines, idx_ref, base_indent):
    seq = YamlSeqNode()
    n = len(lines)
    while idx_ref[0] < n:
        _skip_trivia(lines, idx_ref)
        if idx_ref[0] >= n:
            break
        line = lines[idx_ref[0]]
        if line.indent < base_indent:
            break
        if line.indent > base_indent:
            raise YamlParseException(line.number, "Unexpected indentation inside sequence.")
        if line.trimmed != "-" and not line.trimmed.startswith("- "):
            break

        item_part = line.trimmed[1:].lstrip(" ") if len(line.trimmed) > 1 else ""
        item_content_indent = line.indent + 2
        idx_ref[0] += 1

        stripped = _strip_inline_comment(item_part, line.number).strip()
        if not stripped:
            peek_ref = [idx_ref[0]]
            _skip_trivia(lines, peek_ref)
            peek = peek_ref[0]
            if peek < n and lines[peek].indent > base_indent:
                idx_ref[0] = peek
                seq.items.append(_parse_node_at(lines, idx_ref, lines[peek].indent))
            else:
                seq.items.append(YamlScalarNode("", YamlQuoteStyle.NONE, True))
            continue

        ok, m_key, m_kq, m_kqs, m_rest = _try_split_mapping_line(stripped, line.number)
        if ok:
            item_map = YamlMapNode()
            m_stripped = _strip_inline_comment(m_rest, line.number).strip()
            if not m_stripped:
                peek_ref = [idx_ref[0]]
                _skip_trivia(lines, peek_ref)
                peek = peek_ref[0]
                if peek < n and lines[peek].indent > item_content_indent:
                    idx_ref[0] = peek
                    first_val = _parse_node_at(lines, idx_ref, lines[peek].indent)
                else:
                    first_val = YamlScalarNode("", YamlQuoteStyle.NONE, True)
            else:
                first_val = _parse_inline_value(m_stripped, line.number)
            item_map.entries.append(YamlMapEntry(m_key, first_val, m_kq, m_kqs))

            next_peek_ref = [idx_ref[0]]
            _skip_trivia(lines, next_peek_ref)
            next_peek = next_peek_ref[0]
            if next_peek < n and lines[next_peek].indent >= item_content_indent:
                sub_indent = lines[next_peek].indent
                if sub_indent == item_content_indent:
                    idx_ref[0] = next_peek
                    extra = _parse_mapping(lines, idx_ref, sub_indent)
                    item_map.entries.extend(extra.entries)
            seq.items.append(item_map)
        else:
            seq.items.append(_parse_inline_value(stripped, line.number))
    return seq


def _parse_block_scalar(lines, idx_ref, parent_indent, literal, strip_chomp):
    content_indent = -1
    collected = []
    n = len(lines)
    while idx_ref[0] < n:
        line = lines[idx_ref[0]]
        if not line.raw.strip():
            collected.append("")
            idx_ref[0] += 1
            continue
        raw_indent = _count_leading_spaces(line.raw)
        if raw_indent <= parent_indent:
            break
        if content_indent < 0:
            content_indent = raw_indent
        piece = line.raw[content_indent:] if len(line.raw) >= content_indent else line.raw.lstrip(" ")
        collected.append(piece)
        idx_ref[0] += 1
    while strip_chomp and collected and collected[-1] == "":
        collected.pop()
    joined = ("\n" if literal else " ").join(collected)
    return YamlScalarNode(joined, YamlQuoteStyle.DOUBLE, False)


def _is_balanced_flow_collection(text):
    depth = 0
    in_single = False
    in_double = False
    i = 0
    length = len(text)
    while i < length:
        c = text[i]
        if in_single:
            if c == "'":
                if i + 1 < length and text[i + 1] == "'":
                    i += 1
                else:
                    in_single = False
        elif in_double:
            if c == "\\" and i + 1 < length:
                i += 1
            elif c == '"':
                in_double = False
        else:
            if c == "'":
                in_single = True
            elif c == '"':
                in_double = True
            elif c in ("[", "{"):
                depth += 1
            elif c in ("]", "}"):
                depth -= 1
                if depth < 0:
                    return False
        i += 1
    return not in_single and not in_double and depth == 0


def _parse_inline_value(v_or_raw, line_number):
    s = (v_or_raw or "").strip()
    if not s:
        return YamlScalarNode("", YamlQuoteStyle.NONE, True)
    if s == "~" or s.lower() == "null":
        return YamlScalarNode(s, YamlQuoteStyle.NONE, True)
    if s[0] == "[":
        return _parse_flow_sequence(s, line_number)
    if s[0] == "{":
        return _parse_flow_mapping(s, line_number)
    if s[0] in ('"', "'"):
        val, end_idx, style = _parse_quoted_string(s, 0, line_number)
        tail = _strip_inline_comment(s[end_idx:], line_number).strip()
        if tail:
            raise YamlParseException(line_number, "Unexpected trailing characters after quoted scalar: " + tail)
        return YamlScalarNode(val, style, False)
    return YamlScalarNode(s, YamlQuoteStyle.NONE, False)


def _split_flow_elements(inner, line_number):
    items = []
    if not inner or not inner.strip():
        return items
    depth = 0
    in_single = False
    in_double = False
    start = 0
    i = 0
    length = len(inner)
    while i < length:
        c = inner[i]
        if in_single:
            if c == "'":
                if i + 1 < length and inner[i + 1] == "'":
                    i += 1
                else:
                    in_single = False
        elif in_double:
            if c == "\\" and i + 1 < length:
                i += 1
            elif c == '"':
                in_double = False
        else:
            if c == "'":
                in_single = True
            elif c == '"':
                in_double = True
            elif c in ("[", "{"):
                depth += 1
            elif c in ("]", "}"):
                depth -= 1
                if depth < 0:
                    raise YamlParseException(line_number, "Mismatched closing bracket in flow collection.")
            elif c == "," and depth == 0:
                part = inner[start:i].strip()
                if part:
                    items.append(part)
                start = i + 1
        i += 1
    if in_single:
        raise YamlParseException(line_number, "Unclosed single-quoted string in flow collection.")
    if in_double:
        raise YamlParseException(line_number, "Unclosed double-quoted string in flow collection.")
    if depth != 0:
        raise YamlParseException(line_number, "Unclosed flow collection.")
    last = inner[start:].strip()
    if last:
        items.append(last)
    return items


def _parse_flow_sequence(s, line_number):
    if len(s) < 2 or s[-1] != "]":
        raise YamlParseException(line_number, "Unclosed flow sequence '['.")
    parts = _split_flow_elements(s[1:-1], line_number)
    seq = YamlSeqNode()
    for p in parts:
        seq.items.append(_parse_inline_value(p, line_number))
    return seq


def _parse_flow_mapping(s, line_number):
    if len(s) < 2 or s[-1] != "}":
        raise YamlParseException(line_number, "Unclosed flow mapping '{'.")
    parts = _split_flow_elements(s[1:-1], line_number)
    m = YamlMapNode()
    for p in parts:
        ok, key, kq, kqs, rest = _try_split_mapping_line(p, line_number)
        if not ok:
            raise YamlParseException(line_number, "Invalid flow mapping entry: " + p)
        m.entries.append(YamlMapEntry(key, _parse_inline_value(rest, line_number), kq, kqs))
    return m


def _escape_double_quoted(val):
    return (
        ("" if val is None else str(val))
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


def _needs_quoting_for_scalar(val):
    if not val:
        return True
    if val[0] in (" ", "\t") or val[-1] in (" ", "\t"):
        return True
    if "\n" in val or "\r" in val:
        return True
    first = val[0]
    if first in "!&*?[]{},#'\"%@`|>" or first == "|":
        return True
    if first in ("-", "+", ":") and (len(val) == 1 or val[1] in (" ", "\t", ".")):
        return True
    if ": " in val or val.endswith(":"):
        return True
    if " #" in val or "\t#" in val:
        return True
    return False


def _needs_quoting_for_key(key):
    if not key:
        return True
    if "," in key or ":" in key:
        return True
    if key[0] in "+!*&@#?-[]{}'\"%|>":
        return True
    if key.endswith("!") or key.endswith("+"):
        return True
    return " " in key or "\t" in key


def _format_scalar(node):
    if node is None:
        return "null"
    if node.is_explicit_null:
        return "" if not node.value else node.value
    if node.quote_style == YamlQuoteStyle.DOUBLE:
        return '"' + _escape_double_quoted(node.value) + '"'
    if node.quote_style == YamlQuoteStyle.SINGLE:
        if "\n" not in node.value and "\r" not in node.value:
            return "'" + node.value.replace("'", "''") + "'"
        return '"' + _escape_double_quoted(node.value) + '"'
    if _needs_quoting_for_scalar(node.value):
        return '"' + _escape_double_quoted(node.value) + '"'
    return node.value


def _format_key(key, key_was_quoted, style):
    if key_was_quoted or _needs_quoting_for_key(key):
        if style == YamlQuoteStyle.SINGLE and "\n" not in key and "\r" not in key:
            return "'" + key.replace("'", "''") + "'"
        return '"' + _escape_double_quoted(key) + '"'
    return key


def serialize_node(node, newline="\n"):
    buf = []
    _write_node(buf, node, 0, newline)
    return "".join(buf)


def serialize_node_as_block_yaml(node, newline="\n"):
    return serialize_node(node, newline)


def serialize_entry(key, key_was_quoted, key_quote_style, value, newline="\n"):
    buf = []
    _write_map_entry(buf, key, key_was_quoted, key_quote_style, value, 0, newline)
    return "".join(buf)


def _write_node(buf, node, indent, nl):
    pad = " " * indent
    if isinstance(node, YamlScalarNode):
        buf.append(pad)
        buf.append(_format_scalar(node))
        buf.append(nl)
        return
    if isinstance(node, YamlMapNode):
        if not node.entries:
            buf.append(pad)
            buf.append("{}")
            buf.append(nl)
            return
        for e in node.entries:
            _write_map_entry(buf, e.key, e.key_was_quoted, e.key_quote_style, e.value, indent, nl)
        return
    if isinstance(node, YamlSeqNode):
        if not node.items:
            buf.append(pad)
            buf.append("[]")
            buf.append(nl)
            return
        for item in node.items:
            _write_seq_item(buf, item, indent, nl)


def _write_map_entry(buf, key, key_was_quoted, key_quote_style, value, indent, nl):
    buf.append(" " * indent)
    buf.append(_format_key(key, key_was_quoted, key_quote_style))
    buf.append(":")
    if isinstance(value, YamlScalarNode):
        f = _format_scalar(value)
        if f:
            buf.append(" ")
            buf.append(f)
        buf.append(nl)
        return
    if isinstance(value, YamlMapNode):
        if not value.entries:
            buf.append(" {}")
            buf.append(nl)
        else:
            buf.append(nl)
            _write_node(buf, value, indent + 2, nl)
        return
    if isinstance(value, YamlSeqNode):
        if not value.items:
            buf.append(" []")
            buf.append(nl)
        else:
            buf.append(nl)
            _write_node(buf, value, indent + 2, nl)
        return
    buf.append(nl)


def _write_seq_item(buf, item, indent, nl):
    pad = " " * indent
    buf.append(pad)
    if isinstance(item, YamlScalarNode):
        f = _format_scalar(item)
        buf.append(("- " + f) if f else "-")
        buf.append(nl)
        return
    if isinstance(item, YamlMapNode) and item.entries:
        first = item.entries[0]
        buf.append("- ")
        first_buf = []
        _write_map_entry(first_buf, first.key, first.key_was_quoted, first.key_quote_style, first.value, 0, nl)
        lines = "".join(first_buf).split(nl)
        buf.append(lines[0])
        buf.append(nl)
        sub_pad = " " * (indent + 2)
        for li in range(1, len(lines)):
            if li == len(lines) - 1 and not lines[li]:
                continue
            buf.append(sub_pad)
            buf.append(lines[li])
            buf.append(nl)
        for e in item.entries[1:]:
            _write_map_entry(buf, e.key, e.key_was_quoted, e.key_quote_style, e.value, indent + 2, nl)
        return
    buf.append("-")
    buf.append(nl)
    _write_node(buf, item, indent + 2, nl)


def _apply_override_operation(existing, incoming, op):
    if incoming is None:
        return existing
    if op == _OverrideOp.REPLACE:
        return incoming.clone()
    if op == _OverrideOp.PREPEND:
        if not isinstance(incoming, YamlSeqNode):
            return incoming.clone()
        res = YamlSeqNode()
        res.items = [it.clone() for it in incoming.items]
        if isinstance(existing, YamlSeqNode):
            res.items.extend(it.clone() for it in existing.items)
        return res
    if op == _OverrideOp.APPEND:
        if not isinstance(incoming, YamlSeqNode):
            return incoming.clone()
        res = YamlSeqNode()
        if isinstance(existing, YamlSeqNode):
            res.items = [it.clone() for it in existing.items]
        res.items.extend(it.clone() for it in incoming.items)
        return res
    if isinstance(existing, YamlMapNode) and isinstance(incoming, YamlMapNode):
        return _merge_map_nodes(existing, incoming)
    return incoming.clone()


def _merge_map_nodes(base_map, override_map):
    result = base_map.clone()
    for ov_entry in override_map.entries:
        base_key, op = _parse_key_modifier(ov_entry.key, ov_entry.key_was_quoted)
        existing_idx = result.index_of_key(base_key)
        existing_val = result.entries[existing_idx].value if existing_idx >= 0 else None
        merged = _apply_override_operation(existing_val, ov_entry.value, op)
        if existing_idx >= 0:
            result.entries[existing_idx].value = merged
            if ov_entry.key_was_quoted:
                result.entries[existing_idx].key_was_quoted = True
                result.entries[existing_idx].key_quote_style = ov_entry.key_quote_style
        else:
            result.entries.append(YamlMapEntry(base_key, merged, ov_entry.key_was_quoted, ov_entry.key_quote_style))
    return result


def _is_match_rule_node(node):
    if not isinstance(node, YamlScalarNode) or not node.value:
        return False
    s = node.value.strip().upper()
    return s.startswith("MATCH,") or s == "MATCH"


def _apply_rules_append_before_match(existing, incoming):
    res = YamlSeqNode()
    match_idx = -1
    if existing is not None:
        for i in range(len(existing.items) - 1, -1, -1):
            if _is_match_rule_node(existing.items[i]):
                match_idx = i
                break
    if existing is None or match_idx < 0:
        if existing is not None:
            res.items.extend(it.clone() for it in existing.items)
        res.items.extend(it.clone() for it in incoming.items)
        return res
    res.items.extend(existing.items[i].clone() for i in range(match_idx))
    res.items.extend(it.clone() for it in incoming.items)
    res.items.extend(existing.items[i].clone() for i in range(match_idx, len(existing.items)))
    return res


def _apply_rules_override_operation(existing, incoming, op):
    if incoming is None:
        return existing
    if op == _OverrideOp.APPEND and isinstance(incoming, YamlSeqNode):
        return _apply_rules_append_before_match(existing if isinstance(existing, YamlSeqNode) else None, incoming)
    return _apply_override_operation(existing, incoming, op)


def extract_top_level_block_raw(base_yaml, key_name):
    if not base_yaml or not key_name:
        return ""
    for b in split_top_level_blocks(base_yaml):
        if not b.is_trivia_only and not b.key_was_quoted and b.key == key_name:
            return b.raw_text.rstrip("\r\n")
    return ""


def are_yaml_blocks_equivalent(a, b):
    na = _normalize_to_lf(a or "").strip("\n")
    nb = _normalize_to_lf(b or "").strip("\n")
    return na == nb


def validate_override_part(part_name, content):
    part = (part_name or "").strip().lower()
    if not has_effective_override_content(content):
        return
    m = parse_top_level_map(content)

    if part == "ports":
        for e in m.entries:
            base_key, _op = _parse_key_modifier(e.key, e.key_was_quoted)
            if e.key_was_quoted or base_key not in _PORT_KEY_SET:
                raise YamlParseException(
                    1,
                    "ports.yaml 仅允许端口与控制接口字段（mixed-port / redir-port / tproxy-port / external-controller / secret）。\n"
                    "Only port and controller keys are allowed in ports.yaml.",
                )
        return

    if part in ("dns", "sniffer", "hosts"):
        for e in m.entries:
            base_key, op = _parse_key_modifier(e.key, e.key_was_quoted)
            if e.key_was_quoted or base_key != part:
                raise YamlParseException(
                    1,
                    f"此编辑器仅允许整块覆写 '{part}:'。\nOnly the '{part}:' block is allowed in this editor.",
                )
            if op in (_OverrideOp.PREPEND, _OverrideOp.APPEND):
                raise YamlParseException(
                    1,
                    f"'{part}' 块采用整块直接覆盖，不支持 +{part} 或 {part}+ 修饰符。\n"
                    f"The '{part}' block uses whole-block replacement and does not accept '+' modifiers.",
                )
        return

    if part == "rules":
        for e in m.entries:
            base_key, _op = _parse_key_modifier(e.key, e.key_was_quoted)
            if e.key_was_quoted or base_key != "rules":
                raise YamlParseException(
                    1,
                    "此编辑器仅允许修改 'rules'（支持 +rules:、rules+:、rules:）。\n"
                    "Only 'rules' entries (+rules:, rules+:, rules:) are allowed in this editor.",
                )
        return

    if part == "nodes":
        for e in m.entries:
            base_key, _op = _parse_key_modifier(e.key, e.key_was_quoted)
            if e.key_was_quoted or base_key != "proxies":
                raise YamlParseException(
                    1,
                    "nodes.yaml 仅允许包含 'proxies:' 节点列表。\nOnly 'proxies:' sequence is allowed in nodes.yaml.",
                )
            if not isinstance(e.value, YamlSeqNode):
                raise YamlParseException(1, "'proxies:' must be a YAML sequence.")
            for item in e.value.items:
                if not isinstance(item, YamlMapNode):
                    raise YamlParseException(1, "Each item in 'proxies:' must be a YAML mapping.")
                n_sc = item.get_value("name")
                t_sc = item.get_value("type")
                if (
                    not isinstance(n_sc, YamlScalarNode)
                    or not n_sc.value.strip()
                    or not isinstance(t_sc, YamlScalarNode)
                    or not t_sc.value.strip()
                ):
                    raise YamlParseException(1, "Every custom node must define non-empty 'name' and 'type'.")
        return

    raise ValueError(f"Unknown override part: {part_name}")


def _strip_top_level_bang_from_block(raw_block, key_name, nl):
    normalized = _normalize_to_lf(raw_block or "").rstrip("\n")
    lines = normalized.split("\n")
    pat = re.compile("^" + re.escape(key_name) + r"!([ \t]*:.*)$")
    for i, ln in enumerate(lines):
        if _is_blank_or_comment_line(ln):
            continue
        m = pat.match(ln)
        if m:
            lines[i] = key_name + m.group(1)
        break
    return nl.join(lines) + nl


def _get_map_scalar_value(m, key):
    if m is None:
        return ""
    sc = m.get_value(key)
    if not isinstance(sc, YamlScalarNode) or sc.is_explicit_null:
        return ""
    return (sc.value or "").strip()


def _format_sequence_item_name(name):
    return _format_scalar(YamlScalarNode("" if name is None else str(name), YamlQuoteStyle.NONE, False))


def _inject_nodes_into_proxy_groups_anchor_block(raw_block, node_names, nl):
    if not raw_block or not node_names:
        return raw_block
    normalized = _normalize_to_lf(raw_block)
    trailing_nl = normalized.endswith("\n")
    if trailing_nl:
        normalized = normalized[:-1]
    lines = normalized.split("\n")

    proxies_line_idx = -1
    proxies_indent = -1
    for i, raw in enumerate(lines):
        trimmed = raw.lstrip(" ")
        indent = len(raw) - len(trimmed)
        if trimmed.startswith("proxies:") and indent > 0:
            proxies_line_idx = i
            proxies_indent = indent
            break
    if proxies_line_idx < 0:
        return raw_block

    list_end = proxies_line_idx + 1
    item_indent = proxies_indent + 2
    existing_items = set()
    insert_idx = -1

    for i in range(proxies_line_idx + 1, len(lines)):
        raw = lines[i]
        if _is_blank_or_comment_line(raw):
            list_end = i + 1
            continue
        indent = _count_leading_spaces(raw)
        trimmed = raw[indent:].strip()
        if indent <= proxies_indent:
            break
        if trimmed.startswith("- "):
            item_indent = indent
            item_name = trimmed[2:].strip().strip("\"'")
            existing_items.add(item_name.lower())
            if item_name.lower() == "main proxy":
                insert_idx = i + 1
            list_end = i + 1
        else:
            break

    if insert_idx < 0:
        insert_idx = list_end
    pad = " " * item_indent
    added_offset = 0
    for nm in node_names:
        if nm.lower() in existing_items:
            continue
        lines.insert(insert_idx + added_offset, f"{pad}- {_format_sequence_item_name(nm)}")
        existing_items.add(nm.lower())
        added_offset += 1

    res = nl.join(lines)
    return (res + nl) if trailing_nl else res


def _inject_nodes_and_relay_into_proxy_groups_block(raw_block, node_names, direct_node_names, need_chain_relay, nl):
    if not raw_block:
        return raw_block
    normalized = _normalize_to_lf(raw_block)
    trailing_nl = normalized.endswith("\n")
    if trailing_nl:
        normalized = normalized[:-1]
    lines = normalized.split("\n")

    visible_groups = {}  # lower -> canonical name
    has_chain_relay = False
    chain_relay_start = -1
    chain_relay_end = -1
    group_indent = 2
    main_group_start = -1
    main_group_end = -1
    cur_group_name = ""
    cur_hidden = False
    cur_start = -1

    for i in range(1, len(lines)):
        raw = lines[i]
        if _is_blank_or_comment_line(raw):
            continue
        indent = _count_leading_spaces(raw)
        trimmed = raw[indent:].strip()

        if _GROUP_NAME_HDR_RE.match(trimmed):
            if cur_group_name:
                if not cur_hidden:
                    visible_groups.setdefault(cur_group_name.lower(), cur_group_name)
                low_cur = cur_group_name.lower()
                if low_cur == "main proxy":
                    main_group_start, main_group_end = cur_start, i
                if low_cur == "chain-relay":
                    chain_relay_start, chain_relay_end = cur_start, i
            group_indent = indent
            cur_start = i
            cur_hidden = False
            m = _GROUP_NAME_VAL_RE.match(trimmed)
            cur_group_name = m.group(1).strip().strip("\"'") if m else ""
            if cur_group_name.lower() == "chain-relay":
                has_chain_relay = True
        elif cur_group_name and indent > group_indent:
            if _HIDDEN_TRUE_RE.match(trimmed):
                cur_hidden = True

    if cur_group_name:
        if not cur_hidden:
            visible_groups.setdefault(cur_group_name.lower(), cur_group_name)
        low_cur = cur_group_name.lower()
        if low_cur == "main proxy":
            main_group_start, main_group_end = cur_start, len(lines)
        if low_cur == "chain-relay":
            chain_relay_start, chain_relay_end = cur_start, len(lines)

    # 1. Insert enabled custom node names into Main Proxy group's proxies: list (before 🌐 Direct / DIRECT)
    inserted_into_main = 0
    if main_group_start >= 0 and node_names:
        px_header_idx = -1
        px_indent = -1
        for i in range(main_group_start + 1, main_group_end):
            raw = lines[i]
            if _is_blank_or_comment_line(raw):
                continue
            indent = _count_leading_spaces(raw)
            trimmed = raw[indent:].strip()
            if indent > group_indent and trimmed.startswith("proxies:"):
                px_header_idx = i
                px_indent = indent
                break

        if px_header_idx >= 0:
            item_indent = px_indent + 2
            direct_idx = -1
            list_end = px_header_idx + 1
            existing = set()

            for i in range(px_header_idx + 1, main_group_end):
                raw = lines[i]
                if _is_blank_or_comment_line(raw):
                    list_end = i + 1
                    continue
                indent = _count_leading_spaces(raw)
                trimmed = raw[indent:].strip()
                if indent < px_indent or (indent == px_indent and not trimmed.startswith("- ")):
                    break
                if trimmed.startswith("- "):
                    item_indent = indent
                    item_val = trimmed[2:].strip().strip("\"'")
                    existing.add(item_val.lower())
                    if item_val.lower() in ("🌐 direct", "direct"):
                        direct_idx = i
                    list_end = i + 1
                elif trimmed.startswith("#"):
                    list_end = i + 1
                else:
                    break

            insert_at = direct_idx if direct_idx >= 0 else list_end
            pad = " " * item_indent
            for nm in node_names:
                if nm.lower() in existing:
                    continue
                lines.insert(insert_at + inserted_into_main, f"{pad}- {_format_sequence_item_name(nm)}")
                existing.add(nm.lower())
                inserted_into_main += 1

    # 2. Strictly insert, incrementally sync, or strip Chain-Relay based on need_chain_relay
    if not need_chain_relay and has_chain_relay and chain_relay_start >= 0 and chain_relay_end > chain_relay_start:
        remove_start = chain_relay_start + (inserted_into_main if (main_group_start >= 0 and chain_relay_start > main_group_start) else 0)
        remove_count = chain_relay_end - chain_relay_start
        if 0 <= remove_start and remove_start + remove_count <= len(lines):
            del lines[remove_start : remove_start + remove_count]
    elif need_chain_relay and has_chain_relay and chain_relay_start >= 0 and chain_relay_end > chain_relay_start and direct_node_names:
        cr_shift = inserted_into_main if (main_group_start >= 0 and chain_relay_start > main_group_start) else 0
        cr_start = chain_relay_start + cr_shift
        cr_end = min(chain_relay_end + cr_shift, len(lines))
        cr_px_idx = -1
        cr_px_indent = -1
        for i in range(cr_start + 1, cr_end):
            raw = lines[i]
            if _is_blank_or_comment_line(raw):
                continue
            indent = _count_leading_spaces(raw)
            trimmed = raw[indent:].strip()
            if indent > group_indent and trimmed.startswith("proxies:"):
                cr_px_idx = i
                cr_px_indent = indent
                break
        if cr_px_idx >= 0:
            relay_item_indent = cr_px_indent + 2
            relay_direct_idx = -1
            relay_list_end = cr_px_idx + 1
            existing_relay = set()

            for i in range(cr_px_idx + 1, cr_end):
                raw = lines[i]
                if _is_blank_or_comment_line(raw):
                    relay_list_end = i + 1
                    continue
                indent = _count_leading_spaces(raw)
                trimmed = raw[indent:].strip()
                if indent < cr_px_indent or (indent == cr_px_indent and not trimmed.startswith("- ")):
                    break
                if trimmed.startswith("- "):
                    relay_item_indent = indent
                    item_val = trimmed[2:].strip().strip("\"'")
                    existing_relay.add(item_val.lower())
                    if item_val.lower() in ("🌐 direct", "direct"):
                        relay_direct_idx = i
                    relay_list_end = i + 1
                elif trimmed.startswith("#"):
                    relay_list_end = i + 1
                else:
                    break

            relay_insert_at = relay_direct_idx if relay_direct_idx >= 0 else relay_list_end
            inserted_into_relay = 0
            relay_pad = " " * relay_item_indent
            for dn in direct_node_names:
                if not dn or not dn.strip() or dn.lower() in existing_relay:
                    continue
                lines.insert(relay_insert_at + inserted_into_relay, f"{relay_pad}- {_format_sequence_item_name(dn)}")
                existing_relay.add(dn.lower())
                inserted_into_relay += 1
    elif need_chain_relay and not has_chain_relay:
        candidates = (
            "Main-HK", "Back-HK", "Extra-HK",
            "Main-JP", "Back-JP", "Extra-JP",
            "Main-SG", "Back-SG", "Extra-SG",
            "Main-US", "Back-US", "Extra-US",
            "Auto", "HK", "JP", "SG", "US", "TW", "KR", "Others",
        )
        relay_proxies = []
        relay_seen = set()
        for c in candidates:
            low_c = c.lower()
            if low_c in visible_groups and low_c not in relay_seen:
                relay_seen.add(low_c)
                relay_proxies.append(c)
        if direct_node_names:
            for dn in direct_node_names:
                if dn and dn.strip() and dn.lower() not in relay_seen:
                    relay_seen.add(dn.lower())
                    relay_proxies.append(dn)
        fallback_direct = "🌐 Direct" if "🌐 direct" in visible_groups else "DIRECT"
        if fallback_direct.lower() not in relay_seen:
            relay_seen.add(fallback_direct.lower())
            relay_proxies.append(fallback_direct)

        g_pad = " " * group_indent
        f_pad = " " * (group_indent + 2)
        i_pad = " " * (group_indent + 4)
        relay_lines = [
            f"{g_pad}- name: Chain-Relay",
            f'{f_pad}icon: "https://api.iconify.design/mdi/transit-connection-variant.svg?color=%2310B981"',
            f"{f_pad}type: select",
            f"{f_pad}proxies:",
        ] + [f"{i_pad}- {_format_sequence_item_name(rp)}" for rp in relay_proxies]

        insert_group_at = (main_group_end + inserted_into_main) if main_group_end >= 0 else len(lines)
        for idx_r, rl in enumerate(relay_lines):
            lines.insert(insert_group_at + idx_r, rl)

    res = nl.join(lines)
    return (res + nl) if trailing_nl else res


def assemble_runtime_yaml(base_yaml, ports_yaml="", dns_yaml="", sniffer_yaml="", hosts_yaml="", rules_yaml="", nodes_yaml=""):
    if base_yaml is None:
        base_yaml = ""
    has_ports = has_effective_override_content(ports_yaml)
    has_dns = has_effective_override_content(dns_yaml)
    has_sniffer = has_effective_override_content(sniffer_yaml)
    has_hosts = has_effective_override_content(hosts_yaml)
    has_rules = has_effective_override_content(rules_yaml)
    has_nodes = has_effective_override_content(nodes_yaml)

    if not any((has_ports, has_dns, has_sniffer, has_hosts, has_rules, has_nodes)) and "chain-relay" not in base_yaml.lower():
        return strip_bom(base_yaml)

    if has_ports:
        validate_override_part("ports", ports_yaml)
    if has_dns:
        validate_override_part("dns", dns_yaml)
    if has_sniffer:
        validate_override_part("sniffer", sniffer_yaml)
    if has_hosts:
        validate_override_part("hosts", hosts_yaml)
    if has_rules:
        validate_override_part("rules", rules_yaml)
    if has_nodes:
        validate_override_part("nodes", nodes_yaml)

    nl = detect_line_ending(base_yaml)
    base_blocks = split_top_level_blocks(base_yaml)
    block_index_by_key = {}
    for i, b in enumerate(base_blocks):
        if not b.is_trivia_only and b.key not in block_index_by_key:
            block_index_by_key[b.key] = i

    raw_replacements = {}
    appended_raw_keys = []

    if has_ports:
        ports_map = parse_top_level_map(ports_yaml)
        for e in ports_map.entries:
            base_key, _op = _parse_key_modifier(e.key, e.key_was_quoted)
            serialized = serialize_entry(base_key, False, YamlQuoteStyle.NONE, e.value, nl)
            if base_key not in block_index_by_key and base_key not in raw_replacements:
                appended_raw_keys.append(base_key)
            raw_replacements[base_key] = serialized

    for sec_key, sec_content in (
        ("dns", dns_yaml if has_dns else ""),
        ("sniffer", sniffer_yaml if has_sniffer else ""),
        ("hosts", hosts_yaml if has_hosts else ""),
    ):
        if not sec_content:
            continue
        cleaned_block = _strip_top_level_bang_from_block(sec_content, sec_key, nl)
        if sec_key not in block_index_by_key and sec_key not in raw_replacements:
            appended_raw_keys.append(sec_key)
        raw_replacements[sec_key] = cleaned_block

    if has_rules:
        rules_ov_map = parse_top_level_map(rules_yaml)
        current_rules = None
        if "rules" in block_index_by_key:
            parsed_base_rules = parse_top_level_map(base_blocks[block_index_by_key["rules"]].raw_text)
            current_rules = parsed_base_rules.get_value("rules")
        for e in rules_ov_map.entries:
            _bk, op = _parse_key_modifier(e.key, e.key_was_quoted)
            current_rules = _apply_rules_override_operation(current_rules, e.value, op)
        serialized_rules = serialize_entry("rules", False, YamlQuoteStyle.NONE, current_rules, nl)
        if "rules" not in block_index_by_key and "rules" not in raw_replacements:
            appended_raw_keys.append("rules")
        raw_replacements["rules"] = serialized_rules

    if has_nodes:
        nodes_ov_map = parse_top_level_map(nodes_yaml)
        inc_seq = nodes_ov_map.get_value("proxies")
        inc_nodes = []
        inc_names = []
        inc_name_set = set()
        relay_entry_names = []
        relay_entry_name_set = set()
        need_chain_relay = False

        if isinstance(inc_seq, YamlSeqNode) and inc_seq.items:
            for m in inc_seq.items:
                if not isinstance(m, YamlMapNode):
                    continue
                if _get_map_scalar_value(m, "x-dekisugi-disabled").lower() in ("true", "1", "yes", "on"):
                    continue
                is_relay_entry = _get_map_scalar_value(m, "x-dekisugi-relay-entry").lower() in ("true", "1", "yes", "on")
                nm = _get_map_scalar_value(m, "name")
                if not nm:
                    continue
                clean_node = m.clone()
                clean_node.remove_key("x-dekisugi-disabled")
                clean_node.remove_key("x-dekisugi-relay-entry")
                inc_nodes.append(clean_node)
                low_nm = nm.lower()
                if low_nm not in inc_name_set:
                    inc_name_set.add(low_nm)
                    inc_names.append(nm)
                dialer = _get_map_scalar_value(clean_node, "dialer-proxy")
                if not dialer:
                    if is_relay_entry and low_nm not in relay_entry_name_set:
                        relay_entry_name_set.add(low_nm)
                        relay_entry_names.append(nm)
                elif dialer.lower() == "chain-relay":
                    need_chain_relay = True

        base_needs_chain_relay = False
        base_seq_check = None
        if "proxies" in block_index_by_key:
            parsed_base_proxies = parse_top_level_map(base_blocks[block_index_by_key["proxies"]].raw_text)
            maybe_seq = parsed_base_proxies.get_value("proxies")
            if isinstance(maybe_seq, YamlSeqNode):
                base_seq_check = maybe_seq
                for base_map in base_seq_check.items:
                    if not isinstance(base_map, YamlMapNode):
                        continue
                    b_name = _get_map_scalar_value(base_map, "name")
                    if b_name and b_name.lower() in inc_name_set:
                        continue
                    if _get_map_scalar_value(base_map, "dialer-proxy").lower() == "chain-relay":
                        base_needs_chain_relay = True
                        break

        final_need_chain_relay = need_chain_relay or base_needs_chain_relay
        if inc_nodes:
            merged_proxies = YamlSeqNode()
            if base_seq_check is not None:
                for base_item in base_seq_check.items:
                    if isinstance(base_item, YamlMapNode):
                        b_name = _get_map_scalar_value(base_item, "name")
                        if b_name and b_name.lower() in inc_name_set:
                            continue
                    merged_proxies.items.append(base_item.clone())
            for node in inc_nodes:
                merged_proxies.items.append(node.clone())
            serialized_proxies = serialize_entry("proxies", False, YamlQuoteStyle.NONE, merged_proxies, nl)
            if "proxies" not in block_index_by_key and "proxies" not in raw_replacements:
                appended_raw_keys.append("proxies")
            raw_replacements["proxies"] = serialized_proxies

            if "proxy_groups" in block_index_by_key:
                raw_replacements["proxy_groups"] = _inject_nodes_into_proxy_groups_anchor_block(
                    base_blocks[block_index_by_key["proxy_groups"]].raw_text, inc_names, nl
                )
            if "proxy-groups" in block_index_by_key:
                raw_replacements["proxy-groups"] = _inject_nodes_and_relay_into_proxy_groups_block(
                    base_blocks[block_index_by_key["proxy-groups"]].raw_text,
                    inc_names,
                    relay_entry_names,
                    final_need_chain_relay,
                    nl,
                )
        elif "proxy-groups" in block_index_by_key and not final_need_chain_relay:
            raw_replacements["proxy-groups"] = _inject_nodes_and_relay_into_proxy_groups_block(
                base_blocks[block_index_by_key["proxy-groups"]].raw_text, [], [], False, nl
            )
    elif "proxy-groups" in block_index_by_key:
        base_needs_chain_relay = False
        if "proxies" in block_index_by_key:
            parsed_base_proxies = parse_top_level_map(base_blocks[block_index_by_key["proxies"]].raw_text)
            base_seq_check = parsed_base_proxies.get_value("proxies")
            if isinstance(base_seq_check, YamlSeqNode):
                for base_map in base_seq_check.items:
                    if isinstance(base_map, YamlMapNode) and _get_map_scalar_value(base_map, "dialer-proxy").lower() == "chain-relay":
                        base_needs_chain_relay = True
                        break
        if not base_needs_chain_relay:
            base_groups_raw = base_blocks[block_index_by_key["proxy-groups"]].raw_text
            if "chain-relay" in base_groups_raw.lower():
                raw_replacements["proxy-groups"] = _inject_nodes_and_relay_into_proxy_groups_block(
                    base_groups_raw, [], [], False, nl
                )

    out = []
    for b in base_blocks:
        if not b.is_trivia_only and not b.key_was_quoted and b.key in raw_replacements:
            out.append(raw_replacements[b.key])
        else:
            out.append(b.raw_text)
    for key in appended_raw_keys:
        joined_so_far = "".join(out)
        if joined_so_far and not joined_so_far.endswith("\n"):
            out.append(nl)
        out.append(raw_replacements[key])
    return "".join(out)


def merge_yaml(base_yaml, override_yaml):
    if base_yaml is None:
        base_yaml = ""
    if not has_effective_override_content(override_yaml):
        return strip_bom(base_yaml)

    nl = detect_line_ending(base_yaml)
    base_blocks = split_top_level_blocks(base_yaml)
    ov_map = parse_top_level_map(override_yaml)
    if not ov_map.entries:
        return strip_bom(base_yaml)

    block_index_by_key = {}
    for i, b in enumerate(base_blocks):
        if not b.is_trivia_only and b.key not in block_index_by_key:
            block_index_by_key[b.key] = i

    working_nodes = {}
    working_quoted = {}
    working_quote_style = {}
    appended_keys = []
    touched_base_keys = set()

    for ov_entry in ov_map.entries:
        target_key, op = _parse_key_modifier(ov_entry.key, ov_entry.key_was_quoted)
        current_node = None
        if target_key in working_nodes:
            current_node = working_nodes[target_key]
        elif target_key in block_index_by_key:
            b = base_blocks[block_index_by_key[target_key]]
            working_quoted[target_key] = b.key_was_quoted
            working_quote_style[target_key] = b.key_quote_style
            if op != _OverrideOp.REPLACE:
                parsed_block = parse_top_level_map(b.raw_text)
                current_node = parsed_block.get_value(target_key)
            touched_base_keys.add(target_key)
        else:
            if target_key not in appended_keys:
                appended_keys.append(target_key)
            working_quoted[target_key] = ov_entry.key_was_quoted
            working_quote_style[target_key] = ov_entry.key_quote_style

        next_node = (
            _apply_rules_override_operation(current_node, ov_entry.value, op)
            if target_key == "rules"
            else _apply_override_operation(current_node, ov_entry.value, op)
        )
        working_nodes[target_key] = next_node
        if ov_entry.key_was_quoted:
            working_quoted[target_key] = True
            working_quote_style[target_key] = ov_entry.key_quote_style

    out = []
    for b in base_blocks:
        if not b.is_trivia_only and b.key in touched_base_keys:
            kq = working_quoted.get(b.key, b.key_was_quoted)
            kqs = working_quote_style.get(b.key, b.key_quote_style)
            out.append(serialize_entry(b.key, kq, kqs, working_nodes[b.key], nl))
        else:
            out.append(b.raw_text)
    for key in appended_keys:
        joined = "".join(out)
        if joined and not joined.endswith("\n"):
            out.append(nl)
        kq = bool(working_quoted.get(key, False))
        kqs = working_quote_style.get(key, YamlQuoteStyle.NONE)
        out.append(serialize_entry(key, kq, kqs, working_nodes[key], nl))
    return "".join(out)


def try_normalize_port_input(raw):
    s = (raw or "").strip()
    if not s:
        return True, "", ""
    if not _DIGITS_RE.match(s):
        return False, "", "端口必须为 1–65535 之间的整数。\nPort must be an integer between 1 and 65535."
    port = int(s)
    if port < 1 or port > 65535:
        return False, "", "端口必须为 1–65535 之间的整数。\nPort must be an integer between 1 and 65535."
    return True, str(port), ""


def try_normalize_controller_input(raw):
    s = (raw or "").strip()
    if not s:
        return True, "", ""
    if _DIGITS_RE.match(s):
        only_port = int(s)
        if only_port < 1 or only_port > 65535:
            return False, "", "UI 控制端口必须为 1–65535 之间的整数。\nController port must be between 1 and 65535."
        return True, f"127.0.0.1:{only_port}", ""
    m_ipv6 = _CTRL_IPV6_RE.match(s)
    if m_ipv6:
        port6 = int(m_ipv6.group(2))
        if port6 < 1 or port6 > 65535:
            return False, "", "UI 控制端口必须为 1–65535 之间的整数。\nController port must be between 1 and 65535."
        return True, f"[{m_ipv6.group(1)}]:{port6}", ""
    m_host = _CTRL_HOSTPORT_RE.match(s)
    if m_host:
        host, port_s = s.rsplit(":", 1)
        port = int(port_s)
        if port < 1 or port > 65535:
            return False, "", "UI 控制端口必须为 1–65535 之间的整数。\nController port must be between 1 and 65535."
        return True, f"{host}:{port}", ""
    return (
        False,
        "",
        "UI 地址格式无效，请输入端口号（如 9090）或 地址:端口（如 127.0.0.1:9090）。\nInvalid controller format (e.g. 9090 or 127.0.0.1:9090).",
    )


def extract_ports_model(override_yaml):
    model = OverridePortsModel()
    if not has_effective_override_content(override_yaml):
        return model
    try:
        m = parse_top_level_map(override_yaml)
        for e in m.entries:
            base_key, _op = _parse_key_modifier(e.key, e.key_was_quoted)
            if not isinstance(e.value, YamlScalarNode):
                continue
            val = "" if e.value.is_explicit_null else e.value.value
            if base_key == "mixed-port":
                model.mixed_port = val
            elif base_key == "redir-port":
                model.redir_port = val
            elif base_key == "tproxy-port":
                model.tproxy_port = val
            elif base_key == "external-controller":
                model.external_controller = val
            elif base_key == "secret":
                model.has_secret_override = True
                model.secret = val
    except Exception:
        pass
    return model


def apply_ports_model_to_override(override_yaml, model):
    if model is None:
        model = OverridePortsModel()
    nl = detect_line_ending(override_yaml or "")
    blocks = split_top_level_blocks(override_yaml or "")
    kept = []
    for b in blocks:
        if not b.is_trivia_only:
            base_key, _op = _parse_key_modifier(b.key, b.key_was_quoted)
            if base_key in _PORT_KEY_SET:
                continue
        kept.append(b.raw_text)

    header = []
    if model.mixed_port and model.mixed_port.strip():
        header.append(f"mixed-port: {model.mixed_port.strip()}{nl}")
    if model.redir_port and model.redir_port.strip():
        header.append(f"redir-port: {model.redir_port.strip()}{nl}")
    if model.tproxy_port and model.tproxy_port.strip():
        header.append(f"tproxy-port: {model.tproxy_port.strip()}{nl}")
    if model.external_controller and model.external_controller.strip():
        ctrl = model.external_controller.strip()
        safe = bool(_CTRL_HOSTPORT_RE.match(ctrl))
        fmt = ctrl if safe else f'"{_escape_double_quoted(ctrl)}"'
        header.append(f"external-controller: {fmt}{nl}")
    if model.has_secret_override:
        header.append(f'secret: "{_escape_double_quoted(model.secret or "")}"{nl}')

    rest = "".join(kept).lstrip("\r\n")
    hdr_str = "".join(header)
    if not hdr_str:
        return rest
    if not rest:
        return hdr_str
    return hdr_str + nl + rest


def filter_override_to_ports_only(override_yaml):
    if not override_yaml:
        return ""
    blocks = split_top_level_blocks(override_yaml)
    buf = []
    for b in blocks:
        if b.is_trivia_only or b.key_was_quoted:
            continue
        base_key, _op = _parse_key_modifier(b.key, b.key_was_quoted)
        if base_key in _PORT_KEY_SET:
            buf.append(b.raw_text)
    return "".join(buf)


def has_effective_ports_override(override_yaml):
    return has_effective_override_content(filter_override_to_ports_only(override_yaml))


def _matches_section_key(block, section_name):
    if block is None or block.is_trivia_only or block.key_was_quoted:
        return False
    base_key, _op = _parse_key_modifier(block.key, block.key_was_quoted)
    return base_key == section_name


def has_section_override(override_yaml, section_name):
    if not section_name or not has_effective_override_content(override_yaml):
        return False
    return any(_matches_section_key(b, section_name) for b in split_top_level_blocks(override_yaml))


def extract_section_override(override_yaml, section_name):
    if not section_name or not override_yaml:
        return ""
    parts = [b.raw_text for b in split_top_level_blocks(override_yaml) if _matches_section_key(b, section_name)]
    return "".join(parts).rstrip("\r\n")


def replace_section_override(override_yaml, section_name, section_fragment):
    if not section_name:
        raise ValueError("Section name is required.")
    nl = detect_line_ending(section_fragment if not override_yaml else override_yaml)
    has_frag = has_effective_override_content(section_fragment)

    if has_frag:
        frag_map = parse_top_level_map(section_fragment)
        for e in frag_map.entries:
            base_key, _op = _parse_key_modifier(e.key, e.key_was_quoted)
            if e.key_was_quoted or base_key != section_name:
                raise YamlParseException(
                    1,
                    f"此编辑器仅允许修改 '{section_name}' 块（支持 {section_name}:、{section_name}!:、+{section_name}:、{section_name}+:）。\n"
                    f"Only '{section_name}' entries are allowed in this section editor.",
                )

    blocks = split_top_level_blocks(override_yaml or "")
    out = []
    inserted = False
    clean_frag = strip_bom(section_fragment or "").rstrip("\r\n")

    for b in blocks:
        if _matches_section_key(b, section_name):
            if has_frag and not inserted:
                out.append(clean_frag + nl)
                inserted = True
            continue
        out.append(b.raw_text)

    if has_frag and not inserted:
        cur = "".join(out)
        if cur and not cur.endswith("\n"):
            out.append(nl)
        out.append(clean_frag + nl)

    return "".join(out).lstrip("\r\n")


def split_legacy_override_to_parts(legacy_override_yaml, base_yaml):
    """Split legacy single override.yaml into (ports_yaml, dns_yaml, sniffer_yaml, hosts_yaml, rules_yaml)."""
    ports_yaml = dns_yaml = sniffer_yaml = hosts_yaml = rules_yaml = ""
    if not has_effective_override_content(legacy_override_yaml):
        return ports_yaml, dns_yaml, sniffer_yaml, hosts_yaml, rules_yaml

    nl = detect_line_ending(legacy_override_yaml)

    # 1. Ports & controller keys
    model = extract_ports_model(legacy_override_yaml)
    if any(
        (
            model.mixed_port.strip(),
            model.redir_port.strip(),
            model.tproxy_port.strip(),
            model.external_controller.strip(),
            model.has_secret_override,
        )
    ):
        cand_ports = apply_ports_model_to_override("", model)
        if has_effective_override_content(cand_ports):
            cand_ports = cand_ports.rstrip("\r\n") + nl
            validate_override_part("ports", cand_ports)
            ports_yaml = cand_ports

    # 2. Whole-block sections: dns / sniffer / hosts
    sec_out = {}
    for sec in ("dns", "sniffer", "hosts"):
        if not has_section_override(legacy_override_yaml, sec):
            continue
        sec_raw = extract_section_override(legacy_override_yaml, sec)
        if not has_effective_override_content(sec_raw):
            continue
        sec_map = parse_top_level_map(sec_raw)
        uses_deep_merge = any(_parse_key_modifier(e.key, e.key_was_quoted)[1] != _OverrideOp.REPLACE for e in sec_map.entries)
        if uses_deep_merge and base_yaml:
            merged = merge_yaml(base_yaml, sec_raw)
            full_block = extract_top_level_block_raw(merged, sec)
            cand = (full_block.rstrip("\r\n") + nl) if full_block else _strip_top_level_bang_from_block(sec_raw, sec, nl)
        else:
            cand = _strip_top_level_bang_from_block(sec_raw, sec, nl)
        validate_override_part(sec, cand)
        sec_out[sec] = cand

    dns_yaml = sec_out.get("dns", "")
    sniffer_yaml = sec_out.get("sniffer", "")
    hosts_yaml = sec_out.get("hosts", "")

    # 3. Rules section (normalize top-level rules!: -> rules:, keep +rules: and rules+:)
    if has_section_override(legacy_override_yaml, "rules"):
        rules_raw = extract_section_override(legacy_override_yaml, "rules")
        if has_effective_override_content(rules_raw):
            lines = _normalize_to_lf(rules_raw).rstrip("\n").split("\n")
            for i, ln in enumerate(lines):
                if _is_blank_or_comment_line(ln):
                    continue
                if ln and ln[0] not in (" ", "\t"):
                    m = _TOP_RULES_BANG_RE.match(ln)
                    if m:
                        lines[i] = "rules" + m.group(1)
            cand_rules = nl.join(lines) + nl
            validate_override_part("rules", cand_rules)
            rules_yaml = cand_rules

    return ports_yaml, dns_yaml, sniffer_yaml, hosts_yaml, rules_yaml


def get_section_template(section_name):
    key = (section_name or "full").lower()
    if key == "dns":
        return (
            "# Default: recursive deep merge into base dns block\n"
            "# Use 'dns!:' to replace the entire dns block\n"
            "dns:\n"
            "  +fake-ip-filter:\n"
            "    - \"+.example.local\"\n"
            "  nameserver-policy:\n"
            "    \"+.internal.example\":\n"
            "      - 223.5.5.5\n"
        )
    if key == "sniffer":
        return (
            "# Default: deep merge into base sniffer block\n"
            "# Use 'sniffer!:' to replace the entire sniffer block\n"
            "sniffer:\n"
            "  enable: true\n"
            "  skip-domain+:\n"
            "    - \"+.example.com\"\n"
        )
    if key == "hosts":
        return (
            "# Default: deep merge into base hosts map\n"
            "# Use 'hosts!:' to replace all hosts entries\n"
            "hosts:\n"
            "  nas.local: 192.168.1.10\n"
        )
    if key == "rules":
        return (
            "# +rules: prepend at top  |  rules+: insert before MATCH  |  rules: replace all\n"
            "+rules:\n"
            "  - \"DOMAIN-SUFFIX,example.local,🌐 Direct\"\n"
            "rules+:\n"
            "  - \"DOMAIN-SUFFIX,example.org,Main Proxy\"\n"
        )
    return (
        "# Clash Party compatible override syntax:\n"
        "#   default : recursive deep merge\n"
        "#   key!:   : force replace entire block\n"
        "#   +rules: : prepend list items\n"
        "#   rules+: : append list items\n"
        "#   rules:  : replace entire list\n\n"
        "# mixed-port: 7890\n"
        "# redir-port: 7891\n"
        "# tproxy-port: 1536\n"
        "# external-controller: 127.0.0.1:9090\n"
        "# secret: \"\"\n\n"
        "+rules:\n"
        "  - \"DOMAIN-SUFFIX,example.local,🌐 Direct\"\n"
    )
