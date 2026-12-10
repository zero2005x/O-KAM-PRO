#!/usr/bin/env bash
# Deploy okam-watch to the Raspberry Pi and run it as a service.
#
# WHY A SCRIPT
# ------------
# The Pi's copy was hand-synced once and then silently drifted a day behind:
# the tool there predated the alert matrix, the email channel, the cloud
# trigger and the empty-frame fix, and nothing said so. Deploying by hand is
# how a fix that exists on the workstation fails to exist where it runs.
#
# WHAT IT DOES NOT DO
# -------------------
# It does not copy `config.json` or `state/`. The Pi's config holds absolute
# paths that are correct there and wrong here, and its state holds the gallery
# and the event database -- the two things on the Pi that cannot be recreated.
# Overwriting either would be the most expensive possible convenience.
#
# It also does not install credentials. Those come from the workstation's
# gitignored files and are placed deliberately; see the note it prints at the
# end.
#
# USAGE
# -----
#   tools/okam-watch/deploy-pi.sh                 # sync code + install service
#   tools/okam-watch/deploy-pi.sh --dry-run       # show what would change
#   tools/okam-watch/deploy-pi.sh --no-service    # sync code only
#   tools/okam-watch/deploy-pi.sh --status        # what is running over there

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$HERE/../.." && pwd)"

HOST="<PI_IP>"
#: The account the *service* runs as, and the one that owns its files. The
#: deploy syncs code as this user -- no privileges needed, it owns the tree.
USER_NAME="pi"
#: The account privileged steps run as. Since the 2026-09-20 baseline `pi` has
#: no passwordless sudo on purpose: the okam-watch web service runs as `pi` and
#: is the only internet-facing component on the box, so a web bug must not be
#: able to become root. systemd unit installation goes through this account.
ADMIN_USER="okamadmin"
KEY="${OKAM_PI_KEY:-$HOME/.ssh/id_ed25519}"
REMOTE_DIR="/home/pi/okam-watch/okam-watch"
SERVICE="okam-watch"
DRY_RUN=0
DO_SERVICE=1
STATUS_ONLY=0

usage() { sed -n '2,32p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }

while [ $# -gt 0 ]; do
    case "$1" in
        --host)       HOST="${2:?}"; shift 2 ;;
        --host=*)     HOST="${1#*=}"; shift ;;
        --user)       USER_NAME="${2:?}"; shift 2 ;;
        --user=*)     USER_NAME="${1#*=}"; shift ;;
        --admin-user) ADMIN_USER="${2:?}"; shift 2 ;;
        --admin-user=*) ADMIN_USER="${1#*=}"; shift ;;
        --key)        KEY="${2:?}"; shift 2 ;;
        --key=*)      KEY="${1#*=}"; shift ;;
        --dir)        REMOTE_DIR="${2:?}"; shift 2 ;;
        --dir=*)      REMOTE_DIR="${1#*=}"; shift ;;
        --dry-run)    DRY_RUN=1; shift ;;
        --no-service) DO_SERVICE=0; shift ;;
        --status)     STATUS_ONLY=1; shift ;;
        -h|--help)    usage 0 ;;
        *)            echo "unknown argument: $1 (try --help)" >&2; exit 2 ;;
    esac
done

SSH=(ssh -F /dev/null -i "$KEY" -o StrictHostKeyChecking=no
     -o ConnectTimeout=10 "$USER_NAME@$HOST")
#: Same key, the admin account. Used only where root is genuinely required;
#: everything else stays on the unprivileged account so a deploy never depends
#: on the admin path being available.
SSH_ADMIN=(ssh -F /dev/null -i "$KEY" -o StrictHostKeyChecking=no
           -o ConnectTimeout=10 "$ADMIN_USER@$HOST")
note() { printf '  %s\n' "$*"; }
die()  { echo "error: $*" >&2; exit 1; }

[ -f "$KEY" ] || die "ssh key not found: $KEY"

