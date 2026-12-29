"use client";

import { Suspense, useCallback, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Loader2, Mic, RotateCcw, Square, Volume2, XCircle } from "lucide-react";
import { api, type Book, type Chapter } from "@/lib/api";
import { type RecorderState, useRecorder } from "@/hooks/useRecorder";
import { useSpeechPlayback, type SpeechState } from "@/hooks/useSpeechPlayback";
import { Shell } from "@/components/Shell";
import { Badge, Button, Card, EmptyState, ErrorBanner, LoadingSpinner, Select } from "@/components/ui";

function resumeLabel(t: TestHistory, pendingId: string | undefined): string {
  if (pendingId === t.id) return "Loading…";
  return t.answered === t.total ? "Review answers" : "Resume";
}

function startLabel(pending: boolean): string {
  return pending ? "Generating questions… (this can take ~20s in live mode)" : "Start Brain Test";
}

function submitLabel(pending: boolean): string {
  return pending ? "Evaluating your answer…" : "Submit answer";
}

interface Question {
  id: string;
  session_id: string;
  parent_id?: string | null;
  prompt: string;
  question_type: string;
  difficulty: string;
  source_references: number[];
}

interface Session {
  id: string;
  book_id: string;
  chapter_id: string | null;
  status: string;
  questions: Question[];
  answers?: SavedAnswer[];
}

interface SavedAnswer {
  question_id: string;
  text: string;
  evaluation: Evaluation;
}

interface TestHistory {
  id: string;
  title: string;
  book_id: string;
  answered: number;
  total: number;
  created_at: string;
}

interface Evaluation {
  evidence?: string;
  recovered?: boolean;
  source_references?: number[];
  score: number;
  confidence: string;
  understood_concepts: string[];
  missing_concepts: string[];
  misconceptions: string[];
  feedback: string;
  next_action: string;
}

interface AnswerResult {
  answer_id: string;
  evaluation: Evaluation;
  follow_up_question: Question | null;
  scheduled_revisions: { concept: { name: string }; next_review_at: string; interval_days: number }[];
  duplicate?: boolean;
}

function Waveform({ amplitude }: { amplitude: number }) {
  const bars = [0.4, 0.7, 1, 0.6, 0.9, 0.5, 0.8];
  return (
    <div className="flex h-10 items-center justify-center gap-1" aria-hidden>
      {bars.map((base, i) => (
        <span
          key={i}
          className="wave-bar w-1.5 rounded-full bg-forest"
          style={{ height: `${6 + base * amplitude * 34}px` }}
        />
      ))}
    </div>
  );
}

function AnswerFeedback({ result, bookId, hasNext, nextQuestion }: {
  result: AnswerResult;
  bookId: string;
  hasNext: boolean;
  nextQuestion: () => void;
}) {
  const { evaluation } = result;
  const page = evaluation.source_references?.[0];
  return (
    <Card className="mt-4">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">Feedback</h3>
        <Badge tone={evaluation.score >= 75 ? "forest" : evaluation.score >= 40 ? "amber" : "red"}>
          {Math.round(evaluation.score)} / 100
        </Badge>
      </div>
      <p className="mt-2 text-sm leading-relaxed text-charcoal/80">{evaluation.feedback}</p>
      {evaluation.evidence && (
        <details className="mt-3 rounded-xl bg-sage-soft p-4 text-sm leading-relaxed">
          <summary className="cursor-pointer font-semibold text-forest">Check against the book · page {page}</summary>
          <blockquote className="mt-2">{evaluation.evidence}</blockquote>
          {page && (
            <a className="text-forest underline underline-offset-4" target="_blank" rel="noopener"
              href={`/reader/${bookId}?page=${page}`}>Read in context ↗</a>
          )}
        </details>
      )}
      <p className="mt-1 text-xs text-charcoal/50">
        Confidence: {evaluation.confidence}
        {evaluation.confidence === "low" ? " — no revision was scheduled from this unclear answer." : ""}
      </p>

      {evaluation.understood_concepts.length > 0 && (
        <div className="mt-3">
          <p className="flex items-center gap-1.5 text-sm font-medium text-forest-deep">
            <CheckCircle2 size={15} aria-hidden /> Understood
          </p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {evaluation.understood_concepts.map((c) => (
              <Badge key={c} tone="sage">{c}</Badge>
            ))}
          </div>
        </div>
      )}
      {evaluation.missing_concepts.length > 0 && (
        <div className="mt-3">
          <p className="flex items-center gap-1.5 text-sm font-medium text-red-800">
            <XCircle size={15} aria-hidden /> Missing
          </p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {evaluation.missing_concepts.map((c) => (
              <Badge key={c} tone="red">{c}</Badge>
            ))}
          </div>
        </div>
      )}
      {evaluation.misconceptions.map((issue, i) => (
        <p key={i} className="mt-2 text-sm text-red-800">Reconsider this idea — {issue}</p>
      ))}
      {result.scheduled_revisions.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm text-charcoal/75">
          {result.scheduled_revisions.map((s, i) => (
            <li key={i}>
              Next review: <span className="font-medium text-forest-deep">{s.concept.name}</span> in{" "}
              {s.interval_days} day{s.interval_days === 1 ? "" : "s"} (
              {new Date(s.next_review_at).toLocaleDateString()})
            </li>
          ))}
        </ul>
      )}

      <Button onClick={nextQuestion} className="mt-4 w-full">
        {hasNext ? (
          <>Next question <ArrowRight size={16} aria-hidden /></>
        ) : (
          "Finish session"
        )}
      </Button>
    </Card>
  );
}

