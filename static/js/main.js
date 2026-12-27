// Prism 2.0 — Main Entry Module (Zero-Build Native ES Modules)

import { PRISM_LOGO_SVG, icon } from "./icons.js";
import {
  CATEGORY_LABELS,
  IMAGE_CAPABLE_SOURCES,
  PRIMARY_CATEGORIES,
  S,
  TG_TYPE_OPTIONS,
  esc,
  isImageItem,
  isTextOnlyTgItem,
  matchesClientFilters,
  normalizeItem,
  store,
} from "./state.js";
import {
  abortActiveSearch,
  addFav,
  fetchFavs,
  fetchImportEvents,
  fetchSources,
  fetchTgStatus,
  openExternal,
  openInAppBrowser,
  removeFav,
  startSearchRequest,
} from "./api.js";
import {
  cancelPendingCardSubtitles,
  cleanupAllCardPreviews,
  createTgRowCard,
  createVideoCard,
  renderShimmerSkeletons,
  scheduleCardSubtitleBatch,
  syncCardFavState,
} from "./cards.js";
import {
  closeAllDrawers,
  initDrawers,
  isDrawerOpen,
  openDetailDrawer,
  openFavsDrawer,
  refreshDetailFav,
  renderFavsList,
} from "./drawer.js";
import {
  closeSourcePopover,
  initSourcePopover,
  isSourcePopoverOpen,
  renderSourcePopover,
  updateSourceTriggerLabel,
} from "./popover.js";
import {
  closeTopModal,
  initModals,
  openCfgModal,
  openTgModal,
  updateTgUI,
} from "./modals.js";
import {
  initPlayer,
  isPlayerOpen,
  onSubtitleConfigSaved,
  openPlayer,
  syncPlayerFavState,
} from "./player.js";
import {
  closeLightbox,
  initLightbox,
  isLightboxOpen,
  openImageViewer,
  syncLightboxFavState,
} from "./lightbox.js";
import { renderWelcomeCanvas } from "./welcome.js";

const $ = (id) => document.getElementById(id);

// ---------------- Toast Helper ----------------

function showToast(text, kind = "") {
  const rack = $("toastRack");
  if (!rack || !text) return;
  const el = document.createElement("div");
  el.className = "toast" + (kind ? " " + kind : "");
  el.textContent = text;
  rack.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 180ms ease";
    setTimeout(() => el.remove(), 200);
  }, 2400);
}

// ---------------- UI Sync Helpers ----------------

function updateDatalist() {
  const dl = $("histList");
  if (!dl) return;
  dl.innerHTML = store
    .getHist()
    .map((h) => `<option value="${esc(h)}"></option>`)
    .join("");
}

function updateSearchPlaceholder() {
  const input = $("q");
  if (!input) return;
  const label = CATEGORY_LABELS[S.category] || "全网";
  if (S.category === "telegram") {
    input.placeholder = "在「纸飞机极搜」中搜索资源、频道、群组或关键词…";
  } else if (S.category === "mrds") {
    input.placeholder = "在「每日大赛」中搜索关键词或标签（如 黑丝 / Cos / 瓜）…";
  } else if (S.category === "image") {
    input.placeholder = "在「图片专栏」中搜索画师作品、写真图集、Cosplay 套图…";
  } else if (S.category === "jav") {
    input.placeholder = "输入番号（如 SSIS-001）、演员名或中文字幕关键词…";
  } else if (S.category !== "all") {
    input.placeholder = `在「${label}」中搜索关键词…`;
  } else {
    input.placeholder = "搜片 / 番号 / 每日大赛 / Cos 创作者 / 纸飞机极搜…";
  }
}

function updateClearBtn() {
  const q = $("q")?.value || "";
  $("clearQueryBtn")?.classList.toggle("visible", q.length > 0);
}

function updateTranslateCapsule() {
  const btn = $("trCapsule");
  if (!btn) return;
  btn.classList.toggle("on", S.autoTranslate);
  btn.title = S.autoTranslate
    ? "自动译搜已开启：中文词自动翻译发给海外源，同时保留原词给中文与纸飞机源"
    : "自动译搜已关闭：按原词直接检索所有源";
  const lbl = btn.querySelector("span:last-child");
  if (lbl) lbl.textContent = S.autoTranslate ? "译搜" : "原词";
}

function updateTagModeCapsule() {
  const btn = $("tagModeCapsule");
  if (!btn) return;
  const meta = {
    smart: { label: "🏷 含标签", on: true, tip: "含标签模式（默认）：同时检索标题 + 各站原生标签页，标题没写但打了该标签的视频也能搜到" },
    tags: { label: "🏷 纯标签", on: true, tip: "纯标签模式：优先直搜各站原生 Tag 页，专挖标题未写明但带有该标签的视频" },
    title: { label: "仅标题", on: false, tip: "仅标题模式：严格按标题/作者文字匹配，不包含纯标签结果" },
  }[S.matchMode] || { label: "🏷 含标签", on: true, tip: "" };
  btn.classList.toggle("on", meta.on);
  btn.title = meta.tip;
  const lbl = btn.querySelector("span:last-child");
  if (lbl) lbl.textContent = meta.label;
}

function updateIntentPill(intent, tr) {
  const pill = $("intentPill");
  if (!pill) return;

  if (intent && intent.label) {
    pill.textContent = intent.label;
    pill.className = "intent-pill visible";
    const tips = [];
    if (intent.code) tips.push(`识别番号: ${intent.code}`);
    if (tr && tr.used && tr.en) tips.push(`海外源译词: ${tr.en}`);
    pill.title = tips.join(" · ") || intent.label;
    return;
  }

  if (tr && tr.used && ((tr.en && tr.en !== tr.orig) || (tr.ja && tr.ja !== tr.orig))) {
    const shown = (tr.en && tr.en !== tr.orig) ? tr.en : tr.ja;
    pill.textContent = `译: ${shown}`;
    pill.className = "intent-pill visible is-tr";
    const tipParts = [`原词「${tr.orig}」`];
    if (tr.en && tr.en !== tr.orig) tipParts.push(`英「${tr.en}」`);
    if (tr.ja && tr.ja !== tr.orig) tipParts.push(`日「${tr.ja}」`);
    pill.title = tipParts.join(" → ");
    return;
  }

  pill.className = "intent-pill";
  pill.textContent = "";
  pill.title = "";
}

function countImageItems() {
  let n = 0;
  for (const it of S.items.values()) {
    if (isImageItem(it)) n++;
  }
  return n;
}

function updateImageTabBadge() {
  const pill = document.querySelector('#catPills .cat-pill[data-cat="image"]');
  if (!pill) return;
  let badge = pill.querySelector(".cat-pill-badge");
  const n = S.view === "welcome" ? 0 : countImageItems();
  if (n > 0) {
    if (!badge) {
      badge = document.createElement("span");
      badge.className = "cat-pill-badge";
      pill.appendChild(badge);
    }
    badge.textContent = String(n);
  } else if (badge) {
    badge.remove();
  }
}