if [ "$STATUS_ONLY" -eq 1 ]; then
    echo "=== service ==="
    "${SSH[@]}" "systemctl is-active $SERVICE 2>/dev/null || echo '(not running)';
                 systemctl is-enabled $SERVICE 2>/dev/null || echo '(not enabled)'" 2>&1 | sed 's/^/  /'
    echo "=== last log lines ==="
    "${SSH[@]}" "journalctl -u $SERVICE -n 15 --no-pager 2>/dev/null || echo '(no journal)'" 2>&1 | sed 's/^/  /'
    # The clip worker is the other half of the same feature and its own
    # service: without this line, "is the recheck running?" is unanswerable
    # from the deploy script.
    echo "=== clip worker ==="
    "${SSH[@]}" "systemctl is-active $SERVICE-clipworker 2>/dev/null || echo '(not running)';
                 systemctl is-enabled $SERVICE-clipworker 2>/dev/null || echo '(not enabled)'" 2>&1 | sed 's/^/  /'
    echo "=== clip worker, last log lines ==="
    "${SSH[@]}" "journalctl -u $SERVICE-clipworker -n 15 --no-pager 2>/dev/null || echo '(no journal)'" 2>&1 | sed 's/^/  /'
    exit 0
fi

echo "target: $USER_NAME@$HOST:$REMOTE_DIR (admin: $ADMIN_USER)"

# Fail before touching anything if the host is not there. Cheap, and it turns
# "the deploy did nothing" into a message that says so.
if ! ssh -F /dev/null -i "$KEY" -o StrictHostKeyChecking=no \
        -o ConnectTimeout=10 "$USER_NAME@$HOST" true 2>/dev/null; then
  echo "  UNREACHABLE: $USER_NAME@$HOST" >&2
  echo "  Home LAN: <PI_IP>    Off it: --host <PI_TAILSCALE_IP> (Tailscale)" >&2
  exit 1
fi

# --- 1. code ---------------------------------------------------------------
# config.json and state/ are excluded, deliberately: the first holds the Pi's
# absolute paths, the second holds the gallery and the event database.
# The include for config.example.json must come first: rsync applies rules in
# order and the first match wins, so a bare `config.*.json` exclude swallows
# the template too -- which is exactly how the Pi ended up with a config
# migration that reported there was nothing to add.
RSYNC_OPTS=(-az --delete
            --include 'config.example.json'
            --exclude 'config.json'
            --exclude 'config.*.json'
            --exclude 'state/'
            --exclude '__pycache__/'
            --exclude '*.pyc'
            # Local test artifacts: pytest writes .pytest_cache wherever it is
            # run, and shipping it to the Pi is noise the target never reads.
            --exclude '.pytest_cache/'
            # --delete removes anything in the target that is not in the
            # source, which is right for stale code and wrong for the
            # operator's own backups of the config this script refuses to sync.
            --exclude '*.bak*')
if [ "$DRY_RUN" -eq 1 ]; then
    echo
    echo "would sync (dry run):"
    rsync "${RSYNC_OPTS[@]}" --dry-run --itemize-changes \
          -e "ssh -F /dev/null -i $KEY -o StrictHostKeyChecking=no" \
          "$HERE/" "$USER_NAME@$HOST:$REMOTE_DIR/" | sed 's/^/  /'
else
    echo
    echo "syncing code"
    # No `|| true` here. It was there, and it hid a total failure: when the
    # default host (the home LAN <PI_IP>) stopped being reachable, every
    # deploy became a silent no-op -- the Pi kept running code from two days
    # earlier while the script reported success. The same shape as the other
    # silent failures this project has had to fix, this time in the tooling.
    if ! rsync "${RSYNC_OPTS[@]}" --itemize-changes \
          -e "ssh -F /dev/null -i $KEY -o StrictHostKeyChecking=no" \
          "$HERE/" "$USER_NAME@$HOST:$REMOTE_DIR/"; then
      echo
      echo "  DEPLOY FAILED: could not reach $USER_NAME@$HOST ($REMOTE_DIR)" >&2
      echo "  Nothing on the Pi was changed. Check the host:" >&2
      echo "    * on the home LAN it is <PI_IP>" >&2
      echo "    * off it, use Tailscale:  --host <PI_TAILSCALE_IP>" >&2
      exit 1
    fi
fi

