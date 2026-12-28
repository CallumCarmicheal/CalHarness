/** `/fork-with-edits` beside the chat: what the model writes as it writes it, something said to it in between, and the changes to accept or leave out. */
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { api } from "./api";
import type { MenuItem } from "./ContextMenu";
import { Diff } from "./Diff";
import { Icon } from "./icons";
import { asLines, asWords, lasts } from "./Rewrite";
import type { Chat, Rewrite } from "./types";
import { IconButton, Menu } from "./ui";

type Kind = "mine" | "replies" | "thoughts" | "notes" | "title" | "files";

interface Item {
    n: number;
    message_id: string;
    who: string;
    kind: Kind;
    state: "" | "touched" | "words" | "same" | "changed" | "failed";
    note: string;
    start: string;
    size: number;
    changes: string;
    /** Only words were replaced in it, by the app. */
    plain: boolean;
    /** Which ones, and how often. */
    words: Record<string, number>;
}

type Shown = Rewrite & {
    items: Item[];
    /** Left out, kept on the server. */
    off: number[];
    /** Words that stay as they were. */
    words_off: string[];
};

/** Sent while the model answers. */
export interface Writing {
    step: "reading" | "thinking" | "writing";
    texts: { n: number; who: string; message_id: string }[];
    text: string;
}

export const WRITING = "calharness:rewriting";

const KINDS: Record<Kind, string> = {
    mine: "Your messages",
    replies: "Replies",
    thoughts: "Thoughts",
    notes: "Notes",
    title: "The title",
    files: "Attached texts"
};

const many = (n: number, what: string) => `${n.toLocaleString()} ${what}${n === 1 ? "" : "s"}`;

const places = (i: Item) =>
    (i.changes.match(/^[-+]/gm)?.length ?? 0) &&
    Math.max(i.changes.match(/^-/gm)?.length ?? 0, i.changes.match(/^\+/gm)?.length ?? 0);

const nameOf = (who: string) => who.replace(/, message \d+$/, "");

/** What an answer holds so far, also while a part of it is still being written. */
export function parts(text: string): { n: number; old?: string; new?: string; all?: string }[] {
    return [
        ...text.matchAll(
            /<edit n="(\d+)">\s*<old>([\s\S]*?)(?:<\/old>\s*(?:<new>([\s\S]*?)(?:<\/new>|$))?|$)|<text n="(\d+)">([\s\S]*?)(?:<\/text>|$)/g
        )
    ].map((m) => (m[4] ? { n: Number(m[4]), all: m[5] } : { n: Number(m[1]), old: m[2], new: m[3] }));
}

function Live({ now, rewrite }: { now: Writing | null; rewrite: Rewrite }) {
    const end = useRef<HTMLDivElement>(null);
    const box = useRef<HTMLDivElement>(null);
    const stay = useRef(true);

    useEffect(() => {
        if (stay.current && box.current) {
            box.current.scrollTop = box.current.scrollHeight;
        }
    }, [now?.text]);

    const scan = rewrite.phase === "scan";
    const found = now && !scan ? parts(now.text) : [];

    const who = (n: number) => now!.texts.find((t) => t.n === n)?.who ?? "";

    return (
        <section className="rewrite-live" aria-label="What it does now">
            <p className="shimmer">
                {!now
                    ? "Begins…"
                    : now.step === "thinking"
                      ? "Thinks"
                      : now.step === "reading" || scan
                        ? "Reads"
                        : "Writes"}
            </p>
            {now && (
                <p className="hint">
                    {now.texts
                        .slice(0, 4)
                        .map((t) => t.who)
                        .join(" · ")}
                    {now.texts.length > 4 && ` and ${now.texts.length - 4} more`}
                </p>
            )}
            {now?.step === "thinking" && !!now.text && (
                <div className="rewrite-writing thought" ref={box}>
                    {now.text.slice(-1500)}
                </div>
            )}
            {found.length > 0 && now!.step === "writing" && (
                <div
                    className="rewrite-writing"
                    ref={box}
                    onScroll={(e) => {
                        const b = e.currentTarget;

                        stay.current = b.scrollHeight - b.scrollTop - b.clientHeight < 30;
                    }}
                >
                    {found.map((p, k) => (
                        <div key={k}>
                            <small>{who(p.n)}</small>
                            {p.all !== undefined ? (
                                <p className="added">{p.all}</p>
                            ) : (
                                <>
                                    {p.old && <p className="gone">{p.old}</p>}
                                    {p.new && <p className="added">{p.new}</p>}
                                </>
                            )}
                        </div>
                    ))}
                    <div ref={end} />
                </div>
            )}
            {scan && !!rewrite.words?.length && (
                <p className="rewrite-words">
                    {rewrite.words.map(([a, b]) => (
                        <span key={a}>
                            {a} → {b}
                        </span>
                    ))}
                </p>
            )}
        </section>
    );
}

