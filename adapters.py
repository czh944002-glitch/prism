#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prism 全网多源适配器集合（30 个真实可用源，按 6 大类组织）。

分类:
  tube     - 主流视频站（Pornhub / XVideos / XNXX / xHamster / EPorner / Porn300 /
             RedTube / YouPorn / Tube8 / TNAFlix / PornTrex）
  jav      - 日韩 / JAV（MissAV 中字 / Jable.TV 高清 / 123AV 中字 / Netflav / JavBangers / JAVHD / JavGG）
  creator  - 福利姬 / Cos / 创作者 / 全网泄密聚合（NoodleMag / EroMe / Coomer / Kemono / RedGifs）
  anime3d  - 3D / 动漫 / 图站（Iwara / Rule34Video / e621）
  telegram - 纸飞机极搜（TG 极搜 Bot @kuai/@jisou + TG 公开全网检索）
  web      - 全网搜索引擎（Yahoo 无过滤网页 + Bing 全网视频）
"""
from __future__ import annotations

import base64
import concurrent.futures
import gzip
import hashlib
import html as html_mod
import json
import os
import re
import sys

sys.dont_write_bytecode = True

import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from translator import CJK_RE, JAV_CODE_RE

try:
    from curl_cffi import requests as cffi_requests
    HAS_CURL_CFFI = True
except Exception:
    cffi_requests = None
    HAS_CURL_CFFI = False


UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CATEGORIES = [
    {"id": "all", "label": "⚡ 全网聚合"},
    {"id": "mrds", "label": "🏆 每日大赛"},
    {"id": "telegram", "label": "✈ 纸飞机极搜"},
    {"id": "creator", "label": "🎭 福利姬 / Cos"},
    {"id": "jav", "label": "🎌 日韩 / JAV"},
    {"id": "tube", "label": "📺 主流视频站"},
    {"id": "anime3d", "label": "🎨 3D / 动漫"},
    {"id": "image", "label": "🖼 图片专栏"},
    {"id": "web", "label": "🌐 全网引擎"},
]


# --------------------------------------------------------------------------- #
# 基础解析工具
# --------------------------------------------------------------------------- #
def stable_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]


def default_proxy() -> str | None:
    proxies = urllib.request.getproxies()
    # 单独设置 NO_PROXY 时 Windows 的 getproxies() 可能只返回 no，遗漏注册表。
    if sys.platform == "win32" and set(proxies) == {"no"}:
        proxies = urllib.request.getproxies_registry()
    return (proxies.get("https") or proxies.get("http") or proxies.get("all") or proxies.get("socks"))


def _no_results(text: str) -> bool:
    # 不匹配脚本里的本地化文案，也不把 "10 results" 误判成零条。
    if re.search(r'"(?:totalResults|totalVideos|resultsCount)"\s*:\s*0\b|"noResults"\s*:\s*true', text):
        return True
    body = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", text, flags=re.I | re.S)
    if re.search(r"""(?:class|id)=["'][^"']*\b(?:no[-_]?results?|nothing[-_]?found|search[-_]empty)\b""",
                 body, re.I):
        return True
    visible = html_mod.unescape(re.sub(r"<[^>]*>", " ", body))
    return bool(re.search(
        r"\bnothing\s+found\b|\b(?:no|0)\s+(?:search\s+|matching\s+)?(?:results?|videos?|matches)\b"
        r"|\b(?:couldn['’]t|didn['’]t|could not|did not)\s+find\b"
        r"|\b(?:your search|this query).{0,90}\b(?:returned no|did not match|yielded no)\b"
        r"|\b(?:videos?|results?)\s+(?:were\s+)?not found\b"
        r"|无搜索结果|没有找到|未找到|暂无相关", visible, re.I))


def _first(pattern: str, text: str, flags: int = re.S) -> str:
    m = re.search(pattern, text, flags)
    return m.group(1) if m else ""


def _unescape(s: str) -> str:
    return html_mod.unescape(s) if s else ""


def _strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", " ", s or "")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", _unescape(s or "")).strip()


def _parse_duration(s) -> float | None:
    if s is None:
        return None
    t = str(s).strip().lower().replace("\u00a0", " ")
    if not t:
        return None
    m = re.match(r"^(\d+):(\d{1,2})(?::(\d{1,2}))?$", t)
    if m:
        a, b, c = m.groups()
        if c is not None:
            return int(a) * 3600 + int(b) * 60 + int(c)
        return int(a) * 60 + int(b)
    m = re.search(r"(?:(\d+)\s*hours?\s*)?(?:(\d+)\s*minutes?\s*)?(?:(\d+)\s*seconds?)", t)
    if m and any(m.groups()):
        h, mn, sc = (int(x or 0) for x in m.groups())
        return float(h * 3600 + mn * 60 + sc)
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(?:min|mins|minute|minutes|m)$", t)
    if m:
        return float(m.group(1)) * 60
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(?:h|hr|hour|hours)$", t)
    if m:
        return float(m.group(1)) * 3600
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(?:sec|secs|second|seconds|s)$", t)
    if m:
        return float(m.group(1))
    m = re.match(r"^(\d+(?:\.\d+)?)$", t)
    if m:
        return float(m.group(1))
    return None


def _to_int(s) -> int | None:
    if s is None:
        return None
    if isinstance(s, bool):
        return int(s)
    if isinstance(s, (int, float)):
        return int(s)
    t = str(s).strip().lower().replace(" ", "").replace("\u00a0", "")
    # 欧洲逗号小数，如 "20,8K"
    if re.match(r"^\d+,\d[kmb]$", t):
        t = t.replace(",", ".")
    else:
        t = t.replace(",", "")
    m = re.match(r"^([\d.]+)([kmb]?)$", t)
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    mult = {"": 1, "k": 1000, "m": 1_000_000, "b": 1_000_000_000}[m.group(2)]
    return int(v * mult)


def _parse_time(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        x = float(v)
        if x > 1e12:
            x /= 1000.0
        return x if x > 0 else None
    s = str(v).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:19], fmt).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
    return None


def _extract_json_array(text: str, start: int) -> str | None:
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def _fix_url(u: str, base: str = "") -> str:
    u = _unescape(u or "").strip()
    if not u:
        return ""
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("/") and base:
        return base.rstrip("/") + u
    return u


def _tag_slug(q: str, sep: str = "-") -> str:
    """将 1~3 词纯英文关键词规整为站内 Tag URL slug（长句/非 ASCII 返回空串）。"""
    s = (q or "").strip().lower()
    if not s or not s.isascii():
        return ""
    words = re.findall(r"[a-z0-9]+", s)
    if not words or len(words) > 3:
        return ""
    return sep.join(words)


def _merge_search_and_tag(search_fn, tag_fn, match_mode: str, tag_label: str) -> list["Item"]:
    """按 match_mode 调度普通搜索与原生标签页：
    - 'tags': 优先直走原生标签页；
    - 'smart': 并行跑普通搜索 + 原生标签页，按 uid 合并原站提供的标签；
    - 'title': 仅跑普通搜索。
    """
    if match_mode == "title" or not tag_label:
        return search_fn()
    if match_mode == "tags":
        tagged = tag_fn() or []
        return tagged if tagged else search_fn()
    # smart 模式：并行双轨抓取，既拿标题命中也拿纯标签命中
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_s = ex.submit(search_fn)
        f_t = ex.submit(tag_fn)
        s_items, t_items = [], []
        s_err: Exception | None = None
        t_err: Exception | None = None
        try:
            s_items = f_s.result(timeout=10) or []
        except Exception as exc:
            s_err = exc
        try:
            t_items = f_t.result(timeout=10) or []
        except Exception as exc:
            t_err = exc
    if not s_items and not t_items and (s_err or t_err):
        raise (s_err or t_err)
    by_uid: dict[str, Item] = {}
    order: list[str] = []
    # 标签页可能重定向到首页或按 OR 返回，不能将查询串回填为每个视频的标签。
    for it in s_items:
        if it and it.uid not in by_uid:
            by_uid[it.uid] = it
            order.append(it.uid)
    for it in t_items:
        if not it:
            continue
        if it.uid in by_uid:
            existing = by_uid[it.uid]
            for tg in it.tags:
                if tg not in existing.tags:
                    existing.tags.append(tg)
        else:
            by_uid[it.uid] = it
            order.append(it.uid)
    return [by_uid[u] for u in order]


# --------------------------------------------------------------------------- #
# HTTP 客户端（优先 curl_cffi 浏览器 TLS 指纹，自动降级 urllib）
# --------------------------------------------------------------------------- #
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HttpClient:
    def __init__(self, proxy: str | None, timeout: float):
        self.proxy = (proxy or "").strip() or default_proxy()
        self.timeout = timeout
        proxies = {"http": self.proxy, "https": self.proxy} if self.proxy else None
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
        self.asset_opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies), _NoRedirect())
        if HAS_CURL_CFFI:
            # Session 默认使用线程本地的 curl 句柄，复用连接但不跨请求保存站点 cookie。
            options = {}
            if sys.platform == "win32":
                import certifi
                from curl_cffi import CurlOpt
                ca = os.getenv("REQUESTS_CA_BUNDLE") or os.getenv("CURL_CA_BUNDLE") or certifi.where()
                if not ca.isascii():
                    # Windows libcurl 用系统代码页打开 CA 文件，UTF-8 中文路径会报 curl 77。
                    try:
                        options[CurlOpt.CAINFO] = ca.encode("mbcs")
                    except UnicodeEncodeError:
                        pass
            self.session = cffi_requests.Session(
                proxies=proxies, impersonate="chrome", curl_options=options, discard_cookies=True,
            )

    def headers(self, extra: dict | None = None) -> dict:
        h = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
            "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
        }
        if extra:
            h.update(extra)
        return h

    def open(self, url: str, params: dict | None = None, headers: dict | None = None, timeout: float | None = None):
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers=self.headers(headers))
        return self.opener.open(req, timeout=timeout or self.timeout)

    def get_text(
        self,
        url: str,
        params: dict | None = None,
        headers: dict | None = None,
        timeout: float | None = None,
        impersonate: bool = True,
    ) -> str:
        t = timeout or self.timeout
        if impersonate and HAS_CURL_CFFI:
            r = self.session.get(url, params=params, headers=headers, timeout=t, allow_redirects=True)
            if r.status_code >= 400:
                raise urllib.error.HTTPError(url, r.status_code, f"HTTP {r.status_code}", r.headers, None)
            return r.text
        with self.open(url, params=params, headers=headers, timeout=t) as r:
            raw = r.read()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", "replace")

    def get_json(
        self,
        url: str,
        params: dict | None = None,
        headers: dict | None = None,
        timeout: float | None = None,
        impersonate: bool = True,
    ):
        return json.loads(self.get_text(url, params=params, headers=headers, timeout=timeout, impersonate=impersonate))

    @contextmanager
    def asset(self, url: str, headers: dict, timeout: float, allowed):
        """在发送下一跳请求前验证 Location，两种传输都禁止自动跳转。"""
        for _ in range(6):
            if not allowed(url):
                raise PermissionError("host not allowed")
            response = None
            if HAS_CURL_CFFI:
                try:
                    response = self.session.get(url, headers=headers, timeout=timeout, stream=True,
                                                allow_redirects=False, accept_encoding="identity")
                except cffi_requests.RequestsError:
                    pass
            if response is None:
                req = urllib.request.Request(url, headers=self.headers(headers))
                try:
                    response = self.asset_opener.open(req, timeout=timeout)
                except urllib.error.HTTPError as exc:
                    response = exc
                status = response.code
                chunks = iter(lambda: response.read(65536), b"")
            else:
                status = response.status_code
                chunks = response.iter_content()
            try:
                if status in (301, 302, 303, 307, 308) and response.headers.get("Location"):
                    url = urllib.parse.urljoin(url, response.headers["Location"])
                    continue
                yield status, response.headers, chunks
                return
            finally:
                response.close()
        raise ValueError("too many redirects")


class RateLimiter:
    def __init__(self):
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._last: dict[str, float] = {}

    def throttle(self, key: str, interval: float) -> None:
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            now = time.monotonic()
            wait = interval - (now - self._last.get(key, 0.0))
            if wait > 0:
                time.sleep(wait)
            self._last[key] = time.monotonic()


# --------------------------------------------------------------------------- #
# 统一数据模型
# --------------------------------------------------------------------------- #
@dataclass
class Item:
    uid: str
    source: str
    id: str
    title: str = ""
    url: str = ""
    media: list[str] = field(default_factory=list)
    thumb: str = ""
    embed: str = ""
    duration: float | None = None
    width: int | None = None
    height: int | None = None
    tags: list[str] = field(default_factory=list)
    score: float = 0.0
    views: int | None = None
    likes: int | None = None
    author: str | None = None
    created: float | None = None
    kind: str = "video"
    quality: str = ""
    category: str = "tube"
    tg_url: str = ""
    snippet: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        s = urllib.parse.quote(self.source, safe="")
        d["thumb_proxy"] = ("/thumb?u=" + urllib.parse.quote(self.thumb, safe="") + "&s=" + s) if self.thumb else ""
        media_ep = "/thumb?u=" if self.kind in ("image", "photo") else "/media?u="
        d["media_proxy"] = [media_ep + urllib.parse.quote(m, safe="") + "&s=" + s for m in self.media]
        return d


_SUBPAGE_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=16, thread_name_prefix="prism-subpage")


def _fetch_paired_pages(fetch_fn, term: str, page: int) -> list[Item]:
    """将 Prism 的第 p 页映射为站内 (2p-1, 2p) 两页并发拉取并保序去重，保证 page=1 与 page=2 零重叠。"""
    p1, p2 = 2 * page - 1, 2 * page
    f1 = _SUBPAGE_POOL.submit(fetch_fn, term, p1, True)
    f2 = _SUBPAGE_POOL.submit(fetch_fn, term, p2, False)
    batches: list[list[Item]] = []
    err: Exception | None = None
    for fut in (f1, f2):
        try:
            batches.append(fut.result() or [])
        except Exception as exc:
            err = exc
    out: list[Item] = []
    seen: set[str] = set()
    for batch in batches:
        for it in batch:
            if it and it.uid not in seen:
                seen.add(it.uid)
                out.append(it)
    if not out and err is not None:
        raise err
    return out


