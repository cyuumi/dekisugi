"""Dekisugi module: core/overrides.py (modular config/overrides/*.yaml manager & runtime.yaml orchestration)."""

import os
import re
import shutil
import threading
import time
import urllib.error

from dekisugi_app.common.constants import BASE_DIR, log_app_error
from dekisugi_app.common.system_linux import (
    CORE_LIFECYCLE_LOCK,
    _is_core_process_alive,
    apply_system_proxy_port,
    run_user_systemctl,
)
from dekisugi_app.core.clash_api import _controller_urlopen, _query_live_tun_state
from dekisugi_app.core.compat import test_yaml_config_with_core
from dekisugi_app.core.custom_nodes import parse_nodes_yaml_file
from dekisugi_app.core.yaml_config import (
    BLOCK_OVERRIDE_PARTS,
    ensure_config_yaml_exists,
    extract_external_controller_from_yaml,
    extract_secret_from_yaml,
    format_disabled_overrides_csv,
    get_active_yaml_path,
    get_effective_readable_config_path,
    invalidate_secret_cache,
    is_tun_enabled_in_yaml,
    load_settings_for_base,
    parse_disabled_overrides_csv,
    save_settings_for_base,
)
from dekisugi_app.core.yaml_merge import (
    YamlParseException,
    assemble_runtime_yaml,
    detect_line_ending,
    has_effective_override_content,
    split_legacy_override_to_parts,
    strip_bom,
    validate_override_part,
)

_LEGACY_MIGRATE_LOCK = threading.Lock()
_OVERRIDES_IO_LOCK = threading.Lock()


def get_overrides_dir(base_dir=BASE_DIR):
    return os.path.join(base_dir, "config", "overrides")


def get_override_part_path(part_name, base_dir=BASE_DIR):
    clean = (part_name or "").strip().lower()
    return os.path.join(get_overrides_dir(base_dir), f"{clean}.yaml")


def get_runtime_config_path(base_dir=BASE_DIR):
    return os.path.join(base_dir, "config", "runtime.yaml")


def get_legacy_override_path(base_dir=BASE_DIR):
    return os.path.join(base_dir, "config", "override.yaml")


