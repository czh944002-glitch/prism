// Prism 2.0 — Warm Obsidian Built-In Cinema Video Player (HLS + MP4 Dual Engine)

import { icon } from "./icons.js";
import { S, esc, safeEmbedUrl, safeUrl } from "./state.js";
import { buildSubtitleStreamUrl, openExternal, resolveVideo } from "./api.js";

const VOL_KEY = "prism_player_vol";
const MUTED_KEY = "prism_player_muted";
const RATE_KEY = "prism_player_rate";
const SUB_MODE_KEY = "prism_sub_mode";
const SUB_LAST_ON_KEY = "prism_sub_last_on_mode";
const SUB_LANG_KEY = "prism_sub_lang";
const SUB_SIZE_KEY = "prism_sub_size";

const SUB_MODES = [
  { value: "off", label: "关闭" },
  { value: "zh", label: "中文字幕" },
  { value: "bilingual", label: "双语 (原+中)" },
];
const SUB_LANGS = [
  { value: "auto", label: "自动" },
  { value: "ja", label: "日语" },
  { value: "en", label: "英语" },
  { value: "ko", label: "韩语" },
];
const SUB_SIZES = [
  { value: "sm", label: "小" },
  { value: "md", label: "中" },
  { value: "lg", label: "大" },
];
const JAV_SOURCE_RE = /missav|javgg|javhd|netflav/i;
const SUB_SEEK_DEBOUNCE_MS = 450;
const SUB_CUE_TOLERANCE_SEC = 0.35;

const SPEED_OPTIONS = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0];
const AUTO_HIDE_MS = 3000;
const LONG_PRESS_MS = 280;
const BOOST_RATE = 2.0;

const SVG_BASE =
  'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"';

const PLAYER_ICONS = {
  play: '<polygon fill="currentColor" stroke="none" points="7 4.5 19.5 12 7 19.5 7 4.5"/>',
  pause: '<rect fill="currentColor" stroke="none" x="6" y="4.5" width="4.2" height="15" rx="1"/><rect fill="currentColor" stroke="none" x="13.8" y="4.5" width="4.2" height="15" rx="1"/>',
  rew10: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M10.2 15.2v-5l-1.5 1"/><path d="M13.3 10.2h1.6a1.5 1.5 0 0 1 1.5 1.5v2a1.5 1.5 0 0 1-1.5 1.5h-1.6a1.5 1.5 0 0 1-1.5-1.5v-2a1.5 1.5 0 0 1 1.5-1.5z"/>',
  fwd10: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/><path d="M10.2 15.2v-5l-1.5 1"/><path d="M13.3 10.2h1.6a1.5 1.5 0 0 1 1.5 1.5v2a1.5 1.5 0 0 1-1.5 1.5h-1.6a1.5 1.5 0 0 1-1.5-1.5v-2a1.5 1.5 0 0 1 1.5-1.5z"/>',
  volHigh: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.8 5.8a9 9 0 0 1 0 12.4"/>',
  volLow: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/>',
  volMute: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="22" y1="9" x2="16" y2="15"/><line x1="16" y1="9" x2="22" y2="15"/>',
  pip: '<rect x="2.5" y="4" width="19" height="15" rx="2"/><rect x="12" y="11" width="7.5" height="5.5" rx="1" fill="currentColor" stroke="none"/>',
  fsEnter: '<path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/><path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/>',
  fsExit: '<path d="M8 3v3a2 2 0 0 1-2 2H3"/><path d="M21 8h-3a2 2 0 0 1-2-2V3"/><path d="M3 16h3a2 2 0 0 1 2 2v3"/><path d="M16 21v-3a2 2 0 0 1 2-2h3"/>',
  fastForward: '<polygon fill="currentColor" stroke="none" points="13 19 22 12 13 5 13 19"/><polygon fill="currentColor" stroke="none" points="2 19 11 12 2 5 2 19"/>',
  alert: '<circle cx="12" cy="12" r="9"/><line x1="12" y1="8" x2="12" y2="12.5"/><line x1="12" y1="16" x2="12.01" y2="16"/>',
  tv: '<rect x="2.5" y="5" width="19" height="13" rx="2"/><path d="M8 21h8"/>',
};

function pIcon(name, cls = "icon") {
  const p = PLAYER_ICONS[name];
  if (!p) return icon(name, cls);
  return `<svg ${SVG_BASE} class="${cls}">${p}</svg>`;
}

function loadSavedVol() {
  try {
    const raw = localStorage.getItem(VOL_KEY);
    if (raw == null) return 0.85;
    const n = Number(raw);
    return Number.isFinite(n) ? Math.min(1, Math.max(0, n)) : 0.85;
  } catch {
    return 0.85;
  }
}

function saveVol(v) {
  try {
    localStorage.setItem(VOL_KEY, String(Math.min(1, Math.max(0, v))));
  } catch {}
}

function loadSavedMuted() {
  try {
    return localStorage.getItem(MUTED_KEY) === "1";
  } catch {
    return false;
  }
}

function saveMuted(m) {
  try {
    localStorage.setItem(MUTED_KEY, m ? "1" : "0");
  } catch {}
}

function loadSavedRate() {
  try {
    const n = Number(localStorage.getItem(RATE_KEY));
    return SPEED_OPTIONS.includes(n) ? n : 1.0;
  } catch {
    return 1.0;
  }
}

function saveRate(r) {
  try {
    localStorage.setItem(RATE_KEY, String(r));
  } catch {}
}

function loadSubMode() {
  try {
    const v = localStorage.getItem(SUB_MODE_KEY);
    return v === "zh" || v === "bilingual" || v === "off" ? v : "off";
  } catch {
    return "off";
  }
}

function saveSubMode(mode) {
  try {
    localStorage.setItem(SUB_MODE_KEY, mode);
    if (mode === "zh" || mode === "bilingual") {
      localStorage.setItem(SUB_LAST_ON_KEY, mode);
    }
  } catch {}
}

function loadSubLastOnMode() {
  try {
    const v = localStorage.getItem(SUB_LAST_ON_KEY);
    return v === "bilingual" ? "bilingual" : "zh";
  } catch {
    return "zh";
  }
}

function loadSubLang() {
  try {
    const v = localStorage.getItem(SUB_LANG_KEY);
    return v === "ja" || v === "en" || v === "ko" || v === "auto" ? v : "auto";
  } catch {
    return "auto";
  }
}

function saveSubLang(lang) {
  try {
    localStorage.setItem(SUB_LANG_KEY, lang);
  } catch {}
}

function loadSubSize() {
  try {
    const v = localStorage.getItem(SUB_SIZE_KEY);
    return v === "sm" || v === "md" || v === "lg" ? v : "md";
  } catch {
    return "md";
  }
}

function saveSubSize(sz) {
  try {
    localStorage.setItem(SUB_SIZE_KEY, sz);
  } catch {}
}

function formatTranslatorLabel(name) {
  const s = String(name || "").trim().toLowerCase();
  if (!s) return "";
  if (s.includes("deepseek")) return "DeepSeek";
  if (s.includes("ollama")) return "本地 Ollama";
  if (s.includes("openai")) return "AI 翻译";
  if (s.includes("gtx") || s.includes("google") || s.includes("free")) return "免费翻译";
  return String(name);
}

function fmtTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) return "00:00";
  const s = Math.floor(sec);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const x = s % 60;
  if (h > 0) {
    return `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}`;
  }
  return `${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}`;
}

function formatHeightLabel(height, fallback = "") {
  const h = Number(height) || 0;
  if (h >= 2160) return "4K";
  if (h >= 1440) return "2K";
  if (h >= 1080) return "1080P";
  if (h >= 720) return "720P";
  if (h >= 480) return "480P";
  if (h >= 360) return "360P";
  if (h > 0) return `${h}P`;
  return fallback || "默认";
}

function formatRate(r) {
  return Number.isInteger(r) ? `${r}.0x` : `${r}x`;
}

// ---------------- Module State ----------------

let hooksRef = {};
let initialized = false;
let isOpen = false;

let currentItem = null;
let sourceCandidates = [];
let activeSourceIdx = 0;

let resolveAbortCtrl = null;
let resolveSeq = 0;
let resolvedData = null;
let qualities = [];
let activeQualityIdx = 0;
let hlsInstance = null;
let hlsLevels = []; // { levelIndex, height, bitrate, label }
let selectedHlsLevel = -1; // -1 = auto
let activeHlsHeight = 0;
let detectedVideoHeight = 0;
let hlsNetRetries = 0;
let hlsMediaRetries = 0;

let isEmbedMode = false;
let isLoadingState = false;
let isErrorState = false;
let isClickPlayState = false;
let isScrubbing = false;
let hoverControls = false;
let openPopup = null; // "sub" | "quality" | "speed" | "source" | null

const sub = {
  mode: loadSubMode(),
  lastOnMode: loadSubLastOnMode(),
  lang: loadSubLang(),
  size: loadSubSize(),
  es: null,
  streamSeq: 0,
  cues: [],
  minCachedTime: Infinity,
  maxCachedTime: -Infinity,
  anchorTime: 0,
  seekTimer: null,
  statusTimer: null,
  hasReceivedCue: false,
  translatorName: "",
  deviceName: "",
  eof: false,
  lastRenderedKey: "",
};

let volume = loadSavedVol();
let muted = loadSavedMuted();
let rate = loadSavedRate();

let hideControlsTimer = null;
let hudTimer = null;
let clickPlayTimer = null;
let pendingMetaCleanup = null;

const rightHold = {
  active: false,
  boosted: false,
  resumedFromPause: false,
  timer: null,
};

// Cached DOM references
const dom = {};

function cacheDom() {
  const ids = [
    "playerModal",
    "cinemaPlayer",
    "cpTopBar",
    "cpTitle",
    "cpMetaBadges",
    "cpSourceWrap",
    "cpSourceBtn",
    "cpSourceMenu",
    "cpFavBtn",
    "cpExtBtn",
    "cpCloseBtn",
    "cpStage",
    "cpVideo",
    "cpEmbedHost",
    "cpBoostPill",
    "cpSubStatus",
    "cpSubStatusDot",
    "cpSubStatusText",
    "cpSubLayer",
    "cpSubBox",
    "cpSubZh",
    "cpSubOrig",
    "cpCenterHud",
    "cpClickPlay",
    "cpLoading",
    "cpLoadingText",
    "cpCancelBtn",
    "cpError",
    "cpErrorTitle",
    "cpErrorMsg",
    "cpErrorActions",
    "cpBottomBar",
    "cpProgress",
    "cpProgTip",
    "cpProgBuf",
    "cpProgFill",
    "cpProgThumb",
    "cpPlayBtn",
    "cpRewBtn",
    "cpFwdBtn",
    "cpMuteBtn",
    "cpVolSlider",
    "cpTimeDisplay",
    "cpSubWrap",
    "cpSubBtn",
    "cpSubDot",
    "cpSubBtnText",
    "cpSubMenu",
    "cpQualityWrap",
    "cpQualityBtn",
    "cpQualityMenu",
    "cpSpeedWrap",
    "cpSpeedBtn",
    "cpSpeedMenu",
    "cpPipBtn",
    "cpFsBtn",
  ];
  for (const id of ids) {
    dom[id] = document.getElementById(id);
  }
}

