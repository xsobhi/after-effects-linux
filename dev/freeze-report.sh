#!/usr/bin/env bash
# Developer helper: what a frozen Adobe app is waiting on, read from outside. It attaches no
# debugger and sends no signal, so the app is left exactly as it is.
#   dev/freeze-report.sh [EXE-NAME]      (default AfterFX.exe) > report.txt
set -u
exe=${1:-AfterFX.exe}
pid=$(pgrep -f "^C:.*$exe" | head -1)
[[ -n "$pid" ]] || { echo "no $exe running" >&2; exit 1; }
echo "== $exe pid $pid, $(date)"
ps -o pid,stat,pcpu,etime,args -p "$pid" | cut -c1-120

echo; echo "== threads: state, CPU ticks, kernel wait (busy first)"
for t in /proc/$pid/task/*; do
    tid=${t##*/}
    read -r -a st < "$t/stat" 2>/dev/null || continue
    # field 3 = state, 14/15 = user/system ticks (after the comm field, which has no spaces in Wine)
    printf '%s %s %8s %-24s %s\n' "$tid" "${st[2]}" "$(( st[13] + st[14] ))" \
        "$(cat "$t/wchan" 2>/dev/null)" "$(cat "$t/comm" 2>/dev/null)"
done | sort -k3 -n -r | head -40

echo; echo "== CPU over 2 seconds (threads that ran)"
declare -A before
for t in /proc/$pid/task/*; do read -r -a st < "$t/stat" 2>/dev/null && before[${t##*/}]=$(( st[13] + st[14] )); done
sleep 2
for t in /proc/$pid/task/*; do
    read -r -a st < "$t/stat" 2>/dev/null || continue
    d=$(( st[13] + st[14] - ${before[${t##*/}]:-0} ))
    ((d > 0)) && printf '%s ran %s ticks, state %s, %s\n' "${t##*/}" "$d" "${st[2]}" "$(cat "$t/wchan" 2>/dev/null)"
done

echo; echo "== X: is the pointer or keyboard grabbed by someone (the desktop frozen too)?"
python3 - <<'EOF'
from Xlib import display, X
d = display.Display()
r = d.screen().root
p = r.grab_pointer(False, 0, X.GrabModeAsync, X.GrabModeAsync, X.NONE, X.NONE, X.CurrentTime)
k = r.grab_keyboard(False, X.GrabModeAsync, X.GrabModeAsync, X.CurrentTime)
names = {X.GrabSuccess: 'free', X.AlreadyGrabbed: 'GRABBED by another client', X.GrabFrozen: 'frozen'}
print('pointer:', names.get(p, p), ' keyboard:', names.get(k, k))
if p == X.GrabSuccess: d.ungrab_pointer(X.CurrentTime)
if k == X.GrabSuccess: d.ungrab_keyboard(X.CurrentTime)
d.flush()
EOF

echo; echo "== wineserver"
ps -o pid,stat,pcpu,etime,args -C wineserver 2>/dev/null | cut -c1-100

echo; echo "== last Wine messages"
log=${ADOBE_WINE_LOG:-}
for f in "$log" "$HOME/.local/share/adobe-wine/logs"/*; do
    [[ -f "$f" ]] && { echo "-- $f"; tail -n 30 "$f"; }
done 2>/dev/null | tail -n 60
