/** Where the reader stopped in each chat, to show what is new when they come back. Kept in this browser. */
import type { Message } from "./types";

/** The end of what was in view: a message, its number of parts, and the length of the last one. */
export interface Seen {
    message: string;
    parts: number;
    chars: number;
    /** When the chat was last in view. */
    at?: number;
}

/** Where the line goes: before a message, or inside one, after `chars` of part `part`. */
export type Mark = { before: string } | { inside: string; part: number; chars: number };

const KEY = "seen";
const KEPT = 200;

const length = (m: Message) => {
    const last = m.parts.at(-1);

    return last && "text" in last ? last.text.length : 0;
};

export const seenIn = (path: Message[]): Seen | null => {
    const last = path.at(-1);

    return last ? { message: last.id, parts: last.parts.length, chars: length(last) } : null;
};

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
    ["year", 525_600],
    ["month", 43_200],
    ["week", 10_080],
    ["day", 1440],
    ["hour", 60],
    ["minute", 1]
];

/** Such as "5 minutes ago". */
export function ago(at: number, now = Date.now()): string {
    const minutes = Math.floor((now - at) / 60_000);
    const [unit, size] = UNITS.find(([, size]) => minutes >= size) ?? [];

    return unit
        ? new Intl.RelativeTimeFormat("en", { numeric: "always" }).format(-Math.floor(minutes / size!), unit)
        : "just now";
}

export function markFor(path: Message[], seen: Seen | null | undefined): Mark | null {
    const at = seen ? path.findIndex((m) => m.id === seen.message) : -1;

    if (!seen || at < 0) {
        return null;
    }

    const { id, parts } = path[at];
    const old = parts[seen.parts - 1];
    const grew = !!old && "text" in old && old.text.length > seen.chars;

    if (grew) {
        return { inside: id, part: seen.parts - 1, chars: seen.chars };
    }

    if (parts.length > seen.parts) {
        return { inside: id, part: seen.parts, chars: 0 };
    }

    return path[at + 1] ? { before: path[at + 1].id } : null;
}

/**
 * Cuts markdown at the start of the paragraph that was not finished. Never inside a code block, and null
 * when that leaves nothing on one side.
 */
export function cutAt(text: string, chars: number): [string, string] | null {
    let fence = "";
    let at = 0;
    let cut = 0;
    let blank = false;

    for (const line of text.split("\n")) {
        if (at > chars) {
            break;
        }

        if (!fence && blank && line.trim()) {
            cut = at;
        }

        const mark = line.match(/^ {0,3}(`{3,}|~{3,})/)?.[1];

        if (mark && !fence) {
            fence = mark;
        } else if (mark && mark[0] === fence[0] && mark.length >= fence.length && line.trim() === mark) {
            fence = "";
        }

        blank = !line.trim();
        at += line.length + 1;
    }

    return cut ? [text.slice(0, cut), text.slice(cut)] : null;
}

function all(): Record<string, Seen> {
    try {
        return JSON.parse(localStorage.getItem(KEY) ?? "{}");
    } catch {
        return {};
    }
}

export const readSeen = (chat: string): Seen | undefined => all()[chat];

/** Without `seen` only the time changes: the chat is in view, but not its end. */
export function saveSeen(chat: string, seen?: Seen | null) {
    const { [chat]: old, ...others } = all();
    const now = seen ?? old;

    if (!now) {
        return;
    }

    // The newest is last, so the chats that were not opened for longest go first.
    localStorage.setItem(
        KEY,
        JSON.stringify(
            Object.fromEntries([...Object.entries(others).slice(1 - KEPT), [chat, { ...now, at: Date.now() }]])
        )
    );
}
