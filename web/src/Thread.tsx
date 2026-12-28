import { look as lookAt, stayAtEnd, type Place } from "./atEnd";
import {
    memo,
    useCallback,
    useEffect,
    useLayoutEffect,
    useRef,
    useSyncExternalStore,
    type ReactNode,
    type RefObject
} from "react";
import { flushSync } from "react-dom";
import type { Message } from "./types";
import { Drawn, firstWhere, guessHeight, SHORT } from "./window";

/** Heights as they were drawn, by message, and the width and look they had then. Kept while the page is open, so that a chat opens at once again. */
const heights = new Map<string, { height: number; look: string }>();
/** Where the mouse or keyboard was used, something may be open or half filled in. These stay drawn, the newest of them. */
const TOUCHED = 30;

const Slot = memo(
    function Slot({
        message: m,
        drawn,
        always,
        width,
        views
    }: {
        message: Message;
        drawn: Drawn;
        always: boolean;
        width: () => number;
        views: Map<string, ReactNode>;
        view: ReactNode;
    }) {
        const on = useSyncExternalStore(
            useCallback((changed) => drawn.listen(m.id, changed), [drawn, m.id]),
            () => drawn.has(m.id)
        );

        if (on || always) {
            return views.get(m.id);
        } // Not the one it was given: a message that was away has not followed the changes.

        return (
            <article
                className={`message away ${m.role}`}
                data-message-id={m.id}
                data-away=""
                aria-label={m.role === "user" ? "You" : "Assistant"}
                style={{ height: heights.get(m.id)?.height ?? guessHeight(m, width()) }}
            />
        );
    },
    (a, b) => {
        // Its place does not need what is in it, but a drawn message does.
        if (a.views !== b.views || a.message !== b.message || a.always !== b.always || a.drawn !== b.drawn) {
            return false;
        }

        return !b.always && !b.drawn.has(b.message.id) ? true : a.view === b.view;
    }
);

/**
 * The messages of a chat. In a long one only those near the view are drawn; the others keep their place with the height they had.
 * What is in view never moves: whatever changes above it is made up for before the next picture.
 */
