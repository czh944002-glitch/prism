#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Prism 2.0 独立桌面小应用（Edge WebView2 原生窗口，自动内嵌本地服务）。

双击 Prism.vbs（无黑框）或运行 python app.py 启动。
所有缓存与 WebView2 用户数据均存放在 D:\NEW\prism-data。
"""
from __future__ import annotations

import ctypes
import json
import os
import socket
import sys

sys.dont_write_bytecode = True

import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT.parent / "prism-data" / "webview"
ICON_PATH = ROOT / "static" / "prism.ico"

# Warm Obsidian canvas background (#110F0E) & matching Win11 DWM caption COLORREF (0x00BBGGRR)
WARM_BG_HEX = "#110F0E"
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36
CAPTION_COLORREF = 0x000E0F11  # #110F0E -> R=17, G=15, B=14
TEXT_COLORREF = 0x00EAEFF5     # #F5EFEA -> R=245, G=239, B=234

# Win32 icon constants
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 确保 WebView2 缓存目录落在 D 盘
DATA_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("WEBVIEW2_USER_DATA_FOLDER", str(DATA_DIR))

import server  # noqa: E402


def _collect_window_hwnds(win, title: str) -> list[int]:
    """Collect native HWND(s) for the pywebview window on Windows."""
    hwnds: list[int] = []
    try:
        native = getattr(win, "native", None)
        handle = getattr(native, "Handle", None) if native is not None else None
        if handle is not None:
            for meth in ("ToInt64", "ToInt32"):
                fn = getattr(handle, meth, None)
                if callable(fn):
                    val = int(fn())
                    if val:
                        hwnds.append(val)
                        break
            else:
                val = int(handle)
                if val:
                    hwnds.append(val)
    except Exception:
        pass

    if not hwnds and sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            hwnd = int(user32.FindWindowW(None, title) or 0)
            if hwnd:
                hwnds.append(hwnd)
        except Exception:
            pass

    if not hwnds and sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            cur_pid = os.getpid()
            WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

            def _cb(h, _lparam):
                pid = ctypes.c_ulong(0)
                user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                if pid.value == cur_pid and user32.IsWindowVisible(h):
                    hwnds.append(int(h))
                return True

            user32.EnumWindows(WNDENUMPROC(_cb), 0)
        except Exception:
            pass

    # Deduplicate preserving order
    seen: set[int] = set()
    uniq: list[int] = []
    for h in hwnds:
        if h and h not in seen:
            seen.add(h)
            uniq.append(h)
    return uniq


def _set_dark_titlebar_hwnd(hwnd: int) -> bool:
    """Apply DWM dark titlebar & Warm Obsidian caption color to a Windows HWND."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        dwmapi = ctypes.windll.dwmapi
        h = ctypes.c_void_p(hwnd)
        dark = ctypes.c_int(1)
        rc = dwmapi.DwmSetWindowAttribute(
            h, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark), ctypes.sizeof(dark)
        )
        if rc != 0:
            dwmapi.DwmSetWindowAttribute(
                h, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, ctypes.byref(dark), ctypes.sizeof(dark)
            )
        # Windows 11+: tint titlebar directly to #110F0E & warm off-white title text
        cap = ctypes.c_uint32(CAPTION_COLORREF)
        dwmapi.DwmSetWindowAttribute(
            h, DWMWA_CAPTION_COLOR, ctypes.byref(cap), ctypes.sizeof(cap)
        )
        txt = ctypes.c_uint32(TEXT_COLORREF)
        dwmapi.DwmSetWindowAttribute(
            h, DWMWA_TEXT_COLOR, ctypes.byref(txt), ctypes.sizeof(txt)
        )
        return True
    except Exception:
        return False


