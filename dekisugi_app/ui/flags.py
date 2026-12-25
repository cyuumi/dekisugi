"""Dekisugi module: ui/flags.py (29-country offline Cairo vector circular flags, globe badge, & emoji catalog)."""

import math
import re

_REGIONAL_A = 0x1F1E6
_REGIONAL_Z = 0x1F1FF
_GLOBE_CP = {0x1F30D, 0x1F30E, 0x1F30F, 0x1F310}


def make_flag_emoji(code):
    c = (code or "").strip().upper()
    if len(c) != 2 or not ("A" <= c[0] <= "Z" and "A" <= c[1] <= "Z"):
        return "\U0001F310"
    return chr(_REGIONAL_A + ord(c[0]) - 65) + chr(_REGIONAL_A + ord(c[1]) - 65)


# Exact 30-item catalog matching GdiRenderHelpers.EmojiBadgeCatalog (29 countries + globe)
FLAG_CATALOG = [
    ("unitedstates", "US", make_flag_emoji("US"), "美国", "United States"),
    ("japan", "JP", make_flag_emoji("JP"), "日本", "Japan"),
    ("hongkong", "HK", make_flag_emoji("HK"), "香港", "Hong Kong"),
    ("taiwan", "TW", make_flag_emoji("TW"), "台湾", "Taiwan"),
    ("singapore", "SG", make_flag_emoji("SG"), "新加坡", "Singapore"),
    ("korea", "KR", make_flag_emoji("KR"), "韩国", "Korea"),
    ("unitedkingdom", "GB", make_flag_emoji("GB"), "英国", "United Kingdom"),
    ("germany", "DE", make_flag_emoji("DE"), "德国", "Germany"),
    ("france", "FR", make_flag_emoji("FR"), "法国", "France"),
    ("canada", "CA", make_flag_emoji("CA"), "加拿大", "Canada"),
    ("australia", "AU", make_flag_emoji("AU"), "澳大利亚", "Australia"),
    ("china", "CN", make_flag_emoji("CN"), "中国", "China"),
    ("russia", "RU", make_flag_emoji("RU"), "俄罗斯", "Russia"),
    ("netherlands", "NL", make_flag_emoji("NL"), "荷兰", "Netherlands"),
    ("india", "IN", make_flag_emoji("IN"), "印度", "India"),
    ("switzerland", "CH", make_flag_emoji("CH"), "瑞士", "Switzerland"),
    ("turkey", "TR", make_flag_emoji("TR"), "土耳其", "Turkey"),
    ("brazil", "BR", make_flag_emoji("BR"), "巴西", "Brazil"),
    ("italy", "IT", make_flag_emoji("IT"), "意大利", "Italy"),
    ("spain", "ES", make_flag_emoji("ES"), "西班牙", "Spain"),
    ("sweden", "SE", make_flag_emoji("SE"), "瑞典", "Sweden"),
    ("poland", "PL", make_flag_emoji("PL"), "波兰", "Poland"),
    ("vietnam", "VN", make_flag_emoji("VN"), "越南", "Vietnam"),
    ("thailand", "TH", make_flag_emoji("TH"), "泰国", "Thailand"),
    ("malaysia", "MY", make_flag_emoji("MY"), "马来西亚", "Malaysia"),
    ("philippines", "PH", make_flag_emoji("PH"), "菲律宾", "Philippines"),
    ("indonesia", "ID", make_flag_emoji("ID"), "印度尼西亚", "Indonesia"),
    ("argentina", "AR", make_flag_emoji("AR"), "阿根廷", "Argentina"),
    ("ukraine", "UA", make_flag_emoji("UA"), "乌克兰", "Ukraine"),
    ("direct", "GL", "\U0001F310", "地球/直连", "Globe / Direct"),
]

FLAG_BADGE_KINDS = frozenset(kind for kind, _c, _e, _zh, _en in FLAG_CATALOG if kind != "direct")

_CODE_TO_KIND = {code: kind for kind, code, _e, _zh, _en in FLAG_CATALOG if code != "GL"}
_CODE_TO_KIND["UK"] = "unitedkingdom"


