"use client";

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, CheckCircle2, Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import { formatDate, relativeDue } from "@/lib/format";
import { Shell } from "@/components/Shell";
import { Badge, Button, Card, EmptyState, ErrorBanner, LoadingSpinner } from "@/components/ui";

interface StudyIdea {
  name: string;
  summary?: string;
  book_title?: string;
  book_id?: string;
  evidence?: string;
  mock?: boolean;
  page?: number;
}

function Source({ idea }: { idea: StudyIdea }) {
  return idea.book_title ? (
    <span className="block text-xs font-semibold text-forest">
      {idea.book_title}{idea.page ? " · Page " + idea.page : " · No verified page"}{idea.mock && " · Practice sample"}
    </span>
  ) : null;
}

interface RevisionItem {
  id: string;
  concept_id: string;
  concept: StudyIdea;
  repetitions: number;
  interval_days: number;
  lapses: number;
  next_review_at: string;
  version: number;
}

interface DuePayload {
  due: RevisionItem[];
  upcoming: RevisionItem[];
  daily_challenge: RevisionItem[];
}

interface HistoryItem {
  id: string;
  concept: StudyIdea;
  score: number;
  quality: number;
  interval_days: number;
  next_review_at: string;
  source: string;
  created_at: string;
}

function RevisionSkeleton() {
  return (
    <div aria-hidden="true">
      <div className="mt-7 flex items-center gap-2">
        <div className="skeleton h-6 w-28 rounded-lg" />
        <div className="skeleton h-5 w-8 rounded-full" />
      </div>
      <div className="review-list mt-3">
        {[0, 1, 2].map((i) => (
          <div key={i} className="study-card flex flex-wrap items-center justify-between gap-4">
            <div className="min-w-0 flex-1">
              <div className="skeleton h-3.5 w-36 max-w-full rounded-full" />
              <div className="skeleton my-2 h-5 w-2/3 max-w-sm rounded-lg" />
              <div className="skeleton mt-1 h-3.5 w-48 max-w-full rounded-full" />
            </div>
            <div className="skeleton h-10 w-24 rounded-full" />
          </div>
        ))}
      </div>
      <div className="skeleton mt-8 h-6 w-32 rounded-lg" />
      <div className="mt-3 divide-y divide-forest/10 rounded-2xl border border-forest/10 bg-white">
        {[0, 1, 2].map((i) => (
          <div key={i} className="flex items-center justify-between gap-4 px-4 py-3">
            <div className="skeleton h-4 w-1/2 rounded-full" />
            <div className="skeleton h-3.5 w-16 rounded-full" />
          </div>
        ))}
      </div>
    </div>
  );
}

