import * as React from "react";
import {
    createParser,
    defineComponent,
    useGetFieldValue,
    useIsStreaming,
    useSetFieldValue,
    type DefinedComponent
} from "@openuidev/react-lang";
import { z } from "zod/v4";
import { api } from "./api";
import { Results } from "./Extras";
import { MenuContext } from "./ContextMenu";
import { useMe } from "./Users";
import { goOwnWay, useTold } from "./foldAll";
import { Icon } from "./icons";
import { withPlainStrings } from "./localImages";
import { library as own } from "./openuiLibrary";
import { splitReply } from "./segments";
import { findMade, MadeContext, picturesIn } from "./tags";
import type { Extra, Message, Plugin } from "./types";
import { CopyButton, IconButton } from "./ui";
import { upload } from "./upload";

// Components that plugins add to the OpenUI toolkit. How to write one is in docs/PLUGINS.md. What `kit` holds is a promise to plugins.

export interface Earlier {
    props: Record<string, any>;
    /** What the user changed in that block, by the names given to `useSaved`. */
    saved: Record<string, unknown>;
}

/** What a message is about: the title of a card, what it says, and the source of what was made from it. */
export interface Card {
    title: string;
    text: string;
    source?: string;
}

export interface Block {
    message: Message;
    live: boolean;
    plugins: Plugin[];
    history: () => Message[];
    send: (text: string, context?: string, card?: Card) => Promise<boolean>;
    compose: (text: string) => void;
    notify: (text: string) => void;
    share: (extra: string, shared: boolean) => void;
    /** Before the names of what this block started, where names can repeat in a message. */
    scope: string;
    start: (
        plugin: string,
        body: {
            action: string;
            text: string;
            title: string;
            source: string;
            data?: Record<string, unknown>;
            /** Ids of pictures it works with. */
            pictures?: string[];
        }
    ) => Promise<boolean>;
}

export const BlockContext = React.createContext<Block | null>(null);

/** Asked for once for all blocks on the page, and again after a minute. */
const lists = new Map<string, { at: number; found: Promise<Record<string, string[]>> }>();

function choicesOf(plugin: string) {
    const known = lists.get(plugin);

    if (known && Date.now() - known.at < 60_000) {
        return known.found;
    }

    const found = api<{ lists: Record<string, string[]> }>("GET", `/plugins/${plugin}/choices`).then(
        (r) => r.lists,
        () => ({})
    );

    lists.set(plugin, { at: Date.now(), found });

    void found.then((names) => {
        if (!Object.keys(names).length) {
            lists.delete(plugin);
        }
    }); // The program may be started any moment.

    return found;
}

/** A component has changed the settings of its plugin. */
export const PLUGINS_CHANGED = "plugins-changed";

/** Everything a component can do, for the plugin it belongs to. */
function useBlock(plugin: string) {
    const block = React.useContext(BlockContext)!;
    const { all } = React.useContext(MadeContext);

    const mine = block.plugins.find((p) => p.id === plugin);
    const me = useMe();

    return {
        /** The reply is still being written, so buttons should wait. */
        live: useIsStreaming() || block.live,
        settings: mine?.values ?? {},
        /** The settings as plugin.json has them, such as the fields of a list. */
        fields: mine?.settings ?? [],
        /** The buttons of `ui.actions` in plugin.json. */
        actions: mine?.ui?.actions ?? [],
        /** What runs or came back for this component, oldest first. */
        results: (source: string): Extra[] =>
            (block.message.extras ?? []).filter((e) => e.plugin === plugin && e.source === block.scope + source),
        run: (
            action: string,
            given: { text: string; title: string; source: string; data?: Record<string, unknown>; pictures?: string[] }
        ) => block.start(plugin, { action, ...given, source: block.scope + given.source }),
        /** Sends a message as the user. The model also gets `context`, which the chat shows folded. With `card` the chat shows that in its place,
         *  as a quote that leads back to the element with `data-card` set to its title. */ send: block.send,
        /** What an id such as "forge:fox-2" or "img:1" stands for, or undefined. `images` has each picture with an id of its own. */
        picture: (tag: string) => {
            const made = findMade(all, tag);

            return (
                made && {
                    tag,
                    label: made.label,
                    status: made.status,
                    data: made.data ?? {},
                    images: made.images.length === 1 ? [{ tag, url: made.images[0] }] : picturesIn(made)
                }
            );
        },
        /** Every finished picture of this chat, newest first, each with its own id. */
        pictures: () =>
            all
                .filter((m) => m.status !== "running")
                .flatMap((m) => picturesIn(m).map((p) => ({ ...p, label: m.label })))
                .reverse(),
        /** Adds a picture from this computer to the chat, and gives its id, such as "img:3". */
        add: (file: File) =>
            upload(file)
                .then((picture) => api<{ tag: string }>("POST", `/messages/${block.message.id}/pictures`, { picture }))
                .then((r) => r.tag),
        /** Lets `think` in plugin.py ask the model of this chat something, beside the chat, and gives what it returns. With `signal` it can be stopped. */
        think: <T = unknown>(data: Record<string, unknown>, signal?: AbortSignal) =>
            api<T>("POST", `/messages/${block.message.id}/think`, { plugin, data }, signal),
        /** Puts a text in the message box. */
        compose: block.compose,
        notify: block.notify,
        /** Changes settings of the plugin, for all chats. Missing for users who may not. */
        save: me.admin
            ? (settings: Record<string, unknown>) =>
                  api("PATCH", `/plugins/${plugin}`, { settings }).then(() => {
                      window.dispatchEvent(new Event(PLUGINS_CHANGED));
                  })
            : undefined,
        /** The names `choices` in plugin.py gives, by the name of the list. Empty for users who may not see the settings, or when there are none. */
        choices: () => choicesOf(plugin),
        /** The same component in earlier replies of this chat, newest first. */
        earlier: (component: string): Earlier[] => earlier(component, block.message.id, block.history(), block.plugins)
    };
}

