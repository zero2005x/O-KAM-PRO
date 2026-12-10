#!/system/bin/sh
# Mount a copy of the system CA store with our CA added, over the real one.
# Ephemeral by design: it disappears on reboot, so the phone is not left with a
# permanently trusted interception CA.
set -e
SRC=/system/etc/security/cacerts
WORK=/data/local/tmp/cacerts
rm -rf "$WORK"
mkdir -p "$WORK"
# Unmount any leftover bind first: if a previous run's source directory was
# deleted while still mounted, $SRC reads as empty and this copy would produce
# a store containing only our CA -- which is a broken trust store, not a fix.
umount "$SRC" 2>/dev/null || true

cp "$SRC"/* "$WORK"/ 2>/dev/null || true
cp /sdcard/mitmproxy-ca.crt "$WORK/c8750f0d.0"
chmod 644 "$WORK"/*
chown 0:0 "$WORK"/*
COUNT=$(ls "$WORK" | wc -l)
echo "count_in_work=$COUNT"
if [ "$COUNT" -lt 50 ]; then
  echo "REFUSING to mount: only $COUNT entries, the system store did not copy."
  echo "Mounting this would replace a working trust store with a near-empty one."
  exit 1
fi
mount --bind "$WORK" "$SRC"
echo "--- after mount ---"
ls -l "$SRC/c8750f0d.0"
echo "count_in_system=$(ls "$SRC" | wc -l)"
