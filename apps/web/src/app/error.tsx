"use client";

import Link from "next/link";
import { Brand } from "@/components/Brand";
import { Button, ErrorBanner } from "@/components/ui";

export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="flex min-h-svh flex-col bg-ivory px-5 py-8 text-charcoal">
      <div className="mx-auto w-full max-w-5xl">
        <Link href="/" aria-label="RecallOS home">
          <Brand />
        </Link>
      </div>
      <main className="mx-auto my-auto w-full max-w-md space-y-6 py-12">
        <h1 className="font-display text-4xl tracking-tight">Something went wrong.</h1>
        <ErrorBanner message="An unexpected error interrupted this page. Your saved progress is safe." />
        <div className="flex flex-wrap items-center gap-3">
          <Button type="button" onClick={reset}>
            Try again
          </Button>
          <Link href="/" className="px-4 py-2 text-sm font-medium text-forest underline-offset-4 hover:underline">
            Return home
          </Link>
        </div>
      </main>
    </div>
  );
}
