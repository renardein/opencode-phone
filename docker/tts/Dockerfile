FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends libsndfile1 \
 && rm -rf /var/lib/apt/lists/*

# PyTorch для процессора (образ без видеокарты; RVC в этом образе не поддерживается)
RUN pip install --no-cache-dir torch torchaudio --index-url https://download.pytorch.org/whl/cpu

COPY requirements-tts.txt /tmp/requirements-tts.txt
RUN grep -v '^git+' /tmp/requirements-tts.txt > /tmp/req.txt && pip install --no-cache-dir -r /tmp/req.txt

WORKDIR /app
COPY bridge/silero_server.py /app/silero_server.py
COPY scripts/download_models.py /app/scripts/download_models.py
COPY docker/tts/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENV DATA_DIR=/data MODELS_DIR=/models USE_RVC=0

ENTRYPOINT ["/entrypoint.sh"]