function updateStreamMeta() {
  updateImageTabBadge();
  const wrap = $("streamMeta");
  const textEl = $("streamMetaText");
  if (!wrap || !textEl) return;

  if (S.view === "welcome") {
    wrap.classList.remove("streaming");
    const total = S.allSources.length;
    textEl.textContent = total ? `${total} 源就绪` : "就绪";
    return;
  }

  if (S.view === "offline") {
    wrap.classList.remove("streaming");
    textEl.textContent = `本地索引 · ${S.items.size} 条`;
    return;
  }

  wrap.classList.toggle("streaming", S.streaming);
  const { completed, totalSources, dedupCount, elapsedMs, cached } = S.stream;
  const totalSrc = totalSources || S.selectedSources.size;
  const visibleCount = countVisibleItems();

  const parts = [];
  if (totalSrc > 0) {
    parts.push(`${Math.min(completed, totalSrc)}/${totalSrc} 源`);
  }
  parts.push(`${S.streaming ? "已返回" : "共"} ${visibleCount} 条`);
  if (dedupCount > 0) {
    parts.push(`折叠 ${dedupCount} 重复`);
  }
  if (!S.streaming && elapsedMs > 0) {
    parts.push(cached ? "缓存命中" : `${(elapsedMs / 1000).toFixed(1)}s`);
  }
  textEl.textContent = parts.join(" · ");
}

function updateFavBadge() {
  const el = $("favCount");
  if (el) el.textContent = S.favs.size ? String(S.favs.size) : "";
}

function updateOfflineBtn() {
  $("offlineBtn")?.classList.toggle("active", S.view === "offline");
}

function updateTgToolbarVisibility() {
  const bar = $("tgToolbar");
  if (bar) bar.classList.toggle("show", S.category === "telegram");
  const mrdsBar = $("mrdsToolbar");
  if (mrdsBar) mrdsBar.classList.toggle("show", S.category === "mrds");
}

function showWelcomeView() {
  abortActiveSearch();
  cancelPendingCardSubtitles();
  cleanupAllCardPreviews();
  S.view = "welcome";
  S.loading = false;
  S.streaming = false;
  S.done = true;
  S.q = "";
  S.reqId++;

  $("welcomeView")?.classList.remove("hidden");
  $("resultsView")?.classList.add("hidden");
  $("inlineFilterWrap")?.classList.remove("visible");

  updateIntentPill(null, null);
  updateOfflineBtn();
  updateStreamMeta();
  resetPaginationGuards();
  renderFooter();
  renderWelcomeCanvas(welcomeHooks);

  try {
    const u = new URL(location.href);
    u.searchParams.delete("q");
    if (S.category && S.category !== "all") u.searchParams.set("cat", S.category);
    else u.searchParams.delete("cat");
    history.replaceState(null, "", u);
  } catch {}
}

function showResultsView() {
  $("welcomeView")?.classList.add("hidden");
  $("resultsView")?.classList.remove("hidden");
  $("inlineFilterWrap")?.classList.add("visible");
  updateOfflineBtn();
}

// ---------------- Rendering Results (Video Grid vs TG List) ----------------

const cardHooks = {
  onOpenDetail: (it) => openDetailDrawer(it),
  onPlay: (it) => openPlayer(it),
  onViewImage: (it, idx) => openImageViewer(it, idx),
  onToggleFav: (it) => handleToggleFav(it),
  onToast: (msg, kind) => showToast(msg, kind),
};

function countVisibleItems() {
  let n = 0;
  for (const uid of S.itemOrder) {
    const it = S.items.get(uid);
    if (it && matchesClientFilters(it)) n++;
  }
  return n;
}

function renderEmptyState(title, desc, showRetry = false, externalBtn = null) {
  const empty = $("emptyState");
  if (!empty) return;
  empty.style.display = "";
  empty.innerHTML = `
    <div class="empty-state">
      <div class="empty-state-ico">${icon("inbox", "icon icon-lg")}</div>
      <h3>${esc(title)}</h3>
      <p>${esc(desc)}</p>
      <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap">
        ${externalBtn ? `<button type="button" class="btn-primary" id="emptyExtBtn">${icon("externalLink", "icon icon-sm")}<span>${esc(externalBtn.label)}</span></button>` : ""}
        ${showRetry ? `<button type="button" class="${externalBtn ? "btn-secondary" : "btn-primary"}" id="emptyRetryBtn">${icon("refresh", "icon icon-sm")}<span>强制刷新重搜</span></button>` : ""}
        <button type="button" class="btn-secondary" id="emptyResetFiltersBtn">清除筛选条件</button>
      </div>
    </div>
  `;
  empty.querySelector("#emptyExtBtn")?.addEventListener("click", () => {
    if (!externalBtn?.url) return;
    if (externalBtn.inApp) openInAppBrowser(externalBtn.url, externalBtn.title || "");
    else openExternal(externalBtn.url);
  });
  empty.querySelector("#emptyRetryBtn")?.addEventListener("click", () => {
    const prevFresh = S.fresh;
    S.fresh = true;
    runSearch(true);
    S.fresh = prevFresh;
  });
  empty.querySelector("#emptyResetFiltersBtn")?.addEventListener("click", () => {
    resetQuickAndLocalFilters();
    renderAllCurrentItems();
  });
}

function hideEmptyState() {
  const empty = $("emptyState");
  if (empty) {
    empty.style.display = "none";
    empty.innerHTML = "";
  }
}

const RENDER_CHUNK = 48;
let renderLimit = RENDER_CHUNK;
const refreshSeen = new Set(); // 记录当前搜索下已展示过的 uid，确保每次「换一批」都优先出不同视频

