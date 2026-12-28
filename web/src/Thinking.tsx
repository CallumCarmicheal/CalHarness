import { copyText } from "./clipboard";
import { useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Appearance } from "./appearance";
import { MenuContext } from "./ContextMenu";
import { Icon } from "./icons";
import { OpenContext } from "./look";
import { Markdown } from "./Markdown";

export function duration(seconds: number): string {
    if (seconds < 60) {
        return `${seconds.toFixed(seconds < 10 ? 1 : 0)} ${seconds === 1 ? "second" : "seconds"}`;
    }

    return `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s`;
}

/** A thought in a copy that says only what it came to. */
export const ThoughtLine = ({ summary, seconds }: { summary?: string; seconds?: number }) => (
    <div className="worked-line">
        <p>
            <Icon name="bulb" size={15} />
            <strong>{seconds ? `Thought for ${duration(seconds)}` : "Thought"}</strong>
            {summary && <span>{summary}</span>}
        </p>
    </div>
);

/** While the model thinks this is a small area that always shows the newest text, and unfolding it is the way to read. After that it is one line: what the thought came to. */
export function Thinking({
    text,
    seconds,
    summary,
    live,
    look,
    onSummarise
}: {
    text: string;
    seconds?: number;
    summary?: string;
    live: boolean;
    look: Appearance["thinking"];
    /** Missing in a copy, and while the reply is written. */
    onSummarise?: () => Promise<boolean>;
}) {
    const [chosen, setChosen] = useState<boolean | null>(useContext(OpenContext) || null);
    const open = chosen ?? look === "open";
    const peek = live && !open && look === "box"; // Folding a running thought goes back to the small area, never to nothing.
    const body = useRef<HTMLDivElement>(null);

    useLayoutEffect(() => {
        const el = body.current;

        if (!el) {
            return;
        }

        if (peek) {
            el.scrollTop = el.scrollHeight;
        }

        el.classList.toggle("more", peek && el.scrollTop > 4);
    }, [text, peek]);

    const openMenu = useContext(MenuContext);
    const [asked, setAsked] = useState(false);
    const before = useRef<string | undefined>(undefined); // The summary there was. A new one ends the wait.

    useEffect(() => {
        if (!asked) {
            return;
        }

        if (!summary) {
            before.current = undefined;
        } else if (summary !== before.current) {
            setAsked(false);
        }

        const timer = setTimeout(() => setAsked(false), 90_000);

        return () => clearTimeout(timer);
    }, [asked, summary]);

    const summarise = () => {
        before.current = summary;
        setAsked(true);
        void onSummarise!().then((ok) => ok || setAsked(false));
    };

    const time = seconds === undefined ? "" : duration(seconds);
    const title = live ? "Thinking" : time ? `Thought for ${time}` : "Thought";

    return (
        <section
            className={`thinking ${peek ? "peek" : ""}`}
            aria-label="Thinking"
            onContextMenu={
                live || !onSummarise || !text.trim()
                    ? undefined
                    : (e) => {
                          openMenu(e, [
                              { label: open ? "Fold" : "Unfold", icon: "steps", onSelect: () => setChosen(!open) },
                              {
                                  label: summary ? "Summarise this thought again" : "Summarise this thought",
                                  icon: "retry",
                                  onSelect: summarise
                              },
                              {
                                  label: "Copy",
                                  icon: "copy",
                                  onSelect: () => void copyText(text.trim()).catch(() => {})
                              }
                          ]);
                      }
            }
        >
            <button
                type="button"
                className="fold-title"
                aria-expanded={open}
                title={live ? undefined : title}
                onClick={() => setChosen(!open)}
            >
                <Icon name={open ? "down" : "right"} size={14} />
                {summary && !live && !open ? (
                    <>
                        <span className="brief summed">{summary}</span>
                        <small className="hint">{time}</small>
                    </>
                ) : (
                    <>
                        <span className={live ? "shimmer" : "thought-title"}>{title}</span>
                        {!live && !open && (
                            <span className="brief raw">
                                {text
                                    .trim()
                                    .slice(0, 300)
                                    .replace(/[*#`]+/g, "")}
                            </span>
                        )}
                    </>
                )}
                {asked && <span className="shimmer">Summarising…</span>}
            </button>
            {(open || peek) && (
                <div
                    ref={body}
                    className="fold-body"
                    title={peek ? "Click to read all of it" : undefined}
                    onClick={peek ? () => setChosen(true) : undefined}
                    /* Marking text or a focused link could still move it. */
                    onScroll={
                        peek
                            ? (e) => {
                                  e.currentTarget.scrollTop = e.currentTarget.scrollHeight;
                              }
                            : undefined
                    }
                >
                    {summary && !live && (
                        <>
                            <div className="thought-summary">
                                <h4>Summary</h4>
                                <p>{summary}</p>
                            </div>
                            <h4>Full thought</h4>
                        </>
                    )}
                    <Markdown text={text.trim()} />
                </div>
            )}
        </section>
    );
}
