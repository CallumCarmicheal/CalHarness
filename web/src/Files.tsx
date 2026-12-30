/** Lists of files to choose from: what no chat uses, what is left on the disk, and what goes with a chat. */
import { chatLink } from "./newTab";
import { weight } from "./compress";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { ago } from "./unread";
import { Icon } from "./icons";
import type { Chat } from "./types";
import { Dialog, Picture } from "./ui";

/** Where a file is used, as far as this user may know. */
export interface Uses {
    /** By item, the chats that can be opened. */
    uses: Record<string, string[]>;
    /** By item, how many more there are that cannot be opened now. */
    hidden: Record<string, number>;
    chats: Record<string, string>;
}

interface Item {
    id: string;
    path: string;
    kind: "text" | "image";
    url: string | null;
    size: number;
    start: string;
    keep: string;
    updated_at: number;
}

interface Stray {
    name: string;
    kind: "text" | "image";
    size: number;
    changed: number;
}

/** One line of a list. */
interface File {
    id: string;
    name: string;
    kind: "text" | "image";
    url: string | null;
    facts: string[];
    start?: string;
    used?: { chats: [string, string][]; hidden: number };
}

const nameOf = (path: string) => path.split("/").pop()!;
const many = (n: number, what: string) => `${n.toLocaleString()} ${what}${n === 1 ? "" : "s"}`;

/** "14 images, 12 text files" */
export const kinds = (files: { kind: string }[]) => {
    const images = files.filter((f) => f.kind === "image").length;
    const texts = files.length - images;

    return [images && many(images, "image"), texts && many(texts, "text file")].filter(Boolean).join(", ") || "None";
};

/** Which of a list are chosen, by mouse and keyboard as in a file manager: Ctrl adds one, Shift everything up to it. */
export function useChosen(list: string[] | { current: string[] }) {
    const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set());
    const last = useRef<string | null>(null);

    const pick = useCallback(
        (id: string, range: boolean) =>
            setChosen((old) => {
                const order = Array.isArray(list) ? list : list.current;

                const now = new Set(old);
                const from = last.current === null ? -1 : order.indexOf(last.current);
                const to = order.indexOf(id);

                if (range && from >= 0) {
                    const on = old.has(order[from]); // As the one it began with is.

                    for (const one of order.slice(Math.min(from, to), Math.max(from, to) + 1)) {
                        if (on) {
                            now.add(one);
                        } else {
                            now.delete(one);
                        }
                    }
                } else {
                    if (now.has(id)) {
                        now.delete(id);
                    } else {
                        now.add(id);
                    }

                    last.current = id;
                }

                return now;
            }),
        [list]
    );

    const set = useCallback((ids: Iterable<string>) => {
        last.current = null;
        setChosen(new Set(ids));
    }, []);

    return { chosen, pick, set };
}

export const chatsOf = ({ chats, hidden }: { chats: unknown[]; hidden: number }) =>
    chats.length + hidden ? `In ${many(chats.length + hidden, "chat")}` : "";

/** The chats that use something. Each opens. */
export function UsedIn({
    chats,
    hidden,
    onChat
}: {
    chats: [string, string][];
    hidden: number;
    onChat?: (id: string) => void;
}) {
    return (
        <ul className="used-in">
            {chats.map(([id, title]) => (
                <li key={id}>
                    {onChat ? (
                        <button type="button" className="link" {...chatLink(id)} onClick={() => onChat(id)}>
                            <Icon name="chats" size={13} />
                            {title}
                        </button>
                    ) : (
                        <span>
                            <Icon name="chats" size={13} />
                            {title}
                        </span>
                    )}
                </li>
            ))}
            {hidden > 0 && (
                <li>
                    <span>
                        <Icon name="lock" size={13} />
                        {many(hidden, "chat")} that you cannot open now
                    </span>
                </li>
            )}
        </ul>
    );
}

