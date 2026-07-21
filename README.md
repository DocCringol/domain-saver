# Domain Collector (Firefox)

Расширение собирает **все домены, которые использует сайт** — по сетевым запросам
(скрипты, стили, картинки, API, аналитика, реклама, iframes, вебсокеты и т.д.) —
и по кнопке отправляет их POST-запросом на ваш HTTP-сервер.

> Разворачиваете всё с нуля (сервер + автозапуск + Vivaldi + роутер на
> podkop)? Смотрите пошаговый чек-лист в [`SETUP.md`](SETUP.md). Этот README —
> справочная документация по каждому компоненту.

## Файлы

| Файл | Назначение |
|------|------------|
| `manifest.json` | Манифест расширения (MV3) |
| `background.js` | Фоновая страница: перехват `webRequest`, хранение и отправка доменов |
| `popup.html` / `popup.js` / `popup.css` | Окно плагина: список доменов + кнопка «Отправить» |
| `options.html` / `options.js` / `options.css` | Страница настроек: URL сервера |
| `manage.html` / `manage.js` / `manage.css` | Страница управления уже отправленными доменами: поиск, массовое удаление |
| `vivaldi/manifest.json` | Манифест расширения под Chromium/Vivaldi (MV3, `service_worker`) — остальные файлы в `vivaldi/` являются symlink'ами на файлы выше |
| `server.py` | Приёмник: хранит домены в SQLite, отдаёт список, дёргает SSH `podkop reload` на новые |
| `tests/test_server.py` | Юнит-тесты для SSH-команд `server.py` (stdlib `unittest`, без сети) |

## Установка (временная, для разработки)

1. Откройте Firefox и перейдите на `about:debugging#/runtime/this-firefox`
2. Нажмите **«Load Temporary Add-on…»** (Загрузить временное дополнение)
3. Выберите файл `manifest.json` в этой папке

