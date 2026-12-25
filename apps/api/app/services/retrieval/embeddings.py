"""Local embeddings.

Preferred backend is `intfloat/multilingual-e5-small` via sentence-transformers
when installed (`pip install -e .[embeddings]`); otherwise a deterministic
384-dim hashed TF embedding is used so the app runs fully offline. Both expose
the same interface; cosine similarity works for either.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import re

from app.core.config import get_settings

_TOKEN = re.compile(r"[a-z0-9][a-z0-9\-']*|[^\sa-z0-9]", re.IGNORECASE)
_model = None
_model_failed = False


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text)]


def _load_model():
    global _model, _model_failed
    if _model is not None or _model_failed:
        return _model
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore

        _model = SentenceTransformer(get_settings().embedding_model)
    except Exception:  # pragma: no cover - depends on optional install
        _model_failed = True
    return _model


def embed(text: str) -> list[float]:
    model = _load_model()
    if model is not None:
        vec = model.encode([text], normalize_embeddings=True)[0]
        out = [float(x) for x in vec]
        out = (out + [0.0] * get_settings().embedding_dim)[: get_settings().embedding_dim]
        return _normalize(out)
    return _hash_embed(text)


def passage_vectors(texts: list[str]) -> list[list[float]]:
    if get_settings().is_mock_ai:
        return [embed(text) for text in texts]
    from app.services.sarvam.client import get_sarvam_client

    return get_sarvam_client().embeddings(texts)


def _hash_embed(text: str) -> list[float]:
    dim = get_settings().embedding_dim
    vec = [0.0] * dim
    tokens = tokenize(text)
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign
    # bigrams sharpen topical matching at no extra cost
    for a, b in itertools.pairwise(tokens):
        digest = hashlib.blake2b(f"{a} {b}".encode(), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        vec[idx] += 0.5 if digest[4] % 2 == 0 else -0.5
    return _normalize(vec)


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [round(x / norm, 6) for x in vec]


def cosine(a: list[float], b: list[float]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True))
