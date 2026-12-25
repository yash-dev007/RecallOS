"""Sarvam integration diagnostic (spec §5.4).

Run: python -m app.diagnostics
Each capability is reported as verified | unavailable | untested.
"""

from __future__ import annotations

from app.core.config import get_settings
from app.services.sarvam.client import SarvamUnavailable, get_sarvam_client


def main() -> None:
    settings = get_settings()
    client = get_sarvam_client()
    print(f"AI_PROVIDER_MODE={settings.ai_provider_mode}")
    print(
        f"LLM model={settings.sarvam_llm_model} STT={settings.sarvam_stt_model} "
        f"TTS={settings.sarvam_tts_model} translation={settings.sarvam_translation_model}"
    )

    checks: list[tuple[str, str]] = []

    def attempt(name: str, fn) -> None:
        if settings.is_mock_ai:
            checks.append((name, "untested (mock mode — set AI_PROVIDER_MODE=live)"))
            return
        if not settings.sarvam_api_key:
            checks.append((name, "unavailable (SARVAM_API_KEY not set)"))
            return
        try:
            fn()
            checks.append((name, "verified"))
        except SarvamUnavailable as exc:
            checks.append((name, f"unavailable ({exc})"))
        except Exception as exc:  # pragma: no cover
            checks.append((name, f"unavailable ({exc})"))

    attempt(
        "LLM (English)",
        lambda: client.generate([{"role": "user", "content": "Say hello in one word."}]),
    )
    attempt(
        "LLM (Marathi)",
        lambda: client.generate([{"role": "user", "content": "मराठीत एक वाक्य लिहा."}]),
    )
    attempt("Translation", lambda: client.translate("Learning is powerful.", "en-IN", "mr-IN"))
    attempt("TTS (Marathi)", lambda: client.synthesize("नमस्कार", "mr-IN"))

    def _silent_wav() -> bytes:
        import io
        import wave

        buf = io.BytesIO()
        with wave.open(buf, "wb") as writer:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(16000)
            writer.writeframes(b"\x00\x00" * 8000)  # 0.5s silence
        return buf.getvalue()

    attempt("STT (silent sample)", lambda: client.transcribe(_silent_wav(), "silence.wav", "mr-IN"))
    attempt(
        "Streaming connectivity",
        lambda: (_ for _ in ()).throw(SarvamUnavailable("use WS /api/v1/voice/stream")),
    )
    attempt(
        "Document AI Parse",
        lambda: (_ for _ in ()).throw(SarvamUnavailable("not probed without a scanned page")),
    )

    for name, status in checks:
        print(f"{name:28s} {status}")
    if settings.is_mock_ai:
        print("\nNOTE: mock mode never calls Sarvam. Capabilities above remain untested.")


if __name__ == "__main__":
    main()
