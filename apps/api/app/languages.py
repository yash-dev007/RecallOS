"""Supported language codes: English plus the 10 Indic languages Sarvam serves.

This is the backend counterpart of ``LANGUAGES`` in
``apps/web/src/lib/format.ts`` — keep the two lists in sync. Sarvam accepts
the same 11 codes for Bulbul TTS, Mayura translation and the tutor LLM;
``indic`` is additionally accepted for PDF parsing (Sarvam Document AI's
generic Indic OCR mode).
"""

from __future__ import annotations

SUPPORTED_LANGUAGES = (
    "en-IN",
    "bn-IN",
    "gu-IN",
    "hi-IN",
    "kn-IN",
    "ml-IN",
    "mr-IN",
    "od-IN",
    "pa-IN",
    "ta-IN",
    "te-IN",
)

LANGUAGE_PATTERN = r"^(?:en-IN|bn-IN|gu-IN|hi-IN|kn-IN|ml-IN|mr-IN|od-IN|pa-IN|ta-IN|te-IN)$"

# PDF upload language: the 11 codes above, or Sarvam's generic Indic OCR.
PDF_LANGUAGE_PATTERN = (
    r"^(?:en-IN|bn-IN|gu-IN|hi-IN|kn-IN|ml-IN|mr-IN|od-IN|pa-IN|ta-IN|te-IN|indic)$"
)
