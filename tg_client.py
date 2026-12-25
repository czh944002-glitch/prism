#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Prism Telegram 极搜 / 快搜 MTProto 客户端模块。

支持通过用户自己的 Telegram 账号（Telethon MTProto，扫码或手机号登录），
直接向 @kuai / @jisou / @sosou 等任意纸飞机搜片机器人发词、切换筛选按钮、自动翻页，
并解析消息实体链接、时长、媒体类型，全部会话与依赖保存在 D:\NEW\prism 下。
"""
from __future__ import annotations

import asyncio
import re
import sys

sys.dont_write_bytecode = True

import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

from adapters import default_proxy, stable_id

ROOT = Path(__file__).resolve().parent
for _vp in (ROOT.parent / "prism-vendor", ROOT / "vendor"):
    if _vp.is_dir() and str(_vp) not in sys.path:
        sys.path.insert(0, str(_vp))

SESSION_PATH = ROOT / "tg_prism"

try:
    import socks
    from telethon import TelegramClient
    from telethon.errors import FloodWaitError, SessionPasswordNeededError
    from telethon.tl.types import (
        MessageEntityTextUrl,
        MessageEntityUrl,
    )
    HAS_TELETHON = True
except Exception:
    HAS_TELETHON = False
    socks = None
    TelegramClient = None
    SessionPasswordNeededError = Exception
    FloodWaitError = ()

try:
    import qrcode
    HAS_QRCODE = True
except Exception:
    HAS_QRCODE = False


AD_LINE_RE = re.compile(
    r"(?:广告|赞助|抽奖|免费送|礼包|推广|商务合作|投放|博彩|百家乐|棋牌|开户|热搜[:：]|"
    r"备用快搜|群组导航|提交资源|点击这里|机器人导航|防失联|永久地址|加入我们|"
    r"买号|卖号|接码|担保|公群|供需|兼职|贷款|色播|约炮)",
    re.IGNORECASE,
)

DUR_BRACKET_RE = re.compile(r"[\[\(【（]\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*[\]\)】）]")
DUR_PLAIN_RE = re.compile(r"(?<!\d)(\d{1,2}:\d{2}(?::\d{2})?)(?!\d)")

FILTER_BUTTON_HINTS: dict[str, tuple[str, ...]] = {
    "video": ("🎬", "📹", "🎥", "🎞", "视频"),
    "photo": ("🖼", "📷", "📸", "图片", "照片"),
    "channel": ("📢", "📣", "频道"),
    "group": ("👥", "👤", "群组", "群"),
    "audio": ("🎧", "🎵", "🎶", "音频", "语音"),
    "file": ("📁", "📂", "📄", "📦", "文件"),
    "gif": ("gif", "动图"),
    "latest": ("🆕", "最新", "按时间"),
}

NEXT_PAGE_HINTS = ("下一页", "下页", "next", "➡", "👉", "》", "»")


def mask_proxy(proxy_url: str | None) -> str | None:
    """隐藏带认证信息的代理，包括未写协议前缀的地址。"""
    return "********" if "@" in (proxy_url or "") else proxy_url


def _parse_proxy(proxy_url: str | None):
    raw = (proxy_url or "").strip() or default_proxy()
    if not raw or not HAS_TELETHON:
        return None
    if "://" not in raw:
        raw = "http://" + raw
    p = urllib.parse.urlparse(raw)
    if not p.hostname or not p.port:
        return None
    scheme = (p.scheme or "http").lower()
    if scheme in ("socks5", "socks5h"):
        ptype = socks.SOCKS5
    elif scheme == "socks4":
        ptype = socks.SOCKS4
    else:
        ptype = socks.HTTP
    return (ptype, p.hostname, int(p.port), True, p.username, p.password)


def _utf16_slice(text: str, offset: int, length: int) -> str:
    if not text:
        return ""
    b = text.encode("utf-16-le")
    start = max(0, offset * 2)
    end = min(len(b), (offset + length) * 2)
    return b[start:end].decode("utf-16-le", "replace")


def _utf16_to_py_index(text: str, utf16_offset: int) -> int:
    if utf16_offset <= 0:
        return 0
    b = text.encode("utf-16-le")
    return len(b[: utf16_offset * 2].decode("utf-16-le", "replace"))


def _tme_to_deep_link(url: str) -> str:
    if not url:
        return ""
    try:
        p = urllib.parse.urlparse(url)
    except Exception:
        return ""
    host = (p.hostname or "").lower()
    if host not in ("t.me", "telegram.me", "telegram.dog"):
        return ""
    parts = [x for x in p.path.split("/") if x]
    if not parts:
        return ""
    if parts[0].startswith("+"):
        return "tg://join?invite=" + parts[0][1:]
    if parts[0] == "joinchat" and len(parts) >= 2:
        return "tg://join?invite=" + parts[1]
    if parts[0] == "c" and len(parts) >= 3:
        return f"tg://privatepost?channel={parts[1]}&post={parts[2]}"
    if parts[0] == "s" and len(parts) >= 2:
        parts = parts[1:]
    domain = parts[0]
    if len(parts) >= 2 and parts[1].isdigit():
        return f"tg://resolve?domain={domain}&post={parts[1]}"
    if p.query:
        return f"tg://resolve?domain={domain}&{p.query}"
    return f"tg://resolve?domain={domain}"


def _parse_dur_secs(text: str) -> float | None:
    m = DUR_BRACKET_RE.search(text) or DUR_PLAIN_RE.search(text)
    if not m:
        return None
    parts = [int(x) for x in m.group(1).split(":")]
    if len(parts) == 3:
        return float(parts[0] * 3600 + parts[1] * 60 + parts[2])
    if len(parts) == 2:
        return float(parts[0] * 60 + parts[1])
    return None


def _guess_kind(line: str, dur: float | None) -> str:
    if dur is not None or any(k in line for k in ("🎬", "📹", "🎥", "🎞", "▶", "视频", ".mp4", ".mkv", ".mov")):
        return "video"
    if any(k in line for k in ("🖼", "📷", "📸", "图集", "写真", "套图", "图片")):
        return "image"
    if any(k in line for k in ("🎧", "🎵", "音频", "音声", "ASMR")):
        return "audio"
    if any(k in line for k in ("📁", "📦", "压缩包", ".zip", ".rar", ".7z", "文件")):
        return "file"
    if any(k in line for k in ("📢", "📣", "👥", "频道", "群组")):
        return "channel"
    return "telegram"


def _make_qr_svg(data: str) -> str:
    if not HAS_QRCODE:
        return ""
    qr = qrcode.QRCode(border=2, box_size=6)
    qr.add_data(data)
    qr.make(fit=True)
    mat = qr.get_matrix()
    size = len(mat)
    scale = 6
    dim = size * scale
    rects = []
    for y, row in enumerate(mat):
        for x, cell in enumerate(row):
            if cell:
                rects.append(f'<rect x="{x*scale}" y="{y*scale}" width="{scale}" height="{scale}"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'width="220" height="220" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<g fill="#111111">{"".join(rects)}</g></svg>'
    )


def parse_bot_message(msg: Any, bot_name: str, query: str) -> tuple[list[dict], list[str]]:
    """从极搜/快搜等机器人返回消息中解析结构化条目和热搜词。"""
    text = getattr(msg, "message", None) or getattr(msg, "text", None) or ""
    if not text:
        return [], []

    hot_tags: list[str] = []
    m_hot = re.search(r"热搜[:：]\s*([^\n]+)", text)
    if m_hot:
        hot_tags = [w.strip() for w in re.split(r"[\s,，、|]+", m_hot.group(1)) if 1 < len(w.strip()) <= 20][:18]

    entities = getattr(msg, "entities", None) or []
    entries: list[dict] = []
    seen_urls: set[str] = set()

    # 按行建索引，方便把每个链接还原到它所在整行的上下文
    lines = text.splitlines()
    line_spans: list[tuple[int, int, str]] = []
    pos = 0
    for ln in lines:
        line_spans.append((pos, pos + len(ln), ln))
        pos += len(ln) + 1

    def line_at(py_idx: int) -> str:
        for s, e, ln in line_spans:
            if s <= py_idx <= e:
                return ln
        return ""

    for ent in entities:
        url = ""
        if isinstance(ent, MessageEntityTextUrl):
            url = (ent.url or "").strip()
        elif isinstance(ent, MessageEntityUrl):
            url = _utf16_slice(text, ent.offset, ent.length).strip()
            if url and not url.startswith(("http://", "https://", "tg://")):
                url = "https://" + url
        if not url:
            continue
        if not re.match(r"^https?://", url, re.I):
            continue
        # 过滤常见机器人自身推广/菜单链接
        low = url.lower()
        if any(bad in low for bad in ("start=ad", "start=vip", "start=buy", "start=help", "start=submit")):
            continue

        anchor = _utf16_slice(text, ent.offset, ent.length).strip()
        py_idx = _utf16_to_py_index(text, ent.offset)
        full_line = line_at(py_idx).strip()

        # 跳过广告行/热搜行
        if AD_LINE_RE.search(full_line) or AD_LINE_RE.search(anchor):
            continue
        if "热搜:" in full_line or "热搜：" in full_line:
            continue
        if len(anchor) <= 1 and len(full_line) <= 2:
            continue

        norm_url = url.rstrip("/")
        if norm_url in seen_urls:
            continue
        seen_urls.add(norm_url)

        title = anchor if len(anchor) >= 4 else full_line
        if len(full_line) > len(anchor) and len(full_line) <= 140 and anchor in full_line:
            # 保留带时长前缀/表情的完整行标题，更像纸飞机里的呈现
            title = full_line
        title = re.sub(r"^\s*[\d]+[\.、\)]\s*", "", title).strip()
        dur = _parse_dur_secs(full_line) or _parse_dur_secs(title)
        kind = _guess_kind(full_line, dur)
        deep = _tme_to_deep_link(url)

        # 提取频道/作者提示
        author = "@" + bot_name.lstrip("@")
        m_ch = re.search(r"t\.me/(?:s/)?([A-Za-z0-9_]{3,})", url)
        if m_ch and m_ch.group(1).lower() not in ("c", "joinchat"):
            author = f"@{m_ch.group(1)} · via @{bot_name.lstrip('@')}"

        tags = [f"@{bot_name.lstrip('@')}"]
        if kind != "telegram":
            tags.append({"video": "视频", "image": "图片", "audio": "音频", "file": "文件", "channel": "频道"}.get(kind, kind))
        if "🔞" in full_line or "18" in full_line:
            tags.append("18+")

        entries.append({
            "id": f"{bot_name}:{stable_id(norm_url)}",
            "title": title or anchor or norm_url,
            "url": url,
            "tg_url": deep,
            "duration": dur,
            "kind": kind,
            "author": author,
            "tags": tags,
            "snippet": full_line if full_line != title else "",
            "created": msg.date.timestamp() if getattr(msg, "date", None) else time.time(),
        })

    return entries, hot_tags


class TelegramJiSouManager:
    """管理 Telethon 后台事件循环、登录会话、极搜/快搜 Bot 查询与翻页状态。"""

    def __init__(self, cfg_getter, cfg_saver):
        self._get_cfg = cfg_getter
        self._save_cfg = cfg_saver
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, name="prism-tg-loop", daemon=True)
        self._thread.start()

        self._client_lock = asyncio.Lock()
        self._retry_at = 0.0
        self._client: Any = None
        self._connected_key: tuple | None = None
        self._qr_login: Any = None
        self._qr_state: dict[str, Any] = {"status": "idle"}
        self._phone_state: dict[str, Any] = {}
        self._search_sessions: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        self._bot_locks: dict[str, asyncio.Lock] = {}
        self._last_hot: list[str] = []
        self._me_cache: dict[str, Any] | None = None

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _run(self, coro, timeout: float = 30.0):
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return fut.result(timeout=timeout)
        except TimeoutError:
            fut.cancel()
            raise
        except FloodWaitError as exc:
            raise self._backoff(exc) from exc

    def _backoff(self, exc) -> RuntimeError:
        self._retry_at = max(self._retry_at, time.monotonic() + max(1, exc.seconds))
        return RuntimeError(f"Telegram 限流，请在 {exc.seconds} 秒后重试")

    def _check_backoff(self):
        remaining = self._retry_at - time.monotonic()
        if remaining > 0:
            raise RuntimeError(f"Telegram 限流，请在 {int(remaining) + 1} 秒后重试")

    def _tg_cfg(self) -> dict:
        cfg = self._get_cfg() or {}
        tg = (cfg.get("sources") or {}).get("tg_jisou") or {}
        return {
            "api_id": int(tg.get("api_id") or 0) if str(tg.get("api_id") or "").strip().isdigit() else 0,
            "api_hash": str(tg.get("api_hash") or "").strip(),
            "bots": [str(b).strip().lstrip("@") for b in (tg.get("bots") or ["kuai", "jisou"]) if str(b).strip()],
            "proxy": tg.get("proxy") or cfg.get("proxy") or "",
            "timeout": float(tg.get("bot_timeout") or 12),
        }

    async def _ensure_client(self) -> Any:
        async with self._client_lock:
            self._check_backoff()
            return await self._connect()

    async def _connect(self) -> Any:
        if not HAS_TELETHON:
            raise RuntimeError(r"未安装 Telethon（请确认 D:\NEW\prism-vendor 存在）")
        tcfg = self._tg_cfg()
        if not tcfg["api_id"] or not tcfg["api_hash"]:
            raise RuntimeError("请先在「✈ TG极搜」设置中填写 api_id 和 api_hash")
        key = (tcfg["api_id"], tcfg["api_hash"], tcfg["proxy"])
        if self._client is not None and self._connected_key != key:
            try:
                await self._client.disconnect()
            except Exception:
                pass
            self._client = None
            self._me_cache = None
        if self._client is None:
            proxy = _parse_proxy(tcfg["proxy"])
            self._client = TelegramClient(
                str(SESSION_PATH),
                tcfg["api_id"],
                tcfg["api_hash"],
                proxy=proxy,
                connection_retries=2,
                request_retries=2,
                flood_sleep_threshold=0,
                timeout=15,
            )
            self._connected_key = key
        if not self._client.is_connected():
            await self._client.connect()
        return self._client

    def status(self, cached_only: bool = False) -> dict:
        tcfg = self._tg_cfg()
        base = {
            "has_telethon": HAS_TELETHON,
            "has_qrcode": HAS_QRCODE,
            "configured": bool(tcfg["api_id"] and tcfg["api_hash"]),
            "api_id": tcfg["api_id"] or "",
            "api_hash_set": bool(tcfg["api_hash"]),
            "bots": tcfg["bots"] or ["kuai", "jisou"],
            "proxy": mask_proxy(tcfg["proxy"]),
            "authorized": False,
            "user": None,
            "hot_tags": self._last_hot[:20],
            "session_exists": SESSION_PATH.with_suffix(".session").exists(),
        }
        if not HAS_TELETHON or not base["configured"]:
            return base
        if cached_only:
            user = self._me_cache
            return {**base, "authorized": bool(user), "user": user}
        try:
            info = self._run(self._check_auth(), timeout=10.0)
            base.update(info)
        except Exception as e:
            base["error"] = f"{type(e).__name__}: {e}"
        return base

    async def _check_auth(self) -> dict:
        client = await self._ensure_client()
        auth = await client.is_user_authorized()
        if not auth:
            self._me_cache = None
            return {"authorized": False, "user": None}
        if not self._me_cache:
            me = await client.get_me()
            if me:
                self._me_cache = {
                    "id": me.id,
                    "username": me.username or "",
                    "name": " ".join(x for x in (me.first_name, me.last_name) if x).strip() or str(me.id),
                }
        return {"authorized": True, "user": self._me_cache}

    def save_settings(self, data: dict) -> dict:
        cfg = self._get_cfg()
        tg = cfg.setdefault("sources", {}).setdefault("tg_jisou", {"enabled": True})
        if "api_id" in data:
            val = str(data["api_id"]).strip()
            tg["api_id"] = int(val) if val.isdigit() else ""
        if str(data.get("api_hash") or "").strip() not in ("", "********"):
            tg["api_hash"] = str(data["api_hash"]).strip()
        if "bots" in data:
            raw = data["bots"]
            if isinstance(raw, str):
                bots = [x.strip().lstrip("@") for x in re.split(r"[\s,，]+", raw) if x.strip()]
            elif isinstance(raw, list):
                bots = [str(x).strip().lstrip("@") for x in raw if str(x).strip()]
            else:
                bots = ["kuai", "jisou"]
            tg["bots"] = bots or ["kuai", "jisou"]
        if "proxy" in data and "********" not in (data["proxy"] or ""):
            tg["proxy"] = str(data["proxy"] or "").strip()
        self._save_cfg(cfg)
        return self.status()

    # ---------------- QR 扫码登录 ---------------- #
    def start_qr_login(self) -> dict:
        return self._run(self._start_qr_login(), timeout=20.0)

    async def _start_qr_login(self) -> dict:
        client = await self._ensure_client()
        if await client.is_user_authorized():
            info = await self._check_auth()
            return {"status": "authorized", **info}
        qr = await client.qr_login()
        self._qr_login = qr
        svg = _make_qr_svg(qr.url)
        self._qr_state = {
            "status": "pending",
            "url": qr.url,
            "svg": svg,
            "expires": qr.expires.timestamp() if getattr(qr, "expires", None) else time.time() + 30,
        }
        # 后台等待扫码完成
        asyncio.create_task(self._await_qr_done(qr))
        return dict(self._qr_state)

    async def _await_qr_done(self, qr):
        try:
            await qr.wait(timeout=60)
            info = await self._check_auth()
            self._qr_state = {"status": "authorized", **info}
        except SessionPasswordNeededError:
            self._qr_state = {"status": "need_2fa", "message": "账号开启了两步验证，请输入云密码"}
        except FloodWaitError as exc:
            self._qr_state = {"status": "error", "message": str(self._backoff(exc))}
        except asyncio.TimeoutError:
            if self._qr_state.get("status") == "pending":
                self._qr_state = {"status": "expired", "message": "二维码已过期，请点击刷新"}
        except Exception as e:
            self._qr_state = {"status": "error", "message": f"{type(e).__name__}: {e}"}

    def poll_qr_login(self) -> dict:
        return dict(self._qr_state)

    # ---------------- 手机号登录 ---------------- #
    def send_phone_code(self, phone: str) -> dict:
        return self._run(self._send_phone_code(phone.strip()), timeout=20.0)

    async def _send_phone_code(self, phone: str) -> dict:
        if not phone:
            raise ValueError("请输入带国家码的手机号，如 +8613800138000")
        client = await self._ensure_client()
        sent = await client.send_code_request(phone)
        self._phone_state = {"phone": phone, "hash": sent.phone_code_hash}
        return {"status": "code_sent", "phone": phone}

    def verify_phone_code(self, phone: str, code: str, password: str = "") -> dict:
        return self._run(self._verify_phone_code(phone.strip(), code.strip(), password), timeout=20.0)

    async def _verify_phone_code(self, phone: str, code: str, password: str = "") -> dict:
        client = await self._ensure_client()
        ph = phone or self._phone_state.get("phone") or ""
        chash = self._phone_state.get("hash") or ""
        try:
            if code:
                await client.sign_in(phone=ph, code=code, phone_code_hash=chash or None)
            elif password:
                await client.sign_in(password=password)
        except SessionPasswordNeededError:
            if password:
                await client.sign_in(password=password)
            else:
                return {"status": "need_2fa", "message": "请输入 Telegram 两步验证云密码"}
        info = await self._check_auth()
        self._qr_state = {"status": "authorized", **info}
        return {"status": "authorized", **info}

    def submit_2fa(self, password: str) -> dict:
        return self._run(self._submit_2fa(password), timeout=20.0)

    async def _submit_2fa(self, password: str) -> dict:
        client = await self._ensure_client()
        await client.sign_in(password=password)
        info = await self._check_auth()
        self._qr_state = {"status": "authorized", **info}
        return {"status": "authorized", **info}

    def logout(self) -> dict:
        return self._run(self._logout(), timeout=15.0)

    async def _logout(self) -> dict:
        async with self._client_lock:
            return await self._disconnect()

    async def _disconnect(self) -> dict:
        if self._client is not None:
            try:
                if await self._client.is_user_authorized():
                    await self._client.log_out()
            except Exception:
                pass
            try:
                await self._client.disconnect()
            except Exception:
                pass
            self._client = None
        self._me_cache = None
        self._qr_state = {"status": "idle"}
        self._search_sessions.clear()
        for suf in (".session", ".session-journal"):
            p = SESSION_PATH.with_suffix(suf)
            if p.exists():
                try:
                    p.unlink()
                except Exception:
                    pass
        return self.status(cached_only=True)

    # ---------------- 极搜 / 快搜核心搜索 ---------------- #
    def search(self, query: str, page: int = 1, tg_filter: str = "", sort: str = "mixed", pages: int = 1) -> tuple[list[dict], list[str]]:
        tcfg = self._tg_cfg()
        if not HAS_TELETHON or not tcfg["api_id"] or not tcfg["api_hash"]:
            return [], []
        return self._run(
            self._search_pages(query.strip(), page, tg_filter.strip().lower(), sort, pages),
            timeout=min(29.0, max(18.0, tcfg["timeout"] + 8.0 + 6 * (pages - 1))),
        )

    async def _search_pages(self, query, page, tg_filter, sort, pages):
        rows, errors = {}, []
        for offset in range(max(1, min(5, pages))):
            batch, errs = await self._search_all(query, page + offset, tg_filter, sort)
            errors.extend(errs)
            before = len(rows)
            rows.update((item["url"], item) for item in batch)
            if errs or len(rows) == before:
                break
        return list(rows.values()), errors

    async def _search_all(self, query: str, page: int, tg_filter: str, sort: str) -> tuple[list[dict], list[str]]:
        client = await self._ensure_client()
        if not await client.is_user_authorized():
            return [], []
        tcfg = self._tg_cfg()
        bots = tcfg["bots"] or ["kuai", "jisou"]
        # 如果没给查询词，拉取热搜词
        if not query:
            hot = await self._fetch_hot_from_bot(client, bots[0], tcfg["timeout"])
            if hot:
                self._last_hot = hot
            return [], []

        tasks = [self._search_one_bot(client, bot, query, page, tg_filter, sort, tcfg["timeout"]) for bot in bots[:3]]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        out: list[dict] = []
        errs: list[str] = []
        seen: set[str] = set()
        for bot, res in zip(bots[:3], results):
            if isinstance(res, FloodWaitError):
                errs.append(str(self._backoff(res)))
                continue
            if isinstance(res, Exception):
                errs.append(f"@{bot}: {type(res).__name__}: {str(res)[:100]}")
                continue
            items, hot = res
            if hot:
                self._last_hot = hot
            for it in items:
                u = it.get("url") or ""
                if u in seen:
                    continue
                seen.add(u)
                out.append(it)
        return out, errs

    async def _fetch_hot_from_bot(self, client, bot: str, timeout: float) -> list[str]:
        lock = self._bot_locks.setdefault(bot, asyncio.Lock())
        async with lock:
            self._check_backoff()
            try:
                entity = await client.get_entity(bot)
                msgs = await client.get_messages(entity, limit=3)
                for m in msgs:
                    if not m.out and getattr(m, "reply_markup", None):
                        tags = []
                        for row in getattr(m.reply_markup, "rows", []) or []:
                            for btn in getattr(row, "buttons", []) or []:
                                txt = (getattr(btn, "text", "") or "").strip()
                                if txt and 1 < len(txt) <= 14 and not any(
                                    k in txt for k in ("今天", "昨天", "近三天", "近七天", "当月", "备用", "导航", "下一页", "上一页", "过滤", "最新")
                                ):
                                    tags.append(txt)
                        if len(tags) >= 4:
                            return tags[:24]
            except FloodWaitError:
                raise
            except Exception:
                pass
            return []

    async def _click_button_matching(self, client, entity, msg, hints: tuple[str, ...], wait_sec: float = 5.0):
        rm = getattr(msg, "reply_markup", None)
        if not rm or not getattr(rm, "rows", None):
            return msg
        target = None
        for r_idx, row in enumerate(rm.rows):
            for c_idx, btn in enumerate(row.buttons):
                if getattr(btn, "data", None) is not None or not getattr(btn, "url", None):
                    txt = (getattr(btn, "text", "") or "").lower()
                    if any(h.lower() in txt for h in hints):
                        target = (r_idx, c_idx)
                        break
            if target:
                break
        if not target:
            return msg
        old_text = msg.message or ""
        try:
            await msg.click(target[0], target[1])
        except FloodWaitError:
            raise
        except Exception:
            return msg
        deadline = time.monotonic() + wait_sec
        while time.monotonic() < deadline:
            await asyncio.sleep(0.55)
            try:
                fresh = await client.get_messages(entity, ids=msg.id)
                if fresh and (fresh.message or "") != old_text:
                    return fresh
            except FloodWaitError:
                raise
            except Exception:
                break
        return msg

    async def _search_one_bot(
        self, client, bot: str, query: str, page: int, tg_filter: str, sort: str, timeout: float
    ) -> tuple[list[dict], list[str]]:
        lock = self._bot_locks.setdefault(bot, asyncio.Lock())
        async with lock:
            self._check_backoff()
            entity = await client.get_entity(bot)
            sess_key = (bot, query, tg_filter, sort)

            # 翻页模式：直接点击上一条搜索结果上的「下一页」按钮
            if page > 1 and sess_key in self._search_sessions:
                sess = self._search_sessions[sess_key]
                if time.time() - sess.get("ts", 0) < 600:
                    msg = sess["msg"]
                    msg = await self._click_button_matching(client, entity, msg, NEXT_PAGE_HINTS, wait_sec=6.0)
                    sess["msg"] = msg
                    sess["ts"] = time.time()
                    return parse_bot_message(msg, bot, query)

            sent = await client.send_message(entity, query)
            sent_id = sent.id

            # 等待机器人回复（优先挑选带链接/非纯广告的回复消息）
            best_msg = None
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                await asyncio.sleep(0.65)
                recent = await client.get_messages(entity, limit=6, min_id=sent_id)
                candidates = [m for m in recent if not m.out]
                if not candidates:
                    continue
                for m in candidates:
                    txt = m.message or ""
                    ents = getattr(m, "entities", None) or []
                    has_links = any(isinstance(e, (MessageEntityTextUrl, MessageEntityUrl)) for e in ents)
                    is_loading = any(w in txt for w in ("搜索中", "查询中", "请稍候", "加载中"))
                    if has_links and not is_loading:
                        best_msg = m
                        break
                if best_msg is not None:
                    # 再稍等 0.4s，确认是否还有编辑更新
                    await asyncio.sleep(0.4)
                    try:
                        refreshed = await client.get_messages(entity, ids=best_msg.id)
                        if refreshed:
                            best_msg = refreshed
                    except FloodWaitError:
                        raise
                    except Exception:
                        pass
                    break
                # 如果已经回复了纯文本「未找到结果」则提前结束
                if any(any(w in (m.message or "") for w in ("未找到", "没有找到", "暂无相关", "无结果")) for m in candidates):
                    return [], []

            if best_msg is None:
                return [], []

            # 应用筛选按钮（视频 / 图片 / 频道 / 群组 / 文件 / 最新）
            if tg_filter and tg_filter in FILTER_BUTTON_HINTS:
                best_msg = await self._click_button_matching(
                    client, entity, best_msg, FILTER_BUTTON_HINTS[tg_filter], wait_sec=5.0
                )
            elif sort == "new":
                best_msg = await self._click_button_matching(
                    client, entity, best_msg, FILTER_BUTTON_HINTS["latest"], wait_sec=4.0
                )

            self._search_sessions[sess_key] = {"msg": best_msg, "ts": time.time()}
            return parse_bot_message(best_msg, bot, query)