function fisherYates(arr) {
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

function diversifyBySource(uids) {
  const bySrc = new Map();
  for (const uid of uids) {
    const src = S.items.get(uid)?.source || "_";
    if (!bySrc.has(src)) bySrc.set(src, []);
    bySrc.get(src).push(uid);
  }
  const buckets = fisherYates([...bySrc.values()].map((list) => fisherYates(list)));
  const out = [];
  let idx = 0;
  while (true) {
    let pushed = false;
    for (const b of buckets) {
      if (idx < b.length) {
        out.push(b[idx]);
        pushed = true;
      }
    }
    if (!pushed) break;
    idx++;
  }
  return out;
}

function shuffleAndDiversifyUids(uids) {
  const high = [];
  const mid = [];
  const low = [];
  for (const uid of uids) {
    const sc = S.items.get(uid)?.rel_score ?? 50;
    if (sc >= 78) high.push(uid);
    else if (sc >= 55) mid.push(uid);
    else low.push(uid);
  }
  return [
    ...diversifyBySource(high),
    ...diversifyBySource(mid),
    ...diversifyBySource(low),
  ];
}

function renderAllCurrentItems() {
  const videoGrid = $("videoGrid");
  const tgWrap = $("tgListWrap");
  const tgList = $("tgList");
  const tgSecHead = $("tgSectionHead");
  if (!videoGrid || !tgWrap || !tgList) return;

  // 复用已存在的视频卡片节点，避免重排时销毁重建导致封面图中断重新下载和页面闪烁
  const existingVideoCards = new Map();
  for (const el of videoGrid.querySelectorAll(".vcard[data-uid]")) {
    existingVideoCards.set(el.dataset.uid, el);
  }
  const existingTgRows = new Map();
  for (const el of tgList.querySelectorAll("[data-uid]")) {
    existingTgRows.set(el.dataset.uid, el);
  }

  const videoFrag = document.createDocumentFragment();
  const tgFrag = document.createDocumentFragment();
  const visibleVideoItems = [];
  let videoCount = 0;
  let totalVisibleVideos = 0;
  let tgCount = 0;

  for (const uid of S.itemOrder) {
    const it = S.items.get(uid);
    if (!it || !matchesClientFilters(it)) continue;
    if (isTextOnlyTgItem(it)) {
      if (tgCount < renderLimit * 2) {
        const reused = existingTgRows.get(uid);
        if (reused) {
          existingTgRows.delete(uid);
          tgFrag.appendChild(reused);
        } else {
          tgFrag.appendChild(createTgRowCard(it, cardHooks));
        }
      }
      tgCount++;
    } else {
      totalVisibleVideos++;
      if (videoCount < renderLimit) {
        const reused = existingVideoCards.get(uid);
        if (reused) {
          existingVideoCards.delete(uid);
          // 静默同步聚合后的多源角标（如 +1 源）而不断开封面图
          const altsCount = (it.alternatives || []).length;
          if (altsCount > 0) {
            const meta = reused.querySelector(".vcard-meta");
            if (meta) {
              let badge = meta.querySelector(".vcard-alts-badge");
              if (!badge) {
                badge = document.createElement("span");
                badge.className = "vcard-alts-badge";
                badge.title = "点击查看同片多源直达";
                meta.appendChild(badge);
              }
              badge.textContent = `+${altsCount} 源`;
            }
          }
          videoFrag.appendChild(reused);
        } else {
          videoFrag.appendChild(createVideoCard(it, cardHooks));
        }
        visibleVideoItems.push(it);
        videoCount++;
      }
    }
  }

  // 仅清理被过滤掉/超出渲染窗口的旧卡片上的预览视频
  for (const orphan of existingVideoCards.values()) {
    cleanupAllCardPreviews(orphan);
  }
  videoGrid.innerHTML = "";
  tgList.innerHTML = "";

  videoGrid.style.display = videoCount > 0 ? "" : "none";
  videoGrid.appendChild(videoFrag);
  if (visibleVideoItems.length > 0) {
    scheduleCardSubtitleBatch(visibleVideoItems);
  }

  tgWrap.style.display = tgCount > 0 ? "" : "none";
  if (tgSecHead) {
    tgSecHead.style.display = videoCount > 0 && tgCount > 0 ? "" : "none";
    const cntSpan = tgSecHead.querySelector("span:last-child");
    if (cntSpan) cntSpan.textContent = `${tgCount} 条`;
  }
  tgList.appendChild(tgFrag);

  if (totalVisibleVideos === 0 && tgCount === 0 && !S.streaming && !S.loading) {
    const hiddenImages = S.category !== "image" ? countImageItems() : 0;
    if (hiddenImages > 0) {
      const empty = $("emptyState");
      if (empty) {
        empty.style.display = "";
        empty.innerHTML = `
          <div class="empty-state">
            <div class="empty-state-ico">${icon("image", "icon icon-lg")}</div>
            <h3>本轮命中了 ${hiddenImages} 条图片 / 图集</h3>
            <p>纯图片结果已自动分流到「图片专栏」，以免混入视频列表。</p>
            <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap">
              <button type="button" class="btn-primary" id="emptyGoImagesBtn">${icon("image", "icon icon-sm")}<span>前往图片专栏</span></button>
            </div>
          </div>
        `;
        empty.querySelector("#emptyGoImagesBtn")?.addEventListener("click", () => {
          selectCategory("image", true);
        });
      }
    } else if (S.items.size > 0) {
      renderEmptyState("当前筛选条件下无匹配结果", "已返回条目均被快捷条件或二次过滤隐藏，可清空筛选条件查看全部结果。", false);
    } else {
      const errs = Array.isArray(S.stream.errors) ? S.stream.errors.filter(Boolean) : [];
      const firstErr = errs[0] ? String(errs[0]).replace(/^[a-z0-9_]+:\s*(?:RuntimeError|HTTPError|URLError|TimeoutError)?:\s*/i, "").trim() : "";
      const isMrdsOnly = S.category === "mrds" || (S.selectedSources.size === 1 && S.selectedSources.has("mrds"));
      const extBtn = isMrdsOnly && S.q
        ? {
            label: "应用内窗口打开每日大赛（可一键同步）",
            url: `https://www.mrds66.com/search/${encodeURIComponent(S.q)}/`,
            title: `每日大赛 · ${S.q}`,
            inApp: true,
          }
        : null;
      renderEmptyState(
        errs.length > 0 && S.selectedSources.size <= 2 ? "源站请求受限或失败" : "未检索到匹配结果",
        S.selectedSources.size === 0
          ? "当前未勾选任何来源，请点击「来源筛选」选择至少一个来源。"
          : firstErr && S.selectedSources.size <= 2
          ? firstErr
          : "可以尝试更换关键词、切换分类、开启「译搜」或强制刷新缓存重试。",
        S.selectedSources.size > 0,
        extBtn
      );
    }
  } else {
    hideEmptyState();
  }

  updateStreamMeta();
}

function appendStreamedItems(newItems) {
  const videoGrid = $("videoGrid");
  const tgWrap = $("tgListWrap");
  const tgList = $("tgList");
  const tgSecHead = $("tgSectionHead");
  if (!videoGrid || !tgWrap || !tgList) return;

  // Clear shimmer skeletons as soon as first real item arrives
  if (videoGrid.dataset.skeleton === "1") {
    videoGrid.innerHTML = "";
    delete videoGrid.dataset.skeleton;
  }
  hideEmptyState();

  const videoFrag = document.createDocumentFragment();
  const tgFrag = document.createDocumentFragment();
  const addedVideoItems = [];
  let addedVideo = 0;
  let addedTg = 0;
  let currentVideoRendered = videoGrid.querySelectorAll(".vcard[data-uid]").length;

  for (const raw of newItems) {
    const it = normalizeItem(raw);
    if (!it) continue;

    if (S.items.has(it.uid)) {
      // Update existing record (e.g., dedup merged alternatives or refined score)
      S.items.set(it.uid, it);
      continue;
    }

    S.items.set(it.uid, it);
    S.itemOrder.push(it.uid);

    if (!matchesClientFilters(it)) continue;

    if (isTextOnlyTgItem(it)) {
      tgFrag.appendChild(createTgRowCard(it, cardHooks));
      addedTg++;
    } else if (currentVideoRendered < renderLimit) {
      videoFrag.appendChild(createVideoCard(it, cardHooks));
      addedVideoItems.push(it);
      addedVideo++;
      currentVideoRendered++;
    }
  }

  if (addedVideo > 0) {
    videoGrid.style.display = "";
    videoGrid.appendChild(videoFrag);
    scheduleCardSubtitleBatch(addedVideoItems);
  }
  if (addedTg > 0) {
    tgWrap.style.display = "";
    tgList.appendChild(tgFrag);
  }
  if (tgSecHead) {
    const hasV = videoGrid.children.length > 0;
    const hasT = tgList.children.length > 0;
    tgSecHead.style.display = hasV && hasT ? "" : "none";
    const cntSpan = tgSecHead.querySelector("span:last-child");
    if (cntSpan) cntSpan.textContent = `${tgList.children.length} 条`;
  }
}

const LOAD_MORE_MARGIN_PX = 600;
const SCROLL_THROTTLE_MS = 120;
const MAX_AUTO_FILL_PAGES = 1;

const pagination = {
  loadMoreError: false,
  loadMoreErrorMsg: "",
  pendingLoadWhileBusy: false,
  autoFilledPages: 0,
  lastTriggerAt: 0,
  lastScrollY: 0,
  scrollTimer: null,
  lastThrottleAt: 0,
};

function resetPaginationGuards() {
  pagination.loadMoreError = false;
  pagination.loadMoreErrorMsg = "";
  pagination.pendingLoadWhileBusy = false;
  pagination.autoFilledPages = 0;
  pagination.lastTriggerAt = 0;
  pagination.lastScrollY = window.scrollY || 0;
  if (pagination.scrollTimer) {
    clearTimeout(pagination.scrollTimer);
    pagination.scrollTimer = null;
  }
}

function getSentinelRect() {
  const sentinel = $("sentinel");
  const resultsView = $("resultsView");
  if (!sentinel || !resultsView || resultsView.classList.contains("hidden")) return null;
  return sentinel.getBoundingClientRect();
}

function isSentinelNearViewport(marginPx = LOAD_MORE_MARGIN_PX) {
  const rect = getSentinelRect();
  if (!rect) return false;
  const vh = window.innerHeight || document.documentElement.clientHeight || 0;
  return rect.top <= vh + marginPx;
}

function isViewportUnderfilled() {
  const docEl = document.documentElement;
  const vh = window.innerHeight || docEl.clientHeight || 0;
  const sh = Math.max(docEl.scrollHeight || 0, document.body?.scrollHeight || 0);
  return sh <= vh + 120;
}

function renderFooter() {
  const btn = $("loadMoreBtn");
  const textEl = $("streamFooterText");
  if (!btn || !textEl) return;

  if (S.view === "welcome") {
    btn.hidden = true;
    btn.disabled = false;
    btn.className = "stream-load-more";
    btn.innerHTML = "";
    textEl.innerHTML = "";
    return;
  }

  if (S.loading) {
    const pageNum = S.page || 1;
    if (pageNum === 1) {
      btn.hidden = true;
      btn.disabled = false;
      btn.className = "stream-load-more";
      btn.innerHTML = "";
      textEl.innerHTML = `<span class="stream-spinner" aria-hidden="true"></span><span>正在并发检索 ${S.selectedSources.size} 个源…</span>`;
    } else {
      btn.hidden = false;
      btn.disabled = true;
      btn.className = "stream-load-more is-loading";
      btn.innerHTML = `<span class="stream-spinner" aria-hidden="true"></span><span>正在加载第 ${pageNum} 页…</span>`;
      textEl.innerHTML = "";
    }
    return;
  }

  if (S.items.size === 0) {
    btn.hidden = true;
    btn.disabled = false;
    btn.className = "stream-load-more";
    btn.innerHTML = "";
    textEl.innerHTML = "";
    return;
  }

  const totalVisible = countVisibleItems();
  const renderedCards = ($("videoGrid")?.querySelectorAll(".vcard[data-uid]").length || 0) + ($("tgList")?.children.length || 0);
  const hasMoreBuffered = renderedCards < totalVisible;

  const errCount = [...S.sourceStats.values()].filter((x) => x && x.error).length;
  if (S.done && !hasMoreBuffered) {
    btn.hidden = true;
    btn.disabled = false;
    btn.className = "stream-load-more";
    btn.innerHTML = "";
    textEl.textContent =
      `已展示全部 ${totalVisible} 条结果` +
      (errCount ? `（${errCount} 个源超时或异常，可在来源筛选查看）` : "");
    return;
  }

  if (hasMoreBuffered) {
    btn.hidden = false;
    btn.disabled = false;
    btn.className = "stream-load-more";
    btn.innerHTML = `<span>向下滚动继续展开（已显示 ${renderedCards} / ${totalVisible} 条）</span>${icon("chevronDown", "icon icon-sm")}`;
    textEl.textContent = "";
    return;
  }

  const nextPage = S.page || 2;
  if (pagination.loadMoreError) {
    btn.hidden = false;
    btn.disabled = false;
    btn.className = "stream-load-more is-error";
    btn.innerHTML = `${icon("refresh", "icon icon-sm")}<span>第 ${nextPage} 页加载失败 · 点击重试</span>`;
    textEl.textContent = pagination.loadMoreErrorMsg
      ? `${pagination.loadMoreErrorMsg}，已保留当前 ${S.items.size} 条结果`
      : `已保留当前 ${S.items.size} 条结果`;
    return;
  }

  btn.hidden = false;
  btn.disabled = false;
  btn.className = "stream-load-more";
  btn.innerHTML = `<span>向下滚动自动加载更多 · 点击立即加载第 ${nextPage} 页</span>${icon("chevronDown", "icon icon-sm")}`;
  textEl.textContent = "";
}

function revealNextChunkIfBuffered() {
  const totalVisible = countVisibleItems();
  const renderedCards = ($("videoGrid")?.querySelectorAll(".vcard[data-uid]").length || 0) + ($("tgList")?.children.length || 0);
  if (renderedCards < totalVisible) {
    renderLimit += RENDER_CHUNK;
    renderAllCurrentItems();
    renderFooter();
    return true;
  }
  return false;
}

function maybeLoadMore(reason = "scroll") {
  if (S.loading || S.streaming) return false;
  if (S.items.size === 0) return false;
  if (document.body.classList.contains("no-scroll")) return false;
  if (!isSentinelNearViewport(LOAD_MORE_MARGIN_PX)) return false;

  const now = Date.now();
  if (now - pagination.lastTriggerAt < 180) return false;

  // 优先瞬间展开内存中已拉取但尚未渲染的卡片（48条一批），避免一次性塞入上千个 DOM 造成卡顿
  if (revealNextChunkIfBuffered()) {
    pagination.lastTriggerAt = now;
    return true;
  }

  if (S.view !== "search" || S.done) return false;
  if (S.selectedSources.size === 0) return false;
  if (pagination.loadMoreError) return false;

  if (reason === "post-done") {
    if (pagination.pendingLoadWhileBusy) {
      pagination.pendingLoadWhileBusy = false;
    } else if (
      isViewportUnderfilled() &&
      pagination.autoFilledPages < MAX_AUTO_FILL_PAGES
    ) {
      pagination.autoFilledPages++;
    } else {
      return false;
    }
  } else {
    pagination.pendingLoadWhileBusy = false;
  }

  pagination.lastTriggerAt = now;
  runSearch(false);
  return true;
}

function scheduleThrottledLoadMore(reason = "scroll") {
  const now = Date.now();
  const elapsed = now - pagination.lastThrottleAt;
  if (elapsed >= SCROLL_THROTTLE_MS) {
    pagination.lastThrottleAt = now;
    if (pagination.scrollTimer) {
      clearTimeout(pagination.scrollTimer);
      pagination.scrollTimer = null;
    }
    maybeLoadMore(reason);
    return;
  }
  if (!pagination.scrollTimer) {
    pagination.scrollTimer = setTimeout(() => {
      pagination.scrollTimer = null;
      pagination.lastThrottleAt = Date.now();
      maybeLoadMore(reason);
    }, Math.max(16, SCROLL_THROTTLE_MS - elapsed));
  }
}

// ---------------- Search & Streaming Orchestration ----------------

function runSearch(reset = true, extraOpts = null) {
  if (S.view === "welcome") S.view = "search";
  const replaceTop = Boolean(extraOpts && extraOpts.replaceTop);
  const forceFresh = Boolean(extraOpts && extraOpts.forceFresh);

  if (reset) {
    abortActiveSearch();
    cancelPendingCardSubtitles();
    cleanupAllCardPreviews();
    S.page = 1;
    S.done = false;
    renderLimit = RENDER_CHUNK;
    refreshSeen.clear();
    S.items = new Map();
    S.itemOrder = [];
    S.sourceStats = new Map();
    S.stream = {
      completed: 0,
      totalSources: S.selectedSources.size,
      total: 0,
      dedupCount: 0,
      intent: null,
      tr: null,
      cached: false,
      elapsedMs: 0,
      errors: [],
    };
    S.reqId++;
    S.loading = false;
    S.streaming = false;
    resetPaginationGuards();
  } else {
    pagination.loadMoreError = false;
    pagination.loadMoreErrorMsg = "";
  }

  if (S.loading || S.done) return;

  if (S.selectedSources.size === 0 && S.view !== "offline") {
    showResultsView();
    renderAllCurrentItems();
    renderFooter();
    return;
  }

  showResultsView();
  S.loading = true;
  S.streaming = S.view !== "offline";
  const reqId = S.reqId;
  const pageNum = S.page;
  const prevSize = S.items.size;

  const videoGrid = $("videoGrid");
  const tgWrap = $("tgListWrap");
  if (reset && videoGrid) {
    hideEmptyState();
    if (tgWrap) tgWrap.style.display = "none";
    videoGrid.style.display = "";
    videoGrid.dataset.skeleton = "1";
    renderShimmerSkeletons(videoGrid, 12);
  }

  updateStreamMeta();
  renderFooter();

  const opts = {
    q: S.q,
    cat: S.category,
    sources: [...S.selectedSources],
    sort: S.sort,
    page: pageNum,
    tgType: S.tgType,
    tgPages: S.tgPages,
    fresh: forceFresh || S.fresh,
    strict: S.strict,
    matchMode: S.matchMode,
    autoTranslate: S.autoTranslate,
    offline: S.view === "offline",
  };

  startSearchRequest(opts, {
    onMeta(meta) {
      if (reqId !== S.reqId || !meta) return;
      if (meta.total_sources != null) S.stream.totalSources = Number(meta.total_sources);
      S.stream.intent = meta.intent || null;
      S.stream.tr = meta.tr || null;
      updateIntentPill(S.stream.intent, S.stream.tr);
      updateStreamMeta();
    },

    onBatch(batch) {
      if (reqId !== S.reqId || !batch) return;
      if (batch.source && batch.stat) {
        S.sourceStats.set(batch.source, batch.stat);
      }
      if (batch.completed != null) S.stream.completed = Number(batch.completed);
      if (batch.total_sources != null) S.stream.totalSources = Number(batch.total_sources);
      if (batch.total != null) S.stream.total = Number(batch.total);
      if (batch.dedup_count != null) S.stream.dedupCount = Number(batch.dedup_count);

      if (Array.isArray(batch.items) && batch.items.length > 0 && !replaceTop) {
        appendStreamedItems(batch.items);
      }
      updateStreamMeta();
      if (isSourcePopoverOpen()) renderSourcePopover();
    },

    onDone(done) {
      if (reqId !== S.reqId) return;
      S.loading = false;
      S.streaming = false;

      if (videoGrid && videoGrid.dataset.skeleton === "1") {
        videoGrid.innerHTML = "";
        delete videoGrid.dataset.skeleton;
      }

      if (done) {
        if (done.stats && typeof done.stats === "object") {
          for (const [src, st] of Object.entries(done.stats)) {
            S.sourceStats.set(src, st);
          }
          if (S.stream.completed < Object.keys(done.stats).length) {
            S.stream.completed = Object.keys(done.stats).length;
          }
        }
        if (done.intent !== undefined) S.stream.intent = done.intent;
        if (done.tr !== undefined) S.stream.tr = done.tr;
        if (done.dedup_count != null) S.stream.dedupCount = Number(done.dedup_count);
        if (done.cached != null) S.stream.cached = Boolean(done.cached);
        if (done.elapsed_ms != null) S.stream.elapsedMs = Number(done.elapsed_ms);
        if (Array.isArray(done.errors)) S.stream.errors = done.errors;

        updateIntentPill(S.stream.intent, S.stream.tr);

        const finalItems = Array.isArray(done.items) ? done.items : null;
        if (finalItems) {
          if (pageNum === 1) {
            const finalMap = new Map();
            const finalOrder = [];
            for (const raw of finalItems) {
              const it = normalizeItem(raw);
              if (!it || finalMap.has(it.uid)) continue;
              finalMap.set(it.uid, it);
              finalOrder.push(it.uid);
            }
            // 若首屏已经渲染出卡片（来自 65% 快源首屏批次），锁定已渲染卡片的顺序防止突然整屏跳变，
            // 仅静默更新卡片元数据，并把后到的慢源新结果按相关度追加在下方。
            const paintedUids = videoGrid
              ? [...videoGrid.querySelectorAll(".vcard[data-uid]")].map((el) => el.dataset.uid).filter(Boolean)
              : [];
            if (paintedUids.length > 0) {
              const mergedOrder = [];
              const seenUid = new Set();
              for (const uid of paintedUids) {
                if (finalMap.has(uid) && !seenUid.has(uid)) {
                  seenUid.add(uid);
                  mergedOrder.push(uid);
                }
              }
              for (const uid of finalOrder) {
                if (!seenUid.has(uid)) {
                  seenUid.add(uid);
                  mergedOrder.push(uid);
                }
              }
              S.items = finalMap;
              S.itemOrder = mergedOrder;
            } else {
              S.items = finalMap;
              S.itemOrder = finalOrder;
            }
            renderAllCurrentItems();
          } else if (replaceTop) {
            // 「换一批」翻到下一页时，把新拉回且未看过的视频打散去重后顶到首屏最前面
            const freshNew = [];
            for (const raw of finalItems) {
              const it = normalizeItem(raw);
              if (!it) continue;
              const existed = S.items.has(it.uid);
              S.items.set(it.uid, it);
              if (!existed && !refreshSeen.has(it.uid)) {
                freshNew.push(it.uid);
              }
            }
            const unseenExisting = S.itemOrder.filter((uid) => !refreshSeen.has(uid) && !freshNew.includes(uid));
            const combinedUnseen = shuffleAndDiversifyUids([...freshNew, ...unseenExisting]);
            if (combinedUnseen.length > 0) {
              const seenTail = S.itemOrder.filter((uid) => !combinedUnseen.includes(uid));
              S.itemOrder = [...combinedUnseen, ...seenTail];
              renderLimit = RENDER_CHUNK;
              renderAllCurrentItems();
              window.scrollTo({ top: 0, behavior: "smooth" });
              showToast(`已换到第 ${pageNum} 页全新视频（+${freshNew.length} 条新结果）`, "ok");
            } else {
              S.done = true;
              // 后端已无更多新页，洗牌重排已有池子确保视觉焕新
              refreshSeen.clear();
              S.itemOrder = shuffleAndDiversifyUids(S.itemOrder);
              renderLimit = RENDER_CHUNK;
              renderAllCurrentItems();
              window.scrollTo({ top: 0, behavior: "smooth" });
              showToast("已看完所有分页，已为你重新洗牌换新顺序");
            }
          } else {
            appendStreamedItems(finalItems);
            if (S.items.size - prevSize === 0) S.done = true;
          }
          if (!finalItems.length) S.done = true;
        } else {
          if (pageNum > 1 && S.items.size - prevSize === 0) S.done = true;
          renderAllCurrentItems();
        }
      } else {
        if (pageNum > 1 && S.items.size - prevSize === 0) S.done = true;
        renderAllCurrentItems();
      }

      if (S.view === "offline" || pageNum >= 20) S.done = true;
      S.page = pageNum + 1;

      if (isSourcePopoverOpen()) renderSourcePopover();
      updateStreamMeta();
      renderFooter();

      const addedCount = S.items.size - prevSize;
      if (S.view === "search" && !S.done && S.items.size > 0 && addedCount > 0) {
        requestAnimationFrame(() => {
          if (reqId !== S.reqId || S.loading || S.streaming || S.done) return;
          maybeLoadMore("post-done");
        });
      } else {
        pagination.pendingLoadWhileBusy = false;
      }
    },

    onError(err) {
      if (reqId !== S.reqId) return;
      S.loading = false;
      S.streaming = false;
      if (videoGrid && videoGrid.dataset.skeleton === "1") {
        videoGrid.innerHTML = "";
        delete videoGrid.dataset.skeleton;
      }
      if (pageNum > 1 && S.items.size > 0) {
        pagination.loadMoreError = true;
        pagination.loadMoreErrorMsg = err?.message || "网络异常";
        updateStreamMeta();
        renderFooter();
        return;
      }
      renderEmptyState("检索连接失败", `无法获取搜索结果：${err?.message || "请确认本地 Prism 服务正在运行"}`, true);
      updateStreamMeta();
      renderFooter();
    },
  });
}

function submitSearch(query, optionalCat) {
  const input = $("q");
  if (typeof query === "string" && input) {
    input.value = query;
  }
  const cleanQ = (input?.value || "").trim();
  updateClearBtn();

  if (optionalCat && optionalCat !== S.category) {
    selectCategory(optionalCat, false);
  }

  if (!cleanQ && S.view !== "offline") {
    showWelcomeView();
    return;
  }

  S.q = cleanQ;
  if (S.view === "welcome") S.view = "search";
  store.pushHist(cleanQ);
  updateDatalist();

  try {
    const u = new URL(location.href);
    if (S.q) u.searchParams.set("q", S.q);
    else u.searchParams.delete("q");
    if (S.category && S.category !== "all") u.searchParams.set("cat", S.category);
    else u.searchParams.delete("cat");
    history.replaceState(null, "", u);
  } catch {}

  runSearch(true);
}

// ---------------- Categories & Quick Filters ----------------

function renderCategoryPills() {
  const wrap = $("catPills");
  if (!wrap) return;
  wrap.innerHTML = "";

  for (const cat of PRIMARY_CATEGORIES) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cat-pill" + (S.category === cat.id ? " on" : "");
    btn.dataset.cat = cat.id;
    btn.textContent = cat.label;
    btn.addEventListener("click", () => selectCategory(cat.id, true));
    wrap.appendChild(btn);
  }
}

