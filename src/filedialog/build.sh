#!/usr/bin/env bash
# Build filedialog.dll (x86_64 Windows) and the 32-bit copy for 32-bit programs
# (output32, default filedialog32.dll) with Zig's bundled clang + mingw-w64 headers.
#   ZIG=/path/to/zig ./build.sh [output.dll [output32.dll]]
set -euo pipefail
cd "$(dirname "$0")"
zig="${ZIG:-zig}"
out="${1:-filedialog.dll}"
out32="${2:-${out%.dll}32.dll}"
for target in x86_64 x86; do
    o=$out; [[ $target == x86 ]] && o=$out32
    "$zig" cc -target $target-windows-gnu -O2 -shared -Wall -Wno-unused-parameter \
        -o "$o" main.c dialog.c results.c customize.c show.c fallback.c util.c filedialog.def \
        -lole32 -lshell32 -luuid -luser32
    rm -f "${o%.dll}.lib" "${o%.dll}.pdb"
    printf 'built %s\n' "$o"
done
