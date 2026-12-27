const DEFAULT_BASE = "http://127.0.0.1:8765";

async function getBase() {
  const { base } = await chrome.storage.sync.get({ base: DEFAULT_BASE });
  return String(base || DEFAULT_BASE).replace(/\/+$/, "");
}

async function openSearch(q, cat = "") {
  const base = await getBase();
  const params = new URLSearchParams();
  if ((q || "").trim()) params.set("q", q.trim());
  if (cat && cat !== "all") params.set("cat", cat);
  const qs = params.toString();
  await chrome.tabs.create({ url: qs ? `${base}/?${qs}` : base });
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "prism-root",
      title: "◈ Prism 搜片 “%s”",
      contexts: ["selection"],
    });
    chrome.contextMenus.create({
      id: "prism-all",
      parentId: "prism-root",
      title: "⚡ 全网聚合搜索",
      contexts: ["selection"],
    });
    chrome.contextMenus.create({
      id: "prism-mrds",
      parentId: "prism-root",
      title: "🏆 每日大赛",
      contexts: ["selection"],
    });
    chrome.contextMenus.create({
      id: "prism-tg",
      parentId: "prism-root",
      title: "✈ 纸飞机极搜",
      contexts: ["selection"],
    });
    chrome.contextMenus.create({
      id: "prism-creator",
      parentId: "prism-root",
      title: "🎭 福利姬 / Cos / 专辑",
      contexts: ["selection"],
    });
    chrome.contextMenus.create({
      id: "prism-jav",
      parentId: "prism-root",
      title: "🎌 日韩 / JAV",
      contexts: ["selection"],
    });
    chrome.contextMenus.create({
      id: "prism-anime3d",
      parentId: "prism-root",
      title: "🎨 3D / 动漫",
      contexts: ["selection"],
    });
    chrome.contextMenus.create({
      id: "prism-image",
      parentId: "prism-root",
      title: "🖼 图片专栏",
      contexts: ["selection"],
    });
  });
});

chrome.contextMenus.onClicked.addListener((info) => {
  if (!info.selectionText) return;
  const map = {
    "prism-all": "all",
    "prism-mrds": "mrds",
    "prism-tg": "telegram",
    "prism-creator": "creator",
    "prism-jav": "jav",
    "prism-anime3d": "anime3d",
    "prism-image": "image",
  };
  if (info.menuItemId in map) {
    openSearch(info.selectionText, map[info.menuItemId]);
  }
});

chrome.omnibox.onInputEntered.addListener((text) => {
  const raw = (text || "").trim();
  if (raw.startsWith("tg ")) openSearch(raw.slice(3), "telegram");
  else if (raw.startsWith("jav ")) openSearch(raw.slice(4), "jav");
  else openSearch(raw, "all");
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg && msg.type === "prism-open" && typeof msg.q === "string") {
    openSearch(msg.q, msg.cat || "all").then(
      () => sendResponse({ ok: true }),
      (e) => sendResponse({ ok: false, error: String(e) })
    );
    return true;
  }
  return false;
});
