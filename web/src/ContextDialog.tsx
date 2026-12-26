import { useEffect, useState } from "react";
import { api } from "./api";
import type { ChatContext, Model } from "./types";
import { Dialog } from "./ui";

const count = (n: number) => n.toLocaleString();

/** Everything the next request will contain, word for word. */
export function ContextDialog({ chatId, model, onClose }: { chatId: string; model?: Model; onClose: () => void }) {
  const [seen, setSeen] = useState<ChatContext | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<ChatContext>("GET", `/chats/${chatId}/context`).then(setSeen, (e: Error) => setError(e.message)); }, [chatId]);
  const total = seen ? seen.sections.reduce((n, s) => n + s.tokens, seen.message_tokens + seen.tool_tokens) : 0;
  return (
    <Dialog title="What the model sees" onClose={onClose} wide>
      {error && <p className="outcome error">{error}</p>}
      {seen && (
        <div className="context">
          <p>
            About {count(total)} tokens now{model?.context_length ? `, out of ${count(model.context_length)}` : ""}.
            {seen.last_prompt_tokens && <> LM Studio counted {count(seen.last_prompt_tokens)} for the last reply.</>}
          </p>
          <h3>Fixed start</h3>
          <p className="hint">Sent first, and kept the same so the model does not have to reread the chat each time.</p>
          {seen.sections.map((s) => (
            <details key={s.id}><summary>{s.title}<span>~{count(s.tokens)}</span></summary><pre tabIndex={0}>{s.text}</pre></details>
          ))}
          {seen.tools.length > 0 && (
            <details>
              <summary>{seen.tools.length} {seen.tools.length === 1 ? "tool" : "tools"}<span>~{count(seen.tool_tokens)}</span></summary>
              {seen.tools.map((t) => <div key={t.function.name}><strong>{t.function.name}</strong><pre tabIndex={0}>{JSON.stringify(t.function, null, 1)}</pre></div>)}
            </details>
          )}
          {!seen.sections.length && !seen.tools.length && <p className="hint">Nothing. The model gets only the chat.</p>}
          <h3>The chat</h3>
          {seen.left_out > 0 && <p>The first {count(seen.left_out)} messages no longer fit and are left out. They stay in the chat.</p>}
          <p className="hint">Reasoning is never sent back. Blocks marked context are added by CalHarness or by a button you pressed.</p>
          <details>
            <summary>{seen.messages.length} {seen.messages.length === 1 ? "message" : "messages"}<span>~{count(seen.message_tokens)}</span></summary>
            {seen.messages.map((m, i) => (
              <div key={i}><strong>{m.role}</strong><pre tabIndex={0}>{typeof m.content === "string" ? m.content : JSON.stringify(m.content, null, 1)}{m.tool_calls ? `\n${JSON.stringify(m.tool_calls, null, 1)}` : ""}</pre></div>
            ))}
          </details>
        </div>
      )}
    </Dialog>
  );
}
