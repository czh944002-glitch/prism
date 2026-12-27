// Source Filter Popover (27 Sources Grouped by Category, Health Dots, Latency & Hit Counts)

import { CATEGORY_LABELS, CATEGORY_ORDER, IMAGE_CAPABLE_SOURCES, S, esc, getSourceLabel } from "./state.js";

let isOpen = false;
let hooksRef = {};

export function initSourcePopover(hooks) {
  hooksRef = hooks || {};
  const trigger = document.getElementById("sourceFilterBtn");
  const pop = document.getElementById("sourcePopover");
  if (!trigger || !pop) return;

  trigger.addEventListener("click", (e) => {
    e.stopPropagation();
    if (isOpen) closeSourcePopover();
    else openSourcePopover();
  });

  document.addEventListener("click", (e) => {
    if (!isOpen) return;
    if (pop.contains(e.target) || trigger.contains(e.target)) return;
    closeSourcePopover();
  });

  window.addEventListener("resize", () => {
    if (isOpen) positionPopover();
  });

  document.getElementById("popSelectAll")?.addEventListener("click", () => {
    const scope = getScopedSources();
    for (const s of scope) S.selectedSources.add(s.name);
    updateSourceTriggerLabel();
    renderSourcePopover();
    hooksRef.onSourcesChanged?.();
  });

  document.getElementById("popClearAll")?.addEventListener("click", () => {
    const scope = getScopedSources();
    for (const s of scope) S.selectedSources.delete(s.name);
    updateSourceTriggerLabel();
    renderSourcePopover();
  });

  document.getElementById("popOnlyHits")?.addEventListener("click", (e) => {
    S.onlyHitsInPopover = !S.onlyHitsInPopover;
    e.currentTarget.classList.toggle("on", S.onlyHitsInPopover);
    renderSourcePopover();
  });

  document.getElementById("popFreshToggle")?.addEventListener("click", (e) => {
    S.fresh = !S.fresh;
    e.currentTarget.classList.toggle("on", S.fresh);
    hooksRef.onToast?.(S.fresh ? "下次搜索将绕过缓存直查最新结果" : "已恢复缓存加速");
  });
}

export function isSourcePopoverOpen() {
  return isOpen;
}

export function openSourcePopover() {
  const trigger = document.getElementById("sourceFilterBtn");
  const pop = document.getElementById("sourcePopover");
  if (!trigger || !pop) return;
  isOpen = true;
  trigger.classList.add("open");
  pop.classList.add("open");
  renderSourcePopover();
  positionPopover();
}

export function closeSourcePopover() {
  const trigger = document.getElementById("sourceFilterBtn");
  const pop = document.getElementById("sourcePopover");
  isOpen = false;
  trigger?.classList.remove("open");
  pop?.classList.remove("open");
}

function positionPopover() {
  const trigger = document.getElementById("sourceFilterBtn");
  const pop = document.getElementById("sourcePopover");
  if (!trigger || !pop) return;

  const rect = trigger.getBoundingClientRect();
  const popWidth = Math.min(640, window.innerWidth - 24);
  let left = rect.left;
  if (left + popWidth > window.innerWidth - 12) {
    left = Math.max(12, window.innerWidth - popWidth - 12);
  }
  const top = Math.min(rect.bottom + 8, window.innerHeight - 160);
  pop.style.left = `${Math.round(left)}px`;
  pop.style.top = `${Math.round(top)}px`;
}

function getScopedSources() {
  if (S.category === "all") return S.allSources;
  if (S.category === "image") return S.allSources.filter((s) => IMAGE_CAPABLE_SOURCES.has(s.name));
  return S.allSources.filter((s) => s.category === S.category);
}

export function updateSourceTriggerLabel() {
  const numEl = document.getElementById("sourceCountNum");
  if (!numEl) return;
  const total = S.allSources.length;
  const sel = S.selectedSources.size;
  numEl.textContent = total ? `(${sel}/${total})` : `(${sel})`;
}

function healthStatus(srcName, stat) {
  if (!stat) return { cls: "", tip: "尚未在本轮检索" };
  if (stat.error) return { cls: "err", tip: `异常: ${stat.error}` };
  if (stat.skipped_reason) return { cls: "", tip: `已跳过: ${stat.skipped_reason}` };
  if (stat.ok === false) return { cls: "err", tip: "请求失败" };
  if (stat.count > 0) {
    const msPart = stat.ms != null ? ` · ${stat.ms}ms` : "";
    const filtPart = stat.filtered ? ` · 过滤 ${stat.filtered}` : "";
    return { cls: "ok", tip: `命中 ${stat.count} 条${msPart}${filtPart}` };
  }
  if (stat.ok) {
    const msPart = stat.ms != null ? ` · ${stat.ms}ms` : "";
    return { cls: "warn", tip: `连通但无命中${msPart}` };
  }
  return { cls: "", tip: "空闲" };
}