// ---------------- Public API ----------------

export function isPlayerOpen() {
  return isOpen;
}

export function initPlayer(hooks) {
  hooksRef = hooks || {};
  if (initialized) return;
  initialized = true;
  cacheDom();
  if (!dom.playerModal || !dom.cpVideo) return;

  renderStaticControlIcons();
  renderSpeedMenu();
  applySubtitleSizeClass();
  updateSubtitleUI();
  bindEvents();
}

export function openPlayer(item, startSource = 0) {
  if (!item) return;
  if (!initialized) initPlayer(hooksRef);
  if (!dom.playerModal || !dom.cpVideo) {
    openExternal(item.url || item.tg_url);
    return;
  }

  hooksRef.onBeforeOpen?.();

  // Clean up any prior session cleanly before starting
  teardownPlayback();

  currentItem = item;
  sourceCandidates = buildSourceCandidates(item);
  if (typeof startSource === "string" && startSource) {
    const matched = sourceCandidates.findIndex((c) => c.url === startSource);
    activeSourceIdx = matched >= 0 ? matched : 0;
  } else if (typeof startSource === "number" && startSource >= 0 && startSource < sourceCandidates.length) {
    activeSourceIdx = startSource;
  } else {
    activeSourceIdx = 0;
  }

  isOpen = true;
  dom.playerModal.classList.add("open");
  document.body.classList.add("no-scroll");

  attachActiveGlobalListeners();

  // Apply persisted audio/speed preferences
  volume = loadSavedVol();
  muted = loadSavedMuted();
  rate = loadSavedRate();
  applyAudioSettings();
  dom.cpVideo.playbackRate = rate;
  updateSpeedUI();

  renderTopBarForCurrentSource();
  syncPlayerFavState(item.uid, S.favs.has(item.uid));
  applySubtitleSizeClass();
  updateSubtitleUI();
  updatePipAvailability();
  updateFullscreenButton();
  wakeControls();

  startResolveForActiveSource();
}

export function closePlayer() {
  if (!isOpen) return;
  isOpen = false;

  teardownPlayback();
  detachActiveGlobalListeners();
  closeAllPopups();

  if (document.fullscreenElement === dom.cinemaPlayer) {
    document.exitFullscreen?.().catch(() => {});
  }

  dom.playerModal?.classList.remove("open");
  dom.cinemaPlayer?.classList.remove("controls-hidden", "is-embed", "is-paused");

  if (!document.querySelector(".modal-bg.open") && !document.querySelector(".drawer.open")) {
    document.body.classList.remove("no-scroll");
  }

  currentItem = null;
  sourceCandidates = [];
  activeSourceIdx = 0;
}

export function syncPlayerFavState(uid, isFav) {
  if (!isOpen || !currentItem || currentItem.uid !== uid || !dom.cpFavBtn) return;
  dom.cpFavBtn.classList.toggle("is-fav", isFav);
  dom.cpFavBtn.title = isFav ? "取消收藏" : "加入收藏";
  dom.cpFavBtn.innerHTML = icon(isFav ? "starFilled" : "star", "icon icon-sm");
}

export function onSubtitleConfigSaved(cfg) {
  if (!cfg || typeof cfg !== "object") return;
  if (
    cfg.subtitle_source_lang &&
    ["auto", "ja", "en", "ko"].includes(cfg.subtitle_source_lang) &&
    sub.lang === "auto"
  ) {
    sub.lang = cfg.subtitle_source_lang;
    saveSubLang(sub.lang);
  }
  updateSubtitleUI();
  if (isOpen && !isEmbedMode && sub.mode !== "off" && extractStreamSid()) {
    startSubtitleStream(dom.cpVideo?.currentTime || 0);
  }
}

// ---------------- Source Candidates ----------------

function buildSourceCandidates(item) {
  const list = [];
  const seenUrls = new Set();

  const pushCandidate = (cand) => {
    const cleanUrl = safeUrl(cand.url);
    if (!cleanUrl && !safeEmbedUrl(cand.fallback_embed)) return;
    const key = cleanUrl || cand.fallback_embed;
    if (seenUrls.has(key)) return;
    seenUrls.add(key);
    list.push({
      source: cand.source || "",
      source_name: cand.source_name || cand.source || "主来源",
      url: cleanUrl,
      uid: cand.uid || item.uid || "",
      quality: cand.quality || "",
      sub_zh: Boolean(cand.sub_zh),
      fallback_embed: safeEmbedUrl(cand.fallback_embed || ""),
      tg_link: safeUrl(cand.tg_link || ""),
      poster: cand.poster || "",
    });
  };

  pushCandidate({
    source: item.source,
    source_name: item.source_name || item.source,
    url: item.url,
    uid: item.uid,
    quality: item.quality,
    sub_zh: item.sub_zh,
    fallback_embed: item.embed || "",
    tg_link: item.tg_url || "",
    poster: item.thumb_resolved || "",
  });

  for (const alt of item.alternatives || []) {
    if (!alt) continue;
    pushCandidate({
      source: alt.source,
      source_name: alt.source_name || alt.source,
      url: alt.url,
      uid: alt.uid || item.uid,
      quality: alt.quality || "",
      sub_zh: Boolean(alt.sub_zh),
      fallback_embed: alt.embed || "",
      tg_link: alt.tg_link || alt.tg_url || "",
      poster: item.thumb_resolved || "",
    });
  }

  return list;
}

function getActiveCandidate() {
  return sourceCandidates[activeSourceIdx] || sourceCandidates[0] || null;
}

function switchSource(idx) {
  if (idx < 0 || idx >= sourceCandidates.length || idx === activeSourceIdx) {
    closeAllPopups();
    return;
  }
  closeAllPopups();
  activeSourceIdx = idx;
  teardownPlayback();
  renderTopBarForCurrentSource();
  startResolveForActiveSource();
}

// ---------------- Teardown (Zero Leak / Zero Ghost Audio) ----------------

function abortActiveResolve() {
  resolveSeq++;
  if (resolveAbortCtrl) {
    try {
      resolveAbortCtrl.abort();
    } catch {}
    resolveAbortCtrl = null;
  }
}

function destroyHls() {
  if (hlsInstance) {
    try {
      hlsInstance.stopLoad();
      hlsInstance.detachMedia();
      hlsInstance.destroy();
    } catch {}
    hlsInstance = null;
  }
  hlsLevels = [];
  selectedHlsLevel = -1;
  activeHlsHeight = 0;
  hlsNetRetries = 0;
  hlsMediaRetries = 0;
}

function clearPendingMeta() {
  if (pendingMetaCleanup) {
    try {
      pendingMetaCleanup();
    } catch {}
    pendingMetaCleanup = null;
  }
}

function teardownPlayback() {
  abortActiveResolve();
  stopSubtitleStream(true);
  cancelRightHold();
  clearPendingMeta();
  clearTimeout(hideControlsTimer);
  clearTimeout(hudTimer);
  clearTimeout(clickPlayTimer);
  hideControlsTimer = null;
  hudTimer = null;
  clickPlayTimer = null;

  destroyHls();

  const video = dom.cpVideo;
  if (video) {
    if (document.pictureInPictureElement === video) {
      document.exitPictureInPicture?.().catch(() => {});
    }
    try {
      video.pause();
      video.removeAttribute("src");
      video.src = "";
      video.removeAttribute("poster");
      video.load();
    } catch {}
    video.hidden = false;
  }

  if (dom.cpEmbedHost) {
    dom.cpEmbedHost.innerHTML = "";
    dom.cpEmbedHost.hidden = true;
  }

  resolvedData = null;
  qualities = [];
  activeQualityIdx = 0;
  detectedVideoHeight = 0;
  isEmbedMode = false;
  isLoadingState = false;
  isErrorState = false;
  isClickPlayState = false;
  isScrubbing = false;

  dom.cinemaPlayer?.classList.remove("is-embed", "is-buffering");
  hideOverlays();
  resetProgressUI();
  updateQualityUI();
  updatePlayPauseUI();
}

// ---------------- Resolve & Playback Engine ----------------

async function startResolveForActiveSource() {
  const cand = getActiveCandidate();
  if (!cand) {
    showErrorOverlay("缺少可播放链接", "当前条目没有可用的视频地址。", "", "");
    return;
  }

  abortActiveResolve();
  const mySeq = resolveSeq;
  const ctrl = new AbortController();
  resolveAbortCtrl = ctrl;

  showLoadingOverlay(`正在解析 ${cand.source_name || "视频源"} 流媒体…`);

  if (dom.cpVideo && cand.poster) {
    dom.cpVideo.poster = cand.poster;
  }

  try {
    const data = await resolveVideo(
      {
        url: cand.url,
        source: cand.source,
        uid: cand.uid,
        fallback_embed: cand.fallback_embed,
      },
      ctrl.signal
    );

    if (mySeq !== resolveSeq || !isOpen) return;
    resolveAbortCtrl = null;

    if (!data || !data.ok) {
      const errMsg = (data && data.error) || "未能解析出可播放的视频流";
      const fbEmbed = safeEmbedUrl((data && data.fallback_embed) || cand.fallback_embed || "");
      const fbUrl = safeUrl((data && data.fallback_url) || cand.url || cand.tg_link || "");
      showErrorOverlay("无法直接解析视频流", errMsg, fbEmbed, fbUrl);
      return;
    }

    resolvedData = data;
    qualities = Array.isArray(data.qualities) ? data.qualities.filter((q) => q && q.url) : [];

    if (!qualities.length) {
      const fbEmbed = safeEmbedUrl(data.fallback_embed || cand.fallback_embed || "");
      const fbUrl = safeUrl(data.fallback_url || cand.url || "");
      showErrorOverlay("未返回可用清晰度流", "解析接口未提供有效视频流地址。", fbEmbed, fbUrl);
      return;
    }

    if (data.title && dom.cpTitle) {
      dom.cpTitle.textContent = data.title;
      dom.cpTitle.title = data.title;
    }
    if (dom.cpVideo && data.poster) {
      dom.cpVideo.poster = data.poster;
    }

    const defIdx = Number(data.default_index);
    activeQualityIdx =
      Number.isInteger(defIdx) && defIdx >= 0 && defIdx < qualities.length ? defIdx : 0;

    renderTopBarBadges();
    updateSubtitleUI();
    loadQualityEntry(activeQualityIdx, null);
    if (sub.mode !== "off") {
      startSubtitleStream(0);
    }
  } catch (err) {
    if (err && err.name === "AbortError") return;
    if (mySeq !== resolveSeq || !isOpen) return;
    resolveAbortCtrl = null;
    const fbEmbed = safeEmbedUrl(cand.fallback_embed || "");
    const fbUrl = safeUrl(cand.url || cand.tg_link || "");
    showErrorOverlay(
      "视频解析请求失败",
      `无法连接解析服务：${err?.message || "网络异常"}`,
      fbEmbed,
      fbUrl
    );
  }
}

