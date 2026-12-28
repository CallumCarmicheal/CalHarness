import { useSyncExternalStore } from "react";
import { api } from "./api";
import type { Message } from "./types";

/**
 * Files, folders and Knowledge Bases of the Library that a message names. A message keeps `#lib:<id>` or `#kb:<id>`, so nothing breaks when
 * something is renamed or moved. Everybody reads and writes the name instead: `show` and `hide` turn one into the other.
 */
export interface Named {
    id: string;
    path: string;
    /** As it stands in a text. */
    name: string;
    kind: "text" | "image" | "folder";
    url: string | null;
    size: number;
    updated_at: number;
    /** A Knowledge Base, or in one. */
    base: boolean;
}

const ID = /(?<![\w/#&])#(lib|kb):([^\W_][\w-]*)/g;
const KIND = /(?<![\w/#&])#(lib|library|kb|knowledge):/gi;

/** Carried by a drag from the Library to the message box: the id. */
export const CARRIED = "application/x-calharness-named";
/** Asks the message box to name something, by its id. */
export const NAME = "calharness:name";
/** Asks for all of a text that the message names. */
export const WHOLE = "calharness:whole";

export const nameWhole = (id: string) => {
    nameInMessage(id);
    window.dispatchEvent(new CustomEvent<string>(WHOLE, { detail: id }));
};

export const nameInMessage = (id: string) => window.dispatchEvent(new CustomEvent<string>(NAME, { detail: id }));

const last = (path: string) => path.split("/").pop()!;

/** The last part of the path is enough, unless there are two of them. */
export function withNames(items: Omit<Named, "name">[]): Named[] {
    const count = new Map<string, number>();

    for (const i of items) {
        count.set(last(i.path).toLowerCase(), (count.get(last(i.path).toLowerCase()) ?? 0) + 1);
    }

    return items.map((i) => ({ ...i, name: count.get(last(i.path).toLowerCase())! > 1 ? i.path : last(i.path) }));
}

export const tagOf = (i: Named) => `#${i.base ? "kb" : "lib"}:${i.name}`;

/** Names with the ids in place of them, where they stand in a text. The longest one counts, so `plan.md` is not `plan`. */
export function findNamed(text: string, all: Named[]): { at: number; text: string; kind: "lib" | "kb"; item: Named }[] {
    const out: { at: number; text: string; kind: "lib" | "kb"; item: Named }[] = [];

    for (const m of text.matchAll(KIND)) {
        const from = m.index + m[0].length;
        let best: Named | undefined;

        for (const i of all) {
            if (
                i.name.length > (best?.name.length ?? 0) &&
                text.startsWith(i.name, from) &&
                !/^[\p{L}\p{N}_-]/u.test(text.slice(from + i.name.length))
            ) {
                best = i;
            }
        }

        if (best) {
            out.push({
                at: m.index,
                text: m[0] + best.name,
                kind: m[1].toLowerCase().startsWith("lib") ? "lib" : "kb",
                item: best
            });
        }
    }

    return out;
}

/** For the message box: names in place of ids. */
export function show(text: string, all: Named[]): string {
    return text.replace(ID, (whole, kind: string, id: string) => {
        const item = all.find((i) => i.id === id);

        return item ? `#${kind}:${item.name}` : whole;
    });
}

/** What is sent and kept: ids in place of names. */
export function hide(text: string, all: Named[]): string {
    let out = text;

    for (const f of findNamed(text, all).reverse()) {
        out = `${out.slice(0, f.at)}#${f.kind}:${f.item.id}${out.slice(f.at + f.text.length)}`;
    }

    return out;
}

// --- what there is, for the whole page ---
let items: Named[] | null = null;
let place: string | null = null;
let asked = 0;

const titles = new Map<string, string>();
const hearing = new Set<() => void>();

/** Reads the names of this workspace, or of the same one again. None, where the Library is someone else's. */
export async function loadNames(workspace: string | null = place): Promise<Named[]> {
    if (workspace !== place) {
        place = workspace;
        items = null;
    }

    const mine = ++asked;

    const next = workspace
        ? await api<{ items: Omit<Named, "name">[] }>("GET", `/library/names?workspace=${workspace}`).then(
              (r) => withNames(r.items),
              () => items
          )
        : null;

    if (mine === asked) {
        items = next;

        for (const hear of hearing) {
            hear();
        }
    }

    return items ?? [];
}

export const namesNow = () => items ?? [];

export const useNames = () =>
    useSyncExternalStore(
        (hear) => {
            hearing.add(hear);
            return () => hearing.delete(hear);
        },
        () => items
    );

/** What messages say something was called when it was sent. That is all there is, once it is deleted or belongs to someone else. */
export function rememberTitles(messages: Pick<Message, "parts">[]) {
    for (const m of messages) {
        for (const p of m.parts) {
            if (p.type === "context" && p.tag && /^(lib|kb):/.test(p.tag) && p.about?.title) {
                titles.set(p.tag.split(":")[1], p.about.title);
            }
        }
    }
}

export const titleOf = (id: string) => items?.find((i) => i.id === id)?.name ?? titles.get(id);

/** A text for a title or the clipboard, where nothing can be pressed. */
export const readable = (text: string) =>
    text.replace(ID, (whole, kind: string, id: string) => {
        const title = titleOf(id);

        return title ? `#${kind}:${title}` : whole;
    });
