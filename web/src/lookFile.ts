import { readAppearance, SECTION_KEYS, type Appearance } from "./appearance";

const FORMAT = "calharness-look";
/** How somebody works, and what they need to see less of, is not part of how it looks. */
const OWN: ReadonlySet<string> = new Set(["sendKey", "pasteLimit", "motion"]);

const KEYS = [...Object.values(SECTION_KEYS).flat(), "thinking", "steps", "colours"].filter(
    (k) => !OWN.has(k)
) as (keyof Appearance)[];

export const lookText = (look: Appearance): string =>
    JSON.stringify({ format: FORMAT, version: 1, look: Object.fromEntries(KEYS.map((k) => [k, look[k]])) }, null, 2);

export interface LookFile {
    look: Appearance;
    /** What changes, by the sections of the settings. */
    changes: string[];
    /** The CSS that comes with it. It is only taken when the user wants that. */
    css: string;
}

/** A look that somebody else copied, put over one's own. What is unknown or broken is left as it is. */
export function readLook(text: string, mine: Appearance): LookFile {
    let data;

    try {
        data = JSON.parse(text.trim().replace(/^```\w*\s*|\s*```$/g, ""));
    } catch {
        /* handled below */
    }

    if (data?.format !== FORMAT || typeof data.look !== "object" || !data.look) {
        throw new Error("This is not a look copied from CalHarness.");
    }

    if (data.version !== 1) {
        throw new Error("This look is from a different version of CalHarness.");
    }

    const given = data.look as Record<string, unknown>;
    const original = readAppearance(null);
    const look = { ...mine };

    for (const key of KEYS) {
        if (!Object.hasOwn(given, key) || key === "css" || key === "colours") {
            continue;
        }

        const value = readAppearance({ theme: "ember", [key]: given[key] })[key];

        const broken =
            JSON.stringify(value) === JSON.stringify(original[key]) &&
            JSON.stringify(given[key]) !== JSON.stringify(value);

        if (!broken) {
            Object.assign(look, { [key]: value });
        }
    }

    // Their saved colours join one's own.
    look.colours = readAppearance({
        colours: [...mine.colours, ...(Array.isArray(given.colours) ? given.colours : [])]
    }).colours;

    const css = readAppearance({ css: given.css }).css;

    const differs = (keys: readonly string[]) =>
        keys.some((k) => JSON.stringify(look[k as keyof Appearance]) !== JSON.stringify(mine[k as keyof Appearance]));

    const changes = Object.entries(SECTION_KEYS)
        .filter(([, keys]) => differs(keys))
        .map(([name]) => name);

    if (differs(["thinking", "steps"])) {
        changes.push("Thinking and tool calls");
    }

    if (differs(["colours"])) {
        changes.push("Saved colours");
    }

    return { look, changes, css: css === mine.css ? "" : css };
}
