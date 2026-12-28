import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Diff } from "./Diff";
import { mergeRequest, nameOf, type How, type OwnText, type OwnTextsOf, type Wanted } from "./telling";
import { Icon } from "./icons";
import { AsideView } from "./AsideView";
import type { Appearance } from "./appearance";
import type { MessageActions } from "./MessageView";
import { Suggestions } from "./Suggestions";
import { ModelPicker } from "./ModelPicker";
import type { Chat, Model, Plugin } from "./types";
import type { ChatState } from "./useChat";
import { Choice, IconButton } from "./ui";

const HOW: Record<How, string> = {
    "": "As it is",
    before: "Something before",
    after: "Something after",
    replace: "My own text"
};

const MARK: Record<How, string> = { "": "", before: "Something before", after: "Something after", replace: "Replaced" };

interface Draft {
    how: How;
    text: string;
}

type Drafts = Record<string, Draft>;

/** What was typed and not saved, by source. It is here again when the window is, until the page is loaded anew. */
const unsaved = new Map<string, Drafts>();
/** The chat beside the texts of each source. */
const chats = new Map<string, string>();
const same = (a: Draft, b: Draft) => a.how === b.how && (a.how === "" || a.text === b.text);

function One({
    of,
    text: t,
    draft,
    setDraft,
    onSaved,
    onMerge
}: {
    of: OwnTextsOf;
    text: OwnText;
    draft: Draft;
    setDraft: (next: Draft) => void;
    /** Its draft is done with. */
    onSaved: (all: OwnTextsOf) => void;
    onMerge: (request: string) => void;
}) {
    const [diff, setDiff] = useState<string | null>(null);
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const changed = !same(draft, t);

    useEffect(() => setDiff(null), [draft.how, draft.text]);

    const put = (body: object) => {
        setBusy(true);

        api<OwnTextsOf>("PUT", `/texts/${encodeURIComponent(of.source)}`, { key: t.key, ...body })
            .then(
                (all) => {
                    setError("");
                    onSaved(all);
                },
                (e: Error) => setError(e.message)
            )
            .finally(() => setBusy(false));
    };

    const compare = () =>
        void api<{ changes: string }>("POST", `/texts/${encodeURIComponent(of.source)}`, { key: t.key, ...draft }).then(
            (r) => {
                setDiff(r.changes);
                setError("");
            },
            (e: Error) => setError(e.message)
        );

    // The original is there to start from, instead of an empty box.
    const pick = (how: How) =>
        setDraft({
            how,
            text:
                how === "replace" && !draft.text.trim()
                    ? (t.original ?? "")
                    : how !== "replace" && draft.text === t.original
                      ? ""
                      : draft.text
        });

    if (t.original === null) {
        return (
            <div className="own-text-body">
                <p className="hint">
                    {of.kind === "plugin" ? "The plugin" : "The server"} has no such text now, so yours is not used. It
                    counts again if the text comes back.
                </p>
                <pre className="own-text-shown" tabIndex={0}>
                    {t.text}
                </pre>
                <div className="look-buttons">
                    <button type="button" disabled={busy} onClick={() => put({ how: "" })}>
                        Remove mine
                    </button>
                </div>
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
            </div>
        );
    }

    return (
        <div className="own-text-body">
            {t.changes !== undefined && (
                <section className="own-text-news" aria-label="The original has changed">
                    <h4>
                        <Icon name="warning" size={15} />
                        The original has changed since you wrote yours
                    </h4>
                    <Diff text={t.changes} />
                    <p className="hint">
                        {t.how !== "replace"
                            ? "Yours still stands around the new original."
                            : t.merged != null
                              ? "Your changes and the new ones are in different places, so they can be put together."
                              : "Both changed the same places, so somebody has to decide. Yours is used until then."}
                    </p>
                    <div className="look-buttons">
                        {t.how === "replace" && t.merged != null && (
                            <button type="button" onClick={() => setDraft({ how: "replace", text: t.merged! })}>
                                Merge
                            </button>
                        )}
                        {t.how === "replace" && (
                            <button type="button" onClick={() => onMerge(mergeRequest(of, t))}>
                                Merge in a chat
                            </button>
                        )}
                        {t.how === "replace" && (
                            <button type="button" disabled={busy} onClick={() => put({ how: "" })}>
                                Take the new original
                            </button>
                        )}
                        <button type="button" disabled={busy} onClick={() => put({ seen: true })}>
                            {t.how === "replace" ? "Leave mine" : "Seen"}
                        </button>
                    </div>
                </section>
            )}
            <Choice label="How" options={HOW} value={draft.how} onChange={pick} />
            {draft.how !== "" && (
                <textarea
                    aria-label="Your text"
                    rows={draft.how === "replace" ? 14 : 4}
                    value={draft.text}
                    onChange={(e) => setDraft({ ...draft, text: e.target.value })}
                />
            )}
            {draft.how !== "replace" && (
                <>
                    <b className="own-text-title">The original</b>
                    <pre className="own-text-shown" tabIndex={0}>
                        {t.original || "Empty"}
                    </pre>
                </>
            )}
            {diff !== null && <Diff text={diff} />}
            {changed && (
                <p className="hint">
                    Saving changes the start of what the model reads, so each chat is read again once.
                </p>
            )}
            <div className="look-buttons">
                <button
                    type="button"
                    className="primary"
                    disabled={!changed || busy || (draft.how !== "" && !draft.text.trim())}
                    onClick={() => put(draft)}
                >
                    Save
                </button>
                {changed && (
                    <button type="button" onClick={() => setDraft(t)}>
                        Discard
                    </button>
                )}
                {(draft.how === "replace" || changed) && (
                    <button type="button" onClick={compare}>
                        Compare with the original
                    </button>
                )}
            </div>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            {t.earlier.length > 0 && (
                <details className="own-text-earlier">
                    <summary>Earlier versions of yours ({t.earlier.length})</summary>
                    <ul>
                        {t.earlier.map((e, i) => (
                            <li key={i}>
                                <span>
                                    <small>
                                        {new Date(e.at).toLocaleString()} · {MARK[e.how]}
                                    </small>
                                    <span className="own-text-start">{e.text.slice(0, 160)}</span>
                                </span>
                                <button type="button" onClick={() => setDraft({ how: e.how, text: e.text })}>
                                    Bring back
                                </button>
                            </li>
                        ))}
                    </ul>
                </details>
            )}
        </div>
    );
}

