const browser = globalThis.browser || globalThis.chrome;

const elCount = document.getElementById("count");
const elList = document.getElementById("domains");
const elStatus = document.getElementById("status");
const elServerState = document.getElementById("server-state");
const btnSend = document.getElementById("send");
const btnReset = document.getElementById("reset");
const btnOptions = document.getElementById("open-options");
const btnManage = document.getElementById("open-manage");

let currentTabId = null;
// Рабочий набор доменов для отправки. Изначально равен всем собранным;
// кнопкой × домены можно убрать — они не попадут в отправку.
let kept = new Set();
let sending = false;

async function activeTab() {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  return tab;
}

function updateSendState() {
  btnSend.disabled = sending || kept.size === 0;
}

function renderDomains() {
  elCount.textContent = kept.size;
  elList.innerHTML = "";

  if (kept.size === 0) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "Список пуст. Перезагрузите страницу или закройте/откройте окно, чтобы вернуть убранные домены.";
    elList.appendChild(li);
    updateSendState();
    return;
  }

  for (const host of Array.from(kept).sort()) {
    const li = document.createElement("li");

    const name = document.createElement("span");
    name.className = "host";
    name.textContent = host;
    name.title = host;

    const remove = document.createElement("button");
    remove.className = "remove";
    remove.textContent = "×";
    remove.title = "Не отправлять этот домен";
    remove.addEventListener("click", () => {
      kept.delete(host);
      renderDomains();
    });

    li.appendChild(name);
    li.appendChild(remove);
    elList.appendChild(li);
  }

  updateSendState();
}

async function refresh() {
  const tab = await activeTab();
  currentTabId = tab ? tab.id : null;

  const { serverUrl } = await browser.storage.local.get("serverUrl");
  if (serverUrl) {
    elServerState.textContent = "Сервер: " + serverUrl;
    elServerState.classList.remove("warn");
  } else {
    elServerState.textContent = "⚠ URL сервера не задан — откройте настройки";
    elServerState.classList.add("warn");
  }

  if (currentTabId == null) return;
  const data = await browser.runtime.sendMessage({ type: "GET_DOMAINS", tabId: currentTabId });
  kept = new Set(data ? data.hosts : []);
  renderDomains();
}

btnSend.addEventListener("click", async () => {
  if (currentTabId == null || kept.size === 0) return;
  sending = true;
  updateSendState();
  elStatus.textContent = "Отправка…";
  elStatus.className = "status";
  const res = await browser.runtime.sendMessage({
    type: "SEND_DOMAINS",
    tabId: currentTabId,
    domains: Array.from(kept),
  });
  if (res && res.ok) {
    elStatus.textContent =
      "Отправлено доменов: " + (res.sent ?? "?") + (res.status ? " (HTTP " + res.status + ")" : "");
    elStatus.className = "status ok";
  } else {
    elStatus.textContent = "Ошибка: " + (res && res.error ? res.error : "неизвестно");
    elStatus.className = "status err";
  }
  sending = false;
  updateSendState();
});

btnReset.addEventListener("click", async () => {
  if (currentTabId == null) return;
  await browser.runtime.sendMessage({ type: "RESET_DOMAINS", tabId: currentTabId });
  elStatus.textContent = "";
  refresh();
});

btnOptions.addEventListener("click", () => browser.runtime.openOptionsPage());
btnManage.addEventListener("click", () => browser.tabs.create({ url: browser.runtime.getURL("manage.html") }));

refresh();