/** A line of text to send, for something said in between and for more changes. */
function Say({
    label,
    placeholder,
    action,
    onSay
}: {
    label: string;
    placeholder: string;
    action: string;
    onSay: (text: string) => Promise<boolean>;
}) {
    const [text, setText] = useState("");

    const send = () => {
        if (text.trim()) {
            void onSay(text.trim()).then((ok) => {
                if (ok) {
                    setText("");
                }
            });
        }
    };

    return (
        <form
            className="rewrite-say"
            onSubmit={(e) => {
                e.preventDefault();
                send();
            }}
        >
            <textarea
                rows={2}
                maxLength={4000}
                aria-label={label}
                placeholder={placeholder}
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        send();
                    }
                }}
            />
            <button type="submit" disabled={!text.trim()}>
                {action}
            </button>
        </form>
    );
}

/** A tick for several: half when only some are taken. */
function Tick({ label, on, of, onChange }: { label: string; on: number; of: number; onChange: (on: boolean) => void }) {
    return (
        <input
            type="checkbox"
            aria-label={label}
            checked={on === of}
            ref={(el) => {
                if (el) {
                    el.indeterminate = on > 0 && on < of;
                }
            }}
            onChange={() => onChange(on < of)}
        />
    );
}

export function RewriteView({
    chat,
    may,
    onGo,
    onNotice
}: {
    chat: Chat;
    may: boolean;
    onGo: (message: string) => void;
    onNotice: (text: string) => void;
}) {
    const rewrite = chat.rewrite!;
    const { phase, done } = rewrite;
    const path = `/chats/${chat.id}/rewrite`;

    const [shown, setShown] = useState<Shown | null>(null);
    const [now, setNow] = useState<Writing | null>(null);
    const [error, setError] = useState("");
    const [off, setOff] = useState<ReadonlySet<number>>(new Set());

    const works = phase === "scan" || phase === "work";
    const halted = works && !!rewrite.paused;

    const load = useMemo(
        () => () =>
            api<Shown>("GET", path).then(
                (all) => {
                    setShown(all);
                    setOff(new Set(all.off));
                    setError("");
                },
                (e: Error) => setError(e.message)
            ),
        [path]
    );

    const asked = useRef(0);

    useEffect(() => {
        if (phase === "done") {
            return;
        }

        // A long chat takes a moment to compare, so not after each step.
        const wait = setTimeout(
            () => {
                asked.current = Date.now();
                void load();
            },
            works ? Math.max(0, asked.current + 3000 - Date.now()) : 0
        );

        return () => clearTimeout(wait);
    }, [phase, done, works, load]);

    useEffect(() => {
        setNow(null);
        const hear = (e: Event) => setNow((e as CustomEvent<Writing>).detail);

        window.addEventListener(WRITING, hear);
        return () => window.removeEventListener(WRITING, hear);
    }, [chat.id, phase]);

    const send = (method: string, body: object, to = path) =>
        api<{ done?: number; left?: number }>(method, to, body).then(
            (r) => {
                setError("");
                return r;
            },
            (e: Error) => {
                setError(e.message);
                return null;
            }
        );

    const act = (action: string, more: object = {}) => send("PATCH", { action, ...more });

    /** What was left out is kept, also when this is closed. */
    const leave = (next: ReadonlySet<number>) => {
        setOff(next);
        void act("leave", { off: [...next] });
    };

    return (
        <div className="page rewrite-view">
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <p className="rewrite-wish">{rewrite.instruction}</p>
            {works && (
                <>
                    <div className="rewrite-progress">
                        <progress max={rewrite.total || 1} value={done} aria-label="How far it is" />
                        <span>
                            {done} of {rewrite.total}
                            {!halted && rewrite.left ? `, ${lasts(rewrite.left)} left` : ""}
                        </span>
                        {may && (
                            <IconButton
                                icon={halted ? "play" : "pause"}
                                size={14}
                                label={halted ? "Go on" : "Pause"}
                                onClick={() => void act(halted ? "go" : "pause")}
                            />
                        )}
                    </div>
                    {halted ? (
                        <p className="hint">
                            {["user", "restart"].includes(rewrite.paused)
                                ? "It is paused. What is done is kept."
                                : rewrite.paused}
                        </p>
                    ) : (
                        <Live now={now} rewrite={rewrite} />
                    )}
                    {!!rewrite.said?.length && (
                        <ul className="rewrite-said" aria-label="What you said to it">
                            {rewrite.said.map((s, k) => (
                                <li key={k}>{s}</li>
                            ))}
                        </ul>
                    )}
                    {may && !rewrite.find && (
                        <Say
                            label="Say something to it"
                            placeholder="Say something to it, such as “leave the class names alone”"
                            action="Say"
                            onSay={(text) => act("tell", { text }).then((r) => !!r)}
                        />
                    )}
                </>
            )}
            {phase === "ready" && shown?.phase === "ready" && (
                <Ready
                    key={rewrite.instruction}
                    shown={shown}
                    may={may}
                    onGo={onGo}
                    onWrite={(body) => void act("write", body)}
                />
            )}
            {(phase === "review" || phase === "work") && shown && shown.phase !== "ready" && shown.phase !== "scan" && (
                <Changes
                    shown={shown}
                    off={off}
                    may={may && phase === "review"}
                    onLeave={leave}
                    onGo={onGo}
                    onAgain={(n, hint) => void act("again", { n, hint })}
                    onWord={(word, on) => {
                        setShown({
                            ...shown,
                            words_off: on ? shown.words_off.filter((w) => w !== word) : [...shown.words_off, word]
                        });

                        void act("word", { word, on }).then(load);
                    }}
                />
            )}
            {phase === "review" && may && shown && !shown.find && (
                <Say
                    label="Ask for more changes"
                    placeholder="Ask for more changes. They start from what is here now"
                    action="Go on"
                    onSay={(instruction) => act("further", { instruction }).then((r) => !!r)}
                />
            )}
            {phase === "review" && may && shown && (
                <Accept
                    shown={shown}
                    off={off}
                    onAccept={(taken) =>
                        void send("POST", { taken }, `${path}/apply`).then((r) => {
                            if (r) {
                                onNotice(
                                    `${many(r.done!, "text")} changed${r.left ? `, ${r.left} left alone because they are different now` : ""}.`
                                );
                            }
                        })
                    }
                />
            )}
            {phase === "done" && (
                <p className="hint">{many(done, "text")} changed. The chat you came from is as it was.</p>
            )}
        </div>
    );
}

