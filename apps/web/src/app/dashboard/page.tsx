"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, BookOpen, Brain, CalendarClock, Upload, Clock3 } from "lucide-react";
import { api } from "@/lib/api";
import Image from "next/image";
import { Shell } from "@/components/Shell";
import { StudyTour } from "@/components/StudyTour";
import { Card, ErrorBanner, LoadingSpinner } from "@/components/ui";

interface Overview {
  due_count: number;
  continue_reading: { book_id: string; title: string; page: number; percent: number }[];
  recent_avg_score: number | null;
  answers_count: number;
  reading_sessions_today: number;
  minutes_today: number;
  goal_minutes: number;
  weak_concepts: { concept: string; lapses: number; book_id: string; title: string; page: number }[];
  book_count: number;
}

function DashboardSkeleton() {
  return (
    <div aria-hidden="true">
      <section className="study-feature mt-5">
        <div>
          <div className="skeleton h-3.5 w-28 rounded-full" />
          <div className="skeleton mt-5 h-10 w-[88%] max-w-md rounded-xl" />
          <div className="skeleton mt-3 h-10 w-[64%] max-w-sm rounded-xl" />
          <div className="skeleton mt-5 h-4 w-full max-w-md rounded-full" />
          <div className="skeleton mt-2.5 h-4 w-[78%] max-w-sm rounded-full" />
          <div className="skeleton mt-7 h-12 w-44 rounded-full" />
        </div>
        <div className="mx-auto mt-6 w-full max-w-[320px] sm:mt-0">
          <div className="skeleton aspect-[2/1] w-full rounded-2xl" />
        </div>
      </section>

      <div className="overview-stats">
        {[0, 1, 2, 3].map((i) => (
          <div key={i}>
            <div className="skeleton h-4 w-24 max-w-full rounded-full" />
            <div className="skeleton mt-3 h-9 w-16 rounded-lg" />
            <div className="skeleton mt-2.5 h-3.5 w-28 max-w-full rounded-full" />
          </div>
        ))}
      </div>

      <div className="skeleton mt-8 h-6 w-44 rounded-lg" />
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        {[0, 1].map((i) => (
          <div key={i} className="study-card flex items-center gap-5">
            <div className="skeleton h-[88px] w-16 shrink-0 rounded-r-lg rounded-l-sm" />
            <div className="min-w-0 flex-1">
              <div className="skeleton h-4 w-3/5 rounded-full" />
              <div className="skeleton mt-2.5 h-3.5 w-2/5 rounded-full" />
              <div className="skeleton mt-4 h-2 w-full rounded-full" />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function DashboardPage() {
  const overview = useQuery<Overview>({
    queryKey: ["overview"],
    queryFn: () => api.get<Overview>("/api/v1/dashboard/overview"),
  });

  const data = overview.data;
  const firstBook = !data?.book_count;
  const due = data?.due_count ?? 0;
  const stats = data && [
    { icon: CalendarClock, label: "Due for revision", value: due, note: "Daily Revision", href: "/revision" },
    { icon: Brain, label: data.answers_count > 50 ? "Recall score · last 50" : "Recall score", value: data.recent_avg_score == null ? "—" : data.recent_avg_score + "%", note: data.answers_count + " answers evaluated", href: "/analytics" },
    { icon: BookOpen, label: "Books", value: data.book_count, note: "In your library", href: "/library" },
    { icon: Clock3, label: "Reading goal", value: data.minutes_today + " / " + data.goal_minutes, note: data.minutes_today >= data.goal_minutes ? "Daily goal reached" : "Minutes today", href: "/analytics" },
  ];

  return (
    <Shell>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 data-tour="overview">Study <em>overview</em></h1>
        <Link data-tour="library" className="inline-flex items-center gap-2 text-sm font-semibold text-forest hover:underline" href="/library">
          Open library <ArrowRight size={16} aria-hidden />
        </Link>
      </div>
      {overview.isLoading && (
        <div className="mt-4">
          <LoadingSpinner label="Loading your progress…" />
          <DashboardSkeleton />
        </div>
      )}
      {overview.isError && (
        <div className="mt-6">
          <ErrorBanner message="Could not load your progress. Refresh the page to try again." />
        </div>
      )}

      {data && (
        <>
          <StudyTour />
          <section className="study-feature mt-5">
            <div>
              <h2>{firstBook ? <>Add your <em>first book.</em></> : due ? <>{Math.min(5, due)} {due === 1 ? "idea" : "ideas"} to <em>revisit.</em></> : <>Ready for a <em>Brain Test?</em></>}</h2>
              <p className="study-caption mt-3 max-w-md">
                {firstBook ? "Upload a PDF or paste your notes. Read a passage and try explaining it in your own words."
                  : due ? `Start with the next ${Math.min(due, 5)} of ${due} due. Recall each idea, then compare your answer with the book.`
                  : "Pick a chapter and answer questions from its pages to see which ideas stuck."}
              </p>
              <Link href={firstBook ? "/library" : due ? "/revision" : "/learn"}
                className="mt-6 inline-flex items-center gap-3 bg-forest px-5 py-3 text-sm text-white hover:bg-forest-deep">
                {firstBook ? <><Upload size={17} /> Add a book</> : due ? <><CalendarClock size={17} /> Start revision</> : <><Brain size={17} /> Start Brain Test</>}
              </Link>
            </div>
            <Image src="/voyage.webp" width={1100} height={550} priority sizes="(max-width: 768px) 100vw, 1100px" unoptimized alt="" />
          </section>
          <nav className="overview-stats" aria-label="Your progress">
            {stats?.map(({ icon: Icon, label, value, note, href }) => (
              <Link key={label} href={href} data-tour={Icon === Brain ? "score" : href === "/revision" ? "revision" : undefined}>
                <span className="flex items-center gap-2 text-sm font-medium"><Icon className="shrink-0 text-forest" size={17} aria-hidden />{label}</span>
                <strong>{value}</strong>
                <small>{note}</small>
              </Link>
            ))}
          </nav>

          {data.continue_reading.length > 0 && (
            <>
            <h2 className="mt-8 text-xl font-medium tracking-tight">Continue reading</h2>
            <div className="mt-3 grid gap-3 md:grid-cols-2">
              {data.continue_reading.map((b) => (
                <Link key={b.book_id} href={`/reader/${b.book_id}`} className="block">
                  <Card className="read-again flex items-center gap-5">
                    <span className="book-spine" aria-hidden>{b.title.slice(0, 1)}</span>
                    <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between">
                      <p className="font-medium">{b.title}</p>
                      <ArrowRight size={16} className="text-forest" aria-hidden />
                    </div>
                    <p className="mt-1 text-sm text-charcoal/60">
                      Page {b.page} · {Math.round(b.percent)}% through
                    </p>
                    <div className="mt-3 h-2 overflow-hidden rounded-full bg-sage">
                      <div className="h-full bg-forest" style={{ width: `${Math.min(100, b.percent)}%` }} />
                    </div>
                    </div>
                  </Card>
                </Link>
              ))}
            </div>
            </>
          )}

          {data.weak_concepts.length > 0 && (
            <>
              <h2 className="mt-8 font-semibold">Worth another look</h2>
              <p className="mt-1 text-sm text-charcoal/70">Reopen the pages behind your missed questions.</p>
              <div className="mt-3 divide-y divide-forest/10 rounded-2xl border border-forest/10 bg-white">
                {data.weak_concepts.map(w => (
                  <Link key={w.concept} href={`/reader/${w.book_id}?page=${w.page}`}
                    className="flex items-center justify-between gap-4 rounded-xl px-5 py-4 hover:bg-sage-soft">
                    <span>
                      <span className="mb-1 block text-xs font-semibold text-forest">
                        {w.title} · p. {w.page} · {w.lapses} {w.lapses === 1 ? "miss" : "misses"}
                      </span>
                      <span className="text-sm font-medium">{w.concept}</span>
                    </span>
                    <ArrowRight className="shrink-0 text-forest" size={17} aria-hidden />
                  </Link>
                ))}
              </div>
            </>
          )}
        </>
      )}
    </Shell>
  );
}
