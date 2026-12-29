"""Provider contract checks with synthetic documents and no external requests."""

import base64
import io
import wave
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import pymupdf
import pytest

from app.core.config import Settings
from app.services.documents import pdf
from app.services.sarvam import client


@pytest.fixture
def live(monkeypatch):
    settings = replace(
        client.get_settings(),
        ai_provider_mode="live",
        sarvam_api_key="test",
        sarvam_translation_model="mayura:v1",
        sarvam_base_url="https://example.invalid",
    )
    monkeypatch.setattr(client, "get_settings", lambda: settings)
    monkeypatch.setattr(pdf, "get_settings", lambda: settings)
    provider = client.SarvamClient()
    monkeypatch.setattr(client, "_client", provider)
    return provider


def test_bulbul_pro_chunks_and_merges_wav(live, monkeypatch):
    monkeypatch.delenv("SARVAM_TTS_MODEL", raising=False)
    live.settings = replace(
        live.settings, sarvam_tts_model=Settings().sarvam_tts_model, sarvam_tts_speaker=""
    )
    calls = []

    def speech(path, payload, timeout):
        assert path == "/text-to-speech" and timeout == 90
        assert payload["model"] == "bulbul:v4-pro"
        assert payload["speaker"] == "aparna_en_edtech"
        assert payload["language_code"] == "mr-IN"
        assert 0 < len(payload["text"]) <= 500
        calls.append(payload["text"])
        # Chunks run in parallel now, so label by content, not arrival order.
        marker = int(payload["text"].split()[0].removeprefix("Marker"))
        clip = io.BytesIO()
        with wave.open(clip, "wb") as writer:
            writer.setparams((1, 1, 22050, 0, "NONE", ""))
            writer.writeframes(bytes([marker + 1]))
        return {"audios": [base64.b64encode(clip.getvalue()).decode()]}

    monkeypatch.setattr(live, "_post", speech)
    text = " ".join(f"Marker{i} " + "x" * 480 + "." for i in range(3))
    audio = live.synthesize(text, "mr-IN")
    assert sorted(int(c.split()[0].removeprefix("Marker")) for c in calls) == [0, 1, 2]
    with wave.open(io.BytesIO(audio), "rb") as reader:
        # Merged in input order despite parallel completion order.
        assert reader.readframes(3) == bytes([1, 2, 3])


