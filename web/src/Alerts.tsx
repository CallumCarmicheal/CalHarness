import { useEffect, useRef, useState } from "react";
import { Icon } from "./icons";
import type { Chat } from "./types";

/** Every chat that stands still until the user answers, in a small panel. In the top right corner, on every page. */
export function Alerts({ chats, onOpen }: { chats: Chat[]; onOpen: (chat: string) => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const waiting = chats.filter((c) => c.waits_for);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); setOpen(false); box.current?.querySelector("button")?.focus(); } };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", key, true);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", key, true); };
  }, [open]);
  const count = waiting.length;
  return (
    <div className="alerts" ref={box}>
      <button type="button" className={`icon-button ${count ? "waiting" : ""}`} aria-expanded={open} aria-label={count ? `${count} chat${count > 1 ? "s wait" : " waits"} for you` : "Nothing waits for you"} title={count ? "Waiting for you" : "Nothing waits for you"} onClick={() => setOpen(!open)}>
        <Icon name="bell" size={18} />{count > 0 && <span aria-hidden="true">{count > 9 ? "9+" : count}</span>}</button>
      {open && (
        <section className="alerts-panel" aria-label="Waiting for you">
          <h2>Waiting for you</h2>
          {count ? <ul>{waiting.map((c) => (
            <li key={c.id}><button type="button" onClick={() => { setOpen(false); onOpen(c.id); }}>
              <Icon name={c.waits_as === "approval" ? "shield" : "chats"} size={16} />
              <span><b>{c.title}</b><small>{c.waits_as === "approval" ? "Asks before it uses a tool: " : ""}{c.waits_text || "Needs your answer"}</small></span>
            </button></li>))}</ul> : <p className="hint">No chat has a question right now. Chats that ask you something, or wait for you to allow a tool, are listed here.</p>}
        </section>
      )}
    </div>
  );
}
