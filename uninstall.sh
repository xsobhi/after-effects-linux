#!/usr/bin/env bash
# Remove the tools, menu entries and file associations installed by install.sh.
# Wine prefixes (your installed Adobe apps and their settings) and the runner are kept
# unless --all is given.
set -euo pipefail
LIB_DIR=$(dirname "$(readlink -f "$0")")/lib
# shellcheck source=lib/common.sh
source "$LIB_DIR/common.sh"
data=${XDG_DATA_HOME:-$HOME/.local/share}

for b in adobe-wine adobe-wine-open ae-linux ae-linux-gui; do
    [[ -L "$BIN_DIR/$b" ]] && rm -f "$BIN_DIR/$b"
done
for f in "$APPS_DIR"/adobe-wine-*.desktop; do
    [[ -e "$f" ]] || continue
    script=$(sed -n 's/^Exec="\([^"]*\)".*/\1/p' "$f")
    [[ -n "$script" && -f "$script" ]] && grep -q 'adobe-wine' "$script" && rm -f "$script"
    rm -f "$f"
done
desktop=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
for f in "$desktop"/adobe-wine-*.desktop; do
    [[ -e "$f" ]] && rm -f "$f"
done
rm -f "$APPS_DIR/ae-linux-setup.desktop" "$data"/icons/hicolor/256x256/apps/adobe-wine-*
rm -f "$data/thumbnailers/adobe-wine-exe.thumbnailer" "$data/adobe-wine/desktop-shortcuts"
if [[ -e /etc/binfmt.d/adobe-wine.conf ]]; then
    sudo sh -c 'rm -f /etc/binfmt.d/adobe-wine.conf; [ -e /proc/sys/fs/binfmt_misc/adobe-wine ] && echo -1 > /proc/sys/fs/binfmt_misc/adobe-wine' ||
        warn "remove /etc/binfmt.d/adobe-wine.conf as root"
fi
rm -f "$data/mime/packages/adobe-wine.xml"
update-mime-database "$data/mime" 2>/dev/null || true
update-desktop-database "$APPS_DIR" 2>/dev/null || true
rm -rf "$APP_DIR"
say "Removed the tools and menu entries."

if [[ "${1:-}" == --all ]]; then
    read -r -p "Also delete the runner and the default prefix $DEFAULT_PREFIX (installed Adobe apps)? [y/N] " answer
    if [[ "$answer" == [yY] ]]; then
        stop_prefix "$DEFAULT_PREFIX"
        rm -rf "$RUNNER_DIR" "$DEFAULT_PREFIX" "$ADOBE_WINE_CONFIG"
        say "Deleted the runner and the default prefix."
    fi
fi
