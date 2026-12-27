// Right Slide-Over Detail Drawer & Favorites Drawer

import { COVER_FALLBACK_URI, icon } from "./icons.js";
import { S, esc, fmtDate, fmtDur, fmtNum, getImageGallery, isImageItem } from "./state.js";
import { openExternal, translateText } from "./api.js";

function canDesktopPlay(it) {
  if (!it) return false;
  if (isImageItem(it)) return false;
  const hasHttpUrl = Boolean(it.url && /^https?:\/\//i.test(it.url));
  const isPureTgText = it.category === "telegram" && !it.thumb_resolved && !it.embed && !it.preview_resolved;
  if (isPureTgText) return false;
  return Boolean(hasHttpUrl || it.embed || it.preview_resolved);
}

let hooksRef = {};
let activeDrawer = null; // "detail" | "favs" | null

export function initDrawers(hooks) {
  hooksRef = hooks || {};
  const backdrop = document.getElementById("drawerBackdrop");
  backdrop?.addEventListener("click", closeAllDrawers);
  document.getElementById("detailDrawerClose")?.addEventListener("click", closeAllDrawers);
  document.getElementById("favsDrawerClose")?.addEventListener("click", closeAllDrawers);

  const favSearch = document.getElementById("favDrawerSearch");
  favSearch?.addEventListener("input", () => renderFavsList(favSearch.value.trim()));
}

export function isDrawerOpen() {
  return activeDrawer !== null;
}

export function closeAllDrawers() {
  activeDrawer = null;
  S.activeDetailUid = null;
  document.getElementById("drawerBackdrop")?.classList.remove("open");
  document.getElementById("detailDrawer")?.classList.remove("open");
  document.getElementById("favsDrawer")?.classList.remove("open");
  document.getElementById("favBtn")?.classList.remove("active");
  if (!document.querySelector(".modal-bg.open")) {
    document.body.classList.remove("no-scroll");
  }
}

async function copyLink(url) {
  if (!url) return;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(url);
    } else {
      const ta = document.createElement("textarea");
      ta.value = url;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    hooksRef.onToast?.("已复制链接到剪贴板", "ok");
  } catch {
    hooksRef.onToast?.("复制失败，请手动打开", "err");
  }
}

export function openDetailDrawer(it) {
  if (!it) return;
  document.getElementById("favsDrawer")?.classList.remove("open");
  document.getElementById("favBtn")?.classList.remove("active");

  activeDrawer = "detail";
  S.activeDetailUid = it.uid;
  renderDetailContent(it);

  document.getElementById("drawerBackdrop")?.classList.add("open");
  document.getElementById("detailDrawer")?.classList.add("open");
  document.body.classList.add("no-scroll");
}

export function refreshDetailFav(uid) {
  if (activeDrawer !== "detail" || S.activeDetailUid !== uid) return;
  const it = S.items.get(uid) || S.favItems.find((x) => x.uid === uid);
  if (it) renderDetailContent(it);
}

