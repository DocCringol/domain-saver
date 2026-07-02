#!/bin/sh
set -e

# /root/.ssh уже создан в образе (700).
# Если примонтирован приватный ключ — кладём его копию с правильными правами и
# владельцем. Иначе ssh отказывается им пользоваться ("bad ownership or modes"):
# смонтированный с хоста файл обычно принадлежит другому UID.
if [ -f /keys/id_podkop ]; then
  cp /keys/id_podkop /root/.ssh/id_podkop
  chmod 600 /root/.ssh/id_podkop
fi

# known_hosts должен быть доступен для записи: при StrictHostKeyChecking=accept-new
# ssh добавляет туда ключ удалённого хоста при первом подключении.
touch /root/.ssh/known_hosts 2>/dev/null || true
chmod 600 /root/.ssh/known_hosts 2>/dev/null || true

exec "$@"