class Adapter:
    name = "base"
    label = "base"
    category = "tube"
    hosts: tuple[str, ...] = ()
    quality = 1.0
    interval = 0.6

    def __init__(self, cfg: dict, http: HttpClient, limiter: RateLimiter):
        self.cfg = cfg or {}
        self.http = http
        self.limiter = limiter

    def search(self, q: str, page: int, sort: str, extra: dict | None = None) -> list[Item]:
        raise NotImplementedError

    def referer(self) -> str:
        return ""

    def asset_headers(self) -> dict:
        ref = self.referer()
        return {"Referer": ref} if ref else {}

    def decode_thumb(self, raw: bytes) -> bytes:
        return raw

    def thumb_fallbacks(self, url: str) -> list[str]:
        return []

    def _multi_search(
        self,
        q: str,
        page: int,
        extra: dict | None,
        fetch_fn,
        min_results: int = 6,
        max_queries: int = 2,
    ) -> list[Item]:
        """按候选词顺序检索；主词结果偏少或当前页为空时优雅回退到下一个核心候选词并按 uid 去重。"""
        raw_queries = list((extra or {}).get("alt_queries") or [])
        if not raw_queries:
            raw_queries = [q]
        queries: list[str] = []
        seen_q: set[str] = set()
        for cand in raw_queries:
            c = (cand or "").strip()
            if c and c.casefold() not in seen_q:
                seen_q.add(c.casefold())
                queries.append(c)
        if not queries:
            queries = [(q or "").strip()]

        zone = (extra or {}).get("zone") or "all"
        limit = max(1, min(max_queries, 2) if zone == "all" else max_queries)
        out: list[Item] = []
        seen_uid: set[str] = set()
        last_err: Exception | None = None
        for idx, cand in enumerate(queries[:limit]):
            if idx > 0 and len(out) >= min_results:
                break
            try:
                batch = fetch_fn(cand, page) or []
            except urllib.error.HTTPError as exc:
                last_err = exc
                # 5xx / 429 站点故障时立即停止重试，避免拖慢整次全网搜索
                if exc.code >= 500 or exc.code == 429:
                    break
                continue
            except Exception as exc:
                last_err = exc
                continue
            for it in batch:
                if it and it.uid not in seen_uid:
                    seen_uid.add(it.uid)
                    out.append(it)
        if not out and last_err is not None:
            raise last_err
        return out


# =========================================================================== #
# 1. 主流视频站 (tube)
# =========================================================================== #
class PornHubAdapter(Adapter):
    name = "pornhub"
    label = "Pornhub"
    category = "tube"
    hosts = ("pornhub.com", "phncdn.com", "pornhub.org")
    quality = 1.0
    interval = 0.8

    def referer(self) -> str:
        return "https://www.pornhub.com/"

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "porn"
        self.limiter.throttle(self.name, self.interval)
        params = {"search": q, "page": page}
        if sort == "hot":
            params["o"] = "mv"
        elif sort == "new":
            params["o"] = "mr"
        elif sort == "long":
            params["o"] = "lg"
        try:
            txt = self.http.get_text("https://www.pornhub.com/video/search", params=params)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            raise
        main = re.search(r"""<ul\b[^>]*\bid=["']videoSearchResult["'][^>]*>(.*?)</ul>""", txt, re.I | re.S)
        if not main or _no_results(txt):
            return []
        txt = main[1]
        positions = [m.start() for m in re.finditer(r'<li\b[^>]*class="[^"]*\bpcVideoListItem\b', txt)]
        out, seen = [], set()
        for i, pos in enumerate(positions):
            end = positions[i + 1] if i + 1 < len(positions) else min(len(txt), pos + 9000)
            b = txt[pos:end]
            if re.search(r"\b(?:ad|ads|advertisement|sponsored|promoted|recommended|premiumPromo)\b",
                         b.split(">", 1)[0], re.I):
                continue
            vkey = _first(r'data-video-vkey="([^"]+)"', b)
            if not vkey or vkey in seen:
                continue
            seen.add(vkey)
            title = _first(r'<a[^>]*href="/view_video\.php\?viewkey=[^"]+"[^>]*title="([^"]+)"', b) or _first(r'title="([^"]+)"', b)
            thumb = (
                _first(r'data-mediumthumb="([^"]+)"', b)
                or _first(r'data-image="(https?[^"]+)"', b)
                or _first(r'<img[^>]*?\bsrc="(https?[^"]+)"', b)
            )
            dur = _parse_duration(_first(r'<var[^>]*class="[^"]*duration[^"]*"[^>]*>([^<]+)</var>', b))
            preview = _first(r'data-mediabook="([^"]+)"', b)
            views = _to_int(_first(r'<span class="views">.*?<var>([^<]+)</var>', b)) or _to_int(
                _first(r'([\d.,]+[KMBkmb]?)\s*(?:</[^>]+>\s*)?(?:views|Views)', b)
            )
            quality = _first(r'class="video-hd-mark"[^>]*>([^<]+)<', b)
            out.append(Item(
                uid="pornhub:" + vkey, source=self.name, id=vkey, category=self.category,
                title=_clean(title), url="https://www.pornhub.com/view_video.php?viewkey=" + vkey,
                media=[preview] if preview else [], thumb=_unescape(thumb),
                duration=dur, views=views, quality=_clean(quality),
            ))
        return out


class XtubesAdapter(Adapter):
    site = "xvideos"
    base = "https://www.xvideos.com"
    category = "tube"
    hosts = ("xvideos.com", "xvideos-cdn.com")
    quality = 0.95
    interval = 0.8

    def _parse_html(self, txt: str) -> list[Item]:
        if _no_results(txt):
            return []
        positions = [m.start() for m in re.finditer(r'<div id="video_', txt)]
        out, seen = [], set()
        for i, pos in enumerate(positions):
            end = positions[i + 1] if i + 1 < len(positions) else min(len(txt), pos + 9000)
            b = txt[pos:end]
            href = _first(r'<a href="(/video[^"]+)"', b)
            eid = _first(r'data-eid="([^"]+)"', b)
            if not href or not eid or eid in seen:
                continue
            seen.add(eid)
            vid = _first(r'data-id="(\d+)"', b) or eid
            title = _first(r'<a href="/video[^"]+"[^>]*title="([^"]+)"', b) or _first(r'title="([^"]+)"', b)
            thumb = _first(r'data-src="(https?[^"]+)"', b)
            preview = _first(r'data-pvv="(https?[^"]+)"', b)
            dur = _parse_duration(_first(r'<span class="duration">([^<]+)</span>', b))
            if dur is None:
                dur = _parse_duration(_first(r'</span>\s*(\d+(?:\.\d+)?\s*(?:min|h)|\d{1,2}:\d{2}(?::\d{2})?)\s*<', b))
            if self.site == "xvideos":
                views = _to_int(_first(r'([\d.,]+[KMBkmb]?)\s*<span[^>]*>\s*Views', b))
                quality = _first(r'class="video-hd-mark"[^>]*>([^<]+)<', b)
            else:
                views = _to_int(_first(r'class="right">\s*([\d.,]+[KMBkmb]?)', b))
                quality = _first(r'class="video-hd"[^>]*>.*?(\d{3,4}p)', b)
            out.append(Item(
                uid=self.name + ":" + eid, source=self.name, id=str(vid), category=self.category,
                title=_clean(title), url=self.base + href,
                media=[preview] if preview else [], thumb=_unescape(thumb),
                duration=dur, views=views, quality=_clean(quality),
            ))
        return out

    def _search_normal(self, q: str, page: int, sort: str) -> list[Item]:
        if self.site == "xvideos":
            params = {"k": q, "p": max(0, page - 1)}
            if sort == "new":
                params["sort"] = "uploaddate"
            elif sort == "long":
                params["sort"] = "length"
            elif sort == "hot":
                params["sort"] = "views"
            txt = self.http.get_text("https://www.xvideos.com/", params=params)
        else:
            txt = self.http.get_text("https://www.xnxx.com/search/%s/%d" % (urllib.parse.quote_plus(q), max(0, page - 1)))
        return self._parse_html(txt)

    def _search_tag(self, q: str, page: int) -> list[Item]:
        if self.site != "xvideos":
            return []
        slug = _tag_slug(q, "-")
        if not slug:
            return []
        url = f"https://www.xvideos.com/tags/{slug}" if page <= 1 else f"https://www.xvideos.com/tags/{slug}/{page - 1}"
        try:
            txt = self.http.get_text(url, timeout=9)
        except urllib.error.HTTPError:
            return []
        return self._parse_html(txt)

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "porn"
        self.limiter.throttle(self.name, self.interval)
        mode = (extra or {}).get("match_mode") or "smart"
        slug = _tag_slug(q, "-") if self.site == "xvideos" else ""
        if not slug or mode == "title":
            return self._search_normal(q, page, sort)
        return _merge_search_and_tag(
            lambda: self._search_normal(q, page, sort),
            lambda: self._search_tag(q, page),
            mode,
            q,
        )


class XvideosAdapter(XtubesAdapter):
    name = "xvideos"
    label = "XVideos"
    site = "xvideos"
    base = "https://www.xvideos.com"
    hosts = ("xvideos.com", "xvideos-cdn.com")
    quality = 0.95


class XnxxAdapter(XtubesAdapter):
    name = "xnxx"
    label = "XNXX"
    site = "xnxx"
    base = "https://www.xnxx.com"
    hosts = ("xnxx.com", "xnxx-cdn.com")
    quality = 0.9


class XHamsterAdapter(Adapter):
    name = "xhamster"
    label = "xHamster"
    category = "tube"
    hosts = ("xhamster.com", "xhcdn.com")
    quality = 0.95
    interval = 0.8

    def referer(self) -> str:
        return "https://xhamster.com/"

    def _parse_html(self, txt: str) -> list[Item]:
        if _no_results(txt):
            return []
        idx = txt.find('"videoThumbProps":[')
        if idx < 0:
            return []
        raw = _extract_json_array(txt, txt.find("[", idx))
        if not raw:
            return []
        try:
            arr = json.loads(raw)
        except Exception:
            return []
        out, seen = [], set()
        for o in arr if isinstance(arr, list) else []:
            if not isinstance(o, dict):
                continue
            url = o.get("pageURL") or ""
            if "xhamster.com/videos/" not in url:
                continue
            vid = str(o.get("id") or "")
            if not vid or vid in seen:
                continue
            seen.add(vid)
            thumb = o.get("thumbURL") or o.get("imageURL") or o.get("previewThumbURL") or ""
            prev = o.get("trailerFallbackUrl") or o.get("trailerURL") or ""
            landing = o.get("landing") if isinstance(o.get("landing"), dict) else {}
            out.append(Item(
                uid="xhamster:" + vid, source=self.name, id=vid, category=self.category,
                title=_clean(o.get("title") or ""), url=url,
                media=[prev] if prev else [], thumb=thumb,
                duration=float(o["duration"]) if o.get("duration") else None,
                views=_to_int(o.get("views")), author=_clean(landing.get("name") or "") or None,
                created=_parse_time(o.get("created")),
                quality="UHD" if o.get("isUHD") else "",
            ))
        return out

    def _search_normal(self, q: str, page: int, sort: str) -> list[Item]:
        params = {"page": page}
        if sort == "new":
            params["sort"] = "newest"
        elif sort == "hot":
            params["sort"] = "views"
        elif sort == "long":
            params["sort"] = "duration"
        txt = self.http.get_text("https://xhamster.com/search/" + urllib.parse.quote(q, safe=""), params=params)
        rows = self._parse_html(txt)
        # 该站可能给不存在的账号/标识符返回“100 Results”和整页热门。
        if re.fullmatch(r"[a-zA-Z0-9_]{8,}", q) and not any(
                q.casefold() in (it.title + " " + (it.author or "")).casefold() for it in rows):
            return []
        return rows

    def _search_tag(self, q: str, page: int) -> list[Item]:
        slug = _tag_slug(q, "-")
        if not slug:
            return []
        url = f"https://xhamster.com/tags/{slug}" if page <= 1 else f"https://xhamster.com/tags/{slug}/{page}"
        try:
            txt = self.http.get_text(url, timeout=9)
        except urllib.error.HTTPError:
            return []
        return self._parse_html(txt)

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "porn"
        self.limiter.throttle(self.name, self.interval)
        mode = (extra or {}).get("match_mode") or "smart"
        if not _tag_slug(q, "-") or mode == "title":
            return self._search_normal(q, page, sort)
        return _merge_search_and_tag(
            lambda: self._search_normal(q, page, sort),
            lambda: self._search_tag(q, page),
            mode,
            q,
        )


class EpornerAdapter(Adapter):
    name = "eporner"
    label = "EPorner"
    category = "tube"
    hosts = ("eporner.com",)
    quality = 0.9
    interval = 0.8

    def referer(self) -> str:
        return "https://www.eporner.com/"

    def _parse_html(self, txt: str) -> list[Item]:
        if _no_results(txt):
            return []
        starts = [(m.start(), m.group(1)) for m in re.finditer(r'<div class="mb[^"]*"[^>]*data-id="(\d+)"', txt)]
        out, seen = [], set()
        for i, (pos, vid) in enumerate(starts):
            end = starts[i + 1][0] if i + 1 < len(starts) else min(len(txt), pos + 6000)
            b = txt[pos:end]
            href = _first(r'<a href="(/video-[^"]+)"', b)
            if not href or vid in seen or '"mbimg"' not in b:
                continue
            seen.add(vid)
            title = _first(r'<p class="mbtit"><a[^>]*>([^<]+)</a>', b) or _first(r'<img[^>]*alt="([^"]+)"', b)
            thumb = _first(r'<img[^>]*?\bsrc="(https?[^"]+)"', b) or _first(r'<img[^>]*?\bdata-src="(https?[^"]+)"', b)
            out.append(Item(
                uid="eporner:" + vid, source=self.name, id=vid, category=self.category,
                title=_clean(title), url="https://www.eporner.com" + href, thumb=_unescape(thumb),
                duration=_parse_duration(_first(r'class="mbtim"[^>]*>([^<]+)<', b)),
                views=_to_int(_first(r'class="mbvie"[^>]*>([^<]+)<', b)),
                score=float((_first(r'class="mbrate"[^>]*>([\d.]+)%', b) or "0") or 0),
                author=_clean(_first(r'class="mb-uploader"><a[^>]*>([^<]+)<', b)) or None,
                quality=_clean(_first(r'class="mvhdico"[^>]*>\s*<span>([^<]+)</span>', b)),
            ))
        return out

    def _search_normal(self, q: str, page: int) -> list[Item]:
        try:
            txt = self.http.get_text("https://www.eporner.com/search/%s/" % urllib.parse.quote_plus(q), params={"page": page})
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            raise
        return self._parse_html(txt)

    def _search_tag(self, q: str, page: int) -> list[Item]:
        slug = _tag_slug(q, "-")
        if not slug:
            return []
        url = f"https://www.eporner.com/tag/{slug}/" if page <= 1 else f"https://www.eporner.com/tag/{slug}/{page}/"
        try:
            txt = self.http.get_text(url, timeout=9)
        except urllib.error.HTTPError:
            return []
        return self._parse_html(txt)

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "porn"
        self.limiter.throttle(self.name, self.interval)
        mode = (extra or {}).get("match_mode") or "smart"
        if not _tag_slug(q, "-") or mode == "title":
            return self._search_normal(q, page)
        return _merge_search_and_tag(
            lambda: self._search_normal(q, page),
            lambda: self._search_tag(q, page),
            mode,
            q,
        )


