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
  const wheelTarget = useRef<number | null>(null);
  const page = useRef<HTMLDivElement>(null);

  function cancel() {
    cancelAnimationFrame(frame.current);
    wheelTarget.current = null;
  }

  useEffect(() => {
    const landing = page.current!;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    let position = 0;
    let lastTime = 0;

    function glide(time: number) {
      if (wheelTarget.current === null) return;
      const remaining = wheelTarget.current - position;
      const elapsed = Math.max(0, time - lastTime);
      lastTime = time;
      position += remaining * (1 - Math.exp(-elapsed / 130));
      if (Math.abs(remaining) < 0.5) {
        position = wheelTarget.current;
        wheelTarget.current = null;
      } else {
        frame.current = requestAnimationFrame(glide);
      }
      window.scrollTo({ top: position, behavior: "instant" });
    }

    function onWheel(event: WheelEvent) {
      if (reduced.matches || !event.cancelable || event.defaultPrevented || event.ctrlKey ||
          event.shiftKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY) ||
          (event.target as Element).closest("select")) {
        cancel();
        return;
      }
      event.preventDefault();
      const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? window.innerHeight : 1;
      const delta = event.deltaY * unit * 0.85;
      if (wheelTarget.current === null) {
        cancel();
        position = window.scrollY;
        lastTime = performance.now();
        frame.current = requestAnimationFrame(glide);
      }
      let base = wheelTarget.current ?? position;
      if ((base - position) * delta < 0) base = position;
      const max = document.documentElement.scrollHeight - window.innerHeight;
      wheelTarget.current = Math.min(max, Math.max(0, base + delta));
    }

    landing.addEventListener("wheel", onWheel, { passive: false });
    reduced.addEventListener("change", cancel);
    window.addEventListener("popstate", cancel);
    return () => {
      cancel();
      landing.removeEventListener("wheel", onWheel);
      reduced.removeEventListener("change", cancel);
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
