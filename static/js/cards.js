// Video Cards (16:9 Full-Bleed Cinema), TG Structured Rows & Warm Shimmer Skeletons

import { COVER_FALLBACK_URI, icon } from "./icons.js";
import { S, esc, fmtDur, fmtNum, getImageGallery, isImageItem, needsTitleTranslation, shouldAutoTranslateCard } from "./state.js";
import { openExternal, translateBatch, translateText } from "./api.js";

const BATCH_SIZE = 16;
const BATCH_DEBOUNCE_MS = 160;

let batchUnsupported = false;
let batchDebounceTimer = null;
let batchAbortCtrl = null;
let batchSeq = 0;
const pendingByTitle = new Map(); // rawTitle -> Set<uid>
const inFlightTitles = new Set();

function isDistinctTranslation(orig, zh) {
  const a = String(orig || "").trim().toLowerCase();
  const b = String(zh || "").trim().toLowerCase();
  return Boolean(b && a !== b);
}

function applyCardAutoSubtitle(uid, origTitle, zh) {
  if (!isDistinctTranslation(origTitle, zh)) return;
  const cleanZh = String(zh).trim();
  S.titleTrCache.set(origTitle, cleanZh);

  if (!S.translatedTitles.has(uid)) {
    S.translatedTitles.set(uid, cleanZh);
    S.autoTranslatedUids.add(uid);
  }

  const card = document.querySelector(`.vcard[data-uid="${CSS.escape(uid)}"]`);
  if (!card) return;
  if (card.querySelector(".vcard-zh")) return;

  const titleEl = card.querySelector(".vcard-title");
  if (!titleEl) return;
  const zhEl = document.createElement("div");
  zhEl.className = "vcard-zh is-auto";
  zhEl.title = cleanZh;
  zhEl.textContent = cleanZh;
  titleEl.after(zhEl);
}

export function cancelPendingCardSubtitles() {
  batchSeq++;
  if (batchDebounceTimer) {
    clearTimeout(batchDebounceTimer);
    batchDebounceTimer = null;
  }
  if (batchAbortCtrl) {
    try {
      batchAbortCtrl.abort();
    } catch {}
    batchAbortCtrl = null;
  }
  pendingByTitle.clear();
  inFlightTitles.clear();
}

async function flushCardSubtitleBatch() {
  batchDebounceTimer = null;
  if (batchUnsupported || pendingByTitle.size === 0) return;

  const mySeq = batchSeq;
  const entries = [...pendingByTitle.entries()];
  pendingByTitle.clear();

  const ctrl = new AbortController();
  batchAbortCtrl = ctrl;

  try {
    for (let offset = 0; offset < entries.length; offset += BATCH_SIZE) {
      if (mySeq !== batchSeq || batchUnsupported || ctrl.signal.aborted) break;
      const chunk = entries.slice(offset, offset + BATCH_SIZE);
      const texts = chunk.map(([t]) => t);
      texts.forEach((t) => inFlightTitles.add(t));

      let res = null;
      try {
        res = await translateBatch(texts, "zh-CN", ctrl.signal);
      } finally {
        texts.forEach((t) => inFlightTitles.delete(t));
      }

      if (mySeq !== batchSeq || ctrl.signal.aborted) break;
      if (!res || res.unsupported) {
        if (res && res.unsupported) batchUnsupported = true;
        break;
      }
      if (!res.ok || !Array.isArray(res.translations)) continue;

      for (let i = 0; i < chunk.length; i++) {
        const [origTitle, uidSet] = chunk[i];
        const zh = res.translations[i];
        if (!isDistinctTranslation(origTitle, zh)) continue;
        S.titleTrCache.set(origTitle, String(zh).trim());
        for (const uid of uidSet) {
          applyCardAutoSubtitle(uid, origTitle, zh);
        }
      }
    }
  } catch (err) {
    if (!err || err.name !== "AbortError") {
      // Silently ignore translation batch errors to keep search UX uninterrupted
    }
  } finally {
    if (batchAbortCtrl === ctrl) batchAbortCtrl = null;
    if (mySeq === batchSeq && !batchUnsupported && pendingByTitle.size > 0 && !batchDebounceTimer) {
      batchDebounceTimer = setTimeout(flushCardSubtitleBatch, BATCH_DEBOUNCE_MS);
    }
  }
}

