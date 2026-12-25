#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Prism 2.0 — 本地全网多源聚合搜索台 + 纸飞机极搜联动。

运行:  python server.py           -> http://127.0.0.1:8765
配置:  config.json（自动生成与增量合并）
依赖:  标准库即可启动；本机已装 curl_cffi 时自动启用浏览器指纹防拦截；
       D:\NEW\prism\vendor 下的 telethon/pysocks/qrcode 提供纸飞机极搜 Bot 联动。
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import sqlite3
import sys

sys.dont_write_bytecode = True  # 防止生成 __pycache__ 导致 Chrome 拒绝加载 D:\NEW\prism 扩展目录

import threading
import time
import urllib.error
import urllib.parse
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for _vp in (ROOT.parent / "prism-vendor", ROOT / "vendor"):
    if _vp.is_dir() and str(_vp) not in sys.path:
        sys.path.insert(0, str(_vp))

STATIC = ROOT / "static"
DB_PATH = ROOT / "prism.db"
CONFIG_PATH = ROOT / "config.json"

from adapters import (  # noqa: E402
    ALL_ADAPTER_CLASSES,
    CATEGORIES,
    HAS_CURL_CFFI,
    SOURCE_DEFAULTS,
    Adapter,
    HttpClient,
    Item,
    RateLimiter,
    TelegramJiSouAdapter,
    _clean,
)
from tg_client import TelegramJiSouManager  # noqa: E402
from translator import AutoTranslator  # noqa: E402

DEFAULT_CONFIG = {
    "host": "127.0.0.1",
    "port": 8765,
    "proxy": None,
    "timeout": 18,
    "cache_ttl": 300,
    "auto_translate": True,
    "sources": SOURCE_DEFAULTS,
}

BLOCKED_RE = re.compile(
    r"\b(?:loli|lolicon|shota|shotacon|underage|preteen|jailbait|childporn|child\s*porn|csam)\b",
    re.IGNORECASE,
)


@dataclass
class State:
    cfg: dict
    http: HttpClient
    limiter: RateLimiter
    adapters: dict[str, Adapter]
    tg: TelegramJiSouManager
    translator: AutoTranslator
    db: sqlite3.Connection
    cache: dict
    cache_lock: threading.Lock
    db_lock: threading.Lock
    cfg_lock: threading.Lock


STATE: State | None = None


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if CONFIG_PATH.exists():
        try:
            user = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            for k, v in user.items():
                if k == "sources" and isinstance(v, dict):
                    for sk, sv in v.items():
                        cfg["sources"].setdefault(sk, {})
                        if isinstance(sv, dict):
                            cfg["sources"][sk].update(sv)
                else:
                    cfg[k] = v
        except Exception as e:
            print("[config] 解析失败，使用默认配置:", e)
    else:
        try:
            CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            print("[config] 写入失败:", e)
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def init_db() -> sqlite3.Connection:
    db = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute(
        "CREATE TABLE IF NOT EXISTS seen("
        "uid TEXT PRIMARY KEY, source TEXT, title TEXT, tags TEXT, json TEXT, seen_at REAL)"
    )
    db.execute("CREATE TABLE IF NOT EXISTS fav(uid TEXT PRIMARY KEY, added_at REAL)")
    db.commit()
    return db


def _build_adapters(cfg: dict, http: HttpClient, limiter: RateLimiter, tg: TelegramJiSouManager) -> dict[str, Adapter]:
    src_cfg = cfg.get("sources") or {}
    adapters: dict[str, Adapter] = {}
    for cls in ALL_ADAPTER_CLASSES:
        if cls is TelegramJiSouAdapter:
            adapters[cls.name] = cls(src_cfg.get(cls.name, {}), http, limiter, tg_manager=tg)
        else:
            adapters[cls.name] = cls(src_cfg.get(cls.name, {}), http, limiter)
    return adapters


def build_state() -> State:
    cfg = load_config()
    cfg_lock = threading.Lock()
    http = HttpClient(cfg.get("proxy") or None, float(cfg.get("timeout") or 18))
    limiter = RateLimiter()

    def get_cfg():
        if STATE is not None:
            with STATE.cfg_lock:
                return STATE.cfg
        return cfg

    def persist_cfg(new_cfg: dict):
        if STATE is not None:
            with STATE.cfg_lock:
                STATE.cfg = new_cfg
                save_config(new_cfg)
        else:
            save_config(new_cfg)

    tg = TelegramJiSouManager(get_cfg, persist_cfg)
    translator = AutoTranslator(lambda: STATE.http if STATE is not None else http)
    adapters = _build_adapters(cfg, http, limiter, tg)
    return State(
        cfg=cfg,
        http=http,
        limiter=limiter,
        adapters=adapters,
        tg=tg,
        translator=translator,
        db=init_db(),
        cache={},
        cache_lock=threading.Lock(),
        db_lock=threading.Lock(),
        cfg_lock=cfg_lock,
    )


