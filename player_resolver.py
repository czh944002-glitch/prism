# -*- coding: utf-8 -*-
"""Prism 内置播放器后端：视频直链解析 + 短时播放会话 + 防 SSRF 上游抓取。

自检:  python player_resolver.py   （不联网）
"""
from __future__ import annotations

import concurrent.futures
import html as html_mod
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from adapters import HAS_CURL_CFFI, HttpClient
from translator import JAV_CODE_RE

if HAS_CURL_CFFI:
    from curl_cffi import CurlOpt
    from curl_cffi import requests as cffi_requests

try:
    import yt_dlp
    HAS_YT_DLP = True
except Exception:
    yt_dlp = None
    HAS_YT_DLP = False

CACHE_TTL = 600
CACHE_MAX = 64
SESSION_TTL = 1800
SESSION_MAX = 200
RESOLVE_TIMEOUT = 45
MAX_TEXT = 10 * 1024 * 1024

JAV_HOSTS = (
    "missav.live", "missav.ws", "missav.ai", "missav.com",
    "jable.tv", "123av.com", "123av.ws",
    "javgg.net", "netflav.com", "javhdporn.net",
)
# yt-dlp 没有专用解析器（或已失效），直接解析页面更快
SCRAPE_FIRST_HOSTS = ("mrds66.com", "51baoliao01.com", "erome.com", "porntrex.com", "rule34video.com", "porn300.com", "javbangers.com")
# 这些来源的 media 就是正片；其他来源的 media 只是几秒的悬停预览
FULL_MEDIA_SOURCES = ("coomer", "kemono", "e621")
TG_HOSTS = ("t.me", "telegram.me", "telegram.org", "telegram.dog")

_DIRECT = re.compile(r"\.(mp4|webm|m4v|m3u8)/?$", re.I)
_PREVIEW = re.compile(r"preview|trailer|sample|thumb|freepv|litevideo|/pv/|\.(?:jpg|jpeg|png|webp)(?:$|\?)", re.I)
_M3U8 = re.compile(r"https?://[^\s\"'<>\\]+?\.m3u8(?:\?[^\s\"'<>\\]*)?", re.I)
_PACKED = re.compile(r"\}\('((?:[^'\\]|\\.)*)',\s*(\d+),\s*(\d+),\s*'((?:[^'\\]|\\.)*)'\.split\('\|'\)", re.S)
_HOST = re.compile(r"[a-z0-9_](?:[a-z0-9_.-]*[a-z0-9_])?\.?", re.I | re.ASCII)
_FAKE_IP = ipaddress.ip_network("198.18.0.0/15")
_FAKE_IP6 = ipaddress.ip_network("2001:2::/48")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class ResolveError(Exception):
    """带有可直接展示给用户的中文原因。"""


# --------------------------------------------------------------------------- #
# SSRF 防护与上游抓取
# --------------------------------------------------------------------------- #
def host_of(url: str) -> str:
    """校验 URL 形态并返回小写主机名；非法时抛 PermissionError。"""
    try:
        p = urllib.parse.urlsplit(url)
        host, _ = p.hostname, p.port
    except ValueError:
        raise PermissionError("无效的上游地址") from None
    if (p.scheme not in ("http", "https") or not host or p.username is not None
            or "\\" in url or any(ord(c) <= 32 or ord(c) == 127 for c in url)
            or not (_HOST.fullmatch(host) or ":" in host)):
        raise PermissionError("不允许的上游地址")
    return host.lower()


def host_in(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def _ip_ok(ip, literal: bool) -> bool:
    if ip.version == 6:
        if ip in _FAKE_IP6:
            return not literal
        inner = ip.ipv4_mapped or ip.sixtofour
        if ip in _NAT64:
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inner:
            return _ip_ok(inner, True)
    elif ip in _FAKE_IP:
        # Clash/mihomo TUN 的 fake-ip：仅接受域名解析得到的，不接受 URL 里直接写的。
        return not literal
    return ip.is_global and not ip.is_multicast


def public_ips(url: str, strict: bool = False) -> list[str]:
    """返回该 URL 主机可安全连接的地址；strict 时只要混有内网地址就整体拒绝。"""
    host = host_of(url)
    p = urllib.parse.urlsplit(url)
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        ips = [literal]
    else:
        try:
            infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):
            raise ConnectionError(f"域名解析失败: {host}") from None
        ips = list(dict.fromkeys(ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos))
    good = [str(ip) for ip in ips if _ip_ok(ip, literal is not None)]
    if not good or (strict and len(good) != len(ips)):
        raise PermissionError("拒绝访问内网或保留地址")
    return good