class Porn300Adapter(Adapter):
    name = "porn300"
    label = "Porn300"
    category = "tube"
    hosts = ("porn300.com",)
    quality = 0.85
    interval = 0.8

    def referer(self) -> str:
        return "https://www.porn300.com/"

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "porn"
        self.limiter.throttle(self.name, self.interval)
        txt = self.http.get_text("https://www.porn300.com/search/", params={"q": q, "page": page})
        starts = [m.start() for m in re.finditer(r'<li class="grid__item[^"]*grid__item--video-thumb', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 6000)
            b = txt[pos:end]
            href = _first(r'<a href="(/video/[^"]+)"[^>]*data-video-id="(\d+)"', b)
            vid = _first(r'data-video-id="(\d+)"', b)
            if not href or not vid or vid in seen:
                continue
            seen.add(vid)
            title = _first(r'<h3[^>]*>([^<]+)</h3>', b) or _first(r'<img[^>]*alt="([^"]+)"', b)
            thumb = _first(r'data-src="(https?[^"]+)"', b) or _first(r'<img[^>]*?\bsrc="(https?[^"]+)"', b)
            out.append(Item(
                uid="porn300:" + vid, source=self.name, id=vid, category=self.category,
                title=_clean(title), url="https://www.porn300.com" + href, thumb=_unescape(thumb),
                duration=_parse_duration(_first(r'duration-video">\s*([^<]+?)\s*<', b)),
                views=_to_int(_first(r'([\d.,]+[KMBkmb]?)\s*views', b)),
            ))
        return out


class RedTubeAdapter(Adapter):
    name = "redtube"
    label = "RedTube"
    category = "tube"
    hosts = ("redtube.com", "rdtcdn.com", "phncdn.com")
    quality = 0.95
    interval = 0.7
    API = "https://api.redtube.com/"

    def referer(self) -> str:
        return "https://www.redtube.com/"

    def _search_html(self, q: str, page: int, sort: str) -> list[Item]:
        params: dict = {"search": q, "page": page}
        if sort == "hot":
            params["ordering"] = "mostviewed"
        elif sort == "new":
            params["ordering"] = "newest"
        elif sort == "long":
            params["ordering"] = "longest"
        txt = self.http.get_text("https://www.redtube.com/", params=params)
        if _no_results(txt):
            return []
        starts = [m.start() for m in re.finditer(r'<li\b[^>]*class="[^"]*videoblock_list\b', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 6500)
            b = txt[pos:end]
            vid = _first(r'data-video-id="(\d+)"', b)
            if not vid or vid in seen:
                continue
            seen.add(vid)
            title = _first(r'<img[^>]*alt="([^"]+)"', b) or _first(r'class="video_title"[^>]*>.*?<a[^>]*>([^<]+)<', b)
            if not title:
                continue
            # 优先取 data-srcset 里的 2x 高清封面，其次 1x / data-o_thumb
            srcset = _unescape(_first(r'data-srcset="([^"]+)"', b))
            thumb = ""
            if srcset:
                urls = re.findall(r"(https?://\S+)", srcset)
                thumb = urls[-1] if urls else ""
            if not thumb:
                thumb = _unescape(_first(r'data-o_thumb="(https?://[^"]+)"', b) or _first(r'data-src="(https?://[^"]+)"', b))
            if "//original/" in thumb:
                thumb = ""
            preview = _unescape(_first(r'data-mediabook="(https?://[^"]+)"', b))
            dur = _parse_duration(_first(r'class="duration"[^>]*>.*?(\d{1,2}:\d{2}(?::\d{2})?)', b))
            views = _to_int(_first(r'class="video_count"[^>]*>.*?([\d.,]+[KMBkmb]?)\s*<', b))
            author = _clean(_first(r'data-uploader-name="([^"]+)"', b)) or None
            quality = "HD" if re.search(r'class="[^"]*hd-video[^"]*"|\b1080p\b|\b4K\b', b, re.I) else ""
            out.append(Item(
                uid="redtube:" + vid, source=self.name, id=vid, category=self.category,
                title=_clean(title), url="https://www.redtube.com/" + vid,
                embed="https://embed.redtube.com/?id=" + vid,
                media=[preview] if preview else [], thumb=thumb,
                duration=dur, views=views, author=author, quality=quality,
            ))
        return out

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "porn"
        self.limiter.throttle(self.name, self.interval)
        try:
            items = self._search_html(q, page, sort)
            if items:
                return items
        except Exception:
            pass
        try:
            data = self.http.get_json(self.API, params={
                "data": "redtube.Videos.searchVideos", "search": q,
                "thumbsize": "medium", "page": page, "output": "json",
            })
        except json.JSONDecodeError as exc:
            if _no_results(exc.doc):
                return []
            raise
        out = []
        if not isinstance(data, dict) or str(data.get("count")) == "0" or data.get("noResults"):
            return []
        if _no_results(str(data.get("message") or data.get("error") or "")):
            return []
        for wrap in (data.get("videos") or []):
            v = wrap.get("video") if isinstance(wrap, dict) else None
            if not isinstance(v, dict) or not v.get("video_id"):
                continue
            vid = str(v["video_id"])
            tags = [str(t.get("tag_name")) for t in (v.get("tags") or []) if isinstance(t, dict) and t.get("tag_name")]
            thumb = _unescape(v.get("thumb") or v.get("default_thumb") or "")
            if "/videos//original/" in thumb:
                thumb = ""
            out.append(Item(
                uid="redtube:" + vid, source=self.name, id=vid, category=self.category,
                title=_clean(v.get("title") or ""), url=v.get("url") or ("https://www.redtube.com/" + vid),
                embed=v.get("embed_url") or "",
                thumb=thumb,
                duration=_parse_duration(v.get("duration")),
                views=_to_int(v.get("views")), likes=_to_int(v.get("ratings")),
                score=float(v.get("rating") or 0), tags=tags,
                created=_parse_time(v.get("publish_date")),
            ))
        return out


class MindGeekBoxAdapter(Adapter):
    """YouPorn / Tube8 共用 video-box 解析器。"""
    base = "https://www.youporn.com"
    search_url = "https://www.youporn.com/search/"
    q_param = "query"
    category = "tube"
    quality = 0.92
    interval = 0.8

    def referer(self) -> str:
        return self.base + "/"

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "porn"
        self.limiter.throttle(self.name, self.interval)
        try:
            txt = self.http.get_text(self.search_url, params={self.q_param: q, "page": page})
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            raise
        if _no_results(txt):
            return []
        starts = [m.start() for m in re.finditer(r'class="video-box\b', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 6500)
            b = txt[pos:end]
            vid = _first(r'data-video-id="(\d+)"', b)
            if not vid or vid in seen:
                continue
            seen.add(vid)
            href = _first(r'<a[^>]*href="(/(?:watch|porn-video)[^"]+)"', b) or _first(r'href="(https?://[^"]+)"', b)
            if not href:
                continue
            title = (
                _first(r'aria-label="([^"]+)"', b)
                or _first(r'class="[^"]*video-box-title[^"]*"[^>]*>(.*?)<', b)
                or _first(r'alt="([^"]+)"', b)
            )
            thumb = _first(r'data-src="(https?://[^"]+)"', b) or _first(r'data-poster="(https?://[^"]+)"', b)
            preview = _first(r'data-mediabook="(https?://[^"]+)"', b) or _first(r'data-preview="(https?://[^"]+)"', b)
            dur = _parse_duration(_first(r'class="[^"]*video-duration[^"]*"[^>]*>([^<]+)<', b))
            views = _to_int(_first(r'class="[^"]*info-views[^"]*"[^>]*>([^<]+)<', b))
            author = _clean(_first(r'data-uploader-name="([^"]+)"', b)) or None
            quality = "HD" if re.search(r'\b(?:hd-icon|video-hd|1080p|4k)\b', b, re.I) else ""
            out.append(Item(
                uid=f"{self.name}:{vid}", source=self.name, id=vid, category=self.category,
                title=_clean(title), url=_fix_url(href, self.base),
                media=[_unescape(preview)] if preview else [], thumb=_unescape(thumb),
                duration=dur, views=views, author=author, quality=quality,
            ))
        return out


class YouPornAdapter(MindGeekBoxAdapter):
    name = "youporn"
    label = "YouPorn"
    base = "https://www.youporn.com"
    search_url = "https://www.youporn.com/search/"
    q_param = "query"
    hosts = ("youporn.com", "ypncdn.com", "phncdn.com")

    def _parse_html(self, txt: str) -> list[Item]:
        if _no_results(txt):
            return []
        starts = [m.start() for m in re.finditer(r'class="video-box\b', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 6500)
            b = txt[pos:end]
            vid = _first(r'data-video-id="(\d+)"', b)
            if not vid or vid in seen:
                continue
            seen.add(vid)
            href = _first(r'<a[^>]*href="(/(?:watch|porn-video)[^"]+)"', b) or _first(r'href="(https?://[^"]+)"', b)
            if not href:
                continue
            title = (
                _first(r'aria-label="([^"]+)"', b)
                or _first(r'class="[^"]*video-box-title[^"]*"[^>]*>(.*?)<', b)
                or _first(r'alt="([^"]+)"', b)
            )
            thumb = _first(r'data-src="(https?://[^"]+)"', b) or _first(r'data-poster="(https?://[^"]+)"', b)
            preview = _first(r'data-mediabook="(https?://[^"]+)"', b) or _first(r'data-preview="(https?://[^"]+)"', b)
            dur = _parse_duration(_first(r'class="[^"]*video-duration[^"]*"[^>]*>([^<]+)<', b))
            views = _to_int(_first(r'class="[^"]*info-views[^"]*"[^>]*>([^<]+)<', b))
            author = _clean(_first(r'data-uploader-name="([^"]+)"', b)) or None
            quality = "HD" if re.search(r'\b(?:hd-icon|video-hd|1080p|4k)\b', b, re.I) else ""
            out.append(Item(
                uid=f"{self.name}:{vid}", source=self.name, id=vid, category=self.category,
                title=_clean(title), url=_fix_url(href, self.base),
                media=[_unescape(preview)] if preview else [], thumb=_unescape(thumb),
                duration=dur, views=views, author=author, quality=quality,
            ))
        return out

    def _search_tag(self, q: str, page: int) -> list[Item]:
        slug = _tag_slug(q, "-")
        if not slug:
            return []
        try:
            txt = self.http.get_text(f"https://www.youporn.com/porntags/{slug}/", params={"page": page}, timeout=9)
        except urllib.error.HTTPError:
            return []
        return self._parse_html(txt)

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "porn"
        mode = (extra or {}).get("match_mode") or "smart"
        if not _tag_slug(q, "-") or mode == "title":
            return super().search(q, page, sort, extra)
        self.limiter.throttle(self.name, self.interval)
        return _merge_search_and_tag(
            lambda: super(YouPornAdapter, self).search(q, page, sort, extra),
            lambda: self._search_tag(q, page),
            mode,
            q,
        )


class Tube8Adapter(MindGeekBoxAdapter):
    name = "tube8"
    label = "Tube8"
    base = "https://www.tube8.com"
    search_url = "https://www.tube8.com/searches.html"
    q_param = "q"
    hosts = ("tube8.com", "t8cdn.com", "phncdn.com", "ypncdn.com")
    quality = 0.88


class TnaFlixAdapter(Adapter):
    name = "tnaflix"
    label = "TNAFlix"
    category = "tube"
    hosts = ("tnaflix.com", "tnaflix.net")
    quality = 0.9
    interval = 0.8

    def referer(self) -> str:
        return "https://www.tnaflix.com/"

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "porn"
        self.limiter.throttle(self.name, self.interval)
        txt = self.http.get_text("https://www.tnaflix.com/search", params={"what": q, "page": page})
        if _no_results(txt):
            return []
        starts = [(m.start(), m.group(1)) for m in re.finditer(r'data-vid="(\d+)"', txt)]
        out, seen = [], set()
        for i, (pos, vid) in enumerate(starts):
            end = starts[i + 1][0] if i + 1 < len(starts) else min(len(txt), pos + 4500)
            b = txt[pos:end]
            if vid in seen:
                continue
            href = _first(r'<a[^>]*class="[^"]*video-thumb[^"]*"[^>]*href="([^"]+)"', b)
            if not href:
                continue
            seen.add(vid)
            title = _first(r'class="video-title[^"]*"[^>]*>(.*?)</a>', b) or _first(r'<img[^>]*alt="([^"]+)"', b)
            thumb = _first(r'<img[^>]*?\bdata-src="(https?://[^"]+)"', b) or _first(r'<img[^>]*?\bsrc="(https?://[^"]+)"', b)
            trailer = _first(r'data-trailer="(https?://[^"]+)"', b)
            dur = _parse_duration(_first(r'video-duration">([^<]+)<', b))
            author = _clean(_first(r'href="https?://www\.tnaflix\.com/profile/[^"]+"[^>]*>([^<]+)<', b)) or None
            out.append(Item(
                uid="tnaflix:" + vid, source=self.name, id=vid, category=self.category,
                title=_clean(_strip_tags(title)), url=_fix_url(href, "https://www.tnaflix.com"),
                media=[_unescape(trailer)] if trailer else [], thumb=_unescape(thumb),
                duration=dur, author=author,
            ))
        return out


class PornTrexAdapter(Adapter):
    name = "porntrex"
    label = "PornTrex"
    category = "tube"
    hosts = ("porntrex.com", "cdntrex.com")
    quality = 0.92
    interval = 0.8

    def referer(self) -> str:
        return "https://www.porntrex.com/"

    def _parse_html(self, txt: str) -> list[Item]:
        if _no_results(txt):
            return []
        starts = [(m.start(), m.group(1)) for m in re.finditer(r'data-item-id="(\d+)"', txt)]
        out, seen = [], set()
        for i, (pos, vid) in enumerate(starts):
            end = starts[i + 1][0] if i + 1 < len(starts) else min(len(txt), pos + 5000)
            b = txt[pos:end]
            if vid in seen:
                continue
            href = _first(r'<a[^>]*href="(https?://www\.porntrex\.com/video/[^"]+)"', b)
            if not href:
                continue
            seen.add(vid)
            title = _first(r'alt="([^"]+)"', b) or _first(r'title="([^"]+)"', b)
            thumb = _fix_url(_first(r'data-src="((?:https?:)?//[^"]+)"', b) or _first(r'src="((?:https?:)?//[^"]+)"', b))
            dur = _parse_duration(_first(r'<div class="durations">([^<]+)<', b)) or _parse_duration(_first(r'class="[^"]*duration[^"]*"[^>]*>([^<]+)<', b))
            views = _to_int(_first(r'class="viewsthumb"[^>]*>.*?([\d.,]+[KMBkmb]?)', b))
            quality = _clean(_first(r'<span class="quality"[^>]*>([^<]+)<', b))
            out.append(Item(
                uid="porntrex:" + vid, source=self.name, id=vid, category=self.category,
                title=_clean(title), url=href, thumb=thumb,
                duration=dur, views=views, quality=quality or "HD",
            ))
        return out

    def _search_normal(self, q: str, page: int) -> list[Item]:
        slug = urllib.parse.quote(q.replace(" ", "-"), safe="-")
        url = f"https://www.porntrex.com/search/{slug}/" if page <= 1 else f"https://www.porntrex.com/search/{slug}/{page}/"
        return self._parse_html(self.http.get_text(url))

    def _search_tag(self, q: str, page: int) -> list[Item]:
        slug = _tag_slug(q, "-")
        if not slug:
            return []
        url = f"https://www.porntrex.com/tags/{slug}/" if page <= 1 else f"https://www.porntrex.com/tags/{slug}/{page}/"
        try:
            return self._parse_html(self.http.get_text(url, timeout=9))
        except urllib.error.HTTPError:
            return []

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "porn"
        self.limiter.throttle(self.name, self.interval)
        mode = (extra or {}).get("match_mode") or "smart"
        if not _tag_slug(q, "-") or mode == "title":
            return self._search_normal(q, page)
        return _merge_search_and_tag(
            lambda: self._search_normal(q, page),
            lambda: self._search_tag(q, page),
            mode,
            q,
        )


# =========================================================================== #
# 2. 日韩 / JAV (jav)
# =========================================================================== #
class MissAVAdapter(Adapter):
    name = "missav"
    label = "MissAV · 中字"
    category = "jav"
    hosts = ("missav.live", "surrit.com", "fourhoi.com", "fivetiu.com")
    quality = 1.05
    interval = 0.6

    def referer(self) -> str:
        return "https://missav.live/"

    def thumb_fallbacks(self, url: str) -> list[str]:
        """MissAV 老片在 d.surrit.com 常返回 404，自动切换到 fourhoi.com 镜像封面（cover-t / cover-n）。"""
        out: list[str] = []
        if "surrit.com/" in url:
            alt = re.sub(r"https?://[^/]*surrit\.com/", "https://fourhoi.com/", url, count=1, flags=re.I)
            out.append(alt)
            if "/cover-t.jpg" in alt:
                out.append(alt.replace("/cover-t.jpg", "/cover-n.jpg"))
        elif "fourhoi.com/" in url:
            if "/cover-t.jpg" in url:
                out.append(url.replace("/cover-t.jpg", "/cover-n.jpg"))
            out.append(re.sub(r"https?://[^/]*fourhoi\.com/", "https://d.surrit.com/", url, count=1, flags=re.I))
        return out

    def _search_once(self, q: str, page: int, lang: str = "cn", throttle: bool = True, timeout=None) -> list[Item]:
        q = (q or "").strip() or "中文"
        if throttle:
            self.limiter.throttle(self.name, self.interval)
        url = f"https://missav.live/{lang}/search/" + urllib.parse.quote(q, safe="")
        params = {"page": page} if page > 1 else None
        try:
            txt = self.http.get_text(url, params=params, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            raise
        starts = [m.start() for m in re.finditer(r'class="thumbnail group"', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 4500)
            b = txt[pos:end]
            href = _first(r'<a[^>]*href="(https?://missav\.[^/]+/[^"]+)"', b)
            if not href:
                continue
            code = href.rstrip("/").rsplit("/", 1)[-1]
            if not code or "{" in code or code in seen:
                continue
            seen.add(code)
            title = _first(r'<img[^>]*alt="([^"]+)"', b) or _first(r'class="text-secondary[^"]*"[^>]*>(.*?)</a>', b)
            clean_title = _clean(_strip_tags(title))
            if clean_title == "item.title":
                continue
            thumb = _first(r'<img[^>]*?\bdata-src="(https?://[^"]+)"', b) or _first(r'<img[^>]*?\bsrc="(https?://[^"]+)"', b)
            prev = _first(r'<video[^>]*data-src="(https?://[^"]+)"', b)
            dur = _parse_duration(_first(r'bg-gray-800[^>]*>\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*<', b))
            match = JAV_CODE_RE.search(code)
            tags = [match[0].upper()] if match else []
            quality = ""
            if "中文字幕" in b or "中国語字幕" in b or "chinese-subtitle" in href.lower():
                tags.append("中文字幕")
                quality = "中字"
            if "无码" in clean_title or "無碼" in clean_title or "無修正" in clean_title or "uncensored" in code.lower():
                tags.append("无码")
            out.append(Item(
                uid="missav:" + code, source=self.name, id=code, category=self.category,
                title=clean_title or code.upper(), url=href,
                media=[_unescape(prev)] if prev else [], thumb=_unescape(thumb),
                duration=dur, tags=tags, quality=quality,
            ))
        return out

    def _search_pair(self, q: str, page: int, lang: str = "cn") -> list[Item]:
        """单次 Prism 翻页并发拉取站内 (2p-1, 2p) 两页，吞吐从 12 条翻倍至 24 条且相邻页零重叠。"""
        return _fetch_paired_pages(lambda term, p, thr: self._search_once(term, p, lang=lang, throttle=thr), q, page)

    def search(self, q, page, sort, extra=None):
        if (extra or {}).get("supplement"):
            return self._search_once(q, 2 * page - 1, lang=extra["supplement"], timeout=1)
        tr = (extra or {}).get("tr") if isinstance(extra, dict) else None
        intent = (tr or {}).get("intent") or {}
        orig = (tr or {}).get("orig") or (q or "").strip()
        ja = ((tr or {}).get("ja") or "").strip()
        zh_tw = ((tr or {}).get("zh_tw") or "").strip()

        # 番号：保持单次精准请求；非番号纯英文/非中文：并发拉取 (2p-1, 2p)
        if intent.get("code"):
            return self._search_once(q, page, lang="cn")
        if not CJK_RE.search(orig):
            return self._search_pair(q, page, lang="cn")

        # 中文非番号：page=1 与 page>=2 使用同一有序候选计划，避免翻页时掉回空查询或错语言
        plan: list[tuple[str, str]] = []
        seen_plan: set[tuple[str, str]] = set()

        def add_step(lang: str, term: str):
            t = (term or "").strip()
            if not t:
                return
            key = (lang, t.casefold())
            if key not in seen_plan:
                seen_plan.add(key)
                plan.append((lang, t))

        core_ja = (tr or {}).get("core_ja") or (ja.split() if ja else [])
        core_zh = (tr or {}).get("core_zh") or []
        is_title = bool(intent.get("is_title")) or len(core_ja) >= 2
        ja_pair = (tr or {}).get("ai_ja") or (" ".join(core_ja[:2]).strip() if len(core_ja) >= 2 else ja)
        ja_single = core_ja[0].strip() if core_ja else ja
        zh_pair = " ".join(core_zh[:2]).strip() if len(core_zh) >= 2 else (orig if len(orig) <= 10 else "")
        zh_single = core_zh[0].strip() if core_zh else (orig if len(orig) <= 10 else "")

        if is_title and not intent.get("actresses"):
            # 长标题/剧情短语：先查核心 2 词日文（/ja/）与核心 2 词中文（/cn/），不足时回退到单核心词（/cn/ 与 /ja/）
            if ja_pair:
                add_step("ja", ja_pair)
            if zh_pair:
                add_step("cn", zh_pair)
            if ja_single:
                add_step("cn", ja_single)
                add_step("ja", ja_single)
            if zh_single:
                add_step("cn", zh_single)
        else:
            if ja:
                add_step("ja", ja)
            cn_q = orig or zh_tw
            if cn_q:
                add_step("cn", cn_q)
            if ja:
                add_step("cn", ja)
            if zh_tw and zh_tw != cn_q:
                add_step("cn", zh_tw)

        if not plan:
            return self._search_pair(q, page, lang="cn")

        out: list[Item] = []
        by_uid: dict[str, Item] = {}
        last_err: Exception | None = None
        for idx, (lang, term) in enumerate(plan[:4]):
            if idx >= 2 and len(out) >= 24:
                break
            if idx == 1 and len(out) >= 24 and plan[0][0] == "cn":
                break
            if idx >= 3 and len(out) >= 12:
                break
            try:
                # 已有 20+ 条且仅作 /cn/ 补充时拉单页即可，兼顾速度与中字补全且与翻页零重叠
                if idx > 0 and len(out) >= 20:
                    batch = self._search_once(term, page, lang=lang)
                else:
                    batch = self._search_pair(term, page, lang=lang)
            except Exception as exc:
                last_err = exc
                continue
            for it in batch:
                if it.uid in by_uid:
                    # 若 /cn/ 补充到中文字幕标记，合并保留
                    existing = by_uid[it.uid]
                    if it.quality == "中字" and not existing.quality:
                        existing.quality = "中字"
                        if "中文字幕" not in existing.tags:
                            existing.tags.append("中文字幕")
                    continue
                by_uid[it.uid] = it
                out.append(it)
        if not out and last_err is not None:
            raise last_err
        return out


class JableAdapter(Adapter):
    """Jable.TV — 高清日韩 JAV 站（24 条/页，支持繁/日/番号与直接 HLS 播放）。"""
    name = "jable"
    label = "Jable.TV · 高清"
    category = "jav"
    hosts = ("jable.tv", "assets-cdn.jable.tv", "mushroomtrack.com")
    quality = 1.02
    interval = 1.2

    def referer(self) -> str:
        return "https://jable.tv/"

    def _search_once(self, q: str, page: int) -> list[Item]:
        q = (q or "").strip() or "黑絲"
        self.limiter.throttle(self.name, self.interval)
        url = f"https://jable.tv/search/{urllib.parse.quote(q, safe='')}/"
        params = (
            {
                "mode": "async",
                "function": "get_block",
                "block_id": "list_videos_videos_list_search_result",
                "q": q,
                "from": f"{page:02d}",
            }
            if page > 1
            else None
        )
        txt = ""
        for attempt in range(2):
            try:
                txt = self.http.get_text(url, params=params)
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return []
                if exc.code == 403 and attempt == 0:
                    time.sleep(1.2)
                    continue
                raise
        if _no_results(txt):
            return []
        starts = [m.start() for m in re.finditer(r'class="video-img-box\b', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 3200)
            b = txt[pos:end]
            href = _first(r'<a[^>]*href="(https?://jable\.tv/videos/[^"]+)"', b)
            if not href:
                continue
            slug = href.rstrip("/").rsplit("/", 1)[-1]
            if not slug or slug in seen:
                continue
            seen.add(slug)
            title = _clean(_strip_tags(_first(r'<h6[^>]*class="title"[^>]*>\s*<a[^>]*>(.*?)</a>', b)))
            if not title:
                title = slug.upper()
            thumb = _first(r'data-src="(https?://[^"]+)"', b)
            if not thumb:
                cand_img = _first(r'<img[^>]*?\bsrc="(https?://[^"]+)"', b)
                if cand_img and "placeholder" not in cand_img:
                    thumb = cand_img
            prev = _first(r'data-preview="(https?://[^"]+)"', b)
            dur = _parse_duration(_first(r'class="label"[^>]*>\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*<', b))
            sub_blk = _first(r'<p[^>]*class="sub-title"[^>]*>(.*?)</p>', b)
            nums = re.findall(r"</svg>\s*([\d\s.,]+[KMBkmb]?)", sub_blk)
            views = _to_int(nums[0]) if len(nums) >= 1 else None
            likes = _to_int(nums[1]) if len(nums) >= 2 else None
            match = JAV_CODE_RE.search(slug) or JAV_CODE_RE.search(title)
            tags = [match[0].upper()] if match else []
            quality = ""
            if "中文字幕" in title or "中字" in title or "chinese" in slug.lower():
                tags.append("中文字幕")
                quality = "中字"
            elif "无码" in title or "無碼" in title or "無修正" in title:
                tags.append("无码")
            out.append(Item(
                uid="jable:" + slug, source=self.name, id=slug, category=self.category,
                title=title, url=href,
                media=[_unescape(prev)] if prev else [], thumb=_unescape(thumb),
                duration=dur, views=views, likes=likes, tags=tags, quality=quality,
            ))
        return out

    def search(self, q, page, sort, extra=None):
        return self._multi_search(q, page, extra, self._search_once, min_results=16, max_queries=3)


class Av123Adapter(Adapter):
    """123AV — 高可用中/日/英 JAV 源（并发双分页 24 条/页，无结果返回 0 条）。"""
    name = "123av"
    label = "123AV · 中字"
    category = "jav"
    hosts = ("123av.com", "123av.me", "icdn.123av.me")
    quality = 1.0
    interval = 0.5

    def referer(self) -> str:
        return "https://123av.com/"

    def _search_once(self, q: str, page: int, lang: str = "cn", throttle: bool = True, timeout=None) -> list[Item]:
        q = (q or "").strip() or "中文"
        if throttle:
            self.limiter.throttle(self.name, self.interval)
        url = f"https://123av.com/{lang}/search"
        params = {"keyword": q, "page": page}
        try:
            txt = self.http.get_text(url, params=params, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            raise
        if _no_results(txt):
            return []
        starts = [m.start() for m in re.finditer(r'<div class="card"(?:\s|>)', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 3500)
            b = txt[pos:end]
            href = _first(r'class="card__cover"[^>]*href="([^"]+/v/[^"]+)"', b) or _first(r'href="([^"]+/v/[^"]+)"', b)
            if not href:
                continue
            slug = href.rstrip("/").rsplit("/", 1)[-1]
            if not slug or slug in seen:
                continue
            seen.add(slug)
            title = _clean(_strip_tags(_first(r'class="card__link"[^>]*>(.*?)</a>', b))) or slug.upper()
            thumb = _first(r'class="card__img"[^>]*src="(https?://[^"]+)"', b) or _first(r'data-src="(https?://[^"]+)"', b)
            dur = _parse_duration(_first(r'class="card__dur"[^>]*>([^<]+)<', b))
            views = _to_int(_first(r'class="card__views"[^>]*>.*?</svg>\s*([\d.,]+[KMBkmb]?)', b))
            match = JAV_CODE_RE.search(slug) or JAV_CODE_RE.search(title)
            tags = [match[0].upper()] if match else []
            quality = ""
            if "中文字幕" in title or "中国語字幕" in title or "中字" in title:
                tags.append("中文字幕")
                quality = "中字"
            if "uncensored" in slug.lower() or "无码" in title or "無碼" in title or "無修正" in title:
                tags.append("无码")
            out.append(Item(
                uid="123av:" + slug, source=self.name, id=slug, category=self.category,
                title=title, url=_fix_url(href, "https://123av.com"),
                thumb=_unescape(thumb), duration=dur, views=views, tags=tags, quality=quality,
            ))
        return out

    def _search_pair(self, q: str, page: int, lang: str = "cn") -> list[Item]:
        return _fetch_paired_pages(lambda term, p, thr: self._search_once(term, p, lang=lang, throttle=thr), q, page)

    def search(self, q, page, sort, extra=None):
        if (extra or {}).get("supplement"):
            return self._search_once(q, 2 * page - 1, timeout=1)
        tr = (extra or {}).get("tr") if isinstance(extra, dict) else None
        intent = (tr or {}).get("intent") or {}
        if intent.get("code"):
            return self._search_once(q, page, lang="cn")
        return self._multi_search(q, page, extra, lambda qq, p: self._search_pair(qq, p, lang="cn"), min_results=20, max_queries=3)


class JavBangersAdapter(Adapter):
    """JavBangers — 高吞吐英文/罗马音/番号 JAV 站（单页 60-72 条，支持原生 KVS 多档 MP4 直链）。"""
    name = "javbangers"
    label = "JavBangers"
    category = "jav"
    hosts = ("javbangers.com", "cdntrex.com", "jav.cdntrex.com")
    quality = 0.92
    interval = 0.7

    def referer(self) -> str:
        return "https://www.javbangers.com/"

    def _search_once(self, q: str, page: int) -> list[Item]:
        q = (q or "").strip() or "jav"
        self.limiter.throttle(self.name, self.interval)
        slug = urllib.parse.quote(q.replace(" ", "-"), safe="-")
        url = f"https://www.javbangers.com/search/{slug}/"
        params = (
            {
                "mode": "async",
                "function": "get_block",
                "block_id": "list_videos_videos_list_search_result",
                "q": q,
                "from_videos": page,
            }
            if page > 1
            else None
        )
        try:
            txt = self.http.get_text(url, params=params)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            raise
        if _no_results(txt):
            return []
        starts = [m.start() for m in re.finditer(r'<div class="video-item\b', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 3500)
            b = txt[pos:end]
            href = _first(r'<a[^>]*href="(https?://www\.javbangers\.com/video/\d+/[^"]+)"', b)
            vid = _first(r'href="https?://www\.javbangers\.com/video/(\d+)/', b)
            if not href or not vid or vid in seen:
                continue
            seen.add(vid)
            title = _clean(
                _first(r'class="inf"[^>]*>\s*<a[^>]*title="([^"]+)"', b)
                or _first(r'<a[^>]*href="https?://www\.javbangers\.com/video/[^"]+"[^>]*title="([^"]+)"', b)
                or _first(r'alt="([^"]+)"', b)
            )
            thumb = _first(r'data-original="(https?://[^"]+)"', b) or _first(r'data-src="(https?://[^"]+)"', b)
            dur = _parse_duration(_first(r'class="durations"[^>]*>.*?(\d{1,2}:\d{2}(?::\d{2})?)', b))
            views = _to_int(_first(r'class="viewsthumb"[^>]*>\s*([\d\s.,]+[KMBkmb]?)\s*views', b))
            quality = _clean(_first(r'class="hd-text-icon"[^>]*>([^<]+)<', b))
            match = JAV_CODE_RE.search(title)
            tags = [match[0].upper()] if match else []
            out.append(Item(
                uid="javbangers:" + vid, source=self.name, id=vid, category=self.category,
                title=title or vid, url=href, thumb=_unescape(thumb),
                duration=dur, views=views, tags=tags, quality=quality or "HD",
            ))
        return out

    def search(self, q, page, sort, extra=None):
        return self._multi_search(q, page, extra, self._search_once, min_results=24, max_queries=2)


class NetflavAdapter(Adapter):
    name = "netflav"
    label = "Netflav · JAV"
    category = "jav"
    hosts = (
        "netflav.com", "dmm.co.jp", "r18.com", "javcdn.com",
        "jbkcdn.com", "7mmtv.tv", "7mmtv.sx", "1024cdn.sx",
        "2024cdn.sx", "2026cdn.sx", "98avcdn.xyz", "javbooks.com",
        "yescumplease.com", "fourhoi.com", "surrit.com",
    )
    quality = 0.96
    interval = 0.6
    _DEAD_THUMB_HOSTS = ("jbkcdn.", "yescumplease.com", "7mmtv.tv", "7mmtv.sx")

    def referer(self) -> str:
        return "https://netflav.com/"

    def thumb_fallbacks(self, url: str) -> list[str]:
        out: list[str] = []
        if "fourhoi.com/" in url:
            if "/cover-t.jpg" in url:
                out.append(url.replace("/cover-t.jpg", "/cover-n.jpg"))
            out.append(re.sub(r"https?://[^/]*fourhoi\.com/", "https://d.surrit.com/", url, count=1, flags=re.I))
        elif "surrit.com/" in url:
            out.append(re.sub(r"https?://[^/]*surrit\.com/", "https://fourhoi.com/", url, count=1, flags=re.I))
        return out

    def _search_once(self, q: str, page: int, throttle: bool = True, timeout=None) -> list[Item]:
        q = (q or "").strip() or "cosplay"
        if throttle:
            self.limiter.throttle(self.name, self.interval)
        try:
            txt = self.http.get_text("https://netflav.com/search", params={"type": "title", "keyword": q, "page": page},
                                     timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            raise
        raw = _first(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', txt)
        if not raw:
            return []
        try:
            nd = json.loads(raw)
            sr = nd["props"]["initialState"]["search"]
            total_pages = int(sr.get("pages") or 0)
            if total_pages and page > total_pages:
                return []
            docs = sr["docs"]
        except Exception:
            return []
        out, seen = [], set()
        for doc in docs if isinstance(docs, list) else []:
            if not isinstance(doc, dict):
                continue
            vid = str(doc.get("videoId") or doc.get("code") or "")
            if not vid or vid in seen:
                continue
            seen.add(vid)
            code = str(doc.get("code") or "").strip()
            title = _clean(doc.get("title") or code)
            preview_cands = [doc.get("preview") or "", *(doc.get("previewImages") or [])]
            thumb = next(
                (u for u in preview_cands if u and not any(bad in u.lower() for bad in self._DEAD_THUMB_HOSTS)),
                "",
            )
            if not thumb and code:
                slug = re.sub(r"[^a-z0-9_-]+", "", code.strip().lower()).replace("_", "-")
                if slug:
                    thumb = f"https://fourhoi.com/{slug}/cover-t.jpg"
            tags = [code] if code else []
            if doc.get("subtitled"):
                tags.append("中文字幕")
            actors_clean: list[str] = []
            seen_act: set[str] = set()
            for raw_act in (doc.get("actors") or []):
                name = re.sub(r"^(?:jp|zh|en):", "", str(raw_act or "").strip(), flags=re.I).strip()
                if name and name.casefold() not in seen_act:
                    seen_act.add(name.casefold())
                    actors_clean.append(name)
            if actors_clean:
                tags.extend(actors_clean[:6])
            extra_titles = []
            for field_name in ("title_zh", "title_en"):
                val = _clean(doc.get(field_name) or "")
                if val and val != title and val not in extra_titles:
                    extra_titles.append(val)
            out.append(Item(
                uid="netflav:" + vid, source=self.name, id=vid, category=self.category,
                title=title, url=f"https://netflav.com/video?id={vid}",
                thumb=_unescape(thumb), tags=tags,
                author=" / ".join(actors_clean[:2]) if actors_clean else None,
                snippet=" | ".join(extra_titles)[:300],
                views=_to_int(doc.get("views")),
                created=_parse_time(doc.get("sourceDate") or doc.get("createdAt")),
                quality="中字" if doc.get("subtitled") else "",
            ))
        return out

    def search(self, q, page, sort, extra=None):
        if (extra or {}).get("supplement"):
            return self._search_once(q, 2 * page - 1, timeout=1)
        tr = (extra or {}).get("tr") if isinstance(extra, dict) else None
        intent = (tr or {}).get("intent") or {}
        if intent.get("code"):
            return self._search_once(q, page)
        return self._multi_search(
            q, page, extra,
            lambda qq, p: _fetch_paired_pages(self._search_once, qq, p),
            min_results=24, max_queries=3,
        )


class JavHDAdapter(Adapter):
    name = "javhd"
    label = "JAVHD"
    category = "jav"
    hosts = ("javhdporn.net", "dmm.co.jp", "javcdn.com", "pornfhd.com", "wp.com")
    quality = 0.9
    interval = 0.8

    def referer(self) -> str:
        return "https://www.javhdporn.net/"

    def thumb_fallbacks(self, url: str) -> list[str]:
        out: list[str] = []
        if "pics.pornfhd.com/s/" in url:
            rest = url.split("pics.pornfhd.com/s/", 1)[1]
            out.append("https://i0.wp.com/pics.dmm.co.jp/" + rest)
            out.append("https://pics.dmm.co.jp/" + rest)
        elif "pics.dmm.co.jp/" in url and "wp.com/" not in url:
            rest = url.split("pics.dmm.co.jp/", 1)[1]
            out.append("https://pics.pornfhd.com/s/" + rest)
            out.append("https://i0.wp.com/pics.dmm.co.jp/" + rest)
        return out

    def _search_once(self, q: str, page: int) -> list[Item]:
        q = (q or "").strip() or "cosplay"
        self.limiter.throttle(self.name, self.interval)
        slug = urllib.parse.quote(q, safe="")
        url = f"https://www.javhdporn.net/search/{slug}/" if page <= 1 else f"https://www.javhdporn.net/search/{slug}/page/{page}/"
        try:
            txt = self.http.get_text(url)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            raise
        if _no_results(txt):
            return []
        starts = [m.start() for m in re.finditer(r'<article\b', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 4500)
            b = txt[pos:end]
            pid = _first(r'data-post-id="(\d+)"', b) or _first(r'id="post-(\d+)"', b)
            href = _first(r'<a[^>]*href="(https?://www\.javhdporn\.net/(?:v2/)?video/[^"]+)"', b)
            if not pid or not href or pid in seen:
                continue
            seen.add(pid)
            title = _first(r'title="([^"]+)"', b) or _first(r'<header[^>]*>.*?<span[^>]*>([^<]+)<', b)
            thumb_cands = [
                _first(r'<img[^>]*?\bdata-src="(https?://[^"]+)"', b),
                _first(r'<img[^>]*?\bsrc="(https?://[^"]+)"', b),
                _first(r'<img[^>]*?\bdata-wpsrc="(https?://[^"]+)"', b),
                _first(r'data-thumbs=\'(https?://[^,\']+)', b),
            ]
            thumb = next((u for u in thumb_cands if u and "/404." not in u.lower()), "")
            mediabook = _first(r'data-mediabook="(https?://[^"]+)"', b)
            media = [_unescape(mediabook)] if mediabook.lower().endswith((".mp4", ".webm")) else []
            dur = _parse_duration(_first(r'class="duration"[^>]*>([^<]+)<', b))
            views = _to_int(_first(r'class="views"[^>]*>([^<]+)<', b))
            out.append(Item(
                uid="javhd:" + pid, source=self.name, id=pid, category=self.category,
                title=_clean(title), url=href, media=media, thumb=_unescape(thumb),
                duration=dur, views=views, quality="HD",
            ))
        return out

    def search(self, q, page, sort, extra=None):
        return self._multi_search(q, page, extra, self._search_once, min_results=18, max_queries=3)


class JavGGAdapter(Adapter):
    name = "javgg"
    label = "JavGG"
    category = "jav"
    hosts = ("javgg.net", "javcode.net", "dmm.co.jp")
    quality = 0.88
    interval = 0.8

    def referer(self) -> str:
        return "https://javgg.net/"

    def _search_once(self, q: str, page: int) -> list[Item]:
        q = (q or "").strip() or "cosplay"
        self.limiter.throttle(self.name, self.interval)
        url = f"https://javgg.net/page/{page}/" if page > 1 else "https://javgg.net/"
        try:
            txt = self.http.get_text(url, params={"s": q}, timeout=5)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            raise
        if _no_results(txt):
            return []
        starts = [m.start() for m in re.finditer(r'class="result-item"', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 3500)
            b = txt[pos:end]
            href = _first(r'<a[^>]*href="(https?://javgg\.net/jav/[^"]+)"', b)
            if not href or href in seen:
                continue
            seen.add(href)
            slug = href.rstrip("/").rsplit("/", 1)[-1]
            title = _first(r'class="title"[^>]*><a[^>]*>([^<]+)<', b) or _first(r'alt="([^"]+)"', b)
            thumb = _first(r'<img[^>]*?\bsrc="(https?://[^"]+)"', b)
            studio = _clean(_first(r'<span class="year">([^<]+)<', b))
            snippet = _clean(_strip_tags(_first(r'class="contenido"[^>]*>(.*?)</div>', b)))[:320]
            out.append(Item(
                uid="javgg:" + slug, source=self.name, id=slug, category=self.category,
                title=_clean(title), url=href, thumb=_unescape(thumb),
                author=studio or None, snippet=snippet,
                quality="降码" if "reduce" in slug.lower() else "",
            ))
        return out

    def search(self, q, page, sort, extra=None):
        return self._multi_search(q, page, extra, self._search_once, min_results=18, max_queries=3)


# =========================================================================== #
# 3. 福利姬 / Cosplay / 创作者 / 全网泄密聚合 (creator)
# =========================================================================== #
class MrdsAdapter(Adapter):
    """每日大赛 (mrds66.com) — 中文热门视频/吃瓜/网红/Cos 聚合，支持关键词搜索与原生 /tag/ 标签直搜。"""
    name = "mrds"
    label = "每日大赛"
    category = "mrds"
    hosts = ("mrds66.com", "ljsjlr.cn")
    quality = 1.02
    interval = 0.7
    BASE = "https://www.mrds66.com"
    _IMG_KEY = bytes([102, 53, 100, 57, 54, 53, 100, 102, 55, 53, 51, 51, 54, 50, 55, 48])
    _IMG_IV = bytes([57, 55, 98, 54, 48, 51, 57, 52, 97, 98, 99, 50, 102, 98, 101, 49])

    def referer(self) -> str:
        return self.BASE + "/"

    def decode_thumb(self, raw: bytes) -> bytes:
        if not raw or len(raw) < 16:
            return raw
        # 已是明文图片直接放行
        if (raw[:3] == b"\xff\xd8\xff" or raw[:8] == b"\x89PNG\r\n\x1a\n"
                or raw[:6] in (b"GIF87a", b"GIF89a")
                or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")):
            return raw
        if len(raw) % 16 != 0:
            return raw
        try:
            import pyaes
            dec = pyaes.Decrypter(pyaes.AESModeOfOperationCBC(self._IMG_KEY, iv=self._IMG_IV))
            out = dec.feed(raw) + dec.feed()
            if out and (out[:3] == b"\xff\xd8\xff" or out[:8] == b"\x89PNG\r\n\x1a\n"
                        or out[:6] in (b"GIF87a", b"GIF89a")
                        or (out[:4] == b"RIFF" and out[8:12] == b"WEBP")):
                return out
        except Exception:
            pass
        return raw

    def _parse_html(self, txt: str) -> list[Item]:
        starts = [m.start() for m in re.finditer(r"<article\b", txt, re.I)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 4500)
            b = txt[pos:end]
            href = _first(r'<a[^>]*href="(/archives/\d+/?)"', b) or _first(r'content="(/archives/\d+/?)"', b)
            if not href:
                continue
            aid = _first(r"/archives/(\d+)", href)
            if not aid or aid in seen:
                continue
            seen.add(aid)
            title = _clean(_strip_tags(_first(r'<h2[^>]*class="post-card-title"[^>]*>(.*?)</h2>', b)))
            if not title:
                continue
            thumb = (
                _first(r'z-bg-loader-url="(https?://[^"]+)"', b)
                or _first(r'itemprop="thumbnailUrl"\s+content="(https?://[^"]+)"', b)
                or _first(r'itemprop="image"\s+content="(https?://[^"]+)"', b)
            )
            author = _clean(_first(r'itemprop="name"\s+content="([^"]+)"', b)) or None
            date_s = _first(r'itemprop="datePublished"\s+content="([^"]+)"', b) or _first(r'itemprop="dateModified"\s+content="([^"]+)"', b)
            info_blk = _first(r'class="post-card-info"[^>]*>(.*?)</div>', b)
            cat_spans = re.findall(r"<span[^>]*>([^<]+)</span>", info_blk)
            tags: list[str] = []
            if cat_spans:
                raw_cats = _clean(cat_spans[-1]).strip("•· ")
                if raw_cats and not re.search(r"\d{4}\s*年", raw_cats):
                    tags = [t.strip() for t in re.split(r"[,，/]+", raw_cats) if t.strip()][:5]
            out.append(Item(
                uid="mrds:" + aid, source=self.name, id=aid, category=self.category,
                title=title, url=self.BASE + href, thumb=_unescape(thumb),
                author=author, created=_parse_time(date_s), tags=tags, kind="video",
            ))
        return out

    def _search_normal(self, q: str, page: int) -> list[Item]:
        q_enc = urllib.parse.quote(q, safe="")
        url = f"{self.BASE}/search/{q_enc}/" if page <= 1 else f"{self.BASE}/search/{q_enc}/{page}/"
        try:
            txt = self.http.get_text(url, timeout=10)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            if exc.code == 403:
                raise RuntimeError("该关键词触发每日大赛反爬验证（未命中边缘缓存），请点击下方按钮在浏览器打开原站搜索") from None
            raise
        return self._parse_html(txt)

    def _search_tag(self, q: str, page: int) -> list[Item]:
        tag = (q or "").strip()
        if not tag or len(tag) > 24 or len(tag.split()) > 2:
            return []
        t_enc = urllib.parse.quote(tag, safe="")
        url = f"{self.BASE}/tag/{t_enc}/" if page <= 1 else f"{self.BASE}/tag/{t_enc}/{page}/"
        try:
            txt = self.http.get_text(url, timeout=10)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return []
            if exc.code == 403:
                raise RuntimeError("该标签触发每日大赛反爬验证（未命中边缘缓存），请点击下方按钮在浏览器打开原站搜索") from None
            return []
        return self._parse_html(txt)

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip()
        self.limiter.throttle(self.name, self.interval)
        if not q:
            url = f"{self.BASE}/" if page <= 1 else f"{self.BASE}/page/{page}/"
            return self._parse_html(self.http.get_text(url, timeout=10))
        mode = (extra or {}).get("match_mode") or "smart"
        if mode == "title" or len(q) > 24 or len(q.split()) > 2:
            return self._search_normal(q, page)
        return _merge_search_and_tag(
            lambda: self._search_normal(q, page),
            lambda: self._search_tag(q, page),
            mode,
            q,
        )


class NoodleMagAdapter(Adapter):
    """NoodleMagazine — 聚合 VK / OK / OnlyFans / 福利姬 / 全网视频的强力引擎。"""
    name = "noodlemag"
    label = "NoodleMag · 聚合"
    category = "creator"
    hosts = ("noodlemagazine.com", "pvvstream.pro", "okcdn.ru", "userapi.com", "vkuservideo.net")
    quality = 1.05
    interval = 0.8

    def referer(self) -> str:
        return "https://noodlemagazine.com/"

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "cosplay"
        self.limiter.throttle(self.name, self.interval)
        params = {"p": max(0, page - 1)}
        if sort == "long":
            params["sort"] = "1"
        elif sort == "new":
            params["sort"] = "0"
        txt = self.http.get_text("https://noodlemagazine.com/video/" + urllib.parse.quote(q, safe=""), params=params)
        if _no_results(txt):
            return []
        starts = [m.start() for m in re.finditer(r'class="item"\s+data-video-title-base=', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 3500)
            b = txt[pos:end]
            href = _first(r'<a[^>]*href="(/watch/[^"]+)"', b)
            if not href:
                continue
            vid = href.rsplit("/", 1)[-1]
            if not vid or vid in seen:
                continue
            seen.add(vid)
            title = _first(r'data-video-title-base="([^"]+)"', b) or _first(r'data-video-title-text[^>]*>([^<]+)<', b)
            thumb = _first(r'data-src="(https?://[^"]+)"', b)
            dur = _parse_duration(_first(r'class="m_time"[^>]*>.*?</svg>\s*([^<]+)<', b))
            views = _to_int(_first(r'class="m_views"[^>]*>.*?</svg>\s*([^<]+)<', b))
            quality = _clean(_first(r'class="hd_mark"[^>]*>([^<]+)<', b))
            out.append(Item(
                uid="noodlemag:" + vid, source=self.name, id=vid, category=self.category,
                title=_clean(title), url="https://noodlemagazine.com" + href, thumb=_unescape(thumb),
                duration=dur, views=views, quality=quality,
            ))
        return out


class EroMeAdapter(Adapter):
    """EroMe — 福利姬 / Cosplay / OnlyFans 专辑与短视频大本营。"""
    name = "erome"
    label = "EroMe · 专辑"
    category = "creator"
    hosts = ("erome.com",)
    quality = 1.02
    interval = 0.8

    def referer(self) -> str:
        return "https://www.erome.com/"

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "cosplay"
        self.limiter.throttle(self.name, self.interval)
        params = {"q": q, "page": page}
        if sort == "new":
            params["o"] = "new"
        try:
            txt = self.http.get_text("https://www.erome.com/search", params=params)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            raise
        if _no_results(txt):
            return []
        starts = [m.start() for m in re.finditer(r'id="album-(\d+)"', txt)]
        out, seen = [], set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 3500)
            b = txt[pos:end]
            aid = _first(r'id="album-(\d+)"', b)
            href = _first(r'class="album-link"[^>]*href="(https?://www\.erome\.com/a/[^"]+)"', b)
            if not aid or not href or aid in seen:
                continue
            seen.add(aid)
            title = _first(r'class="album-title"[^>]*>([^<]+)<', b) or _first(r'<img[^>]*alt="([^"]+)"', b)
            thumb = _first(r'<img[^>]*?\bdata-src="(https?://[^"]+)"', b) or _first(r'<img[^>]*?\bsrc="(https?://[^"]+)"', b)
            views = _to_int(_first(r'album-bottom-views"[^>]*>.*?</svg>\s*([^<]+)<', b))
            n_vid = _first(r'album-videos"[^>]*>.*?</svg>\s*(\d+)', b)
            n_img = _first(r'album-images"[^>]*>.*?</svg>\s*(\d+)', b)
            author = _clean(_first(r'class="album-user"[^>]*>([^<]+)<', b)) or None
            tags = []
            if n_vid:
                tags.append(f"{n_vid} 视频")
            if n_img:
                tags.append(f"{n_img} 图")
            out.append(Item(
                uid="erome:" + aid, source=self.name, id=aid, category=self.category,
                title=_clean(title), url=href, thumb=_unescape(thumb),
                views=views, author=author, tags=tags,
                kind="video" if n_vid else "image",
            ))
        return out


class KemonoBaseAdapter(Adapter):
    """Coomer (OnlyFans/Fansly) & Kemono (Patreon/Fanbox/Fantia) 官方 JSON API 共用基类。"""
    site_host = "coomer.st"
    img_host = "img.coomer.st"
    category = "creator"
    quality = 1.0
    interval = 1.1

    def __init__(self, cfg, http, limiter):
        super().__init__(cfg, http, limiter)
        self._resp_cache: dict[tuple[str, int], tuple[float, list]] = {}
        self._resp_lock = threading.Lock()

    def referer(self) -> str:
        return f"https://{self.site_host}/"

    def thumb_fallbacks(self, url: str) -> list[str]:
        if "/banners/" in url:
            return [url.replace("/banners/", "/icons/", 1)]
        return []

    def _fetch_posts(self, q: str, page: int, fresh: bool = False) -> list:
        ckey = (q.casefold(), page)
        now = time.monotonic()
        if not fresh:
            with self._resp_lock:
                hit = self._resp_cache.get(ckey)
                if hit and now - hit[0] < 90.0:
                    return hit[1]
        params: dict = {"o": max(0, (page - 1) * 50)}
        if q:
            params["q"] = q
        data = None
        for attempt in range(2):
            self.limiter.throttle(self.name, self.interval)
            try:
                data = self.http.get_json(f"https://{self.site_host}/api/v1/posts", params=params)
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 429 and attempt == 0:
                    time.sleep(1.3)
                    continue
                raise
        posts = data.get("posts") if isinstance(data, dict) else data
        out_posts = posts if isinstance(posts, list) else []
        with self._resp_lock:
            if len(self._resp_cache) >= 24:
                self._resp_cache.pop(next(iter(self._resp_cache)))
            self._resp_cache[ckey] = (time.monotonic(), out_posts)
        return out_posts

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip()
        fresh = bool((extra or {}).get("fresh"))
        posts = self._fetch_posts(q, page, fresh=fresh)
        terms = [t.lstrip("@").casefold() for t in q.split()]
        out, seen = [], set()
        for p in posts if isinstance(posts, list) else []:
            if not isinstance(p, dict):
                continue
            pid = str(p.get("id") or "")
            svc = str(p.get("service") or "")
            user = str(p.get("user") or "")
            uid = f"{self.name}:{svc}:{user}:{pid}"
            if not pid or uid in seen:
                continue
            seen.add(uid)
            files = []
            if isinstance(p.get("file"), dict) and p["file"].get("path"):
                files.append(p["file"])
            for att in (p.get("attachments") or []):
                if isinstance(att, dict) and att.get("path"):
                    files.append(att)

            thumb = ""
            media = []
            img_urls = []
            has_video = False
            for f in files:
                path = str(f.get("path") or "")
                ext = path.rsplit(".", 1)[-1].lower() if "." in path else ""
                if ext in ("jpg", "jpeg", "png", "webp", "gif"):
                    img_u = f"https://{self.img_host}/thumbnail/data{path}"
                    if not thumb:
                        thumb = img_u
                    if len(img_urls) < 24:
                        img_urls.append(img_u)
                elif ext in ("mp4", "webm", "m4v", "mov"):
                    has_video = True
                    if len(media) < 2:
                        media.append(f"https://{self.site_host}/data{path}")
            if not has_video and img_urls:
                media = img_urls
            if not thumb and svc and user:
                # 纯视频贴无配图附件时，自动使用创作者 16:9 横幅（404 时由服务端无缝退回头像），避免空白占位图
                thumb = f"https://{self.img_host}/banners/{svc}/{user}"

            title = _clean(p.get("title") or "") or _clean(_strip_tags(p.get("substring") or "")) or f"{svc}/{user} #{pid}"
            snippet = _clean(_strip_tags(p.get("substring") or p.get("content") or ""))[:500]
            creator = str(p.get("username") or p.get("name") or user)
            # API 有时忽略 q 返回全站时间线。保留能在帖子或作者上核对的命中。
            blob = f"{title} {snippet} {creator} {user}".casefold()
            if terms and not any(t in blob for t in terms):
                continue
            tags = [svc]
            if len(files) > 1:
                tags.append(f"{len(files)} 附件")
            out.append(Item(
                uid=uid, source=self.name, id=pid, category=self.category,
                title=title,
                url=f"https://{self.site_host}/{svc}/user/{user}/post/{pid}",
                media=media, thumb=thumb,
                author=f"{creator} ({svc})", snippet=snippet,
                created=_parse_time(p.get("published")),
                tags=tags,
                kind="video" if has_video else "image",
                quality="视频" if has_video else "",
            ))
        return out


class CoomerAdapter(KemonoBaseAdapter):
    name = "coomer"
    label = "Coomer · OF"
    site_host = "coomer.st"
    img_host = "img.coomer.st"
    hosts = ("coomer.st", "coomer.su")


class KemonoAdapter(KemonoBaseAdapter):
    name = "kemono"
    label = "Kemono · 画师"
    site_host = "kemono.cr"
    img_host = "img.kemono.cr"
    hosts = ("kemono.cr", "kemono.su")


class RedGifsAdapter(Adapter):
    name = "redgifs"
    label = "RedGifs"
    category = "creator"
    hosts = ("redgifs.com",)
    quality = 0.95
    interval = 0.5
    API = "https://api.redgifs.com"

    def __init__(self, cfg, http, limiter):
        super().__init__(cfg, http, limiter)
        self._token = ""
        self._exp = 0.0
        self._lock = threading.Lock()

    def _temp_token(self, refresh: bool = False) -> str:
        with self._lock:
            if refresh or not self._token or time.time() > self._exp - 60:
                d = self.http.get_json(self.API + "/v2/auth/temporary")
                self._token = d.get("token") or ""
                self._exp = time.time() + 3000
            return self._token

    @staticmethod
    def _jwt_expired(tok: str) -> bool:
        try:
            parts = tok.split(".")
            if len(parts) != 3:
                return False
            pad = "=" * (-len(parts[1]) % 4)
            import base64
            payload = json.loads(base64.urlsafe_b64decode(parts[1] + pad).decode("utf-8", "replace"))
            exp = payload.get("exp")
            return bool(isinstance(exp, (int, float)) and time.time() >= exp - 30)
        except Exception:
            return False

    def _headers(self, force_temp: bool = False) -> dict:
        user_token = "" if force_temp else (self.cfg.get("user_token") or "").strip()
        if user_token.lower().startswith("bearer "):
            user_token = user_token[7:].strip()
        if user_token and self._jwt_expired(user_token):
            user_token = ""
        return {"Authorization": "Bearer " + (user_token or self._temp_token(refresh=force_temp))}

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip()
        order = {"new": "latest", "hot": "trending"}.get(sort, "score")
        hdrs = self._headers()
        if q:
            self.limiter.throttle(self.name, self.interval)
            # /v2/gifs/search 支持临时 token 直接全文+标签检索（无需用户 token）
            for attempt in range(2):
                try:
                    d = self.http.get_json(
                        self.API + "/v2/gifs/search",
                        params={"query": q, "count": 48, "page": page, "order": order},
                        headers=hdrs,
                    )
                    if d.get("noResults") or str(d.get("total")) == "0":
                        return []
                    found = [it for it in (self._item(g) for g in (d.get("gifs") or [])) if it]
                    if found:
                        return found
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code in (401, 403) and attempt == 0:
                        hdrs = self._headers(force_temp=True)
                        continue
                    raise
            # 有明确查询时，空结果不能用最后一个词或热门频道补齐。
            return []
        self.limiter.throttle(self.name, self.interval)
        params = {"count": 6, "page": 1}
        d = {}
        for attempt in range(2):
            try:
                d = self.http.get_json(self.API + "/v2/niches", params=params, headers=hdrs)
                break
            except urllib.error.HTTPError as exc:
                if exc.code in (400, 401, 403) and attempt == 0:
                    hdrs = self._headers(force_temp=True)
                    continue
                return []
        niches = [n for n in (d.get("niches") or []) if n.get("id")][:2]
        if not niches:
            return []
        out, seen = [], set()
        def _fetch_niche(n):
            try:
                g = self.http.get_json(
                    self.API + "/v2/niches/%s/gifs" % urllib.parse.quote(n["id"], safe=""),
                    params={"count": 40, "page": page, "order": order},
                    headers=hdrs,
                )
                return [self._item(raw) for raw in (g.get("gifs") or [])]
            except Exception:
                return []
        if len(niches) == 1:
            batches = [_fetch_niche(niches[0])]
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=len(niches)) as ex:
                batches = list(ex.map(_fetch_niche, niches))
        for batch in batches:
            for it in batch:
                if it and it.uid not in seen:
                    seen.add(it.uid)
                    out.append(it)
        return out

    def _item(self, g: dict) -> Item | None:
        if not isinstance(g, dict) or not g.get("id"):
            return None
        gid = str(g["id"])
        urls = g.get("urls") or {}
        media = [u for u in (urls.get("hd"), urls.get("sd")) if u]
        tags = [str(t) for t in (g.get("tags") or [])]
        return Item(
            uid="redgifs:" + gid, source=self.name, id=gid, category=self.category,
            title=_clean(g.get("description") or "")[:240] or " ".join(tags[:4]) or gid,
            url="https://www.redgifs.com/watch/" + gid,
            media=media, thumb=urls.get("poster") or urls.get("thumbnail") or "",
            duration=float(g["duration"]) if g.get("duration") else None,
            width=g.get("width"), height=g.get("height"), tags=tags,
            views=_to_int(g.get("views")), likes=_to_int(g.get("likes")),
            author=g.get("userName") or g.get("username"),
            created=_parse_time(g.get("createDate")),
            kind="image" if g.get("type") == 2 else "video",
        )


# =========================================================================== #
# 4. 3D / 动漫 / 图站 (anime3d)
# =========================================================================== #
class IwaraAdapter(Adapter):
    """Iwara 官方 JSON API — 3D MMD / Blender 成人动漫视频核心站。"""
    name = "iwara"
    label = "Iwara · 3D"
    category = "anime3d"
    hosts = ("iwara.tv", "files.iwara.tv")
    quality = 1.0
    interval = 0.7

    def referer(self) -> str:
        return "https://www.iwara.tv/"

    def _search_once(self, q: str, page: int, sort: str) -> list[Item]:
        q = (q or "").strip()
        self.limiter.throttle(self.name, self.interval)
        if q:
            data = self.http.get_json(
                "https://api.iwara.tv/search",
                params={"type": "videos", "query": q, "page": max(0, page - 1)},
            )
            if data.get("noResults") or str(data.get("count")) == "0":
                return []
        else:
            s_map = {"hot": "views", "new": "date"}.get(sort, "trending")
            data = self.http.get_json(
                "https://api.iwara.tv/videos",
                params={"rating": "ecchi", "sort": s_map, "page": max(0, page - 1), "limit": 32},
            )
        out = []
        for v in (data.get("results") or []):
            if not isinstance(v, dict) or not v.get("id"):
                continue
            vid = str(v["id"])
            slug = str(v.get("slug") or "")
            fobj = v.get("file") if isinstance(v.get("file"), dict) else {}
            fid = fobj.get("id") or ""
            ct = v.get("customThumbnail") if isinstance(v.get("customThumbnail"), dict) else {}
            thumb = ""
            if ct.get("id") and ct.get("name"):
                thumb = f"https://i.iwara.tv/image/thumbnail/{ct['id']}/{ct['name']}"
            elif fid:
                tn = int(v.get("thumbnail") or 0)
                thumb = f"https://i.iwara.tv/image/thumbnail/{fid}/thumbnail-{tn:02d}.jpg"
            media = [f"https://i.iwara.tv/image/original/{fid}/preview.webp"] if fid and fobj.get("animatedPreview") else []
            user = v.get("user") if isinstance(v.get("user"), dict) else {}
            tags = [str(t.get("id")) for t in (v.get("tags") or []) if isinstance(t, dict) and t.get("id")]
            out.append(Item(
                uid="iwara:" + vid, source=self.name, id=vid, category=self.category,
                title=_clean(v.get("title") or vid),
                url=f"https://www.iwara.tv/video/{vid}/{slug}" if slug else f"https://www.iwara.tv/video/{vid}",
                media=media, thumb=thumb,
                duration=float(fobj["duration"]) if fobj.get("duration") else None,
                width=fobj.get("width"), height=fobj.get("height"),
                views=_to_int(v.get("numViews")), likes=_to_int(v.get("numLikes")),
                author=user.get("name") or user.get("username"),
                created=_parse_time(v.get("createdAt")),
                tags=tags, quality="3D",
            ))
        return out

    def search(self, q, page, sort, extra=None):
        if not (q or "").strip():
            return self._search_once("", page, sort)
        return self._multi_search(
            q, page, extra, lambda qq, p: self._search_once(qq, p, sort), min_results=8, max_queries=2
        )


class Rule34VideoAdapter(Adapter):
    name = "rule34video"
    label = "Rule34Video"
    category = "anime3d"
    hosts = ("rule34video.com",)
    quality = 0.96
    interval = 0.8

    def referer(self) -> str:
        return "https://rule34video.com/"

    def _parse_html(self, txt: str) -> list[Item]:
        if _no_results(txt):
            return []
        starts = [(m.start(), m.group(1)) for m in re.finditer(r'data-video-card-id="(\d+)"', txt)]
        out, seen = [], set()
        for i, (pos, vid) in enumerate(starts):
            end = starts[i + 1][0] if i + 1 < len(starts) else min(len(txt), pos + 4000)
            b = txt[pos:end]
            if vid in seen:
                continue
            href = _first(r'<a[^>]*href="(https?://rule34video\.com/video/[^"]+)"', b)
            if not href:
                continue
            seen.add(vid)
            title = _first(r'title="([^"]+)"', b) or _first(r'alt="([^"]+)"', b)
            thumb = _first(r'<img[^>]*?\bdata-original="(https?://[^"]+)"', b) or _first(r'<img[^>]*?\bsrc="(https?://[^"]+)"', b)
            prev = _first(r'data-preview="(https?://[^"]+)"', b)
            dur = _parse_duration(_first(r'<div class="time">([^<]+)<', b))
            views = _to_int(_first(r'class="views"[^>]*>([^<]+)<', b))
            out.append(Item(
                uid="rule34video:" + vid, source=self.name, id=vid, category=self.category,
                title=_clean(title), url=href,
                media=[_unescape(prev)] if prev else [], thumb=_unescape(thumb),
                duration=dur, views=views, quality="HD" if "custom-hd" in b else "",
            ))
        return out

    def _search_normal(self, q: str, page: int) -> list[Item]:
        slug = urllib.parse.quote(q.replace(" ", "-"), safe="-")
        url = f"https://rule34video.com/search/{slug}/"
        params = {"mode": "async", "function": "get_block", "block_id": "custom_list_videos_videos_list_search", "from_videos": page} if page > 1 else None
        return self._parse_html(self.http.get_text(url, params=params))

    def _search_tag(self, q: str, page: int) -> list[Item]:
        slug = _tag_slug(q, "_")
        if not slug:
            return []
        url = f"https://rule34video.com/tags/{slug}/"
        params = {"mode": "async", "function": "get_block", "block_id": "custom_list_videos_common_videos_list", "from_videos": page} if page > 1 else None
        try:
            return self._parse_html(self.http.get_text(url, params=params, timeout=9))
        except urllib.error.HTTPError:
            return []

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip() or "3d"
        self.limiter.throttle(self.name, self.interval)
        mode = (extra or {}).get("match_mode") or "smart"
        if not _tag_slug(q, "_") or mode == "title":
            return self._search_normal(q, page)
        return _merge_search_and_tag(
            lambda: self._search_normal(q, page),
            lambda: self._search_tag(q, page),
            mode,
            q,
        )


class E621Adapter(Adapter):
    name = "e621"
    label = "e621 · 图站"
    category = "anime3d"
    hosts = ("e621.net",)
    quality = 0.78
    interval = 1.0

    def _fetch_e621(self, tag_str: str, page: int) -> list:
        rating = (self.cfg.get("rating") or "").strip()
        parts = [tag_str] if tag_str else []
        if rating:
            parts.append("rating:" + rating)
        if not parts:
            parts.append("rating:explicit")
        self.limiter.throttle(self.name, self.interval)
        data = self.http.get_json(
            "https://e621.net/posts.json",
            params={"tags": " ".join(parts), "limit": 50, "page": page},
            headers={"User-Agent": "PrismAggregator/2.0 (personal local search)"},
            impersonate=False,
        )
        posts = data.get("posts") if isinstance(data, dict) else data
        return posts if isinstance(posts, list) else []

    def search(self, q, page, sort, extra=None):
        raw_q = (q or "").strip()
        # e621 使用下划线标签（如 black_stockings）；多词英文优先拼成下划线标签，落空再退回核心词
        cands: list[str] = []
        if raw_q:
            words = [w for w in re.split(r"\s+", raw_q) if w]
            if len(words) >= 2 and all(":" not in w for w in words):
                cands.append("_".join(words).lower())
                cands.append(words[-1].lower())
            else:
                cands.append(raw_q)
        else:
            cands.append("")
        posts: list = []
        for cand in cands:
            posts = self._fetch_e621(cand, page)
            if posts:
                break
        out = []
        for p in posts if isinstance(posts, list) else []:
            if not isinstance(p, dict):
                continue
            pid = p.get("id")
            files = p.get("files") if isinstance(p.get("files"), dict) else {}
            original = files.get("original") if isinstance(files.get("original"), dict) else {}
            sample = files.get("sample") if isinstance(files.get("sample"), dict) else {}
            preview = files.get("preview") if isinstance(files.get("preview"), dict) else {}
            meta = files.get("meta") if isinstance(files.get("meta"), dict) else {}
            url_orig = original.get("url") or (p.get("file") or {}).get("url") or ""
            if not pid or not url_orig:
                continue
            ext = (meta.get("ext") or (url_orig.rsplit(".", 1)[-1] if "." in url_orig else "")).lower()
            is_video = ext in ("mp4", "webm", "mov", "m4v")
            thumb = (
                preview.get("url")
                or preview.get("jpg")
                or preview.get("webp")
                or (p.get("preview") or {}).get("url")
                or sample.get("url")
                or ""
            )
            tags_raw = p.get("tags")
            tags = []
            if isinstance(tags_raw, list):
                tags = [str(t) for t in tags_raw]
            elif isinstance(tags_raw, dict):
                for v in tags_raw.values():
                    if isinstance(v, list):
                        tags.extend(str(t) for t in v)
            score_raw = p.get("score")
            score = float(score_raw.get("total") or 0) if isinstance(score_raw, dict) else float(score_raw or 0)
            dur = p.get("duration") if p.get("duration") is not None else meta.get("duration")
            out.append(Item(
                uid="e621:" + str(pid), source=self.name, id=str(pid), category=self.category,
                title=_clean(p.get("description") or "") or " ".join(tags[:4]) or ("post " + str(pid)),
                url="https://e621.net/posts/%s" % pid,
                media=[url_orig] if is_video else [sample.get("url") or sample.get("jpg") or url_orig],
                thumb=thumb, duration=float(dur) if dur else None,
                width=_to_int(original.get("width")), height=_to_int(original.get("height")),
                tags=tags, score=score, author=p.get("uploader_name"),
                created=_parse_time(p.get("created_at")),
                kind="video" if is_video else "image",
            ))
        return out


# =========================================================================== #
# 5. 纸飞机极搜 (telegram)
# =========================================================================== #
class TelegramJiSouAdapter(Adapter):
    """真正的纸飞机极搜 / 快搜 Bot 适配器（支持 @kuai / @jisou / @sosou 等）。"""
    name = "tg_jisou"
    label = "✈ 纸飞机极搜"
    category = "telegram"
    hosts = ("t.me", "telegram.org", "cdn-telegram.org", "telesco.pe")
    quality = 1.15
    interval = 0.5

    def __init__(self, cfg, http, limiter, tg_manager=None):
        super().__init__(cfg, http, limiter)
        self.tg_manager = tg_manager

    def search(self, q, page, sort, extra=None):
        if not self.tg_manager:
            return []
        tg_filter = (extra or {}).get("tg_filter") or ""
        rows, errs = self.tg_manager.search(q or "", page, tg_filter=tg_filter, sort=sort,
                                           pages=(extra or {}).get("tg_pages", 1))
        out = []
        for r in rows:
            out.append(Item(
                uid="tg_jisou:" + str(r["id"]),
                source=self.name,
                id=str(r["id"]),
                category=self.category,
                title=_clean(r.get("title") or ""),
                url=r.get("url") or "",
                tg_url=r.get("tg_url") or "",
                duration=r.get("duration"),
                tags=r.get("tags") or [],
                author=r.get("author"),
                created=r.get("created"),
                kind=r.get("kind") or "telegram",
                snippet=r.get("snippet") or "",
                quality="极搜",
            ))
        if not out and errs:
            raise RuntimeError("; ".join(errs))
        return out


class TelegramWebAdapter(Adapter):
    """免登录 TG 公开全网检索：联合 Yahoo `site:t.me` + TgramSearch + 用户自选公开频道 `t.me/s/`。"""
    name = "tg_web"
    label = "✈ TG公开索引"
    category = "telegram"
    hosts = ("t.me", "tgramsearch.com", "cdn4.tgramsearch.com", "telesco.pe", "cdn-telegram.org")
    quality = 0.95
    interval = 0.7

    def referer(self) -> str:
        return "https://tgramsearch.com/"

    def _yahoo_tme(self, q: str, page: int) -> list[Item]:
        out: list[Item] = []
        b_off = (page - 1) * 10 + 1
        txt = self.http.get_text(
            "https://fr.search.yahoo.com/search",
            params={"p": f"{q} site:t.me", "vm": "p", "b": b_off},
            timeout=5,
        )
        seen = set()
        for m in re.finditer(r'<div class="dd algo[^"]*"[^>]*>(.*?)</li>', txt, re.S):
            blk = m.group(1)
            a = re.search(r'<a[^>]*href="([^"]+)"[^>]*>.*?<h3[^>]*>(.*?)</h3>', blk, re.S) or re.search(
                r'<h3[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S
            )
            if not a:
                continue
            raw_u = _unescape(a.group(1))
            ru = re.search(r"/RU=([^/]+)/", raw_u)
            url = urllib.parse.unquote(ru.group(1)) if ru else raw_u
            if "t.me/" not in url.lower() or url in seen:
                continue
            seen.add(url)
            title = _clean(_strip_tags(a.group(2)))
            # 去掉 Yahoo 前缀的域名面包屑
            title = re.sub(r"^t\.me\s*[·›/].*?(?=\s{2,}|[A-Z\u4e00-\u9fff])", "", title).strip() or title
            snip = _clean(_strip_tags(_first(r'<div class="compText[^"]*"[^>]*>(.*?)</div>', blk)))
            m_ch = re.search(r"t\.me/(?:s/)?([A-Za-z0-9_]{3,})(?:/(\d+))?", url)
            deep = ""
            author = "Telegram"
            if m_ch:
                ch, post_id = m_ch.group(1), m_ch.group(2)
                author = "@" + ch
                deep = f"tg://resolve?domain={ch}&post={post_id}" if post_id else f"tg://resolve?domain={ch}"
            out.append(Item(
                uid=f"tg_web:y:{stable_id(url)}",
                source=self.name, id=stable_id(url), category=self.category,
                title=title, url=url, tg_url=deep, author=author,
                snippet=snip[:180], tags=["t.me", "公开频道"],
                kind="channel", quality="TG",
            ))
        return out

    def _tgramsearch(self, q: str, page: int) -> list[Item]:
        out: list[Item] = []
        txt = self.http.get_text("https://tgramsearch.com/search", params={"query": q, "page": page})
        body = txt[txt.find("<body") :] if "<body" in txt else txt
        starts = [m.start() for m in re.finditer(r'<div class="tg-channel">', body)]
        seen = set()
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else min(len(body), pos + 2400)
            b = body[pos:end]
            href = _first(r'class="tg-channel__link"[^>]*>.*?<a[^>]*href="([^"]+)"', b)
            name = _first(r'class="tg-channel__link"[^>]*title="([^"]+)"', b) or _first(r'class="tg-channel__link"[^>]*>.*?<a[^>]*>([^<]+)<', b)
            if not href or not name:
                continue
            full_url = _fix_url(href, "https://tgramsearch.com")
            if full_url in seen:
                continue
            seen.add(full_url)
            avatar = _first(r'<img[^>]*src="(https?://[^"]+)"', b)
            subs = _to_int(_first(r'tg-user-count[^>]*>([^<]+)<', b))
            desc = _clean(_strip_tags(_first(r'tg-channel__description[^>]*>(.*?)</div>', b)))
            is_priv = "tg-option--private" in b
            out.append(Item(
                uid=f"tg_web:tg:{stable_id(full_url)}",
                source=self.name, id=stable_id(full_url), category=self.category,
                title=_clean(name), url=full_url, thumb=_unescape(avatar),
                views=subs, snippet=desc[:180],
                tags=["TG频道", "私密" if is_priv else "公开"],
                kind="channel", quality="TG",
            ))
        return out

    def _public_channels(self, q: str) -> list[Item]:
        channels = [str(c).strip().lstrip("@") for c in (self.cfg.get("channels") or []) if str(c).strip()]
        if not channels or not q:
            return []
        out: list[Item] = []
        for ch in channels[:4]:
            try:
                txt = self.http.get_text(f"https://t.me/s/{ch}", params={"q": q}, timeout=10)
            except Exception:
                continue
            starts = [m.start() for m in re.finditer(r'data-post="([^"]+)"', txt)]
            for i, pos in enumerate(starts[:12]):
                end = starts[i + 1] if i + 1 < len(starts) else min(len(txt), pos + 3500)
                b = txt[pos:end]
                post_ref = _first(r'data-post="([^"]+)"', b)
                if not post_ref:
                    continue
                msg_txt = _clean(_strip_tags(_first(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', b)))
                thumb = _first(r"background-image:url\('(https?://[^']+)'\)", b)
                dur = _parse_duration(_first(r'message_video_duration">([^<]+)<', b))
                views = _to_int(_first(r'tgme_widget_message_views">([^<]+)<', b))
                parts = post_ref.split("/")
                deep = f"tg://resolve?domain={parts[0]}&post={parts[1]}" if len(parts) == 2 else f"tg://resolve?domain={ch}"
                out.append(Item(
                    uid=f"tg_web:ch:{post_ref}", source=self.name, id=post_ref, category=self.category,
                    title=(msg_txt[:110] or f"@{post_ref}"),
                    url=f"https://t.me/{post_ref}", tg_url=deep,
                    thumb=_unescape(thumb), duration=dur, views=views,
                    author="@" + ch, tags=["@" + ch, "频道直搜"],
                    kind="video" if dur is not None or "video" in b else "telegram",
                    quality="TG频道",
                ))
        return out

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip()
        if not q:
            return []
        self.limiter.throttle(self.name, self.interval)
        tasks = [lambda: self._tgramsearch(q, page), lambda: self._yahoo_tme(q, page)]
        if page == 1 and (self.cfg.get("channels") or []):
            tasks.insert(0, lambda: self._public_channels(q))
        items: list[Item] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(tasks)) as ex:
            futs = [ex.submit(fn) for fn in tasks]
            for fut in futs:
                try:
                    items.extend(fut.result(timeout=9) or [])
                except Exception:
                    continue
        return items


# =========================================================================== #
# 6. 全网搜索引擎兜底 (web)
# =========================================================================== #
class WebSearchAdapter(Adapter):
    """全网无过滤网页搜索（Yahoo Global vm=p）— 覆盖 X/Twitter、B站、贴吧、冷门站点、网盘等几乎全网。"""
    name = "web_search"
    label = "🌐 全网网页"
    category = "web"
    hosts = ("yahoo.com", "yimg.com")
    quality = 0.85
    interval = 0.8

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip()
        if not q:
            return []
        self.limiter.throttle(self.name, self.interval)
        b_off = (page - 1) * 10 + 1
        txt = self.http.get_text(
            "https://fr.search.yahoo.com/search",
            params={"p": q, "vm": "p", "b": b_off},
            timeout=5,
        )
        out, seen = [], set()
        for m in re.finditer(r'<div class="dd algo[^"]*"[^>]*>(.*?)</li>', txt, re.S):
            blk = m.group(1)
            a = re.search(r'<a[^>]*href="([^"]+)"[^>]*>.*?<h3[^>]*>(.*?)</h3>', blk, re.S) or re.search(
                r'<h3[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S
            )
            if not a:
                continue
            raw_u = _unescape(a.group(1))
            ru = re.search(r"/RU=([^/]+)/", raw_u)
            url = urllib.parse.unquote(ru.group(1)) if ru else raw_u
            if not url.startswith(("http://", "https://")) or url in seen:
                continue
            seen.add(url)
            host = (urllib.parse.urlparse(url).hostname or "").replace("www.", "")
            title = _clean(_strip_tags(a.group(2)))
            snip = _clean(_strip_tags(_first(r'<div class="compText[^"]*"[^>]*>(.*?)</div>', blk)))
            out.append(Item(
                uid=f"web:{stable_id(url)}", source=self.name,
                id=stable_id(url), category=self.category,
                title=title, url=url, author=host, snippet=snip[:200],
                tags=[host, "全网"], kind="web", quality="WEB",
            ))
        return out


class WebVideoAdapter(Adapter):
    """全网视频搜索（Bing Videos）— 覆盖 YouTube / Vimeo / Dailymotion / Bilibili 等全网视频。"""
    name = "web_video"
    label = "🌐 全网视频"
    category = "web"
    hosts = ("bing.com", "bing.net", "mm.bing.net")
    quality = 0.82
    interval = 0.8

    def referer(self) -> str:
        return "https://www.bing.com/"

    def search(self, q, page, sort, extra=None):
        q = (q or "").strip()
        if not q:
            return []
        self.limiter.throttle(self.name, self.interval)
        txt = self.http.get_text(
            "https://www.bing.com/videos/search",
            params={"q": q, "adlt": "off", "first": (page - 1) * 20 + 1},
            headers={"Cookie": "SRCHHPGUSR=ADLT=OFF"},
        )
        out, seen = [], set()
        for m in re.finditer(r'mmeta="([^"]+)"[^>]*>.*?aria-label="([^"]+)"', txt, re.S):
            try:
                meta = json.loads(_unescape(m.group(1)))
            except Exception:
                continue
            url = meta.get("murl") or meta.get("pgurl") or ""
            mid = meta.get("mid") or stable_id(url)
            if not url or mid in seen:
                continue
            seen.add(mid)
            aria = _clean(m.group(2))
            parts = [p.strip() for p in aria.split("·")]
            title = parts[0] if parts else url
            site = ""
            m_from = re.search(r"\s+from\s+(.+)$", title)
            if m_from:
                site = m_from.group(1).strip()
                title = title[: m_from.start()].strip()
            dur = None
            views = None
            author = site
            for p in parts[1:]:
                pl = p.lower()
                if "duration:" in pl:
                    dur = _parse_duration(p.split(":", 1)[-1])
                elif "views" in pl:
                    views = _to_int(p.split()[0])
                elif "uploaded by" in pl:
                    author = p.split("by", 1)[-1].strip() or site
            thumb = meta.get("turl") or ""
            out.append(Item(
                uid="web_video:" + mid, source=self.name, id=mid, category=self.category,
                title=title, url=url, thumb=_unescape(thumb),
                duration=dur, views=views, author=author or None,
                tags=[site] if site else ["全网视频"], kind="video",
            ))
        return out


# 所有已注册的适配器（按界面展示顺序排列）
ALL_ADAPTER_CLASSES = (
    # 纸飞机极搜
    TelegramJiSouAdapter,
    TelegramWebAdapter,
    # 福利姬 / Cos / 创作者 / 全网聚合
    MrdsAdapter,
    NoodleMagAdapter,
    EroMeAdapter,
    CoomerAdapter,
    KemonoAdapter,
    RedGifsAdapter,
    # 日韩 / JAV
    MissAVAdapter,
    JableAdapter,
    Av123Adapter,
    NetflavAdapter,
    JavBangersAdapter,
    JavHDAdapter,
    JavGGAdapter,
    # 主流视频站
    PornHubAdapter,
    XvideosAdapter,
    XnxxAdapter,
    XHamsterAdapter,
    YouPornAdapter,
    Tube8Adapter,
    TnaFlixAdapter,
    PornTrexAdapter,
    EpornerAdapter,
    Porn300Adapter,
    RedTubeAdapter,
    # 3D / 动漫
    IwaraAdapter,
    Rule34VideoAdapter,
    E621Adapter,
    # 全网引擎
    WebSearchAdapter,
    WebVideoAdapter,
)

SOURCE_DEFAULTS = {
    "tg_jisou": {"enabled": True, "api_id": "", "api_hash": "", "bots": ["kuai", "jisou"], "proxy": "", "bot_timeout": 12},
    "tg_web": {"enabled": True, "channels": []},
    "mrds": {"enabled": True},
    "noodlemag": {"enabled": True},
    "erome": {"enabled": True},
    "coomer": {"enabled": True},
    "kemono": {"enabled": True},
    "redgifs": {"enabled": True, "user_token": ""},
    "missav": {"enabled": True},
    "jable": {"enabled": True},
    "123av": {"enabled": True},
    "netflav": {"enabled": True},
    "javbangers": {"enabled": True},
    "javhd": {"enabled": True},
    "javgg": {"enabled": True},
    "pornhub": {"enabled": True},
    "xvideos": {"enabled": True},
    "xnxx": {"enabled": True},
    "xhamster": {"enabled": True},
    "youporn": {"enabled": True},
    "tube8": {"enabled": True},
    "tnaflix": {"enabled": True},
    "porntrex": {"enabled": True},
    "eporner": {"enabled": True},
    "porn300": {"enabled": False},
    "redtube": {"enabled": True},
    "iwara": {"enabled": True},
    "rule34video": {"enabled": True},
    "e621": {"enabled": False, "rating": "explicit"},
    "web_search": {"enabled": True},
    "web_video": {"enabled": False},
}
