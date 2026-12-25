"""Overrides engine, custom nodes, YAML highlighter & Chain-Relay regression suite.

Mirrors the Windows Test-OverridesAndNodes.ps1 specification (C1-C15) using
pure Python stdlib unittest (pytest-compatible, zero pip dependencies) and
synthetic RFC 5737 fixtures.

Environment variables:
  DEKISUGI_MIHOMO_BIN      Optional explicit path to mihomo binary (defaults to <repo>/bin/mihomo).
  DEKISUGI_REQUIRE_MIHOMO  When set to "1"/"true", missing mihomo fails tests instead of skipping.
"""

import base64
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from dekisugi_app.common.system_linux import is_loopback_proxy_host
from dekisugi_app.core.custom_nodes import (
    CustomNodeRole,
    parse_import_text,
    parse_nodes_yaml_file,
    serialize_nodes_yaml_file,
    sync_flags_to_raw_yaml,
    validate_single_node_yaml,
)
from dekisugi_app.core.update_service import UpdateService
from dekisugi_app.core.yaml_config import (
    extract_external_controller_from_yaml,
    extract_secret_from_yaml,
    format_disabled_overrides_csv,
    parse_disabled_overrides_csv,
)
from dekisugi_app.core.yaml_merge import (
    OverridePortsModel,
    YamlParseException,
    apply_ports_model_to_override,
    are_yaml_blocks_equivalent,
    assemble_runtime_yaml,
    extract_ports_model,
    extract_top_level_block_raw,
    has_effective_override_content,
    split_legacy_override_to_parts,
    try_normalize_controller_input,
    try_normalize_port_input,
    validate_override_part,
)
from dekisugi_app.ui.yaml_highlighter import YamlTokenKind, tokenize_yaml_line

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_YAML_PATH = os.path.join(REPO_ROOT, "config", "default.yaml")
RULES_DIR = os.path.join(REPO_ROOT, "config", "rules")

DUMMY_PBK = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
DUMMY_SID = "0123456789abcdef"
DUMMY_UUID = "11111111-2222-3333-4444-555555555555"


def _resolve_mihomo_bin():
    env_bin = (os.environ.get("DEKISUGI_MIHOMO_BIN") or "").strip()
    if env_bin:
        return env_bin if os.path.isfile(env_bin) else ""
    fallback = os.path.join(REPO_ROOT, "bin", "mihomo")
    return fallback if os.path.isfile(fallback) else ""


def _require_mihomo():
    return (os.environ.get("DEKISUGI_REQUIRE_MIHOMO") or "").strip().lower() in ("1", "true", "yes")


