const browser = globalThis.browser || globalThis.chrome;

const elServerState = document.getElementById("server-state");
const elSearch = document.getElementById("search");
const elSelectAll = document.getElementById("select-all");
const elDeleteBtn = document.getElementById("delete-selected");
const elStatus = document.getElementById("status");
const elRows = document.getElementById("rows");
const elEmpty = document.getElementById("empty");

const selected = new Set(); // выбранные домены (переживают фильтрацию)
const rowsByDomain = new Map(); // domain -> { tr, checkbox }

function formatDate(iso) {
  if (!iso) return "";
  return String(iso).slice(0, 10);
}

function updateToolbar() {
  elDeleteBtn.textContent = `Удалить выбранные (${selected.size})`;
  elDeleteBtn.disabled = selected.size === 0;

  const visible = Array.from(rowsByDomain.values()).filter((r) => !r.tr.classList.contains("hidden"));
  const visibleChecked = visible.filter((r) => selected.has(r.domain));
  if (visible.length === 0) {
    elSelectAll.checked = false;
    elSelectAll.indeterminate = false;
  } else if (visibleChecked.length === visible.length) {
    elSelectAll.checked = true;
    elSelectAll.indeterminate = false;
  } else if (visibleChecked.length === 0) {
    elSelectAll.checked = false;
    elSelectAll.indeterminate = false;
  } else {
    elSelectAll.checked = false;
    elSelectAll.indeterminate = true;
  }
}

function applyFilter() {
  const q = elSearch.value.trim().toLowerCase();
  let anyVisible = false;
  for (const { tr, domain } of rowsByDomain.values()) {
    const match = !q || domain.includes(q);
    tr.classList.toggle("hidden", !match);
    if (match) anyVisible = true;
  }
  elEmpty.hidden = anyVisible || rowsByDomain.size === 0;
  updateToolbar();
}

function buildRow(item) {
  const tr = document.createElement("tr");

  const tdCheck = document.createElement("td");
  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.checked = selected.has(item.domain);
  checkbox.addEventListener("change", () => {
    if (checkbox.checked) selected.add(item.domain);
    else selected.delete(item.domain);
    updateToolbar();
  });
  tdCheck.appendChild(checkbox);

  const tdDomain = document.createElement("td");
  tdDomain.className = "domain";
  tdDomain.textContent = item.domain;

  const tdFirstSeen = document.createElement("td");
  tdFirstSeen.textContent = formatDate(item.first_seen);

  const tdHits = document.createElement("td");
  tdHits.textContent = item.hits ?? "";

  tr.append(tdCheck, tdDomain, tdFirstSeen, tdHits);
  rowsByDomain.set(item.domain, { tr, checkbox, domain: item.domain });
  return tr;
}

function renderRows(items) {
  elRows.innerHTML = "";
  rowsByDomain.clear();
  for (const item of items.slice().sort((a, b) => a.domain.localeCompare(b.domain))) {
    elRows.appendChild(buildRow(item));
  }
  applyFilter();
}

async function load() {
  const { serverUrl } = await browser.storage.local.get("serverUrl");
  elServerState.textContent = serverUrl ? "Сервер: " + serverUrl : "⚠ URL сервера не задан — откройте настройки";

  const res = await browser.runtime.sendMessage({ type: "LIST_ALL_DOMAINS" });
  if (!res || !res.ok) {
    elStatus.textContent = "Ошибка загрузки: " + (res && res.error ? res.error : "неизвестно");
    elStatus.className = "status err";
    return;
  }
  renderRows(res.domains);
}

elSearch.addEventListener("input", applyFilter);

elSelectAll.addEventListener("change", () => {
  const checkAll = elSelectAll.checked;
  for (const { tr, checkbox, domain } of rowsByDomain.values()) {
    if (tr.classList.contains("hidden")) continue;
    checkbox.checked = checkAll;
    if (checkAll) selected.add(domain);
    else selected.delete(domain);
  }
  updateToolbar();
});

elDeleteBtn.addEventListener("click", async () => {
  if (selected.size === 0) return;
  const domains = Array.from(selected);
  const ok = confirm(
    `Удалить ${domains.length} домен(ов)? Это необратимо, и на роутере они перестанут маршрутизироваться после следующего reload.`
  );
  if (!ok) return;

  elDeleteBtn.disabled = true;
  elStatus.textContent = "Удаление…";
  elStatus.className = "status";

  const res = await browser.runtime.sendMessage({ type: "DELETE_DOMAINS", domains });
  if (!res || !res.ok) {
    elStatus.textContent = "Ошибка: " + (res && res.error ? res.error : "неизвестно");
    elStatus.className = "status err";
    updateToolbar();
    return;
  }

  for (const domain of domains) {
    const row = rowsByDomain.get(domain);
    if (row) row.tr.remove();
    rowsByDomain.delete(domain);
    selected.delete(domain);
  }
  elStatus.textContent = `Удалено: ${res.deleted}`;
  elStatus.className = "status ok";
  applyFilter();
});

load();
