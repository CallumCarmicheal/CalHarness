import { memo, useEffect, useRef, useState } from "react";
import { Attachments } from "./Attachments";
import { Reply } from "./Reply";
import { plainText } from "./tree";
import type { Attachment, Message, Model, TextPart } from "./types";
import { ToolCard } from "./ToolCard";
import { CopyButton, IconButton, Menu } from "./ui";

export type MessageActions = {
  edit: (m: Message, texts: Record<string, string>, regenerate: boolean) => Promise<boolean>;
  regenerate: (m: Message, model?: string) => void;
  resume: (m: Message) => void;
  undoContinue: (m: Message) => void;
  activate: (id: string) => void;
  branch: (m: Message) => void;
  remove: (m: Message) => void;
  setEditing: (id: string | null) => void;
  decide: (chatId: string, callId: string, decision: string) => Promise<boolean>;
  send: (text: string, context?: string) => Promise<boolean>;
  openPanel: (block: { message: string; id: string } | null) => void;
  openLink: (url: string) => void;
  notify: (text: string) => void;
};

type Props = {
  message: Message;
  versions: string[];
  isLast: boolean;
  busy: boolean;
  editing: boolean;
  models: Model[];
  panel: string | null;
  actions: MessageActions;
};

function Editor({ message, actions }: { message: Message; actions: MessageActions }) {
  const editable = message.parts.map((p, i) => ({ p, i })).filter((x): x is { p: TextPart; i: number } => x.p.type === "text");
  const fields = editable.length ? editable.map(({ p, i }) => ({ i, text: p.text })) : [{ i: message.parts.length, text: "" }];
  const [texts, setTexts] = useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.i, f.text])));
  const box = useRef<HTMLDivElement>(null);
  const mine = message.role === "user";

  useEffect(() => {
    const first = box.current?.querySelector("textarea");
    first?.focus();
    first?.setSelectionRange(first.value.length, first.value.length);
  }, []);

  const save = async (regenerate: boolean) => {
    if (await actions.edit(message, texts, regenerate)) actions.setEditing(null);
  };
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
      {fields.map((f) => (
        <textarea key={f.i} aria-label="Message text" value={texts[f.i]} spellCheck={mine}
          onChange={(e) => setTexts({ ...texts, [f.i]: e.target.value })} />
      ))}
      <div className="editor-buttons">
        {mine && <button type="button" className="primary" onClick={() => save(true)}>Save and regenerate</button>}
        <button type="button" className={mine ? "" : "primary"} onClick={() => save(false)}>Save</button>
        <button type="button" onClick={() => actions.setEditing(null)}>Cancel</button>
        <span className="hint">
          {mine ? "Regenerating keeps the old version. Save changes this one." : "The model will see your edited text."}
        </span>
      </div>
    </div>
  );
}

function Reasoning({ text, live }: { text: string; live: boolean }) {
  return (
    <details className="reasoning">
      <summary>{live ? "Thinking…" : "Reasoning"}</summary>
      <div>{text.trim()}</div>
    </details>
  );
}

const WAITING: Record<NonNullable<Message["phase"]>, string> = {
  waiting: "Waiting for the model…", thinking: "Thinking…", calling: "Preparing a tool call…", writing: "", approval: "", tool: "",
};

function Outcome({ message }: { message: Message }) {
  const [code, detail] = message.error ? [message.error.split(": ", 1)[0], message.error.slice(message.error.indexOf(": ") + 2)] : [];
  if (message.status === "error") {
    return (
      <div className="outcome error" role="alert">
        {detail}
        {code === "context_exceeded" && " Start a new chat, delete earlier messages, or load the model with a longer context."}
      </div>
    );
  }
  const empty = !plainText(message) && !message.parts.some((p) => p.type === "tool");
  if (message.status === "stopped") return <div className="outcome">{empty ? "Stopped before any text was written." : "You stopped this reply."}</div>;
  if (message.status === "interrupted") return <div className="outcome">CalHarness closed during this reply. The text so far was kept.</div>;
  if (message.status === "done" && message.usage?.finish_reason === "length") return <div className="outcome">This reply reached the token limit.</div>;
  if (message.usage?.finish_reason === "max_steps") return <div className="outcome">Stopped at the limit for tool steps in one reply. Continue gives it more.</div>;
  if (message.status === "done" && empty) return <div className="outcome">The model returned an empty reply.</div>;
  return null;
}

