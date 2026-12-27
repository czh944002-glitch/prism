// Centralized Application State, Local Persistence & Item Normalization Helpers

export const PRIMARY_CATEGORIES = [
  { id: "all", label: "全部分类" },
  { id: "mrds", label: "每日大赛" },
  { id: "telegram", label: "纸飞机极搜" },
  { id: "creator", label: "创作者·Cos" },
  { id: "jav", label: "日韩·番号" },
  { id: "tube", label: "主流视频站" },
  { id: "anime3d", label: "3D·动漫" },
  { id: "image", label: "图片专栏" },
];

export const CATEGORY_LABELS = {
  all: "全部分类",
  mrds: "每日大赛",
  telegram: "纸飞机极搜",
  creator: "创作者·Cos",
  jav: "日韩·番号",
  tube: "主流视频站",
  anime3d: "3D·动漫",
  image: "图片专栏",
  web: "全网引擎",
};

export const CATEGORY_ORDER = ["mrds", "telegram", "creator", "jav", "tube", "anime3d", "web"];

export const IMAGE_CAPABLE_SOURCES = new Set(["kemono", "coomer", "e621", "erome", "redgifs", "tg_jisou"]);

export const SORT_OPTIONS = [
  { value: "relevance", label: "相关度优先" },
  { value: "hot", label: "热度优先" },
  { value: "latest", label: "最新发布" },
  { value: "duration", label: "时长最长" },
];

export const TG_TYPE_OPTIONS = [
  { value: "", label: "全部" },
  { value: "video", label: "视频" },
  { value: "photo", label: "图片" },
  { value: "channel", label: "频道" },
  { value: "group", label: "群组" },
  { value: "audio", label: "音频" },
  { value: "file", label: "文件" },
  { value: "latest", label: "最新" },
];

export const EXPLORE_TAGS = [
  { label: "每日大赛·黑丝", q: "黑丝", cat: "mrds" },
  { label: "Cosplay", q: "cosplay", cat: "creator" },
  { label: "画师图集", q: "cosplay", cat: "image" },
  { label: "中文字幕", q: "中文字幕", cat: "jav" },
  { label: "4K 精选", q: "4K", cat: "tube" },
  { label: "3D 动画", q: "3D animation", cat: "anime3d" },
  { label: "纸飞机资源", q: "合集", cat: "telegram" },
];

export const esc = (s) =>
  String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[c]));

const SAFE_URL_RE = /^(?:https?:\/\/|tg:\/\/)/i;
const SAFE_HTTP_RE = /^https?:\/\//i;

export function safeUrl(u) {
  const s = String(u == null ? "" : u).trim();
  return SAFE_URL_RE.test(s) ? s : "";
}

export function safeEmbedUrl(u) {
  const s = String(u == null ? "" : u).trim();
  return SAFE_HTTP_RE.test(s) ? s : "";
}

export function fmtDur(sec) {
  if (sec == null || sec === "" || Number.isNaN(Number(sec))) return "";
  const s = Math.max(0, Math.round(Number(sec)));
  if (!s) return "";
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const x = s % 60;
  return (h ? `${h}:${String(m).padStart(2, "0")}` : String(m)) + ":" + String(x).padStart(2, "0");
}

export function fmtNum(n) {
  if (n == null || Number.isNaN(Number(n))) return "";
  const v = Number(n);
  if (v >= 1e6) return (v / 1e6).toFixed(1) + "M";
  if (v >= 1e3) return (v / 1e3).toFixed(1) + "K";
  return String(Math.round(v));
}

