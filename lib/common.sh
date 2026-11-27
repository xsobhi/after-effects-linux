# Shared settings for install.sh and ae-linux (sourced, not executed).
# shellcheck shell=bash

# shellcheck source=paths.sh
source "${LIB_DIR:-$(dirname "${BASH_SOURCE[0]}")}/paths.sh"
APP_DIR="$ADOBE_WINE_HOME/app"       # installed copy of this repo (bin, lib, share)
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/adobe-wine"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
export ADOBE_WINE_FONTFIX=1  # setup registers fonts itself: adobe-wine skips its font check

# Proton-CachyOS build the binary patches in lib/patch_runner.py were made for.
RUNNER_NAME="proton-cachyos-11.0-20260703-slr-x86_64"
RUNNER_URL="https://github.com/CachyOS/proton-cachyos/releases/download/cachyos-11.0-20260703-slr/$RUNNER_NAME.tar.xz"
RUNNER_SHA256="62ff4b2750180723cc00538608fe687e21d1d91a31ef64ce1a7c9f46c3db310b"

WINETRICKS_VERSION="20260125"
WINETRICKS_URL="https://raw.githubusercontent.com/Winetricks/winetricks/$WINETRICKS_VERSION/src/winetricks"
WINETRICKS_SHA256="431f82fc74000e6c864409f1d8fb495d696c03928808e3e8acffc45179312a7b"

# CLSID_FileOpenDialog / CLSID_FileSaveDialog, served by filedialog.dll.
FILEDIALOG_CLSIDS=("{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}" "{C0B4E2F3-BA21-4773-8DBA-335EC946EB8B}")

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

# download URL SHA256 DEST — reuses a cached copy when its hash matches.
download() {
    local url=$1 sha=$2 dest=$3
    if [[ -f "$dest" ]] && sha256sum "$dest" | grep -q "^$sha "; then
        return 0
    fi
    mkdir -p "$(dirname "$dest")"
    curl -fL --retry 3 -C - -o "$dest.part" "$url" || die "download failed: $url"
    sha256sum "$dest.part" | grep -q "^$sha " || { rm -f "$dest.part"; die "checksum mismatch: $url"; }
    mv "$dest.part" "$dest"
}

# i386_missing — Debian/Ubuntu package names (with :i386) of the 32-bit libraries Wine needs
# that are not installed. Proton-CachyOS bundles most libraries but runs its 32-bit side on the
# system's libc, X11, FreeType, GnuTLS, GL, Vulkan and sound libraries; a fresh Ubuntu/Mint has
# none of them, and wineboot then fails with "/lib/ld-linux.so.2: could not open".
i386_missing() {
    local have lib pkgs pkg
    have=$(ldconfig -p 2>/dev/null | grep -F '(libc6)' || true)  # 32-bit x86 entries only
    while read -r lib pkgs; do
        grep -qF "$lib " <<<"$have" && continue
        [[ $lib == ld-linux.so.2 && -e /lib/ld-linux.so.2 ]] && continue
        for pkg in ${pkgs//|/ }; do  # first name this distribution has (Ubuntu 24.04+ uses t64 names)
            if apt-cache show "$pkg" >/dev/null 2>&1 || [[ $pkg == "${pkgs##*|}" ]]; then
                echo "$pkg:i386"; break
            fi
        done
    done <<'EOF'
ld-linux.so.2 libc6
libstdc++.so.6 libstdc++6
libfreetype.so.6 libfreetype6
libfontconfig.so.1 libfontconfig1
libgnutls.so.30 libgnutls30t64|libgnutls30
libX11.so.6 libx11-6
libXext.so.6 libxext6
libXrender.so.1 libxrender1
libXrandr.so.2 libxrandr2
libXi.so.6 libxi6
libXcursor.so.1 libxcursor1
libXinerama.so.1 libxinerama1
libXcomposite.so.1 libxcomposite1
libxkbcommon.so.0 libxkbcommon0
libwayland-client.so.0 libwayland-client0
libudev.so.1 libudev1
libdbus-1.so.3 libdbus-1-3
libpulse.so.0 libpulse0
libasound.so.2 libasound2t64|libasound2
libGL.so.1 libgl1
libvulkan.so.1 libvulkan1
EOF
}

wine_in() {  # wine_in PREFIX ARGS... — run the patched runner in a given prefix
    ADOBE_WINE_PREFIX="$1" "$BIN_DIR/adobe-wine" "${@:2}"
}

stop_prefix() {
    [[ -n "$WINESERVER_BIN" ]] || return 0
    WINEPREFIX="$1" "$WINESERVER_BIN" -k 2>/dev/null || true
    WINEPREFIX="$1" timeout 30s "$WINESERVER_BIN" -w 2>/dev/null || true
}
