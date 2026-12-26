import { createContext, useContext, useEffect } from "react";
import { Icon } from "./icons";
import type { Chat, ContextPart, ToolPart } from "./types";

/** The chats there are, for what points at another one. */
export const ChatsContext = createContext<{ chats: Chat[]; open: (id: string) => void; reload: () => void }>({ chats: [], open: () => {}, reload: () => {} });

function ChatLink({ part, at }: { part: ToolPart; at: { id: string; title: string; agent?: boolean } }) {
  const { chats, open, reload } = useContext(ChatsContext);
  const chat = chats.find((c) => c.id === at.id), working = part.status === "running";
  // It has just been made, and the list does not know it yet.
  useEffect(() => { if (working && !chat) reload(); }, [working, !chat]);
  const state = chat?.needs_answer ? "Needs your answer" : at.agent && chat?.running ? "Agent, at work" : at.agent ? "Agent" : "Chat";
  return (
    <button type="button" className="wrote-item" title={`Open ${at.title}`} onClick={() => open(at.id)}>
      {chat?.needs_answer ? <span className="running-dot asks" /> : chat?.running ? <span className="spinner" /> : <Icon name={at.agent ? "robot" : "chats"} size={16} />}
      <span><b>{chat?.title ?? at.title}</b><small>{state}</small></span>
    </button>
  );
}

/** The chats that calls worked with, once each. */
export function LinkedChats({ parts }: { parts: ToolPart[] }) {
  const found = new Map(parts.flatMap((p) => (p.server === "chats" && p.data?.chat ? [[p.data.chat.id, p] as const] : [])));
  return found.size ? <div className="wrote-items">{[...found.values()].map((p) => <ChatLink key={p.data!.chat!.id} part={p} at={p.data!.chat!} />)}</div> : null;
}

/** Above a message that the model in another chat wrote. */
export function FromChat({ from }: { from: NonNullable<ContextPart["from"]> }) {
  const { open } = useContext(ChatsContext);
  return <button type="button" className="from-chat" title={`Open ${from.title}`} onClick={() => open(from.chat)}><Icon name={from.kind === "agent" ? "robot" : "chats"} size={14} /><span>{from.kind === "agent" ? "Task from" : "From"} {from.title}</span></button>;
}

/** Chats in the order of the list, with agents below the chat they work for. Those of other chats only show while they matter. */
export function nested(chats: Chat[], current: string | null): { chat: Chat; inner: boolean }[] {
  const ids = new Set(chats.map((c) => c.id)), open = chats.find((c) => c.id === current);
  const family = open?.parent_id ?? open?.id;
  const inner = (c: Chat) => !!c.parent_id && ids.has(c.parent_id);
  return chats.filter((c) => !inner(c)).flatMap((chat) => [
    { chat, inner: false },
    ...chats.filter((c) => c.parent_id === chat.id && (chat.id === family || c.running)).sort((a, b) => a.created_at - b.created_at).map((c) => ({ chat: c, inner: true })),
  ]);
}
