import type { IconName } from "./icons";
import type { Attachment } from "./types";

/** One thing the command palette (Ctrl+P) can do. */
export interface Command {
    id: string;
    group: string;
    title: string;
    icon?: IconName;
    hint?: string;
    keys?: string;
    /** Other words it is found by. */
    words?: string;
    /** Shows as on or off. */
    on?: boolean;
    /** Why it cannot be used now. */
    off?: string;
    /** Only when something is typed, so the first list stays short. */
    quiet?: boolean;
    run?: () => void;
    /** The chat it opens, and at which message. */
    chat?: [chat: string, message?: string];
    /** A second list. */
    list?: () => Command[];
    /** Switches to set first, which count together once they are applied. */
    form?: {
        fields: () => { id: string; label: string; value: boolean }[];
        run: (values: Record<string, boolean>) => void;
    };
    /** Needs a text first. */
    ask?: {
        placeholder: string;
        run: (text: string, files?: Attachment[]) => void | Promise<boolean>;
        /** Also runs with nothing typed. */
        empty?: boolean;
        /** Takes the files of the message box along. */
        files?: boolean;
    };
    /** What it is called in the message box, without the slash. The first is shown, the others work too. */
    slash?: string[];
}

/** The first character says what is searched, as in VS Code. Without one it is everything. */
export const MODES = {
    "": "Everything but messages",
    ">": "Commands",
    "@": "Chats, by title",
    "#": "Messages, in this chat and all others",
    "!": "Tools and servers, to turn on or off",
    ":": "Settings",
    "?": "This list"
};

export type Mode = keyof typeof MODES;

export function split(query: string): [Mode, string] {
    const first = query.trimStart()[0] ?? "";

    return first && first in MODES ? [first as Mode, query.trimStart().slice(1)] : ["", query];
}

const inMode: Record<Mode, (c: Command) => boolean> = {
    // Common words are in so many messages that they would push out what was meant. They are one step away with #.
    "": (c) => c.group !== "Messages",
    ">": (c) => !["Chats", "Messages", "Tools", "Settings"].includes(c.group),
    "@": (c) => c.group === "Chats",
    "#": (c) => c.group === "Messages",
    "!": (c) => c.group === "Tools",
    ":": (c) => c.group === "Settings",
    "?": () => false
};

/** What belongs to a mode. The short lists show everything they have, since they are the only thing there. */
export const forMode = (commands: Command[], mode: Mode) =>
    commands.filter(inMode[mode]).map((c) => (mode === ">" || mode === "" ? c : { ...c, quiet: false }));

const clean = (text: string) => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");

export const wordsOf = (query: string) => clean(query).split(/\s+/).filter(Boolean);

/** How well a command fits; lower is better, null is not at all. Every word has to be in it. */
export function fit(command: Command, words: string[]): number | null {
    const title = clean(command.title);
    const rest = clean(`${command.group} ${command.words ?? ""} ${command.hint ?? ""}`);

    let total = 0;

    for (const word of words) {
        const at = title.indexOf(word);

        if (at === 0) {
            continue;
        }

        if (at > 0) {
            total += /[\p{L}\p{N}]/u.test(title[at - 1]) ? 2 : 1;
        } else if (rest.includes(word)) {
            total += 4;
        } else {
            return null;
        }
    }

    return total + title.length / 1000;
}

export interface Section {
    name: string;
    items: Command[];
}

/** What is done with the open chat. It comes before the rest. */
export const HERE = "This chat";

const starts = (text: string, words: string[]) => {
    const parts = clean(text).split(/[^\p{L}\p{N}]+/u);

    return words.every((w) => parts.some((p) => p.startsWith(w)));
};

/** What to show, in groups with the best one first, and those for the open chat before all others. Without a query: the last used ones, then the short list. */
export function find(commands: Command[], query: string, recent: string[], most = 7): Section[] {
    const words = wordsOf(query);
    const groups = new Map<string, Command[]>();

    const add = (name: string, c: Command) => {
        const list = groups.get(name) ?? [];

        if (list.length < most) {
            list.push(c);
        }

        groups.set(name, list);
    };

    if (!words.length) {
        const used = recent.flatMap((id) => commands.find((c) => c.id === id && !c.off) ?? []).slice(0, 4);

        used.forEach((c) => add("Used last", c));

        for (const c of commands) {
            if (!c.quiet && !used.includes(c)) {
                add(c.group, c);
            }
        }
    } else {
        const score = (c: Command) => {
            const value = fit(c, words);

            return value === null
                ? null
                : value - (recent.includes(c.id) ? 0.5 : 0) + (c.off ? 3 : 0) + (c.quiet ? 1.5 : 0);
        }; // Actions before single settings and tools.

        commands
            .map((c) => ({ c, at: score(c) }))
            .filter((f) => f.at !== null)
            .sort((a, b) => a.at! - b.at!)
            .forEach(({ c }) => add(c.group, c));
    }

    const sections = [...groups].map(([name, items]) => ({ name, items }));
    const at = sections.findIndex((s) => s.name === HERE);

    // Not for a word that is only found out of sight, nor over something that was typed in full: Enter takes the first one.
    const typed = words.join(" ");
    const full = commands.some((c) => c.group !== HERE && clean(c.title).replace(/…$/, "") === typed);

    if (at > 0 && !full && sections[at].items.some((c) => !c.off && starts(`${c.title} ${c.hint ?? ""}`, words))) {
        sections.splice(sections[0].name === "Used last" ? 1 : 0, 0, ...sections.splice(at, 1));
    }

    return sections;
}