@contextmanager
def open_upstream(http: HttpClient, url: str, headers: dict, timeout: float = 30,
                  jar=None, identity: bool = False) -> Iterator[tuple]:
    """逐跳校验并抓取，产出 (status, headers, chunks, final_url)。

    直连时把已校验的 IP 固定给 curl，避免校验与连接之间的 DNS 重绑定；
    经代理时由代理解析域名，只能以本机解析结果作严格校验。
    """
    for _ in range(6):
        ips = public_ips(url, strict=bool(http.proxy))
        hop = dict(headers)
        cookie = jar.get_cookie_header(url) if jar is not None else None
        if cookie:
            hop["Cookie"] = cookie
        session = None
        if HAS_CURL_CFFI:
            options = dict(http.session.curl_options)
            p = urllib.parse.urlsplit(url)
            if not http.proxy and ":" not in p.hostname:
                addrs = ",".join(f"[{ip}]" if ":" in ip else ip for ip in ips)
                options[CurlOpt.RESOLVE] = [f"{p.hostname}:{p.port or (443 if p.scheme == 'https' else 80)}:{addrs}"]
            session = cffi_requests.Session(
                proxies={"http": http.proxy, "https": http.proxy} if http.proxy else None,
                impersonate="chrome", curl_options=options, discard_cookies=True,
            )
            try:
                response = session.get(url, headers=hop, timeout=timeout, stream=True, allow_redirects=False,
                                       **({"accept_encoding": "identity"} if identity else {}))
            except BaseException:
                session.close()
                raise
            status, chunks = response.status_code, response.iter_content()
        else:
            # ponytail: urllib 降级路径无法固定 IP，仍做逐跳校验；装上 curl_cffi 即可消除重绑定窗口
            req = urllib.request.Request(url, headers={**http.headers(hop), "Accept-Encoding": "identity"})
            try:
                response = http.asset_opener.open(req, timeout=timeout)
            except urllib.error.HTTPError as exc:
                response = exc
            status, chunks = response.code, iter(lambda r=response: r.read(65536), b"")
        try:
            location = response.headers.get("Location")
            if status in (301, 302, 303, 307, 308) and location:
                url = urllib.parse.urljoin(url, location)
                continue
            yield status, response.headers, chunks, url
            return
        finally:
            response.close()
            if session is not None:
                session.close()
    raise ValueError("重定向次数过多")


def fetch_text(http: HttpClient, url: str, headers: dict, jar=None, timeout: float = 18) -> tuple[str, str]:
    """返回 (文本, 最终 URL)。"""
    with open_upstream(http, url, headers, timeout, jar) as (status, _, chunks, final):
        if status >= 400:
            raise urllib.error.HTTPError(final, status, f"HTTP {status}", None, None)
        body = bytearray()
        for chunk in chunks:
            body += chunk
            if len(body) > MAX_TEXT:
                raise ValueError("上游响应过大")
    return body.decode("utf-8", "replace"), final


# --------------------------------------------------------------------------- #
# HLS 清单
# --------------------------------------------------------------------------- #
_URI_ATTR = re.compile(r'URI="([^"]*)"')
_PLAYLIST_TAGS = ("#EXT-X-MEDIA:", "#EXT-X-I-FRAME-STREAM-INF:", "#EXT-X-RENDITION-REPORT:")


def is_m3u8(url: str) -> bool:
    return urllib.parse.urlsplit(url).path.lower().rstrip("/").endswith(".m3u8")


def rewrite_m3u8(text: str, base: str, link: Callable[[str, str], str]) -> str:
    """把清单里全部 URI 交给 link(kind, 绝对地址) 改写，kind 为 hls 或 seg。"""
    def convert(kind: str, uri: str) -> str:
        if uri.lower().startswith("data:"):
            return uri
        return link(kind, urllib.parse.urljoin(base, uri))

    out, variant = [], False
    for line in text.lstrip("\ufeff").splitlines():
        line = line.strip()
        if line.startswith("#"):
            variant = variant or line.startswith("#EXT-X-STREAM-INF:")
            kind = "hls" if line.startswith(_PLAYLIST_TAGS) else "seg"
            line = _URI_ATTR.sub(lambda m: f'URI="{convert(kind, m[1])}"', line)
        elif line:
            line = convert("hls" if variant or is_m3u8(line) else "seg", line)
            variant = False
        out.append(line)
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------- #
# 解析结果与页面解析
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Stream:
    label: str
    height: int
    type: str  # hls | mp4
    url: str