function selectCategory(catId, triggerIfActive = true) {
  S.category = catId || "all";
  document.querySelectorAll("#catPills .cat-pill").forEach((el) => {
    el.classList.toggle("on", el.dataset.cat === S.category);
  });

  S.selectedSources.clear();
  if (S.category === "all") {
    for (const s of S.allSources) {
      if (s.enabled !== false) S.selectedSources.add(s.name);
    }
  } else if (S.category === "image") {
    for (const s of S.allSources) {
      if (IMAGE_CAPABLE_SOURCES.has(s.name)) S.selectedSources.add(s.name);
    }
  } else {
    for (const s of S.allSources) {
      if (s.category === S.category) S.selectedSources.add(s.name);
    }
  }

  updateSourceTriggerLabel();
  updateTgToolbarVisibility();
  updateSearchPlaceholder();
  if (isSourcePopoverOpen()) renderSourcePopover();

  if (S.view === "welcome") {
    renderWelcomeCanvas(welcomeHooks);
    return;
  }

  if (triggerIfActive && (S.q || S.view === "offline")) {
    try {
      const u = new URL(location.href);
      if (S.category !== "all") u.searchParams.set("cat", S.category);
      else u.searchParams.delete("cat");
      history.replaceState(null, "", u);
    } catch {}
    runSearch(true);
  }
}

