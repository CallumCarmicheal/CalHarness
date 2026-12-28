import { useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import type { Chat, Rewrite } from "./types";
import { Choice, Dialog, IconButton } from "./ui";

const KINDS = {
    mine: "My messages",
    replies: "Replies",
    thoughts: "Thoughts and their summaries",
    notes: "Notes of a compaction",
    title: "The title",
    files: "Attached texts"
};

type Kind = keyof typeof KINDS;
/** One in each line: "Forge -> Comfy". */
export const asLines = (words: Rewrite["words"]) => (words ?? []).map(([a, b]) => `${a} -> ${b}`).join("\n");

export const asWords = (lines: string) =>
    lines.split("\n").flatMap((l) => {
        const at = l.match(/^\s*(.+?)\s*(?:->|→)\s*(.*?)\s*$/);

        return at ? [[at[1], at[2]]] : [];
    });

export const lasts = (seconds: number) =>
    seconds < 60
        ? "less than a minute"
        : seconds < 5400
          ? `about ${Math.round(seconds / 60)} minute${Math.round(seconds / 60) === 1 ? "" : "s"}`
          : `about ${Math.round(seconds / 3600)} hours`;

/** What to change, and where. The chat itself stays as it is. */
export function RewriteDialog({
    chat,
    start,
    onClose,
    onMade
}: {
    chat: Chat;
    /** Typed after the command. */
    start: string;
    onClose: () => void;
    onMade: (fork: string) => void;
}) {
    const [way, setWay] = useState<"model" | "find">("model");
    const [text, setText] = useState(start);
    const [find, setFind] = useState({ find: "", with: "", words: false, case: false });
    const [what, setWhat] = useState<ReadonlySet<Kind>>(new Set(["mine", "replies", "thoughts", "notes", "title"]));
    const [found, setFound] = useState<{ places: number; texts: number } | null>(null);
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const body = () => ({ what: [...what], ...(way === "find" ? { find } : { instruction: text }) });
    const count = way === "find" && find.find ? JSON.stringify(body()) : "";

    useEffect(() => {
        setFound(null);

        if (!count) {
            return;
        }

        let now = true;

        const wait = setTimeout(
            () =>
                api<{ places: number; texts: number }>("POST", `/chats/${chat.id}/rewrite`, {
                    ...JSON.parse(count),
                    count: true
                }).then(
                    (r) => {
                        if (now) {
                            setFound(r);
                        }
                    },
                    () => {}
                ),
            250
        );

        return () => {
            now = false;
            clearTimeout(wait);
        };
    }, [count, chat.id]);

    const go = () => {
        setBusy(true);

        api<Chat>("POST", `/chats/${chat.id}/rewrite`, body()).then(
            (made) => onMade(made.id),
            (e: Error) => {
                setError(e.message);
                setBusy(false);
            }
        );
    };

    return (
        <Dialog title="Fork with edits" onClose={onClose} wide className="rewrite">
            <form
                className="fields"
                onSubmit={(e) => {
                    e.preventDefault();
                    go();
                }}
            >
                <p className="hint">
                    This makes a copy of the chat and changes the copy. You see each change before it counts. What tools
                    were called with and what they gave stays as it was.
                </p>
                <Choice
                    label="How"
                    options={{ model: "By the model", find: "Find and replace" }}
                    value={way}
                    onChange={setWay}
                />
                {way === "model" ? (
                    <textarea
                        autoFocus
                        aria-label="What to change"
                        rows={4}
                        maxLength={4000}
                        placeholder="Replace and rewrite all C++ code in this chat with C#"
                        value={text}
                        onChange={(e) => setText(e.target.value)}
                    />
                ) : (
                    <>
                        <input
                            autoFocus
                            type="text"
                            aria-label="Find"
                            placeholder="Find"
                            value={find.find}
                            onChange={(e) => setFind({ ...find, find: e.target.value })}
                        />
                        <input
                            type="text"
                            aria-label="Replace with"
                            placeholder="Replace with"
                            value={find.with}
                            onChange={(e) => setFind({ ...find, with: e.target.value })}
                        />
                        <div className="kinds">
                            <label>
                                <input
                                    type="checkbox"
                                    checked={find.words}
                                    onChange={(e) => setFind({ ...find, words: e.target.checked })}
                                />
                                Whole words
                            </label>
                            <label>
                                <input
                                    type="checkbox"
                                    checked={find.case}
                                    onChange={(e) => setFind({ ...find, case: e.target.checked })}
                                />
                                Upper and lower case as typed
                            </label>
                        </div>
                        {found && (
                            <p className="hint" role="status">
                                {found.places
                                    ? `${found.places} place${found.places === 1 ? "" : "s"} in ${found.texts} text${found.texts === 1 ? "" : "s"}`
                                    : "Nothing has these words"}
                            </p>
                        )}
                    </>
                )}
                <fieldset className="kinds" aria-label="What may change">
                    {(Object.keys(KINDS) as Kind[]).map((k) => (
                        <label key={k}>
                            <input
                                type="checkbox"
                                checked={what.has(k)}
                                onChange={(e) => {
                                    const next = new Set(what);

                                    if (e.target.checked) {
                                        next.add(k);
                                    } else {
                                        next.delete(k);
                                    }

                                    setWhat(next);
                                }}
                            />
                            {KINDS[k]}
                        </label>
                    ))}
                </fieldset>
                {way === "model" && (
                    <p className="hint">
                        The model first goes through the whole chat and says what is touched, and by which rules.
                        Nothing is rewritten before you have seen that.
                    </p>
                )}
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                <div className="look-buttons">
                    <button
                        type="submit"
                        className="primary"
                        disabled={busy || !what.size || (way === "find" ? !found?.places : !text.trim())}
                    >
                        {way === "find" ? "Fork and show the changes" : "Fork and look through it"}
                    </button>
                    <button type="button" onClick={onClose}>
                        Cancel
                    </button>
                </div>
            </form>
        </Dialog>
    );
}

const TITLE = {
    scan: "Looks through the chat",
    ready: "Ready to rewrite",
    work: "Rewrites the chat",
    review: "Changes to look at",
    done: "Rewritten"
};

/** Above the message box of the fork. */
export function RewriteBar({
    rewrite,
    may,
    onOpen,
    onDo,
    onSource
}: {
    rewrite: Rewrite;
    may: boolean;
    onOpen: () => void;
    onDo: (method: string, body?: object) => void;
    onSource: () => void;
}) {
    const works = rewrite.phase === "scan" || rewrite.phase === "work";
    const halted = works && !!rewrite.paused;

    return (
        <section className="queue-bar rewrite-bar plan-bar" aria-label="Fork with edits">
            <header>
                <button type="button" className="fold-queue" title="Open it beside the chat" onClick={onOpen}>
                    {works && !halted ? (
                        <span className="spinner" />
                    ) : (
                        <Icon name={halted ? "pause" : rewrite.phase === "done" ? "check" : "edit"} size={14} />
                    )}
                    <b>{halted ? "Paused" : TITLE[rewrite.phase]}</b>
                    {works && <progress max={rewrite.total || 1} value={rewrite.done} aria-hidden />}
                    <span>
                        {works
                            ? `${rewrite.done} of ${rewrite.total}${!halted && rewrite.left ? `, ${lasts(rewrite.left)} left` : ""}${halted && !["user", "restart"].includes(rewrite.paused) ? ` · ${rewrite.paused}` : ""}`
                            : rewrite.instruction}
                    </span>
                </button>
                {rewrite.phase === "done" && (
                    <button type="button" className="link" onClick={onSource}>
                        The original
                    </button>
                )}
                {rewrite.phase !== "done" && (
                    <button type="button" onClick={onOpen}>
                        {rewrite.phase === "ready" && may
                            ? "Look and start"
                            : rewrite.phase === "review"
                              ? "Look at them"
                              : "Watch"}
                    </button>
                )}
                {may && works && (
                    <IconButton
                        icon={halted ? "play" : "pause"}
                        size={13}
                        label={halted ? "Go on" : "Pause"}
                        onClick={() => onDo("PATCH", { action: halted ? "go" : "pause" })}
                    />
                )}
                {may && (
                    <IconButton
                        icon="close"
                        size={13}
                        label={rewrite.phase === "done" ? "Hide this" : "Stop and keep the copy as it is"}
                        onClick={() => onDo("DELETE")}
                    />
                )}
            </header>
        </section>
    );
}
