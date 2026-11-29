#!/usr/bin/env python3
"""File type icons for a Wine prefix, from the desktop's icon theme.

  file_icons.py PREFIX REG

Windows programs ask the shell for a file's icon (After Effects' Project panel, file
dialogs); Wine answers with a blank page for any type that has no DefaultIcon. For the media
and document types Adobe apps work with, this writes the desktop's icon (image-png,
video-x-generic, ...) as C:\\windows\\resources\\file-icons\\<name>.ico and appends registry
entries to REG: a DefaultIcon for the type's existing class, or a class of its own for a type
nothing registered. Types with an icon already (Adobe's own, e.g. .psd, .aep) are left alone.
Run again after changing the icon theme.
"""
import io
import os
import re
import sys

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gio, Gtk   # noqa: E402
from PIL import Image                # noqa: E402

# extension -> icon names to try, most specific first
GENERIC = {'image': 'image-x-generic', 'video': 'video-x-generic', 'audio': 'audio-x-generic',
           'text': 'text-x-generic', 'doc': 'x-office-document', 'app': 'application-x-generic'}
TYPES = {
    'png': ('image-png', 'image'), 'jpg': ('image-jpeg', 'image'), 'jpeg': ('image-jpeg', 'image'),
    'gif': ('image-gif', 'image'), 'bmp': ('image-bmp', 'image'), 'tif': ('image-tiff', 'image'),
    'tiff': ('image-tiff', 'image'), 'tga': ('image-x-tga', 'image'), 'webp': ('image-webp', 'image'),
    'exr': ('image-x-exr', 'image'), 'hdr': ('image-x-hdr', 'image'), 'dpx': ('image-x-dpx', 'image'),
    'svg': ('image-svg+xml', 'image'), 'eps': ('image-x-eps', 'image'), 'ai': ('application-illustrator', 'image'),
    'psd': ('image-vnd.adobe.photoshop', 'image'), 'heic': ('image-heif', 'image'),
    'mp4': ('video-mp4', 'video'), 'm4v': ('video-mp4', 'video'), 'mov': ('video-quicktime', 'video'),
    'avi': ('video-x-msvideo', 'video'), 'mkv': ('video-x-matroska', 'video'), 'webm': ('video-webm', 'video'),
    'mxf': ('application-mxf', 'video'), 'mpg': ('video-mpeg', 'video'), 'mpeg': ('video-mpeg', 'video'),
    'wmv': ('video-x-ms-wmv', 'video'), 'flv': ('video-x-flv', 'video'),
    'wav': ('audio-x-wav', 'audio'), 'mp3': ('audio-mpeg', 'audio'), 'aac': ('audio-aac', 'audio'),
    'm4a': ('audio-mp4', 'audio'), 'flac': ('audio-flac', 'audio'), 'ogg': ('audio-x-vorbis+ogg', 'audio'),
    'aif': ('audio-x-aiff', 'audio'), 'aiff': ('audio-x-aiff', 'audio'),
    'pdf': ('application-pdf', 'doc'), 'txt': ('text-plain', 'text'), 'csv': ('text-csv', 'text'),
    'json': ('application-json', 'text'), 'srt': ('application-x-subrip', 'text'),
    'jsx': ('application-javascript', 'text'), 'js': ('application-javascript', 'text'),
    'ttf': ('font-x-generic', 'app'), 'otf': ('font-x-generic', 'app'),
    'zip': ('application-zip', 'app'),
}
SIZES = (16, 24, 32, 48, 256)
CLASS = 'adobewine.{}file'


def icon_theme():
    theme = Gtk.IconTheme()
    try:
        name = Gio.Settings.new('org.cinnamon.desktop.interface').get_string('icon-theme')
    except Exception:
        try:
            name = Gio.Settings.new('org.gnome.desktop.interface').get_string('icon-theme')
        except Exception:
            name = None
    if name:
        theme.set_custom_theme(name)
    return theme


def render(theme, names):
    """The first of names the theme has, as an .ico (bytes), or None."""
    for name in names:
        if not theme.has_icon(name):
            continue
        images = []
        for size in SIZES:
            try:
                pixbuf = theme.load_icon(name, size, Gtk.IconLookupFlags.FORCE_SIZE)
            except Exception:
                continue
            ok, data = pixbuf.save_to_bufferv('png', [], [])
            if ok:
                images.append(Image.open(io.BytesIO(data)).convert('RGBA'))
        if images:
            out = io.BytesIO()
            big = max(images, key=lambda im: im.width)
            big.save(out, format='ICO', sizes=[(im.width, im.height) for im in images],
                     append_images=[im for im in images if im is not big])
            return out.getvalue()
    return None


def registry(prefix):
    try:
        with open(os.path.join(prefix, 'system.reg'), encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return ''


def key_body(reg, key):
    m = re.search(r'^\[%s\] [^\n]*\n(.*?)(?:\n\n|\Z)' % re.escape(key.replace('\\', '\\\\')), reg,
                  re.M | re.S | re.I)
    return m.group(1) if m else None


def default_value(body):
    m = body and re.search(r'^@="((?:[^"\\]|\\.)*)"', body, re.M)
    return m.group(1).replace('\\\\', '\\') if m else None


def main(prefix, out):
    reg = registry(prefix)
    theme = icon_theme()
    folder = os.path.join(prefix, 'drive_c', 'windows', 'resources', 'file-icons')
    os.makedirs(folder, exist_ok=True)
    lines, done = [], {}
    for ext, (specific, kind) in sorted(TYPES.items()):
        cls = default_value(key_body(reg, r'Software\Classes\.' + ext))
        if cls and default_value(key_body(reg, 'Software\\Classes\\%s\\DefaultIcon' % cls)):
            continue                                   # has an icon (e.g. Adobe's own)
        names = (specific, GENERIC[kind])
        if names not in done:
            data = render(theme, names)
            path = None
            if data:
                path = os.path.join(folder, names[0] + '.ico')
                with open(path, 'wb') as f:
                    f.write(data)
            done[names] = path
        path = done[names]
        if not path:
            continue
        win = 'C:\\windows\\resources\\file-icons\\' + os.path.basename(path)
        esc = lambda s: s.replace('\\', '\\\\').replace('"', '\\"')
        if not cls:
            cls = CLASS.format(ext)
            lines += ['', '[HKEY_CLASSES_ROOT\\.%s]' % ext, '@="%s"' % esc(cls)]
        lines += ['', '[HKEY_CLASSES_ROOT\\%s\\DefaultIcon]' % cls, '@="%s"' % esc(win)]
    with open(out, 'a', encoding='utf-8', newline='') as f:
        if f.tell() == 0:
            f.write('Windows Registry Editor Version 5.00\r\n')
        f.write('\r\n'.join(lines) + '\r\n')
    print('file icons: %d types' % (sum(1 for l in lines if l.endswith('DefaultIcon]'))))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
