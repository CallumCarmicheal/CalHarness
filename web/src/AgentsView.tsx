import { useNames } from "./modelNames";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import type { Chat } from "./types";
import { Confirm, IconButton, type ConfirmRequest } from "./ui";
import { ago } from "./unread";

// The sub-agents of a chat: each is a chat of its own that the model started for a part of the work.

interface Agent {
    id: string;
    title: string;
    created_at: number;
    updated_at: number;
    messages: number;
    model: string | null;
    status: string;
    result: string;
    tools: number;
    running: boolean;
    needs_answer: boolean;
}

const STATE: Record<string, string> = { done: "Done", stopped: "Stopped", interrupted: "Cut off", error: "Failed" };

/** The last few of them, beside their button at the right while the mouse is over one of both. All are in the sidebar. */
export function AgentsDrop({
    onHover,
    onClose,
    children
}: {
    onHover: (over: boolean) => void;
    onClose: () => void;
    children: ReactNode;
}) {
    const box = useRef<HTMLElement>(null);
    const close = useRef(onClose);

    close.current = onClose;

    useEffect(() => {
        const asked = () => !!document.querySelector("dialog[open]"); // Such as whether to delete one.

        const away = (e: PointerEvent) => {
            const at = e.target as Element;

            if (!asked() && !box.current?.contains(at) && !at.closest(".agents-button, .rail-menu")) {
                close.current();
            }
        };

        const key = (e: KeyboardEvent) => {
            if (e.key === "Escape" && !asked()) {
                e.stopPropagation();
                close.current();
            }
        };

        document.addEventListener("pointerdown", away);
        document.addEventListener("keydown", key, true);

        return () => {
            document.removeEventListener("pointerdown", away);
            document.removeEventListener("keydown", key, true);
        };
    }, []);

    return (
        <section
            ref={box}
            className="alerts-panel agents-drop"
            aria-label="Recent sub-agents"
            onPointerEnter={() => onHover(true)}
            onPointerLeave={() => onHover(false)}
        >
            <h2>Sub-agents</h2>
            {children}
        </section>
    );
}

/** How many are shown beside the button. */
const RECENT = 3;

