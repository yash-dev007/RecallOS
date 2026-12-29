"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, formatApiError, type UserProfile } from "@/lib/api";
import { LANGUAGES, TTS_VOICES } from "@/lib/format";
import { finishSetup } from "@/lib/tour";
import { Shell } from "@/components/Shell";
import { Button, Card, ErrorBanner, Input, Select } from "@/components/ui";

export default function OnboardingPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const me = useQuery<UserProfile>({ queryKey: ["me"], queryFn: () => api.get<UserProfile>("/api/v1/me") });

  const [bookLang, setBookLang] = useState("en-IN");
  const [explanationLang, setExplanationLang] = useState("mr-IN");
  const [answerLang, setAnswerLang] = useState("mr-IN");
  const [speaker, setSpeaker] = useState("");
  const [goal, setGoal] = useState(20);
  const [error, setError] = useState<string | null>(null);
  const [initialized, setInitialized] = useState(false);

  if (me.data && !initialized) {
    setBookLang(me.data.preferences.book_language);
    setExplanationLang(me.data.preferences.explanation_language);
    setAnswerLang(me.data.preferences.answer_language);
    setSpeaker(me.data.preferences.tts_speaker);
    setGoal(me.data.preferences.daily_goal_minutes);
    setInitialized(true);
  }

  const save = useMutation({
    mutationFn: () =>
      api.patch<UserProfile>("/api/v1/me/preferences", {
        book_language: bookLang,
        explanation_language: explanationLang,
        answer_language: answerLang,
        tts_speaker: speaker,
        daily_goal_minutes: goal,
        onboarded: true,
      }),
    onSuccess: (saved) => {
      finishSetup(queryClient, saved);
      router.replace("/dashboard");
    },
    onError: (e) => setError(formatApiError(e, "Could not save preferences")),
  });

  return (
    <Shell>
      <div className="grid items-start gap-6 lg:grid-cols-[.85fr_1fr]">
        <div className="onboarding-intro">
          <h1>Make RecallOS <em>yours.</em></h1>
          <p className="mt-1 text-charcoal/70">
            Choose the languages you read, learn and answer in. You can change these any time in Settings.
          </p>
        </div>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <Card className="space-y-4">
            <Select label="I usually read in" value={bookLang} onChange={(e) => setBookLang(e.target.value)}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>{l.label}</option>
              ))}
            </Select>
            <Select label="Explain passages in" value={explanationLang} onChange={(e) => setExplanationLang(e.target.value)}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>{l.label}</option>
              ))}
            </Select>
            <Select label="I answer questions in" value={answerLang} onChange={(e) => setAnswerLang(e.target.value)}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>{l.label}</option>
              ))}
            </Select>
            <Select
              label="Reading voice"
              value={TTS_VOICES.some((voice) => voice.value === speaker) ? speaker : speaker ? "__custom__" : ""}
              onChange={(e) => setSpeaker(e.target.value === "__custom__" ? speaker : e.target.value)}
            >
              {TTS_VOICES.map((voice) => (
                <option key={voice.value} value={voice.value}>{voice.label}</option>
              ))}
              {speaker && !TTS_VOICES.some((voice) => voice.value === speaker) && (
                <option value="__custom__">Custom voice ({speaker})</option>
              )}
            </Select>
            <Input
              label="Daily reading goal (minutes)"
              type="number"
              min={5}
              max={240}
              value={goal}
              onChange={(e) => setGoal(Number(e.target.value))}
            />
            {error && <ErrorBanner message={error} />}
            <Button type="submit" disabled={save.isPending} className="w-full">
              {save.isPending ? "Saving…" : "Continue to dashboard"}
            </Button>
          </Card>
        </form>
      </div>
    </Shell>
  );
}