function renderDetailContent(it) {
  const body = document.getElementById("detailDrawerBody");
  if (!body) return;

  const isFav = S.favs.has(it.uid);
  const isImg = isImageItem(it);
  const gallery = isImg ? getImageGallery(it) : [];
  const imgSrc = it.thumb_resolved || COVER_FALLBACK_URI;
  const playable = canDesktopPlay(it);
  const dur = isImg ? "" : fmtDur(it.duration);
  const views = it.views != null ? fmtNum(it.views) : "";
  const dateStr = fmtDate(it.created);
  const cachedZh = S.translatedTitles.get(it.uid) || "";
  const alts = it.alternatives || [];
  const hasScore = it.rel_score != null || Boolean(it.match_reason);

  const kvItems = [
    { k: "来源站点", v: it.source_name || it.source || "—" },
    {
      k: isImg ? "类型 / 分辨率" : "画质 / 字幕",
      v: isImg
        ? [gallery.length > 1 ? `图集 (${gallery.length} 张)` : "图片", it.width && it.height ? `${it.width}×${it.height}` : ""].filter(Boolean).join(" · ")
        : [it.quality || "默认", it.sub_zh ? "中文字幕" : ""].filter(Boolean).join(" · "),
    },
  ];
  if (dur) kvItems.push({ k: "时长", v: dur });
  if (views) kvItems.push({ k: it.category === "telegram" ? "浏览 / 订阅" : "播放量", v: views });
  if (it.author) kvItems.push({ k: "作者 / 频道", v: it.author });
  if (dateStr) kvItems.push({ k: "发布日期", v: dateStr });

  body.innerHTML = `
    <div class="detail-hero">
      ${it.thumb_resolved ? `<div class="detail-glow" style="background-image:url('${esc(it.thumb_resolved)}')"></div>` : ""}
      <div class="detail-cover-wrap">
        <img id="detailCoverImg" referrerpolicy="no-referrer" src="${esc(imgSrc)}" alt="">
        ${
          playable
            ? `<button type="button" class="detail-play-overlay" id="detailPlayBtn" title="桌面内置影院播放">
                <span class="detail-play-circle">${icon("play", "icon icon-lg")}</span>
              </button>`
            : isImg && gallery.length > 0
            ? `<button type="button" class="detail-play-overlay" id="detailViewImgBtn" title="打开大图 / 图集浏览器">
                <span class="detail-play-circle">${icon("image", "icon icon-lg")}</span>
              </button>`
            : ""
        }
      </div>
    </div>

    <div class="detail-title-block">
      <div class="detail-title-tabs">
        <button type="button" class="dtab on" data-mode="orig">原标题</button>
        <button type="button" class="dtab" data-mode="zh">${cachedZh ? "中文译文" : "译为中文"}</button>
      </div>
      <h2 class="detail-title-text" id="detailTitleText">${esc(it.title || "(无标题)")}</h2>
      ${it.snippet ? `<p class="detail-snippet">${esc(it.snippet)}</p>` : ""}
    </div>

    <div class="detail-actions">
      ${
        playable
          ? `<button type="button" class="btn-primary" id="detailPlayBtn2">
              ${icon("play", "icon icon-sm")}
              <span>桌面内置播放</span>
            </button>
            <button type="button" class="btn-secondary" id="detailOpenBtn">
              ${icon(it.tg_url && !it.url ? "send" : "externalLink", "icon icon-sm")}
              <span>${it.tg_url && !it.url ? "纸飞机直达" : "外部浏览器打开"}</span>
            </button>`
          : isImg && gallery.length > 0
          ? `<button type="button" class="btn-primary" id="detailViewImgBtn2">
              ${icon("image", "icon icon-sm")}
              <span>${gallery.length > 1 ? `浏览图集 (${gallery.length}张)` : "查看大图"}</span>
            </button>
            <button type="button" class="btn-secondary" id="detailOpenBtn">
              ${icon(it.tg_url && !it.url ? "send" : "externalLink", "icon icon-sm")}
              <span>${it.tg_url && !it.url ? "纸飞机直达" : "外部浏览器打开"}</span>
            </button>`
          : `<button type="button" class="btn-primary" id="detailOpenBtn">
              ${icon(it.tg_url ? "send" : "externalLink", "icon icon-sm")}
              <span>${it.tg_url ? "纸飞机直达" : "外部浏览器打开"}</span>
            </button>`
      }
      <button type="button" class="btn-secondary${isFav ? " on" : ""}" id="detailFavBtn">
        ${icon(isFav ? "starFilled" : "star", "icon icon-sm")}
        <span>${isFav ? "已收藏" : "加入收藏"}</span>
      </button>
      <button type="button" class="btn-secondary" id="detailCopyBtn">
        ${icon("copy", "icon icon-sm")}
        <span>复制链接</span>
      </button>
      ${
        it.tg_url && it.url
          ? `<button type="button" class="btn-secondary" id="detailTgBtn">${icon("send", "icon icon-sm")}<span>纸飞机直达</span></button>`
          : !playable && it.author
          ? `<button type="button" class="btn-secondary" id="detailSearchAuthorBtn">${icon("search", "icon icon-sm")}<span>搜同作者</span></button>`
          : ""
      }
    </div>

    ${
      isImg && gallery.length > 1
        ? `
      <div class="alts-section">
        <div class="alts-head">
          <span>图集预览 (${gallery.length} 张)</span>
          <span style="font-size:11px;color:var(--text-muted)">点击任意图片放大浏览</span>
        </div>
        <div class="detail-gallery-strip">
          ${gallery
            .slice(0, 16)
            .map(
              (u, i) => `
            <button type="button" class="detail-gal-thumb" data-gal-idx="${i}" title="查看第 ${i + 1} 张">
              <img loading="lazy" referrerpolicy="no-referrer" src="${esc(u)}" alt="">
            </button>`
            )
            .join("")}
        </div>
      </div>`
        : ""
    }

    ${
      hasScore
        ? `
      <div class="detail-score-card">
        <div class="detail-score-top">
          <span class="detail-score-val">${icon("sparkles", "icon icon-sm")} 相关度 ${it.rel_score != null ? it.rel_score + "%" : "高匹配"}</span>
          <span style="font-size:11px;color:var(--text-muted)">智能去重与匹配分析</span>
        </div>
        ${it.rel_score != null ? `<div class="detail-score-bar"><span style="width:${Math.min(100, Math.max(4, it.rel_score))}%"></span></div>` : ""}
        ${it.match_reason ? `<div class="detail-reason">${esc(it.match_reason)}</div>` : ""}
      </div>`
        : ""
    }

    ${
      alts.length > 0
        ? `
      <div class="alts-section">
        <div class="alts-head">
          <span>同片多源直达 (${alts.length})</span>
          <span style="font-size:11px;color:var(--text-muted)">已自动折叠重复条目</span>
        </div>
        ${alts
          .map((alt, idx) => {
            const altDur = fmtDur(alt.duration);
            const badges = [];
            if (alt.quality) badges.push(`<span class="alt-badge">${esc(alt.quality)}</span>`);
            if (alt.sub_zh) badges.push(`<span class="alt-badge">中字</span>`);
            if (altDur) badges.push(`<span>${esc(altDur)}</span>`);
            return `
              <div class="alt-item">
                <div class="alt-info">
                  <div class="alt-src">${esc(alt.source_name || alt.source)}</div>
                  <div class="alt-meta">${badges.join("") || "<span>备用来源</span>"}</div>
                </div>
                <div class="alt-actions">
                  ${
                    alt.url && /^https?:\/\//i.test(alt.url)
                      ? `<button type="button" class="alt-go alt-play" data-alt-play-idx="${idx}" title="在内置播放器中切至此源播放">
                          ${icon("play", "icon icon-sm")}
                          <span>播放</span>
                        </button>`
                      : ""
                  }
                  <button type="button" class="alt-go" data-alt-idx="${idx}">
                    <span>${alt.tg_link ? "TG直达" : "外部"}</span>
                    ${icon("arrowUpRight", "icon icon-sm")}
                  </button>
                </div>
              </div>`;
          })
          .join("")}
      </div>`
        : ""
    }

    <div class="detail-kv-grid">
      ${kvItems
        .map(
          (kv) => `
        <div class="detail-kv">
          <div class="detail-kv-k">${esc(kv.k)}</div>
          <div class="detail-kv-v" title="${esc(kv.v)}">${esc(kv.v)}</div>
        </div>`
        )
        .join("")}
    </div>

    ${
      (it.tags || []).length > 0
        ? `
      <div class="alts-section">
        <div class="alts-head"><span>相关标签</span></div>
        <div class="detail-tags">
          ${it.tags
            .slice(0, 14)
            .map((t) => `<button type="button" class="detail-tag" data-tag="${esc(t)}">${esc(t)}</button>`)
            .join("")}
        </div>
      </div>`
        : ""
    }
  `;

  // Cover error fallback with multi-source mirrors
  const img = body.querySelector("#detailCoverImg");
  const fallbacks = Array.isArray(it.thumb_fallbacks) ? it.thumb_fallbacks : [];
  let fbIdx = 0;
  img?.addEventListener("error", () => {
    if (fbIdx < fallbacks.length) {
      img.src = fallbacks[fbIdx++];
      return;
    }
    if (img.dataset.fbDone) return;
    img.dataset.fbDone = "1";
    img.src = COVER_FALLBACK_URI;
  });

  // Dual title toggle (original / translated Chinese)
  const titleEl = body.querySelector("#detailTitleText");
  const tabs = [...body.querySelectorAll(".dtab")];
  tabs.forEach((tab) => {
    tab.addEventListener("click", async () => {
      const mode = tab.dataset.mode;
      if (mode === "orig") {
        tabs.forEach((x) => x.classList.toggle("on", x === tab));
        titleEl.textContent = it.title || "(无标题)";
        return;
      }
      let zh = S.translatedTitles.get(it.uid);
      if (!zh) {
        tab.textContent = "翻译中…";
        try {
          const d = await translateText(it.title || "", "zh-CN");
          zh = d && d.translated ? d.translated : "";
          if (zh) S.translatedTitles.set(it.uid, zh);
        } catch {
          hooksRef.onToast?.("翻译失败", "err");
        }
      }
      if (zh) {
        tab.textContent = "中文译文";
        tabs.forEach((x) => x.classList.toggle("on", x === tab));
        titleEl.textContent = zh;
      } else {
        tab.textContent = "译为中文";
      }
    });
  });

  // Action buttons
  body.querySelector("#detailOpenBtn")?.addEventListener("click", () => {
    openExternal(playable ? it.url || it.tg_url : it.tg_url || it.url);
  });
  body.querySelector("#detailTgBtn")?.addEventListener("click", () => {
    openExternal(it.tg_url);
  });
  body.querySelector("#detailFavBtn")?.addEventListener("click", () => {
    hooksRef.onToggleFav?.(it);
  });
  body.querySelector("#detailCopyBtn")?.addEventListener("click", () => {
    copyLink(it.url || it.tg_url);
  });
  body.querySelector("#detailPlayBtn")?.addEventListener("click", () => {
    hooksRef.onOpenPlayer?.(it);
  });
  body.querySelector("#detailPlayBtn2")?.addEventListener("click", () => {
    hooksRef.onOpenPlayer?.(it);
  });
  body.querySelector("#detailViewImgBtn")?.addEventListener("click", () => {
    hooksRef.onOpenImageViewer?.(it, 0);
  });
  body.querySelector("#detailViewImgBtn2")?.addEventListener("click", () => {
    hooksRef.onOpenImageViewer?.(it, 0);
  });
  body.querySelectorAll(".detail-gal-thumb").forEach((btn) => {
    btn.addEventListener("click", () => {
      hooksRef.onOpenImageViewer?.(it, Number(btn.dataset.galIdx) || 0);
    });
  });
  body.querySelector("#detailSearchAuthorBtn")?.addEventListener("click", () => {
    if (!it.author) return;
    closeAllDrawers();
    hooksRef.onSearchQuery?.(it.author);
  });

  // Alternative source direct play / external launch
  body.querySelectorAll(".alt-play").forEach((btn) => {
    btn.addEventListener("click", () => {
      const alt = alts[Number(btn.dataset.altPlayIdx)];
      if (alt && alt.url) hooksRef.onOpenPlayer?.(it, alt.url);
    });
  });
  body.querySelectorAll(".alt-go[data-alt-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const alt = alts[Number(btn.dataset.altIdx)];
      if (alt) openExternal(alt.tg_link || alt.url);
    });
  });

  // Tag click -> search tag
  body.querySelectorAll(".detail-tag").forEach((btn) => {
    btn.addEventListener("click", () => {
      const kw = btn.dataset.tag;
      if (!kw) return;
      closeAllDrawers();
      hooksRef.onSearchQuery?.(kw);
    });
  });
}

