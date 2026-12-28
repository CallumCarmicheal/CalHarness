import { readable } from "./named";
import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import type { Message } from "./types";

interface Stop {
    id: string;
    mine: boolean;
    text: string;
    /** The model has notes on this one and all before it. */
    notes: boolean;
    pinned: boolean;
}

const MARK = 7; // Height of one with the space below it, in px. As in styles.css.
const EDGE = 2; // This many marks at each end move the strip along when the mouse is on them.

const known = new WeakMap<Message, string>();

/** One line that tells what a message is about. */
export function titleOf(message: Message): string {
    const old = known.get(message);

    if (old !== undefined) {
        return old;
    }

    const title = findTitle(message);

    known.set(message, title);
    return title;
}

function findTitle({ role, parts, status }: Message): string {
    let block = "";

    for (const part of parts) {
        if (part.type !== "text") {
            continue;
        }

        let fence = "";

        for (const line of readable(part.text.slice(0, 4000)).split("\n")) {
            const mark = line.match(/^\s*(`{3,}|~{3,})\s*(\S*)/);

            if (mark) {
                if (!fence) {
                    fence = mark[1];
                    block ||= mark[2] || "code";
                } else if (mark[1].startsWith(fence)) {
                    fence = "";
                }

                continue;
            }

            const text = fence
                ? ""
                : line
                      .replace(/^\s*(#+|[-*+>]|\d+\.)\s+/, "")
                      .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
                      .replace(/(\*\*|__|`)/g, "")
                      .replace(/^[\s|:-]+$/, "")
                      .trim();

            if (text) {
                return text.slice(0, 140);
            }
        }
    }

    if (block) {
        return block === "openui" || block === "openui-lang" ? "Visual reply" : `Code: ${block}`;
    }

    if (role === "user") {
        return (
            parts.flatMap((p) => (p.type === "file" || p.type === "image" ? [p.name || "Image"] : [])).join(", ") ||
            "Sent by a plugin"
        );
    }

    return status === "streaming"
        ? "Writing…"
        : status === "error"
          ? "Failed"
          : parts.some((p) => p.type === "tool")
            ? "Used tools"
            : "Empty reply";
}

