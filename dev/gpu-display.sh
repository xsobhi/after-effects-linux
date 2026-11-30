#!/usr/bin/env bash
# Developer helper: a hidden X display WITH the GPU (default :78), for testing what Xvfb
# cannot run (Vulkan/D3D presentation, DXVK, PRIME offload): a headless Weston with its GL
# renderer, a rootful Xwayland in it, and Muffin as window manager. Nothing shows on the
# real desktop. Idempotent. Needs weston.
#   dev/gpu-display.sh [:N]
set -u
disp=${1:-${GPU_DISPLAY:-:78}}
n=${disp#:}
sock=wl-adobe-wine-$n
logs=${XDG_RUNTIME_DIR:-/tmp}/adobe-wine-hidden
mkdir -p "$logs"
command -v weston >/dev/null || { echo "needs weston (sudo apt install weston)" >&2; exit 1; }
if [[ ! -S "${XDG_RUNTIME_DIR:?}/$sock" ]]; then
    setsid nohup weston --backend=headless --renderer=gl --width=1920 --height=1080 \
        --socket="$sock" --idle-time=0 > "$logs/weston-$n.log" 2>&1 &
    for _ in $(seq 50); do [[ -S "$XDG_RUNTIME_DIR/$sock" ]] && break; sleep 0.1; done
fi
if ! pgrep -f "Xwayland $disp " >/dev/null; then
    WAYLAND_DISPLAY=$sock setsid nohup Xwayland "$disp" -geometry 1920x1080 -noreset \
        > "$logs/xwayland-$n.log" 2>&1 &
    for _ in $(seq 50); do DISPLAY=$disp xdpyinfo >/dev/null 2>&1 && break; sleep 0.1; done
    DISPLAY=$disp xrandr --output XWAYLAND0 --mode 1920x1080 2>/dev/null   # it starts at 5120x2880
fi
if ! pgrep -f "muffin --replace --display=$disp" >/dev/null; then
    # Own D-Bus session: a second Muffin on the user's bus would take over its services.
    setsid nohup dbus-run-session -- muffin --replace --display="$disp" --sm-disable > "$logs/muffin-$n.log" 2>&1 &
    sleep 2
fi
pgrep -af "weston --backend=headless.*$sock|Xwayland $disp |muffin --replace --display=$disp" | grep -v dbus-run-session
