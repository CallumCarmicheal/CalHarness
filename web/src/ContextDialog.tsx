import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "./api";
import { short, tone } from "./ContextBreakdown";
import { Icon } from "./icons";
import type { ChatContext, Model, SentMessage, SentPart } from "./types";
import { CopyButton, Dialog, Switch } from "./ui";

const count = (n: number) => n.toLocaleString();

const share = (n: number, of: number) => {
    const p = (n / (of || 1)) * 100;

    return p > 0 && p < 0.1 ? "<0.1%" : `${p.toFixed(1)}%`;
};

/** One part of the request, in the order it is sent. */
interface Piece {
    name: string;
    group: string;
    fixed: boolean;
    tokens: number;
    preview: string;
    body: ReactNode;
    raw: string;
}

const GROUPS: Record<string, string> = {
    user: "Your system prompt",
    openui: "Visual instructions",
    notes: "Notes from tool servers",
    catalogue: "Tools",
    plugins: "Plugins"
};

const ROLES: Record<string, [name: string, group: string]> = {
    user: ["You", "Your messages"],
    assistant: ["Reply", "Replies"],
    tool: ["Tool result", "Tool calls and results"]
};

const CONTEXT = /<context>\n([\s\S]*?)\n<\/context>\s*/g;

const pretty = (json: string) => {
    try {
        return JSON.stringify(JSON.parse(json), null, 2);
    } catch {
        return json;
    }
};

/** Text with the blocks that CalHarness added set apart. */
function Sent({ text }: { text: string }) {
    const parts = text.split(CONTEXT); // Every second one is what was inside a block.

    return parts.map((part, i) =>
        i % 2 ? (
            <aside key={i}>
                <small>Added by CalHarness</small>
                <pre>{part}</pre>
            </aside>
        ) : (
            part.trim() && <pre key={i}>{part}</pre>
        )
    );
}

/** What CalHarness put in front of a message, by its first words. */
const kindOf = (text: string): [name: string, group: string] =>
    /^The first \d+ messages of this chat were replaced by notes/.test(text)
        ? ["Compaction notes", "Compaction"]
        : /^(The user pinned the following|Message \d+, pinned\.|From message \d+, kept whole)/.test(text)
          ? ["Pinned messages", "Pinned messages"]
          : ["Added by CalHarness", "System"];

/** A message of the user, with each block that CalHarness added as a part of its own. */
function userPieces(m: SentMessage, tools: Map<string, string>): Piece[] {
    const parts: SentPart[] = typeof m.content === "string" ? [{ type: "text", text: m.content }] : m.content;
    const added: string[] = [];

    const rest = parts
        .map((p) =>
            p.type === "text"
                ? {
                      ...p,
                      text: p.text.replace(CONTEXT, (_, inner: string) => {
                          added.push(inner);
                          return "";
                      })
                  }
                : p
        )
        .filter((p) => p.type !== "text" || p.text.trim());

    if (!added.length) {
        return [messagePiece(m, tools)];
    }

    // Pictures are worth 1000 tokens for the server, about 4000 letters.
    const size = (p: SentPart) => (p.type === "text" ? p.text.length : 4000);
    const all = added.reduce((n, t) => n + t.length, 0) + rest.reduce((n, p) => n + size(p), 0) || 1;

    const pieces = added.map((text): Piece => {
        const [name, group] = kindOf(text);

        return {
            name,
            group,
            fixed: false,
            tokens: Math.round((m.tokens * text.length) / all),
            preview: text.slice(0, 160),
            body: <pre>{text}</pre>,
            raw: `<context>\n${text}\n</context>`
        };
    });

    const tokens = Math.max(0, m.tokens - pieces.reduce((n, p) => n + p.tokens, 0));

    return rest.length ? [...pieces, messagePiece({ ...m, content: rest, tokens }, tools)] : pieces;
}

