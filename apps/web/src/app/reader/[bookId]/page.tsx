"use client";

import { memo, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Bookmark,
  Brain,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Highlighter,
  Loader2,
  PanelLeft,
  PanelRight,
  Send,
  Square,
  StickyNote,
  Trash2,
  Volume2,
  X,
} from "lucide-react";
import { api, type Book, type Chapter, type UserProfile } from "@/lib/api";
import { LANGUAGES } from "@/lib/format";
import { splitParagraphs } from "@/lib/text";
import { useReadingSession } from "@/hooks/useReadingSession";
import { useSpeechPlayback, type SpeechState } from "@/hooks/useSpeechPlayback";
import { Shell } from "@/components/Shell";
import { Dictation } from "@/components/Dictation";
import { Badge, Button, ErrorBanner, Select } from "@/components/ui";

interface PageData {
  book_id: string;
  page: number;
  text: string;
  needs_ocr: boolean;
  chapter_id: string | null;
  total_pages: number;
}

interface Annotation {
  id: string;
  kind: string;
  page: number;
  quoted_text: string;
  body: string;
  color: string;
}

interface TutorResponse {
  mode: string;
  language: string;
  text: string;
  source_references: { chunk_id?: string; page: number }[];
  ai_mode: string;
}

const MODES = [
  { id: "explain", label: "Explain" },
  { id: "simplify", label: "Simplify" },
  { id: "translate", label: "Translate" },
  { id: "example", label: "Example" },
  { id: "ask", label: "Ask" },
] as const;

type TutorModeId = (typeof MODES)[number]["id"];
type AnnotationKind = "bookmark" | "highlight" | "note";