function Line({
    file,
    checked,
    onPick,
    onChat,
    onLook
}: {
    file: File;
    checked?: boolean;
    onPick?: (range: boolean) => void;
    onChat?: (id: string) => void;
    onLook?: (file: File) => Promise<string>;
}) {
    const [text, setText] = useState<string | null>(null);
    const range = useRef(false);

    return (
        <li className={checked ? "chosen" : undefined}>
            <div
                className="file-line"
                onMouseDown={(e) => {
                    if (e.shiftKey) {
                        e.preventDefault();
                    } /* Or it marks the text. */
                }}
                onClick={(e) => {
                    if (onPick && !(e.target as Element).closest("button, input, a")) {
                        onPick(e.shiftKey);
                    }
                }}
            >
                {onPick && (
                    <input
                        type="checkbox"
                        aria-label={file.name}
                        checked={!!checked}
                        onClick={(e) => {
                            range.current = e.shiftKey;
                        }}
                        onChange={() => {
                            onPick(range.current);
                            range.current = false;
                        }}
                    />
                )}
                {file.url ? (
                    <Picture src={file.url} alt={file.name} />
                ) : (
                    <Icon name={file.kind === "image" ? "picture" : "text"} size={18} />
                )}
                <span>
                    <b title={file.name}>{file.name}</b>
                    <small>{file.facts.filter(Boolean).join(" · ")}</small>
                </span>
                {file.kind === "text" && onLook && (
                    <button
                        type="button"
                        className="link"
                        aria-expanded={text !== null}
                        onClick={() => {
                            if (text !== null) {
                                setText(null);
                            } else {
                                void onLook(file).then(setText, (e: Error) => setText(e.message));
                            }
                        }}
                    >
                        {text === null ? "View" : "Hide"}
                    </button>
                )}
            </div>
            {file.used && file.used.chats.length + file.used.hidden > 0 && <UsedIn {...file.used} onChat={onChat} />}
            {text !== null && (
                <pre className="file-text" tabIndex={0}>
                    {text || "It is empty."}
                </pre>
            )}
        </li>
    );
}

const lookAtItem = (file: File) => api<{ text: string | null }>("GET", `/library/${file.id}`).then((i) => i.text ?? "");

/** Files with a tick each. */
function Ticks({
    files,
    chosen,
    pick,
    set,
    onLook
}: {
    files: File[];
    chosen: ReadonlySet<string>;
    pick: (id: string, range: boolean) => void;
    set: (ids: Iterable<string>) => void;
    onLook: (file: File) => Promise<string>;
}) {
    const some = files.filter((f) => chosen.has(f.id)).length;
    const others = [...chosen].filter((id) => !files.some((f) => f.id === id));

    return (
        <>
            <label className="file-all">
                <input
                    type="checkbox"
                    checked={some === files.length}
                    ref={(el) => {
                        if (el) {
                            el.indeterminate = some > 0 && some < files.length;
                        }
                    }}
                    onChange={() => set(some === files.length ? others : [...others, ...files.map((f) => f.id)])}
                />
                <span>
                    {some
                        ? `${some.toLocaleString()} of ${files.length.toLocaleString()} chosen`
                        : `Choose all ${files.length.toLocaleString()}`}
                </span>
            </label>
            <ul className="file-list">
                {files.map((f) => (
                    <Line
                        key={f.id}
                        file={f}
                        checked={chosen.has(f.id)}
                        onPick={(range) => pick(f.id, range)}
                        onLook={onLook}
                    />
                ))}
            </ul>
        </>
    );
}

interface Heap {
    title: string;
    hint: string;
    files: File[];
    look: (file: File) => Promise<string>;
}

/** A window with one or more heaps of files, some of them ticked. What is ticked goes for good. */
function Cleaning({
    title,
    heaps,
    ticked,
    note,
    size,
    onDelete,
    onClose
}: {
    title: string;
    heaps: Heap[] | null;
    ticked: string[];
    note?: ReactNode;
    size: (ids: ReadonlySet<string>) => string;
    onDelete: (ids: string[]) => Promise<void>;
    onClose: () => void;
}) {
    const order = (heaps ?? []).flatMap((h) => h.files.map((f) => f.id));
    const { chosen, pick, set } = useChosen(order);

    const [sure, setSure] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");

    useEffect(() => {
        set(ticked);
    }, [ticked, set]);

    const files = (heaps ?? []).flatMap((h) => h.files).filter((f) => chosen.has(f.id));

    const go = () => {
        setBusy(true);
        setError("");

        void onDelete(files.map((f) => f.id)).then(
            () => {
                setBusy(false);
                setSure(false);
            },
            (e: Error) => {
                setBusy(false);
                setSure(false);
                setError(e.message);
            }
        );
    };

    return (
        <Dialog title={title} wide className="cleaning" onClose={onClose}>
            <div className="cleaning-body">
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                {!heaps ? (
                    <p className="hint">Looking through your chats…</p>
                ) : !order.length ? (
                    <p className="cleaning-none">
                        <Icon name="check" size={18} />
                        Nothing is left over.
                    </p>
                ) : (
                    heaps
                        .filter((h) => h.files.length)
                        .map((h) => (
                            <section key={h.title} aria-label={h.title}>
                                <h3>
                                    {h.title} <small>{kinds(h.files)}</small>
                                </h3>
                                <p className="hint">{h.hint}</p>
                                <Ticks files={h.files} chosen={chosen} pick={pick} set={set} onLook={h.look} />
                            </section>
                        ))
                )}
                {note}
            </div>
            <footer>
                {sure ? (
                    <>
                        <b className="cleaning-sure" role="alert">
                            {kinds(files)} will be deleted for good. This cannot be undone.
                        </b>
                        <button type="button" autoFocus disabled={busy} onClick={() => setSure(false)}>
                            Go back
                        </button>
                        <button type="button" className="danger" disabled={busy} onClick={go}>
                            {busy ? "Deleting…" : "Delete for good"}
                        </button>
                    </>
                ) : (
                    <>
                        <small className="hint">
                            {order.length > 1 && "Shift-click chooses everything up to there."}
                        </small>
                        <button type="button" onClick={onClose}>
                            Close
                        </button>
                        {order.length > 0 && (
                            <button
                                type="button"
                                className="danger"
                                disabled={!files.length}
                                onClick={() => setSure(true)}
                            >
                                {files.length
                                    ? `Delete ${[many(files.length, "file"), size(chosen)].filter(Boolean).join(", ")}…`
                                    : "Delete…"}
                            </button>
                        )}
                    </>
                )}
            </footer>
        </Dialog>
    );
}

