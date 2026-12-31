import { useEffect, useRef, useState } from "react";
import { applyDelta } from "./tree";
import type { ChatCommand, Memory, Chat, FileChange, LiveNotes, Message, Queued, ServerEvent, Working } from "./types";
import { WRITING } from "./RewriteView";

export interface ChatState {
    chat: Chat;
    messages: Message[];
    running: string | null;
    queue: Queued[];
    compacting: LiveNotes | null;
    working: Working | null;
    commands: ChatCommand[];
    changes: FileChange[];
    memories: Memory[];
}

interface Handlers {
    onNotice: (text: string) => void;
    onGone: () => void;
    /** Its workspace wants its password. */
    onLocked?: () => void;
    onChange: () => void;
}

/** After so long out of sight, a tab whose chat does nothing stops listening. */
const REST = 4000;

/** Follows one chat over SSE. The first event is always the whole chat, also after a reconnect. */
export function useChat(chatId: string | null, handlers: Handlers) {
    const [state, setState] = useState<ChatState | null>(null);
    const [online, setOnline] = useState(true);
    const [visible, setVisible] = useState(!document.hidden);
    const latest = useRef(handlers);

    latest.current = handlers;

    useEffect(() => {
        setState(null);

        if (!chatId) {
            return;
        }

        let source: EventSource;
        let retry: number | undefined;
        let frame = 0;
        let later: number | undefined;
        let current: ChatState | null = null;
        let closed = false;
        let rest: number | undefined;
        let resting = false;

        // Tokens can arrive faster than the screen refreshes, so draw at most once per frame.
        // A hidden tab gets no frames, and the reader must find everything when they come back.
        const draw = () => {
            if (document.hidden) {
                return void (later ??= window.setTimeout(() => ((later = undefined), setState(current)), 300));
            }

            if (!frame) {
                frame = requestAnimationFrame(() => ((frame = 0), setState(current)));
            }
        };

        // Together with the text, so that what is new can be told from what was there.
        const onVisible = () => {
            setState(current);
            setVisible(!document.hidden);
            restSoon();

            if (resting && !document.hidden) {
                resting = false;
                connect();
            }
        };

        // A browser allows six connections to one address, and each tab holds one. With more tabs the next would never load.
        const restSoon = () => {
            clearTimeout(rest);

            if (document.hidden && !resting) {
                rest = window.setTimeout(() => {
                    if (current && !current.running && !current.compacting && source.readyState === EventSource.OPEN) {
                        source.close();
                        resting = true;
                    }
                }, REST);
            }
        };

        document.addEventListener("visibilitychange", onVisible);

        const patch = (id: string, change: (m: Message) => Message) => {
            if (!current) {
                return;
            }

            current = { ...current, messages: current.messages.map((m) => (m.id === id ? change(m) : m)) };
            draw();
        };

        const connect = () => {
            source = new EventSource(`/api/chats/${chatId}/events`);
            source.onopen = () => setOnline(true);

            source.onmessage = ({ data }) => {
                const event = JSON.parse(data) as ServerEvent;

                if (event.type === "state") {
                    const previous = new Map(current?.messages.map((m) => [m.id, m]));

                    current = {
                        chat: event.chat,
                        running: event.running,
                        queue: event.queue,
                        working: event.working,
                        commands: event.commands ?? [],
                        changes: event.changes,
                        memories: event.memories,
                        compacting: event.compacting && {
                            ...event.compacting,
                            at: Date.now(),
                            reading: event.compacting.reading && { ...event.compacting.reading, at: Date.now() }
                        },
                        // Keep unchanged messages as the same objects, so only real changes re-render.
                        messages: event.messages.map((message) => {
                            const m = message.reading
                                ? { ...message, reading: { ...message.reading, at: Date.now() } }
                                : message;

                            const old = previous.get(m.id);

                            return old && JSON.stringify(old) === JSON.stringify(m) ? old : m;
                        })
                    };

                    cancelAnimationFrame(frame);
                    frame = 0;
                    setState(current);
                    latest.current.onChange();
                    restSoon();
                } else if (event.type === "delta") {
                    patch(event.message_id, (m) => applyDelta(m, event));
                } else if (event.type === "part") {
                    patch(event.message_id, (m) => ({
                        ...m,
                        parts: Object.assign([...m.parts], { [event.index]: event.part })
                    }));
                } else if (event.type === "phase") {
                    patch(event.message_id, (m) => ({
                        ...m,
                        phase: event.phase,
                        reading: event.reading && { ...event.reading, at: Date.now() }
                    }));
                } else if (event.type === "size") {
                    patch(event.message_id, (m) => ({ ...m, size: event.size }));
                } else if (event.type === "notes") {
                    const n = current?.compacting;

                    if (!current || !n) {
                        return;
                    }

                    current = {
                        ...current,
                        compacting:
                            event.kind === "reading"
                                ? { ...n, reading: event.reading && { ...event.reading, at: Date.now() } }
                                : event.kind === "retag"
                                  ? { ...n, thought: n.thought + n.text, text: "" }
                                  : event.kind === "text"
                                    ? { ...n, phase: "writing", text: n.text + event.text }
                                    : { ...n, phase: "thinking", thought: n.thought + event.text }
                    };

                    draw();
                } else if (event.type === "working") {
                    if (current) {
                        current = { ...current, working: event.working };
                    }

                    draw();
                } else if (event.type === "rewriting") {
                    window.dispatchEvent(new CustomEvent(WRITING, { detail: event }));
                } else if (event.type === "notice") {
                    latest.current.onNotice(event.text);
                } else if (event.type === "deleted") {
                    latest.current.onGone();
                }
            };

            source.onerror = async () => {
                if (source.readyState !== EventSource.CLOSED) {
                    return setOnline(false);
                }

                // The browser gave up. Find out whether the chat is gone or the server is away.
                const code = await fetch(`/api/chats/${chatId}`).then(
                    (r) => r.status,
                    () => 0
                );

                if (closed) {
                    return;
                }

                if (code === 404) {
                    return latest.current.onGone();
                }

                if (code === 423 && latest.current.onLocked) {
                    return latest.current.onLocked();
                }

                setOnline(false);
                retry = window.setTimeout(connect, 2000);
            };
        };

        connect();

        return () => {
            closed = true;
            source.close();
            clearTimeout(retry);
            clearTimeout(rest);
            clearTimeout(later);
            document.removeEventListener("visibilitychange", onVisible);
            cancelAnimationFrame(frame);
        };
    }, [chatId]);

    // Never show the previous chat's messages under the new chat's name.
    return { state: state?.chat.id === chatId ? state : null, online, visible };
}
