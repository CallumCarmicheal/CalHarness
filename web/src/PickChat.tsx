import { useEffect, useMemo, useState } from "react";
import {
    chatsOf,
    partKey,
    picturesIn,
    shownIn,
    without,
    type FileChat,
    type FileMessage,
    type OneChat,
    type Pictures
} from "./chatFile";
import { Icon } from "./icons";

interface Item {
    key: string;
    kind: "thought" | "tool";
    name: string;
    text: string;
    /** In one line, while it is folded. */
    short: string;
}

interface Row {
    message: FileMessage;
    other: boolean;
    text: string;
    items: Item[];
    plain: number;
}

function rowsOf(chat: OneChat): Row[] {
    const shown = shownIn(chat);

    return chat.messages.map((message) => {
        const items: Item[] = [];
        const texts: string[] = [];

        let plain = 0;

        message.parts.forEach((p, i) => {
            const key = partKey(message.id, i);

            if (p.type === "reasoning") {
                items.push({
                    key,
                    kind: "thought",
                    name: "Thought",
                    text: p.text ?? "",
                    short: (p.text ?? "").slice(0, 1600).replace(/\s+/g, " ")
                });
            } else if (p.type === "tool") {
                items.push({
                    key,
                    kind: "tool",
                    name: p.tool ?? p.name ?? "Tool",
                    text: `${JSON.stringify(p.input ?? p.args ?? {}, null, 1)}\n\n${p.result ?? ""}`,
                    short: `${JSON.stringify(p.input ?? p.args ?? {}).slice(0, 400)} → ${(p.result ?? "nothing").slice(0, 400).replace(/\s+/g, " ")}`
                });
            } else if (p.type !== "context") {
                plain++;
                texts.push(p.type === "text" ? (p.text ?? "") : `[${p.name ?? p.type}]`);
            }
        });

        return { message, other: !shown.has(message.id), text: texts.join("\n").trim(), items, plain };
    });
}

const COUNT: Record<string, string> = { thought: "Thoughts", tool: "Tool calls", other: "Other versions" };

export const megabytes = (bytes: number) =>
    bytes < 100_000
        ? `${Math.max(1, Math.round(bytes / 1000))} KB`
        : `${(bytes / 1e6).toFixed(bytes < 1e7 ? 1 : 0)} MB`;

function Tick({
    label,
    note,
    keys,
    left,
    onChange
}: {
    label: string;
    note?: string;
    keys: string[];
    left: ReadonlySet<string>;
    onChange: (on: boolean) => void;
}) {
    const on = keys.filter((k) => !left.has(k)).length;

    return (
        <label>
            <input
                type="checkbox"
                checked={on === keys.length}
                ref={(el) => {
                    if (el) {
                        el.indeterminate = on > 0 && on < keys.length;
                    }
                }}
                onChange={(e) => onChange(e.target.checked)}
            />
            {label}{" "}
            <small>
                {on === keys.length ? on : `${on} of ${keys.length}`}
                {note}
            </small>
        </label>
    );
}

function Thumb({ name, blob }: { name: string; blob?: Blob }) {
    const [src, setSrc] = useState(blob ? "" : `/api/media/${name}`);

    useEffect(() => {
        if (!blob) {
            return;
        }

        const url = URL.createObjectURL(blob);

        setSrc(url);
        return () => URL.revokeObjectURL(url);
    }, [blob]);

    return src ? <img src={src} alt="" loading="lazy" decoding="async" /> : <span />;
}

