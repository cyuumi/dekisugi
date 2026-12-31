#!/usr/bin/env python3
"""
Check source hygiene and assemble triple-variant Linux release archives for Dekisugi:
  - dekisugi-linux-amd64-<ver>.tar.gz             (Standard, GOAMD64=v3 AVX2 mihomo)
  - dekisugi-linux-amd64-<ver>-compatible.tar.gz  (Compatible, GOAMD64=v1 mihomo)
  - dekisugi-linux-arm64-<ver>.tar.gz             (ARM64 / aarch64 mihomo)
"""

DEFAULT_MIHOMO_TAG = "v1.19.34"

PINNED_MIHOMO_SHA256 = {
    "v1.19.34": {
        "mihomo-linux-amd64-v1.19.34.gz": "223fab877e5795ce780ba39902e5f0b1113c1256ae244a7160f1165e017e9ccc",
        "mihomo-linux-amd64-compatible-v1.19.34.gz": "2763f5b414527f7baf6dc57e3f82f3ab561eedf34bfd7c2f2cde1f7e592efe06",
        "mihomo-linux-arm64-v1.19.34.gz": "daaf78a6240a282cdfd75bcbf98fe321f6bd52765cc29e79f344191198f0b50f",
    }
}

import argparse
import ast
import builtins
import gzip
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile


TEXT_SCAN_FILES = [
    "dekisugi.py",
    "qrcodegen.py",
    "Start_Dekisugi.sh",
    "Dekisugi.desktop",
    "README.md",
    "CHANGELOG.md",
    "THIRD_PARTY_NOTICES.md",
    "LICENSE",
    "config/default.yaml",
]

