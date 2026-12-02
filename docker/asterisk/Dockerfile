# Ubuntu 22.04, а не Debian: в Debian 12 и 13 пакета asterisk нет. Версия 18.10 та же, что проверена в WSL.
FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends asterisk ca-certificates \
 && (apt-get install -y --no-install-recommends asterisk-modules || true) \
 && rm -rf /var/lib/apt/lists/*

COPY docker/asterisk/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