function messagePiece(m: SentMessage, tools: Map<string, string>): Piece {
    const parts: SentPart[] = typeof m.content === "string" ? [{ type: "text", text: m.content }] : m.content;
    const text = parts.map((p) => (p.type === "text" ? p.text : "")).join("\n");
    const calls = m.tool_calls ?? [];
    const [role, group] = ROLES[m.role] ?? [m.role, "Replies"];
    const tool = m.tool_call_id && tools.get(m.tool_call_id);
    const { tokens, ...raw } = m;

    return {
        name: tool ? `Result of ${tool}` : role,
        group,
        fixed: false,
        tokens,
        raw: JSON.stringify(raw, null, 2),
        preview:
            text.replace(CONTEXT, "").trim().slice(0, 160) ||
            calls.map((c) => `Calls ${c.function.name}`).join(", ") ||
            (parts.some((p) => p.type !== "text") ? "Image" : "Added by CalHarness"),
        body: (
            <>
                {m.reasoning_content && (
                    <aside>
                        <small>Thought</small>
                        <pre>{m.reasoning_content}</pre>
                    </aside>
                )}
                {parts.map((p, i) =>
                    p.type === "text" ? (
                        <Sent key={i} text={p.text} />
                    ) : (
                        <img key={i} src={p.image_url.url} alt="Sent to the model" />
                    )
                )}
                {calls.map((c) => (
                    <aside key={c.id}>
                        <small>Calls {c.function.name}</small>
                        <pre>{pretty(c.function.arguments)}</pre>
                    </aside>
                ))}
            </>
        )
    };
}

function piecesOf(seen: ChatContext): Piece[] {
    const tools = new Map(
        seen.messages.flatMap((m) => (m.tool_calls ?? []).map((c) => [c.id, c.function.name] as const))
    );

    return [
        ...seen.sections.map((s): Piece => ({
            name: s.title,
            group: GROUPS[s.id] ?? "App instructions",
            fixed: true,
            tokens: s.tokens,
            preview: s.text.slice(0, 160),
            body: <pre>{s.text}</pre>,
            raw: s.text
        })),
        ...seen.tools.map(({ tokens, ...t }): Piece => ({
            name: t.function.name,
            group: "Tools",
            fixed: true,
            tokens,
            preview: t.function.description ?? "",
            raw: JSON.stringify(t, null, 2),
            body: (
                <>
                    {t.function.description && <pre>{t.function.description}</pre>}
                    <aside>
                        <small>Definition</small>
                        <pre>{JSON.stringify(t.function, null, 2)}</pre>
                    </aside>
                </>
            )
        })),
        ...seen.messages.flatMap((m) => (m.role === "user" ? userPieces(m, tools) : [messagePiece(m, tools)]))
    ];
}

