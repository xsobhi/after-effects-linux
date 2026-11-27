#!/usr/bin/env python3
"""Create menu entries, start scripts and file associations for Adobe apps found by scan.py.

  launchers.py SCAN.json
"""
import io
import json
import os
import re
import struct
import subprocess
import sys

HOME = os.path.expanduser('~')
DATA = os.environ.get('XDG_DATA_HOME', os.path.join(HOME, '.local', 'share'))
BIN = os.path.join(HOME, '.local', 'bin')
ICONS = os.path.join(DATA, 'icons', 'hicolor', '256x256', 'apps')
# Windows programs, installers and shortcuts: double-clicking one runs it in the Adobe prefix,
# so plugin installers put their files where the Adobe apps look for them.
EXE_TYPES = ['application/x-msdownload', 'application/vnd.microsoft.portable-executable',
             'application/x-ms-dos-executable', 'application/x-msi', 'application/x-ms-shortcut',
             'application/x-bat', 'text/x-ms-regedit']
# Types whose icon the file manager shows from the program itself (exe_thumbnailer.py)
THUMB_TYPES = ['application/x-msdownload', 'application/vnd.microsoft.portable-executable',
               'application/x-ms-dos-executable', 'application/x-dosexec']
MIME = {'After Effects': ('application/x-adobe-aftereffects-project', 'After Effects project', ['*.aep', '*.aet'])}
CATEGORIES = {'Audition': 'AudioVideo;Audio;', 'Photoshop': 'Graphics;2DGraphics;RasterGraphics;',
              'Illustrator': 'Graphics;2DGraphics;VectorGraphics;', 'InDesign': 'Graphics;Publishing;',
              'Lightroom Classic': 'Graphics;Photography;', 'Bridge': 'Graphics;Viewer;'}
# Opened with the app, without making it the default (shared-mime-info's own types)
OPENS = {'Photoshop': 'image/vnd.adobe.photoshop;'}
# Apps that already got a desktop shortcut once: one you delete is not put back
SHORTCUTS_MADE = os.path.join(DATA, 'adobe-wine', 'desktop-shortcuts')
WRAPPER = '''#!/usr/bin/env bash
# Start {name} ({version}) in its Wine prefix; Linux file paths become Windows paths.
exe={exe!r}
args=()
for a in "$@"; do
    if [[ -e "$a" ]]; then a=$(ADOBE_WINE_PREFIX={prefix!r} "$HOME/.local/bin/adobe-wine" winepath -w "$(readlink -f "$a")" 2>/dev/null); fi
    args+=("$a")
done
cd "$(dirname "$exe")"
export ADOBE_WINE_LOG="${{ADOBE_WINE_LOG:-$HOME/.local/share/adobe-wine/logs/{slug}.log}}"
ADOBE_WINE_PREFIX={prefix!r} exec "$HOME/.local/bin/adobe-wine" "$exe" "${{args[@]}}"
'''


def pe_resources(data):
    """Return {(type, id): bytes} for the PE resource tree (first language of each)."""
    pe = struct.unpack_from('<I', data, 0x3c)[0]
    nsec, optsz = struct.unpack_from('<H', data, pe + 6)[0], struct.unpack_from('<H', data, pe + 20)[0]
    magic = struct.unpack_from('<H', data, pe + 24)[0]
    rva = struct.unpack_from('<I', data, pe + 24 + (112 if magic == 0x20b else 96) + 16)[0]
    sections = [struct.unpack_from('<8sIIII', data, pe + 24 + optsz + i * 40) for i in range(nsec)]
    def off(r):
        for _, vsize, va, rsize, roff in sections:
            if va <= r < va + max(vsize, rsize):
                return roff + r - va
    root, out = off(rva), {}
    def entries(o):
        named, ids = struct.unpack_from('<HH', data, o + 12)
        for i in range(named + ids):
            name, target = struct.unpack_from('<II', data, o + 16 + i * 8)
            yield name, target
    for rtype, t in entries(root):
        if not t & 0x80000000:
            continue
        for rid, n in entries(root + (t & 0x7fffffff)):
            if not n & 0x80000000:
                continue
            for _, leaf in entries(root + (n & 0x7fffffff)):
                drva, size = struct.unpack_from('<II', data, root + leaf)
                out[(rtype, rid)] = data[off(drva):off(drva) + size]
                break
    return out


