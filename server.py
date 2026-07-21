#!/usr/bin/env python3
"""
Domain Collector — приёмник для Firefox-расширения.

Что делает:
  * принимает домены от плагина   POST /domains   (или POST /)
  * хранит их в SQLite (уникальные, с датами и счётчиком)
  * отдаёт список по запросу      GET  /domains   (?detail=1 — с метаданными)
  * при появлении НОВЫХ доменов   по SSH запускает на удалённой машине
                                  /etc/init.d/podkop reload  (с debounce)

Конфигурация — переменные окружения (см. CONFIG). Зависимостей нет, только stdlib.
Запуск:  python3 server.py
"""

import json
import os
import shlex
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

# --- конфигурация из окружения ---
CONFIG = {
    "host":         os.environ.get("DC_HOST", "127.0.0.1"),
    "port":         int(os.environ.get("DC_PORT", "8080")),
    "db":           os.environ.get("DC_DB", "domains.db"),
    "ssh_target":   os.environ.get("DC_SSH_TARGET", ""),        # напр. root@10.0.0.5 или podkop-host
    "ssh_command":  os.environ.get("DC_SSH_COMMAND", "/etc/init.d/podkop reload"),
    "ssh_port":     os.environ.get("DC_SSH_PORT", ""),          # напр. 22
    "ssh_identity": os.environ.get("DC_SSH_IDENTITY", ""),      # напр. /home/user/.ssh/id_podkop
    "ssh_remote_list_path": os.environ.get("DC_SSH_REMOTE_LIST_PATH", ""),  # путь на роутере — если задан, список доменов заливается туда перед reload
    "ssh_timeout":  int(os.environ.get("DC_SSH_TIMEOUT", "15")),
    "cooldown":     float(os.environ.get("DC_RELOAD_COOLDOWN", "5")),  # сек между reload (debounce); 0 = без debounce
    "token":        os.environ.get("DC_TOKEN", ""),             # если задан — защищает POST
}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def log(msg):
    print(time.strftime("[%Y-%m-%d %H:%M:%S]"), msg, flush=True)


# ---------- SQLite ----------
_db_lock = threading.Lock()


def db_conn():
    conn = sqlite3.connect(CONFIG["db"])
    conn.row_factory = sqlite3.Row
    return conn