export default function RevisionPage() {
  const queryClient = useQueryClient();
  const [practicing, setPracticing] = useState<RevisionItem | null>(null);
  const [answer, setAnswer] = useState("");
  const [score, setScore] = useState(70);
  const [error, setError] = useState<string | null>(null);

  const due = useQuery<DuePayload>({
    queryKey: ["due"],
    queryFn: () => api.get<DuePayload>("/api/v1/memory/due"),
  });
  const history = useQuery<HistoryItem[]>({
    queryKey: ["history"],
    queryFn: () => api.get<HistoryItem[]>("/api/v1/memory/history"),
  });

  // Single-pass Map dedupe (was O(n²) findIndex per render, incl. per keystroke).
  const recent = useMemo(() => {
    if (!history.data) return undefined;
    const byKey = new Map<string, HistoryItem>();
    for (const item of history.data) {
      const key = `${item.concept.book_title}\u0000${item.concept.name}`;
      if (!byKey.has(key)) byKey.set(key, item);
      if (byKey.size >= 10) break;
    }
    return [...byKey.values()];
  }, [history.data]);

  const review = useMutation({
    mutationFn: () =>
      api.post(`/api/v1/memory/review`, {
        concept_id: practicing?.concept_id,
        score,
        source: "daily_challenge",
        expected_version: practicing?.version,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["due"] });
      queryClient.invalidateQueries({ queryKey: ["history"] });
      setPracticing(null);
      setAnswer("");
      setError(null);
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Could not save review"),
  });

  return (
    <Shell>
      <h1>Daily <em>Revision</em></h1>
      <p className="mt-1 max-w-2xl text-sm text-charcoal/70">
        Answer the question or fill in the missing words. Check your answer before rating your recall.
      </p>

      {due.isError && (
        <div className="mt-4">
          <ErrorBanner message="Could not load your revision schedule." />
        </div>
      )}
      {error && (
        <div className="mt-4">
          <ErrorBanner message={error} />
        </div>
      )}

      {practicing ? (
        <Card className="mx-auto mt-6 max-w-xl">
          <Source idea={practicing.concept} />
          <h2 className="mt-3 text-xl font-bold">{practicing.concept.name}</h2>
          <label htmlFor="recall" className="mt-4 block text-sm font-medium">Your answer</label>
          <textarea id="recall"
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            rows={3}
            placeholder="Write your answer, or say it aloud before checking…"
            className="mt-1.5 w-full rounded-lg border border-charcoal/15 bg-sage-soft px-3 py-2 text-sm focus:border-forest focus:outline-none"
          />
          {practicing.concept.summary && (
            <details className="mt-3 rounded-xl bg-sage-soft p-4 text-sm leading-relaxed">
              <summary className="cursor-pointer font-semibold text-forest">Check your answer</summary>
              {practicing.concept.evidence && <blockquote className="mt-2">{practicing.concept.evidence}</blockquote>}
              {practicing.concept.page && practicing.concept.book_id && (
                <a className="text-forest underline underline-offset-4" target="_blank" rel="noopener"
                  href={`/reader/${practicing.concept.book_id}?page=${practicing.concept.page}`}>Read page {practicing.concept.page} ↗</a>
              )}
              {!practicing.concept.mock && <p className="mt-2">AI grading hints · {practicing.concept.summary}</p>}
            </details>
          )}
          <label className="mt-4 block text-sm font-medium text-charcoal/80">
            How well did you recall it? <span className="font-bold text-forest">{score}/100</span>
          </label>
          <input
            type="range"
            min={0}
            max={100}
            step={5}
            value={score}
            onChange={(e) => setScore(Number(e.target.value))}
            className="mt-2 w-full accent-forest"
            aria-label="Recall score"
          />
          <div className="flex justify-between text-xs text-charcoal/50">
            <span>0 — blank</span>
            <span>50 — fuzzy</span>
            <span>100 — perfect</span>
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => setPracticing(null)}>Cancel</Button>
            <Button onClick={() => review.mutate()} disabled={review.isPending} className="flex-1">
              {review.isPending ? <Loader2 size={16} className="animate-spin" aria-hidden /> : <CheckCircle2 size={16} aria-hidden />}
              Save review &amp; reschedule
            </Button>
          </div>
        </Card>
      ) : due.data ? (
        <>
          <h2 className="mt-7 font-semibold">Due now <span className="text-forest">({due.data.due.length})</span></h2>
          {due.data.due.length > due.data.daily_challenge.length && (
            <p className="mt-1 text-sm text-charcoal/70">Showing the next {due.data.daily_challenge.length}. Each review brings another idea into the list.</p>
          )}
          {due.data.daily_challenge.length === 0 ? (
            <div className="mt-3">
              <EmptyState title="Nothing due right now">
                <a href="/learn" className="underline">Take a Brain Test</a> to add concepts to your schedule.
              </EmptyState>
            </div>
          ) : (
            <div className="review-list mt-3">
              {due.data.daily_challenge.map((item) => (
                <Card key={item.id} className="flex flex-wrap items-center justify-between gap-4">
                  <div className="flex flex-1 flex-wrap items-center gap-4">
                    <div>
                      <Source idea={item.concept} />
                      <p className="my-1 text-base font-semibold">{item.concept.name}</p>
                      <p className="mt-0.5 flex items-center gap-1 text-xs text-charcoal/60">
                        <CalendarClock size={12} aria-hidden /> {relativeDue(item.next_review_at)} ·{" "}
                        {formatDate(item.next_review_at)}
                      </p>
                    </div>
                  </div>
                  <Button className="max-sm:w-full" onClick={() => { setAnswer(""); setScore(70); setPracticing(item); }}>
                    Practice
                  </Button>
                </Card>
              ))}
            </div>
          )}

          {due.data.upcoming.length > 0 && (
            <>
              <h2 className="mt-8 font-semibold">Coming up</h2>
              <ul className="mt-3 divide-y divide-forest/10 rounded-2xl border border-forest/10 bg-white">
                {due.data.upcoming.map((item) => (
                  <li key={item.id} className="flex items-center justify-between px-4 py-3">
                    <span className="font-medium"><Source idea={item.concept} />{item.concept.name}</span>
                    <span className="text-sm text-charcoal/60">{relativeDue(item.next_review_at)}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      ) : due.isLoading ? (
        <div className="mt-6">
          <LoadingSpinner label="Loading your schedule…" />
          <RevisionSkeleton />
        </div>
      ) : null}

      {recent && recent.length > 0 && (
        <>
          <h2 className="mt-8 font-semibold">Recently reviewed ideas</h2>
          <ul className="mt-3 divide-y divide-forest/10 rounded-2xl border border-forest/10 bg-white">
            {recent.map((h) => (
              <li key={h.id} className="flex flex-wrap items-center gap-2 px-4 py-3 text-sm">
                <span className="flex-1 font-medium"><Source idea={h.concept} />{h.concept.name}</span>
                <Badge tone={h.score >= 75 ? "forest" : h.score >= 40 ? "amber" : "red"}>{Math.round(h.score)}</Badge>
                <span className="text-charcoal/60">
                  next in {h.interval_days}d · {h.source.replace("_", " ")}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Shell>
  );
}
