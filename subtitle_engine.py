#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prism 后端实时中文字幕引擎。

职责：
- 严格将 Whisper / HuggingFace / CTranslate2 模型缓存锁定到 D:\\项目\\prism-data\\models
- 自动发现 venv 内 nvidia CUDA 运行时 DLL（cublas / cudnn）以启用 RTX GPU 加速
- 通过本地 ffmpeg 从本机已签名代理拉取音频流（16kHz mono s16le PCM），低延迟分段识别
- 单例懒加载 WhisperModel（CUDA 优先，失败自动回退 CPU），内置 VAD 与日语/BGM 幻觉过滤
- 支持 DeepSeek / OpenAI / Ollama AI 批量口语化翻译，无 Key / 敏感词拒答 / 异常时无缝降级 Google GTX
- 按 (sid, lang) 维护内存 LRU 字幕缓存与已覆盖区间，支持进度条回拖秒出字幕
- SSE 流式推送（含 10s 心跳保活），客户端断开/异常时立即终止并回收 ffmpeg 子进程，零僵尸残留
"""
from __future__ import annotations

import atexit
import json
import os
import queue
import re
import shutil
import site
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

# --------------------------------------------------------------------------- #
# 严格 D 盘模型存储路径锁定（必须在导入 huggingface_hub / faster_whisper 前生效）
# --------------------------------------------------------------------------- #
MODELS_DIR = Path(r"D:\项目\prism-data\models")
MODELS_HUB_DIR = MODELS_DIR / "hub"
HF_MIRROR_ENDPOINT = "https://hf-mirror.com"
MODEL_PROGRESS_INTERVAL_SEC = 1.5

_USER_HF_ENDPOINT_EXPLICIT = bool(os.environ.get("HF_ENDPOINT", "").strip())

os.environ["HF_HOME"] = str(MODELS_DIR)
os.environ["HUGGINGFACE_HUB_CACHE"] = str(MODELS_HUB_DIR)
os.environ["HF_HUB_DISABLE_XET"] = "1"
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

_DLL_DIR_HANDLES: list[Any] = []
_CUDA_ENV_INIT = False
_CUDA_ENV_LOCK = threading.Lock()


def _register_cuda_dll_dirs() -> None:
    """将虚拟环境内的 nvidia CUDA/cuDNN bin 目录加入 Windows DLL 搜索路径。"""
    global _CUDA_ENV_INIT
    with _CUDA_ENV_LOCK:
        if _CUDA_ENV_INIT:
            return
        _CUDA_ENV_INIT = True
        if sys.platform != "win32":
            return
        candidates: list[Path] = []
        roots: list[Path] = [Path(sys.prefix) / "Lib" / "site-packages"]
        try:
            for sp in site.getsitepackages():
                p = Path(sp)
                if p not in roots:
                    roots.append(p)
        except Exception:
            pass
        for root in roots:
            nv_root = root / "nvidia"
            if not nv_root.is_dir():
                continue
            for sub in sorted(nv_root.iterdir()):
                bin_dir = sub / "bin"
                if bin_dir.is_dir():
                    candidates.append(bin_dir)
                lib_dir = sub / "lib"
                if lib_dir.is_dir():
                    candidates.append(lib_dir)
        cur_path = os.environ.get("PATH", "")
        added_path_parts: list[str] = []
        for d in candidates:
            s = str(d)
            if hasattr(os, "add_dll_directory"):
                try:
                    _DLL_DIR_HANDLES.append(os.add_dll_directory(s))
                except OSError:
                    pass
            if s.lower() not in cur_path.lower():
                added_path_parts.append(s)
        if added_path_parts:
            os.environ["PATH"] = os.pathsep.join(added_path_parts) + os.pathsep + cur_path


_register_cuda_dll_dirs()

# --------------------------------------------------------------------------- #
# 配置常量与校验
# --------------------------------------------------------------------------- #
DEFAULT_AI_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_AI_MODEL = "deepseek-chat"
DEFAULT_WHISPER_MODEL = "large-v3-turbo"
DEFAULT_SOURCE_LANG = "auto"
DEFAULT_TEST_SAMPLE = "今日は本当にありがとう、すごく楽しかったよ。"

VALID_PROVIDERS = ("auto", "deepseek", "openai", "ollama", "gtx")
VALID_WHISPER_MODELS = ("small", "medium", "large-v3-turbo")
VALID_SOURCE_LANGS = ("auto", "ja", "en", "ko")
VALID_MODES = ("zh", "bilingual")

MASKED_KEY = "********"

SUBTITLE_CONFIG_DEFAULTS: dict[str, Any] = {
    "subtitle_provider": "auto",
    "subtitle_ai_base_url": DEFAULT_AI_BASE_URL,
    "subtitle_ai_model": DEFAULT_AI_MODEL,
    "subtitle_ai_api_key": "",
    "subtitle_whisper_model": DEFAULT_WHISPER_MODEL,
    "subtitle_source_lang": DEFAULT_SOURCE_LANG,
}

SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2
BYTES_PER_SEC = SAMPLE_RATE * BYTES_PER_SAMPLE  # 32000 bytes/sec
FIRST_CHUNK_MIN_SEC = 4.0
FIRST_CHUNK_MAX_SEC = 6.5
NEXT_CHUNK_MIN_SEC = 8.0
NEXT_CHUNK_MAX_SEC = 12.0
SILENCE_WINDOW_SEC = 0.25
SILENCE_RMS_THRESHOLD = 0.008
EMPTY_CHUNK_RMS_THRESHOLD = 0.0025
VAD_FALLBACK_RMS_THRESHOLD = 0.012
HEARTBEAT_SEC = 10.0
CACHE_MAX_ENTRIES = 32

_VAD_PARAMETERS: dict[str, Any] = {
    "threshold": 0.30,
    "min_speech_duration_ms": 150,
    "min_silence_duration_ms": 300,
    "speech_pad_ms": 250,
}
_NO_SPEECH_THRESHOLD = 0.75

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def validate_base_url(url: str) -> str:
    """校验 AI 接口 Base URL：仅允许 http:// 或 https://，禁止控制字符与空白。"""
    u = (url or "").strip()
    if not u:
        raise ValueError("subtitle_ai_base_url 不能为空")
    if any(ord(c) <= 32 or ord(c) == 127 for c in u) or "\\" in u:
        raise ValueError("subtitle_ai_base_url 包含非法字符")
    p = urllib.parse.urlsplit(u)
    if p.scheme.lower() not in ("http", "https") or not p.hostname:
        raise ValueError("subtitle_ai_base_url 仅允许 http:// 或 https:// 地址")
    return u.rstrip("/")


def mask_subtitle_config(safe: dict) -> dict:
    """对 /api/config GET 响应中的 subtitle_ai_api_key 做脱敏处理并附带状态标志。"""
    raw_key = str(safe.get("subtitle_ai_api_key") or "").strip()
    is_set = bool(raw_key)
    safe["subtitle_ai_api_key"] = MASKED_KEY if is_set else ""
    safe["subtitle_ai_api_key_set"] = is_set
    return safe


def apply_subtitle_config(cfg: dict, body: dict) -> None:
    """将 /api/config POST 请求体中的字幕字段校验并原子写回 cfg（原地更新）。"""
    updates: dict[str, Any] = {}
    if "subtitle_provider" in body:
        prov = str(body["subtitle_provider"] or "auto").strip().lower()
        if prov not in VALID_PROVIDERS:
            raise ValueError(f"不支持的 subtitle_provider: {prov}")
        updates["subtitle_provider"] = prov
    if "subtitle_ai_base_url" in body:
        raw_url = str(body["subtitle_ai_base_url"] or "").strip()
        updates["subtitle_ai_base_url"] = validate_base_url(raw_url) if raw_url else DEFAULT_AI_BASE_URL
    if "subtitle_ai_model" in body:
        model = str(body["subtitle_ai_model"] or "").strip()
        if len(model) > 128:
            raise ValueError("subtitle_ai_model 过长")
        updates["subtitle_ai_model"] = model or DEFAULT_AI_MODEL
    if "subtitle_ai_api_key" in body:
        raw_key = str(body["subtitle_ai_api_key"] if body["subtitle_ai_api_key"] is not None else "").strip()
        if raw_key == MASKED_KEY:
            pass  # 脱敏占位符，保持原 Key 不变
        elif raw_key == "":
            updates["subtitle_ai_api_key"] = ""
        else:
            updates["subtitle_ai_api_key"] = raw_key
    if "subtitle_whisper_model" in body:
        wm = str(body["subtitle_whisper_model"] or DEFAULT_WHISPER_MODEL).strip()
        if wm not in VALID_WHISPER_MODELS:
            raise ValueError(f"不支持的 subtitle_whisper_model: {wm}")
        updates["subtitle_whisper_model"] = wm
    if "subtitle_source_lang" in body:
        lang = str(body["subtitle_source_lang"] or DEFAULT_SOURCE_LANG).strip().lower()
        if lang not in VALID_SOURCE_LANGS:
            raise ValueError(f"不支持的 subtitle_source_lang: {lang}")
        updates["subtitle_source_lang"] = lang
    cfg.update(updates)


# --------------------------------------------------------------------------- #
# 外部工具与依赖探测
# --------------------------------------------------------------------------- #
def find_ffmpeg() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    if sys.platform == "win32":
        candidates = [
            Path.home() / "AppData/Local/Microsoft/WinGet/Links/ffmpeg.exe",
            Path(r"C:\Program Files\ffmpeg\bin\ffmpeg.exe"),
            Path(r"D:\ffmpeg\bin\ffmpeg.exe"),
        ]
        for p in candidates:
            if p.is_file():
                return str(p)
    return None


