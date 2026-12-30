import { useContext, useEffect, useMemo, useState, type FormEvent } from "react";
import { api } from "./api";
import { MenuContext, type MenuItem } from "./ContextMenu";
import { Icon, type IconName } from "./icons";
import { Fold } from "./PictureInfo";
import type { MemoryLevel, Workspace } from "./types";
import { IconButton, Switch } from "./ui";

interface Item {
    /** Such as W3. The letter is the level. */
    name: string;
    kind: MemoryLevel;
    place: string;
    headline: string;
    text: string;
    always: boolean;
    by: "model" | "user";
    updated_at: number;
}

interface Place {
    kind: MemoryLevel;
    id: string;
    name: string;
    parent: string | null;
    on: boolean;
    /** Whether this user may change them. */
    change: boolean;
    /** Off: it gets nothing from above. */
    inherit: boolean;
    /** Off: the model may read what is above, and saves nothing there. */
    contribute: boolean;
    /** Also while the level is off, when `memories` is empty. */
    count: number;
    tokens: number;
    memories: Item[];
}

interface All {
    on: boolean;
    levels: MemoryLevel[];
    own: boolean;
    budget: number;
    places: Place[];
}

type Old = Pick<Item, "text" | "headline" | "always">;

/** What the model did with something it was told. */
interface Done {
    do: "save" | "there" | "change" | "forget";
    name: string;
    kind: MemoryLevel;
    place: string;
    title: string;
    text: string;
    before: Old | null;
}

export interface MemoryPlace {
    kind: MemoryLevel;
    id: string;
}

const LONGEST = 1000;
const HEADLINE = 100;

const LEVELS: Record<MemoryLevel, { name: string; icon: IconName; about: string }> = {
    workspace: { name: "Workspace", icon: "layers", about: "What stays true in every chat, such as what you like" },
    mount: { name: "Mounts", icon: "disk", about: "Facts and decisions about the project in that folder" },
    folder: { name: "Folders", icon: "folder", about: "What the chats of a folder are about" },
    chat: { name: "Chats", icon: "chats", about: "Small notes that outlive the older messages of a chat" }
};

const DID = { save: "Saved", there: "Known already", change: "Changed", forget: "Forgotten" };

const nameOf = (p: { kind: MemoryLevel; name: string }) => (p.kind === "chat" ? "This chat" : p.name);

/** One memory as it is written or changed. */
function Editor({ old, onSave, onCancel }: { old?: Old; onSave: (next: Old) => void; onCancel?: () => void }) {
    const [text, setText] = useState(old?.text ?? "");
    const [headline, setHeadline] = useState(old && old.headline !== old.text ? old.headline : "");
    const long = text.trim().length > HEADLINE;

    const save = (e?: FormEvent) => {
        e?.preventDefault();

        if (text.trim()) {
            onSave({ text, headline: long ? headline : "", always: old?.always ?? false });
            setText("");
        }
    };

    return (
        <form
            onSubmit={save}
            onKeyDown={(e) => {
                if (e.key === "Escape" && onCancel) {
                    e.stopPropagation();
                    onCancel();
                }

                if (e.key === "Enter" && !e.shiftKey && (e.target as HTMLElement).tagName !== "BUTTON") {
                    save(e);
                }
            }}
        >
            <textarea
                autoFocus
                rows={3}
                maxLength={LONGEST}
                aria-label="Memory"
                value={text}
                onChange={(e) => setText(e.target.value)}
            />
            {long && (
                <input
                    maxLength={HEADLINE}
                    aria-label="Headline"
                    placeholder="Headline, for when there is no room for all of it. Empty: the first sentence"
                    value={headline}
                    onChange={(e) => setHeadline(e.target.value)}
                />
            )}
            <footer>
                <small>{`${text.length.toLocaleString()} of ${LONGEST.toLocaleString()}`}</small>
                {onCancel && (
                    <button type="button" onClick={onCancel}>
                        Cancel
                    </button>
                )}
                <button type="submit" className="primary" disabled={!text.trim()}>
                    Save
                </button>
            </footer>
        </form>
    );
}

