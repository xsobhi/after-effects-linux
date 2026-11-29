#!/usr/bin/env bash
# Make an "everything" installer to move this After Effects setup to another computer:
# one file with the Wine prefix (Adobe apps, plugins, scripts, settings), the patched Wine
# runner, this repository, the Sobhi Presets Browser and a folder of preset packs. On the other
# computer:  bash AE-Linux-Everything.run   (tools/bundle-installer.sh is its first part).
#
#   tools/make-bundle.sh OUT.run [--prefix DIR] [--presets DIR] [--preset-browser DIR]
#
# Defaults: the prefix from ~/.config/adobe-wine/config, no presets, ~/sobhi-presets-browser.
# The disk cache (AppData/Local/Temp) and prefix backups are left out. The result is
# private: it holds your Adobe installation and paid packs, so keep it off public places.
# Compression uses zstd with JOBS threads (default 2), at low CPU and disk priority.
set -euo pipefail
here=$(dirname "$(readlink -f "$0")")
repo=$(readlink -f "$here/..")

out=${1:?usage: make-bundle.sh OUT.run [--prefix DIR] [--presets DIR] [--preset-browser DIR]}
shift
prefix=$(sed -n 's/^ADOBE_WINE_DEFAULT_PREFIX=//p' "${XDG_CONFIG_HOME:-$HOME/.config}/adobe-wine/config" 2>/dev/null | tr -d "'\"")
prefix=${prefix:-$HOME/Wine}
runner=$(sed -n 's/^ADOBE_WINE_RUNNER_DIR=//p' "${XDG_CONFIG_HOME:-$HOME/.config}/adobe-wine/config" 2>/dev/null | tr -d "'\"")
runner=${runner:-${XDG_DATA_HOME:-$HOME/.local/share}/adobe-wine/runner}
presets=
browser=$HOME/sobhi-presets-browser
while (($#)); do
    case $1 in
        --prefix) prefix=$(readlink -f "$2"); shift ;;
        --presets) presets=$(readlink -f "$2"); shift ;;
        --preset-browser) browser=$(readlink -f "$2"); shift ;;
        *) echo "unknown option: $1" >&2; exit 1 ;;
    esac
    shift
done
[[ -d "$prefix/drive_c" ]] || { echo "no Wine prefix at $prefix" >&2; exit 1; }
[[ -x "$runner/files/bin/wine" ]] || { echo "no runner at $runner" >&2; exit 1; }
command -v zstd >/dev/null || { echo "needs zstd" >&2; exit 1; }
pgrep -f wineserver >/dev/null && { echo "Wine is running: close the Adobe apps first" >&2; exit 1; }

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
git -C "$repo" archive --prefix=repo/ HEAD | tar -x -C "$stage"
[[ -d "$browser/.git" ]] && git -C "$browser" archive --prefix=preset-browser/ HEAD | tar -x -C "$stage"

name=$(basename "${presets:-none}")
esc() { printf '%s' "$1" | sed 's/[][\\.*^$,&/]/\\&/g'; }
sed -e "s|@OLD_HOME@|$HOME|" -e "s|@OLD_PRESETS@|${presets}|" -e "s|@PRESETS_NAME@|${name}|" \
    "$here/bundle-installer.sh" > "$out"
grep -q '^__PAYLOAD_BELOW__$' "$out"

sources=(-C "$stage" repo)
[[ -d "$stage/preset-browser" ]] && sources+=(preset-browser)
# rename on the way in (S: leave symbolic link targets alone, the prefix links z: to /)
transforms=(--transform "s,^$(esc "$(basename "$prefix")"),prefix,S"
            --transform "s,^$(esc "$(basename "$runner")"),runner,S")
sources+=(-C "$(dirname "$prefix")" "$(basename "$prefix")" -C "$(dirname "$runner")" "$(basename "$runner")")
if [[ -n "$presets" ]]; then
    transforms+=(--transform "s,^$(esc "$name"),presets/$(esc "$name"),S")
    sources+=(-C "$(dirname "$presets")" "$name")
fi
base=$(basename "$prefix")
echo "Packing into $out (prefix $prefix, runner $runner${presets:+, presets $presets})"
nice -n 19 ionice -c 3 tar -c "${transforms[@]}" \
    --exclude="$base/drive_c/users/*/AppData/Local/Temp/*" --exclude="$base/drive_c/users/*/Temp/*" \
    --exclude="$base/.backup-*" --exclude="$base/dosdevices/com*" --exclude='__pycache__' \
    "${sources[@]}" |
    nice -n 19 zstd -q -T"${JOBS:-2}" -3 >> "$out"
chmod +x "$out"
ls -lh "$out" | awk '{print "Made", $9, "(" $5 ")"}'