# --- 1b. stale bytecode -----------------------------------------------------
# rsync excludes __pycache__ from the transfer but does not remove the copy
# already on the target, and rsync preserves source mtimes -- so a .pyc left
# behind can look valid for a source file that has changed. The symptom is a
# deploy that appears to succeed and changes nothing, which is exactly what
# happened while testing the Telegram fix: the new notify.py was on the Pi, the
# service had been restarted after it landed, and the old behaviour persisted.
echo
echo "clearing stale bytecode on the target"
if [ "$DRY_RUN" -eq 1 ]; then
    note "would remove __pycache__ under $REMOTE_DIR"
else
    "${SSH[@]}" "find $REMOTE_DIR -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null; \
                 echo \"  removed: \$(find $REMOTE_DIR -name __pycache__ -type d | wc -l) remaining\"" 2>&1
fi

# --- 2. config surface ------------------------------------------------------
# Report keys the local config has and the Pi's does not, rather than merging
# silently: the operator should decide, because a missing `did` and a missing
# `forbidden_window` are not the same kind of problem.
echo
echo "checking the Pi's config for keys added since it was written"
"${SSH[@]}" "python3 - <<'PY'
import json, pathlib
p = pathlib.Path('$REMOTE_DIR/config.json')
d = json.loads(p.read_text())
want = ['cloud', 'unreachable_after_failures', 'clip_recheck']
rules_want = ['notify_stranger_in_hours']
clip_want = ['mode', 'min_interval', 'clip_slack', 'clip_wait', 'clip_recheck_band']
missing = [k for k in want if k not in d]
tmpl = pathlib.Path('$REMOTE_DIR/config.example.json')
if tmpl.is_file():
    ex = json.loads(tmpl.read_text())
    for k in rules_want:
        if k not in (d.get('rules') or {}) and k in (ex.get('rules') or {}):
            missing.append('rules.' + k)
    if 'email' not in (d.get('notify') or {}) and 'email' in (ex.get('notify') or {}):
        missing.append('notify.email')
    # Keys inside clip_recheck are defaulted in lib/config.py, so a missing one
    # is reported but is not a failure: an old config runs in observe mode.
    for k in clip_want:
        if k not in (d.get('clip_recheck') or {}) and k in (ex.get('clip_recheck') or {}):
            missing.append('clip_recheck.' + k)
for k in missing:
    print('  MISSING:', k)
if not missing:
    print('  config has every key the current code expects')
PY" 2>&1 | sed 's/^/  /'

# --- 3. state directory -----------------------------------------------------
# The unit's ReadWritePaths names this directory, and systemd refuses to build
# the mount namespace if it does not exist -- which surfaces as
# "Failed to set up mount namespacing ... No such file or directory", a message
# that says nothing about the missing directory being the cause.
STATE_DIR="/home/$USER_NAME/okam-watch/state"
echo
echo "ensuring the state directory exists"
if [ "$DRY_RUN" -eq 1 ]; then
    note "would create $STATE_DIR/{captures,gallery}"
else
    "${SSH[@]}" "mkdir -p $STATE_DIR/captures $STATE_DIR/gallery && \
                 chmod 700 $STATE_DIR && ls -ld $STATE_DIR" 2>&1 | sed 's/^/  /'
fi

