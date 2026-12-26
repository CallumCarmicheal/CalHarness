/** True for a chat exported from here, and for a conversation of LM Studio. Dropped or pasted, both are opened and not attached. */
export function isChatFile(text: string): boolean {
  const start = text.trimStart().slice(0, 1);
  if (start !== "{" || !/"messages"\s*:/.test(text)) return false; // Quick, for most of what is pasted.
  try {
    const data = JSON.parse(text);
    if (!Array.isArray(data.messages)) return false;
    return data.format === "calharness-chat" || (data.messages.length > 0 && data.messages.every((m: unknown) => Array.isArray((m as { versions?: unknown } | null)?.versions)));
  } catch {
    return false;
  }
}

type FilePart = { type: string; text?: string; name?: string; tool?: string; args?: object; input?: object; result?: string };
export type FileMessage = { id: string; parent_id: string | null; role: "user" | "assistant"; parts: FilePart[]; selected_child_id?: string | null };
/** A chat as this app exports it. */
export type FileChat = { format: string; chat: { title?: string }; active?: string | null; messages: FileMessage[] };

export const partKey = (message: string, index: number) => `${message}/${index}`;

/** The messages that are on screen when the chat is open. The others are versions beside them. */
export function shownIn(chat: FileChat): Set<string> {
  const above = new Map(chat.messages.map((m) => [m.id, m.parent_id]));
  const shown = new Set<string>();
  for (let id = chat.active ?? chat.messages.at(-1)?.id ?? null; id && !shown.has(id); id = above.get(id) ?? null) shown.add(id);
  return shown;
}

/** Leaves out messages (by id) and parts of them (by partKey). What follows a message that is left out joins what came before it. */
export function without(chat: FileChat, left: ReadonlySet<string>): FileChat {
  const all = new Map(chat.messages.map((m) => [m.id, m]));
  const parts = new Map(chat.messages.map((m) => [m.id, left.has(m.id) ? [] : m.parts.filter((_, i) => !left.has(partKey(m.id, i)))]));
  // One that was empty in the file stays. One that lost everything goes.
  const kept = (m: FileMessage) => !left.has(m.id) && (!m.parts.length || parts.get(m.id)!.length > 0);
  const follow = (id: string | null | undefined, next: (m: FileMessage) => string | null | undefined) => {
    for (let steps = 0; id && steps <= all.size; steps++) {
      const m = all.get(id);
      if (!m) return null;
      if (kept(m)) return id;
      id = next(m);
    }
    return null;
  };
  return {
    ...chat,
    active: follow(chat.active, (m) => m.parent_id),
    messages: chat.messages.filter(kept).map((m) => ({ ...m, parts: parts.get(m.id)!, parent_id: follow(m.parent_id, (above) => above.parent_id), selected_child_id: follow(m.selected_child_id, (below) => below.selected_child_id) })),
  };
}