def exe_icon(exe):
    """The exe's main icon as the bytes of an .ico file, or None."""
    with open(exe, 'rb') as f:
        res = pe_resources(f.read())
    groups = [k for k in res if k[0] == 14]  # directory order: the first is the one Windows shows
    if not groups:
        return None
    grp = res[groups[0]]
    count = struct.unpack_from('<H', grp, 4)[0]
    entries, images = [], []
    for i in range(count):
        w, h, colors, _, planes, bpp, size, icon_id = struct.unpack_from('<BBBBHHIH', grp, 6 + i * 14)
        image = res.get((3, icon_id), b'')
        entries.append((w, h, colors, planes, bpp, len(image)))
        images.append(image)
    offset = 6 + 16 * count
    ico = struct.pack('<HHH', 0, 1, count)
    for (w, h, colors, planes, bpp, size), image in zip(entries, images):
        ico += struct.pack('<BBBBHHII', w, h, colors, 0, planes, bpp, size, offset)
        offset += size
    return ico + b''.join(images)


def extract_icon(exe, dest_base):
    """Write the exe's main icon as .ico, plus a 256px .png when Pillow is available."""
    ico = exe_icon(exe)
    if not ico:
        return None
    with open(dest_base + '.ico', 'wb') as f:
        f.write(ico)
    try:
        from PIL import Image
        with Image.open(io.BytesIO(ico)) as im:
            im.size = max(im.info.get('sizes', [im.size]))
            im.convert('RGBA').resize((256, 256)).save(dest_base + '.png')
        return dest_base + '.png'
    except Exception:
        return dest_base + '.ico'


def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def desktop_dir():
    try:
        out = subprocess.run(['xdg-user-dir', 'DESKTOP'], capture_output=True, text=True).stdout.strip()
    except OSError:
        out = ''
    return out if out and out != HOME else os.path.join(HOME, 'Desktop')


def desktop_shortcut(entry_path, folder, made):
    """Put the app on the desktop the first time it's found, and in place of the installer's .lnk.

    Returns True when a new shortcut was made."""
    desktop = desktop_dir()
    if not os.path.isdir(desktop):
        return False
    lnks = [os.path.join(desktop, f) for f in os.listdir(desktop)
            if f.lower() == folder.lower() + '.lnk']     # "Adobe Photoshop 2020.lnk", made by the installer
    target = os.path.join(desktop, os.path.basename(entry_path))
    key = os.path.basename(entry_path)
    if key in made and not lnks:
        if os.path.exists(target):  # keep it up to date (icon, start script)
            write_shortcut(entry_path, target)
        return False
    new = not os.path.exists(target)
    write_shortcut(entry_path, target)
    for lnk in lnks:
        os.remove(lnk)
    made.add(key)
    return new