# --- 4. service -------------------------------------------------------------
if [ "$DO_SERVICE" -eq 1 ]; then
    echo
    echo "installing $SERVICE.service"
    UNIT=$(cat <<UNITEOF
[Unit]
Description=okam-watch - face watchlist monitoring for the O-KAM doorbell
Documentation=file:$REMOTE_DIR/README.md
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER_NAME
WorkingDirectory=$REMOTE_DIR

# okam-env.sh supplies the libhybris/bionic paths the vendor P2P library needs.
# It is sourced through bash because it uses shell \`export\` syntax, which
# systemd's EnvironmentFile does not accept.
Environment=OKAM_WATCH_CONFIG=$REMOTE_DIR/config.json
ExecStart=/bin/bash -c '. /home/$USER_NAME/okam-env.sh && exec /home/$USER_NAME/okam-venv/bin/python $REMOTE_DIR/okam-watch run'

# The camera is battery powered and refuses sessions after heavy use, so a
# crash loop here is worse than a slow restart: it is exactly the pattern the
# device punishes. Back off generously.
Restart=always
RestartSec=30

# Never let a runaway log fill the SD card.
StandardOutput=journal
StandardError=journal
SyslogIdentifier=okam-watch

# Hardening. The service needs to write only its own state directory.
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
# read-only, not hidden: the TLS key and certificate live in
# ~/okam-watch/tls, beside state/, and the service has to be able to read them.
ProtectHome=read-only
ReadWritePaths=$REMOTE_DIR /home/$USER_NAME/okam-watch/state

[Install]
WantedBy=multi-user.target
UNITEOF
)
    if [ "$DRY_RUN" -eq 1 ]; then
        printf '%s\n' "$UNIT" | sed 's/^/    | /'
    else
        printf '%s\n' "$UNIT" | "${SSH_ADMIN[@]}" \
            "sudo tee /etc/systemd/system/$SERVICE.service >/dev/null && \
             sudo systemctl daemon-reload && \
             sudo systemctl enable $SERVICE" 2>&1 | sed 's/^/  /'
        note "installed and enabled (not started)"
    fi
fi

# --- 5. web service ---------------------------------------------------------
if [ "$DO_SERVICE" -eq 1 ]; then
    echo
    echo "installing $SERVICE-web.service"
    WEBUNIT=$(cat <<UNITEOF
[Unit]
Description=okam-watch web interface (gallery, events, channel health)
Documentation=file:$REMOTE_DIR/README.md
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER_NAME
WorkingDirectory=$REMOTE_DIR
Environment=OKAM_WATCH_CONFIG=$REMOTE_DIR/config.json
ExecStart=/home/$USER_NAME/okam-venv/bin/python $REMOTE_DIR/okam-watch web

Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal
SyslogIdentifier=okam-watch-web

# The service runs as an ordinary user, so binding port 443 needs the
# capability granted explicitly. AmbientCapabilities (not just CapabilityBoundingSet)
# is what lets a non-root process keep it across the exec. Harmless if the
# interface is configured on a high port instead.
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE

NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=read-only
ReadWritePaths=$REMOTE_DIR /home/$USER_NAME/okam-watch/state

[Install]
WantedBy=multi-user.target
UNITEOF
)
    if [ "$DRY_RUN" -eq 1 ]; then
        printf '%s\n' "$WEBUNIT" | sed 's/^/    | /'
    else
        printf '%s\n' "$WEBUNIT" | "${SSH_ADMIN[@]}" \
            "sudo tee /etc/systemd/system/$SERVICE-web.service >/dev/null && \
             sudo systemctl daemon-reload && \
             sudo systemctl enable $SERVICE-web" 2>&1 | sed 's/^/  /'
        note "installed and enabled (not started)"
    fi
fi

# --- 5b. clip worker --------------------------------------------------------
# The other half of the event-clip recheck (docs/EVENT_CLIP_INTEGRATION.md):
# the watcher only enqueues, and this service does the slow replay. It ships
# installed but idle in practice -- clip_recheck.mode defaults to observe, so
# it writes the queue and nothing else until someone decides otherwise from
# `okam-clipworker summary`.
if [ "$DO_SERVICE" -eq 1 ]; then
    echo
    echo "installing $SERVICE-clipworker.service"
    CLIPUNIT=$(cat <<UNITEOF
[Unit]
Description=okam-clipworker - replay event clips and recheck the live verdict
Documentation=file:$REMOTE_DIR/README.md
After=network-online.target $SERVICE.service
Wants=network-online.target
# Not Requires=: the worker is useful whenever the watcher is queueing, and a
# watcher restart must not kill a replay that is already halfway through its
# announced blind window.

[Service]
Type=simple
User=$USER_NAME
WorkingDirectory=$REMOTE_DIR

# Same bridge environment as the watcher: the vendor P2P library needs the
# libhybris/bionic paths, and okam-env.sh uses shell \`export\` syntax that
# systemd's EnvironmentFile does not accept.
Environment=OKAM_WATCH_CONFIG=$REMOTE_DIR/config.json
ExecStart=/bin/bash -c '. /home/$USER_NAME/okam-env.sh && exec /home/$USER_NAME/okam-venv/bin/python $REMOTE_DIR/okam-clipworker run'

# A replay leaves the camera refusing connections for roughly a minute, and
# the worker also sets meta.blind_until so the watcher stays quiet through it.
# Restarting quickly would only race that recovery; the worker's own loop
# already waits out the rate limit, so a slow restart costs nothing.
Restart=always
RestartSec=60

StandardOutput=journal
StandardError=journal
SyslogIdentifier=okam-clipworker

NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=read-only
ReadWritePaths=$REMOTE_DIR /home/$USER_NAME/okam-watch/state

[Install]
WantedBy=multi-user.target
UNITEOF
)
    if [ "$DRY_RUN" -eq 1 ]; then
        printf '%s\n' "$CLIPUNIT" | sed 's/^/    | /'
    else
        printf '%s\n' "$CLIPUNIT" | "${SSH_ADMIN[@]}" \
            "sudo tee /etc/systemd/system/$SERVICE-clipworker.service >/dev/null && \
             sudo systemctl daemon-reload && \
             sudo systemctl enable $SERVICE-clipworker" 2>&1 | sed 's/^/  /'
        note "installed and enabled (not started)"
    fi
