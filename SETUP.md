# Полная установка с нуля (Linux + Vivaldi + роутер на podkop)

Пошаговый гайд, как поднять весь пайплайн на чистой Linux-машине: сервер
автоматически стартует при загрузке, расширение в Vivaldi собирает домены
сайтов и шлёт их на сервер, а сервер сам заливает актуальный список на
роутер и дёргает `podkop reload`.

Справочная документация по каждому компоненту (переменные окружения,
HTTP API, альтернативные способы запуска) — в [`README.md`](README.md).
Этот файл — линейный чек-лист «от нуля до работающего».

## Что понадобится

- Linux с systemd (примеры ниже — для Arch/CachyOS, но подходит любой
  systemd-дистрибутив).
- [Docker](https://docs.docker.com/engine/install/) + Docker Compose plugin.
- Браузер Vivaldi (или любой другой Chromium-браузер).
- Роутер с установленным [podkop](https://github.com/itdoginfo/podkop)
  (OpenWrt-пакет для маршрутизации по спискам доменов через VPN) и SSH-доступ
  к нему по ключу.

## 1. Клонировать репозиторий

```bash
git clone git@github.com:lk2322/domain-saver.git
cd domain-saver
```

## 2. Настроить SSH-ключ до роутера

Если у вас ещё нет ключа для роутера — сгенерируйте и скопируйте его:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/openwrt -N ""
ssh-copy-id -i ~/.ssh/openwrt.pub root@192.168.1.1   # IP вашего роутера
```

Проверьте, что заходит без пароля и без ssh-agent:

```bash
ssh -i ~/.ssh/openwrt -o BatchMode=yes root@192.168.1.1 echo ok
```

Если видите `ok` — ключ без пароля, всё готово. Если ssh просит passphrase —
без запущенного `ssh-agent` автоматический reload с сервера работать не
будет (сервер вызывает `ssh -i <ключ>` напрямую, без agent).

## 3. Положить ключ рядом с `docker-compose.yml`

```bash
cp ~/.ssh/openwrt ./id_podkop
chmod 600 ./id_podkop
```

`id_podkop` в `.gitignore` — никогда не попадёт в git.

## 4. Проверить/поправить `docker-compose.yml`

Откройте `docker-compose.yml` и убедитесь, что `DC_SSH_TARGET` указывает на
ваш роутер (по умолчанию в репозитории — `root@192.168.1.1`, поменяйте под
свой):

```yaml
environment:
  DC_SSH_TARGET: root@192.168.1.1
  DC_SSH_REMOTE_LIST_PATH: /etc/podkop/domain-collector.list
```

## 5. Собрать и поднять контейнер

```bash
docker compose up -d --build
curl -s http://127.0.0.1:8080/health   # {"ok": true, "domains": 0}
```

## 6. Автозапуск при загрузке ПК (systemd)

```bash
sudo cp systemd/domain-collector.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now domain-collector.service
systemctl status domain-collector.service   # active (exited) — это нормально
```

Юнит просто вызывает `docker compose up -d` в этой папке при старте
системы; сам контейнер живёт под `dockerd` дальше independent (перезапуск
контейнера при падении обеспечивает `restart: unless-stopped` в
`docker-compose.yml`, а не этот юнит).

## 7. Один раз настроить `podkop` на роутере

```bash
ssh root@192.168.1.1
uci add_list podkop.main.local_domain_lists='/etc/podkop/domain-collector.list'
uci commit podkop
/etc/init.d/podkop reload
exit
```

Это не трогает ваши существующие `user_domains`/`community_lists` — работает
вместе с ними. (Почему именно так, а не через `remote_domain_lists`/URL —
см. раздел «Роутер (podkop)» в `README.md`.)

## 8. Установить расширение в Vivaldi

1. `vivaldi://extensions` → включить **Режим разработчика**.
2. **«Загрузить распакованное расширение»** → выбрать папку `vivaldi/` из
   репозитория.
3. Открыть настройки расширения (иконка шестерёнки в попапе) → **URL
   сервера**: `http://127.0.0.1:8080/domains` → **Сохранить**.

Расширение остаётся установленным между перезапусками браузера (в отличие
от Firefox — там это временное дополнение, см. `README.md`, если нужен
именно Firefox).

## 9. Проверить всё целиком

1. Откройте любой сайт, перезагрузите вкладку.
2. Кликните на иконку расширения — должен появиться список доменов.
3. Нажмите **«Отправить»** — статус должен показать успех.
4. Через 10–30 секунд (debounce + `podkop reload` на роутере) новые домены
   должны появиться в списке `local_domain_lists`:

   ```bash
   ssh root@192.168.1.1 cat /etc/podkop/domain-collector.list
   ```

5. Проверить, что домен реально маршрутизируется — DNS-резолв на роутере
   должен вернуть fake-IP из диапазона sing-box (обычно `198.18.x.x`):

   ```bash
   ssh root@192.168.1.1 nslookup <домен>
   ```

## Дальше

- Полный список переменных окружения сервера, HTTP API, запуск без Docker —
  в `README.md`.
- Юнит-тесты серверной части (без сети, без Docker): `python3 -m unittest
  discover -s tests -v`.
- Если сайт всё равно не грузится после того, как домен появился в
  `local_domain_lists` и резолвится в fake-IP — маршрутизация отработала
  корректно, и проблема, скорее всего, не в этом пайплайне (например, сайт
  сам отдаёт `429`/анти-бот блокировку независимо от VPN — проверьте `curl`
  напрямую с роутера).
