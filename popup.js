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

function showSyncMsg(text, isErr = false) {
  const el = $("#syncMsg");
  if (!el) return;
  el.textContent = text;
  el.style.color = isErr ? "var(--err)" : "var(--ok)";
  el.classList.add("show");
}

async function extractActiveTab() {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  const tab = tabs && tabs[0];
  if (!tab || !tab.id || !/^https?:\/\//i.test(tab.url || "")) {
    throw new Error("当前标签页不是普通网页");
  }
  try {
    const res = await chrome.tabs.sendMessage(tab.id, { type: "prism-extract-page" });
    if (res && res.ok) return res;
  } catch {
    // 若该页在重载扩展前已打开导致未注入 content.js，退回使用标签页标题与 URL
  }
  return {
    items: [{ url: tab.url, title: tab.title || tab.url, thumb: "", tags: [], kind: "video" }],
    current: { url: tab.url, title: tab.title || tab.url, thumb: "", tags: [], kind: "video" },
    site_label: new URL(tab.url).hostname.replace(/^www\./, ""),
  };
}

$("#syncPageBtn")?.addEventListener("click", async () => {
  const base = normalizeBase($("#base").value);
  showSyncMsg("正在读取当前网页条目…");
  try {
    const extracted = await extractActiveTab();
    const r = await fetch(base + "/api/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        items: extracted.items,
        site_label: extracted.site_label,
      }),
    });
    const d = await r.json();
    if (d && d.ok) {
      showSyncMsg(`✓ 已同步 ${d.count} 条（${d.site_label}）到 Prism 离线索引`);
    } else {
      showSyncMsg(d?.error || "同步失败", true);
    }
  } catch (e) {
    showSyncMsg("同步失败：" + (e?.message || "请先启动本地 Prism"), true);
  }
});

$("#playPageBtn")?.addEventListener("click", async () => {
  const base = normalizeBase($("#base").value);
  showSyncMsg("正在发送到 Prism 影院播放器…");
  try {
    const extracted = await extractActiveTab();
    const cur = extracted.current || (extracted.items && extracted.items[0]);
    if (!cur) throw new Error("未检测到可播放页面");
    const r = await fetch(base + "/api/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        items: [cur],
        site_label: extracted.site_label,
        play_now: true,
      }),
    });
    const d = await r.json();
    if (d && d.ok) {
      showSyncMsg("✓ 已发送到 Prism（若在桌面端将自动拉起影院播放）");
    } else {
      showSyncMsg(d?.error || "发送失败", true);
    }
  } catch (e) {
    showSyncMsg("发送失败：" + (e?.message || "请先启动本地 Prism"), true);
  }
});
