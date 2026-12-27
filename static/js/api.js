// Prism API Client — SSE Streaming Search with Smooth /api/search Fallback & Abort Protection

let activeAbortController = null;
let activeEventSource = null;

export function abortActiveSearch() {
  if (activeAbortController) {
    try {
      activeAbortController.abort();
    } catch {}
    activeAbortController = null;
  }
  if (activeEventSource) {
    try {
      activeEventSource.close();
    } catch {}
    activeEventSource = null;
  }
}

export function openExternal(url) {
  const clean = String(url == null ? "" : url).trim();
  if (!clean || !/^(?:https?:\/\/|tg:\/\/)/i.test(clean)) return;
  if (window.pywebview || /^tg:\/\//i.test(clean)) {
    fetch("/api/open", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: clean }),
    }).catch(() => {
      window.open(clean, "_blank", "noopener,noreferrer");
    });
  } else {
    window.open(clean, "_blank", "noopener,noreferrer");
  }
}

export async function openInAppBrowser(url, title = "") {
  const clean = String(url == null ? "" : url).trim();
  if (!/^https?:\/\//i.test(clean)) return { ok: false };
  try {
    if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.open_browser === "function") {
      return await window.pywebview.api.open_browser(clean, title || "");
    }
  } catch {}
  try {
    const r = await fetch("/api/browser/open", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: clean, title: title || "" }),
    });
    if (r.ok) return await r.json();
  } catch {}
  window.open(clean, "_blank", "noopener,noreferrer");
  return { ok: true, mode: "external" };
}

export async function fetchImportEvents() {
  const r = await fetch("/api/import/events", { cache: "no-store" });
  if (!r.ok) return null;
  return r.json();
}

export async function fetchSources() {
  const r = await fetch("/api/sources", { cache: "no-store" });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

export async function fetchFavs() {
  const r = await fetch("/api/favs", { cache: "no-store" });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

export async function addFav(uid) {
  const r = await fetch("/api/fav/" + encodeURIComponent(uid), { method: "POST" });
  return r.ok;
}

export async function removeFav(uid) {
  const r = await fetch("/api/fav/" + encodeURIComponent(uid), { method: "DELETE" });
  return r.ok;
}

export async function translateText(text, tl = "zh-CN") {
  const r = await fetch(`/api/translate?tl=${encodeURIComponent(tl)}&q=${encodeURIComponent(text)}`);
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

export async function translateBatch(texts, tl = "zh-CN", signal) {
  const list = Array.isArray(texts) ? texts : [];
  if (!list.length) return { ok: true, translations: [] };
  try {
    const r = await fetch("/api/translate/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ texts: list, tl }),
      signal,
      cache: "no-store",
    });
    if (r.status === 404 || r.status === 405 || r.status === 501) {
      return { ok: false, unsupported: true, translations: [] };
    }
    if (!r.ok) {
      return { ok: false, unsupported: false, translations: [] };
    }
    const data = await r.json();
    if (data && data.ok && Array.isArray(data.translations)) {
      return data;
    }
    return { ok: false, unsupported: false, translations: [] };
  } catch (err) {
    if (err && err.name === "AbortError") throw err;
    return { ok: false, unsupported: false, translations: [] };
  }
}

export async function fetchSubtitleStatus() {
  try {
    const r = await fetch("/api/subtitles/status", { cache: "no-store" });
    if (r.status === 404 || r.status === 405 || r.status === 501) {
      return { ok: false, unsupported: true, available: false };
    }
    let data = null;
    try {
      data = await r.json();
    } catch {
      data = null;
    }
    if (!r.ok) {
      return {
        ok: false,
        unsupported: false,
        available: false,
        error: (data && data.error) || `HTTP ${r.status}`,
      };
    }
    return data || { ok: false, unsupported: false, available: false };
  } catch (err) {
    return { ok: false, unsupported: false, available: false, error: err?.message || "网络异常" };
  }
}

export async function testSubtitleTranslation(payload) {
  try {
    const r = await fetch("/api/subtitles/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
      cache: "no-store",
    });
    if (r.status === 404 || r.status === 405 || r.status === 501) {
      return { ok: false, unsupported: true, error: "后端尚未启用实时字幕翻译测试接口" };
    }
    let data = null;
    try {
      data = await r.json();
    } catch {
      data = null;
    }
    if (!r.ok) {
      return {
        ok: false,
        unsupported: false,
        error: (data && data.error) || `HTTP ${r.status}`,
      };
    }
    return data || { ok: false, error: "翻译测试响应异常" };
  } catch (err) {
    return { ok: false, unsupported: false, error: err?.message || "请求失败" };
  }
}

export function buildSubtitleStreamUrl({ sid, t = 0, lang = "auto", mode = "zh" }) {
  const sec = Math.max(0, Number(t) || 0);
  const params = new URLSearchParams({
    sid: String(sid || ""),
    t: String(Math.round(sec * 10) / 10),
    lang: String(lang || "auto"),
    mode: mode === "bilingual" ? "bilingual" : "zh",
  });
  return `/api/subtitles/stream?${params.toString()}`;
}

export async function fetchConfig() {
  const r = await fetch("/api/config", { cache: "no-store" });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

export async function saveConfig(payload) {
  const r = await fetch("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return r.json();
}

export async function fetchTgStatus() {
  const r = await fetch("/api/tg/status", { cache: "no-store" });
  return r.json();
}

export async function saveTgConfig(payload) {
  const r = await fetch("/api/tg/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return r.json();
}

export async function startTgQr() {
  const r = await fetch("/api/tg/qr/start", { method: "POST" });
  return r.json();
}

export async function pollTgQr() {
  const r = await fetch("/api/tg/qr/poll", { cache: "no-store" });
  return r.json();
}

export async function submitTg2fa(password) {
  const r = await fetch("/api/tg/2fa", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
  return r.json();
}

export async function sendTgPhoneCode(phone) {
  const r = await fetch("/api/tg/phone/send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone }),
  });
  return r.json();
}

export async function verifyTgPhone(phone, code, password) {
  const r = await fetch("/api/tg/phone/verify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone, code, password }),
  });
  return r.json();
}

export async function logoutTg() {
  const r = await fetch("/api/tg/logout", { method: "POST" });
  return r.json();
}

/**
 * Resolves a video item URL into playable HLS/MP4同源 stream URLs via POST /api/resolve.
 * Supports AbortSignal so closing the player or switching sources cancels in-flight requests.
 */
export async function resolveVideo({ url, source, uid, fallback_embed }, signal) {
  const r = await fetch("/api/resolve", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      url: url || "",
      source: source || "",
      uid: uid || "",
      fallback_embed: fallback_embed || "",
    }),
    signal,
    cache: "no-store",
  });
  let data = null;
  try {
    data = await r.json();
  } catch {
    data = null;
  }
  if (!r.ok && (!data || typeof data !== "object")) {
    throw new Error(`HTTP ${r.status}`);
  }
  return data || { ok: false, error: `解析接口响应异常 (HTTP ${r.status})` };
}