function loadQualityEntry(qIdx, resumeState) {
  const q = qualities[qIdx];
  const video = dom.cpVideo;
  if (!q || !video) return;

  const mySeq = resolveSeq;
  activeQualityIdx = qIdx;
  clearPendingMeta();
  destroyHls();
  isEmbedMode = false;
  detectedVideoHeight = Number(q.height) || 0;

  dom.cinemaPlayer?.classList.remove("is-embed");
  if (dom.cpEmbedHost) {
    dom.cpEmbedHost.innerHTML = "";
    dom.cpEmbedHost.hidden = true;
  }
  video.hidden = false;

  showLoadingOverlay(resumeState ? `正在切换至 ${q.label || formatHeightLabel(q.height)}…` : "正在加载视频流…");

  applyAudioSettings();

  const onLoadedMetadata = () => {
    if (mySeq !== resolveSeq || !isOpen) return;
    if (video.videoHeight > 0) {
      detectedVideoHeight = video.videoHeight;
    }
    if (resumeState && Number.isFinite(resumeState.time) && resumeState.time > 0) {
      const maxT =
        Number.isFinite(video.duration) && video.duration > 1
          ? Math.max(0, video.duration - 0.5)
          : resumeState.time;
      try {
        video.currentTime = Math.min(resumeState.time, maxT);
      } catch {}
    }
    const targetRate = rightHold.boosted
      ? BOOST_RATE
      : resumeState && Number.isFinite(resumeState.rate)
      ? resumeState.rate
      : rate;
    try {
      video.playbackRate = targetRate;
    } catch {}

    updateTimeAndProgress();
    updateQualityUI();
    renderTopBarBadges();

    const shouldPlay = resumeState ? resumeState.wasPlaying : true;
    if (shouldPlay) {
      attemptPlay(true);
    } else {
      hideLoadingOverlay();
      updatePlayPauseUI();
    }
  };

  video.addEventListener("loadedmetadata", onLoadedMetadata, { once: true });
  pendingMetaCleanup = () => video.removeEventListener("loadedmetadata", onLoadedMetadata);

  const isHls = String(q.type || resolvedData?.mode || "").toLowerCase() === "hls";

  if (isHls) {
    const HlsCtor = window.Hls;
    if (HlsCtor && typeof HlsCtor.isSupported === "function" && HlsCtor.isSupported()) {
      const hls = new HlsCtor({
        enableWorker: true,
        lowLatencyMode: false,
        backBufferLength: 60,
        maxBufferLength: 30,
        maxMaxBufferLength: 60,
        startLevel: -1,
      });
      hlsInstance = hls;
      selectedHlsLevel = -1;
      hlsLevels = [];

      hls.on(HlsCtor.Events.MANIFEST_PARSED, (_evt, data) => {
        if (mySeq !== resolveSeq || !isOpen || hlsInstance !== hls) return;
        hlsLevels = extractDistinctHlsLevels(hls.levels || data?.levels || []);
        updateQualityUI();
        renderTopBarBadges();
      });

      hls.on(HlsCtor.Events.LEVEL_SWITCHED, (_evt, data) => {
        if (mySeq !== resolveSeq || !isOpen || hlsInstance !== hls) return;
        const lvl = hls.levels && hls.levels[data.level];
        if (lvl && lvl.height) {
          activeHlsHeight = lvl.height;
          detectedVideoHeight = lvl.height;
          updateQualityUI();
          renderTopBarBadges();
        }
      });

      hls.on(HlsCtor.Events.ERROR, (_evt, data) => {
        if (mySeq !== resolveSeq || !isOpen || hlsInstance !== hls) return;
        if (!data || !data.fatal) return;

        if (data.type === HlsCtor.ErrorTypes.NETWORK_ERROR && hlsNetRetries < 2) {
          hlsNetRetries++;
          hls.startLoad();
          return;
        }
        if (data.type === HlsCtor.ErrorTypes.MEDIA_ERROR && hlsMediaRetries < 2) {
          hlsMediaRetries++;
          hls.recoverMediaError();
          return;
        }

        destroyHls();
        handleStreamFatalError(
          `HLS 流加载失败（${data.details || data.type || "网络或解码错误"}）`
        );
      });

      hls.loadSource(q.url);
      hls.attachMedia(video);
      updateQualityUI();
      return;
    }

    // Native HLS (Safari / WebKit)
    if (video.canPlayType("application/vnd.apple.mpegurl")) {
      video.src = q.url;
      video.load();
      updateQualityUI();
      return;
    }

    // No HLS support -> try an MP4 entry if present
    const mp4Idx = qualities.findIndex((x) => String(x.type || "").toLowerCase() === "mp4");
    if (mp4Idx !== -1 && mp4Idx !== qIdx) {
      loadQualityEntry(mp4Idx, resumeState);
      return;
    }

    handleStreamFatalError("当前浏览器内核不支持 HLS 流解码，且无备用 MP4 清晰度。");
    return;
  }

  // MP4 direct同源 range playback
  try {
    video.pause();
  } catch {}
  video.src = q.url;
  video.load();
  updateQualityUI();
}

function extractDistinctHlsLevels(levels) {
  if (!Array.isArray(levels) || !levels.length) return [];
  // Deduplicate by height, picking highest bitrate for each height
  const byHeight = new Map();
  levels.forEach((lvl, idx) => {
    const h = Number(lvl?.height) || 0;
    const br = Number(lvl?.bitrate) || 0;
    const key = h > 0 ? `h:${h}` : `i:${idx}`;
    const prev = byHeight.get(key);
    if (!prev || br > prev.bitrate) {
      byHeight.set(key, {
        levelIndex: idx,
        height: h,
        bitrate: br,
        label: h > 0 ? formatHeightLabel(h) : lvl?.name || `档位 ${idx + 1}`,
      });
    }
  });
  return [...byHeight.values()].sort((a, b) => b.height - a.height || b.bitrate - a.bitrate);
}

function handleStreamFatalError(reason) {
  // If another quality entry exists and we haven't fallen back yet, notify clearly with fallback options
  const cand = getActiveCandidate();
  const fbEmbed = safeEmbedUrl(resolvedData?.fallback_embed || cand?.fallback_embed || "");
  const fbUrl = safeUrl(resolvedData?.fallback_url || cand?.url || cand?.tg_link || "");
  showErrorOverlay("视频播放中断", reason, fbEmbed, fbUrl);
}

function attemptPlay(isInitialAuto = false) {
  const video = dom.cpVideo;
  if (!video || isEmbedMode) return;

  applyAudioSettings();
  const p = video.play();
  if (p && typeof p.then === "function") {
    p.then(() => {
      hideLoadingOverlay();
      hideClickPlayOverlay();
      updatePlayPauseUI();
      wakeControls();
    }).catch((err) => {
      hideLoadingOverlay();
      updatePlayPauseUI();
      if (isInitialAuto && err && (err.name === "NotAllowedError" || err.name === "AbortError")) {
        // Respect default unmuted preference — gracefully prompt user to click stage to start audio playback
        showClickPlayOverlay();
      }
    });
  } else {
    hideLoadingOverlay();
    hideClickPlayOverlay();
    updatePlayPauseUI();
  }
}

function enterEmbedFallback(embedUrl) {
  const clean = safeEmbedUrl(embedUrl);
  if (!clean || !dom.cpEmbedHost) return;

  stopSubtitleStream(true);
  clearPendingMeta();
  destroyHls();
  cancelRightHold();

  const video = dom.cpVideo;
  if (video) {
    try {
      video.pause();
      video.removeAttribute("src");
      video.src = "";
      video.load();
    } catch {}
    video.hidden = true;
  }

  hideOverlays();
  isEmbedMode = true;
  dom.cinemaPlayer?.classList.add("is-embed");
  dom.cinemaPlayer?.classList.remove("controls-hidden");

  dom.cpEmbedHost.hidden = false;
  dom.cpEmbedHost.innerHTML = `<iframe src="${esc(clean)}" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen referrerpolicy="no-referrer"></iframe>`;
  renderTopBarBadges();
  updateSubtitleUI();
}

// ---------------- Real-Time Subtitles Engine (SSE + Cue Sync + Seek Re-Anchor) ----------------

function isJavVideo(item, cand) {
  if (!item && !cand) return false;
  if (item?.category === "jav") return true;
  const hay = `${cand?.source || ""} ${item?.source || ""} ${cand?.url || ""} ${item?.url || ""}`;
  return JAV_SOURCE_RE.test(hay);
}

function getEffectiveSubLang() {
  if (sub.lang !== "auto") return sub.lang;
  return isJavVideo(currentItem, getActiveCandidate()) ? "ja" : "auto";
}

function extractStreamSid() {
  if (resolvedData && resolvedData.sid) {
    return String(resolvedData.sid).trim();
  }
  const candidates = [
    resolvedData?.proxy_url,
    qualities[activeQualityIdx]?.url,
    qualities[0]?.url,
  ];
  for (const raw of candidates) {
    if (!raw || typeof raw !== "string") continue;
    try {
      const u = new URL(raw, location.origin);
      const sid = u.searchParams.get("sid");
      if (sid) return sid.trim();
    } catch {}
  }
  return "";
}

function closeSubtitleEventSource() {
  if (sub.es) {
    try {
      sub.es.close();
    } catch {}
    sub.es = null;
  }
}

function clearSubtitleDisplay() {
  sub.lastRenderedKey = "";
  if (dom.cpSubBox) dom.cpSubBox.hidden = true;
  if (dom.cpSubZh) dom.cpSubZh.textContent = "";
  if (dom.cpSubOrig) {
    dom.cpSubOrig.textContent = "";
    dom.cpSubOrig.hidden = true;
  }
}

function hideSubtitleStatus() {
  clearTimeout(sub.statusTimer);
  sub.statusTimer = null;
  if (dom.cpSubStatus) {
    dom.cpSubStatus.hidden = true;
    dom.cpSubStatus.classList.remove("is-error", "is-warn", "is-ready", "is-loading");
  }
}