/** Everything that is remembered in a workspace, by level, and a box to say something in one's own words. */
export function MemoriesPage({
    workspace,
    chat,
    start,
    inherits,
    onSwitched,
    onChats,
    onClose
}: {
    workspace: Workspace;
    /** The one that is open behind this page. */
    chat: string | null;
    start: MemoryPlace | null;
    /** How the switches of that chat stand. Another value reads everything again, as another workspace does. */
    inherits: string;
    /** A level was turned on or off. */
    onSwitched: (all: Workspace[]) => void;
    onChats?: () => void;
    onClose: () => void;
}) {
    const openMenu = useContext(MenuContext);
    const base = `/workspaces/${workspace.id}/memories`;

    const [all, setAll] = useState<All | null>(null);
    const [at, setAt] = useState<string>(start?.id ?? workspace.id);
    const [error, setError] = useState("");
    const [query, setQuery] = useState("");
    const [editing, setEditing] = useState<string | null>(null);

    const [said, setSaid] = useState("");
    const [thinking, setThinking] = useState(false);
    const [answer, setAnswer] = useState<{ say: string; done: Done[] } | null>(null);
    /** What was typed when no model could sort it. */
    const [unsorted, setUnsorted] = useState("");
    const [undo, setUndo] = useState<{ text: string; back: () => void } | null>(null);
    const [given, setGiven] = useState<{ text: string; tokens: number } | null>(null);

    useEffect(() => {
        let gone = false;

        api<All>("GET", `${base}${chat ? `?chat=${chat}` : ""}`).then(
            (r) => !gone && setAll(r),
            (e: Error) => !gone && setError(e.message)
        );

        return () => {
            gone = true;
        };
    }, [base, chat, inherits, workspace]);

    const places = useMemo(() => all?.places ?? [], [all]);
    const here = places.find((p) => p.id === at) ?? places[0];

    /** Down to the chosen place, from the workspace or the nearest place that inherits nothing. */
    const chain = useMemo(() => {
        const out: Place[] = [];

        for (let p = here; p && !out.includes(p); p = places.find((x) => x.id === p!.parent)!) {
            out.unshift(p);

            if (!p.inherit) {
                break;
            }
        }

        return out;
    }, [here, places]);

    useEffect(() => {
        if (!here) {
            return;
        }

        let gone = false;

        api<{ text: string; tokens: number }>("GET", `${base}/given?kind=${here.kind}&place=${here.id}`).then(
            (r) => !gone && setGiven(r),
            () => !gone && setGiven(null)
        );

        return () => {
            gone = true;
        };
    }, [base, here, all]);

    const send = async (method: string, path: string, body: object) => {
        setError("");

        try {
            const r = await api<All & { name?: string }>(method, `${base}${path}`, { ...body, chat });

            setAll(r);
            return r.name ?? "";
        } catch (e) {
            setError((e as Error).message);
            return null;
        }
    };

    const add = (kind: MemoryLevel, place: string, m: Partial<Old>) => send("POST", "", { kind, place, ...m });

    const forget = async (m: Item) => {
        if ((await send("DELETE", `/${m.name}`, {})) !== null) {
            setUndo({ text: "Forgotten", back: () => void add(m.kind, m.place, m) });
        }
    };

    const move = async (m: { name: string; kind: MemoryLevel; place: string }, to: Place) => {
        const name = await send("PATCH", `/${m.name}`, { to: { kind: to.kind, place: to.id } });

        if (name) {
            setUndo({
                text: `Moved to ${nameOf(to)}`,
                back: () => void send("PATCH", `/${name}`, { to: { kind: m.kind, place: m.place } })
            });
        }

        return name;
    };

    const targets = (m: { place: string }, onMove: (to: Place) => void): MenuItem[] =>
        places
            .filter((p) => p.on && p.change && p.id !== m.place)
            .map((p) => ({ label: `Move to ${nameOf(p)}`, icon: LEVELS[p.kind].icon, onSelect: () => onMove(p) }));

    const menu = (m: Item): MenuItem[] => [
        { label: "Change", icon: "edit", onSelect: () => setEditing(m.name) },
        {
            label: "Always in full",
            icon: "pin",
            detail: "Also when others are only headlines",
            checked: m.always,
            onSelect: () => void send("PATCH", `/${m.name}`, { always: !m.always })
        },
        ...targets(m, (to) => void move(m, to)),
        "line",
        { label: "Forget", icon: "trash", danger: true, onSelect: () => void forget(m) }
    ];

    const tell = async (e?: FormEvent) => {
        e?.preventDefault();

        if (!said.trim() || thinking) {
            return;
        }

        setThinking(true);
        setError("");
        setAnswer(null);
        setUnsorted("");

        try {
            const r = await api<All & { say: string; done: Done[] }>("POST", `${base}/tell`, { text: said, chat });

            setAll(r);
            setAnswer(r);
            setSaid("");
        } catch (problem) {
            setError((problem as Error).message);
            setUnsorted(said);
        } finally {
            setThinking(false);
        }
    };

    /** Takes one of the things back that the model did. */
    const takeBack = async (d: Done) => {
        const name =
            d.do === "save"
                ? await send("DELETE", `/${d.name}`, {})
                : d.do === "change"
                  ? await send("PATCH", `/${d.name}`, d.before!)
                  : await add(d.kind, d.place, d.before!);

        if (name !== null) {
            setAnswer((a) => a && { ...a, done: a.done.filter((x) => x !== d) });
        }
    };

    const moveDone = async (d: Done, to: Place) => {
        const name = await move(d, to);

        if (name) {
            const now = { ...d, name, kind: to.kind, place: to.id, title: nameOf(to) };

            setAnswer((a) => a && { ...a, done: a.done.map((x) => (x === d ? now : x)) });
        }
    };

    const turn = (changes: { memory_on?: boolean; memory_levels?: MemoryLevel[] }) =>
        void api<{ workspaces: Workspace[] }>("PATCH", `/workspaces/${workspace.id}`, changes).then(
            async (r) => {
                onSwitched(r.workspaces);
                setAll(await api<All>("GET", `${base}${chat ? `?chat=${chat}` : ""}`));
            },
            (e: Error) => setError(e.message)
        );

    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const fits = (m: Item) => words.every((w) => `${m.name} ${m.headline} ${m.text}`.toLowerCase().includes(w));

    const row = (m: Item, above = false) => (
        <li
            key={m.name}
            className={above ? "above" : ""}
            onContextMenu={(e) => !above && editing !== m.name && openMenu(e, menu(m))}
        >
            {editing === m.name ? (
                <Editor
                    old={m}
                    onCancel={() => setEditing(null)}
                    onSave={(next) =>
                        void send("PATCH", `/${m.name}`, next).then((r) => r !== null && setEditing(null))
                    }
                />
            ) : (
                <>
                    <span className="memory-name" title={m.by === "model" ? "Written by the model" : "Written by you"}>
                        {m.name}
                    </span>
                    {above || !places.find((p) => p.id === m.place)?.change ? (
                        <p>{m.text}</p>
                    ) : (
                        <button type="button" className="memory-text" title="Change" onClick={() => setEditing(m.name)}>
                            {m.headline !== m.text && <b>{m.headline}</b>}
                            {m.text}
                        </button>
                    )}
                    {m.always && (
                        <span className="tag" title="Also when others are only headlines">
                            Always in full
                        </span>
                    )}
                    {!above && places.find((p) => p.id === m.place)?.change && (
                        <IconButton
                            icon="more"
                            size={16}
                            label={`More for ${m.name}`}
                            aria-haspopup="menu"
                            onClick={(e) => openMenu(e, menu(m), m.name)}
                        />
                    )}
                </>
            )}
        </li>
    );

    const tree = (parent: string | null, deep: number): React.ReactNode[] =>
        places
            .filter((p) => p.parent === parent || (parent === null && !places.some((x) => x.id === p.parent)))
            .flatMap((p) => [
                <button
                    key={p.id}
                    type="button"
                    className={p.on ? "" : "off"}
                    aria-current={p.id === here?.id}
                    style={{ "--deep": deep } as React.CSSProperties}
                    title={p.on ? p.name : `${p.name}: switched off`}
                    onClick={() => {
                        setAt(p.id);
                        setEditing(null);
                    }}
                >
                    <Icon name={LEVELS[p.kind].icon} size={15} />
                    <span>{nameOf(p)}</span>
                    <small>{p.on ? p.count || "" : "off"}</small>
                </button>,
                ...tree(p.id, deep + 1)
            ]);

    const used = chain.filter((p) => p.on).reduce((sum, p) => sum + p.tokens, 0);
    const over = !!all && used > all.budget;
    const hits = words.length ? places.flatMap((p) => p.memories).filter(fits) : null;
    const higher = chain.slice(0, -1).flatMap((p) => p.memories);
    const cut = chain[0]?.inherit === false ? chain[0] : null;
    const reads = cut ? null : chain.findLast((p) => !p.contribute);
    const canTell = places.some((p) => p.on && p.change);

    return (
        <div className="stage memories-page">
            <header>
                {onChats && <IconButton icon="sidebar" size={18} label="Show chats" onClick={onChats} />}
                <h2>
                    Memories<small>{workspace.name}</small>
                </h2>
                <input
                    type="search"
                    aria-label="Search the memories"
                    placeholder="Search"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                />
                <IconButton icon="close" size={18} label="Back to the chat" onClick={onClose} />
            </header>
            <div className="memories-body">
                {canTell && (
                    <section className="tell" aria-label="Tell it something">
                        <form onSubmit={(e) => void tell(e)}>
                            <textarea
                                rows={2}
                                maxLength={4000}
                                aria-label="Something to remember"
                                placeholder="Tell me something to remember, such as “I like using computers”"
                                value={said}
                                disabled={thinking}
                                onChange={(e) => setSaid(e.target.value)}
                                onKeyDown={(e) => {
                                    if (e.key === "Enter" && !e.shiftKey) {
                                        void tell(e);
                                    }
                                }}
                            />
                            <button type="submit" className="primary" disabled={!said.trim() || thinking}>
                                {thinking ? "Sorting…" : "Remember"}
                            </button>
                        </form>
                        <p className={`hint ${thinking ? "shimmer" : ""}`} aria-live="polite">
                            {thinking
                                ? "The model looks for the right place"
                                : "The model picks the level and changes what is there already. You can also ask what it knows, or tell it to forget."}
                        </p>
                        {answer && (
                            <div className="tell-answer" role="status">
                                {answer.say && <p>{answer.say}</p>}
                                <ul>
                                    {answer.done.map((d) => (
                                        <li key={d.name}>
                                            <Icon name={LEVELS[d.kind].icon} size={15} />
                                            <span>
                                                <small>{`${DID[d.do]} · ${d.title}`}</small>
                                                {d.text || d.before?.text}
                                            </span>
                                            {d.do === "save" && targets(d, () => {}).length > 0 && (
                                                <button
                                                    type="button"
                                                    aria-haspopup="menu"
                                                    onClick={(e) =>
                                                        openMenu(
                                                            e,
                                                            targets(d, (to) => void moveDone(d, to)),
                                                            "Move to"
                                                        )
                                                    }
                                                >
                                                    Move to…
                                                </button>
                                            )}
                                            {d.do !== "there" && (
                                                <button type="button" onClick={() => void takeBack(d)}>
                                                    Undo
                                                </button>
                                            )}
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        )}
                    </section>
                )}
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                        {unsorted && here?.on && here.change && unsorted.length <= LONGEST && (
                            <button
                                type="button"
                                onClick={() =>
                                    void add(here.kind, here.id, { text: unsorted }).then((name) => {
                                        if (name) {
                                            setUnsorted("");
                                            setSaid("");
                                        }
                                    })
                                }
                            >
                                {`Save it as it is, to ${nameOf(here)}`}
                            </button>
                        )}
                    </p>
                )}
                {all && here && (
                    <div className="memories-columns">
                        <nav aria-label="Places">
                            {tree(null, 0)}
                            {all.own && (
                                <Fold id="memory-levels" title="What is remembered">
                                    <Switch
                                        label="Memories"
                                        hint="Off hides them all. Nothing is deleted."
                                        checked={all.on}
                                        onChange={(memory_on) => turn({ memory_on })}
                                    />
                                    {all.on &&
                                        (Object.keys(LEVELS) as MemoryLevel[]).map((level) => (
                                            <Switch
                                                key={level}
                                                label={LEVELS[level].name}
                                                hint={LEVELS[level].about}
                                                checked={all.levels.includes(level)}
                                                onChange={(on) =>
                                                    turn({
                                                        memory_levels: on
                                                            ? [...all.levels, level]
                                                            : all.levels.filter((l) => l !== level)
                                                    })
                                                }
                                            />
                                        ))}
                                </Fold>
                            )}
                        </nav>
                        <section aria-label={hits ? "Found" : nameOf(here)}>
                            {hits ? (
                                <>
                                    <h3>{`${hits.length} found`}</h3>
                                    <ul className="memories">{hits.map((m) => row(m))}</ul>
                                </>
                            ) : (
                                <>
                                    <h3>
                                        <Icon name={LEVELS[here.kind].icon} size={17} />
                                        <span>{nameOf(here)}</span>
                                        <small>{LEVELS[here.kind].about}</small>
                                    </h3>
                                    {(cut || reads) && (
                                        <p className="hint">
                                            {cut
                                                ? `${nameOf(cut)} inherits nothing, so what is remembered above it is not used here.`
                                                : `The model saves nothing above ${reads === here ? "this" : nameOf(reads!)}, and only reads it.`}
                                            {" Change it in the properties."}
                                        </p>
                                    )}
                                    {here.on ? (
                                        <>
                                            <div className="budget" data-over={over}>
                                                <span
                                                    className="budget-bar"
                                                    role="img"
                                                    aria-label={`${used} of ${all.budget} tokens`}
                                                    style={
                                                        {
                                                            "--done": `${Math.min(100, (used / all.budget) * 100)}%`
                                                        } as React.CSSProperties
                                                    }
                                                />
                                                <small>
                                                    {`${used.toLocaleString()} of ${all.budget.toLocaleString()} tokens`}
                                                    {over
                                                        ? ". The model gets headlines, and reads the rest when it needs it"
                                                        : ", all in full"}
                                                </small>
                                            </div>
                                            <ul className="memories" aria-label="Memories">
                                                {here.memories.map((m) => row(m))}
                                                {!here.memories.length && editing !== "new" && (
                                                    <li className="nothing">Nothing is remembered here yet.</li>
                                                )}
                                                {editing === "new" && (
                                                    <li>
                                                        <Editor
                                                            onCancel={() => setEditing(null)}
                                                            onSave={(m) =>
                                                                void add(here.kind, here.id, m).then(
                                                                    (name) => name && setEditing(null)
                                                                )
                                                            }
                                                        />
                                                    </li>
                                                )}
                                            </ul>
                                            {here.change && editing !== "new" && (
                                                <button type="button" onClick={() => setEditing("new")}>
                                                    <Icon name="plus" size={14} />
                                                    Add a memory
                                                </button>
                                            )}
                                        </>
                                    ) : (
                                        <p className="hint">
                                            {here.count
                                                ? `This level is switched off. ${here.count === 1 ? "One memory is" : `${here.count} memories are`} kept, and the model does not get ${here.count === 1 ? "it" : "them"}.`
                                                : "This level is switched off."}
                                        </p>
                                    )}
                                    {higher.length > 0 && (
                                        <Fold id="memories-above" title={`From above (${higher.length})`}>
                                            <ul className="memories">{higher.map((m) => row(m, true))}</ul>
                                        </Fold>
                                    )}
                                    {given?.text && (
                                        <Fold id="memories-given" title="What the model gets">
                                            <pre className="memories-given">{given.text}</pre>
                                        </Fold>
                                    )}
                                </>
                            )}
                        </section>
                    </div>
                )}
            </div>
            {undo && (
                <p className="memories-undo" role="status">
                    {undo.text}
                    <button
                        type="button"
                        onClick={() => {
                            undo.back();
                            setUndo(null);
                        }}
                    >
                        Undo
                    </button>
                    <IconButton icon="close" size={13} label="Put away" onClick={() => setUndo(null)} />
                </p>
            )}
        </div>
    );
}
