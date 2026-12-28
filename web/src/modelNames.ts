import { useSyncExternalStore } from "react";

/** What administrators called models, by the id of each. Whoever wants the id finds it in the tooltip and the details. */
let names: Record<string, string> = {};
const listeners = new Set<() => void>();

export function setNames(next: Record<string, string> | undefined) {
    if (!next || JSON.stringify(next) === JSON.stringify(names)) {
        return;
    }

    names = next;
    listeners.forEach((tell) => tell());
}

/** Gives the name of a model, or its id when it has no other one. */
export function useNames(): (id: string) => string {
    const now = useSyncExternalStore(
        (tell) => {
            listeners.add(tell);

            return () => {
                listeners.delete(tell);
            };
        },
        () => names
    );

    return (id) => now[id] ?? id;
}
