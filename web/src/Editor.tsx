import { useEffect, useRef, useState } from "react";
import type { MessageActions } from "./MessageView";
import { brief } from "./ToolCard";
import type { Message, TextPart, ToolPart } from "./types";

/** The text of a message, and for replies also what its tools answered. */
export function Editor({ message, actions }: { message: Message; actions: MessageActions }) {
  const mine = message.role === "user";
  const parts = message.parts.map((p, i) => ({ p, i })).filter((x): x is { p: TextPart | ToolPart; i: number } =>
    x.p.type === "text" || (x.p.type === "tool" && x.p.result !== undefined));
  const fields = parts.some(({ p }) => p.type === "text") ? parts : [...parts, { p: { type: "text", text: "" } as TextPart, i: message.parts.length }];
  const saved = Object.fromEntries(fields.map(({ p, i }) => [i, p.type === "tool" ? p.result! : p.text]));
  const [texts, setTexts] = useState<Record<string, string>>(saved);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const first = box.current?.querySelector<HTMLTextAreaElement>("textarea.main");
    first?.focus();
    first?.setSelectionRange(first.value.length, first.value.length);
  }, []);

  const save = async (regenerate: boolean) => {
    const changed = Object.fromEntries(Object.entries(texts).filter(([i, text]) => text !== saved[i]));
    if (await actions.edit(message, regenerate ? texts : changed, regenerate)) actions.setEditing(null);
  };
  const change = (i: number, text: string) => setTexts({ ...texts, [i]: text });
  return (
    <div className="editor" ref={box} onKeyDown={(e) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        actions.setEditing(null);
      } else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        void save(mine);
      }
    }}>
      {fields.map(({ p, i }) => p.type === "tool" ? (
        <div key={i} className="editor-tool">
          <div className="editor-label">
            <strong>{p.tool ?? p.name}</strong><span className="brief">{brief(p.input ?? p.args)}</span>
            {p.original !== undefined && texts[i] !== p.original && <button type="button" className="link" onClick={() => change(i, p.original!)}>Restore the original</button>}
          </div>
          <textarea className="code" aria-label={`Result of ${p.tool ?? p.name}`} value={texts[i]} spellCheck={false} onChange={(e) => change(i, e.target.value)} />
        </div>
      ) : (
        <textarea key={i} className="main" aria-label="Message text" value={texts[i]} spellCheck={mine} onChange={(e) => change(i, e.target.value)} />
      ))}
      <div className="editor-buttons">
        {mine && <button type="button" className="primary" onClick={() => save(true)}>Save and regenerate</button>}
        <button type="button" className={mine ? "" : "primary"} onClick={() => save(false)}>Save</button>
        <button type="button" onClick={() => actions.setEditing(null)}>Cancel</button>
        <span className="hint">
          {mine ? "Regenerating keeps the old version. Save changes this one."
            : parts.some(({ p }) => p.type === "tool") ? "The model will see your edits. Tools are not run again." : "The model will see your edited text."}
        </span>
      </div>
    </div>
  );
}
