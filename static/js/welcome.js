// Warm Obsidian Minimalist Welcome Canvas (No blind-scan on empty initial query)

import { PRISM_LOGO_SVG, icon } from "./icons.js";
import { CATEGORY_LABELS, EXPLORE_TAGS, S, esc, store } from "./state.js";

export function renderWelcomeCanvas(hooks) {
  const el = document.getElementById("welcomeView");
  if (!el) return;

  const hist = store.getHist();
  const catLabel = CATEGORY_LABELS[S.category] || "全部分类";
  const srcCount = S.selectedSources.size || S.allSources.length || 27;
  const favCount = S.favs.size;
  const tgReady = Boolean(S.tg.authorized);

  el.innerHTML = `
    <div class="welcome-mark">${PRISM_LOGO_SVG}</div>
    <h1 class="welcome-title">全网聚合 · 极速流式搜片</h1>
    <p class="welcome-sub">
      当前已就绪 <strong>${srcCount}</strong> 个来源（${esc(catLabel)}）。输入番号、演员、Cos 创作者或中文关键词，结果将实时流式呈现并自动多源去重。
    </p>

    <div class="welcome-quick-row">
      <button type="button" class="welcome-quick-card" id="wOpenFavs">
        <span class="welcome-quick-ico">${icon("star", "icon")}</span>
        <div>
          <div class="welcome-quick-title">我的收藏 (${favCount})</div>
          <div class="welcome-quick-desc">快速浏览已保存的视频与资源</div>
        </div>
      </button>

      <button type="button" class="welcome-quick-card" id="wOpenTg">
        <span class="welcome-quick-ico">${icon("send", "icon")}</span>
        <div>
          <div class="welcome-quick-title">纸飞机极搜${tgReady ? " · 已连接" : ""}</div>
          <div class="welcome-quick-desc">${tgReady ? "切换 TG 专属列表直查机器人" : "配置 @kuai / @jisou 或用公开索引"}</div>
        </div>
      </button>

      <button type="button" class="welcome-quick-card" id="wOpenOffline">
        <span class="welcome-quick-ico">${icon("database", "icon")}</span>
        <div>
          <div class="welcome-quick-title">本地离线索引</div>
          <div class="welcome-quick-desc">秒查历史上浏览过的本地缓存</div>
        </div>
      </button>
    </div>

    ${
      hist.length
        ? `
      <section class="welcome-section">
        <div class="welcome-sec-head">
          <span class="welcome-sec-title">${icon("clock", "icon icon-sm")} 最近搜索</span>
          <button type="button" class="welcome-sec-action" id="wClearHist">清空历史</button>
        </div>
        <div class="welcome-pills" id="wHistPills">
          ${hist
            .slice(0, 14)
            .map(
              (h) => `
            <span class="w-pill" data-q="${esc(h)}" role="button" tabindex="0">
              <span>${esc(h)}</span>
              <button type="button" class="w-del" data-del="${esc(h)}" title="移除" aria-label="移除历史">${icon("x", "icon icon-sm")}</button>
            </span>`
            )
            .join("")}
        </div>
      </section>`
        : ""
    }

    <section class="welcome-section">
      <div class="welcome-sec-head">
        <span class="welcome-sec-title">${icon("compass", "icon icon-sm")} 一键探索</span>
        <span style="font-size:11px;color:var(--text-muted)">按 Ctrl+K 或 / 随时聚焦搜索</span>
      </div>
      <div class="welcome-pills" id="wExplorePills">
        ${EXPLORE_TAGS.map(
          (t) =>
            `<button type="button" class="w-pill" data-eq="${esc(t.q)}" data-ecat="${esc(t.cat)}">${esc(t.label)}</button>`
        ).join("")}
      </div>
    </section>
  `;

  el.querySelector("#wOpenFavs")?.addEventListener("click", () => hooks.onOpenFavs?.());
  el.querySelector("#wOpenTg")?.addEventListener("click", () => {
    if (tgReady) hooks.onSelectCategory?.("telegram");
    else hooks.onOpenTgModal?.();
  });
  el.querySelector("#wOpenOffline")?.addEventListener("click", () => hooks.onToggleOffline?.());

  el.querySelector("#wClearHist")?.addEventListener("click", () => {
    store.clearHist();
    renderWelcomeCanvas(hooks);
    hooks.onHistUpdated?.();
  });

  el.querySelectorAll("#wHistPills .w-pill").forEach((pill) => {
    pill.addEventListener("click", (e) => {
      if (e.target.closest(".w-del")) return;
      hooks.onSearchQuery?.(pill.dataset.q);
    });
    pill.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        hooks.onSearchQuery?.(pill.dataset.q);
      }
    });
  });

  el.querySelectorAll("#wHistPills .w-del").forEach((delBtn) => {
    delBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      store.removeHist(delBtn.dataset.del);
      renderWelcomeCanvas(hooks);
      hooks.onHistUpdated?.();
    });
  });

  el.querySelectorAll("#wExplorePills .w-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      hooks.onSearchQuery?.(btn.dataset.eq, btn.dataset.ecat);
    });
  });
}
