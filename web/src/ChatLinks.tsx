import { createContext, useContext, useEffect } from "react";
import { chatLink } from "./newTab";
import { Icon } from "./icons";
import type { Chat, ContextPart, ToolPart } from "./types";

/** The chats there are, for what points at another one. */
export const ChatsContext = createContext<{ chats: Chat[]; open: (id: string) => void; reload: () => void }>({
    chats: [],
    open: () => {},
    reload: () => {}
});

function ChatLink({ part, at }: { part: ToolPart; at: { id: string; title: string; agent?: boolean } }) {
    const { chats, open, reload } = useContext(ChatsContext);

    const chat = chats.find((c) => c.id === at.id);
    const working = part.status === "running";

    // It has just been made, and the list does not know it yet.
    useEffect(() => {
        if (working && !chat) {
            reload();
        }
    }, [working, !chat]);

    const state = chat?.needs_answer
        ? "Needs your answer"
        : at.agent && chat?.running
          ? "Agent, at work"
          : at.agent
            ? "Agent"
            : "Chat";

    return (
        <button
            type="button"
            className="wrote-item"
            title={`Open ${at.title}`}
            {...chatLink(at.id)}
            onClick={() => open(at.id)}
        >
            {chat?.needs_answer ? (
                <span className="running-dot asks" />
            ) : chat?.running ? (
                <span className="spinner" />
            ) : (
                <Icon name={at.agent ? "robot" : "chats"} size={16} />
            )}
            <span>
                <b>{chat?.title ?? at.title}</b>
                <small>{state}</small>
            </span>
        </button>
    );
}

/** The chats that calls worked with, once each. */
export function LinkedChats({ parts }: { parts: ToolPart[] }) {
    const found = new Map(
        parts.flatMap((p) => (p.server === "chats" && p.data?.chat ? [[p.data.chat.id, p] as const] : []))
    );

    return found.size ? (
        <div className="wrote-items">
            {[...found.values()].map((p) => (
                <ChatLink key={p.data!.chat!.id} part={p} at={p.data!.chat!} />
            ))}
        </div>
    ) : null;
}

/** Where the chat got what an agent in the background gave back. */
export function AgentResult({ agent }: { agent: NonNullable<ContextPart["agent"]> }) {
    const { chats, open } = useContext(ChatsContext);
    const title = chats.find((c) => c.id === agent.id)?.title ?? agent.title;

    return (
        <button
            type="button"
            className="from-chat"
            title={`Open ${title}`}
            {...chatLink(agent.id)}
            onClick={() => open(agent.id)}
        >
            <Icon name="robot" size={14} />
            <span>
                {agent.worked ? "Result of" : "No result from"} {title}
            </span>
        </button>
    );
}

/** Above the message box: agents that work while the chat is free. */
export function AgentsAtWork({ chat }: { chat: string }) {
    const { chats, open } = useContext(ChatsContext);
    const working = chats.filter((c) => c.parent_id === chat && c.running);

    return working.length ? (
        <section className="queue-bar at-work" aria-label="Sub-agents at work">
            {working.map((c) => (
                <button
                    key={c.id}
                    type="button"
                    className="from-chat"
                    title={`Open ${c.title}`}
                    {...chatLink(c.id)}
                    onClick={() => open(c.id)}
                >
                    <span className={c.needs_answer ? "running-dot asks" : "spinner"} />
                    <span>
                        {c.title}
                        {c.needs_answer ? " needs your answer" : " works in the background"}
                    </span>
                </button>
            ))}
        </section>
    ) : null;
}

/** Above a message that the model in another chat wrote. */
export function FromChat({ from }: { from: NonNullable<ContextPart["from"]> }) {
    const { open } = useContext(ChatsContext);

    const link = (
        <button
            type="button"
            className="from-chat"
            title={`Open ${from.title}`}
            {...chatLink(from.chat)}
            onClick={() => open(from.chat)}
        >
            <Icon name={from.kind === "agent" ? "robot" : "chats"} size={14} />
            <span>
                {from.kind === "agent" ? (from.about ? "Question from" : "Task from") : "From"} {from.title}
            </span>
        </button>
    );

    return from.about ? (
        <>
            {link}
            <button
                type="button"
                className="from-chat"
                title={`Open ${from.about.title}, which this is answered from`}
                {...chatLink(from.about.id)}
                onClick={() => open(from.about!.id)}
            >
                <Icon name="chats" size={14} />
                <span>Answered from {from.about.title}</span>
            </button>
        </>
    ) : (
        link
    );
}

export interface ChatRow {
    chat: Chat;
    inner: boolean;
    /** Of a chat with agents: how many, and whether they are unfolded or at work. */
    agents?: {
        count: number;
        open: boolean;
        busy: boolean;
    };
    /** An agent above it in the list asked this. */
    below?: boolean;
    /** Below the last agent shown: how many there are in all. */
    all?: number;
}

/** Agents shown below their chat. The others are one press away. */
export const AGENTS = 3;

/** What an agent asked stands right after that agent, whichever of them comes first. */
export function owned<T extends { id: string; under?: string | null }>(list: T[]): { item: T; below: boolean }[] {
    const ids = new Set(list.map((a) => a.id));
    const top = (a: T) => (a.under && ids.has(a.under) ? a.under : a.id);

    return [...new Set(list.map(top))].flatMap((id) => [
        { item: list.find((a) => a.id === id)!, below: false },
        ...list.filter((a) => a.id !== id && top(a) === id).map((item) => ({ item, below: true }))
    ]);
}

/** Chats in the order of the list, with agents below the chat they work for. Those of other chats only show while they work, unless the user chose otherwise in `folds`. */
export function nested(chats: Chat[], current: string | null, folds: Record<string, boolean> = {}): ChatRow[] {
    const ids = new Set(chats.map((c) => c.id));
    const open = chats.find((c) => c.id === current);

    const family = open?.parent_id ?? open?.id;
    const inner = (c: Chat) => !!c.parent_id && ids.has(c.parent_id);
    const agents = new Map<string, Chat[]>();

    for (const c of chats) {
        if (inner(c)) {
            agents.set(c.parent_id!, [...(agents.get(c.parent_id!) ?? []), c]);
        }
    }

    // The one that is open, those at work, then the newest.
    const weight = (c: Chat) => (c.id === current ? 2 : 0) + (c.running ? 1 : 0);

    return chats
        .filter((c) => !inner(c))
        .flatMap((chat): ChatRow[] => {
            const all = agents.get(chat.id);

            if (!all) {
                return [{ chat, inner: false }];
            }

            const open = folds[chat.id] ?? chat.id === family;
            const some = open ? all : folds[chat.id] === false ? [] : all.filter((c) => c.running);

            const shown = [...some]
                .sort((a, b) => weight(b) - weight(a) || b.created_at - a.created_at)
                .slice(0, AGENTS)
                .sort((a, b) => a.created_at - b.created_at);

            return [
                { chat, inner: false, agents: { count: all.length, open, busy: all.some((c) => c.running) } },
                ...owned(shown).map(({ item, below }, i) => ({
                    chat: item,
                    inner: true,
                    below,
                    ...(i === shown.length - 1 && some.length > shown.length ? { all: all.length } : {})
                }))
            ];
        });
}