def is_flag_badge(kind):
    """Return True iff kind is one of the 29 offline country/region flag badges."""
    return (kind or "").strip().lower() in FLAG_BADGE_KINDS


def is_offline_region_or_globe(kind):
    """Return True iff kind is a 29-country flag or the classic direct globe (never fetches remote URL)."""
    k = (kind or "").strip().lower()
    return k in FLAG_BADGE_KINDS or k == "direct"


def try_parse_emoji_badge(text, index=0):
    """Parse a flag or globe emoji at UTF/Unicode index `index`.

    Returns (ok, char_len, kind).
    """
    if not text or index < 0 or index >= len(text):
        return False, 0, "default"
    cp = ord(text[index])
    if cp in _GLOBE_CP:
        step = 2 if (index + 1 < len(text) and ord(text[index + 1]) == 0xFE0F) else 1
        return True, step, "direct"
    if _REGIONAL_A <= cp <= _REGIONAL_Z and index + 1 < len(text):
        cp2 = ord(text[index + 1])
        if _REGIONAL_A <= cp2 <= _REGIONAL_Z:
            code = chr(65 + cp - _REGIONAL_A) + chr(65 + cp2 - _REGIONAL_A)
            kind = _CODE_TO_KIND.get(code)
            if kind:
                step = 3 if (index + 2 < len(text) and ord(text[index + 2]) == 0xFE0F) else 2
                return True, step, kind
    return False, 0, "default"


def _has_token(text, token):
    return bool(re.search(r"(?:^|[^a-z])" + re.escape(token) + r"(?:[^a-z]|$)", text))