@dataclass(frozen=True)
class Resolved:
    streams: tuple[Stream, ...]
    title: str = ""
    poster: str = ""
    headers: dict = field(default_factory=dict)
    jar: object = None
    via: str = ""


def _stream(url: str, height: int | None = None, label: str = "") -> Stream:
    kind = "hls" if is_m3u8(url) else "mp4"
    height = int(height or 0)
    return Stream(label or (f"{height}P" if height else "自动 (HLS)" if kind == "hls" else "原画"), height, kind, url)


def order_streams(streams: list[Stream]) -> tuple[Stream, ...]:
    """自动档在前，其余按清晰度降序去重（同档保留先出现的）；有明确档位时丢弃未知档。"""
    auto = [s for s in streams if s.type == "hls" and not s.height][:1]
    known: dict[int, Stream] = {}
    for s in streams:
        if s.height:
            known.setdefault(s.height, s)
    if known:
        return tuple(auto + sorted(known.values(), key=lambda s: -s.height))
    return tuple(auto + [s for s in streams if s.type == "mp4"][:1])


def unpack_packer(text: str) -> str:
    """解开页面中所有 Dean Edwards P.A.C.K.E.R 脚本。"""
    digits = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    out = []
    for payload, radix, _, words in _PACKED.findall(text):
        base, table = int(radix), words.split("|")
        if not 2 <= base <= 62:
            continue

        def word(m, base=base, table=table):
            n = 0
            for c in m[0]:
                d = digits.find(c)
                if not 0 <= d < base:
                    return m[0]
                n = n * base + d
            return table[n] if n < len(table) and table[n] else m[0]

        out.append(re.sub(r"\b\w+\b", word, payload, flags=re.ASCII).replace("\\'", "'").replace("\\\\", "\\"))
    return "\n".join(out)


def _meta(page: str, prop: str) -> str:
    for tag in re.findall(r"<meta\b[^>]*>", page, re.I):
        if re.search(rf"""(?:property|name)=["']{re.escape(prop)}["']""", tag, re.I):
            m = re.search(r"""content=(["'])(.*?)\1""", tag, re.I | re.S)
            if m:
                return html_mod.unescape(m[2]).strip()
    return ""


def _height(text: str) -> int:
    m = re.search(r"(?<!\d)(\d{3,4})\s*p?(?![\da-z])", text, re.I)
    if m and 100 <= int(m[1]) <= 4320:
        return int(m[1])
    return 2160 if re.search(r"\b4k\b", text, re.I) else 0


def page_streams(page: str, base: str) -> list[Stream]:
    """KVS 播放器变量 -> <source>/<video> 标签；专辑页只取第一个视频。"""
    out = []
    values = dict(re.findall(r"\b(video_(?:alt_)?url\d*(?:_text)?|license_code)\s*:\s*'([^']*)'", page))
    for key, value in values.items():
        if not value or key == "license_code" or key.endswith("_text"):
            continue
        if value.startswith("function/0/"):
            if not HAS_YT_DLP:
                continue
            from yt_dlp.extractor.generic import GenericIE
            value = GenericIE._kvs_get_real_url(value, values.get("license_code", ""))
        url = urllib.parse.urljoin(base, value)
        out.append(_stream(url, _height(values.get(key + "_text", ""))))
    if out:
        return out
    # DPlayer data-config JSON（如每日大赛等 Typecho 站点内嵌 HLS/MP4）
    for tag in re.findall(r"<div\b[^>]*\bdata-config=[^>]*>", page, re.I | re.S):
        if not re.search(r"""class=["'][^"']*\bdplayer\b""", tag, re.I):
            continue
        m_cfg = re.search(r"""\bdata-config=(["'])(.*?)\1""", tag, re.I | re.S)
        if not m_cfg:
            continue
        try:
            cfg = json.loads(html_mod.unescape(m_cfg.group(2)))
            vid = cfg.get("video") if isinstance(cfg, dict) else None
            vurl = (vid.get("url") or "").strip() if isinstance(vid, dict) else ""
            if vurl and vurl.startswith(("http://", "https://", "/")):
                out.append(_stream(urllib.parse.urljoin(base, vurl), 0))
                break
        except Exception:
            continue
    if out:
        return out
    group = None
    for tag in re.findall(r"<(?:source|video)\b[^>]*>", page, re.I):
        attrs = {k.lower(): html_mod.unescape(v) for k, _, v in re.findall(r"""([\w-]+)=(["'])(.*?)\2""", tag, re.S)}
        url = urllib.parse.urljoin(base, attrs.get("src", ""))
        path = urllib.parse.urlsplit(url).path
        if not (_DIRECT.search(path) or attrs.get("type", "").startswith("video/")) or _PREVIEW.search(url):
            continue
        # 同一视频的各档文件名只差清晰度后缀；文件名不同说明已到专辑里的下一个视频。
        stem = re.sub(r"[_-]?\d{3,4}p?(?=\.\w+/?$)", "", path)
        if group is not None and stem != group:
            break
        group = stem
        out.append(_stream(url, _height(attrs.get("res", "") or attrs.get("size", "") or attrs.get("label", ""))))
    return out


