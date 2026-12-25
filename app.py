#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Prism 2.0 独立桌面小应用（Edge WebView2 原生窗口，自动内嵌本地服务）。

双击 Prism.vbs（无黑框）或运行 python app.py 启动。
所有缓存与 WebView2 用户数据均存放在 D:\NEW\prism-data。
"""
from __future__ import annotations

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

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 确保 WebView2 缓存目录落在 D 盘
DATA_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("WEBVIEW2_USER_DATA_FOLDER", str(DATA_DIR))

import server  # noqa: E402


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
        srv = ThreadingHTTPServer((host, preferred_port), server.Handler)
    except OSError:
        # 端口被旧版或其它程序占用时，自动挑一个空闲端口保证小应用必能打开
        srv = ThreadingHTTPServer((host, 0), server.Handler)
        port = srv.server_address[1]
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, name="prism-http", daemon=True)
    t.start()
    return srv, port


def main() -> None:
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

    win = webview.create_window(
        title="Prism 2.0 — 全网搜片 & 纸飞机极搜",
        url=url,
        width=1380,
        height=880,
        min_size=(940, 600),
        background_color="#0b0c10",
        text_select=True,
    )

    try:
        kwargs = {
            "private_mode": False,
            "storage_path": str(DATA_DIR),
        }
        if ICON_PATH.exists():
            kwargs["icon"] = str(ICON_PATH)
        webview.start(**kwargs)
    finally:
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
