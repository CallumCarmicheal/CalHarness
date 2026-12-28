import { useEffect, useRef, useState } from "react";
import { Icon } from "./icons";
import type { Chat } from "./types";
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
    onOpen,
    onTexts,
    onLink
}: {
    /** Shared links that were opened. */
    links: LinkNews[];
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

    useEffect(() => {
        if (!open) {
            return;
        }

        const away = (e: PointerEvent) => {
            if (!box.current?.contains(e.target as Node)) {
                setOpen(false);
            }
        };

        const key = (e: KeyboardEvent) => {
            if (e.key === "Escape") {
                e.stopPropagation();
                setOpen(false);
                box.current?.querySelector("button")?.focus();
            }
        };

        document.addEventListener("pointerdown", away);
        document.addEventListener("keydown", key, true);

        return () => {
            document.removeEventListener("pointerdown", away);
            document.removeEventListener("keydown", key, true);
        };
    }, [open]);

    const over = chats.filter((c) => c.goal && !c.goal.seen && ["done", "blocked", "limit"].includes(c.goal.state));

    const count = waiting.length + over.length;
    const news = texts.length + links.length > 0;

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
                          : news
                            ? "New texts of plugins or servers"
                            : "Nothing waits for you"
                }
                title={
                    count
                        ? "Waiting for you"
                        : links.length
                          ? "Shared links were opened"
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
                                <li key={c.id}>
                                    <button
                                        type="button"
                                        onClick={() => {
                                            setOpen(false);
                                            onOpen(c.id);
                                        }}
                                    >
                                        <Icon name={c.waits_as === "approval" ? "shield" : "chats"} size={16} />
                                        <span>
                                            <b>{c.title}</b>
                                            <small>
                                                {c.waits_as === "approval" ? "Asks before it uses a tool: " : ""}
                                                {c.waits_text || "Needs your answer"}
                                            </small>
                                        </span>
                                    </button>
                                </li>
                            ))}
                            {over.map((c) => (
                                <li key={c.id}>
                                    <button
                                        type="button"
                                        onClick={() => {
                                            setOpen(false);
                                            onOpen(c.id);
                                        }}
                                    >
                                        <Icon name={c.goal!.state === "done" ? "check" : "warning"} size={16} />
                                        <span>
                                            <b>{c.title}</b>
                                            <small>
                                                {c.goal!.state === "done"
                                                    ? "Its goal is reached: "
                                                    : c.goal!.state === "blocked"
                                                      ? "Its goal needs you: "
                                                      : "Its goal stopped at the limit: "}
                                                {c.goal!.said || c.goal!.text}
                                            </small>
                                        </span>
                                    </button>
                                </li>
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