function mapLegacySort(sort) {
  switch (sort) {
    case "relevance":
      return "mixed";
    case "latest":
      return "new";
    case "duration":
      return "long";
    case "hot":
      return "hot";
    default:
      return "mixed";
  }
}

function normalizeFallbackResponse(data) {
  const items = Array.isArray(data.items) ? data.items : [];
  const counts = data.counts || {};
  const stats = data.stats || {};

  // Build uniform stats map from legacy counts + errors if stats absent
  const mergedStats = {};
  if (stats && typeof stats === "object" && !Array.isArray(stats) && Object.keys(stats).length) {
    Object.assign(mergedStats, stats);
  } else {
    const errMap = new Map();
    for (const e of data.errors || []) {
      const idx = String(e).indexOf(":");
      if (idx > 0) errMap.set(e.slice(0, idx).trim(), e.slice(idx + 1).trim());
    }
    for (const [src, cnt] of Object.entries(counts)) {
      const errMsg = errMap.get(src) || "";
      mergedStats[src] = {
        count: Number(cnt) || 0,
        raw_count: Number(cnt) || 0,
        filtered: 0,
        ms: null,
        ok: !errMsg,
        error: errMsg,
        skipped_reason: "",
      };
    }
    for (const [src, errMsg] of errMap.entries()) {
      if (!mergedStats[src]) {
        mergedStats[src] = { count: 0, raw_count: 0, filtered: 0, ms: null, ok: false, error: errMsg, skipped_reason: "" };
      }
    }
  }

  return {
    items,
    total: data.total != null ? data.total : items.length,
    dedup_count: data.dedup_count || 0,
    stats: mergedStats,
    intent: data.intent || null,
    tr: data.tr || data.translations || null,
    cached: Boolean(data.cached),
    elapsed_ms: data.elapsed_ms || 0,
    errors: data.errors || [],
  };
}

function parseSseBlock(block) {
  let eventName = "message";
  const dataLines = [];
  const lines = block.split(/\r?\n/);
  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") eventName = value.trim() || "message";
    else if (field === "data") dataLines.push(value);
  }
  if (!dataLines.length) return null;
  const raw = dataLines.join("\n");
  try {
    return { event: eventName, data: JSON.parse(raw) };
  } catch {
    return { event: eventName, data: raw };
  }
}

