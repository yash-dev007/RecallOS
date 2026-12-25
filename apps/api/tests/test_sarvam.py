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
        assert payload["speaker"] == "shubh_en_narration_gentle"
        assert payload["language_code"] == "mr-IN"
        assert 0 < len(payload["text"]) <= 500
        calls.append(payload["text"])
        clip = io.BytesIO()
        with wave.open(clip, "wb") as writer:
            writer.setparams((1, 1, 22050, 0, "NONE", ""))
            writer.writeframes(bytes([len(calls)]))
        return {"audios": [base64.b64encode(clip.getvalue()).decode()]}

    monkeypatch.setattr(live, "_post", speech)
    text = "अ" * 1001
    audio = live.synthesize(text, "mr-IN")
    assert "".join(calls) == text
    with wave.open(io.BytesIO(audio), "rb") as reader:
        assert reader.readframes(4) == bytes([1, 2, 3])


def test_mayura_keeps_long_sentences(live, monkeypatch):
    calls = []

    def translate(path, payload):
        assert path == "/translate"
        assert payload["model"] == "mayura:v1"
        assert len(payload["input"]) <= 1000
        calls.append(payload["input"])
        return {"translated_text": "ok"}

    monkeypatch.setattr(live, "_post", translate)
    text = "word " * 501 + "end"
    live.translate(text, "auto", "mr-IN")
    assert " ".join(calls) == text
    monkeypatch.setattr(live, "_post", lambda *_: {})
    with pytest.raises(client.SarvamUnavailable):
        live.translate("hello", "auto", "hi-IN")


def test_vision_batches_and_orders_pages(live, monkeypatch):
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
            for _ in range(21):
                source.new_page().insert_text((50, 50), "local text")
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

    monkeypatch.setattr(httpx, "post", post)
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