/** The words, the rules and the texts, before anything is rewritten. */
function Ready({
    shown,
    may,
    onGo,
    onWrite
}: {
    shown: Shown;
    may: boolean;
    onGo: (message: string) => void;
    onWrite: (body: object) => void;
}) {
    const [words, setWords] = useState(asLines(shown.words));
    const [rules, setRules] = useState(shown.rules);

    const [byModel, setByModel] = useState<ReadonlySet<number>>(
        () => new Set(shown.items.filter((i) => i.state === "touched").map((i) => i.n))
    );

    const [taken, setTaken] = useState<ReadonlySet<number>>(
        () => new Set(shown.items.filter((i) => i.state === "touched" || i.state === "words").map((i) => i.n))
    );

    const flip = (set: ReadonlySet<number>, n: number) => {
        const next = new Set(set);

        if (next.has(n)) {
            next.delete(n);
        } else {
            next.add(n);
        }

        return next;
    };

    const [rest, setRest] = useState(false);

    const touched = shown.items.filter((i) => i.state !== "same" || taken.has(i.n));
    const others = shown.items.length - touched.length;

    const model = [...taken].filter((n) => byModel.has(n)).length;

    return (
        <>
            <label className="rewrite-field">
                <b>Words the app replaces everywhere</b>
                <textarea
                    aria-label="Words the app replaces"
                    disabled={!may}
                    rows={Math.min(8, Math.max(2, words.split("\n").length))}
                    placeholder="Forge -> Comfy"
                    value={words}
                    onChange={(e) => setWords(e.target.value)}
                />
                <small>One in each line. It takes no time.</small>
            </label>
            <label className="rewrite-field">
                <b>Rules for the model</b>
                <textarea
                    aria-label="Rules for the model"
                    disabled={!may}
                    rows={Math.min(8, Math.max(3, rules.split("\n").length))}
                    value={rules}
                    onChange={(e) => setRules(e.target.value)}
                />
                <small>For what needs more than a word for a word. It adds to them while it works.</small>
            </label>
            <section className="rewrite-texts" aria-label="The texts">
                <h3>
                    {many(touched.length, "text")} touched <small>{model} by the model</small>
                </h3>
                <ul>
                    {(rest ? shown.items : touched).map((i) => (
                        <li key={i.n}>
                            <input
                                type="checkbox"
                                aria-label={i.who}
                                disabled={!may}
                                checked={taken.has(i.n)}
                                onChange={() => setTaken(flip(taken, i.n))}
                            />
                            <button
                                type="button"
                                className="plain-row"
                                title="Go to this message"
                                disabled={!i.message_id}
                                onClick={() => onGo(i.message_id)}
                            >
                                <b>{i.who}</b>
                                <span>{i.start}</span>
                            </button>
                            {taken.has(i.n) && (
                                <button
                                    type="button"
                                    className="link"
                                    disabled={!may}
                                    aria-pressed={byModel.has(i.n)}
                                    title={
                                        byModel.has(i.n)
                                            ? "Press to only replace the words"
                                            : "Press to let the model rewrite it"
                                    }
                                    onClick={() => setByModel(flip(byModel, i.n))}
                                >
                                    {byModel.has(i.n) ? "Model" : "Words"}
                                </button>
                            )}
                        </li>
                    ))}
                </ul>
                {others > 0 && (
                    <button type="button" className="link" onClick={() => setRest(!rest)}>
                        {rest ? "Only the touched ones" : `Show the ${others} others too`}
                    </button>
                )}
            </section>
            {may && (
                <div className="rewrite-end">
                    <button
                        type="button"
                        className="primary"
                        disabled={!taken.size}
                        onClick={() =>
                            onWrite({
                                rules,
                                chosen: [...taken],
                                words: asWords(words),
                                plain: [...taken].filter((n) => !byModel.has(n))
                            })
                        }
                    >
                        Rewrite {many(taken.size, "text")}
                    </button>
                </div>
            )}
        </>
    );
}

