#!/usr/bin/env bash
set -euo pipefail

# AuroraEves Arch Linux setup script
# Installs runtime system dependencies for X11/Wayland, PipeWire loopback audio, and Python venv.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "[AuroraEves] Installing Arch Linux system packages..."
if command -v pacman >/dev/null 2>&1; then
    sudo pacman -S --needed --noconfirm \
        python \
        python-pip \
        qt6-base \
        qt6-wayland \
        layer-shell-qt \
        pipewire \
        pipewire-pulse \
        libx11 \
        libxext \
        mesa
else
    echo "Warning: pacman not found. Ensure Python 3.10+, Qt6 Wayland, PipeWire/PulseAudio, libX11, and Mesa OpenGL 3.3+ are installed."
fi

cd "$PROJECT_DIR"
python -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e .

# Create user desktop launcher
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPS_DIR"
cat > "$APPS_DIR/aurora-eves.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=AuroraEves
Comment=Audio-reactive northern lights live wallpaper
Exec=$PROJECT_DIR/.venv/bin/aurora-eves --settings
Terminal=false
Categories=Utility;AudioVideo;
EOF

echo "[AuroraEves] Installation complete!"
echo "Run with: $PROJECT_DIR/.venv/bin/aurora-eves --settings"