def reload_runtime_from_cfg() -> None:
    assert STATE
    with STATE.cfg_lock:
        cfg = STATE.cfg
    STATE.http = HttpClient(cfg.get("proxy") or None, float(cfg.get("timeout") or 18))
    STATE.adapters = _build_adapters(cfg, STATE.http, STATE.limiter, STATE.tg)
    with STATE.cache_lock:
        STATE.cache.clear()


def is_enabled(name: str) -> bool:
    assert STATE
    return bool((STATE.cfg.get("sources") or {}).get(name, {}).get("enabled", True))


def sources_info() -> list[dict]:
    assert STATE
    out = []
    for name, ad in STATE.adapters.items():
        cfg = (STATE.cfg.get("sources") or {}).get(name, {})
        out.append({
            "name": name,
            "label": ad.label,
            "category": ad.category,
            "enabled": bool(cfg.get("enabled", True)),
            "needs_token": name == "redgifs",
            "has_token": bool((cfg.get("user_token") or "").strip()) if name == "redgifs" else False,
        })
    return out


def _rank(it: Item) -> float:
    assert STATE
    ad = STATE.adapters.get(it.source)
    q = ad.quality if ad else 1.0
    pop = float(it.views or 0) + 12.0 * float(it.likes or 0) + 8.0 * max(0.0, float(it.score or 0))
    rec = 1.0
    if it.created:
        age = max(0.0, (time.time() - it.created) / 86400.0)
        rec = 1.0 / (1.0 + age / 365.0)
    return (pop + 1.0) ** 0.5 * rec * q


def merge_items(per_source: dict[str, list[Item]], names: list[str], sort: str) -> list[Item]:
    all_items: list[Item] = []
    seen = set()
    for n in names:
        for it in per_source.get(n, []):
            if it.uid in seen:
                continue
            seen.add(it.uid)
            all_items.append(it)
    if sort == "hot":
        return sorted(all_items, key=lambda it: (_rank(it), it.views or 0, it.likes or 0), reverse=True)
    if sort == "new":
        return sorted(all_items, key=lambda it: (it.created or 0.0, _rank(it)), reverse=True)
    if sort == "long":
        return sorted(all_items, key=lambda it: (it.duration or 0.0, _rank(it)), reverse=True)

    # 综合排序：轮询穿插，保证每个命中的源都在前排展示，避免单源刷屏
    lists = [list(per_source.get(n, [])) for n in names if per_source.get(n)]
    out: list[Item] = []
    idxs = [0] * len(lists)
    while True:
        added = False
        for j, lst in enumerate(lists):
            if idxs[j] < len(lst):
                out.append(lst[idxs[j]])
                idxs[j] += 1
                added = True
        if not added:
            break
    return out


def persist_items(items: list[Item]) -> None:
    assert STATE
    if not items:
        return
    now = time.time()
    rows = []
    for it in items:
        try:
            rows.append((
                it.uid, it.source, it.title, " ".join(it.tags),
                json.dumps(asdict(it), ensure_ascii=False), now,
            ))
        except Exception:
            continue
    if not rows:
        return
    with STATE.db_lock:
        STATE.db.executemany(
            "INSERT INTO seen(uid, source, title, tags, json, seen_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(uid) DO UPDATE SET title=excluded.title, tags=excluded.tags, "
            "json=excluded.json, seen_at=excluded.seen_at",
            rows,
        )
        STATE.db.commit()


def _decode_item(js: str) -> dict | None:
    try:
        raw = json.loads(js)
        allowed = set(Item.__dataclass_fields__.keys())
        clean = {k: v for k, v in raw.items() if k in allowed}
        return Item(**clean).to_dict()
    except Exception:
        return None