/** What the chat beside the texts needs of the app. */
export interface Beside {
    base: MessageActions;
    look: Appearance;
    models: Model[];
    /** The model that would answer now. */
    model: string;
    /** Suggestions come by themselves. */
    suggest: boolean;
    workspace: string | null;
    onNotice: (text: string) => void;
}

/** The chat in which the model changes the drafts. It is not saved, and knows nothing but these texts. */
function DeskChat({
    of,
    changed,
    drafts,
    beside,
    onDrafts,
    onBusy
}: {
    of: OwnTextsOf;
    /** Something is other than the original. */
    changed: boolean;
    drafts: Drafts;
    beside: Beside;
    /** As the model has them now. */
    onDrafts: (next: Drafts) => void;
    onBusy: (busy: boolean) => void;
}) {
    const [chat, setChat] = useState(chats.get(of.source) ?? null);
    const [model, setModel] = useState(beside.model);
    const [running, setRunning] = useState(false);
    const [error, setError] = useState("");

    const [text, setText] = useState<{ text: string } | undefined>();

    /** What the server has, so that nothing is sent twice. */
    const there = useRef<string | null>(null);
    const seen = useRef(-1);
    const latest = useRef(drafts);

    latest.current = drafts;
    const desk = `/texts/${encodeURIComponent(of.source)}/desk?chat=`;

    const forget = () => {
        chats.delete(of.source);
        there.current = null;
        seen.current = -1;
        setChat(null);
        setRunning(false);
        onBusy(false);
    };

    const push = async (id: string) => {
        const now = JSON.stringify(latest.current);

        if (now === there.current) {
            return;
        }

        await api("POST", desk + id, { drafts: latest.current });
        there.current = now;
    };

    const pull = (id: string) =>
        api<{ drafts: Drafts }>("GET", desk + id).then((r) => {
            there.current = JSON.stringify(r.drafts);
            onDrafts(r.drafts);
        });

    // Each finished call may have changed something, and at the end everything has to be here.
    const heard = (state: ChatState | null) => {
        if (!state) {
            return;
        }

        const done = state.messages
            .flatMap((m) => m.parts)
            .filter(
                (p) => p.type === "tool" && p.server === "own_texts" && (p.status === "done" || p.status === "error")
            ).length;

        const now = !!state.running;

        const first = seen.current < 0;
        const ended = running && !now;

        if (now !== running) {
            setRunning(now);
            onBusy(now);
        }

        if (first ? now || there.current === null : done !== seen.current || ended) {
            void pull(state.chat.id).catch((e: Error) => setError(e.message));
        }

        seen.current = done;
    };

    // What the user typed goes there too, also for an answer that is written anew.
    useEffect(() => {
        if (!chat || running || there.current === null) {
            return;
        }

        const timer = setTimeout(() => void push(chat).catch(() => {}), 400);

        return () => clearTimeout(timer);
    }, [chat, running, drafts]);

    // The window closes before the last words went there.
    const leave = useRef(() => {});

    leave.current = () => {
        if (chat && !running && there.current !== null) {
            void push(chat).catch(() => {});
        }
    };

    useEffect(() => () => leave.current(), []);

    const send = async (said: string, context?: string, about?: unknown) => {
        try {
            setError("");
            let id = chat;

            if (!id) {
                id = (
                    await api<Chat>("POST", "/chats", {
                        temporary: true,
                        title: `Texts of ${of.name}`,
                        model: model || null,
                        ...(beside.workspace ? { workspace_id: beside.workspace } : {})
                    })
                ).id;

                chats.set(of.source, id);
                seen.current = 0;
            }

            await push(id);
            onBusy(true);
            setRunning(true);
            setChat(id);
            await api("POST", `/chats/${id}/send`, { text: said, context, about });
            return true;
        } catch (e) {
            setRunning(false);
            onBusy(false);
            setError((e as Error).message);
            return false;
        }
    };

    /** What the model thinks could be better, from what was changed so far. */
    const [better, setBetter] = useState<string[]>([]);
    const [thinking, setThinking] = useState(false);
    const asked = useRef(0);

    const improve = async () => {
        const mine = ++asked.current;
        const by = model || beside.model;

        if (!by) {
            return;
        }

        setThinking(true);

        try {
            const found = (
                await api<{ suggestions: string[] }>("POST", `/texts/${encodeURIComponent(of.source)}/improve`, {
                    drafts: latest.current,
                    model: by
                })
            ).suggestions;

            if (mine === asked.current) {
                setBetter(found);
            }
        } catch (e) {
            if (mine === asked.current) {
                setError((e as Error).message);
            }
        }

        if (mine === asked.current) {
            setThinking(false);
        }
    };

    // By itself when the page opens and after each answer, but not while somebody types.
    const answered = useRef(false);
    const ready = beside.models.some((m) => m.id === (model || beside.model) && m.loaded !== false);

    useEffect(() => {
        if (running) {
            answered.current = true;
            asked.current++;
            setBetter([]);
            setThinking(false);
            return;
        }

        if (!changed || !ready || !beside.suggest || (!answered.current && better.length)) {
            return;
        }

        answered.current = false;
        const timer = setTimeout(() => void improve(), 700); // What the last call changed is here by then.

        return () => clearTimeout(timer);
    }, [running, ready]);

    const improvements = changed && (
        <div className="desk-better">
            {better.length > 0 && (
                <Suggestions
                    items={better}
                    onSend={(said) => void send(said)}
                    onEdit={(said) => setText({ text: said })}
                />
            )}
            {thinking ? (
                <p className="hint" role="status">
                    <span className="spinner" /> Looking at your changes…
                </p>
            ) : (
                <button
                    type="button"
                    className="link"
                    disabled={!(model || beside.model)}
                    onClick={() => void improve()}
                >
                    {better.length ? "Other suggestions" : "Suggest improvements to my changes"}
                </button>
            )}
        </div>
    );

    const updated = of.texts.some((t) => t.changes !== undefined && t.how === "replace");

    const ideas = [
        ...(updated
            ? [
                  "Compare all three versions: what did the update change, and what did I?",
                  "Merge what the update changed into my texts"
              ]
            : []),
        `Find and replace all mentions of ${of.name.split(" ")[0]} with `,
        "Make these texts shorter, without losing a rule",
        "Explain what these texts tell the model"
    ];

    return (
        <section className="desk-chat" aria-label="Change them with the model">
            <AsideView
                id={chat}
                base={beside.base}
                look={beside.look}
                models={beside.models}
                plugins={NO_PLUGINS}
                onNotice={beside.onNotice}
                onGone={forget}
                onKeep={() => {}}
                onEnd={() => {}}
                onState={heard}
                compose={text}
                label="Tell the model what to change"
                placeholder="What should change?"
                onSend={send}
                onStop={() => void api("POST", `/chats/${chat}/stop`).catch(() => {})}
                page={
                    <>
                        <ModelPicker
                            label="Model"
                            value={model}
                            models={beside.models}
                            empty="Whichever is loaded"
                            onChange={(to) => {
                                setModel(to);

                                if (chat) {
                                    void api("PATCH", `/chats/${chat}`, { model: to || null }).catch((e: Error) =>
                                        setError(e.message)
                                    );
                                }
                            }}
                        />
                        {chat && (
                            <IconButton
                                icon="compose"
                                size={17}
                                label="New chat about these texts"
                                disabled={running}
                                onClick={() => {
                                    void api("DELETE", `/chats/${chat}`).catch(() => {});
                                    forget();
                                }}
                            />
                        )}
                    </>
                }
                empty={
                    <div className="desk-start">
                        <h2>What should be different?</h2>
                        <p>The model changes the texts on the left, and you look at them before you save.</p>
                        {ideas.map((idea) => (
                            <button key={idea} type="button" onClick={() => setText({ text: idea })}>
                                {idea.trim()}
                                {idea.endsWith(" ") && " …"}
                            </button>
                        ))}
                        {improvements}
                    </div>
                }
                after={improvements}
            />
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
        </section>
    );
}

