// Names a program gives, such as the files of models: how they are shown, found and compared.

export interface NameParts {
    /** Without its folder, ending and hash. */
    name: string;
    folder: string;
    hash: string;
    /** The kind of file, such as fp16. */
    kinds: string[];
}

const KIND = /(?<![a-z0-9])(fp32|fp16|bf16|fp8|fp4|int8|int4|nf4|q\d(?:_[a-z0-9]+)*|gguf)(?![a-z0-9])/gi;

export function partsOf(full: string): NameParts {
    const hash = full.match(/\s*\[([0-9a-f]{6,})\]$/i);
    const rest = (hash ? full.slice(0, hash.index) : full).trim();

    const at = Math.max(rest.lastIndexOf("/"), rest.lastIndexOf("\\"));
    const file = rest.slice(at + 1);

    const name = file.replace(/\.(safetensors|ckpt|pth?|gguf|sft|bin)$/i, "");

    return {
        name: name || rest,
        folder: rest.slice(0, Math.max(0, at)).replaceAll("\\", "/"),
        hash: hash?.[1] ?? "",
        kinds: [...new Set((file.replace(/_/g, " ").match(KIND) ?? []).map((k) => k.toLowerCase()))]
    };
}

/** The same thing, also when one is written without its folder, ending or hash. */
export const sameName = (a: string, b: string) =>
    a === b || partsOf(a).name.toLowerCase() === partsOf(b).name.toLowerCase();

export type NameRow = { value: string; group: string } & NameParts;

/** What a list shows: those used elsewhere first, then the others by their first folder. Every word must be in the name or its folder. */
export function nameRows(names: string[], used: string[], query: string): NameRow[] {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const first = names.length ? names.filter((n) => used.some((u) => sameName(u, n))) : [...new Set(used)];
    const rest = names.filter((n) => !first.includes(n));

    const row = (value: string, group?: string): NameRow => {
        const parts = partsOf(value);

        return { value, group: group ?? parts.folder.split("/")[0], ...parts };
    };

    const others = rest.map((n) => row(n));
    const folders = [...new Set(others.map((r) => r.group))].filter(Boolean).sort((a, b) => a.localeCompare(b));

    const all = [
        ...first.map((n) => row(n, "In use in your settings")),
        ...others.filter((r) => !r.group).map((r) => ({ ...r, group: first.length || folders.length ? "Others" : "" })),
        ...folders.flatMap((f) => others.filter((r) => r.group === f))
    ];

    return all.filter((r) => words.every((w) => r.value.toLowerCase().includes(w)));
}
