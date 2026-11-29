#!/usr/bin/env bash
# Build the Wine modules this project ships in prebuilt/wine/ from source: the Wine of the
# pinned Proton-CachyOS 11.0 build (CachyOS/wine-cachyos at the commit its "wine"
# submodule points to) with patches/00*.patch applied.
#
#   src/wine/build.sh [WORKDIR]        (default ~/.cache/adobe-wine/wine-src)
#
# Needs: git, gcc, gcc-mingw-w64-x86-64, gcc-mingw-w64-i686, flex, bison, autoconf,
# python3, and the X11/FreeType/fontconfig/GL/Vulkan/gnutls/dbus development packages
# (Ubuntu: libx11-dev libxext-dev libxrandr-dev libxi-dev libxcursor-dev libxcomposite-dev
# libxinerama-dev libxfixes-dev libxrender-dev libfreetype-dev libfontconfig-dev libgl-dev
# libvulkan-dev libxkbcommon-dev libwayland-dev libgnutls28-dev libdbus-1-dev).
# JOBS (default 2) sets the build parallelism.
set -euo pipefail
here=$(dirname "$(readlink -f "$0")")
repo=$(readlink -f "$here/../..")
work=${1:-$HOME/.cache/adobe-wine/wine-src}
commit=b5f2dc7b5906ef864f83df8fef94c9f539eaad2d   # proton-cachyos tag cachyos-11.0-20260703-slr
out=$repo/prebuilt/wine

if [[ ! -d "$work/.git" ]]; then
    mkdir -p "$work"
    git -C "$work" init -q
    git -C "$work" remote add cachyos https://github.com/CachyOS/wine-cachyos.git
fi
git -C "$work" fetch -q --depth 1 cachyos "$commit"
git -C "$work" checkout -q -f FETCH_HEAD
git -C "$work" clean -qfdx -e build64
for p in "$repo"/patches/00*.patch; do
    git -C "$work" apply "$p"
done

cd "$work"
tools/make_requests >/dev/null
tools/make_specfiles >/dev/null
autoreconf -fi >/dev/null 2>&1
python3 dlls/winevulkan/make_vulkan >/dev/null

mkdir -p build64
cd build64
[[ -f Makefile ]] || ../configure --enable-archs=x86_64 --disable-tests >configure.log
make -j"${JOBS:-2}" dlls/winex11.drv/all dlls/win32u/all dlls/user32/all server/all \
    dlls/winevulkan/all dlls/vulkan-1/all dlls/comdlg32/all

mkdir -p "$out"
strip --strip-debug -o "$out/winex11.so" dlls/winex11.drv/winex11.so
strip --strip-debug -o "$out/win32u.so" dlls/win32u/win32u.so
strip --strip-debug -o "$out/wineserver" server/wineserver
x86_64-w64-mingw32-strip --strip-debug -o "$out/win32u.dll" dlls/win32u/x86_64-windows/win32u.dll
x86_64-w64-mingw32-strip --strip-debug -o "$out/user32.dll" dlls/user32/x86_64-windows/user32.dll
# winevulkan shares generated structures with win32u.so: it has to come from the same build
strip --strip-debug -o "$out/winevulkan.so" dlls/winevulkan/winevulkan.so
x86_64-w64-mingw32-strip --strip-debug -o "$out/winevulkan.dll" dlls/winevulkan/x86_64-windows/winevulkan.dll
x86_64-w64-mingw32-strip --strip-debug -o "$out/vulkan-1.dll" dlls/vulkan-1/x86_64-windows/vulkan-1.dll
x86_64-w64-mingw32-strip --strip-debug -o "$out/comdlg32.dll" dlls/comdlg32/x86_64-windows/comdlg32.dll
(cd "$out" && sha256sum winex11.so win32u.so win32u.dll user32.dll wineserver winevulkan.so winevulkan.dll vulkan-1.dll comdlg32.dll)
