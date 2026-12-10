#!/usr/bin/env bash
# Create the private CA and the server certificate for the web interface.
#
# WHY A PRIVATE CA AND NOT A SELF-SIGNED CERT
# -------------------------------------------
# A bare self-signed certificate gets exactly the same browser interstitial as
# no certificate at all, so it solves nothing. The point of this script is the
# CA: install `ca.crt` once on each device, and every certificate this CA signs
# is trusted from then on -- including the next one, when this expires.
#
# WHY 825 DAYS
# ------------
# Apple caps TLS server certificates at 825 days, and that cap applies to
# certificates from user-installed roots too. A longer one would work on
# Android and desktop Chrome and fail on an iPhone, which is the worst kind of
# failure: it looks fine on the machine you tested from. 825 days is also what
# mkcert uses. The CA itself is not a TLS server certificate and is signed for
# 10 years, so re-issuing the server certificate is the only maintenance.
#
# The CA key never leaves this machine. Only `ca.crt` is meant to be copied to
# devices -- it is a public certificate and safe to move around; `ca.key` is
# not, and the script refuses to continue if it is readable by anyone else.
#
# USAGE
#   tools/okam-watch/make-tls-cert.sh                     # ~/okam-watch/tls
#   tools/okam-watch/make-tls-cert.sh --dir /etc/okam/tls
#   tools/okam-watch/make-tls-cert.sh --name raspberrypi.local --ip <PI_IP>
#   tools/okam-watch/make-tls-cert.sh --force             # re-issue the server cert
#
# Re-issuing the server certificate does NOT require reinstalling the CA on any
# device. That is the whole reason the CA exists.

set -euo pipefail

DIR="${HOME}/okam-watch/tls"
NAME="raspberrypi.local"
IP="<PI_IP>"
FORCE=0
EXTRA_SAN=""

usage() { sed -n '2,32p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }

while [ $# -gt 0 ]; do
    case "$1" in
        --dir)   DIR="${2:?}"; shift 2 ;;
        --dir=*) DIR="${1#*=}"; shift ;;
        --name)  NAME="${2:?}"; shift 2 ;;
        --name=*) NAME="${1#*=}"; shift ;;
        --ip)    IP="${2:?}"; shift 2 ;;
        --ip=*)  IP="${1#*=}"; shift ;;
        --san)   EXTRA_SAN="${2:?}"; shift 2 ;;
        --force) FORCE=1; shift ;;
        -h|--help) usage 0 ;;
        *) echo "unknown option: $1" >&2; usage 1 ;;
    esac
done

command -v openssl >/dev/null 2>&1 || { echo "openssl not found" >&2; exit 1; }

mkdir -p "$DIR"
chmod 700 "$DIR"

CA_KEY="$DIR/ca.key"
CA_CRT="$DIR/ca.crt"
SRV_KEY="$DIR/server.key"
SRV_CRT="$DIR/server.crt"

# ---- 1. the CA, once ------------------------------------------------------
if [ -f "$CA_KEY" ] && [ -f "$CA_CRT" ]; then
    echo "CA        : $CA_CRT (keeping the existing one)"
else
    echo "creating the CA -- this is the file you install on each device"
    openssl req -x509 -newkey rsa:2048 -sha256 -days 3650 -nodes \
        -keyout "$CA_KEY" -out "$CA_CRT" \
        -subj "/CN=okam-watch local CA/O=okam-watch" \
        -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        >/dev/null 2>&1
    chmod 600 "$CA_KEY"
fi
chmod 644 "$CA_CRT"

if [ -f "$CA_KEY" ] && [ "$(stat -c '%a' "$CA_KEY")" != "600" ]; then
    echo "refusing to continue: $CA_KEY is mode $(stat -c '%a' "$CA_KEY"), expected 600" >&2
    exit 1
fi

# ---- 2. the server certificate -------------------------------------------
if [ -f "$SRV_CRT" ] && [ -f "$SRV_KEY" ] && [ "$FORCE" -eq 0 ]; then
    echo "cert      : $SRV_CRT (already present; --force to re-issue)"
else
    # A SAN is not optional: Chrome has ignored CN for years and a certificate
    # without one is rejected outright.
    SAN="DNS:${NAME},DNS:$(hostname),IP:${IP}"
    [ -n "$EXTRA_SAN" ] && SAN="${SAN},${EXTRA_SAN}"
    cat > "$DIR/server.ext" <<EOF
basicConstraints=CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=${SAN}
EOF
    openssl req -newkey rsa:2048 -sha256 -nodes \
        -keyout "$SRV_KEY" -out "$DIR/server.csr" \
        -subj "/CN=${NAME}/O=okam-watch" >/dev/null 2>&1
    openssl x509 -req -in "$DIR/server.csr" \
        -CA "$CA_CRT" -CAkey "$CA_KEY" -CAcreateserial \
        -out "$SRV_CRT" -days 825 -sha256 \
        -extfile "$DIR/server.ext" >/dev/null 2>&1
    rm -f "$DIR/server.csr"
    chmod 600 "$SRV_KEY"
    chmod 644 "$SRV_CRT"
    echo "issued    : $SRV_CRT"
    echo "valid for : 825 days (the Apple limit for user-installed roots)"
fi

echo
openssl x509 -in "$SRV_CRT" -noout -subject -dates \
    -ext subjectAltName | sed 's/^/  /'

cat <<EOF

Next
----
1. Point the service at these files, in config.json:

     "web": { "port": 443,
              "tls": { "cert": "$SRV_CRT", "key": "$SRV_KEY" } }

2. Restart:   sudo systemctl restart okam-watch-web
3. Verify:    curl --cacert $CA_CRT https://${NAME}/ -o /dev/null -w '%{http_code}\\n'

Install the CA on each device (this file, and only this file):
    $CA_CRT

The CA key stays here and is not for copying:
    $CA_KEY
EOF