def _apply_window_icon_hwnd(hwnd: int, icon_path: Path = ICON_PATH) -> bool:
    """Apply multi-size .ico to a Windows HWND via LoadImageW + WM_SETICON."""
    if sys.platform != "win32" or not hwnd or not icon_path.exists():
        return False
    try:
        user32 = ctypes.windll.user32
        user32.LoadImageW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_wchar_p,
            ctypes.c_uint,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        user32.LoadImageW.restype = ctypes.c_void_p
        user32.SendMessageW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_size_t,
            ctypes.c_void_p,
        ]
        user32.SendMessageW.restype = ctypes.c_ssize_t

        icon_str = str(icon_path)
        h_small = user32.LoadImageW(None, icon_str, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        h_big = user32.LoadImageW(None, icon_str, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        applied = False
        h = ctypes.c_void_p(hwnd)
        if h_small:
            user32.SendMessageW(h, WM_SETICON, ICON_SMALL, h_small)
            applied = True
        if h_big:
            user32.SendMessageW(h, WM_SETICON, ICON_BIG, h_big)
            applied = True
        return applied
    except Exception:
        return False


def _apply_dark_titlebar(win, title: str, retries: int = 12) -> None:
    """Retry briefly until the native HWND is realized, then apply dark titlebar and window icon."""
    if sys.platform != "win32":
        return
    for _ in range(max(1, retries)):
        hwnds = _collect_window_hwnds(win, title)
        if hwnds:
            for hwnd in hwnds:
                _set_dark_titlebar_hwnd(hwnd)
                _apply_window_icon_hwnd(hwnd, ICON_PATH)
            return
        time.sleep(0.12)


def _probe_prism_v2(host: str, port: int) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://{host}:{port}/health", timeout=1.2) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
            return bool(d.get("ok") and str(d.get("version", "")).startswith("2."))
    except Exception:
        return False


def _start_embedded_server(host: str, preferred_port: int) -> tuple[ThreadingHTTPServer | None, int]:
    if _probe_prism_v2(host, preferred_port):
        return None, preferred_port

    server.STATE = server.build_state()
    srv = None
    port = preferred_port
    try:
        srv = server.PrismHTTPServer((host, preferred_port), server.Handler)
    except OSError:
        # 端口被旧版或其它程序占用时，自动挑一个空闲端口保证小应用必能打开
        srv = server.PrismHTTPServer((host, 0), server.Handler)
        port = srv.server_address[1]
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, name="prism-http", daemon=True)
    t.start()
    return srv, port


def _focus_hwnd(hwnd: int) -> None:
    if sys.platform != "win32" or not hwnd:
        return
    try:
        user32 = ctypes.windll.user32
        user32.ShowWindow(ctypes.c_void_p(hwnd), 9)  # SW_RESTORE
        user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
    except Exception:
        pass


# 注入到桌面端可见内置浏览窗口底部的轻量工具条：
# 仅在用户主动点击按钮时，把当前已加载页面的条目同步进 Prism 本地库或送进 Prism 影院播放。
_INAPP_TOOLBAR_JS = r"""
(function(){
  if (window.top !== window.self) return;
  if (document.getElementById('prism-inapp-bar')) return;

  function absUrl(u) {
    if (!u) return '';
    try { return new URL(u, location.href).href; } catch { return ''; }
  }

  function extractThumb(el) {
    if (!el) return '';
    const bgNode = el.querySelector('[z-bg-loader-url]');
    if (bgNode) {
      const z = bgNode.getAttribute('z-bg-loader-url');
      if (z && /^https?:\/\//i.test(z)) return z;
    }
    const img = el.querySelector('img');
    if (img) {
      for (const attr of ['data-src', 'data-original', 'src']) {
        const v = img.getAttribute(attr) || '';
        if (v && /^https?:\/\//i.test(v) && !/404\.|placeholder|blank\.gif/i.test(v)) return v;
      }
    }
    const styled = el.querySelector('[style*="background-image"]');
    if (styled) {
      const m = (styled.getAttribute('style') || '').match(/url\(["']?(https?:\/\/[^"')]+)["']?\)/i);
      if (m) return m[1];
    }
    return '';
  }

  function extractPageItems() {
    const out = [];
    const seen = new Set();
    const push = (it) => {
      if (!it || !it.url || !it.title || seen.has(it.url)) return;
      if (!/^https?:\/\//i.test(it.url)) return;
      seen.add(it.url);
      out.push(it);
    };

    // 1. Typecho / Mirages 文章卡片（每日大赛、51爆料网等）
    const articles = document.querySelectorAll('article');
    for (const art of articles) {
      const a = art.querySelector('a[href*="/archives/"], h2 a[href], a[href]');
      const href = a ? absUrl(a.getAttribute('href')) : '';
      const titleEl = art.querySelector('h2, .post-card-title, .entry-title, .title');
      const title = ((titleEl ? titleEl.textContent : (a ? (a.getAttribute('title') || a.textContent) : '')) || '').replace(/\s+/g, ' ').trim();
      if (!href || !title || title.length < 2) continue;
      const thumb = extractThumb(art);
      const tags = [...art.querySelectorAll('.post-card-info span, .tags a, .category a')]
        .map(x => (x.textContent || '').replace(/[•·]/g, '').trim())
        .filter(t => t && t.length <= 24 && !/\d{4}\s*年/.test(t))
        .slice(0, 5);
      push({ url: href, title, thumb, tags, kind: 'video' });
      if (out.length >= 60) break;
    }

    // 2. 若未扫到文章列表，尝试通用视频卡片或直接收录当前详情页
    if (out.length === 0) {
      const ogTitle = document.querySelector('meta[property="og:title"]')?.getAttribute('content') || '';
      const h1 = document.querySelector('h1')?.textContent || '';
      const title = (h1 || ogTitle || document.title || '').replace(/\s+/g, ' ').trim();
      const ogImg = document.querySelector('meta[property="og:image"]')?.getAttribute('content') || extractThumb(document.body);
      if (title) {
        push({ url: location.href, title, thumb: absUrl(ogImg), tags: [], kind: 'video' });
      }
    }
    return out;
  }

  function extractCurrentVideo() {
    const h1 = document.querySelector('h1')?.textContent || '';
    const ogTitle = document.querySelector('meta[property="og:title"]')?.getAttribute('content') || '';
    const title = (h1 || ogTitle || document.title || location.href).replace(/\s+/g, ' ').trim();
    const ogImg = document.querySelector('meta[property="og:image"]')?.getAttribute('content') || '';
    return { url: location.href, title, thumb: absUrl(ogImg), tags: [], kind: 'video' };
  }

  const bar = document.createElement('div');
  bar.id = 'prism-inapp-bar';
  bar.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:2147483646;display:flex;align-items:center;gap:6px;padding:7px 10px;border-radius:999px;background:rgba(17,15,14,0.92);border:1px solid rgba(229,138,60,0.45);box-shadow:0 10px 30px rgba(0,0,0,0.55);font:12.5px/1.2 -apple-system,Segoe UI,PingFang SC,Microsoft YaHei UI,sans-serif;color:#F5EFEA;backdrop-filter:blur(10px);';

  function mkBtn(text, accent) {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = text;
    b.style.cssText = accent
      ? 'border:0;border-radius:999px;padding:6px 11px;background:#E58A3C;color:#16110D;font-weight:700;cursor:pointer;font-size:12px;'
      : 'border:1px solid rgba(255,240,224,0.16);border-radius:999px;padding:6px 10px;background:rgba(255,240,224,0.06);color:#F5EFEA;font-weight:500;cursor:pointer;font-size:12px;';
    return b;
  }

  const msg = document.createElement('span');
  msg.style.cssText = 'font-size:11.5px;color:#F2A45A;max-width:200px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:none;padding:0 4px;';
  function flash(t) {
    msg.textContent = t;
    msg.style.display = 'inline';
    clearTimeout(msg._t);
    msg._t = setTimeout(() => { msg.style.display = 'none'; }, 3200);
  }

  const syncBtn = mkBtn('📥 同步本页到 Prism', true);
  syncBtn.onclick = async () => {
    const items = extractPageItems();
    if (!items.length) { flash('当前页未发现可同步条目'); return; }
    try {
      const res = await window.pywebview.api.sync_page({ items, site_label: location.hostname.replace(/^www\./, '') });
      flash(res && res.ok ? ('已同步 ' + res.count + ' 条到 Prism') : ('同步失败: ' + (res && res.error || '')));
    } catch (e) { flash('同步异常'); }
  };

  const playBtn = mkBtn('▶ Prism 影院播放', false);
  playBtn.onclick = async () => {
    const cur = extractCurrentVideo();
    try {
      const res = await window.pywebview.api.play_in_prism({ items: [cur], play_now: true, site_label: location.hostname.replace(/^www\./, '') });
      flash(res && res.ok ? '已发送到 Prism 播放器' : '发送失败');
    } catch (e) { flash('发送失败'); }
  };

  const favBtn = mkBtn('⭐ 收藏此页', false);
  favBtn.onclick = async () => {
    const cur = extractCurrentVideo();
    try {
      const res = await window.pywebview.api.sync_page({ items: [cur], add_fav: true, site_label: location.hostname.replace(/^www\./, '') });
      flash(res && res.ok ? '已加入 Prism 收藏' : '收藏失败');
    } catch (e) { flash('收藏失败'); }
  };

  const closeBtn = mkBtn('×', false);
  closeBtn.style.padding = '5px 8px';
  closeBtn.title = '隐藏工具条';
  closeBtn.onclick = () => bar.remove();

  bar.append(syncBtn, playBtn, favBtn, msg, closeBtn);
  document.documentElement.appendChild(bar);
})();
"""


class _BrowserBridgeApi:
    """暴露给内置浏览子窗口的受信任本地桥接 API。"""
    def __init__(self, focus_main_fn):
        self._focus_main = focus_main_fn

    def sync_page(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            return {"ok": False, "error": "invalid payload"}
        return server.import_page_items(payload)

    def play_in_prism(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            return {"ok": False, "error": "invalid payload"}
        payload = {**payload, "play_now": True}
        res = server.import_page_items(payload)
        if res.get("ok"):
            self._focus_main()
        return res


class _MainDesktopApi:
    """暴露给主 Prism 窗口的本地桥接 API（打开可见内置浏览窗口）。"""
    def __init__(self, open_browser_fn):
        self._open_browser = open_browser_fn

    def open_browser(self, url: str, title: str = "") -> dict:
        self._open_browser(url, title)
        return {"ok": True, "mode": "in_app"}


def main() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Prism.Desktop.2")
        except Exception:
            pass

    cfg = server.load_config()
    host = os.environ.get("PRISM_HOST") or cfg.get("host") or "127.0.0.1"
    preferred_port = int(os.environ.get("PRISM_PORT") or cfg.get("port") or 8765)
    srv, port = _start_embedded_server(host, preferred_port)
    url = f"http://{host}:{port}/"

    # 等待本地端口可访问
    for _ in range(30):
        try:
            with socket.create_connection((host, port), timeout=0.3):
                break
        except OSError:
            time.sleep(0.05)

    try:
        import webview
    except Exception:
        # 万一环境缺少 pywebview，自动回退用默认浏览器以应用模式打开
        import webbrowser
        webbrowser.open(url)
        if srv is not None:
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                srv.shutdown()
                srv.server_close()
        return

    title = "Prism 2.0 — 全网聚合 & 纸飞机极搜"
    browser_lock = threading.Lock()
    browser_holder: dict = {"win": None}
    main_holder: dict = {"win": None}

    def _focus_main() -> None:
        mwin = main_holder.get("win")
        if not mwin:
            return
        for h in _collect_window_hwnds(mwin, title):
            _focus_hwnd(h)

    def _notify_main(ev: dict) -> None:
        mwin = main_holder.get("win")
        if not mwin:
            return
        try:
            js = f"window.__prismOnImportEvent && window.__prismOnImportEvent({json.dumps(ev, ensure_ascii=False)});"
            mwin.evaluate_js(js)
        except Exception:
            pass

    browser_api = _BrowserBridgeApi(_focus_main)

    def _open_inapp_browser(target_url: str, win_title: str = "") -> None:
        b_title = (win_title or "Prism 应用内浏览").strip()

        def _worker() -> None:
            with browser_lock:
                bwin = browser_holder.get("win")
                if bwin is not None:
                    try:
                        bwin.set_title(b_title)
                        bwin.load_url(target_url)
                        for h in _collect_window_hwnds(bwin, b_title):
                            _focus_hwnd(h)
                        return
                    except Exception:
                        browser_holder["win"] = None
                bwin = webview.create_window(
                    title=b_title,
                    url=target_url,
                    width=1240,
                    height=840,
                    min_size=(820, 560),
                    background_color=WARM_BG_HEX,
                    text_select=True,
                    js_api=browser_api,
                )
                browser_holder["win"] = bwin

                def _on_closed():
                    with browser_lock:
                        if browser_holder.get("win") is bwin:
                            browser_holder["win"] = None

                def _on_loaded():
                    try:
                        bwin.evaluate_js(_INAPP_TOOLBAR_JS)
                    except Exception:
                        pass

                try:
                    bwin.events.closed += _on_closed
                    bwin.events.loaded += _on_loaded
                except Exception:
                    pass
                if sys.platform == "win32":
                    threading.Thread(
                        target=_apply_dark_titlebar,
                        args=(bwin, b_title, 15),
                        daemon=True,
                    ).start()

        threading.Thread(target=_worker, name="prism-inapp-browser", daemon=True).start()

    server.APP_BRIDGE["open_browser"] = _open_inapp_browser
    server.APP_BRIDGE["notify_main"] = _notify_main

    win = webview.create_window(
        title=title,
        url=url,
        width=1380,
        height=880,
        min_size=(940, 600),
        background_color=WARM_BG_HEX,
        text_select=True,
        js_api=_MainDesktopApi(_open_inapp_browser),
    )
    main_holder["win"] = win

    if sys.platform == "win32":
        try:
            win.events.shown += lambda: _apply_dark_titlebar(win, title, retries=3)
        except Exception:
            pass

    def _on_start() -> None:
        _apply_dark_titlebar(win, title, retries=20)

    try:
        kwargs = {
            "private_mode": False,
            "storage_path": str(DATA_DIR),
        }
        if ICON_PATH.exists():
            kwargs["icon"] = str(ICON_PATH)
        webview.start(_on_start, **kwargs)
    finally:
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