export function scheduleCardSubtitleBatch(items) {
  if (batchUnsupported || !Array.isArray(items) || !items.length) return;

  let queuedAny = false;
  for (const it of items) {
    if (!it || !it.uid || !it.title) continue;
    if (!shouldAutoTranslateCard(it, S.category)) continue;

    const title = String(it.title).trim();
    const cached = S.translatedTitles.get(it.uid) || S.titleTrCache.get(title);
    if (cached) {
      applyCardAutoSubtitle(it.uid, title, cached);
      continue;
    }

    if (inFlightTitles.has(title)) continue;
    let uidSet = pendingByTitle.get(title);
    if (!uidSet) {
      uidSet = new Set();
      pendingByTitle.set(title, uidSet);
    }
    uidSet.add(it.uid);
    queuedAny = true;
  }

  if (queuedAny && !batchDebounceTimer && !batchAbortCtrl) {
    batchDebounceTimer = setTimeout(flushCardSubtitleBatch, BATCH_DEBOUNCE_MS);
  }
}

function buildBottomLeftBadge(it) {
  const parts = [esc(it.source_name || it.source)];
  if (it.quality) {
    parts.push(`<span class="q-tag">${esc(it.quality)}</span>`);
  }
  if (it.sub_zh) {
    parts.push(`<span class="q-tag">中字</span>`);
  }
  return parts.join(" · ");
}

function scoreClass(score) {
  if (score >= 85) return "";
  if (score >= 65) return "mid";
  return "low";
}

/**
 * Strictly stops hover preview playback and frees decoder/network buffers.
 */
export function cleanupVideoPreview(videoEl, progTrackEl, progFillEl) {
  if (!videoEl) return;
  try {
    videoEl.pause();
    videoEl.classList.remove("playing");
    videoEl.removeAttribute("src");
    videoEl.src = "";
    videoEl.load();
  } catch {}
  if (progTrackEl) progTrackEl.classList.remove("active");
  if (progFillEl) progFillEl.style.width = "0%";
}

export function cleanupAllCardPreviews(root = document) {
  for (const v of root.querySelectorAll("video.vcard-preview")) {
    const cover = v.closest(".vcard-cover");
    const track = cover?.querySelector(".vcard-prog-track");
    const fill = cover?.querySelector(".vcard-prog-fill");
    cleanupVideoPreview(v, track, fill);
  }
}

