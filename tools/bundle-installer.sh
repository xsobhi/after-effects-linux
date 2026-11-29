#!/usr/bin/env bash
# After Effects on Linux - everything installer (made by tools/make-bundle.sh).
#
#   bash AE-Linux-Everything.run [--prefix DIR] [--presets DIR] [--yes] [--no-install]
#
# Puts back on this computer what the bundle was made from: the Wine prefix with the Adobe
# apps, plugins and settings, the patched Wine runner, the after-effects-linux tools (menu
# entries, file associations, desktop integration), the Sobhi Presets Browser panel and the preset
# packs, then runs both installers. Works offline. Paths that named the old home folder or
# the old preset folder are rewritten for this one.
set -euo pipefail
self=$(readlink -f "$0")

OLD_HOME='@OLD_HOME@'                  # filled in by make-bundle.sh
OLD_PRESETS='@OLD_PRESETS@'
PRESETS_NAME='@PRESETS_NAME@'

# opened from a file manager: carry on in a terminal (sudo and questions need one)
if [[ ! -t 0 && -z "${AE_BUNDLE_TERMINAL:-}" ]]; then
    export AE_BUNDLE_TERMINAL=1
    for t in x-terminal-emulator gnome-terminal konsole xfce4-terminal mate-terminal xterm; do
        command -v "$t" >/dev/null || continue
        case $t in
            gnome-terminal) exec "$t" -- bash "$self" "$@" ;;
            *) exec "$t" -e bash "$self" "$@" ;;
        esac
    done
    echo "Run this in a terminal: bash $self" >&2; exit 1
fi

say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[31mError: %s\033[0m\n' "$*" >&2; [[ -n "${AE_BUNDLE_TERMINAL:-}" ]] && read -rp "Press Enter to close. "; exit 1; }

prefix=$HOME/Wine
presets=$HOME/AE\ Presets
yes=0
install=1
while (($#)); do
    case $1 in
        --prefix) prefix=$(readlink -m "$2"); shift ;;
        --presets) presets=$(readlink -m "$2"); shift ;;
        --yes|-y) yes=1 ;;
        --no-install) install=0 ;;     # only put the files in place
        -h|--help) sed -n '2,10p' "$self"; exit 0 ;;
        *) die "unknown option: $1" ;;
    esac
    shift
done
share=${XDG_DATA_HOME:-$HOME/.local/share}
runner=$share/adobe-wine/runner
tools=$HOME/after-effects-linux
browser=$HOME/sobhi-presets-browser

cat <<EOF

  After Effects on Linux - everything installer

  Wine prefix (Adobe apps, plugins, settings)  -> $prefix
  Patched Wine runner                           -> $runner
  after-effects-linux tools                     -> $tools
  Sobhi Presets Browser panel                   -> $browser
  Preset packs                                  -> $presets/$PRESETS_NAME

  Anything already at these places is kept, renamed with a .old-DATE ending.
EOF
if ((!yes)); then
    read -rp "  Install? [Y/n] " answer
    [[ -z "$answer" || "$answer" == [Yy]* ]] || exit 0
fi

command -v zstd >/dev/null || { say "Installing zstd (unpacks the bundle)"; sudo apt-get install -y zstd || die "install zstd first"; }
pgrep -f 'wineserver' >/dev/null && die "Wine is running: close the Adobe apps first (or run: wineserver -k)"

stamp=$(date +%Y%m%d-%H%M%S)
keep_old() { [[ -e "$1" ]] && { mv "$1" "$1.old-$stamp"; echo "  kept the old $1 as $1.old-$stamp"; }; return 0; }

# unpack next to the home folder (same file system: moving into place is instant)
stage=$(mktemp -d "$HOME/.ae-linux-bundle.XXXX")
trap 'rm -rf "$stage"' EXIT
line=$(awk '/^__PAYLOAD_BELOW__$/ { print NR + 1; exit }' "$self")
say "Unpacking (this takes a while: tens of gigabytes)"
size=$(( $(stat -c %s "$self") ))
if command -v pv >/dev/null; then
    tail -n +"$line" "$self" | pv -s "$size" | zstd -dc | tar -x -C "$stage"