async function runFallbackSearch(opts, signal, callbacks) {
  const params = new URLSearchParams({
    q: opts.q || "",
    page: String(opts.page || 1),
    sort: mapLegacySort(opts.sort),
    sources: (opts.sources || []).join(","),
    cat: opts.cat || "all",
    category: opts.cat || "all",
    tg_type: opts.tgType || "",
    tg_filter: opts.tgType || "",
    tg_pages: String(opts.tgPages || 1),
    fresh: opts.fresh ? "1" : "0",
    strict: opts.strict ? "1" : "0",
    match_mode: opts.matchMode || "smart",
    auto_translate: opts.autoTranslate ? "1" : "0",
  });
  if (opts.offline) params.set("offline", "1");

  const res = await fetch("/api/search?" + params.toString(), { signal, cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (signal.aborted) return;
  callbacks.onDone?.(normalizeFallbackResponse(data));
}

/**
 * Starts a streaming search against GET /api/search/stream.
 * Automatically aborts any in-flight stream and smoothly falls back to GET /api/search
 * when the streaming endpoint returns 404/unavailable or when offline mode is selected.
 */
export async function startSearchRequest(opts, callbacks) {
  abortActiveSearch();
  const ctrl = new AbortController();
  activeAbortController = ctrl;
  const { signal } = ctrl;

  if (opts.offline) {
    try {
      await runFallbackSearch(opts, signal, callbacks);
    } catch (e) {
      if (!signal.aborted) callbacks.onError?.(e);
    }
    return;
  }

  const streamParams = new URLSearchParams({
    q: opts.q || "",
    cat: opts.cat || "all",
    sources: (opts.sources || []).join(","),
    sort: opts.sort || "relevance",
    page: String(opts.page || 1),
    tg_type: opts.tgType || "",
    tg_pages: String(opts.tgPages || 1),
    fresh: opts.fresh ? "1" : "0",
    strict: opts.strict ? "1" : "0",
    match_mode: opts.matchMode || "smart",
    auto_translate: opts.autoTranslate ? "1" : "0",
  });

  try {
    const res = await fetch("/api/search/stream?" + streamParams.toString(), {
      signal,
      cache: "no-store",
      headers: { Accept: "text/event-stream" },
    });

    const ctype = (res.headers.get("content-type") || "").toLowerCase();
    // Smooth fallback if backend doesn't implement /api/search/stream yet
    if (res.status === 404 || res.status === 405 || res.status === 501 || (!res.ok && res.status >= 400)) {
      await runFallbackSearch(opts, signal, callbacks);
      return;
    }

    // If endpoint responded with JSON directly instead of SSE
    if (ctype.includes("application/json")) {
      const json = await res.json();
      if (!signal.aborted) callbacks.onDone?.(normalizeFallbackResponse(json));
      return;
    }

    if (!res.body || !res.body.getReader) {
      await runFallbackSearch(opts, signal, callbacks);
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let gotDone = false;
    let gotError = false;

    const dispatchBlock = (block) => {
      const parsed = parseSseBlock(block);
      if (!parsed || signal.aborted) return;
      if (parsed.event === "meta") {
        callbacks.onMeta?.(parsed.data);
      } else if (parsed.event === "batch") {
        callbacks.onBatch?.(parsed.data);
      } else if (parsed.event === "done") {
        gotDone = true;
        callbacks.onDone?.(parsed.data);
      } else if (parsed.event === "error") {
        gotError = true;
        callbacks.onError?.(new Error(parsed.data?.error || String(parsed.data || "流式检索异常")));
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (signal.aborted) break;
      if (value) {
        buffer += decoder.decode(value, { stream: true });
        // Split SSE blocks separated by double newlines (\n\n or \r\n\r\n)
        const parts = buffer.split(/\r?\n\r?\n/);
        buffer = parts.pop() || "";
        for (const block of parts) {
          if (block.trim()) dispatchBlock(block);
        }
      }
      if (done) {
        const tail = decoder.decode();
        if (tail) buffer += tail;
        if (buffer.trim()) dispatchBlock(buffer);
        break;
      }
    }

    if (!signal.aborted && !gotDone && !gotError) {
      callbacks.onDone?.(null);
    }
  } catch (e) {
    if (signal.aborted) return;
    // Network/stream failure before receiving anything? Try fallback once
    try {
      await runFallbackSearch(opts, signal, callbacks);
    } catch (e2) {
      if (!signal.aborted) callbacks.onError?.(e2 || e);
    }
  } finally {
    if (activeAbortController === ctrl) activeAbortController = null;
  }
}