/** One chat with everything in it, to tick what should come along: messages, thoughts and tool calls, sub-agents, and pictures. */
export function PickChat({
    chat,
    pictures,
    missing = [],
    left,
    title,
    onLeft,
    onTitle
}: {
    chat: FileChat;
    pictures: Pictures;
    missing?: string[];
    left: ReadonlySet<string>;
    title?: string;
    onLeft: (left: ReadonlySet<string>) => void;
    onTitle?: (title: string) => void;
}) {
    const [open, setOpen] = useState<string | null>(null);
    const [at, setAt] = useState(0);
    const chats = useMemo(() => chatsOf(chat).map((c) => ({ ...c, rows: rowsOf(c) })), [chat]);

    const set = (keys: string[], on: boolean) => {
        const next = new Set(left);

        for (const key of keys) {
            if (on) {
                next.delete(key);
            } else {
                next.add(key);
            }
        }

        onLeft(next);
    };

    const here = chats[Math.min(at, chats.length - 1)];
    const away = at > 0 && left.has(here.id!);

    const every = chats.filter((c, i) => !i || !left.has(c.id!)).flatMap((c) => c.rows);

    const groups = {
        thought: every.flatMap((r) => r.items.filter((i) => i.kind === "thought").map((i) => i.key)),
        tool: every.flatMap((r) => r.items.filter((i) => i.kind === "tool").map((i) => i.key)),
        other: every.filter((r) => r.other).map((r) => r.message.id)
    };

    const all = every.map((r) => r.message.id);

    const { count, media } = useMemo(() => {
        const less = without(chat, left);

        return {
            count: chatsOf(less).reduce((n, c) => n + c.messages.length, 0),
            media: picturesIn(less).filter((p) => p.name in pictures)
        };
    }, [chat, left, pictures]);

    const names = media.map((p) => p.name);
    const size = media.reduce((n, p) => n + (left.has(p.name) ? 0 : pictures[p.name].size), 0);

    const more = (key: string, text: string, name: string, short = text.slice(0, 1600).replace(/\n\s*\n/g, "\n")) => (
        <button
            type="button"
            className="pick-text"
            aria-expanded={open === key}
            aria-label={`${name}, show all of it`}
            disabled={!text}
            onClick={() => setOpen(open === key ? null : key)}
        >
            {open === key ? text : short || "Empty"}
        </button>
    );

    return (
        <div className="picker">
            {onTitle && (
                <label className="pick-title">
                    Title
                    <input value={title} onChange={(e) => onTitle(e.target.value)} />
                </label>
            )}
            {!!missing.length && <p className="hint">Not everything could be read: {missing.join(", ")}.</p>}
            {chats.length > 1 && (
                <ul className="pick-chats" aria-label="Chats in it">
                    {chats.map((c, i) => (
                        <li key={c.id ?? i} className={i && left.has(c.id!) ? "off" : ""}>
                            {i > 0 && (
                                <input
                                    type="checkbox"
                                    aria-label={`Sub-agent ${c.chat.title ?? i}`}
                                    checked={!left.has(c.id!)}
                                    onChange={(e) => set([c.id!], e.target.checked)}
                                />
                            )}
                            <button type="button" aria-pressed={c === here} onClick={() => setAt(i)}>
                                <Icon name={i ? "robot" : "chats"} size={14} />
                                <span>{i ? c.chat.title || "Sub-agent" : "The chat"}</span>
                            </button>
                        </li>
                    ))}
                    <li>
                        <button
                            type="button"
                            className="link"
                            onClick={() => {
                                const ids = chats.slice(1).map((c) => c.id!);

                                set(
                                    ids,
                                    ids.every((id) => left.has(id))
                                );
                            }}
                        >
                            {chats.slice(1).every((c) => left.has(c.id!))
                                ? "With all sub-agents"
                                : "Without sub-agents"}
                        </button>
                    </li>
                </ul>
            )}
            <div className="pick-groups">
                {Object.entries(groups)
                    .filter(([, keys]) => keys.length)
                    .map(([name, keys]) => (
                        <Tick key={name} label={COUNT[name]} keys={keys} left={left} onChange={(on) => set(keys, on)} />
                    ))}
                <span role="status">
                    {count} of {chats.reduce((n, c) => n + c.rows.length, 0)} messages
                </span>
                <button type="button" onClick={() => set(all, !count)}>
                    {count ? "Untick all" : "Tick all"}
                </button>
            </div>
            <div className={`pick-panes ${media.length ? "two" : ""}`}>
                <ul className="pick-list" aria-label="Messages">
                    {here.rows.map((r, i) => {
                        const id = r.message.id;
                        const who = r.message.role === "user" ? "You" : "Reply";
                        const off = away || left.has(id);

                        return (
                            <li key={id} className={off ? "off" : ""}>
                                <div className="pick-row">
                                    <input
                                        type="checkbox"
                                        aria-label={`${who}, message ${i + 1}`}
                                        disabled={away}
                                        checked={!off}
                                        onChange={(e) => set([id], e.target.checked)}
                                    />
                                    <b>
                                        {who}
                                        {r.other && <small>Other version</small>}
                                    </b>
                                    {r.plain || !r.items.length ? (
                                        more(id, r.text, who)
                                    ) : (
                                        <span className="pick-text">
                                            Only {r.items.length === 1 ? "a step" : "steps"}
                                        </span>
                                    )}
                                </div>
                                {r.items.map((item) => (
                                    <div key={item.key} className={`pick-row step ${left.has(item.key) ? "off" : ""}`}>
                                        <input
                                            type="checkbox"
                                            aria-label={`${item.name}, message ${i + 1}`}
                                            disabled={off}
                                            checked={!off && !left.has(item.key)}
                                            onChange={(e) => set([item.key], e.target.checked)}
                                        />
                                        <b>
                                            <Icon name={item.kind === "tool" ? "tools" : "bulb"} size={13} />
                                            {item.name}
                                        </b>
                                        {more(item.key, item.text, item.name, item.short)}
                                    </div>
                                ))}
                            </li>
                        );
                    })}
                </ul>
                {!!media.length && (
                    <section className="pick-media" aria-label="Pictures">
                        <div className="pick-groups">
                            <Tick
                                label="Pictures"
                                note={`, ${megabytes(size)}`}
                                keys={names}
                                left={left}
                                onChange={(on) => set(names, on)}
                            />
                        </div>
                        <ul>
                            {media.map((p) => (
                                <li key={p.name} className={left.has(p.name) ? "off" : ""}>
                                    <label title={p.title}>
                                        <Thumb name={p.name} blob={pictures[p.name].blob} />
                                        <input
                                            type="checkbox"
                                            checked={!left.has(p.name)}
                                            onChange={(e) => set([p.name], e.target.checked)}
                                            aria-label={`Picture ${p.title}`}
                                        />
                                        <b>{p.title}</b>
                                        <small>
                                            {p.kind}, {megabytes(pictures[p.name].size)}
                                        </small>
                                    </label>
                                </li>
                            ))}
                        </ul>
                    </section>
                )}
            </div>
        </div>
    );
}
