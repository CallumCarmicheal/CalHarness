import { useState } from "react";
import type { ToolPart } from "./types";

const STATES: Record<ToolPart["status"], string> = {
  waiting: "Waiting", approval: "Needs your answer", running: "Running…", done: "Done", error: "Failed", denied: "Not allowed", cancelled: "Stopped",
};

function pretty(text: string): string {
  try {
    const value: unknown = JSON.parse(text);
    return typeof value === "object" && value ? JSON.stringify(value, null, 2) : text;
  } catch {
    return text;
  }
}

function brief(input: Record<string, unknown>): string {
  return Object.values(input).filter((v) => v !== "" && v !== null).map((v) => (typeof v === "string" ? v : JSON.stringify(v))).join(", ").replace(/\s+/g, " ").slice(0, 120);
}

export function ToolCard({ part, onDecide }: { part: ToolPart; onDecide: (callId: string, decision: string) => Promise<boolean> }) {
  const [sent, setSent] = useState(false);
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
  return (
    <>
      <details className="tool-card">
        <summary>
          <strong>{name}</strong>
          <span className="brief">{brief(input)}</span>
          <span className={`tool-state ${failed ? "failed" : ""}`}>
            {part.status === "done" && part.seconds !== undefined ? `${part.seconds} s` : STATES[part.status]}
          </span>
        </summary>
        <div>
          {part.server && <p className="hint">From {part.server}</p>}
          <h4>Arguments</h4>
          <pre tabIndex={0}>{part.raw ?? JSON.stringify(input, null, 2)}</pre>
          {part.result !== undefined && <><h4>Result</h4><pre tabIndex={0}>{pretty(part.result)}</pre></>}
        </div>
      </details>
      {part.full_length && (
        <p className="hint">The result was cut: it had {part.full_length.toLocaleString()} characters, more than the limit in Settings.</p>
      )}
      {part.images?.map((url) => <img key={url} className="tool-image" src={url} alt={`Result of ${name}`} />)}
    </>
  );
}
