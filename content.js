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
})();
