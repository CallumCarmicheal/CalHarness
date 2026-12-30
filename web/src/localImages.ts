const TYPES = "png|jpe?g|gif|webp|avif|bmp";
const LOCAL = /^(?:file:|[a-z]:[\\/])/i;

const QUOTED = ['"', "'"].map(
    (q) => new RegExp(`${q}((?:file:/{2,3}|[a-z]:(?:/|\\\\))[^${q}\\n]*\\.(?:${TYPES}))${q}`, "gi")
);

/** In a chat that was shared: the only pictures there are, by the path or address the chat names. See server/copies.py. */
let given: Map<string, string> | null = null;

export const showGiven = (pictures: Record<string, string>) => {
    given = new Map(Object.entries(pictures));
};

const plain = (path: string) => path.replace(/\\\\/g, "\\").replace(/\\/g, "/").toLowerCase();
const NONE = "data:,";

/** Where a picture is that has an address of the app. */
export const givenAddress = (url: string) => (given && url.startsWith("/api/media/") ? (given.get(url) ?? NONE) : url);

/** The address the server shows a file from disk at. It checks that the folder is allowed. */
export function localImageUrl(path: string): string | null {
    if (given && path.startsWith("/api/media/")) {
        return givenAddress(path);
    }

    if (!LOCAL.test(path)) {
        return null;
    }

    let file = path;

    if (/^file:/i.test(path)) {
        file = path.replace(/^file:\/\/(?:localhost)?/i, "").replace(/^\/([a-z]:)/i, "$1");

        try {
            file = decodeURIComponent(file);
        } catch {
            // A plain file name with a % in it.
        }
    }

    if (given) {
        let read = file;

        try {
            read = decodeURIComponent(file);
        } catch {
            /* A plain file name with a % in it. */
        }

        return given.get(plain(file)) ?? given.get(plain(read)) ?? NONE;
    }

    return `/api/local-image?path=${encodeURIComponent(file)}`;
}

/** Where a picture that a live block names is: a file on this computer, or one of a chat. Null for everything else. */
export function shownPicture(src: string): string | null {
    const file = localImageUrl(src);

    if (file) {
        return file;
    }

    const url = new URL(src, location.href);
    const path = url.pathname === "/api/local-image" ? url.searchParams.get("path") : null;

    return path ? localImageUrl(path) : /^\/api\/media\/[\w.-]+$/.test(url.pathname) ? url.pathname : null;
}

/** The path behind such an address, for messages about it. */
export function localPath(url: string): string | null {
    const { pathname, searchParams } = new URL(url, location.href);

    return pathname === "/api/local-image" ? searchParams.get("path") : null;
}

/** Commands of LaTeX that begin like a line break. */
const LATEX_N = "(?:u|i|e|eq|eg|ot|otin|abla|leq|geq|earrow|warrow|atural)(?![a-z])";

/** Models write `"(photo \(medium\):1.8),\na car"`, as prompts for images need it. `\(` is wrong in a string, and OpenUI then leaves every `\n` as it is.
 *  LaTeX and paths of Windows have such strings too, and there `\n` is no line break: they stay. tui/openui.py does the same. */
