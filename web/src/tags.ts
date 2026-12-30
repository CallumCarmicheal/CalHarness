import { createContext } from "react";
import type { IconName } from "./icons";
import { findNamed, type Named } from "./named";
import type { Extra, MadePart, Message } from "./types";

/** `#forge:fox-snow-2`, a picture in this chat by its id. The same rule as in server/tags.py. */
export const TAG = /(?<![\w/#&])#([a-z][\w-]*):([\p{L}\p{N}][\p{L}\p{N}_-]*)(?:\.(\d{1,3})(?!\w))?/gu;

/** Something a plugin made in this chat, or still makes. */
export interface Made {
    /** What made it. Missing for what the user attached. */
    plugin?: string;
    message: string;
    extra: string;
    tag: string;
    label: string;
    status: Extra["status"];
    /** Only how far it got. */
    partial?: boolean;
    images: string[];
    numbers?: number[];
    /** The pictures it was made from. */
    from?: Extra["from"];
    /** How it was made. */
    data?: Extra["data"];
}

export const madeIn = (messages: Message[]): Made[] =>
    messages.flatMap((m) => [
        ...m.parts.flatMap((p) =>
            m.role === "user" && p.type === "image" && p.tag?.startsWith("img:")
                ? [
                      {
                          message: m.id,
                          extra: p.tag,
                          tag: p.tag,
                          label: p.name || "Attached picture",
                          status: "done" as const,
                          images: [p.url]
                      }
                  ]
                : []
        ),
        ...(m.extras ?? []).flatMap((e) =>
            e.tag && (e.images.length || e.status === "running")
                ? [
                      {
                          plugin: e.plugin,
                          message: m.id,
                          extra: e.id,
                          tag: e.tag,
                          label: e.label,
                          status: e.status,
                          ...(e.partial ? { partial: true } : {}),
                          images: e.images,
                          numbers: e.numbers,
                          ...(e.from ? { from: e.from } : {}),
                          ...(e.data ? { data: e.data } : {})
                      }
                  ]
                : []
        )
    ]);

export const MadeContext = createContext<{ all: Made[]; go: (made: Made) => void }>({ all: [], go: () => {} });

/** Which picture of its card it is. A later start there is `forge:fox-2.3` itself, so its first one is 3. */
export const numberOf = (m: { tag?: string; numbers?: number[] }, i: number) =>
    m.numbers?.[i] ?? Number(m.tag?.split(".")[1] ?? 1) + i;

/** `forge:fox-2.1` is the first picture of the second card of that name. The number stays when others are deleted. What the user attached has none. */
export const numbered = (m: { tag?: string; numbers?: number[] }, i: number) =>
    /^(img|lib|kb):/.test(m.tag ?? "") ? m.tag! : `${m.tag?.split(".")[0]}.${numberOf(m, i)}`;

/** Each picture of a result with the id it has alone. */
export const picturesIn = (m: Made): { tag: string; url: string }[] =>
    m.images.map((url, i) => ({ url, tag: numbered(m, i) }));

/** What a button writes for a result: the one picture by its own id, or all where it has several. What the first start at a card made has a name together, a later one only those of its pictures. One that is not finished yet has its own. */
export const nameOf = (m: { tag?: string; images: string[]; numbers?: number[] }): string =>
    m.images.length === 1
        ? numbered(m, 0)
        : m.images.length && m.tag?.includes(".")
          ? m.images.map((_, i) => numbered(m, i)).join(" #")
          : (m.tag ?? "");

/** The one behind an address, for what only knows the image. */
export function byUrl(all: Made[], src: string): { made: Made; tag: string } | undefined {
    const path = new URL(src, location.href).pathname;

    for (const made of all) {
        for (const p of picturesIn(made)) {
            if (p.url === path) {
                return { made, tag: p.tag };
            }
        }
    }
}

/** Opens a picture to change it, by its id. Missing where nothing can, or where the user may not write. */
export const EditContext = createContext<{ label: string; hint?: string; edit: (tag: string) => void } | null>(null);

/** Further buttons a plugin has for a picture it made, see `pictures` of `ui` in plugin.json. `tag` is the id of this one picture. */
export interface PictureTool {
    id: string;
    label: string;
    hint?: string;
    icon: IconName;
    run: () => void;
}

export type OfPicture = Pick<Made, "plugin" | "message" | "extra" | "status" | "partial" | "data"> & { tag: string };
export const PictureToolsContext = createContext<(picture: OfPicture) => PictureTool[]>(() => []);

/** What an id such as `forge:fox-snow-2.3` stands for, with only the picture that is meant. */
export function findMade(all: Made[], id: string): Made | undefined {
    const [, whole, number] = id.toLowerCase().match(/^(.*?)(?:\.(\d+))?$/)!;
    const full = number ? `${whole}.${number}` : whole;

    for (const m of number ? all : []) {
        const i = m.images.findIndex((_, i) => numbered(m, i) === full);

        if (i >= 0) {
            return { ...m, images: [m.images[i]], numbers: [Number(number)] };
        }
    }

    const made = all.find((m) => m.tag === full) ?? all.find((m) => m.tag === whole);

    return !number || made?.status === "running" ? made : undefined;
}

/** A text in pieces: those with `made` or `item` are tags of something there is. */
export interface Piece {
    text: string;
    at: number;
    made?: Made;
    item?: Named;
}

export function cutTags(text: string, all: Made[], named: Named[] = []): Piece[] {
    const tags: Piece[] = findNamed(text, named).map(({ at, text, item }) => ({ at, text, item }));

    for (const m of text.matchAll(TAG)) {
        const made = findMade(all, m[0].slice(1));

        if (made) {
            tags.push({ text: m[0], at: m.index, made });
        }
    }

    const out: Piece[] = [];
    let from = 0;

    for (const tag of tags.sort((a, b) => a.at - b.at)) {
        if (tag.at < from) {
            continue;
        }

        if (tag.at > from) {
            out.push({ text: text.slice(from, tag.at), at: from });
        }

        out.push(tag);
        from = tag.at + tag.text.length;
    }

    if (from < text.length || !out.length) {
        out.push({ text: text.slice(from), at: from });
    }

    return out;
}

/** Something to choose from the list below a `#`. */
export interface Choice {
    key: string;
    tag: string;
    label: string;
    note: string;
    image: string | null;
    icon: IconName;
}

const KINDS: Record<string, "lib" | "kb"> = { lib: "lib", library: "lib", kb: "kb", knowledge: "kb" };

/** What can stand after a `#`, and what each names. Only those with something in them. */
function prefixes(all: Made[], named: Named[]): Choice[] {
    const plugins = [...new Set(all.map((m) => m.tag.split(":")[0]))].filter((k) => k !== "img" && !KINDS[k]);

    const kinds: [string, string, IconName, boolean][] = [
        ["img", "pictures you attached", "picture", all.some((m) => m.tag.startsWith("img:"))],
        ...plugins.map((k): [string, string, IconName, boolean] => [
            k,
            `pictures made with ${k[0].toUpperCase()}${k.slice(1)}`,
            "picture",
            true
        ]),
        ["lib", "files of the Library", "text", named.length > 0],
        ["kb", "Knowledge Bases and what is in them", "book", named.some((i) => i.base)]
    ];

    return kinds
        .filter(([, , , any]) => any)
        .map(([kind, label, icon]) => ({ key: kind, tag: `${kind}:`, label, note: "", image: null, icon }));
}

/** The tag that is being written before the cursor, and what fits it, newest first. After a `#` alone these are the `prefixes`. */
export function readTag(
    text: string,
    cursor: number,
    all: Made[],
    named: Named[] = []
): { from: number; items: Choice[]; prefixes?: boolean } | null {
    const word = text.slice(0, cursor).match(/(?:^|[\s([“"'])#([\p{L}\p{N}_:./-]*)$/u);

    if (!word || /^[\p{L}\p{N}_:./-]/u.test(text.slice(cursor))) {
        return null;
    }

    const wanted = word[1].toLowerCase();
    const from = cursor - word[1].length - 1;

    if (!wanted) {
        const items = prefixes(all, named);

        return items.length ? { from, items, prefixes: true } : null;
    }

    const [prefix, rest] = wanted.includes(":")
        ? [wanted.slice(0, wanted.indexOf(":")).replace(/^image$/, "img"), wanted.slice(wanted.indexOf(":") + 1)]
        : ["", wanted];

    // Each picture by itself. One that is still being made has only the id of its run.
    const made = (KINDS[prefix] ? [] : [...all].reverse())
        .flatMap((m) => (m.images.length ? picturesIn(m) : [{ tag: m.tag, url: null }]).map((p) => ({ ...p, made: m })))
        .filter(({ tag, made: { label } }) => {
            const [kind, name] = tag.split(":");

            if (prefix) {
                return kind === prefix && (name.includes(rest) || label.toLowerCase().includes(rest)) && name !== rest;
            }

            return (
                !rest ||
                kind.startsWith(rest) ||
                `${kind}${name}`.startsWith(rest) ||
                name.includes(rest) ||
                label.toLowerCase().includes(rest)
            );
        })
        .slice(0, prefix ? 12 : 8);

    // "#12" is a number far more often than a file.
    const mine = prefix ? KINDS[prefix] : /^\d+$/.test(rest) ? undefined : "any";
    const starts = (i: Named) => Number(i.name.toLowerCase().startsWith(rest));
    const shown = new Set<string | null>(made.map((m) => m.url)); // Its file in the Library is the same picture.

    const files = !mine
        ? []
        : named
              .filter(
                  (i) =>
                      !(i.url && shown.has(i.url)) &&
                      (mine !== "kb" || i.base) &&
                      (!rest ||
                          i.path.toLowerCase().includes(rest) ||
                          (!prefix && ["lib", "kb"].some((k) => k.startsWith(rest) && (k === "lib" || i.base)))) &&
                      i.name.toLowerCase() !== rest
              )
              .sort(
                  (a, b) =>
                      starts(b) - starts(a) ||
                      (mine === "kb" ? Number(b.kind === "folder") - Number(a.kind === "folder") : 0) ||
                      b.updated_at - a.updated_at
              );

    const items: Choice[] = [
        ...made.map(({ tag, url, made: m }) => ({
            key: tag,
            tag,
            label: m.label,
            note: `${m.partial ? "Not finished · " : ""}#${tag}`,
            image: url,
            icon: "picture" as const
        })),
        ...files.slice(0, 12 - made.length).map((i) => ({
            key: i.id,
            tag: `${KINDS[prefix] ?? (i.base ? "kb" : "lib")}:${i.name}`,
            label: i.name,
            note: i.base
                ? i.kind === "folder"
                    ? "Knowledge Base"
                    : "In a Knowledge Base"
                : i.kind === "folder"
                  ? "Folder"
                  : i.path.split("/").slice(0, -1).join("/") || "Library",
            image: i.url,
            icon: (i.kind === "folder"
                ? i.base
                    ? "book"
                    : "folder"
                : i.kind === "image"
                  ? "picture"
                  : "text") as IconName
        }))
    ];

    return items.length ? { from, items } : null;
}

/** For the message box: the picture itself, or only its id in the text. */
export interface Use {
    message: string;
    extra: string;
    tag: string;
    as: "image" | "reference";
}

export const USE = "calharness:use";
export const bringPicture = (use: Use) => window.dispatchEvent(new CustomEvent<Use>(USE, { detail: use }));

export const partOf = (m: Made, ref = false): MadePart => ({
    type: "made",
    message: m.message,
    extra: m.extra,
    name: m.label,
    tag: m.tag,
    status: m.status,
    images: m.images,
    ...(ref ? { ref } : {})
});