/** Marks at the edge of the chat, one for each message. Pointing at them lists the messages by their first line. */
export function JumpMarks({
    path,
    limit,
    scroller,
    onJump
}: {
    /** Marks at once. Never more than fit. */
    limit: number;
    path: Message[];
    scroller: RefObject<HTMLDivElement | null>;
    onJump: (id: string) => void;
}) {
    const stops = useMemo<Stop[]>(
        () =>
            path.map((m) => ({
                id: m.id,
                mine: m.role === "user",
                text: titleOf(m),
                notes: !!m.compact,
                pinned: m.pinned
            })),
        [path]
    );

    const [current, setCurrent] = useState(0);
    const [open, setOpen] = useState(false);
    const [fits, setFits] = useState(40);
    /** Which of the visible marks the mouse is on, and the message that the strip starts with while it is there. */
    const [at, setAt] = useState<number | null>(null);
    const [from, setFrom] = useState(0);
    const root = useRef<HTMLElement>(null);
    const strip = useRef<HTMLButtonElement>(null);
    const timer = useRef<number | undefined>(undefined);

    const later = (next: boolean, wait: number) => {
        clearTimeout(timer.current);
        timer.current = window.setTimeout(() => setOpen(next), wait);
    };

    useEffect(() => () => clearTimeout(timer.current), []);

    useEffect(() => {
        const el = scroller.current;

        if (!el) {
            return;
        }

        let frame = 0;

        const find = () => {
            frame = 0;
            const all = el.querySelectorAll("[data-message-id]");
            const line = el.getBoundingClientRect().top + 60;

            // The last one that starts above the line. They are in order, so half of them can be left out each time.
            let low = 0;
            let high = all.length - 1;

            while (low < high) {
                const middle = Math.ceil((low + high) / 2);

                if (all[middle].getBoundingClientRect().top <= line) {
                    low = middle;
                } else {
                    high = middle - 1;
                }
            }

            setCurrent(el.scrollTop > 0 && el.scrollHeight - el.scrollTop - el.clientHeight < 4 ? all.length - 1 : low);
        };

        const soon = () => {
            frame ||= requestAnimationFrame(find);
        };

        soon();
        el.addEventListener("scroll", soon, { passive: true });

        return () => {
            el.removeEventListener("scroll", soon);
            cancelAnimationFrame(frame);
        };
    }, [scroller, stops]);

    useEffect(() => {
        if (!open) {
            return;
        }

        root.current!.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "center" });

        const outside = (e: PointerEvent) => {
            if (!root.current!.contains(e.target as Node)) {
                setOpen(false);
            }
        };

        window.addEventListener("pointerdown", outside);
        return () => window.removeEventListener("pointerdown", outside);
    }, [open]);

    useEffect(() => {
        const el = scroller.current;

        if (!el) {
            return;
        }

        const measure = new ResizeObserver(() => setFits(Math.max(6, Math.floor((el.clientHeight * 0.8 - 16) / MARK))));

        measure.observe(el);
        return () => measure.disconnect();
    }, [scroller]);

    const count = Math.min(stops.length, fits, limit);
    const last = stops.length - count;

    // Without the mouse on it, the strip follows the chat.
    const first = Math.max(0, Math.min(last, at === null ? current - Math.floor(count / 2) : from));
    const aim = at === null ? null : Math.min(first + at, stops.length - 1);

    useEffect(() => {
        if (aim !== null && open) {
            root.current?.querySelectorAll("li")[aim]?.scrollIntoView({ block: "nearest" });
        }
    }, [aim, open]);

    useEffect(() => {
        if (at === null) {
            return;
        }

        const way = at < EDGE ? -1 : at >= count - EDGE ? 1 : 0;

        if (!way || first + way < 0 || first + way > last) {
            return;
        }

        // The outermost mark moves it faster than the one beside it.
        const timer = setTimeout(() => setFrom(first + way), at === 0 || at === count - 1 ? 60 : 140);

        return () => clearTimeout(timer);
    }, [at, first, last, count]);

    const lastNotes = stops.findLastIndex((s) => s.notes);

    // The marks are too thin to hit, so each one answers for the space around it.
    const markAt = (y: number) => {
        const box = strip.current!.firstElementChild!.getBoundingClientRect();

        return Math.max(0, Math.min(count - 1, Math.floor((y - box.top) / MARK)));
    };

    const point = (y: number) => {
        const next = markAt(y);

        if (at === null) {
            setFrom(first);
        }

        if (next !== at) {
            setAt(next);
        }

        return (at === null ? first : from) + next;
    };

    if (stops.filter((s) => s.mine).length < 2) {
        return null;
    }

    return (
        <nav
            className="jump"
            ref={root}
            aria-label="Jump to a message"
            onPointerEnter={(e) => e.pointerType === "mouse" && later(true, 120)}
            onPointerLeave={(e) => {
                if (e.pointerType === "mouse") {
                    later(false, 250);
                    setAt(null);
                }
            }}
            onBlur={(e) => {
                if (!e.currentTarget.contains(e.relatedTarget)) {
                    later(false, 0);
                }
            }}
            onKeyDown={(e) => {
                if (e.key === "Escape" && open) {
                    e.stopPropagation();
                    setOpen(false);
                    root.current!.querySelector<HTMLElement>(".marks")!.focus();
                }

                const move = { ArrowDown: 1, ArrowUp: -1 }[e.key];

                if (!move || !open) {
                    return;
                }

                e.preventDefault();
                const items = [...root.current!.querySelectorAll<HTMLElement>("li button")];
                const now = items.indexOf(document.activeElement as HTMLElement);

                items[now < 0 ? current : now + move]?.focus();
            }}
        >
            <button
                type="button"
                className={`marks ${first > 0 ? "above" : ""} ${first < last ? "below" : ""}`}
                ref={strip}
                aria-label="List of messages"
                aria-expanded={open}
                onPointerMove={(e) => {
                    if (e.pointerType === "mouse") {
                        point(e.clientY);
                    }
                }}
                onClick={(e) => {
                    clearTimeout(timer.current);

                    // A finger or the keyboard cannot point at one of them, so those get the list.
                    if ((e.nativeEvent as PointerEvent).pointerType === "mouse") {
                        onJump(stops[Math.min(point(e.clientY), stops.length - 1)].id);
                    }

                    setOpen(true);
                }}
            >
                {stops.slice(first, first + count).map((s, n) => (
                    <i
                        key={n}
                        className={`${s.mine ? "mine" : ""} ${first + n <= lastNotes ? "past" : ""} ${first + n === current ? "on" : ""} ${n === at ? "aimed" : ""} ${s.pinned ? "kept" : ""}`}
                    />
                ))}
            </button>
            {open && (
                <ol>
                    {stops.map((s, i) => (
                        <li
                            key={s.id}
                            className={`${s.mine ? "mine" : ""} ${s.notes ? "noted" : ""} ${s.pinned ? "kept" : ""} ${i === aim ? "aimed" : ""}`}
                        >
                            <button
                                type="button"
                                aria-current={i === current ? "true" : undefined}
                                title={s.text}
                                onClick={() => {
                                    onJump(s.id);
                                    setOpen(false);
                                }}
                            >
                                <i />
                                <span>{s.text}</span>
                            </button>
                        </li>
                    ))}
                </ol>
            )}
        </nav>
    );
}
