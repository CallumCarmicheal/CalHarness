import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { find, forMode, MODES, split, type Command, type Mode } from "./commands";
import { Icon } from "./icons";
import { SETTING_NAMES } from "./SettingsDialog";
import type { Chat, SearchHit, Server, ServerList } from "./types";

const RECENT = "palette-recent";

function readRecent(): string[] {
    try {
        const saved = JSON.parse(localStorage.getItem(RECENT) ?? "[]");

        return Array.isArray(saved) ? saved.filter((id) => typeof id === "string") : [];
    } catch {
        return [];
    }
}

interface Setting {
    section: string;
    title: string;
    label: string;
}

/** The names of all settings, read from the settings themselves, so a new one is found without extra work. */
function settingsIn(root: HTMLElement): Setting[] {
    return [...root.querySelectorAll<HTMLElement>("[data-section]")].flatMap((section) => {
        const title = section.querySelector("h3")!.textContent!;

        const labels = [...section.querySelectorAll(SETTING_NAMES)]
            .map((el) => el.firstChild?.textContent?.trim() ?? "")
            .filter(Boolean);

        return [...new Set(labels)].map((label) => ({ section: section.dataset.section!, title, label }));
    });
}

interface Step {
    title: string;
    list?: Command[];
    ask?: Command["ask"];
}

