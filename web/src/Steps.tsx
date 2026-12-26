import { useState, type ReactNode } from "react";
import { Icon } from "./icons";
import { duration } from "./Thinking";
import { ToolImages } from "./ToolCard";
import type { TextPart, ToolPart } from "./types";

/** Thinking and tool calls of a finished reply, on one line until opened. */
export function Steps({ parts, children }: { parts: (TextPart | ToolPart)[]; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const tools = parts.filter((p): p is ToolPart => p.type === "tool");
  const thought = parts.reduce((n, p) => n + (p.type === "reasoning" ? p.seconds ?? 0 : 0), 0);
  const counts = new Map<string, number>();
  for (const t of tools) counts.set(t.tool ?? t.name, (counts.get(t.tool ?? t.name) ?? 0) + 1);
  const failed = tools.filter((t) => t.status === "error" || t.status === "denied").length;
  const bits = [thought > 0 && `thought for ${duration(thought)}`, ...[...counts].map(([name, n]) => (n > 1 ? `${name} ×${n}` : name))].filter(Boolean);
  return (
    <>
      <section className={`steps ${open ? "open" : ""}`} aria-label="Steps">
        <button type="button" className="steps-title" aria-expanded={open} onClick={() => setOpen(!open)}>
          <Icon name="steps" size={15} /><strong>Worked</strong><Icon name={open ? "down" : "right"} size={13} />
          <span className="brief">{bits.join(" · ")}</span>
          {failed > 0 && <span className="failed">{failed} failed</span>}
        </button>
        {open && <div>{children}</div>}
      </section>
      {/* What a tool made is part of the answer, but what the model only looked at is not. */}
      {!open && tools.filter((t) => t.tool !== "view_images").map((t) => <ToolImages key={t.call_id} part={t} />)}
    </>
  );
}