// ---------------- Favorites Drawer ----------------

export async function openFavsDrawer() {
  document.getElementById("detailDrawer")?.classList.remove("open");
  S.activeDetailUid = null;

  activeDrawer = "favs";
  document.getElementById("drawerBackdrop")?.classList.add("open");
  document.getElementById("favsDrawer")?.classList.add("open");
  document.getElementById("favBtn")?.classList.add("active");
  document.body.classList.add("no-scroll");

  const searchInput = document.getElementById("favDrawerSearch");
  if (searchInput) searchInput.value = "";

  await hooksRef.onReloadFavs?.();
  renderFavsList("");
}

export function renderFavsList(filterKw = "") {
  const list = document.getElementById("favsDrawerList");
  const countBadge = document.getElementById("favsDrawerCount");
  if (countBadge) countBadge.textContent = String(S.favItems.length);
  if (!list) return;

  const kw = (filterKw || "").toLowerCase();
  const filtered = kw
    ? S.favItems.filter((it) =>
        `${it.title || ""} ${it.author || ""} ${it.source_name || ""} ${(it.tags || []).join(" ")}`.toLowerCase().includes(kw)
      )
    : S.favItems;

  if (!filtered.length) {
    list.innerHTML = `
      <div class="empty-state" style="margin:24px 0;padding:24px 14px">
        <div class="empty-state-ico">${icon("star", "icon")}</div>
        <h3>${S.favItems.length ? "未找到匹配的收藏" : "还没有收藏内容"}</h3>
        <p>${S.favItems.length ? "尝试换一个关键词筛选收藏夹。" : "在任意视频卡片悬停点击星标，或在详情抽屉中点击收藏即可保存。"}</p>
      </div>`;
    return;
  }

  list.innerHTML = "";
  const frag = document.createDocumentFragment();
  for (const it of filtered) {
    const el = document.createElement("div");
    el.className = "fav-item";
    const imgSrc = it.thumb_resolved || COVER_FALLBACK_URI;
    const dur = fmtDur(it.duration);
    el.innerHTML = `
      <div class="fav-thumb">
        <img loading="lazy" referrerpolicy="no-referrer" src="${esc(imgSrc)}" alt="">
      </div>
      <div class="fav-info">
        <div class="fav-title" title="${esc(it.title)}">${esc(it.title || "(无标题)")}</div>
        <div class="fav-meta">
          <span>${esc(it.source_name || it.source)}${dur ? " · " + esc(dur) : ""}</span>
          <button type="button" class="fav-del" title="移除收藏">${icon("trash", "icon icon-sm")}</button>
        </div>
      </div>
    `;

    const img = el.querySelector("img");
    img.addEventListener("error", () => {
      if (img.dataset.fbDone) return;
      img.dataset.fbDone = "1";
      img.src = COVER_FALLBACK_URI;
    });

    el.querySelector(".fav-del").addEventListener("click", (e) => {
      e.stopPropagation();
      hooksRef.onToggleFav?.(it);
    });

    el.addEventListener("click", () => {
      openDetailDrawer(it);
    });

    frag.appendChild(el);
  }
  list.appendChild(frag);
}
