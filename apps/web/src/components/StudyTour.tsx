"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { takeTourRequest } from "@/lib/tour";
import { Button } from "./ui";
import "./tour.css";

const steps = [
  ["overview", "Welcome to RecallOS", "Read a passage, test what you remember and revisit difficult ideas. Your overview tracks your reading goal and progress."],
  ["navigation", "Find your way around", "Use the menu to move between your Library, Brain Test and Daily Revision. You can restart this tour in Settings."],
  ["score", "Check your recall", "After reading, open Brain Test and pick a book. Answer in your own words. Your average score appears here."],
  ["revision", "Know when to review", "Due for revision counts the ideas ready for another try. Open it to start your daily review."],
  ["library", "You’re ready to read", "Choose Open library, then Upload PDF. For notes, choose Add text and paste at least 40 characters. Save your notes to start reading."],
];

export function StudyTour() {
  const client = useQueryClient();
  const [active, setActive] = useState(false);
  useEffect(() => {
    if (takeTourRequest(client)) setActive(true);
  }, [client]);
  return active ? <Walkthrough dismiss={() => setActive(false)} /> : null;
}

function Walkthrough({ dismiss }: { dismiss: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const ring = useRef<HTMLDivElement>(null);
  const [index, setIndex] = useState(0);
  const [target, title, description] = steps[index];
  const last = index === steps.length - 1;

  useLayoutEffect(() => {
    const modal = dialog.current!;
    modal.showModal();
    return () => modal.close();
  }, []);

  useLayoutEffect(() => {
    const modal = dialog.current!;
    const highlight = ring.current!;
    const targets = Array.from(document.querySelectorAll<HTMLElement>('[data-tour="' + target + '"]'));
    function position() {
      const width = document.documentElement.clientWidth;
      const height = window.innerHeight;
      const { offsetHeight: h, offsetWidth: w } = modal;
      const element = targets.find(el => el.getClientRects().length);
      const box = element?.getBoundingClientRect();
      let left = (width - w) / 2;
      let top = (height - h) / 2;
      highlight.hidden = true;
      if (box && box.top >= 0 && box.bottom <= height) {
        const beside = box.right + w + 32 <= width;
        const below = box.bottom + h + 32 <= height;
        if (beside || below || box.top >= h + 32) {
          left = beside ? box.right + 20 : box.left + (box.width - w) / 2;
          top = beside ? box.top : below ? box.bottom + 20 : box.top - h - 20;
          Object.assign(highlight.style, {
            left: box.left - 5 + "px", top: box.top - 5 + "px",
            width: box.width + 10 + "px", height: box.height + 10 + "px",
          });
          highlight.hidden = false;
        }
      }
      modal.style.left = Math.max(12, Math.min(left, width - w - 12)) + "px";
      modal.style.top = Math.max(12, Math.min(top, height - h - 12)) + "px";
    }

    const observer = new ResizeObserver(position);
    observer.observe(modal);
    targets.forEach(el => {
      observer.observe(el);
      if (el.getClientRects().length) el.scrollIntoView({ block: "nearest", behavior: "instant" });
    });
    position();
    window.addEventListener("resize", position);
    window.addEventListener("scroll", position, true);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", position);
      window.removeEventListener("scroll", position, true);
    };
  }, [target]);

  return (
    <dialog ref={dialog} className="study-tour" aria-labelledby="tour-title" aria-describedby="tour-body"
      onCancel={dismiss}>
      <div ref={ring} className="tour-highlight" aria-hidden />
      <div className="tour-card study-card">
        <div className="flex items-center justify-between">
          <span className="text-sm font-semibold text-forest">Step {index + 1} of {steps.length}</span>
          <button aria-label="Close tour" className="grid size-10 place-items-center rounded-full hover:bg-sage" onClick={dismiss}>
            <X size={18} aria-hidden />
          </button>
        </div>
        <progress value={index + 1} max={steps.length} aria-label="Tour progress" className="mb-4 block h-1 w-full" />
        <div aria-live="polite" aria-atomic="true">
          <h2 id="tour-title">{title}</h2>
          <p id="tour-body" className="mt-2 text-sm leading-relaxed text-charcoal/75">{description}</p>
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-end gap-2">
          <button className="mr-auto py-3 text-sm text-forest hover:underline" onClick={dismiss}>Skip tour</button>
          {index > 0 && <Button variant="secondary" onClick={() => setIndex(index - 1)}>Previous</Button>}
          <Button onClick={() => {
            if (last) {
              dialog.current?.close();
              dismiss();
              document.querySelector<HTMLElement>('[data-tour="library"]')?.focus();
            } else setIndex(index + 1);
          }}>{last ? "Finish" : "Next"}</Button>
        </div>
      </div>
    </dialog>
  );
}
