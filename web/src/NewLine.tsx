import { createContext, useContext, useEffect, useState } from "react";
import { Icon } from "./icons";
import { ago } from "./unread";

/** When the open chat was last in view, before the reader came back to it, and how to take the line away. */
export const SeenContext = createContext<{
    at?: number;
    /** It is on its way out. */
    leaving?: boolean;
    onDismiss?: () => void;
}>({});

/** What stands below this came while the reader was away. */
export function NewLine() {
    const { at: seen, leaving, onDismiss } = useContext(SeenContext);
    const [, tick] = useState(0);

    useEffect(() => {
        const timer = setInterval(() => tick((n) => n + 1), 30_000);

        return () => clearInterval(timer);
    }, []);

    return (
        <button
            type="button"
            className={`new-line ${leaving ? "leaving" : ""}`}
            aria-label="New since you were last here. Click to remove this line"
            title={`${seen ? `Last seen ${new Date(seen).toLocaleString()}. ` : ""}Click to remove this line.`}
            onClick={onDismiss}
        >
            <i />
            <span>
                <b>New</b>
                {seen && ` · Seen ${ago(seen)}`}
                <Icon name="close" size={11} />
            </span>
        </button>
    );
}