def write_shortcut(entry_path, target):
    with open(entry_path) as src, open(target, 'w') as dst:
        dst.write(src.read())
    os.chmod(target, 0o755)
    # Nemo/Nautilus run desktop files only when marked trusted
    subprocess.run(['gio', 'set', target, 'metadata::trusted', 'true'], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def install(app, made, new_apps):
    name = app['folder'].replace('Adobe ', '')                    # "After Effects 2020"
    script = os.path.join(BIN, slug(name))
    os.makedirs(BIN, exist_ok=True); os.makedirs(ICONS, exist_ok=True)
    with open(script, 'w') as f:
        f.write(WRAPPER.format(name=name, version=app['version'], exe=app['exe'], prefix=app['prefix'],
                                slug=slug(name)))
    os.chmod(script, 0o755)
    icon = extract_icon(app['exe'], os.path.join(ICONS, 'adobe-wine-' + slug(name))) or 'applications-multimedia'
    exe_class = os.path.splitext(os.path.basename(app['exe']))[0].replace(' ', '')
    mime = MIME.get(app['app'])
    entry = ['[Desktop Entry]', 'Type=Application', f"Name={app['folder']}",   # "Adobe After Effects 2020"
             f"GenericName={app['app']}", f"Comment=Adobe {app['app']} {app['version']} (Wine)",
             f'Exec="{script}" %F', f'Icon={icon}', 'Terminal=false',
             'Categories=' + CATEGORIES.get(app['app'], 'AudioVideo;Video;Graphics;'),
             f'StartupWMClass=steam_app_{exe_class}', 'StartupNotify=true']
    if mime or app['app'] in OPENS:
        entry.append('MimeType=' + (mime[0] + ';' if mime else '') + OPENS.get(app['app'], ''))
    path = os.path.join(DATA, 'applications', f'adobe-wine-{slug(name)}.desktop')
    first = not os.path.exists(path)
    with open(path, 'w') as f:
        f.write('\n'.join(entry) + '\n')
    if mime:
        install_mime(*mime)
        subprocess.run(['xdg-mime', 'default', os.path.basename(path), mime[0]], check=False)
    on_desktop = desktop_shortcut(path, app['folder'], made)
    if first or on_desktop:
        new_apps.append(app['folder'])
    print(f"  {app['folder']}: menu entry" + (' + desktop shortcut' if on_desktop else '') + f' + {script}')


def install_exe_handler():
    path = os.path.join(DATA, 'applications', 'adobe-wine-open.desktop')
    entry = ['[Desktop Entry]', 'Type=Application', 'Name=Windows Program (Adobe Wine)',
             'Comment=Run Windows programs, installers and registry files in the Adobe Wine prefix',
             f'Exec="{os.path.join(BIN, "adobe-wine-open")}" %f',
             'Icon=application-x-ms-dos-executable', 'Terminal=false', 'NoDisplay=true',
             'StartupNotify=true', 'MimeType=' + ';'.join(EXE_TYPES) + ';']
    with open(path, 'w') as f:
        f.write('\n'.join(entry) + '\n')
    subprocess.run(['xdg-mime', 'default', os.path.basename(path)] + EXE_TYPES, check=False)
    print('  .exe/.msi/.lnk/.bat/.reg files now open in the Adobe prefix')
    # Windows programs show their own icon in the file manager, as on Windows
    thumbs = os.path.join(DATA, 'thumbnailers')
    os.makedirs(thumbs, exist_ok=True)
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'exe_thumbnailer.py')
    with open(os.path.join(thumbs, 'adobe-wine-exe.thumbnailer'), 'w') as f:
        f.write('[Thumbnailer Entry]\nTryExec=python3\n'
                f'Exec=python3 "{script}" %i %o %s\nMimeType=' + ';'.join(THUMB_TYPES) + ';\n')


def install_mime(mtype, comment, globs):
    pkg = os.path.join(DATA, 'mime', 'packages')
    os.makedirs(pkg, exist_ok=True)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
           f'  <mime-type type="{mtype}">\n    <comment>{comment}</comment>\n'
           + ''.join(f'    <glob pattern="{g}"/>\n' for g in globs) + '  </mime-type>\n</mime-info>\n')
    with open(os.path.join(pkg, 'adobe-wine.xml'), 'w') as f:
        f.write(xml)
    subprocess.run(['update-mime-database', os.path.join(DATA, 'mime')], check=False)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if os.environ.get('ADOBE_WINE_EXE_HANDLER', '1') != '0':
        install_exe_handler()
    new_apps = []
    if os.environ.get('ADOBE_WINE_MENU', '1') != '0':
        try:
            with open(SHORTCUTS_MADE) as f:
                made = set(f.read().split())
        except OSError:
            made = set()
        with open(sys.argv[1]) as f:
            for app in json.load(f):
                install(app, made, new_apps)
        os.makedirs(os.path.dirname(SHORTCUTS_MADE), exist_ok=True)
        with open(SHORTCUTS_MADE, 'w') as f:
            f.write('\n'.join(sorted(made)) + '\n')
    subprocess.run(['update-desktop-database', os.path.join(DATA, 'applications')], check=False)
    if new_apps and os.environ.get('ADOBE_WINE_NOTIFY'):
        subprocess.run(['notify-send', '-a', 'After Effects on Linux', '-i', 'system-software-install',
                        'Added to the menu and desktop', ', '.join(new_apps)], check=False)