def _check_whisper_installed() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def _check_cuda_available() -> bool:
    _register_cuda_dll_dirs()
    try:
        import ctranslate2
        return int(ctranslate2.get_cuda_device_count()) > 0
    except Exception:
        return False


def _model_repo_id(model_name: str) -> str:
    try:
        from faster_whisper.utils import _MODELS
        if model_name in _MODELS:
            return _MODELS[model_name]
    except Exception:
        pass
    fallback = {
        "tiny": "Systran/faster-whisper-tiny",
        "base": "Systran/faster-whisper-base",
        "small": "Systran/faster-whisper-small",
        "medium": "Systran/faster-whisper-medium",
        "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    }
    return fallback.get(model_name, model_name)


def is_model_cached(model_name: str) -> bool:
    """离线检查指定 Whisper 模型权重是否已缓存在 D:\\项目\\prism-data\\models 下。"""
    if not MODELS_DIR.is_dir():
        return False
    direct = MODELS_DIR / model_name / "model.bin"
    if direct.is_file():
        return True
    repo_id = _model_repo_id(model_name)
    folder = f"models--{repo_id.replace('/', '--')}"
    for base in (MODELS_DIR, MODELS_HUB_DIR):
        snap_root = base / folder / "snapshots"
        if snap_root.is_dir():
            for snap in snap_root.iterdir():
                if (snap / "model.bin").is_file():
                    return True
    return False


def _model_cache_dirs(model_name: str) -> list[Path]:
    """返回指定 Whisper 模型在 D:\\项目\\prism-data\\models 下可能对应的缓存目录。"""
    dirs: list[Path] = []
    direct = MODELS_DIR / model_name
    if direct.is_dir():
        dirs.append(direct)
    repo_id = _model_repo_id(model_name)
    folder = f"models--{repo_id.replace('/', '--')}"
    for base in (MODELS_DIR, MODELS_HUB_DIR):
        cand = base / folder
        if cand.is_dir() and cand not in dirs:
            dirs.append(cand)
    return dirs


def _model_downloaded_bytes(model_name: str) -> int:
    """统计指定模型缓存目录（含 blobs/*.incomplete）已落盘总字节数，跳过符号链接并去重硬链接。"""
    total = 0
    seen_inodes: set[tuple[int, int]] = set()
    stack = list(_model_cache_dirs(model_name))
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            if st.st_ino:
                                key = (st.st_dev, st.st_ino)
                                if key in seen_inodes:
                                    continue
                                seen_inodes.add(key)
                            total += int(st.st_size)
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def _apply_hf_endpoint(endpoint: str) -> None:
    """切换 HF_ENDPOINT 并同步刷新已导入的 huggingface_hub.constants。"""
    ep = endpoint.rstrip("/")
    os.environ["HF_ENDPOINT"] = ep
    try:
        import huggingface_hub.constants as hf_constants

        hf_constants.ENDPOINT = ep
        hf_constants.HUGGINGFACE_CO_URL_TEMPLATE = ep + "/{repo_id}/resolve/{revision}/{filename}"
        if hasattr(hf_constants, "HF_URL_HOSTS"):
            host = urllib.parse.urlsplit(ep).hostname
            if host and host not in hf_constants.HF_URL_HOSTS:
                hf_constants.HF_URL_HOSTS = frozenset((*hf_constants.HF_URL_HOSTS, host))
    except Exception:
        pass


_NETWORK_ERR_KEYWORDS = (
    "timeout",
    "timed out",
    "connection",
    "network",
    "ssl",
    "tls",
    "unexpected eof",
    "ssleoferror",
    "reset",
    "refused",
    "unreachable",
    "dns",
    "name or service",
    "getaddrinfo",
    "remoteprotocolerror",
    "readerror",
    "connecterror",
    "httpstatuserror",
    "hfhubhttperror",
    "transport",
    "localentrynotfound",
    "502",
    "503",
    "504",
    "429",
)


def _is_network_error(exc: Exception) -> bool:
    """判断模型加载异常是否属于网络/超时/远端连接失败。"""
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, (TimeoutError, ConnectionError, urllib.error.URLError)):
            return True
        cls_name = type(cur).__name__.lower()
        if isinstance(cur, OSError) and not isinstance(cur, (FileNotFoundError, PermissionError, IsADirectoryError)):
            if any(k in cls_name for k in ("gaierror", "ssl", "timeout", "connect")):
                return True
        if any(k in cls_name for k in _NETWORK_ERR_KEYWORDS):
            return True
        msg = str(cur).lower()
        if any(k in msg for k in _NETWORK_ERR_KEYWORDS):
            return True
        cur = cur.__cause__ or cur.__context__
    return False


def _infer_ai_provider_name(provider: str, base_url: str) -> str:
    if provider in ("deepseek", "openai", "ollama"):
        return provider
    low = (base_url or "").lower()
    if "deepseek" in low:
        return "deepseek"
    if "11434" in low or "ollama" in low:
        return "ollama"
    return "openai"


def _resolve_translator_plan(
    provider: str,
    base_url: str,
    model: str,
    api_key: str,
) -> tuple[bool, str, str, str, str, bool]:
    """解析翻译执行方案。

    返回 (use_ai, provider_name, effective_base_url, effective_model, api_key, key_missing_fallback)
    """
    prov = (provider or "auto").strip().lower()
    if prov not in VALID_PROVIDERS:
        prov = "auto"
    key = (api_key or "").strip()
    url = (base_url or "").strip()
    mdl = (model or "").strip()

    if prov == "gtx":
        return False, "gtx", "", "", "", False

    if prov == "ollama":
        eff_url = validate_base_url(url or "http://127.0.0.1:11434/v1")
        return True, "ollama", eff_url, mdl or "qwen2.5:7b", key, False

    if prov == "auto":
        if not key:
            return False, "gtx", "", "", "", False
        eff_url = validate_base_url(url or DEFAULT_AI_BASE_URL)
        ai_name = _infer_ai_provider_name("auto", eff_url)
        return True, ai_name, eff_url, mdl or DEFAULT_AI_MODEL, key, False

    # explicit deepseek / openai
    default_url = DEFAULT_AI_BASE_URL if prov == "deepseek" else "https://api.openai.com/v1"
    default_mdl = DEFAULT_AI_MODEL if prov == "deepseek" else "gpt-4o-mini"
    eff_url = validate_base_url(url or default_url)
    if not key:
        return False, "gtx", eff_url, mdl or default_mdl, "", True
    return True, prov, eff_url, mdl or default_mdl, key, False


# --------------------------------------------------------------------------- #
# ffmpeg 子进程追踪与零残留回收
# --------------------------------------------------------------------------- #
_ACTIVE_PROCS_LOCK = threading.Lock()
_ACTIVE_PROCS: set[subprocess.Popen] = set()


def _track_proc(proc: subprocess.Popen) -> None:
    with _ACTIVE_PROCS_LOCK:
        _ACTIVE_PROCS.add(proc)


def _terminate_proc(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    try:
        if proc.stdin:
            try:
                proc.stdin.close()
            except Exception:
                pass
        if proc.stdout:
            try:
                proc.stdout.close()
            except Exception:
                pass
        if proc.stderr:
            try:
                proc.stderr.close()
            except Exception:
                pass
        if proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=2.0)
                except Exception:
                    pass
        else:
            try:
                proc.wait(timeout=0.5)
            except Exception:
                pass
    finally:
        with _ACTIVE_PROCS_LOCK:
            _ACTIVE_PROCS.discard(proc)


def _cleanup_all_ffmpeg() -> None:
    with _ACTIVE_PROCS_LOCK:
        procs = list(_ACTIVE_PROCS)
    for p in procs:
        _terminate_proc(p)


atexit.register(_cleanup_all_ffmpeg)


def _build_ffmpeg_env() -> dict[str, str]:
    env = os.environ.copy()
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env.pop(k, None)
    env["NO_PROXY"] = "127.0.0.1,localhost,::1"
    env["no_proxy"] = "127.0.0.1,localhost,::1"
    return env


_FFMPEG_CAPS_LOCK = threading.Lock()
_FFMPEG_CAPS_CACHE: dict[str, dict[str, bool]] = {}

_SAFE_HLS_SEG_EXTS = (
    ".ts",
    ".m4s",
    ".mp4",
    ".m4a",
    ".aac",
    ".ac3",
    ".eac3",
    ".mp3",
    ".mpeg",
    ".mpegts",
    ".fmp4",
    ".cmfa",
    ".cmfv",
)
_HLS_URI_ATTR_RE = re.compile(r'URI="([^"]*)"')
_HLS_BANDWIDTH_RE = re.compile(r"BANDWIDTH=(\d+)")


def _has_ffmpeg_opt(help_text: str, opt_name: str) -> bool:
    return bool(re.search(rf"(?:^|\s){re.escape(opt_name)}(?:\s|$)", help_text))