export function createVideoCard(it, hooks) {
  const card = document.createElement("article");
  card.className = "vcard";
  card.dataset.uid = it.uid;
  card.tabIndex = 0;

  const isFav = S.favs.has(it.uid);
  const isImg = isImageItem(it);
  const gallery = isImg ? getImageGallery(it) : [];
  const dur = isImg ? "" : fmtDur(it.duration);
  const imgSrc = it.thumb_resolved || COVER_FALLBACK_URI;
  const previewUrl = isImg ? "" : (it.preview_resolved || "");
  const useVideoFrameCover = !isImg && !it.thumb_resolved && Boolean(previewUrl);
  const canTr = needsTitleTranslation(it.title);
  const cachedFromUid = S.translatedTitles.get(it.uid) || "";
  const cachedFromTitle = !cachedFromUid && it.title ? S.titleTrCache.get(String(it.title).trim()) || "" : "";
  const cachedZh = cachedFromUid || cachedFromTitle;
  const isAutoZh = Boolean(
    cachedZh && (S.autoTranslatedUids.has(it.uid) || (!cachedFromUid && cachedFromTitle))
  );
  if (cachedFromTitle && !cachedFromUid) {
    S.translatedTitles.set(it.uid, cachedFromTitle);
    S.autoTranslatedUids.add(it.uid);
  }
  const altsCount = (it.alternatives || []).length;

  const metaParts = [];
  if (it.author) {
    metaParts.push(`<span class="vcard-author" title="${esc(it.author)}">${esc(it.author)}</span>`);
  } else if (it.views != null) {
    metaParts.push(`<span class="vcard-views">${esc(fmtNum(it.views))} 观看</span>`);
  }
  if (it.rel_score != null) {
    metaParts.push(
      `<span class="vcard-score ${scoreClass(it.rel_score)}" title="${esc(it.match_reason || "相关度评分")}">${it.rel_score}%</span>`
    );
  }
  if (altsCount > 0) {
    metaParts.push(`<span class="vcard-alts-badge" title="点击查看同片多源直达">+${altsCount} 源</span>`);
  }

  card.innerHTML = `
    <div class="vcard-cover">
      <img class="vcard-img" loading="lazy" decoding="async" referrerpolicy="no-referrer" src="${esc(imgSrc)}" alt="">
      ${
        useVideoFrameCover
          ? `<video class="vcard-preview vcard-frame" muted loop playsinline preload="metadata" src="${esc(previewUrl)}#t=0.5"></video>`
          : previewUrl
          ? `<video class="vcard-preview" muted loop playsinline preload="none"></video>`
          : ""
      }
      <span class="vcard-badge-bl">${buildBottomLeftBadge(it)}</span>
      ${
        isImg
          ? `<span class="vcard-badge-br is-img">${gallery.length > 1 ? `图集 · ${gallery.length}张` : "图片"}</span>`
          : dur
          ? `<span class="vcard-badge-br">${esc(dur)}</span>`
          : ""
      }
      ${
        isImg
          ? `<button type="button" class="vcard-play-btn act-view-img" title="打开大图 / 图集预览" aria-label="查看大图">
              ${icon("image", "icon icon-sm")}
              <span>${gallery.length > 1 ? `看图 (${gallery.length})` : "看图"}</span>
            </button>`
          : `<button type="button" class="vcard-play-btn act-play" title="桌面内置影院播放" aria-label="立即播放">
              ${icon("play", "icon icon-sm")}
              <span>播放</span>
            </button>`
      }
      <div class="vcard-hover-actions${isFav ? " has-fav" : ""}">
        <button type="button" class="micro-btn act-fav${isFav ? " is-fav" : ""}" title="${isFav ? "取消收藏" : "加入收藏"}" aria-label="收藏">
          ${icon(isFav ? "starFilled" : "star", "icon icon-sm")}
        </button>
        ${
          canTr
            ? `<button type="button" class="micro-btn act-tr" title="标题译为中文" aria-label="翻译标题">${icon("languages", "icon icon-sm")}</button>`
            : ""
        }
        <button type="button" class="micro-btn act-open" title="新窗口打开源站" aria-label="打开原链接">
          ${icon("externalLink", "icon icon-sm")}
        </button>
      </div>
      ${previewUrl ? `<div class="vcard-prog-track"><div class="vcard-prog-fill"></div></div>` : ""}
    </div>
    <div class="vcard-body">
      <h3 class="vcard-title" title="${esc(it.title)}">${esc(it.title || "(无标题)")}</h3>
      ${
        cachedZh
          ? `<div class="vcard-zh${isAutoZh ? " is-auto" : ""}" title="${esc(cachedZh)}">${esc(cachedZh)}</div>`
          : ""
      }
      <div class="vcard-meta">${metaParts.join("")}</div>
    </div>
  `;

  // Graceful cover fallback — cycle through multi-source mirrors before placeholder
  const img = card.querySelector(".vcard-img");
  const fallbacks = Array.isArray(it.thumb_fallbacks) ? it.thumb_fallbacks : [];
  let fbIdx = 0;
  img.addEventListener("error", () => {
    if (fbIdx < fallbacks.length) {
      img.src = fallbacks[fbIdx++];
      return;
    }
    if (img.dataset.fbDone) return;
    img.dataset.fbDone = "1";
    img.src = COVER_FALLBACK_URI;
  });

  // Hover video preview with strict resource cleanup on mouseleave
  const video = card.querySelector("video.vcard-preview");
  if (video && previewUrl) {
    if (useVideoFrameCover) {
      video.addEventListener("loadeddata", () => video.classList.add("ready"), { once: true });
      video.addEventListener("error", () => video.classList.remove("ready"), { once: true });
    }
    const track = card.querySelector(".vcard-prog-track");
    const fill = card.querySelector(".vcard-prog-fill");
    let hoverTimer = null;
    let active = false;

    const onTimeUpdate = () => {
      if (!active || !video.duration || !Number.isFinite(video.duration)) return;
      const pct = Math.min(100, Math.max(0, (video.currentTime / video.duration) * 100));
      if (fill) fill.style.width = pct.toFixed(1) + "%";
    };
    video.addEventListener("timeupdate", onTimeUpdate);

    const stopPreview = () => {
      active = false;
      if (hoverTimer) {
        clearTimeout(hoverTimer);
        hoverTimer = null;
      }
      if (useVideoFrameCover) {
        try {
          video.pause();
        } catch {}
        if (track) track.classList.remove("active");
        if (fill) fill.style.width = "0%";
        return;
      }
      cleanupVideoPreview(video, track, fill);
    };

    card.addEventListener("mouseenter", () => {
      active = true;
      hoverTimer = setTimeout(() => {
        if (!active) return;
        if (!useVideoFrameCover || !video.src) {
          video.src = previewUrl;
        }
        if (track) track.classList.add("active");
        const p = video.play();
        if (p && typeof p.then === "function") {
          p.then(() => {
            if (active) video.classList.add("playing");
            else cleanupVideoPreview(video, track, fill);
          }).catch(() => {
            if (track) track.classList.remove("active");
          });
        } else if (active) {
          video.classList.add("playing");
        }
      }, 240);
    });

    card.addEventListener("mouseleave", stopPreview);
  }

  // Hover micro-buttons
  const playBtn = card.querySelector(".act-play");
  playBtn?.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (video) {
      const track = card.querySelector(".vcard-prog-track");
      const fill = card.querySelector(".vcard-prog-fill");
      cleanupVideoPreview(video, track, fill);
    }
    hooks.onPlay?.(it);
  });

  const viewImgBtn = card.querySelector(".act-view-img");
  viewImgBtn?.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    hooks.onViewImage?.(it, 0);
  });

  const favBtn = card.querySelector(".act-fav");
  favBtn.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    hooks.onToggleFav?.(it);
  });

  const trBtn = card.querySelector(".act-tr");
  if (trBtn) {
    trBtn.addEventListener("click", async (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (S.translatedTitles.has(it.uid)) {
        const zhEl = card.querySelector(".vcard-zh");
        if (zhEl && zhEl.classList.contains("is-auto")) {
          zhEl.classList.remove("is-auto");
          S.autoTranslatedUids.delete(it.uid);
          hooks.onToast?.("已展开完整中文标题");
          return;
        }
        hooks.onToast?.("已翻译为中文");
        return;
      }
      trBtn.classList.add("loading");
      try {
        const d = await translateText(it.title || "", "zh-CN");
        if (d && d.translated) {
          S.translatedTitles.set(it.uid, d.translated);
          S.autoTranslatedUids.delete(it.uid);
          if (it.title) S.titleTrCache.set(String(it.title).trim(), d.translated);
          let zhEl = card.querySelector(".vcard-zh");
          if (!zhEl) {
            zhEl = document.createElement("div");
            zhEl.className = "vcard-zh";
            card.querySelector(".vcard-title").after(zhEl);
          } else {
            zhEl.classList.remove("is-auto");
          }
          zhEl.title = d.translated;
          zhEl.textContent = d.translated;
        }
      } catch {
        hooks.onToast?.("标题翻译失败", "err");
      } finally {
        trBtn.classList.remove("loading");
      }
    });
  }

  const openBtn = card.querySelector(".act-open");
  openBtn.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    openExternal(it.url);
  });

  // Click / Enter on card opens right slide-over detail drawer
  const openDetail = () => hooks.onOpenDetail?.(it);
  card.addEventListener("click", openDetail);
  card.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      openDetail();
    }
  });

  return card;
}

