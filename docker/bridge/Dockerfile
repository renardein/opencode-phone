# та же база, что у образа asterisk: клиент `asterisk -rx` должен совпадать по версии с сервером
FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1
# asterisk нужен только ради клиента `asterisk -rx` (мост управляет Asterisk через общий сокет), ffmpeg - для озвучки.
RUN apt-get update \
 && apt-get install -y --no-install-recommends asterisk ffmpeg libsndfile1 ca-certificates python3 python3-venv \
 && rm -rf /var/lib/apt/lists/*

# Python 3.12 через uv (у проекта проверена именно 3.12)
ENV UV_PYTHON_INSTALL_DIR=/opt/uv-python
RUN python3 -m venv /opt/uv-tool \
 && /opt/uv-tool/bin/pip install --no-cache-dir uv \
 && /opt/uv-tool/bin/uv python install 3.12 \
 && /opt/uv-tool/bin/uv venv --python 3.12 /opt/venv

COPY requirements-bridge.txt /tmp/requirements-bridge.txt
RUN /opt/uv-tool/bin/uv pip install --python /opt/venv/bin/python -r /tmp/requirements-bridge.txt

WORKDIR /app/bridge
COPY bridge/ /app/bridge/
COPY scripts/ /app/scripts/

ENV DATA_DIR=/data MODELS_DIR=/models AUDIO_DIR=/audio BRIDGE_LOG=/data/bridge.log LOG_TEE=1

CMD ["/opt/venv/bin/python", "bridge.py"]