def _probe_ffmpeg_caps(ffmpeg_bin: str) -> dict[str, bool]:
    """动态探测当前 ffmpeg 支持的 HLS/HTTP 关键参数并按路径缓存。"""
    with _FFMPEG_CAPS_LOCK:
        cached = _FFMPEG_CAPS_CACHE.get(ffmpeg_bin)
        if cached is not None:
            return dict(cached)

    caps: dict[str, bool] = {
        "allowed_extensions": False,
        "allowed_segment_extensions": False,
        "extension_picky": False,
        "http_persistent": False,
        "seg_max_retry": False,
        "protocol_whitelist": False,
        "reconnect": False,
        "reconnect_streamed": False,
        "reconnect_delay_max": False,
    }
    run_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": 5.0,
        "env": _build_ffmpeg_env(),
    }
    if sys.platform == "win32":
        run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    probed_any = False
    try:
        r_hls = subprocess.run([ffmpeg_bin, "-hide_banner", "-h", "demuxer=hls"], **run_kwargs)
        out_hls = r_hls.stdout or ""
        probed_any = True
        for key in (
            "allowed_extensions",
            "allowed_segment_extensions",
            "extension_picky",
            "http_persistent",
            "seg_max_retry",
        ):
            caps[key] = _has_ffmpeg_opt(out_hls, f"-{key}")
    except Exception:
        pass

    try:
        r_http = subprocess.run([ffmpeg_bin, "-hide_banner", "-h", "protocol=http"], **run_kwargs)
        out_http = r_http.stdout or ""
        probed_any = True
        for key in ("reconnect", "reconnect_streamed", "reconnect_delay_max"):
            caps[key] = _has_ffmpeg_opt(out_http, f"-{key}")
    except Exception:
        pass

    try:
        r_full = subprocess.run([ffmpeg_bin, "-hide_banner", "-h", "full"], **run_kwargs)
        out_full = r_full.stdout or ""
        probed_any = True
        caps["protocol_whitelist"] = _has_ffmpeg_opt(out_full, "-protocol_whitelist")
    except Exception:
        pass

    if probed_any:
        with _FFMPEG_CAPS_LOCK:
            _FFMPEG_CAPS_CACHE[ffmpeg_bin] = dict(caps)
    return caps


def _is_hls_source(input_source: str) -> bool:
    parsed = urllib.parse.urlsplit(input_source)
    path_low = (parsed.path or "").lower().rstrip("/")
    if path_low.endswith((".m3u8", ".m3u", "/hls")):
        return True
    if parsed.query:
        qs = urllib.parse.parse_qs(parsed.query)
        for u in qs.get("u", []):
            u_path = urllib.parse.urlsplit(u).path.lower().rstrip("/")
            if u_path.endswith((".m3u8", ".m3u")):
                return True
    return False


def _fetch_local_playlist_text(url: str, timeout: float = 10.0) -> str:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers={"User-Agent": "Prism-Subtitles/1.0"})
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read(8 * 1024 * 1024)
    return raw.decode("utf-8", "replace")


def _normalize_proxy_seg_url(abs_url: str, fallback_ext: str) -> str:
    """为本机代理 /api/stream/seg 上带伪装后缀（如 .jpeg/.png）或无后缀分片补全真实媒体后缀，
    避免 ffmpeg hls demuxer 按 URL 尾缀误判为 image2 解复用器。"""
    parsed = urllib.parse.urlsplit(abs_url)
    if "/api/stream/seg" not in (parsed.path or "").lower():
        return abs_url
    if abs_url.lower().endswith(_SAFE_HLS_SEG_EXTS):
        return abs_url
    sep = "&" if "?" in abs_url else "?"
    return f"{abs_url}{sep}_f={fallback_ext}"


def _prepare_hls_playlist_for_pipe(input_source: str, timeout: float = 10.0) -> bytes | None:
    """预抓取本机回环 HLS VOD 清单：
    - 主清单自动优选独立音轨或最低码率流（仅提取 16kHz 语音，显著提速）
    - 将相对路径绝对化，并消除 .jpeg/.png 等伪装分片后缀导致的 ffmpeg image2 误判
    若为直播流或预抓取失败则返回 None，交由 ffmpeg 直连原 URL。"""
    try:
        parsed = urllib.parse.urlsplit(input_source)
        if parsed.scheme.lower() not in ("http", "https"):
            return None
        if (parsed.hostname or "").lower() not in _LOOPBACK_HOSTS:
            return None

        cur_url = input_source
        text = _fetch_local_playlist_text(cur_url, timeout=timeout).lstrip("\ufeff")
        if not text.startswith("#EXTM3U"):
            return None

        # 最多展开 2 层主清单，定位到具体媒体分片清单
        for _ in range(2):
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            if not any(ln.startswith("#EXT-X-STREAM-INF:") for ln in lines):
                break

            # 1) 若存在独立 AUDIO 轨道 URI，直接抓取纯音轨清单
            audio_uri = ""
            audio_default_uri = ""
            for ln in lines:
                if ln.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in ln:
                    m_uri = _HLS_URI_ATTR_RE.search(ln)
                    if m_uri and m_uri.group(1):
                        if not audio_uri:
                            audio_uri = m_uri.group(1)
                        if "DEFAULT=YES" in ln and not audio_default_uri:
                            audio_default_uri = m_uri.group(1)

            chosen_uri = audio_default_uri or audio_uri
            if not chosen_uri:
                # 2) 无独立音轨时，按最低码率挑选子流以加速音频拉取
                variants: list[tuple[int, str]] = []
                pending_bw: int | None = None
                for ln in lines:
                    if ln.startswith("#EXT-X-STREAM-INF:"):
                        m_bw = _HLS_BANDWIDTH_RE.search(ln)
                        pending_bw = int(m_bw.group(1)) if m_bw else 10**12
                    elif not ln.startswith("#") and pending_bw is not None:
                        variants.append((pending_bw, ln))
                        pending_bw = None
                if not variants:
                    break
                variants.sort(key=lambda item: item[0])
                chosen_uri = variants[0][1]

            cur_url = urllib.parse.urljoin(cur_url, chosen_uri)
            text = _fetch_local_playlist_text(cur_url, timeout=timeout).lstrip("\ufeff")
            if not text.startswith("#EXTM3U"):
                return None

        lines = [ln.strip() for ln in text.splitlines()]
        has_extinf = any(ln.startswith("#EXTINF:") for ln in lines)
        is_vod = any(
            ln == "#EXT-X-ENDLIST" or ln.startswith("#EXT-X-PLAYLIST-TYPE:VOD")
            for ln in lines
        )
        if not has_extinf or not is_vod:
            return None

        is_fmp4 = any(ln.startswith("#EXT-X-MAP:") for ln in lines)
        seg_ext = ".m4s" if is_fmp4 else ".ts"

        out_lines: list[str] = []
        for ln in lines:
            if not ln:
                continue
            if ln.startswith("#"):
                if 'URI="' in ln:
                    is_map = ln.startswith("#EXT-X-MAP:")

                    def _rewrite_attr(match: re.Match[str], _is_map: bool = is_map) -> str:
                        raw_u = match.group(1)
                        if not raw_u or raw_u.lower().startswith("data:"):
                            return match.group(0)
                        abs_u = urllib.parse.urljoin(cur_url, raw_u)
                        if _is_map:
                            abs_u = _normalize_proxy_seg_url(abs_u, ".mp4")
                        return f'URI="{abs_u}"'

                    ln = _HLS_URI_ATTR_RE.sub(_rewrite_attr, ln)
                out_lines.append(ln)
            else:
                abs_u = urllib.parse.urljoin(cur_url, ln)
                out_lines.append(_normalize_proxy_seg_url(abs_u, seg_ext))

        return ("\n".join(out_lines) + "\n").encode("utf-8")
    except Exception:
        return None


def _feed_stdin_bytes(pipe: Any, data: bytes) -> None:
    try:
        pipe.write(data)
    except Exception:
        pass
    finally:
        try:
            pipe.close()
        except Exception:
            pass


class _StderrTailDrainer:
    """后台持续消费 ffmpeg stderr，防止 Windows 管道写满死锁并保留尾部错误摘要。"""

    def __init__(self, pipe: Any, max_bytes: int = 8192) -> None:
        self._pipe = pipe
        self._max_bytes = max_bytes
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        if pipe is not None:
            self._thread = threading.Thread(
                target=self._drain,
                name="prism-ffmpeg-stderr",
                daemon=True,
            )
            self._thread.start()

    def _drain(self) -> None:
        try:
            while True:
                chunk = self._pipe.read(4096)
                if not chunk:
                    break
                with self._lock:
                    self._buf.extend(chunk)
                    if len(self._buf) > self._max_bytes:
                        del self._buf[:-self._max_bytes]
        except Exception:
            pass

    def summary(self, timeout: float = 1.0, max_chars: int = 360) -> str:
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        with self._lock:
            raw = bytes(self._buf)
        text = raw.decode("utf-8", "replace").strip()
        if not text:
            return ""
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        tail = " | ".join(lines[-4:])
        if len(tail) > max_chars:
            tail = "..." + tail[-(max_chars - 3):]
        return tail


