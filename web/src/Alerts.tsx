import { chatLink } from "./newTab";
import { useClosing } from "./hooks";
import { useRef, useState, type ReactNode } from "react";
import { Icon, type IconName } from "./icons";
import type { Chat } from "./types";
import { UpdateNotice, type Updates } from "./Updates";
import { newsText, type LinkNews } from "./Visits";

export interface ChangedTexts {
    source: string;
    name: string;
    count: number;
}

/** Every chat that stands still until the user answers, in a small panel. In the top right corner, on every page. */
export function Alerts({
    chats,
    texts,
    links,
    updates,
    onError,
    onOpen,
    onTexts,
    onLink
}: {
    /** Shared links that were opened. */
    links: LinkNews[];
    /** Of newer versions, for administrators. */
    updates: Updates | null;
    onError: (text: string) => void;
    onLink: (news: LinkNews) => void;
    chats: Chat[];
    /** Own texts whose original has changed. */
    texts: ChangedTexts[];
    onOpen: (chat: string) => void;
    onTexts: (source: string) => void;
}) {
    const [open, setOpen] = useState(false);
    const box = useRef<HTMLDivElement>(null);
    const waiting = chats.filter((c) => c.waits_for);

    useClosing(open, box, () => setOpen(false));

    const over = chats.filter((c) => c.goal && !c.goal.seen && ["done", "blocked", "limit"].includes(c.goal.state));

    const show = (chat: string) => {
        setOpen(false);
        onOpen(chat);
    };

    const count = waiting.length + over.length;
    const update = updates?.notice ? updates : null;
    const news = texts.length + links.length > 0 || !!update;

    return (
        <div className="alerts" ref={box}>
            <button
                type="button"
                className={`icon-button ${count || news ? "waiting" : ""}`}
                aria-expanded={open}
                aria-label={
                    count
                        ? `${count} chat${count > 1 ? "s wait" : " waits"} for you`
                        : links.length
                          ? "Shared links were opened"
                          : update
                            ? `CalHarness ${update.newer?.version} is out`
                            : news
                              ? "New texts of plugins or servers"
                              : "Nothing waits for you"
                }
                title={
                    count
                        ? "Waiting for you"
                        : links.length
                          ? "Shared links were opened"
                          : update
                            ? `CalHarness ${update.newer?.version} is out`
                            : news
                              ? "New texts of plugins or servers"
                              : "Nothing waits for you"
                }
                onClick={() => setOpen(!open)}
            >
                <Icon name="bell" size={18} />
                {count > 0 && <span aria-hidden="true">{count > 9 ? "9+" : count}</span>}
                {!count && news && <span aria-hidden="true">!</span>}
            </button>
            {open && (
                <section className="alerts-panel" aria-label="Waiting for you">
                    <h2>Waiting for you</h2>
                    {update && <UpdateNotice updates={update} onDone={() => setOpen(false)} onError={onError} />}
                    {links.length > 0 && (
                        <ul>
                            {links.map((n) => (
                                <li key={n.token}>
                                    <button
                                        type="button"
                                        onClick={() => {
                                            setOpen(false);
                                            onLink(n);
                                        }}
                                    >
                                        <Icon name="link" size={16} />
                                        <span>
                                            <b>{n.name}</b>
                                            <small>{newsText(n)}</small>
                                        </span>
                                    </button>
                                </li>
                            ))}
                        </ul>
                    )}
                    {texts.length > 0 && (
                        <ul>
                            {texts.map((t) => (
                                <li key={t.source}>
                                    <button
                                        type="button"
                                        onClick={() => {
                                            setOpen(false);
                                            onTexts(t.source);
                                        }}
                                    >
                                        <Icon name="plugin" size={16} />
                                        <span>
                                            <b>{t.name} has new texts</b>
                                            <small>
                                                {t.count === 1 ? "One text" : `${t.count} texts`} that you have your own
                                                words for changed in the original.
                                            </small>
                                        </span>
                                    </button>
                                </li>
                            ))}
                        </ul>
                    )}
                    {count ? (
                        <ul>
                            {waiting.map((c) => (
                                <ChatAlert
                                    key={c.id}
                                    title={c.title}
                                    icon={c.waits_as === "approval" ? "shield" : "chats"}
                                    chat={c.id}
                                    onOpen={() => show(c.id)}
                                >
                                    {c.waits_as === "approval" ? "Asks before it uses a tool: " : ""}
                                    {c.waits_text || "Needs your answer"}
                                </ChatAlert>
                            ))}
                            {over.map((c) => (
                                <ChatAlert
                                    key={c.id}
                                    title={c.title}
                                    icon={c.goal!.state === "done" ? "check" : "warning"}
                                    chat={c.id}
                                    onOpen={() => show(c.id)}
                                >
                                    {c.goal!.state === "done"
                                        ? "Its goal is reached: "
                                        : c.goal!.state === "blocked"
                                          ? "Its goal needs you: "
                                          : "Its goal stopped at the limit: "}
                                    {c.goal!.said || c.goal!.text}
                                </ChatAlert>
                            ))}
                        </ul>
                    ) : (
                        !news && (
                            <p className="hint">
                                No chat has a question right now. Chats that ask you something, or wait for you to allow
                                a tool, are listed here.
                            </p>
                        )
                    )}
                </section>
            )}
        </div>
    );
}

/** A chat that wants something of the user, or is finished with something. */
function ChatAlert({
    title,
    icon,
    chat,
    onOpen,
    children
}: {
    title: string;
    icon: IconName;
    chat: string;
    onOpen: () => void;
    children: ReactNode;
}) {
    return (
        <li>
            <button type="button" {...chatLink(chat)} onClick={onOpen}>
                <Icon name={icon} size={16} />
                <span>
                    <b>{title}</b>
                    <small>{children}</small>
                </span>
            </button>
        </li>
    );
}