fi

# --- 6. what is still manual -----------------------------------------------
cat <<EOF

Still manual, on purpose:
  1. Credentials. The service needs THREE gitignored things that are not in the
     repository and are not copied here. Listing only the cloud account was how
     the Pi spent a whole day running with no way to open a camera session: the
     watcher started, polled the cloud, and could not capture anything, and the
     only symptom was a "gallery is empty" line at startup.

       ~/okam-watch/okam_cloud_photos.conf   cloud account (event trigger)
       ~/okam-watch/camera_creds.json        camera uid + pwd (P2P session)
       camera.wake_access_key / wake_secret_key in config.json

     Copy them from the workstation rather than retyping them:

       scp -i $KEY \\
           $PROJECT_ROOT/tools/okam_cloud_photos.conf \\
           $USER_NAME@$HOST:/home/$USER_NAME/okam-watch/okam_cloud_photos.conf
       scp -i $KEY \\
           $PROJECT_ROOT/research/analysis/.okam_test_creds.json \\
           $USER_NAME@$HOST:/home/$USER_NAME/okam-watch/camera_creds.json
       ssh -i $KEY $USER_NAME@$HOST 'chmod 600 ~/okam-watch/*.conf ~/okam-watch/camera_creds.json'

     Then point the config at them:

       "camera": { "creds_file": "/home/$USER_NAME/okam-watch/camera_creds.json",
                   "wake_access_key": "...", "wake_secret_key": "..." },
       "cloud":  { "creds_file": "/home/$USER_NAME/okam-watch/okam_cloud_photos.conf" }

     Verify with `okam-watch doctor` before believing any of it: it opens a real
     session and is the only check that proves the credentials work.

     Without the wake keys the camera cannot be woken from sleep and every
     attempt fails as CS2Error, which reads like a dead camera rather than a
     missing setting. The keys live in $PROJECT_ROOT/android-project/secrets.properties.

     The cloud trigger resolves it relative to the project root, which on the
     Pi is \$REMOTE_DIR/../.. -- so the file goes in ~/okam-watch/, next to
     okam-watch/. Adjust cloud.creds_file in the Pi's config if you put it
     elsewhere.

  2. Notification channels. Fill in notify.email / notify.telegram / notify.ntfy
     in the Pi's config.json, or the service writes events and tells nobody.

  3. Enrolment. The gallery lives in state/gallery and is empty until someone is
     enrolled. With an empty gallery every face is a stranger.

  4. Verification, once it looks configured:

       ssh -i $KEY $ADMIN_USER@$HOST 'sudo systemctl start $SERVICE $SERVICE-web $SERVICE-clipworker'
       $0 --status

     The clip worker starts in observe mode (clip_recheck.mode), so it fetches
     clips and records what it found without touching an event or sending
     anything. After about a week, read the phase-one data before changing it:

       ssh -i $KEY $USER_NAME@$HOST '$REMOTE_DIR/okam-clipworker summary --days 7'
EOF