def test_public_sample_uses_bulbul_and_caches(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.routes import tutor

    calls = []

    class Provider:
        def synthesize(self, text, language, speaker=""):
            calls.append((text, language))
            return b"RIFF-sample-wav"

    monkeypatch.setattr(tutor, "get_sarvam_client", lambda: Provider())
    monkeypatch.setattr(tutor, "_SAMPLE_AUDIO", {})
    monkeypatch.setattr(tutor, "_SAMPLE_FAILED_UNTIL", {})
    with TestClient(app) as client:
        first = client.post("/api/v1/voice/sample", json={"language": "ta-IN"})
        second = client.post("/api/v1/voice/sample", json={"language": "ta-IN"})
    assert first.status_code == 200
    assert first.content == b"RIFF-sample-wav"
    assert first.headers["content-type"] == "audio/wav"
    assert second.content == b"RIFF-sample-wav"
    assert len(calls) == 1
    assert calls[0][1] == "ta-IN"
    assert "திமிங்கலங்கள்" in calls[0][0]


def test_public_sample_failure_is_negatively_cached_without_leaking_detail(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.routes import tutor
    from app.services.sarvam.client import SarvamUnavailable

    calls = []

    class Provider:
        def synthesize(self, text, language, speaker=""):
            calls.append(language)
            raise SarvamUnavailable(
                "Sarvam /text-to-speech failed with HTTP 500: secret upstream body"
            )

    monkeypatch.setattr(tutor, "get_sarvam_client", lambda: Provider())
    monkeypatch.setattr(tutor, "_SAMPLE_AUDIO", {})
    monkeypatch.setattr(tutor, "_SAMPLE_FAILED_UNTIL", {})
    with TestClient(app) as client:
        first = client.post("/api/v1/voice/sample", json={"language": "gu-IN"})
        second = client.post("/api/v1/voice/sample", json={"language": "gu-IN"})
    assert first.status_code == 200
    assert first.json()["mode"] == "browser_tts_fallback"
    assert "secret upstream body" not in first.text
    assert "Sarvam" not in first.json()["detail"]
    assert second.status_code == 200
    assert len(calls) == 1


def test_speak_throttles_bursts_and_caches_identical_text(monkeypatch):
    from fastapi.testclient import TestClient

    from app.core.ratelimit import SlidingWindowLimiter
    from app.main import app
    from app.routes import tutor

    calls = []

    class Provider:
        def synthesize(self, text, language, speaker=""):
            calls.append(text)
            return b"RIFF-" + text.encode()

    monkeypatch.setattr(tutor, "get_sarvam_client", lambda: Provider())
    monkeypatch.setattr(tutor, "_SPEAK_BURST", SlidingWindowLimiter(2, 60))
    monkeypatch.setattr(tutor, "_SPEAK_SUSTAINED", SlidingWindowLimiter(5, 60))
    from collections import OrderedDict

    monkeypatch.setattr(tutor, "_SPEAK_CACHE", OrderedDict())

    with TestClient(app) as client:
        registered = client.post(
            "/api/v1/auth/register",
            json={"email": "speak-limit@example.org", "password": "password123"},
        )
        headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
        same = client.post(
            "/api/v1/voice/speak", json={"text": "hello", "language": "en-IN"}, headers=headers
        )
        assert same.status_code == 200
        repeat = client.post(
            "/api/v1/voice/speak", json={"text": "hello", "language": "en-IN"}, headers=headers
        )
        assert repeat.status_code == 200
        assert repeat.headers.get("x-tts-cache") == "hit"
        assert len(calls) == 1
        second = client.post(
            "/api/v1/voice/speak", json={"text": "world", "language": "en-IN"}, headers=headers
        )
        assert second.status_code == 200
        blocked = client.post(
            "/api/v1/voice/speak", json={"text": "third", "language": "en-IN"}, headers=headers
        )
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) > 0
        assert "Too many audio requests" in blocked.json()["detail"]
        assert len(calls) == 2


def test_tutor_reply_strips_inline_page_markers():
    from app.routes.tutor import _clean_tutor_text

    raw = "स्पष्टीकरण: [page 1] यह पाठ है [page 1]। नए विचार (page 2) भी हैं [p. 3]।"
    cleaned = _clean_tutor_text(raw)
    assert cleaned == "स्पष्टीकरण: यह पाठ है। नए विचार भी हैं।"
    assert "page" not in cleaned.lower()


def test_dictate_rate_limit_and_degraded_false(monkeypatch):
    from fastapi.testclient import TestClient

    from app.core.ratelimit import SlidingWindowLimiter
    from app.main import app
    from app.routes import tutor

    class Provider:
        mock = False

        def dictate(self, audio, purpose):
            return "draft", False

    monkeypatch.setattr(tutor, "get_sarvam_client", lambda: Provider())
    monkeypatch.setattr(tutor, "_DICTATE_BURST", SlidingWindowLimiter(2, 60))
    monkeypatch.setattr(tutor, "_DICTATE_SUSTAINED", SlidingWindowLimiter(5, 60))
    with TestClient(app) as client:
        registered = client.post(
            "/api/v1/auth/register",
            json={"email": "dictate-limit@example.org", "password": "password123"},
        )
        headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
        files = {"file": ("clip.webm", b"audio", "audio/webm")}
        for _ in range(2):
            ok = client.post("/api/v1/voice/dictate?purpose=note", headers=headers, files=files)
            assert ok.status_code == 200, ok.text
            assert ok.json()["degraded"] is False
        blocked = client.post("/api/v1/voice/dictate?purpose=note", headers=headers, files=files)
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) > 0


def test_mayura_keeps_long_sentences(live, monkeypatch):
    calls = []

    def translate(path, payload):
        assert path == "/translate"
        assert payload["model"] == "mayura:v1"
        assert len(payload["input"]) <= 1000
        calls.append(payload["input"])
        return {"translated_text": payload["input"]}

    monkeypatch.setattr(live, "_post", translate)
    text = "word " * 501 + "end"
    # Echo stub: result equality proves chunks reassembled in input order
    # even though they now run in parallel (call order itself may vary).
    assert live.translate(text, "auto", "mr-IN") == text
    assert len(calls) >= 2
    monkeypatch.setattr(live, "_post", lambda *_: {})
    with pytest.raises(client.SarvamUnavailable):
        live.translate("hello", "auto", "hi-IN")


