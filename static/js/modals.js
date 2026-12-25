// Modals: TG JiSou Login/Config & General Settings (Video Player owned by player.js)

import { S, esc, store } from "./state.js";
import {
  fetchConfig,
  fetchSubtitleStatus,
  fetchTgStatus,
  logoutTg,
  pollTgQr,
  saveConfig,
  saveTgConfig,
  sendTgPhoneCode,
  startTgQr,
  submitTg2fa,
  testSubtitleTranslation,
  verifyTgPhone,
} from "./api.js";
import { renderSourcePopover } from "./popover.js";

let hooksRef = {};
const subKeyState = { set: false, cleared: false };

export function initModals(hooks) {
  hooksRef = hooks || {};

  // Generic modal close triggers (skip playerModal, which is managed by player.js)
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    if (btn.dataset.closeModal === "playerModal") return;
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });
  document.querySelectorAll(".modal-bg").forEach((bg) => {
    if (bg.id === "playerModal") return;
    bg.addEventListener("click", (e) => {
      if (e.target === bg) closeModal(bg.id);
    });
  });

  // TG Login Tabs
  document.querySelectorAll("#tgLoginArea .modal-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll("#tgLoginArea .modal-tab").forEach((x) => x.classList.toggle("on", x === tab));
      document.getElementById("paneQr").style.display = tab.dataset.t === "qr" ? "" : "none";
      document.getElementById("panePhone").style.display = tab.dataset.t === "phone" ? "" : "none";
    });
  });

  document.getElementById("tgSaveBtn")?.addEventListener("click", handleSaveTgConfig);
  document.getElementById("qrStartBtn")?.addEventListener("click", handleStartQr);
  document.getElementById("qr2faBtn")?.addEventListener("click", handleQr2fa);
  document.getElementById("tgSendCodeBtn")?.addEventListener("click", handleSendPhoneCode);
  document.getElementById("tgVerifyBtn")?.addEventListener("click", handleVerifyPhone);
  document.getElementById("tgLogoutBtn")?.addEventListener("click", handleLogoutTg);

  document.getElementById("cfgSaveBtn")?.addEventListener("click", handleSaveGeneralConfig);
  document.getElementById("cfgPresetDeepSeek")?.addEventListener("click", () => applySubtitlePreset("deepseek"));
  document.getElementById("cfgPresetOllama")?.addEventListener("click", () => applySubtitlePreset("ollama"));
  document.getElementById("cfgSubKeyClearBtn")?.addEventListener("click", handleClearSubApiKey);
  document.getElementById("cfgSubApiKey")?.addEventListener("input", () => {
    const inp = document.getElementById("cfgSubApiKey");
    if (inp && inp.value.trim()) {
      subKeyState.cleared = false;
    }
  });
  document.getElementById("cfgSubTestBtn")?.addEventListener("click", handleTestSubtitleTranslation);
}

export function closeModal(id) {
  if (id === "playerModal") return;
  const modal = document.getElementById(id);
  if (!modal) return;
  modal.classList.remove("open");

  if (id === "tgModal" && S.qrTimer) {
    clearInterval(S.qrTimer);
    S.qrTimer = null;
  }
  if (!document.querySelector(".modal-bg.open") && !document.querySelector(".drawer.open")) {
    document.body.classList.remove("no-scroll");
  }
}

export function closeTopModal() {
  const open = [...document.querySelectorAll(".modal-bg.open")].filter((m) => m.id !== "playerModal");
  if (!open.length) return false;
  closeModal(open[open.length - 1].id);
  return true;
}

// ---------------- TG Modal ----------------