def _spawn_ffmpeg(ffmpeg_bin: str, input_source: str, start_sec: float = 0.0) -> subprocess.Popen:
    is_http = input_source.lower().startswith(("http://", "https://"))
    is_hls = _is_hls_source(input_source)
    caps = _probe_ffmpeg_caps(ffmpeg_bin)

    playlist_bytes: bytes | None = None
    if is_http and is_hls:
        playlist_bytes = _prepare_hls_playlist_for_pipe(input_source)

    use_pipe_playlist = playlist_bytes is not None
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
    ]
    if not use_pipe_playlist:
        cmd.append("-nostdin")

    if caps.get("protocol_whitelist") and (is_hls or use_pipe_playlist):
        cmd += ["-protocol_whitelist", "pipe,file,http,https,tcp,tls,crypto,data"]

    if is_hls:
        if caps.get("allowed_extensions"):
            cmd += ["-allowed_extensions", "ALL"]
        if caps.get("allowed_segment_extensions"):
            cmd += ["-allowed_segment_extensions", "ALL"]
        if caps.get("extension_picky"):
            cmd += ["-extension_picky", "0"]
        if caps.get("http_persistent"):
            cmd += ["-http_persistent", "0"]
        if caps.get("seg_max_retry"):
            cmd += ["-seg_max_retry", "2"]

    # 注意：-reconnect 属于 http 协议参数，仅在直连 HTTP URL（非 pipe:0）时传入
    if is_http and not use_pipe_playlist:
        if caps.get("reconnect"):
            cmd += ["-reconnect", "1"]
        if caps.get("reconnect_streamed"):
            cmd += ["-reconnect_streamed", "1"]
        if caps.get("reconnect_delay_max"):
            cmd += ["-reconnect_delay_max", "3"]

    if use_pipe_playlist:
        cmd += ["-f", "hls"]

    if start_sec > 0.05:
        cmd += ["-ss", f"{start_sec:.3f}"]

    cmd += [
        "-i",
        "pipe:0" if use_pipe_playlist else input_source,
        "-vn",
        "-sn",
        "-dn",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "-f",
        "s16le",
        "-acodec",
        "pcm_s16le",
        "pipe:1",
    ]
    kwargs: dict[str, Any] = {
        "stdin": subprocess.PIPE if use_pipe_playlist else subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "env": _build_ffmpeg_env(),
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.Popen(cmd, **kwargs)
    _track_proc(proc)
    if use_pipe_playlist and proc.stdin is not None and playlist_bytes is not None:
        threading.Thread(
            target=_feed_stdin_bytes,
            args=(proc.stdin, playlist_bytes),
            name="prism-ffmpeg-m3u8",
            daemon=True,
        ).start()
    return proc


# --------------------------------------------------------------------------- #
# 日语 / BGM 幻觉过滤器
# --------------------------------------------------------------------------- #
_HALLUCINATION_EXACT = {
    "ご視聴ありがとうございました",
    "ご視聴ありがとう",
    "ご視聴いただきありがとうございます",
    "ご視聴いただきありがとうございました",
    "最後までご視聴いただきありがとうございました",
    "最後までご視聴ありがとうございました",
    "ご覧いただきありがとうございました",
    "チャンネル登録お願いします",
    "チャンネル登録よろしくお願いします",
    "チャンネル登録と高評価お願いします",
    "チャンネル登録高評価よろしくお願いします",
    "チャンネル登録",
    "高評価お願いします",
    "字幕",
    "字幕制作",
    "日本語字幕",
    "翻訳字幕",
    "おやすみなさい",
    "お疲れ様でした",
    "また次の動画でお会いしましょう",
    "次の動画でお会いしましょう",
    "谢谢观看",
    "感谢观看",
    "请订阅",
    "订阅频道",
    "字幕组",
    "字幕由",
    "thanks for watching",
    "thank you for watching",
    "please subscribe",
    "subscribe",
    "amara org",
    "subtitles by",
    "mbc 뉴스",
    "시청해주셔서 감사합니다",
    "구독과 좋아요",
}

_HALLUCINATION_SUBSTR = (
    "ご視聴ありがとう",
    "チャンネル登録",
    "高評価お願い",
    "字幕制作",
    "字幕组",
    "amara.org",
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
    "시청해주셔서 감사",
)

_VAD_FALLBACK_FILLER_EXACT = {
    "thankyou",
    "thanks",
    "bye",
    "byebye",
    "goodbye",
    "you",
    "yeah",
    "yes",
    "no",
    "oh",
    "ah",
    "uh",
    "um",
    "hmm",
    "music",
    "applause",
    "laughter",
    "sigh",
    "ありがとう",
    "ありがとうございました",
    "お疲れ様",
}

_PUNCT_STRIP_RE = re.compile(r"[\s\W_♪♫♬★☆・、。！？!?.,:;'\"「」『』（）()\[\]…ー～~]+", re.UNICODE)
_REPEAT_UNIT_RE = re.compile(r"^(.{1,6}?)\1{3,}$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_HANGUL_RE = re.compile(r"[\uac00-\ud7af]")


def _norm_hallucination_key(text: str) -> str:
    s = unicodedata.normalize("NFKC", text or "").strip().lower()
    return _PUNCT_STRIP_RE.sub("", s)


class HallucinationFilter:
    """过滤 Whisper 静音/BGM 幻觉与连续重复短句。"""

    def __init__(self) -> None:
        self._last_key = ""
        self._repeat_count = 0

    def accept(self, text: str, no_speech_prob: float = 0.0, avg_logprob: float = 0.0) -> bool:
        cleaned = (text or "").strip()
        if not cleaned:
            return False
        norm = _norm_hallucination_key(cleaned)
        if not norm:
            return False
        low = unicodedata.normalize("NFKC", cleaned).lower()
        if norm in _HALLUCINATION_EXACT:
            return False
        if any(sub in low for sub in _HALLUCINATION_SUBSTR):
            return False
        if (len(norm) <= 10 and "字幕" in cleaned and (
                norm.startswith("字幕") or norm.endswith("字幕") or "字幕提供" in cleaned or "字幕翻译" in cleaned)):
            return False
        if no_speech_prob > 0.78 and len(norm) <= 12:
            return False
        if avg_logprob < -1.35 and len(norm) <= 10:
            return False
        if _REPEAT_UNIT_RE.match(norm):
            return False
        # 连续重复短句抑制：同一短句连续出现超过 2 次视为幻觉
        if norm == self._last_key:
            self._repeat_count += 1
            if len(norm) <= 14 and self._repeat_count >= 2:
                return False
            if self._repeat_count >= 3:
                return False
        else:
            self._last_key = norm
            self._repeat_count = 1
        return True


def _is_already_zh(text: str, lang: str) -> bool:
    if not text:
        return True
    if _KANA_RE.search(text) or _HANGUL_RE.search(text):
        return False
    if lang == "zh" and _CJK_RE.search(text):
        return True
    return False


# --------------------------------------------------------------------------- #
# 翻译层：AI (DeepSeek / OpenAI / Ollama) + 无缝降级 Google GTX
# --------------------------------------------------------------------------- #
_SYSTEM_PROMPT = (
    "你是专业的影视剧与视频口语字幕翻译助手。请将用户给出的带编号外语台词准确、自然、简明地翻译成简体中文。\n"
    "要求：\n"
    "1. 严格保留每一行的编号格式 `[1] 译文`，行数与输入完全一致，不要增删行。\n"
    "2. 翻译贴合口语语境、简洁流畅，直接输出翻译结果，不要附加任何解释、注释或多余前后缀。"
)

_REFUSAL_PATTERNS = (
    "我无法翻译",
    "抱歉，我无法",
    "无法协助",
    "无法提供",
    "违反相关规定",
    "内容安全",
    "敏感内容",
    "不适当的内容",
    "i cannot translate",
    "i can't translate",
    "i'm sorry, i cannot",
    "i cannot assist",
    "cannot fulfill",
    "content policy",
    "inappropriate content",
)

_NUMBERED_LINE_RE = re.compile(r"^\s*\[?(\d+)\]?\s*[.)）：:\-]\s*(.+?)\s*$")
_BRACKET_LINE_RE = re.compile(r"^\s*\[(\d+)\]\s*(.+?)\s*$")


class _AITranslationError(Exception):
    """AI 翻译失败（超时/鉴权/限流/敏感词拒答/格式错乱），用于触发 GTX 无缝降级。"""


def _http_post_json(
    url: str,
    payload: dict,
    headers: dict[str, str],
    proxy: str | None,
    timeout: float = 20.0,
) -> tuple[int, str]:
    """向 AI 接口发送 POST JSON；回环地址直连不走代理，返回 (status_code, body_text)。"""
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    use_proxy = None if host in _LOOPBACK_HOSTS else proxy
    proxies = {"http": use_proxy, "https": use_proxy} if use_proxy else {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        "User-Agent": "Prism-Subtitles/1.0",
        **headers,
    }
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read()
            return int(resp.status), raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            body = str(exc)
        return int(exc.code), body


def _parse_numbered_translations(content: str, expected_count: int) -> list[str] | None:
    text = (content or "").strip()
    if not text:
        return None
    low = text.lower()
    if any(pat in low for pat in _REFUSAL_PATTERNS):
        return None
    # 去掉可能的 markdown 代码块包裹
    if text.startswith("```"):
        lines_raw = [ln for ln in text.splitlines() if not ln.strip().startswith("```")]
        text = "\n".join(lines_raw).strip()
    mapped: dict[int, str] = {}
    non_empty_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        non_empty_lines.append(line)
        m = _BRACKET_LINE_RE.match(line) or _NUMBERED_LINE_RE.match(line)
        if m:
            idx = int(m.group(1))
            val = m.group(2).strip()
            if 1 <= idx <= expected_count and val:
                mapped[idx] = val
    if len(mapped) == expected_count:
        return [mapped[i] for i in range(1, expected_count + 1)]
    if expected_count == 1 and len(non_empty_lines) == 1:
        cleaned = re.sub(r"^\[?1\]?\s*[.)）：:\-]?\s*", "", non_empty_lines[0]).strip()
        if cleaned:
            return [cleaned]
    if len(non_empty_lines) == expected_count:
        out = []
        for ln in non_empty_lines:
            val = re.sub(r"^\[?\d+\]?\s*[.)）：:\-]?\s*", "", ln).strip()
            if not val:
                return None
            out.append(val)
        return out
    return None


def _translate_batch_ai(
    texts: list[str],
    base_url: str,
    model: str,
    api_key: str,
    proxy: str | None,
    timeout: float = 20.0,
) -> list[str]:
    endpoint = base_url.rstrip("/") + "/chat/completions"
    user_content = "\n".join(f"[{i}] {t}" for i, t in enumerate(texts, 1))
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.2,
        "stream": False,
    }
    try:
        status, body = _http_post_json(endpoint, payload, headers, proxy, timeout=timeout)
    except Exception as exc:
        raise _AITranslationError(f"请求失败: {type(exc).__name__}") from exc

    if status in (400, 422):
        raise _AITranslationError(f"AI 拒绝或参数错误 (HTTP {status})")
    if status == 401:
        raise _AITranslationError("AI API Key 无效 (HTTP 401)")
    if status == 429:
        raise _AITranslationError("AI 接口限流 (HTTP 429)")
    if status >= 500 or status >= 400:
        raise _AITranslationError(f"AI 服务异常 (HTTP {status})")

    try:
        data = json.loads(body)
    except Exception as exc:
        raise _AITranslationError("AI 返回非 JSON 响应") from exc

    choices = data.get("choices") or []
    if not choices:
        raise _AITranslationError("AI 返回为空")
    choice = choices[0] or {}
    if str(choice.get("finish_reason") or "").lower() in ("content_filter", "safety"):
        raise _AITranslationError("AI 触发内容过滤")
    msg = choice.get("message") or {}
    content = str(msg.get("content") or "").strip()
    parsed = _parse_numbered_translations(content, len(texts))
    if not parsed:
        raise _AITranslationError("AI 拒答或输出格式不匹配")
    return parsed


def _gtx_request(http, text: str, sl: str = "auto", tl: str = "zh-CN", timeout: float = 8.0) -> str:
    raw = http.get_text(
        "https://translate.googleapis.com/translate_a/single",
        params={"client": "gtx", "sl": sl or "auto", "tl": tl, "dt": "t", "q": text},
        timeout=timeout,
    )
    data = json.loads(raw)
    return "".join(seg[0] for seg in (data[0] or []) if seg and seg[0]).strip()


def _translate_batch_gtx(
    texts: list[str],
    http_getter: Callable[[], Any],
    sl: str = "auto",
    tl: str = "zh-CN",
) -> list[str]:
    if not texts:
        return []
    http = http_getter()
    if len(texts) == 1:
        out = _gtx_request(http, texts[0], sl=sl, tl=tl)
        return [re.sub(r"\s+", " ", out).strip() or texts[0]]

    # 优先单次批量请求（换行拼接），若返回行数不一致则逐条回退
    joined = "\n".join(t.replace("\n", " ").strip() for t in texts)
    if len(joined) <= 1800:
        try:
            merged = _gtx_request(http, joined, sl=sl, tl=tl)
            parts = [re.sub(r"\s+", " ", ln).strip() for ln in merged.splitlines() if ln.strip()]
            if len(parts) == len(texts):
                return parts
        except Exception:
            pass

    results: list[str] = []
    last_err: Exception | None = None
    for t in texts:
        try:
            tr = _gtx_request(http, t, sl=sl, tl=tl)
            results.append(re.sub(r"\s+", " ", tr).strip() or t)
        except Exception as exc:
            last_err = exc
            results.append(t)
    if last_err is not None and results == texts:
        raise last_err
    return results


# --------------------------------------------------------------------------- #
# 内存 LRU 字幕缓存（按 (sid, lang) 缓存已生成字幕与覆盖时间区间）
# --------------------------------------------------------------------------- #
class _SubtitleCacheEntry:
    def __init__(self) -> None:
        self.cues: list[dict] = []
        self.cue_keys: set[tuple[int, int, str]] = set()
        self.intervals: list[list[float]] = []  # 已合并的有序时间区间 [[start, end], ...]
        self.eof: bool = False
        self.updated_at: float = time.monotonic()

    def add_cue(self, cue: dict) -> bool:
        key = (round(cue["start"] * 10), round(cue["end"] * 10), cue["orig"])
        if key in self.cue_keys:
            return False
        self.cue_keys.add(key)
        self.cues.append(cue)
        self.cues.sort(key=lambda c: (c["start"], c["end"]))
        self.updated_at = time.monotonic()
        return True

    def add_interval(self, start: float, end: float) -> None:
        if end <= start:
            return
        self.intervals.append([start, end])
        self.intervals.sort(key=lambda iv: iv[0])
        merged: list[list[float]] = []
        for iv in self.intervals:
            if not merged or iv[0] > merged[-1][1] + 0.5:
                merged.append(iv)
            else:
                merged[-1][1] = max(merged[-1][1], iv[1])
        self.intervals = merged
        self.updated_at = time.monotonic()

    def covered_until(self, t: float) -> float:
        """如果 t 落在某个已覆盖区间内，返回该区间右边界；否则返回 t。"""
        for s, e in self.intervals:
            if s - 0.5 <= t <= e:
                return e
        return t


class SubtitleCache:
    def __init__(self, max_entries: int = CACHE_MAX_ENTRIES) -> None:
        self._lock = threading.Lock()
        self._max = max_entries
        self._items: OrderedDict[tuple[str, str], _SubtitleCacheEntry] = OrderedDict()

    def get_or_create(self, sid: str, lang: str) -> _SubtitleCacheEntry:
        key = (sid, lang)
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                entry = _SubtitleCacheEntry()
                self._items[key] = entry
                while len(self._items) > self._max:
                    self._items.popitem(last=False)
            else:
                self._items.move_to_end(key)
            return entry

    def snapshot_from(self, sid: str, lang: str, start_sec: float) -> tuple[list[dict], float, bool]:
        key = (sid, lang)
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return [], start_sec, False
            entry.updated_at = time.monotonic()
            self._items.move_to_end(key)
            cues = [dict(c) for c in entry.cues if c["end"] >= start_sec - 0.5]
            resume_at = entry.covered_until(start_sec)
            done_from_cache = entry.eof and resume_at >= start_sec and any(
                s - 0.5 <= start_sec <= e for s, e in entry.intervals
            )
            return cues, resume_at, done_from_cache

    def record_cue(self, sid: str, lang: str, cue: dict) -> None:
        key = (sid, lang)
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                entry = _SubtitleCacheEntry()
                self._items[key] = entry
                while len(self._items) > self._max:
                    self._items.popitem(last=False)
            else:
                self._items.move_to_end(key)
            entry.add_cue(cue)

    def record_interval(self, sid: str, lang: str, start: float, end: float, eof: bool = False) -> None:
        key = (sid, lang)
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                entry = _SubtitleCacheEntry()
                self._items[key] = entry
                while len(self._items) > self._max:
                    self._items.popitem(last=False)
            else:
                self._items.move_to_end(key)
            entry.add_interval(start, end)
            if eof:
                entry.eof = True


# --------------------------------------------------------------------------- #
# 核心字幕引擎（Whisper 单例懒加载 + 流式分片推理）
# --------------------------------------------------------------------------- #
class SubtitleEngine:
    def __init__(self) -> None:
        self._model_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._model: Any = None
        self._model_name: str = ""
        self._device: str = "cuda" if _check_cuda_available() else "cpu"
        self._compute_type: str = ""
        self._cuda_failed: bool = False
        self.cache = SubtitleCache()

    def current_device(self) -> str:
        if self._model is not None:
            return self._device
        if self._cuda_failed:
            return "cpu"
        return "cuda" if _check_cuda_available() else "cpu"

    def _start_download_monitor(
        self,
        model_name: str,
        emit_status: Callable[[str, str, str], None],
        device: str,
        stop_event: threading.Event | None = None,
    ) -> tuple[threading.Event, threading.Thread]:
        """启动后台守护线程，周期性监视模型目录字节数并通过 emit_status 推送下载进度。"""
        monitor_stop = threading.Event()

        def _monitor() -> None:
            last_mb: int | None = None
            while not monitor_stop.wait(MODEL_PROGRESS_INTERVAL_SEC):
                if stop_event is not None and stop_event.is_set():
                    break
                total_bytes = _model_downloaded_bytes(model_name)
                if total_bytes <= 0:
                    continue
                mb = total_bytes // (1024 * 1024)
                if mb != last_mb:
                    last_mb = mb
                    emit_status(
                        "downloading_model",
                        f"正在下载语音模型 ({model_name})：{mb} MB...",
                        device,
                    )

        t = threading.Thread(target=_monitor, name="prism-model-progress", daemon=True)
        t.start()
        return monitor_stop, t

    def ensure_model(
        self,
        model_name: str,
        emit_status: Callable[[str, str, str], None] | None = None,
        *,
        stop_event: threading.Event | None = None,
        emit_initial: bool = True,
    ) -> tuple[Any, str]:
        """单例懒加载 WhisperModel；GPU 优先，失败自动回退 CPU，下载失败自动切镜像重试一次。"""
        with self._model_lock:
            if self._model is not None and self._model_name == model_name:
                return self._model, self._device

            MODELS_DIR.mkdir(parents=True, exist_ok=True)
            MODELS_HUB_DIR.mkdir(parents=True, exist_ok=True)
            _register_cuda_dll_dirs()

            cached = is_model_cached(model_name)
            cur_device = self.current_device()
            if emit_status and emit_initial:
                if cached:
                    emit_status("loading_model", f"正在加载本地语音模型 ({model_name})...", cur_device)
                else:
                    emit_status(
                        "downloading_model",
                        f"首次使用，正在下载语音模型 ({model_name}) 到 D:\\项目\\prism-data\\models...",
                        cur_device,
                    )

            monitor_stop: threading.Event | None = None
            monitor_thread: threading.Thread | None = None
            if emit_status and not cached:
                monitor_stop, monitor_thread = self._start_download_monitor(
                    model_name, emit_status, cur_device, stop_event=stop_event
                )

            try:
                from faster_whisper import WhisperModel

                # 释放旧模型显存/内存
                if self._model is not None:
                    self._model = None
                    self._model_name = ""

                attempts: list[tuple[str, str]] = []
                if not self._cuda_failed and _check_cuda_available():
                    attempts.extend([("cuda", "int8_float16"), ("cuda", "float16")])
                attempts.append(("cpu", "int8"))

                last_exc: Exception | None = None
                mirror_retried = False
                for device, compute_type in attempts:
                    while True:
                        try:
                            mdl = WhisperModel(
                                model_name,
                                device=device,
                                compute_type=compute_type,
                                download_root=str(MODELS_DIR),
                            )
                            self._model = mdl
                            self._model_name = model_name
                            self._device = device
                            self._compute_type = compute_type
                            return mdl, device
                        except Exception as exc:
                            last_exc = exc
                            can_retry_mirror = (
                                not mirror_retried
                                and not _USER_HF_ENDPOINT_EXPLICIT
                                and not os.environ.get("HF_ENDPOINT", "").strip()
                                and not is_model_cached(model_name)
                                and _is_network_error(exc)
                            )
                            if can_retry_mirror:
                                mirror_retried = True
                                _apply_hf_endpoint(HF_MIRROR_ENDPOINT)
                                if emit_status:
                                    emit_status(
                                        "downloading_model",
                                        f"默认源连接失败，正在切换镜像 ({HF_MIRROR_ENDPOINT}) 重试下载 ({model_name})...",
                                        device,
                                    )
                                continue
                            if not is_model_cached(model_name) and _is_network_error(exc):
                                raise RuntimeError(f"语音模型下载失败: {exc}") from exc
                            if device == "cuda":
                                self._cuda_failed = True
                            break
                raise RuntimeError(f"语音模型加载失败: {last_exc}")
            finally:
                if monitor_stop is not None:
                    monitor_stop.set()
                if monitor_thread is not None:
                    monitor_thread.join(timeout=2.0)

    def get_status(self, cfg: dict) -> dict:
        ffmpeg_ok = bool(find_ffmpeg())
        whisper_ok = _check_whisper_installed()
        cuda_ok = (not self._cuda_failed) and _check_cuda_available()
        device = self._device if self._model is not None else ("cuda" if cuda_ok else "cpu")
        gpu = device == "cuda"
        model_name = str(cfg.get("subtitle_whisper_model") or DEFAULT_WHISPER_MODEL)
        provider = str(cfg.get("subtitle_provider") or "auto").strip().lower()
        api_key = str(cfg.get("subtitle_ai_api_key") or "").strip()
        ai_configured = provider == "ollama" or (provider in ("auto", "deepseek", "openai") and bool(api_key))
        available = ffmpeg_ok and whisper_ok
        error: str | None = None
        if not ffmpeg_ok:
            error = "未检测到 ffmpeg，请确认 ffmpeg 已加入 PATH"
        elif not whisper_ok:
            error = "未安装 faster-whisper 依赖"
        return {
            "ok": True,
            "available": available,
            "gpu": gpu,
            "device": device,
            "ffmpeg": ffmpeg_ok,
            "whisper_installed": whisper_ok,
            "model": model_name,
            "model_cached": is_model_cached(model_name),
            "models_dir": str(MODELS_DIR),
            "provider": provider,
            "ai_configured": ai_configured,
            "error": error,
        }

    def test_translation(self, cfg: dict, body: dict, http_getter: Callable[[], Any]) -> dict:
        t0 = time.monotonic()
        req = body if isinstance(body, dict) else {}
        provider = str(req.get("provider") if req.get("provider") not in (None, "") else cfg.get("subtitle_provider") or "auto").strip().lower()
        if provider not in VALID_PROVIDERS:
            return {
                "ok": False,
                "provider_used": "gtx",
                "fallback_used": False,
                "translated": "",
                "elapsed_ms": int((time.monotonic() - t0) * 1000),
                "error": f"不支持的翻译提供商: {provider}",
            }
        raw_base = req.get("base_url") if "base_url" in req and req.get("base_url") is not None else cfg.get("subtitle_ai_base_url") or DEFAULT_AI_BASE_URL
        base_url = str(raw_base or "").strip()
        if base_url and provider != "gtx":
            try:
                base_url = validate_base_url(base_url)
            except ValueError as exc:
                return {
                    "ok": False,
                    "provider_used": provider if provider in ("deepseek", "openai", "ollama") else "gtx",
                    "fallback_used": False,
                    "translated": "",
                    "elapsed_ms": int((time.monotonic() - t0) * 1000),
                    "error": str(exc),
                }
        model = str(req.get("model") if req.get("model") not in (None, "") else cfg.get("subtitle_ai_model") or DEFAULT_AI_MODEL).strip()
        if "api_key" not in req or req.get("api_key") is None or str(req.get("api_key")).strip() == MASKED_KEY:
            api_key = str(cfg.get("subtitle_ai_api_key") or "").strip()
        else:
            api_key = str(req.get("api_key") or "").strip()
        sample = str(req.get("sample_text") or "").strip() or DEFAULT_TEST_SAMPLE

        try:
            use_ai, prov_name, eff_url, eff_model, eff_key, key_missing = _resolve_translator_plan(
                provider, base_url, model, api_key
            )
        except ValueError as exc:
            return {
                "ok": False,
                "provider_used": "gtx",
                "fallback_used": False,
                "translated": "",
                "elapsed_ms": int((time.monotonic() - t0) * 1000),
                "error": str(exc),
            }

        proxy = getattr(http_getter(), "proxy", None)
        if use_ai:
            try:
                out = _translate_batch_ai([sample], eff_url, eff_model, eff_key, proxy=proxy, timeout=18.0)
                return {
                    "ok": True,
                    "provider_used": prov_name,
                    "fallback_used": False,
                    "translated": out[0],
                    "elapsed_ms": int((time.monotonic() - t0) * 1000),
                    "error": None,
                }
            except _AITranslationError as ai_exc:
                # 无缝降级到 Google GTX
                try:
                    gtx_out = _translate_batch_gtx([sample], http_getter, sl="auto", tl="zh-CN")
                    return {
                        "ok": True,
                        "provider_used": "gtx",
                        "fallback_used": True,
                        "translated": gtx_out[0],
                        "elapsed_ms": int((time.monotonic() - t0) * 1000),
                        "error": f"{prov_name} 翻译失败（{ai_exc}），已降级 GTX",
                    }
                except Exception as gtx_exc:
                    return {
                        "ok": False,
                        "provider_used": "gtx",
                        "fallback_used": True,
                        "translated": "",
                        "elapsed_ms": int((time.monotonic() - t0) * 1000),
                        "error": f"AI 与 GTX 均失败: {ai_exc}; GTX: {type(gtx_exc).__name__}",
                    }

        # 直接使用 GTX 或未填 Key 降级到 GTX
        try:
            gtx_out = _translate_batch_gtx([sample], http_getter, sl="auto", tl="zh-CN")
            return {
                "ok": True,
                "provider_used": "gtx",
                "fallback_used": key_missing,
                "translated": gtx_out[0],
                "elapsed_ms": int((time.monotonic() - t0) * 1000),
                "error": "未配置 AI API Key，已降级 GTX" if key_missing else None,
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider_used": "gtx",
                "fallback_used": key_missing,
                "translated": "",
                "elapsed_ms": int((time.monotonic() - t0) * 1000),
                "error": f"GTX 翻译失败: {type(exc).__name__}: {str(exc)[:120]}",
            }

    def _run_whisper_chunk(
        self,
        model: Any,
        audio: Any,
        req_lang: str,
        chunk_rms: float,
        stop: threading.Event,
    ) -> tuple[list[tuple[float, float, str, float, float]], str, bool]:
        """执行单分片 Whisper 推理；若音频能量充足但 VAD 产出 0 句，降级无 VAD 重试一次。"""
        lang_arg = None if req_lang == "auto" else req_lang
        detected_lang = req_lang if req_lang != "auto" else "ja"
        used_vad_fallback = False

        def _collect(vad_filter: bool) -> tuple[list[tuple[float, float, str, float, float]], str]:
            kwargs: dict[str, Any] = {
                "language": lang_arg,
                "vad_filter": vad_filter,
                "condition_on_previous_text": False,
                "no_speech_threshold": _NO_SPEECH_THRESHOLD,
                "beam_size": 3,
            }
            if vad_filter:
                kwargs["vad_parameters"] = dict(_VAD_PARAMETERS)
            segs, info = model.transcribe(audio, **kwargs)
            det = getattr(info, "language", None) or detected_lang
            items: list[tuple[float, float, str, float, float]] = []
            for seg in segs:
                if stop.is_set():
                    break
                items.append((
                    float(seg.start),
                    float(seg.end),
                    (seg.text or "").strip(),
                    float(getattr(seg, "no_speech_prob", 0.0) or 0.0),
                    float(getattr(seg, "avg_logprob", 0.0) or 0.0),
                ))
            return items, det

        with self._infer_lock:
            raw_segments, detected_lang = _collect(vad_filter=True)
            if not raw_segments and chunk_rms >= VAD_FALLBACK_RMS_THRESHOLD and not stop.is_set():
                used_vad_fallback = True
                raw_segments, detected_lang = _collect(vad_filter=False)

        return raw_segments, detected_lang, used_vad_fallback

    def transcribe_and_translate(
        self,
        input_source: str,
        cfg: dict,
        http_getter: Callable[[], Any],
        *,
        sid: str = "",
        start_sec: float = 0.0,
        lang: str = "auto",
        mode: str = "bilingual",
        model_override: str | None = None,
        stop_event: threading.Event | None = None,
        proc_holder: list[subprocess.Popen | None] | None = None,
        proc_lock: threading.Lock | None = None,
    ) -> Iterator[tuple[str, dict]]:
        """核心流式管线：ffmpeg 分片 -> faster-whisper 识别 -> AI/GTX 翻译 -> 产出 SSE 事件。"""
        stop = stop_event or threading.Event()
        ffmpeg_bin = find_ffmpeg()
        if not ffmpeg_bin:
            yield "error", {"message": "未检测到 ffmpeg，无法提取音频", "code": "NO_FFMPEG"}
            return
        if not _check_whisper_installed():
            yield "error", {"message": "未安装 faster-whisper 依赖", "code": "NO_WHISPER"}
            return

        req_lang = (lang or cfg.get("subtitle_source_lang") or DEFAULT_SOURCE_LANG).strip().lower()
        if req_lang not in VALID_SOURCE_LANGS:
            req_lang = "auto"
        _ = mode if mode in VALID_MODES else "bilingual"

        provider = str(cfg.get("subtitle_provider") or "auto").strip().lower()
        base_url = str(cfg.get("subtitle_ai_base_url") or DEFAULT_AI_BASE_URL).strip()
        ai_model = str(cfg.get("subtitle_ai_model") or DEFAULT_AI_MODEL).strip()
        api_key = str(cfg.get("subtitle_ai_api_key") or "").strip()
        whisper_model_name = (model_override or str(cfg.get("subtitle_whisper_model") or DEFAULT_WHISPER_MODEL)).strip()

        try:
            use_ai, prov_name, eff_url, eff_model, eff_key, key_missing = _resolve_translator_plan(
                provider, base_url, ai_model, api_key
            )
        except ValueError:
            use_ai, prov_name, eff_url, eff_model, eff_key, key_missing = False, "gtx", "", "", "", True

        initial_translator = "gtx_fallback" if key_missing else prov_name
        total_emitted = 0

        # 1) 优先回放内存 LRU 缓存中 >= start_sec 的字幕（支持回拖秒出）
        resume_sec = max(0.0, float(start_sec or 0.0))
        if sid:
            cached_cues, cached_resume, done_from_cache = self.cache.snapshot_from(sid, req_lang, resume_sec)
            for cue in cached_cues:
                if stop.is_set():
                    return
                total_emitted += 1
                yield "cue", cue
            if done_from_cache:
                yield "done", {"total_cues": total_emitted, "eof": True}
                return
            if cached_resume > resume_sec + 0.5:
                resume_sec = cached_resume

        # 2) 单例懒加载 WhisperModel（下载期间后台监视目录字节数并通过 SSE status 实时推送）
        try:
            if self._model is None or self._model_name != whisper_model_name:
                cached_mdl = is_model_cached(whisper_model_name)
                yield "status", {
                    "stage": "loading_model" if cached_mdl else "downloading_model",
                    "message": (
                        f"正在加载语音模型 ({whisper_model_name})..."
                        if cached_mdl
                        else f"首次使用，正在下载语音模型 ({whisper_model_name}) 到 D:\\项目\\prism-data\\models..."
                    ),
                    "device": self.current_device(),
                    "translator": initial_translator,
                }
                status_queue: queue.Queue[tuple[str, dict] | None] = queue.Queue(maxsize=64)
                load_result: dict[str, Any] = {}

                def _emit_model_status(stage: str, message: str, dev: str) -> None:
                    try:
                        status_queue.put_nowait((
                            "status",
                            {
                                "stage": stage,
                                "message": message,
                                "device": dev,
                                "translator": initial_translator,
                            },
                        ))
                    except queue.Full:
                        pass

                def _load_worker() -> None:
                    try:
                        load_result["value"] = self.ensure_model(
                            whisper_model_name,
                            emit_status=_emit_model_status,
                            stop_event=stop,
                            emit_initial=False,
                        )
                    except Exception as exc:
                        load_result["error"] = exc
                    finally:
                        while True:
                            try:
                                status_queue.put(None, timeout=0.2)
                                break
                            except queue.Full:
                                if stop.is_set():
                                    break

                loader_thread = threading.Thread(
                    target=_load_worker,
                    name="prism-model-loader",
                    daemon=True,
                )
                loader_thread.start()
                finished = False
                while not stop.is_set():
                    try:
                        item = status_queue.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    if item is None:
                        finished = True
                        break
                    yield item
                if stop.is_set():
                    return
                if finished:
                    loader_thread.join(timeout=1.0)
                if "error" in load_result:
                    raise load_result["error"]
                model, device = load_result["value"]
            else:
                model, device = self.ensure_model(whisper_model_name)
        except Exception as exc:
            yield "error", {"message": str(exc), "code": "MODEL_LOAD_FAILED"}
            return

        if stop.is_set():
            return

        yield "status", {
            "stage": "ready",
            "message": f"语音引擎就绪 ({device.upper()} / {whisper_model_name})",
            "device": device,
            "translator": initial_translator,
        }

        if key_missing:
            yield "status", {
                "stage": "fallback",
                "message": "未配置 AI API Key，已自动降级到免费 Google GTX 翻译",
                "device": device,
                "translator": "gtx_fallback",
            }

        # 3) 启动 ffmpeg 拉取 16kHz 单声道 PCM 管道
        import numpy as np

        proc = _spawn_ffmpeg(ffmpeg_bin, input_source, start_sec=resume_sec)
        stderr_drainer = _StderrTailDrainer(proc.stderr)
        if proc_holder is not None:
            if proc_lock is not None:
                with proc_lock:
                    proc_holder[0] = proc
            else:
                proc_holder[0] = proc

        hallucination_filter = HallucinationFilter()
        chunk_index = 0
        offset_sec = resume_sec
        eof_reached = False
        fallback_announced = key_missing
        cue_seq = 0

        try:
            yield "status", {
                "stage": "listening",
                "message": "正在读取视频音轨...",
                "device": device,
                "translator": initial_translator,
            }
            assert proc.stdout is not None
            stdout = proc.stdout
            read_step_bytes = int(SILENCE_WINDOW_SEC * BYTES_PER_SEC)  # 0.25s = 8000 bytes
            buf = bytearray()

            while not stop.is_set():
                min_sec = FIRST_CHUNK_MIN_SEC if chunk_index == 0 else NEXT_CHUNK_MIN_SEC
                max_sec = FIRST_CHUNK_MAX_SEC if chunk_index == 0 else NEXT_CHUNK_MAX_SEC
                min_bytes = int(min_sec * BYTES_PER_SEC)
                max_bytes = int(max_sec * BYTES_PER_SEC)

                # 读满一个分片（在 min_sec..max_sec 之间优先在低音量停顿点切分，减少截断语句）
                while not stop.is_set() and len(buf) < max_bytes:
                    need = min(read_step_bytes, max_bytes - len(buf))
                    data = stdout.read(need)
                    if not data:
                        eof_reached = True
                        break
                    buf.extend(data)
                    if len(buf) >= min_bytes and len(buf) >= read_step_bytes:
                        tail = np.frombuffer(buf[-read_step_bytes:], dtype=np.int16).astype(np.float32) / 32768.0
                        rms = float(np.sqrt(np.mean(tail * tail))) if tail.size else 0.0
                        if rms < SILENCE_RMS_THRESHOLD:
                            break

                if stop.is_set():
                    break
                if not buf:
                    break

                # 对齐到 2 字节采样边界
                usable = len(buf) - (len(buf) % BYTES_PER_SAMPLE)
                if usable <= 0:
                    if eof_reached:
                        break
                    continue
                pcm = bytes(buf[:usable])
                del buf[:usable]

                chunk_dur = usable / float(BYTES_PER_SEC)
                chunk_start = offset_sec
                chunk_end = chunk_start + chunk_dur
                offset_sec = chunk_end
                chunk_index += 1

                audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
                chunk_rms = float(np.sqrt(np.mean(audio * audio))) if audio.size else 0.0
                if chunk_rms < EMPTY_CHUNK_RMS_THRESHOLD:
                    if sid:
                        self.cache.record_interval(sid, req_lang, chunk_start, chunk_end, eof=eof_reached)
                    if eof_reached:
                        break
                    continue

                yield "status", {
                    "stage": "transcribing",
                    "message": f"正在识别语音 ({int(chunk_start)}s - {int(chunk_end)}s)...",
                    "device": device,
                    "translator": initial_translator,
                }

                # Whisper 推理（若 CUDA 运行期出错则自动降级 CPU 重试）
                raw_segments: list[tuple[float, float, str, float, float]] = []
                detected_lang = req_lang if req_lang != "auto" else "ja"
                used_vad_fallback = False
                try:
                    raw_segments, detected_lang, used_vad_fallback = self._run_whisper_chunk(
                        model, audio, req_lang, chunk_rms, stop
                    )
                except Exception as exc:
                    if device == "cuda" and not self._cuda_failed:
                        self._cuda_failed = True
                        with self._model_lock:
                            self._model = None
                            self._model_name = ""
                        model, device = self.ensure_model(whisper_model_name)
                        raw_segments, detected_lang, used_vad_fallback = self._run_whisper_chunk(
                            model, audio, req_lang, chunk_rms, stop
                        )
                    else:
                        yield "error", {"message": f"语音识别异常: {exc}", "code": "ASR_FAILED"}
                        return

                if stop.is_set():
                    break

                # 过滤幻觉与空句（无 VAD 兜底路径额外防 30s 窗口越界与 BGM 短词幻觉）
                filtered: list[tuple[float, float, str]] = []
                for s_rel, e_rel, text, nsp, alp in raw_segments:
                    if used_vad_fallback:
                        if e_rel > chunk_dur + 2.0:
                            continue
                        if nsp > 0.72 or alp < -1.25:
                            continue
                        if _norm_hallucination_key(text) in _VAD_FALLBACK_FILLER_EXACT:
                            continue
                    if not hallucination_filter.accept(text, no_speech_prob=nsp, avg_logprob=alp):
                        continue
                    clamped_s = min(max(0.0, s_rel), max(0.0, chunk_dur - 0.1))
                    clamped_e = min(chunk_dur, max(clamped_s + 0.2, e_rel))
                    abs_s = round(chunk_start + clamped_s, 2)
                    abs_e = round(chunk_start + clamped_e, 2)
                    filtered.append((abs_s, abs_e, text))

                if not filtered:
                    if sid:
                        self.cache.record_interval(sid, req_lang, chunk_start, chunk_end, eof=eof_reached)
                    if eof_reached:
                        break
                    continue

                # 批量翻译（AI -> 失败无缝降级 GTX）
                need_idx: list[int] = []
                need_texts: list[str] = []
                zh_texts: list[str] = [t for _, _, t in filtered]
                for i, (_, _, t) in enumerate(filtered):
                    if not _is_already_zh(t, detected_lang):
                        need_idx.append(i)
                        need_texts.append(t)

                used_translator = initial_translator
                if need_texts:
                    yield "status", {
                        "stage": "translating",
                        "message": f"正在翻译 {len(need_texts)} 条字幕...",
                        "device": device,
                        "translator": prov_name if use_ai else initial_translator,
                    }
                    translated_batch: list[str] | None = None
                    if use_ai:
                        try:
                            proxy = getattr(http_getter(), "proxy", None)
                            translated_batch = _translate_batch_ai(
                                need_texts, eff_url, eff_model, eff_key, proxy=proxy, timeout=20.0
                            )
                            used_translator = prov_name
                        except _AITranslationError as ai_exc:
                            used_translator = "gtx_fallback"
                            if not fallback_announced:
                                fallback_announced = True
                                yield "status", {
                                    "stage": "fallback",
                                    "message": f"{prov_name} 翻译异常（{ai_exc}），本批已无缝降级 GTX",
                                    "device": device,
                                    "translator": "gtx_fallback",
                                }
                    if translated_batch is None:
                        try:
                            sl = detected_lang if detected_lang in ("ja", "en", "ko") else "auto"
                            translated_batch = _translate_batch_gtx(need_texts, http_getter, sl=sl, tl="zh-CN")
                            if not use_ai:
                                used_translator = "gtx_fallback" if key_missing else "gtx"
                        except Exception:
                            translated_batch = list(need_texts)
                    for idx_pos, tr_text in zip(need_idx, translated_batch):
                        zh_texts[idx_pos] = tr_text

                for (abs_s, abs_e, orig_text), zh_text in zip(filtered, zh_texts):
                    if stop.is_set():
                        break
                    cue_seq += 1
                    cue = {
                        "id": f"c-{int(abs_s * 100)}-{int(abs_e * 100)}-{cue_seq}",
                        "start": abs_s,
                        "end": abs_e,
                        "orig": orig_text,
                        "zh": zh_text,
                        "lang": detected_lang,
                        "translator": used_translator,
                    }
                    if sid:
                        self.cache.record_cue(sid, req_lang, cue)
                    total_emitted += 1
                    yield "cue", cue

                if sid:
                    self.cache.record_interval(sid, req_lang, chunk_start, chunk_end, eof=eof_reached)
                if eof_reached:
                    break

            # 检查 ffmpeg 异常退出（先 wait 消除 poll() 竞态，并通过后台 drainer 读取 stderr 摘要）
            if not stop.is_set():
                rc = proc.poll()
                if rc is None and (chunk_index == 0 or eof_reached):
                    try:
                        rc = proc.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        rc = proc.poll()

                if chunk_index == 0 and rc != 0:
                    err_summary = stderr_drainer.summary(timeout=1.0)
                    detail = err_summary or (f"ffmpeg 退出码 {rc}" if rc is not None else "ffmpeg 未能产出音频数据")
                    yield "error", {
                        "message": f"音轨读取失败（无法解码当前视频流）: {detail}",
                        "code": "FFMPEG_FAILED",
                    }
                    return

                if chunk_index > 0 and total_emitted == 0 and eof_reached and rc not in (None, 0):
                    err_summary = stderr_drainer.summary(timeout=1.0)
                    detail = err_summary or f"ffmpeg 退出码 {rc}"
                    yield "error", {
                        "message": f"音轨读取中断: {detail}",
                        "code": "FFMPEG_FAILED",
                    }
                    return

                yield "done", {"total_cues": total_emitted, "eof": bool(eof_reached and rc in (None, 0))}
        finally:
            if proc_holder is not None:
                if proc_lock is not None:
                    with proc_lock:
                        proc_holder[0] = None
                else:
                    proc_holder[0] = None
            _terminate_proc(proc)


ENGINE = SubtitleEngine()


# --------------------------------------------------------------------------- #
# 面向 server.py 的顶层委派接口
# --------------------------------------------------------------------------- #
def get_status(cfg: dict) -> dict:
    return ENGINE.get_status(cfg)


def test_translation(cfg: dict, body: dict, http_getter: Callable[[], Any]) -> dict:
    return ENGINE.test_translation(cfg, body, http_getter)


def resolve_stream_target(
    resolver: Any,
    qs: dict,
    local_host: str,
    local_port: int,
    default_lang: str = DEFAULT_SOURCE_LANG,
) -> tuple[str, str, float, str, str]:
    """严格经 RESOLVER 校验 sid，构造本机代理音频输入地址（禁止任意外部 URL）。"""
    sid = (qs.get("sid") or "").strip()
    if not sid:
        raise PermissionError("缺少有效的播放会话 sid")
    session = resolver.sessions.get(sid)
    if session is None:
        raise PermissionError("播放会话无效或已过期")

    # 从 RESOLVER 缓存获取该会话解析出的合法视频流
    streams = None
    with resolver._lock:
        hit = resolver._cache.get(session.source_url)
        if hit is not None:
            streams = hit[1].streams

    target_kind = ""
    target_url = ""

    explicit_u = (qs.get("u") or "").strip()
    if explicit_u:
        if not session.allows(explicit_u):
            raise PermissionError("请求的流地址不属于当前播放会话")
        target_url = explicit_u
        path_low = urllib.parse.urlsplit(explicit_u).path.lower().rstrip("/")
        target_kind = "hls" if path_low.endswith(".m3u8") else "mp4"
    elif streams:
        try:
            q_idx = int(qs.get("quality_index") or 0)
        except (ValueError, TypeError):
            q_idx = 0
        if q_idx < 0 or q_idx >= len(streams):
            q_idx = 0
        picked = streams[q_idx]
        if not session.allows(picked.url):
            raise PermissionError("流地址校验失败")
        target_kind = picked.type if picked.type in ("hls", "mp4") else "mp4"
        target_url = picked.url
    else:
        raise ValueError("当前播放会话的流信息已过期，请重新打开视频")

    local_input = (
        f"http://{local_host}:{local_port}/api/stream/{target_kind}"
        f"?sid={urllib.parse.quote(sid, safe='')}&u={urllib.parse.quote(target_url, safe='')}"
    )

    try:
        start_sec = max(0.0, float(qs.get("t") or 0.0))
    except (ValueError, TypeError):
        start_sec = 0.0
    lang = (qs.get("lang") or default_lang or "auto").strip().lower()
    if lang not in VALID_SOURCE_LANGS:
        lang = "auto"
    mode = (qs.get("mode") or "bilingual").strip().lower()
    if mode not in VALID_MODES:
        mode = "bilingual"

    return sid, local_input, start_sec, lang, mode


def stream_subtitles_sse(
    handler: Any,
    resolver: Any,
    cfg: dict,
    http_getter: Callable[[], Any],
    qs: dict,
) -> None:
    """处理 GET /api/subtitles/stream SSE 连接，含 10s 心跳与断连即时清理。"""
    bound_host, bound_port = handler.server.server_address[:2]
    local_host = "[::1]" if bound_host == "::1" else "127.0.0.1"
    default_lang = str(cfg.get("subtitle_source_lang") or DEFAULT_SOURCE_LANG)
    try:
        sid, local_input, start_sec, lang, mode = resolve_stream_target(
            resolver, qs, local_host, bound_port, default_lang=default_lang
        )
    except PermissionError as exc:
        handler._json({"error": str(exc)}, 403)
        return
    except ValueError as exc:
        handler._json({"error": str(exc)}, 410)
        return

    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Accel-Buffering", "no")
    handler.send_header("Connection", "close")
    handler.end_headers()
    handler.close_connection = True

    ev_queue: queue.Queue[tuple[str, dict] | None] = queue.Queue(maxsize=128)
    stop_event = threading.Event()
    proc_holder: list[subprocess.Popen | None] = [None]
    proc_lock = threading.Lock()
    cfg_snapshot = json.loads(json.dumps(cfg))

    def _enqueue(item: tuple[str, dict] | None) -> bool:
        while not stop_event.is_set():
            try:
                ev_queue.put(item, timeout=0.25)
                return True
            except queue.Full:
                continue
        return False

    def _producer() -> None:
        try:
            for event, data in ENGINE.transcribe_and_translate(
                local_input,
                cfg_snapshot,
                http_getter,
                sid=sid,
                start_sec=start_sec,
                lang=lang,
                mode=mode,
                stop_event=stop_event,
                proc_holder=proc_holder,
                proc_lock=proc_lock,
            ):
                if stop_event.is_set() or not _enqueue((event, data)):
                    break
        except Exception as exc:
            if not stop_event.is_set():
                _enqueue(("error", {"message": str(exc), "code": "INTERNAL_ERROR"}))
        finally:
            try:
                ev_queue.put_nowait(None)
            except queue.Full:
                pass

    worker = threading.Thread(target=_producer, name="prism-subtitles", daemon=True)
    worker.start()

    try:
        while True:
            try:
                item = ev_queue.get(timeout=HEARTBEAT_SEC)
            except queue.Empty:
                handler.wfile.write(b": ping\n\n")
                handler.wfile.flush()
                continue
            if item is None:
                break
            event, data = item
            payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            handler.wfile.write(f"event: {event}\ndata: {payload}\n\n".encode("utf-8"))
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
        pass
    finally:
        stop_event.set()
        with proc_lock:
            active = proc_holder[0]
        if active is not None:
            _terminate_proc(active)
        worker.join(timeout=3.0)
