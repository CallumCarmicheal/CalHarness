import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { SectionNav } from "./SectionNav";
import { AppearanceGroups } from "./AppearancePage";
import type { Appearance } from "./appearance";
import { Icon } from "./icons";
import { AboutGroup, HttpsGroup } from "./About";
import { PluginGroups, pluginParts, pluginSection } from "./PluginsView";
import { ServersView } from "./ServersView";
import { LinksGroup } from "./Sharing";
import { AccountGroup, useMe } from "./Users";
import { SECTIONS, sectionInfo, type SectionInfo } from "./sections";
import {
    ChatTools,
    ownSections,
    MonitorSettings,
    ServerNames,
    hasOwn,
    SettingsGroups,
    type Changes,
    type Level
} from "./SettingsViews";
import type { Chat, Model, PluginList, Settings } from "./types";
import { Group, IconButton, openPart, Slant } from "./ui";

type Entry = Pick<SectionInfo, "title" | "icon"> & { id: string; parts?: string[] };

/** Everything that can be found in one setting: its labels, choices and current values, but no secrets. */
function textOf(el: Element): string {
    const parts = [el.textContent ?? ""];

    for (const e of [el, ...el.querySelectorAll("*")]) {
        parts.push(e.getAttribute("aria-label") ?? "", e.getAttribute("placeholder") ?? "");

        if (
            e instanceof HTMLTextAreaElement ||
            (e instanceof HTMLInputElement && !/^(password|checkbox|radio|color)$/.test(e.type))
        ) {
            parts.push(e.value);
        }
    }

    return parts.join(" ").toLowerCase();
}

/** Hides what does not match and marks what does. Works on the page itself, so new settings are found without extra work. */
function filter(root: HTMLElement, query: string): Set<string> {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const found = new Set<string>();

    for (const section of root.querySelectorAll<HTMLElement>("[data-section]")) {
        const title = section.dataset.section!;
        const matches = (text: string) => words.every((w) => text.includes(w));

        const items = [
            ...section.querySelectorAll<HTMLElement>(
                ":scope > :not(header, .page), :scope > .page > :not(.servers), :scope > .page > .servers > *"
            )
        ];

        const all = matches(
            `${section.querySelector("h3")?.textContent} ${sectionInfo(title)?.words ?? ""}`.toLowerCase()
        );

        let any = all;

        for (const item of items) {
            item.hidden =
                !all && !matches(`${section.querySelector("h3")?.textContent?.toLowerCase()} ${textOf(item)}`);

            any ||= !item.hidden;
        }

        // A sub-heading stays with what is left below it.
        for (const head of section.querySelectorAll<HTMLElement>("[data-part]")) {
            let next = head.nextElementSibling as HTMLElement | null;
            let left = false;

            for (; next && !next.dataset.part; next = next.nextElementSibling as HTMLElement | null) {
                left ||= !next.hidden;
            }

            head.hidden = !left;
        }

        section.hidden = !any;

        if (any) {
            found.add(title);
        }
    }

    if ("highlights" in CSS) {
        const ranges: Range[] = [];
        const nodes = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);

        while (words.length && nodes.nextNode() && ranges.length < 500) {
            const node = nodes.currentNode;
            const text = node.nodeValue!.toLowerCase();

            for (const w of words) {
                for (let at = text.indexOf(w); at >= 0 && w.length > 1; at = text.indexOf(w, at + w.length)) {
                    const range = new Range();

                    range.setStart(node, at);
                    range.setEnd(node, Math.min(at + w.length, node.nodeValue!.length));
                    ranges.push(range);
                }
            }
        }

        CSS.highlights.set("found", new Highlight(...ranges));
    }

    return found;
}

/** Where the reader is, to go on at the same place in the other form. `start` is a section, or a section and a setting in it with a line break between. */
export interface Place {
    start: string | null;
    scope: "general" | "defaults" | "chat";
}

/** Where a setting has its name, also for the command palette. */
export const SETTING_NAMES = ":is(.field > span, .dial > label > span, .switch-row > label, .choice > legend)";

function settingIn(root: HTMLElement, section: string, label: string): HTMLElement | null {
    const names = [...root.querySelectorAll(`[data-section="${CSS.escape(section)}"] ${SETTING_NAMES}`)];

    return names.find((el) => el.firstChild?.textContent?.trim() === label)?.parentElement ?? null;
}

const FULL = "settings-full";

