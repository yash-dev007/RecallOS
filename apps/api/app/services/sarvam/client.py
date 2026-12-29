"""Centralized Sarvam AI service (spec §5.1).

Live mode talks to the Sarvam HTTP APIs with the `api-subscription-key` header.
Mock mode (explicit `AI_PROVIDER_MODE=mock`, development only — production
startup refuses it) provides deterministic local behaviour so the whole R1
workflow is demonstrable without credentials.
"""

from __future__ import annotations

import base64
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Literal, TypeVar

import httpx
from pydantic import BaseModel, Field, FiniteFloat

from app.core.config import get_settings
from app.prompts import (
    TUTOR_SYSTEM,
)

T = TypeVar("T", bound=BaseModel)
EMBEDDING_SIZE = 768
# Overall budget for one structured generation incl. the repair retry, so a
# malformed first reply cannot double the worst-case wait without bound.
_STRUCTURED_DEADLINE_SECONDS = 120.0


class _Embedding(BaseModel):
    index: int
    embedding: list[FiniteFloat] = Field(min_length=EMBEDDING_SIZE, max_length=EMBEDDING_SIZE)


class _Vectors(BaseModel):
    data: list[_Embedding]


class SarvamUnavailable(RuntimeError):
    pass


class _Block(BaseModel):
    reading_order: int
    text: str


class _Page(BaseModel):
    page_num: int
    status: str
    blocks: list[_Block]


class _Document(BaseModel):
    status: Literal["completed"]
    partial: Literal[False] = False
    pages: list[_Page]


class _ParseResult(BaseModel):
    status: Literal["completed"]
    documents: tuple[_Document]


# ---------------------------------------------------------------- mock helpers

_MR_GLOSSARY = {
    "photosynthesis": "प्रकाशसंश्लेषण",
    "energy": "ऊर्जा",
    "plant": "वनस्पती",
    "sunlight": "सूर्यप्रकाश",
    "water": "पाणी",
    "growth": "वाढ",
    "learn": "शिका",
    "reading": "वाचन",
    "memory": "स्मृती",
    "concept": "संकल्पना",
    "question": "प्रश्न",
    "answer": "उत्तर",
}

_STOP = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "but",
    "of",
    "to",
    "in",
    "on",
    "for",
    "with",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "this",
    "that",
    "these",
    "those",
    "it",
    "its",
    "as",
    "at",
    "by",
    "from",
    "has",
    "have",
    "had",
    "not",
    "no",
    "yes",
    "can",
    "will",
    "would",
    "should",
    "could",
    "may",
    "might",
    "must",
    "do",
    "does",
    "did",
    "done",
    "i",
    "you",
    "he",
    "she",
    "we",
    "they",
    "my",
    "your",
    "his",
    "her",
    "our",
    "their",
    "me",
    "him",
    "us",
    "them",
}


def key_terms(text: str, limit: int = 8) -> list[str]:
    freq: dict[str, int] = {}
    for word in re.findall(r"[A-Za-z][A-Za-z\-']{2,}", text):
        w = word.lower()
        if w not in _STOP:
            freq[w] = freq.get(w, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda kv: -kv[1])[:limit]]


_MOCK_NATIVE_NAMES = {
    "bn": "বাংলা",
    "gu": "ગુજરાતી",
    "hi": "हिंदी",
    "kn": "ಕನ್ನಡ",
    "ml": "മലയാളം",
    "od": "ଓଡ଼ିଆ",
    "pa": "ਪੰਜਾਬੀ",
    "ta": "தமிழ்",
    "te": "తెలుగు",
}


def mock_translate(text: str, target: str) -> str:
    if target.startswith("en"):
        return text
    if target.startswith("mr"):
        out = text
        for en, mr in _MR_GLOSSARY.items():
            out = re.sub(rf"\b{en}\b", mr, out, flags=re.IGNORECASE)
        return "[मराठी स्पष्टीकरण — mock अनुवाद] " + out
    native = _MOCK_NATIVE_NAMES.get(target.split("-")[0])
    if native:
        return f"[mock {native} अनुवाद] " + text
    return text


