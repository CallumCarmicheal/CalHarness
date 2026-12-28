import { fit, type Command } from "./commands";

/** What stands in the message box when it begins with a slash. */
export type Slash =
    | /** The name is being typed. `after` is what follows a command that takes nothing, or a name that is none. */ {
          state: "name";
          items: Command[];
          query: string;
          after?: string;
          /** There is one in the command palette that fits. */
          elsewhere?: boolean;
      }
      /** A command that wants something after it. `items` when that comes from a list. */
    | { state: "rest"; command: Command; rest: string; items: Command[] | null }
    | null;

const clean = (text: string) => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");

export const takesMore = (c: Command) => !!(c.ask || c.list);

/** Best first: the name, another name for it, then words of what it does. */
export function matching(commands: Command[], query: string): Command[] {
    const q = clean(query);

    const rank = (c: Command) => {
        const [name, ...others] = c.slash!;

        if (name === q) {
            return 0;
        }

        if (others.includes(q) || (q && name.split(":")[1] === q)) {
            return 1;
        }

        if (name.startsWith(q)) {
            return 2;
        }

        if (others.some((o) => o.startsWith(q))) {
            return 3;
        }

        return q.length > 1 &&
            clean(`${c.title} ${c.words ?? ""}`)
                .split(/[^\p{L}\p{N}]+/u)
                .some((w) => w.startsWith(q))
            ? 4
            : 9;
    };

    return commands
        .map((c, i) => ({ c, i, at: rank(c) }))
        .filter((r) => r.at < 9)
        .sort((a, b) => a.at - b.at || a.i - b.i)
        .map((r) => r.c);
}

/** Only at the very start, and only a word: `/usr/bin` and `and/or` are text. A slash and a word is never a message, whether there is such a command or not. A space before it makes it one. */
export function readSlash(text: string, commands: () => Command[]): Slash {
    const found = /^\/([\p{L}\p{N}_-]*(?::[\p{L}\p{N}_-]*)?)(\s[\s\S]*)?$/u.exec(text);

    if (!found || (!found[1] && found[2]) || /^\d/.test(found[1])) {
        return null;
    }

    const all = commands();
    const known = all.filter((c) => c.slash);

    /** By its title, and not a message or a single setting. */
    const elsewhere =
        found[1].length > 2 &&
        all.some(
            (c) =>
                !c.slash &&
                c.group !== "Messages" &&
                (fit({ ...c, group: "", words: undefined, hint: undefined }, [clean(found[1])]) ?? 9) < 2
        );

    if (found[2] === undefined) {
        const items = matching(known, found[1]);
        const named = items.some((c) => c.slash!.some((n) => n.startsWith(clean(found[1]))));

        // A name wins. Words that are only somewhere in what a command does give way to one of the palette that is called so.
        return elsewhere && !named
            ? { state: "name", items: [], query: found[1], elsewhere }
            : { state: "name", items, query: found[1] };
    }

    const command = known.find((c) => c.slash!.includes(clean(found[1])));

    if (!command || !takesMore(command)) {
        return {
            state: "name",
            items: command ? [command] : [],
            query: found[1],
            after: found[2].trim(),
            elsewhere: !command && elsewhere
        };
    }

    const rest = found[2].slice(1);

    if (!command.list) {
        return { state: "rest", command, rest, items: null };
    }

    const words = clean(rest).split(/\s+/).filter(Boolean);

    return {
        state: "rest",
        command,
        rest,
        items: command.list().filter((c) => words.every((w) => clean(`${c.title} ${c.words ?? ""}`).includes(w)))
    };
}
