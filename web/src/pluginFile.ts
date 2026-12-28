import type { Plugin, PluginSetting } from "./types";

const FORMAT = "calharness-plugin";

type Values = Record<string, unknown>;

interface Entry {
    id: string;
    name?: string;
}

export const pluginText = (p: Pick<Plugin, "id" | "values">): string =>
    JSON.stringify({ format: FORMAT, version: 1, plugin: p.id, settings: p.values }, null, 2);

/** The settings in a file, as far as this plugin has them. The server checks each value. */
export function readPluginFile(text: string, p: Pick<Plugin, "id" | "name" | "settings">): Values {
    let data;

    try {
        data = JSON.parse(text);
    } catch {
        /* handled below */
    }

    if (data?.format !== FORMAT || typeof data.settings !== "object" || !data.settings) {
        throw new Error("This file does not hold the settings of a plugin.");
    }

    if (data.plugin !== p.id) {
        throw new Error(`This file is from another plugin (${String(data.plugin).slice(0, 60)}), not from ${p.name}.`);
    }

    if (data.version !== 1) {
        throw new Error("This file is from a different version of CalHarness.");
    }

    return Object.fromEntries(
        p.settings.filter((s) => Object.hasOwn(data.settings, s.key)).map((s) => [s.key, data.settings[s.key]])
    );
}

/** Theirs beside mine. The same entry is replaced, and another one of the same name gets a number. */
function joined(mine: Entry[], theirs: Entry[]): Entry[] {
    const out = [...mine];

    for (const e of theirs) {
        const at = out.findIndex((m) => m.id === e?.id);

        if (at >= 0) {
            out[at] = e;
            continue;
        }

        let name = e?.name;
        let n = 2;

        while (name && out.some((m) => m.name === name)) {
            name = `${e.name} ${n++}`;
        }

        out.push({ ...e, name });
    }

    return out;
}

/** What to save. When added, my lists keep their entries, and what I picked among them stays picked. */
export function toSave(
    settings: PluginSetting[],
    mine: Values,
    theirs: Values,
    groups: ReadonlySet<string>,
    add: boolean
): Values {
    return Object.fromEntries(
        settings
            .filter((s) => s.key in theirs && groups.has(s.group ?? ""))
            .map((s) => {
                const own = mine[s.key];
                const value = theirs[s.key];

                if (!add) {
                    return [s.key, value];
                }

                if (s.type === "list" && Array.isArray(own) && Array.isArray(value)) {
                    return [s.key, joined(own as Entry[], value as Entry[])];
                }

                return [s.key, s.of && own ? own : value];
            })
    );
}