# --------------------------------------------------------------------------- #
# yt-dlp
# --------------------------------------------------------------------------- #
class _QuietLogger:
    def debug(self, msg):
        pass

    info = warning = error = debug


if HAS_YT_DLP:
    class _SafeYDL(yt_dlp.YoutubeDL):
        def urlopen(self, req):
            public_ips(req if isinstance(req, str) else getattr(req, "url", None) or req.full_url,
                       strict=bool(self.params.get("proxy")))
            return super().urlopen(req)


def pick_formats(formats: list[dict]) -> list[Stream]:
    """只保留带音轨的 HLS / 渐进式流；同档优先 H.264 渐进式（原生拖拽最稳）。"""
    masters: dict[str, set] = {}
    for f in formats:
        if f.get("manifest_url") and str(f.get("protocol", "")).startswith("m3u8"):
            masters.setdefault(f["manifest_url"], set()).add(f.get("height"))
    multi = {u for u, heights in masters.items() if len(heights) > 1}
    ranked = []
    for f in formats:
        url, proto = f.get("url") or "", str(f.get("protocol") or "")
        if not url or f.get("has_drm") or f.get("vcodec") == "none":
            continue
        silent = f.get("acodec") == "none"
        h264 = not re.match(r"av0?1|hev|hvc|h265|vp0?9", str(f.get("vcodec") or ""), re.I)
        height = f.get("height") or _height(str(f.get("format_id") or "") + " " + str(f.get("format_note") or ""))
        if proto.startswith("m3u8"):
            master = f.get("manifest_url")
            if silent:
                # 音轨在独立的 EXT-X-MEDIA 里，只能通过主清单播放
                if not master or master in multi:
                    continue
                url = master
            ranked.append(((1, h264, 0, f.get("tbr") or 0), Stream(
                f"{height}P" if height else "自动 (HLS)", height or 0, "hls", url)))
        elif proto in ("http", "https") and not silent and f.get("ext") in ("mp4", "webm", "m4v"):
            ranked.append(((1, h264, 1, f.get("tbr") or 0), Stream(
                f"{height}P" if height else "原画", height or 0, "mp4", url)))
    ranked.sort(key=lambda r: r[0], reverse=True)
    # 多份主清单时取档位最多的
    auto = [Stream("自动 (HLS)", 0, "hls", u) for u in sorted(multi, key=lambda u: -len(masters[u]))[:1]]
    return auto + [s for _, s in ranked]


_ERRORS = (
    (r"premium|paid|purchase|subscri|members? only", "该视频需要付费或会员权限"),
    (r"private|log.?in|sign.?in|registered|account|cookies", "该视频为私密内容或需要登录"),
    (r"geo|not available (?:in|from) your|your (?:country|region|location)", "该视频在当前网络地区不可用，请更换代理节点"),
    (r"HTTP (?:Error )?(?:404|410)|removed|deleted|disabled|no longer|not found|unavailable", "该视频已被删除或不存在"),
    (r"HTTP (?:Error )?(?:403|429|503)|cloudflare|captcha|forbidden", "源站拒绝访问（防爬或限流），请稍后重试或更换代理"),
    (r"timed? ?out|timeout", "连接源站超时，请检查网络或代理"),
    (r"connect|resolve host|ssl|proxy|network|curl:|域名解析失败", "无法连接源站，请检查网络或代理"),
)


