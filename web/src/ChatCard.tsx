import { useNames } from "./modelNames";
import { useEffect, useLayoutEffect, useRef, useState, type FocusEvent, type PointerEvent } from "react";
import { api } from "./api";
import { accessName } from "./Access";
import type { Chat, ChatFolder, Model, Mount, Workspace } from "./types";
import { ago } from "./unread";
import { placeOf } from "./Workspaces";

interface Place {
    id: string;
    top: number;
    left: number;
}

interface Card {
    /** Written by the model after the last reply. */
    recap: string | null;
    /** Else how the last message starts. */
    text: string;
    model: string | null;
    tokens: number | null;
}

const WAIT = 350;

/** When to show the card: after resting on a chat, and at once when going on to the next one. */
export function useChatCard() {
    const [card, setCard] = useState<Place | null>(null);
    const timer = useRef<number | undefined>(undefined);

    useEffect(() => () => clearTimeout(timer.current), []);

    const later = (next: Place | null, wait: number) => {
        clearTimeout(timer.current);
        timer.current = window.setTimeout(() => setCard(next), wait);
    };

    const hideCard = () => {
        clearTimeout(timer.current);
        setCard(null);
    };

    const at = (chat: { id: string }, el: Element) => {
        const box = el.getBoundingClientRect();

        return { id: chat.id, top: box.top, left: box.right + 8 };
    };

    useEffect(() => {
        if (!card) {
            return;
        }

        window.addEventListener("scroll", hideCard, true);
        window.addEventListener("keydown", hideCard);

        return () => {
            window.removeEventListener("scroll", hideCard, true);
            window.removeEventListener("keydown", hideCard);
        };
    }, [card]);

    const cardOf = (chat: { id: string }) => ({
        onPointerEnter: (e: PointerEvent) => {
            if (e.pointerType === "mouse") {
                later(at(chat, e.currentTarget), card ? 60 : WAIT);
            }
        },
        onPointerLeave: () => later(null, 120),
        onPointerDown: hideCard,
        onFocus: (e: FocusEvent) => {
            if (e.target.matches(".chat-link:focus-visible")) {
                later(at(chat, e.currentTarget), WAIT);
            }
        },
        onBlur: () => later(null, 0)
    });

    return { card, cardOf, hideCard };
}

const k = (n: number) =>
    n < 1000 ? String(n) : `${(n / 1000).toLocaleString(undefined, { maximumFractionDigits: n < 100_000 ? 1 : 0 })}k`;

/** Where a chat stands and how full it is, in place of a plain tooltip. */
export function ChatCard({
    place,
    chat,
    models,
    workspace
}: {
    place: Place;
    chat: Chat;
    models: Model[];
    workspace?: Workspace;
}) {
    const called = useNames();
    const where = placeOf(workspace, chat);
    const box = useRef<HTMLDivElement>(null);
    const [card, setCard] = useState<Card | null>(null);
    const [top, setTop] = useState(place.top);

    useEffect(() => {
        let current = true;

        api<Card>("GET", `/chats/${chat.id}/card`).then(
            (found) => {
                if (current) {
                    setCard(found);
                }
            },
            () => {}
        );

        return () => {
            current = false;
        };
    }, [chat.id, chat.updated_at, chat.running]);

    useLayoutEffect(() => {
        setTop(Math.max(8, Math.min(place.top - 6, innerHeight - box.current!.offsetHeight - 8)));
    }, [card, place.top]);

    const model = models.find((m) => m.id === card?.model);
    const part = card?.tokens && model?.context_length ? card.tokens / model.context_length : null;

    return (
        <div
            ref={box}
            id="chat-card"
            className="chat-card"
            role="tooltip"
            style={{ top, left: Math.min(place.left, innerWidth - 328), visibility: card ? undefined : "hidden" }}
        >
            <strong>{chat.title}</strong>
            <dl className="where">
                {where.mount && (
                    <>
                        <dt>Mount</dt>
                        <dd>
                            {where.mount.name}
                            <code>{where.mount.path}</code>
                        </dd>
                    </>
                )}
                {!!where.folders.length && (
                    <>
                        <dt>Folder</dt>
                        <dd>{where.folders.join(" / ")}</dd>
                    </>
                )}
                {!where.mount && !where.folders.length && <dd className="none">In no mount or folder</dd>}
            </dl>
            {card?.recap ? <p>{card.recap}</p> : card?.text && <p className="start">{card.text}</p>}
            {!!card?.tokens && (
                <div className="amount">
                    <span>Context</span>
                    <span>
                        {k(card.tokens)}
                        {part !== null && ` of ${k(model!.context_length!)} · ${Math.round(part * 100)}%`}
                    </span>
                    {part !== null && (
                        <div className="bar">
                            <i style={{ width: `${Math.min(100, part * 100)}%` }} />
                        </div>
                    )}
                </div>
            )}
            <small>
                {chat.running
                    ? chat.needs_answer
                        ? "Needs your answer"
                        : "Replying now"
                    : `Last active ${ago(chat.updated_at)}`}
            </small>
            {card?.model && <small className="model">{model?.name ?? called(card.model)}</small>}
        </div>
    );
}

/** What a mount or a folder of the chat list is. */
export function PlaceCard({
    place,
    mount,
    folder,
    chats
}: {
    place: Place;
    mount?: Mount;
    folder?: ChatFolder;
    chats: number;
}) {
    const box = useRef<HTMLDivElement>(null);
    const [top, setTop] = useState(place.top);

    useLayoutEffect(() => {
        setTop(Math.max(8, Math.min(place.top - 6, innerHeight - box.current!.offsetHeight - 8)));
    }, [place.top]);

    return (
        <div
            ref={box}
            id="chat-card"
            className="chat-card"
            role="tooltip"
            style={{ top, left: Math.min(place.left, innerWidth - 328) }}
        >
            <strong>{mount?.name ?? folder!.name}</strong>
            {mount && (
                <p>
                    <code>{mount.path}</code>
                </p>
            )}
            <small>
                {chats === 1 ? "1 chat" : `${chats} chats`}
                {mount ? "" : " in this folder"}
            </small>
            {mount && <small>New chats: {accessName(mount.access)}</small>}
        </div>
    );
}
