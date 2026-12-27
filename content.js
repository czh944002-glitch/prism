(function () {
  if (window.top !== window.self) return;
  let btn = null;
  let timer = null;

  function removeBtn() {
    if (btn) { btn.remove(); btn = null; }
  }

  function isEditable(el) {
    if (!el) return false;
    const tag = el.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || el.isContentEditable;
  }

  document.addEventListener("mouseup", (e) => {
    if (btn && e.target === btn) return;
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (isEditable(document.activeElement)) { removeBtn(); return; }
      const sel = window.getSelection();
      const text = sel ? String(sel).replace(/\s+/g, " ").trim() : "";
      if (!text || text.length < 2 || text.length > 120 || sel.rangeCount === 0) { removeBtn(); return; }
      const rect = sel.getRangeAt(0).getBoundingClientRect();
      if (!rect || (rect.width === 0 && rect.height === 0)) { removeBtn(); return; }
      if (!btn) {
        btn = document.createElement("button");
        btn.id = "prism-quick-btn";
        btn.type = "button";
        btn.textContent = "◈ 搜索";
        btn.addEventListener("mousedown", (ev) => { ev.preventDefault(); ev.stopPropagation(); });
        btn.addEventListener("click", (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          chrome.runtime.sendMessage({ type: "prism-open", q: text });
          removeBtn();
        });
        document.documentElement.appendChild(btn);
      }
      const left = Math.max(8, Math.min(window.innerWidth - 96, rect.left + rect.width / 2 - 40));
      const top = Math.max(8, rect.top - 42);
      btn.style.left = left + "px";
      btn.style.top = top + "px";
    }, 120);
  });

  document.addEventListener("mousedown", (e) => {
    if (btn && e.target !== btn) removeBtn();
  });
  window.addEventListener("scroll", () => removeBtn(), true);

  // 仅当用户在扩展弹窗主动点击「同步本页」或「送进 Prism 播放」时，提取当前已加载页面上的可见条目
  function absUrl(u) {
    if (!u) return "";
    try { return new URL(u, location.href).href; } catch { return ""; }
  }

  function extractThumb(el) {
    if (!el) return "";
    const bgNode = el.querySelector("[z-bg-loader-url]");
    if (bgNode) {
      const z = bgNode.getAttribute("z-bg-loader-url");
      if (z && /^https?:\/\//i.test(z)) return z;
    }
    const img = el.querySelector("img");
    if (img) {
      for (const attr of ["data-src", "data-original", "src"]) {
        const v = img.getAttribute(attr) || "";
        if (v && /^https?:\/\//i.test(v) && !/404\.|placeholder|blank\.gif/i.test(v)) return v;
      }
    }
    const styled = el.querySelector('[style*="background-image"]');
    if (styled) {
      const m = (styled.getAttribute("style") || "").match(/url\(["']?(https?:\/\/[^"')]+)["']?\)/i);
      if (m) return m[1];
    }
    return "";
  }

  function extractVisiblePage() {
    const out = [];
    const seen = new Set();
    const push = (it) => {
      if (!it || !it.url || !it.title || seen.has(it.url)) return;
      if (!/^https?:\/\//i.test(it.url)) return;
      seen.add(it.url);
      out.push(it);
    };

    const articles = document.querySelectorAll("article");
    for (const art of articles) {
      const a = art.querySelector('a[href*="/archives/"], h2 a[href], a[href]');
      const href = a ? absUrl(a.getAttribute("href")) : "";
      const titleEl = art.querySelector("h2, .post-card-title, .entry-title, .title");
      const title = ((titleEl ? titleEl.textContent : (a ? (a.getAttribute("title") || a.textContent) : "")) || "").replace(/\s+/g, " ").trim();
      if (!href || !title || title.length < 2) continue;
      const thumb = extractThumb(art);
      const tags = [...art.querySelectorAll(".post-card-info span, .tags a, .category a")]
        .map((x) => (x.textContent || "").replace(/[•·]/g, "").trim())
        .filter((t) => t && t.length <= 24 && !/\d{4}\s*年/.test(t))
        .slice(0, 5);
      push({ url: href, title, thumb, tags, kind: "video" });
      if (out.length >= 60) break;
    }

    const h1 = document.querySelector("h1")?.textContent || "";
    const ogTitle = document.querySelector('meta[property="og:title"]')?.getAttribute("content") || "";
    const curTitle = (h1 || ogTitle || document.title || "").replace(/\s+/g, " ").trim();
    const ogImg = document.querySelector('meta[property="og:image"]')?.getAttribute("content") || extractThumb(document.body);
    const current = {
      url: location.href,
      title: curTitle || location.hostname,
      thumb: absUrl(ogImg),
      tags: [],
      kind: "video",
    };
    if (out.length === 0 && current.title) {
      push(current);
    }
    return {
      items: out,
      current,
      site_label: location.hostname.replace(/^www\./, ""),
    };
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg && msg.type === "prism-extract-page") {
      try {
        sendResponse({ ok: true, ...extractVisiblePage() });
      } catch (e) {
        sendResponse({ ok: false, error: String(e) });
      }
      return true;
    }
    return false;
  });
})();
