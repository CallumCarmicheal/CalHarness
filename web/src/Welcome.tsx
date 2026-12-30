import { useState } from "react";
import { chatLink } from "./newTab";
import { greeting } from "./greeting";
import { Icon, type IconName } from "./icons";
import type { Chat, Model } from "./types";
import { chatAge } from "./Sidebar";

interface Starter {
    icon: IconName;
    title: string;
    about: string;
    text: string;
}

const STARTERS: Starter[] = [
    {
        icon: "picture",
        title: "Look through my pictures",
        about: "Finds some and shows them here",
        text: "Show me some of my pictures"
    },
    {
        icon: "chart",
        title: "Draw a chart",
        about: "The planets, by size",
        text: "Draw a chart of the planets by size"
    },
    {
        icon: "table",
        title: "Compare things",
        about: "Three programming languages in a table",
        text: "Compare three programming languages in a table"
    },
    {
        icon: "bulb",
        title: "Teach me something",
        about: "Two paragraphs on a surprising topic",
        text: "Explain something interesting in two paragraphs"
    }
];

/** The first page: what to start with, and what was open last. */
export function Welcome({
    chats,
    model,
    temporary,
    onPick,
    onOpen
}: {
    temporary: boolean;
    chats: Chat[];
    model?: Model;
    onPick: (text: string) => void;
    onOpen: (id: string) => void;
}) {
    const [hello] = useState(() => greeting()); // One for as long as the page is open.
    const recent = [...chats].sort((a, b) => b.updated_at - a.updated_at).slice(0, 3);

    return (
        <div className="welcome">
            <div className="glow" aria-hidden="true">
                <i />
                <i />
                <i />
            </div>
            <p className="greeting">{hello}</p>
            <h2>What would you like to do?</h2>
            {temporary && (
                <p className="unsaved">
                    <Icon name="ghost" size={15} />
                    This chat is not saved. It is gone when CalHarness closes.
                </p>
            )}
            {model && (
                <p className="ready">
                    <i />
                    {model.name} is ready
                </p>
            )}
            <div className="starters">
                {STARTERS.map((s) => (
                    <button key={s.text} type="button" onClick={() => onPick(s.text)}>
                        <span className="badge">
                            <Icon name={s.icon} size={20} />
                        </span>
                        <strong>{s.title}</strong>
                        <small>{s.about}</small>
                    </button>
                ))}
            </div>
            {!temporary && !!recent.length && (
                <section className="recent">
                    <h3>Pick up where you left off</h3>
                    {recent.map((c) => (
                        <button key={c.id} type="button" {...chatLink(c.id)} onClick={() => onOpen(c.id)}>
                            {c.running ? (
                                <span className="spinner" role="img" aria-label="Replying" />
                            ) : (
                                <Icon name="chats" size={15} />
                            )}
                            <span>{c.title}</span>
                            <time dateTime={new Date(c.updated_at).toISOString()}>{chatAge(c.updated_at)}</time>
                        </button>
                    ))}
                </section>
            )}
        </div>
    );
}