def detect_region_kind(name, group_type=""):
    """Detect 29-country flag, strategy globe, or service icon kind matching GdiRenderHelpers.DetectKind."""
    t = (group_type or "").upper()
    raw = name or ""
    n = raw.lower()
    # Clean emoji chars minimally for strategy comparisons
    clean = re.sub(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE00-\uFE0F\u200B-\u200F]", "", n)
    clean = re.sub(r"\s+", " ", clean).strip()

    # 1. Explicit strategy/built-in policy names first (prevent Auto -> au or Free -> fr)
    if clean == "direct" or "直连" in n or t == "DIRECT":
        return "direct"
    if clean == "reject" or "拒绝" in n or t == "REJECT":
        return "reject"
    if clean == "auto" or "延迟最低" in n or "urltest" in n:
        return "urltest"
    if clean in ("loadbalance", "load balance") or "负载均衡" in n or "loadbalance" in n:
        return "loadbalance"
    if clean == "fallback" or "故障转移" in n:
        return "fallback"
    if clean == "main proxy":
        return "selector"

    # 1.5 Unicode regional-indicator flag emoji anywhere in name
    i = 0
    while i < len(raw):
        ok, clen, kind = try_parse_emoji_badge(raw, i)
        if ok:
            if kind != "direct":
                return kind
            i += clen
            continue
        i += 1

    # 2. Region / country keywords & 2-letter token boundaries
    if any(x in n for x in ("日本", "japan", "tokyo", "osaka", "jpix")) or _has_token(n, "jp"):
        return "japan"
    if any(x in n for x in ("香港", "hongkong", "hong kong", "hkbn", "hkt")) or _has_token(n, "hk"):
        return "hongkong"
    if any(x in n for x in ("台湾", "台北", "taiwan", "taipei")) or _has_token(n, "tw"):
        return "taiwan"
    if any(x in n for x in ("狮城", "新加坡", "singapore")) or _has_token(n, "sg"):
        return "singapore"
    if any(x in n for x in ("美国", "united states", "america")) or _has_token(n, "us"):
        return "unitedstates"
    if any(x in n for x in ("韩国", "首尔", "korea")) or _has_token(n, "kr"):
        return "korea"
    if any(x in n for x in ("英国", "伦敦", "united kingdom")) or _has_token(n, "uk") or _has_token(n, "gb"):
        return "unitedkingdom"
    if any(x in n for x in ("德国", "法兰克福", "germany")) or _has_token(n, "de"):
        return "germany"
    if any(x in n for x in ("法国", "巴黎", "france")) or _has_token(n, "fr"):
        return "france"
    if any(x in n for x in ("加拿大", "canada")) or _has_token(n, "ca"):
        return "canada"
    if any(x in n for x in ("澳大利亚", "澳洲", "悉尼", "australia")) or _has_token(n, "au"):
        return "australia"

    # 2.5 Expanded countries (CN/city/full names avoiding short 2-letter false positives)
    if any(x in n for x in ("印度尼西亚", "印尼", "雅加达", "indonesia", "jakarta")):
        return "indonesia"
    if any(x in n for x in ("中国", "china", "beijing", "shanghai", "shenzhen", "guangzhou")):
        return "china"
    if any(x in n for x in ("俄罗斯", "莫斯科", "russia", "moscow")):
        return "russia"
    if any(x in n for x in ("荷兰", "阿姆斯特丹", "netherlands", "amsterdam", "holland")):
        return "netherlands"
    if any(x in n for x in ("印度", "孟买", "新德里", "india", "mumbai", "bangalore", "delhi")):
        return "india"
    if any(x in n for x in ("瑞士", "苏黎世", "switzerland", "zurich", "geneva")):
        return "switzerland"
    if any(x in n for x in ("土耳其", "伊斯坦布尔", "turkey", "turkiye", "istanbul")):
        return "turkey"
    if any(x in n for x in ("巴西", "圣保罗", "brazil", "brasil", "sao paulo")):
        return "brazil"
    if any(x in n for x in ("意大利", "米兰", "罗马", "italy", "milan", "rome")):
        return "italy"
    if any(x in n for x in ("西班牙", "马德里", "巴塞罗那", "spain", "madrid", "barcelona")):
        return "spain"
    if any(x in n for x in ("瑞典", "斯德哥尔摩", "sweden", "stockholm")):
        return "sweden"
    if any(x in n for x in ("波兰", "华沙", "poland", "warsaw")):
        return "poland"
    if any(x in n for x in ("越南", "胡志明", "河内", "vietnam", "hanoi", "ho chi minh")):
        return "vietnam"
    if any(x in n for x in ("泰国", "曼谷", "thailand", "bangkok")):
        return "thailand"
    if any(x in n for x in ("马来西亚", "大马", "吉隆坡", "malaysia", "kuala lumpur")):
        return "malaysia"
    if any(x in n for x in ("菲律宾", "马尼拉", "philippines", "manila")):
        return "philippines"
    if any(x in n for x in ("阿根廷", "布宜诺斯艾利斯", "argentina", "buenos aires")):
        return "argentina"
    if any(x in n for x in ("乌克兰", "基辅", "ukraine", "kyiv", "kiev")):
        return "ukraine"

    # 3. App/category matches
    if "youtube" in n:
        return "youtube"
    if "telegram" in n or _has_token(n, "tg"):
        return "telegram"
    if "github" in n:
        return "github"
    if "bilibili" in n or "b站" in n:
        return "bilibili"
    if "twitter" in n or n.strip() in ("x", "(x)") or "(x)" in n:
        return "twitter"
    if "discord" in n:
        return "discord"
    if "google" in n:
        return "google"
    if "spotify" in n:
        return "spotify"
    if "netflix" in n:
        return "netflix"
    if "小红书" in n or "xiaohongshu" in n or "rednote" in n:
        return "xiaohongshu"
    if "抖音" in n or "douyin" in n or "tiktok" in n:
        return "douyin"
    if "微信" in n or "wechat" in n:
        return "wechat"
    if "支付宝" in n or "alipay" in n:
        return "alipay"
    if "apple" in n:
        return "apple"
    if any(x in n for x in ("free nodes", "福利", "公益", "gift")):
        return "gift"
    if _has_token(n, "ai") or any(x in n for x in ("openai", "chatgpt", "claude")):
        return "ai"

    # 4. Generic policy fallbacks
    if t == "URLTEST":
        return "urltest"
    if t == "LOADBALANCE":
        return "loadbalance"
    if t == "FALLBACK":
        return "fallback"
    if t == "SELECTOR":
        return "selector"
    return "default"


