const elCount = document.getElementById("count");
const elList = document.getElementById("domains");
const elStatus = document.getElementById("status");
const elServerState = document.getElementById("server-state");
const btnSend = document.getElementById("send");
const btnReset = document.getElementById("reset");
const btnOptions = document.getElementById("open-options");

let currentTabId = null;

async function activeTab() {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  return tab;
}

function renderDomains(hosts) {
  elCount.textContent = hosts.length;
  elList.innerHTML = "";
  if (!hosts.length) {
    const li = document.createElement("li");
    li.className = "muted";
    li.textContent = "Пока ничего не собрано. Перезагрузите страницу и откройте плагин снова.";
    elList.appendChild(li);
    return;
  }
  for (const h of hosts) {
    const li = document.createElement("li");
    li.textContent = h;
    elList.appendChild(li);
  }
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
  renderDomains(data ? data.hosts : []);
}

btnSend.addEventListener("click", async () => {
  if (currentTabId == null) return;
  btnSend.disabled = true;
  elStatus.textContent = "Отправка…";
  elStatus.className = "status";
  const res = await browser.runtime.sendMessage({ type: "SEND_DOMAINS", tabId: currentTabId });
  if (res && res.ok) {
    elStatus.textContent =
      "Отправлено доменов: " + (res.sent ?? "?") + (res.status ? " (HTTP " + res.status + ")" : "");
    elStatus.className = "status ok";
  } else {
    elStatus.textContent = "Ошибка: " + (res && res.error ? res.error : "неизвестно");
    elStatus.className = "status err";
  }
  btnSend.disabled = false;
});

btnReset.addEventListener("click", async () => {
  if (currentTabId == null) return;
  await browser.runtime.sendMessage({ type: "RESET_DOMAINS", tabId: currentTabId });
  elStatus.textContent = "";
  refresh();
});

btnOptions.addEventListener("click", () => browser.runtime.openOptionsPage());

refresh();
