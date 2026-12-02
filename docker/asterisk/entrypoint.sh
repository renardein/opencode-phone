#!/bin/bash
# Берёт конфиги из тома /config (каталог config/ проекта) и запускает Asterisk на переднем плане.
set -euo pipefail

SRC=/config
GROUP=root
getent group asterisk >/dev/null 2>&1 && GROUP=asterisk

for f in pjsip.conf ari.conf http.conf extensions.conf modules.conf; do
  if [ ! -f "$SRC/$f" ]; then
    echo "Нет $SRC/$f. Создайте конфиги: docker compose run --rm init --mac ... --pc-ip ... --phone-ip ..." >&2
    exit 1
  fi
  [ -f "/etc/asterisk/$f.orig" ] || cp -a "/etc/asterisk/$f" "/etc/asterisk/$f.orig" 2>/dev/null || true
  tr -d '\r' < "$SRC/$f" > "/etc/asterisk/$f"
  chown "root:$GROUP" "/etc/asterisk/$f"
  chmod 640 "/etc/asterisk/$f"
done

if [ -f "$SRC/pjsip_notify_mwi.conf" ] && ! grep -q '^\[mwi_0\]' /etc/asterisk/pjsip_notify.conf 2>/dev/null; then
  { echo; tr -d '\r' < "$SRC/pjsip_notify_mwi.conf"; } >> /etc/asterisk/pjsip_notify.conf
fi

mkdir -p /var/run/asterisk /var/log/asterisk /var/lib/asterisk /var/spool/asterisk/recording /audio
if id asterisk >/dev/null 2>&1; then
  chown -R asterisk:asterisk /var/run/asterisk /var/log/asterisk /var/lib/asterisk /var/spool/asterisk 2>/dev/null || true
fi
chmod 755 /audio

exec asterisk -f -vvv
