#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prism 2.0 端到端自测脚本（支持通过环境变量 PRISM_PORT 指定端口，默认 8765）。"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

PORT = int(os.environ.get("PRISM_PORT") or 8765)
BASE = f"http://127.0.0.1:{PORT}"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def get(path, headers=None, method=None, data=None):
    req = urllib.request.Request(BASE + path, headers=headers or {}, method=method, data=data)
    try:
        with OPENER.open(req, timeout=120) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def get_json(path):
    st, _, body = get(path)
    return st, json.loads(body)


st, h = get_json("/health")
print("health:", st, h["ok"], "version:", h.get("version"), "sources:", h.get("source_count"), "curl_cffi:", h.get("curl_cffi"))
assert st == 200 and h["ok"]

st, sinfo = get_json("/api/sources")
print("categories:", [c["id"] for c in sinfo["categories"]], "tg_has_telethon:", sinfo["tg"]["has_telethon"])
assert st == 200 and len(sinfo["sources"]) >= 25

# 全源并发测试（q=cosplay）
all_names = ",".join(s["name"] for s in sinfo["sources"])
st, d1 = get_json("/api/search?q=cosplay&page=1&sort=mixed&sources=" + urllib.parse.quote(all_names))
print("all-sources cosplay:", st, "items:", len(d1["items"]), "elapsed_ms:", d1.get("elapsed_ms"), "errors:", d1["errors"])
cnt = Counter(i["source"] for i in d1["items"])
print("hit sources:", len(cnt), "/", len(sinfo["sources"]))
for src in sorted(s["name"] for s in sinfo["sources"]):
    items = [i for i in d1["items"] if i["source"] == src]
    with_thumb = sum(1 for i in items if i.get("thumb_proxy"))
    with_media = sum(1 for i in items if i.get("media_proxy"))
    with_tg = sum(1 for i in items if i.get("tg_url"))
    print(f"  {src:13s} n={len(items):3d} thumb={with_thumb:3d} media={with_media:3d} tg_url={with_tg:3d}")

# 中文 + 福利姬测试（q=Ankilios）
st, d_cn = get_json("/api/search?q=Ankilios&page=1&category=all")
print("Ankilios:", st, "items:", len(d_cn["items"]), "counts:", {k: v for k, v in d_cn.get("counts", {}).items() if v})

# Telegram 公开索引测试
st, d_tg = get_json("/api/search?q=cosplay&category=telegram")
print("telegram category:", st, "items:", len(d_tg["items"]), "errors:", d_tg["errors"])

# thumb proxy 测试（测 MissAV/Coomer/Pornhub 等）
for src in ("missav", "coomer", "erome", "pornhub"):
    it = next((i for i in d1["items"] if i["source"] == src and i.get("thumb_proxy")), None)
    if it:
        st_t, ht, bt = get(it["thumb_proxy"])
        print(f"thumb({src}):", st_t, ht.get("Content-Type"), "bytes:", len(bt))

# media proxy Range 测试
first_media = next((i for i in d1["items"] if i.get("media_proxy")), None)
if first_media:
    st_m, hm, bm = get(first_media["media_proxy"][0], headers={"Range": "bytes=0-2047"})
    print("media(range):", first_media["source"], "status:", st_m, "bytes:", len(bm))

# fav 往返测试
uid = d1["items"][0]["uid"]
st_post, _, _ = get("/api/fav/" + urllib.parse.quote(uid, safe=""), method="POST", data=b"")
_, _, b = get("/api/favs")
assert st_post == 200 and uid in {x["uid"] for x in json.loads(b)["items"]}
st_del, _, _ = get("/api/fav/" + urllib.parse.quote(uid, safe=""), method="DELETE")
_, _, b = get("/api/favs")
assert st_del == 200 and uid not in {x["uid"] for x in json.loads(b)["items"]}
print("fav round-trip: OK")

# offline index
st_off, doff = get_json("/api/search?q=cosplay&offline=1&sources=")
print("offline:", st_off, "items:", len(doff["items"]))

# index html
st_idx, _, body_idx = get("/")
assert st_idx == 200 and "PRISM 2.0" in body_idx.decode("utf-8", "replace")
print("index.html: OK", len(body_idx), "bytes")
print("ALL SELFTESTS PASSED")
