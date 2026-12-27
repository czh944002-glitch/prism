// Built-In Warm Obsidian Image & Multi-Attachment Gallery Lightbox Viewer

import { COVER_FALLBACK_URI, icon } from "./icons.js";
import { S, esc, getImageGallery } from "./state.js";
import { openExternal } from "./api.js";

let hooksRef = {};
let activeItem = null;
let gallery = [];
let currentIdx = 0;
let zoomed = false;
let open = false;

const $ = (id) => document.getElementById(id);

export function initLightbox(hooks) {
  hooksRef = hooks || {};
  const modal = $("imageLightbox");
  if (!modal) return;

  $("lbCloseBtn")?.addEventListener("click", closeLightbox);
  $("lbPrevBtn")?.addEventListener("click", () => step(-1));
  $("lbNextBtn")?.addEventListener("click", () => step(1));
  $("lbZoomBtn")?.addEventListener("click", toggleZoom);
  $("lbFavBtn")?.addEventListener("click", () => {
    if (activeItem) hooksRef.onToggleFav?.(activeItem);
  });
  $("lbExtBtn")?.addEventListener("click", () => {
    if (!activeItem) return;
    openExternal(activeItem.url || activeItem.tg_url);
  });

  const imgEl = $("lbImg");
  imgEl?.addEventListener("click", (e) => {
    e.stopPropagation();
    toggleZoom();
  });
  imgEl?.addEventListener("error", () => {
    if (!activeItem || !imgEl) return;
    const fb = activeItem.thumb_resolved || COVER_FALLBACK_URI;
    if (imgEl.dataset.lbFb !== "1" && fb && imgEl.src !== fb) {
      imgEl.dataset.lbFb = "1";
      imgEl.src = fb;
      return;
    }
    if (imgEl.dataset.lbFb !== "2") {
      imgEl.dataset.lbFb = "2";
      imgEl.src = COVER_FALLBACK_URI;
    }
  });

  modal.addEventListener("click", (e) => {
    if (e.target === modal || e.target.id === "lbStage") closeLightbox();
  });

  document.addEventListener("keydown", (e) => {
    if (!open) return;
    if (e.key === "Escape") {
      e.preventDefault();
      closeLightbox();
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      step(-1);
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      step(1);
    }
  });
}

export function isLightboxOpen() {
  return open;
}

export function closeLightbox() {
  const modal = $("imageLightbox");
  if (!modal) return;
  open = false;
  activeItem = null;
  gallery = [];
  currentIdx = 0;
  zoomed = false;
  modal.classList.remove("open");
  const imgEl = $("lbImg");
  if (imgEl) {
    imgEl.removeAttribute("src");
    imgEl.classList.remove("is-zoomed");
  }
  if (!document.querySelector(".drawer.open") && !document.querySelector(".modal-bg.open")) {
    document.body.classList.remove("no-scroll");
  }
}

export function syncLightboxFavState(uid, isFav) {
  if (!open || !activeItem || activeItem.uid !== uid) return;
  const favBtn = $("lbFavBtn");
  if (!favBtn) return;
  favBtn.classList.toggle("is-fav", isFav);
  favBtn.innerHTML = icon(isFav ? "starFilled" : "star", "icon icon-sm");
}

function toggleZoom() {
  zoomed = !zoomed;
  $("lbImg")?.classList.toggle("is-zoomed", zoomed);
  $("lbZoomBtn")?.classList.toggle("on", zoomed);
}

function step(delta) {
  if (gallery.length <= 1) return;
  currentIdx = (currentIdx + delta + gallery.length) % gallery.length;
  zoomed = false;
  renderFrame();
}

function renderFrame() {
  const imgEl = $("lbImg");
  const counterEl = $("lbCounter");
  const prevBtn = $("lbPrevBtn");
  const nextBtn = $("lbNextBtn");
  const strip = $("lbThumbStrip");
  if (!imgEl || !activeItem) return;

  const src = gallery[currentIdx] || activeItem.thumb_resolved || COVER_FALLBACK_URI;
  imgEl.dataset.lbFb = "";
  imgEl.classList.remove("is-zoomed");
  $("lbZoomBtn")?.classList.remove("on");
  imgEl.src = src;

  const multi = gallery.length > 1;
  if (counterEl) {
    counterEl.textContent = multi ? `${currentIdx + 1} / ${gallery.length}` : "1 / 1";
  }
  if (prevBtn) prevBtn.hidden = !multi;
  if (nextBtn) nextBtn.hidden = !multi;

  if (strip) {
    strip.hidden = !multi;
    if (multi) {
      strip.querySelectorAll(".lb-thumb").forEach((el, i) => {
        el.classList.toggle("active", i === currentIdx);
        if (i === currentIdx) {
          el.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" });
        }
      });
    }
  }
}

export function openImageViewer(it, startIndex = 0) {
  if (!it) return;
  const modal = $("imageLightbox");
  if (!modal) return;

  activeItem = it;
  gallery = getImageGallery(it);
  if (!gallery.length) {
    openExternal(it.url || it.tg_url);
    return;
  }
  currentIdx = Math.max(0, Math.min(gallery.length - 1, Number(startIndex) || 0));
  zoomed = false;
  open = true;

  const titleEl = $("lbTitle");
  if (titleEl) titleEl.textContent = it.title || "(无标题图片)";
  const metaEl = $("lbMeta");
  if (metaEl) {
    const parts = [it.source_name || it.source];
    if (it.author) parts.push(it.author);
    if (it.width && it.height) parts.push(`${it.width}×${it.height}`);
    metaEl.textContent = parts.filter(Boolean).join(" · ");
  }

  const isFav = S.favs.has(it.uid);
  const favBtn = $("lbFavBtn");
  if (favBtn) {
    favBtn.classList.toggle("is-fav", isFav);
    favBtn.innerHTML = icon(isFav ? "starFilled" : "star", "icon icon-sm");
  }
  const zoomBtn = $("lbZoomBtn");
  if (zoomBtn) zoomBtn.innerHTML = icon("zoomIn", "icon icon-sm");
  const extBtn = $("lbExtBtn");
  if (extBtn) extBtn.innerHTML = `${icon("externalLink", "icon icon-sm")}<span>原站</span>`;
  const closeBtn = $("lbCloseBtn");
  if (closeBtn) closeBtn.innerHTML = icon("x", "icon icon-sm");
  const prevBtn = $("lbPrevBtn");
  if (prevBtn) prevBtn.innerHTML = icon("chevronLeft", "icon icon-lg");
  const nextBtn = $("lbNextBtn");
  if (nextBtn) nextBtn.innerHTML = icon("chevronRight", "icon icon-lg");

  const strip = $("lbThumbStrip");
  if (strip) {
    strip.innerHTML = gallery.length > 1
      ? gallery
          .map(
            (u, i) => `
          <button type="button" class="lb-thumb${i === currentIdx ? " active" : ""}" data-lb-idx="${i}" title="第 ${i + 1} 张">
            <img loading="lazy" referrerpolicy="no-referrer" src="${esc(u)}" alt="">
          </button>`
          )
          .join("")
      : "";
    strip.querySelectorAll(".lb-thumb").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        currentIdx = Number(btn.dataset.lbIdx) || 0;
        zoomed = false;
        renderFrame();
      });
    });
  }

  renderFrame();
  modal.classList.add("open");
  document.body.classList.add("no-scroll");
}
