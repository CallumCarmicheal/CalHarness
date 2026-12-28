import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { FlagRows } from "./Access";
import { Icon } from "./icons";
import type { Workspace } from "./types";
import { Dialog, IconButton } from "./ui";

interface Folder {
    name: string;
    path: string;
    /** One of the usual folders of the user. */
    home?: boolean;
}

interface Listing {
    /** Empty at the start, where the drives are. */
    path: string;
    above: Folder[];
    folders: Folder[];
    more: boolean;
}

/** Goes through the folders of this computer to pick one. */
export function MountDialog({
    workspace,
    onDone,
    onClose
}: {
    workspace: Workspace;
    onDone: (all: Workspace[]) => void;
    onClose: () => void;
}) {
    const [at, setAt] = useState<Listing | null>(null);
    const [typed, setTyped] = useState("");
    const [filter, setFilter] = useState("");
    const [access, setAccess] = useState("r");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const newest = useRef(0);
    const list = useRef<HTMLUListElement>(null);
    const field = useRef<HTMLInputElement>(null);

    const go = useCallback((path: string) => {
        const mine = ++newest.current;
        const before = field.current?.value;

        setBusy(true);
        return api<Listing>("GET", `/browse?path=${encodeURIComponent(path)}`).then(
            (found) => {
                if (mine !== newest.current) {
                    return null;
                }

                setAt(found);

                if (field.current?.value === before) {
                    setTyped(found.path);
                } // Not over what was typed meanwhile.

                setFilter("");
                setError("");
                setBusy(false);
                list.current?.scrollTo(0, 0);
                return found;
            },
            (e: Error) => {
                if (mine === newest.current) {
                    setError(e.message);
                    setBusy(false);
                }

                return null;
            }
        );
    }, []);

    useEffect(() => {
        void go(localStorage.getItem("browsed") ?? "").then((found) => {
            if (!found && localStorage.getItem("browsed")) {
                void go("");
            }
        });
    }, [go]);

    const up = at?.path ? (at.above.at(-2)?.path ?? "") : null;
    const known = workspace.mounts.map((m) => m.path.toLowerCase());
    const mounted = !!at && known.includes(at.path.toLowerCase());
    const shown = (at?.folders ?? []).filter((f) => f.name.toLowerCase().includes(filter.trim().toLowerCase()));

    const mount = async () => {
        // What was typed counts too, without going there first.
        const path = typed.trim() || at?.path;

        if (!path) {
            return;
        }

        setBusy(true);

        try {
            const made = await api<{ workspaces: Workspace[] }>("POST", `/workspaces/${workspace.id}/mounts`, {
                path,
                access
            });

            if (at && up !== null) {
                localStorage.setItem("browsed", up);
            }

            onDone(made.workspaces);
            onClose();
        } catch (e) {
            setError((e as Error).message);
            setBusy(false);
        }
    };

    const name =
        typed
            .replace(/[\\/"]+$/, "")
            .split(/[\\/]/)
            .pop() || typed;

    return (
        <Dialog title="Add a mount" className="mount-dialog" wide onClose={onClose}>
            <p className="hint">Choose the folder of this computer that the model may work in.</p>
            <form
                className="browse-path"
                onSubmit={(e) => {
                    e.preventDefault();
                    void go(typed);
                }}
            >
                <IconButton icon="up" label="Up one folder" disabled={up === null} onClick={() => void go(up!)} />
                <input
                    ref={field}
                    className="code"
                    aria-label="Path"
                    spellCheck={false}
                    autoFocus
                    placeholder="Pick one below, or paste a path here"
                    value={typed}
                    onChange={(e) => {
                        setTyped(e.target.value);
                        setError("");
                    }}
                />
                <button type="submit" disabled={typed.trim() === (at?.path ?? "")}>
                    Go
                </button>
            </form>
            <nav className="crumbs" aria-label="Folders above">
                <button type="button" className="link" disabled={!at?.path} onClick={() => void go("")}>
                    This computer
                </button>
                {at?.above.map((f, i) => (
                    <span key={f.path}>
                        <Icon name="right" size={11} />
                        <button
                            type="button"
                            className="link"
                            disabled={i === at.above.length - 1}
                            onClick={() => void go(f.path)}
                        >
                            {f.name.replace(/[\\/]$/, "") || f.name}
                        </button>
                    </span>
                ))}
            </nav>
            {(at?.folders.length ?? 0) > 12 && (
                <input
                    type="search"
                    aria-label="Filter these folders"
                    placeholder="Filter these folders"
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                    onKeyDown={(e) => {
                        if (e.key === "Enter" && shown.length === 1) {
                            void go(shown[0].path);
                        }
                    }}
                />
            )}
            <ul
                className="browse-list"
                ref={list}
                aria-label="Folders"
                aria-busy={busy}
                onKeyDown={(e) => {
                    const rows = [...list.current!.querySelectorAll("button")];
                    const now = rows.indexOf(document.activeElement as HTMLButtonElement);

                    if (e.key === "Backspace" && up !== null) {
                        void go(up);
                    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                        rows[Math.max(0, Math.min(rows.length - 1, now + (e.key === "ArrowDown" ? 1 : -1)))]?.focus();
                    } else {
                        return;
                    }

                    e.preventDefault();
                }}
            >
                {shown.map((f) => (
                    <li key={f.path}>
                        <button type="button" title={f.path} onClick={() => void go(f.path)}>
                            <Icon name={at!.path || f.home ? "folder" : "disk"} size={16} />
                            <span>{f.name}</span>
                            {known.includes(f.path.toLowerCase()) && <small>Mounted</small>}
                            <Icon name="right" size={13} />
                        </button>
                    </li>
                ))}
                {at && !shown.length && (
                    <li className="hint">
                        {filter
                            ? "No folder here has this in its name."
                            : "There are no folders in this one. You can still choose it."}
                    </li>
                )}
                {at?.more && <li className="hint">Not all are shown. Paste the path of the one you want.</li>}
            </ul>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <section className="mount-access">
                <h3>New chats here may</h3>
                <FlagRows label="New chats may" value={access} onChange={setAccess} />
            </section>
            <footer>
                <button type="button" onClick={onClose}>
                    Cancel
                </button>
                <button
                    type="button"
                    className="primary"
                    disabled={busy || !typed.trim() || mounted}
                    onClick={() => void mount()}
                >
                    {mounted ? "Mounted already" : typed.trim() ? `Mount ${name}` : "Mount"}
                </button>
            </footer>
        </Dialog>
    );
}