export function renderSourcePopover() {
  const body = document.getElementById("sourcePopoverBody");
  const foot = document.getElementById("sourcePopoverFoot");
  if (!body) return;

  const onlyHitsBtn = document.getElementById("popOnlyHits");
  if (onlyHitsBtn) onlyHitsBtn.classList.toggle("on", S.onlyHitsInPopover);
  const freshBtn = document.getElementById("popFreshToggle");
  if (freshBtn) freshBtn.classList.toggle("on", S.fresh);

  const groups = new Map();
  for (const cat of CATEGORY_ORDER) groups.set(cat, []);
  for (const src of S.allSources) {
    if (S.onlyHitsInPopover) {
      const st = S.sourceStats.get(src.name);
      if (!st || !st.count) continue;
    }
    const cat = src.category || "web";
    if (!groups.has(cat)) groups.set(cat, []);
    groups.get(cat).push(src);
  }

  body.innerHTML = "";
  let renderedCount = 0;

  for (const [cat, list] of groups.entries()) {
    if (!list.length) continue;
    renderedCount += list.length;

    const sec = document.createElement("div");
    const allInGroupSelected = list.every((s) => S.selectedSources.has(s.name));
    sec.innerHTML = `
      <div class="pop-group-head">
        <span class="pop-group-title">${esc(CATEGORY_LABELS[cat] || cat)} (${list.length})</span>
        <button type="button" class="pop-group-toggle" data-cat="${esc(cat)}">${allInGroupSelected ? "取消本组" : "全选本组"}</button>
      </div>
      <div class="pop-chips"></div>
    `;

    sec.querySelector(".pop-group-toggle").addEventListener("click", () => {
      if (allInGroupSelected) {
        for (const s of list) S.selectedSources.delete(s.name);
      } else {
        for (const s of list) S.selectedSources.add(s.name);
      }
      updateSourceTriggerLabel();
      renderSourcePopover();
      hooksRef.onSourcesChanged?.();
    });

    const chipsWrap = sec.querySelector(".pop-chips");
    for (const s of list) {
      const checked = S.selectedSources.has(s.name);
      const stat = S.sourceStats.get(s.name);
      const health = healthStatus(s.name, stat);
      const label = getSourceLabel(s.name);
      const needsLogin = s.name === "tg_jisou" && !S.tg.authorized;

      const statParts = [];
      if (stat && stat.ms != null) {
        statParts.push(`<span>${stat.ms}ms</span>`);
      }
      if (stat && stat.count != null) {
        statParts.push(`<span class="${stat.count > 0 ? "hit" : ""}">${stat.count}</span>`);
      }

      const chip = document.createElement("label");
      chip.className = "src-chip" + (checked ? " checked" : "");
      chip.title = needsLogin ? "未登录 Telegram（点击顶栏 TG 图标配置）" : health.tip;
      chip.innerHTML = `
        <input type="checkbox" ${checked ? "checked" : ""}>
        <span class="src-health ${health.cls}"></span>
        <span class="src-name">${esc(label)}${needsLogin ? " · 未登" : ""}</span>
        ${statParts.length ? `<span class="src-stat">${statParts.join("")}</span>` : ""}
      `;

      chip.querySelector("input").addEventListener("change", (e) => {
        if (e.target.checked) S.selectedSources.add(s.name);
        else S.selectedSources.delete(s.name);
        chip.classList.toggle("checked", e.target.checked);
        updateSourceTriggerLabel();
        hooksRef.onSourcesChanged?.();
      });

      chipsWrap.appendChild(chip);
    }

    body.appendChild(sec);
  }

  if (!renderedCount) {
    body.innerHTML = `<div style="padding:20px 0;text-align:center;color:var(--text-muted);font-size:12.5px">当前尚无命中源，关闭「仅看命中」查看全部来源。</div>`;
  }

  if (foot) {
    let okCount = 0;
    let hitCount = 0;
    for (const st of S.sourceStats.values()) {
      if (st.ok) okCount++;
      if (st.count > 0) hitCount++;
    }
    foot.innerHTML = `
      <span>已选 ${S.selectedSources.size} / ${S.allSources.length} 个来源</span>
      <span>${S.sourceStats.size ? `本轮命中 ${hitCount} 源 · 健康 ${okCount} 源` : "绿点命中 · 黄点空返 · 灰点未测"}</span>
    `;
  }
}
