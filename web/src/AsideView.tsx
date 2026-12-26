import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { MessageView, type MessageActions } from "./MessageView";
import { Icon } from "./icons";
import { activePath, versionsOf } from "./tree";
import type { Appearance } from "./appearance";
import type { ContextPart, Model, Plugin } from "./types";
import { IconButton } from "./ui";
import { useChat } from "./useChat";

const NONE: string[] = [];

/** A small chat that knows the open one as it was when it was asked. It is only in memory. */
export function AsideView({ id, base, look, models, plugins, onSend, onStop, onKeep, onEnd, onGone, onNotice }: {
  id: string; /** What the buttons do in the open chat. Some do something else here. */ base: MessageActions; look: Appearance; models: Model[]; plugins: Plugin[];
  onSend: (text: string, context?: string, about?: ContextPart["about"]) => Promise<boolean>; onStop: () => void; onKeep: () => void; onEnd: () => void; onGone: () => void; onNotice: (text: string) => void;
}) {
  const { state } = useChat(id, { onNotice, onGone, onChange: () => {} });
  const [editing, setEditing] = useState<string | null>(null);
  const [text, setText] = useState("");
  const box = useRef<HTMLTextAreaElement>(null), list = useRef<HTMLDivElement>(null), following = useRef(true);
  const path = useMemo(() => {
    const all = activePath(state?.messages ?? [], state?.chat.active_leaf_id ?? null);
    return all.slice(all.findIndex((m) => m.id === state?.chat.starts_after) + 1);
  }, [state?.messages, state?.chat.active_leaf_id]);
  const versions = useMemo(() => versionsOf(state?.messages ?? []), [state?.messages]);
  const running = !!state?.running;
  useEffect(() => { box.current?.focus(); following.current = true; }, [id]);
  useLayoutEffect(() => { if (following.current && list.current) list.current.scrollTop = list.current.scrollHeight; }, [path]);
  useLayoutEffect(() => { const el = box.current!; el.style.height = "auto"; el.style.height = `${el.scrollHeight}px`; }, [text]);
  const send = async (said: string, context?: string, about?: ContextPart["about"]) => {
    if (!said.trim() || running) return;
    following.current = true;
    if (!context) setText("");
    if (!(await onSend(said, context, about)) && !context) setText(said);
  };
  const sendRef = useRef(send);
  sendRef.current = send;
  const all = useRef(path);
  all.current = path;
  const actions = useMemo<MessageActions>(() => ({
    ...base, history: () => all.current, setEditing, send: async (said, context, about) => { await sendRef.current(said, context, about); return true; }, compose: (said) => { setText(said); box.current?.focus(); },
    openPanel: () => onNotice("Keep this chat first to open it at the side."),
  }), [base]);
  return (
    <div className="aside-view">
      <div className="aside-tools">
        <span title="Nothing here becomes part of the chat">Not saved</span>
        <button type="button" disabled={running} title="Saves it as a chat of its own" onClick={onKeep}>Keep as a chat</button>
        <button type="button" onClick={onEnd}>Discard</button>
      </div>
      <div className="aside-list" ref={list} onScroll={(e) => { const el = e.currentTarget; following.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; }}>
        {path.map((m, i) => (
          <MessageView key={m.id} news={null} message={m} found={false} versions={versions.get(m.id) ?? NONE} isLast={i === path.length - 1} busy={running} editing={editing === m.id} models={models}
            actions={actions} thinking={look.thinking} steps={look.steps} showModel={false} plugins={plugins} panel={null} />
        ))}
      </div>
      <form className="aside-box" onSubmit={(e) => { e.preventDefault(); void send(text); }}>
        <textarea ref={box} rows={1} value={text} aria-label="Ask on the side" placeholder={running ? "Wait for the answer" : "Ask more"} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing) return;
            if (e.key === "Enter" && (look.sendKey === "enter" ? !e.shiftKey : e.ctrlKey || e.metaKey)) { e.preventDefault(); e.stopPropagation(); void send(text); }
            if (e.key === "Escape" && running) { e.stopPropagation(); onStop(); }
          }} />
        {running ? <IconButton icon="stop" label="Stop this answer (Esc)" className="round" onClick={onStop} /> : <button type="submit" className="icon-button round ask" aria-label="Ask" title="Ask" disabled={!text.trim()}><Icon name="send" size={17} /></button>}
      </form>
    </div>
  );
}
