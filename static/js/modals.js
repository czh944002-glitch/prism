// Modals: TG JiSou Login/Config, General Settings, Inline Video Player

import { S, esc, store } from "./state.js";
import {
  fetchConfig,
  fetchTgStatus,
  logoutTg,
  openExternal,
  pollTgQr,
  saveConfig,
  saveTgConfig,
  sendTgPhoneCode,
  startTgQr,
  submitTg2fa,
  verifyTgPhone,
} from "./api.js";
import { renderSourcePopover } from "./popover.js";

let hooksRef = {};

export function initModals(hooks) {
  hooksRef = hooks || {};

  // Generic modal close triggers
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });
  document.querySelectorAll(".modal-bg").forEach((bg) => {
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

  // Player external link (handles pywebview open)
  document.getElementById("playerExtLink")?.addEventListener("click", (e) => {
    const href = e.currentTarget.getAttribute("href") || "";
    if (window.pywebview && href && href !== "#") {
      e.preventDefault();
      openExternal(href);
    }
  });
}

export function closeModal(id) {
  const modal = document.getElementById(id);
  if (!modal) return;
  modal.classList.remove("open");

  if (id === "playerModal") {
    const stage = document.getElementById("playerStage");
    if (stage) {
      const v = stage.querySelector("video");
      if (v) {
        try {
          v.pause();
          v.removeAttribute("src");
          v.src = "";
          v.load();
        } catch {}
      }
      stage.innerHTML = "";
    }
  }
  if (id === "tgModal" && S.qrTimer) {
    clearInterval(S.qrTimer);
    S.qrTimer = null;
  }
  if (!document.querySelector(".modal-bg.open") && !document.querySelector(".drawer.open")) {
    document.body.classList.remove("no-scroll");
  }
}

export function closeTopModal() {
  const open = [...document.querySelectorAll(".modal-bg.open")];
  if (!open.length) return false;
  closeModal(open[open.length - 1].id);
  return true;
}

// ---------------- Inline Player Modal ----------------

export function openPlayerModal(it) {
  if (!it) return;
  const stage = document.getElementById("playerStage");
  const title = document.getElementById("playerTitle");
  const ext = document.getElementById("playerExtLink");
  if (!stage) return;

  if (it.embed) {
    stage.innerHTML = `<iframe src="${esc(it.embed)}" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen referrerpolicy="no-referrer"></iframe>`;
  } else if (it.preview_resolved || (it.media_proxy && it.media_proxy[0])) {
    const src = it.preview_resolved || it.media_proxy[0];
    stage.innerHTML = `<video src="${esc(src)}" controls autoplay loop playsinline></video>`;
  } else {
    openExternal(it.url);
    return;
  }

  if (title) title.textContent = it.title || "";
  if (ext) ext.href = it.url || "#";

  document.getElementById("playerModal")?.classList.add("open");
  document.body.classList.add("no-scroll");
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

// ---------------- General Settings Modal ----------------

export async function openCfgModal() {
  const msg = document.getElementById("cfgMsg");
  if (msg) {
    msg.className = "form-msg";
    msg.textContent = "";
  }
  try {
    const cfg = await fetchConfig();
    document.getElementById("cfgProxy").value = cfg.proxy || "";
    document.getElementById("cfgTtl").value = cfg.cache_ttl ?? 300;
    document.getElementById("cfgRedgifs").value = cfg.sources?.redgifs?.user_token || "";
    document.getElementById("cfgTgChannels").value = (cfg.sources?.tg_web?.channels || []).join("\n");
    document.getElementById("cfgStrict").checked = S.strict;
  } catch (e) {
    if (msg) {
      msg.className = "form-msg err";
      msg.textContent = "加载配置失败：" + e.message;
    }
  }
  document.getElementById("cfgModal")?.classList.add("open");
  document.body.classList.add("no-scroll");
}

async function handleSaveGeneralConfig() {
  const msg = document.getElementById("cfgMsg");
  S.strict = document.getElementById("cfgStrict").checked;
  store.setStrict(S.strict);

  const enabledSources = {};
  for (const s of S.allSources) {
    enabledSources[s.name] = S.selectedSources.has(s.name);
  }

  try {
    const d = await saveConfig({
      proxy: document.getElementById("cfgProxy").value.trim(),
      cache_ttl: Number(document.getElementById("cfgTtl").value || 300),
      redgifs_token: document.getElementById("cfgRedgifs").value.trim(),
      tg_channels: document.getElementById("cfgTgChannels").value.trim(),
      enabled_sources: enabledSources,
    });
    if (msg) {
      msg.className = "form-msg " + (d.error ? "err" : "ok");
      msg.textContent = d.error || "设置已保存并热生效。";
    }
    if (!d.error) hooksRef.onToast?.("设置已保存", "ok");
  } catch (e) {
    if (msg) {
      msg.className = "form-msg err";
      msg.textContent = "保存失败：" + e.message;
    }
  }
}