function recorderMessage(state: RecorderState, elapsed: number) {
  if (state === "recording") return `Recording · 00:${String(elapsed).padStart(2, "0")}`;
  if (state === "transcribing") return "Transcribing…";
  if (state === "requesting") return "Waiting for microphone permission…";
  if (state === "failed") return "Recording failed — type your answer below instead.";
  return "Tap to record up to 29 seconds, or type a longer answer.";
}

function ReplayButton({ state, disabled, onClick }: {
  state: SpeechState;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <button
      disabled={disabled || state === "loading"}
      onClick={onClick}
      aria-busy={state === "loading"}
      className="mt-4 inline-flex items-center gap-2 rounded-lg bg-sage px-3 py-1.5 text-sm font-medium text-forest-deep hover:bg-sage/70 disabled:cursor-wait disabled:opacity-70"
    >
      {state === "loading"
        ? <Loader2 size={15} className="animate-spin" aria-hidden />
        : state === "playing"
          ? <Square size={13} fill="currentColor" aria-hidden />
          : <Volume2 size={15} aria-hidden />}
      {state === "loading" ? "Preparing audio…" : state === "playing" ? "Stop" : "Replay question"}
    </button>
  );
}

function BrainTest() {
  const queryClient = useQueryClient();
  const searchParams = useSearchParams();
  const initialBook = searchParams.get("bookId") ?? "";
  const initialChapter = searchParams.get("chapterId") ?? "";

  const [bookId, setBookId] = useState(initialBook);
  const [chapterId, setChapterId] = useState(initialChapter);
  const [session, setSession] = useState<Session | null>(null);
  const [answers, setAnswers] = useState<SavedAnswer[]>([]);
  const [queue, setQueue] = useState<Question[]>([]);
  const [current, setCurrent] = useState<Question | null>(null);
  const [transcript, setTranscript] = useState("");
  const [transcriptMode, setTranscriptMode] = useState<"voice" | "typed">("voice");
  const [result, setResult] = useState<AnswerResult | null>(null);
  const [doneCount, setDoneCount] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const speech = useSpeechPlayback();
  const [parentId, setParentId] = useState<string | null>(null);

  const books = useQuery<Book[]>({ queryKey: ["books"], queryFn: () => api.get<Book[]>("/api/v1/books") });
  const readyBooks = (books.data ?? []).filter((b) => b.status === "ready");
  const effectiveBookId = bookId || readyBooks[0]?.id || "";
  const history = useQuery({
    queryKey: ["test-history", effectiveBookId],
    queryFn: () => api.get<TestHistory[]>(`/api/v1/learning/sessions?book_id=${encodeURIComponent(effectiveBookId)}`),
    enabled: !session && Boolean(effectiveBookId),
  });
  const tests = history.data ?? [];
  const unfinished = tests.filter(t => t.answered < t.total);
  const chapters = useQuery<Chapter[]>({
    queryKey: ["chapters", effectiveBookId],
    queryFn: () => api.get<Chapter[]>(`/api/v1/books/${effectiveBookId}/chapters`),
    enabled: Boolean(effectiveBookId),
  });

  const transcribeBlob = useCallback(
    async (_text: string, blob: Blob) => {
      const form = new FormData();
      form.append("file", blob, "answer.webm");
      const { apiFetch } = await import("@/lib/api");
      const res = await apiFetch<{ transcript: string; ai_mode: string }>("/api/v1/voice/transcribe", {
        method: "POST",
        body: form,
      });
      if (!res.transcript.trim()) throw new Error("No speech detected. Try again or type instead.");
      setTranscript(res.transcript);
      setTranscriptMode("voice");
    },
    []
  );
  const recorder = useRecorder(transcribeBlob);

  function openTest(s: Session) {
    const saved = s.answers ?? [];
    const done = new Set(saved.map(a => a.question_id));
    const pending = s.questions.filter(q => !done.has(q.id))
      .sort((a, b) => Number(!!b.parent_id) - Number(!!a.parent_id));
    setSession(s);
    setAnswers(saved);
    setQueue(pending.slice(1));
    setCurrent(pending[0] ?? null);
    setParentId(pending[0]?.parent_id ?? null);
    setDoneCount(done.size);
    setTranscript("");
    setResult(null);
    speech.reset();
    setError(null);
  }

  const resume = useMutation({
    mutationFn: (id: string) => api.get<Session>(`/api/v1/learning/sessions/${id}`),
    onSuccess: openTest,
    onError: () => setError("Could not load this test. Try again."),
  });

  const startSession = useMutation({
    mutationFn: () =>
      api.post<Session>("/api/v1/learning/sessions", {
        book_id: effectiveBookId,
        chapter_id: chapterId || undefined,
        question_count: 5,
      }),
    onSuccess: (started) => {
      openTest(started);
      queryClient.invalidateQueries({ queryKey: ["test-history"] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Could not start the Brain Test"),
  });

  const submit = useMutation({
    mutationFn: () =>
      api.post<AnswerResult>(`/api/v1/learning/sessions/${session?.id}/answers`, {
        question_id: current?.id,
        answer_text: transcript,
        transcript: transcriptMode === "voice" ? transcript : "",
        is_follow_up: Boolean(parentId),
        parent_question_id: parentId ?? undefined,
        idempotency_key: `${session?.id}-${current?.id}`,
      }),
    onSuccess: (res) => {
      setError(null);
      setResult(res);
      if (current && !res.duplicate) {
        setAnswers(saved => [
          ...saved.filter(a => a.question_id !== current.id),
          { question_id: current.id, text: transcript, evaluation: res.evaluation },
        ]);
      }
      if (res.follow_up_question) {
        const follow = res.follow_up_question;
        setQueue(q => (q.some(item => item.id === follow.id) ? q : [follow, ...q]));
        setSession(s => (s && !s.questions.some(q => q.id === follow.id)
          ? { ...s, questions: [...s.questions, follow] }
          : s));
      }
      queryClient.invalidateQueries({ queryKey: ["test-history"] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Evaluation failed — your text is kept, please retry"),
  });

  function nextQuestion() {
    setResult(null);
    setTranscript("");
    speech.reset();
    recorder.reset();
    setParentId(result?.follow_up_question ? current?.id ?? null : null);
    setDoneCount((c) => c + 1);
    const [head, ...rest] = queue;
    setQueue(rest);
    setCurrent(head ?? null);
  }

  function replay() {
    if (!current) return;
    void speech.play(current.prompt, "en-IN", {
      bulbul: "Playing question audio.",
      browser: "Browser voice (mock mode).",
    });
  }

  const recording = recorder.state === "recording";
  const transcribing = recorder.state === "transcribing";
  const answerPending = transcribing || recorder.state === "requesting" || submit.isPending;
  const answerLocked = recording || answerPending;

  return (
    <Shell>
      <h1>Brain <em>Test</em></h1>
      {!session && <p className="mt-2 max-w-2xl text-charcoal/70">
        Close the book and explain what you remember. Answer by voice or text.
      </p>}

      {error && (
        <div className="mt-4">
          <ErrorBanner message={error} />
        </div>
      )}

      {!session && unfinished.length > 0 && (
        <div className="mt-6 rounded-2xl border border-forest/15 bg-sage-soft px-5 py-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-forest">Continue your test</p>
              <p className="mt-1 font-semibold">{unfinished[0].title}</p>
              <p className="text-sm text-charcoal/70">{unfinished[0].answered} of {unfinished[0].total} answered · {new Date(unfinished[0].created_at).toLocaleDateString()}</p>
            </div>
            <Button disabled={resume.isPending || startSession.isPending} onClick={() => resume.mutate(unfinished[0].id)}>
              Resume test <ArrowRight size={16} aria-hidden />
            </Button>
          </div>
        </div>
      )}
      {!session && history.isError && <ErrorBanner message="Test history could not be loaded. Refresh to retry." />}

      {!session && (
        <div className="mt-7 grid gap-6 lg:grid-cols-[1.35fr_1fr]">
        <Card className="space-y-5">
          <h2>Choose your material</h2>
          {books.isLoading ? (
            <div>
              <LoadingSpinner label="Loading books…" />
              <div aria-hidden="true" className="mt-4 space-y-5">
                {[0, 1].map((i) => (
                  <div key={i}>
                    <div className="skeleton mb-2 h-4 w-20 rounded-full" />
                    <div className="skeleton h-[46px] w-full rounded-xl" />
                  </div>
                ))}
                <div className="skeleton h-4 w-4/5 rounded-full" />
                <div className="skeleton h-11 w-full rounded-full" />
              </div>
            </div>
          ) : books.isError ? (
            <ErrorBanner message="Could not load your library. Try refreshing the page." />
          ) : readyBooks.length === 0 ? (
            <EmptyState title="No readable books yet">
              <a href="/library" className="underline">Upload a PDF or paste your notes</a> to get started.
            </EmptyState>
          ) : (
            <>
              <Select kind="book" label="Book" value={effectiveBookId} onChange={(e) => { setBookId(e.target.value); setChapterId(""); }}>
                {readyBooks.map((b) => (
                  <option key={b.id} value={b.id}>{b.title}</option>
                ))}
              </Select>
              <Select kind="chapter" label="Chapter" value={chapterId} onChange={(e) => setChapterId(e.target.value)}>
                <option value="">Whole book</option>
                {(chapters.data ?? []).map((c) => (
                  <option key={c.id} value={c.id}>{c.title}</option>
                ))}
              </Select>
              <p className="text-sm text-charcoal/70">Up to five questions with matching passages. Check the source after each answer.</p>
              <Button onClick={() => startSession.mutate()} disabled={startSession.isPending || resume.isPending || !effectiveBookId} className="w-full">
                {startSession.isPending ? <Loader2 size={16} className="animate-spin" aria-hidden /> : null}
                {startLabel(startSession.isPending)}
              </Button>
            </>
          )}
        </Card>
        <aside className="study-instructions rounded-2xl p-6">
          <h2>Before you start</h2>
          <ol className="mt-4 list-decimal space-y-3 pl-5 text-sm leading-relaxed marker:text-forest">
            <li>Put your notes aside and read or listen to each question.</li>
            <li>Answer in your own words. You can edit the transcript before submitting.</li>
            <li>Review any gaps and see when to revisit the idea.</li>
          </ol>
        </aside>
        </div>
      )}

      {!session && tests.length > 0 && (
        <details className="mt-6">
          <summary className="cursor-pointer font-semibold text-forest">Recent tests ({tests.length})</summary>
          <div className="mt-3 divide-y divide-forest/10 rounded-2xl border border-forest/10 bg-white">
            {tests.slice(0, 25).map(t => (
              <button key={t.id} disabled={resume.isPending || startSession.isPending}
                onClick={() => resume.mutate(t.id)}
                className="flex w-full flex-wrap items-center justify-between gap-2 rounded-xl px-5 py-4 text-left hover:bg-sage-soft">
                <span>{t.title}<small className="block text-charcoal/70">{new Date(t.created_at).toLocaleString()} · {t.answered}/{t.total} answered</small></span>
                <span className="font-semibold text-forest">
                  {resumeLabel(t, resume.isPending ? resume.variables : undefined)}
                </span>
              </button>
            ))}
          </div>
        </details>
      )}

      {session && current && (
        <div className="mx-auto mt-6 max-w-2xl">
          <div className="flex items-center justify-between">
            <Badge tone="sage">
              Question {doneCount + 1} of {doneCount + queue.length + 1}
              {parentId ? " · follow-up" : ""}
            </Badge>
            <button
              disabled={recording || transcribing || submit.isPending}
              onClick={() => {
                setSession(null);
                setCurrent(null);
                setResult(null);
                setQueue([]);
                recorder.reset();
                speech.reset();
                queryClient.invalidateQueries({ queryKey: ["test-history"] });
              }}
              className="text-sm font-medium text-charcoal/60 hover:text-charcoal"
            >
              Save & exit
            </button>
          </div>

          <Card className="mt-4 text-center">
            <progress className="study-progress" aria-label="Questions completed" max={doneCount + queue.length + 1} value={doneCount} />
            <p className="text-xs font-semibold uppercase tracking-wide text-charcoal/50">
              {current.question_type} · {current.difficulty}
              {current.source_references.length ? ` · source p.${current.source_references[0]}` : ""}
            </p>
            <h2 className="mx-auto mt-3 max-w-xl text-xl font-semibold leading-relaxed">{current.prompt}</h2>
            <ReplayButton state={speech.state} disabled={recording || transcribing} onClick={replay} />
            {speech.note && <p className="mt-2 text-xs text-charcoal/60">{speech.note}</p>}

            {!result && <>
            <div className="record-panel mt-6 rounded-2xl px-4 py-5">
              {recording && <Waveform amplitude={recorder.amplitude} />}
              <div className="mt-2 flex items-center justify-center gap-3">
                {!recording ? (
                  <button
                    onClick={recorder.start}
                    disabled={answerPending}
                    aria-label="Start recording"
                    className="rounded-full bg-forest p-5 text-white hover:bg-forest-deep disabled:opacity-40"
                  >
                    <Mic size={26} aria-hidden />
                  </button>
                ) : (
                  <button
                    onClick={recorder.stop}
                    aria-label="Stop recording"
                    className="recording-pulse rounded-full bg-red-700 p-5 text-white hover:bg-red-800"
                  >
                    <Square size={24} aria-hidden />
                  </button>
                )}
              </div>
              <p className="mt-2 text-sm text-charcoal/80" aria-live="polite">
                {recorderMessage(recorder.state, recorder.elapsed)}
              </p>
              {recorder.error && <p className="mt-1 text-xs text-red-700">{recorder.error}</p>}
            </div>

            <div className="mt-6 text-left">
              <label htmlFor="answer" className="text-sm font-medium text-charcoal/80">
                Your answer {transcriptMode === "voice" && transcript ? "(transcript — edit if needed)" : "(type or dictate)"}
              </label>
              <textarea
                id="answer"
                disabled={answerLocked}
                value={transcript}
                onChange={(e) => { setTranscript(e.target.value); setTranscriptMode("typed"); }}
                rows={4}
                placeholder="Speak your answer, or type it here — paraphrases and any language are welcome."
                className="mt-1.5 w-full rounded-lg border border-charcoal/15 bg-sage-soft px-3 py-2 text-sm focus:border-forest focus:outline-none"
              />
              <p className="mt-2 text-xs text-charcoal/70">Submitted answers are saved. Unsubmitted text stays on this screen only.</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button variant="secondary" onClick={() => { recorder.reset(); setTranscript(""); }} disabled={answerPending || (!transcript && !recording)}>
                  <RotateCcw size={15} aria-hidden /> {recording ? "Cancel recording" : "Clear answer"}
                </Button>
                <Button onClick={() => submit.mutate()} disabled={answerLocked || transcript.trim().length < 3} className="flex-1">
                  {submit.isPending ? <Loader2 size={16} className="animate-spin" aria-hidden /> : null}
                  {submitLabel(submit.isPending)}
                </Button>
              </div>
            </div>
            </>}
          </Card>

          {result && (
            <AnswerFeedback
              result={result}
              bookId={session.book_id}
              hasNext={queue.length > 0}
              nextQuestion={nextQuestion}
            />
          )}
        </div>
      )}

      {session && !current && (
        <Card className="mx-auto mt-6 max-w-xl text-center">
          <CheckCircle2 size={36} className="mx-auto text-forest" aria-hidden />
          <h2 className="mt-3 text-lg font-bold">Session complete</h2>
          <p className="mt-1 text-sm text-charcoal/70">
            {answers.length} answers · Average score {Math.round(answers.reduce((sum, a) => sum + a.evaluation.score, 0) / Math.max(1, answers.length))}%
            <br />Open a question to compare your answer with the book.
          </p>
          <div className="my-5 divide-y divide-forest/10 text-left">
            {answers.map(({ question_id, text, evaluation: ev }) => (
              <details key={question_id} className="py-3 text-sm leading-relaxed">
                <summary className="cursor-pointer font-medium">
                  <span className="mr-2 font-bold text-forest">{Math.round(ev.score)}%</span>
                  {session.questions.find(q => q.id === question_id)?.prompt}
                </summary>
                <p className="mt-3"><strong>Your answer</strong> · {text}</p>
                <p className="mt-2">{ev.feedback}</p>
                {ev.missing_concepts?.length > 0 && <p className="mt-2 text-amber-900">Revisit · {ev.missing_concepts.join(", ")}</p>}
                {ev.evidence && <blockquote className="mt-3 rounded-xl bg-sage-soft p-4">
                  {ev.recovered && <span className="mb-1 block text-xs text-charcoal/70">Related passage found using answer terms</span>}
                  {ev.evidence}
                  <a className="mt-2 block text-forest underline" href={`/reader/${session.book_id}?page=${ev.source_references?.[0]}`} target="_blank" rel="noopener">Read page {ev.source_references?.[0]} ↗</a>
                </blockquote>}
              </details>
            ))}
          </div>
          <div className="mt-4 flex justify-center gap-2">
            <Button variant="secondary" onClick={() => { setSession(null); setDoneCount(0); }}>
              New session
            </Button>
            <a href="/revision" className="inline-flex items-center gap-2 rounded-lg bg-forest px-4 py-2 text-sm font-medium text-white hover:bg-forest-deep">
              View revisions
            </a>
          </div>
        </Card>
      )}
    </Shell>
  );
}

function BrainTestPageSkeleton() {
  return (
    <>
      <h1>Brain <em>Test</em></h1>
      <p className="mt-2 max-w-2xl text-charcoal/70">
        Close the book and explain what you remember. Answer by voice or text.
      </p>
      <div className="mt-4">
        <LoadingSpinner label="Loading Brain Test…" />
      </div>
      <div aria-hidden="true" className="mt-7 grid gap-6 lg:grid-cols-[1.35fr_1fr]">
        <div className="study-card space-y-5">
          <div className="skeleton h-7 w-48 rounded-lg" />
          {[0, 1].map((i) => (
            <div key={i}>
              <div className="skeleton mb-2 h-4 w-20 rounded-full" />
              <div className="skeleton h-[46px] w-full rounded-xl" />
            </div>
          ))}
          <div className="skeleton h-4 w-4/5 rounded-full" />
          <div className="skeleton h-11 w-full rounded-full" />
        </div>
        <div className="study-instructions rounded-2xl p-6">
          <div className="skeleton h-7 w-40 rounded-lg" />
          <div className="mt-5 space-y-3">
            {[100, 90, 85].map((w, i) => (
              <div key={i} className="skeleton h-4 rounded-full" style={{ width: `${w}%` }} />
            ))}
          </div>
        </div>
      </div>
    </>
  );
}

export default function LearnPage() {
  return (
    <Suspense fallback={<Shell><BrainTestPageSkeleton /></Shell>}>
      <BrainTest />
    </Suspense>
  );
}
