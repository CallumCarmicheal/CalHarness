import { useCallback, useSyncExternalStore } from "react";

/** Folds or unfolds all blocks of a plugin in one chat, or only their pictures. It is a passing thing: nothing is saved, and a press on a single block counts from then on. */
export type What = "blocks" | "pictures";

interface Order {
    /** Null: each as it was left. */
    folded: boolean | null;
    n: number;
}

const orders = new Map<string, Order>();
const pressed = new Map<string, number>();
const listeners = new Set<() => void>();

let count = 0;
const tell = () => listeners.forEach((l) => l());

const watch = (l: () => void) => {
    listeners.add(l);
    return () => void listeners.delete(l);
};

const keyOf = (chat: string, plugin: string, what: What) => `${chat} ${plugin} ${what}`;

export function foldAll(chat: string, plugin: string, to: Partial<Record<What, boolean | null>>): void {
    for (const what of Object.keys(to) as What[]) {
        orders.set(keyOf(chat, plugin, what), { folded: to[what] ?? null, n: ++count });
    }

    tell();
}

/** What was said for all of them, or null when the block goes its own way. `place` is the message and the source in it. */
export function toldFor(chat: string | undefined, plugin: string, what: What, place: string): boolean | null {
    const order = chat ? orders.get(keyOf(chat, plugin, what)) : undefined;

    return !order || pressed.get(`${keyOf(chat!, plugin, what)} ${place}`) === order.n ? null : order.folded;
}

/** The user pressed this one, so it goes its own way until the next time all are told. */
export function goOwnWay(chat: string | undefined, plugin: string, what: What, places: string[]): void {
    const order = chat ? orders.get(keyOf(chat, plugin, what)) : undefined;

    if (!order) {
        return;
    }

    for (const place of places) {
        pressed.set(`${keyOf(chat!, plugin, what)} ${place}`, order.n);
    }

    tell();
}

export const useTold = (chat: string | undefined, plugin: string, what: What, place: string): boolean | null =>
    useSyncExternalStore(
        watch,
        useCallback(() => toldFor(chat, plugin, what, place), [chat, plugin, what, place])
    );

/** The commands for a plugin whose blocks can be folded, by what plugin.json calls them, such as "Forge blocks". */
export const foldings = (name: string): { id: string; title: string; to: Partial<Record<What, boolean | null>> }[] => [
    { id: "fold", title: `Fold all ${name}`, to: { blocks: true, pictures: true } },
    { id: "unfold", title: `Unfold all ${name}`, to: { blocks: false, pictures: null } },
    { id: "only-pictures", title: `Show only the pictures of ${name}`, to: { blocks: true, pictures: false } },
    { id: "unfold-pictures", title: `Unfold all pictures of ${name}`, to: { pictures: false } },
    { id: "fold-pictures", title: `Fold all pictures of ${name}`, to: { pictures: true } }
];