class TestOverridesAndNodes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(DEFAULT_YAML_PATH, "r", encoding="utf-8") as f:
            cls.base_default = f.read()
        cls.mihomo_bin = _resolve_mihomo_bin()
        cls.require_mihomo = _require_mihomo()
        cls.tmp_root = tempfile.mkdtemp(prefix="dekisugi_ov_test_")
        cls.rules_dst = os.path.join(cls.tmp_root, "rules")
        if os.path.isdir(RULES_DIR):
            shutil.copytree(RULES_DIR, cls.rules_dst)
        os.makedirs(os.path.join(cls.tmp_root, "proxies"), exist_ok=True)
        # Copy GeoData only when present alongside the resolved mihomo binary
        if cls.mihomo_bin:
            cand_cfg = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(cls.mihomo_bin))), "config")
            for fn in ("geoip.metadb", "GeoSite.dat"):
                src = os.path.join(cand_cfg, fn)
                if os.path.isfile(src):
                    shutil.copy2(src, os.path.join(cls.tmp_root, fn))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_root, ignore_errors=True)

    def _run_mihomo_test(self, file_name, yaml_text, work_dir=None):
        if not self.mihomo_bin:
            if self.require_mihomo:
                self.fail("DEKISUGI_REQUIRE_MIHOMO=1 but mihomo binary was not found.")
            self.skipTest("mihomo binary not provided")
        target_dir = work_dir or self.tmp_root
        os.makedirs(target_dir, exist_ok=True)
        cfg_path = os.path.join(target_dir, file_name)
        with open(cfg_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(yaml_text)
        res = subprocess.run(
            [self.mihomo_bin, "-d", target_dir, "-f", cfg_path, "-t"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return res.returncode, (res.stdout + "\n" + res.stderr).strip()

    def _assert_spans_valid(self, line, spans, label):
        prev_end = 0
        for sp in spans:
            self.assertGreaterEqual(sp.start, prev_end, f"{label}: overlapping span {sp}")
            self.assertGreater(sp.length, 0, f"{label}: non-positive span {sp}")
            self.assertLessEqual(sp.start + sp.length, len(line), f"{label}: out-of-bounds span {sp}")
            prev_end = sp.start + sp.length

    def _build_all_12_uri_entries(self):
        b64_ss = base64.b64encode(b"aes-256-gcm:test-pass-123").decode("ascii")
        b64_ss2022_key = base64.b64encode(bytes(16)).decode("ascii")
        b64_ss2022_user = base64.b64encode(f"2022-blake3-aes-128-gcm:{b64_ss2022_key}".encode("utf-8")).decode("ascii")
        vmess_json = (
            '{"v":"2","ps":"VMess-Test","add":"203.0.113.30","port":"443",'
            f'"id":"{DUMMY_UUID}","aid":"0","scy":"auto","net":"ws",'
            '"host":"example.com","path":"/ws","tls":"tls","sni":"example.com"}'
        )
        b64_vmess = base64.b64encode(vmess_json.encode("utf-8")).decode("ascii")
        uri_batch = "\n".join([
            f"ss://{b64_ss}@203.0.113.10:8388#SS-Classic",
            f"ss://{b64_ss2022_user}@203.0.113.11:9998#SS-2022",
            (
                f"vless://{DUMMY_UUID}@203.0.113.12:443?encryption=none&flow=xtls-rprx-vision"
                f"&security=reality&sni=example.com&fp=chrome&pbk={DUMMY_PBK}&sid={DUMMY_SID}&type=tcp#VLESS-Real"
            ),
            f"vmess://{b64_vmess}",
            "trojan://trojan-pwd@203.0.113.13:443?sni=example.com&fp=chrome#Trojan-Test",
            "hy2://hy2-pwd@203.0.113.14:443?sni=example.com&insecure=1&obfs=salamander&obfs-password=obfspwd#Hy2-Test",
            f"tuic://{DUMMY_UUID}:tuicpwd@203.0.113.15:443?sni=example.com&alpn=h3&congestion_control=bbr&udp_relay_mode=native#TUIC-Test",
            "anytls://anytlspwd@203.0.113.16:443?sni=example.com&insecure=1#AnyTLS-Test",
            "socks5://user1:pass1@203.0.113.17:1080#SOCKS5-Uri",
            "203.0.113.18:1081:resuser:respass#SOCKS5-Raw",
            "http://plainuser:plainpass@203.0.113.22:8080#HTTP-Test",
            "https://httpuser:httppass@203.0.113.19:8443#HTTPS-Test",
        ])
        ok, entries, err = parse_import_text(uri_batch, CustomNodeRole.DIRECT, [])
        return ok, entries, err

    # ---- C1: Extract verbatim blocks ----
    def test_c01_extract_top_level_blocks_verbatim(self):
        raw_dns = extract_top_level_block_raw(self.base_default, "dns")
        raw_sniffer = extract_top_level_block_raw(self.base_default, "sniffer")
        raw_hosts = extract_top_level_block_raw(self.base_default, "hosts")
        self.assertTrue(raw_dns.startswith("dns:"))
        self.assertIn("listen: 0.0.0.0:1053", raw_dns)
        self.assertIn("https://223.5.5.5/dns-query#🌐 Direct", raw_dns)
        self.assertIn("rule-set:CN_Domain,Private_Domain", raw_dns)
        self.assertTrue(raw_sniffer.startswith("sniffer:"))
        self.assertIn("ports: [80, 8080-8880]", raw_sniffer)
        self.assertIn("+.io.mi.com", raw_sniffer)
        self.assertTrue(raw_hosts.startswith("hosts:"))
        self.assertIn("services.googleapis.cn: services.googleapis.com", raw_hosts)
        self.assertEqual(extract_top_level_block_raw(self.base_default, "nonexistent-key"), "")

    # ---- C2: Whole-block replacement (zero ghost fields) ----
    def test_c02_whole_block_replacement_zero_ghost_fields(self):
        new_dns = "dns:\n  enable: true\n  enhanced-mode: redir-host\n  nameserver:\n    - 1.1.1.1\n"
        asm_dns = assemble_runtime_yaml(self.base_default, dns_yaml=new_dns)
        asm_dns_block = extract_top_level_block_raw(asm_dns, "dns")
        self.assertIn("enhanced-mode: redir-host", asm_dns_block)
        self.assertIn("- 1.1.1.1", asm_dns_block)
        self.assertNotIn("listen: 0.0.0.0:1053", asm_dns_block)
        self.assertNotIn("myqnapcloud.com", asm_dns_block)
        self.assertNotIn("nameserver-policy:", asm_dns_block)
        self.assertIn("DOMAIN-SUFFIX,myqnapcloud.com,🌐 Direct", asm_dns)

        new_dns_bang = "dns!:\n  enable: true\n  enhanced-mode: fake-ip\n  nameserver:\n    - 223.5.5.5\n"
        asm_dns_bang = assemble_runtime_yaml(self.base_default, dns_yaml=new_dns_bang)
        self.assertNotIn("dns!:", asm_dns_bang)
        self.assertIn("\ndns:\n", asm_dns_bang)
        self.assertNotIn("listen: 0.0.0.0:1053", asm_dns_bang)

        new_hosts = "hosts:\n  nas.local: 192.0.2.50\n"
        asm_hosts = assemble_runtime_yaml(self.base_default, hosts_yaml=new_hosts)
        self.assertIn("nas.local: 192.0.2.50", asm_hosts)
        self.assertNotIn("services.googleapis.cn", asm_hosts)

        new_sniffer = "sniffer:\n  enable: false\n"
        asm_sniffer = assemble_runtime_yaml(self.base_default, sniffer_yaml=new_sniffer)
        self.assertIn("sniffer:\n  enable: false", asm_sniffer)
        self.assertNotIn("override-destination:", asm_sniffer)

    # ---- C3: Rules operators (+rules, rules+, bare rules) ----
    def test_c03_rules_prepend_insert_before_match_and_replace(self):
        ov_r1 = '+rules:\n  - "DOMAIN-SUFFIX,prepend1.test,🌐 Direct"\n  - "DOMAIN-SUFFIX,prepend2.test,🌐 Direct"\n'
        m_r1 = assemble_runtime_yaml(self.base_default, rules_yaml=ov_r1)
        i_hdr = m_r1.index("\nrules:")
        i_pre1 = m_r1.index("DOMAIN-SUFFIX,prepend1.test,🌐 Direct")
        i_pre2 = m_r1.index("DOMAIN-SUFFIX,prepend2.test,🌐 Direct")
        i_match1 = m_r1.index("MATCH,Final")
        self.assertTrue(i_hdr < i_pre1 < i_pre2 < i_match1)

        ov_r2 = 'rules+:\n  - "DOMAIN-SUFFIX,before-match.test,Main Proxy"\n'
        m_r2 = assemble_runtime_yaml(self.base_default, rules_yaml=ov_r2)
        self.assertLess(m_r2.index("DOMAIN-SUFFIX,before-match.test,Main Proxy"), m_r2.index("MATCH,Final"))
        self.assertTrue(m_r2.rstrip().endswith("- MATCH,Final"))

        ov_r3 = (
            '+rules:\n  - "DOMAIN-SUFFIX,top.test,🌐 Direct"\n'
            'rules+:\n  - "DOMAIN-SUFFIX,tail-before-match.test,Main Proxy"\n'
        )
        m_r3 = assemble_runtime_yaml(self.base_default, rules_yaml=ov_r3)
        self.assertTrue(
            0
            < m_r3.index("DOMAIN-SUFFIX,top.test,🌐 Direct")
            < m_r3.index("RULE-SET,CN_IP,🌐 Direct")
            < m_r3.index("DOMAIN-SUFFIX,tail-before-match.test,Main Proxy")
            < m_r3.index("MATCH,Final")
        )

        no_match_base = "mixed-port: 7890\nrules:\n  - DOMAIN-SUFFIX,alpha.test,DIRECT\n"
        m_nm = assemble_runtime_yaml(
            no_match_base,
            rules_yaml='rules+:\n  - "DOMAIN-SUFFIX,beta.test,DIRECT"\n',
        )
        self.assertGreater(m_nm.index("beta.test"), m_nm.index("alpha.test"))

        ov_r4 = 'rules:\n  - "DOMAIN-SUFFIX,only.test,🌐 Direct"\n  - "MATCH,Final"\n'
        m_r4 = assemble_runtime_yaml(self.base_default, rules_yaml=ov_r4)
        r_tail = m_r4[m_r4.index("\nrules:") :]
        self.assertEqual(len(re.findall(r"(?m)^  - ", r_tail)), 2)
        self.assertIn("only.test", r_tail)

    # ---- C4: Anchors, 21 commented region refs & LF ----
    def test_c04_anchors_commented_region_refs_and_lf(self):
        new_dns = "dns:\n  enable: true\n  enhanced-mode: redir-host\n  nameserver:\n    - 1.1.1.1\n"
        asm_dns = assemble_runtime_yaml(self.base_default, dns_yaml=new_dns)
        for anchor in ("&Time", "&p", "<<: *p", "&A", "&proxy_groups", "&Filter_JP"):
            self.assertIn(anchor, asm_dns, f"Missing anchor {anchor}")
        comment_count = sum(
            1
            for reg in ("JP", "TW", "HK", "US", "SG", "KR", "Others")
            for pre in ("Main-", "Back-", "Extra-")
            if f"# - {pre}{reg}" in asm_dns
        )
        self.assertEqual(comment_count, 21)
        self.assertNotIn("\r", asm_dns)

    # ---- C5: Equivalence helper ----
    def test_c05_yaml_block_equivalence(self):
        raw_dns = extract_top_level_block_raw(self.base_default, "dns")
        raw_dns_crlf = raw_dns.replace("\n", "\r\n") + "\r\n\r\n"
        self.assertTrue(are_yaml_blocks_equivalent(raw_dns, raw_dns_crlf))
        alt_dns = "dns:\n  enable: true\n  nameserver:\n    - 1.1.1.1\n"
        self.assertFalse(are_yaml_blocks_equivalent(raw_dns, alt_dns))

    # ---- C6: Validate override parts & line numbers ----
    def test_c06_validate_override_part(self):
        validate_override_part("ports", 'mixed-port: 7895\nsecret: ""\n')
        validate_override_part("dns", "dns:\n  enable: true\n")
        validate_override_part("rules", '+rules:\n  - "DOMAIN,a.com,DIRECT"\nrules+:\n  - "DOMAIN,b.com,DIRECT"\n')

        invalid_cases = [
            ("ports", "dns:\n  enable: true\n", False),
            ("dns", "hosts:\n  a.local: 192.0.2.1\n", False),
            ("dns", "+dns:\n  enable: true\n", False),
            ("sniffer", "sniffer+:\n  enable: true\n", False),
            ("rules", "hosts:\n  a.local: 192.0.2.1\n", False),
            ("dns", "dns:\n\tenable: true\n", True),
            ("hosts", 'hosts:\n  a.local: "unclosed\n', True),
            ("sniffer", "sniffer:\n  skip-domain: [a, b\n", True),
        ]
        for part, content, require_line in invalid_cases:
            with self.assertRaises(YamlParseException, msg=f"Expected YamlParseException for {part}: {content!r}") as ctx:
                validate_override_part(part, content)
            if require_line:
                self.assertGreater(ctx.exception.line_number, 0)

    # ---- C7: Ports model normalization & round-trip ----
    def test_c07_ports_model_round_trip(self):
        ok, norm, _ = try_normalize_port_input("7899")
        self.assertTrue(ok and norm == "7899")
        ok, _, _ = try_normalize_port_input("99999")
        self.assertFalse(ok)
        ok, norm, _ = try_normalize_controller_input("9099")
        self.assertTrue(ok and norm == "127.0.0.1:9099")
        ok, norm, _ = try_normalize_controller_input("0.0.0.0:9099")
        self.assertTrue(ok and norm == "0.0.0.0:9099")
        ok, norm, _ = try_normalize_controller_input("[::1]:9099")
        self.assertTrue(ok and norm == "[::1]:9099")
        ok, _, _ = try_normalize_controller_input("0.0.0.0:99999")
        self.assertFalse(ok)

        pm = OverridePortsModel()
        pm.mixed_port = "7899"
        pm.tproxy_port = "1537"
        pm.external_controller = "127.0.0.1:9099"
        pm.has_secret_override = True
        pm.secret = ""
        ports_yaml = apply_ports_model_to_override("", pm)
        self.assertIn("mixed-port: 7899", ports_yaml)
        self.assertIn('secret: ""', ports_yaml)
        self.assertNotIn("redir-port:", ports_yaml)

        pm_back = extract_ports_model(ports_yaml)
        self.assertEqual(pm_back.mixed_port, "7899")
        self.assertEqual(pm_back.tproxy_port, "1537")
        self.assertEqual(pm_back.external_controller, "127.0.0.1:9099")
        self.assertTrue(pm_back.has_secret_override)
        self.assertEqual(pm_back.secret, "")

    # ---- C8: Real mihomo -t validation across modes ----
    def test_c08_mihomo_validate_modes(self):
        c8a = assemble_runtime_yaml(
            self.base_default,
            ports_yaml="mixed-port: 7895\n",
            dns_yaml="dns:\n  enable: true\n  enhanced-mode: fake-ip\n  listen: 0.0.0.0:1053\n  nameserver:\n    - 223.5.5.5\n",
            sniffer_yaml="sniffer:\n  enable: false\n",
            hosts_yaml="hosts:\n  nas.local: 192.0.2.50\n",
        )
        rc, out = self._run_mihomo_test("c08a.yaml", c8a)
        self.assertEqual(rc, 0, f"C8a failed: {out}")

        c8b = assemble_runtime_yaml(
            self.base_default,
            rules_yaml='+rules:\n  - "DOMAIN-SUFFIX,top.local,🌐 Direct"\nrules+:\n  - "DOMAIN-SUFFIX,before-match.local,Main Proxy"\n',
        )
        rc, out = self._run_mihomo_test("c08b.yaml", c8b)
        self.assertEqual(rc, 0, f"C8b failed: {out}")

        c8c = assemble_runtime_yaml(
            self.base_default,
            rules_yaml='rules:\n  - "DOMAIN-SUFFIX,only.local,🌐 Direct"\n  - "MATCH,Final"\n',
        )
        rc, out = self._run_mihomo_test("c08c.yaml", c8c)
        self.assertEqual(rc, 0, f"C8c failed: {out}")

        strict_native = (
            "mixed-port: 7890\nallow-lan: false\nmode: rule\n"
            'external-controller: 127.0.0.1:9090\nsecret: ""\n'
            "proxies:\n  - { name: MyDirect, type: direct }\n"
            "proxy-groups:\n  - name: MyCustomProxy\n    type: select\n    proxies:\n      - MyDirect\n"
            "rules:\n  - MATCH,MyCustomProxy\n"
        )
        c8d = assemble_runtime_yaml(strict_native, ports_yaml="mixed-port: 7899\nexternal-controller: 127.0.0.1:9099\n")
        rc, out = self._run_mihomo_test("c08d.yaml", c8d)
        self.assertEqual(rc, 0, f"C8d failed: {out}")

        c8e = assemble_runtime_yaml(strict_native, rules_yaml='+rules:\n  - "DOMAIN-SUFFIX,x.test,🌐 Direct"\n')
        rc, _ = self._run_mihomo_test("c08e.yaml", c8e)
        self.assertNotEqual(rc, 0, "C8e should fail if enhanced rules leak into native")

        c8f = assemble_runtime_yaml(
            self.base_default,
            rules_yaml='+rules:\n  - "INVALID-RULE-TYPE,example.com,NoSuchGroup"\n',
        )
        rc, _ = self._run_mihomo_test("c08f.yaml", c8f)
        self.assertNotEqual(rc, 0, "C8f should reject invalid Mihomo rule")

    # ---- C9: Legacy single-file override.yaml migration + real mihomo -t ----
    def test_c09_legacy_override_migration(self):
        legacy_a = 'redir-port: 7895\nsecret: "test-secret-val"\n'
        p_a, d_a, s_a, h_a, r_a = split_legacy_override_to_parts(legacy_a, self.base_default)
        self.assertIn("redir-port: 7895", p_a)
        self.assertIn('secret: "test-secret-val"', p_a)
        self.assertFalse(any(has_effective_override_content(x) for x in (d_a, s_a, h_a, r_a)))
        rc, out = self._run_mihomo_test("c09a.yaml", assemble_runtime_yaml(self.base_default, p_a, d_a, s_a, h_a, r_a))
        self.assertEqual(rc, 0, f"C9a failed: {out}")

        legacy_b = (
            "dns:\n  +fake-ip-filter:\n    - \"+.legacy-test.local\"\n"
            "sniffer!:\n  enable: false\n"
            "hosts:\n  legacy-nas.local: 192.0.2.99\n"
            '+rules:\n  - "DOMAIN-SUFFIX,legacy-top.local,🌐 Direct"\n'
            'rules+:\n  - "DOMAIN-SUFFIX,legacy-tail.local,Main Proxy"\n'
        )
        p_b, d_b, s_b, h_b, r_b = split_legacy_override_to_parts(legacy_b, self.base_default)
        self.assertFalse(has_effective_override_content(p_b))
        self.assertIn("enhanced-mode:", d_b)
        self.assertIn("legacy-test.local", d_b)
        self.assertIn("nameserver:", d_b)
        self.assertNotIn("+fake-ip-filter:", d_b)
        self.assertTrue(s_b.lstrip().startswith("sniffer:"))
        self.assertNotIn("sniffer!:", s_b)
        self.assertIn("legacy-nas.local", h_b)
        self.assertIn("+rules:", r_b)
        self.assertIn("rules+:", r_b)
        rc, out = self._run_mihomo_test("c09b.yaml", assemble_runtime_yaml(self.base_default, p_b, d_b, s_b, h_b, r_b))
        self.assertEqual(rc, 0, f"C9b failed: {out}")

        legacy_c = 'rules!:\n  - "DOMAIN-SUFFIX,only-legacy.local,🌐 Direct"\n  - "MATCH,Final"\n'
        p_c, d_c, s_c, h_c, r_c = split_legacy_override_to_parts(legacy_c, self.base_default)
        self.assertTrue(r_c.lstrip().startswith("rules:"))
        self.assertNotIn("rules!:", r_c)
        rc, out = self._run_mihomo_test("c09c.yaml", assemble_runtime_yaml(self.base_default, p_c, d_c, s_c, h_c, r_c))
        self.assertEqual(rc, 0, f"C9c failed: {out}")

    # ---- C10: Disabled overrides CSV ----
    def test_c10_disabled_overrides_csv(self):
        self.assertEqual(len(parse_disabled_overrides_csv("")), 0)
        parsed = parse_disabled_overrides_csv("RULES, ports, invalid; dns , DNS , hosts")
        self.assertEqual(set(parsed), {"dns", "hosts", "rules"})
        self.assertNotIn("ports", parsed)
        self.assertEqual(format_disabled_overrides_csv(parsed), "dns,hosts,rules")
        self.assertEqual(format_disabled_overrides_csv(["rules", "sniffer", "ports", "foo", "SNIFFER"]), "sniffer,rules")

    # ---- C11: Morandi YAML / URI syntax highlighter ----
    def test_c11_yaml_highlighter_tokens(self):
        cases = [
            ("# full comment line", ["Comment"], "C11a"),
            ("+rules:", ["OverrideKey", "Punct"], "C11b"),
            ("rules+:", ["OverrideKey", "Punct"], "C11c"),
            ("  enable: true # toggle", ["Key", "Punct", "BoolNull", "Comment"], "C11d"),
            ("  listen: 0.0.0.0:1053", ["Key", "Punct", "Number"], "C11e"),
            ('  - "DOMAIN-SUFFIX,top.local,🌐 Direct" # 中文注释', ["Punct", "String", "Comment"], "C11f"),
        ]
        for ln, expected, tag in cases:
            spans = tokenize_yaml_line(ln)
            self._assert_spans_valid(ln, spans, tag)
            self.assertEqual([s.kind.name for s in spans], expected, tag)

        uri = f"vless://{DUMMY_UUID}@203.0.113.12:443?security=reality&sni=example.com#🇺🇸 US-Reality"
        sp7 = tokenize_yaml_line(uri)
        self._assert_spans_valid(uri, sp7, "C11g")
        self.assertGreaterEqual(len(sp7), 4)
        self.assertEqual(sp7[0].kind, YamlTokenKind.OverrideKey)
        self.assertTrue(any(s.kind == YamlTokenKind.Key for s in sp7))
        self.assertEqual(sp7[-1].kind, YamlTokenKind.String)

    # ---- C12: Multi-protocol URI & forgiving YAML import ----
    def test_c12_custom_node_parser_protocols_and_forgiving_yaml(self):
        ok, entries, err = self._build_all_12_uri_entries()
        self.assertTrue(ok, err)
        self.assertEqual(len(entries), 12)

        yaml_import = (
            "- name: YAML-SS\n  type: ss\n  server: 203.0.113.20\n  port: 9001\n"
            '  cipher: aes-256-gcm\n  password: "yaml-password"\n  udp: true\n'
            "- name: YAML-SS\n  type: socks5\n  server: 203.0.113.21\n  port: 1080\n"
        )
        ok_y, ent_y, err_y = parse_import_text(yaml_import, CustomNodeRole.RELAY_EXIT, ["SS-Classic"])
        self.assertTrue(ok_y, err_y)
        self.assertEqual(len(ent_y), 2)
        self.assertEqual(ent_y[0].name, "YAML-SS")
        self.assertEqual(ent_y[1].name, "YAML-SS-2")
        self.assertTrue(ent_y[0].use_chain_relay and ent_y[1].use_chain_relay)

        vless_sci = (
            f"vless://{DUMMY_UUID}@203.0.113.12:443?encryption=none&flow=xtls-rprx-vision"
            f"&security=reality&sni=example.com&fp=chrome&pbk={DUMMY_PBK}&sid=1234e567&type=tcp#VLESS-SciSid"
        )
        ok_s, ent_s, err_s = parse_import_text(vless_sci, CustomNodeRole.DIRECT, [])
        self.assertTrue(ok_s and len(ent_s) == 1, err_s)
        sci_yaml = serialize_nodes_yaml_file(ent_s)
        self.assertIn('short-id: "1234e567"', sci_yaml)

        fenced = '```yaml\n\t  - name: Fenced-SS\n\t    type: ss\n\t    server: 203.0.113.30\n\t    port: 8388\n\t    cipher: aes-256-gcm\n\t    password: "pwd123"\n```'
        ok_f, ent_f, err_f = parse_import_text(fenced, CustomNodeRole.DIRECT, [])
        self.assertTrue(ok_f and len(ent_f) == 1 and ent_f[0].name == "Fenced-SS", err_f)

        drag = (
            "- name: Drag-1\n    type: vless\n    server: 203.0.113.12\n    port: 443\n"
            f"    uuid: {DUMMY_UUID}\n    network: tcp\n    tls: true\n    udp: true\n"
            "    flow: xtls-rprx-vision\n    packet-encoding: xudp\n    servername: example.com\n"
            f"    client-fingerprint: chrome\n    reality-opts:\n      public-key: {DUMMY_PBK}\n      short-id: 1234e567\n"
            '  - name: Drag-2\n    type: ss\n    server: 203.0.113.10\n    port: 9998\n    cipher: aes-256-gcm\n    password: "drag-pwd"'
        )
        ok_d, ent_d, err_d = parse_import_text(drag, CustomNodeRole.DIRECT, [])
        self.assertTrue(ok_d and len(ent_d) == 2, err_d)
        self.assertIn('short-id: "1234e567"', ent_d[0].raw_yaml)

        ok_tf, ent_tf, err_tf = parse_import_text(
            'type: shadowsocks\nserver: 203.0.113.31\nport: 8388\ncipher: aes-256-gcm\npassword: "pwd"',
            CustomNodeRole.DIRECT,
            [],
        )
        self.assertTrue(ok_tf and len(ent_tf) == 1, err_tf)
        self.assertEqual(ent_tf[0].type, "ss")
        self.assertEqual(ent_tf[0].name, "SS-203.0.113.31:8388")

        ok_fl, ent_fl, err_fl = parse_import_text(
            '{ name: Flow-Hy2, type: hy2, server: 203.0.113.32, port: 443, password: "pwd" }',
            CustomNodeRole.DIRECT,
            [],
        )
        self.assertTrue(ok_fl and len(ent_fl) == 1, err_fl)
        self.assertEqual(ent_fl[0].type, "hysteria2")
        self.assertEqual(ent_fl[0].name, "Flow-Hy2")

        # 3-state RELAY_ENTRY persistence round-trip & single-node validation
        ent_tf[0].role = CustomNodeRole.RELAY_ENTRY
        sync_flags_to_raw_yaml(ent_tf[0])
        roundtrip_yaml = serialize_nodes_yaml_file(ent_tf)
        self.assertIn("x-dekisugi-relay-entry: true", roundtrip_yaml)
        rt_entries = parse_nodes_yaml_file(roundtrip_yaml)
        self.assertEqual(len(rt_entries), 1)
        self.assertEqual(rt_entries[0].role, CustomNodeRole.RELAY_ENTRY)
        v_ok, v_entry, v_err = validate_single_node_yaml(ent_tf[0].raw_yaml)
        self.assertTrue(v_ok, v_err)
        self.assertIsNotNone(v_entry)

    # ---- C13: Full Chain-Relay assembly + real mihomo -t ----
    def test_c13_chain_relay_assembly_and_mihomo_validation(self):
        relay_nodes_yaml = (
            "proxies:\n"
            '  - name: "🇺🇸 Test-Relay"\n    type: ss\n    server: 203.0.113.10\n    port: 9998\n'
            '    cipher: aes-256-gcm\n    password: "test-password"\n    udp: true\n    dialer-proxy: Chain-Relay\n'
            '  - name: "🇯🇵 Test-Entry"\n    type: vless\n    server: 203.0.113.10\n    port: 443\n'
            f"    uuid: {DUMMY_UUID}\n    network: tcp\n    tls: true\n    udp: true\n"
            "    flow: xtls-rprx-vision\n    packet-encoding: xudp\n    servername: example.com\n"
            f"    client-fingerprint: chrome\n    reality-opts:\n      public-key: {DUMMY_PBK}\n      short-id: {DUMMY_SID}\n"
            "    x-dekisugi-relay-entry: true\n"
            '  - name: "🇺🇸 Test-Direct"\n    type: ss\n    server: 203.0.113.15\n    port: 8388\n'
            '    cipher: aes-256-gcm\n    password: "test-direct-password"\n    udp: true\n'
        )
        asm_a = assemble_runtime_yaml(self.base_default, nodes_yaml=relay_nodes_yaml)
        self.assertIn("&proxy_groups", asm_a)
        self.assertIn("<<: *A_Select", asm_a)
        self.assertIn("- name: Chain-Relay", asm_a)
        cr_a = re.search(r"(?s)- name: Chain-Relay.*?(?=\n  - name: )", asm_a)
        self.assertIsNotNone(cr_a)
        cr_text = cr_a.group(0)
        self.assertNotIn("Main-HK", cr_text)
        self.assertIn("Test-Entry", cr_text)
        self.assertNotIn("Test-Direct", cr_text)
        self.assertNotIn("Test-Relay", cr_text)
        self.assertNotIn("x-dekisugi-relay-entry", asm_a)
        self.assertNotIn("x-dekisugi-disabled", asm_a)

        rc, out = self._run_mihomo_test("c13a.yaml", asm_a)
        self.assertEqual(rc, 0, f"C13a failed: {out}")

        # Scientific short-id VLESS node
        vless_sci = (
            f"vless://{DUMMY_UUID}@203.0.113.12:443?encryption=none&flow=xtls-rprx-vision"
            f"&security=reality&sni=example.com&fp=chrome&pbk={DUMMY_PBK}&sid=1234e567&type=tcp#VLESS-SciSid"
        )
        ok_s, ent_s, _ = parse_import_text(vless_sci, CustomNodeRole.DIRECT, [])
        self.assertTrue(ok_s)
        rc, out = self._run_mihomo_test("c13e_sci.yaml", assemble_runtime_yaml(self.base_default, nodes_yaml=serialize_nodes_yaml_file(ent_s)))
        self.assertEqual(rc, 0, f"C13e failed: {out}")

        # Direct-only omits Chain-Relay
        direct_only = "proxies:\n  - name: Solo-Node\n    type: socks5\n    server: 203.0.113.20\n    port: 1080\n    udp: true\n"
        asm_b = assemble_runtime_yaml(self.base_default, nodes_yaml=direct_only)
        self.assertNotIn("- name: Chain-Relay", asm_b)
        rc, out = self._run_mihomo_test("c13b.yaml", asm_b)
        self.assertEqual(rc, 0, f"C13b failed: {out}")

        # All 12 parsed protocols
        ok_all, all_entries, _ = self._build_all_12_uri_entries()
        self.assertTrue(ok_all)
        rc, out = self._run_mihomo_test("c13c.yaml", assemble_runtime_yaml(self.base_default, nodes_yaml=serialize_nodes_yaml_file(all_entries)))
        self.assertEqual(rc, 0, f"C13c failed: {out}")

        # 2-sub base exposes visible Main-HK / Back-HK while hiding Extra-HK
        two_sub = re.sub(r"(?m)^(  - name: (?:Main|Back)-HK\n)    hidden: true\n", r"\1", self.base_default)
        asm_d = assemble_runtime_yaml(two_sub, nodes_yaml=relay_nodes_yaml)
        cr_d = re.search(r"(?s)- name: Chain-Relay.*?(?=\n  - name: )", asm_d)
        self.assertIsNotNone(cr_d)
        self.assertIn("Main-HK", cr_d.group(0))
        self.assertIn("Back-HK", cr_d.group(0))
        self.assertNotIn("Extra-HK", cr_d.group(0))
        rc, out = self._run_mihomo_test("c13d.yaml", asm_d)
        self.assertEqual(rc, 0, f"C13d failed: {out}")

        # Combined fenced + drag + type-first + flow-map YAML nodes
        _, e1, _ = parse_import_text('```yaml\n\t  - name: Fenced-SS\n\t    type: ss\n\t    server: 203.0.113.30\n\t    port: 8388\n\t    cipher: aes-256-gcm\n\t    password: "pwd123"\n```', CustomNodeRole.DIRECT, [])
        _, e2, _ = parse_import_text('type: shadowsocks\nserver: 203.0.113.31\nport: 8388\ncipher: aes-256-gcm\npassword: "pwd"', CustomNodeRole.DIRECT, [])
        _, e3, _ = parse_import_text('{ name: Flow-Hy2, type: hy2, server: 203.0.113.32, port: 443, password: "pwd" }', CustomNodeRole.DIRECT, [])
        combined_yaml = serialize_nodes_yaml_file(e1 + e2 + e3)
        rc, out = self._run_mihomo_test("c13f.yaml", assemble_runtime_yaml(self.base_default, nodes_yaml=combined_yaml))
        self.assertEqual(rc, 0, f"C13f failed: {out}")

    # ---- C14: Security & robustness helpers ----
    def test_c14_sha256_fail_closed_loopback_and_yaml_extractors(self):
        import hashlib

        sha_file = os.path.join(self.tmp_root, "sha_check.bin")
        data = b"dekisugi-sha-test"
        with open(sha_file, "wb") as f:
            f.write(data)
        real_sha = hashlib.sha256(data).hexdigest()

        self.assertFalse(UpdateService.verify_file_sha256(sha_file, ""))
        self.assertFalse(UpdateService.verify_file_sha256(sha_file, "   "))
        self.assertFalse(UpdateService.verify_file_sha256(sha_file, "zzzz"))
        self.assertFalse(UpdateService.verify_file_sha256(sha_file, "0" * 64))
        self.assertTrue(UpdateService.verify_file_sha256(sha_file, real_sha.lower()))

        for loc in ("127.0.0.1:7890", "localhost:7890", "[::1]:7890", "0.0.0.0:7890", "http://127.0.0.1:7890"):
            self.assertTrue(is_loopback_proxy_host(loc), loc)
        for ext in ("198.51.100.5:8080", "proxy.corp.local:8080", "http://198.51.100.6:8080"):
            self.assertFalse(is_loopback_proxy_host(ext), ext)

        sample = 'external-controller: "127.0.0.1:9099"\nsecret: "my-test-secret"\n'
        self.assertEqual(extract_external_controller_from_yaml(sample), "127.0.0.1:9099")
        self.assertEqual(extract_secret_from_yaml(sample), "my-test-secret")

    # ---- C15: YAML edge-syntax regression tests ----
    def test_c15_yaml_edge_syntax_and_mihomo_validation(self):
        edge_hosts = (
            "hosts:\n"
            '  "edge.local": "192.0.2.10" # trailing comment after quoted value\n'
            '  "esc.local": \'foo:bar#baz\'\n'
        )
        edge_dns = (
            "dns:\n  enable: true\n  enhanced-mode: fake-ip\n  listen: 0.0.0.0:1053\n"
            "  fake-ip-filter:\n"
            '    - "+.edge:test.local" # keep colon\n'
            "    - 'a#b.local'\n"
            "  nameserver:\n"
            '    - "https://223.5.5.5/dns-query#🌐 Direct"\n'
        )
        asm_e1 = assemble_runtime_yaml(self.base_default, dns_yaml=edge_dns, hosts_yaml=edge_hosts)
        self.assertIn('"esc.local": \'foo:bar#baz\'', asm_e1)
        self.assertIn('"+.edge:test.local"', asm_e1)
        self.assertIn("'a#b.local'", asm_e1)
        self.assertIn('"edge.local": "192.0.2.10"', asm_e1)
        self.assertIn("https://223.5.5.5/dns-query#🌐 Direct", asm_e1)

        block_scalar_base = (
            "mixed-port: 7890\n"
            "x-note: &BaseNote |\n  line1: keep\n  line2 # not a comment\n"
            "x-folded: >\n  hello\n  world\n"
            "p_tmpl: &p_base\n  type: direct\n  udp: true\n"
            "proxies:\n  - name: BaseDirect\n    <<: *p_base\n"
            "proxy-groups:\n  - name: Main Proxy\n    type: select\n    proxies:\n      - BaseDirect\n"
            "rules:\n  - MATCH,Main Proxy\n"
        )
        asm_e2 = assemble_runtime_yaml(
            block_scalar_base,
            ports_yaml="mixed-port: 7895\n",
            dns_yaml=edge_dns,
            sniffer_yaml="sniffer:\n  enable: false\n",
            hosts_yaml=edge_hosts,
            rules_yaml='+rules:\n  - "DOMAIN,pre.local,BaseDirect"\n',
        )
        self.assertIn("x-note: &BaseNote |", asm_e2)
        self.assertIn("  line2 # not a comment", asm_e2)
        self.assertIn("x-folded: >", asm_e2)
        self.assertIn("&p_base", asm_e2)
        self.assertIn("<<: *p_base", asm_e2)

        edge_clean = block_scalar_base.replace("x-note: &BaseNote |", "x-note: |")
        edge_merged = assemble_runtime_yaml(
            edge_clean,
            ports_yaml="mixed-port: 7895\n",
            dns_yaml="dns:\n  enable: true\n  enhanced-mode: fake-ip\n  nameserver:\n    - 223.5.5.5\n",
            sniffer_yaml="sniffer:\n  enable: false\n",
            hosts_yaml='hosts:\n  "edge.local": "192.0.2.10"\n',
            rules_yaml='+rules:\n  - "DOMAIN,pre.local,BaseDirect"\n',
        )
        edge_dir = os.path.join(self.tmp_root, "c15_edge")
        rc, out = self._run_mihomo_test("edge_alias.yaml", edge_merged, work_dir=edge_dir)
        self.assertEqual(rc, 0, f"C15c failed: {out}")


if __name__ == "__main__":
    unittest.main()