def offline_search(q: str, tags: list[str], names: list[str]) -> list[dict]:
    assert STATE
    with STATE.db_lock:
        rows = STATE.db.execute("SELECT json FROM seen ORDER BY seen_at DESC LIMIT 8000").fetchall()
    ql = (q or "").lower()
    tl = [t.lower() for t in tags]
    allowed = set(Item.__dataclass_fields__.keys())
    out: list[dict] = []
    for (js,) in rows:
        try:
            raw = json.loads(js)
            it = Item(**{k: v for k, v in raw.items() if k in allowed})
        except Exception:
            continue
        if names and it.source not in names:
            continue
        blob = (it.title + " " + " ".join(it.tags) + " " + (it.author or "") + " " + it.snippet).lower()
        if ql and ql not in blob:
            continue
        if tl and not all(t in blob for t in tl):
            continue
        if BLOCKED_RE.search(blob):
            continue
        out.append(it.to_dict())
        if len(out) >= 300:
            break
    return out


def api_search(qs: dict) -> dict:
    assert STATE
    q = (qs.get("q") or "").strip()
    tags = [t for t in re.split(r"[\s,]+", qs.get("tags", "")) if t] if qs.get("tags") else []
    try:
        page = max(1, min(50, int(qs.get("page") or 1)))
    except ValueError:
        page = 1
    sort = qs.get("sort") or "mixed"
    if sort not in ("mixed", "hot", "new", "long"):
        sort = "mixed"
    category = (qs.get("category") or "").strip().lower()
    tg_filter = (qs.get("tg_filter") or "").strip().lower()

    names_param = qs.get("sources", "")
    if names_param:
        names = [n.strip() for n in names_param.split(",") if n.strip() and n.strip() in STATE.adapters]
    elif category and category != "all":
        names = [n for n, ad in STATE.adapters.items() if ad.category == category]
    else:
        names = [n for n in STATE.adapters if is_enabled(n)]

    if not names:
        return {"items": [], "errors": ["没有启用任何源"], "counts": {}, "page": page, "sort": sort, "q": q}
    if qs.get("offline") == "1":
        items = offline_search(q, tags, names)
        counts: dict[str, int] = {}
        for x in items:
            counts[x["source"]] = counts.get(x["source"], 0) + 1
        return {"items": items, "errors": [], "counts": counts, "page": 1, "sort": sort, "q": q, "offline": True}

    query_text = " ".join([q] + tags).strip()
    auto_tr_param = qs.get("auto_translate")
    if auto_tr_param is None:
        auto_tr = bool(STATE.cfg.get("auto_translate", True))
    else:
        auto_tr = auto_tr_param not in ("0", "false", "off")
    key = (query_text, page, sort, tg_filter, auto_tr, tuple(sorted(names)))
    now = time.time()
    ttl = float(STATE.cfg.get("cache_ttl") or 300)
    with STATE.cache_lock:
        hit = STATE.cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]

    t0 = time.monotonic()
    trans = STATE.translator.expand_query(query_text, enabled=auto_tr)
    per_source: dict[str, list[Item]] = {}
    errors: list[str] = []
    extra = {"tg_filter": tg_filter}
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=min(24, max(1, len(names))))
    try:
        futs = {
            n: ex.submit(STATE.adapters[n].search, STATE.translator.query_for_source(n, trans), page, sort, extra)
            for n in names
        }
        deadline = time.time() + 30
        for n in names:
            fut = futs[n]
            try:
                items = fut.result(timeout=max(0.5, deadline - time.time()))
            except concurrent.futures.TimeoutError:
                errors.append(n + ": 超时")
                continue
            except Exception as e:
                errors.append(f"{n}: {type(e).__name__}: {str(e)[:140]}")
                continue
            keep, local_seen = [], set()
            for it in items or []:
                if not it or it.uid in local_seen:
                    continue
                if BLOCKED_RE.search(it.title or "") or BLOCKED_RE.search(" ".join(it.tags)):
                    continue
                local_seen.add(it.uid)
                it.title = _clean(it.title)
                keep.append(it)
            per_source[n] = keep
    finally:
        ex.shutdown(wait=False, cancel_futures=True)

    merged = merge_items(per_source, names, sort)
    counts = {n: len(per_source.get(n, [])) for n in names}
    payload = {
        "items": [it.to_dict() for it in merged],
        "errors": errors,
        "counts": counts,
        "translations": trans,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "page": page,
        "sort": sort,
        "q": query_text,
    }
    # 不缓存空结果且有报错的情况，方便立即重试
    if merged or not errors:
        with STATE.cache_lock:
            STATE.cache[key] = (now, payload)
    persist_items(merged)
    return payload