def write_text_atomic_utf8_nobom(target_path, content):
    """Atomically write text as UTF-8 without BOM using a unique temporary file."""
    parent = os.path.dirname(target_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{target_path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="") as f:
        f.write("" if content is None else content)
    os.replace(tmp_path, target_path)


def _is_native_config_path(path, base_dir=BASE_DIR):
    if not path:
        return False
    native_path = os.path.join(base_dir, "config", "original.yaml")
    return os.path.normpath(os.path.abspath(path)) == os.path.normpath(os.path.abspath(native_path))


def _is_block_override_part(part_name):
    return (part_name or "").strip().lower() in BLOCK_OVERRIDE_PARTS


def ensure_legacy_override_migrated(base_dir=BASE_DIR):
    """Auto-split legacy config/override.yaml into config/overrides/*.yaml (preserving deep-merged blocks)."""
    legacy_path = get_legacy_override_path(base_dir)
    if not os.path.exists(legacy_path):
        return
    with _LEGACY_MIGRATE_LOCK:
        if not os.path.exists(legacy_path):
            return
        try:
            with open(legacy_path, "r", encoding="utf-8") as f:
                legacy_raw = strip_bom(f.read())
            if not has_effective_override_content(legacy_raw):
                try:
                    os.remove(legacy_path)
                except Exception:
                    pass
                return

            cfg_path = os.path.join(base_dir, "config", "config.yaml")
            native_path = os.path.join(base_dir, "config", "original.yaml")
            base_raw = ""
            if os.path.exists(cfg_path):
                with open(cfg_path, "r", encoding="utf-8") as f:
                    base_raw = f.read()
            elif os.path.exists(native_path):
                with open(native_path, "r", encoding="utf-8") as f:
                    base_raw = f.read()

            ports_yaml, dns_yaml, sniffer_yaml, hosts_yaml, rules_yaml = split_legacy_override_to_parts(
                legacy_raw, base_raw
            )
            wrote_ports = False
            for part_name, part_content in (
                ("ports", ports_yaml),
                ("dns", dns_yaml),
                ("sniffer", sniffer_yaml),
                ("hosts", hosts_yaml),
                ("rules", rules_yaml),
            ):
                if not has_effective_override_content(part_content):
                    continue
                dest = get_override_part_path(part_name, base_dir)
                if os.path.exists(dest):
                    continue
                nl = detect_line_ending(part_content)
                write_text_atomic_utf8_nobom(dest, part_content.rstrip("\r\n") + nl)
                if part_name == "ports":
                    wrote_ports = True

            if wrote_ports:
                invalidate_secret_cache()
            try:
                os.remove(legacy_path)
            except Exception:
                pass
        except Exception as ex:
            log_app_error("ensure_legacy_override_migrated", ex)
            try:
                shutil.copy2(legacy_path, legacy_path + ".legacy_error")
                os.remove(legacy_path)
            except Exception as bk_ex:
                log_app_error("ensure_legacy_override_migrated.backup", bk_ex)


def read_override_part_text(part_name, base_dir=BASE_DIR):
    try:
        ensure_legacy_override_migrated(base_dir)
        p = get_override_part_path(part_name, base_dir)
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                return strip_bom(f.read())
    except Exception:
        pass
    return ""


def has_override_part(part_name, base_dir=BASE_DIR):
    return has_effective_override_content(read_override_part_text(part_name, base_dir))


def get_disabled_override_parts(base_dir=BASE_DIR):
    settings = load_settings_for_base(base_dir)
    return parse_disabled_overrides_csv(settings.get("DisabledOverrides", ""))


def save_disabled_override_parts(disabled_set, base_dir=BASE_DIR):
    settings = load_settings_for_base(base_dir)
    settings["DisabledOverrides"] = format_disabled_overrides_csv(disabled_set)
    save_settings_for_base(settings, base_dir)


def is_override_part_disabled(part_name, base_dir=BASE_DIR):
    norm = (part_name or "").strip().lower()
    if not _is_block_override_part(norm):
        return False
    return norm in get_disabled_override_parts(base_dir)


def is_override_part_enabled(part_name, base_dir=BASE_DIR):
    norm = (part_name or "").strip().lower()
    if not _is_block_override_part(norm):
        return has_override_part(norm, base_dir)
    return has_override_part(norm, base_dir) and not is_override_part_disabled(norm, base_dir)


def read_active_override_part_text(part_name, base_dir=BASE_DIR):
    return read_override_part_text(part_name, base_dir) if is_override_part_enabled(part_name, base_dir) else ""


def has_any_block_overrides(base_dir=BASE_DIR):
    return any(is_override_part_enabled(p, base_dir) for p in BLOCK_OVERRIDE_PARTS)


def get_custom_nodes_summary(base_dir=BASE_DIR):
    """Return (enabled_total_count, enabled_relay_exit_count)."""
    total_count = 0
    relay_count = 0
    try:
        nodes_yaml = read_override_part_text("nodes", base_dir)
        for item in parse_nodes_yaml_file(nodes_yaml):
            if not item.enabled:
                continue
            total_count += 1
            if item.use_chain_relay:
                relay_count += 1
    except Exception:
        pass
    return total_count, relay_count


def has_active_overrides(base_dir=BASE_DIR):
    try:
        settings = load_settings_for_base(base_dir)
        is_native = str(settings.get("RunMode", "enhanced") or "").strip().lower() == "native"
        if is_native:
            return has_override_part("ports", base_dir)
        return (
            has_override_part("ports", base_dir)
            or has_any_block_overrides(base_dir)
            or has_override_part("nodes", base_dir)
        )
    except Exception:
        return False


def _extract_top_level_int_scalar(raw_yaml, key_name):
    if not raw_yaml or not key_name:
        return -1
    m = re.search(r"(?m)^" + re.escape(key_name) + r"[ \t]*:[ \t]*(\d+)\b", raw_yaml)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            pass
    return -1


def build_runtime_from_parts(
    base_cfg_path,
    ports_yaml,
    dns_yaml,
    sniffer_yaml,
    hosts_yaml,
    rules_yaml,
    nodes_yaml,
    base_dir=BASE_DIR,
):
    """Assemble runtime YAML for base_cfg_path enforcing native mode restrictions.

    Returns (ok, merged_yaml, error_str, has_effective_for_base).
    """
    try:
        if not base_cfg_path or not os.path.exists(base_cfg_path):
            return False, "", f"未找到基础配置文件：\nBase configuration file not found:\n{base_cfg_path or ''}", False
        with open(base_cfg_path, "r", encoding="utf-8") as f:
            base_raw = f.read()

        is_native = _is_native_config_path(base_cfg_path, base_dir)
        eff_dns = "" if is_native else dns_yaml
        eff_sniffer = "" if is_native else sniffer_yaml
        eff_hosts = "" if is_native else hosts_yaml
        eff_rules = "" if is_native else rules_yaml
        eff_nodes = "" if is_native else nodes_yaml

        has_effective = any(
            has_effective_override_content(p)
            for p in (ports_yaml, eff_dns, eff_sniffer, eff_hosts, eff_rules, eff_nodes)
        )
        base_has_orphan_relay = "chain-relay" in (base_raw or "").lower()
        if not has_effective and not base_has_orphan_relay:
            return True, strip_bom(base_raw), "", False

        merged = assemble_runtime_yaml(base_raw, ports_yaml, eff_dns, eff_sniffer, eff_hosts, eff_rules, eff_nodes)
        # Recompute whether output actually differs or needs runtime.yaml (e.g., orphan Chain-Relay stripped)
        effective_needed = has_effective or (merged != strip_bom(base_raw))
        return True, merged, "", effective_needed
    except YamlParseException as yex:
        return False, "", f"覆写配置语法错误：\nOverride YAML syntax error:\n{yex}", False
    except Exception as ex:
        return False, "", f"组装 runtime.yaml 失败：\nFailed to assemble runtime.yaml:\n{ex}", False


def ensure_runtime_config_for_base(base_cfg_path, base_dir=BASE_DIR):
    """Ensure config/runtime.yaml reflects current active overrides for base_cfg_path.

    Returns (ok, effective_path, error_str).
    """
    runtime_path = get_runtime_config_path(base_dir)
    with _OVERRIDES_IO_LOCK:
        try:
            if base_cfg_path and os.path.basename(base_cfg_path) == "config.yaml" and not os.path.exists(base_cfg_path):
                ensure_config_yaml_exists(os.path.dirname(base_cfg_path))
            ports_yaml = read_override_part_text("ports", base_dir)
            dns_yaml = read_active_override_part_text("dns", base_dir)
            sniffer_yaml = read_active_override_part_text("sniffer", base_dir)
            hosts_yaml = read_active_override_part_text("hosts", base_dir)
            rules_yaml = read_active_override_part_text("rules", base_dir)
            nodes_yaml = read_override_part_text("nodes", base_dir)

            ok, merged_yaml, err, has_eff = build_runtime_from_parts(
                base_cfg_path, ports_yaml, dns_yaml, sniffer_yaml, hosts_yaml, rules_yaml, nodes_yaml, base_dir=base_dir
            )
            if not ok:
                return False, base_cfg_path, err
            if not has_eff:
                try:
                    if os.path.exists(runtime_path):
                        os.remove(runtime_path)
                except Exception:
                    pass
                return True, base_cfg_path, ""
            write_text_atomic_utf8_nobom(runtime_path, merged_yaml)
            return True, runtime_path, ""
        except Exception as ex:
            log_app_error("ensure_runtime_config_for_base", ex)
            return False, base_cfg_path, f"生成 runtime.yaml 失败：\nFailed to write runtime.yaml:\n{ex}"


def reload_core_config_file(config_path, base_dir=BASE_DIR, timeout=15):
    """Synchronously reload active Mihomo core via PUT /configs?force=true against effective port/secret."""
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
    try:
        with _controller_urlopen(
            f"{base_url}/configs?force=true",
            method="PUT",
            data={"path": config_path},
            timeout=timeout,
            secret=secret,
            base_dir=base_dir,
        ) as resp:
            if 200 <= resp.status < 300:
                return True, ""
            return False, f"HTTP {resp.status}"
    except urllib.error.HTTPError as he:
        body = ""
        try:
            body = he.read().decode("utf-8", errors="ignore").strip()
        except Exception:
            pass
        return False, f"HTTP {he.code}: {body or he.reason}"
    except Exception as ex:
        return False, str(ex)


def _apply_or_restart_core(base_dir, base_path, has_eff, runtime_path, controller_changed, secret_changed, mixed_port_changed, skip_live_reload=False):
    """Apply updated runtime.yaml to running core via hot-reload or systemd/daemon restart."""
    if skip_live_reload:
        return True, "", False

    with CORE_LIFECYCLE_LOCK:
        if not _is_core_process_alive():
            return True, "", False

        needs_restart = bool(controller_changed or secret_changed)
        if needs_restart:
            if _restart_core_via_systemd(base_dir):
                return True, "", True
            return False, "配置已保存，但重启核心失败。\nOverride saved, but restarting core failed.", True

        reload_target = runtime_path if (has_eff and os.path.exists(runtime_path)) else base_path
        ok, reload_err = reload_core_config_file(reload_target, base_dir=base_dir, timeout=15)
        if not ok:
            low_err = (reload_err or "").lower()
            if "401" in low_err or "unauthorized" in low_err:
                if _restart_core_via_systemd(base_dir):
                    return True, "", True
                return False, "配置已保存，但重启核心失败。\nOverride saved, but restarting core failed.", True
            return False, f"配置已保存，但热重载失败：\nOverride saved, but hot reload failed:\n\n{reload_err}", False

        if mixed_port_changed:
            try:
                if os.path.exists(reload_target):
                    with open(reload_target, "r", encoding="utf-8") as rf:
                        eff_raw = rf.read()
                else:
                    eff_raw = ""
                tun_on = is_tun_enabled_in_yaml(eff_raw, default=False)
                if not tun_on:
                    live_tun = _query_live_tun_state(
                        int((re.search(r"(\d+)$", extract_external_controller_from_yaml(eff_raw) or "9090") or ["", "9090"])[1]),
                        timeout=0.3,
                    )
                    tun_on = bool(live_tun) if live_tun is not None else False
                if not tun_on:
                    new_mixed = _extract_top_level_int_scalar(eff_raw, "mixed-port")
                    if new_mixed <= 0:
                        new_mixed = _extract_top_level_int_scalar(eff_raw, "port")
                    if new_mixed > 0:
                        apply_system_proxy_port(new_mixed)
            except Exception as ex:
                log_app_error("override_apply_system_proxy", ex)
        return True, "", False


def _restart_core_via_systemd(base_dir):
    if os.path.normpath(os.path.abspath(base_dir)) != os.path.normpath(os.path.abspath(BASE_DIR)):
        return False
    with CORE_LIFECYCLE_LOCK:
        try:
            cfg_dir = os.path.join(base_dir, "config")
            stamp = os.path.join(cfg_dir, ".last_intentional_stop")
            tmp = stamp + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(f"{time.time():.6f}\n")
            os.replace(tmp, stamp)
        except Exception as ex:
            log_app_error("overrides._mark_intentional_stop", ex)
        try:
            run_user_systemctl(["restart", "dekisugi-core"], check=True, timeout=15)
            return True
        except Exception as ex:
            log_app_error("overrides._restart_core_via_systemd", ex)
            return False


def persist_parts_and_apply(part_names, new_contents, base_dir=BASE_DIR, skip_live_reload=False):
    """Validate, stage + test with mihomo -t, persist override files, clear disabled flags, write runtime.yaml, and reload/restart.

    Returns (ok, error_summary, restarted_core).
    """
    runtime_path = get_runtime_config_path(base_dir)
    staging_path = os.path.join(base_dir, "config", f".runtime.{os.getpid()}.{threading.get_ident()}.staging.tmp")

    with _OVERRIDES_IO_LOCK:
        try:
            ports_yaml = read_override_part_text("ports", base_dir)
            dns_yaml = read_active_override_part_text("dns", base_dir)
            sniffer_yaml = read_active_override_part_text("sniffer", base_dir)
            hosts_yaml = read_active_override_part_text("hosts", base_dir)
            rules_yaml = read_active_override_part_text("rules", base_dir)
            nodes_yaml = read_override_part_text("nodes", base_dir)

            updates = []
            for p_name, p_val in zip(part_names, new_contents):
                part = (p_name or "").strip().lower()
                val = strip_bom(p_val or "")
                validate_override_part(part, val)
                updates.append((part, val))
                if part == "ports":
                    ports_yaml = val
                elif part == "dns":
                    dns_yaml = val
                elif part == "sniffer":
                    sniffer_yaml = val
                elif part == "hosts":
                    hosts_yaml = val
                elif part == "rules":
                    rules_yaml = val
                elif part == "nodes":
                    nodes_yaml = val

            base_path = get_active_yaml_path(base_dir)
            cfg_fallback = os.path.join(base_dir, "config", "config.yaml")
            if not os.path.exists(base_path) and _is_native_config_path(base_path, base_dir) and os.path.exists(cfg_fallback):
                base_path = cfg_fallback

            old_eff_path = get_effective_readable_config_path(base_dir)
            if os.path.exists(old_eff_path):
                with open(old_eff_path, "r", encoding="utf-8") as rf:
                    old_eff_raw = rf.read()
            else:
                old_eff_raw = ""
            old_ctrl = extract_external_controller_from_yaml(old_eff_raw) or "127.0.0.1:9090"
            old_secret = extract_secret_from_yaml(old_eff_raw)
            old_mixed = _extract_top_level_int_scalar(old_eff_raw, "mixed-port")
            if old_mixed <= 0:
                old_mixed = _extract_top_level_int_scalar(old_eff_raw, "port")
            if old_mixed <= 0:
                old_mixed = 7890

            new_eff_raw = ""
            merged_yaml = ""
            has_eff = False
            if os.path.exists(base_path):
                ok_b, merged_yaml, b_err, has_eff = build_runtime_from_parts(
                    base_path, ports_yaml, dns_yaml, sniffer_yaml, hosts_yaml, rules_yaml, nodes_yaml, base_dir=base_dir
                )
                if not ok_b:
                    return False, b_err, False
                if has_eff:
                    write_text_atomic_utf8_nobom(staging_path, merged_yaml)
                    ok_core, test_err = test_yaml_config_with_core(base_dir, staging_path, timeout_sec=15)
                    if not ok_core:
                        return False, f"内核校验未通过，未保存修改：\nCore validation failed (changes not saved):\n\n{test_err}", False
                    new_eff_raw = merged_yaml
                else:
                    with open(base_path, "r", encoding="utf-8") as rf:
                        new_eff_raw = rf.read()

            new_ctrl = (extract_external_controller_from_yaml(new_eff_raw) if new_eff_raw else old_ctrl) or "127.0.0.1:9090"
            new_secret = extract_secret_from_yaml(new_eff_raw) if new_eff_raw else old_secret
            new_mixed = _extract_top_level_int_scalar(new_eff_raw, "mixed-port") if new_eff_raw else old_mixed
            if new_mixed <= 0 and new_eff_raw:
                new_mixed = _extract_top_level_int_scalar(new_eff_raw, "port")
            if new_mixed <= 0:
                new_mixed = 7890

            controller_changed = old_ctrl.strip().lower() != new_ctrl.strip().lower()
            secret_changed = old_secret != new_secret
            mixed_port_changed = old_mixed != new_mixed

            # If controller/secret changed on live core, stop core or restart after disk write
            for part, val in updates:
                target_path = get_override_part_path(part, base_dir)
                if has_effective_override_content(val):
                    write_text_atomic_utf8_nobom(target_path, val.rstrip("\r\n") + detect_line_ending(val))
                else:
                    try:
                        if os.path.exists(target_path):
                            os.remove(target_path)
                    except Exception as ex:
                        log_app_error(f"overrides.remove_part({part})", ex)

            disabled_set = get_disabled_override_parts(base_dir)
            disabled_changed = False
            for part, _val in updates:
                if _is_block_override_part(part) and part in disabled_set:
                    disabled_set.remove(part)
                    disabled_changed = True
            if disabled_changed:
                save_disabled_override_parts(disabled_set, base_dir)

            if has_eff and os.path.exists(staging_path):
                write_text_atomic_utf8_nobom(runtime_path, merged_yaml)
            else:
                try:
                    if os.path.exists(runtime_path):
                        os.remove(runtime_path)
                except Exception:
                    pass

            invalidate_secret_cache()
            return _apply_or_restart_core(
                base_dir,
                base_path,
                has_eff,
                runtime_path,
                controller_changed,
                secret_changed,
                mixed_port_changed,
                skip_live_reload=skip_live_reload,
            )
        except YamlParseException as yex:
            return False, f"覆写配置语法错误：\nOverride YAML syntax error:\n{yex}", False
        except Exception as ex:
            log_app_error("persist_parts_and_apply", ex)
            return False, str(ex), False
        finally:
            if os.path.exists(staging_path):
                try:
                    os.remove(staging_path)
                except Exception:
                    pass


def apply_override_part_and_reload(part_name, new_part_content, base_dir=BASE_DIR, skip_live_reload=False):
    return persist_parts_and_apply([part_name], [new_part_content or ""], base_dir=base_dir, skip_live_reload=skip_live_reload)


def set_override_part_enabled_and_reload(part_name, enabled, base_dir=BASE_DIR, skip_live_reload=False):
    part = (part_name or "").strip().lower()
    if not _is_block_override_part(part):
        return False, "仅支持切换 DNS / Sniffer / Hosts / Rules 块开关。\nOnly block override sections can be toggled.", False
    if enabled and not has_override_part(part, base_dir):
        return False, "该配置块尚未保存自定义内容。\nNo saved override found for this section.", False

    runtime_path = get_runtime_config_path(base_dir)
    staging_path = os.path.join(base_dir, "config", f".runtime.{os.getpid()}.{threading.get_ident()}.staging.tmp")

    with _OVERRIDES_IO_LOCK:
        try:
            ports_yaml = read_override_part_text("ports", base_dir)
            dns_yaml = (read_override_part_text("dns", base_dir) if enabled else "") if part == "dns" else read_active_override_part_text("dns", base_dir)
            sniffer_yaml = (read_override_part_text("sniffer", base_dir) if enabled else "") if part == "sniffer" else read_active_override_part_text("sniffer", base_dir)
            hosts_yaml = (read_override_part_text("hosts", base_dir) if enabled else "") if part == "hosts" else read_active_override_part_text("hosts", base_dir)
            rules_yaml = (read_override_part_text("rules", base_dir) if enabled else "") if part == "rules" else read_active_override_part_text("rules", base_dir)
            nodes_yaml = read_override_part_text("nodes", base_dir)

            base_path = get_active_yaml_path(base_dir)
            cfg_fallback = os.path.join(base_dir, "config", "config.yaml")
            if not os.path.exists(base_path) and _is_native_config_path(base_path, base_dir) and os.path.exists(cfg_fallback):
                base_path = cfg_fallback

            merged_yaml = ""
            has_eff = False
            if os.path.exists(base_path):
                ok_b, merged_yaml, b_err, has_eff = build_runtime_from_parts(
                    base_path, ports_yaml, dns_yaml, sniffer_yaml, hosts_yaml, rules_yaml, nodes_yaml, base_dir=base_dir
                )
                if not ok_b:
                    return False, b_err, False
                if has_eff:
                    write_text_atomic_utf8_nobom(staging_path, merged_yaml)
                    ok_core, test_err = test_yaml_config_with_core(base_dir, staging_path, timeout_sec=15)
                    if not ok_core:
                        return False, f"内核校验未通过，未更改开关状态：\nCore validation failed:\n\n{test_err}", False

            disabled_set = get_disabled_override_parts(base_dir)
            if enabled:
                disabled_set.discard(part)
            else:
                disabled_set.add(part)
            save_disabled_override_parts(disabled_set, base_dir)

            if has_eff and os.path.exists(staging_path):
                write_text_atomic_utf8_nobom(runtime_path, merged_yaml)
            else:
                try:
                    if os.path.exists(runtime_path):
                        os.remove(runtime_path)
                except Exception:
                    pass

            invalidate_secret_cache()
            return _apply_or_restart_core(
                base_dir,
                base_path,
                has_eff,
                runtime_path,
                False,
                False,
                False,
                skip_live_reload=skip_live_reload,
            )
        except Exception as ex:
            log_app_error("set_override_part_enabled_and_reload", ex)
            return False, str(ex), False
        finally:
            if os.path.exists(staging_path):
                try:
                    os.remove(staging_path)
                except Exception:
                    pass