def _strip_leading_badge_emojis(text):
    """Strip any leading flag/globe emoji(s) + whitespace from a node name string."""
    i = 0
    s = (text or "").lstrip()
    while i < len(s):
        ok, clen, _k = try_parse_emoji_badge(s, i)
        if ok:
            i += clen
            while i < len(s) and s[i] in (" ", "\t"):
                i += 1
            continue
        break
    return s[i:]


def apply_flag_emoji_to_name_yaml(yaml_text, emoji):
    """Insert or replace the leading flag/globe emoji on the node's `name:` field.

    Returns (updated_yaml, updated_name_scalar).
    """
    text = yaml_text or ""
    lines = text.splitlines(True)
    for idx, raw_line in enumerate(lines):
        m = re.match(r'^([ \t]*(?:-[ \t]+)?name[ \t]*:[ \t]*)(.*)$', raw_line.rstrip("\r\n"))
        if not m:
            continue
        prefix, rest = m.group(1), m.group(2).strip()
        nl = "\r\n" if raw_line.endswith("\r\n") else ("\n" if raw_line.endswith("\n") else "")
        quote = ""
        inner = rest
        comment = ""
        if rest and rest[0] in ('"', "'"):
            q = rest[0]
            end_q = 1
            while end_q < len(rest):
                if q == '"' and rest[end_q] == "\\" and end_q + 1 < len(rest):
                    end_q += 2
                    continue
                if q == "'" and rest[end_q] == "'" and end_q + 1 < len(rest) and rest[end_q + 1] == "'":
                    end_q += 2
                    continue
                if rest[end_q] == q:
                    break
                end_q += 1
            quote = q
            inner = rest[1:end_q]
            comment = rest[end_q + 1 :]
        else:
            hc = rest.find(" #")
            if hc >= 0:
                inner = rest[:hc].rstrip()
                comment = rest[hc:]

        clean_name = _strip_leading_badge_emojis(inner)
        new_name = f"{emoji} {clean_name}".strip() if emoji else clean_name
        if quote == '"':
            formatted = '"' + new_name.replace('"', '\\"') + '"'
        elif quote == "'":
            formatted = "'" + new_name.replace("'", "''") + "'"
        else:
            formatted = new_name
        lines[idx] = f"{prefix}{formatted}{comment}{nl}"
        return "".join(lines), new_name

    # No name: line present -> prepend one cleanly
    nl = "\n"
    new_name = f"{emoji} Custom-Node".strip()
    return f'name: "{new_name}"{nl}{text}', new_name


def extract_name_from_single_node_yaml(yaml_text):
    for raw_line in (yaml_text or "").splitlines():
        m = re.match(r'^[ \t]*(?:-[ \t]+)?name[ \t]*:[ \t]*(.+)$', raw_line)
        if m:
            val = m.group(1).strip()
            if val and val[0] in ('"', "'"):
                val = val[1:-1] if len(val) >= 2 and val[-1] == val[0] else val[1:]
            else:
                hc = val.find(" #")
                if hc >= 0:
                    val = val[:hc].strip()
            return val.strip()
    return ""


def _draw_n_star(cr, cx, cy, outer_r, inner_r, points=5):
    for i in range(points * 2):
        ang = -math.pi / 2.0 + i * (math.pi / points)
        r = outer_r if i % 2 == 0 else inner_r
        px = cx + math.cos(ang) * r
        py = cy + math.sin(ang) * r
        if i == 0:
            cr.move_to(px, py)
        else:
            cr.line_to(px, py)
    cr.close_path()
    cr.fill()


def _rgb(r, g, b):
    return (r / 255.0, g / 255.0, b / 255.0)


