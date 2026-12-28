import { useEffect, useRef, useState, type RefObject } from "react";
import { copyText } from "./clipboard";

/** Copies a text. `copied` is true for a moment afterwards, for a button to say so. */
export function useCopy(): { copied: boolean; copy: (text: string) => void } {
    const [copied, setCopied] = useState(false);

    useEffect(() => {
        if (!copied) {
            return;
        }

        const timer = setTimeout(() => setCopied(false), 1500);

        return () => clearTimeout(timer);
    }, [copied]);

    const copy = (text: string) =>
        void copyText(text).then(
            () => setCopied(true),
            () => {}
        );

    return { copied, copy };
}

/** The time, which goes on while something shows it. */
export function useNow(every: number): number {
    const [now, setNow] = useState(Date.now);

    useEffect(() => {
        const timer = setInterval(() => setNow(Date.now()), every);

        return () => clearInterval(timer);
    }, [every]);

    return now;
}

/**
 * Closes something that lies over the page on a press outside of it, and on Escape, which then does nothing else.
 * Both are left to a dialog that is open on top of it.
 */
export function useClosing(
    open: boolean,
    box: RefObject<HTMLElement | null>,
    onClose: () => void,
    {
        besides,
        focus = true
    }: { /** Where a press does not count as outside. */ besides?: string; focus?: boolean } = {}
) {
    const close = useRef(onClose);

    close.current = onClose;

    useEffect(() => {
        if (!open) {
            return;
        }

        const isCovered = () => {
            const dialog = document.querySelector("dialog[open]");

            return !!dialog && !dialog.contains(box.current);
        };

        const press = (e: PointerEvent) => {
            const at = e.target as Element;

            if (!isCovered() && !box.current?.contains(at) && !(besides && at.closest(besides))) {
                close.current();
            }
        };

        const key = (e: KeyboardEvent) => {
            if (e.key !== "Escape" || isCovered()) {
                return;
            }

            e.stopPropagation();
            close.current();

            if (focus) {
                box.current?.querySelector("button")?.focus();
            }
        };

        document.addEventListener("pointerdown", press);
        document.addEventListener("keydown", key, true);

        return () => {
            document.removeEventListener("pointerdown", press);
            document.removeEventListener("keydown", key, true);
        };
    }, [open, besides, focus]);
}
