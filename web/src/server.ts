import { useSyncExternalStore } from "react";
import type { ModelServer, Status } from "./types";

/** The program that runs the models, as far as it is known. Texts name it, and what it cannot do is not shown. */
let server: ModelServer | null = null;
const listeners = new Set<() => void>();

export function setServer(next: ModelServer | null | undefined) {
    if (!next || JSON.stringify(next) === JSON.stringify(server)) {
        return;
    } // Not reachable: it still is the one from before.

    server = next;
    listeners.forEach((tell) => tell());
}

/** How the server answered the last time it was asked. */
let answer: Status | null = null;

export function setAnswer(next: Status) {
    if (JSON.stringify(next) === JSON.stringify(answer)) {
        return;
    }

    answer = next;
    listeners.forEach((tell) => tell());
}

export const useAnswer = () =>
    useSyncExternalStore(
        (tell) => {
            listeners.add(tell);

            return () => {
                listeners.delete(tell);
            };
        },
        () => answer
    );

/** What a server can add to chatting, and which of it this one does. */
export function extrasOf(status: Status): { there: string[]; missing: string[] } {
    const can = (f: ModelServer["features"][number]) => !!status.server?.features.includes(f);

    const all: [string, boolean][] = [
        ["progress and time left while a prompt is read", !!status.told?.timing],
        ["reading speed and reused tokens", !!status.told?.timing],
        ["loading and unloading models from here", can("load")],
        [
            "choosing the context length when loading",
            can("load") && !!status.server?.load_options.includes("context_length")
        ],
        ["loading a model when a chat asks for it", can("at_use")],
        ["requests of other apps in the monitor", !!status.told?.others]
    ];

    if (!status.server?.unsure) {
        all.push(["knowing which models can answer without thinking", can("thinks")]);

        if (status.server?.id === "strata") {
            all.push(["progress of each prompt while several requests run at once", can("slots")]);
        }
    }

    return {
        there: all.filter(([, on]) => on).map(([name]) => name),
        missing: all.filter(([, on]) => !on).map(([name]) => name)
    };
}

export interface ServerNow {
    /** Within a sentence. */
    name: string;
    /** At the start of one. */
    Name: string;
    can: (feature: ModelServer["features"][number]) => boolean;
    options: string[];
    /** It has answered at least once. */
    known: boolean;
}

export function useServer(): ServerNow {
    const now = useSyncExternalStore(
        (tell) => {
            listeners.add(tell);

            return () => {
                listeners.delete(tell);
            };
        },
        () => server
    );

    const Name = now?.name ?? "The model server";

    return {
        Name,
        name: Name.replace(/^The /, "the "),
        can: (f) => !!now?.features.includes(f),
        options: now?.load_options ?? [],
        known: !!now
    };
}
