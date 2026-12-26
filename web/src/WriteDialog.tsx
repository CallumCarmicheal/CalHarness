import { useState } from "react";
import { Running } from "./Extras";
import type { Extra, MadePart } from "./types";
import { Dialog, Picture } from "./ui";

/** What was typed stays until it is sent, also when the window is closed for a look at the chat. */
const drafts = new Map<string, string>();

/** A message about a picture, which can be written while the picture is still being made. */
export function WriteDialog({ message, extra: id, extras, enter, blind, onSend, onClose }: {
  message: string; extra: string; extras: Extra[]; /** Enter sends. Otherwise Ctrl+Enter does. */ enter: boolean; /** The model cannot see pictures. */ blind: boolean;
  onSend: (text: string, made?: MadePart) => Promise<boolean>; onClose: () => void;
}) {
  const extra = extras.find((e) => e.id === id);
  const [text, setText] = useState(() => drafts.get(id) ?? "");
  const [busy, setBusy] = useState(false);
  const running = !extra || extra.status === "running", lost = !running && !extra.images.length;
  const ready = !busy && !!text.trim();
  const write = (next: string) => { setText(next); drafts.set(id, next); };
  const send = async () => {
    if (!ready) return;
    setBusy(true);
    if (await onSend(text, lost ? undefined : { type: "made", message, extra: id })) { drafts.delete(id); onClose(); } else setBusy(false);
  };
  return (
    <Dialog title={extra?.label || "Write about the picture"} onClose={onClose} className="write-dialog">
      <form onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <div className="write-picture">
          {!extra ? <p className="shimmer" role="status">Starting…</p> : running ? <Running message={message} extra={extra} writing={false} />
            : lost ? <p className="failed" role="alert">{extra.note || "There is no picture."}</p> : extra.images.map((url) => <Picture key={url} src={url} alt={`Made from ${extra.label}`} />)}
        </div>
        <div className="write-text">
          <textarea autoFocus aria-label="Message about the picture" placeholder="What should the model do with this picture?" value={text} onChange={(e) => write(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && (enter ? !e.shiftKey : e.ctrlKey || e.metaKey) && !e.nativeEvent.isComposing) { e.preventDefault(); e.stopPropagation(); void send(); } }} />
          <footer>
            <span className="hint">{blind ? "This model cannot see images." : lost ? "The text is sent without a picture." : running ? "Your message waits in the queue and is sent with the picture as soon as it is finished." : "The picture goes with your message."}</span>
            <button type="button" onClick={onClose}>Close</button>
            <button type="submit" className="primary" disabled={!ready}>{lost ? "Send without it" : running ? "Send when finished" : "Send"}</button>
          </footer>
        </div>
      </form>
    </Dialog>
  );
}