export function updateTgUI(tg) {
  S.tg = tg || {};
  const ok = Boolean(S.tg.authorized);
  const dot = document.getElementById("tgStatusDot");
  if (dot) {
    dot.classList.toggle("ok", ok);
    dot.classList.toggle("warn", !ok && Boolean(S.tg.configured));
  }

  const bot0 = (S.tg.bots && S.tg.bots[0]) || "kuai";
  const jump = document.getElementById("tgDirectJump");
  if (jump) {
    jump.href = `tg://resolve?domain=${encodeURIComponent(bot0)}`;
    const lbl = jump.querySelector("span");
    if (lbl) lbl.textContent = `唤起纸飞机 @${bot0}`;
  }

  const banner = document.getElementById("tgConnBanner");
  const logoutBtn = document.getElementById("tgLogoutBtn");
  const loginArea = document.getElementById("tgLoginArea");

  if (banner) {
    if (ok && S.tg.user) {
      banner.className = "form-msg ok";
      banner.textContent = `已连接 Telegram：${S.tg.user.name}${S.tg.user.username ? " (@" + S.tg.user.username + ")" : ""} · 机器人：${(S.tg.bots || []).map((b) => "@" + b).join(", ")}`;
      if (logoutBtn) logoutBtn.style.display = "";
      if (loginArea) loginArea.style.display = "none";
    } else if (S.tg.configured) {
      banner.className = "form-msg";
      banner.textContent = "已填写 API 凭据，尚未扫码或手机号登录 Telegram 账号";
      if (logoutBtn) logoutBtn.style.display = "none";
      if (loginArea) loginArea.style.display = "";
    } else {
      banner.className = "form-msg";
      banner.textContent = "尚未配置 api_id / api_hash（免登录的「TG 公开索引」已可直接使用）";
      if (logoutBtn) logoutBtn.style.display = "none";
      if (loginArea) loginArea.style.display = "";
    }
  }

  // Hot tags in TG toolbar
  const hot = S.tg.hot_tags || [];
  const hb = document.getElementById("tgHotBar");
  if (hb) {
    if (hot.length) {
      hb.classList.add("show");
      hb.innerHTML =
        `<span class="tg-toolbar-label">纸飞机热搜:</span>` +
        hot
          .slice(0, 14)
          .map((w) => `<button type="button" class="tg-hottag" data-w="${esc(w)}">${esc(w)}</button>`)
          .join("");
      hb.querySelectorAll(".tg-hottag").forEach((b) => {
        b.addEventListener("click", () => hooksRef.onSearchQuery?.(b.dataset.w));
      });
    } else {
      hb.classList.remove("show");
      hb.innerHTML = "";
    }
  }
}

export async function openTgModal() {
  const msg = document.getElementById("tgMsg");
  if (msg) {
    msg.className = "form-msg";
    msg.textContent = "";
  }
  try {
    const st = await fetchTgStatus();
    updateTgUI(st);
    document.getElementById("tgApiId").value = st.api_id || "";
    document.getElementById("tgApiHash").value = "";
    document.getElementById("tgBots").value = (st.bots || ["kuai", "jisou"]).join(", ");
    document.getElementById("tgProxy").value = st.proxy || "";
  } catch (e) {
    if (msg) {
      msg.className = "form-msg err";
      msg.textContent = "获取 TG 状态失败：" + e.message;
    }
  }
  document.getElementById("tgModal")?.classList.add("open");
  document.body.classList.add("no-scroll");
}

function setTgMsg(text, cls = "") {
  const el = document.getElementById("tgMsg");
  if (!el) return;
  el.className = "form-msg" + (cls ? " " + cls : "");
  el.textContent = text;
}

async function handleSaveTgConfig() {
  setTgMsg("保存中…");
  try {
    const d = await saveTgConfig({
      api_id: document.getElementById("tgApiId").value.trim(),
      api_hash: document.getElementById("tgApiHash").value.trim(),
      bots: document.getElementById("tgBots").value.trim(),
      proxy: document.getElementById("tgProxy").value.trim(),
    });
    if (d.error) {
      setTgMsg(d.error, "err");
      return;
    }
    updateTgUI(d);
    renderSourcePopover();
    setTgMsg("配置已保存，可点击「生成登录二维码」或使用手机号登录。", "ok");
  } catch (e) {
    setTgMsg("保存失败：" + e.message, "err");
  }
}

async function handleStartQr() {
  if (S.qrTimer) {
    clearInterval(S.qrTimer);
    S.qrTimer = null;
  }
  document.getElementById("qr2faRow").style.display = "none";
  setTgMsg("正在向 Telegram 请求二维码…");
  try {
    const d = await startTgQr();
    if (d.error) {
      setTgMsg(d.error, "err");
      return;
    }
    if (d.status === "authorized") {
      updateTgUI(await fetchTgStatus());
      renderSourcePopover();
      setTgMsg("已登录 Telegram。", "ok");
      return;
    }
    if (d.svg) {
      document.getElementById("qrImg").innerHTML = d.svg;
    }
    setTgMsg("请使用手机 Telegram 扫描二维码…");
    S.qrTimer = setInterval(async () => {
      try {
        const pd = await pollTgQr();
        if (pd.status === "authorized") {
          clearInterval(S.qrTimer);
          S.qrTimer = null;
          updateTgUI(await fetchTgStatus());
          renderSourcePopover();
          setTgMsg("扫码登录成功，现可直接使用纸飞机极搜。", "ok");
        } else if (pd.status === "need_2fa") {
          clearInterval(S.qrTimer);
          S.qrTimer = null;
          document.getElementById("qr2faRow").style.display = "";
          setTgMsg(pd.message || "请输入两步验证密码");
        } else if (pd.status === "expired" || pd.status === "error") {
          clearInterval(S.qrTimer);
          S.qrTimer = null;
          setTgMsg(pd.message || "二维码已过期，请重新生成", "err");
        }
      } catch {}
    }, 1500);
  } catch (e) {
    setTgMsg("请求二维码失败：" + e.message, "err");
  }
}

