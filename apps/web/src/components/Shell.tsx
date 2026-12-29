"use client";

import "./workspace.css";
import { Brand } from "./Brand";
import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useSession } from "@/hooks/useSession";
import { api } from "@/lib/api";
import {
  BarChart3,
  BookOpen,
  Brain,
  CalendarClock,
  GitBranch,
  LayoutDashboard,
  LogOut, Menu, X,
  Settings,
} from "lucide-react";
import { MockBanner } from "@/components/ui";

const NAV = [
  { href: "/dashboard", label: "Overview", icon: LayoutDashboard },
  { href: "/library", label: "Library", icon: BookOpen },
  { href: "/learn", label: "Brain Test", icon: Brain },
  { href: "/revision", label: "Daily Revision", icon: CalendarClock },
  { href: "/knowledge", label: "Knowledge Graph", icon: GitBranch },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const { profile, signedOut, isLoading, logout, error } = useSession();
  const [slowLoad, setSlowLoad] = useState(false);
  const [verifySent, setVerifySent] = useState<string | null>(null);
  const [verifyBusy, setVerifyBusy] = useState(false);

  async function resendVerification() {
    setVerifyBusy(true);
    setVerifySent(null);
    try {
      const res = await api.post<{ sent: boolean }>("/api/v1/auth/resend-verification");
      setVerifySent(
        res.sent
          ? "Verification email sent — check your inbox."
          : "We couldn't send email right now. Your account email shows as unverified in Settings.",
      );
    } catch {
      setVerifySent("Could not send verification email right now. Try again in a few minutes.");
    } finally {
      setVerifyBusy(false);
    }
  }

  useEffect(() => {
    if (signedOut) router.replace("/login");
  }, [signedOut, router]);

  useEffect(() => {
    if (!isLoading) {
      setSlowLoad(false);
      return;
    }
    const t = setTimeout(() => setSlowLoad(true), 8000);
    return () => clearTimeout(t);
  }, [isLoading]);

  if (isLoading) {
    return (
      <div className="workspace flex min-h-screen" role="status" aria-busy="true">
        <span className="sr-only">Loading your workspace…</span>
        <aside className="study-rail hidden lg:flex">
          <div className="skeleton h-10 w-40" />
          <div className="mt-8 grid gap-3">
            {Array.from({ length: 7 }, (_, i) => <div key={i} className="skeleton h-11 w-full rounded-xl" />)}
          </div>
          <div className="mt-auto flex items-center gap-3">
            <div className="skeleton size-10 rounded-full" />
            <div className="grid flex-1 gap-2">
              <div className="skeleton h-3.5 w-28" />
              <div className="skeleton h-3 w-36" />
            </div>
          </div>
        </aside>
        <div className="min-w-0 flex-1">
          <div className="study-main">
            <p className="mb-4 text-sm text-charcoal/70" role="status">
              Loading your workspace…
              {slowLoad && " The server may be waking up — this can take a few seconds after inactivity."}
            </p>
            <div className="skeleton h-9 w-56" />
            <div className="skeleton mt-3 h-4 w-80 max-w-full" />
            <div className="mt-8 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {Array.from({ length: 6 }, (_, i) => <div key={i} className="skeleton h-36 rounded-2xl" />)}
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (error) return <button onClick={() => window.location.reload()}>Couldn’t load your account. Try again</button>;
  if (!profile) return null;

  const needsOnboarding = !profile.preferences.onboarded && pathname !== "/onboarding";

  const navigation = NAV.map(({ href, label, icon: Icon }) => (
    <Link key={href} href={href} onClick={() => setOpen(false)}
      aria-current={pathname.startsWith(href) || (href === "/library" && pathname.startsWith("/reader/")) ? "page" : undefined}>
      <Icon size={19} aria-hidden /> {label}
    </Link>
  ));

  return (
    <div className="workspace flex min-h-screen">
      <aside className="study-rail hidden lg:flex">
        <Link href="/dashboard" className="px-3"><Brand /></Link>
        <nav className="study-nav" aria-label="Primary" data-tour="navigation">{navigation}</nav>
        <div className="rail-account">
          <Link href="/settings" className="flex min-w-0 items-center gap-3">
            <span className="avatar" aria-hidden>{(profile?.display_name || profile?.email || "R").slice(0, 1).toUpperCase()}</span>
            <span className="min-w-0">
              <span className="block truncate text-sm font-semibold">{profile?.display_name || "My account"}</span>
              <span className="block truncate text-xs text-charcoal/70">{profile?.email}</span>
            </span>
          </Link>
          <button onClick={logout} className="flex items-center gap-2 px-2 py-3 text-sm hover:text-forest">
            <LogOut size={16} aria-hidden /> Log out
          </button>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <MockBanner />
        <header className="study-mobile lg:hidden" onKeyDown={e => { if (e.key === "Escape") setOpen(false); }}>
          <div className="flex items-center justify-between">
            <Link href="/dashboard"><Brand /></Link>
            <button aria-label="Navigation" data-tour="navigation" aria-expanded={open} aria-controls="mobile-nav"
              className="p-2" onClick={() => setOpen(!open)}>
              {open ? <X /> : <Menu />}
            </button>
          </div>
          <nav hidden={!open} className="study-nav" id="mobile-nav" aria-label="Mobile">
            {navigation}
            <button className="flex items-center gap-3 p-3 text-sm" onClick={logout}>
              <LogOut size={17} aria-hidden /> Log out
            </button>
          </nav>
        </header>
        {needsOnboarding && (
          <div className="border-b border-forest/10 bg-sage-soft px-4 py-2 text-sm">
            Finish setting your language preferences —{" "}
            <Link href="/onboarding" className="font-medium text-forest underline">
              complete onboarding
            </Link>
          </div>
        )}
        <main className="study-main">
          {profile.email_verified === false && (
            <p className="mb-5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950" role="status">
              Your email address isn’t verified yet.{" "}
              <button
                type="button"
                onClick={() => void resendVerification()}
                disabled={verifyBusy}
                className="font-medium text-forest underline disabled:opacity-50"
              >
                {verifyBusy ? "Sending…" : "Resend verification email"}
              </button>
              {verifySent && <span className="block mt-1">{verifySent}</span>}
            </p>
          )}
          {profile.has_mock_history && (
            <p className="mb-5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950">
              This account includes simulated Brain Tests. Scores, review dates and graph activity include sample data.
            </p>
          )}
          {children}
        </main>
      </div>
    </div>
  );
}
