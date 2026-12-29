"use client";

import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { getActiveSectionIndex } from "@/lib/scroll";

const sections = [
  ["top", "Home"],
  ["how", "How it works"],
  ["example", "Try a lesson"],
  ["faq", "FAQ"],
];

export function LandingNav() {
  const [active, setActive] = useState("top");

  useEffect(() => {
    const targets = sections.map(([id]) => document.getElementById(id));
    let rafId = 0;

    function update() {
      rafId = 0;
      const threshold = window.innerHeight * 0.45;
      const tops = targets.map(el => (el ? el.getBoundingClientRect().top : Number.POSITIVE_INFINITY));
      const nextId = sections[getActiveSectionIndex(tops, threshold)][0];
      setActive(prev => (prev === nextId ? prev : nextId));
    }

    function scheduleUpdate() {
      if (!rafId) rafId = requestAnimationFrame(update);
    }

    update();
    window.addEventListener("scroll", scheduleUpdate, { passive: true });
    window.addEventListener("resize", scheduleUpdate, { passive: true });
    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("resize", scheduleUpdate);
    };
  }, []);

  return (
    <nav aria-label="Page sections">
      {sections.map(([id, label]) => (
        <a key={id} href={`#${id}`} aria-current={active === id ? "location" : undefined}>{label}</a>
      ))}
    </nav>
  );
}

export function LandingScroll({ children }: { children: ReactNode }) {
  const frame = useRef(0);
  const page = useRef<HTMLDivElement>(null);

  // Native scrolling only: the previous wheel-hijack glide fought the browser
  // and forced a scrollTo per animation frame. Anchor clicks below still
  // smooth-scroll to sections.
  function cancel() {
    cancelAnimationFrame(frame.current);
  }

  useEffect(() => {
    window.addEventListener("popstate", cancel);
    return () => {
      cancel();
      window.removeEventListener("popstate", cancel);
    };
  }, []);

  function follow(event: MouseEvent<HTMLDivElement>) {
    if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const link = (event.target as Element).closest<HTMLAnchorElement>('a[href^="#"]');
    if (!link || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const target = document.getElementById(link.hash.slice(1));
    if (!target) return;

    event.preventDefault();
    cancel();
    const root = document.documentElement;
    const start = window.scrollY;
    const offset = parseFloat(getComputedStyle(root).scrollPaddingTop) + parseFloat(getComputedStyle(target).scrollMarginTop);
    const end = start + target.getBoundingClientRect().top - offset;
    const distance = Math.max(0, Math.min(end, root.scrollHeight - root.clientHeight)) - start;
    const duration = Math.min(1800, 620 + Math.abs(distance) * 0.42);
    const began = performance.now();
    if (location.hash !== link.hash) history.pushState(null, "", link.hash);

    function move(time: number) {
      const t = Math.max(0, Math.min(1, (time - began) / duration));
      window.scrollTo({ top: start + distance * (1 - Math.cos(Math.PI * t)) / 2, behavior: "instant" });
      if (t < 1) frame.current = requestAnimationFrame(move);
      else target?.focus({ preventScroll: true });
    }
    frame.current = requestAnimationFrame(move);
  }

  return (
    <div ref={page} id="top" tabIndex={-1} className="landing" onClick={follow} onTouchStart={cancel}
      onPointerDown={cancel} onKeyDown={cancel}>
      {children}
    </div>
  );
}
