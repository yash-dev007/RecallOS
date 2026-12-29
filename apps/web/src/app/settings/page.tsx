"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, clearToken, formatApiError, type UserProfile } from "@/lib/api";
import { LANGUAGES, TTS_VOICES } from "@/lib/format";
import { requestTour } from "@/lib/tour";
import { Shell } from "@/components/Shell";
import { Button, Card, ErrorBanner, Input, LoadingSpinner, Select } from "@/components/ui";

const TIMEZONES = ["Asia/Kolkata", "Asia/Dubai", "Europe/London", "America/New_York", "UTC"];

function SettingsSkeleton() {
  return (
    <div aria-hidden="true" className="mt-6 grid items-start gap-5 xl:grid-cols-[1.4fr_1fr]">
      <div className="study-card space-y-4">
        <div className="skeleton h-7 w-24 rounded-lg" />
        {[0, 1].map((i) => (
          <div key={i}>
            <div className="skeleton mb-2 h-4 w-24 rounded-full" />
            <div className="skeleton h-[46px] w-full rounded-xl" />
          </div>
        ))}
        <div className="skeleton h-7 w-44 rounded-lg" />
        <div className="grid gap-4 sm:grid-cols-2">
          {[0, 1, 2, 3].map((i) => (
            <div key={i}>
              <div className="skeleton mb-2 h-4 w-28 rounded-full" />
              <div className="skeleton h-[46px] w-full rounded-xl" />
            </div>
          ))}
        </div>
        {[0, 1].map((i) => (
          <div key={i}>
            <div className="skeleton mb-2 h-4 w-36 rounded-full" />
            <div className="skeleton h-[46px] w-full rounded-xl" />
          </div>
        ))}
        <div className="skeleton h-10 w-40 rounded-full" />
      </div>
      <div className="space-y-5">
        <div className="study-card">
          <div className="skeleton h-7 w-36 rounded-lg" />
          <div className="skeleton mt-3 h-10 w-32 rounded-full" />
        </div>
        <div className="study-card">
          <div className="skeleton h-6 w-20 rounded-lg" />
          <div className="mt-4 space-y-2.5">
            {[100, 90, 80, 85].map((w, i) => (
              <div key={i} className="skeleton h-3.5 rounded-full" style={{ width: `${w}%` }} />
            ))}
          </div>
        </div>
        <div className="study-card border-red-200">
          <div className="skeleton h-6 w-32 rounded-lg" />
          <div className="skeleton mt-3 h-4 w-full rounded-full" />
          <div className="skeleton mt-2 h-4 w-3/4 rounded-full" />
          <div className="skeleton mt-3 h-10 w-36 rounded-full" />
        </div>
      </div>
    </div>
  );
}