def friendly_error(exc: BaseException) -> str:
    if isinstance(exc, ResolveError):
        return str(exc)
    if isinstance(exc, PermissionError):
        return "目标地址不被允许访问"
    if isinstance(exc, (TimeoutError, concurrent.futures.TimeoutError)):
        return "解析超时，请稍后重试或在浏览器中打开"
    text = str(exc)
    for pattern, message in _ERRORS:
        if re.search(pattern, text, re.I):
            return message
    return "暂不支持解析该页面的视频流，请在浏览器中打开"


# --------------------------------------------------------------------------- #
# 播放会话
# --------------------------------------------------------------------------- #
class PlaySession:
    def __init__(self, resolved: Resolved, source_url: str):
        self.headers = dict(resolved.headers)
        self.jar = resolved.jar
        self.source_url = source_url
        self.hosts = {host_of(s.url) for s in resolved.streams}
        self.touched = time.monotonic()

    def allows(self, url: str) -> bool:
        try:
            return host_of(url) in self.hosts
        except PermissionError:
            return False


class SessionStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._items: OrderedDict[str, PlaySession] = OrderedDict()

    def create(self, session: PlaySession) -> str:
        sid = secrets.token_urlsafe(24)
        with self._lock:
            self._items[sid] = session
            while len(self._items) > SESSION_MAX:
                self._items.popitem(last=False)
        return sid

    def get(self, sid: str) -> PlaySession | None:
        """TTL 按最后一次使用起算，避免长片播放到一半失效。"""
        now = time.monotonic()
        with self._lock:
            session = self._items.get(sid)
            if session is None:
                return None
            if now - session.touched > SESSION_TTL:
                del self._items[sid]
                return None
            session.touched = now
            self._items.move_to_end(sid)
            return session