/** All settings, as a large window or, `docked`, in the sidebar beside the chat. */
export function SettingsDialog({
    start,
    scope: first = "general",
    docked = false,
    onMove,
    onClose,
    settings,
    models,
    onSave,
    chat,
    home,
    usualModel,
    usual,
    onSaveChat,
    look,
    onLook,
    plugins,
    onPlugins,
    chatPlugins,
    onChatPlugins,
    onDock,
    onAdmin
}: {
    onAdmin: () => void;
    start: string | null;
    scope?: Place["scope"];
    docked?: boolean;
    /** Hears the place whenever it changes. */
    onMove?: (place: Place) => void;
    /** Puts the window in the sidebar. */
    onDock?: () => void;
    onClose: () => void;
    /** The open chat, and how to change it. */
    chat: Chat | null;
    home: Level["home"];
    usualModel: Level["usualModel"];
    /** The general plugins as they are for this chat's workspace. */
    usual: PluginList | null;
    onSaveChat: (changes: Partial<Chat>) => Promise<void>;
    chatPlugins: PluginList | null;
    onChatPlugins: (list: PluginList) => void;
    settings: Settings;
    models: Model[];
    onSave: (changes: Changes) => Promise<void>;
    look: Appearance;
    onLook: (next: Appearance) => void;
    plugins: PluginList | null;
    onPlugins: (list: PluginList) => void;
}) {
    const dialog = useRef<HTMLDialogElement>(null);
    const content = useRef<HTMLDivElement>(null);

    /** Over the whole window. This browser keeps it. */
    const [full, setFull] = useState(() => {
        try {
            return localStorage.getItem(FULL) === "1";
        } catch {
            return false;
        }
    });

    const resize = () => {
        setFull(!full);

        try {
            localStorage.setItem(FULL, full ? "" : "1");
        } catch {
            /* Then only until it is closed. */
        }
    };

    const { admin } = useMe();
    const firstOf = admin ? "Model server" : "Visual replies";

    /** The section that was asked for. It stays the current one until the reader scrolls on their own. */
    const wanted = useRef<string | null>(start);
    /** The section of the setting that was jumped to. Near the end it cannot come to the top. */
    const held = useRef<string | null>(null);

    const [current, setCurrent] = useState<string>(
        start?.split("\n")[0] ?? (first === "chat" ? "Model and prompt" : firstOf)
    );

    const [scope, setScope] = useState<Place["scope"]>(
        first === "general" && sectionInfo(start?.split("\n")[0] ?? "")?.chats ? "defaults" : first
    );

    const here = scope === "chat" && !!chat;
    const side = here ? "chat" : scope === "general" ? "general" : "defaults";
    const [query, setQuery] = useState("");
    const [found, setFound] = useState<Set<string> | null>(null);
    const [error, setError] = useState("");

    useEffect(() => onMove?.({ start: current, scope: side }), [current, side]);

    const goTo = useCallback((place: string, smooth: boolean) => {
        const root = content.current!;
        const [title, label] = place.split("\n");

        if (label) {
            const item = settingIn(root, title, label);

            if (item && openPart(item)) {
                return void requestAnimationFrame(() => goTo(place, smooth));
            }

            if (item) {
                root.scrollTo({
                    top:
                        item.getBoundingClientRect().top -
                        root.getBoundingClientRect().top +
                        root.scrollTop -
                        root.clientHeight / 3,
                    behavior: "instant"
                });
            }

            return;
        }

        const el = root.querySelector<HTMLElement>(`[data-section="${title}"], [data-part="${title}"]`);

        if (el?.dataset.part && openPart(el)) {
            return void requestAnimationFrame(() => goTo(place, smooth));
        }

        // Below the title that stays in view.
        const above = el?.dataset.part ? el.parentElement!.firstElementChild!.clientHeight : 0;

        if (el) {
            root.scrollTo({ top: el.offsetTop - above, behavior: smooth ? "smooth" : "instant" });
        }
    }, []);

    useEffect(() => {
        const el = dialog.current;

        if (!el) {
            return;
        }

        el.showModal();
        return () => el.close();
    }, []);

    const landed = useRef<string | null>(null);

    useEffect(() => {
        const [title, label] = start?.split("\n") ?? [];

        if (!label || landed.current === start) {
            return;
        }

        const item = settingIn(content.current!, title, label);

        if (!item) {
            return void (scope === "general" && setScope("defaults"));
        } // Then it is one for chats.

        landed.current = start;

        item.querySelector<HTMLElement>("input:checked, input, select, textarea, button")?.focus({
            preventScroll: true
        });

        item.classList.add("found-setting");
        const timer = setTimeout(() => item.classList.remove("found-setting"), 2500);

        return () => clearTimeout(timer);
    }, [start, scope]);

    useEffect(() => {
        const root = content.current!;
        const inner = root.firstElementChild!;

        const release = () => {
            wanted.current = held.current = null;
        };

        // Lists that load late push the section that was asked for further down.
        const watch = new ResizeObserver(() => {
            if (wanted.current) {
                goTo(wanted.current, false);
            }
        });

        watch.observe(inner);

        for (const kind of ["wheel", "touchmove", "keydown", "pointerdown"]) {
            root.addEventListener(kind, release, { passive: true });
        }

        return () => {
            watch.disconnect();

            for (const kind of ["wheel", "touchmove", "keydown", "pointerdown"]) {
                root.removeEventListener(kind, release);
            }
        };
    }, [goTo]);

    useEffect(() => {
        const root = content.current!;

        const apply = () => {
            const next = filter(root, query);

            setFound((old) =>
                !query.trim() ? null : old && old.size === next.size && [...next].every((t) => old.has(t)) ? old : next
            );
        };

        apply();

        if (!query.trim()) {
            return;
        }

        root.scrollTop = 0;
        const watch = new MutationObserver(apply);

        watch.observe(root, { childList: true, subtree: true, characterData: true });
        return () => watch.disconnect();
    }, [query, side]);

    useEffect(
        () => () => {
            if ("highlights" in CSS) {
                CSS.highlights.delete("found");
            }
        },
        []
    );

    /** The list goes along, with a little of what comes before and after. */
    const nav = useRef<HTMLDivElement>(null);

    useEffect(() => {
        const list = nav.current;
        const at = list?.querySelector<HTMLElement>("button[aria-current]");

        if (!list || !at) {
            return;
        }

        const box = list.getBoundingClientRect();
        const it = at.getBoundingClientRect();
        const room = Math.min(70, list.clientHeight / 4);
        const aside = 30;

        const down =
            it.top < box.top + room
                ? it.top - box.top - room
                : it.bottom > box.bottom - room
                  ? it.bottom - box.bottom + room
                  : 0;

        const across =
            it.left < box.left + aside
                ? it.left - box.left - aside
                : it.right > box.right - aside
                  ? it.right - box.right + aside
                  : 0;

        if (down || across) {
            list.scrollBy({ top: down, left: across, behavior: look.motion ? "smooth" : "instant" });
        }
    }, [current, side, look.motion]);

    const spy = () => {
        if (wanted.current) {
            return setCurrent(wanted.current.split("\n")[0]);
        }

        if (held.current) {
            return setCurrent(held.current);
        }

        const root = content.current!;
        const shown = [...root.querySelectorAll<HTMLElement>("[data-section]:not([hidden])")];
        const atEnd = root.scrollTop + root.clientHeight >= root.scrollHeight - 4 && root.scrollTop > 0;

        const now = atEnd
            ? shown.at(-1)
            : (shown.findLast((s) => s.offsetTop <= root.scrollTop + root.clientHeight * 0.25) ?? shown[0]);

        if (now) {
            setCurrent(now.dataset.section!);
        }
    };

    const tell = (work: Promise<void>) =>
        void work.then(
            () => setError(""),
            (e: Error) => setError(e.message)
        );

    const level: Level = {
        settings,
        chat,
        home,
        usualModel,
        here,
        onSave: (changes) => tell(onSave(changes)),
        onSaveChat: (changes) => tell(onSaveChat(changes))
    };

    const own = useMemo(() => (chat ? ownSections(chat, chatPlugins) : new Map<string, number>()), [chat, chatPlugins]);
    const total = [...own.values()].reduce((a, b) => a + b, 0);
    /** Goes to the next thing this chat does its own way, and around to the first. */
    const visited = useRef<Element | null>(null);

    const nextOwn = () => {
        const root = content.current!;

        const marks = [...root.querySelectorAll<HTMLElement>(":is(.own.here.changed, .group > .level)")].filter(
            (el) => !el.closest("[hidden]") && el.offsetParent
        );

        if (!marks.length) {
            return;
        }

        const el = marks[(marks.indexOf(visited.current as HTMLElement) + 1) % marks.length];

        visited.current?.classList.remove("found-setting");
        visited.current = el;
        wanted.current = null;

        root.scrollTo({
            top:
                el.getBoundingClientRect().top -
                root.getBoundingClientRect().top +
                root.scrollTop -
                root.clientHeight / 3,
            behavior: "instant"
        });

        setCurrent((held.current = el.closest<HTMLElement>("[data-section]")!.dataset.section!));
        el.classList.remove("found-setting");
        void el.offsetWidth; // Starts the glow again.
        el.classList.add("found-setting");
        setTimeout(() => el.classList.remove("found-setting"), 2500);
    };

    const show = (next: Place["scope"]) => {
        wanted.current = held.current = null;
        setScope(next);
        setCurrent(next !== "general" ? "Model and prompt" : firstOf);
        content.current!.scrollTop = 0;
    };

    /** Both sides at once while searching, so nothing hides on the other one. */
    const both = !here && !!query.trim();

    const groups = Object.entries(SECTIONS)
        .map(([name, fixed]) => {
            const sections: Entry[] = fixed
                .filter((s) =>
                    here
                        ? s.chat
                        : (admin ||
                              ((side !== "defaults" || both) && s.all) ||
                              hasOwn(settings, s.title, both || side === "chat" ? undefined : side)) &&
                          (both || (side === "defaults" ? s.chat && !s.plain : !s.chats))
                )
                .map((s) => ({ ...s, id: s.title }));

            if (name === "Plugins" && (side !== "defaults" || both)) {
                for (const p of (here ? chatPlugins : plugins)?.plugins.filter((p) => p.enabled) ?? []) {
                    sections.push({
                        id: pluginSection(p),
                        title: p.name,
                        icon: "plugin",
                        parts: pluginParts(p, here).filter(Boolean)
                    });
                }
            }

            return { name, shown: sections.filter((s) => !found || found.has(s.id)) };
        })
        .filter((g) => g.shown.length);

    const choose = (id: string) => {
        held.current = null;
        wanted.current = id;
        setCurrent(id);
        goTo(id, look.motion);
    };

    const scopes = (
        <>
            <Slant
                label="Settings"
                options={{ general: "General", chat: "Chat" }}
                value={side === "general" ? "general" : "chat"}
                onChange={(to) => show(to === "general" ? "general" : chat ? "chat" : "defaults")}
            />
            {side !== "general" && (
                <Slant
                    label="Settings of chats"
                    options={{ defaults: "Defaults", chat: total ? `Current (${total})` : "Current" }}
                    value={here ? "chat" : "defaults"}
                    off={chat ? [] : ["chat"]}
                    onChange={show}
                />
            )}
        </>
    );

    const differs = here && total > 0 && (
        <button type="button" className="differs" onClick={nextOwn}>
            <i />
            {total === 1 ? "Show what differs" : `Show the next of ${total} that differ`}
        </button>
    );

    const search = (
        <div className="search">
            <Icon name="search" size={15} />
            <input
                type="search"
                aria-label="Search settings"
                placeholder="Search settings"
                autoFocus={!docked}
                value={query}
                onChange={(e) => {
                    wanted.current = held.current = null;
                    setQuery(e.target.value);
                }}
                onKeyDown={(e) => {
                    if (e.key === "Escape" && query) {
                        e.preventDefault();
                        e.stopPropagation();
                        setQuery("");
                    }
                }}
            />
        </div>
    );

    const page = (
        <div className={`settings-content ${query.trim() ? "searching" : ""}`} ref={content} onScroll={spy}>
            <div>
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                <SettingsGroups
                    key={side}
                    level={{ ...level, side: here || both ? undefined : (side as "general" | "defaults") }}
                    models={models}
                    look={look}
                    onLook={onLook}
                    tools={
                        here ? (
                            <ChatTools level={level} />
                        ) : admin && (side === "general" || both) ? (
                            <Group title="Tools">
                                <ServersView />
                            </Group>
                        ) : null
                    }
                />
                {(side === "general" || both) && <AppearanceGroups look={look} onChange={onLook} />}
                {here ? (
                    <PluginGroups
                        key="plugins-chat"
                        list={chatPlugins}
                        onList={onChatPlugins}
                        chat={chat!.id}
                        general={usual}
                    />
                ) : (
                    admin &&
                    (side === "general" || both) && (
                        <PluginGroups key="plugins-general" list={plugins} onList={onPlugins} />
                    )
                )}
                {(side === "general" || both) && admin && <ServerNames settings={settings} onSave={level.onSave} />}
                {(side === "general" || both) && admin && <MonitorSettings settings={settings} onSave={level.onSave} />}
                {(side === "general" || both) && <AccountGroup onAdmin={onAdmin} />}
                {(side === "general" || both) && <LinksGroup />}
                {(side === "general" || both) && <HttpsGroup />}
                {(side === "general" || both) && <AboutGroup admin={admin} settings={settings} onSave={level.onSave} />}
                {found?.size === 0 && (
                    <p className="hint nothing" role="status">
                        No setting matches “{query.trim()}”.
                    </p>
                )}
            </div>
        </div>
    );

    if (docked) {
        return (
            <div className="settings-docked">
                <div className="docked-head">
                    {scopes}
                    <select
                        aria-label="Settings section"
                        value={groups.some((g) => g.shown.some((s) => s.id === current)) ? current : ""}
                        onChange={(e) => choose(e.target.value)}
                    >
                        {!!found && <option value="">Found in {found.size}</option>}
                        {groups.map(({ name, shown }) => (
                            <optgroup key={name} label={name}>
                                {shown.map((s) => (
                                    <option key={s.id} value={s.id}>
                                        {s.title}
                                        {here && own.has(s.id) ? ` (${own.get(s.id)})` : ""}
                                    </option>
                                ))}
                            </optgroup>
                        ))}
                    </select>
                    {search}
                    {differs}
                </div>
                <SectionNav motion={look.motion} brief />
                {page}
            </div>
        );
    }

    return (
        <dialog
            ref={dialog}
            className={`settings-dialog${full ? " full" : ""}`}
            aria-label="Settings"
            onCancel={(e) => {
                if (e.target === e.currentTarget) {
                    e.preventDefault();
                    onClose();
                }
            }}
            onMouseDown={(e) => e.target === e.currentTarget && onClose()}
        >
            <nav aria-label="Settings sections">
                <h2>Settings</h2>
                <div className="scope">
                    {scopes}
                    <small>
                        {here
                            ? `Only for “${chat.title}”. What you leave alone follows the defaults.`
                            : side === "defaults"
                              ? "What every chat of yours uses where it sets nothing itself, also the ones you have."
                              : `${admin ? "What belongs to the app." : "How CalHarness is for you."} How chats behave is under Chat.`}
                    </small>
                    {differs}
                </div>
                {search}
                <div className="sections" ref={nav}>
                    {groups.map(({ name, shown }) => (
                        <div key={name}>
                            <h3>{name}</h3>
                            {shown.map(({ id, title, icon, parts }) => (
                                <Fragment key={id}>
                                    <button
                                        type="button"
                                        aria-current={current === id ? "true" : undefined}
                                        aria-description={
                                            here && own.has(id) ? `${own.get(id)} set for this chat` : undefined
                                        }
                                        onClick={() => choose(id)}
                                    >
                                        <Icon name={icon} size={15} />
                                        <span>{title}</span>
                                        {here && own.has(id) && (
                                            <b
                                                className="own-count"
                                                aria-hidden="true"
                                                title={`${own.get(id)} set for this chat`}
                                            >
                                                {own.get(id)}
                                            </b>
                                        )}
                                    </button>
                                    {!found &&
                                        (name === "Plugins" || current === id) &&
                                        parts?.map((part) => (
                                            <button
                                                key={part}
                                                type="button"
                                                className="sub"
                                                onClick={() => {
                                                    wanted.current = held.current = null;
                                                    setCurrent(id);
                                                    goTo(`${id}/${part}`, look.motion);
                                                }}
                                            >
                                                {part}
                                            </button>
                                        ))}
                                </Fragment>
                            ))}
                        </div>
                    ))}
                </div>
                <small>Changes are saved as you make them.</small>
            </nav>
            {page}
            <div className="window-tools">
                {onDock && <IconButton icon="panel" label="Move to the sidebar, beside the chat" onClick={onDock} />}
                <IconButton
                    className="resize"
                    icon={full ? "shrink" : "expand"}
                    label={full ? "Make the window smaller" : "Full screen"}
                    onClick={resize}
                />
                <IconButton icon="close" label="Close" onClick={onClose} />
            </div>
        </dialog>
    );
}