function resetQuickAndLocalFilters() {
  S.quickFilters = { hd1080: false, subZh: false, long10m: false, hasPreview: false };
  S.localFilter = "";
  const lf = $("localFilterInput");
  if (lf) lf.value = "";
  document.querySelectorAll("#quickFilters .qf-pill").forEach((b) => b.classList.remove("on"));
}

function renderTgToolbar() {
  const pillsWrap = $("tgTypePills");
  if (!pillsWrap) return;
  pillsWrap.innerHTML = "";
  for (const opt of TG_TYPE_OPTIONS) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "tg-pill" + (S.tgType === opt.value ? " on" : "");
    btn.dataset.tgtype = opt.value;
    btn.textContent = opt.label;
    btn.addEventListener("click", () => {
      S.tgType = opt.value;
      pillsWrap.querySelectorAll(".tg-pill").forEach((x) => x.classList.toggle("on", x === btn));
      if (S.view !== "welcome" && S.q) runSearch(true);
    });
    pillsWrap.appendChild(btn);
  }
}

// ---------------- Favorites Logic ----------------

async function reloadFavs() {
  try {
    const d = await fetchFavs();
    const list = (d.items || []).map((x) => normalizeItem(x)).filter(Boolean);
    S.favItems = list;
    S.favs = new Set(list.map((i) => i.uid));
    updateFavBadge();
  } catch {}
}