function Stats({ message }: { message: Message }) {
  const { usage } = message;
  const bits = [message.model];
  if (usage?.completion_tokens) bits.push(`${usage.estimated ? "~" : ""}${usage.completion_tokens} tokens`);
  if (usage?.tokens_per_second) bits.push(`${usage.tokens_per_second} tok/s`);
  return <span className="stats">{bits.filter(Boolean).join(" · ")}</span>;
}

export const MessageView = memo(function MessageView({ message, versions, isLast, busy, editing, models, panel, actions }: Props) {
  const live = message.status === "streaming";
  const mine = message.role === "user";
  const at = versions.indexOf(message.id);
  const lastPart = message.parts.length - 1;

  return (
    <article className={`message ${message.role}`} data-message-id={message.id} aria-label={mine ? "You" : "Assistant"} aria-busy={live}>
      {editing ? <Editor message={message} actions={actions} /> : (
        <div className="content">
          {!!message.usage?.context_changed?.length && (
            <div className="hint">Changed since the last reply: {message.usage.context_changed.join(", ")}. The model had to reread the chat.</div>
          )}
          {!!message.usage?.left_out && <div className="hint">The first {message.usage.left_out} messages of this chat no longer fit and were left out of this request.</div>}
          <Attachments files={message.parts.filter((p): p is Attachment => p.type === "image" || p.type === "file")} />
          {message.parts.map((part, i) => {
            if (part.type === "reasoning") return <Reasoning key={i} text={part.text} live={live && i === lastPart} />;
            if (part.type === "context" && !part.at)
              return <details key={i} className="reasoning"><summary>Sent with the button</summary><div>{part.text}</div></details>;
            if (part.type === "tool") return <ToolCard key={i} part={part} onDecide={(call, decision) => actions.decide(message.chat_id, call, decision)} />;
            if (part.type !== "text") return null;
            return mine ? <div key={i} className="plain">{part.text}</div> : <Reply key={i} message={message} index={i} text={part.text} actions={actions} panel={panel} />;
          })}
          {live && (
            <div className="waiting" role="status">{WAITING[message.phase ?? "waiting"]}</div>
          )}
          {!live && !mine && <Outcome message={message} />}
        </div>
      )}
      {!editing && !live && (
        <div className={`actions ${isLast ? "shown" : ""}`}>
          {versions.length > 1 && (
            <span className="versions">
              <IconButton icon="left" label="Previous version" disabled={at === 0} onClick={() => actions.activate(versions[at - 1])} />
              <span aria-label={`Version ${at + 1} of ${versions.length}`}>{at + 1}/{versions.length}</span>
              <IconButton icon="right" label="Next version" disabled={at === versions.length - 1} onClick={() => actions.activate(versions[at + 1])} />
            </span>
          )}
          <span className="tools">
            <CopyButton label="Copy message" text={() => plainText(message)} />
            <IconButton icon="edit" label="Edit" disabled={busy} onClick={() => actions.setEditing(message.id)} />
            {!mine && (
              <>
                <span className="split">
                  <IconButton icon="retry" label="Regenerate" disabled={busy} onClick={() => actions.regenerate(message)} />
                  {models.length > 0 && !busy && (
                    <Menu icon="down" label="Regenerate with another model"
                      items={models.map((m) => ({ label: m.name, onSelect: () => actions.regenerate(message, m.id) }))} />
                  )}
                </span>
                {isLast && <IconButton icon="forward" label="Continue" disabled={busy} onClick={() => actions.resume(message)} />}
                {message.undo && <IconButton icon="undo" label="Undo continue" disabled={busy} onClick={() => actions.undoContinue(message)} />}
              </>
            )}
            {mine && isLast && <IconButton icon="retry" label="Get a reply" disabled={busy} onClick={() => actions.regenerate(message)} />}
            <IconButton icon="branch" label="Branch into a new chat" onClick={() => actions.branch(message)} />
            <IconButton icon="trash" label="Delete" disabled={busy} onClick={() => actions.remove(message)} />
          </span>
          {!mine && <Stats message={message} />}
        </div>
      )}
    </article>
  );
});