const changed = (i: Item) => !!i.changes;

function Accept({
    shown,
    off,
    onAccept
}: {
    shown: Shown;
    off: ReadonlySet<number>;
    onAccept: (taken: number[]) => void;
}) {
    const all = shown.items.filter(changed);
    const taken = all.filter((i) => !off.has(i.n)).map((i) => i.n);

    return (
        <div className="rewrite-end">
            <button type="button" className="primary" onClick={() => onAccept(taken)}>
                {!taken.length
                    ? "Leave all as it is"
                    : taken.length === all.length
                      ? `Accept all ${all.length.toLocaleString()}`
                      : `Accept ${taken.length.toLocaleString()} of ${all.length.toLocaleString()}`}
            </button>
        </div>
    );
}

type Only = "" | "failed" | "left" | "taken";

/** All changes, by message. What is less often looked at is folded to a line. */
function Changes({
    shown,
    off,
    may,
    onLeave,
    onAgain,
    onWord,
    onGo
}: {
    shown: Shown;
    off: ReadonlySet<number>;
    may: boolean;
    onLeave: (off: ReadonlySet<number>) => void;
    onAgain: (n: number, hint: string) => void;
    onWord: (word: string, on: boolean) => void;
    onGo: (message: string) => void;
}) {
    const [query, setQuery] = useState("");
    const [searching, setSearching] = useState(false);

    const [hidden, setHidden] = useState<ReadonlySet<Kind>>(new Set());
    const [only, setOnly] = useState<Only>("");

    /** Folds the user opened or closed. The rest is as it starts. */
    const [folds, setFolds] = useState<Record<string, boolean>>({});
    const [every, setEvery] = useState<boolean | null>(null);

    const list = useRef<HTMLDivElement>(null);
    const all = shown.items.filter((i) => changed(i) || i.state === "failed");

    const failed = all.filter((i) => i.state === "failed");
    const there = [...new Set(all.map((i) => i.kind))];

    const words = query.trim().toLowerCase();

    const seen = all.filter(
        (i) =>
            !hidden.has(i.kind) &&
            (!only ||
                (only === "failed"
                    ? i.state === "failed"
                    : only === "left"
                      ? off.has(i.n)
                      : !off.has(i.n) && changed(i))) &&
            (!words || `${i.who}\n${i.changes}`.toLowerCase().includes(words))
    );

    const groups = new Map<string, Item[]>();

    for (const i of seen) {
        groups.set(i.message_id, [...(groups.get(i.message_id) ?? []), i]);
    }

    const set = (items: Item[], on: boolean) => {
        const next = new Set(off);

        for (const i of items) {
            if (on) {
                next.delete(i.n);
            } else {
                next.add(i.n);
            }
        }

        onLeave(next);
    };

    const open = (key: string, start: boolean) => folds[key] ?? every ?? (start || !!words);
    const fold = (key: string, to: boolean) => setFolds({ ...folds, [key]: to });
    const messages = new Set(all.filter((i) => changed(i) && i.message_id).map((i) => i.message_id)).size;

    const cards = () => [...(list.current?.querySelectorAll<HTMLElement>(".rewrite-change") ?? [])];

    const step = (by: number) => {
        const them = cards();
        const at = them.indexOf(document.activeElement?.closest(".rewrite-change") as HTMLElement);
        const next = them[at < 0 ? (by > 0 ? 0 : them.length - 1) : at + by];

        next?.focus();
        next?.scrollIntoView({ block: "nearest" });
    };

    const keys = (i: Item) => (e: KeyboardEvent) => {
        if (e.target !== e.currentTarget || e.ctrlKey || e.metaKey || e.altKey) {
            return;
        }

        const does: Record<string, () => void> = {
            ArrowDown: () => step(1),
            ArrowUp: () => step(-1),
            j: () => step(1),
            k: () => step(-1),
            ...(may && changed(i)
                ? {
                      a: () => {
                          set([i], true);
                          step(1);
                      },
                      x: () => {
                          set([i], false);
                          step(1);
                      },
                      " ": () => set([i], off.has(i.n))
                  }
                : {})
        };

        if (does[e.key]) {
            e.preventDefault();
            does[e.key]();
        }
    };

    const card = (i: Item): ReactNode => (
        <Change
            key={i.n}
            item={i}
            off={off.has(i.n)}
            may={may}
            find={shown.find}
            onKeyDown={keys(i)}
            onTake={(on) => set([i], on)}
            onAgain={(hint) => onAgain(i.n, hint)}
        />
    );

    const filters: MenuItem[] = [
        { heading: "Show" },
        { label: "Everything", checked: !only, onSelect: () => setOnly("") },
        { label: "Accepted", checked: only === "taken", onSelect: () => setOnly("taken") },
        { label: "Left out", checked: only === "left", onSelect: () => setOnly("left") },
        {
            label: `Failed (${failed.length})`,
            checked: only === "failed",
            disabled: !failed.length,
            onSelect: () => setOnly("failed")
        },
        { heading: "Where" },
        ...there.map((k): MenuItem => ({
            label: KINDS[k],
            checked: !hidden.has(k),
            onSelect: () => {
                const next = new Set(hidden);

                if (next.has(k)) {
                    next.delete(k);
                } else {
                    next.add(k);
                }

                setHidden(next);
            }
        }))
    ];

    return (
        <section className="rewrite-changes" aria-label="Changes">
            <p className="rewrite-sum">
                <b>{many(all.filter(changed).length, "text")} changed</b>
                {messages > 0 && ` in ${many(messages, "message")}`}
                {failed.length > 0 && (
                    <>
                        ,{" "}
                        <button
                            type="button"
                            className="link"
                            onClick={() => setOnly(only === "failed" ? "" : "failed")}
                        >
                            {failed.length} failed
                        </button>
                    </>
                )}
            </p>
            {all.length > 1 && (
                <div className="rewrite-tools" role="toolbar" aria-label="Find your way">
                    <IconButton
                        icon="search"
                        size={15}
                        label={searching ? "Close the search" : "Search the changes"}
                        aria-expanded={searching}
                        onClick={() => {
                            setSearching(!searching);
                            setQuery("");
                        }}
                    />
                    {searching && (
                        <input
                            type="search"
                            autoFocus
                            aria-label="Search the changes"
                            placeholder="Search"
                            value={query}
                            onChange={(e) => setQuery(e.target.value)}
                            onKeyDown={(e) => {
                                if (e.key === "Escape") {
                                    e.stopPropagation();
                                    setSearching(false);
                                    setQuery("");
                                }
                            }}
                        />
                    )}
                    <span className={only || hidden.size ? "filtered" : undefined}>
                        <Menu icon="sliders" size={15} label="Filter" items={filters} />
                    </span>
                    <IconButton icon="up" size={15} label="Previous change (↑)" onClick={() => step(-1)} />
                    <IconButton icon="down" size={15} label="Next change (↓)" onClick={() => step(1)} />
                    <Menu
                        icon="more"
                        size={15}
                        label="More"
                        items={[
                            {
                                label: "Open everything",
                                icon: "expand",
                                onSelect: () => {
                                    setFolds({});
                                    setEvery(true);
                                }
                            },
                            {
                                label: "Fold everything",
                                icon: "shrink",
                                onSelect: () => {
                                    setFolds({});
                                    setEvery(false);
                                }
                            },
                            ...(may
                                ? [
                                      "line" as const,
                                      {
                                          label:
                                              words || only || hidden.size
                                                  ? "Accept what is shown"
                                                  : "Accept everything",
                                          icon: "check" as const,
                                          onSelect: () => set(seen, true)
                                      },
                                      {
                                          label:
                                              words || only || hidden.size
                                                  ? "Leave out what is shown"
                                                  : "Leave everything out",
                                          icon: "close" as const,
                                          onSelect: () => set(seen, false)
                                      }
                                  ]
                                : [])
                        ]}
                    />
                </div>
            )}
            {!!shown.words?.length && !only && !words && (
                <section className="rewrite-same" aria-label="Replaced everywhere">
                    <h3>Replaced everywhere</h3>
                    <ul>
                        {shown.words.map(([a, b, n]) => {
                            const on = !shown.words_off.includes(a);
                            const key = `word ${a}`;
                            const at = shown.items.filter((i) => i.words[a]);

                            return (
                                <li key={a}>
                                    <div>
                                        {may && (
                                            <input
                                                type="checkbox"
                                                aria-label={`${a} becomes ${b}`}
                                                checked={on}
                                                onChange={() => onWord(a, !on)}
                                            />
                                        )}
                                        <span className={on ? undefined : "out"}>
                                            {a} → {b}
                                        </span>
                                        <button
                                            type="button"
                                            className="link"
                                            aria-expanded={!!folds[key]}
                                            disabled={!at.length}
                                            onClick={() => fold(key, !folds[key])}
                                        >
                                            {many(n ?? 0, "place")}
                                        </button>
                                    </div>
                                    {folds[key] && (
                                        <ul>
                                            {at.map((i) => (
                                                <li key={i.n}>
                                                    <button
                                                        type="button"
                                                        className="link"
                                                        disabled={!i.message_id}
                                                        onClick={() => onGo(i.message_id)}
                                                    >
                                                        {i.who}
                                                    </button>{" "}
                                                    <small>{i.words[a]}×</small>
                                                </li>
                                            ))}
                                        </ul>
                                    )}
                                </li>
                            );
                        })}
                    </ul>
                    {all.some((i) => changed(i) && !i.plain) && (
                        <p className="hint">Counted where nothing else changed. Elsewhere it is part of the change.</p>
                    )}
                </section>
            )}
            <div ref={list} className="rewrite-messages">
                {[...groups].map(([id, items]) => {
                    const loud = items.filter(
                        (i) => i.state === "failed" || shown.find || (!i.plain && i.kind !== "thoughts")
                    );

                    const quiet = items.filter((i) => !loud.includes(i));
                    const can = items.filter(changed);
                    const key = `message ${id}`;
                    const whole = open(key, true);

                    const number = items[0].who.match(/message (\d+)$/)?.[1];

                    return (
                        <section key={id} aria-label={number ? `Message ${number}` : KINDS.title}>
                            <header>
                                {may && can.length > 0 && (
                                    <Tick
                                        label={number ? `All of message ${number}` : "The title"}
                                        on={can.filter((i) => !off.has(i.n)).length}
                                        of={can.length}
                                        onChange={(on) => set(can, on)}
                                    />
                                )}
                                <button
                                    type="button"
                                    className="fold-row"
                                    aria-expanded={whole}
                                    onClick={() => fold(key, !whole)}
                                >
                                    <Icon name={whole ? "down" : "right"} size={12} />
                                    <b>{number ? `Message ${number}` : KINDS.title}</b>
                                    <small>
                                        {many(
                                            items.reduce((sum, i) => sum + places(i), 0),
                                            "change"
                                        )}
                                    </small>
                                </button>
                                {id && (
                                    <IconButton
                                        icon="toEnd"
                                        size={13}
                                        label="Go to this message"
                                        onClick={() => onGo(id)}
                                    />
                                )}
                            </header>
                            {whole && loud.map(card)}
                            {whole &&
                                quiet.length > 0 &&
                                (() => {
                                    const inner = `quiet ${id}`;
                                    const wide = open(inner, false);
                                    const only = quiet.every((i) => i.plain);

                                    return (
                                        <>
                                            <button
                                                type="button"
                                                className="fold-row quiet"
                                                aria-expanded={wide}
                                                onClick={() => fold(inner, !wide)}
                                            >
                                                <Icon name={wide ? "down" : "right"} size={12} />
                                                {only
                                                    ? `${many(quiet.length, "text")} where only words were replaced`
                                                    : `${many(quiet.length, "thought")} and summaries`}
                                                ,{" "}
                                                {many(
                                                    quiet.reduce((sum, i) => sum + places(i), 0),
                                                    "change"
                                                )}
                                            </button>
                                            {wide && quiet.map(card)}
                                        </>
                                    );
                                })()}
                        </section>
                    );
                })}
                {!seen.length && (
                    <p className="hint">
                        {all.length ? "Nothing here with this search and filter." : "Nothing has changed."}
                    </p>
                )}
            </div>
        </section>
    );
}

