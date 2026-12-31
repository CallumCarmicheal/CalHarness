import { useCallback, useEffect, useRef, useState } from "react";
import { chatLink } from "./newTab";
import { api } from "./api";
import { Icon, type IconName } from "./icons";
import { IconButton } from "./ui";
import { ago } from "./unread";

// All work that nobody waits for: what runs, what comes next and why it waits, and what went wrong. See server/tasks.py.

type Act = "start" | "stop" | "drop" | "dismiss";

interface Task {
    id: string;
    kind: "reply" | "notes" | "chat" | "job" | "queue" | "library" | "command";
    state: "running" | "waiting" | "failed" | "out" | "finished";
    what: string;
    why?: string;
    /** What can be done with it. */
    can: Act[];
    chat?: { id: string; title: string; agent: boolean };
    message?: string;
    /** Of a file in the Library. */
    item?: string;
    path?: string;
    workspace?: string;
    done?: number;
    total?: number;
    share?: number;
    since?: number;
    at?: number;
    seconds?: number | null;
}

interface All {
    items: Task[];
    /** Files of the Library that are not listed. */
    more: number;
    /** Summaries of the Library are turned off. */
    off: boolean;
}

const ICONS: Record<Task["kind"], IconName> = {
    reply: "chats",
    notes: "layers",
    chat: "bulb",
    job: "picture",
    queue: "queue",
    library: "library",
    command: "terminal"
};

const GROUPS: [Task["state"], string][] = [
    ["running", "Running"],
    ["failed", "Did not work"],
    ["waiting", "Waiting"],
    ["out", "Left out"],
    ["finished", "Finished"]
];

/** For the button that opens the view: whether something runs in the background, and what failed. */
export function useWork(): { working: number; failed: number } {
    const [now, setNow] = useState({ working: 0, failed: 0 });

    useEffect(() => {
        let live = true;
        let timer = 0;

        const ask = async () => {
            if (!document.hidden) {
                await api<{ working: number; failed: number }>("GET", "/tasks?brief=1").then(
                    (n) => {
                        if (live) {
                            setNow((old) => (old.working === n.working && old.failed === n.failed ? old : n));
                        }
                    },
                    () => {}
                );
            }

            if (live) {
                timer = window.setTimeout(() => void ask(), 8000);
            }
        };

        void ask();

        return () => {
            live = false;
            clearTimeout(timer);
        };
    }, []);

    return now;
}

export const actOn = (id: string, what: Act) => api("POST", "/tasks", { id, do: what });