export function Thread({
    path,
    scroller,
    look,
    keep,
    place,
    message
}: {
    path: Message[];
    scroller: RefObject<HTMLDivElement | null>;
    /** Changes with everything that changes heights. */
    look: string;
    /** Drawn wherever it is. */
    keep: (m: Message) => boolean;
    /** Whether it stays at its end. */
    place: Place;
    message: (m: Message, index: number, slot: (view: ReactNode) => ReactNode) => ReactNode;
}) {
    const drawn = useRef<Drawn>(null as unknown as Drawn);
    const long = path.length > SHORT;
    const all = useRef(false);
    const root = useRef<HTMLDivElement>(null);

    if (!drawn.current) {
        drawn.current = new Drawn();

        for (const m of path.slice(-8)) {
            drawn.current.set(m.id, true);
        } // A chat opens at its end.
    }

    const now = useRef({ path, look, long });

    now.current = { path, look, long };
    const touched = useRef<string[]>([]);
    const views = useRef(new Map<string, ReactNode>()).current;
    const refresh = useRef<(() => void) | null>(null);
    const correct = useRef<(() => void) | null>(null);
    const width = useCallback(() => root.current?.clientWidth ?? 760, []);

    useLayoutEffect(() => {
        const el = scroller.current;
        const box = root.current;

        if (!el || !box || !long) {
            return;
        }

        const set = drawn.current;

        let last = el.scrollTop;
        let moved = 0;
        let fast = false;
        let scrolled = false;
        let filling = 0;
        let idle = 0;
        let rest = 0;
        let closed = false;

        const articles = () => box.querySelectorAll<HTMLElement>("[data-message-id]");
        const lookNow = () => `${box.clientWidth} ${now.current.look}`;

        const measure = () => {
            const look = lookNow();

            for (const a of articles()) {
                if (a.dataset.away === undefined && a.getAttribute("aria-busy") !== "true") {
                    heights.set(a.dataset.messageId!, { height: a.offsetHeight, look });
                }
            }
        };

        /** The message that must not move, and where it is. */
        let held: { id: string; top: number; at: number } | null = null;

        const hold = (first = false) => {
            const list = articles();
            const view = el.getBoundingClientRect();

            // As long as nobody scrolls, the place asked for first counts. Measured anew each time, what is lost in rounding would add up and the text would creep away.
            if (held && !first && el.scrollTop === held.at) {
                const old = box.querySelector<HTMLElement>(`[data-message-id="${held.id}"]`);
                const at = old?.getBoundingClientRect();

                if (at && old!.dataset.away === undefined && at.bottom > view.top && at.top < view.bottom) {
                    return;
                }
            }

            // The first one in view that has been drawn, or else the first in view.
            const from = firstWhere(list.length, (i) => list[i].getBoundingClientRect().bottom > view.top);
            let one = list[from];

            if (!first) {
                for (let i = from; i < list.length && list[i].getBoundingClientRect().top < view.bottom; i++) {
                    if (list[i].dataset.away === undefined) {
                        one = list[i];
                        break;
                    }
                }
            }

            held = one
                ? { id: one.dataset.messageId!, top: one.getBoundingClientRect().top - view.top, at: el.scrollTop }
                : null;
        };

        const putBack = () => {
            // Unless the reader is on the way up, which was not reported yet. At the end it is only lower because the chat got shorter.
            if (stayAtEnd(el, place)) {
                last = el.scrollTop;
                hold();
            } else if (held && Math.abs(el.scrollTop - held.at) > el.clientHeight) {
                held = null;
            } // A leap that was not reported yet: nothing of before is in view.
            else if (held) {
                const one = box.querySelector(`[data-message-id="${held.id}"]`);

                const by = one
                    ? one.getBoundingClientRect().top -
                      el.getBoundingClientRect().top -
                      (held.top - (el.scrollTop - held.at))
                    : 0; // A scroll that was not reported yet is not taken back.

                if (Math.abs(by) < 0.5) {
                    return;
                }

                const before = el.scrollTop;

                el.scrollTop += by;
                place.top += el.scrollTop - before;
                held.at += el.scrollTop - before;
                last += el.scrollTop - before; // Not what the reader scrolled meanwhile, for that is still to be reported.
            }
        };

        /** Changes what is drawn, and holds the message in view where it is. */
        const change = (work: () => void, first = false) => {
            hold(first);
            flushSync(work);
            putBack();
        };

        const wanted = (margin: number) => {
            const list = articles();
            const view = el.getBoundingClientRect();

            const from = firstWhere(list.length, (i) => list[i].getBoundingClientRect().bottom > view.top - margin);
            const to = firstWhere(list.length, (i) => list[i].getBoundingClientRect().top > view.bottom + margin);

            return [...list].slice(from, to).map((a) => a.dataset.messageId!);
        };

        /** Draws one after the other for as long as the time lasts, those in view first. True when none are missing. */
        const draw = (margin: number, time: number, first = false) => {
            const end = performance.now() + time;

            for (const m of margin ? [0, margin] : [0]) {
                for (let round = 0; round < 60; round++) {
                    const missing = wanted(m).filter((id) => !set.has(id));

                    if (!missing.length) {
                        break;
                    }

                    if (performance.now() >= end) {
                        return false;
                    }

                    change(() => set.set(missing[0], true), first);
                }
            }

            return true;
        };

        /** Goes on in the next pictures, so that none of them takes long. */
        const fill = () => {
            cancelAnimationFrame(filling);

            filling = requestAnimationFrame(() => {
                if (closed) {
                    return;
                }

                if (fast && scrolled) {
                    scrolled = false;
                    return fill();
                } // Still flying past.

                if (!draw(el.clientHeight * 1.5, 7, fast)) {
                    fill();
                } else {
                    fast = false;
                }
            });
        };

        const onScroll = () => {
            lookAt(el, place); // Known here before the page has rendered again.

            const way = Math.abs(el.scrollTop - last);
            const again = performance.now() - moved < 100;

            last = el.scrollTop;
            scrolled = true;

            if (way > el.clientHeight * 0.6 && again) {
                fast = true;
            } // Nobody can read this. The outlines are enough until it slows down.
            else {
                const jump = way > el.clientHeight; // What was jumped to stays where it is.

                fast = false;

                if (draw(0, 14, jump)) {
                    draw(600, 3, jump);
                }
            }

            hold(fast);
            fill();
            moved = performance.now(); // Without the time this took, or a slow picture would look like the end of the movement.
            clearTimeout(rest);
            rest = window.setTimeout(settle, 150);
        };

        /** Once it stands still: draw around the view, let go of what is far away, and measure what was never drawn. */
        const settle = () => {
            if (closed) {
                return;
            }

            if (!draw(el.clientHeight * 1.5, 7)) {
                fill();
                rest = window.setTimeout(settle, 60);
                return;
            }

            measure();
            const selecting = !getSelection()?.isCollapsed;

            if (!all.current && !selecting) {
                const near = new Set([...wanted(el.clientHeight * 4), ...touched.current]);
                const far = set.ids().filter((id) => !near.has(id));

                if (far.length) {
                    change(() => {
                        for (const id of far) {
                            set.set(id, false);
                        }
                    });
                }
            }

            cancelIdleCallback(idle);
            idle = requestIdleCallback(ahead);
        };

        const ahead = (time: IdleDeadline) => {
            const look = lookNow();
            const { path } = now.current;

            if (closed || document.hidden || path.at(-1)?.status === "streaming") {
                return;
            }

            const unknown: string[] = [];

            for (let i = path.length - 1; i >= 0 && unknown.length < 40; i--) {
                if (!set.has(path[i].id) && heights.get(path[i].id)?.look !== look) {
                    unknown.push(path[i].id);
                }
            }

            if (!unknown.length) {
                return;
            }

            while (unknown.length && time.timeRemaining() > 4) {
                const id = unknown.shift()!;

                change(() => set.set(id, true));
                const a = box.querySelector<HTMLElement>(`[data-message-id="${id}"]`);

                if (a) {
                    heights.set(id, { height: a.offsetHeight, look });
                }

                change(() => set.set(id, false));
            }

            idle = requestIdleCallback(ahead);
        };

        const touch = (e: Event) => {
            const id = (e.target as Element).closest?.("[data-message-id]")?.getAttribute("data-message-id");

            if (id) {
                touched.current = [...touched.current.filter((t) => t !== id), id].slice(-TOUCHED);
            }

            if (e.type === "pointerdown" && all.current) {
                all.current = false;
                rest = window.setTimeout(settle, 400);
            }
        };

        // The browser's own search and printing only know what is drawn.
        const drawAll = () => {
            all.current = true;

            change(() => {
                for (const m of now.current.path) {
                    set.set(m.id, true);
                }
            });
        };

        const onKey = (e: KeyboardEvent) => {
            if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "f") {
                drawAll();
            }
        };

        const frame = requestAnimationFrame(onScroll);

        correct.current = () => {
            if (!place.on) {
                putBack();
            }
        };

        refresh.current = () => {
            clearTimeout(rest);
            rest = window.setTimeout(settle, 0);
        };

        el.addEventListener("scroll", onScroll, { passive: true });
        box.addEventListener("pointerdown", touch, true);
        box.addEventListener("keydown", touch, true);
        window.addEventListener("keydown", onKey, true);
        window.addEventListener("beforeprint", drawAll);

        // An image that loads, a thought that opens, a window that changes its size. The browser would correct some of it by itself, and all of it twice.
        // This comes after the layout and before the picture, so nobody sees it move.
        const sizes = new ResizeObserver(() => {
            putBack();
            clearTimeout(rest);
            rest = window.setTimeout(settle, 200);
        });

        sizes.observe(box);

        return () => {
            closed = true;
            refresh.current = correct.current = null;
            cancelAnimationFrame(frame);
            clearTimeout(rest);
            cancelAnimationFrame(filling);
            cancelIdleCallback(idle);
            sizes.disconnect();
            el.removeEventListener("scroll", onScroll);
            box.removeEventListener("pointerdown", touch, true);
            box.removeEventListener("keydown", touch, true);
            window.removeEventListener("keydown", onKey, true);
            window.removeEventListener("beforeprint", drawAll);
        };
    }, [long, scroller]);

    useEffect(() => refresh.current?.(), [look, path.length]);
    // A new picture of the page can move what is above. This is made up for at once: a scroll that is still to be reported would take the wrong place for the right one.
    useLayoutEffect(() => correct.current?.());

    return (
        <div className={long ? "messages long" : "messages"} ref={root}>
            {path.map((m, i) =>
                message(m, i, (view) => {
                    views.set(m.id, view);
                    return (
                        <Slot
                            message={m}
                            view={view}
                            views={views}
                            drawn={drawn.current}
                            width={width}
                            always={!long || i === path.length - 1 || keep(m)}
                        />
                    );
                })
            )}
        </div>
    );
}
