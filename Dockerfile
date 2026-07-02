FROM python:3.12-slim

# SSH-клиент нужен, чтобы сервер мог ходить на podkop-хост и делать reload.
RUN apt-get update \
 && apt-get install -y --no-install-recommends openssh-client \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY server.py /app/server.py
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

# Дефолты для контейнера: слушаем на всех интерфейсах, БД — на персистентном томе,
# ключ ждём по фиксированному пути (entrypoint выставит правильные права).
ENV PYTHONUNBUFFERED=1 \
    HOME=/root \
    DC_HOST=0.0.0.0 \
    DC_PORT=8080 \
    DC_DB=/data/domains.db \
    DC_SSH_IDENTITY=/root/.ssh/id_podkop

RUN mkdir -p /data /keys /root/.ssh && chmod 700 /root/.ssh

VOLUME ["/data"]
EXPOSE 8080

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["python3", "/app/server.py"]