export function TasksView({
    workspace,
    onOpen,
    onFile,
    onSettings,
    onError
}: {
    workspace: string | null;
    onOpen: (chat: string, message?: string) => void;
    onFile: (id: string) => void;
    onSettings: () => void;
    onError: (text: string) => void;
}) {
    const [all, setAll] = useState<All | null>(null);
    const [problem, setProblem] = useState("");
    const [busy, setBusy] = useState("");
    const busyNow = all?.items.some((t) => t.state === "running") ?? false;
    const alive = useRef(true);

    const ask = useCallback(
        () =>
            api<All>("GET", "/tasks").then(
                (a) => {
                    if (alive.current) {
                        setAll(a);
                        setProblem("");
                    }
                },
                (e: Error) => {
                    if (alive.current) {
                        setProblem(e.message);
                    }
                }
            ),
        []
    );

    useEffect(() => {
        alive.current = true;
        let timer = 0;

        const go = async () => {
            if (!document.hidden) {
                await ask();
            }

            if (alive.current) {
                timer = window.setTimeout(() => void go(), busyNow ? 1500 : 4000);
            }
        };

        void go();

        return () => {
            alive.current = false;
            clearTimeout(timer);
        };
    }, [ask, busyNow]);

    const act = (id: string, what: Act) => {
        setBusy(id);

        void actOn(id, what)
            .then(ask, (e: Error) => onError(e.message))
            .finally(() => setBusy(""));
    };

    const row = (t: Task) => {
        const share = t.total ? (t.done ?? 0) / t.total : t.share;
        const name = t.chat?.title ?? t.path?.split("/").pop() ?? "";

        const reach = t.chat
            ? () => onOpen(t.chat!.id, t.message)
            : t.item && t.workspace === workspace
              ? () => onFile(t.item!)
              : null;

        return (
            <li key={t.id} className={`task ${t.state}`}>
                {t.state === "running" ? (
                    <span className="spinner" />
                ) : (
                    <Icon
                        name={t.state === "finished" ? "check" : t.state === "failed" ? "warning" : ICONS[t.kind]}
                        size={16}
                    />
                )}
                <div>
                    <b>{t.what}</b>
                    {reach ? (
                        <button
                            type="button"
                            className="link"
                            title={t.path ?? `Open ${name}`}
                            {...(t.chat && chatLink(t.chat.id, t.message))}
                            onClick={reach}
                        >
                            {t.chat?.agent && <Icon name="robot" size={13} />}
                            {name}
                        </button>
                    ) : (
                        <span className="hint" title={t.path}>
                            {name}
                        </span>
                    )}
                    {t.why && <small>{t.why}</small>}
                    {share !== undefined && <progress value={share} aria-label={t.what} />}
                    {!!t.total && (
                        <small>
                            {t.done} of {t.total}
                        </small>
                    )}
                    {t.at && (
                        <small>
                            {[
                                ago(t.at),
                                t.seconds
                                    ? `took ${t.seconds < 60 ? `${t.seconds} s` : `${Math.round(t.seconds / 60)} min`}`
                                    : ""
                            ]
                                .filter(Boolean)
                                .join(", ")}
                        </small>
                    )}
                </div>
                <span className="task-tools">
                    {t.can.includes("start") && (
                        <IconButton
                            icon="play"
                            size={14}
                            label={`Start now: ${t.what}, ${name}`}
                            disabled={!!busy}
                            onClick={() => act(t.id, "start")}
                        />
                    )}
                    {t.can.includes("stop") && (
                        <IconButton
                            icon="stop"
                            size={14}
                            label={`Stop: ${t.what}, ${name}`}
                            title={
                                t.kind === "chat" || t.kind === "library"
                                    ? "Stop it for now. It goes back in line for later."
                                    : "Stop"
                            }
                            disabled={!!busy}
                            onClick={() => act(t.id, "stop")}
                        />
                    )}
                    {t.can.includes("drop") && (
                        <IconButton
                            icon="close"
                            size={14}
                            label={`Leave out: ${t.what}, ${name}`}
                            disabled={!!busy}
                            onClick={() => act(t.id, "drop")}
                        />
                    )}
                    {t.can.includes("dismiss") && (
                        <IconButton
                            icon="close"
                            size={14}
                            label={`Dismiss: ${t.what}, ${name}`}
                            title="Take it out of this list. The chat stays as it is."
                            disabled={!!busy}
                            onClick={() => act(t.id, "dismiss")}
                        />
                    )}
                </span>
            </li>
        );
    };

    const some = (what: "start" | "stop") =>
        all?.items.some(
            (t) =>
                t.can.includes(what) &&
                (what === "stop" ? !["reply", "job", "command"].includes(t.kind) : t.state !== "out")
        );

    return (
        <div className="page tasks">
            <p className="hint">
                What CalHarness does by itself, one after another. A reply you wait for always comes first, and what it
                cuts off goes back in line.
            </p>
            {problem && (
                <p className="outcome error" role="alert">
                    {problem}
                </p>
            )}
            <div className="task-all">
                <button type="button" disabled={!!busy || !some("start")} onClick={() => act("all", "start")}>
                    <Icon name="play" size={14} />
                    Start all now
                </button>
                <button type="button" disabled={!!busy || !some("stop")} onClick={() => act("all", "stop")}>
                    <Icon name="stop" size={14} />
                    Stop all for now
                </button>
            </div>
            {GROUPS.map(([state, title]) => {
                const items = all?.items.filter((t) => t.state === state) ?? [];

                if (state === "finished") {
                    items.sort((a, b) => (b.at ?? 0) - (a.at ?? 0));
                }

                const count = items.length + (state === "waiting" ? (all?.more ?? 0) : 0);

                return (
                    count > 0 && (
                        <section key={state} aria-label={title}>
                            <h3>
                                {title} <small>{count}</small>
                                {items.filter((t) => t.can.includes("dismiss")).length > 1 && (
                                    <button
                                        type="button"
                                        className="link"
                                        disabled={!!busy}
                                        onClick={() => act("all", "dismiss")}
                                    >
                                        Dismiss all
                                    </button>
                                )}
                            </h3>
                            <ul>{items.map(row)}</ul>
                            {state === "waiting" && !!all?.more && (
                                <p className="hint">And {all.more} more files of the Library.</p>
                            )}
                        </section>
                    )
                );
            })}
            {all && !all.items.length && <p className="hint">Nothing to do right now.</p>}
            {all?.off && (
                <p className="hint">
                    Files of the Library are not summed up by themselves.{" "}
                    <button type="button" className="link" onClick={onSettings}>
                        Change that in the settings
                    </button>
                </p>
            )}
        </div>
    );
}
