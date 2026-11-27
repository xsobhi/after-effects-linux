#!/usr/bin/env python3
"""File-manager thumbnailer: a Windows program's own icon as its thumbnail, as on Windows.

  exe_thumbnailer.py INPUT.exe OUTPUT.png SIZE      (registered by launchers.py)
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from launchers import exe_icon  # noqa: E402


def main(src, dest, size):
    ico = exe_icon(src)
    if not ico:
        return 1
    from PIL import Image
    with Image.open(io.BytesIO(ico)) as im:
        im.size = max(im.info.get('sizes', [im.size]))  # the largest image in the icon
        icon = im.convert('RGBA')
    if icon.width > size:
        icon = icon.resize((size, size), Image.LANCZOS)
    icon.save(dest, 'PNG')
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    try:
        sys.exit(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
    except Exception:  # not a PE file, no icon, damaged: the file manager shows its generic icon
        sys.exit(1)