function Change({
    item,
    off,
    may,
    find,
    onKeyDown,
    onTake,
    onAgain
}: {
    item: Item;
    off: boolean;
    may: boolean;
    find: boolean;
    onKeyDown: (e: KeyboardEvent) => void;
    onTake: (on: boolean) => void;
    onAgain: (hint: string) => void;
}) {
    const [hint, setHint] = useState<string | null>(null);

    return (
        <article
            className={`rewrite-change ${off ? "out" : ""}`}
            tabIndex={0}
            aria-label={item.who}
            onKeyDown={onKeyDown}
        >
            <header>
                {may && changed(item) && (
                    <input
                        type="checkbox"
                        aria-label={`Accept: ${item.who}`}
                        checked={!off}
                        onChange={(e) => onTake(e.target.checked)}
                    />
                )}
                <b>{nameOf(item.who)}</b>
                {may && !find && hint === null && (
                    <button
                        type="button"
                        className="link"
                        onClick={() => (item.state === "failed" ? onAgain("") : setHint(""))}
                    >
                        {item.state === "failed" ? "Try again" : "Differently…"}
                    </button>
                )}
            </header>
            {item.note && <p className="outcome">{item.note}</p>}
            {hint !== null && (
                <form
                    onSubmit={(e) => {
                        e.preventDefault();
                        setHint(null);
                        onAgain(hint);
                    }}
                >
                    <input
                        autoFocus
                        type="text"
                        aria-label="What to do differently here"
                        placeholder="What to do differently here"
                        value={hint}
                        onChange={(e) => setHint(e.target.value)}
                        onKeyDown={(e) => {
                            if (e.key === "Escape") {
                                e.stopPropagation();
                                setHint(null);
                            }
                        }}
                    />
                    <button type="submit">Again</button>
                </form>
            )}
            {item.changes && !off && <Diff text={item.changes} words />}
        </article>
    );
}
