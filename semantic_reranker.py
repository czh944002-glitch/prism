"""Optional local mMARCO cross-encoder. Run this module once to install weights."""
from __future__ import annotations

import hashlib
import os
import threading
import time
import unicodedata
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


ROOT = Path(r"D:\项目\prism-data\models\reranker")
MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
REVISION = "1427fd652930e4ba29e8149678df786c240d8825"
WEIGHTS = "onnx/model_quint8_avx2.onnx"
FILES = {
    WEIGHTS: "6c2513767fb63d008a4377bef7a7a3555433d9436342bb53e35a3a72ffc52d4b",
    "tokenizer.json": "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626",
}


def _valid(name):
    path = ROOT / name
    if not path.is_file():
        return False
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == FILES[name]


def download():
    # Explicit installation only. Search never needs a network connection to HF.
    os.environ.update(HF_HOME=str(ROOT), HF_HUB_DISABLE_XET="1", HF_HUB_DISABLE_TELEMETRY="1",
                      HF_HUB_DOWNLOAD_TIMEOUT="15")
    from huggingface_hub import hf_hub_download
    for name in FILES:
        if _valid(name):
            continue
        for endpoint in ("https://huggingface.co", "https://hf-mirror.com"):
            try:
                hf_hub_download(MODEL, name, revision=REVISION, local_dir=ROOT, endpoint=endpoint, token=False,
                                etag_timeout=8, force_download=True)
                if not _valid(name):
                    raise ValueError(f"Invalid model file: {name}")
                break
            except Exception:
                if endpoint == "https://hf-mirror.com":
                    raise


class _Encoder:
    def __init__(self):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.np = np
        self.tokenizer = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=96)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(6, os.cpu_count() or 1)
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(str(ROOT / WEIGHTS), opts, providers=["CPUExecutionProvider"])
        self.cache = OrderedDict()

    def predict(self, pairs):
        # One worker owns both tokenizer and LRU. Group similar lengths before dynamic padding.
        missing = sorted({p for p in pairs if p not in self.cache}, key=lambda p: (len(p[1]), p))
        for start in range(0, len(missing), 16):
            batch = missing[start:start + 16]
            enc = self.tokenizer.encode_batch(batch)
            logits = self.session.run(None, {
                "input_ids": self.np.asarray([e.ids for e in enc], dtype=self.np.int64),
                "attention_mask": self.np.asarray([e.attention_mask for e in enc], dtype=self.np.int64),
            })[0].ravel()
            if len(logits) != len(batch) or not self.np.isfinite(logits).all():
                raise ValueError("Invalid reranker output")
            self.cache.update(zip(batch, map(float, logits)))
        for pair in pairs:
            self.cache.move_to_end(pair)
        while len(self.cache) > 8192:
            self.cache.popitem(last=False)
        return [self.cache[p] for p in pairs]


_encoder = None
_retry_at = 0.0
_guard = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prism-rerank")
_pending = None


def status():
    ready = _encoder is not None
    return {"ready": ready, "model": MODEL, "provider": "CPUExecutionProvider" if ready else None}


def _load():
    global _encoder, _retry_at
    try:
        if all(_valid(name) for name in FILES):
            _encoder = _Encoder()
    except Exception:
        pass
    finally:
        _retry_at = time.monotonic() + 60


def warmup():
    global _retry_at
    with _guard:
        if _encoder is None and time.monotonic() >= _retry_at:
            _retry_at = float("inf")
            try:
                threading.Thread(target=_load, daemon=True, name="prism-model-load").start()
            except RuntimeError:
                _retry_at = time.monotonic() + 60


def _norm(text):
    return " ".join(unicodedata.normalize("NFKC", text[:512]).casefold().split())


def scores(query, titles):
    """Return raw logits or None. Never queue requests behind a busy session."""
    global _pending, _encoder, _retry_at
    try:
        if _encoder is None:
            warmup()
            return None
        query = _norm(query)
        pairs = [(query, _norm(title)) for title in titles]
        with _guard:
            if _pending is not None and not _pending.done():
                return None
            job = _pending = _pool.submit(_encoder.predict, pairs)
        return job.result(timeout=.6)
    except TimeoutError:
        return None
    except Exception:
        with _guard:
            _retry_at = time.monotonic() + 60
            _encoder = None
        return None


if __name__ == "__main__":
    download()
