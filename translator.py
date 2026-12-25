#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""搜索意图与词典扩展。只有手动翻译卡片时才调用 GTX。"""
from __future__ import annotations

import json
import re
import sys

sys.dont_write_bytecode = True

import threading
import time
import unicodedata

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
KANA_RE = re.compile(r"[\u3040-\u30ff]")
JAV_CODE_RE = re.compile(
    r"(?<![a-z0-9])(?!(?:part|vol|ep|scene|hd|uhd|full|top|video|vr|mp)[-_ ]?\d)"
    r"(?:FC2[-_\s]?PPV[-_\s]?\d{5,8}|[a-z]{2,6}[-_\s]?\d{2,6}|"
    r"\d{6}[-_]\d{2,3})(?![a-z0-9])",
    re.I | re.ASCII,
)


def normalize_code(code: str) -> str:
    return re.sub(r"[-_\s]", "", code).upper()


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

ORIGINAL_SOURCES = {"tg_jisou", "tg_web", "web_search", "missav", "netflav", "javhd", "javgg"}
_EN_WORDS = {word for phrase in ZH_EN_DICT.values() for word in phrase.split()}
_EN_WORDS.update({"cosplay", "porn", "video", "asian", "jav", "anime", "solo", "homemade", "hd"})
_DICT_PATTERN = re.compile("|".join(
    (r"(?<![a-z0-9_])" + re.escape(k) + r"(?![a-z0-9_])") if k.isascii() else re.escape(k)
    for k in sorted(ZH_EN_DICT, key=len, reverse=True)
), re.I | re.ASCII)


def is_jav_code(text: str) -> bool:
    return bool(JAV_CODE_RE.search(text or ""))


def _terms(text: str):
    """按词典拆分完整复合词。只命中部分的名字原样保留。"""
    for word in re.split(r"[\s,，、/+]+", text):
        if not word:
            continue
        matches = list(_DICT_PATTERN.finditer(word))
        if sum(len(m[0]) for m in matches) == len(word):
            for m in matches:
                yield m[0], ZH_EN_DICT[m[0].lower()]
        else:
            yield word, None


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

    def expand_query(self, q: str, enabled: bool = True) -> dict:
        orig = (q or "").strip()
        text = unicodedata.normalize("NFKC", orig)
        match = JAV_CODE_RE.search(text)
        code = match[0].upper() if match else ""
        extra = (text[:match.start()] + " " + text[match.end():]).strip() if match else text
        pairs = list(_terms(extra))
        names = [w for w, en in pairs if not en and (CJK_RE.search(w) or KANA_RE.search(w))]
        if not text:
            kind = "empty"
        elif code:
            kind = "jav_code"
        elif names or "@" in text:
            kind = "creator_zh"
        elif CJK_RE.search(text):
            kind = "general_zh"
        elif re.fullmatch(r"[a-zA-Z][\w.-]*", text) and text.casefold() not in _EN_WORDS:
            kind = "creator_en"
        else:
            kind = "general_en"

        # 一个概念只计一次，译词是同义候选，避免 black 单独命中黑丝。
        translate = enabled and bool(CJK_RE.search(text))
        groups = [[code]] if code else []
        for word, en in pairs:
            group = [word]
            if translate and en:
                group.append(en)
            if group not in groups:
                groups.append(group)
        en_query = " ".join(g[-1] for g in groups) if translate and not code else orig
        intent = {"type": kind, "code": code, "extra": extra if code else "",
                  "terms": groups, "names": names}
        return {"orig": orig, "en": en_query or orig, "used": bool(en_query and en_query != orig),
                "intent": intent}

    def query_for_source(self, source_name: str, trans: dict) -> str:
        intent = trans["intent"]
        if intent["code"]:
            return intent["code"]
        # 通用网页引擎会主动改写生僻英文 ID，要求逐字检索。
        if source_name == "web_search" and (intent["type"] == "creator_en" or trans["orig"].startswith("@")):
            return f'"{trans["orig"]}"'
        if source_name in ORIGINAL_SOURCES:
            return trans["orig"]
        en = trans["en"]
        if source_name == "e621" and en.isascii():
            return " ".join(en.split()[:2])
        return en