def test_vision_batches_and_orders_pages(live, monkeypatch):
    monkeypatch.setattr(pdf, "_VISION_WORKERS", 1)
    sizes = []

    def respond(request):
        assert request.headers["api-subscription-key"] == "test"
        if request.method == "POST":
            assert request.url.path == "/doc-ai/v1/job/parse"
            body = request.read()
            assert b"mr-IN" in body
            with pymupdf.open(
                stream=body[body.index(b"%PDF-") : body.rindex(b"%%EOF") + 5], filetype="pdf"
            ) as batch:
                sizes.append(batch.page_count)
            return httpx.Response(200, json={"job_id": "job-1"})
        if request.url.path == "/doc-ai/v1/job/job-1/status":
            return httpx.Response(200, json={"status": "completed"})
        assert request.url.path == "/doc-ai/v1/job/job-1/results"
        pages = [
            {
                "page_num": i,
                "status": "completed",
                "blocks": [
                    {"reading_order": 2, "text": "last"},
                    {"reading_order": 1, "text": f"batch {len(sizes)} page {i}"},
                ],
            }
            for i in range(sizes[-1], 0, -1)
        ]
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "documents": [{"status": "completed", "partial": False, "pages": pages}],
            },
        )

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(respond), **kw)
    )
    with TemporaryDirectory() as temp:
        path = Path(temp) / "source.pdf"
        with pymupdf.open() as source:
            # Blank pages have no text layer, so every page goes to Vision.
            for _ in range(21):
                source.new_page()
            source.save(path)
        doc = pdf.extract_pdf(path, "mr-IN")
    assert sizes == [20, 1]
    assert doc.pages[0] == (1, "batch 1 page 1\nlast")
    assert doc.pages[-1] == (21, "batch 2 page 1\nlast")


def test_partial_vision_job_fails(live, monkeypatch):
    def respond(request):
        if request.method == "POST":
            return httpx.Response(200, json={"job_id": "test-job"})
        return httpx.Response(200, json={"status": "partially_completed"})

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(respond), **kw)
    )
    with pytest.raises(client.SarvamUnavailable, match="every page"):
        live.parse_document(b"synthetic", "en-IN", 1)


def test_dictate_clip_contract(live, monkeypatch):
    def post(url, **kwargs):
        assert url.endswith("/v2/dictate")
        assert kwargs["files"]["file"][1] == b"sample"
        assert kwargs["data"]["model"] == "dictate-v1"
        assert "Do not answer" in kwargs["data"]["style"]
        return httpx.Response(
            200, request=httpx.Request("POST", url), json={"text": "Draft?", "degraded": "timeout"}
        )

    from types import SimpleNamespace

    monkeypatch.setattr(client, "_shared_client", lambda: SimpleNamespace(post=post))
    assert live.dictate(b"sample", "question") == ("Draft?", True)


def test_embedding_contract(live, monkeypatch):
    vector = [1.0] + [0.0] * 767
    batches = []

    def post(path, payload):
        assert path == "/v2/embeddings"
        assert payload["model"] == "embeddinggemma-2"
        batches.append(payload["input"])
        return {
            "data": [
                {"index": i, "embedding": vector} for i in reversed(range(len(payload["input"])))
            ]
        }

    monkeypatch.setattr(live, "_post", post)
    assert len(live.embeddings(["lesson"] * 33)) == 33
    assert live.embeddings(["why"], query=True) == [vector]
    assert [len(b) for b in batches] == [32, 1, 1]
    assert batches[0][0] == "title: none | text: lesson"
    assert batches[-1] == ["task: search result | query: why"]
    for invalid in ([], [0] * 768, [float("nan")] * 768, [1] * 384):
        monkeypatch.setattr(
            live, "_post", lambda *_, vector=invalid: {"data": [{"index": 0, "embedding": vector}]}
        )
        with pytest.raises(client.SarvamUnavailable):
            live.embeddings(["bad"])