/** The next request as a map: every part in the order it is sent, sized by its tokens, and word for word. */
export function ContextDialog({ chatId, models, onClose }: { chatId: string; models: Model[]; onClose: () => void }) {
    const [seen, setSeen] = useState<ChatContext | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [at, setAt] = useState(0);
    const [over, setOver] = useState<number | null>(null);
    const [only, setOnly] = useState<string | null>(null);
    const [query, setQuery] = useState("");
    const [exact, setExact] = useState(false);

    useEffect(() => {
        api<ChatContext>("GET", `/chats/${chatId}/context`).then(setSeen, (e: Error) => setError(e.message));
    }, [chatId]);

    const pieces = useMemo(() => (seen ? piecesOf(seen) : []), [seen]);

    // The newest message is what most people look for.
    useEffect(() => setAt(Math.max(0, pieces.length - 1)), [pieces]);

    const total = pieces.reduce((n, p) => n + p.tokens, 0);

    const groups = [...new Set(pieces.map((p) => p.group))].map((name) => ({
        name,
        tokens: pieces.reduce((n, p) => n + (p.group === name ? p.tokens : 0), 0)
    }));

    const words = query.toLowerCase().split(/\s+/).filter(Boolean);

    const shown = pieces
        .map((p, i) => ({ p, i }))
        .filter(
            ({ p }) => (!only || p.group === only) && words.every((w) => `${p.name} ${p.raw}`.toLowerCase().includes(w))
        );

    const visible = new Set(shown.map(({ i }) => i));
    const largest = Math.max(1, ...pieces.map((p) => p.tokens));
    const current = pieces[visible.has(at) ? at : (shown[0]?.i ?? -1)];
    const model = String(seen?.options.model ?? "");
    const length = seen?.context_length;
    const before = (n: number) => pieces.slice(0, n).reduce((sum, p) => sum + p.tokens, 0);

    return (
        <Dialog title="What the model sees" onClose={onClose} className="sees">
            {error && <p className="outcome error">{error}</p>}
            {seen && (
                <>
                    <div className="sees-top">
                        <p className="sum">
                            <strong>{count(total)}</strong> tokens{length ? <> of {count(length)}</> : ""}
                            <small>
                                {models.find((m) => m.id === model)?.name ?? (model || "Whichever model is loaded")}
                            </small>
                        </p>
                        <dl>
                            {length && (
                                <div>
                                    <dt>In use</dt>
                                    <dd>{share(total, length)}</dd>
                                </div>
                            )}
                            {length && (
                                <div>
                                    <dt>Free</dt>
                                    <dd>{short(Math.max(0, length - total - (seen.room ?? 0)))}</dd>
                                </div>
                            )}
                            {seen.room && (
                                <div>
                                    <dt>Kept for the reply</dt>
                                    <dd>{short(seen.room)}</dd>
                                </div>
                            )}
                            {seen.last_prompt_tokens && (
                                <div>
                                    <dt>Counted by the model server last time</dt>
                                    <dd>{count(seen.last_prompt_tokens)}</dd>
                                </div>
                            )}
                        </dl>
                    </div>
                    {length && (
                        <div
                            className="gauge"
                            role="img"
                            aria-label={`${share(total, length)} of the context is in use`}
                        >
                            <i style={{ flexGrow: total, background: "var(--accent)" }} />
                            <i className="free" style={{ flexGrow: Math.max(0, length - total - (seen.room ?? 0)) }} />
                            <i className="kept" style={{ flexGrow: seen.room ?? 0 }} />
                        </div>
                    )}
                    {seen.changed && (
                        <p className={`start ${seen.changed.length ? "changed" : ""}`}>
                            <Icon name={seen.changed.length ? "retry" : "check"} size={15} />
                            {seen.changed.length
                                ? `Changed since the last reply: ${seen.changed.join(", ")}. The model will read the whole chat again.`
                                : "The fixed start is the same as last time, so the model can reuse what it has already read."}
                        </p>
                    )}
                    {seen.left_out > 0 && (
                        <p className="start changed">
                            The {count(seen.left_out)} oldest messages no longer fit and are left out. They stay in the
                            chat.
                        </p>
                    )}

                    <div
                        className="map"
                        style={{ gap: pieces.length > 150 ? 0 : 2 }}
                        onPointerLeave={() => setOver(null)}
                    >
                        {pieces.map((p, i) => (
                            <button
                                key={i}
                                type="button"
                                tabIndex={-1}
                                aria-label={`${i + 1}. ${p.name}, ${count(p.tokens)} tokens`}
                                className={`${p === current ? "at" : ""} ${visible.has(i) ? "" : "dim"}`}
                                style={{ flexGrow: p.tokens, background: tone(p.group) }}
                                onPointerEnter={() => setOver(i)}
                                onClick={() => {
                                    setOnly(null);
                                    setQuery("");
                                    setAt(i);
                                    document.querySelector(`[data-piece="${i}"]`)?.scrollIntoView({ block: "nearest" });
                                }}
                            />
                        ))}
                        {over !== null && pieces[over] && (
                            <div
                                className="tip"
                                style={{
                                    left: `clamp(110px, ${((before(over) + pieces[over].tokens / 2) / (total || 1)) * 100}%, calc(100% - 110px))`
                                }}
                            >
                                <b>
                                    {over + 1}. {pieces[over].name}
                                </b>
                                <span>
                                    {count(pieces[over].tokens)} tokens · {share(pieces[over].tokens, total)}
                                </span>
                            </div>
                        )}
                    </div>
                    <div className="keys" role="group" aria-label="Show only one kind">
                        {groups.map((g) => (
                            <button
                                key={g.name}
                                type="button"
                                aria-pressed={only === g.name}
                                onClick={() => setOnly(only === g.name ? null : g.name)}
                            >
                                <i style={{ background: tone(g.name) }} />
                                {g.name}
                                <span>
                                    {short(g.tokens)} · {share(g.tokens, total)}
                                </span>
                            </button>
                        ))}
                    </div>

                    <div className="sees-body">
                        <div className="pieces">
                            <div className="search">
                                <Icon name="search" size={15} />
                                <input
                                    type="search"
                                    aria-label="Search the request"
                                    placeholder="Search in everything that is sent"
                                    value={query}
                                    onChange={(e) => setQuery(e.target.value)}
                                />
                            </div>
                            <div
                                onKeyDown={(e) => {
                                    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];

                                    if (!step) {
                                        return;
                                    }

                                    e.preventDefault();
                                    const next = shown[shown.findIndex(({ p }) => p === current) + step];

                                    if (next) {
                                        setAt(next.i);
                                        document.querySelector<HTMLElement>(`[data-piece="${next.i}"]`)?.focus();
                                    }
                                }}
                            >
                                {shown.map(({ p, i }, n) => (
                                    <div key={i}>
                                        {(n === 0 || shown[n - 1].p.fixed !== p.fixed) && (
                                            <h3>
                                                {p.fixed ? "Fixed start" : "The chat"}
                                                <small>
                                                    {p.fixed
                                                        ? "Sent first and kept the same, so it is read only once."
                                                        : "In the order it is sent. Which thoughts are sent again is a setting."}
                                                </small>
                                            </h3>
                                        )}
                                        <button
                                            type="button"
                                            data-piece={i}
                                            aria-current={p === current ? "true" : undefined}
                                            onClick={() => setAt(i)}
                                        >
                                            <i style={{ background: tone(p.group) }} />
                                            <b>{p.name}</b>
                                            <span>{count(p.tokens)}</span>
                                            <small>{p.preview}</small>
                                            <em
                                                style={{
                                                    width: `${(p.tokens / largest) * 100}%`,
                                                    background: tone(p.group)
                                                }}
                                            />
                                        </button>
                                    </div>
                                ))}
                                {!shown.length && <p className="hint">Nothing that is sent matches this.</p>}
                            </div>
                        </div>
                        {current && (
                            <section className="piece" aria-label={current.name}>
                                <header>
                                    <i style={{ background: tone(current.group) }} />
                                    <h3>{current.name}</h3>
                                    <span>
                                        {count(current.tokens)} tokens · {share(current.tokens, total)}
                                    </span>
                                    <Switch label="Exactly as sent" checked={exact} onChange={setExact} />
                                    <CopyButton text={() => current.raw} label="Copy this part" />
                                </header>
                                <div key={`${at}${exact}`} tabIndex={0}>
                                    {exact ? <pre className="code">{current.raw}</pre> : current.body}
                                </div>
                            </section>
                        )}
                    </div>
                    <footer>
                        <small>Sizes are estimates, corrected by what the model server counted last.</small>
                        <span>
                            Copy the whole request
                            <CopyButton
                                label="Copy the whole request"
                                text={() =>
                                    JSON.stringify(
                                        {
                                            ...seen.options,
                                            system: seen.sections.map((s) => s.text).join("\n\n"),
                                            messages: seen.messages.map(({ tokens: _, ...m }) => m),
                                            tools: seen.tools.map(({ tokens: _, ...t }) => t)
                                        },
                                        null,
                                        2
                                    )
                                }
                            />
                        </span>
                    </footer>
                </>
            )}
        </Dialog>
    );
}
