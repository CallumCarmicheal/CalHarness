/** True for a chat exported from here, and for a conversation of LM Studio. Dropped or pasted, both are opened and not attached. */
export function isChatFile(text: string): boolean {
    const start = text.trimStart().slice(0, 1);

    if (start !== "{" || !/"messages"\s*:/.test(text)) {
        return false;
    } // Quick, for most of what is pasted.

    try {
        const data = JSON.parse(text);

        if (!Array.isArray(data.messages)) {
            return false;
        }

        return (
            data.format === "calharness-chat" ||
            (data.messages.length > 0 &&
                data.messages.every((m: unknown) => Array.isArray((m as { versions?: unknown } | null)?.versions)))
        );
    } catch {
        return false;
    }
}

interface FilePart {
    type: string;
    text?: string;
    name?: string;
    tool?: string;
    args?: object;
    input?: object;
    result?: string;
    url?: string;
    images?: string[];
}

interface FileExtra {
    title?: string;
    label?: string;
    images?: string[];
    from?: { label?: string; url?: string }[];
}

export interface FileMessage {
    id: string;
    parent_id: string | null;
    role: "user" | "assistant";
    parts: FilePart[];
    extras?: FileExtra[];
    selected_child_id?: string | null;
}

export interface OneChat {
    id?: string;
    chat: { title?: string };
    active?: string | null;
    messages: FileMessage[];
}

/** A chat as this app exports it. The pictures are beside it. */
export type FileChat = OneChat & { format: string; /** Its sub-agents. */ agents?: OneChat[] };
/** By name. Without a blob, the picture is on the server. */
export type Pictures = Record<string, { size: number; blob?: Blob }>;

/** The chat itself, then its sub-agents. */
export const chatsOf = (file: FileChat): OneChat[] => [file, ...(file.agents ?? [])];

/** Every picture that belongs to a message, once, and what it is. */
export function picturesIn(file: FileChat): { name: string; title: string; kind: string }[] {
    const found = new Map<string, { name: string; title: string; kind: string }>();

    const add = (url: string | undefined, title: string, kind: string) => {
        const name = typeof url === "string" && url.startsWith("/api/media/") ? url.slice("/api/media/".length) : "";

        if (name && !found.has(name)) {
            found.set(name, { name, title, kind });
        }
    };

    for (const m of chatsOf(file).flatMap((c) => c.messages)) {
        for (const p of m.parts) {
            if (p.type === "image") {
                add(p.url, p.name || "Picture", "Attached");
            }

            for (const url of p.images ?? []) {
                add(
                    url,
                    p.type === "tool" ? (p.tool ?? p.name ?? "Tool") : p.name || "Picture",
                    p.type === "tool" ? "From a tool" : "Named"
                );
            }
        }

        for (const e of m.extras ?? []) {
            for (const url of e.images ?? []) {
                add(url, e.label || e.title || "Picture", "Generated");
            }

            for (const f of e.from ?? []) {
                add(f.url, f.label || "Picture", "Edited from");
            }
        }
    }

    return [...found.values()];
}

export const partKey = (message: string, index: number) => `${message}/${index}`;

/** The messages that are on screen when the chat is open. The others are versions beside them. */
export function shownIn(chat: OneChat): Set<string> {
    const above = new Map(chat.messages.map((m) => [m.id, m.parent_id]));
    const shown = new Set<string>();

    for (let id = chat.active ?? chat.messages.at(-1)?.id ?? null; id && !shown.has(id); id = above.get(id) ?? null) {
        shown.add(id);
    }

    return shown;
}

function less<T extends OneChat>(chat: T, left: ReadonlySet<string>): T {
    const all = new Map(chat.messages.map((m) => [m.id, m]));

    const parts = new Map(
        chat.messages.map((m) => [m.id, left.has(m.id) ? [] : m.parts.filter((_, i) => !left.has(partKey(m.id, i)))])
    );

    // One that was empty in the file stays. One that lost everything goes.
    const kept = (m: FileMessage) => !left.has(m.id) && (!m.parts.length || parts.get(m.id)!.length > 0);

    const follow = (id: string | null | undefined, next: (m: FileMessage) => string | null | undefined) => {
        for (let steps = 0; id && steps <= all.size; steps++) {
            const m = all.get(id);

            if (!m) {
                return null;
            }

            if (kept(m)) {
                return id;
            }

            id = next(m);
        }

        return null;
    };

    return {
        ...chat,
        active: follow(chat.active, (m) => m.parent_id),
        messages: chat.messages.filter(kept).map((m) => ({
            ...m,
            parts: parts.get(m.id)!,
            parent_id: follow(m.parent_id, (above) => above.parent_id),
            selected_child_id: follow(m.selected_child_id, (below) => below.selected_child_id)
        }))
    };
}

/** Leaves out messages (by id), parts of them (by partKey) and sub-agents (by id). What follows a message that is left out joins what came before it.
    Pictures stay named here. The server does the same with the file itself (`without` in transfer.py), and takes those out too. */
export const without = (chat: FileChat, left: ReadonlySet<string>): FileChat => ({
    ...less(chat, left),
    ...(chat.agents
        ? {
              agents: chat.agents
                  .filter((a) => !left.has(a.id!))
                  .map((a) => less(a, left))
                  .filter((a) => a.messages.length)
          }
        : {})
});
