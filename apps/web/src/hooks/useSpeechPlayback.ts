"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { formatApiError, speakText, stopSpeech } from "@/lib/api";

export type SpeechState = "idle" | "loading" | "playing";

interface SpeechLabels {
  bulbul: string;
  browser: string;
}

/** One-at-a-time TTS playback: prevents duplicate requests and exposes loading/playing state. */
export function useSpeechPlayback() {
  const [state, setState] = useState<SpeechState>("idle");
  const [note, setNote] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const reset = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    stopSpeech();
    setState("idle");
    setNote(null);
  }, []);

  useEffect(() => () => {
    abortRef.current?.abort();
    stopSpeech();
  }, []);

  const play = useCallback(async (text: string, language: string, labels: SpeechLabels) => {
    if (state === "loading") return;
    if (state === "playing") {
      stopSpeech();
      setState("idle");
      setNote("Audio stopped.");
      return;
    }
    setNote(null);
    const controller = new AbortController();
    abortRef.current = controller;
    setState("loading");
    try {
      const mode = await speakText(text, language, {
        signal: controller.signal,
        onEnded: () => setState("idle"),
      });
      setNote(mode === "browser_tts_fallback" ? labels.browser : labels.bulbul);
      setState("playing");
    } catch (error) {
      if (controller.signal.aborted) return;
      setState("idle");
      setNote(formatApiError(error, "Audio unavailable right now."));
    }
  }, [state]);

  return { state, note, play, reset };
}