function showSubtitleStatus(text, kind = "loading", autoHideMs = 0) {
  if (!dom.cpSubStatus || !dom.cpSubStatusText) return;
  clearTimeout(sub.statusTimer);
  sub.statusTimer = null;
  if (!text) {
    hideSubtitleStatus();
    return;
  }
  dom.cpSubStatusText.textContent = text;
  dom.cpSubStatus.classList.remove("is-error", "is-warn", "is-ready", "is-loading");
  if (kind) dom.cpSubStatus.classList.add(`is-${kind}`);
  dom.cpSubStatus.hidden = false;
  if (autoHideMs > 0) {
    sub.statusTimer = setTimeout(() => {
      sub.statusTimer = null;
      hideSubtitleStatus();
    }, autoHideMs);
  }
}

function stopSubtitleStream(clearDisplay = true) {
  sub.streamSeq++;
  if (sub.seekTimer) {
    clearTimeout(sub.seekTimer);
    sub.seekTimer = null;
  }
  closeSubtitleEventSource();
  sub.cues = [];
  sub.minCachedTime = Infinity;
  sub.maxCachedTime = -Infinity;
  sub.anchorTime = 0;
  sub.hasReceivedCue = false;
  sub.translatorName = "";
  sub.deviceName = "";
  sub.eof = false;
  if (clearDisplay) {
    clearSubtitleDisplay();
    hideSubtitleStatus();
  }
}

function insertSortedCue(cue) {
  const start = Number(cue.start);
  if (!Number.isFinite(start)) return;
  const rawEnd = Number(cue.end);
  const end = Number.isFinite(rawEnd) && rawEnd > start ? rawEnd : start + 2.5;
  const norm = {
    id: cue.id != null ? String(cue.id) : `${start.toFixed(2)}:${end.toFixed(2)}`,
    start,
    end,
    orig: String(cue.orig || "").trim(),
    zh: String(cue.zh || "").trim(),
    lang: String(cue.lang || ""),
    translator: String(cue.translator || ""),
  };
  if (!norm.zh && !norm.orig) return;

  // Update in place if same cue id already buffered
  const existIdx = sub.cues.findIndex((c) => c.id === norm.id);
  if (existIdx >= 0) {
    sub.cues[existIdx] = norm;
  } else {
    // Insert maintaining ascending start order
    let i = sub.cues.length;
    while (i > 0 && sub.cues[i - 1].start > norm.start) {
      i--;
    }
    sub.cues.splice(i, 0, norm);
  }

  if (start < sub.minCachedTime) sub.minCachedTime = start;
  if (end > sub.maxCachedTime) sub.maxCachedTime = end;
}

function renderActiveSubtitleCue() {
  if (!dom.cpSubBox || !dom.cpSubZh || !dom.cpSubOrig) return;
  if (!isOpen || isEmbedMode || sub.mode === "off" || !dom.cpVideo) {
    if (!dom.cpSubBox.hidden) clearSubtitleDisplay();
    return;
  }

  const t = Number.isFinite(dom.cpVideo.currentTime) ? dom.cpVideo.currentTime : 0;
  let strictCue = null;
  let softCue = null;

  for (let i = 0; i < sub.cues.length; i++) {
    const c = sub.cues[i];
    if (c.start > t + 0.05) break;
    if (t <= c.end) {
      strictCue = c;
    } else if (t <= c.end + SUB_CUE_TOLERANCE_SEC) {
      softCue = c;
    }
  }

  const active = strictCue || softCue;
  if (!active) {
    if (sub.lastRenderedKey !== "") clearSubtitleDisplay();
    return;
  }

  const zhText = active.zh || active.orig;
  const origText =
    sub.mode === "bilingual" && active.orig && active.orig !== zhText ? active.orig : "";
  const renderKey = `${sub.mode}|${active.id}|${zhText}|${origText}`;
  if (renderKey === sub.lastRenderedKey) return;
  sub.lastRenderedKey = renderKey;

  dom.cpSubZh.textContent = zhText;
  if (origText) {
    dom.cpSubOrig.textContent = origText;
    dom.cpSubOrig.hidden = false;
  } else {
    dom.cpSubOrig.textContent = "";
    dom.cpSubOrig.hidden = true;
  }
  dom.cpSubBox.hidden = false;
}

function startSubtitleStream(startSec = 0) {
  stopSubtitleStream(false);
  clearSubtitleDisplay();

  if (!isOpen || isEmbedMode || sub.mode === "off") {
    hideSubtitleStatus();
    return;
  }

  const sid = extractStreamSid();
  if (!sid) {
    if (!isLoadingState) {
      showSubtitleStatus("当前流暂不支持实时字幕（缺少会话 ID）", "warn", 4000);
    }
    return;
  }

  if (typeof EventSource === "undefined") {
    showSubtitleStatus("当前浏览器不支持 SSE 实时字幕流", "error", 5000);
    return;
  }

  const anchor = Math.max(0, Number(startSec) || 0);
  const effLang = getEffectiveSubLang();
  const mySeq = sub.streamSeq;

  sub.anchorTime = anchor;
  sub.minCachedTime = anchor;
  sub.maxCachedTime = anchor;

  const langHint = effLang === "ja" && sub.lang === "auto" ? "（日语优先）" : "";
  showSubtitleStatus(`正在连接实时字幕引擎${langHint}…`, "loading", 0);

  const url = buildSubtitleStreamUrl({
    sid,
    t: anchor,
    lang: effLang,
    mode: sub.mode,
  });

  let es = null;
  try {
    es = new EventSource(url);
  } catch {
    showSubtitleStatus("实时字幕连接初始化失败", "error", 4500);
    return;
  }
  sub.es = es;

  es.addEventListener("status", (evt) => {
    if (mySeq !== sub.streamSeq || !isOpen || sub.mode === "off" || sub.es !== es) return;
    let payload = null;
    try {
      payload = JSON.parse(evt.data);
    } catch {
      payload = { message: String(evt.data || "") };
    }
    if (!payload) return;
    if (payload.device) sub.deviceName = String(payload.device);
    if (payload.translator) sub.translatorName = String(payload.translator);

    const stage = String(payload.stage || "").toLowerCase();
    const trLabel = formatTranslatorLabel(payload.translator || sub.translatorName);
    const devLabel = sub.deviceName.toLowerCase() === "cuda" ? "GPU" : sub.deviceName ? sub.deviceName.toUpperCase() : "";
    let msg = String(payload.message || "").trim();

    if (!msg) {
      if (stage.includes("download")) {
        msg = "首次下载 Whisper 语音权重中，请稍候…";
      } else if (stage.includes("load") || stage.includes("init")) {
        msg = "正在加载本地语音识别模型…";
      } else if (stage.includes("fallback")) {
        msg = "AI 翻译不可用，已自动降级为免费翻译";
      } else if (stage.includes("ready") || stage.includes("stream") || stage.includes("run")) {
        msg = `${devLabel ? devLabel + " " : ""}实时识别中${trLabel ? " · " + trLabel : ""}`;
      }
    } else if (
      trLabel &&
      !msg.includes(trLabel) &&
      (stage.includes("ready") || stage.includes("stream") || stage.includes("run"))
    ) {
      msg = `${msg} · ${trLabel}`;
    }

    if (stage.includes("fallback")) {
      showSubtitleStatus(msg || "已自动降级为免费翻译", "warn", 5000);
    } else if (stage.includes("error")) {
      showSubtitleStatus(msg || "实时字幕引擎异常", "error", 6000);
    } else if (stage.includes("ready") || stage.includes("stream") || stage.includes("run")) {
      showSubtitleStatus(msg, "ready", sub.hasReceivedCue ? 2200 : 0);
    } else {
      showSubtitleStatus(msg, "loading", 0);
    }
  });

  es.addEventListener("cue", (evt) => {
    if (mySeq !== sub.streamSeq || !isOpen || sub.mode === "off" || sub.es !== es) return;
    let cue = null;
    try {
      cue = JSON.parse(evt.data);
    } catch {
      return;
    }
    if (!cue || typeof cue !== "object") return;
    if (cue.translator) sub.translatorName = String(cue.translator);

    insertSortedCue(cue);
    if (!sub.hasReceivedCue) {
      sub.hasReceivedCue = true;
      const trLabel = formatTranslatorLabel(cue.translator || sub.translatorName);
      const devLabel = sub.deviceName.toLowerCase() === "cuda" ? "GPU " : "";
      showSubtitleStatus(
        `${devLabel}实时字幕已就绪${trLabel ? " · " + trLabel : ""}`,
        "ready",
        2200
      );
    }
    renderActiveSubtitleCue();
  });

  es.addEventListener("done", (evt) => {
    if (mySeq !== sub.streamSeq || !isOpen || sub.es !== es) return;
    let data = null;
    try {
      data = JSON.parse(evt.data);
    } catch {}
    sub.eof = Boolean(data?.eof ?? true);
    closeSubtitleEventSource();
    if (!sub.hasReceivedCue && (!data || !data.total_cues)) {
      showSubtitleStatus("当前片段未检测到人声字幕", "warn", 3200);
    }
  });

  es.addEventListener("error", (evt) => {
    if (mySeq !== sub.streamSeq || !isOpen || sub.es !== es) return;
    // Server-sent custom `event: error` carries JSON payload in evt.data
    if (evt && typeof evt.data === "string" && evt.data) {
      let errData = null;
      try {
        errData = JSON.parse(evt.data);
      } catch {
        errData = { message: evt.data };
      }
      closeSubtitleEventSource();
      showSubtitleStatus(errData?.message || "实时字幕识别出错", "error", 6000);
      return;
    }
    // Transport error (e.g. 404 before backend enabled or dropped stream)
    if (sub.eof) {
      closeSubtitleEventSource();
      return;
    }
    closeSubtitleEventSource();
    if (!sub.hasReceivedCue) {
      showSubtitleStatus("实时字幕服务暂未启用或连接失败", "warn", 4200);
    } else {
      showSubtitleStatus("字幕流连接已断开，拖动进度条可重连", "warn", 4000);
    }
  });
}

function onVideoSeeked() {
  if (!isOpen || isEmbedMode || sub.mode === "off" || !dom.cpVideo) return;
  renderActiveSubtitleCue();

  const t = Number.isFinite(dom.cpVideo.currentTime) ? dom.cpVideo.currentTime : 0;
  const coveredMin = Math.min(sub.minCachedTime, sub.anchorTime);
  const coveredMax = Math.max(sub.maxCachedTime, sub.anchorTime);
  const outsideAhead = t > coveredMax + 5;
  const outsideBehind = t < coveredMin - 1.5;

  if (!outsideAhead && !outsideBehind && sub.es) return;

  if (sub.seekTimer) {
    clearTimeout(sub.seekTimer);
    sub.seekTimer = null;
  }
  sub.seekTimer = setTimeout(() => {
    sub.seekTimer = null;
    if (!isOpen || isEmbedMode || sub.mode === "off" || !dom.cpVideo) return;
    startSubtitleStream(dom.cpVideo.currentTime || 0);
  }, SUB_SEEK_DEBOUNCE_MS);
}

