#!/bin/bash
set -e
SRC="$(cd "$(dirname "$0")/../config" && pwd)"
for f in pjsip.conf extensions.conf ari.conf http.conf modules.conf; do
  [ -f /etc/asterisk/$f.orig ] || cp /etc/asterisk/$f /etc/asterisk/$f.orig 2>/dev/null || true
  tr -d '\r' < $SRC/$f > /etc/asterisk/$f
done
if [ -f "$SRC/pjsip_notify_mwi.conf" ] && ! grep -q '^\[mwi_0\]' /etc/asterisk/pjsip_notify.conf; then
  (echo; tr -d '\r' < "$SRC/pjsip_notify_mwi.conf") >> /etc/asterisk/pjsip_notify.conf
fi
mkdir -p /var/run/asterisk /var/log/asterisk /var/lib/asterisk /var/spool/asterisk/recording
pkill -x asterisk 2>/dev/null || true
sleep 1
exec asterisk -f -vvv