# --------------------------------------------------------------------------- #
# 解析器
# --------------------------------------------------------------------------- #
class VideoResolver:
    def __init__(self, get_http: Callable[[], HttpClient]):
        self._http = get_http
        self.sessions = SessionStore()
        self._cache: OrderedDict[str, tuple[float, Resolved]] = OrderedDict()
        self._lock = threading.Lock()
        self._pool = concurrent.futures.ThreadPoolExecutor(6, thread_name_prefix="resolve")

    def resolve(self, url: str, source: str = "", item: dict | None = None) -> tuple[str, Resolved]:
        """返回 (sid, 结果)；失败抛异常，用 friendly_error 转成中文。"""
        with self._lock:
            hit = self._cache.get(url)
        if hit and time.monotonic() - hit[0] < CACHE_TTL:
            resolved = hit[1]
        else:
            resolved = self._pool.submit(self._extract, url, source, item or {}).result(RESOLVE_TIMEOUT)
            with self._lock:
                self._cache[url] = (time.monotonic(), resolved)
                self._cache.move_to_end(url)
                while len(self._cache) > CACHE_MAX:
                    self._cache.popitem(last=False)
        return self.sessions.create(PlaySession(resolved, url)), resolved

    def forget(self, url: str) -> None:
        """上游直链失效时丢弃缓存，下次重新解析。"""
        with self._lock:
            self._cache.pop(url, None)

    def _extract(self, url: str, source: str, item: dict) -> Resolved:
        if re.match(r"tg:", url, re.I):
            raise ResolveError("Telegram 内容无法直接解析，请在 Telegram 中打开")
        host = host_of(url)
        if host_in(host, TG_HOSTS):
            raise ResolveError("Telegram 内容无法直接解析，请在 Telegram 中打开")
        p = urllib.parse.urlsplit(url)
        referer = f"{p.scheme}://{p.netloc}/"
        direct = url if _DIRECT.search(p.path) else ""
        if not direct and source in FULL_MEDIA_SOURCES:
            direct = next((m for m in item.get("media") or []
                           if _DIRECT.search(urllib.parse.urlsplit(m).path)), "")
        if direct:
            public_ips(direct, strict=bool(self._http().proxy))
            streams = self._hls(direct, {"Referer": referer}) if is_m3u8(direct) else [_stream(direct)]
            return Resolved(order_streams(streams), headers={"Referer": referer})
        if host_in(host, JAV_HOSTS):
            return self._jav(url, referer, item)

        steps = [self._ytdlp, self._scrape]
        if host_in(host, SCRAPE_FIRST_HOSTS):
            steps.reverse()
        first_error = None
        for step in steps:
            try:
                return step(url, referer)
            except Exception as exc:
                # yt-dlp 不认识该站时，页面解析的错误更有意义
                if first_error is None and "No suitable extractor" not in str(exc):
                    first_error = exc
        raise first_error or ResolveError("暂不支持解析该页面的视频流，请在浏览器中打开")

    def _hls(self, url: str, headers: dict) -> list[Stream]:
        text, final = fetch_text(self._http(), url, headers)
        if not text.lstrip("\ufeff").startswith("#EXTM3U"):
            raise ResolveError("源站返回的播放清单无效")
        out = [Stream("自动 (HLS)", 0, "hls", url)]
        if re.search(r'#EXT-X-MEDIA:(?=[^\n]*TYPE=AUDIO)(?=[^\n]*URI=")', text):
            return out  # 独立音轨：单独播放子清单会没有声音
        for attrs, uri in re.findall(r"#EXT-X-STREAM-INF:([^\r\n]*)[\r\n]+([^#\r\n][^\r\n]*)", text):
            m = re.search(r"RESOLUTION=\d+x(\d+)", attrs)
            if m:
                out.append(Stream(f"{m[1]}P", int(m[1]), "hls", urllib.parse.urljoin(final, uri.strip())))
        return out

    def _jav(self, url: str, referer: str, item: dict) -> Resolved:
        error: Exception | None = None
        try:
            return self._jav_page(url, referer)
        except Exception as exc:
            error = exc
        # JavGG / JAVHD / Netflav 的播放器多为加密外链，按番号改走 MissAV 的同一作品。
        code = JAV_CODE_RE.search(urllib.parse.unquote(url)) or JAV_CODE_RE.search(item.get("title") or "")
        if not code or "missav" in host_of(url):
            raise error
        slug = re.sub(r"[\s_]+", "-", code[0].strip()).lower()
        try:
            return self._jav_page("https://missav.live/cn/" + urllib.parse.quote(slug, safe="-"),
                                  "https://missav.live/", via="missav")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise ResolveError("该站播放器已加密，且未找到同番号的可播来源") from exc
            raise

    def _jav_page(self, url: str, referer: str, via: str = "") -> Resolved:
        page, final = fetch_text(self._http(), url, {"Referer": referer})
        headers = {"Referer": referer, "Origin": referer.rstrip("/")}
        text = (unpack_packer(page) + "\n" + page).replace("\\/", "/")
        urls = [u for u in dict.fromkeys(_M3U8.findall(text)) if not _PREVIEW.search(u)]
        # 主清单优先，避免先命中单一清晰度的子清单
        urls.sort(key=lambda u: not u.split("?")[0].endswith(("/playlist.m3u8", "/master.m3u8")))
        error: Exception = ResolveError("该站播放器已加密，暂无法直接解析")
        for candidate in urls[:3]:
            try:
                streams = self._hls(candidate, headers)
            except Exception as exc:
                error = exc
                continue
            return Resolved(order_streams(streams), _meta(page, "og:title"), _meta(page, "og:image"), headers, via=via)
        raise error

    def _scrape(self, url: str, referer: str) -> Resolved:
        page, final = fetch_text(self._http(), url, {"Referer": referer})
        headers = {"Referer": referer}
        streams = page_streams(page, final)
        hls = next((s.url for s in streams if s.type == "hls"), "")
        if not streams:
            text = (unpack_packer(page) + "\n" + page).replace("\\/", "/")
            hls = next((u for u in _M3U8.findall(text) if not _PREVIEW.search(u)), "")
        if hls:
            streams = self._hls(html_mod.unescape(hls), headers) + [s for s in streams if s.type == "mp4"]
        if not streams:
            raise ResolveError("页面中未找到可播放的视频流，请在浏览器中打开")
        return Resolved(order_streams(streams), _meta(page, "og:title"), _meta(page, "og:image"), headers)

    def _ytdlp(self, url: str, referer: str) -> Resolved:
        if not HAS_YT_DLP:
            raise ResolveError("未安装 yt-dlp，无法解析该站点（pip install yt-dlp）")
        options = {
            "quiet": True, "no_warnings": True, "noplaylist": True, "playlist_items": "1",
            "socket_timeout": 15, "extractor_retries": 1, "skip_download": True,
            "proxy": self._http().proxy or "", "cachedir": False, "logger": _QuietLogger(),
            # 通用解析器会跟随任意页面的外链，改由自带的页面解析（逐跳校验）负责
            "allowed_extractors": ["default", "-generic"],
        }
        with _SafeYDL(options) as ydl:
            info = ydl.extract_info(url, download=False) or {}
            if info.get("entries") is not None:
                info = next((e for e in info["entries"] if e), {})
            jar = ydl.cookiejar
        formats = info.get("formats") or [info]
        streams = order_streams(pick_formats(formats))
        if not streams:
            raise ResolveError("未找到带音轨的可播放视频流")
        picked = {s.url for s in streams}
        raw = next((f.get("http_headers") for f in formats if f.get("url") in picked), None) or {}
        headers = {"Referer": referer}
        headers.update({k: v for k, v in raw.items() if k in ("Referer", "Origin", "User-Agent")})
        return Resolved(streams, info.get("title") or "", info.get("thumbnail") or "", headers, jar)


