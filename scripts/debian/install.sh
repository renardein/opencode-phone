#!/bin/bash
# Установка opencode voice на Debian 13 (запускать от root из каталога проекта).
#
#   sudo MAC=AABBCCDDEEFF SERVER_IP=192.168.1.20 PHONE_IP=192.168.1.50 bash scripts/debian/install.sh
#
# Необязательные переменные: WITH_RVC=1 (нужна видеокарта), OPENCODE_URL=http://IP_ПК:28894
# Скрипт можно запускать повторно: уже сделанное не ломается.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SVC_USER=opencode-voice
DATA_DIR=/var/lib/opencode-voice
WITH_RVC="${WITH_RVC:-0}"
UV_DIR=/opt/uv-tool
export UV_PYTHON_INSTALL_DIR=/opt/uv-python

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'ОШИБКА: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "запустите от root (sudo)"
[ -f "$APP_DIR/bridge/bridge.py" ] || die "не найден проект в $APP_DIR"

say "Пакеты Debian"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
if ! apt-cache policy asterisk | grep -q "Candidate: [0-9]"; then
  die "в репозитории этого дистрибутива нет пакета asterisk (так в Debian 12 и 13). Используйте запуск в Docker (compose.yaml, образы на Ubuntu 22.04) или соберите Asterisk из исходников. Этот скрипт рассчитан на Ubuntu 22.04."
fi
apt-get install -y -qq asterisk ffmpeg python3 python3-venv python3-pip libsndfile1 ca-certificates curl
apt-get install -y -qq asterisk-modules 2>/dev/null || true
if [ "$WITH_RVC" = 1 ]; then apt-get install -y -qq git; fi

say "Конфигурация (пароли создаются из шаблонов)"
if ! ls "$APP_DIR"/config/SEP*.cnf.xml >/dev/null 2>&1 || [ ! -f "$APP_DIR/config/pjsip.conf" ]; then
  [ -n "${MAC:-}" ] && [ -n "${SERVER_IP:-}" ] && [ -n "${PHONE_IP:-}" ] \
    || die "нет config/pjsip.conf. Задайте MAC, SERVER_IP, PHONE_IP, например: MAC=AABBCCDDEEFF SERVER_IP=192.168.1.20 PHONE_IP=192.168.1.50"
  python3 "$APP_DIR/scripts/init_config.py" --mac "$MAC" --pc-ip "$SERVER_IP" --phone-ip "$PHONE_IP" --panel-lan \
    ${OPENCODE_URL:+--opencode-url "$OPENCODE_URL"}
fi

