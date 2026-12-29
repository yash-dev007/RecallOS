"use client";

import { useSession } from "@/hooks/useSession";
import Link from "next/link";
import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, ChevronDown, LayoutDashboard, LogOut, Plus, Settings } from "lucide-react";
import { LessonExample } from "@/components/LessonExample";
import { LandingNav, LandingScroll } from "@/components/LandingScroll";
import { Brand } from "@/components/Brand";
import { FeedbackBanner } from "@/components/ui";
import type { UserProfile } from "@/lib/api";
import "./landing.css";

function initialsFor(name: string, email: string): string {
  const source = name.trim() || email;
  const parts = source.split(/[\s@._-]+/).filter(Boolean);
  return (parts.slice(0, 2).map(part => part[0]).join("") || "R").toUpperCase();
}

function LandingAccount({ profile, onLogout }: { profile: UserProfile; onLogout: () => void }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const name = profile.display_name?.trim() || profile.email;
  const initials = initialsFor(profile.display_name ?? "", profile.email);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div className="landing-account" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="account-trigger"
        aria-haspopup="true"
        aria-expanded={open}
        aria-controls="landing-account-menu"
        onClick={() => setOpen(value => !value)}
      >
        <span className="account-avatar" aria-hidden>{initials}</span>
        <span className="account-name">
          <span className="account-fullname">{name}</span>
          <span className="account-email">{profile.email}</span>
        </span>
        <ChevronDown size={16} aria-hidden className="account-chevron" />
      </button>
      {open && (
        <div id="landing-account-menu" className="account-menu" aria-label="Account menu">
          <div className="account-menu-head">
            <span className="account-avatar" aria-hidden>{initials}</span>
            <div>
              <strong>{name}</strong>
              <span>{profile.email}</span>
            </div>
          </div>
          <Link href="/dashboard" onClick={() => setOpen(false)}>
            <LayoutDashboard size={17} aria-hidden /> Open dashboard
          </Link>
          <Link href="/settings" onClick={() => setOpen(false)}>
            <Settings size={17} aria-hidden /> Settings
          </Link>
          <button type="button" onClick={() => { setOpen(false); onLogout(); }}>
            <LogOut size={17} aria-hidden /> Log out
          </button>
        </div>
      )}
    </div>
  );
}

const questions = [
  ["What can I read in RecallOS?", "Upload a text-based PDF or paste a chapter, article or set of notes. Save highlights and bookmarks as you read. If a scan has no selectable text, paste the passage to get started."],
  ["Can I read in English and learn in Marathi?", "Yes. Keep the original passage open and choose English or any of 10 Indian languages — Bengali, Gujarati, Hindi, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil or Telugu — in the reading tutor. Ask for a translation, a simpler explanation or an everyday example."],
  ["Do I need a microphone?", "No. Type your answer or record a short response of up to 29 seconds. For a spoken answer, review the transcript and correct any mistakes before submitting."],
  ["How does RecallOS decide what to review?", "The tutor estimates how well your answer covers the key ideas. The review schedule uses your past attempts to bring difficult concepts back sooner. Scores are estimates, and reading more pages alone does not raise them."],
  ["Can I connect ideas across books?", "Yes. Explore related concepts in the knowledge graph, check the passages behind each connection and decide which links to keep."],
  ["What does Sarvam AI do?", "In live mode, Sarvam explains passages, generates questions, evaluates answers, transcribes speech and reads text aloud. A development mock notice means the app is using simulated AI responses and transcripts."],
];

export default function LandingPage() {
  const { profile, logout, logoutNotice, clearLogoutNotice } = useSession();
  const start = profile ? "/dashboard" : "/register";
  return (
    <LandingScroll>
      <a href="#main-content" className="skip-link">Skip to main content</a>
      <header className="landing-header">
        <div className="landing-frame mx-auto grid grid-cols-[1fr_auto] items-center gap-3 px-5 md:grid-cols-[auto_1fr_auto]">
          <a href="#top" className="wordmark" aria-label="RecallOS home"><Brand /></a>
          <LandingNav />
          {profile ? (
            <LandingAccount profile={profile} onLogout={logout} />
          ) : (
            <Link href="/register" className="join inline-flex items-center justify-self-end gap-3 rounded-full px-4 py-3 text-sm font-semibold text-white lg:px-5 lg:text-[15px]">
              Get started <ArrowRight className="hidden lg:block" size={16} aria-hidden />
            </Link>
          )}
        </div>
      </header>
      <main id="main-content" tabIndex={-1}>
        {logoutNotice && (
          <div className="landing-frame mx-auto px-5 pt-4">
            <FeedbackBanner tone="warning" message={logoutNotice} onDismiss={clearLogoutNotice} />
          </div>
        )}
        <LessonExample signedIn={!!profile} />
        <section id="faq" tabIndex={-1} aria-labelledby="faq-title">
          <div className="landing-frame mx-auto grid items-start gap-8 px-5 md:grid-cols-[38%_1fr] lg:gap-20">
            <div className="faq-intro">
              <h2 id="faq-title">Common <em>questions.</em></h2>
              <Image src="/reader.webp" width={840} height={560} sizes="(max-width: 768px) 100vw, 38vw" unoptimized alt="" />
            </div>
            <div>
              {questions.map(([title, answer], index) => (
                <details key={title} open={index === 0}>
                  <summary>
                    {title}
                    <span aria-hidden><Plus size={18} /></span>
                  </summary>
                  <p>{answer}</p>
                </details>
              ))}
            </div>
          </div>
        </section>
        <section className="closing px-5 text-center" aria-labelledby="closing-title">
          <h2 id="closing-title">Can you explain it<br /><em>with the book closed?</em></h2>
          <p className="mx-auto mt-6 max-w-xl text-balance leading-relaxed text-charcoal/80 md:text-lg">
            Paste the paragraph you keep rereading. RecallOS will ask you a question about it. Answer in your own words and see what you missed.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-5 sm:gap-8">
            <Link href={start} className="cta">{profile ? "Open dashboard" : "Create my account"} <ArrowRight size={18} aria-hidden /></Link>
            <a href="#recall" className="font-medium underline decoration-forest/40 underline-offset-4">Try the whale question</a>
          </div>
          <Image src="/horizon.webp" width={2172} height={724} sizes="100vw" unoptimized alt="" />
        </section>
      </main>
    </LandingScroll>
  );
}
