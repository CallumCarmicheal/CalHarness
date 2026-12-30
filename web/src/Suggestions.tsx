import { useContext, useState } from "react";
import { copyText } from "./clipboard";
import { MenuContext } from "./ContextMenu";

/** What is selected within this element. */
function isSelected(el: Element): string {
    const now = getSelection();

    return now && !now.isCollapsed && el.contains(now.anchorNode) ? now.toString() : "";
}

/** Things to say next, made in the background after a reply. Each is pressed like a button, and can be selected like text, which a real button does not allow well. */
export function Suggestions({
    items,
    onSend,
    onEdit
}: {
    items: string[];
    onSend: (text: string) => void;
    onEdit: (text: string) => void;
}) {
    const openMenu = useContext(MenuContext);

    /** Where the mouse went down. Only that line can be selected then, however the mouse moves. */
    const [from, setFrom] = useState<string | null>(null);

    return (
        <section className="suggestions" aria-label="Suggested messages" data-one={from !== null || undefined}>
            {items.map((text) => (
                <div
                    key={text}
                    className={from === text ? "from" : undefined}
                    onPointerDown={(e) => {
                        if (e.pointerType === "mouse" && e.button === 0) {
                            setFrom(text);

                            for (const over of ["pointerup", "pointercancel"]) {
                                window.addEventListener(over, () => setFrom(null), { once: true });
                            }
                        }
                    }}
                >
                    <span
                        role="button"
                        tabIndex={0}
                        onClick={(e) => {
                            if (!isSelected(e.currentTarget)) {
                                onSend(text);
                            }
                        }}
                        onKeyDown={(e) => {
                            if ((e.key === "Enter" || e.key === " ") && !e.repeat) {
                                e.preventDefault();
                                onSend(text);
                            }
                        }}
                        onContextMenu={(e) =>
                            openMenu(e, [
                                { label: "Send", icon: "send", onSelect: () => onSend(text) },
                                { label: "Edit before sending", icon: "edit", onSelect: () => onEdit(text) },
                                { label: "Copy", icon: "copy", onSelect: () => void copyText(text).catch(() => {}) }
                            ])
                        }
                    >
                        {text}
                    </span>
                </div>
            ))}
        </section>
    );
}