async function handleQr2fa() {
  try {
    const d = await submitTg2fa(document.getElementById("qr2faPwd").value);
    if (d.error) {
      setTgMsg(d.error, "err");
      return;
    }
    updateTgUI(await fetchTgStatus());
    renderSourcePopover();
    setTgMsg("两步验证通过，已连接。", "ok");
  } catch (e) {
    setTgMsg("验证失败：" + e.message, "err");
  }
}

async function handleSendPhoneCode() {
  setTgMsg("发送验证码中…");
  try {
    const d = await sendTgPhoneCode(document.getElementById("tgPhone").value.trim());
    setTgMsg(d.error || "验证码已发送至你的 Telegram App，请查收。", d.error ? "err" : "ok");
  } catch (e) {
    setTgMsg("发送失败：" + e.message, "err");
  }
}

async function handleVerifyPhone() {
  try {
    const d = await verifyTgPhone(
      document.getElementById("tgPhone").value.trim(),
      document.getElementById("tgCode").value.trim(),
      document.getElementById("tgPwd").value
    );
    if (d.error) {
      setTgMsg(d.error, "err");
      return;
    }
    if (d.status === "need_2fa") {
      setTgMsg(d.message || "需要两步验证密码");
      return;
    }
    updateTgUI(await fetchTgStatus());
    renderSourcePopover();
    setTgMsg("登录成功。", "ok");
  } catch (e) {
    setTgMsg("验证失败：" + e.message, "err");
  }
}

async function handleLogoutTg() {
  try {
    const d = await logoutTg();
    updateTgUI(d);
    renderSourcePopover();
    setTgMsg("已断开连接并清理本地会话。");
  } catch (e) {
    setTgMsg("登出失败：" + e.message, "err");
  }
}

// ---------------- General Settings Modal & Subtitle AI Config ----------------

function syncSubApiKeyUI() {
  const input = document.getElementById("cfgSubApiKey");
  const badge = document.getElementById("cfgSubKeyBadge");
  const clearBtn = document.getElementById("cfgSubKeyClearBtn");
  if (!input) return;

  if (subKeyState.set && !subKeyState.cleared) {
    input.placeholder = "已保存，留空不修改";
    if (badge) badge.hidden = false;
    if (clearBtn) clearBtn.hidden = false;
  } else if (subKeyState.cleared) {
    input.placeholder = "将清空已保存的 Key（保存后生效）";
    if (badge) badge.hidden = true;
    if (clearBtn) clearBtn.hidden = true;
  } else {
    input.placeholder = "输入 API Key（如 sk-...）";
    if (badge) badge.hidden = true;
    if (clearBtn) clearBtn.hidden = true;
  }
}

function getSubtitleApiKeyPayload() {
  const raw = (document.getElementById("cfgSubApiKey")?.value || "").trim();
  if (raw) return raw;
  if (subKeyState.cleared) return "";
  if (subKeyState.set) return "********";
  return "";
}

function handleClearSubApiKey() {
  const input = document.getElementById("cfgSubApiKey");
  if (input) input.value = "";
  subKeyState.set = false;
  subKeyState.cleared = true;
  syncSubApiKeyUI();
}

function applySubtitlePreset(kind) {
  const providerEl = document.getElementById("cfgSubProvider");
  const baseEl = document.getElementById("cfgSubBaseUrl");
  const modelEl = document.getElementById("cfgSubModel");
  const keyEl = document.getElementById("cfgSubApiKey");
  if (!providerEl || !baseEl || !modelEl) return;

  if (kind === "deepseek") {
    providerEl.value = "deepseek";
    baseEl.value = "https://api.deepseek.com/v1";
    modelEl.value = "deepseek-chat";
    hooksRef.onToast?.(
      subKeyState.set ? "已填入 DeepSeek 预设" : "已填入 DeepSeek 预设，请填写 API Key",
      "ok"
    );
    if (!subKeyState.set && keyEl && !keyEl.value.trim()) {
      keyEl.focus();
    }
  } else if (kind === "ollama") {
    providerEl.value = "ollama";
    baseEl.value = "http://127.0.0.1:11434/v1";
    modelEl.value = "qwen2.5:7b";
    hooksRef.onToast?.("已填入本地 Ollama 预设（无需 API Key）", "ok");
  }
}

