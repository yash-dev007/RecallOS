"use client";

import { ArrowRight, Check, Loader2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Brand } from "@/components/Brand";
import "@/components/auth.css";
import { Button, ErrorBanner, Input } from "@/components/ui";
import { apiFetch, formatApiError } from "@/lib/api";
import { PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH, passwordStrength } from "@/lib/auth";

function ResetPasswordInner() {
  const params = useSearchParams();
  const token = params.get("token") ?? "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const strength = password ? passwordStrength(password) : null;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError(null);
    const length = Array.from(password).length;
    if (length < PASSWORD_MIN_LENGTH) {
      setError(`Use at least ${PASSWORD_MIN_LENGTH} characters.`);
      return;
    }
    if (length > PASSWORD_MAX_LENGTH) {
      setError(`Use ${PASSWORD_MAX_LENGTH} characters or fewer.`);
      return;
    }
    if (password !== confirm) {
      setError("The two passwords don’t match.");
      return;
    }
    setBusy(true);
    try {
      await apiFetch("/api/v1/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token, password }),
        signal: AbortSignal.timeout(30_000),
      });
      setDone(true);
      // Drop the one-time token from the address bar and history.
      window.history.replaceState(null, "", "/reset-password");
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
          <h1 id="auth-title">Choose a <em>new password.</em></h1>
          {done ? (
            <>
              <p className="mt-4 leading-relaxed text-charcoal/75" role="status">
                Your password has been updated. You can now log in with your new password.
              </p>
              <Link
                href="/login"
                className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-full bg-forest px-5 py-2.5 text-sm font-medium text-white hover:bg-forest-deep"
              >
                Log in <ArrowRight size={18} aria-hidden />
              </Link>
            </>
          ) : !token ? (
            <>
              <ErrorBanner
                id="auth-form-error"
                message="This reset link is invalid or has expired. Request a new one."
              />
              <Link
                href="/forgot-password"
                className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-full bg-forest px-5 py-2.5 text-sm font-medium text-white hover:bg-forest-deep"
              >
                Request a new link <ArrowRight size={18} aria-hidden />
              </Link>
            </>
          ) : (
            <>
              <p className="mt-4 leading-relaxed text-charcoal/75">
                Pick a password you haven’t used anywhere else. It must be at least{" "}
                {PASSWORD_MIN_LENGTH} characters.
              </p>
              <form onSubmit={submit} noValidate aria-busy={busy} className="mt-8 space-y-5">
                <Input
                  label="New password"
                  type="password"
                  required
                  minLength={PASSWORD_MIN_LENGTH}
                  maxLength={PASSWORD_MAX_LENGTH}
                  value={password}
                  onChange={(e) => { setPassword(e.target.value); setError(null); }}
                  disabled={busy}
                  autoComplete="new-password"
                  autoFocus
                  placeholder="At least 8 characters"
                />
                {strength && (
                  <div className="auth-strength" aria-live="polite">
                    <div className="auth-strength-head">
                      <span>Password strength</span>
                      <strong data-score={strength.score}>{strength.label}</strong>
                    </div>
                    <div className="auth-strength-bars" aria-hidden>
                      {[1, 2, 3].map((step) => (
                        <span key={step} data-on={strength.score >= step} />
                      ))}
                    </div>
                    <ul className="auth-checks">
                      <li data-ok={strength.checks.length}><Check size={13} aria-hidden /> 8+ characters</li>
                      <li data-ok={strength.checks.variety}><Check size={13} aria-hidden /> Letters with a number or symbol</li>
                      <li data-ok={strength.checks.long}><Check size={13} aria-hidden /> 12+ characters for extra strength</li>
                    </ul>
                  </div>
                )}
                <Input
                  label="Confirm new password"
                  type="password"
                  required
                  maxLength={PASSWORD_MAX_LENGTH}
                  value={confirm}
                  onChange={(e) => { setConfirm(e.target.value); setError(null); }}
                  disabled={busy}
                  autoComplete="new-password"
                  placeholder="Type it again"
                />
                {error && <ErrorBanner id="auth-form-error" message={error} />}
                <Button type="submit" disabled={busy} className="w-full">
                  {busy ? (
                    <>
                      <Loader2 size={18} className="animate-spin" aria-hidden />
                      Updating password…
                    </>
                  ) : (
                    <>Update password <ArrowRight size={18} aria-hidden /></>
                  )}
                </Button>
              </form>
              <p className="mt-6 text-center text-[15px] text-charcoal/75">
                Link expired?{" "}
                <Link href="/forgot-password" className="font-semibold text-forest underline-offset-4 hover:underline">
                  Request a new one
                </Link>
              </p>
            </>
          )}
        </section>
      </main>
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense
      fallback={
        <main className="mx-auto flex min-h-screen max-w-md items-center justify-center px-5">
          Loading…
        </main>
      }
    >
      <ResetPasswordInner />
    </Suspense>
  );
}
