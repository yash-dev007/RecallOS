"use client";

import { useRef, useState, type Dispatch, type SetStateAction } from "react";
import { Loader2, Mic, Square } from "lucide-react";
import { useRecorder } from "@/hooks/useRecorder";
import { apiFetch } from "@/lib/api";
import { Button } from "./ui";

type Purpose = "note" | "question";
type Draft = { text: string; degraded: boolean; ai_mode: "mock" | "live" };

export function Dictation({
  setNote, setQuestion, disabled,
}: {
  setNote: Dispatch<SetStateAction<string>>;
  setQuestion?: Dispatch<SetStateAction<string>>;
  disabled: boolean;
}) {
  const target = useRef<Purpose>("note");
  const [draft, setDraft] = useState<Draft>();
  const recorder = useRecorder(async (_, audio) => {
    const body = new FormData();
    body.append("file", audio, "clip");
    const result = await apiFetch<Draft>(`/api/v1/voice/dictate?purpose=${target.current}`, {
      method: "POST", body,
    });
    setDraft(result);
  });

  function start(purpose: Purpose) {
    target.current = purpose;
    setDraft(undefined);
    void recorder.start();
  }

  function discard() {
    setDraft(undefined);
    recorder.reset();
  }

  function insertDraft() {
    if (!draft?.text.trim() || !insert) return;
    const text = draft.text.trim();
    insert?.((previous) => (previous.trim() ? `${previous.trimEnd()} ${text}` : text));
    discard();
  }

  const recording = recorder.state === "recording";
  const waiting = recorder.state === "requesting" || recorder.state === "transcribing";
  const insert = target.current === "question" ? setQuestion : setNote;
  const progress = Math.min(100, Math.round((recorder.elapsed / 29) * 100));

  return (
    <div className="mt-2 space-y-2 text-sm">
      <div className="flex flex-wrap gap-2">
        {recording ? (
          <div className="w-full space-y-2">
            <div className="flex items-center gap-3">
              <Button variant="danger" onClick={recorder.stop}>
                <Square size={14} aria-hidden /> Stop · {recorder.elapsed}s / 29s
              </Button>
              <span className="flex h-6 items-end gap-0.5" aria-hidden>
                {[0.35, 0.6, 1, 0.7, 0.45].map((weight, index) => (
                  <span
                    key={index}
                    className="w-1 rounded-full bg-forest/70 transition-[height] duration-100"
                    style={{ height: `${Math.max(4, Math.round(recorder.amplitude * weight * 24))}px` }}
                  />
                ))}
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-sage">
              <div className="h-full rounded-full bg-forest transition-[width] duration-200" style={{ width: `${progress}%` }} />
            </div>
          </div>
        ) : waiting ? (
          <span role="status" aria-live="polite" className="inline-flex items-center gap-2 text-charcoal/75">
            <Loader2 size={15} className="animate-spin text-forest" aria-hidden />
            {recorder.state === "requesting" ? "Waiting for microphone…" : "Transcribing your recording…"}
          </span>
        ) : draft?.text ? (
          <div className="w-full space-y-2 rounded-lg bg-sage-soft p-3">
            <p role="status" className="text-xs font-medium text-forest-deep">
              {draft.ai_mode === "mock" ? "Mock draft" : draft.degraded ? "Raw transcript · check the wording" : "Dictation draft — edit before inserting"}
            </p>
            <textarea
              aria-label="Dictation draft"
              value={draft.text}
              onChange={(event) => setDraft((previous) => previous ? { ...previous, text: event.target.value } : previous)}
              rows={3}
              className="w-full rounded-lg border border-charcoal/15 bg-white px-3 py-2 text-sm leading-relaxed focus:border-forest focus:outline-none"
            />
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" disabled={disabled || !draft.text.trim()} onClick={insertDraft}>
                Insert {target.current}
              </Button>
              <Button variant="ghost" onClick={discard}>Discard</Button>
            </div>
          </div>
        ) : (
          <>
            <Button variant="secondary" disabled={disabled} onClick={() => start("note")}>
              <Mic size={14} aria-hidden /> Dictate note
            </Button>
            {setQuestion && (
              <Button variant="secondary" disabled={disabled} onClick={() => start("question")}>
                <Mic size={14} aria-hidden /> Dictate question
              </Button>
            )}
          </>
        )}
      </div>
      {recorder.error && <p role="alert" className="text-red-700">{recorder.error}</p>}
      {draft && !draft.text && <p role="status">No speech detected. Try again or type instead.</p>}
    </div>
  );
}
