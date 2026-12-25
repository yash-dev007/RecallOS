import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Brand } from "@/components/Brand";
import { EmptyState } from "@/components/ui";

export default function NotFound() {
  return (
    <div className="flex min-h-svh flex-col bg-ivory px-5 py-8 text-charcoal">
      <div className="mx-auto w-full max-w-5xl">
        <Link href="/" aria-label="RecallOS home">
          <Brand />
        </Link>
      </div>
      <main className="mx-auto my-auto w-full max-w-md py-12">
        <EmptyState title="We couldn’t find that page">
          <p className="mt-1">The link may be outdated, or the page hasn’t been added yet.</p>
          <Link
            href="/"
            className="mt-5 inline-flex items-center gap-2 rounded-full bg-forest px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-forest-deep"
          >
            Back to RecallOS <ArrowRight size={16} aria-hidden />
          </Link>
        </EmptyState>
      </main>
    </div>
  );
}