def _self_check() -> None:
    packed = r"}('f=\'8://c.7.6/5/e.0\';',16,16,'m3u8|||||uuid|com|surrit|https||||x||playlist|source'.split('|'),0,{}))"
    assert unpack_packer(packed) == "source='https://x.surrit.com/uuid/playlist.m3u8';"

    text = ('#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,URI="a/au.m3u8"\n#EXT-X-STREAM-INF:BANDWIDTH=1\nv/noext\n'
            '#EXT-X-KEY:METHOD=AES-128,URI="k.key"\n#EXT-X-MAP:URI="i.mp4"\n#EXTINF:4,\n//cdn.x.com/s.ts?a=1\n')
    assert rewrite_m3u8(text, "https://h.com/p/m.m3u8", lambda k, u: f"{k}|{u}").splitlines() == [
        "#EXTM3U", '#EXT-X-MEDIA:TYPE=AUDIO,URI="hls|https://h.com/p/a/au.m3u8"', "#EXT-X-STREAM-INF:BANDWIDTH=1",
        "hls|https://h.com/p/v/noext", '#EXT-X-KEY:METHOD=AES-128,URI="seg|https://h.com/p/k.key"',
        '#EXT-X-MAP:URI="seg|https://h.com/p/i.mp4"', "#EXTINF:4,", "seg|https://cdn.x.com/s.ts?a=1"]

    for bad in ("http://127.0.0.1/", "http://localhost:8765/", "http://10.0.0.1/", "http://169.254.169.254/",
                "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://[64:ff9b::7f00:1]/", "http://2130706433/",
                "http://198.18.0.1/", "http://0.0.0.0/", "file:///c:/x", "ftp://1.1.1.1/", "http://a@1.1.1.1/"):
        try:
            public_ips(bad)
        except (PermissionError, ConnectionError):
            continue
        raise AssertionError("SSRF 未拦截: " + bad)
    assert public_ips("https://1.1.1.1/") == ["1.1.1.1"]

    picked = order_streams(pick_formats([
        {"url": "https://x/v", "protocol": "https", "ext": "mp4", "height": 1080, "acodec": "none"},
        {"url": "https://x/av1", "protocol": "https", "ext": "mp4", "height": 720, "vcodec": "av1"},
        {"url": "https://x/264", "protocol": "https", "ext": "mp4", "height": 720},
        {"url": "https://x/a.m3u8", "protocol": "m3u8_native", "height": 480, "manifest_url": "https://x/m.m3u8"},
        {"url": "https://x/b.m3u8", "protocol": "m3u8_native", "height": 360, "manifest_url": "https://x/m.m3u8"},
    ]))
    assert [(s.label, s.url) for s in picked] == [
        ("自动 (HLS)", "https://x/m.m3u8"), ("720P", "https://x/264"),
        ("480P", "https://x/a.m3u8"), ("360P", "https://x/b.m3u8")], picked

    store = SessionStore()
    session = PlaySession(Resolved(picked), "https://x/")
    sid = store.create(session)
    assert store.get(sid) is session and store.get("bad") is None
    assert session.allows("https://x/other") and not session.allows("https://y/") and not session.allows("file://x/")
    session.touched -= SESSION_TTL + 1
    assert store.get(sid) is None
    print("player_resolver self-check ok")


if __name__ == "__main__":
    _self_check()