const NO_PLUGINS: Plugin[] = [];

/** Every text that the model gets from a plugin or an MCP server, and what the user wants to say instead. Beside it a chat that can change them. */
export function OwnTexts({
    wanted,
    beside,
    onChats,
    onClose,
    onMerge,
    onChanged
}: {
    wanted: Wanted;
    beside: Beside;
    /** Shows the list of chats, when it is hidden. */
    onChats?: () => void;
    onClose: () => void;
    onMerge: (request: string) => void;
    onChanged: () => void;
}) {
    const [all, setAll] = useState<OwnTextsOf | null>(null);

    const [drafts, setDrafts] = useState<Drafts>(() => ({
        ...unsaved.get(wanted.source),
        ...(wanted.key && wanted.draft !== undefined
            ? { [wanted.key]: { how: "replace" as How, text: wanted.draft } }
            : {})
    }));

    const [error, setError] = useState("");
    const [open, setOpen] = useState<ReadonlySet<string>>(new Set(wanted.key ? [wanted.key] : []));
    const [words, setWords] = useState("");

    const [busy, setBusy] = useState(false);
    const [saving, setSaving] = useState(false);

    /** As it was before the model began, to go back to. */
    const [before, setBefore] = useState<Drafts | null>(null);
    /** On a narrow window there is only room for one. */
    const [side, setSide] = useState<"texts" | "chat">("texts");

    const list = useRef<HTMLUListElement>(null);
    const now = useRef(drafts);

    now.current = drafts;

    useEffect(() => {
        unsaved.set(wanted.source, drafts);
    }, [drafts, wanted.source]);

    useEffect(() => {
        api<OwnTextsOf>("GET", `/texts/${encodeURIComponent(wanted.source)}`).then(
            (found) => {
                setAll(found);

                if (!wanted.key) {
                    setOpen(
                        new Set(
                            found.texts
                                .filter((t) => t.changes !== undefined)
                                .slice(0, 1)
                                .map((t) => t.key)
                        )
                    );
                } else if (!found.texts.some((t) => t.key === wanted.key)) {
                    setError("There is no such text any more.");
                }

                requestAnimationFrame(() =>
                    list.current?.querySelector("[aria-expanded=true]")?.scrollIntoView({ block: "nearest" })
                );
            },
            (e: Error) => setError(e.message)
        );
    }, [wanted]);

    const draftOf = (t: OwnText): Draft => drafts[t.key] ?? { how: t.how, text: t.text };

    const result = (t: OwnText) => {
        const d = draftOf(t);
        const o = t.original ?? "";

        return d.how === ""
            ? o
            : d.how === "replace"
              ? d.text
              : (d.how === "before" ? [d.text, o] : [o, d.text]).filter(Boolean).join("\n\n");
    };

    const waiting = all?.texts.filter((t) => t.original !== null && !same(draftOf(t), t)) ?? [];

    const put = (key: string, next: Draft | null) =>
        setDrafts(({ [key]: _, ...rest }) => (next ? { ...rest, [key]: { how: next.how, text: next.text } } : rest));

    const shown =
        all?.texts.filter(
            (t) => !words.trim() || `${nameOf(t.key)} ${result(t)}`.toLowerCase().includes(words.trim().toLowerCase())
        ) ?? [];

    const working = (is: boolean) => {
        if (is && !busy) {
            setBefore(now.current);
        }

        setBusy(is);
    };

    const byModel = before && all && !busy ? all.texts.filter((t) => !same(before[t.key] ?? t, draftOf(t))).length : 0;

    const saveAll = async () => {
        setSaving(true);
        setError("");

        try {
            for (const t of waiting) {
                const next = await api<OwnTextsOf>("PUT", `/texts/${encodeURIComponent(wanted.source)}`, {
                    key: t.key,
                    ...draftOf(t)
                });

                setAll(next);
                put(t.key, null);
            }

            setBefore(null);
        } catch (e) {
            setError((e as Error).message);
        }

        setSaving(false);
        onChanged();
    };

    const title = all ? `What ${all.name} tells the model` : "What the model is told";
    const empty = waiting.some((t) => draftOf(t).how !== "" && !draftOf(t).text.trim());

    return (
        <section className={`stage own-texts on-${side}`} aria-label={title}>
            <header className="topbar">
                {onChats && <IconButton icon="sidebar" size={18} label="Show chats" onClick={onChats} />}
                <h1>{title}</h1>
                <div className="own-sides">
                    <Choice label="Show" options={{ texts: "Texts", chat: "Chat" }} value={side} onChange={setSide} />
                </div>
                <IconButton icon="close" size={18} label="Close" onClick={onClose} />
            </header>
            <main>
                <div className="own-side">
                    <section className="own-list" aria-label="Texts">
                        <p className="hint">
                            Put something before or after a text, or write your own.{" "}
                            {all?.kind === "server" ? "The server" : "The plugin"} itself is not changed, so a new
                            version does not overwrite yours. Names and permissions of tools stay as they are.
                        </p>
                        {error && (
                            <p className="outcome error" role="alert">
                                {error}
                            </p>
                        )}
                        {(all?.texts.length ?? 0) > 12 && (
                            <input
                                type="search"
                                aria-label="Find a text"
                                placeholder="Find a text"
                                value={words}
                                onChange={(e) => setWords(e.target.value)}
                            />
                        )}
                        <fieldset disabled={busy || saving}>
                            <ul ref={list}>
                                {shown.map((t) => {
                                    const is = open.has(t.key);
                                    const typed = waiting.includes(t);

                                    return (
                                        <li key={t.key} className={t.key.split("/").length > 2 ? "inner" : ""}>
                                            <button
                                                type="button"
                                                className="fold"
                                                aria-expanded={is}
                                                onClick={() => {
                                                    const next = new Set(open);

                                                    if (is) {
                                                        next.delete(t.key);
                                                    } else {
                                                        next.add(t.key);
                                                    }

                                                    setOpen(next);
                                                }}
                                            >
                                                <Icon name={is ? "down" : "right"} size={13} />
                                                <strong>{nameOf(t.key)}</strong>
                                                <span className="own-text-start">
                                                    {is ? "" : result(t).slice(0, 160)}
                                                </span>
                                                {typed && <em className="news">Not saved</em>}
                                                {t.changes !== undefined && <em className="news">Original changed</em>}
                                                {t.how && <em>{MARK[t.how]}</em>}
                                                <small>~{t.tokens.toLocaleString()} tokens</small>
                                            </button>
                                            {is && (
                                                <One
                                                    of={all!}
                                                    text={t}
                                                    draft={draftOf(t)}
                                                    setDraft={(next) => put(t.key, same(next, t) ? null : next)}
                                                    onSaved={(next) => {
                                                        setAll(next);
                                                        put(t.key, null);
                                                        onChanged();
                                                    }}
                                                    onMerge={onMerge}
                                                />
                                            )}
                                        </li>
                                    );
                                })}
                            </ul>
                        </fieldset>
                        {all && !shown.length && (
                            <p className="hint">{words ? "Nothing has these words." : "It tells the model nothing."}</p>
                        )}
                    </section>
                    {(waiting.length > 0 || byModel > 0) && (
                        <footer className="own-save">
                            <span role="status">
                                {waiting.length === 1 ? "1 text is" : `${waiting.length} texts are`} not saved
                                {byModel > 0 && `. The model changed ${byModel}`}
                            </span>
                            {byModel > 0 && (
                                <button
                                    type="button"
                                    disabled={saving}
                                    onClick={() => {
                                        setDrafts(before!);
                                        setBefore(null);
                                    }}
                                >
                                    Take back what the model did
                                </button>
                            )}
                            <button
                                type="button"
                                disabled={busy || saving || !waiting.length}
                                onClick={() => {
                                    setDrafts({});
                                    setBefore(null);
                                }}
                            >
                                Discard all
                            </button>
                            <button
                                type="button"
                                className="primary"
                                disabled={busy || saving || empty || !waiting.length}
                                onClick={() => void saveAll()}
                            >
                                {saving ? "Saving…" : "Save all"}
                            </button>
                        </footer>
                    )}
                </div>
                {all && !!all.texts.length && (
                    <DeskChat
                        of={all}
                        changed={all.texts.some((t) => t.original !== null && result(t) !== t.original)}
                        drafts={drafts}
                        beside={beside}
                        onBusy={working}
                        onDrafts={(next) => setDrafts(next)}
                    />
                )}
            </main>
        </section>
    );
}

/** The button that opens it, for the settings. */
export function OwnTextsButton({
    source,
    state,
    onOpen
}: {
    source: string;
    state?: { own: number; changed: number };
    onOpen: (wanted: Wanted) => void;
}) {
    return (
        <div className="own-texts-button">
            <button type="button" onClick={() => onOpen({ source })}>
                What the model is told…
            </button>
            <small className={state?.changed ? "news" : ""}>
                {state?.changed
                    ? `The original of ${state.changed === 1 ? "one of your texts" : `${state.changed} of your texts`} has changed`
                    : state?.own
                      ? `${state.own} of your own`
                      : "Read it, add to it or write your own"}
            </small>
        </div>
    );
}