> Временное дополнение живёт до перезапуска Firefox.
> Для постоянной установки нужно подписать расширение на [addons.mozilla.org](https://addons.mozilla.org/developers/)
> либо использовать Firefox Developer Edition / ESR с `xpinstall.signatures.required = false` в `about:config`.

## Установка в Vivaldi (и других Chromium-браузерах)

1. Откройте `vivaldi://extensions` (в других Chromium-браузерах — `chrome://extensions`).
2. Включите **Режим разработчика** (переключатель в правом верхнем углу).
3. Нажмите **«Загрузить распакованное расширение»** и выберите папку `vivaldi/` из этого репозитория.

> В отличие от Firefox, загруженное так расширение не исчезает при перезапуске
> браузера — не нужно повторять установку каждый раз.
>
> `vivaldi/` — это манифест под Chromium (MV3 `service_worker` вместо
> Firefox-совместимого `scripts`) плюс symlink'и на те же `background.js`,
> `popup.*`, `options.*`, что использует Firefox-версия — код не дублируется.

## Настройка

1. Откройте настройки плагина: иконка шестерёнки ⚙ в окне плагина
   **или** `about:addons` → Domain Collector → **Preferences** (Настройки).
2. В поле **URL сервера** впишите адрес приёмника, например `http://localhost:8080/domains`.
3. Нажмите **Сохранить**.

## Использование

1. Откройте нужный сайт. **После установки плагина перезагрузите страницу** —
   чтобы фоновая страница успела записать запросы с самого начала загрузки.
2. Нажмите на иконку плагина — увидите количество собранных доменов и их список.
3. При необходимости уберите лишние домены кнопкой **×** — в отправку попадут только оставшиеся.
4. Нажмите **«Отправить»** — домены уйдут POST-запросом на настроенный сервер.

## Управление отправленными доменами

Кнопка **☰** в попапе (рядом с настройками) открывает страницу
`manage.html` со всеми когда-либо отправленными доменами: поиск по подстроке,
чекбоксы для массового выбора, кнопка «Удалить выбранные» (с одним
подтверждением на всю пачку). Удаление необратимо и сразу же запускает
debounced `reload` на роутере — как и при появлении новых доменов, только
в обратную сторону: домен убирается из `local_domain_lists`, и роутер
перестаёт его маршрутизировать после следующего reload.

## Формат данных (JSON)

```json
{
  "page": "https://example.com/path",
  "domains": ["cdn.example.com", "api.foo.com"],
  "count": 2,
  "timestamp": "2026-07-02T10:00:00.000Z"
}
```

В `domains` попадают **hostname** (без схемы и пути), по одному на каждый
уникальный домен из сетевых запросов вкладки. Список сбрасывается при переходе
на новую страницу в этой же вкладке.

## Сервер (`server.py`)

Только стандартная библиотека Python, без `pip install`. Хранит домены в SQLite,
отдаёт список по запросу и при появлении **новых** доменов по SSH запускает
`/etc/init.d/podkop reload` на удалённой машине (с debounce — по умолчанию не чаще
раза в 5 сек, чтобы не долбить службу при серии запросов от плагина).

### Конфигурация (переменные окружения)

| Переменная | По умолчанию | Назначение |
|------------|--------------|------------|
| `DC_HOST` | `127.0.0.1` | Адрес привязки |
| `DC_PORT` | `8080` | Порт |
| `DC_DB` | `domains.db` | Путь к файлу SQLite |
| `DC_SSH_TARGET` | *(пусто)* | `user@host` для SSH. Если пусто — SSH отключён, только хранение |
| `DC_SSH_COMMAND` | `/etc/init.d/podkop reload` | Команда на удалённой машине |
| `DC_SSH_PORT` | *(пусто)* | Порт SSH (`-p`), если нестандартный |
| `DC_SSH_IDENTITY` | *(пусто)* | Приватный ключ (`-i`) |
| `DC_SSH_REMOTE_LIST_PATH` | *(пусто)* | Если задан — перед reload список доменов заливается по SSH в этот файл на роутере (см. `local_domain_lists` в разделе про роутер) |
| `DC_SSH_TIMEOUT` | `15` | Таймаут SSH-вызова, сек |
| `DC_RELOAD_COOLDOWN` | `5` | Min интервал между reload, сек (`0` = без debounce) |
| `DC_TOKEN` | *(пусто)* | Если задан — POST требует `Authorization: Bearer <токен>` |

### Запуск

```bash
# минимально (только хранение + списки, без SSH)
python3 server.py

# с SSH-reload на podkop-хосте
DC_SSH_TARGET=root@10.0.0.5 \
DC_SSH_IDENTITY=~/.ssh/id_podkop \
python3 server.py
```

SSH ходит только по ключу (`BatchMode=yes`, без запросов пароля). Команда фиксирована
в конфиге — домены в shell не подставляются, инъекции нет. Настроить доступ без
пароля заранее: `ssh-copy-id -i ~/.ssh/id_podkop root@10.0.0.5`.

### HTTP-эндпоинты

| Метод | Путь | Что делает |
|-------|------|------------|
| `POST` | `/domains` (или `/`) | Принять домены от плагина. Вернёт `new` (кол-во новых) и `reload_queued` |
| `DELETE` | `/domains` (или `/`) | Удалить домены: тело `{"domains": [...]}`. Вернёт `deleted` (кол-во реально удалённых — несуществующие тихо игнорируются) и `reload_queued` |
| `GET`  | `/domains` | Все домены, по одному на строку (`text/plain`); кол-во — в заголовке `X-Count` |
| `GET`  | `/domains?detail=1` | JSON с метаданными: `first_seen`, `last_seen`, `hits` по каждому домену |
| `GET`  | `/` (или `/health`) | Здоровье и общее число доменов |

`DELETE`, как и `POST`, тоже запускает debounced `reload` (со списком без
удалённых доменов), если реально что-то удалено — это единственный способ
убрать домен из маршрутизации на роутере после того, как он туда уже
попал (см. «Управление отправленными доменами» ниже).

Пример ответа `GET /domains` (по умолчанию — простой текст, домены через `\n`):

```
api.foo.com
cdn.example.com
newdomain.net
www.google-analytics.com
```

Пример ответа `GET /domains?detail=1` (JSON с метаданными):

```json
{
  "count": 2,
  "domains": [
    { "domain": "cdn.example.com", "first_seen": "2026-07-02T11:50:54+00:00", "last_seen": "2026-07-02T11:50:54+00:00", "hits": 3 }
  ]
}
```

### Автозапуск при загрузке ПК (systemd + Docker Compose)

Юнит уже есть в репозитории (`systemd/domain-collector.service`) — он просто
запускает `docker compose up -d` в этой папке при старте системы:

```bash
sudo cp systemd/domain-collector.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now domain-collector.service
```

Проверить:

```bash
systemctl status domain-collector.service
docker compose logs -f
```

Остановить и отключить автозапуск:

```bash
sudo systemctl disable --now domain-collector.service
```

### Альтернатива: голый `python3`-процесс без Docker

Если не хочется поднимать Docker, можно запускать `server.py` напрямую тем
же systemd, без контейнера:

```ini
# /etc/systemd/system/domain-collector.service
[Unit]
Description=Domain Collector receiver
After=network.target

[Service]
Environment=DC_PORT=8080
Environment=DC_SSH_TARGET=root@192.168.1.1
Environment=DC_SSH_IDENTITY=/home/dc/.ssh/id_podkop
Environment=DC_SSH_REMOTE_LIST_PATH=/etc/podkop/domain-collector.list
ExecStart=/usr/bin/python3 /opt/domain-collector/server.py
WorkingDirectory=/opt/domain-collector
Restart=on-failure
User=dc

[Install]
WantedBy=multi-user.target
```

## Docker

Образ на `python:3.12-slim` + `openssh-client`. БД — на именованном томе
(данные переживают удаление контейнера), приватный SSH-ключ монтируется read-only,
а entrypoint выставляет ему правильные права (`600`, владелец `root`), иначе ssh
отказывается им пользоваться.

### Через docker compose (рекомендуется)

Положите приватный ключ рядом с `docker-compose.yml`:

```bash
cp ~/.ssh/id_podkop ./id_podkop        # и больше никогда не коммитьте его
```

Поправьте в `docker-compose.yml` `DC_SSH_TARGET` под свой podkop-хост, затем:

```bash
docker compose up -d --build
docker compose logs -f
```

Переменные окружения — те же, что в таблице выше. Слушает `0.0.0.0:8080`, проброшен на `8080` хоста.

### Через `docker run`

```bash
docker build -t domain-collector .

docker run -d --name domain-collector --restart unless-stopped \
  -p 8080:8080 \
  -v dc-data:/data \
  -v "$HOME/.ssh/id_podkop:/keys/id_podkop:ro" \
  -e DC_SSH_TARGET=root@192.168.1.1 \
  domain-collector
```

### Без SSH (только приём + хранение)

Просто не задавайте `DC_SSH_TARGET` и не монтируйте ключ — контейнер будет работать
только как приёмник и хранилище, reload пропускается.

## Роутер (podkop)

Сервер сам заливает актуальный список доменов на роутер по SSH перед
`reload` (см. `DC_SSH_REMOTE_LIST_PATH`), но чтобы podkop реально
подхватывал этот файл, один раз нужно прописать его в UCI:

```bash
ssh root@192.168.1.1
uci add_list podkop.main.local_domain_lists='/etc/podkop/domain-collector.list'
uci commit podkop
/etc/init.d/podkop reload
```

Это не трогает существующие `user_domains` (вручную добавленные домены) и
`community_lists` — работает вместе с ними.

Почему не через `remote_domain_lists` (URL) — podkop гонит все скачивания
списков через локальный proxy sing-box (`download_lists_via_proxy`), а тот
туннелирует всё через VPN, который не может достучаться обратно до этого ПК
в локальной сети. `local_domain_lists` читает локальный файл на роутере
напрямую, без сети — поэтому список заливается по SSH (push), а не
скачивается роутером (pull).

## Как это работает под капотом

- `background.js` слушает `webRequest.onBeforeRequest` для всех URL (`<all_urls>`),
  извлекает `hostname` и складывает в множество по `tabId`.
- При главной навигации (`main_frame`) множество сбрасывается — поэтому каждый
  «просмотр страницы» считается отдельно.
- Popup запрашивает snapshot текущей вкладки и по кнопке просит фон отправить
  данные через `fetch()` (host-разрешение `<all_urls>` покрывает ваш сервер,
  включая `http://localhost`).