/** Like useState, but kept with the message. The name must be one of a kind in the block. */
function useSaved<T>(name: string, initial: T): [T, (value: T) => void] {
    const get = useGetFieldValue();
    const set = useSetFieldValue();

    const value = get(undefined, name) as T | undefined;

    return [value ?? initial, (next) => set(undefined, "Saved", name, next)];
}

/** Whether a component is folded, kept with the message. `source` is what it starts its jobs with, and `more` gives others that belong to it: their pictures fold with it.
 *  With `ui.folding` in plugin.json, commands fold all of them in the chat. */
function useFolded(
    plugin: string,
    source: string,
    more: () => string[] = () => []
): [boolean, (folded: boolean) => void] {
    const { message, scope } = React.useContext(BlockContext)!;
    const place = (s: string) => `${message.id} ${scope}${s}`;

    const [saved, setSaved] = useSaved(`${source}: folded`, false);
    const told = useTold(message.chat_id, plugin, "blocks", place(source));

    return [
        told ?? saved,
        (folded) => {
            goOwnWay(message.chat_id, plugin, "blocks", [place(source)]);
            goOwnWay(message.chat_id, plugin, "pictures", [source, ...more()].map(place));
            setSaved(folded);
        }
    ];
}

/** What this component started, with how far it is and the finished pictures. Without this it is shown below the reply. */
function Made({
    plugin,
    source,
    folded
}: {
    plugin: string;
    source: string;
    /** The component is folded. Its pictures fold with it, and are opened on their own. */
    folded?: boolean;
}) {
    const block = React.useContext(BlockContext)!;

    return React.createElement(Results, {
        message: block.message,
        plugin,
        source: block.scope + source,
        onShare: block.share,
        folded
    });
}

/** The app's own menu for a right click: `onContextMenu: (e) => menu(e, [{ label, icon, onSelect }, "line", { label, icon, danger, onSelect }])`. */
const useMenu = () => React.useContext(MenuContext);

export const kit = {
    Made,
    React,
    h: React.createElement,
    z,
    define: defineComponent,
    Icon,
    IconButton,
    CopyButton,
    useBlock,
    useSaved,
    useFolded,
    useMenu
};

const loading = new Map<string, Promise<void>>();
const ready = new Map<string, DefinedComponent<any>[]>();
/** A code block as the plugin's own components, in openui-lang. Null shows it as code. */
const views = new Map<string, (label: string, text: string) => string | null>();
const failed = new Map<string, string>();

function load(plugin: Plugin): Promise<void> {
    const address = plugin.ui!.script!;
    let work = loading.get(address);

    if (!work) {
        work = (async () => {
            try {
                const module = await import(/* @vite-ignore */ address);
                const made: DefinedComponent<any>[] = module.default(kit);
                const names = made.map((c) => c.name);
                const wrong = names.filter((n) => n in own.components || !plugin.ui!.components.includes(n));

                if (wrong.length) {
                    throw new Error(
                        `${wrong.join(", ")} must be listed in plugin.json and not be a name OpenUI has already`
                    );
                }

                if (plugin.ui!.style && !document.querySelector(`link[href="${plugin.ui!.style}"]`)) {
                    document.head.append(
                        Object.assign(document.createElement("link"), { rel: "stylesheet", href: plugin.ui!.style })
                    );
                }

                if (typeof module.view === "function") {
                    views.set(address, module.view);
                }

                ready.set(address, made);
            } catch (error) {
                console.error(error);

                failed.set(
                    address,
                    `The components of ${plugin.name} could not be loaded: ${error instanceof Error ? error.message : error}`
                );
            }
        })();

        loading.set(address, work);
    }

    return work;
}

const built = new Map<string, typeof own>();

function libraryOf(plugins: Plugin[]): typeof own {
    const parts = plugins.filter((p) => ready.has(p.ui!.script!));
    const key = parts.map((p) => p.ui!.script).join(" ");

    if (!key) {
        return own;
    }

    if (!built.has(key)) {
        const seen = new Set<string>();

        const add = parts
            .flatMap((p) => ready.get(p.ui!.script!)!)
            .filter((c) => !seen.has(c.name) && seen.add(c.name));

        built.set(key, own.extend({ components: { add } }) as typeof own);
    }

    return built.get(key)!;
}

