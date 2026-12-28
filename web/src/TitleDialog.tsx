import { useNames } from "./modelNames";
import { useEffect, useRef, useState } from "react";
import { stream } from "./api";
import type { Chat } from "./types";
import { Dialog } from "./ui";

type Event =
    | { type: "ask"; model: string; messages: { role: string; content: string }[] }
    | { type: "delta"; kind: "text" | "reasoning"; text: string }
    | { type: "title"; title: string }
    | { type: "error"; text: string };

/** Shows the small side chat that looks for a title, then asks before anything is renamed. */
export function TitleDialog({
    chat,
    onRename,
    onClose
}: {
    chat: Chat;
    onRename: (title: string) => void;
    onClose: () => void;
}) {
    const called = useNames();
    const [ask, setAsk] = useState<Extract<Event, { type: "ask" }> | null>(null);
    const [said, setSaid] = useState({ reasoning: "", text: "" });
    const [title, setTitle] = useState<string | null>(null);
    const [error, setError] = useState("");
    const [round, setRound] = useState(0);
    const tried = useRef<string[]>([]);

    useEffect(() => {
        const stop = new AbortController();

        setAsk(null);
        setSaid({ reasoning: "", text: "" });
        setTitle(null);
        setError("");

        stream<Event>(
            `/chats/${chat.id}/suggest-title`,
            { avoid: tried.current.slice(-20) },
            (e) => {
                if (stop.signal.aborted) {
                    return;
                }

                if (e.type === "ask") {
                    setAsk(e);
                } else if (e.type === "delta") {
                    setSaid((old) => ({ ...old, [e.kind]: old[e.kind] + e.text }));
                } else if (e.type === "title") {
                    tried.current.push(e.title);
                    setTitle(e.title);
                } else {
                    setError(e.text);
                }
            },
            stop.signal
        ).catch((e: Error) => {
            if (!stop.signal.aborted) {
                setError(e.message);
            }
        });

        return () => stop.abort();
    }, [chat.id, round]);

    const done = title !== null || !!error;

    return (
        <Dialog title="Regenerate smart title" onClose={onClose}>
            <form
                className="title-dialog"
                onSubmit={(e) => {
                    e.preventDefault();

                    if (title?.trim()) {
                        onRename(title.trim());
                        onClose();
                    }
                }}
            >
                <p role="status">
                    {done ? (
                        <span className="hint">{ask && `Asked ${called(ask.model)}`}</span>
                    ) : (
                        <span className="shimmer">Processing…</span>
                    )}
                </p>
                <div className="side-chat" tabIndex={0} aria-label="Side chat">
                    {ask?.messages.map((m, i) => (
                        <details key={i} open={m.role !== "system"} className={m.role === "system" ? "aside" : "asked"}>
                            <summary>{m.role === "system" ? "Instructions" : "What the model is given"}</summary>
                            <div>{m.content}</div>
                        </details>
                    ))}
                    {said.reasoning && !said.text && <p className="hint">{said.reasoning.slice(-300)}</p>}
                    {said.text && <p className="answer">{said.text}</p>}
                </div>
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                {title !== null && (
                    <label className="field">
                        <span>Do you want to rename “{chat.title}” to:</span>
                        <input
                            autoFocus
                            maxLength={200}
                            value={title}
                            onFocus={(e) => e.target.select()}
                            onChange={(e) => setTitle(e.target.value)}
                        />
                    </label>
                )}
                <footer>
                    <button type="button" onClick={onClose}>
                        {title === null ? "Cancel" : "Keep the old one"}
                    </button>
                    <button type="button" disabled={!done} onClick={() => setRound(round + 1)}>
                        Try again
                    </button>
                    <button type="submit" className="primary" disabled={!title?.trim()}>
                        Rename
                    </button>
                </footer>
            </form>
        </Dialog>
    );
}