def db_init():
    with _db_lock, db_conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS domains (
                domain     TEXT PRIMARY KEY,
                first_seen TEXT NOT NULL,
                last_seen  TEXT NOT NULL,
                hits       INTEGER NOT NULL DEFAULT 1
            )
        """)
        c.commit()


def insert_domains(domains):
    """Сохраняет домены. Возвращает список НОВЫХ (которых ещё не было)."""
    now = now_iso()
    new = []
    if not domains:
        return new
    with _db_lock, db_conn() as c:
        for d in domains:
            d = (d or "").strip().lower()
            if not d:
                continue
            if c.execute("SELECT 1 FROM domains WHERE domain=?", (d,)).fetchone():
                c.execute("UPDATE domains SET last_seen=?, hits=hits+1 WHERE domain=?", (now, d))
            else:
                c.execute(
                    "INSERT INTO domains(domain, first_seen, last_seen, hits) VALUES(?,?,?,?)",
                    (d, now, now, 1),
                )
                new.append(d)
        c.commit()
    return new


def delete_domains(domains):
    """Удаляет домены. Возвращает список тех, что реально существовали и были удалены."""
    deleted = []
    if not domains:
        return deleted
    with _db_lock, db_conn() as c:
        for d in domains:
            d = (d or "").strip().lower()
            if not d:
                continue
            cur = c.execute("DELETE FROM domains WHERE domain=?", (d,))
            if cur.rowcount > 0:
                deleted.append(d)
        c.commit()
    return deleted


def all_domains(detail=False):
    with _db_lock, db_conn() as c:
        rows = c.execute(
            "SELECT domain, first_seen, last_seen, hits FROM domains ORDER BY domain"
        ).fetchall()
    return [dict(r) for r in rows] if detail else [r["domain"] for r in rows]


def count_domains():
    with _db_lock, db_conn() as c:
        return c.execute("SELECT COUNT(*) FROM domains").fetchone()[0]


# ---------- SSH reload с debounce ----------
def build_remote_command():
    """Команда, которая выполняется на роутере: обычный reload, либо —
    если задан DC_SSH_REMOTE_LIST_PATH — сначала заливка актуального
    списка доменов (из stdin) в файл, затем reload."""
    if CONFIG["ssh_remote_list_path"]:
        remote_path = CONFIG["ssh_remote_list_path"]
        remote_dir = os.path.dirname(remote_path) or "."
        return (
            f"mkdir -p {shlex.quote(remote_dir)} && "
            f"cat > {shlex.quote(remote_path)} && "
            f"{CONFIG['ssh_command']}"
        )
    return CONFIG["ssh_command"]


def build_ssh_args(remote_command):
    """Собирает argv для ssh. Команда фиксирована из конфига — домены в shell
    не подставляются, они уходят только через stdin (см. run_ssh_reload)."""
    args = ["ssh"]
    if CONFIG["ssh_port"]:
        args += ["-p", str(CONFIG["ssh_port"])]
    if CONFIG["ssh_identity"]:
        args += ["-i", CONFIG["ssh_identity"]]
    args += ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
             "-o", "StrictHostKeyChecking=accept-new",
             CONFIG["ssh_target"], remote_command]
    return args


def run_ssh_reload():
    if not CONFIG["ssh_target"]:
        log("SSH reload пропущен: DC_SSH_TARGET не задан")
        return
    remote_command = build_remote_command()
    args = build_ssh_args(remote_command)
    ssh_input = "".join(d + "\n" for d in all_domains()) if CONFIG["ssh_remote_list_path"] else None
    log("SSH reload: " + " ".join(args))
    try:
        r = subprocess.run(args, input=ssh_input, timeout=CONFIG["ssh_timeout"], capture_output=True, text=True)
        if r.returncode == 0:
            log("SSH reload OK")
            if r.stdout.strip():
                log("stdout: " + r.stdout.strip())
        else:
            log(f"SSH reload FAIL (rc={r.returncode}): {r.stderr.strip()}")
    except subprocess.TimeoutExpired:
        log("SSH reload TIMEOUT")
    except FileNotFoundError:
        log("SSH reload FAIL: ssh не найден в PATH")
    except Exception as e:
        log("SSH reload FAIL: " + str(e))


class ReloadDebouncer:
    """Не чаще раза в `cooldown` секунд; запросы в окне схлопываются в один reload,
    но последний запрос в серии всегда дожидается своего reload."""
    def __init__(self, cooldown):
        self.cooldown = cooldown
        self.cv = threading.Condition()
        self.pending = False
        self.last = 0.0
        threading.Thread(target=self._loop, daemon=True).start()

    def request(self):
        with self.cv:
            self.pending = True
            self.cv.notify()

    def _loop(self):
        while True:
            with self.cv:
                while not self.pending:
                    self.cv.wait()
                while True:
                    wait_for = self.last + self.cooldown - time.monotonic()
                    if wait_for <= 0:
                        break
                    self.cv.wait(wait_for)
                self.pending = False
                self.last = time.monotonic()
            run_ssh_reload()


debouncer = ReloadDebouncer(CONFIG["cooldown"])


# ---------- HTTP ----------
class Handler(BaseHTTPRequestHandler):
    server_version = "DomainCollector/1.0"

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_text(self, code, text, extra=None):
        body = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _check_token(self):
        token = CONFIG["token"]
        if not token:
            return True
        if self.headers.get("Authorization", "") == f"Bearer {token}":
            return True
        if parse_qs(urlparse(self.path).query).get("token", [None])[0] == token:
            return True
        return False

    def do_OPTIONS(self):
        self._send(204, {})

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/health"):
            self._send(200, {"ok": True, "domains": count_domains()})
            return
        if u.path == "/domains":
            q = parse_qs(u.query)
            if q.get("detail", ["0"])[0] in ("1", "true", "yes"):
                data = all_domains(detail=True)
                self._send(200, {"count": len(data), "domains": data})
                return
            # по умолчанию — простой текст, по одному домену на строку (\n)
            domains = all_domains()
            text = "".join(d + "\n" for d in domains)
            self._send_text(200, text, extra={"X-Count": str(len(domains))})
            return
        self._send(404, {"error": "not found"})

    def do_POST(self):
        u = urlparse(self.path)
        if u.path not in ("/", "/domains"):
            self._send(404, {"error": "not found"})
            return
        if not self._check_token():
            self._send(401, {"error": "unauthorized"})
            return

        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length > 0 else b""
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            self._send(400, {"error": "invalid json"})
            return

        # Принимаем {domains:[...]} (формат плагина) или голый массив [...].
        if isinstance(data, list):
            domains, page = data, ""
        elif isinstance(data, dict):
            domains, page = data.get("domains") or [], data.get("page", "")
        else:
            self._send(400, {"error": "bad payload"})
            return
        if not isinstance(domains, list):
            self._send(400, {"error": "domains must be a list"})
            return

        new = insert_domains(domains)
        log(f"POST {u.path} page={page!r}: получено={len(domains)} новых={len(new)}")
        if new:
            debouncer.request()

        self._send(200, {
            "ok": True,
            "new": len(new),
            "new_domains": new,
            "reload_queued": bool(new),
        })

    def do_DELETE(self):
        u = urlparse(self.path)
        if u.path not in ("/", "/domains"):
            self._send(404, {"error": "not found"})
            return
        if not self._check_token():
            self._send(401, {"error": "unauthorized"})
            return

        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length > 0 else b""
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            self._send(400, {"error": "invalid json"})
            return

        if isinstance(data, list):
            domains = data
        elif isinstance(data, dict):
            domains = data.get("domains") or []
        else:
            self._send(400, {"error": "bad payload"})
            return
        if not isinstance(domains, list):
            self._send(400, {"error": "domains must be a list"})
            return

        deleted = delete_domains(domains)
        log(f"DELETE {u.path}: запрошено={len(domains)} удалено={len(deleted)}")
        if deleted:
            debouncer.request()

        self._send(200, {
            "ok": True,
            "deleted": len(deleted),
            "deleted_domains": deleted,
            "reload_queued": bool(deleted),
        })

    def log_message(self, fmt, *args):  # тихий дефолтный лог; свои сообщения — через log()
        pass


def main():
    db_init()
    log("DB: " + CONFIG["db"] + "  (sqlite3)")
    if CONFIG["ssh_target"]:
        log(f"SSH reload -> '{CONFIG['ssh_target']}': {CONFIG['ssh_command']}  (cooldown={CONFIG['cooldown']}s)")
    else:
        log("ВНИМАНИЕ: DC_SSH_TARGET не задан — SSH reload отключён (только хранение).")
    if CONFIG["token"]:
        log("POST защищён токеном (Authorization: Bearer <DC_TOKEN>).")

    httpd = ThreadingHTTPServer((CONFIG["host"], CONFIG["port"]), Handler)
    log(f"Слушаю http://{CONFIG['host']}:{CONFIG['port']}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log("Остановка.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
