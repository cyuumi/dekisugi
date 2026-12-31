#!/usr/bin/env python3
"""
dekisugi - Dekisugi Linux/SteamOS Proxy Manager (Zero-pip Python3 + GTK3)
Thin CLI/GUI dispatcher and compatibility re-export facade for dekisugi_app/.
"""

import sys

from dekisugi_app.common.constants import (
    _configure_glibc_allocator,
    check_gui_dependencies,
    notify_missing_gui_deps_and_exit,
)

_configure_glibc_allocator()

_HEADLESS_CLI_FLAGS = {
    "--start",
    "--start-foreground",
    "--stop",
    "--cleanup-proxy",
    "--auth-tun",
    "--revoke-permissions",
    "--update",
    "--pull-native",
}
if __name__ == "__main__":
    _argv = sys.argv[1:]
    if any(flag in _HEADLESS_CLI_FLAGS for flag in _argv):
        from dekisugi_app.core.lifecycle import _run_headless_cli
        _run_headless_cli(_argv)
    _gui_ok, _gui_missing = check_gui_dependencies()
    if not _gui_ok:
        notify_missing_gui_deps_and_exit(_gui_missing)

from dekisugi_app.common.constants import (
    APP_VERSION,
    BASE_DIR,
    CONFIG_DIR,
    DEFAULT_DNS_BLOCK,
    DEFAULT_TUN_BLOCK,
    MAIN_SCRIPT,
    NO_PROXY_CSV,
    START_SH,
    STOP_SH,
    run_startup_auto_heal_cleanup,
)
from dekisugi_app.common.theme import CSS, CSS_GAME_MODE
from dekisugi_app.common.system_linux import (
    build_password_required_message,
    check_user_password_set,
    detect_linux_tun_conflicts,
    ensure_mihomo_executable,
    handle_restart_wait_arg,
    kill_old_gui,
    restore_saved_system_proxy_transactional,
    sync_desktop_and_menu_shortcuts,
    terminate_process_with_confirm,
)
from dekisugi_app.core.yaml_config import (
    apply_subscription_slots_state,
    extract_external_controller_from_yaml,
    extract_secret_from_yaml,
    extract_subscription_urls,
    get_effective_readable_config_path,
    invalidate_secret_cache,
    is_tun_enabled_in_yaml,
    resolve_safe_provider_dest_path,
    sanitize_native_clash_yaml,
    save_subscription_urls_to_yaml,
    set_provider_additional_prefix,
    update_yaml_external_controller,
    update_yaml_secret,
    update_yaml_tun_enable,
)
from dekisugi_app.core.compat import (
    check_core_cpu_compatibility,
    detect_core_goamd64,
    test_yaml_config_with_core,
)
from dekisugi_app.core.clash_api import (
    ClashApiClient,
    _controller_urlopen,
    _is_loopback_url,
    are_string_lists_equal,
    is_group_node_list_stale,
    is_single_group_node_stale,
    select_connection_ids_for_group_switch,
)
from dekisugi_app.core.update_service import UpdateService
from dekisugi_app.ui.window import DekisugiWindow, main

if __name__ == "__main__":
    main()
