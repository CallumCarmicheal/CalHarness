import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import type { Message } from "./types";

type Stop = { id: string; mine: boolean; text: string };
const MOST = 34; // Marks that fit beside a chat. A longer chat gets one for several turns.

const known = new WeakMap<Message, string>();
/** One line that tells what a message is about. */
export function titleOf(message: Message): string {
  const old = known.get(message);
  if (old !== undefined) return old;
  const title = findTitle(message);
  known.set(message, title);
  return title;
}

function findTitle({ role, parts, status }: Message): string {
  let block = "";
  for (const part of parts) {
    if (part.type !== "text") continue;
    let fence = "";
    for (const line of part.text.slice(0, 4000).split("\n")) {
      const mark = line.match(/^\s*(`{3,}|~{3,})\s*(\S*)/);
      if (mark) { if (!fence) { fence = mark[1]; block ||= mark[2] || "code"; } else if (mark[1].startsWith(fence)) fence = ""; continue; }
      const text = fence ? "" : line.replace(/^\s*(#+|[-*+>]|\d+\.)\s+/, "").replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/(\*\*|__|`)/g, "").replace(/^[\s|:-]+$/, "").trim();
      if (text) return text.slice(0, 140);
    }
  }
  if (block) return block === "openui" || block === "openui-lang" ? "Visual reply" : `Code: ${block}`;
  if (role === "user") return parts.flatMap((p) => (p.type === "file" || p.type === "image" ? [p.name || "Image"] : [])).join(", ") || "Sent by a plugin";
  return status === "streaming" ? "Writing…" : status === "error" ? "Failed" : parts.some((p) => p.type === "tool") ? "Used tools" : "Empty reply";
}

/** Marks at the edge of the chat, one for each message. Pointing at them lists the messages by their first line. */
export function JumpMarks({ path, scroller, onJump }: { path: Message[]; scroller: RefObject<HTMLDivElement | null>; onJump: (id: string) => void }) {
  const stops = useMemo<Stop[]>(() => path.map((m) => ({ id: m.id, mine: m.role === "user", text: titleOf(m) })), [path]);
  const [current, setCurrent] = useState(0);
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLElement>(null);
  const timer = useRef<number | undefined>(undefined);
  const later = (next: boolean, wait: number) => { clearTimeout(timer.current); timer.current = window.setTimeout(() => setOpen(next), wait); };
  useEffect(() => () => clearTimeout(timer.current), []);

  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    let frame = 0;
    const find = () => {
      frame = 0;
      const all = el.querySelectorAll("[data-message-id]");
      const line = el.getBoundingClientRect().top + 60;
      // The last one that starts above the line. They are in order, so half of them can be left out each time.
      let low = 0, high = all.length - 1;
      while (low < high) {
        const middle = Math.ceil((low + high) / 2);
        if (all[middle].getBoundingClientRect().top <= line) low = middle; else high = middle - 1;
      }
      setCurrent(el.scrollTop > 0 && el.scrollHeight - el.scrollTop - el.clientHeight < 4 ? all.length - 1 : low);
    };
    const soon = () => { frame ||= requestAnimationFrame(find); };
    soon();
    el.addEventListener("scroll", soon, { passive: true });
    return () => { el.removeEventListener("scroll", soon); cancelAnimationFrame(frame); };
  }, [scroller, stops]);
  useEffect(() => {
    if (!open) return;
    root.current!.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "center" });
    const outside = (e: PointerEvent) => { if (!root.current!.contains(e.target as Node)) setOpen(false); };
    window.addEventListener("pointerdown", outside);
    return () => window.removeEventListener("pointerdown", outside);
  }, [open]);

  const mine = stops.filter((s) => s.mine).length;
  if (mine < 2) return null;
  // All of them, or only the user's messages, or one mark for a few of those.
  const at = stops.map((_, i) => i).filter((i) => stops.length <= MOST || stops[i].mine);
  const step = Math.max(1, at.length / MOST);
  const marks = at.filter((_, i) => Math.floor(i / step) !== Math.floor((i - 1) / step));
  const lit = marks.findLast((i) => i <= current) ?? marks[0];
  return (
    <nav className="jump" ref={root} aria-label="Jump to a message" onPointerEnter={(e) => e.pointerType === "mouse" && later(true, 120)} onPointerLeave={(e) => e.pointerType === "mouse" && later(false, 250)}
      onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) later(false, 0); }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && open) { e.stopPropagation(); setOpen(false); root.current!.querySelector<HTMLElement>(".marks")!.focus(); }
        const move = { ArrowDown: 1, ArrowUp: -1 }[e.key];
        if (!move || !open) return;
        e.preventDefault();
        const items = [...root.current!.querySelectorAll<HTMLElement>("li button")];
        const now = items.indexOf(document.activeElement as HTMLElement);
        (items[now < 0 ? current : now + move])?.focus();
      }}>
      <button type="button" className="marks" aria-label="List of messages" aria-expanded={open} onClick={() => { clearTimeout(timer.current); setOpen(true); }}>
        {marks.map((i) => <i key={stops[i].id} className={`${stops[i].mine ? "mine" : ""} ${i === lit ? "on" : ""}`} />)}
      </button>
      {open && (
        <ol>
          {stops.map((s, i) => (
            <li key={s.id} className={s.mine ? "mine" : ""}>
              <button type="button" aria-current={i === current ? "true" : undefined} title={s.text} onClick={() => { onJump(s.id); setOpen(false); }}><i /><span>{s.text}</span></button>
            </li>
          ))}
        </ol>
      )}
    </nav>
  );
}