function repaired(code: string): string {
    return code.replace(/"((?:[^"\\]|\\[\s\S])*)("|\\?$)/g, (whole, body: string, end: string) => {
        if (!body.includes("\\")) {
            return whole;
        }

        try {
            JSON.parse(`"${body}"`);
            return whole;
        } catch {
            /* Then it needs it. */
        }

        const others = [...body.matchAll(/\\([\s\S])/g)].some((m) => /[a-z]/i.test(m[1]!) && !/[nrtfbu]/.test(m[1]!));

        if (others || /\b[a-z]:\\/i.test(body)) {
            return whole;
        }

        return `"${body.replace(
            new RegExp(`\\\\["\\\\/]|\\\\u[0-9a-fA-F]{4}|\\\\n(?!${LATEX_N})|\\\\|[\\x00-\\x1f]`, "g"),
            (c) => (c === "\\" ? "\\\\" : c.length > 1 ? c : JSON.stringify(c).slice(1, -1))
        )}${end}`;
    });
}

/** Models name parts like `solo-bed`, which OpenUI reads as "solo minus bed". What the block defines by such a name gets one without hyphens, everywhere but in strings. */
function withPlainNames(code: string): string {
    const names = new Set([...code.matchAll(/^[ \t]*([A-Za-z_]\w*(?:-\w+)+)[ \t]*=(?!=)/gm)].map((m) => m[1]));

    return names.size
        ? code.replace(/"(?:[^"\\]|\\.)*(?:"|$)|[A-Za-z_]\w*(?:-\w+)+/g, (whole) =>
              names.has(whole) ? whole.replaceAll("-", "_") : whole
          )
        : code;
}

/** What models write, made into what OpenUI knows: strings on one line and names without hyphens. */
export function withPlainStrings(code: string): string {
    return withPlainNames(withoutLongStrings(code));
}

/** Models put code between three quotes, as in Python. OpenUI only knows strings on one line, so they become that. */
function withoutLongStrings(code: string): string {
    if (!/'''|"""/.test(code)) {
        return code.includes("\\") ? repaired(code) : code;
    }

    // Ordinary strings are matched too, so that what is inside them stays as it is.
    const plain = code.replace(
        /"(?:[^"\\\n]|\\.)*"(?!")|('''|""")([\s\S]*?)(?:\1|$)/g,
        (whole, quotes?: string, text?: string) => (quotes ? JSON.stringify(text!.replace(/^\n|\n$/g, "")) : whole)
    );

    return repaired(plain);
}

/** Which argument of these components is an icon. */
const ICON_AT: Record<string, number> = { IconText: 0, IconButton: 1, Tag: 1, ChipItem: 2, OptionCard: 3 };

/** Models give an icon by its name alone, such as `IconText("star", …)`. OpenUI wants `Icon("star")` there, and drops the whole component otherwise. */
export function withIcons(code: string): string {
    if (!/\b(?:IconText|IconButton|Tag|ChipItem|OptionCard)\(/.test(code)) {
        return code;
    }

    // Strings are one piece, so that what is inside them neither counts nor changes. One entry for each open bracket.
    const open: { icon: number; at: number }[] = [];
    let fresh = false; // Right after "(" or ",", where an argument starts.

    return code.replace(
        /("(?:[^"\\\n]|\\.)*")(?=(\s*[,)])?)|(\w+)?\(|[[{]|[)\]}]|,|[^\s"()[\]{},]+|"/g,
        (whole, text?: string, ends?: string, name?: string) => {
            const now = open.at(-1);
            const first = fresh;

            fresh = false;

            if (text) {
                return first && ends && now?.icon === now?.at && /^"[a-z][a-z0-9-]*"$/i.test(text)
                    ? `Icon(${text})`
                    : whole;
            }

            if (whole.endsWith("(")) {
                open.push({ icon: ICON_AT[name ?? ""] ?? -1, at: 0 });
                fresh = true;
            } else if (whole === "[" || whole === "{") {
                open.push({ icon: -1, at: 0 });
            } else if (/^[)\]}]$/.test(whole)) {
                open.pop();
            } else if (whole === "," && now) {
                now.at++;
                fresh = true;
            }

            return whole;
        }
    );
}

/** Points quoted file paths in OpenUI code at the server, whichever component they are in. */
export function withLocalImages(code: string): string {
    const out = given
        ? code.replace(
              /(["'])(\/api\/media\/[\w.-]+)\1/g,
              (_, q: string, url: string) => `${q}${givenAddress(url)}${q}`
          )
        : code;

    return QUOTED.reduce(
        (out, pattern) =>
            out.replace(
                pattern,
                (whole, path: string) => `${whole[0]}${localImageUrl(path.replace(/\\\\/g, "\\"))}${whole[0]}`
            ),
        out
    );
}

/** While text streams in, a half-written address would be requested from the wrong place. */
export function withoutHalfAddress(code: string): string {
    const line = code.slice(code.lastIndexOf("\n") + 1);

    // The first letters count as well: "ht" or "C:" would be requested just the same.
    const half = line.match(
        /(?:^|[(,[{:\s])(["'])(?:(?:https?|file|data):(?:(?!\1).)*|\/(?:(?!\1).)*|[a-z]:(?:[\\/](?:(?!\1).)*)?|h|ht|https?|htt|f|fi|fil|file|d|da|dat|data|[a-z])$/i
    );

    return half
        ? `${code.slice(0, code.length - half[0].length + half[0].indexOf(half[1]))}${half[1]}${half[1]}`
        : code;
}