const fileOf = (i: Item): File => ({
    id: i.id,
    name: nameOf(i.path),
    kind: i.kind,
    url: i.url,
    facts: [
        i.path.includes("/") ? i.path.slice(0, i.path.lastIndexOf("/")) : "",
        weight(i.size),
        ago(i.updated_at),
        i.keep
    ]
});

/** What is in the Library and in no chat. */
export function UnusedFiles({
    workspace,
    onChanged,
    onClose
}: {
    workspace: string;
    onChanged: () => void;
    onClose: () => void;
}) {
    const [items, setItems] = useState<Item[] | null>(null);
    const [ticked, setTicked] = useState<string[]>([]);

    const [failed, setFailed] = useState("");

    const load = useCallback(
        () =>
            api<{ items: Item[] }>("GET", `/library/unused?workspace=${workspace}`).then(
                (r) => {
                    setItems(r.items);
                    setTicked(r.items.filter((i) => !i.keep && i.kind === "image").map((i) => i.id));
                },
                (e: Error) => setFailed(e.message)
            ),
        [workspace]
    );

    useEffect(() => {
        void load();
    }, [load]);

    const came = (items ?? []).filter((i) => !i.keep);
    const own = (items ?? []).filter((i) => i.keep);

    return (
        <Cleaning
            title="Clean up unused files"
            onClose={onClose}
            ticked={ticked}
            note={
                failed && (
                    <p className="outcome error" role="alert">
                        {failed}
                    </p>
                )
            }
            size={(ids) => weight((items ?? []).filter((i) => ids.has(i.id)).reduce((sum, i) => sum + i.size, 0))}
            heaps={
                items && [
                    {
                        title: "Left from chats",
                        hint: "They came from a chat that is gone or does not show them any more. Pictures are ticked, texts are not.",
                        files: came.map(fileOf),
                        look: lookAtItem
                    },
                    {
                        title: "In no chat, but yours",
                        hint: "You added, moved or changed these, so nothing here is ticked.",
                        files: own.map(fileOf),
                        look: lookAtItem
                    }
                ]
            }
            onDelete={async (ids) => {
                await api("POST", `/library/remove?workspace=${workspace}`, { ids, unused: true });
                onChanged();
                await load();
            }}
        />
    );
}

/** The disk against the database, both ways. */
export function DiskFiles({
    workspace,
    onChanged,
    onClose
}: {
    workspace: string;
    onChanged: () => void;
    onClose: () => void;
}) {
    const [found, setFound] = useState<{ strays: Stray[]; missing: Item[]; view: boolean; all: boolean } | null>(null);
    const [ticked, setTicked] = useState<string[]>([]);

    const [failed, setFailed] = useState("");

    const load = useCallback(
        () =>
            api<NonNullable<typeof found>>("GET", `/library/disk?workspace=${workspace}`).then(
                (r) => {
                    setFound(r);
                    setTicked([...r.strays.map((s) => s.name), ...r.missing.map((i) => i.id)]);
                },
                (e: Error) => setFailed(e.message)
            ),
        [workspace]
    );

    useEffect(() => {
        void load();
    }, [load]);

    const stray = (s: Stray): File => ({
        id: s.name,
        name: s.kind === "image" ? `Picture ${s.name.slice(0, 8)}` : `Text ${s.name.slice(0, 8)}`,
        kind: s.kind,
        url: s.kind === "image" && found!.view ? `/api/library/disk/${s.name}` : null,
        facts: [weight(s.size), ago(s.changed)]
    });

    return (
        <Cleaning
            title="Clean up removed files"
            onClose={onClose}
            ticked={ticked}
            note={
                failed ? (
                    <p className="outcome error" role="alert">
                        {failed}
                    </p>
                ) : (
                    found &&
                    !found.all && (
                        <p className="hint">
                            Files on the disk that nothing knows any more are shown to an administrator.
                        </p>
                    )
                )
            }
            size={(ids) =>
                ((sum) => (sum ? weight(sum) : ""))(
                    (found?.strays ?? []).filter((s) => ids.has(s.name)).reduce((sum, s) => sum + s.size, 0)
                )
            }
            heaps={
                found && [
                    {
                        title: "On the disk, but known nowhere",
                        hint: "Left by something that was deleted. No chat and no Library has them.",
                        files: found.strays.map(stray),
                        look: found.view
                            ? (f) => api<{ text: string }>("GET", `/library/disk/${f.id}`).then((r) => r.text)
                            : async () => "It is not shown, as it may be from another user."
                    },
                    {
                        title: "In the Library, but not on the disk",
                        hint: "Their file is gone, so they cannot be opened. Deleting takes out only the entry.",
                        files: found.missing.map((i) => ({ ...fileOf(i), url: null })),
                        look: async () => "Its file is not on the disk any more."
                    }
                ]
            }
            onDelete={async (ids) => {
                const names = new Set(found!.strays.map((s) => s.name));

                await api("POST", `/library/disk?workspace=${workspace}`, {
                    files: ids.filter((i) => names.has(i)),
                    items: ids.filter((i) => !names.has(i))
                });

                onChanged();
                await load();
            }}
        />
    );
}

