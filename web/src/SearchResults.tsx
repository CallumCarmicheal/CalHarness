import { useEffect, useState } from "react";
import { chatLink } from "./newTab";
import { api } from "./api";
import type { SearchHit } from "./types";

function Marked({ text, words }: { text: string; words: string[] }) {
    const pattern = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");

    return text.split(pattern).map((piece, i) => (i % 2 ? <mark key={i}>{piece}</mark> : piece));
}

export function SearchResults({
    query,
    workspace,
    onOpen
}: {
    query: string;
    /** Only its chats. */
    workspace: string;
    onOpen: (chatId: string, messageId?: string) => void;
}) {
    const [hits, setHits] = useState<SearchHit[] | null>(null);
    const [error, setError] = useState("");

    useEffect(() => {
        let current = true;

        const timer = setTimeout(() => {
            api<SearchHit[]>("GET", `/search?q=${encodeURIComponent(query)}&workspace=${workspace}`).then(
                (found) => {
                    if (current) {
                        setHits(found);
                        setError("");
                    }
                },
                (e: Error) => {
                    if (current) {
                        setError(e.message);
                    }
                }
            );
        }, 150);

        return () => {
            current = false;
            clearTimeout(timer);
        };
    }, [query, workspace]);

    const words = query.split(/\s+/).filter(Boolean);

    if (error) {
        return <p className="hint search-empty">{error}</p>;
    }

    if (!hits) {
        return <ul />;
    }

    if (!hits.length) {
        return (
            <p className="hint search-empty" role="status">
                Nothing found.
            </p>
        );
    }

    return (
        <ul aria-label="Search results">
            {hits.map((chat) => (
                <li key={chat.chat_id} className="hit">
                    <button
                        type="button"
                        className="chat-link"
                        title={chat.title}
                        {...chatLink(chat.chat_id)}
                        onClick={() => onOpen(chat.chat_id)}
                    >
                        <span>
                            <Marked text={chat.title} words={words} />
                        </span>
                    </button>
                    {chat.messages.map((m) => (
                        <button
                            key={m.id}
                            type="button"
                            className="hit-text"
                            {...chatLink(chat.chat_id, m.id)}
                            onClick={() => onOpen(chat.chat_id, m.id)}
                        >
                            {m.role === "user" ? "You: " : ""}
                            <Marked text={m.snippet} words={words} />
                        </button>
                    ))}
                </li>
            ))}
        </ul>
    );
}
