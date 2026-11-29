#!/usr/bin/env python3
"""Create menu entries, start scripts and file associations for Adobe apps found by scan.py.

  launchers.py SCAN.json
"""
import io
import json
import os
import re
import shlex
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


LNK_FLAGS_IDLIST, LNK_FLAGS_LINKINFO, LNK_UNICODE = 0x1, 0x2, 0x80
LNK_STRINGS = [(0x4, 'name'), (0x8, 'relative'), (0x10, 'workdir'), (0x20, 'args'), (0x40, 'icon')]
# Start Menu shortcuts that are not programs to start from the Linux menu
SKIP_LNK = re.compile(r'uninstall|remove|help|readme|read me|documentation|manual|website|web site|'
                      r'license|licence|release notes|what.s new|support|register', re.I)
PROGRAM_PREFIX = 'adobe-wine-program-'   # menu entries made from Start Menu shortcuts
# Programs built on Chromium Embedded (CefSharp: aescripts + aeplugins, ZXP installer) render
# in software: through DXVK on the NVIDIA GPU their pages lagged and clicks landed off target.
# CEF reads these switches from the program's command line.
CEF_ARGS = ['--disable-gpu', '--disable-gpu-compositing']
PROGRAM_WRAPPER = '''#!/usr/bin/env bash
# Start {name} in the Adobe Wine prefix (made from its Start Menu shortcut).
cd {workdir} 2>/dev/null || cd {exedir}
export ADOBE_WINE_LOG="${{ADOBE_WINE_LOG:-$HOME/.local/share/adobe-wine/logs/{slug}.log}}"
ADOBE_WINE_PREFIX={prefix} exec "$HOME/.local/bin/adobe-wine" {exe} {args}
'''


def read_lnk(path):
    """Target, arguments, working folder and icon of a Windows .lnk (Windows paths), or None."""
    with open(path, 'rb') as f:
        data = f.read()
    if len(data) < 0x4c or struct.unpack_from('<I', data, 0)[0] != 0x4c:
        return None
    flags = struct.unpack_from('<I', data, 0x14)[0]
    pos, out = 0x4c, {}
    if flags & LNK_FLAGS_IDLIST:
        pos += 2 + struct.unpack_from('<H', data, pos)[0]
    if flags & LNK_FLAGS_LINKINFO:
        size, header, info_flags, _, base = struct.unpack_from('<IIIII', data, pos)
        if info_flags & 1:                                   # VolumeIDAndLocalBasePath
            if header >= 0x24:
                ubase = struct.unpack_from('<I', data, pos + 0x1c)[0]
                end = data.index(b'\0\0', pos + ubase)
                end += (end - pos - ubase) % 2
                out['target'] = data[pos + ubase:end].decode('utf-16-le', 'replace')
            else:
                out['target'] = data[pos + base:data.index(b'\0', pos + base)].decode('cp1252', 'replace')
        pos += size
    for bit, key in LNK_STRINGS:
        if flags & bit:
            count = struct.unpack_from('<H', data, pos)[0]
            pos += 2
            n = count * 2 if flags & LNK_UNICODE else count
            raw = data[pos:pos + n]
            out[key] = raw.decode('utf-16-le' if flags & LNK_UNICODE else 'cp1252', 'replace')
            pos += n
    if 'target' not in out and out.get('relative'):
        out['target'] = os.path.normpath(os.path.join(os.path.dirname(path), out['relative']))
    return out if out.get('target') else None


def unix_path(prefix, winpath):
    """C:\\Program Files\\X.exe -> the file in the prefix (case-insensitive), or None."""
    winpath = os.path.expandvars(winpath.replace('%', '$')) if '%' in winpath else winpath
    m = re.match(r'([A-Za-z]):[\\/]*(.*)', winpath)
    if not m:
        return winpath if os.path.exists(winpath) else None
    path = os.path.realpath(os.path.join(prefix, 'dosdevices', m.group(1).lower() + ':'))
    for part in filter(None, re.split(r'[\\/]+', m.group(2))):
        try:
            names = os.listdir(path)
        except OSError:
            return None
        match = next((n for n in names if n == part), None) or next((n for n in names if n.lower() == part.lower()), None)
        if match is None:
            return None
        path = os.path.join(path, match)
    return path


def start_menu_shortcuts(prefix):
    roots = [os.path.join(prefix, 'drive_c', 'ProgramData', 'Microsoft', 'Windows', 'Start Menu')]
    users = os.path.join(prefix, 'drive_c', 'users')
    if os.path.isdir(users):
        roots += [os.path.join(users, u, 'AppData', 'Roaming', 'Microsoft', 'Windows', 'Start Menu')
                  for u in sorted(os.listdir(users)) if u.lower() != 'public']
    for root in roots:
        for d, _, files in os.walk(root):
            for f in sorted(files):
                if f.lower().endswith('.lnk'):
                    yield os.path.join(d, f)


def installer_desktop_lnks(prefix, name):
    """.lnk files named NAME that an installer put on the desktop (yours or the prefix's Public one)."""
    found = []
    for desktop in (desktop_dir(), os.path.join(prefix, 'drive_c', 'users', 'Public', 'Desktop')):
        if os.path.isdir(desktop):
            found += [os.path.join(desktop, f) for f in os.listdir(desktop) if f.lower() == name.lower() + '.lnk']
    return found


