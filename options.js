const browser = globalThis.browser || globalThis.chrome;

const elUrl = document.getElementById("server-url");
const elMsg = document.getElementById("msg");
const elSave = document.getElementById("save");

(async function load() {
  const { serverUrl } = await browser.storage.local.get("serverUrl");
  if (serverUrl) elUrl.value = serverUrl;
})();

elSave.addEventListener("click", async () => {
  const url = elUrl.value.trim();
  if (url && !/^https?:\/\//i.test(url)) {
    elMsg.textContent = "URL должен начинаться с http:// или https://";
    elMsg.className = "status err";
    return;
  }
  await browser.storage.local.set({ serverUrl: url });
  elMsg.textContent = url ? "Сохранено." : "Сохранено (URL очищен).";
  elMsg.className = "status ok";
});
