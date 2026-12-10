#!/usr/bin/env bash
# Serve the okam-watch web interface on a second port, without moving the
# first one and without adopting a reverse proxy.
#
# WHY NOT A REVERSE PROXY
# -----------------------
# The obvious fix for "the page is 404 on 8443" is to point a proxy at the
# interface. On this host that is exactly the wrong move, and the code says so
# in two places (`lib/webui.serve`, README section 7): a proxy terminating TLS
# on this machine makes every request arrive from 127.0.0.1, which
# `is_remote()` reads as "local" -- and the LAN-only rule that guards every
# write then protects nothing. The interface therefore serves the second port
# ITSELF, with the certificate it already has.
#
# WHY A SECOND PORT AT ALL
# ------------------------
# When port 8443 is already occupied by another local service on the host, the
# web interface stays on 443 and optionally listens on a second port (e.g. 8444)
# without introducing a reverse proxy.
#
# USAGE (most of it needs root):
#   sudo tools/okam-watch/serve-extra-port.sh --pi pi@<PI_IP> --port 8444
#   tools/okam-watch/serve-extra-port.sh --pi pi@<PI_IP> --port 8444 --check
#
# WITHOUT ROOT, on the Pi, this still changes the config (it is owned by the
# service account) and restarts the service by signalling it -- systemd has
# Restart=always. Only the firewall rule needs root.

set -euo pipefail

PI_HOST=""
EXTRA_PORT="8444"
CONFIG_PATH="/home/pi/okam-watch/okam-watch/config.json"
CHECK_ONLY=0

while [ $# -gt 0 ]; do
    case "$1" in
        --pi)        PI_HOST="${2:?}"; shift 2 ;;
        --pi=*)      PI_HOST="${1#*=}"; shift ;;
        --port)      EXTRA_PORT="${2:?}"; shift 2 ;;
        --port=*)    EXTRA_PORT="${1#*=}"; shift ;;
        --config)    CONFIG_PATH="${2:?}"; shift 2 ;;
        --check)     CHECK_ONLY=1; shift ;;
        -h|--help)   sed -n '2,30p' "$0"; exit 0 ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
done

KEY="${OKAM_PI_KEY:-$HOME/.ssh/id_ed25519}"
if [ -z "$PI_HOST" ]; then
    echo "need --pi <user@host>" >&2
    exit 2
fi

SSH=(ssh -o ConnectTimeout=15 -i "$KEY" "$PI_HOST")

echo "=== state before ==="
"${SSH[@]}" "
systemctl show okam-watch-web -p MainPID -p Restart --no-pager
ss -ltn 2>/dev/null | grep -E ':443 |:$EXTRA_PORT ' || echo '  (extra port not listening)'
"

if [ "$CHECK_ONLY" = 1 ]; then
    echo
    echo "=== reachability check (from the Pi itself) ==="
    "${SSH[@]}" "curl -sk -o /dev/null -w '  https://127.0.0.1:$EXTRA_PORT/ -> %{http_code}\n' --max-time 6 https://127.0.0.1:$EXTRA_PORT/ || echo '  not answering locally'"
    echo
    echo "=== firewall (needs root to change) ==="
    # `sudo -n ... | head` returns head's status, so `|| echo` never fires on a
    # sudo that refused. Capture first, then branch on what came back.
    FW=$("${SSH[@]}" "sudo -n ufw status 2>/dev/null" || true)
    if [ -n "$FW" ]; then
        echo "$FW" | sed 's/^/  /'
    else
        echo "  cannot read ufw status without root."
        echo "  Check by hand from a workstation: a timeout on $EXTRA_PORT means"
        echo "  the listener is up but no rule allows it."
    fi
    exit 0
fi

echo
echo "=== 1/3  add the port to config.json (keeping the existing one) ==="
"${SSH[@]}" "python3 - <<'PYEOF'
import json, shutil, datetime
p = '$CONFIG_PATH'
shutil.copy2(p, p + '.bak-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
c = json.load(open(p))
web = c.setdefault('web', {})
first = web.get('port', 443)
ports = web.get('ports') or [first]
if $EXTRA_PORT not in ports:
    ports.append($EXTRA_PORT)
web['ports'] = ports
web['port'] = first          # keep the single-port key for older readers
json.dump(c, open(p, 'w'), ensure_ascii=False, indent=2)
print('  web =', json.dumps(web, ensure_ascii=False))
PYEOF"

echo
echo "=== 2/3  restart the service (SIGTERM; systemd has Restart=always) ==="
"${SSH[@]}" "
P=\$(systemctl show okam-watch-web -p MainPID --value)
kill -TERM \"\$P\" 2>/dev/null || true
sleep 12
NEW=\$(systemctl show okam-watch-web -p MainPID --value)
printf '  MainPID %s -> %s  (%s)\n' \"\$P\" \"\$NEW\" \"\$(systemctl is-active okam-watch-web)\"
ss -ltn 2>/dev/null | grep -E ':443 |:$EXTRA_PORT ' || echo '  warning: not listening on the expected ports'
"

echo
echo "=== 3/3  firewall ==="
echo "  The listener is up, but reaching it from the LAN also needs a rule."
echo "  On the Pi, with root:"
echo
echo "      sudo ufw allow $EXTRA_PORT/tcp"
echo "      sudo ufw status numbered"
echo
echo "  Then verify from a workstation:"
echo
echo "      curl -sk -o /dev/null -w '%{http_code}\\n' https://${PI_HOST#*@}:$EXTRA_PORT/enroll"
echo
echo "  Expect 303 (redirect to the login page). A timeout instead means the"
echo "  firewall rule is still missing -- the interface logs nothing for it,"
echo "  because the packet never arrives."
