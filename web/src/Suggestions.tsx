import { useContext } from "react";
import { MenuContext } from "./ContextMenu";

/** Things to say next, made in the background after a reply. */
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

    return (
        <section className="suggestions" aria-label="Suggested messages">
            {items.map((text) => (
                <button
                    key={text}
                    type="button"
                    onClick={() => onSend(text)}
                    onContextMenu={(e) =>
                        openMenu(e, [
                            { label: "Send", icon: "send", onSelect: () => onSend(text) },
                            { label: "Edit before sending", icon: "edit", onSelect: () => onEdit(text) }
                        ])
                    }
                >
                    {text}
                </button>
            ))}
        </section>
    );
}