export function fmtDate(ts) {
  if (!ts) return "";
  const ms = Number(ts) > 1e12 ? Number(ts) : Number(ts) * 1000;
  const d = new Date(ms);
  if (Number.isNaN(d.getTime())) return "";
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

const HIST_KEY = "prism_hist";
const TR_KEY = "prism_auto_tr";
const STRICT_KEY = "prism_strict";
const MATCH_MODE_KEY = "prism_match_mode";

export const store = {
  getHist() {
    try {
      const raw = JSON.parse(localStorage.getItem(HIST_KEY) || "[]");
      return Array.isArray(raw) ? raw.filter((x) => typeof x === "string" && x.trim()) : [];
    } catch {
      return [];
    }
  },
  pushHist(q) {
    const clean = (q || "").trim();
    if (!clean) return;
    const next = [clean, ...this.getHist().filter((x) => x !== clean)].slice(0, 32);
    try {
      localStorage.setItem(HIST_KEY, JSON.stringify(next));
    } catch {}
  },
  removeHist(q) {
    const next = this.getHist().filter((x) => x !== q);
    try {
      localStorage.setItem(HIST_KEY, JSON.stringify(next));
    } catch {}
  },
  clearHist() {
    try {
      localStorage.setItem(HIST_KEY, "[]");
    } catch {}
  },
  getAutoTranslate() {
    try {
      return localStorage.getItem(TR_KEY) !== "0";
    } catch {
      return true;
    }
  },
  setAutoTranslate(val) {
    try {
      localStorage.setItem(TR_KEY, val ? "1" : "0");
    } catch {}
  },
  getStrict() {
    try {
      return localStorage.getItem(STRICT_KEY) !== "0";
    } catch {
      return true;
    }
  },
  setStrict(val) {
    try {
      localStorage.setItem(STRICT_KEY, val ? "1" : "0");
    } catch {}
  },
  getMatchMode() {
    try {
      const v = localStorage.getItem(MATCH_MODE_KEY);
      return v === "tags" || v === "title" || v === "smart" ? v : "smart";
    } catch {
      return "smart";
    }
  },
  setMatchMode(val) {
    try {
      localStorage.setItem(MATCH_MODE_KEY, val);
    } catch {}
  },
};

// Centralized Mutable State
export const S = {
  q: "",
  sort: "relevance",
  page: 1,
  view: "welcome", // "welcome" | "search" | "offline"
  loading: false,
  streaming: false,
  done: false,

  category: "all",
  tgType: "",
  tgPages: 1,
  fresh: false,
  strict: store.getStrict(),
  matchMode: store.getMatchMode(),
  autoTranslate: store.getAutoTranslate(),
  localFilter: "",
  onlyHitsInPopover: false,

  quickFilters: {
    hd1080: false,
    subZh: false,
    long10m: false,
    hasPreview: false,
  },

  allSources: [],
  sourceMap: new Map(), // name -> source info
  categories: [],
  selectedSources: new Set(),
  sourceStats: new Map(), // name -> { count, raw_count, filtered, ms, ok, error, skipped_reason }

  stream: {
    completed: 0,
    totalSources: 0,
    total: 0,
    dedupCount: 0,
    intent: null,
    tr: null,
    cached: false,
    elapsedMs: 0,
    errors: [],
  },

  items: new Map(), // uid -> normalized item
  itemOrder: [], // ordered uid list
  translatedTitles: new Map(), // uid -> zh string
  titleTrCache: new Map(), // raw title -> zh string (cross-search dedup)
  autoTranslatedUids: new Set(), // uids translated via lightweight batch subtitle

  favs: new Set(),
  favItems: [],

  tg: {},
  qrTimer: null,
  reqId: 0,
  activeDetailUid: null,
};

const ZH_SUB_RE = /中字|中文|字幕|国语|國語|chinese\s*sub|chs|cht|c-sub|\[中\]|【中】|-c\b/i;
const HD1080_RE = /1080|1440|2160|2k|4k|fhd|uhd/i;

export function getSourceLabel(sourceName) {
  const info = S.sourceMap.get(sourceName);
  if (info && info.label) {
    // Strip leading emojis if any come from legacy adapter labels
    return info.label.replace(/^[\p{Emoji}\p{Extended_Pictographic}\uFE0F\s⚡✈🎭🎌📺🎨🌐]+/u, "").trim() || sourceName;
  }
  return sourceName || "";
}

export function normalizeItem(raw) {
  if (!raw || !raw.uid) return null;
  const mediaProxy = Array.isArray(raw.media_proxy) ? raw.media_proxy : [];
  const preview = raw.preview || (raw.kind === "video" && mediaProxy[0] ? mediaProxy[0] : "");
  const thumb = raw.thumb_proxy || raw.thumb || "";
  const tags = Array.isArray(raw.tags) ? raw.tags : [];
  const quality = String(raw.quality || "").trim();
  const title = String(raw.title || "").trim();
  const url = safeUrl(raw.url);
  const embed = safeEmbedUrl(raw.embed);
  const tgUrl = safeUrl(raw.tg_url || raw.tg_link || "");

  const alts = Array.isArray(raw.alternatives)
    ? raw.alternatives.map((a) => ({
        source: a.source || "",
        source_name: a.source_name || getSourceLabel(a.source || ""),
        url: safeUrl(a.url),
        quality: a.quality || "",
        sub_zh: Boolean(a.sub_zh),
        duration: a.duration != null ? Number(a.duration) : null,
        tg_link: safeUrl(a.tg_link || a.tg_url || ""),
        thumb_proxy: a.thumb_proxy || "",
      }))
    : [];

  const thumbFallbacks = [];
  const pushFb = (u) => {
    if (u && u !== thumb && !thumbFallbacks.includes(u)) thumbFallbacks.push(u);
  };
  if (Array.isArray(raw.thumb_fallbacks)) {
    for (const u of raw.thumb_fallbacks) pushFb(u);
  }
  for (const a of alts) pushFb(a.thumb_proxy);

  const subZh =
    raw.sub_zh === true ||
    ZH_SUB_RE.test(title) ||
    ZH_SUB_RE.test(quality) ||
    tags.some((t) => ZH_SUB_RE.test(String(t))) ||
    alts.some((a) => a.sub_zh);

  // Relevance score (0..100). Legacy e621 items can carry arbitrary scores > 100.
  let relScore = null;
  if (raw.score != null && raw.score !== "") {
    const num = Number(raw.score);
    if (!Number.isNaN(num) && num > 0 && num <= 100) {
      relScore = Math.round(num);
    }
  }

  return {
    ...raw,
    title,
    url,
    embed,
    thumb_resolved: thumb,
    thumb_fallbacks: thumbFallbacks,
    preview_resolved: preview,
    media_proxy: mediaProxy,
    tags,
    quality,
    tg_url: tgUrl,
    source_name: raw.source_name || getSourceLabel(raw.source),
    sub_zh: subZh,
    rel_score: relScore,
    match_reason: raw.match_reason ? String(raw.match_reason) : "",
    alternatives: alts,
  };
}

export function isHd1080(it) {
  if (!it) return false;
  if (Number(it.height) >= 1080) return true;
  if (HD1080_RE.test(it.quality || "")) return true;
  if (HD1080_RE.test(it.title || "")) return true;
  if ((it.alternatives || []).some((a) => HD1080_RE.test(a.quality || ""))) return true;
  return false;
}

export function hasZhSub(it) {
  return Boolean(it && it.sub_zh);
}

export function isLong10m(it) {
  return Boolean(it && Number(it.duration) >= 600);
}

export function hasPreview(it) {
  return Boolean(it && it.preview_resolved);
}

export function isImageItem(it) {
  if (!it) return false;
  return it.kind === "image" || it.kind === "photo";
}

export function getImageGallery(it) {
  if (!it) return [];
  const out = [];
  const push = (u) => {
    if (u && !out.includes(u)) out.push(u);
  };
  if (isImageItem(it) && Array.isArray(it.media_proxy)) {
    for (const u of it.media_proxy) push(u);
  }
  if (!out.length && it.thumb_resolved) push(it.thumb_resolved);
  return out;
}

export function isTextOnlyTgItem(it) {
  if (!it) return false;
  if (S.category === "telegram") return true;
  return (it.category === "telegram" || it.category === "web") && !it.thumb_resolved;
}

export function matchesClientFilters(it) {
  if (!it) return false;
  const imgItem = isImageItem(it);
  if (S.category === "image") {
    if (!imgItem) return false;
  } else if (S.category !== "telegram" && S.view !== "offline") {
    // 视频类目下隐藏纯图片结果，统一分流至「图片专栏」并显示数量角标
    if (imgItem) return false;
  }
  const qf = S.quickFilters;
  if (qf.hd1080 && !isHd1080(it)) return false;
  if (qf.subZh && !hasZhSub(it)) return false;
  if (qf.long10m && !isLong10m(it)) return false;
  if (qf.hasPreview && !hasPreview(it)) return false;

  if (S.localFilter) {
    const kw = S.localFilter.toLowerCase();
    const hay = `${it.title || ""} ${it.author || ""} ${it.snippet || ""} ${(it.tags || []).join(" ")} ${it.source || ""} ${it.source_name || ""}`.toLowerCase();
    if (!hay.includes(kw)) return false;
  }
  return true;
}

export function hasJapaneseKana(text) {
  return /[\u3040-\u309f\u30a0-\u30ff]/.test(String(text || ""));
}

export function needsTitleTranslation(title) {
  if (!title) return false;
  return !/[\u4e00-\u9fff]{3,}/.test(title) && /[A-Za-z\u3040-\u30ff]{4,}/.test(title);
}

export function shouldAutoTranslateCard(it, currentCategory = S.category) {
  if (!it || !it.title) return false;
  const title = String(it.title).trim();
  if (title.length < 3) return false;
  if (hasJapaneseKana(title)) return true;
  const isJav = currentCategory === "jav" || it.category === "jav";
  return Boolean(isJav && needsTitleTranslation(title));
}

export function canInlinePlay(it) {
  if (!it) return false;
  if (it.embed) return true;
  const media = it.preview_resolved || (it.media_proxy && it.media_proxy[0]) || "";
  return Boolean(media && it.kind === "video");
}
