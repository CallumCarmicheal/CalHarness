/** Makes the JSON of a tool server from what people have at hand: its address, or the command that starts it. */

const LAUNCHERS = new Set([
    "npx",
    "uvx",
    "uv",
    "run",
    "tool",
    "node",
    "bun",
    "bunx",
    "deno",
    "python",
    "python3",
    "py",
    "pnpm",
    "dlx",
    "docker",
    "cmd"
]);

/** Splits a command line. Quotes keep words together, and a backslash stays one, for paths on Windows. */
export function splitCommand(line: string): string[] {
    return [...line.matchAll(/(?:[^\s"']+|"[^"]*"|'[^']*')+/g)].map(([word]) =>
        word.replace(/"([^"]*)"|'([^']*)'/g, (_, a, b) => a ?? b)
    );
}

const plain = (name: string) =>
    name
        .toLowerCase()
        .replace(/\.(exe|cmd|bat|py|js|mjs|ts)$/, "")
        .replace(/[^a-z0-9_-]+/g, "-")
        .replace(/^-+|-+$/g, "");

const short = (name: string) =>
    plain(name)
        .replace(/^(mcp-server|server|mcp)-(?=.)/, "")
        .replace(/(?<=.)-(mcp-server|mcp|server)$/, "") || "server";

function nameOf(words: string[]): string {
    const base = (word: string) =>
        word
            .split(/[\\/]/)
            .at(-1)!
            .replace(/(?<=.)@.*$/, "");

    const found = words.find((w) => !w.startsWith("-") && !LAUNCHERS.has(plain(base(w)))) ?? words[0];

    return short(base(found));
}

export interface Made {
    name: string;
    json: string;
}

/** Null when the text is JSON already, or empty. */
export function serverFrom(text: string): Made | null {
    const line = text.trim();

    if (!line || line.startsWith("{") || /^"[^"]*"\s*:/.test(line)) {
        return null;
    }

    let name: string;
    let config: object;

    if (/^https?:\/\/\S+$/.test(line)) {
        let url: URL;

        try {
            url = new URL(line);
        } catch {
            return null;
        }

        const last = url.pathname
            .split("/")
            .filter((p) => p && !/^(mcp|sse|v\d+|api)$/.test(p))
            .at(-1);

        name = short(last ?? url.hostname.replace(/^(www|mcp|api)\./, "").split(".")[0]);
        config = { url: line };
    } else {
        const words = splitCommand(line.replace(/\\?\r?\n/g, " "));
        const env: Record<string, string> = {};

        while (words.length > 1 && /^[A-Za-z_]\w*=/.test(words[0])) {
            const [, key, value] = words.shift()!.match(/^(\w+)=(.*)$/s)!;

            env[key] = value;
        }

        name = nameOf(words);

        config = {
            command: words[0],
            ...(words.length > 1 ? { args: words.slice(1) } : {}),
            ...(Object.keys(env).length ? { env } : {})
        };
    }

    return { name, json: JSON.stringify({ mcpServers: { [name]: config } }, null, 2) };
}