function formatClock(secs: number, paused: boolean): string {
  return `${paused ? "Paused" : "Reading"} · ${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
}

function annotationLabel(kind: AnnotationKind, pending: AnnotationKind | undefined, page: number): string {
  if (pending === kind) return "Saving…";
  if (kind === "highlight") return "Highlight";
  if (kind === "bookmark") return `Bookmark p.${page}`;
  return "Save note";
}

function tutorActionLabel(mode: TutorModeId, selection: string, pending: boolean): string {
  if (pending) return "Thinking…";
  if (mode === "ask") return "Ask from book";
  if (selection.trim()) return `${MODES.find((m) => m.id === mode)?.label ?? "Explain"} selection`;
  return "Select text first";
}

function PageText({ loading, error, needsOcr, text }: {
  loading: boolean;
  error: boolean;
  needsOcr: boolean;
  text: string;
}) {
  if (loading) {
    return (
      <div role="status" aria-live="polite">
        <span className="sr-only">Loading page…</span>
        <div aria-hidden="true" className="reading-text">
          <div className="skeleton mb-4 h-4 w-1/3 rounded-full" />
          {[100, 96, 92, 100, 88, 95, 70, 100, 60].map((w, i) => (
            <div key={i} className="skeleton my-3 h-4 rounded-full" style={{ width: `${w}%` }} />
          ))}
        </div>
      </div>
    );
  }
  if (error) {
    return <ErrorBanner message="Could not load this page. Check your connection and try turning the page again." />;
  }
  const paragraphs = splitParagraphs(text);
  const body = paragraphs.length
    ? paragraphs.map((para, i) => <p key={i} className="reading-text mt-4">{para}</p>)
    : <p className="reading-text mt-4">No text on this page.</p>;
  if (!needsOcr) return <>{body}</>;
  return (
    <div>
      <ErrorBanner message="This page appears to be scanned and has little extractable text (OCR required)." />
      {body}
    </div>
  );
}

function ListenButton({ state, onClick }: { state: SpeechState; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      disabled={state === "loading"}
      aria-busy={state === "loading"}
      className="inline-flex items-center gap-1.5 rounded-lg bg-forest px-2.5 py-1.5 text-xs font-medium text-white hover:bg-forest-deep disabled:cursor-wait disabled:opacity-70"
    >
      {state === "loading"
        ? <Loader2 size={13} className="animate-spin" aria-hidden />
        : state === "playing"
          ? <Square size={12} fill="currentColor" aria-hidden />
          : <Volume2 size={13} aria-hidden />}
      {state === "loading" ? "Preparing…" : state === "playing" ? "Stop" : "Listen"}
    </button>
  );
}

function ExplanationSkeleton() {
  return (
    <div className="reader-explanation" role="status" aria-busy="true">
      <span className="sr-only">Preparing explanation…</span>
      <div className="flex items-center justify-between gap-3">
        <div className="skeleton h-4 w-44" />
        <div className="skeleton h-8 w-24 rounded-lg" />
      </div>
      <div className="skeleton mt-4 h-6 w-56 max-w-full" />
      <div className="mt-5 grid gap-3">
        {[100, 94, 98, 88, 96, 72].map((width, index) => (
          <div key={index} className="skeleton h-4" style={{ width: `${width}%` }} />
        ))}
      </div>
    </div>
  );
}

const ExplanationCard = memo(function ExplanationCard({ result, state, note, onListen, onClose }: {
  result: TutorResponse;
  state: SpeechState;
  note: string | null;
  onListen: () => void;
  onClose: () => void;
}) {
  const cardRef = useRef<HTMLElement>(null);
  const languageLabel = LANGUAGES.find((item) => item.code === result.language)?.label ?? result.language;
  const paragraphs = result.text.split(/\n{2,}/).map((part) => part.trim()).filter(Boolean);

  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    cardRef.current?.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "nearest" });
  }, [result.text]);

  return (
    <article ref={cardRef} className="reader-explanation" aria-label="Tutor explanation">
      <header className="reader-explanation-head">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wide text-forest">
            {result.mode} · {languageLabel}
          </p>
          <h2 className="mt-1 text-xl">Explanation</h2>
          <p role="status" className="reader-explanation-status">
            <CheckCircle2 size={14} aria-hidden /> Explanation generated — read below or press Listen.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <ListenButton state={state} onClick={onListen} />
          <button
            type="button"
            onClick={onClose}
            aria-label="Close explanation"
            className="rounded-lg p-1.5 text-charcoal/50 hover:bg-sage hover:text-forest"
          >
            <X size={16} aria-hidden />
          </button>
        </div>
      </header>
      <div lang={result.language} className="reader-explanation-text">
        {(paragraphs.length ? paragraphs : [result.text]).map((paragraph, index) => (
          <p key={index}>{paragraph}</p>
        ))}
      </div>
      <footer className="reader-explanation-footer">
        {note && <p>{note}</p>}
        {result.source_references.length > 0 && (
          <p>Sources: {result.source_references.map((ref) => `p.${ref.page}`).join(", ")}</p>
        )}
        <p>{result.ai_mode === "mock" ? "Mock AI" : "Sarvam 105B"}</p>
      </footer>
    </article>
  );
});

export default function ReaderPage() {
  const params = useParams<{ bookId: string }>();
  const bookId = params.bookId;
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [initializedPage, setInitializedPage] = useState(false);
  const [selection, setSelection] = useState("");
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<UserProfile>("/api/v1/me") });
  const [override, setLanguage] = useState<string>();
  const language = override ?? me.data?.preferences.explanation_language ?? "mr-IN";
  const [mode, setMode] = useState<(typeof MODES)[number]["id"]>("explain");
  const [question, setQuestion] = useState("");
  const speech = useSpeechPlayback();
  const [showChapters, setShowChapters] = useState(true);
  const [showTutor, setShowTutor] = useState(true);
  const [noteText, setNoteText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const readingRef = useRef<HTMLDivElement>(null);

  const book = useQuery<Book>({ queryKey: ["book", bookId], queryFn: () => api.get<Book>(`/api/v1/books/${bookId}`) });
  const chapters = useQuery<Chapter[]>({
    queryKey: ["chapters", bookId],
    queryFn: () => api.get<Chapter[]>(`/api/v1/books/${bookId}/chapters`),
  });
  const pageData = useQuery<PageData>({
    queryKey: ["page", bookId, page],
    queryFn: () => api.get<PageData>(`/api/v1/books/${bookId}/pages/${page}`),
  });

  // Prefetch neighbouring pages so turns (and flip-backs) render instantly.
  useEffect(() => {
    const total = pageData.data?.total_pages;
    if (!total) return;
    for (const n of [page - 1, page + 1]) {
      if (n >= 1 && n <= total) {
        void queryClient.prefetchQuery({
          queryKey: ["page", bookId, n],
          queryFn: () => api.get<PageData>(`/api/v1/books/${bookId}/pages/${n}`),
        });
      }
    }
  }, [page, pageData.data?.total_pages, bookId, queryClient]);
  const annotations = useQuery<Annotation[]>({
    queryKey: ["annotations", bookId],
    queryFn: () => api.get<Annotation[]>(`/api/v1/books/${bookId}/annotations`),
  });

  // Opening a citation leaves saved progress alone until the reader turns a page.
  useEffect(() => {
    if (book.data && !initializedPage) {
      const cited = Number(new URLSearchParams(window.location.search).get("page"));
      const valid = Number.isInteger(cited) && cited > 0 && cited <= book.data.page_count;
      setPage(valid ? cited : Math.max(1, book.data.progress?.page ?? 1));
      setInitializedPage(true);
    }
  }, [book.data, initializedPage]);

  const clockRef = useRef<HTMLSpanElement>(null);
  const { savePage, syncError } = useReadingSession(bookId, initializedPage, (secs, pausedNow) => {
    if (clockRef.current) clockRef.current.textContent = formatClock(secs, pausedNow);
  });

  function goToPage(n: number) {
    const total = book.data?.page_count ?? pageData.data?.total_pages ?? 1;
    const next = Math.min(Math.max(1, n), Math.max(1, total));
    if (next === page) return;
    speech.reset();
    setSelection("");
    tutor.reset();
    setPage(next);
    savePage.current(next);
    readingRef.current?.scrollTo({ top: 0 });
  }

  const captureSelection = useCallback(() => {
    const text = window.getSelection()?.toString().trim() ?? "";
    if (text.length >= 12) setSelection(text);
  }, []);

  const tutor = useMutation({
    mutationFn: () =>
      api.post<TutorResponse>("/api/v1/tutor/" + mode, {
        text: selection,
        question: mode === "ask" ? question : "",
        language,
        page,
        book_id: bookId,
      }),
    onMutate: () => {
      speech.reset();
    },
    onSuccess: () => {
      setError(null);
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Tutor request failed"),
  });

  const tutorOut = tutor.data;
  const listen = useCallback(() => {
    if (!tutorOut) return;
    void speech.play(tutorOut.text, tutorOut.language, {
      bulbul: "Playing audio.",
      browser: "Playing with your browser's voice (mock mode — Bulbul runs in live mode).",
    });
  }, [tutorOut, speech]);
  const closeExplanation = useCallback(() => {
    speech.reset();
    tutor.reset();
  }, [speech, tutor]);

  const addAnnotation = useMutation({
    mutationFn: (kind: "bookmark" | "highlight" | "note") =>
      api.post("/api/v1/annotations", {
        book_id: bookId,
        kind,
        page,
        quoted_text: selection,
        body: kind === "note" ? noteText : "",
      }),
    onSuccess: (_, kind) => {
      queryClient.invalidateQueries({ queryKey: ["annotations", bookId] });
      if (kind === "note") setNoteText("");
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Could not save"),
  });

  const deleteAnnotation = useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/annotations/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["annotations", bookId] }),
  });

  const totalPages = book.data?.page_count ?? 0;
  const currentChapter = chapters.data?.find((c) => page >= c.start_page && page <= c.end_page);

  return (
    <Shell>
      <div className="reader-tools flex flex-wrap items-center gap-3">
        <Link href="/library" className="inline-flex items-center gap-1 text-sm font-medium text-forest">
          <ArrowLeft size={15} aria-hidden /> Library
        </Link>
        <h1 className="min-w-0 flex-1 truncate text-xl font-bold" title={book.data?.title}>
          {book.data?.title ?? (
            <span className="skeleton inline-block h-5 w-48 max-w-full rounded-lg align-middle">
              <span className="sr-only">Loading book…</span>
            </span>
          )}
        </h1>
        <Badge tone="sage">
          Page {page} / {totalPages || "…"}
        </Badge>
        <span ref={clockRef} className="text-xs font-medium tabular-nums text-charcoal/70" title="Pauses when this tab loses focus or after 90 seconds without interaction">
          Reading · 0:00
        </span>
        <button
          aria-label="Toggle chapters panel" aria-pressed={showChapters}
          onClick={() => setShowChapters((v) => !v)}
          className="rounded-lg border border-forest/15 bg-white p-2 hover:bg-sage-soft"
        >
          <PanelLeft size={16} aria-hidden />
        </button>
        <button
          aria-label="Toggle tutor panel" aria-pressed={showTutor}
          onClick={() => setShowTutor((v) => !v)}
          className="rounded-lg border border-forest/15 bg-white p-2 hover:bg-sage-soft"
        >
          <PanelRight size={16} aria-hidden />
        </button>
        <Link
          href={`/learn?bookId=${bookId}${currentChapter ? `&chapterId=${currentChapter.id}` : ""}`}
          className="inline-flex items-center gap-2 rounded-lg bg-forest px-4 py-2 text-sm font-medium text-white hover:bg-forest-deep"
        >
          <Brain size={16} aria-hidden /> Start Brain Test
        </Link>
      </div>

      {syncError && <ErrorBanner message="Reading progress hasn't synced. Retrying automatically." />}
      {book.data?.status !== "ready" && book.data && (
        <div className="mt-4">
          <ErrorBanner message={`This book is ${book.data.status.replace("_", " ")}. ${book.data.error_message}`} />
        </div>
      )}
      {error && (
        <div className="mt-4">
          <ErrorBanner message={error} />
        </div>
      )}

      <progress className="study-progress mt-5" aria-label="Reading progress" value={page} max={Math.max(page, totalPages || 1)} />
      <div className="reader-body mt-5 flex flex-col items-start gap-4 xl:flex-row">
        {showChapters && (
          <aside aria-label="Chapters" className="w-full xl:w-48 xl:shrink-0 rounded-2xl border border-forest/10 bg-white p-4">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-charcoal/60">Chapters</h2>
            <ul className="mt-3 space-y-1">
              {(chapters.data ?? []).map((c) => (
                <li key={c.id}>
                  <button
                    onClick={() => goToPage(c.start_page)}
                    className={`w-full rounded-lg px-3 py-2 text-left text-sm ${
                      currentChapter?.id === c.id ? "bg-sage font-medium text-forest-deep" : "hover:bg-sage-soft"
                    }`}
                  >
                    {c.title}
                    <span className="block text-xs text-charcoal/50">
                      p. {c.start_page}–{c.end_page}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            <h2 className="mt-5 text-sm font-semibold uppercase tracking-wide text-charcoal/60">Your marks</h2>
            <ul className="mt-2 space-y-1.5 text-sm">
              {(annotations.data ?? []).slice(0, 12).map((a) => (
                <li key={a.id} className="group flex items-start gap-1">
                  <button onClick={() => goToPage(a.page)} className="flex-1 text-left hover:text-forest">
                    <span className="capitalize text-charcoal/60">{a.kind}</span> · p.{a.page}
                    {a.quoted_text && <span className="block truncate text-xs text-charcoal/70">“{a.quoted_text}”</span>}
                    {a.body && <span className="block truncate text-xs text-charcoal/70">{a.body}</span>}
                  </button>
                  <button
                    aria-label="Delete mark"
                    onClick={() => deleteAnnotation.mutate(a.id)}
                    className="rounded p-1 text-charcoal/40 hover:text-red-700"
                  >
                    <Trash2 size={13} aria-hidden />
                  </button>
                </li>
              ))}
              {(annotations.data ?? []).length === 0 && <li className="text-xs text-charcoal/50">No bookmarks, highlights or notes yet.</li>}
            </ul>
          </aside>
        )}

        <div className="reader-main min-w-0 w-full flex-1 space-y-4">
        <section className="w-full min-w-0 rounded-2xl bg-white px-5 py-6 md:px-8">
          <div ref={readingRef} onMouseUp={captureSelection} onTouchEnd={captureSelection}>
            <PageText
              loading={pageData.isLoading}
              error={pageData.isError}
              needsOcr={Boolean(pageData.data?.needs_ocr)}
              text={pageData.data?.text ?? ""}
            />
          </div>
          <p className="mt-4 text-xs text-charcoal/50">Select a paragraph to ask the tutor about it.</p>
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-forest/10 pt-4">
            <Button variant="secondary" onClick={() => goToPage(page - 1)} disabled={page <= 1}>
              <ChevronLeft size={16} aria-hidden /> Previous
            </Button>
            <span className="text-sm text-charcoal/60">
              {Math.round((page / Math.max(1, totalPages)) * 100)}% through
            </span>
            <Button variant="secondary" onClick={() => goToPage(page + 1)} disabled={totalPages > 0 && page >= totalPages}>
              Next <ChevronRight size={16} aria-hidden />
            </Button>
          </div>
        </section>
        {tutor.isPending && <ExplanationSkeleton />}
        {!tutor.isPending && tutorOut && (
          <ExplanationCard
            result={tutorOut}
            state={speech.state}
            note={speech.note}
            onListen={listen}
            onClose={closeExplanation}
          />
        )}
        </div>

        {showTutor && (
          <aside aria-label="Reading tutor" className="w-full xl:w-[300px] xl:shrink-0 rounded-2xl border border-forest/10 bg-white p-4">
            <h2 className="font-semibold">Reading tutor</h2>
            <div className="mt-3">
              <Select label="Explanation language" value={language} onChange={(e) => setLanguage(e.target.value)}>
                {LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code}>{l.label}</option>
                ))}
              </Select>
            </div>

            <div className="mt-3">
              <p className="mb-1.5 text-sm font-medium text-charcoal/80">Selected passage</p>
              <textarea
                aria-label="Selected passage"
                value={selection}
                onChange={(e) => setSelection(e.target.value)}
                rows={4}
                placeholder="Select text in the reader, or type/paste a paragraph here…"
                className="w-full rounded-lg border border-charcoal/15 bg-sage-soft px-3 py-2 text-sm focus:border-forest focus:outline-none"
              />
              <div className="mt-2 flex flex-wrap gap-1.5">
                <button
                  onClick={() => addAnnotation.mutate("highlight")}
                  disabled={!selection || addAnnotation.isPending}
                  className="inline-flex items-center gap-1 rounded-lg bg-sage px-2.5 py-1.5 text-xs font-medium text-forest-deep disabled:opacity-40"
                >
                  <Highlighter size={13} aria-hidden />{" "}
                  {annotationLabel("highlight", addAnnotation.isPending ? addAnnotation.variables : undefined, page)}
                </button>
                <button
                  onClick={() => addAnnotation.mutate("bookmark")}
                  disabled={addAnnotation.isPending}
                  className="inline-flex items-center gap-1 rounded-lg bg-sage px-2.5 py-1.5 text-xs font-medium text-forest-deep disabled:opacity-40"
                >
                  <Bookmark size={13} aria-hidden />{" "}
                  {annotationLabel("bookmark", addAnnotation.isPending ? addAnnotation.variables : undefined, page)}
                </button>
                <button
                  onClick={() => addAnnotation.mutate("note")}
                  disabled={!(noteText.trim() || selection.trim()) || addAnnotation.isPending}
                  className="inline-flex items-center gap-1 rounded-lg bg-sage px-2.5 py-1.5 text-xs font-medium text-forest-deep disabled:opacity-40"
                  title={noteText.trim() || selection.trim() ? undefined : "Type a note below or select text first"}
                >
                  <StickyNote size={13} aria-hidden />{" "}
                  {annotationLabel("note", addAnnotation.isPending ? addAnnotation.variables : undefined, page)}
                </button>
              </div>
              <input
                aria-label="Note text"
                value={noteText}
                onChange={(e) => setNoteText(e.target.value)}
                placeholder="Note text (optional)…"
                className="mt-2 w-full rounded-lg border border-charcoal/15 px-3 py-1.5 text-sm focus:border-forest focus:outline-none"
              />
            </div>

            <div className="mt-4 flex flex-wrap gap-1.5" role="tablist" aria-label="Tutor mode">
              {MODES.map((m) => (
                <button
                  key={m.id}
                  role="tab"
                  aria-selected={mode === m.id}
                  onClick={() => setMode(m.id)}
                  className={`rounded-lg px-3 py-1.5 text-sm font-medium ${
                    mode === m.id ? "bg-forest text-white" : "bg-sage text-forest-deep hover:bg-sage/70"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            {mode === "ask" && (
              <input
                aria-label="Tutor question"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Your question about this book…"
                className="mt-3 w-full rounded-lg border border-charcoal/15 px-3 py-2 text-sm focus:border-forest focus:outline-none"
              />
            )}

            <Dictation key={bookId} setNote={setNoteText} setQuestion={(value) => { setMode("ask"); setQuestion(value); }}
              disabled={addAnnotation.isPending || tutor.isPending} />
            <p className="mt-2 text-xs text-charcoal/70">Live dictation sends audio to Sarvam. Review before inserting.</p>
            <SearchUpgrade key={`search-${bookId}`} bookId={bookId} available={book.data?.can_reindex} />
            <Button
              className="mt-4 w-full"
              disabled={(mode === "ask" ? !question.trim() : !selection.trim()) || tutor.isPending}
              onClick={() => tutor.mutate()}
            >
              {tutor.isPending ? <Loader2 size={16} className="animate-spin" aria-hidden /> : <Send size={15} aria-hidden />}
              {tutorActionLabel(mode, selection, tutor.isPending)}
            </Button>
            {mode !== "ask" && !selection.trim() && (
              <p className="mt-2 text-xs text-charcoal/60">Highlight text on the page (or type a passage above) to use this.</p>
            )}

            <p className="mt-3 text-xs text-charcoal/60">
              Your explanation opens in its own panel below the page.
            </p>
          </aside>
        )}
      </div>

      <div className="mt-5 flex items-center justify-between rounded-2xl border border-forest/10 bg-white px-5 py-3">
        <p className="text-sm text-charcoal/70">
          {currentChapter ? `Chapter: ${currentChapter.title}` : "Ready when you are."}
        </p>
        <Link
          href={`/learn?bookId=${bookId}${currentChapter ? `&chapterId=${currentChapter.id}` : ""}`}
          className="inline-flex items-center gap-2 text-sm font-medium text-forest hover:underline"
        >
          <Brain size={16} aria-hidden /> Test yourself on this chapter →
        </Link>
      </div>
    </Shell>
  );
}


function SearchUpgrade({ bookId, available }: { bookId: string; available?: boolean }) {
  const queryClient = useQueryClient();
  const reindex = useMutation({
    mutationFn: () => api.post(`/api/v1/books/${bookId}/reindex`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["book", bookId] }),
  });

  if (reindex.isSuccess) return <p role="status">Search upgrade started — it runs in the background and will finish shortly.</p>;
  if (!available) return null;
  return (
    <div className="mt-3 space-y-2 text-sm">
      <Button variant="secondary" disabled={reindex.isPending} onClick={() => {
        if (window.confirm("Send this book's text to Sarvam to upgrade its search index? This can use credits.")) {
          reindex.mutate();
        }
      }}>{reindex.isPending ? "Indexing..." : "Upgrade book search"}</Button>
      {reindex.isError && <ErrorBanner message="Indexing failed. The existing search index is intact." />}
    </div>
  );
}
