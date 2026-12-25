const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const DEFAULT_BASE = "http://127.0.0.1:8765";
let selectedCat = "all";

function normalizeBase(v) {
  return String(v || DEFAULT_BASE).trim().replace(/\/+$/, "");
}

async function check(base) {
  const st = $("#st");
  st.className = "st";
  st.textContent = "检查服务中…";
  try {
    const r = await fetch(base + "/health", { cache: "no-store" });
    const j = await r.json();
    if (j && j.ok) {
      st.textContent = `● 服务在线 · ${j.source_count || (j.sources || []).length} 个源就绪`;
      st.className = "st on";
    } else {
      st.textContent = "○ 服务异常";
      st.className = "st off";
    }
  } catch (e) {
    st.textContent = "○ 服务未启动（先运行 python server.py）";
    st.className = "st off";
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

$("#f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("#q").value.trim();
  const base = normalizeBase($("#base").value);
  await chrome.storage.sync.set({ base });
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (selectedCat && selectedCat !== "all") params.set("cat", selectedCat);
  const qs = params.toString();
  chrome.tabs.create({ url: qs ? `${base}/?${qs}` : base });
  window.close();
});
