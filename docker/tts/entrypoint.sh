#!/bin/bash
set -euo pipefail

# Первая загрузка модели Silero (около 140 МБ) сохраняется в том /models.
if [ ! -f "$MODELS_DIR/v5_ru.pt" ]; then
  echo "Скачиваю модель Silero в $MODELS_DIR ..."
  python /app/scripts/download_models.py
fi

exec python /app/silero_server.py
