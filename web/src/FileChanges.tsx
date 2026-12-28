import { useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import type { FileChange } from "./types";
import { Dialog, Switch } from "./ui";

interface Told {
    files: { path: string; what: "deleted" | "comes back" | "changed" }[];
    left: { path: string; why: string }[];
}

const WHAT = { deleted: "is deleted", "comes back": "comes back", changed: "is changed back" };
const AGAIN = { deleted: "is deleted", "comes back": "is made again", changed: "is changed again" };
const files = (n: number) => (n === 1 ? "1 file" : `${n} files`);

/** What a reply changed on the disk, with the way back. */
export function FileChanges({
    message,
    isLast,
    changes,
    busy
}: {
    message: string;
    isLast: boolean;
    changes: FileChange[];
    busy: boolean;
}) {
    const [asking, setAsking] = useState<"undo" | "again" | null>(null);
    const count = (undone: boolean) => new Set(changes.filter((c) => c.undone === undone).map((c) => c.path)).size;

    const done = count(false);
    const undone = count(true);

    return (
        <div className="file-changes" role="group" aria-label="Changed files">
            <Icon name="edit" size={14} />
            <span>{done ? `Changed ${files(done)}` : `${files(undone)} put back`}</span>
            {!!done && (
                <button type="button" className="link" disabled={busy} onClick={() => setAsking("undo")}>
                    Undo…
                </button>
            )}
            {!!undone && (
                <button type="button" className="link" disabled={busy} onClick={() => setAsking("again")}>
                    Do again…
                </button>
            )}
            {asking && (
                <Ask message={message} isLast={isLast} again={asking === "again"} onClose={() => setAsking(null)} />
            )}
        </div>
    );
}

function Ask({
    message,
    isLast,
    again,
    onClose
}: {
    message: string;
    isLast: boolean;
    again: boolean;
    onClose: () => void;
}) {
    const [below, setBelow] = useState(false);
    const [told, setTold] = useState<Told | null>(null);
    const [done, setDone] = useState(false);
    const [failed, setFailed] = useState("");
    const send = (look: boolean) => api<Told>("POST", `/messages/${message}/files`, { below, again, look });

    useEffect(() => {
        let current = true;

        setTold(null);

        send(true).then(
            (t) => {
                if (current) {
                    setTold(t);
                    setFailed("");
                }
            },
            (e: Error) => current && setFailed(e.message)
        );

        return () => {
            current = false;
        };
    }, [below]);

    const run = () =>
        void send(false).then(
            (t) => {
                if (t.left.length) {
                    setTold(t);
                    setDone(true);
                } else {
                    onClose();
                }
            },
            (e: Error) => setFailed(e.message)
        );

    return (
        <Dialog title={again ? "Do these changes again?" : "Undo changes to files?"} onClose={onClose}>
            {!isLast && !done && <Switch label="Also those of the replies below" checked={below} onChange={setBelow} />}
            {told && (
                <ul className="undo-files">
                    {told.files.map((f) => (
                        <li key={f.path}>
                            <code>{f.path}</code>
                            <span>{done ? "Done" : (again ? AGAIN : WHAT)[f.what]}</span>
                        </li>
                    ))}
                    {told.left.map((f) => (
                        <li key={f.path} className="left">
                            <code>{f.path}</code>
                            <span>Left as it is: {f.why}</span>
                        </li>
                    ))}
                </ul>
            )}
            {told && !told.files.length && !told.left.length && (
                <p className="hint">The files are already like that.</p>
            )}
            {failed && (
                <p className="error" role="alert">
                    {failed}
                </p>
            )}
            <p className="hint">The messages stay. What a command changed is not covered.</p>
            <footer>
                {done ? (
                    <button type="button" autoFocus onClick={onClose}>
                        Close
                    </button>
                ) : (
                    <>
                        <button type="button" autoFocus onClick={onClose}>
                            Cancel
                        </button>
                        <button type="button" className="primary" disabled={!told?.files.length} onClick={run}>
                            {again ? "Do again" : "Undo"}
                        </button>
                    </>
                )}
            </footer>
        </Dialog>
    );
}