LEAK_PATTERNS = [
    ("personal_linux_home", re.compile(r"/home/[A-Za-z0-9._-]+")),
    ("personal_win_home", re.compile(r"C:\\\\Users\\\\[A-Za-z0-9._-]+|C:\\Users\\[A-Za-z0-9._-]+")),
    ("github_pat", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("sub_token_url", re.compile(r"https?://[^\s\"'<>]+[?&](?:token|key|sub|password)=[A-Za-z0-9._-]{8,}", re.IGNORECASE)),
]

YAML_SECRET_PATTERNS = [
    ("yaml_secret", re.compile(r"(?m)^\s*secret\s*:\s*[\"']?[^\s\"'#]+")),
    ("yaml_cred", re.compile(r"(?m)^\s*-?\s*(?:password|uuid)\s*:\s*[\"']?[^\s\"'#]+")),
]


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _find_undefined_names(tree: ast.AST) -> list[tuple[int, str]]:
    """Verify loaded names follow Python LEGB rules (class scope is hidden from nested funcs/lambdas/comps)."""
    builtin_names = set(dir(builtins)) | {
        "__file__", "__name__", "__package__", "__spec__", "__builtins__", "__doc__", "__loader__"
    }

    class _DefCollector(ast.NodeVisitor):
        def __init__(self) -> None:
            self.defs: set[str] = set()

        def _add(self, target: ast.AST) -> None:
            if isinstance(target, ast.Name):
                self.defs.add(target.id)
            elif isinstance(target, (ast.Tuple, ast.List)):
                for elt in target.elts:
                    self._add(elt)
            elif isinstance(target, ast.Starred):
                self._add(target.value)

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            self.defs.add(node.name)

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            self.defs.add(node.name)

        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            self.defs.add(node.name)

        def visit_Import(self, node: ast.Import) -> None:
            for alias in node.names:
                self.defs.add(alias.asname or alias.name.split(".")[0])

        def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
            for alias in node.names:
                if alias.name != "*":
                    self.defs.add(alias.asname or alias.name)

        def visit_Assign(self, node: ast.Assign) -> None:
            for target in node.targets:
                self._add(target)
            self.visit(node.value)

        def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
            self._add(node.target)
            if node.value:
                self.visit(node.value)

        def visit_AugAssign(self, node: ast.AugAssign) -> None:
            self._add(node.target)
            self.visit(node.value)

        def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
            self.defs.add(node.target.id)
            self.visit(node.value)

        def visit_For(self, node: ast.For) -> None:
            self._add(node.target)
            for stmt in node.body + node.orelse:
                self.visit(stmt)

        def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
            self._add(node.target)
            for stmt in node.body + node.orelse:
                self.visit(stmt)

        def visit_With(self, node: ast.With) -> None:
            for item in node.items:
                if item.optional_vars:
                    self._add(item.optional_vars)
            for stmt in node.body:
                self.visit(stmt)

        def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
            if node.name:
                self.defs.add(node.name)
            for stmt in node.body:
                self.visit(stmt)

        def visit_Global(self, node: ast.Global) -> None:
            self.defs.update(node.names)

        def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
            self.defs.update(node.names)

        def visit_Lambda(self, node: ast.Lambda) -> None:
            pass

        def visit_ListComp(self, node: ast.ListComp) -> None:
            pass

        def visit_SetComp(self, node: ast.SetComp) -> None:
            pass

        def visit_DictComp(self, node: ast.DictComp) -> None:
            pass

        def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
            pass

    def _collect_local_defs(stmts: list[ast.stmt]) -> set[str]:
        collector = _DefCollector()
        for stmt in stmts:
            collector.visit(stmt)
        return collector.defs

    class _LEGBVisitor(ast.NodeVisitor):
        def __init__(self) -> None:
            self.scopes: list[tuple[str, set[str]]] = [("builtin", builtin_names)]
            self.undefined: list[tuple[int, str]] = []

        def _collect_targets(self, node: ast.AST, target_set: set[str]) -> None:
            if isinstance(node, ast.Name):
                target_set.add(node.id)
            elif isinstance(node, (ast.Tuple, ast.List)):
                for elt in node.elts:
                    self._collect_targets(elt, target_set)
            elif isinstance(node, ast.Starred):
                self._collect_targets(node.value, target_set)

        def _is_defined(self, name: str) -> bool:
            for idx in range(len(self.scopes) - 1, -1, -1):
                kind, names = self.scopes[idx]
                if idx < len(self.scopes) - 1 and kind == "class":
                    continue
                if name in names:
                    return True
            return False

        def visit_Module(self, node: ast.Module) -> None:
            self.scopes.append(("module", _collect_local_defs(node.body)))
            for stmt in node.body:
                self.visit(stmt)
            self.scopes.pop()

        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            for base in node.bases:
                self.visit(base)
            for kw in node.keywords:
                self.visit(kw.value)
            for dec in node.decorator_list:
                self.visit(dec)
            self.scopes.append(("class", _collect_local_defs(node.body)))
            for stmt in node.body:
                self.visit(stmt)
            self.scopes.pop()

        def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
            for dec in node.decorator_list:
                self.visit(dec)
            for d in node.args.defaults + [x for x in node.args.kw_defaults if x]:
                self.visit(d)
            if node.returns:
                self.visit(node.returns)
            arg_names: set[str] = set()
            for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                arg_names.add(a.arg)
                if a.annotation:
                    self.visit(a.annotation)
            if node.args.vararg:
                arg_names.add(node.args.vararg.arg)
            if node.args.kwarg:
                arg_names.add(node.args.kwarg.arg)
            self.scopes.append(("func", arg_names | _collect_local_defs(node.body)))
            for stmt in node.body:
                self.visit(stmt)
            self.scopes.pop()

        visit_FunctionDef = _visit_func
        visit_AsyncFunctionDef = _visit_func

        def visit_Lambda(self, node: ast.Lambda) -> None:
            for d in node.args.defaults + [x for x in node.args.kw_defaults if x]:
                self.visit(d)
            arg_names = {a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs}
            if node.args.vararg:
                arg_names.add(node.args.vararg.arg)
            if node.args.kwarg:
                arg_names.add(node.args.kwarg.arg)
            self.scopes.append(("func", arg_names))
            self.visit(node.body)
            self.scopes.pop()

        def _visit_comp(self, node: ast.AST, elt_nodes: list[ast.AST]) -> None:
            generators = getattr(node, "generators")
            self.visit(generators[0].iter)
            comp_defs: set[str] = set()
            self.scopes.append(("comp", comp_defs))
            for idx, gen in enumerate(generators):
                if idx > 0:
                    self.visit(gen.iter)
                self._collect_targets(gen.target, comp_defs)
                for cond in gen.ifs:
                    self.visit(cond)
            for elt in elt_nodes:
                self.visit(elt)
            self.scopes.pop()

        def visit_ListComp(self, node: ast.ListComp) -> None:
            self._visit_comp(node, [node.elt])

        def visit_SetComp(self, node: ast.SetComp) -> None:
            self._visit_comp(node, [node.elt])

        def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
            self._visit_comp(node, [node.elt])

        def visit_DictComp(self, node: ast.DictComp) -> None:
            self._visit_comp(node, [node.key, node.value])

        def visit_Name(self, node: ast.Name) -> None:
            if isinstance(node.ctx, ast.Load) and not self._is_defined(node.id):
                self.undefined.append((node.lineno, node.id))

    visitor = _LEGBVisitor()
    visitor.visit(tree)
    return visitor.undefined


def verify_repo_hygiene(root: str) -> None:
    def_path = os.path.join(root, "config", "default.yaml")
    if not os.path.exists(def_path):
        raise RuntimeError(f"Missing {def_path}")

    raw_bytes = open(def_path, "rb").read()
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        raise RuntimeError("config/default.yaml must NOT contain a UTF-8 BOM.")
    txt = raw_bytes.decode("utf-8", errors="strict")
    if "\r" in txt:
        raise RuntimeError("config/default.yaml must use pure LF line endings.")

    pp_m = re.search(r"(?ms)^proxy-providers:\n(?:[ \t]+[^\n]*\n?)*", txt)
    if not pp_m:
        raise RuntimeError("Missing proxy-providers section in config/default.yaml")
    for line in pp_m.group(0).splitlines():
        if re.match(r"^[ \t]+url:", line) and not re.match(r'^[ \t]+url:[ \t]*(?:""|\'\')[ \t]*(?:#.*)?$', line):
            raise RuntimeError(f"Non-empty proxy-providers url detected in config/default.yaml: {line}")

    for label, rx in YAML_SECRET_PATTERNS:
        m = rx.search(txt)
        if m:
            raise RuntimeError(f"Secret/credential pattern ({label}) detected in config/default.yaml: {m.group(0)}")

    desktop_path = os.path.join(root, "Dekisugi.desktop")
    if os.path.exists(desktop_path):
        dt_txt = open(desktop_path, "r", encoding="utf-8").read()
        if "Icon=./dekisugi.png" not in dt_txt:
            raise RuntimeError("Dekisugi.desktop must ship with portable Icon=./dekisugi.png")

    for rel in TEXT_SCAN_FILES:
        fpath = os.path.join(root, rel)
        if not os.path.exists(fpath):
            raise RuntimeError(f"Missing expected repository file: {rel}")
        content = open(fpath, "r", encoding="utf-8", errors="strict").read()
        for label, rx in LEAK_PATTERNS:
            m = rx.search(content)
            if m:
                raise RuntimeError(f"Sensitive/leak pattern ({label}) matched in {rel}: {m.group(0)}")

    py_path = os.path.join(root, "dekisugi.py")
    compile(open(py_path, "r", encoding="utf-8").read(), py_path, "exec")
    qr_path = os.path.join(root, "qrcodegen.py")
    compile(open(qr_path, "r", encoding="utf-8").read(), qr_path, "exec")

    pkg_dir = os.path.join(root, "dekisugi_app")
    if not os.path.isdir(pkg_dir):
        raise RuntimeError(f"Missing modular package directory: {pkg_dir}")
    std_mods = set(getattr(sys, "stdlib_module_names", set()))
    allowed_ext = {"gi", "cairo", "qrcodegen", "dekisugi_app"}
    py_to_check = [py_path, qr_path]
    for cur_root, dirs, files in os.walk(pkg_dir):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for fn in sorted(files):
            if fn.endswith(".py"):
                fpath = os.path.join(cur_root, fn)
                rel = os.path.relpath(fpath, root).replace("\\", "/")
                content = open(fpath, "r", encoding="utf-8", errors="strict").read()
                for label, rx in LEAK_PATTERNS:
                    m = rx.search(content)
                    if m:
                        raise RuntimeError(f"Sensitive/leak pattern ({label}) matched in {rel}: {m.group(0)}")
                compile(content, fpath, "exec")
                py_to_check.append(fpath)

    for fpath in py_to_check:
        tree = ast.parse(open(fpath, "r", encoding="utf-8").read())
        rel = os.path.relpath(fpath, root)
        undef = _find_undefined_names(tree)
        if undef:
            first_ln, first_sym = undef[0]
            raise RuntimeError(f"Undefined symbol '{first_sym}' in {rel}:{first_ln}")
        for node in ast.walk(tree):
            mod = None
            if isinstance(node, ast.Import):
                for a in node.names:
                    mod = a.name.split(".")[0]
                    if mod not in std_mods and mod not in allowed_ext:
                        raise RuntimeError(f"Forbidden external import '{mod}' in {rel}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                mod = node.module.split(".")[0]
                if mod not in std_mods and mod not in allowed_ext:
                    raise RuntimeError(f"Forbidden external import '{mod}' in {rel}")

    tests_dir = os.path.join(root, "tests")
    if os.path.isdir(tests_dir):
        for cur_root, dirs, files in os.walk(tests_dir):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fn in sorted(files):
                if fn.endswith(".py"):
                    fpath = os.path.join(cur_root, fn)
                    rel = os.path.relpath(fpath, root).replace("\\", "/")
                    content = open(fpath, "r", encoding="utf-8", errors="strict").read()
                    for label, rx in LEAK_PATTERNS:
                        m = rx.search(content)
                        if m:
                            raise RuntimeError(f"Sensitive/leak pattern ({label}) matched in {rel}: {m.group(0)}")
                    compile(content, fpath, "exec")

    subprocess.run(["bash", "-n", os.path.join(root, "Start_Dekisugi.sh")], check=True)

    rules_dir = os.path.join(root, "config", "rules")
    mrs_count = len([f for f in os.listdir(rules_dir) if f.endswith(".mrs")])
    list_count = len([f for f in os.listdir(rules_dir) if f.endswith(".list")])
    if mrs_count < 30 or list_count > 0:
        raise RuntimeError(f"Unexpected rules/ state: .mrs={mrs_count}, .list={list_count}")
    if not os.path.exists(os.path.join(rules_dir, "WebRTC.mrs")):
        raise RuntimeError("Missing config/rules/WebRTC.mrs")

    print(f"[hygiene] Passed: UTF-8 no-BOM, LF, py/bash syntax OK, {mrs_count} .mrs rules, zero leaks.")


def _gh_request(url: str, accept: str = "application/vnd.github+json") -> bytes:
    req = urllib.request.Request(url)
    req.add_header("Accept", accept)
    req.add_header("User-Agent", "dekisugi-release-packager")
    tok = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
    if tok and url.startswith("https://api.github.com/"):
        req.add_header("Authorization", f"Bearer {tok}")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def _resolve_release(repo: str, tag: str = "") -> dict:
    if tag and tag.lower() != "latest":
        api = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
    else:
        api = f"https://api.github.com/repos/{repo}/releases/latest"
    return json.loads(_gh_request(api).decode("utf-8"))


def _download_asset(asset: dict, dest_path: str, pinned_sha256: str = "") -> str:
    name = str(asset.get("name") or "")
    digest = str(asset.get("digest") or "").strip().lower()
    m = re.fullmatch(r"sha256:([0-9a-f]{64})", digest)
    if not m:
        raise RuntimeError(f"Missing or invalid official SHA-256 digest for {name}: {digest!r}")
    expected = m.group(1)
    pinned = str(pinned_sha256 or "").strip().lower()
    if pinned and expected != pinned:
        raise RuntimeError(
            f"Pinned SHA-256 anchor mismatch for {name}: pinned={pinned}, api_digest={expected}"
        )
    url = asset["browser_download_url"]
    data = _gh_request(url, accept="application/octet-stream")
    with open(dest_path, "wb") as f:
        f.write(data)
    actual = _sha256_file(dest_path)
    if actual != expected:
        raise RuntimeError(f"SHA-256 mismatch for {name}: expected {expected}, got {actual}")
    return actual


def _safe_extract_zip(zip_path: str, dest_dir: str) -> None:
    os.makedirs(dest_dir, exist_ok=True)
    base_real = os.path.realpath(dest_dir)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            target = os.path.realpath(os.path.join(base_real, info.filename))
            if target != base_real and not target.startswith(base_real + os.sep):
                raise RuntimeError(f"Unsafe zip path traversal detected: {info.filename}")
        zf.extractall(dest_dir)


def _create_deterministic_targz(stage_root: str, folder_name: str, out_tar_path: str) -> str:
    exec_names = {"dekisugi.py", "Start_Dekisugi.sh", "Dekisugi.desktop", "bin/mihomo"}

    def _filter(tarinfo: tarfile.TarInfo) -> tarfile.TarInfo:
        tarinfo.uid = 0
        tarinfo.gid = 0
        tarinfo.uname = ""
        tarinfo.gname = ""
        rel = tarinfo.name.split("/", 1)[1] if "/" in tarinfo.name else ""
        if tarinfo.isdir():
            tarinfo.mode = 0o755
        elif rel in exec_names:
            tarinfo.mode = 0o755
        else:
            tarinfo.mode = 0o644
        return tarinfo

    with tarfile.open(out_tar_path, "w:gz") as tf:
        tf.add(stage_root, arcname=folder_name, filter=_filter)
    sha = _sha256_file(out_tar_path)
    with open(out_tar_path + ".sha256", "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{sha} *{os.path.basename(out_tar_path)}\n")
    return sha


def _verify_elf_machine(bin_path: str, expected_e_machine: int, label: str) -> None:
    size = os.path.getsize(bin_path)
    if size <= 102400:
        raise RuntimeError(f"Mihomo binary for {label} is unexpectedly small ({size} bytes)")
    with open(bin_path, "rb") as f:
        hdr = f.read(20)
    if len(hdr) < 20 or hdr[:4] != b"\x7fELF" or hdr[5] != 1:
        raise RuntimeError(f"Mihomo binary for {label} is not a valid little-endian ELF executable")
    actual = struct.unpack("<H", hdr[18:20])[0]
    if actual != expected_e_machine:
        raise RuntimeError(f"ELF e_machine mismatch for {label}: expected {expected_e_machine}, got {actual}")


def _copy_base_tree(root: str, dst: str) -> None:
    os.makedirs(dst, exist_ok=True)
    for fname in ("dekisugi.py", "qrcodegen.py", "dekisugi.png", "Start_Dekisugi.sh", "Dekisugi.desktop", "README.md", "CHANGELOG.md", "LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy2(os.path.join(root, fname), os.path.join(dst, fname))
    shutil.copytree(
        os.path.join(root, "dekisugi_app"),
        os.path.join(dst, "dekisugi_app"),
        ignore=shutil.ignore_patterns("__pycache__", "*.py[cod]"),
    )
    shutil.copytree(os.path.join(root, "licenses"), os.path.join(dst, "licenses"))
    cfg_dst = os.path.join(dst, "config")
    os.makedirs(cfg_dst, exist_ok=True)
    default_src = os.path.join(root, "config", "default.yaml")
    shutil.copy2(default_src, os.path.join(cfg_dst, "default.yaml"))
    shutil.copy2(default_src, os.path.join(cfg_dst, "config.yaml"))
    shutil.copytree(os.path.join(root, "config", "rules"), os.path.join(cfg_dst, "rules"))


def package_releases(root: str, version: str, mihomo_tag: str, zashboard_tag: str, geo_tag: str, out_dir: str, manifest_out: str) -> None:
    ver = version.strip()
    if not ver.startswith(("v", "V")):
        ver = "v" + ver
    os.makedirs(out_dir, exist_ok=True)

    eff_mihomo_tag = (mihomo_tag or "").strip() or DEFAULT_MIHOMO_TAG
    mihomo_rel = _resolve_release("MetaCubeX/mihomo", eff_mihomo_tag)
    m_tag = mihomo_rel["tag_name"]
    zash_rel = _resolve_release("Zephyruso/zashboard", zashboard_tag)
    z_tag = zash_rel["tag_name"]
    geo_rel = _resolve_release("MetaCubeX/meta-rules-dat", geo_tag)
    g_tag = geo_rel["tag_name"]

    def _find_asset(rel: dict, exact_name: str) -> dict:
        assets = rel.get("assets") or []
        for a in assets:
            if a.get("name") == exact_name:
                return a
        target_lower = exact_name.lower()
        for a in assets:
            if (a.get("name") or "").lower() == target_lower:
                return a
        raise RuntimeError(f"Asset {exact_name} not found in release {rel.get('tag_name')}")

    m_std_asset = _find_asset(mihomo_rel, f"mihomo-linux-amd64-{m_tag}.gz")
    m_cmp_asset = _find_asset(mihomo_rel, f"mihomo-linux-amd64-compatible-{m_tag}.gz")
    m_arm64_asset = _find_asset(mihomo_rel, f"mihomo-linux-arm64-{m_tag}.gz")
    z_asset = _find_asset(zash_rel, "dist.zip")
    geoip_asset = _find_asset(geo_rel, "geoip.metadb")
    geosite_asset = _find_asset(geo_rel, "GeoSite.dat")

    with tempfile.TemporaryDirectory() as tmp:
        dl = os.path.join(tmp, "dl")
        os.makedirs(dl, exist_ok=True)

        m_std_gz = os.path.join(dl, m_std_asset["name"])
        m_cmp_gz = os.path.join(dl, m_cmp_asset["name"])
        m_arm64_gz = os.path.join(dl, m_arm64_asset["name"])
        z_zip = os.path.join(dl, "dist.zip")
        geoip_f = os.path.join(dl, "geoip.metadb")
        geosite_f = os.path.join(dl, "GeoSite.dat")

        pinned_map = PINNED_MIHOMO_SHA256.get(m_tag, {})
        m_std_sha = _download_asset(m_std_asset, m_std_gz, pinned_sha256=pinned_map.get(m_std_asset["name"], ""))
        m_cmp_sha = _download_asset(m_cmp_asset, m_cmp_gz, pinned_sha256=pinned_map.get(m_cmp_asset["name"], ""))
        m_arm64_sha = _download_asset(m_arm64_asset, m_arm64_gz, pinned_sha256=pinned_map.get(m_arm64_asset["name"], ""))
        z_sha = _download_asset(z_asset, z_zip)
        geoip_sha = _download_asset(geoip_asset, geoip_f)
        geosite_sha = _download_asset(geosite_asset, geosite_f)

        zash_dir = os.path.join(dl, "zash")
        _safe_extract_zip(z_zip, zash_dir)
        zash_entries = [e for e in os.listdir(zash_dir) if not e.startswith("__MACOSX")]
        if len(zash_entries) == 1 and os.path.isdir(os.path.join(zash_dir, zash_entries[0])):
            zash_src = os.path.join(zash_dir, zash_entries[0])
        else:
            zash_src = zash_dir
        if not os.path.isfile(os.path.join(zash_src, "index.html")):
            raise RuntimeError(f"Zashboard archive missing index.html under {zash_src}")

        host_mach = (platform.machine() or "").strip().lower()
        host_is_arm64 = host_mach in ("aarch64", "arm64", "armv8l", "armv8b")
        host_e_machine = 183 if host_is_arm64 else 62
        host_runner_gz = m_arm64_gz if host_is_arm64 else m_cmp_gz
        host_runner_bin = os.path.join(tmp, "host_mihomo")
        with gzip.open(host_runner_gz, "rb") as gzf, open(host_runner_bin, "wb") as bf:
            shutil.copyfileobj(gzf, bf)
        os.chmod(host_runner_bin, 0o755)
        _verify_elf_machine(host_runner_bin, host_e_machine, "host_runner")

        variants = [
            ("standard", f"dekisugi-linux-amd64-{ver}", m_std_gz, 62),
            ("compatible", f"dekisugi-linux-amd64-{ver}-compatible", m_cmp_gz, 62),
            ("arm64", f"dekisugi-linux-arm64-{ver}", m_arm64_gz, 183),
        ]
        built = {}
        for key, folder_name, gz_path, expected_e_machine in variants:
            stage = os.path.join(tmp, f"stage_{key}")
            _copy_base_tree(root, stage)
            os.makedirs(os.path.join(stage, "bin"), exist_ok=True)
            bin_path = os.path.join(stage, "bin", "mihomo")
            with gzip.open(gz_path, "rb") as gzf, open(bin_path, "wb") as bf:
                shutil.copyfileobj(gzf, bf)
            os.chmod(bin_path, 0o755)
            _verify_elf_machine(bin_path, expected_e_machine, key)
            shutil.copy2(geoip_f, os.path.join(stage, "config", "geoip.metadb"))
            shutil.copy2(geosite_f, os.path.join(stage, "config", "GeoSite.dat"))
            shutil.copytree(zash_src, os.path.join(stage, "config", "Web", "Zash"))

            test_cfg = os.path.join(tmp, f"test_cfg_{key}")
            shutil.copytree(os.path.join(stage, "config"), test_cfg)
            if expected_e_machine != host_e_machine:
                res = subprocess.run([host_runner_bin, "-d", test_cfg, "-f", os.path.join(test_cfg, "config.yaml"), "-t"], capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(f"Cross-arch config validation failed for {key}: {res.stdout}\n{res.stderr}")
                arch_name = "EM_AARCH64" if expected_e_machine == 183 else "EM_X86_64"
                print(f"[verified] {key} ELF ({arch_name}) + config validated via host mihomo -t")
            else:
                res = subprocess.run([bin_path, "-d", test_cfg, "-f", os.path.join(test_cfg, "config.yaml"), "-t"], capture_output=True, text=True)
                if res.returncode != 0:
                    if res.returncode in (-4, 132) and key == "standard":
                        print(f"[warn] Host CPU cannot run standard GOAMD64=v3 binary for -t check (rc={res.returncode})")
                    else:
                        raise RuntimeError(f"mihomo -t failed for {key}: {res.stdout}\n{res.stderr}")

            out_tar = os.path.abspath(os.path.join(out_dir, f"{folder_name}.tar.gz"))
            tar_sha = _create_deterministic_targz(stage, folder_name, out_tar)
            built[key] = (out_tar, tar_sha)
            print(f"[packaged] {out_tar} (sha256={tar_sha})")

        manifest = {
            "Version": ver,
            "StandardTar": built["standard"][0],
            "StandardTarSha256": built["standard"][1],
            "CompatTar": built["compatible"][0],
            "CompatTarSha256": built["compatible"][1],
            "Arm64Tar": built["arm64"][0],
            "Arm64TarSha256": built["arm64"][1],
            "MihomoTag": m_tag,
            "MihomoStdGzSha256": m_std_sha,
            "MihomoCmpGzSha256": m_cmp_sha,
            "MihomoArm64GzSha256": m_arm64_sha,
            "ZashboardTag": z_tag,
            "ZashboardZipSha256": z_sha,
            "GeoDataTag": g_tag,
            "GeoIpSha256": geoip_sha,
            "GeoSiteSha256": geosite_sha,
        }
        if manifest_out:
            os.makedirs(os.path.dirname(os.path.abspath(manifest_out)), exist_ok=True)
            with open(manifest_out, "w", encoding="utf-8") as mf:
                json.dump(manifest, mf, indent=2)


def main():
    parser = argparse.ArgumentParser(description="Dekisugi Linux release hygiene check & packager")
    parser.add_argument("--check-only", action="store_true", help="Run hygiene/leak/syntax checks only")
    parser.add_argument("--version", default="v1.0.2")
    parser.add_argument("--mihomo-tag", default=DEFAULT_MIHOMO_TAG)
    parser.add_argument("--zashboard-tag", default="")
    parser.add_argument("--geo-tag", default="latest")
    parser.add_argument("--out-dir", default="dist")
    parser.add_argument("--manifest-out", default="")
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    verify_repo_hygiene(root)
    if args.check_only:
        return 0
    package_releases(root, args.version, args.mihomo_tag, args.zashboard_tag, args.geo_tag, args.out_dir, args.manifest_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