else
    tail -n +"$line" "$self" | zstd -dc | tar -x -C "$stage"
fi

say "Moving everything into place"
mkdir -p "$(dirname "$prefix")" "$(dirname "$runner")" "$presets"
keep_old "$prefix"; mv "$stage/prefix" "$prefix"
keep_old "$runner"; mv "$stage/runner" "$runner"
keep_old "$tools"; mv "$stage/repo" "$tools"
keep_old "$browser"; mv "$stage/preset-browser" "$browser"
if [[ -d "$stage/presets/$PRESETS_NAME" ]]; then
    keep_old "$presets/$PRESETS_NAME"; mv "$stage/presets/$PRESETS_NAME" "$presets/"
fi

say "Pointing the prefix at this computer's folders"
NEW_PRESETS="$presets/$PRESETS_NAME" OLD_HOME="$OLD_HOME" OLD_PRESETS="$OLD_PRESETS" python3 - "$prefix" <<'PY'
import glob, os, sys
prefix = sys.argv[1]
old_home, new_home = os.environ['OLD_HOME'], os.path.expanduser('~')
old_presets, new_presets = os.environ['OLD_PRESETS'], os.environ['NEW_PRESETS']

def win(p):            # /a/b -> Z:\a\b
    return 'Z:' + p.replace('/', '\\')

def rewrite(path, pairs):
    try:
        with open(path, encoding='utf-8', errors='surrogateescape') as f:
            text = f.read()
    except OSError:
        return
    new = text
    for a, b in pairs:
        if a and a != b:
            new = new.replace(a, b)
    if new != text:
        with open(path, 'w', encoding='utf-8', errors='surrogateescape') as f:
            f.write(new)
        print('  updated', path)

# the preset packs moved: the Sobhi Presets Browser's library list and index (Linux and Windows paths)
data = os.path.join(prefix, 'drive_c/users')
pairs = [(old_presets, new_presets), (win(old_presets), win(new_presets))]
for name in ('libraries.txt', 'index.tsv'):
    for f in glob.glob(os.path.join(data, '*/AppData/Local/PresetBrowser', name)):
        rewrite(f, pairs)
# the home folder: registry paths are Z:\\home\\user\\ (backslashes doubled in .reg files)
reg = lambda p: win(p).replace('\\', '\\\\')
for f in ('user.reg', 'system.reg', 'userdef.reg'):
    rewrite(os.path.join(prefix, f), [(reg(old_home) + '\\\\', reg(new_home) + '\\\\'),
                                      (reg(old_presets), reg(new_presets))])
PY

((install)) || { say "Files are in place (--no-install: skipped install.sh)"; exit 0; }

say "Installing the After Effects on Linux tools (system packages, menus, the Wine fixes)"
(cd "$tools" && bash ./install.sh --prefix "$prefix") || die "install.sh failed (see above); run it again with: cd $tools && ./install.sh --prefix $prefix"

say "Installing the Sobhi Presets Browser panel"
need=()
command -v ffmpegthumbnailer >/dev/null || need+=(ffmpegthumbnailer)
python3 -c "import gi; gi.require_version('Gtk', '3.0'); gi.require_version('Gst', '1.0'); import cairo" 2>/dev/null ||
    need+=(python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-gst-plugins-base-1.0)
gst-inspect-1.0 gtksink >/dev/null 2>&1 || need+=(gstreamer1.0-gtk3)
gst-inspect-1.0 avdec_h264 >/dev/null 2>&1 || need+=(gstreamer1.0-libav)
((${#need[@]})) && { sudo apt-get install -y "${need[@]}" || echo "  could not install: ${need[*]} (hover videos need them)"; }
(cd "$browser" && bash ./install.sh "$prefix") || die "the Sobhi Presets Browser installer failed"

say "Done"
cat <<EOF
  Start After Effects from the applications menu. The Sobhi Presets Browser is under
  Window > Sobhi Presets Browser.jsx; your packs are in $presets/$PRESETS_NAME.
  The disk cache was left out of the bundle: After Effects fills it again as you work.
EOF
[[ -n "${AE_BUNDLE_TERMINAL:-}" ]] && read -rp "  Press Enter to close. "
exit 0
__PAYLOAD_BELOW__
