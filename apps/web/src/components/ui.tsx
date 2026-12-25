"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ReactNode } from "react";
import { BookOpen, ChevronDown, Globe2, Languages, ListTree } from "lucide-react";

export function Button({
  children,
  onClick,
  variant = "primary",
  disabled,
  type = "button",
  className = "",
}: {
  children: ReactNode;
  onClick?: () => void;
  variant?: "primary" | "secondary" | "ghost" | "danger";
  disabled?: boolean;
  type?: "button" | "submit";
  className?: string;
}) {
  const styles = {
    primary: "bg-forest text-white hover:bg-forest-deep disabled:opacity-50",
    secondary: "bg-sage text-charcoal hover:bg-sage/70 disabled:opacity-50 border border-forest/20",
    ghost: "text-charcoal hover:bg-sage/50 disabled:opacity-50",
    danger: "bg-red-700 text-white hover:bg-red-800 disabled:opacity-50",
  } as const;
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`inline-flex items-center justify-center gap-2 rounded-full px-5 py-2.5 text-sm font-medium transition-colors ${styles[variant]} ${className}`}
    >
      {children}
    </button>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <div className={`study-card rounded-2xl border border-charcoal/10 bg-white p-5 ${className}`}>
      {children}
    </div>
  );
}

export function Input({
  label,
  ...props
}: {
  label?: string;
} & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="block">
      {label && <span className="mb-1.5 block text-sm font-medium text-charcoal/80">{label}</span>}
      <input
        {...props}
        className="w-full rounded-xl border border-charcoal/15 bg-white px-3.5 py-2.5 text-sm transition-colors focus:border-forest focus:outline-none focus:ring-3 focus:ring-forest/12"
      />
    </label>
  );
}

const selectIcons = { book: BookOpen, chapter: ListTree, timezone: Globe2, language: Languages };

export function Select({
  label,
  kind = "language",
  compactValue,
  children,
  className = "",
  ...props
}: {
  label?: string;
  kind?: keyof typeof selectIcons | "counter";
  compactValue?: string;
  children: ReactNode;
} & React.SelectHTMLAttributes<HTMLSelectElement>) {
  const Icon = kind === "counter" ? null : selectIcons[kind];
  return (
    <label className={`block min-w-0 ${className}`}>
      {label && <span className="mb-1.5 block text-sm font-medium text-charcoal/80">{label}</span>}
      <span className="select-field" data-kind={kind}>
        {Icon && <Icon size={17} aria-hidden />}
        <select {...props}>{children}</select>
        {compactValue && <span className="compact-value" aria-hidden>{compactValue}</span>}
        <ChevronDown size={16} aria-hidden />
      </span>
    </label>
  );
}

export function Badge({ children, tone = "sage" }: { children: ReactNode; tone?: "sage" | "amber" | "red" | "forest" }) {
  const tones = {
    sage: "bg-sage text-forest-deep",
    amber: "bg-amber-100 text-amber-warn",
    red: "bg-red-100 text-red-800",
    forest: "bg-forest text-white",
  } as const;
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${tones[tone]}`}>
      {children}
    </span>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="study-empty rounded-2xl border border-dashed border-forest/25 bg-sage-soft p-8 text-center">
      <p className="font-medium text-charcoal">{title}</p>
      {children && <div className="mt-2 text-sm text-charcoal/70">{children}</div>}
    </div>
  );
}

export function ErrorBanner({ message }: { message: string }) {
  return (
    <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
      {message}
    </div>
  );
}

export function MockBanner() {
  const { data } = useQuery({
    queryKey: ["ai-mode"],
    queryFn: () => api.get<{ ai_mode: string }>("/api/v1/health/live"),
    retry: false,
  });
  if (data?.ai_mode !== "mock") return null;
  return (
    <div
      role="status"
      className="bg-orange-50 px-4 py-2 text-center text-xs font-medium text-orange-900"
    >
      Development mock · AI responses and transcripts are simulated. Playback uses your browser.
    </div>
  );
}