def install_programs(prefixes, adobe_exes, made, new_apps):
    """Menu entries (and desktop shortcuts where the installer made one) for the other Windows
    programs in the Start Menu: plugin tools, ZXP installers, Maxon App, ..."""
    apps_dir = os.path.join(DATA, 'applications')
    scripts = os.path.join(DATA, 'adobe-wine', 'programs')
    os.makedirs(scripts, exist_ok=True); os.makedirs(ICONS, exist_ok=True)
    keep = set()
    for prefix in prefixes:
        for lnk in start_menu_shortcuts(prefix):
            name = os.path.splitext(os.path.basename(lnk))[0]
            if SKIP_LNK.search(name):
                continue
            try:
                info = read_lnk(lnk)
            except (OSError, struct.error, ValueError):
                continue
            exe = info and unix_path(prefix, info['target'])
            if not exe or not exe.lower().endswith('.exe') or not os.path.isfile(exe):
                continue
            if os.path.realpath(exe) in adobe_exes:            # the Adobe apps have their own entries
                continue
            key = slug(name)
            path = os.path.join(apps_dir, PROGRAM_PREFIX + key + '.desktop')
            if path in keep:
                continue
            keep.add(path)
            workdir = unix_path(prefix, info['workdir']) if info.get('workdir') else None
            args = [a.strip('"') for a in re.findall(r'"[^"]*"|\S+', info.get('args', ''))]
            if os.path.exists(os.path.join(os.path.dirname(exe), 'libcef.dll')):
                args += CEF_ARGS
            script = os.path.join(scripts, key)
            with open(script, 'w') as f:
                f.write(PROGRAM_WRAPPER.format(name=name, exe=shlex.quote(exe), prefix=shlex.quote(prefix), slug=key,
                                               exedir=shlex.quote(os.path.dirname(exe)),
                                               workdir=shlex.quote(workdir or os.path.dirname(exe)),
                                               args=' '.join(shlex.quote(a) for a in args)))
            os.chmod(script, 0o755)
            icon_src = exe
            if info.get('icon'):
                icon_file = unix_path(prefix, info['icon'].split(',')[0])
                if icon_file and icon_file.lower().endswith(('.exe', '.dll')):
                    icon_src = icon_file
            try:
                icon = extract_icon(icon_src, os.path.join(ICONS, PROGRAM_PREFIX + key))
            except Exception:
                icon = None
            exe_class = re.sub(r'[^A-Za-z0-9_-]', '', os.path.splitext(os.path.basename(exe))[0])
            entry = ['[Desktop Entry]', 'Type=Application', f'Name={name}',
                     f'Comment={name} (Windows program in the Adobe Wine prefix)',
                     f'Exec="{script}"', f'Icon={icon or "application-x-ms-dos-executable"}',
                     'Terminal=false', 'Categories=AudioVideo;Video;', f'StartupWMClass=steam_app_{exe_class}',
                     'StartupNotify=true', f'X-Adobe-Wine-Shortcut={lnk}']
            first = not os.path.exists(path)
            with open(path, 'w') as f:
                f.write('\n'.join(entry) + '\n')
            # Desktop: only where the installer put the program on the desktop, as on Windows
            lnks = installer_desktop_lnks(prefix, name)
            target = os.path.join(desktop_dir(), os.path.basename(path))
            on_desktop = False
            if lnks:
                on_desktop = not os.path.exists(target)
                write_shortcut(path, target)
                for l in lnks:
                    if l.startswith(desktop_dir() + os.sep):
                        os.remove(l)
                made.add(os.path.basename(path))
            elif os.path.exists(target):
                write_shortcut(path, target)       # keep it up to date
            if first or on_desktop:
                new_apps.append(name)
            print(f'  {name}: menu entry' + (' + desktop shortcut' if on_desktop else ''))
    # Programs uninstalled since: their entries go too (desktop shortcuts are the user's to delete)
    for f in os.listdir(apps_dir):
        p = os.path.join(apps_dir, f)
        if f.startswith(PROGRAM_PREFIX) and f.endswith('.desktop') and p not in keep:
            os.remove(p)
            script = os.path.join(scripts, f[len(PROGRAM_PREFIX):-len('.desktop')])
            if os.path.exists(script):
                os.remove(script)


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
            apps = json.load(f)
        for app in apps:
            install(app, made, new_apps)
        prefixes = list(dict.fromkeys([a['prefix'] for a in apps] +
                                      [p for p in [os.environ.get('ADOBE_WINE_DEFAULT_PREFIX')]
                                       if p and os.path.isdir(os.path.join(p, 'drive_c'))]))
        install_programs(prefixes, {os.path.realpath(a['exe']) for a in apps}, made, new_apps)
        os.makedirs(os.path.dirname(SHORTCUTS_MADE), exist_ok=True)
        with open(SHORTCUTS_MADE, 'w') as f:
            f.write('\n'.join(sorted(made)) + '\n')
    subprocess.run(['update-desktop-database', os.path.join(DATA, 'applications')], check=False)
    if new_apps and os.environ.get('ADOBE_WINE_NOTIFY'):
        subprocess.run(['notify-send', '-a', 'After Effects on Linux', '-i', 'system-software-install',
                        'Added to the menu and desktop', ', '.join(new_apps)], check=False)
