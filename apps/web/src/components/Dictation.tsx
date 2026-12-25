"use client";

import { useRef, useState, type Dispatch, type SetStateAction } from "react";
import { Mic, Square } from "lucide-react";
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

  const recording = recorder.state === "recording";
  const waiting = recorder.state === "requesting" || recorder.state === "transcribing";
  const insert = target.current === "question" ? setQuestion : setNote;

  return (
    <div className="mt-2 space-y-2 text-sm">
      <div className="flex flex-wrap gap-2">
        {recording ? (
          <Button variant="danger" onClick={recorder.stop}>
            <Square size={14} aria-hidden /> Stop · {recorder.elapsed}s / 29s
          </Button>
        ) : waiting ? (
          <span role="status">{recorder.state === "requesting" ? "Waiting for microphone…" : "Transcribing…"}</span>
        ) : draft?.text ? (
          <div className="w-full space-y-2 rounded-lg bg-sage-soft p-3">
            <p role="status" className="text-xs">
              {draft.ai_mode === "mock" ? "Mock draft" : draft.degraded ? "Raw transcript · check the wording" : "Dictation draft"}
            </p>
            <p className="whitespace-pre-wrap break-words">{draft.text}</p>
            <Button variant="secondary" disabled={disabled || !insert} onClick={() => {
              insert?.((previous) => previous ? previous + " " + draft.text : draft.text);
              setDraft(undefined);
            }}>Insert {target.current}</Button>
            <Button variant="ghost" onClick={() => setDraft(undefined)}>Discard</Button>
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
