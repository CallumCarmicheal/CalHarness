import { useLayoutEffect, useRef, useState } from "react";
import { Icon } from "./icons";
import { Markdown } from "./Markdown";
import { FOLDED } from "./window";

/** What the user wrote. A long one fades out, with an arrow to see all of it. */
export function Asked({ text }: { text: string }) {
    const inner = useRef<HTMLDivElement>(null);
    const [tall, setTall] = useState(false);
    const [open, setOpen] = useState(false);

    useLayoutEffect(() => {
        const el = inner.current!;
        const measure = () => setTall(el.offsetHeight > FOLDED * 1.25); // A little over it is shown whole, or the arrow would hide next to nothing.;

        measure();
        const watch = new ResizeObserver(measure);

        watch.observe(el);
        return () => watch.disconnect();
    }, []);

    const folded = tall && !open;

    const toggle = () => {
        setOpen(!open);
        // Folded from its end, the message would be far above the view.
        const article = inner.current!.closest("article");

        if (open) {
            requestAnimationFrame(() => {
                if (article && article.getBoundingClientRect().top < 60) {
                    article.scrollIntoView({ block: "start" });
                }
            });
        }
    };

    return (
        <div className={`asked ${folded ? "folded" : ""}`}>
            <div className="asked-text" style={folded ? { maxHeight: FOLDED } : undefined}>
                <div ref={inner}>
                    <Markdown text={text} />
                </div>
            </div>
            {tall && (
                <button
                    type="button"
                    className="unfold"
                    aria-expanded={open}
                    aria-label={open ? "Show less" : "Show the whole message"}
                    title={open ? "Show less" : "Show the whole message"}
                    onClick={toggle}
                >
                    <Icon name={open ? "up" : "down"} size={16} />
                </button>
            )}
        </div>
    );
}
