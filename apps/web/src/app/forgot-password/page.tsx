"use client";

import { ArrowRight, Loader2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Brand } from "@/components/Brand";
import "@/components/auth.css";
import { Button, ErrorBanner, Input } from "@/components/ui";
import { apiFetch, formatApiError } from "@/lib/api";
import { isValidEmail } from "@/lib/auth";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError(null);
    if (!email.trim()) {
      setError("Enter your email address.");
      return;
    }
    if (!isValidEmail(email)) {
      setError("Enter a valid email address.");
      return;
    }
    setBusy(true);
    try {
      await apiFetch("/api/v1/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email: email.trim() }),
        signal: AbortSignal.timeout(30_000),
      });
      setSent(true);
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-page">
      <main>
        <div className="bookplate">
          <Link href="/" aria-label="RecallOS home"><Brand /></Link>
        </div>
        <section aria-labelledby="auth-title">
          <h1 id="auth-title">Forgot your <em>password?</em></h1>
          {sent ? (
            <>
              <p className="mt-4 leading-relaxed text-charcoal/75" role="status">
                If an account exists for <strong>{email.trim()}</strong>, a password reset
                link is on its way. The link expires in 30 minutes and works once.
              </p>
              <p className="mt-3 text-sm text-charcoal/60">
                Check your spam folder if it doesn’t arrive. When email delivery isn’t
                configured on this server, the link is printed in the server log.
              </p>
              <Link
                href="/login"
                className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-full bg-forest px-5 py-2.5 text-sm font-medium text-white hover:bg-forest-deep"
              >
                Back to log in <ArrowRight size={18} aria-hidden />
              </Link>
            </>
          ) : (
            <>
              <p className="mt-4 leading-relaxed text-charcoal/75">
                Enter the email you signed up with and we’ll send you a link to choose a
                new password.
              </p>
              <form onSubmit={submit} noValidate aria-busy={busy} className="mt-8 space-y-5">
                <Input
                  label="Email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => { setEmail(e.target.value); setError(null); }}
                  disabled={busy}
                  autoComplete="email"
                  autoFocus
                  inputMode="email"
                  autoCapitalize="none"
                  spellCheck={false}
                  placeholder="you@example.com"
                />
                {error && <ErrorBanner id="auth-form-error" message={error} />}
                <Button type="submit" disabled={busy} className="w-full">
                  {busy ? (
                    <>
                      <Loader2 size={18} className="animate-spin" aria-hidden />
                      Sending…
                    </>
                  ) : (
                    <>Send reset link <ArrowRight size={18} aria-hidden /></>
                  )}
                </Button>
              </form>
              <p className="mt-6 text-center text-[15px] text-charcoal/75">
                Remembered it?{" "}
                <Link replace href="/login" className="font-semibold text-forest underline-offset-4 hover:underline">
                  Log in
                </Link>
              </p>
            </>
          )}
        </section>
      </main>
    </div>
  );
}