function applySubtitleSizeClass() {
  if (!dom.cpSubLayer) return;
  dom.cpSubLayer.classList.remove("size-sm", "size-md", "size-lg");
  dom.cpSubLayer.classList.add(`size-${sub.size}`);
}

function setSubtitleMode(nextMode, showHud = false) {
  if (!["off", "zh", "bilingual"].includes(nextMode)) return;
  const prevMode = sub.mode;
  sub.mode = nextMode;
  if (nextMode === "zh" || nextMode === "bilingual") {
    sub.lastOnMode = nextMode;
  }
  saveSubMode(nextMode);
  updateSubtitleUI();

  if (nextMode === "off") {
    stopSubtitleStream(true);
    if (showHud) showCenterHud("字幕：已关闭");
    return;
  }

  if (showHud) {
    showCenterHud(nextMode === "bilingual" ? "字幕：双语" : "字幕：中文字幕");
  }

  if (!isOpen || isEmbedMode) return;

  // If switching between zh and bilingual while stream is already active, reconnect so backend sends matching fields (and immediately re-render existing cues)
  if (prevMode === "off" || !sub.es) {
    startSubtitleStream(dom.cpVideo?.currentTime || 0);
  } else {
    renderActiveSubtitleCue();
    startSubtitleStream(dom.cpVideo?.currentTime || 0);
  }
}

function setSubtitleLang(nextLang) {
  if (!["auto", "ja", "en", "ko"].includes(nextLang)) return;
  if (sub.lang === nextLang) return;
  sub.lang = nextLang;
  saveSubLang(nextLang);
  updateSubtitleUI();
  if (isOpen && !isEmbedMode && sub.mode !== "off") {
    startSubtitleStream(dom.cpVideo?.currentTime || 0);
  }
}

function setSubtitleSize(nextSize) {
  if (!["sm", "md", "lg"].includes(nextSize)) return;
  sub.size = nextSize;
  saveSubSize(nextSize);
  applySubtitleSizeClass();
  updateSubtitleUI();
}

function toggleSubtitlesQuick() {
  if (isEmbedMode) {
    showCenterHud("网页嵌入模式暂不支持字幕");
    return;
  }
  if (sub.mode === "off") {
    setSubtitleMode(sub.lastOnMode || "zh", true);
  } else {
    setSubtitleMode("off", true);
  }
}

function updateSubtitleUI() {
  const active = sub.mode !== "off" && !isEmbedMode;
  if (dom.cpSubBtn) {
    dom.cpSubBtn.classList.toggle("is-active", active);
    dom.cpSubBtn.title = active
      ? `实时字幕：${sub.mode === "bilingual" ? "双语" : "中文"} (快捷键 C 开关)`
      : "实时字幕 (快捷键 C 开关)";
  }
  if (dom.cpSubBtnText) {
    dom.cpSubBtnText.textContent =
      sub.mode === "bilingual" ? "CC 双语" : sub.mode === "zh" ? "CC 中文" : "CC";
  }
  if (dom.cpSubWrap) {
    dom.cpSubWrap.style.display = isEmbedMode ? "none" : "";
  }
  renderSubtitleMenu();
}

function renderSubtitleMenu() {
  if (!dom.cpSubMenu) return;
  const javAutoHint = sub.lang === "auto" && isJavVideo(currentItem, getActiveCandidate());

  dom.cpSubMenu.innerHTML = `
    <div class="cp-sub-group">
      <div class="cp-sub-group-label">字幕模式 <span class="cp-sub-kbd">C</span></div>
      <div class="cp-sub-seg">
        ${SUB_MODES.map(
          (m) =>
            `<button type="button" class="cp-sub-seg-btn${sub.mode === m.value ? " on" : ""}" data-sub-mode="${m.value}">${esc(m.label)}</button>`
        ).join("")}
      </div>
    </div>

    <div class="cp-sub-group">
      <div class="cp-sub-group-label">源语言</div>
      <div class="cp-sub-seg cp-sub-seg-4">
        ${SUB_LANGS.map(
          (l) =>
            `<button type="button" class="cp-sub-seg-btn${sub.lang === l.value ? " on" : ""}" data-sub-lang="${l.value}">${esc(l.label)}</button>`
        ).join("")}
      </div>
      ${
        javAutoHint
          ? `<div class="cp-sub-smart-hint">已识别日系片源，自动模式将优先按日语识别</div>`
          : ""
      }
    </div>

    <div class="cp-sub-group">
      <div class="cp-sub-group-label">字幕字号</div>
      <div class="cp-sub-seg">
        ${SUB_SIZES.map(
          (s) =>
            `<button type="button" class="cp-sub-seg-btn${sub.size === s.value ? " on" : ""}" data-sub-size="${s.value}">${esc(s.label)}</button>`
        ).join("")}
      </div>
    </div>

    <div class="cp-sub-menu-foot">
      <button type="button" class="cp-sub-cfg-btn" id="cpSubCfgJumpBtn">
        ${icon("settings", "icon icon-sm")}
        <span>配置 DeepSeek / AI 翻译</span>
      </button>
    </div>
  `;

  dom.cpSubMenu.querySelectorAll("[data-sub-mode]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      setSubtitleMode(btn.dataset.subMode, false);
    });
  });

  dom.cpSubMenu.querySelectorAll("[data-sub-lang]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      setSubtitleLang(btn.dataset.subLang);
    });
  });

  dom.cpSubMenu.querySelectorAll("[data-sub-size]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      setSubtitleSize(btn.dataset.subSize);
    });
  });

  dom.cpSubMenu.querySelector("#cpSubCfgJumpBtn")?.addEventListener("click", (e) => {
    e.stopPropagation();
    closeAllPopups();
    hooksRef.onOpenSubtitleSettings?.();
  });
}

// ---------------- Quality & Speed Switching ----------------

function buildQualityMenuModel() {
  const items = [];
  const activeQ = qualities[activeQualityIdx];
  const activeIsHls =
    activeQ && String(activeQ.type || resolvedData?.mode || "").toLowerCase() === "hls";

  if (activeIsHls && hlsInstance && hlsLevels.length > 0) {
    items.push({
      kind: "hls-level",
      qIdx: activeQualityIdx,
      levelIndex: -1,
      label: "自动",
      sub: activeHlsHeight ? `当前 ${formatHeightLabel(activeHlsHeight)}` : "自适应",
      active: selectedHlsLevel === -1,
    });
    for (const lvl of hlsLevels) {
      items.push({
        kind: "hls-level",
        qIdx: activeQualityIdx,
        levelIndex: lvl.levelIndex,
        label: lvl.label,
        sub: lvl.bitrate ? `${(lvl.bitrate / 1e6).toFixed(1)} Mbps` : "",
        active: selectedHlsLevel === lvl.levelIndex,
      });
    }
    // Include any alternative backend entries (e.g. MP4) besides active HLS
    qualities.forEach((q, idx) => {
      if (idx === activeQualityIdx) return;
      items.push({
        kind: "source",
        qIdx: idx,
        label: q.label || formatHeightLabel(q.height),
        sub: String(q.type || "").toUpperCase(),
        active: false,
      });
    });
    return items;
  }

  // Standard multi-quality list from /api/resolve
  qualities.forEach((q, idx) => {
    items.push({
      kind: "source",
      qIdx: idx,
      label: q.label || formatHeightLabel(q.height),
      sub: q.type ? String(q.type).toUpperCase() : "",
      active: idx === activeQualityIdx,
    });
  });

  return items;
}

function getCurrentQualityDisplayLabel() {
  if (isEmbedMode) return "网页嵌入";
  const activeQ = qualities[activeQualityIdx];
  if (!activeQ) return "画质";

  const activeIsHls = String(activeQ.type || resolvedData?.mode || "").toLowerCase() === "hls";
  if (activeIsHls && hlsInstance && hlsLevels.length > 0) {
    if (selectedHlsLevel === -1) {
      return activeHlsHeight ? `自动 · ${formatHeightLabel(activeHlsHeight)}` : "自动";
    }
    const found = hlsLevels.find((l) => l.levelIndex === selectedHlsLevel);
    return found ? found.label : formatHeightLabel(activeHlsHeight, "HLS");
  }

  if (detectedVideoHeight > 0 && (!activeQ.height || /自动|auto|默认/i.test(activeQ.label || ""))) {
    return `${formatHeightLabel(detectedVideoHeight)}`;
  }
  return activeQ.label || formatHeightLabel(activeQ.height || detectedVideoHeight, "画质");
}

function updateQualityUI() {
  if (!dom.cpQualityBtn || !dom.cpQualityMenu) return;

  dom.cpQualityBtn.textContent = getCurrentQualityDisplayLabel();

  const items = buildQualityMenuModel();
  if (!items.length) {
    dom.cpQualityMenu.innerHTML = `<div class="cp-pop-empty">暂无可选清晰度</div>`;
    return;
  }

  dom.cpQualityMenu.innerHTML = items
    .map(
      (it, idx) => `
      <button type="button" class="cp-pop-item${it.active ? " on" : ""}" data-qmenu-idx="${idx}">
        <span class="cp-pop-item-main">${esc(it.label)}</span>
        ${it.sub ? `<span class="cp-pop-item-sub">${esc(it.sub)}</span>` : ""}
        <span class="cp-pop-check">${it.active ? icon("check", "icon icon-sm") : ""}</span>
      </button>`
    )
    .join("");

  dom.cpQualityMenu.querySelectorAll("[data-qmenu-idx]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const chosen = items[Number(btn.dataset.qmenuIdx)];
      if (!chosen) return;
      closeAllPopups();
      applyQualityChoice(chosen);
    });
  });
}

function applyQualityChoice(chosen) {
  const video = dom.cpVideo;
  if (!video) return;

  if (chosen.kind === "hls-level" && hlsInstance && chosen.qIdx === activeQualityIdx) {
    selectedHlsLevel = chosen.levelIndex;
    hlsInstance.currentLevel = chosen.levelIndex;
    updateQualityUI();
    renderTopBarBadges();
    showCenterHud(chosen.levelIndex === -1 ? "画质：自动" : `画质：${chosen.label}`);
    return;
  }

  if (chosen.kind === "source" && chosen.qIdx !== activeQualityIdx) {
    const resumeState = {
      time: Number.isFinite(video.currentTime) ? video.currentTime : 0,
      rate,
      wasPlaying: !video.paused && !video.ended,
    };
    loadQualityEntry(chosen.qIdx, resumeState);
    showCenterHud(`切换清晰度：${chosen.label}`);
  }
}

