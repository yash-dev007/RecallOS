"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check, Eye, EyeOff, Loader2 } from "lucide-react";
import { Brand } from "./Brand";
import "./auth.css";
import { useSession } from "@/hooks/useSession";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { apiFetch, formatApiError, setToken } from "@/lib/api";
import {
  isValidEmail,
  passwordStrength,
  PASSWORD_MAX_LENGTH,
  PASSWORD_MIN_LENGTH,
  prepareAuthPayload,
  readSession,
} from "@/lib/auth";
import { Button, ErrorBanner, Input, MockBanner } from "@/components/ui";

type FieldErrors = { name?: string; email?: string; password?: string };

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const client = useQueryClient();
  const router = useRouter();
  const isRegister = mode === "register";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [showPassword, setShowPassword] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const [busy, setBusy] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);

  const { profile, signedOut, isLoading, error: sessionError, retrySession, clearLocalSession } = useSession();
  useEffect(() => {
    if (profile) {
      router.replace(profile.preferences.onboarded ? "/dashboard" : "/onboarding");
    }
  }, [profile, router]);

  const strength = passwordStrength(password);
  const activeStrength = password ? strength : null;

  function validateField(field: keyof FieldErrors, values = { email, password, name }): string | undefined {
    if (field === "email") {
      if (!values.email.trim()) return "Enter your email address.";
      if (!isValidEmail(values.email)) return "Enter a valid email address.";
    }
    if (field === "password") {
      if (!values.password) return "Enter your password.";
      const length = Array.from(values.password).length;
      if (length > PASSWORD_MAX_LENGTH) return `Use ${PASSWORD_MAX_LENGTH} characters or fewer.`;
      if (isRegister && length < PASSWORD_MIN_LENGTH) return `Use at least ${PASSWORD_MIN_LENGTH} characters.`;
    }
    if (field === "name" && Array.from(values.name.trim()).length > 120) {
      return "Use 120 characters or fewer.";
    }
    return undefined;
  }

  function clearFieldError(field: keyof FieldErrors) {
    setFieldErrors(prev => (prev[field] ? { ...prev, [field]: undefined } : prev));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError(null);
    const errors: FieldErrors = {
      email: validateField("email"),
      password: validateField("password"),
      ...(isRegister ? { name: validateField("name") } : {}),
    };
    setFieldErrors(errors);
    if (errors.name) {
      nameRef.current?.focus();
      return;
    }
    if (errors.email) {
      emailRef.current?.focus();
      return;
    }
    if (errors.password) {
      passwordRef.current?.focus();
      return;
    }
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

  function handlePasswordKey(event: React.KeyboardEvent<HTMLInputElement>) {
    if (typeof event.getModifierState === "function") {
      setCapsLock(event.getModifierState("CapsLock"));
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
            <div className="auth-skeleton" role="status" aria-busy="true">
              <span className="sr-only">Checking your session…</span>
              <div className="skeleton skeleton-kicker" />
              <div className="skeleton skeleton-title" />
              <div className="skeleton skeleton-title short" />
              <div className="skeleton skeleton-lead" />
              <div className="skeleton skeleton-lead short" />
              <div className="auth-skeleton-field">
                <div className="skeleton skeleton-label" />
                <div className="skeleton skeleton-input" />
              </div>
              <div className="auth-skeleton-field">
                <div className="skeleton skeleton-label" />
                <div className="skeleton skeleton-input" />
              </div>
              <div className="skeleton skeleton-button" />
              <div className="skeleton skeleton-switch" />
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
              <form onSubmit={submit} noValidate aria-busy={busy} className="mt-8 space-y-5">
                {isRegister && (
                  <div>
                    <Input
                      ref={nameRef}
                      label="Name (optional)"
                      value={name}
                      onChange={e => { setName(e.target.value); clearFieldError("name"); }}
                      onBlur={() => setFieldErrors(prev => ({ ...prev, name: validateField("name") }))}
                      disabled={busy}
                      autoComplete="name"
                      autoFocus
                      maxLength={120}
                      placeholder="What should we call you?"
                      aria-invalid={Boolean(fieldErrors.name)}
                      aria-describedby={fieldErrors.name ? "name-error" : undefined}
                    />
                    {fieldErrors.name && <span id="name-error" className="auth-field-error">{fieldErrors.name}</span>}
                  </div>
                )}
                <div>
                  <Input
                    ref={emailRef}
                    label="Email"
                    type="email"
                    required
                    value={email}
                    onChange={e => { setEmail(e.target.value); clearFieldError("email"); }}
                    onBlur={() => setFieldErrors(prev => ({ ...prev, email: validateField("email") }))}
                    disabled={busy}
                    autoComplete="email"
                    autoFocus={!isRegister}
                    inputMode="email"
                    autoCapitalize="none"
                    spellCheck={false}
                    placeholder="you@example.com"
                    aria-invalid={Boolean(fieldErrors.email)}
                    aria-describedby={fieldErrors.email ? "email-error" : undefined}
                  />
                  {fieldErrors.email && <span id="email-error" className="auth-field-error">{fieldErrors.email}</span>}
                </div>
                <div>
                  <div className="relative">
                    <Input
                      ref={passwordRef}
                      label="Password"
                      type={showPassword ? "text" : "password"}
                      required
                      minLength={isRegister ? PASSWORD_MIN_LENGTH : undefined}
                      maxLength={PASSWORD_MAX_LENGTH}
                      value={password}
                      onChange={e => { setPassword(e.target.value); clearFieldError("password"); }}
                      onBlur={() => setFieldErrors(prev => ({ ...prev, password: validateField("password") }))}
                      onKeyDown={handlePasswordKey}
                      onKeyUp={handlePasswordKey}
                      disabled={busy}
                      autoComplete={isRegister ? "new-password" : "current-password"}
                      placeholder={isRegister ? "At least 8 characters" : "Enter your password"}
                      aria-invalid={Boolean(fieldErrors.password)}
                      aria-describedby={fieldErrors.password ? "password-error" : capsLock ? "caps-lock-hint" : undefined}
                    />
                    <button
                      type="button"
                      className="absolute bottom-0 right-0 grid size-12 place-items-center text-charcoal/65 hover:text-forest"
                      onClick={() => setShowPassword(!showPassword)}
                      disabled={busy}
                      aria-pressed={showPassword}
                      aria-label={showPassword ? "Hide password" : "Show password"}
                    >
                      {showPassword ? <EyeOff size={19} aria-hidden /> : <Eye size={19} aria-hidden />}
                    </button>
                  </div>
                  {fieldErrors.password && <span id="password-error" className="auth-field-error">{fieldErrors.password}</span>}
                  {capsLock && <span id="caps-lock-hint" className="auth-hint">Caps Lock is on.</span>}
                  {!isRegister && (
                    <div className="mt-2 text-right">
                      <Link
                        href="/forgot-password"
                        className="text-sm font-medium text-forest underline-offset-4 hover:underline"
                      >
                        Forgot password?
                      </Link>
                    </div>
                  )}
                </div>

                {isRegister && activeStrength && (
                  <div className="auth-strength" aria-live="polite">
                    <div className="auth-strength-head">
                      <span>Password strength</span>
                      <strong data-score={activeStrength.score}>{activeStrength.label}</strong>
                    </div>
                    <div className="auth-strength-bars" aria-hidden>
                      {[1, 2, 3].map(step => (
                        <span key={step} data-on={activeStrength.score >= step} />
                      ))}
                    </div>
                    <ul className="auth-checks">
                      <li data-ok={activeStrength.checks.length}><Check size={13} aria-hidden /> 8+ characters</li>
                      <li data-ok={activeStrength.checks.variety}><Check size={13} aria-hidden /> Letters with a number or symbol</li>
                      <li data-ok={activeStrength.checks.long}><Check size={13} aria-hidden /> 12+ characters for extra strength</li>
                    </ul>
                  </div>
                )}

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
