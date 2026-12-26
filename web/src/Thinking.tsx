import { useLayoutEffect, useRef, useState } from "react";
import type { Appearance } from "./appearance";
import { Icon } from "./icons";
import { Markdown } from "./Markdown";

export function duration(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)} ${seconds === 1 ? "second" : "seconds"}`;
  return `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s`;
}

/** While the model thinks this is a small box that follows the text. After that it folds to one line. */
export function Thinking({ text, seconds, live, look }: { text: string; seconds?: number; live: boolean; look: Appearance["thinking"] }) {
  const [chosen, setChosen] = useState<boolean | null>(null);
  const open = chosen ?? look === "open";
  const peek = live && !open && chosen === null && look === "box";
  const body = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  useLayoutEffect(() => {
    const el = body.current;
    if (!el) return;
    if (peek && following.current) el.scrollTop = el.scrollHeight;
    el.classList.toggle("more", peek && el.scrollTop > 4);
  }, [text, peek]);
  const title = live ? "Thinking" : seconds === undefined ? "Thoughts" : `Thought for ${duration(seconds)}`;
  return (
    <section className={`fold thinking ${peek ? "peek" : ""}`} aria-label="Thinking">
      <button type="button" className="fold-title" aria-expanded={open} onClick={() => setChosen(!open)}>
        <Icon name={open ? "down" : "right"} size={14} />
        <span className={live ? "shimmer" : ""}>{title}</span>
      </button>
      {(open || peek) && (
        <div ref={body} className="fold-body" tabIndex={peek ? 0 : undefined} onScroll={(e) => {
          const el = e.currentTarget;
          following.current = el.scrollHeight - el.scrollTop - el.clientHeight < 12;
        }}><Markdown text={text.trim()} /></div>
      )}
    </section>
  );
}