async function handleToggleFav(it) {
  if (!it || !it.uid) return;
  const uid = it.uid;
  try {
    if (S.favs.has(uid)) {
      await removeFav(uid);
      S.favs.delete(uid);
      S.favItems = S.favItems.filter((x) => x.uid !== uid);
      syncCardFavState(uid, false);
      syncPlayerFavState(uid, false);
      syncLightboxFavState(uid, false);
      refreshDetailFav(uid);
      renderFavsList($("favDrawerSearch")?.value.trim() || "");
      updateFavBadge();
      if (S.view === "welcome") renderWelcomeCanvas(welcomeHooks);
      showToast("已取消收藏");
    } else {
      const ok = await addFav(uid);
      if (ok) {
        S.favs.add(uid);
        S.favItems = [it, ...S.favItems.filter((x) => x.uid !== uid)];
        syncCardFavState(uid, true);
        syncPlayerFavState(uid, true);
        syncLightboxFavState(uid, true);
        refreshDetailFav(uid);
        renderFavsList($("favDrawerSearch")?.value.trim() || "");
        updateFavBadge();
        if (S.view === "welcome") renderWelcomeCanvas(welcomeHooks);
        showToast("已加入我的收藏", "ok");
      } else {
        showToast("收藏失败，条目未落库", "err");
      }
    }
  } catch {
    showToast("收藏请求失败", "err");
  }
}

// ---------------- Welcome Hooks ----------------

const welcomeHooks = {
  onSearchQuery: (q, cat) => submitSearch(q, cat),
  onOpenFavs: () => openFavsDrawer(),
  onOpenTgModal: () => openTgModal(),
  onSelectCategory: (cat) => {
    selectCategory(cat, false);
    $("q")?.focus();
  },
  onToggleOffline: () => toggleOfflineMode(),
  onHistUpdated: () => updateDatalist(),
};

function toggleOfflineMode() {
  if (S.view === "offline") {
    if (S.q) {
      S.view = "search";
      updateOfflineBtn();
      runSearch(true);
    } else {
      showWelcomeView();
    }
  } else {
    S.q = ($("q")?.value || "").trim();
    S.view = "offline";
    updateOfflineBtn();
    runSearch(true);
  }
}

// ---------------- Bootstrap ----------------