def draw_flag_or_globe(cr, kind, size):
    """Draw a crisp circular offline flag or classic globe onto an already-clipped circle of diameter `size`."""
    k = (kind or "").strip().lower()
    s = float(size)
    cx = s / 2.0
    cy = s / 2.0
    r = s / 2.0

    if k == "japan":
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.paint()
        cr.set_source_rgb(*_rgb(188, 0, 45))
        cr.arc(cx, cy, s * 0.26, 0, 2 * math.pi)
        cr.fill()
        return True

    if k == "hongkong":
        cr.set_source_rgb(*_rgb(218, 37, 29))
        cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        for i in range(5):
            ang = i * (2 * math.pi / 5.0) - math.pi / 2.0
            cr.save()
            cr.translate(cx, cy)
            cr.rotate(ang)
            cr.translate(s * 0.19, 0.0)
            cr.scale(s * 0.15, s * 0.085)
            cr.arc(0, 0, 1.0, 0, 2 * math.pi)
            cr.fill()
            cr.restore()
        cr.set_source_rgb(*_rgb(218, 37, 29))
        cr.arc(cx, cy, max(0.7, s * 0.05), 0, 2 * math.pi)
        cr.fill()
        return True

    if k == "taiwan":
        cr.set_source_rgb(*_rgb(220, 30, 45))
        cr.paint()
        cr.set_source_rgb(*_rgb(0, 41, 140))
        cr.rectangle(0, 0, s * 0.56, s * 0.56)
        cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        _draw_n_star(cr, s * 0.30, s * 0.30, s * 0.19, s * 0.095, 8)
        return True

    if k == "singapore":
        cr.set_source_rgb(*_rgb(220, 30, 45))
        cr.rectangle(0, 0, s, s / 2.0)
        cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, s / 2.0, s, s / 2.0)
        cr.fill()
        cr.arc(s * 0.30, s * 0.26, s * 0.14, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgb(*_rgb(220, 30, 45))
        cr.arc(s * 0.35, s * 0.26, s * 0.125, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        s_dot = max(0.65, s * 0.032)
        for i in range(5):
            ang = -math.pi / 2.0 + i * (2 * math.pi / 5.0)
            sx = s * 0.53 + math.cos(ang) * (s * 0.105)
            sy = s * 0.26 + math.sin(ang) * (s * 0.105)
            cr.arc(sx, sy, s_dot, 0, 2 * math.pi)
            cr.fill()
        return True

    if k == "unitedstates":
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.paint()
        cr.set_source_rgb(*_rgb(178, 34, 52))
        st_h = s / 7.0
        for row in (0, 2, 4, 6):
            cr.rectangle(0, st_h * row, s, st_h + (0.5 if row == 6 else 0.0))
            cr.fill()
        cr.set_source_rgb(*_rgb(60, 59, 110))
        cr.rectangle(0, 0, s * 0.52, s * (4.0 / 7.0))
        cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        dot_r = max(0.6, s * 0.042)
        for sx in (0.18, 0.34):
            for sy in (0.16, 0.34):
                cr.arc(s * sx, s * sy, dot_r, 0, 2 * math.pi)
                cr.fill()
        return True

    if k == "korea":
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.paint()
        kr = s * 0.24
        cr.set_source_rgb(*_rgb(205, 46, 58))
        cr.arc(cx, cy, kr, math.pi, 2 * math.pi)
        cr.fill()
        cr.set_source_rgb(*_rgb(0, 71, 160))
        cr.arc(cx, cy, kr, 0, math.pi)
        cr.fill()
        cr.set_source_rgb(*_rgb(205, 46, 58))
        cr.arc(cx - kr / 2.0, cy, kr / 2.0, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgb(*_rgb(0, 71, 160))
        cr.arc(cx + kr / 2.0, cy, kr / 2.0, 0, 2 * math.pi)
        cr.fill()
        tri_w = max(0.65, s * 0.05)
        tri_off = s * 0.27
        tri_len = s * 0.095
        tri_gap = s * 0.075
        cr.set_source_rgb(*_rgb(25, 25, 28))
        cr.set_line_width(tri_w)
        for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            ang = math.atan2(sy, sx) + math.pi / 2.0
            cr.save()
            cr.translate(cx + sx * tri_off, cy + sy * tri_off)
            cr.rotate(ang)
            cr.move_to(-tri_len, -tri_gap / 2.0)
            cr.line_to(tri_len, -tri_gap / 2.0)
            cr.move_to(-tri_len, tri_gap / 2.0)
            cr.line_to(tri_len, tri_gap / 2.0)
            cr.stroke()
            cr.restore()
        return True

    if k == "unitedkingdom":
        cr.set_source_rgb(*_rgb(1, 33, 105))
        cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.set_line_width(max(1.8, s * 0.16))
        cr.move_to(0, 0); cr.line_to(s, s)
        cr.move_to(s, 0); cr.line_to(0, s)
        cr.stroke()
        cr.set_source_rgb(*_rgb(200, 16, 46))
        cr.set_line_width(max(0.7, s * 0.055))
        cr.move_to(0, 0); cr.line_to(s, s)
        cr.move_to(s, 0); cr.line_to(0, s)
        cr.stroke()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.set_line_width(max(2.0, s * 0.21))
        cr.move_to(cx, 0); cr.line_to(cx, s)
        cr.move_to(0, cy); cr.line_to(s, cy)
        cr.stroke()
        cr.set_source_rgb(*_rgb(200, 16, 46))
        cr.set_line_width(max(1.0, s * 0.105))
        cr.move_to(cx, 0); cr.line_to(cx, s)
        cr.move_to(0, cy); cr.line_to(s, cy)
        cr.stroke()
        return True

    if k == "germany":
        h3 = s / 3.0
        for idx, col in enumerate(((0, 0, 0), (221, 0, 0), (255, 206, 0))):
            cr.set_source_rgb(*_rgb(*col))
            cr.rectangle(0, h3 * idx, s, h3 + 0.5)
            cr.fill()
        return True

    if k == "france":
        w3 = s / 3.0
        for idx, col in enumerate(((0, 35, 149), (255, 255, 255), (237, 41, 57))):
            cr.set_source_rgb(*_rgb(*col))
            cr.rectangle(w3 * idx, 0, w3 + 0.5, s)
            cr.fill()
        return True

    if k == "canada":
        cw = s / 4.0
        cr.set_source_rgb(1.0, 0.0, 0.0)
        cr.rectangle(0, 0, cw, s)
        cr.rectangle(s - cw, 0, cw, s)
        cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(cw, 0, s - cw * 2.0, s)
        cr.fill()
        cr.set_source_rgb(1.0, 0.0, 0.0)
        cr.arc(cx, cy, s * 0.14, 0, 2 * math.pi)
        cr.fill()
        return True

    if k == "australia":
        cr.set_source_rgb(*_rgb(0, 0, 139))
        cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(s * 0.28, s * 0.68, max(1.0, s * 0.08), 0, 2 * math.pi); cr.fill()
        r2 = max(0.75, s * 0.06)
        for sx, sy in ((0.72, 0.30), (0.82, 0.52), (0.68, 0.72)):
            cr.arc(s * sx, s * sy, r2, 0, 2 * math.pi); cr.fill()
        return True

    if k == "china":
        cr.set_source_rgb(*_rgb(222, 41, 16))
        cr.paint()
        cr.set_source_rgb(*_rgb(255, 222, 0))
        _draw_n_star(cr, s * 0.32, s * 0.36, s * 0.18, s * 0.075, 5)
        sr = max(0.6, s * 0.04)
        for sx, sy in ((0.59, 0.21), (0.69, 0.33), (0.69, 0.47), (0.59, 0.59)):
            cr.arc(s * sx, s * sy, sr, 0, 2 * math.pi); cr.fill()
        return True

    if k == "russia":
        h3 = s / 3.0
        for idx, col in enumerate(((255, 255, 255), (0, 57, 166), (213, 43, 30))):
            cr.set_source_rgb(*_rgb(*col))
            cr.rectangle(0, h3 * idx, s, h3 + 0.5)
            cr.fill()
        return True

    if k == "netherlands":
        h3 = s / 3.0
        for idx, col in enumerate(((174, 28, 40), (255, 255, 255), (33, 70, 139))):
            cr.set_source_rgb(*_rgb(*col))
            cr.rectangle(0, h3 * idx, s, h3 + 0.5)
            cr.fill()
        return True

    if k == "india":
        h3 = s / 3.0
        for idx, col in enumerate(((255, 153, 51), (255, 255, 255), (19, 136, 8))):
            cr.set_source_rgb(*_rgb(*col))
            cr.rectangle(0, h3 * idx, s, h3 + 0.5)
            cr.fill()
        cr.set_source_rgb(*_rgb(0, 0, 128))
        cr.set_line_width(max(0.8, s * 0.06))
        cr.arc(cx, cy, s * 0.12, 0, 2 * math.pi)
        cr.stroke()
        return True

    if k == "switzerland":
        cr.set_source_rgb(*_rgb(218, 41, 28))
        cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(s * 0.40, s * 0.20, s * 0.20, s * 0.60)
        cr.rectangle(s * 0.20, s * 0.40, s * 0.60, s * 0.20)
        cr.fill()
        return True

    if k == "turkey":
        cr.set_source_rgb(*_rgb(227, 10, 23))
        cr.paint()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.arc(s * 0.45, cy, s * 0.23, 0, 2 * math.pi); cr.fill()
        cr.set_source_rgb(*_rgb(227, 10, 23))
        cr.arc(s * 0.51, cy, s * 0.19, 0, 2 * math.pi); cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        _draw_n_star(cr, s * 0.68, cy, s * 0.13, s * 0.055, 5)
        return True

    if k == "brazil":
        cr.set_source_rgb(*_rgb(0, 155, 58))
        cr.paint()
        cr.set_source_rgb(*_rgb(255, 223, 0))
        cr.move_to(cx, s * 0.14)
        cr.line_to(s * 0.88, cy)
        cr.line_to(cx, s * 0.86)
        cr.line_to(s * 0.12, cy)
        cr.close_path(); cr.fill()
        cr.set_source_rgb(*_rgb(0, 39, 118))
        cr.arc(cx, cy, s * 0.19, 0, 2 * math.pi); cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.set_line_width(max(0.8, s * 0.06))
        cr.move_to(s * 0.33, s * 0.48)
        cr.line_to(s * 0.67, s * 0.53)
        cr.stroke()
        return True

    if k == "italy":
        w3 = s / 3.0
        for idx, col in enumerate(((0, 146, 70), (255, 255, 255), (206, 43, 55))):
            cr.set_source_rgb(*_rgb(*col))
            cr.rectangle(w3 * idx, 0, w3 + 0.5, s)
            cr.fill()
        return True

    if k == "spain":
        cr.set_source_rgb(*_rgb(170, 21, 27))
        cr.paint()
        cr.set_source_rgb(*_rgb(241, 191, 0))
        cr.rectangle(0, s * 0.25, s, s * 0.50); cr.fill()
        cr.set_source_rgb(*_rgb(170, 21, 27))
        cr.save()
        cr.translate(s * 0.34, cy)
        cr.scale(s * 0.08, s * 0.11)
        cr.arc(0, 0, 1.0, 0, 2 * math.pi); cr.fill()
        cr.restore()
        return True

    if k == "sweden":
        cr.set_source_rgb(*_rgb(0, 106, 167))
        cr.paint()
        cr.set_source_rgb(*_rgb(254, 204, 0))
        cr.rectangle(s * 0.30, 0, s * 0.18, s)
        cr.rectangle(0, s * 0.41, s, s * 0.18)
        cr.fill()
        return True

    if k == "poland":
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, 0, s, s / 2.0 + 0.3); cr.fill()
        cr.set_source_rgb(*_rgb(220, 20, 60))
        cr.rectangle(0, s / 2.0, s, s / 2.0 + 0.5); cr.fill()
        return True

    if k == "vietnam":
        cr.set_source_rgb(*_rgb(218, 37, 29))
        cr.paint()
        cr.set_source_rgb(*_rgb(255, 255, 0))
        _draw_n_star(cr, cx, s * 0.52, s * 0.28, s * 0.11, 5)
        return True

    if k == "thailand":
        h6 = s / 6.0
        for row, col in ((0, (165, 25, 49)), (1, (255, 255, 255)), (2, (45, 42, 74)), (3, (45, 42, 74)), (4, (255, 255, 255)), (5, (165, 25, 49))):
            cr.set_source_rgb(*_rgb(*col))
            cr.rectangle(0, h6 * row, s, h6 + 0.5); cr.fill()
        return True

    if k == "malaysia":
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.paint()
        cr.set_source_rgb(*_rgb(204, 0, 1))
        ms_h = s / 7.0
        for row in (0, 2, 4, 6):
            cr.rectangle(0, ms_h * row, s, ms_h + (0.5 if row == 6 else 0.0)); cr.fill()
        cr.set_source_rgb(*_rgb(1, 0, 102))
        cr.rectangle(0, 0, s * 0.54, s * (4.0 / 7.0)); cr.fill()
        cr.set_source_rgb(*_rgb(255, 204, 0))
        cr.arc(s * 0.26, s * 0.27, s * 0.12, 0, 2 * math.pi); cr.fill()
        cr.set_source_rgb(*_rgb(1, 0, 102))
        cr.arc(s * 0.31, s * 0.27, s * 0.10, 0, 2 * math.pi); cr.fill()
        return True

    if k == "philippines":
        cr.set_source_rgb(*_rgb(0, 56, 168))
        cr.rectangle(0, 0, s, s / 2.0 + 0.3); cr.fill()
        cr.set_source_rgb(*_rgb(206, 17, 38))
        cr.rectangle(0, s / 2.0, s, s / 2.0 + 0.5); cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.move_to(0, 0); cr.line_to(s * 0.52, cy); cr.line_to(0, s); cr.close_path(); cr.fill()
        cr.set_source_rgb(*_rgb(252, 209, 22))
        cr.arc(s * 0.22, cy, s * 0.10, 0, 2 * math.pi); cr.fill()
        return True

    if k == "indonesia":
        cr.set_source_rgb(*_rgb(206, 17, 38))
        cr.rectangle(0, 0, s, s / 2.0 + 0.3); cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, s / 2.0, s, s / 2.0 + 0.5); cr.fill()
        return True

    if k == "argentina":
        h3 = s / 3.0
        for idx, col in enumerate(((116, 172, 223), (255, 255, 255), (116, 172, 223))):
            cr.set_source_rgb(*_rgb(*col))
            cr.rectangle(0, h3 * idx, s, h3 + 0.5); cr.fill()
        cr.set_source_rgb(*_rgb(246, 180, 14))
        cr.arc(cx, cy, s * 0.11, 0, 2 * math.pi); cr.fill()
        return True

    if k == "ukraine":
        cr.set_source_rgb(*_rgb(0, 87, 183))
        cr.rectangle(0, 0, s, s / 2.0 + 0.3); cr.fill()
        cr.set_source_rgb(*_rgb(255, 215, 0))
        cr.rectangle(0, s / 2.0, s, s / 2.0 + 0.5); cr.fill()
        return True

    if k == "direct":
        cr.set_source_rgb(*_rgb(24, 144, 255))
        cr.paint()
        g_pad = max(1.6, s * 0.13)
        g_stroke = max(0.85, s * 0.068)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.set_line_width(g_stroke)
        cr.arc(cx, cy, max(1.0, r - g_pad), 0, 2 * math.pi)
        cr.stroke()
        cr.move_to(g_pad, cy)
        cr.line_to(s - g_pad, cy)
        cr.stroke()
        cr.save()
        cr.translate(cx, cy)
        cr.scale(max(1.0, s * 0.22), max(1.0, r - g_pad))
        cr.arc(0, 0, 1.0, 0, 2 * math.pi)
        cr.restore()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.set_line_width(g_stroke)
        cr.stroke()
        return True

    return False