say "Пользователь и каталоги"
id "$SVC_USER" >/dev/null 2>&1 || useradd --system --home-dir "$DATA_DIR" --shell /usr/sbin/nologin "$SVC_USER"
usermod -aG asterisk "$SVC_USER"
install -d -o "$SVC_USER" -g asterisk -m 2775 "$DATA_DIR/audio"
chmod 755 "$DATA_DIR"
chown -R "$SVC_USER":asterisk "$APP_DIR"
chmod 750 "$APP_DIR/config"
chmod 640 "$APP_DIR"/config/*.conf "$APP_DIR"/config/SEP*.cnf.xml 2>/dev/null || true

say "Python 3.12 через uv (в Debian 13 по умолчанию 3.13, у проекта проверена 3.12)"
if [ ! -x "$UV_DIR/bin/uv" ]; then
  python3 -m venv "$UV_DIR"
  "$UV_DIR/bin/pip" install -q uv
fi
UV="$UV_DIR/bin/uv"
"$UV" python install 3.12

say "Окружение моста"
[ -d "$APP_DIR/bridge/.venv" ] || "$UV" venv --python 3.12 "$APP_DIR/bridge/.venv"
"$UV" pip install --python "$APP_DIR/bridge/.venv/bin/python" -r "$APP_DIR/requirements-bridge.txt"

say "Окружение сервера озвучки (PyTorch для процессора)"
[ -d "$APP_DIR/bridge/.tts-venv" ] || "$UV" venv --python 3.12 "$APP_DIR/bridge/.tts-venv"
TTS_PY="$APP_DIR/bridge/.tts-venv/bin/python"
if [ "$WITH_RVC" = 1 ]; then
  "$UV" pip install --python "$TTS_PY" torch torchaudio
  "$UV" pip install --python "$TTS_PY" -r "$APP_DIR/requirements-tts.txt"
else
  "$UV" pip install --python "$TTS_PY" torch torchaudio --index-url https://download.pytorch.org/whl/cpu
  grep -v '^git+' "$APP_DIR/requirements-tts.txt" > /tmp/requirements-tts-nogit.txt
  "$UV" pip install --python "$TTS_PY" -r /tmp/requirements-tts-nogit.txt
fi
chown -R "$SVC_USER":asterisk "$APP_DIR/bridge"

say "Модели (около 140 МБ без RVC)"
MODEL_ARGS=""; [ "$WITH_RVC" = 1 ] && MODEL_ARGS="--rvc"
runuser -u "$SVC_USER" -- "$APP_DIR/bridge/.venv/bin/python" "$APP_DIR/scripts/download_models.py" $MODEL_ARGS

say "Asterisk: конфиги"
for f in pjsip.conf ari.conf http.conf extensions.conf modules.conf; do
  [ -f "/etc/asterisk/$f" ] && [ ! -f "/etc/asterisk/$f.orig" ] && cp -a "/etc/asterisk/$f" "/etc/asterisk/$f.orig"
  install -o root -g asterisk -m 640 "$APP_DIR/config/$f" "/etc/asterisk/$f"
done
if [ -f "$APP_DIR/config/pjsip_notify_mwi.conf" ] && ! grep -q '^\[mwi_0\]' /etc/asterisk/pjsip_notify.conf 2>/dev/null; then
  { echo; cat "$APP_DIR/config/pjsip_notify_mwi.conf"; } >> /etc/asterisk/pjsip_notify.conf
fi
# мост (группа asterisk) должен управлять `asterisk -rx`
if ! grep -q '^astctlpermissions' /etc/asterisk/asterisk.conf; then
  if grep -q '^\[files\]' /etc/asterisk/asterisk.conf; then
    sed -i '/^\[files\]/a astctlpermissions = 0660' /etc/asterisk/asterisk.conf
  else
    printf '\n[files]\nastctlpermissions = 0660\n' >> /etc/asterisk/asterisk.conf
  fi
fi

say "Службы systemd"
for unit in opencode-voice-tts opencode-voice-bridge opencode-voice-tftp; do
  sed -e "s|@APP_DIR@|$APP_DIR|g" -e "s|@DATA_DIR@|$DATA_DIR|g" -e "s|@USER@|$SVC_USER|g" \
    "$APP_DIR/scripts/debian/$unit.service" > "/etc/systemd/system/$unit.service"
done
sed "s|/opt/opencode-voip|$APP_DIR|g" "$APP_DIR/scripts/debian/opencode-voice.logrotate" > /etc/logrotate.d/opencode-voice
systemctl daemon-reload
systemctl enable asterisk opencode-voice-tts opencode-voice-bridge opencode-voice-tftp >/dev/null
systemctl restart asterisk
sleep 3
systemctl restart opencode-voice-tts opencode-voice-tftp
sleep 5
systemctl restart opencode-voice-bridge

say "Брандмауэр"
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q 'Status: active'; then
  ufw allow 5060/udp; ufw allow 10000:20000/udp; ufw allow 69/udp; ufw allow 8092/tcp
else
  echo "ufw не активен, правила не добавлялись. Если используете nftables/iptables, откройте: 5060/udp, 10000-20000/udp (RTP), 69/udp (TFTP), 8092/tcp (XML для телефона)."
fi

say "Готово. Состояние служб:"
for s in asterisk opencode-voice-tts opencode-voice-tftp opencode-voice-bridge; do
  printf '%-26s %s\n' "$s" "$(systemctl is-active $s)"
done
cat <<EOF

Дальше:
  1. Панель управления слушает только 127.0.0.1:8090. С вашего ПК откройте туннель:
       ssh -L 8090:127.0.0.1:8090 <пользователь>@<IP_сервера>
     и зайдите на http://127.0.0.1:8090 (вкладка «Интеграции» — адрес и пароль opencode на ПК).
  2. В телефоне Cisco: Settings -> Network Configuration -> TFTP Server 1 = IP этого сервера, затем перезагрузка по питанию.
  3. Остановите Asterisk на старом ПК, чтобы две АТС не конфликтовали.
  Журнал моста: $APP_DIR/bridge.log
EOF
