// background.js — фоновый event-page.
// Перехватывает все сетевые запросы, запоминает hostname по каждой вкладке
// и по запросу из popup отправляет собранные домены на сервер.

// В Chromium (Vivaldi) нет глобального browser.* — используем chrome.* под тем же именем.
const browser = globalThis.browser || globalThis.chrome;

const tabDomains = {}; // tabId -> Set<hostname>
const tabPages = {};   // tabId -> { url }

// Схемы, которые не являются «доменами сайта» — пропускаем.
const INTERNAL_SCHEMES = new Set([
  "about:", "moz-extension:", "chrome:", "resource:", "data:", "blob:", "file:", "javascript:",
]);

// Сервер при ошибках обычно шлёт JSON с полем error, но не всегда (например,
// HTTP 501 на неподдерживаемый метод — это ответ самого http.server, не наш JSON).
function errorFromResponse(res, data) {
  if (data && data.error) return data.error;
  return `HTTP ${res.status}`;
}

function hostnameOf(url) {
  try {
    const u = new URL(url);
    if (INTERNAL_SCHEMES.has(u.protocol)) return null;
    return u.hostname || null;
  } catch (_) {
    return null;
  }
}

// Один слушатель на все запросы.
browser.webRequest.onBeforeRequest.addListener(
  (details) => {
    const { tabId, type, url } = details;
    if (type === "main_frame") {
      // Новая навигация в вкладке — начинаем список заново.
      tabDomains[tabId] = new Set();
      tabPages[tabId] = { url };
    }
    const host = hostnameOf(url);
    if (host && tabId >= 0) {
      if (!tabDomains[tabId]) tabDomains[tabId] = new Set();
      tabDomains[tabId].add(host);
    }
  },
  { urls: ["<all_urls>"] }
);

browser.tabs.onRemoved.addListener((tabId) => {
  delete tabDomains[tabId];
  delete tabPages[tabId];
});

async function getDomains(tabId) {
  const hosts = tabDomains[tabId] ? Array.from(tabDomains[tabId]).sort() : [];
  let pageUrl = (tabPages[tabId] && tabPages[tabId].url) || "";
  // Если вкладка была открыта до старта фоновой страницы — возьмём url из tabs API.
  if (!pageUrl) {
    try {
      const tab = await browser.tabs.get(tabId);
      pageUrl = tab.url || "";
    } catch (_) {}
  }
  return { hosts, pageUrl };
}

async function sendDomains(tabId, domainsOverride) {
  const { serverUrl } = await browser.storage.local.get("serverUrl");
  if (!serverUrl) {
    return { ok: false, error: "URL сервера не задан. Откройте страницу настроек плагина." };
  }
  const { hosts: collected, pageUrl } = await getDomains(tabId);
  // Если плагин передал отфильтрованный список (после ручного удаления) — шлём его.
  const hosts = Array.isArray(domainsOverride) ? domainsOverride : collected;
  const payload = {
    page: pageUrl,
    domains: hosts,
    count: hosts.length,
    timestamp: new Date().toISOString(),
  };
  try {
    const res = await fetch(serverUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      return { ok: false, status: res.status, error: errorFromResponse(res, data) };
    }
    return { ok: true, status: res.status, sent: hosts.length };
  } catch (err) {
    return { ok: false, error: String((err && err.message) ? err.message : err) };
  }
}

async function listAllDomains() {
  const { serverUrl } = await browser.storage.local.get("serverUrl");
  if (!serverUrl) {
    return { ok: false, error: "URL сервера не задан. Откройте страницу настроек плагина." };
  }
  const detailUrl = serverUrl + (serverUrl.includes("?") ? "&" : "?") + "detail=1";
  try {
    const res = await fetch(detailUrl);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      return { ok: false, status: res.status, error: errorFromResponse(res, data) };
    }
    return { ok: true, status: res.status, domains: data.domains || [] };
  } catch (err) {
    return { ok: false, error: String((err && err.message) ? err.message : err) };
  }
}

async function deleteDomains(domains) {
  const { serverUrl } = await browser.storage.local.get("serverUrl");
  if (!serverUrl) {
    return { ok: false, error: "URL сервера не задан. Откройте страницу настроек плагина." };
  }
  try {
    const res = await fetch(serverUrl, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ domains }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      return { ok: false, status: res.status, error: errorFromResponse(res, data) };
    }
    return { ok: true, status: res.status, deleted: data.deleted ?? 0 };
  } catch (err) {
    return { ok: false, error: String((err && err.message) ? err.message : err) };
  }
}

// Сообщения от popup/manage. Возвращаем Promise — Firefox пришлёт его как ответ.
browser.runtime.onMessage.addListener((msg) => {
  if (!msg || !msg.type) return;
  switch (msg.type) {
    case "GET_DOMAINS":
      return getDomains(msg.tabId);
    case "SEND_DOMAINS":
      return sendDomains(msg.tabId, msg.domains);
    case "RESET_DOMAINS":
      delete tabDomains[msg.tabId];
      delete tabPages[msg.tabId];
      return Promise.resolve({ ok: true });
    case "LIST_ALL_DOMAINS":
      return listAllDomains();
    case "DELETE_DOMAINS":
      return deleteDomains(msg.domains);
    default:
      return;
  }
});