function renderSpeedMenu() {
  if (!dom.cpSpeedMenu) return;
  dom.cpSpeedMenu.innerHTML = SPEED_OPTIONS.map(
    (sp) => `
      <button type="button" class="cp-pop-item${sp === rate ? " on" : ""}" data-speed="${sp}">
        <span class="cp-pop-item-main">${formatRate(sp)}</span>
        <span class="cp-pop-check">${sp === rate ? icon("check", "icon icon-sm") : ""}</span>
      </button>`
  ).join("");

  dom.cpSpeedMenu.querySelectorAll("[data-speed]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const nextRate = Number(btn.dataset.speed);
      setPlaybackRate(nextRate, true);
      closeAllPopups();
    });
  });
}

function updateSpeedUI() {
  if (dom.cpSpeedBtn) {
    dom.cpSpeedBtn.textContent = rate === 1.0 ? "倍速" : formatRate(rate);
    dom.cpSpeedBtn.classList.toggle("is-active", rate !== 1.0);
  }
  if (dom.cpSpeedMenu) {
    dom.cpSpeedMenu.querySelectorAll("[data-speed]").forEach((btn) => {
      const sp = Number(btn.dataset.speed);
      const on = sp === rate;
      btn.classList.toggle("on", on);
      const chk = btn.querySelector(".cp-pop-check");
      if (chk) chk.innerHTML = on ? icon("check", "icon icon-sm") : "";
    });
  }
}

function setPlaybackRate(nextRate, showHud = false) {
  if (!SPEED_OPTIONS.includes(nextRate)) return;
  rate = nextRate;
  saveRate(rate);
  if (dom.cpVideo && !rightHold.boosted) {
    try {
      dom.cpVideo.playbackRate = rate;
    } catch {}
  }
  updateSpeedUI();
  if (showHud) showCenterHud(`倍速 ${formatRate(rate)}`);
}

function stepPlaybackRate(delta) {
  const curIdx = SPEED_OPTIONS.indexOf(rate);
  const baseIdx = curIdx === -1 ? SPEED_OPTIONS.indexOf(1.0) : curIdx;
  const nextIdx = Math.min(SPEED_OPTIONS.length - 1, Math.max(0, baseIdx + delta));
  setPlaybackRate(SPEED_OPTIONS[nextIdx], true);
}

// ---------------- Audio & Seek Helpers ----------------

function applyAudioSettings() {
  const video = dom.cpVideo;
  if (!video) return;
  video.volume = Math.min(1, Math.max(0, volume));
  video.muted = Boolean(muted || volume === 0);
  updateVolumeUI();
}

function setVolume(nextVol, showHud = false) {
  const clamped = Math.round(Math.min(1, Math.max(0, nextVol)) * 100) / 100;
  volume = clamped;
  muted = clamped === 0;
  saveVol(volume);
  saveMuted(muted);
  applyAudioSettings();
  if (showHud) {
    showCenterHud(muted ? "静音" : `音量 ${Math.round(volume * 100)}%`);
  }
}

function toggleMute(showHud = false) {
  if (muted || volume === 0) {
    muted = false;
    if (volume === 0) volume = 0.85;
  } else {
    muted = true;
  }
  saveVol(volume);
  saveMuted(muted);
  applyAudioSettings();
  if (showHud) {
    showCenterHud(muted ? "已静音" : `音量 ${Math.round(volume * 100)}%`);
  }
}

function updateVolumeUI() {
  if (dom.cpMuteBtn) {
    const iconName = muted || volume === 0 ? "volMute" : volume < 0.5 ? "volLow" : "volHigh";
    dom.cpMuteBtn.innerHTML = pIcon(iconName, "icon");
    dom.cpMuteBtn.title = muted || volume === 0 ? "取消静音 (M)" : "静音 (M)";
  }
  if (dom.cpVolSlider) {
    const eff = muted ? 0 : volume;
    dom.cpVolSlider.value = String(eff);
    dom.cpVolSlider.style.setProperty("--vol-pct", `${Math.round(eff * 100)}%`);
  }
}

function togglePlayPause(showHud = false) {
  const video = dom.cpVideo;
  if (!video || isEmbedMode || isLoadingState || isErrorState) return;
  if (video.paused || video.ended) {
    attemptPlay(false);
    if (showHud) showCenterHud(pIcon("play", "icon icon-lg"), true);
  } else {
    video.pause();
    updatePlayPauseUI();
    wakeControls();
    if (showHud) showCenterHud(pIcon("pause", "icon icon-lg"), true);
  }
}

function seekBy(deltaSec, showHud = false) {
  const video = dom.cpVideo;
  if (!video || isEmbedMode || !Number.isFinite(video.duration) || video.duration <= 0) return;
  const next = Math.min(video.duration, Math.max(0, (video.currentTime || 0) + deltaSec));
  try {
    video.currentTime = next;
  } catch {}
  updateTimeAndProgress();
  wakeControls();
  if (showHud) {
    const sign = deltaSec > 0 ? "+" : "";
    showCenterHud(`${sign}${deltaSec}s`);
  }
}

function updatePlayPauseUI() {
  const video = dom.cpVideo;
  const paused = !video || video.paused || video.ended;
  dom.cinemaPlayer?.classList.toggle("is-paused", paused);
  if (dom.cpPlayBtn) {
    dom.cpPlayBtn.innerHTML = pIcon(paused ? "play" : "pause", "icon");
    dom.cpPlayBtn.title = paused ? "播放 (Space)" : "暂停 (Space)";
  }
}

function resetProgressUI() {
  if (dom.cpProgBuf) dom.cpProgBuf.style.width = "0%";
  if (dom.cpProgFill) dom.cpProgFill.style.width = "0%";
  if (dom.cpProgThumb) dom.cpProgThumb.style.left = "0%";
  if (dom.cpTimeDisplay) dom.cpTimeDisplay.textContent = "00:00 / 00:00";
}

function updateTimeAndProgress() {
  const video = dom.cpVideo;
  if (!video) return;
  const dur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
  const cur = Number.isFinite(video.currentTime) ? video.currentTime : 0;

  if (dom.cpTimeDisplay) {
    dom.cpTimeDisplay.textContent = `${fmtTime(cur)} / ${fmtTime(dur)}`;
  }

  if (!isScrubbing && dur > 0) {
    const pct = Math.min(100, Math.max(0, (cur / dur) * 100));
    if (dom.cpProgFill) dom.cpProgFill.style.width = `${pct.toFixed(2)}%`;
    if (dom.cpProgThumb) dom.cpProgThumb.style.left = `${pct.toFixed(2)}%`;
    dom.cpProgress?.setAttribute("aria-valuenow", String(Math.round(pct)));
  }

  if (dur > 0 && video.buffered && video.buffered.length > 0) {
    let bufEnd = 0;
    for (let i = 0; i < video.buffered.length; i++) {
      if (video.buffered.start(i) <= cur + 0.5 && video.buffered.end(i) > bufEnd) {
        bufEnd = video.buffered.end(i);
      }
    }
    if (!bufEnd) bufEnd = video.buffered.end(video.buffered.length - 1);
    const bufPct = Math.min(100, Math.max(0, (bufEnd / dur) * 100));
    if (dom.cpProgBuf) dom.cpProgBuf.style.width = `${bufPct.toFixed(2)}%`;
  }
}

// ---------------- Top Bar & Overlays ----------------

function renderStaticControlIcons() {
  if (dom.cpCloseBtn) dom.cpCloseBtn.innerHTML = icon("x", "icon icon-sm");
  if (dom.cpExtBtn) {
    dom.cpExtBtn.innerHTML = `${icon("externalLink", "icon icon-sm")}<span>外部打开</span>`;
  }
  if (dom.cpPlayBtn) dom.cpPlayBtn.innerHTML = pIcon("play", "icon");
  if (dom.cpRewBtn) dom.cpRewBtn.innerHTML = pIcon("rew10", "icon");
  if (dom.cpFwdBtn) dom.cpFwdBtn.innerHTML = pIcon("fwd10", "icon");
  if (dom.cpMuteBtn) dom.cpMuteBtn.innerHTML = pIcon("volHigh", "icon");
  if (dom.cpPipBtn) dom.cpPipBtn.innerHTML = pIcon("pip", "icon");
  if (dom.cpFsBtn) dom.cpFsBtn.innerHTML = pIcon("fsEnter", "icon");
  if (dom.cpBoostPill) {
    dom.cpBoostPill.innerHTML = `${pIcon("fastForward", "icon icon-sm")}<span>2.0x 快进中</span>`;
  }
}

function renderTopBarForCurrentSource() {
  const cand = getActiveCandidate();
  if (dom.cpTitle) {
    const t = (currentItem && currentItem.title) || "视频播放";
    dom.cpTitle.textContent = t;
    dom.cpTitle.title = t;
  }
  renderTopBarBadges();
  renderSourceSwitcher();
}

function renderTopBarBadges() {
  if (!dom.cpMetaBadges) return;
  const cand = getActiveCandidate();
  const badges = [];
  if (cand && cand.source_name) {
    badges.push(`<span class="cp-badge cp-badge-src">${esc(cand.source_name)}</span>`);
  }
  if (isEmbedMode) {
    badges.push(`<span class="cp-badge">网页嵌入</span>`);
  } else {
    const activeQ = qualities[activeQualityIdx];
    const resLabel =
      detectedVideoHeight > 0
        ? formatHeightLabel(detectedVideoHeight)
        : (activeQ && activeQ.label) || (cand && cand.quality) || "";
    if (resLabel) {
      badges.push(`<span class="cp-badge cp-badge-accent">${esc(resLabel)}</span>`);
    }
    const mode = activeQ?.type || resolvedData?.mode || "";
    if (mode) {
      badges.push(`<span class="cp-badge">${esc(String(mode).toUpperCase())}</span>`);
    }
  }
  if (cand && cand.sub_zh) {
    badges.push(`<span class="cp-badge cp-badge-accent">中字</span>`);
  }
  dom.cpMetaBadges.innerHTML = badges.join("");
}

