#!/usr/bin/env bash
set -euo pipefail

if (( EUID == 0 )); then
    echo "Run bash install.sh as your desktop user, not with sudo." >&2
    exit 1
fi
if ! command -v apt-get >/dev/null; then
    echo "Use the Quectel Pi M2 Debian desktop image to install CAN Analysis Console." >&2
    exit 1
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
project_dir="$(pwd -P)"
missing=()
for package in python3-venv libqt6gui6 libgl1 iproute2 pkexec; do
    if [[ $(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null) != installed ]]; then
        missing+=("$package")
    fi
done
if (( ${#missing[@]} )); then
    sudo apt-get update
    sudo apt-get install -y "${missing[@]}"
fi

if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
.venv/bin/python -m pip --disable-pip-version-check install -r requirements.txt
QT_QPA_PLATFORM=offscreen .venv/bin/python -c 'import can, cantools; from PySide6.QtWidgets import QApplication; app = QApplication([])'

applications="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
launcher_path=$(printf '%s' "$project_dir/run_start.sh" | sed 's/["`$\\]/\\&/g; s/\\/\\\\/g; s/%/%%/g')
chmod +x install.sh run_start.sh
mkdir -p -- "$applications"
cat > "$applications/io.quectel.CANBusAnalyzer.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=CAN Analysis Console
Name[zh]=CAN分析控制台
Exec=/usr/bin/bash "$launcher_path"
Icon=utilities-terminal
Terminal=false
Categories=Utility;
EOF
rm -f -- "$applications/io.quectel.CANSensorConsole.desktop"

echo "Install complete. Open CAN Analysis Console from the applications menu or run bash run_start.sh."
if ! /usr/bin/ip link show dev can0 >/dev/null 2>&1; then
    echo "CAN0 is not present. On Quectel Pi M2, run sudo qpi-config can0 enable and reboot to use the physical bus."
fi