export default function SettingsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const me = useQuery<UserProfile>({ queryKey: ["me"], queryFn: () => api.get<UserProfile>("/api/v1/me") });

  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: (values: Record<string, unknown>) => api.patch<UserProfile>("/api/v1/me/preferences", values),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["me"] });
      setSaved(true);
      setError(null);
    },
    onError: (e) => setError(formatApiError(e, "Could not save")),
  });

  const deleteAccount = useMutation({
    mutationFn: () => api.delete("/api/v1/me"),
    onSuccess: () => {
      queryClient.clear();
      clearToken();
      router.replace("/register");
    },
  });

  if (!me.data) {
    return (
      <Shell>
        <h1>Settings</h1>
        <p className="mt-1 text-sm text-charcoal/70">Language preferences and privacy controls for your workspace.</p>
        {me.isError ? (
          <div className="mt-4">
            <ErrorBanner message="Could not load your settings. Refresh the page to try again." />
          </div>
        ) : (
          <div className="mt-4">
            <LoadingSpinner label="Loading settings…" />
            <SettingsSkeleton />
          </div>
        )}
      </Shell>
    );
  }

  const p = me.data.preferences;

  return (
    <Shell>
      <h1>Settings</h1>
      <p className="mt-1 text-sm text-charcoal/70">Language preferences and privacy controls for your workspace.</p>

      <div className="mt-6 grid items-start gap-5 xl:grid-cols-[1.4fr_1fr]">
      <form onChange={() => setSaved(false)}
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          save.mutate({
            display_name: form.get("display_name"),
            book_language: form.get("book_language"),
            explanation_language: form.get("explanation_language"),
            answer_language: form.get("answer_language"),
            tts_speaker: form.get("tts_speaker"),
            daily_goal_minutes: Number(form.get("daily_goal_minutes")),
            timezone: form.get("timezone"),
          });
        }}
      >
        <Card className="space-y-4">
          <h2>Profile</h2>
          <Input label="Display name" name="display_name" defaultValue={me.data.display_name} />
          <Input label="Email" defaultValue={me.data.email} disabled />
          <h2 className="border-t border-charcoal/10 pt-5">Study preferences</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <Select label="Book language" name="book_language" defaultValue={p.book_language}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>{l.label}</option>
              ))}
            </Select>
            <Select label="Explanation language" name="explanation_language" defaultValue={p.explanation_language}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>{l.label}</option>
              ))}
            </Select>
            <Select label="Answer language" name="answer_language" defaultValue={p.answer_language}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>{l.label}</option>
              ))}
            </Select>
            <Select kind="timezone" label="Timezone" name="timezone" defaultValue={p.timezone}>
              {Array.from(new Set([p.timezone, ...TIMEZONES])).map((tz) => (
                <option key={tz} value={tz}>{tz.replace("/", " / ").replaceAll("_", " ")}</option>
              ))}
            </Select>
          </div>
          <Select
            label="Reading voice"
            name="tts_speaker"
            defaultValue={p.tts_speaker}
          >
            {TTS_VOICES.map((voice) => (
              <option key={voice.value} value={voice.value}>{voice.label}</option>
            ))}
            {p.tts_speaker && !TTS_VOICES.some((voice) => voice.value === p.tts_speaker) && (
              <option value={p.tts_speaker}>Custom voice ({p.tts_speaker})</option>
            )}
          </Select>
          <Input label="Daily reading goal (minutes)" name="daily_goal_minutes" type="number" min={5} max={240} defaultValue={p.daily_goal_minutes} />
          {error && <ErrorBanner message={error} />}
          {saved && <p role="status" className="text-sm font-medium text-forest">Preferences saved.</p>}
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save preferences"}
          </Button>
        </Card>
      </form>

      <aside className="space-y-5">
      <Card>
        <h2>Getting started</h2>
        <Button variant="secondary" className="mt-3" disabled={save.isPending || deleteAccount.isPending}
          onClick={() => {
            if (!me.data) return;
            requestTour(queryClient, me.data.id);
            router.push("/dashboard");
          }}>
          Restart tour
        </Button>
      </Card>
      <Card>
        <h2 className="font-semibold">Privacy</h2>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-charcoal/70">
          <li>Raw microphone audio is never stored — only your confirmed transcript.</li>
          <li>Selected passages and transcripts are sent to Sarvam AI for explanation, transcription and evaluation.</li>
          <li>Document content and transcripts are excluded from application logs.</li>
          <li>Deleting a book removes its pages, chunks, notes, questions and schedule.</li>
        </ul>
      </Card>

      <Card className="border-red-200">
        <h2 className="font-semibold text-red-800">Delete account</h2>
        <p className="mt-1 text-sm text-charcoal/70">
          Delete your account and all associated books, notes, answers and revision history. This cannot be undone.
        </p>
        {deleteAccount.isError && (
          <ErrorBanner message="Couldn’t confirm account deletion. Refresh the page to check your account before trying again." />
        )}
        <Button
          variant="danger"
          className="mt-3"
          disabled={deleteAccount.isPending}
          onClick={() => {
            if (window.confirm("Delete your RecallOS account permanently?")) deleteAccount.mutate();
          }}
        >
          {deleteAccount.isPending ? "Deleting account…" : "Delete account"}
        </Button>
      </Card>
      </aside>
      </div>
    </Shell>
  );
}