const withUi = (plugins: Plugin[]) => plugins.filter((p) => p.ready && p.ui?.script);

/** The toolkit with what the plugins of this chat add. `waiting` while their code is fetched. */
export function useLibrary(plugins: Plugin[]): { library: typeof own; waiting: boolean; problems: string[] } {
    const [, again] = React.useReducer((n: number) => n + 1, 0);
    const wanted = withUi(plugins);
    const open = wanted.filter((p) => !ready.has(p.ui!.script!) && !failed.has(p.ui!.script!));

    React.useEffect(() => {
        let here = true;

        if (open.length) {
            void Promise.all(open.map(load)).then(() => here && again());
        }

        return () => {
            here = false;
        };
    }, [open.map((p) => p.ui!.script).join(" ")]);

    return {
        library: libraryOf(wanted),
        waiting: open.length > 0,
        problems: wanted.flatMap((p) => failed.get(p.ui!.script!) ?? [])
    };
}

/** Plugins whose components this code uses while they are off here. */
export const sleeping = (code: string, plugins: Plugin[]) =>
    plugins.filter((p) => !p.ready && p.ui?.components.some((name) => new RegExp(`\\b${name}\\s*\\(`).test(code)));

export function viewOf(plugins: Plugin[], label: string, text: string): string | null {
    const mine = withUi(plugins).find((p) => p.ui!.views.includes(label.toLowerCase()));
    const make = mine && views.get(mine.ui!.script!);

    try {
        return make?.(label.toLowerCase(), text) ?? null;
    } catch (error) {
        console.error(error);
        return null;
    }
}

/** The name under which entries in a plugin's block are kept: by what it says, since blocks in markdown have no number. */
export function blockId(label: string, text: string): string {
    let hash = 5381;

    for (const c of text.trim()) {
        hash = (Math.imul(hash, 33) ^ c.codePointAt(0)!) >>> 0;
    }

    return `${label.toLowerCase()}:${hash.toString(36)}`;
}

const CODE = /^ {0,3}(`{3,}|~{3,})[ \t]*([^\s`]*)[^`\n]*\n([\s\S]*?)^ {0,3}\1[`~]*[ \t]*$/gm;
/** What was found in a message, as long as that message stays as it is. */
const foundIn = new WeakMap<Message, { key: string; found: Earlier[] }>();

function earlier(component: string, before: string, path: Message[], plugins: Plugin[]): Earlier[] {
    const library = libraryOf(withUi(plugins));
    const found: Earlier[] = [];

    const parser = createParser(library.toJSONSchema(), "Card");
    const end = path.findIndex((m) => m.id === before);

    const key = `${component} ${withUi(plugins)
        .map((p) => `${p.ui!.script} ${ready.has(p.ui!.script!)}`)
        .join(" ")}`;

    for (const message of path.slice(0, Math.max(0, end)).reverse()) {
        if (message.role !== "assistant") {
            continue;
        }

        const known = foundIn.get(message);

        if (known?.key === key) {
            found.push(...known.found);
            continue;
        }

        const here: Earlier[] = [];

        message.parts.forEach((part, index) => {
            const shown = part.type === "tool" ? part.data?.show : undefined;
            const card = shown && viewOf(plugins, shown.label, shown.text);

            if (part.type !== "text" && !card) {
                return;
            }

            const blocks = card
                ? [{ id: shown!.id, text: card }]
                : splitReply((part as { text: string }).text).flatMap((segment, i) =>
                      segment.kind === "openui"
                          ? [{ id: `${index}.${i}`, text: segment.text }]
                          : segment.kind !== "markdown"
                            ? []
                            : [...segment.text.matchAll(CODE)].flatMap(([, , label, body]) => {
                                  const text = body.replace(/\n$/, "");
                                  const made = viewOf(plugins, label, text);

                                  return made ? [{ id: blockId(label, text), text: made }] : [];
                              })
                  );

            blocks
                .filter((b) => b.text.includes(component))
                .forEach((segment) => {
                    const values = message.form_state?.[segment.id] ?? {};

                    const saved = Object.fromEntries(
                        Object.entries(values).map(([k, v]) => [
                            k,
                            v && typeof v === "object" && "value" in v ? v.value : v
                        ])
                    );

                    const walk = (node: any): void => {
                        if (Array.isArray(node)) {
                            return node.forEach(walk);
                        }

                        if (typeof node !== "object" || !node) {
                            return;
                        }

                        if (node.typeName === component) {
                            here.push({ props: node.props, saved });
                        }

                        Object.values(node.props ?? {}).forEach(walk);
                    };

                    walk(parser.parse(withPlainStrings(segment.text)).root);
                });
        });

        foundIn.set(message, { key, found: here });
        found.push(...here);
    }

    return found;
}
