import type { Message, Part, ServerEvent } from "./types";

/** Messages from the root down to the active leaf. */
export function activePath(messages: Message[], leaf: string | null): Message[] {
  const byId = new Map(messages.map((m) => [m.id, m]));
  const path: Message[] = [];
  for (let m = leaf ? byId.get(leaf) : undefined; m; m = m.parent_id ? byId.get(m.parent_id) : undefined) path.push(m);
  return path.reverse();
}

/** The ids of every version of each message, keyed by message id. */
export function versionsOf(messages: Message[]): Map<string, string[]> {
  const byParent = new Map<string | null, string[]>();
  for (const m of messages) {
    const siblings = byParent.get(m.parent_id);
    if (siblings) siblings.push(m.id);
    else byParent.set(m.parent_id, [m.id]);
  }
  return new Map(messages.map((m) => [m.id, byParent.get(m.parent_id)!]));
}

export function applyDelta(message: Message, event: Extract<ServerEvent, { type: "delta" }>): Message {
  const parts: Part[] = [...message.parts];
  const part = parts[event.index];
  parts[event.index] =
    part && (part.type === "text" || part.type === "reasoning")
      ? { ...part, text: part.text + event.text }
      : { type: event.kind, text: event.text };
  return { ...message, parts };
}

export function plainText(message: Message): string {
  return message.parts.map((p) => (p.type === "text" ? p.text : "")).filter(Boolean).join("\n\n");
}