function renderSourceSwitcher() {
  if (!dom.cpSourceWrap || !dom.cpSourceBtn || !dom.cpSourceMenu) return;
  if (sourceCandidates.length <= 1) {
    dom.cpSourceWrap.hidden = true;
    return;
  }

  dom.cpSourceWrap.hidden = false;
  const active = getActiveCandidate();
  dom.cpSourceBtn.innerHTML = `
    ${icon("layers", "icon icon-sm")}
    <span>切源 (${activeSourceIdx + 1}/${sourceCandidates.length})</span>
    ${icon("chevronDown", "icon icon-sm")}
  `;
  dom.cpSourceBtn.title = `当前源：${active?.source_name || ""}，点击切换同片其他源`;

  dom.cpSourceMenu.innerHTML = sourceCandidates
    .map((c, idx) => {
      const on = idx === activeSourceIdx;
      const tags = [c.quality, c.sub_zh ? "中字" : ""].filter(Boolean).join(" · ");
      return `
        <button type="button" class="cp-pop-item${on ? " on" : ""}" data-src-idx="${idx}">
          <span class="cp-pop-item-main">${esc(c.source_name || c.source)}</span>
          ${tags ? `<span class="cp-pop-item-sub">${esc(tags)}</span>` : ""}
          <span class="cp-pop-check">${on ? icon("check", "icon icon-sm") : ""}</span>
        </button>`;
    })
    .join("");

  dom.cpSourceMenu.querySelectorAll("[data-src-idx]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      switchSource(Number(btn.dataset.srcIdx));
    });
  });
}

function hideOverlays() {
  isLoadingState = false;
  isErrorState = false;
  isClickPlayState = false;
  if (dom.cpLoading) dom.cpLoading.hidden = true;
  if (dom.cpError) dom.cpError.hidden = true;
  if (dom.cpClickPlay) dom.cpClickPlay.hidden = true;
}

function showLoadingOverlay(text) {
  isLoadingState = true;
  isErrorState = false;
  isClickPlayState = false;
  if (dom.cpError) dom.cpError.hidden = true;
  if (dom.cpClickPlay) dom.cpClickPlay.hidden = true;
  if (dom.cpLoadingText) dom.cpLoadingText.textContent = text || "正在解析视频流…";
  if (dom.cpLoading) dom.cpLoading.hidden = false;
  wakeControls();
}

function hideLoadingOverlay() {
  isLoadingState = false;
  if (dom.cpLoading) dom.cpLoading.hidden = true;
}

function showClickPlayOverlay() {
  if (!dom.cpClickPlay) return;
  isClickPlayState = true;
  dom.cpClickPlay.hidden = false;
  dom.cpClickPlay.innerHTML = `
    <button type="button" class="cp-big-play-btn" id="cpBigPlayBtn" aria-label="点击开始有声播放">
      <span class="cp-big-play-circle">${pIcon("play", "icon icon-lg")}</span>
      <span class="cp-big-play-tip">点击画面开始有声播放</span>
    </button>
  `;
  dom.cpClickPlay.querySelector("#cpBigPlayBtn")?.addEventListener("click", (e) => {
    e.stopPropagation();
    hideClickPlayOverlay();
    attemptPlay(false);
  });
  wakeControls();
}

function hideClickPlayOverlay() {
  isClickPlayState = false;
  if (dom.cpClickPlay) {
    dom.cpClickPlay.hidden = true;
    dom.cpClickPlay.innerHTML = "";
  }
}

function showErrorOverlay(title, message, fallbackEmbed, fallbackUrl) {
  isLoadingState = false;
  isErrorState = true;
  isClickPlayState = false;
  if (dom.cpLoading) dom.cpLoading.hidden = true;
  if (dom.cpClickPlay) dom.cpClickPlay.hidden = true;

  if (dom.cpErrorTitle) dom.cpErrorTitle.textContent = title || "播放失败";
  if (dom.cpErrorMsg) dom.cpErrorMsg.textContent = message || "当前视频流无法播放";

  if (dom.cpErrorActions) {
    const btns = [];
    if (fallbackEmbed) {
      btns.push(
        `<button type="button" class="btn-primary" id="cpTryEmbedBtn">${pIcon("tv", "icon icon-sm")}<span>尝试网页嵌入播放</span></button>`
      );
    }
    if (fallbackUrl) {
      btns.push(
        `<button type="button" class="${fallbackEmbed ? "btn-secondary" : "btn-primary"}" id="cpFallbackExtBtn">${icon("externalLink", "icon icon-sm")}<span>外部浏览器打开</span></button>`
      );
    }
    btns.push(
      `<button type="button" class="btn-secondary" id="cpRetryResolveBtn">${icon("refresh", "icon icon-sm")}<span>重试解析</span></button>`
    );
    dom.cpErrorActions.innerHTML = btns.join("");

    dom.cpErrorActions.querySelector("#cpTryEmbedBtn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      enterEmbedFallback(fallbackEmbed);
    });
    dom.cpErrorActions.querySelector("#cpFallbackExtBtn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      openExternal(fallbackUrl);
    });
    dom.cpErrorActions.querySelector("#cpRetryResolveBtn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      teardownPlayback();
      startResolveForActiveSource();
    });
  }

  if (dom.cpError) dom.cpError.hidden = false;
  wakeControls();
}

function showCenterHud(content, isHtml = false) {
  if (!dom.cpCenterHud) return;
  clearTimeout(hudTimer);
  if (isHtml) {
    dom.cpCenterHud.innerHTML = content;
    dom.cpCenterHud.classList.add("is-icon");
  } else {
    dom.cpCenterHud.textContent = content;
    dom.cpCenterHud.classList.remove("is-icon");
  }
  dom.cpCenterHud.classList.add("show");
  hudTimer = setTimeout(() => {
    dom.cpCenterHud?.classList.remove("show");
  }, 680);
}

// ---------------- Controls Auto-Hide & Popups ----------------

function wakeControls() {
  if (!dom.cinemaPlayer) return;
  dom.cinemaPlayer.classList.remove("controls-hidden");
  clearTimeout(hideControlsTimer);

  const video = dom.cpVideo;
  const shouldAutoHide =
    isOpen &&
    !isEmbedMode &&
    !isLoadingState &&
    !isErrorState &&
    !isClickPlayState &&
    !isScrubbing &&
    !hoverControls &&
    !openPopup &&
    video &&
    !video.paused &&
    !video.ended;

  if (shouldAutoHide) {
    hideControlsTimer = setTimeout(() => {
      if (
        isOpen &&
        !isEmbedMode &&
        !hoverControls &&
        !openPopup &&
        !isScrubbing &&
        dom.cpVideo &&
        !dom.cpVideo.paused
      ) {
        dom.cinemaPlayer?.classList.add("controls-hidden");
      }
    }, AUTO_HIDE_MS);
  }
}

function togglePopup(name) {
  const next = openPopup === name ? null : name;
  closeAllPopups();
  if (!next) return;
  openPopup = next;
  if (next === "sub") dom.cpSubWrap?.classList.add("open");
  if (next === "quality") dom.cpQualityWrap?.classList.add("open");
  if (next === "speed") dom.cpSpeedWrap?.classList.add("open");
  if (next === "source") dom.cpSourceWrap?.classList.add("open");
  wakeControls();
}

function closeAllPopups() {
  openPopup = null;
  dom.cpSubWrap?.classList.remove("open");
  dom.cpQualityWrap?.classList.remove("open");
  dom.cpSpeedWrap?.classList.remove("open");
  dom.cpSourceWrap?.classList.remove("open");
}

// ---------------- PiP & Fullscreen ----------------

function updatePipAvailability() {
  if (!dom.cpPipBtn) return;
  const supported = Boolean(
    document.pictureInPictureEnabled &&
      dom.cpVideo &&
      typeof dom.cpVideo.requestPictureInPicture === "function"
  );
  dom.cpPipBtn.style.display = supported ? "" : "none";
}

async function togglePip() {
  const video = dom.cpVideo;
  if (!video || isEmbedMode || !document.pictureInPictureEnabled) return;
  try {
    if (document.pictureInPictureElement === video) {
      await document.exitPictureInPicture();
    } else {
      await video.requestPictureInPicture();
    }
  } catch {
    hooksRef.onToast?.("当前视频暂不支持画中画", "err");
  }
}

function toggleFullscreen() {
  const host = dom.cinemaPlayer;
  if (!host) return;
  if (document.fullscreenElement === host) {
    document.exitFullscreen?.().catch(() => {});
  } else {
    host.requestFullscreen?.().catch(() => {
      // Fallback for WebKit video fullscreen
      dom.cpVideo?.webkitEnterFullscreen?.();
    });
  }
}

function updateFullscreenButton() {
  const isFs = document.fullscreenElement === dom.cinemaPlayer;
  dom.cinemaPlayer?.classList.toggle("is-fullscreen", isFs);
  if (dom.cpFsBtn) {
    dom.cpFsBtn.innerHTML = pIcon(isFs ? "fsExit" : "fsEnter", "icon");
    dom.cpFsBtn.title = isFs ? "退出全屏 (F)" : "全屏播放 (F)";
  }
}

// ---------------- Long-Press Right Arrow Boost ----------------

function cancelRightHold() {
  if (rightHold.timer) {
    clearTimeout(rightHold.timer);
    rightHold.timer = null;
  }
  if (rightHold.boosted) {
    if (dom.cpVideo) {
      try {
        dom.cpVideo.playbackRate = rate;
      } catch {}
      if (rightHold.resumedFromPause) {
        try {
          dom.cpVideo.pause();
        } catch {}
      }
    }
    dom.cpBoostPill?.classList.remove("show");
  }
  rightHold.active = false;
  rightHold.boosted = false;
  rightHold.resumedFromPause = false;
}

// ---------------- Event Binding ----------------

