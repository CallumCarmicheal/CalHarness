import { goOwnWay, useTold } from "./foldAll";
import { createContext, useContext, useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import { EditContext, PictureToolsContext, type Use, nameOf, numbered, numberOf } from "./tags";
import type { Extra, MadePart, Message } from "./types";
import { Confirm, IconButton, Picture } from "./ui";

type Share = (extra: string, shared: boolean) => void;

export interface Progress {
    /** From 0 to 1. */
    share?: number;
    note?: string;
    picture?: string;
}

/** A component that shows what it started says so here, so that it is not below the reply too. */
export const ClaimContext = createContext<((source: string) => () => void) | null>(null);
export const claimOf = (e: { plugin: string; source?: string }) => (e.source ? `${e.plugin}\n${e.source}` : "");

/** How far something is. Asked for only while it is looked at, and kept nowhere. */
export function useProgress(message = "", extra = ""): Progress | null {
    const [now, setNow] = useState<Progress | null>(null);

    useEffect(() => {
        if (!message) {
            return;
        }

        let timer = 0;
        let here = true;

        const ask = async () => {
            if (!document.hidden) {
                const all = await api<Record<string, Progress>>("GET", `/messages/${message}/progress`).catch(
                    () => null
                );

                if (here && all?.[extra]) {
                    setNow(all[extra]);
                }
            }

            if (here) {
                timer = window.setTimeout(() => void ask(), 1000);
            }
        };

        void ask();

        return () => {
            here = false;
            clearTimeout(timer);
            setNow(null);
        };
    }, [message, extra]);

    return now;
}

/** The same of everything in these messages, by its id, with one question for each message however much waits. */
export function useProgressOf(messages: string[]): Record<string, Progress> {
    const [now, setNow] = useState<Record<string, Progress>>({});
    const which = [...new Set(messages)].sort().join();

    useEffect(() => {
        if (!which) {
            return;
        }

        let timer = 0;
        let here = true;

        const ask = async () => {
            if (!document.hidden) {
                const all = await Promise.all(
                    which
                        .split(",")
                        .map((id) => api<Record<string, Progress>>("GET", `/messages/${id}/progress`).catch(() => ({})))
                );

                if (here) {
                    setNow(Object.assign({}, ...all) as Record<string, Progress>);
                }
            }

            if (here) {
                timer = window.setTimeout(() => void ask(), 1000);
            }
        };

        void ask();

        return () => {
            here = false;
            clearTimeout(timer);
        };
    }, [which]);

    return now;
}

export const shareOf = (now?: Progress | null) =>
    typeof now?.share === "number" ? Math.min(1, Math.max(0, now.share)) : null;

/** Stops one that is being made or waits. */
export function useStop(message: string, extra: string) {
    const [stopping, setStopping] = useState(false);
    const [problem, setProblem] = useState("");

    const stop = () => {
        setStopping(true);

        api("POST", `/messages/${message}/extras/${extra}/stop`).then(
            () => setProblem(""),
            (e: Error) => {
                setStopping(false);
                setProblem(e.message);
            }
        );
    };

    return { stop, stopping, problem };
}

/** Tells the large view what came of a picture it was opened on while that was being made. */
export const DONE = "made-done";

export interface Done {
    id: string;
    images: string[];
    alt: string;
    note: string;
}

export function useTellDone(extras: Extra[]) {
    const over = extras.filter((e) => e.status !== "running");
    const stamp = over.map((e) => e.id + e.images.length + (e.preview ?? "")).join();

    useEffect(() => {
        for (const e of over) {
            window.dispatchEvent(
                new CustomEvent<Done>(DONE, {
                    detail: {
                        id: e.id,
                        images: e.images.length ? e.images : e.preview ? [e.preview] : [],
                        alt: e.images.length && !e.partial ? `Made from ${e.label}` : `Not finished: ${e.label}`,
                        note: e.status === "error" ? e.note || "Stopped" : ""
                    }
                })
            );
        }
    }, [stamp]);
}

export function Running({ message, extra, onShare }: { message: string; extra: Extra; onShare?: Share }) {
    const now = useProgress(message, extra.id);
    const { stop, stopping, problem } = useStop(message, extra.id);

    const write = useContext(WriteContext);

    /** What was ticked last shows at once, before the server has told the page. */
    const [sees, setSees] = useState(!!extra.wanted);

    useEffect(() => setSees(!!extra.wanted), [extra.wanted]);

    const share = shareOf(now);

    return (
        <div className="making">
            {now?.picture?.startsWith("data:image/") && (
                <img src={now.picture} alt="How it looks so far" data-live={`${message} ${extra.id}`} />
            )}
            <p role="status">
                <span className="shimmer">{extra.title}…</span>
                {now?.note && <small>{now.note}</small>}
                {share !== null && <small>{Math.round(share * 100)}%</small>}
                <button type="button" className="link" disabled={stopping} onClick={stop}>
                    {stopping ? "Stopping…" : "Stop"}
                </button>
                {write && extra.tag && (
                    <>
                        <IconButton
                            icon="clip"
                            size={14}
                            label="Attach to your message"
                            onClick={() => write({ message, extra: extra.id, tag: extra.tag!, as: "image" })}
                        />
                        <IconButton
                            icon="hash"
                            size={14}
                            label={`Name it in your message: #${extra.tag}`}
                            onClick={() => write({ message, extra: extra.id, tag: extra.tag!, as: "reference" })}
                        />
                    </>
                )}
            </p>
            {onShare && (extra.wanted !== undefined || !extra.shared) && (
                <label className="may-see" title="It gets the picture at its next step once this is finished">
                    <input
                        type="checkbox"
                        checked={sees}
                        onChange={(e) => {
                            setSees(e.target.checked);
                            onShare(extra.id, e.target.checked);
                        }}
                    />
                    The model can see this image
                </label>
            )}
            {problem && (
                <p className="failed" role="alert">
                    {problem}
                </p>
            )}
            {share !== null && <progress value={share} aria-label={extra.title} />}
        </div>
    );
}

/** Puts something a plugin made or still makes in the message box. Missing where the user may not write. */
export const WriteContext = createContext<((use: Use) => void) | null>(null);

/** Which results are folded, kept in this browser. */
const FOLDED = "folded-pictures";

const foldedNow = (): string[] => {
    try {
        return JSON.parse(localStorage.getItem(FOLDED) ?? "[]") as string[];
    } catch {
        return [];
    }
};

/** What plugins made from this reply, side by side. */
export function Extras({
    message,
    chat,
    extras,
    titled = true,
    onShare,
    folds = false
}: {
    /** What they belong to is folded, so they are too. After that they are as they were. */
    folds?: boolean;
    message: string;
    /** The open chat, where all can be folded at once. */
    chat?: string;
    extras: Extra[];
    /** Say what each belongs to. */
    titled?: boolean;
    /** Missing in a copy. */
    onShare?: Share;
}) {
    const write = useContext(WriteContext);
    const may = useContext(DeleteContext);
    const editor = useContext(EditContext);
    const toolsOf = useContext(PictureToolsContext);

    /** What the plugin itself offers for one picture. */
    const more = (e: Extra, tag: string, name = "") =>
        toolsOf({ ...e, message, extra: e.id, tag }).map((t) => (
            <IconButton
                key={t.id}
                icon={t.icon}
                size={15}
                label={`${t.label}${t.hint ? `\n${t.hint}` : ""}`}
                aria-label={`${t.label}${name}`}
                onClick={t.run}
            />
        ));

    const place = `${message} ${extras[0]?.source ?? ""}`;

    useTellDone(extras);
    const [shut, setShut] = useState(() => foldedNow().includes(place));
    const [about, setAbout] = useState<string | null>(null);

    const fold = (to: boolean) => {
        const rest = foldedNow().filter((f) => f !== place);

        localStorage.setItem(FOLDED, JSON.stringify(to ? [...rest, place].slice(-300) : rest));
        setShut(to);
    };

    const [peek, setPeek] = useState(false); // Opened alone, while the rest is folded.

    useEffect(() => {
        if (!folds) {
            setPeek(false);
        }
    }, [folds]);

    const pictures = extras.reduce((n, e) => n + e.images.length, 0);
    const running = extras.filter((e) => e.status === "running").length;

    const plugin = extras[0]?.plugin ?? "";
    const all = useTold(chat, plugin, "pictures", place);

    const folded = (all ?? (folds ? !peek : shut)) && pictures > 0; // Without a picture there is no line to open it with.
    const told = extras.find((e) => e.id === about);

    const factsOf = (e: Extra) => [
        ...(e.tag ? [["Id", `#${nameOf(e)}`]] : []),
        ...(e.seconds ? [["Time", `${e.seconds} s`]] : []),
        ...(e.from?.length ? [["Edited from", e.from.map((p) => `#${p.tag}`).join(", ")]] : []),
        ...Object.entries(e.data ?? {})
    ];

    return (
        <div className="extras">
            {pictures > 0 && (
                <button
                    type="button"
                    className="fold-pictures"
                    aria-expanded={!folded}
                    onClick={() => {
                        goOwnWay(chat, plugin, "pictures", [place]);
                        fold(!folded);

                        if (folds) {
                            setPeek(folded);
                        } /* The last press counts, also once the rest is open again. */
                    }}
                >
                    <Icon name={folded ? "right" : "down"} size={13} />
                    {pictures} {pictures === 1 ? "picture" : "pictures"}
                    {folded && running > 0 && `, ${running} in progress`}
                </button>
            )}
            {!folded && (
                <div className={`collage ${pictures + running === 1 ? "single" : pictures > 2 ? "many" : ""}`}>
                    {extras.map((e) => {
                        const shared = e.shared !== false;

                        return (
                            <section
                                key={e.id}
                                className={`extra ${e.partial ? "partial" : e.status}`}
                                aria-label={e.title}
                            >
                                {e.status === "running" ? (
                                    <Running message={message} extra={e} onShare={onShare} />
                                ) : (
                                    e.preview && (
                                        <span className="unfinished">
                                            <Picture src={e.preview} alt={`Not finished: ${e.label}`} />
                                        </span>
                                    )
                                )}
                                {e.status !== "running" && (e.note || !e.images.length) && (
                                    <div className="told">
                                        <p
                                            className={e.status === "error" && !e.stopped ? "failed" : "hint"}
                                            role={e.status === "error" ? (e.stopped ? "status" : "alert") : undefined}
                                        >
                                            {e.note || "Finished."}
                                        </p>
                                        {e.status === "error" && !e.partial && onShare && (
                                            <Dismiss message={message} extra={e} />
                                        )}
                                    </div>
                                )}
                                {e.images.length > 0 && (
                                    <div className="tool-images">
                                        {e.images.map((url, i) => {
                                            const picture = (
                                                <Picture
                                                    key={url}
                                                    src={url}
                                                    alt={`${e.partial ? "Not finished:" : "Made from"} ${e.label}`}
                                                />
                                            );

                                            const n = numberOf(e, i);
                                            const tag = numbered(e, i);

                                            if (e.partial) {
                                                return (
                                                    <span key={url} className="unfinished">
                                                        {picture}
                                                    </span>
                                                );
                                            }

                                            if ((e.images.length === 1 && !e.numbers) || !onShare) {
                                                return picture;
                                            }

                                            const seed = String(e.data?.Seeds ?? "").split(", ")[
                                                n - numberOf({ tag: e.tag }, 0)
                                            ];

                                            return (
                                                <span key={url} className="one-of">
                                                    {picture}
                                                    <small title={seed ? `Seed ${seed}` : undefined}>{n}</small>
                                                    <span>
                                                        {write && e.tag && (
                                                            <IconButton
                                                                icon="hash"
                                                                size={15}
                                                                label={`Name only this picture in your message\n#${tag}${seed ? `, seed ${seed}` : ""}`}
                                                                aria-label={`Name picture ${n} in your message`}
                                                                onClick={() =>
                                                                    write({
                                                                        message,
                                                                        extra: e.id,
                                                                        tag,
                                                                        as: "reference"
                                                                    })
                                                                }
                                                            />
                                                        )}
                                                        {editor && e.tag && (
                                                            <IconButton
                                                                icon="edit"
                                                                size={15}
                                                                label={editor.label}
                                                                title={editor.hint}
                                                                aria-label={`Edit picture ${n}`}
                                                                onClick={() => editor.edit(tag)}
                                                            />
                                                        )}
                                                        {e.tag && more(e, tag, `: picture ${n}`)}
                                                        {may && (
                                                            <DeletePicture
                                                                message={message}
                                                                extra={e}
                                                                url={url}
                                                                label={`Delete picture ${n}`}
                                                            />
                                                        )}
                                                    </span>
                                                </span>
                                            );
                                        })}
                                        {e.sheet && (
                                            <span className="one-of sheet">
                                                <Picture src={e.sheet} alt={`All pictures of ${e.label} in one`} />
                                                <small>Grid</small>
                                            </span>
                                        )}
                                    </div>
                                )}
                                {e.status === "error" && e.again && onShare && <Again message={message} extra={e} />}
                                {titled && e.source && e.status === "done" && <p className="hint">{e.label}</p>}
                                {titled && e.status === "done" && !!e.from?.length && (
                                    <p className="edited-from">
                                        <span>Edited from</span>
                                        {e.from.map((p) =>
                                            p.url ? (
                                                <Picture key={p.tag} src={p.url} alt={`Before: ${p.label}`} />
                                            ) : (
                                                <small key={p.tag}>#{p.tag}, which was deleted</small>
                                            )
                                        )}
                                    </p>
                                )}
                                {(e.status === "done" || e.partial) && (
                                    <div className="made">
                                        {factsOf(e).length > 0 && (
                                            <button
                                                type="button"
                                                className="link"
                                                aria-expanded={about === e.id}
                                                title="How it was made"
                                                onClick={() => setAbout(about === e.id ? null : e.id)}
                                            >
                                                {(e.partial
                                                    ? []
                                                    : [
                                                          e.seconds && `${e.seconds} s`,
                                                          e.data?.Seed !== undefined && `Seed ${e.data.Seed}`
                                                      ]
                                                )
                                                    .filter(Boolean)
                                                    .join(" · ") || "How it was made"}
                                            </button>
                                        )}
                                        {onShare &&
                                            e.images.length > 0 &&
                                            (e.attached ? (
                                                <span
                                                    className="hint"
                                                    title="It went with a message of yours, with the question to review it, or into a reply that was being written."
                                                >
                                                    The model has it
                                                </span>
                                            ) : (
                                                <IconButton
                                                    icon={shared ? "eye" : "eyeOff"}
                                                    size={15}
                                                    aria-pressed={shared}
                                                    label={shared ? "Hide from the model" : "Show to the model"}
                                                    onClick={() => onShare(e.id, !shared)}
                                                />
                                            ))}
                                        {onShare && write && e.tag && e.images.length > 0 && (
                                            <>
                                                <IconButton
                                                    icon="clip"
                                                    size={15}
                                                    label="Attach to your message"
                                                    onClick={() =>
                                                        write({ message, extra: e.id, tag: nameOf(e), as: "image" })
                                                    }
                                                />
                                                <IconButton
                                                    icon="hash"
                                                    size={15}
                                                    label={
                                                        e.images.length > 1
                                                            ? `Name these ${e.images.length} pictures together in your message\n#${nameOf(e)}`
                                                            : `Name it in your message\n#${nameOf(e)}`
                                                    }
                                                    aria-label={
                                                        e.images.length > 1
                                                            ? "Name all in your message"
                                                            : "Name it in your message"
                                                    }
                                                    onClick={() =>
                                                        write({ message, extra: e.id, tag: nameOf(e), as: "reference" })
                                                    }
                                                />
                                            </>
                                        )}
                                        {onShare &&
                                            editor &&
                                            e.tag &&
                                            !e.partial &&
                                            e.images.length === 1 &&
                                            !e.numbers && (
                                                <IconButton
                                                    icon="edit"
                                                    size={15}
                                                    label={editor.label}
                                                    title={editor.hint}
                                                    onClick={() => editor.edit(nameOf(e))}
                                                />
                                            )}
                                        {onShare && e.tag && e.images.length === 1 && !e.numbers && more(e, nameOf(e))}
                                        {onShare && may && e.images.length > 0 && (
                                            <DeletePicture message={message} extra={e} />
                                        )}
                                    </div>
                                )}
                            </section>
                        );
                    })}
                </div>
            )}
            {!folded && told && <MadeFacts label="How it was made" facts={factsOf(told)} />}
        </div>
    );
}

/** What a picture was made with: the seed, the size and the rest. */
export const MadeFacts = ({ facts, label }: { facts: (string | number)[][]; label?: string }) => (
    <dl className="made-facts" aria-label={label}>
        {facts.map(([name, value]) => (
            <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
            </div>
        ))}
    </dl>
);

/** Whether the user may delete pictures here. */
export const DeleteContext = createContext(false);

/** Deletes one picture, or all from one start, here and in the Library. */
export function DeletePicture({
    message,
    extra,
    url,
    label,
    onGone
}: {
    message: string;
    extra: Extra;
    url?: string;
    label?: string;
    onGone?: () => void;
}) {
    const [asking, setAsking] = useState(false);
    const [problem, setProblem] = useState("");

    const many = !url && extra.images.length > 1;

    const drop = () => {
        api("DELETE", `/messages/${message}/extras/${extra.id}/pictures/${url ? url.split("/").pop() : "all"}`).then(
            onGone,
            (e: Error) => setProblem(e.message)
        );
    };

    return (
        <>
            <IconButton
                icon="trash"
                size={15}
                label={label ?? (many ? `Delete these ${extra.images.length} pictures` : "Delete the picture")}
                onClick={() => setAsking(true)}
            />
            {problem && (
                <span className="failed" role="alert">
                    {problem}
                </span>
            )}
            {asking && (
                <Confirm
                    onClose={() => setAsking(false)}
                    request={{
                        title: many ? `Delete these ${extra.images.length} pictures?` : "Delete this picture?",
                        action: "Delete",
                        run: drop,
                        text: `${many ? "They are" : "It is"} removed from this chat and from the Library. This cannot be undone. What Forge or another program saved in its own folder stays there.`
                    }}
                />
            )}
        </>
    );
}

/** Takes away what went wrong. */
function Dismiss({ message, extra }: { message: string; extra: Extra }) {
    const [busy, setBusy] = useState(false);
    const [problem, setProblem] = useState("");

    const drop = () => {
        setBusy(true);

        api("DELETE", `/messages/${message}/extras/${extra.id}`).catch((e: Error) => {
            setBusy(false);
            setProblem(e.message);
        });
    };

    return (
        <>
            <IconButton icon="close" size={14} label="Remove this note" disabled={busy} onClick={drop} />
            {problem && (
                <span className="failed" role="alert">
                    {problem}
                </span>
            )}
        </>
    );
}

/** For something that was cut off or went wrong. */
export function Again({ message, extra }: { message: string; extra: Extra }) {
    const [busy, setBusy] = useState(false);
    const [problem, setProblem] = useState("");

    const seed = extra.again?.saved?.body?.seed;

    return (
        <p className="again">
            <button
                type="button"
                disabled={busy}
                title="With the same prompt, settings and seed"
                onClick={() => {
                    setBusy(true);

                    api("POST", `/messages/${message}/extras/${extra.id}/again`).then(
                        () => setProblem(""),
                        (e: Error) => {
                            setBusy(false);
                            setProblem(e.message);
                        }
                    );
                }}
            >
                <Icon name="retry" size={14} />
                Run it again
            </button>
            {seed !== undefined && <small>Seed {seed}</small>}
            {problem && (
                <span className="failed" role="alert">
                    {problem}
                </span>
            )}
        </p>
    );
}

/** Something a waiting message goes with, as it looks right now. */
export function MadePreview({ part }: { part: MadePart }) {
    return part.status === "running" ? (
        <Growing part={part} />
    ) : part.images?.length ? (
        <span className="made-preview" data-hint={part.name || "Picture"} data-pictures={JSON.stringify(part.images)}>
            {part.images.slice(0, 4).map((url) => (
                <Picture key={url} src={url} alt={part.name || "Picture"} />
            ))}
        </span>
    ) : (
        <span className="made-preview failed">No picture</span>
    );
}

function Growing({ part }: { part: MadePart }) {
    const now = useProgress(part.message, part.extra);
    const share = typeof now?.share === "number" ? Math.min(1, Math.max(0, now.share)) : null;

    return (
        <span className="made-preview growing" title={now?.note || "Waiting for its turn"}>
            {now?.picture?.startsWith("data:image/") ? (
                <img src={now.picture} alt="How it looks so far" data-live={`${part.message} ${part.extra}`} />
            ) : (
                <Icon name="picture" size={20} />
            )}
            <progress
                {...(share === null ? {} : { value: share })}
                aria-label={`Making ${part.name || "the picture"}`}
            />
        </span>
    );
}

/** The same for one component of a plugin, at its own place. */
export function Results({
    message,
    plugin,
    source,
    onShare,
    folded
}: {
    message: Message;
    plugin: string;
    source: string;
    onShare: Share;
    folded?: boolean;
}) {
    const claim = useContext(ClaimContext);

    useEffect(() => claim?.(claimOf({ plugin, source })), [claim, plugin, source]);
    const mine = (message.extras ?? []).filter((e) => e.plugin === plugin && e.source === source);

    return mine.length ? (
        <Extras
            message={message.id}
            chat={message.chat_id}
            extras={mine}
            titled={false}
            folds={folded}
            onShare={message.chat_id ? onShare : undefined}
        />
    ) : null;
}
