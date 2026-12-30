#!/usr/bin/env bash
set -euo pipefail

if (( EUID == 0 )); then
    echo "Start CAN Analysis Console as your desktop user, not with sudo." >&2
    exit 1
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ ! -x .venv/bin/python ]]; then
    echo "CAN Analysis Console is not installed. Run bash install.sh first." >&2
    exit 1
fi

case "${1:-}" in
    --help|-h) exec .venv/bin/python -m can_demo "$@" ;;
esac
if [[ -n "${DISPLAY:-}" ]]; then
    export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"
elif [[ -z "${WAYLAND_DISPLAY:-}${QT_QPA_PLATFORM:-}" ]]; then
    echo "No graphical session found. Open a terminal on the M2 desktop to start the demo." >&2
    exit 1
fi

exec .venv/bin/python -m can_demo "$@"
