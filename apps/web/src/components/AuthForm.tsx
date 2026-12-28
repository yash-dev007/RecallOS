"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Eye, EyeOff, Loader2 } from "lucide-react";
import { Brand } from "./Brand";
import "./auth.css";
import { useSession } from "@/hooks/useSession";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { apiFetch, formatApiError, setToken } from "@/lib/api";
import { prepareAuthPayload, readSession } from "@/lib/auth";
import { Button, ErrorBanner, Input, LoadingSpinner, MockBanner } from "@/components/ui";

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const client = useQueryClient();
  const router = useRouter();
  const isRegister = mode === "register";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);

  const { profile, signedOut, isLoading, error: sessionError, retrySession, clearLocalSession } = useSession();
  useEffect(() => {
    if (profile) router.replace("/");
  }, [profile, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError(null);
    const result = prepareAuthPayload(mode, { email, password, name });
    if (result.error !== undefined) {
      setError(result.error);
      return;
    }
    setBusy(true);
    try {
      const res = await apiFetch(
        isRegister ? "/api/v1/auth/register" : "/api/v1/auth/login",
        { method: "POST", body: JSON.stringify(result.payload), signal: AbortSignal.timeout(30_000) }
      );
      const { token, onboarded } = readSession(res);
      client.clear();
      setToken(token);
      router.replace(onboarded ? "/dashboard" : "/onboarding");
    } catch (err) {
      setError(err instanceof SyntaxError
        ? "We couldn’t confirm your session. Please try logging in."
        : formatApiError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-page">
      <MockBanner />
      <main>
        <div className="bookplate">
          <Link href="/" aria-label="RecallOS home"><Brand /></Link>
        </div>
        <section aria-labelledby="auth-title">
          {sessionError ? (
            <div className="space-y-5">
              <h1 id="auth-title">Account <em>unavailable.</em></h1>
              <ErrorBanner
                message={formatApiError(sessionError, "We couldn’t verify your session right now.")}
                onRetry={retrySession}
              />
              <Button type="button" variant="secondary" onClick={clearLocalSession}>
                Continue as signed out
              </Button>
            </div>
          ) : isLoading || !signedOut ? (
            <div className="py-12">
              <h1 id="auth-title" className="sr-only">Checking your account</h1>
              <LoadingSpinner label="Checking your session…" />
            </div>
          ) : (
            <>
              <h1 id="auth-title">
                {isRegister ? <>Create your <em>account.</em></> : <>Welcome <em>back.</em></>}
              </h1>
              <p className="mt-4 leading-relaxed text-charcoal/75">
                {isRegister
                  ? "Read in English, hear an explanation in Marathi and answer in Hindi. You’ll choose your languages next."
                  : "Pick up where you left off or see which ideas are ready for another review."}
              </p>
              <form onSubmit={submit} aria-busy={busy} className="mt-8 space-y-5">
                {isRegister && (
                  <Input label="Name (optional)" value={name} onChange={e => setName(e.target.value)}
                    disabled={busy} autoComplete="name" placeholder="What should we call you?" />
                )}
                <Input label="Email" type="email" required value={email} onChange={e => setEmail(e.target.value)}
                  disabled={busy} aria-invalid={Boolean(error)} aria-describedby={error ? "auth-form-error" : undefined}
                  autoComplete="email" placeholder="you@example.com" />
                <div className="relative">
                  <Input label="Password" type={showPassword ? "text" : "password"} required
                    minLength={isRegister ? 8 : undefined} value={password} onChange={e => setPassword(e.target.value)}
                    disabled={busy} aria-invalid={Boolean(error)} aria-describedby={error ? "auth-form-error" : undefined}
                    autoComplete={isRegister ? "new-password" : "current-password"}
                    placeholder={isRegister ? "At least 8 characters" : "Enter your password"} />
                  <button type="button" className="absolute bottom-0 right-0 grid size-12 place-items-center text-charcoal/65 hover:text-forest"
                    onClick={() => setShowPassword(!showPassword)}
                    disabled={busy}
                    aria-pressed={showPassword}
                    aria-label={showPassword ? "Hide password" : "Show password"}>
                    {showPassword ? <EyeOff size={19} /> : <Eye size={19} />}
                  </button>
                </div>
                {error && <ErrorBanner id="auth-form-error" message={error} />}
                <Button type="submit" disabled={busy} className="w-full">
                  {busy ? (
                    <>
                      <Loader2 size={18} className="animate-spin" aria-hidden />
                      {isRegister ? "Creating account…" : "Logging in…"}
                    </>
                  ) : (
                    <>{isRegister ? "Create account" : "Log in"} <ArrowRight size={18} aria-hidden /></>
                  )}
                </Button>
              </form>
              <p className="mt-6 text-center text-[15px] text-charcoal/75">
                {isRegister ? "Already have an account?" : "New to RecallOS?"}{" "}
                <Link replace href={isRegister ? "/login" : "/register"} className="font-semibold text-forest underline-offset-4 hover:underline">
                  {isRegister ? "Log in" : "Create an account"}
                </Link>
              </p>
            </>
          )}
        </section>
      </main>
    </div>
  );
}