function tgKindIconName(kind) {
  switch (kind) {
    case "video":
      return "film";
    case "image":
    case "photo":
      return "image";
    case "audio":
      return "music";
    case "file":
      return "file";
    case "channel":
      return "radio";
    case "group":
      return "users";
    case "web":
      return "globe";
    default:
      return "send";
  }
}

function tgKindLabel(kind) {
  return (
    {
      video: "视频",
      image: "图片",
      photo: "图片",
      audio: "音频",
      file: "文件",
      channel: "频道",
      group: "群组",
      telegram: "TG资源",
      web: "网页",
    }[kind] || "资源"
  );
}

export function createTgRowCard(it, hooks) {
  const row = document.createElement("article");
  row.className = "tg-row";
  row.dataset.uid = it.uid;
  row.tabIndex = 0;

  const isFav = S.favs.has(it.uid);
  const dur = fmtDur(it.duration);
  const altsCount = (it.alternatives || []).length;
  const metaBits = [
    `<span class="tg-row-src">${esc(it.source_name || it.source)}</span>`,
    `<span>${esc(tgKindLabel(it.kind))}</span>`,
  ];
  if (dur) metaBits.push(`<span>${esc(dur)}</span>`);
  if (it.views != null) metaBits.push(`<span>${esc(fmtNum(it.views))} 浏览</span>`);
  if (it.author) metaBits.push(`<span>${esc(it.author)}</span>`);
  if (it.rel_score != null) {
    metaBits.push(`<span class="vcard-score ${scoreClass(it.rel_score)}">${it.rel_score}%</span>`);
  }
  if (altsCount > 0) {
    metaBits.push(`<span class="vcard-alts-badge">+${altsCount} 源</span>`);
  }

  row.innerHTML = `
    <div class="tg-row-ico">${icon(tgKindIconName(it.kind), "icon")}</div>
    <div class="tg-row-main">
      <div class="tg-row-head">${metaBits.join(" · ")}</div>
      <h3 class="tg-row-title" title="${esc(it.title)}">${esc(it.title || "(无标题)")}</h3>
      ${it.snippet ? `<div class="tg-row-snip">${esc(it.snippet)}</div>` : ""}
      <div class="tg-row-foot">
        ${
          it.tg_url
            ? `<button type="button" class="tg-row-btn primary act-tg">${icon("send", "icon icon-sm")}<span>纸飞机直达</span></button>`
            : ""
        }
        ${
          it.url
            ? `<button type="button" class="tg-row-btn act-web">${icon("externalLink", "icon icon-sm")}<span>${it.tg_url ? "网页预览" : "打开链接"}</span></button>`
            : ""
        }
        <button type="button" class="tg-row-btn act-fav${isFav ? " is-fav" : ""}">
          ${icon(isFav ? "starFilled" : "star", "icon icon-sm")}<span>${isFav ? "已收藏" : "收藏"}</span>
        </button>
      </div>
    </div>
  `;

  row.querySelector(".act-tg")?.addEventListener("click", (e) => {
    e.stopPropagation();
    openExternal(it.tg_url);
  });
  row.querySelector(".act-web")?.addEventListener("click", (e) => {
    e.stopPropagation();
    openExternal(it.url);
  });
  row.querySelector(".act-fav")?.addEventListener("click", (e) => {
    e.stopPropagation();
    hooks.onToggleFav?.(it);
  });

  row.addEventListener("click", () => hooks.onOpenDetail?.(it));
  row.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      hooks.onOpenDetail?.(it);
    }
  });

  return row;
}