async function refreshSubtitleEngineStatus() {
  const bar = document.getElementById("subStatusBar");
  if (!bar) return;
  bar.innerHTML = `<span class="sub-status-chip is-muted">正在检测本地字幕引擎状态…</span>`;

  const st = await fetchSubtitleStatus();
  if (!st || st.unsupported || !st.ok) {
    const tip =
      st && !st.unsupported && st.error
        ? `本地字幕引擎：待启用（${st.error}）`
        : "本地字幕引擎：待启用";
    bar.innerHTML = `<span class="sub-status-chip is-muted">${esc(tip)}</span>`;
    return;
  }

  const chips = [];
  if (st.gpu || String(st.device || "").toLowerCase() === "cuda") {
    chips.push(`<span class="sub-status-chip is-ok">GPU · CUDA 就绪</span>`);
  } else {
    chips.push(`<span class="sub-status-chip is-warn">CPU 模式</span>`);
  }

  if (st.whisper_installed) {
    const modelTxt = st.model ? ` ${st.model}` : "";
    const cacheTxt = st.model_cached ? " · 已缓存" : " · 首次自动下载";
    chips.push(`<span class="sub-status-chip is-ok">Whisper${esc(modelTxt)}${cacheTxt}</span>`);
  } else {
    chips.push(`<span class="sub-status-chip is-err">未安装 Whisper</span>`);
  }

  if (st.ffmpeg) {
    chips.push(`<span class="sub-status-chip is-ok">ffmpeg 就绪</span>`);
  } else {
    chips.push(`<span class="sub-status-chip is-err">缺少 ffmpeg</span>`);
  }

  if (st.ai_configured) {
    chips.push(`<span class="sub-status-chip is-accent">AI 翻译已就绪 (${esc(st.provider || "auto")})</span>`);
  } else {
    chips.push(`<span class="sub-status-chip is-muted">翻译：免费回退 (${esc(st.provider || "auto")})</span>`);
  }

  if (st.error) {
    chips.push(`<span class="sub-status-chip is-err" title="${esc(st.error)}">${esc(st.error)}</span>`);
  }

  bar.innerHTML = chips.join("");
}

async function handleTestSubtitleTranslation() {
  const btn = document.getElementById("cfgSubTestBtn");
  const box = document.getElementById("cfgSubTestResult");
  if (!btn || !box) return;

  btn.disabled = true;
  const origText = btn.textContent;
  btn.textContent = "测试中…";
  box.hidden = false;
  box.className = "sub-test-result";
  box.textContent = "正在请求翻译测试…";

  try {
    const payload = {
      provider: document.getElementById("cfgSubProvider")?.value || "auto",
      base_url: (document.getElementById("cfgSubBaseUrl")?.value || "").trim(),
      model: (document.getElementById("cfgSubModel")?.value || "").trim(),
      api_key: getSubtitleApiKeyPayload(),
      sample_text: "今夜は月が綺麗ですね、もう少し一緒にいてくれますか？",
    };
    const res = await testSubtitleTranslation(payload);
    if (res && res.ok) {
      const used = res.provider_used || payload.provider || "auto";
      const fb = res.fallback_used ? "（已自动降级）" : "";
      const ms = res.elapsed_ms != null ? `${res.elapsed_ms}ms` : "";
      box.className = "sub-test-result " + (res.fallback_used ? "is-warn" : "is-ok");
      box.innerHTML = `
        <div class="sub-test-meta">引擎：<strong>${esc(used)}</strong>${esc(fb)}${ms ? ` · 耗时 ${esc(ms)}` : ""}</div>
        <div class="sub-test-out">译文：${esc(res.translated || "(空)")}</div>
      `;
    } else if (res && res.unsupported) {
      box.className = "sub-test-result is-warn";
      box.textContent = "后端尚未启用 /api/subtitles/test 接口，可先保存配置等待引擎上线。";
    } else {
      box.className = "sub-test-result is-err";
      box.textContent = (res && res.error) || "翻译测试失败，请检查 Base URL、模型名与 API Key。";
    }
  } catch (e) {
    box.className = "sub-test-result is-err";
    box.textContent = "测试请求失败：" + (e?.message || "网络异常");
  } finally {
    btn.disabled = false;
    btn.textContent = origText;
  }
}