/** One box to find and do anything, like in VS Code: Ctrl+P for everything, Ctrl+Space for commands. The first character says what is searched. */
export function Palette({
    start,
    commands,
    chats,
    selected,
    settings,
    chat,
    onChat,
    onSetting,
    onOpenChat,
    onError,
    onClose
}: {
    start: string;
    commands: Command[];
    chats: Chat[];
    /** Text that was marked on the page, for commands that need one. */
    selected: string;
    /** The settings, drawn once out of sight to read their names. */
    settings: ReactNode;
    /** The open chat, for the tools it uses. */
    chat: Chat | null;
    onChat: (changes: Partial<Chat>) => void;
    onSetting: (section: string, label: string) => void;
    onOpenChat: (chat: string, message?: string) => void;
    onError: (error: unknown) => void;
    onClose: () => void;
}) {
    const dialog = useRef<HTMLDialogElement>(null);
    const box = useRef<HTMLInputElement>(null);
    const hidden = useRef<HTMLDivElement>(null);

    const [query, setQuery] = useState<string>(start);
    const [steps, setSteps] = useState<Step[]>([]);
    const [at, setAt] = useState(0);
    const [known, setKnown] = useState<Setting[] | null>(null);
    const [reading, setReading] = useState(false);
    const [servers, setServers] = useState<Server[]>([]);
    const [hits, setHits] = useState<SearchHit[]>([]);
    const [recent] = useState(readRecent);
    const step = steps.at(-1);
    const [mode, text] = step ? (["", query] as const) : split(query);

    useEffect(() => {
        setQuery(start);
        setSteps([]);
        setAt(0);
    }, [start]);

    useEffect(() => {
        dialog.current!.showModal();
        box.current!.focus();

        api<ServerList>("GET", "/servers").then(
            (list) => setServers(list.servers),
            () => {}
        );

        const timer = setTimeout(() => setReading(true), 30); // The box is there first.
        const el = dialog.current!;

        return () => {
            clearTimeout(timer);
            el.close();
        };
    }, []);

    useLayoutEffect(() => {
        if (reading && hidden.current && !known) {
            setKnown(settingsIn(hidden.current));
        }
    }, [reading, known]);

    useEffect(() => {
        const q = text.trim();

        setHits([]);

        if (steps.length || mode !== "#" || q.length < 2) {
            return;
        }

        let current = true;

        const timer = setTimeout(() => {
            api<SearchHit[]>("GET", `/search?q=${encodeURIComponent(q)}`).then(
                (found) => {
                    if (current) {
                        setHits(found);
                    }
                },
                () => {}
            );
        }, 150);

        return () => {
            current = false;
            clearTimeout(timer);
        };
    }, [text, mode, steps.length]);

    const all = useMemo<Command[]>(() => {
        const call = (method: string, path: string, body: object) => void api(method, path, body).catch(onError);
        const active = chat?.servers ?? servers.filter((s) => s.by_default).map((s) => s.id);

        return [
            ...commands,
            ...servers.flatMap((s): Command[] => [
                ...(chat
                    ? [
                          {
                              id: `chat-server ${s.id}`,
                              group: "Tools",
                              title: `${s.title} in this chat`,
                              icon: "tools" as const,
                              on: active.includes(s.id),
                              words: "mcp server",
                              quiet: true,
                              off: s.enabled ? undefined : "It is turned off",
                              run: () =>
                                  onChat({
                                      servers: active.includes(s.id)
                                          ? active.filter((id) => id !== s.id)
                                          : [...active, s.id]
                                  })
                          }
                      ]
                    : []),
                {
                    id: `server ${s.id}`,
                    group: "Tools",
                    title: `${s.title}, all chats`,
                    icon: "tools",
                    on: s.enabled,
                    words: "mcp server turn",
                    quiet: true,
                    run: () => call("PATCH", `/servers/${encodeURIComponent(s.id)}`, { enabled: !s.enabled })
                },
                ...s.tools.map((t): Command => ({
                    id: `tool ${s.id} ${t.name}`,
                    group: "Tools",
                    title: t.name,
                    hint: s.title,
                    icon: "tools",
                    on: t.policy !== "deny",
                    words: `tool ${t.description.slice(0, 120)}`,
                    quiet: true,
                    run: () =>
                        call("PUT", "/permissions", {
                            server: s.id,
                            tools: [t.name],
                            policy: t.policy === "deny" ? "on" : "deny"
                        })
                }))
            ]),
            ...(known ?? []).map((s): Command => ({
                id: `setting ${s.section} ${s.label}`,
                group: "Settings",
                title: s.label,
                hint: s.title,
                icon: "gear",
                quiet: true,
                run: () => onSetting(s.section, s.label)
            })),
            ...chats.map((c, i): Command => ({
                id: `chat ${c.id}`,
                group: "Chats",
                title: c.title,
                icon: "chats",
                quiet: i >= 6,
                run: () => onOpenChat(c.id)
            }))
        ];
    }, [commands, servers, known, chats, chat]);

    const groups = useMemo(() => {
        if (step?.ask) {
            return [];
        }

        if (step) {
            return find(
                step.list!.map((c) => ({ ...c, quiet: false })),
                query,
                [],
                400
            );
        }

        if (mode === "?") {
            return [
                {
                    name: "Type one of these first",
                    items: (Object.keys(MODES) as Mode[])
                        .filter((m) => m !== "?")
                        .map((m): Command => ({
                            id: `mode ${m}`,
                            group: "",
                            title: MODES[m],
                            keys: m || "nothing",
                            hint: m === ">" ? "Ctrl+Space or F1" : m ? "" : "Ctrl+P"
                        }))
                }
            ];
        }

        const found = find(forMode(all, mode), text, !mode || mode === ">" ? recent : [], !mode ? 7 : 200);

        const said = hits
            .flatMap((h) =>
                h.messages
                    .filter(() => h.chat_id !== chat?.id)
                    .slice(0, 3)
                    .map((m): Command => ({
                        id: `hit ${m.id}`,
                        group: "In chats",
                        title: m.snippet,
                        hint: h.title,
                        icon: "text",
                        run: () => onOpenChat(h.chat_id, m.id)
                    }))
            )
            .slice(0, 40);

        if (!mode && text.trim().length > 1) {
            found.push({
                name: "Messages",
                items: [
                    {
                        id: "mode-messages",
                        group: "",
                        title: `Search messages for “${text.trim()}”`,
                        icon: "search",
                        keys: "#"
                    }
                ]
            });
        }

        return said.length ? [...found, { name: chat ? "In other chats" : "In chats", items: said }] : found;
    }, [all, hits, query, step, mode]);

    const flat = groups.flatMap((g) => g.items);
    const chosen = flat[Math.min(at, flat.length - 1)];

    useEffect(() => {
        document.getElementById("palette-at")?.scrollIntoView({ block: "nearest" });
    }, [chosen]);

    const enter = (next: Step) => {
        setSteps([...steps, next]);
        setQuery(next.ask ? selected : "");
        setAt(0);
        box.current!.focus();
        requestAnimationFrame(() => box.current?.select());
    };

    const back = () => {
        setSteps(steps.slice(0, -1));
        setQuery(steps.length > 1 ? "" : start);
        setAt(0);
    };

    const pick = (c: Command | undefined) => {
        if (!c || c.off) {
            return;
        }

        if (c.id === "mode-messages") {
            setQuery(`#${text.trim()}`);
            setAt(0);
            return box.current!.focus();
        }

        if (c.id.startsWith("mode ")) {
            setQuery(c.id.slice(5));
            setAt(0);
            return box.current!.focus();
        }

        if (!/^(hit|chat|message) /.test(c.id) && !steps.length) {
            localStorage.setItem(RECENT, JSON.stringify([c.id, ...recent.filter((id) => id !== c.id)].slice(0, 12)));
        }

        if (c.list) {
            return enter({ title: c.title.replace(/…$/, ""), list: c.list() });
        }

        if (c.ask) {
            return enter({ title: c.title, ask: c.ask });
        }

        onClose();
        c.run?.();
    };

    const onKey = (e: React.KeyboardEvent) => {
        if (e.nativeEvent.isComposing) {
            return;
        }

        const move = { ArrowDown: 1, ArrowUp: -1, PageDown: 8, PageUp: -8 }[e.key];

        if (move && flat.length) {
            const next = Math.min(at, flat.length - 1) + move;

            setAt(
                Math.abs(move) === 1 ? (next + flat.length) % flat.length : Math.max(0, Math.min(flat.length - 1, next))
            );
        } else if (e.key === "Enter") {
            if (step?.ask) {
                if (query.trim()) {
                    onClose();
                    step.ask.run(query.trim());
                }
            } else {
                pick(chosen);
            }
        } else if (e.key === "Escape") {
            if (steps.length) {
                back();
            } else {
                onClose();
            }
        } else if (e.key === "Backspace" && !query && steps.length) {
            back();
        } else {
            return;
        }

        e.preventDefault();
        e.stopPropagation();
    };

    return (
        <dialog
            ref={dialog}
            className="palette"
            aria-label="Command palette"
            onCancel={(e) => {
                e.preventDefault();
                onClose();
            }}
            onMouseDown={(e) => e.target === e.currentTarget && onClose()}
        >
            <div className="palette-box">
                <div className="palette-head">
                    {steps.length ? (
                        <button type="button" className="step" title="Back (Esc)" onClick={back}>
                            <Icon name="left" size={14} />
                            {step!.title}
                        </button>
                    ) : (
                        <Icon name="search" size={16} />
                    )}
                    <input
                        ref={box}
                        value={query}
                        spellCheck={false}
                        role="combobox"
                        aria-label={step?.ask ? step.title : step ? step.title : "Find anything"}
                        aria-expanded={flat.length > 0}
                        aria-controls="palette-list"
                        aria-autocomplete="list"
                        aria-activedescendant={chosen ? "palette-at" : undefined}
                        placeholder={
                            step?.ask?.placeholder ?? (steps.length ? "" : "Find a chat, command, tool or setting")
                        }
                        onChange={(e) => {
                            setQuery(e.target.value);
                            setAt(0);
                        }}
                        onKeyDown={onKey}
                    />
                </div>
                <div className="palette-list" id="palette-list" role="listbox" aria-label="Commands">
                    {groups.map((g) => (
                        <div key={g.name} role="group" aria-label={g.name}>
                            {!step && <h3>{g.name}</h3>}
                            {g.items.map((c) => (
                                <div
                                    key={c.id}
                                    id={c === chosen ? "palette-at" : undefined}
                                    role="option"
                                    aria-selected={c === chosen}
                                    aria-disabled={!!c.off}
                                    onPointerMove={() => c !== chosen && setAt(flat.indexOf(c))}
                                    onClick={() => pick(c)}
                                >
                                    {c.icon && <Icon name={c.icon} size={15} />}
                                    <span>{c.title}</span>
                                    <small>{c.off ?? c.hint}</small>
                                    {c.on !== undefined && <em className={c.on ? "on" : ""}>{c.on ? "On" : "Off"}</em>}
                                    {c.keys && <kbd>{c.keys}</kbd>}
                                </div>
                            ))}
                        </div>
                    ))}
                </div>
                {step?.ask ? (
                    <p className="hint">Enter starts it. Esc goes back.</p>
                ) : (
                    !flat.length && (
                        <p className="hint" role="status">
                            Nothing matches.
                        </p>
                    )
                )}
                {!step && !!flat.length && (
                    <p className="palette-foot">
                        <kbd>&gt;</kbd> commands <kbd>@</kbd> chats <kbd>#</kbd> messages <kbd>!</kbd> tools{" "}
                        <kbd>:</kbd> settings <kbd>?</kbd> help
                    </p>
                )}
            </div>
            {reading && !known && (
                <div hidden ref={hidden}>
                    {settings}
                </div>
            )}
        </dialog>
    );
}
