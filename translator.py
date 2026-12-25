#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Prism 2.0 智能自动翻译模块（搜片专属词典 + Google Translate GTX 缓存）。

把中文搜片词（如「黑丝 女仆」「福利姬」「猫耳 丝袜」）自动翻译为：
- 英文（发给 Pornhub / XVideos / EroMe / Coomer / Kemono / Rule34Video / Iwara 等）
- 日文（发给部分日韩源）
同时对番号（如 STARS-799、FC2-PPV-12345）和纯英文人名/ID（如 Ankilios）保持原样不乱翻。
"""
from __future__ import annotations

import json
import re
import sys

sys.dont_write_bytecode = True

import threading
import time
import urllib.parse

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
KANA_RE = re.compile(r"[\u3040-\u30ff]")
JAV_CODE_RE = re.compile(
    r"^(?:[A-Za-z]{2,6}[-_\s]?\d{2,6}|FC2[-_\s]?PPV[-_\s]?\d{5,8}|[0-9]{6}[-_][0-9]{2,3})$",
    re.IGNORECASE,
)

# 搜片高频词精准词典（通用翻译容易翻偏或过滤的词优先精确替换）
ZH_EN_DICT: dict[str, str] = {
    "福利姬": "cosplay amateur",
    "黑丝": "black stockings",
    "白丝": "white stockings",
    "肉丝": "nude pantyhose",
    "渔网袜": "fishnet stockings",
    "丝袜": "stockings",
    "连裤袜": "pantyhose",
    "过膝袜": "thigh highs",
    "女仆": "maid",
    "猫耳": "catgirl",
    "兔女郎": "bunny girl",
    "jk": "schoolgirl",
    "JK": "schoolgirl",
    "制服": "uniform",
    "水手服": "sailor uniform",
    "旗袍": "cheongsam",
    "和服": "kimono",
    "泳装": "swimsuit",
    "死库水": "school swimsuit",
    "比基尼": "bikini",
    "修女": "nun",
    "护士": "nurse",
    "空姐": "stewardess",
    "老师": "teacher",
    "秘书": "secretary",
    "ol": "office lady",
    "OL": "office lady",
    "人妻": "milf housewife",
    "御姐": "mature woman",
    "熟女": "milf mature",
    "少妇": "milf",
    "巨乳": "big tits",
    "爆乳": "huge tits",
    "美乳": "perfect tits",
    "贫乳": "small tits",
    "美腿": "long legs",
    "美臀": "big ass",
    "翘臀": "big ass",
    "足交": "footjob",
    "乳交": "titjob",
    "口交": "blowjob",
    "深喉": "deepthroat",
    "内射": "creampie",
    "中出": "creampie",
    "颜射": "facial",
    "后入": "doggy style",
    "女上位": "cowgirl",
    "骑乘": "cowgirl",
    "自慰": "masturbation",
    "喷水": "squirt",
    "潮吹": "squirt",
    "高潮": "orgasm",
    "双飞": "threesome",
    "3p": "threesome",
    "3P": "threesome",
    "群p": "orgy",
    "群P": "orgy",
    "无码": "uncensored",
    "無碼": "uncensored",
    "有码": "censored",
    "中字": "chinese subtitle",
    "中文字幕": "chinese subtitle",
    "国产": "chinese amateur",
    "國產": "chinese amateur",
    "台湾": "taiwanese",
    "日本": "japanese",
    "韩国": "korean",
    "欧美": "western",
    "动漫": "hentai anime",
    "里番": "hentai",
    "触手": "tentacle",
    "捆绑": "bondage",
    "调教": "bdsm",
    "伪娘": "femboy",
    "扶她": "futanari",
    "百合": "lesbian",
    "同人": "doujin",
    "写真": "gravure cosplay",
    "套图": "photobook",
    "反差": "amateur",
    "反差婊": "amateur",
    "露出": "public flashing",
    "户外": "outdoor",
    "温泉": "onsen",
    "按摩": "massage",
    "原神": "genshin impact",
    "崩坏": "honkai",
    "崩铁": "honkai star rail",
    "星穹铁道": "honkai star rail",
    "绝区零": "zenless zone zero",
    "碧蓝档案": "blue archive",
    "蔚蓝档案": "blue archive",
    "碧蓝航线": "azur lane",
    "明日方舟": "arknights",
    "妮姬": "nikke",
    "胜利女神": "nikke",
    "鸣潮": "wuthering waves",
    "蕾姆": "rem",
    "雷电将军": "raiden shogun",
    "甘雨": "ganyu",
    "胡桃": "hu tao",
    "八重神子": "yae miko",
    "刻晴": "keqing",
    "芙宁娜": "furina",
    "申鹤": "shenhe",
    "蒂法": "tifa",
    "2b": "2b nier",
    "2B": "2b nier",
    "不知火舞": "mai shiranui",
    "春丽": "chun li",
    "初音": "hatsune miku",
    "时崎狂三": "kurumi tokisaki",
}

ZH_JA_DICT: dict[str, str] = {
    "福利姬": "コスプレ",
    "黑丝": "黒スト",
    "白丝": "白スト",
    "丝袜": "ストッキング",
    "女仆": "メイド",
    "猫耳": "猫耳",
    "兔女郎": "バニーガール",
    "制服": "制服",
    "旗袍": "チャイナドレス",
    "和服": "着物",
    "泳装": "水着",
    "死库水": "スク水",
    "护士": "ナース",
    "人妻": "人妻",
    "熟女": "熟女",
    "巨乳": "巨乳",
    "无码": "無修正",
    "無碼": "無修正",
    "中出": "中出し",
    "内射": "中出し",
    "口交": "フェラ",
    "足交": "足コキ",
    "乳交": "パイズリ",
    "潮吹": "潮吹き",
    "喷水": "潮吹き",
    "原神": "原神",
    "碧蓝档案": "ブルーアーカイブ",
    "绝区零": "ゼンレスゾーンゼロ",
    "崩坏": "崩壊",
    "蒂法": "ティファ",
}

# 按源决定最适合的查询语言
SOURCE_LANG: dict[str, str] = {
    # 纸飞机与全网网页保留原词（中文搜极搜/快搜最准）
    "tg_jisou": "orig",
    "tg_web": "orig",
    "web_search": "orig",
    # 日韩 JAV：MissAV / Netflav 支持中文，JAVHD / JavGG 偏英文/日文
    "missav": "orig",
    "netflav": "orig",
    "javhd": "en",
    "javgg": "en",
    # 欧美、创作者、3D 站：英文命中率最高
    "pornhub": "en",
    "xvideos": "en",
    "xnxx": "en",
    "xhamster": "en",
    "youporn": "en",
    "tube8": "en",
    "tnaflix": "en",
    "porntrex": "en",
    "eporner": "en",
    "porn300": "en",
    "redtube": "en",
    "noodlemag": "en",
    "erome": "en",
    "coomer": "en",
    "kemono": "en",
    "redgifs": "en",
    "iwara": "en",
    "rule34video": "en",
    "e621": "e621",
    "web_video": "en",
}

_DICT_KEYS_EN = sorted(ZH_EN_DICT.keys(), key=len, reverse=True)
_DICT_KEYS_JA = sorted(ZH_JA_DICT.keys(), key=len, reverse=True)


def has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text or ""))


def has_kana(text: str) -> bool:
    return bool(KANA_RE.search(text or ""))


def is_jav_code(text: str) -> bool:
    return bool(JAV_CODE_RE.match((text or "").strip()))


class AutoTranslator:
    """线程安全、带内存缓存的智能搜片翻译器。"""

    def __init__(self, http_getter):
        self._get_http = http_getter
        self._cache: dict[tuple[str, str], tuple[float, str]] = {}
        self._lock = threading.Lock()
        self._ttl = 3600.0

    def _gtx(self, text: str, tl: str) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        key = (text, tl)
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
        if hit and now - hit[0] < self._ttl:
            return hit[1]
        http = self._get_http()
        try:
            raw = http.get_text(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "gtx", "sl": "auto", "tl": tl, "dt": "t", "q": text},
                timeout=6,
            )
            data = json.loads(raw)
            out = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0]).strip()
            out = re.sub(r"\s+", " ", out)
            if out:
                with self._lock:
                    self._cache[key] = (now, out)
                return out
        except Exception:
            pass
        return text

    def translate_text(self, text: str, tl: str = "zh-CN") -> str:
        """通用文本翻译（供卡片标题一键翻中文等使用）。"""
        return self._gtx(text, tl)

    def _dict_assist(self, q: str, mapping: dict[str, str], keys: list[str], tl: str) -> str:
        """先用搜片词典精准替换已知中文热词，剩余未命中的中文片段再交给 GTX 翻译。"""
        tokens = re.split(r"[\s,，、/+]+", q.strip())
        out_parts: list[str] = []
        for tok in tokens:
            if not tok:
                continue
            if tok in mapping:
                out_parts.append(mapping[tok])
                continue
            # 尝试长词贪心切分，例如 "猫耳女仆" -> "catgirl maid"
            rem = tok
            pieces: list[str] = []
            matched_any = False
            while rem:
                found = False
                for k in keys:
                    if rem.startswith(k):
                        pieces.append(mapping[k])
                        rem = rem[len(k):]
                        found = True
                        matched_any = True
                        break
                if not found:
                    # 收集连续未命中片段
                    buf = rem[0]
                    rem = rem[1:]
                    while rem and not any(rem.startswith(k) for k in keys):
                        buf += rem[0]
                        rem = rem[1:]
                    if has_cjk(buf) or has_kana(buf):
                        pieces.append(self._gtx(buf, tl))
                    else:
                        pieces.append(buf)
            if matched_any:
                out_parts.append(" ".join(p for p in pieces if p))
            elif has_cjk(tok) or has_kana(tok):
                out_parts.append(self._gtx(tok, tl))
            else:
                out_parts.append(tok)
        res = re.sub(r"\s+", " ", " ".join(out_parts)).strip()
        return res or q

    def expand_query(self, q: str, enabled: bool = True) -> dict:
        """返回 {orig, en, ja, used}。非中文/番号/关闭翻译时直接透传原词。"""
        orig = (q or "").strip()
        if not orig or not enabled or is_jav_code(orig):
            return {"orig": orig, "en": orig, "ja": orig, "used": False}

        # 仅当包含中文或日文假名时才自动翻英文（纯英文/ID如 Ankilios / cosplay 不乱翻）
        if has_cjk(orig) or has_kana(orig):
            en = self._dict_assist(orig, ZH_EN_DICT, _DICT_KEYS_EN, "en")
            ja = self._dict_assist(orig, ZH_JA_DICT, _DICT_KEYS_JA, "ja") if has_cjk(orig) else orig
            used = (en.lower() != orig.lower()) or (ja.lower() != orig.lower())
            return {"orig": orig, "en": en, "ja": ja, "used": used}

        return {"orig": orig, "en": orig, "ja": orig, "used": False}

    def query_for_source(self, source_name: str, trans: dict) -> str:
        mode = SOURCE_LANG.get(source_name, "en")
        if mode == "orig":
            return trans["orig"]
        if mode == "ja":
            return trans["ja"]
        if mode == "e621":
            en = (trans["en"] or trans["orig"]).strip()
            # e621 用空格分隔多标签，最多保留前 2 个核心词避免空结果
            parts = [re.sub(r"[^A-Za-z0-9_:-]", "", p) for p in en.split() if p]
            parts = [p for p in parts if p]
            return " ".join(parts[:2]) if parts else en
        return trans["en"] or trans["orig"]
