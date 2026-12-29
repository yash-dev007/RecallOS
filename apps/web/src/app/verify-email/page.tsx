"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";

type State = "working" | "done" | "failed";

function VerifyEmailInner() {
  const params = useSearchParams();
  const token = params.get("token") ?? "";
  const [state, setState] = useState<State>("working");
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    if (!token) {
      setState("failed");
      return;
    }
    api
      .post<{ email_verified: boolean }>("/api/v1/auth/verify-email", { token })
      .then(() => setState("done"))
      .catch(() => setState("failed"));
  }, [token]);

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center px-5 text-center">
      <h1 className="text-2xl font-bold">Email verification</h1>
      {state === "working" && <p className="mt-4 text-charcoal/70">Verifying your email…</p>}
      {state === "done" && (
        <>
          <p className="mt-4 text-charcoal/70">Your email is verified. You can head back to your library.</p>
          <Link href="/library" className="mt-6 inline-flex items-center gap-2 rounded-lg bg-forest px-4 py-2 text-white hover:bg-forest-deep">
            Open my library
          </Link>
        </>
      )}
      {state === "failed" && (
        <>
          <p className="mt-4 text-charcoal/70">
            This verification link is invalid or has expired. Sign in and resend a new one from the banner at the top of your workspace.
          </p>
          <Link href="/login" className="mt-6 inline-flex items-center gap-2 rounded-lg bg-forest px-4 py-2 text-white hover:bg-forest-deep">
            Sign in
          </Link>
        </>
      )}
    </main>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense fallback={<main className="mx-auto flex min-h-screen max-w-md items-center justify-center px-5">Verifying your email…</main>}>
      <VerifyEmailInner />
    </Suspense>
  );
}
