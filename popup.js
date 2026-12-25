const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const DEFAULT_BASE = "http://127.0.0.1:8765";
let selectedCat = "all";

function normalizeBase(v) {
  return String(v || DEFAULT_BASE).trim().replace(/\/+$/, "");
}

function setStatus(state, text) {
  const st = $("#st");
  const txt = $("#stText");
  if (st) st.className = "st" + (state ? " " + state : "");
  if (txt) txt.textContent = text;
}

async function check(base) {
  setStatus("", "检查本地服务中…");
  try {
    const r = await fetch(base + "/health", { cache: "no-store" });
    const j = await r.json();
    if (j && j.ok) {
      const count = j.source_count || (j.sources || []).length;
      setStatus("on", `服务在线 · ${count} 个源就绪`);
    } else {
      setStatus("off", "服务状态异常");
    }
  } catch {
    setStatus("off", "服务未启动（先运行 python server.py 或 Prism.vbs）");
  }
}

$$("#cats .c").forEach((b) => {
  b.addEventListener("click", () => {
    selectedCat = b.dataset.cat || "all";
    $$("#cats .c").forEach((x) => x.classList.toggle("on", x === b));
  });
});

(async () => {
  const { base } = await chrome.storage.sync.get({ base: DEFAULT_BASE });
  const b = normalizeBase(base);
  $("#base").value = b;
  $("#q").focus();
  check(b);
})();

$("#base").addEventListener("change", async () => {
  const b = normalizeBase($("#base").value);
  $("#base").value = b;
  await chrome.storage.sync.set({ base: b });
  check(b);
});

$("#openHome").addEventListener("click", async () => {
  const base = normalizeBase($("#base").value);
  await chrome.storage.sync.set({ base });
  chrome.tabs.create({ url: base + "/" });
  window.close();
});

$("#f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("#q").value.trim();
  const base = normalizeBase($("#base").value);
  await chrome.storage.sync.set({ base });
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (selectedCat && selectedCat !== "all") params.set("cat", selectedCat);
  const qs = params.toString();
  chrome.tabs.create({ url: qs ? `${base}/?${qs}` : base + "/" });
  window.close();
});