function bindEvents() {
  const video = dom.cpVideo;

  // Backdrop click closes player
  dom.playerModal.addEventListener("click", (e) => {
    if (e.target === dom.playerModal) {
      closePlayer();
    }
  });

  // Close popups when clicking anywhere inside cinemaPlayer outside popup wraps
  dom.cinemaPlayer.addEventListener("click", (e) => {
    if (openPopup && !e.target.closest(".cp-pop-wrap")) {
      closeAllPopups();
    }
  });

  // Auto-hide wake tracking
  dom.cinemaPlayer.addEventListener("mousemove", wakeControls);
  dom.cinemaPlayer.addEventListener("touchstart", wakeControls, { passive: true });
  dom.cinemaPlayer.addEventListener("mouseleave", () => {
    hoverControls = false;
    wakeControls();
  });

  for (const bar of [dom.cpTopBar, dom.cpBottomBar]) {
    if (!bar) continue;
    bar.addEventListener("mouseenter", () => {
      hoverControls = true;
      wakeControls();
    });
    bar.addEventListener("mouseleave", () => {
      hoverControls = false;
      wakeControls();
    });
  }

  // Top bar buttons
  dom.cpCloseBtn?.addEventListener("click", closePlayer);
  dom.cpCancelBtn?.addEventListener("click", closePlayer);
  dom.cpExtBtn?.addEventListener("click", () => {
    const cand = getActiveCandidate();
    const targetUrl = resolvedData?.fallback_url || cand?.url || cand?.tg_link || currentItem?.url;
    if (targetUrl) openExternal(targetUrl);
  });
  dom.cpFavBtn?.addEventListener("click", () => {
    if (currentItem) hooksRef.onToggleFav?.(currentItem);
  });
  dom.cpSourceBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    togglePopup("source");
  });

  // Video stage click (toggle play/pause) & dblclick (toggle fullscreen)
  dom.cpStage?.addEventListener("click", (e) => {
    if (isEmbedMode || isLoadingState || isErrorState || isClickPlayState) return;
    if (e.target !== dom.cpVideo && e.target !== dom.cpStage) return;
    if (openPopup) {
      closeAllPopups();
      return;
    }
    if (clickPlayTimer) {
      clearTimeout(clickPlayTimer);
      clickPlayTimer = null;
      return;
    }
    clickPlayTimer = setTimeout(() => {
      clickPlayTimer = null;
      togglePlayPause(true);
    }, 180);
  });

  dom.cpStage?.addEventListener("dblclick", (e) => {
    if (isEmbedMode || isLoadingState || isErrorState) return;
    if (e.target !== dom.cpVideo && e.target !== dom.cpStage) return;
    if (clickPlayTimer) {
      clearTimeout(clickPlayTimer);
      clickPlayTimer = null;
    }
    toggleFullscreen();
  });

  // Bottom controls
  dom.cpPlayBtn?.addEventListener("click", () => togglePlayPause(false));
  dom.cpRewBtn?.addEventListener("click", () => seekBy(-10, true));
  dom.cpFwdBtn?.addEventListener("click", () => seekBy(10, true));
  dom.cpMuteBtn?.addEventListener("click", () => toggleMute(false));
  dom.cpVolSlider?.addEventListener("input", (e) => {
    setVolume(Number(e.target.value), false);
    wakeControls();
  });

  dom.cpSubBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    togglePopup("sub");
  });
  dom.cpQualityBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    togglePopup("quality");
  });
  dom.cpSpeedBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    togglePopup("speed");
  });
  dom.cpPipBtn?.addEventListener("click", togglePip);
  dom.cpFsBtn?.addEventListener("click", toggleFullscreen);

  // Progress bar scrubbing & hover time preview
  bindProgressBarEvents();

  // Video media element events
  video.addEventListener("play", () => {
    hideClickPlayOverlay();
    updatePlayPauseUI();
    wakeControls();
  });
  video.addEventListener("pause", () => {
    updatePlayPauseUI();
    wakeControls();
  });
  video.addEventListener("ended", () => {
    cancelRightHold();
    updatePlayPauseUI();
    wakeControls();
  });
  video.addEventListener("timeupdate", () => {
    updateTimeAndProgress();
    renderActiveSubtitleCue();
  });
  video.addEventListener("seeked", onVideoSeeked);
  video.addEventListener("progress", updateTimeAndProgress);
  video.addEventListener("durationchange", updateTimeAndProgress);
  video.addEventListener("waiting", () => {
    if (!isLoadingState && !isErrorState && !isEmbedMode) {
      dom.cinemaPlayer?.classList.add("is-buffering");
    }
  });
  video.addEventListener("playing", () => {
    dom.cinemaPlayer?.classList.remove("is-buffering");
    hideLoadingOverlay();
    hideClickPlayOverlay();
    updatePlayPauseUI();
    wakeControls();
  });
  video.addEventListener("canplay", () => {
    dom.cinemaPlayer?.classList.remove("is-buffering");
    hideLoadingOverlay();
  });
  video.addEventListener("error", () => {
    if (!isOpen || isEmbedMode || hlsInstance) return;
    if (!video.getAttribute("src")) return;
    handleStreamFatalError("视频解码或媒体流读取失败，可能源站防盗链或编码不受支持。");
  });
}

function bindProgressBarEvents() {
  const bar = dom.cpProgress;
  const video = dom.cpVideo;
  if (!bar || !video) return;

  const ratioFromClientX = (clientX) => {
    const rect = bar.getBoundingClientRect();
    if (!rect.width) return 0;
    return Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
  };

  const updatePreviewTip = (clientX) => {
    const dur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
    if (!dur || !dom.cpProgTip) return;
    const ratio = ratioFromClientX(clientX);
    dom.cpProgTip.textContent = fmtTime(ratio * dur);
    const rect = bar.getBoundingClientRect();
    const px = Math.min(rect.width - 26, Math.max(26, ratio * rect.width));
    dom.cpProgTip.style.left = `${px}px`;
  };

  const applyScrubRatio = (ratio, commitSeek) => {
    const pct = ratio * 100;
    if (dom.cpProgFill) dom.cpProgFill.style.width = `${pct.toFixed(2)}%`;
    if (dom.cpProgThumb) dom.cpProgThumb.style.left = `${pct.toFixed(2)}%`;
    const dur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
    if (dur > 0) {
      if (dom.cpTimeDisplay) {
        dom.cpTimeDisplay.textContent = `${fmtTime(ratio * dur)} / ${fmtTime(dur)}`;
      }
      if (commitSeek) {
        try {
          video.currentTime = ratio * dur;
        } catch {}
      }
    }
  };

  bar.addEventListener("mousemove", (e) => {
    updatePreviewTip(e.clientX);
  });

  bar.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || isEmbedMode) return;
    e.preventDefault();
    isScrubbing = true;
    bar.classList.add("scrubbing");
    try {
      bar.setPointerCapture(e.pointerId);
    } catch {}
    const ratio = ratioFromClientX(e.clientX);
    updatePreviewTip(e.clientX);
    applyScrubRatio(ratio, false);
    wakeControls();
  });

  bar.addEventListener("pointermove", (e) => {
    if (!isScrubbing) return;
    const ratio = ratioFromClientX(e.clientX);
    updatePreviewTip(e.clientX);
    applyScrubRatio(ratio, false);
  });

  const finishScrub = (e) => {
    if (!isScrubbing) return;
    isScrubbing = false;
    bar.classList.remove("scrubbing");
    try {
      bar.releasePointerCapture(e.pointerId);
    } catch {}
    const ratio = ratioFromClientX(e.clientX);
    applyScrubRatio(ratio, true);
    wakeControls();
  };

  bar.addEventListener("pointerup", finishScrub);
  bar.addEventListener("pointercancel", finishScrub);
}

// ---------------- Global Keyboard & Fullscreen Listeners (Only Active While Open) ----------------

function onDocumentKeyDown(e) {
  if (!isOpen) return;
  // Let sibling modals opened above the player (e.g. Settings Modal) handle keys/Escape
  if (document.querySelector(".modal-bg.open:not(#playerModal)")) return;

  const activeEl = document.activeElement;
  const activeTag = (activeEl?.tagName || "").toLowerCase();
  const isTextInput =
    activeTag === "textarea" ||
    activeTag === "select" ||
    (activeTag === "input" && activeEl.type !== "range");
  if (isTextInput && e.key !== "Escape") return;

  if (e.key === "Escape") {
    e.preventDefault();
    e.stopImmediatePropagation();
    if (openPopup) {
      closeAllPopups();
      return;
    }
    if (document.fullscreenElement === dom.cinemaPlayer) {
      document.exitFullscreen?.().catch(() => {});
      return;
    }
    closePlayer();
    return;
  }

  // Block search shortcuts while player is open
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    return;
  }
  if (e.ctrlKey || e.metaKey || e.altKey) return;

  const key = e.key;
  const lower = key.toLowerCase();

  if (key === " " || lower === "k") {
    e.preventDefault();
    togglePlayPause(true);
    return;
  }

  if (key === "ArrowLeft") {
    e.preventDefault();
    seekBy(e.shiftKey ? -30 : -5, true);
    return;
  }

  if (key === "ArrowRight") {
    e.preventDefault();
    if (e.shiftKey) {
      seekBy(30, true);
      return;
    }
    if (e.repeat || rightHold.active) return;

    rightHold.active = true;
    rightHold.boosted = false;
    rightHold.resumedFromPause = false;
    rightHold.timer = setTimeout(() => {
      rightHold.timer = null;
      if (!isOpen || !rightHold.active || isEmbedMode || isLoadingState || isErrorState) return;
      const video = dom.cpVideo;
      if (!video) return;
      rightHold.boosted = true;
      try {
        video.playbackRate = BOOST_RATE;
      } catch {}
      if (video.paused && !video.ended) {
        rightHold.resumedFromPause = true;
        video.play().catch(() => {});
      }
      dom.cpBoostPill?.classList.add("show");
      wakeControls();
    }, LONG_PRESS_MS);
    return;
  }

  if (key === "ArrowUp") {
    e.preventDefault();
    setVolume((muted ? 0 : volume) + 0.1, true);
    return;
  }

  if (key === "ArrowDown") {
    e.preventDefault();
    setVolume((muted ? 0 : volume) - 0.1, true);
    return;
  }

  if (lower === "m") {
    e.preventDefault();
    toggleMute(true);
    return;
  }

  if (lower === "f") {
    e.preventDefault();
    toggleFullscreen();
    return;
  }

  if (lower === "c") {
    e.preventDefault();
    toggleSubtitlesQuick();
    return;
  }

  if (key === "[") {
    e.preventDefault();
    stepPlaybackRate(-1);
    return;
  }

  if (key === "]") {
    e.preventDefault();
    stepPlaybackRate(1);
  }
}

function onDocumentKeyUp(e) {
  if (!isOpen) return;
  if (e.key !== "ArrowRight" || !rightHold.active) return;

  e.preventDefault();
  if (rightHold.timer) {
    clearTimeout(rightHold.timer);
    rightHold.timer = null;
  }

  const wasBoosted = rightHold.boosted;
  if (wasBoosted) {
    cancelRightHold();
  } else {
    rightHold.active = false;
    seekBy(5, true);
  }
}

function onWindowBlur() {
  if (rightHold.active) {
    cancelRightHold();
  }
}

function onFullscreenChange() {
  updateFullscreenButton();
  wakeControls();
}

function attachActiveGlobalListeners() {
  document.addEventListener("keydown", onDocumentKeyDown, true);
  document.addEventListener("keyup", onDocumentKeyUp, true);
  window.addEventListener("blur", onWindowBlur);
  document.addEventListener("fullscreenchange", onFullscreenChange);
}

function detachActiveGlobalListeners() {
  document.removeEventListener("keydown", onDocumentKeyDown, true);
  document.removeEventListener("keyup", onDocumentKeyUp, true);
  window.removeEventListener("blur", onWindowBlur);
  document.removeEventListener("fullscreenchange", onFullscreenChange);
}
