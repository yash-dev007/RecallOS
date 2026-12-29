"use client";

import { useEffect, useRef, useState } from "react";
import { api, apiFetch } from "@/lib/api";

const IDLE_MS = 90_000;

export function useReadingSession(
  bookId: string,
  ready: boolean,
  onTick?: (seconds: number, paused: boolean) => void,
) {
  const savePage = useRef<(page: number) => void>(() => {});
  const [syncError, setSyncError] = useState(false);
  // The 1s tick reports via callback (typically a DOM ref write) instead of
  // setState, so the host page does not re-render every second.
  const onTickRef = useRef(onTick);
  onTickRef.current = onTick;

  useEffect(() => {
    if (!ready) return;
    let closed = false;
    let sessionId = "";
    let starting = false;
    let turns = 0;
    let pendingPage: number | undefined;
    let elapsed = 0;
    let saved = 0;
    let last = performance.now();
    let activeUntil = document.hasFocus() && !document.hidden ? last + IDLE_MS : last;

    function tick() {
      const now = performance.now();
      elapsed += Math.max(0, Math.min(now, activeUntil) - last);
      last = now;
      if (!closed) {
        onTickRef.current?.(Math.floor(elapsed / 1000), now >= activeUntil);
      }
    }

    function activity() {
      tick();
      if (!document.hidden && document.hasFocus()) activeUntil = last + IDLE_MS;
    }

    async function flush(start = false) {
      tick();
      if (starting || (!start && !closed && pendingPage === undefined && elapsed <= saved)) return;
      try {
        if (!sessionId) {
          starting = true;
          const session = await api.post<{ id: string }>("/api/v1/reading/sessions", { book_id: bookId });
          sessionId = session.id;
          starting = false;
        }
        const at = elapsed;
        const count = turns;
        await apiFetch(`/api/v1/reading/sessions/${sessionId}`, {
          method: "PATCH", keepalive: true,
          body: JSON.stringify({ page: pendingPage, pages_read: count, minutes: at / 60_000, ended: closed }),
        });
        saved = Math.max(saved, at);
        if (turns === count) pendingPage = undefined;
        if (!closed) setSyncError(false);
      } catch {
        starting = false;
        if (!closed) setSyncError(true);
      }
    }

    function pause() {
      tick();
      activeUntil = last;
      void flush();
    }

    function visibility() {
      if (document.hidden) pause();
      else activity();
    }

    savePage.current = page => {
      turns++;
      pendingPage = page;
      void flush();
    };
    const events = ["focus", "keydown", "pointerdown", "scroll", "pageshow"];
    for (const event of events) window.addEventListener(event, activity, true);
    window.addEventListener("blur", pause);
    window.addEventListener("pagehide", pause);
    document.addEventListener("visibilitychange", visibility);
    // Start while the reader is open so pagehide can send a single keepalive PATCH.
    const start = window.setTimeout(() => void flush(true), 0);
    const clock = window.setInterval(tick, 1000);
    const sync = window.setInterval(flush, 15000);
    return () => {
      closed = true;
      clearTimeout(start);
      clearInterval(clock);
      clearInterval(sync);
      for (const event of events) window.removeEventListener(event, activity, true);
      window.removeEventListener("blur", pause);
      window.removeEventListener("pagehide", pause);
      document.removeEventListener("visibilitychange", visibility);
      if (sessionId || starting || turns || elapsed > 0) void flush();
    };
  }, [bookId, ready]);

  return { savePage, syncError };
}
