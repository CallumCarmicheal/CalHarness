import { useState } from "react";
import { api } from "./api";
import { IconButton } from "./ui";
import type { Memory } from "./types";

/** What is remembered in this chat, by the model or the user. Both can change it. */
export function MemoriesList({ chat, memories }: { chat: string; memories: Memory[] }) {
    /** The one that is being written: its number, or "new". */
    const [editing, setEditing] = useState<number | "new" | null>(null);
    const [text, setText] = useState("");
    const [error, setError] = useState("");

    const send = (work: Promise<unknown>) => {
        setError("");

        void work.then(
            () => setEditing(null),
            (e: Error) => setError(e.message)
        );
    };

    const save = () =>
        send(
            editing === "new"
                ? api("POST", `/chats/${chat}/memories`, { text })
                : api("PATCH", `/chats/${chat}/memories/${editing}`, { text })
        );

    const start = (which: number | "new", now = "") => {
        setEditing(which);
        setText(now);
        setError("");
    };

    const form = (
        <form
            onSubmit={(e) => {
                e.preventDefault();
                save();
            }}
        >
            <textarea
                autoFocus
                rows={3}
                maxLength={1000}
                aria-label="Memory"
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                    if (e.key === "Escape") {
                        e.stopPropagation();
                        setEditing(null);
                    }

                    if (e.key === "Enter" && !e.shiftKey && text.trim()) {
                        e.preventDefault();
                        save();
                    }
                }}
            />
            <footer>
                <button type="button" onClick={() => setEditing(null)}>
                    Cancel
                </button>
                <button type="submit" className="primary" disabled={!text.trim()}>
                    Save
                </button>
            </footer>
        </form>
    );

    return (
        <>
            <ul className="memories" aria-label="Memories">
                {memories.map((m) => (
                    <li key={m.number}>
                        {editing === m.number ? (
                            form
                        ) : (
                            <>
                                <p>{m.text}</p>
                                <IconButton
                                    icon="edit"
                                    size={13}
                                    label="Change this memory"
                                    onClick={() => start(m.number, m.text)}
                                />
                                <IconButton
                                    icon="trash"
                                    size={13}
                                    label="Forget this memory"
                                    onClick={() => send(api("DELETE", `/chats/${chat}/memories/${m.number}`))}
                                />
                            </>
                        )}
                    </li>
                ))}
                {editing === "new" && <li>{form}</li>}
            </ul>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            {editing !== "new" && (
                <button type="button" className="link" onClick={() => start("new")}>
                    Add a memory
                </button>
            )}
        </>
    );
}