export function renderShimmerSkeletons(container, count = 12) {
  container.innerHTML = "";
  const frag = document.createDocumentFragment();
  for (let i = 0; i < count; i++) {
    const el = document.createElement("div");
    el.className = "skel-card";
    el.innerHTML = `
      <div class="skel-thumb"></div>
      <div class="skel-line w85"></div>
      <div class="skel-line w55"></div>
    `;
    frag.appendChild(el);
  }
  container.appendChild(frag);
}

export function syncCardFavState(uid, isFav) {
  for (const el of document.querySelectorAll(`[data-uid="${CSS.escape(uid)}"]`)) {
    const micro = el.querySelector(".micro-btn.act-fav");
    if (micro) {
      micro.classList.toggle("is-fav", isFav);
      micro.title = isFav ? "取消收藏" : "加入收藏";
      micro.innerHTML = icon(isFav ? "starFilled" : "star", "icon icon-sm");
      micro.closest(".vcard-hover-actions")?.classList.toggle("has-fav", isFav);
    }
    const tgFav = el.querySelector(".tg-row-btn.act-fav");
    if (tgFav) {
      tgFav.classList.toggle("is-fav", isFav);
      tgFav.innerHTML = `${icon(isFav ? "starFilled" : "star", "icon icon-sm")}<span>${isFav ? "已收藏" : "收藏"}</span>`;
    }
  }
}