def _mock_explain(text: str, target: str, mode: str) -> str:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    lead = sentences[0] if sentences else text
    terms = ", ".join(key_terms(text, 5)) or "—"
    body = {
        "explain": f"मुख्य कल्पना: {lead}\n\nमहत्त्वाचे शब्द: {terms}.",
        "simplify": f"सोप्या भाषेत: {lead}",
        "example": f"उदाहरण — जेव्हा तुम्ही '{terms.split(',')[0]}' पाहता, तेव्हा लक्षात ठेवा: {lead}",
        "translate": lead,
    }.get(mode, lead)
    if target.startswith("en"):
        return lead
    if target.startswith("mr"):
        return (
            mock_translate(body, target)
            if mode == "translate"
            else ("[मराठीत स्पष्टीकरण — mock] " + body)
        )
    # Other Indic languages: label the response in that language's script and
    # keep the source sentence, matching the mock translation behaviour.
    return mock_translate(lead, target)


# ------------------------------------------------------------------ live client

_http_client: httpx.Client | None = None
_http_client_lock = threading.Lock()


def _shared_client() -> httpx.Client:
    """One pooled client for all Sarvam calls (httpx.Client is thread-safe);
    avoids a fresh DNS/TCP/TLS handshake per request."""
    global _http_client
    if _http_client is None:
        with _http_client_lock:
            if _http_client is None:
                _http_client = httpx.Client(
                    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10)
                )
    return _http_client


def _parallel_ordered(fn, items: list):
    """Run fn over items concurrently (max 4 workers), results in input order."""
    if len(items) <= 1:
        return [fn(item) for item in items]
    with ThreadPoolExecutor(max_workers=min(4, len(items))) as pool:
        return list(pool.map(fn, items))


class SarvamClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.mock = self.settings.is_mock_ai

    # -- low level ------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        key = self.settings.sarvam_api_key
        if not key:
            raise SarvamUnavailable("SARVAM_API_KEY is not configured")
        return {"api-subscription-key": key}

    def _post(self, path: str, payload: dict, timeout: float = 60.0) -> dict:
        url = f"{self.settings.sarvam_base_url}{path}"
        try:
            resp = _shared_client().post(
                url, json=payload, headers=self._headers(), timeout=timeout
            )
            resp.raise_for_status()
            result = resp.json()
            if not isinstance(result, dict):
                raise TypeError
            return result
        except (ValueError, TypeError) as exc:
            raise SarvamUnavailable(f"Invalid Sarvam {path} response") from exc
        except httpx.HTTPStatusError as exc:
            raise SarvamUnavailable(
                f"Sarvam {path} failed with HTTP {exc.response.status_code}"
            ) from exc
        except httpx.HTTPError as exc:
            raise SarvamUnavailable(f"Sarvam {path} unreachable: {exc}") from exc

    # -- LLM ------------------------------------------------------------
    def generate(
        self, messages: list[dict], system: str = TUTOR_SYSTEM, timeout: float = 60.0
    ) -> str:
        if self.mock:
            user = "\n".join(str(m.get("content", "")) for m in messages)
            # Strip the route's instruction wrapper; keep only the passage/question part.
            passage = user
            if "Passages:\n" in user:
                passage = user.split("Passages:\n", 1)[1]
            if "\n\nQuestion:" in passage:
                passage = passage.split("\n\nQuestion:", 1)[0]
            lang_match = re.search(r"language\s+([a-z]{2}-IN)", user)
            target = lang_match.group(1) if lang_match else "mr-IN"
            mode = "explain"
            lowered = user.lower()
            if "much simpler" in lowered:
                mode = "simplify"
            elif "practical, concrete example" in lowered:
                mode = "example"
            return _mock_explain(passage.strip(), target, mode)
        data = self._post(
            "/v2/chat/completions",
            {
                "model": self.settings.sarvam_llm_model,
                "messages": [{"role": "system", "content": system}, *messages],
            },
            timeout=timeout,
        )
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise SarvamUnavailable("Unexpected Sarvam chat response shape") from exc

    def generate_structured(self, messages: list[dict], schema: type[T], system: str) -> T:
        if self.mock:
            return self._mock_structured(messages, schema, system)
        started = time.monotonic()
        raw = self.generate(
            messages,
            system=system,
            timeout=max(5.0, _STRUCTURED_DEADLINE_SECONDS - (time.monotonic() - started)),
        )
        for attempt in range(2):  # one controlled repair attempt (spec §15)
            try:
                match = re.search(r"\{.*\}", raw, re.DOTALL)
                return schema.model_validate_json(match.group(0) if match else raw)
            except Exception:
                if attempt == 0:
                    remaining = _STRUCTURED_DEADLINE_SECONDS - (time.monotonic() - started)
                    if remaining <= 5:
                        break
                    raw = self.generate(
                        messages
                        + [
                            {
                                "role": "user",
                                "content": "Your previous reply was not valid JSON "
                                f"matching this schema: {schema.model_json_schema()}. Reply with JSON only.",
                            }
                        ],
                        system=system,
                        timeout=remaining,
                    )
        raise SarvamUnavailable("Sarvam returned malformed structured output twice")

    def _mock_structured(self, messages: list[dict], schema: type[T], system: str) -> T:
        user = "\n".join(str(m.get("content", "")) for m in messages)
        name = schema.__name__
        if name == "GeneratedQuestions":
            from app.services.learning.engine import mock_questions

            return schema.model_validate({"questions": mock_questions(user, 5)})  # type: ignore[attr-defined]
        if name == "EvaluationResult":
            from app.services.learning.engine import mock_evaluation

            return schema.model_validate(mock_evaluation(user))  # type: ignore[attr-defined]
        if name == "FollowUp":
            concepts = key_terms(user, 3)
            focus = concepts[0] if concepts else "the main idea"
            return schema.model_validate(  # type: ignore[attr-defined]
                {
                    "prompt": f"In your own words, what is '{focus}' and why does it matter here?",
                    "focus_concept": focus,
                }
            )
        if name == "ExtractedConcepts":
            return schema.model_validate(  # type: ignore[attr-defined]
                {
                    "concepts": [
                        {"name": t, "summary": f"Key idea: {t}", "evidence": user[:200]}
                        for t in key_terms(user, 6)
                    ]
                }
            )
        return schema.model_validate({})  # type: ignore[attr-defined]

    # -- translation ----------------------------------------------------
    def translate(self, text: str, source: str, target: str) -> str:
        if self.mock:
            return mock_translate(text, target)
        limit = 1000 if self.settings.sarvam_translation_model == "mayura:v1" else 2000

        def translate_chunk(chunk: str) -> str:
            data = self._post(
                "/translate",
                {
                    "input": chunk,
                    "source_language_code": source,
                    "target_language_code": target,
                    "model": self.settings.sarvam_translation_model,
                },
            )
            translated = data.get("translated_text")
            if not isinstance(translated, str) or not translated.strip():
                raise SarvamUnavailable("Sarvam returned no translation")
            return translated

        return " ".join(_parallel_ordered(translate_chunk, _split_sentences(text, limit)))

    # -- TTS ------------------------------------------------------------
    def synthesize(self, text: str, language: str, speaker: str = "") -> bytes:
        """Return WAV bytes. In mock mode raises so the frontend falls back to
        the browser's speechSynthesis (and labels it as such)."""
        if self.mock:
            raise SarvamUnavailable("mock TTS: use browser speechSynthesis fallback")
        pro = self.settings.sarvam_tts_model == "bulbul:v4-pro"
        chunks = _split_sentences(text, 500 if pro else 2000)
        chosen_speaker = speaker or self.settings.sarvam_tts_speaker

        def synth_chunk(chunk: str) -> bytes:
            # Lively, upbeat teacher delivery: slightly higher pitch, a brisk
            # pace, a touch more loudness and higher sampling temperature so
            # Bulbul varies its intonation instead of reading flatly.
            payload: dict = {
                "pitch": 0.18,
                "pace": 1.18,
                "loudness": 1.15,
                "temperature": 0.9,
                "text": chunk,
                "speech_sample_rate": 22050,
                "language_code": language,
                "model": self.settings.sarvam_tts_model,
            }
            if chosen_speaker:
                payload["speaker"] = chosen_speaker
            elif pro:
                payload["speaker"] = "aparna_en_edtech"
            data = self._post("/text-to-speech", payload, timeout=90.0)
            audios = data.get("audios") or []
            if not audios:
                raise SarvamUnavailable("Bulbul returned no audio")
            return base64.b64decode(audios[0])

        audio_parts = _parallel_ordered(synth_chunk, chunks)
        return b"".join(audio_parts) if len(audio_parts) == 1 else _merge_wav(audio_parts)

    # -- STT ------------------------------------------------------------
    def transcribe(self, audio: bytes, filename: str, language: str) -> str:
        if self.mock:
            return (
                "[mock transcript — live Saaras unavailable] "
                "This is a placeholder transcript. Edit it before submitting, "
                "or type your answer instead."
            )
        # REST endpoint auto-detects language (no language_code parameter);
        # files are capped at 30s. `language` is kept for signature parity.
        _ = language
        url = f"{self.settings.sarvam_base_url}/speech-to-text"
        try:
            resp = _shared_client().post(
                url,
                headers=self._headers(),
                files={"file": (filename, audio)},
                data={"model": self.settings.sarvam_stt_model, "mode": "transcribe"},
                timeout=120.0,
            )
            resp.raise_for_status()
            data = resp.json()
            return str(data.get("transcript") or data.get("text") or "")
        except httpx.HTTPError as exc:
            raise SarvamUnavailable(f"Saaras transcription failed: {exc}") from exc

    def dictate(self, audio: bytes, purpose: Literal["note", "question"]) -> tuple[str, bool]:
        if self.mock:
            return f"[Mock {purpose}] Replace this sample with your own words.", False
        rules = (
            "Punctuate the student's question. Do not answer it."
            if purpose == "question"
            else "Format a study note. Preserve technical terms and do not add facts."
        )
        try:
            response = _shared_client().post(
                f"{self.settings.sarvam_base_url}/v2/dictate",
                headers=self._headers(),
                files={"file": ("clip", audio, "application/octet-stream")},
                data={
                    "model": "dictate-v1",
                    "language_code": "auto",
                    "mode": "codemix",
                    "style": json.dumps({"preset": "clean", "rules": rules}),
                },
                timeout=90,
            )
            result = response.raise_for_status().json()
            text = result["text"]
            if not isinstance(text, str):
                raise TypeError
            return text.strip(), bool(result.get("degraded"))
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
            raise SarvamUnavailable("Dictation unavailable. Retry or type instead.") from exc

    def embeddings(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        if self.mock:
            raise SarvamUnavailable("Hosted search requires live mode")
        prefix = "task: search result | query: " if query else "title: none | text: "

        def embed_batch(batch: list[str]) -> list[list[float]]:
            inputs = [prefix + text for text in batch]
            result = self._post("/v2/embeddings", {"model": "embeddinggemma-2", "input": inputs})
            try:
                rows = _Vectors.model_validate(result, strict=True).data
            except ValueError as exc:
                raise SarvamUnavailable("Invalid search vectors. Retry indexing.") from exc
            rows.sort(key=lambda row: row.index)
            if [row.index for row in rows] != list(range(len(inputs))) or any(
                not 0.98 <= sum(x * x for x in row.embedding) <= 1.02 for row in rows
            ):
                raise SarvamUnavailable("Incomplete or invalid search vectors.")
            return [row.embedding for row in rows]

        batches = [texts[i : i + 32] for i in range(0, len(texts), 32)]
        vectors: list[list[float]] = []
        for batch_vectors in _parallel_ordered(embed_batch, batches):
            vectors.extend(batch_vectors)
        return vectors

    # -- Vision / Document AI -------------------------------------------
    def parse_document(self, pdf: bytes, language: str, count: int) -> list[str]:
        """Read one PDF batch and verify its page mapping before indexing."""
        if self.mock:
            raise SarvamUnavailable("Vision requires live mode")
        try:
            with httpx.Client(
                base_url=self.settings.sarvam_base_url, headers=self._headers(), timeout=120
            ) as session:
                response = session.post(
                    "/doc-ai/v1/job/parse",
                    files={"file": ("pages.pdf", pdf, "application/pdf")},
                    data={"language": language, "output_format": "json"},
                )
                job = response.raise_for_status().json()["job_id"]
                if not isinstance(job, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", job):
                    raise ValueError("Invalid job ID")
                path = f"/doc-ai/v1/job/{job}"
                deadline = time.monotonic() + 600
                while time.monotonic() < deadline:
                    state = session.get(f"{path}/status").raise_for_status().json()["status"]
                    if state == "completed":
                        break
                    if state not in ("pending", "running"):
                        raise SarvamUnavailable(
                            "Vision could not complete every page. Retry the PDF."
                        )
                    time.sleep(3)
                else:
                    raise SarvamUnavailable("Vision timed out. Retry the PDF later.")
                response = session.get(f"{path}/results").raise_for_status()
                result = _ParseResult.model_validate_json(response.content, strict=True)
        except httpx.HTTPStatusError as exc:
            raise SarvamUnavailable(
                f"Vision returned HTTP {exc.response.status_code}. Check access and retry."
            ) from exc
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise SarvamUnavailable(
                "Vision response unavailable or invalid. Retry the PDF."
            ) from exc

        pages = sorted(result.documents[0].pages, key=lambda p: p.page_num)
        if [p.page_num for p in pages] != list(range(1, count + 1)) or any(
            p.status not in ("completed", "success", "succeeded") for p in pages
        ):
            raise SarvamUnavailable("Vision returned incomplete pages. Retry the PDF.")
        return [
            "\n".join(b.text for b in sorted(page.blocks, key=lambda b: b.reading_order)).strip()
            for page in pages
        ]


def _split_sentences(text: str, limit: int) -> list[str]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", text) if s.strip()]
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if len(current) + len(sentence) + 1 <= limit:
            current = f"{current} {sentence}".strip()
        else:
            if current:
                chunks.append(current)
            while len(sentence) > limit:
                boundary = sentence.rfind(" ", 0, limit + 1)
                cut = boundary if boundary > 0 else limit
                chunks.append(sentence[:cut])
                sentence = sentence[cut:].lstrip()
            current = sentence
    if current:
        chunks.append(current)
    return chunks or [text[:limit]]


def _merge_wav(parts: list[bytes]) -> bytes:
    """Merge complete WAV clips (same params) into one valid WAV."""
    import io
    import wave

    frames: list[bytes] = []
    params = None
    for part in parts:
        with wave.open(io.BytesIO(part), "rb") as reader:
            if params is None:
                params = reader.getparams()
            frames.append(reader.readframes(reader.getnframes()))
    if params is None:
        raise SarvamUnavailable("Bulbul returned no audio")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as writer:
        writer.setparams(params)
        for frame in frames:
            writer.writeframes(frame)
    return buf.getvalue()


_client: SarvamClient | None = None


def get_sarvam_client() -> SarvamClient:
    global _client
    if _client is None:
        _client = SarvamClient()
    return _client


def usage_event(capability: str, ok: bool, started: float) -> dict:
    settings = get_settings()
    return {
        "capability": capability,
        "model": {
            "tts": settings.sarvam_tts_model,
            "stt": settings.sarvam_stt_model,
            "dictate": "dictate-v1",
            "tutor:translate": settings.sarvam_translation_model,
        }.get(capability, settings.sarvam_llm_model),
        "mode": "mock" if settings.is_mock_ai else "live",
        "ok": ok,
        "latency_ms": int((time.monotonic() - started) * 1000),
    }


def extract_json(raw: str) -> dict:
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    return json.loads(match.group(0) if match else raw)
