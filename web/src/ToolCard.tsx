import { useState } from "react";
import { Icon } from "./icons";
import type { ToolPart } from "./types";
import { Picture } from "./ui";

const STATES: Record<ToolPart["status"], string> = {
  waiting: "Waiting", approval: "Needs your answer", running: "Running", done: "Done", error: "Failed", denied: "Not allowed", cancelled: "Stopped",
};

export function pretty(text: string): string {
  try {
    const value: unknown = JSON.parse(text);
    return typeof value === "object" && value ? JSON.stringify(value, null, 2) : text;
  } catch {
    return text;
  }
}

export function brief(input: Record<string, unknown>): string {
  return Object.values(input).filter((v) => v !== "" && v !== null).map((v) => (typeof v === "string" ? v : JSON.stringify(v))).join(", ").replace(/\s+/g, " ").slice(0, 160);
}

export function ToolCard({ part, onDecide }: { part: ToolPart; onDecide: (callId: string, decision: string) => Promise<boolean> }) {
  const [sent, setSent] = useState(false);
  const [open, setOpen] = useState(false);
  const [original, setOriginal] = useState(false);
  const input = part.input ?? part.args;
  const name = part.tool ?? part.name;
  const answer = async (decision: string) => {
    setSent(true);
    if (!(await onDecide(part.call_id, decision))) setSent(false);
  };

  if (part.status === "approval") {
    return (
      <section className="tool-card approval" aria-label={`Allow ${name}?`}>
        <p>Allow <strong>{name}</strong> from <strong>{part.server}</strong> to run?</p>
        <pre tabIndex={0}>{Object.keys(input).length ? JSON.stringify(input, null, 2) : "No arguments"}</pre>
        <div className="editor-buttons">
          <button type="button" className="primary" disabled={sent} onClick={() => answer("once")}>Allow once</button>
          <button type="button" disabled={sent} onClick={() => answer("always")} title={`Stop asking about ${name}. You can change this under Tools.`}>Always allow</button>
          <button type="button" disabled={sent} onClick={() => answer("deny")}>Deny</button>
        </div>
      </section>
    );
  }
  const failed = part.status === "error" || part.status === "denied";
  const running = part.status === "running" || part.status === "waiting";
  return (
    <>
      <section className="fold tool-card" aria-label={`Tool call: ${name}`}>
        <button type="button" className="fold-title" aria-expanded={open} onClick={() => setOpen(!open)}>
          <Icon name={open ? "down" : "right"} size={14} />
          <strong className={running ? "shimmer" : ""}>{name}</strong>
          <span className="brief">{brief(input)}</span>
          {part.original !== undefined && <span className="tag">Edited</span>}
          <span className={`tool-state ${failed ? "failed" : ""}`}>
            {part.status === "done" && part.seconds !== undefined ? `${part.seconds} s` : STATES[part.status]}
          </span>
        </button>
        {open && (
          <div className="fold-body">
            {part.server && <p className="hint">From {part.server}</p>}
            <h4>Arguments</h4>
            <pre tabIndex={0}>{part.raw ?? JSON.stringify(input, null, 2)}</pre>
            {part.result !== undefined && (
              <>
                <h4>
                  {original ? "Original result" : "Result"}
                  {part.original !== undefined && <button type="button" className="link" onClick={() => setOriginal(!original)}>{original ? "Show your edit" : "Show the original"}</button>}
                </h4>
                <pre tabIndex={0}>{pretty(original ? part.original ?? "" : part.result)}</pre>
              </>
            )}
          </div>
        )}
      </section>
      {part.full_length && (
        <p className="hint">The result was cut: it had {part.full_length.toLocaleString()} characters, more than the limit in Settings.</p>
      )}
      {!!part.images?.length && (
        <div className={`tool-images ${part.images.length > 1 || part.tool === "view_images" ? "small" : ""}`}>
          {part.images.map((url, i) => <Picture key={i} src={url} alt={`Result ${i + 1} of ${name}`} />)}
        </div>
      )}
    </>
  );
}
