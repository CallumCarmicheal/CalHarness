import { useEffect, useId, useRef, useState, type InputHTMLAttributes } from "react";
import { placeList } from "./placeList";

/** What the lists to pick a model or a name from have in common: a button, and a list with a search over the page. */
export function usePickList<T>(rows: T[], query: string, setQuery: (query: string) => void) {
    const [open, setOpen] = useState(false);
    const [at, setAt] = useState(0);
    const button = useRef<HTMLButtonElement>(null);
    const list = useRef<HTMLDivElement>(null);
    const id = useId();

    useEffect(() => {
        if (open) {
            list.current!.querySelector(`[data-at="${at}"]`)?.scrollIntoView({ block: "nearest" });
        }
    }, [at, open]);

    /** Opens or closes the list. The answer is whether it is open now. */
    const toggle = (width: number, chosen: number): boolean => {
        const el = list.current!;

        if (el.matches(":popover-open")) {
            el.hidePopover();
            return false;
        }

        placeList(button.current!, el, width);
        setQuery("");
        setAt(Math.max(0, chosen));
        el.showPopover();
        el.querySelector("input")?.focus();
        return true;
    };

    const close = () => {
        list.current!.hidePopover();
        button.current!.focus();
    };

    /** For the search, which keeps the focus while the arrow keys go through the list. */
    const search = (onChoose: (row?: T) => void): InputHTMLAttributes<HTMLInputElement> => ({
        type: "search",
        role: "combobox",
        "aria-expanded": true,
        "aria-controls": id,
        "aria-activedescendant": rows[at] ? `${id}-${at}` : undefined,
        value: query,
        onChange: (e) => {
            setQuery(e.target.value);
            setAt(0);
        },
        onKeyDown: (e) => {
            const to = { ArrowDown: at + 1, ArrowUp: at - 1 }[e.key];

            if (to !== undefined) {
                setAt((to + rows.length) % Math.max(1, rows.length));
            } else if (e.key === "Enter") {
                onChoose(rows[at]);
            } else {
                return;
            }

            e.preventDefault();
        }
    });

    const option = (i: number, isChosen: boolean) => ({
        id: `${id}-${i}`,
        "data-at": i,
        role: "option",
        "aria-selected": isChosen,
        className: i === at ? "at" : "",
        onPointerMove: () => i !== at && setAt(i)
    });

    return { open, setOpen, button, list, id, toggle, close, search, option };
}