async function bootstrap() {
  // Inject static SVG icons into header shell
  const brandLogoSlot = $("brandLogoSlot");
  if (brandLogoSlot) brandLogoSlot.innerHTML = PRISM_LOGO_SVG;

  const iconSlots = [
    ["searchIconSlot", "search", "icon icon-sm"],
    ["clearIconSlot", "x", "icon icon-sm"],
    ["trIconSlot", "languages", "icon icon-sm"],
    ["refreshBtnIconSlot", "refresh", "icon icon-sm"],
    ["sortChevronSlot", "chevronDown", "icon icon-sm"],
    ["tgBtnIconSlot", "send", "icon icon-sm"],
    ["favBtnIconSlot", "star", "icon icon-sm"],
    ["offlineBtnIconSlot", "database", "icon icon-sm"],
    ["cfgBtnIconSlot", "settings", "icon icon-sm"],
    ["srcFilterIconSlot", "sliders", "icon icon-sm"],
    ["inlineFilterIconSlot", "filter", "icon icon-sm"],
    ["tgJumpIconSlot", "send", "icon icon-sm"],
    ["detailCloseIconSlot", "x", "icon icon-sm"],
    ["favsCloseIconSlot", "x", "icon icon-sm"],
    ["tgModalCloseIconSlot", "x", "icon icon-sm"],
    ["cfgModalCloseIconSlot", "x", "icon icon-sm"],
  ];
  for (const [id, name, cls] of iconSlots) {
    const el = $(id);
    if (el) el.innerHTML = icon(name, cls);
  }

  renderCategoryPills();
  renderTgToolbar();
  updateTranslateCapsule();
  updateTagModeCapsule();
  updateDatalist();

  // Initialize sub-modules
  initDrawers({
    onToggleFav: (it) => handleToggleFav(it),
    onOpenPlayer: (it, startSource) => openPlayer(it, startSource),
    onOpenImageViewer: (it, idx) => openImageViewer(it, idx),
    onSearchQuery: (q) => submitSearch(q),
    onReloadFavs: () => reloadFavs(),
    onToast: (msg, kind) => showToast(msg, kind),
  });

  initLightbox({
    onToggleFav: (it) => handleToggleFav(it),
  });

  initPlayer({
    onToggleFav: (it) => handleToggleFav(it),
    onToast: (msg, kind) => showToast(msg, kind),
    onBeforeOpen: () => cleanupAllCardPreviews(),
    onOpenSubtitleSettings: () => openCfgModal({ focusSubtitles: true }),
  });

  initSourcePopover({
    onSourcesChanged: () => {
      if (S.view === "welcome") {
        renderWelcomeCanvas(welcomeHooks);
      } else if (S.q || S.view === "offline") {
        runSearch(true);
      }
    },
    onToast: (msg, kind) => showToast(msg, kind),
  });

  initModals({
    onSearchQuery: (q) => submitSearch(q),
    onToast: (msg, kind) => showToast(msg, kind),
    onSubtitleConfigSaved: (cfg) => onSubtitleConfigSaved(cfg),
  });

  // Load backend sources + favorites
  try {
    const d = await fetchSources();
    S.allSources = d.sources || [];
    S.sourceMap = new Map(S.allSources.map((s) => [s.name, s]));
    S.categories = d.categories || [];
    updateTgUI(d.tg || {});
    // Non-blocking background refresh of live TG login status (sources returns cached status)
    fetchTgStatus()
      .then((tg) => {
        if (tg && typeof tg === "object") {
          updateTgUI(tg);
          if (S.view === "welcome") renderWelcomeCanvas(welcomeHooks);
          if (isSourcePopoverOpen()) renderSourcePopover();
        }
      })
      .catch(() => {});
  } catch {
    showToast("无法连接本地 Prism 服务，请确认后端已启动", "err");
  }

  await reloadFavs();

  // Wire header controls
  $("brandHome")?.addEventListener("click", () => {
    const qInput = $("q");
    if (qInput) qInput.value = "";
    updateClearBtn();
    resetQuickAndLocalFilters();
    selectCategory("all", false);
    showWelcomeView();
  });

  $("searchForm")?.addEventListener("submit", (e) => {
    e.preventDefault();
    submitSearch();
  });

  $("q")?.addEventListener("input", updateClearBtn);
  $("clearQueryBtn")?.addEventListener("click", () => {
    const qInput = $("q");
    if (qInput) {
      qInput.value = "";
      qInput.focus();
    }
    updateClearBtn();
    if (S.view !== "welcome") showWelcomeView();
  });

  $("tagModeCapsule")?.addEventListener("click", () => {
    const order = ["smart", "tags", "title"];
    S.matchMode = order[(order.indexOf(S.matchMode) + 1) % order.length];
    store.setMatchMode(S.matchMode);
    updateTagModeCapsule();
    const tips = {
      smart: "已切到「含标签」模式：标题 + 各站原生标签页并行检索",
      tags: "已切到「纯标签」模式：优先直搜各站原生 Tag 页",
      title: "已切到「仅标题」模式：严格按标题文字匹配",
    };
    showToast(tips[S.matchMode]);
    if (S.view === "search" && S.q) runSearch(true);
  });

  $("trCapsule")?.addEventListener("click", () => {
    S.autoTranslate = !S.autoTranslate;
    store.setAutoTranslate(S.autoTranslate);
    updateTranslateCapsule();
    if (S.view !== "welcome" && S.q) runSearch(true);
  });

  $("sortSelect")?.addEventListener("change", (e) => {
    S.sort = e.target.value || "relevance";
    if (S.view !== "welcome" && (S.q || S.view === "offline")) runSearch(true);
  });

  $("refreshSearchBtn")?.addEventListener("click", () => {
    const btn = $("refreshSearchBtn");
    const qInputVal = ($("q")?.value || "").trim();
    const targetQ = qInputVal || S.q;
    if (!targetQ && S.view !== "offline") {
      showToast("请先输入关键词再换一批");
      $("q")?.focus();
      return;
    }
    if (btn) {
      btn.classList.add("is-spinning");
      setTimeout(() => btn.classList.remove("is-spinning"), 650);
    }
    // 若用户修改了输入框关键词，按新词发起搜索
    if (S.view === "welcome" || (qInputVal && qInputVal !== S.q && S.view !== "offline")) {
      submitSearch(targetQ);
      return;
    }
    if (S.loading || S.streaming) {
      showToast("正在检索中，请稍候…");
      return;
    }

    // 把当前屏幕上已展示的卡片记入 refreshSeen，下次绝不重复排在最前
    for (const el of document.querySelectorAll("#videoGrid .vcard[data-uid], #tgList [data-uid]")) {
      if (el.dataset.uid) refreshSeen.add(el.dataset.uid);
    }

    // 找出当前内存中符合筛选条件且还没看过的条目
    const unseenVisible = [];
    for (const uid of S.itemOrder) {
      if (refreshSeen.has(uid)) continue;
      const it = S.items.get(uid);
      if (it && matchesClientFilters(it)) unseenVisible.push(uid);
    }

    // 优先 0ms 秒换内存中未看过的新视频（按高/中/低相关度分层 + 多源交错洗牌）
    if (unseenVisible.length >= 16 || (unseenVisible.length > 0 && (S.done || S.view === "offline"))) {
      const picked = shuffleAndDiversifyUids(unseenVisible);
      const pickedSet = new Set(picked);
      const rest = S.itemOrder.filter((uid) => !pickedSet.has(uid));
      S.itemOrder = [...picked, ...rest];
      renderLimit = RENDER_CHUNK;
      renderAllCurrentItems();
      renderFooter();
      window.scrollTo({ top: 0, behavior: "smooth" });
      const remain = Math.max(0, picked.length - RENDER_CHUNK);
      showToast(
        remain > 0
          ? `已为你换一批全新视频（还有 ${remain} 条未看）`
          : `已为你换一批全新视频（${picked.length} 条）`,
        "ok"
      );
      return;
    }

    // 内存中未看条目不足且后端还有下一页：自动拉取下一页（page=2,3,4...）的新视频顶到首屏
    if (S.view === "search" && !S.done) {
      showToast(`正在拉取第 ${S.page} 页全新视频…`);
      runSearch(false, { replaceTop: true, forceFresh: true });
      return;
    }

    // 所有结果已全部轮播完：清空已看记录并重新分层多源洗牌
    refreshSeen.clear();
    S.itemOrder = shuffleAndDiversifyUids(S.itemOrder);
    renderLimit = RENDER_CHUNK;
    renderAllCurrentItems();
    renderFooter();
    window.scrollTo({ top: 0, behavior: "smooth" });
    showToast("已轮播完本词全部结果，已为你重新随机换一批");
  });

  $("tgBtn")?.addEventListener("click", openTgModal);
  $("favBtn")?.addEventListener("click", openFavsDrawer);
  $("offlineBtn")?.addEventListener("click", toggleOfflineMode);
  $("cfgBtn")?.addEventListener("click", openCfgModal);

  $("tgPagesSelect")?.addEventListener("change", (e) => {
    S.tgPages = Number(e.target.value) || 1;
    if (S.view !== "welcome" && S.q) runSearch(true);
  });

  // 每日大赛 / 51爆料 / Jable 可见应用内浏览窗口快捷入口
  $("mrdsOpenMrds")?.addEventListener("click", () => {
    const kw = ($("q")?.value || "").trim();
    const u = kw ? `https://www.mrds66.com/search/${encodeURIComponent(kw)}/` : "https://www.mrds66.com/";
    openInAppBrowser(u, kw ? `每日大赛 · ${kw}` : "每日大赛");
  });
  $("mrdsOpen51")?.addEventListener("click", () => {
    const kw = ($("q")?.value || "").trim();
    const u = kw ? `https://www.51baoliao01.com/search/${encodeURIComponent(kw)}/` : "https://www.51baoliao01.com/";
    openInAppBrowser(u, kw ? `51爆料网 · ${kw}` : "51爆料网");
  });
  $("mrdsOpenJable")?.addEventListener("click", () => {
    const kw = ($("q")?.value || "").trim();
    const u = kw ? `https://jable.tv/search/${encodeURIComponent(kw)}/` : "https://jable.tv/";
    openInAppBrowser(u, kw ? `Jable · ${kw}` : "Jable");
  });
  $("mrdsOpenOffline")?.addEventListener("click", () => {
    if (S.view !== "offline") toggleOfflineMode();
    else runSearch(true);
  });

  // 接收应用内浏览窗口或 Chrome 扩展同步过来的条目与播放指令
  let lastImportSeq = 0;
  const handleImportEvent = (ev) => {
    if (!ev || !ev.seq || ev.seq <= lastImportSeq) return;
    lastImportSeq = ev.seq;
    reloadFavs();
    if (ev.play_item) {
      const norm = normalizeItem(ev.play_item);
      if (norm) {
        S.items.set(norm.uid, norm);
        openPlayer(norm);
        return;
      }
    }
    const label = ev.site_label || "网页";
    showToast(`已从「${label}」同步 ${ev.count || 0} 条到本地离线索引`, "ok");
    if (S.view === "offline") runSearch(true);
  };
  window.__prismOnImportEvent = handleImportEvent;
  fetchImportEvents().then((ev) => {
    if (ev && ev.seq) lastImportSeq = ev.seq;
  }).catch(() => {});
  window.addEventListener("focus", () => {
    fetchImportEvents().then(handleImportEvent).catch(() => {});
  });

  $("tgDirectJump")?.addEventListener("click", (e) => {
    const kw = ($("q")?.value || "").trim();
    if (kw && navigator.clipboard) {
      navigator.clipboard.writeText(kw).catch(() => {});
      showToast(`已复制「${kw}」并唤起纸飞机`);
    }
    if (window.pywebview) {
      e.preventDefault();
      openExternal(e.currentTarget.href);
    }
  });

  // Quick condition capsules (1080P+ / 中文字幕 / 10分钟+ / 有预览)
  document.querySelectorAll("#quickFilters .qf-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.qf;
      if (!key || !(key in S.quickFilters)) return;
      S.quickFilters[key] = !S.quickFilters[key];
      btn.classList.toggle("on", S.quickFilters[key]);
      renderLimit = RENDER_CHUNK;
      if (S.view !== "welcome") {
        renderAllCurrentItems();
        renderFooter();
      }
    });
  });

  $("localFilterInput")?.addEventListener("input", (e) => {
    S.localFilter = e.target.value.trim();
    renderLimit = RENDER_CHUNK;
    if (S.view !== "welcome") {
      renderAllCurrentItems();
      renderFooter();
    }
  });

  // Interactive Load More Button & Triple-Trigger Infinite Scroll
  $("loadMoreBtn")?.addEventListener("click", () => {
    if (S.loading || S.streaming) return;
    if (revealNextChunkIfBuffered()) return;
    if (S.view !== "search" || S.done) return;
    pagination.pendingLoadWhileBusy = false;
    pagination.loadMoreError = false;
    pagination.loadMoreErrorMsg = "";
    pagination.lastTriggerAt = Date.now();
    runSearch(false);
  });

  const sentinel = $("sentinel");
  if (sentinel && "IntersectionObserver" in window) {
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            maybeLoadMore("observer");
          }
        }
      },
      { rootMargin: `${LOAD_MORE_MARGIN_PX}px 0px` }
    );
    io.observe(sentinel);
  }

  // Fallback triggers bound to the real viewport scroll container (window / document.scrollingElement)
  window.addEventListener(
    "scroll",
    () => {
      const y = window.scrollY || document.documentElement.scrollTop || 0;
      const scrolledDown = y > pagination.lastScrollY + 4;
      pagination.lastScrollY = y;
      if (
        scrolledDown &&
        S.view === "search" &&
        S.items.size > 0 &&
        !S.done &&
        (S.loading || S.streaming) &&
        isSentinelNearViewport(LOAD_MORE_MARGIN_PX)
      ) {
        pagination.pendingLoadWhileBusy = true;
      }
      scheduleThrottledLoadMore("scroll");
    },
    { passive: true }
  );

  window.addEventListener(
    "resize",
    () => {
      scheduleThrottledLoadMore("resize");
    },
    { passive: true }
  );

  // Also respond when user wheels down on short/non-scrollable pages
  window.addEventListener(
    "wheel",
    (e) => {
      if (e.deltaY > 0 && S.view === "search" && S.items.size > 0 && !S.done) {
        if (S.loading || S.streaming) {
          if (isSentinelNearViewport(LOAD_MORE_MARGIN_PX)) {
            pagination.pendingLoadWhileBusy = true;
          }
        } else {
          scheduleThrottledLoadMore("wheel");
        }
      }
    },
    { passive: true }
  );

  // Global keyboard shortcuts (Ctrl+K / / / Esc)
  document.addEventListener("keydown", (e) => {
    if (isLightboxOpen()) return;
    if (e.key === "Escape" && closeTopModal()) return;
    if (isPlayerOpen()) return;
    if (e.key === "Escape") {
      if (isDrawerOpen()) {
        closeAllDrawers();
        return;
      }
      if (isSourcePopoverOpen()) {
        closeSourcePopover();
        return;
      }
      if (document.activeElement === $("q")) $("q").blur();
      return;
    }

    const activeTag = (document.activeElement?.tagName || "").toLowerCase();
    const typing = activeTag === "input" || activeTag === "textarea" || activeTag === "select";
    if ((e.key === "/" && !typing) || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k")) {
      e.preventDefault();
      const qInput = $("q");
      if (qInput) {
        qInput.focus();
        qInput.select();
      }
    }
  });

  // Apply URL query parameters (?q=...&cat=...) from browser extension / deep links
  const usp = new URLSearchParams(location.search);
  const initCat = usp.get("cat") || "all";
  const validCat = initCat in CATEGORY_LABELS ? initCat : "all";
  selectCategory(validCat, false);

  const initQ = (usp.get("q") || "").trim();
  if (initQ) {
    const qInput = $("q");
    if (qInput) qInput.value = initQ;
    updateClearBtn();
    submitSearch(initQ);
  } else {
    // Empty query: show minimalist Warm Obsidian Welcome Canvas (no blind-scan!)
    showWelcomeView();
  }
}

bootstrap();
