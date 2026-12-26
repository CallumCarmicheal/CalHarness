import { createContext, useContext, useEffect, useState } from "react";
import { ago } from "./unread";

/** When the open chat was last in view, before the reader came back to it. */
export const SeenContext = createContext<number | undefined>(undefined);

/** What stands below this came while the reader was away. */
export function NewLine() {
  const seen = useContext(SeenContext);
  const [, tick] = useState(0);
  useEffect(() => { const timer = setInterval(() => tick((n) => n + 1), 30_000); return () => clearInterval(timer); }, []);
  return (
    <div className="new-line" role="separator" aria-label="New since you were last here">
      <i /><span title={seen ? new Date(seen).toLocaleString() : undefined}><b>New</b>{seen && ` · Seen ${ago(seen)}`}</span>
    </div>
  );
}