type Related = { mine: boolean; go: Item[]; stay: Item[] } & Uses;

const REMEMBERED = "delete-files-too";

/** Asks before a chat is deleted, and shows what it has in the Library. */
export function DeleteChat({
    chat,
    agents,
    onDelete,
    onClose
}: {
    chat: Chat;
    agents: boolean;
    onDelete: (files: boolean) => void;
    onClose: () => void;
}) {
    const [found, setFound] = useState<Related | null>(null);
    const [failed, setFailed] = useState("");

    const [also, setAlso] = useState(() => localStorage.getItem(REMEMBERED) !== "no");
    const [more, setMore] = useState<"go" | "stay" | null>(null);

    useEffect(() => {
        void api<Related>("GET", `/chats/${chat.id}/files`).then(setFound, (e: Error) => setFailed(e.message));
    }, [chat.id]);

    const list = (which: "go" | "stay") =>
        found![which].map((i): File => ({
            ...fileOf(i),
            used: {
                chats: (found!.uses[i.id] ?? []).map((id) => [id, found!.chats[id]]),
                hidden: found!.hidden[i.id] ?? 0
            }
        }));

    const any = !!found && found.go.length + found.stay.length > 0;

    const row = (which: "go" | "stay", title: string) =>
        !!found![which].length && (
            <div className="chat-files">
                <p>
                    <span>{title}</span>
                    <b>{kinds(found![which])}</b>
                    <button
                        type="button"
                        className="link"
                        aria-expanded={more === which}
                        onClick={() => setMore(more === which ? null : which)}
                    >
                        {more === which ? "See less" : "See more"}
                    </button>
                </p>
                {more === which && (
                    <ul className="file-list">
                        {list(which).map((f) => (
                            <Line key={f.id} file={f} onLook={lookAtItem} />
                        ))}
                    </ul>
                )}
            </div>
        );

    return (
        <Dialog title="Delete this chat?" className="delete-chat" onClose={onClose}>
            <p className="confirm-text">
                “{chat.title}” and all its versions are deleted{agents && ", and so are the chats of its agents"}. This
                cannot be undone.
            </p>
            {!found && !failed && <p className="hint">Looking for its files…</p>}
            {failed && (
                <p className="hint" role="alert">
                    Its files could not be looked up, so they stay: {failed}
                </p>
            )}
            {any && (
                <>
                    <label className="confirm-check">
                        <input
                            type="checkbox"
                            checked={also}
                            disabled={!found.go.length}
                            onChange={(e) => {
                                setAlso(e.target.checked);
                                localStorage.setItem(REMEMBERED, e.target.checked ? "yes" : "no");
                            }}
                        />
                        <span>Delete related media if not used elsewhere</span>
                    </label>
                    {also ? (
                        <>
                            {row("go", "Files to delete")}
                            {row("stay", "Files retained")}
                        </>
                    ) : (
                        <p className="hint">
                            All {many(found.go.length + found.stay.length, "file")} stay in the Library.
                        </p>
                    )}
                </>
            )}
            <footer>
                <button type="button" autoFocus onClick={onClose}>
                    Cancel
                </button>
                <button
                    type="button"
                    className="danger"
                    disabled={!found && !failed}
                    onClick={() => {
                        onClose();
                        onDelete(any && also);
                    }}
                >
                    Delete
                </button>
            </footer>
        </Dialog>
    );
}