export function AgentsView({
    onAll,
    chat,
    current,
    stamp,
    may,
    onOpen,
    onStarted,
    onError
}: {
    /** Only the last ones, with a way to all of them. */
    onAll?: () => void;
    /** The chat they work for. */
    chat: Chat;
    current: string | null;
    /** Changes when it is worth looking again. */
    stamp: string;
    may: boolean;
    onOpen: (id: string) => void;
    /** To the reply that started it. */
    onStarted: (agent: string) => (() => void) | null;
    onError: (text: string) => void;
}) {
    const called = useNames();
    const [agents, setAgents] = useState<Agent[] | null>(null);
    const [query, setQuery] = useState("");
    const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
    const of = useRef(chat.id);

    of.current = chat.id;

    const ask = useCallback(
        () =>
            api<Agent[]>("GET", `/chats/${chat.id}/agents`).then(
                (a) => {
                    if (of.current === chat.id) {
                        setAgents(a);
                    }
                },
                (e: Error) => onError(e.message)
            ),
        [chat.id]
    );

    useEffect(() => {
        void ask();
    }, [ask, stamp]);

    const running = agents?.some((a) => a.running) ?? false;

    useEffect(() => {
        if (!running) {
            return;
        }

        const timer = setInterval(() => {
            if (!document.hidden) {
                void ask();
            }
        }, 3000);

        return () => clearInterval(timer);
    }, [running, ask]);

    const wanted = query.trim().toLowerCase();
    const first = (a: Agent) => (a.needs_answer ? 2 : a.running ? 1 : 0);
    const sorted = [...(agents ?? [])].sort((a, b) => first(b) - first(a) || b.updated_at - a.updated_at);

    const shown = onAll
        ? sorted.slice(0, RECENT)
        : sorted.filter((a) => !wanted || `${a.title} ${a.result}`.toLowerCase().includes(wanted));

    return (
        <div className="agents">
            {(!onAll || current !== chat.id) && (
                <button
                    type="button"
                    className={`agent-mother ${current === chat.id ? "current" : ""}`}
                    aria-current={current === chat.id ? "page" : undefined}
                    onClick={() => onOpen(chat.id)}
                >
                    <Icon name="chats" size={15} />
                    <span>{chat.title}</span>
                </button>
            )}
            {!onAll && (agents?.length ?? 0) > 6 && (
                <input
                    type="search"
                    aria-label="Find a sub-agent"
                    placeholder="Find a sub-agent"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                />
            )}
            <ul aria-label="Sub-agents">
                {shown.map((a) => {
                    const started = onStarted(a.id);

                    const state = a.needs_answer
                        ? "Needs your answer"
                        : a.running
                          ? "At work"
                          : (STATE[a.status] ?? "Not started");

                    return (
                        <li
                            key={a.id}
                            className={`${a.id === current ? "current" : ""} ${a.status === "error" && !a.running ? "failed" : ""}`}
                        >
                            <button
                                type="button"
                                className="agent-open"
                                aria-current={a.id === current ? "page" : undefined}
                                onClick={() => onOpen(a.id)}
                            >
                                {a.needs_answer ? (
                                    <span className="running-dot asks" />
                                ) : a.running ? (
                                    <span className="spinner" />
                                ) : (
                                    <Icon name="robot" size={16} />
                                )}
                                <span>
                                    <b>{a.title}</b>
                                    <small>
                                        {[
                                            state,
                                            a.running ? "" : ago(a.updated_at),
                                            a.tools ? `${a.tools} tool call${a.tools > 1 ? "s" : ""}` : "",
                                            a.model && called(a.model)
                                        ]
                                            .filter(Boolean)
                                            .join(" · ")}
                                    </small>
                                    {a.result && !a.running && (
                                        <span className="agent-reply">
                                            <span>{a.result}</span>
                                        </span>
                                    )}
                                </span>
                            </button>
                            <span className="task-tools">
                                {started && (
                                    <IconButton
                                        icon="right"
                                        size={14}
                                        label={`Go to where ${a.title} was started`}
                                        onClick={started}
                                    />
                                )}
                                {may && a.running && (
                                    <IconButton
                                        icon="stop"
                                        size={14}
                                        label={`Stop ${a.title}`}
                                        onClick={() =>
                                            void api("POST", `/chats/${a.id}/stop`).then(ask, (e: Error) =>
                                                onError(e.message)
                                            )
                                        }
                                    />
                                )}
                                {may && !a.running && (
                                    <IconButton
                                        icon="trash"
                                        size={14}
                                        label={`Delete ${a.title}`}
                                        onClick={() =>
                                            setConfirm({
                                                title: "Delete this sub-agent?",
                                                action: "Delete",
                                                text: `“${a.title}” and all it wrote are deleted. What it gave back stays in the chat.`,
                                                run: () => {
                                                    if (a.id === current) {
                                                        onOpen(chat.id);
                                                    }

                                                    void api("DELETE", `/chats/${a.id}`).then(ask, (e: Error) =>
                                                        onError(e.message)
                                                    );
                                                }
                                            })
                                        }
                                    />
                                )}
                            </span>
                        </li>
                    );
                })}
            </ul>
            {onAll && (agents?.length ?? 0) > RECENT && (
                <button type="button" className="agents-all" onClick={onAll}>
                    See all {agents!.length}
                    <Icon name="right" size={14} />
                </button>
            )}
            {agents && !agents.length && (
                <p className="hint">
                    The model can give a part of its work to a sub-agent, when “Chats and agents” is on under Tools.
                    Each one shows up here, as a chat of its own.
                </p>
            )}
            {!!agents?.length && !shown.length && <p className="hint">None with these words.</p>}
            {confirm && <Confirm request={confirm} onClose={() => setConfirm(null)} />}
        </div>
    );
}
