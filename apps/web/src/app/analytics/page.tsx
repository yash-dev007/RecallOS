"use client";

import { useQuery } from "@tanstack/react-query";
import { BookOpen, Brain, Clock3 } from "lucide-react";
import { api } from "@/lib/api";
import { Shell } from "@/components/Shell";
import { Card, EmptyState, ErrorBanner, LoadingSpinner } from "@/components/ui";

interface ReadingStats {
  total_minutes: number;
  total_pages: number;
  sessions: number;
  by_day: { day: string; minutes: number }[];
}

interface RetentionStats {
  answers: number;
  score_bands: Record<string, number>;
  average_score: number | null;
  recent_reviews: { score: number; quality: number; next_review_at: string; created_at: string }[];
}

function Bar({ label, value, max, suffix }: { label: string; value: number; max: number; suffix?: string }) {
  const pct = max > 0 ? Math.round((value / max) * 100) : 0;
  return (
    <div className="flex items-center gap-3 text-sm">
      <span className="w-20 shrink-0 text-charcoal/70">{label}</span>
      <div className="h-3 flex-1 overflow-hidden rounded-full bg-sage">
        <div className="h-full rounded-full bg-forest transition-all" style={{ width: `${pct}%` }} />
      </div>
      <span className="w-16 shrink-0 text-right font-medium">
        {value}
        {suffix}
      </span>
    </div>
  );
}

export default function AnalyticsPage() {
  const reading = useQuery<ReadingStats>({
    queryKey: ["reading-stats"],
    queryFn: () => api.get<ReadingStats>("/api/v1/dashboard/reading-statistics"),
  });
  const retention = useQuery<RetentionStats>({
    queryKey: ["retention-stats"],
    queryFn: () => api.get<RetentionStats>("/api/v1/dashboard/retention-statistics"),
  });

  const bandMax = retention.data ? Math.max(1, ...Object.values(retention.data.score_bands)) : 1;
  const days = reading.data?.by_day.slice(-7) ?? [];
  const dayMax = Math.max(1, ...days.map(d => d.minutes));

  return (
    <Shell>
      <h1 className="text-2xl font-bold">Analytics</h1>
      <p className="mt-1 text-sm text-charcoal/70">
        Reading time pauses when you leave the tab or stay idle for 90 seconds. Older sessions may include estimates. Brain Test scores are AI estimates.
      </p>

      {(reading.isError || retention.isError) && (
        <div className="mt-4">
          <ErrorBanner message="Could not load analytics." />
        </div>
      )}

      {(reading.isLoading || retention.isLoading) && (
        <div className="mt-4">
          <LoadingSpinner label="Loading analytics…" />
        </div>
      )}

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="flex items-center gap-2 font-semibold">
            <BookOpen size={17} className="text-forest" aria-hidden /> Reading
          </h2>
          {reading.data ? (
            <>
              <div className="reading-totals mt-5 grid grid-cols-3 gap-2 text-center">
                <div>
                  <p className="text-2xl font-bold text-forest-deep">{Math.round(reading.data.total_minutes)}</p>
                  <p className="text-xs text-charcoal/60">minutes</p>
                </div>
                <div>
                  <p className="text-2xl font-bold text-forest-deep">{reading.data.total_pages}</p>
                  <p className="text-xs text-charcoal/60">page turns</p>
                </div>
                <div>
                  <p className="text-2xl font-bold text-forest-deep">{reading.data.sessions}</p>
                  <p className="text-xs text-charcoal/60">sessions</p>
                </div>
              </div>
              <div className="mt-5 space-y-2">
                <p className="flex items-center gap-1.5 text-sm font-medium text-charcoal/70">
                  <Clock3 size={14} aria-hidden /> Minutes per day
                </p>
                {reading.data.by_day.length === 0 ? (
                  <p className="text-sm text-charcoal/50">No reading sessions recorded yet.</p>
                ) : (
                  <ol className="reading-chart">
                    {days.map(d => (
                      <li key={d.day} title={d.day}>
                        <span>{Math.round(d.minutes)}m</span>
                        <div style={{ height: `${(d.minutes / dayMax) * 120}px` }} />
                        <span>{d.day.slice(5)}</span>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            </>
          ) : reading.isLoading ? (
            <div aria-hidden="true">
              <div className="reading-totals mt-5 grid grid-cols-3 gap-2">
                {[0, 1, 2].map((i) => (
                  <div key={i} className="flex flex-col items-center">
                    <div className="skeleton h-8 w-12 rounded-lg" />
                    <div className="skeleton mt-2 h-3 w-14 rounded-full" />
                  </div>
                ))}
              </div>
              <div className="mt-5">
                <div className="skeleton h-4 w-36 rounded-full" />
                <div className="mt-4 flex h-[140px] items-end gap-3 px-2">
                  {[45, 80, 35, 95, 60, 70, 50].map((h, i) => (
                    <div key={i} className="skeleton flex-1 rounded-t-lg" style={{ height: `${h}%` }} />
                  ))}
                </div>
              </div>
            </div>
          ) : null}
        </Card>

        <Card>
          <h2 className="flex items-center gap-2 font-semibold">
            <Brain size={17} className="text-forest" aria-hidden /> Recall &amp; retention
          </h2>
          {retention.data ? (
            <>
              <div className="reading-totals mt-5 flex flex-wrap items-baseline gap-2">
                <p className="text-3xl font-bold text-forest-deep">{retention.data.average_score ?? "—"} / 100</p>
                <p className="text-sm text-charcoal/60">
                  average score · {retention.data.answers} answer{retention.data.answers === 1 ? "" : "s"}
                </p>
              </div>
              <div className="mt-5 space-y-2">
                <p className="text-sm font-medium text-charcoal/70">Score distribution</p>
                {Object.entries(retention.data.score_bands).map(([band, count]) => (
                  <Bar key={band} label={band} value={count} max={bandMax} />
                ))}
              </div>
              {retention.data.answers === 0 && (
                <p className="mt-3 text-sm text-charcoal/50">
                  No Brain Test answers yet — finish a session to see retention trends.
                </p>
              )}
            </>
          ) : retention.isLoading ? (
            <div aria-hidden="true">
              <div className="reading-totals mt-5 flex flex-wrap items-baseline gap-2">
                <div className="skeleton h-9 w-28 rounded-lg" />
                <div className="skeleton h-4 w-40 rounded-full" />
              </div>
              <div className="mt-5 space-y-3">
                <div className="skeleton h-4 w-32 rounded-full" />
                {[0, 1, 2, 3].map((i) => (
                  <div key={i} className="flex items-center gap-3">
                    <div className="skeleton h-4 w-20 shrink-0 rounded-full" />
                    <div className="skeleton h-3 flex-1 rounded-full" />
                    <div className="skeleton h-4 w-8 shrink-0 rounded-full" />
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </Card>
      </div>

      {retention.data && retention.data.answers === 0 && reading.data && reading.data.sessions === 0 && (
        <div className="mt-6">
          <EmptyState title="Your first study session">
            <a href="/library" className="underline">Open your library</a> to start tracking reading time and recall scores.
          </EmptyState>
        </div>
      )}
    </Shell>
  );
}