export async function openCfgModal(opts = {}) {
  const msg = document.getElementById("cfgMsg");
  if (msg) {
    msg.className = "form-msg";
    msg.textContent = "";
  }
  const testRes = document.getElementById("cfgSubTestResult");
  if (testRes) {
    testRes.hidden = true;
    testRes.textContent = "";
  }

  try {
    const cfg = await fetchConfig();
    document.getElementById("cfgProxy").value = cfg.proxy || "";
    document.getElementById("cfgTtl").value = cfg.cache_ttl ?? 300;
    document.getElementById("cfgRedgifs").value = cfg.sources?.redgifs?.user_token || "";
    document.getElementById("cfgTgChannels").value = (cfg.sources?.tg_web?.channels || []).join("\n");
    document.getElementById("cfgStrict").checked = S.strict;

    const subProvider = document.getElementById("cfgSubProvider");
    const subBase = document.getElementById("cfgSubBaseUrl");
    const subModel = document.getElementById("cfgSubModel");
    const subKey = document.getElementById("cfgSubApiKey");
    const subWhisper = document.getElementById("cfgSubWhisperModel");
    const subLang = document.getElementById("cfgSubSourceLang");

    if (subProvider) subProvider.value = cfg.subtitle_provider || "auto";
    if (subBase) subBase.value = cfg.subtitle_ai_base_url || "";
    if (subModel) subModel.value = cfg.subtitle_ai_model || "";
    if (subWhisper) subWhisper.value = cfg.subtitle_whisper_model || "large-v3-turbo";
    if (subLang) subLang.value = cfg.subtitle_source_lang || "auto";
    if (subKey) subKey.value = "";

    subKeyState.set = Boolean(cfg.subtitle_ai_api_key_set || cfg.subtitle_ai_api_key === "********");
    subKeyState.cleared = false;
    syncSubApiKeyUI();
  } catch (e) {
    if (msg) {
      msg.className = "form-msg err";
      msg.textContent = "加载配置失败：" + e.message;
    }
  }

  const modal = document.getElementById("cfgModal");
  modal?.classList.add("open");
  document.body.classList.add("no-scroll");

  refreshSubtitleEngineStatus();

  if (opts && opts.focusSubtitles) {
    requestAnimationFrame(() => {
      document.getElementById("cfgSubtitleSection")?.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
    });
  }
}

async function handleSaveGeneralConfig() {
  const msg = document.getElementById("cfgMsg");
  S.strict = document.getElementById("cfgStrict").checked;
  store.setStrict(S.strict);

  const rawKeyTyped = (document.getElementById("cfgSubApiKey")?.value || "").trim();
  const subPayload = {
    subtitle_provider: document.getElementById("cfgSubProvider")?.value || "auto",
    subtitle_ai_base_url: (document.getElementById("cfgSubBaseUrl")?.value || "").trim(),
    subtitle_ai_model: (document.getElementById("cfgSubModel")?.value || "").trim(),
    subtitle_ai_api_key: getSubtitleApiKeyPayload(),
    subtitle_whisper_model: document.getElementById("cfgSubWhisperModel")?.value || "large-v3-turbo",
    subtitle_source_lang: document.getElementById("cfgSubSourceLang")?.value || "auto",
  };

  try {
    const d = await saveConfig({
      proxy: document.getElementById("cfgProxy").value.trim(),
      cache_ttl: Number(document.getElementById("cfgTtl").value || 300),
      redgifs_token: document.getElementById("cfgRedgifs").value.trim(),
      tg_channels: document.getElementById("cfgTgChannels").value.trim(),
      ...subPayload,
    });
    if (msg) {
      msg.className = "form-msg " + (d.error ? "err" : "ok");
      msg.textContent = d.error || "设置已保存并热生效。";
    }
    if (!d.error) {
      if (rawKeyTyped) {
        subKeyState.set = true;
        subKeyState.cleared = false;
        const keyInput = document.getElementById("cfgSubApiKey");
        if (keyInput) keyInput.value = "";
      } else if (subKeyState.cleared) {
        subKeyState.set = false;
        subKeyState.cleared = false;
      }
      syncSubApiKeyUI();
      refreshSubtitleEngineStatus();
      hooksRef.onSubtitleConfigSaved?.(subPayload);
      hooksRef.onToast?.("设置已保存", "ok");
    }
  } catch (e) {
    if (msg) {
      msg.className = "form-msg err";
      msg.textContent = "保存失败：" + e.message;
    }
  }
}