def favs_list() -> list[dict]:
    assert STATE
    with STATE.db_lock:
        rows = STATE.db.execute(
            "SELECT seen.json FROM seen JOIN fav ON fav.uid = seen.uid ORDER BY fav.added_at DESC"
        ).fetchall()
    out = []
    for (js,) in rows:
        d = _decode_item(js)
        if d:
            out.append(d)
    return out


def add_fav(uid: str) -> bool:
    assert STATE
    with STATE.db_lock:
        row = STATE.db.execute("SELECT 1 FROM seen WHERE uid=?", (uid,)).fetchone()
        if not row:
            return False
        STATE.db.execute("INSERT OR REPLACE INTO fav(uid, added_at) VALUES(?,?)", (uid, time.time()))
        STATE.db.commit()
    return True


def del_fav(uid: str) -> None:
    assert STATE
    with STATE.db_lock:
        STATE.db.execute("DELETE FROM fav WHERE uid=?", (uid,))
        STATE.db.commit()


def _host_ok(url: str, ad: Adapter) -> bool:
    try:
        p = urllib.parse.urlparse(url)
    except Exception:
        return False
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    host = p.hostname.lower()
    return any(host == h or host.endswith("." + h) for h in ad.hosts)


class Handler(BaseHTTPRequestHandler):
    server_version = "Prism/2.0"
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args):
        pass

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(min(length, 256 * 1024))
        try:
            return json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            return {}

    def _send(self, status: int, body: bytes, ctype: str, cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, status: int = 200) -> None:
        self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        assert STATE
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = {k: v[-1] for k, v in urllib.parse.parse_qs(parsed.query, keep_blank_values=True).items()}
        try:
            if path in ("/", "/index.html"):
                data = (STATIC / "index.html").read_bytes()
                return self._send(200, data, "text/html; charset=utf-8")
            if path == "/health":
                return self._json({
                    "ok": True,
                    "version": "2.0",
                    "curl_cffi": HAS_CURL_CFFI,
                    "sources": sorted(STATE.adapters.keys()),
                    "source_count": len(STATE.adapters),
                    "time": time.time(),
                })
            if path == "/api/sources":
                return self._json({
                    "sources": sources_info(),
                    "categories": CATEGORIES,
                    "tg": STATE.tg.status(),
                })
            if path == "/api/search":
                return self._json(api_search(qs))
            if path == "/api/favs":
                return self._json({"items": favs_list()})
            if path == "/api/config":
                with STATE.cfg_lock:
                    safe = json.loads(json.dumps(STATE.cfg))
                if safe.get("sources", {}).get("tg_jisou", {}).get("api_hash"):
                    safe["sources"]["tg_jisou"]["api_hash"] = "********"
                return self._json(safe)
            if path == "/api/tg/status":
                return self._json(STATE.tg.status())
            if path == "/api/tg/qr/poll":
                return self._json(STATE.tg.poll_qr_login())
            if path == "/api/translate":
                txt = (qs.get("q") or "").strip()
                tl = (qs.get("tl") or "zh-CN").strip()
                return self._json({"orig": txt, "translated": STATE.translator.translate_text(txt, tl), "tl": tl})
            if path == "/thumb":
                return self._proxy_asset(qs, stream=False)
            if path == "/media":
                return self._proxy_asset(qs, stream=True)
            if path == "/favicon.ico":
                ico = STATIC / "prism.ico"
                if ico.exists():
                    return self._send(200, ico.read_bytes(), "image/x-icon", "public, max-age=86400")
                return self._send(204, b"", "image/x-icon")
            return self._json({"error": "not found"}, 404)
        except Exception as e:
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    def do_POST(self):
        assert STATE
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = self._read_json()
        try:
            if path.startswith("/api/fav/"):
                uid = urllib.parse.unquote(path[len("/api/fav/"):])
                ok = add_fav(uid)
                return self._json({"ok": ok, "uid": uid}, 200 if ok else 404)
            if path == "/api/config":
                with STATE.cfg_lock:
                    cfg = STATE.cfg
                    if "proxy" in body:
                        cfg["proxy"] = (body["proxy"] or "").strip() or None
                    if "cache_ttl" in body:
                        cfg["cache_ttl"] = max(0, int(body["cache_ttl"] or 300))
                    if "redgifs_token" in body:
                        cfg.setdefault("sources", {}).setdefault("redgifs", {})["user_token"] = str(body["redgifs_token"] or "").strip()
                    if "tg_channels" in body:
                        raw = body["tg_channels"]
                        if isinstance(raw, str):
                            chs = [x.strip().lstrip("@") for x in re.split(r"[\s,，\n]+", raw) if x.strip()]
                        elif isinstance(raw, list):
                            chs = [str(x).strip().lstrip("@") for x in raw if str(x).strip()]
                        else:
                            chs = []
                        cfg.setdefault("sources", {}).setdefault("tg_web", {})["channels"] = chs
                    if isinstance(body.get("enabled_sources"), dict):
                        for k, v in body["enabled_sources"].items():
                            if k in STATE.adapters:
                                cfg.setdefault("sources", {}).setdefault(k, {})["enabled"] = bool(v)
                    save_config(cfg)
                reload_runtime_from_cfg()
                return self._json({"ok": True})
            if path == "/api/tg/config":
                st = STATE.tg.save_settings(body)
                return self._json(st)
            if path == "/api/tg/qr/start":
                return self._json(STATE.tg.start_qr_login())
            if path == "/api/tg/phone/send":
                return self._json(STATE.tg.send_phone_code(str(body.get("phone") or "")))
            if path == "/api/tg/phone/verify":
                return self._json(STATE.tg.verify_phone_code(
                    str(body.get("phone") or ""),
                    str(body.get("code") or ""),
                    str(body.get("password") or ""),
                ))
            if path == "/api/tg/2fa":
                return self._json(STATE.tg.submit_2fa(str(body.get("password") or "")))
            if path == "/api/tg/logout":
                return self._json(STATE.tg.logout())
            if path == "/api/open":
                u = str(body.get("url") or "").strip()
                if not re.match(r"^(?:https?://|tg://)", u, re.I):
                    return self._json({"error": "invalid url scheme"}, 400)
                if hasattr(os, "startfile"):
                    os.startfile(u)
                else:
                    import webbrowser
                    webbrowser.open(u)
                return self._json({"ok": True})
            return self._json({"error": "not found"}, 404)
        except Exception as e:
            return self._json({"error": f"{type(e).__name__}: {e}"}, 400)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/fav/"):
            uid = urllib.parse.unquote(path[len("/api/fav/"):])
            del_fav(uid)
            return self._json({"ok": True, "uid": uid})
        return self._json({"error": "not found"}, 404)

    def _proxy_asset(self, qs: dict, stream: bool):
        assert STATE
        u = qs.get("u", "")
        s = qs.get("s", "")
        ad = STATE.adapters.get(s)
        if not ad or not _host_ok(u, ad):
            return self._json({"error": "host not allowed"}, 400)
        headers = dict(ad.asset_headers())
        if not stream:
            headers["Accept"] = "image/avif,image/webp,image/*,*/*;q=0.8"
            try:
                status, ctype, data = STATE.http.get_bytes(u, headers=headers, timeout=18)
                return self._send(status, data, ctype, "public, max-age=86400")
            except urllib.error.HTTPError as e:
                return self._json({"error": f"upstream {e.code}"}, 502)
            except Exception as e:
                return self._json({"error": str(e)}, 502)

        headers["Accept"] = "*/*"
        rng = self.headers.get("Range")
        if rng:
            headers["Range"] = rng
        try:
            r = STATE.http.open(u, headers=headers, timeout=45)
        except urllib.error.HTTPError as e:
            self.send_response(e.code)
            cr = e.headers.get("Content-Range") if e.headers else None
            if cr:
                self.send_header("Content-Range", cr)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        except Exception as e:
            return self._json({"error": str(e)}, 502)
        with r:
            status = getattr(r, "status", 200) or 200
            ctype = r.headers.get("Content-Type") or "video/mp4"
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Access-Control-Allow-Origin", "*")
            for k in ("Content-Length", "Content-Range", "Accept-Ranges"):
                v = r.headers.get(k)
                if v:
                    self.send_header(k, v)
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            try:
                while True:
                    chunk = r.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass


def main() -> None:
    global STATE
    STATE = build_state()
    host = os.environ.get("PRISM_HOST") or STATE.cfg.get("host") or "127.0.0.1"
    port = int(os.environ.get("PRISM_PORT") or STATE.cfg.get("port") or 8765)
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    print(
        f"[Prism 2.0] http://{host}:{port}  sources={len(STATE.adapters)} "
        f"curl_cffi={HAS_CURL_CFFI}"
    )
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
