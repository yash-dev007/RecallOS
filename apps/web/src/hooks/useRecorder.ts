"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { formatApiError } from "@/lib/api";

export type RecorderState =
  | "idle"
  | "requesting"
  | "recording"
  | "transcribing"
  | "reviewing"
  | "failed"
  | "stopped";

/** Microphone capture via MediaRecorder + a live amplitude meter (spec §5.2). */
export function useRecorder(onTranscribed: (transcript: string, blob: Blob) => Promise<void>) {
  const [state, setState] = useState<RecorderState>("idle");
  const [amplitude, setAmplitude] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<number | null>(null);
  const rafRef = useRef<number | null>(null);
  const contextRef = useRef<AudioContext | null>(null);
  const generation = useRef(0);
  const startedAtRef = useRef(0);

  const cleanup = useCallback(() => {
    generation.current++;
    if (recorderRef.current) {
      recorderRef.current.onstop = null;
      recorderRef.current.ondataavailable = null;
      if (recorderRef.current.state !== "inactive") {
        try {
          recorderRef.current.stop();
        } catch {
          /* recorder already stopping */
        }
      }
    }
    void contextRef.current?.close();
    contextRef.current = null;
    if (timerRef.current) window.clearInterval(timerRef.current);
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    recorderRef.current = null;
  }, []);

  useEffect(() => cleanup, [cleanup]);

  const start = useCallback(async () => {
    if (recorderRef.current || streamRef.current) return;
    setError(null);
    setState("requesting");
    setElapsed(0);
    const attempt = ++generation.current;
    chunksRef.current = [];
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (attempt !== generation.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      streamRef.current = stream;

      const AudioCtx = window.AudioContext;
      const ctx = new AudioCtx();
      contextRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      source.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);
      let lastMeterAt = 0;
      const tick = () => {
        analyser.getByteTimeDomainData(data);
        // Throttle state updates to ~10fps: at 60fps this re-rendered the
        // whole host page every frame during voice answers.
        const now = performance.now();
        if (now - lastMeterAt >= 100) {
          lastMeterAt = now;
          let sum = 0;
          for (const v of data) sum += Math.abs(v - 128);
          setAmplitude(Math.min(1, sum / (data.length * 40)));
        }
        rafRef.current = requestAnimationFrame(tick);
      };
      tick();

      const recorder = new MediaRecorder(stream);
      recorderRef.current = recorder;
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      recorder.onstop = async () => {
        cleanup();
        setAmplitude(0);
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" });
        chunksRef.current = [];
        if (blob.size === 0) {
          setError("No audio captured. Try again or type instead.");
          setState("failed");
          return;
        }
        setState("transcribing");
        try {
          await onTranscribed("", blob);
          setState("reviewing");
        } catch (err) {
          setState("failed");
          setError(formatApiError(err, "Could not transcribe your recording. Try again or type instead."));
        }
      };
      recorder.start(250);
      startedAtRef.current = Date.now();
      timerRef.current = window.setInterval(
        () => {
          const elapsedMs = Date.now() - startedAtRef.current;
          setElapsed(Math.floor(elapsedMs / 1000));
          // Saaras REST accepts recordings under 30 seconds.
          if (elapsedMs >= 29000 && recorder.state === "recording") recorder.stop();
        },
        250,
      );
      setState("recording");
    } catch {
      if (attempt !== generation.current) return;
      cleanup();
      setState("failed");
      setError("Microphone unavailable. Check permissions or type instead.");
    }
  }, [cleanup, onTranscribed]);

  const stop = useCallback(() => {
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      recorderRef.current.stop();
    }
  }, []);

  const reset = useCallback(() => {
    cleanup();
    setAmplitude(0);
    setElapsed(0);
    setState("idle");
    setError(null);
  }, [cleanup]);

  return { state, amplitude, elapsed, error, start, stop, reset };
}
