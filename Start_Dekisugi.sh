#!/bin/bash
SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
cd "$SCRIPT_DIR" || exit 1
chmod +x "$SCRIPT_DIR/dekisugi.py" 2>/dev/null || true
if [ -f "$SCRIPT_DIR/bin/mihomo" ]; then
    chmod +x "$SCRIPT_DIR/bin/mihomo" 2>/dev/null || true
fi
if [ -f "$SCRIPT_DIR/Dekisugi.desktop" ] && [ -f "$SCRIPT_DIR/dekisugi.png" ]; then
    if ! grep -qxF "Icon=$SCRIPT_DIR/dekisugi.png" "$SCRIPT_DIR/Dekisugi.desktop" 2>/dev/null; then
        sed -i "s|^Icon=.*|Icon=$SCRIPT_DIR/dekisugi.png|" "$SCRIPT_DIR/Dekisugi.desktop" 2>/dev/null || true
    fi
fi
exec /usr/bin/python3 "$SCRIPT_DIR/dekisugi.py" "$@"
