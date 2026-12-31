import { createContext, useContext, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import { duration } from "./Thinking";
import type { ChatCommand, ContextPart, ToolPart } from "./types";
import { Dialog, IconButton } from "./ui";

// Commands that run in the background of a chat, see server/background_commands.py.

/** Shows the output of one. Null where there is nothing to look it up in, such as a shared copy. */
export const CommandContext = createContext<((id: string) => void) | null>(null);

interface Command {
    id: string;
    command: string;
    folder: string;
    state: "running" | "ended" | "late" | "stopped" | "interrupted";
    code: number | null;
    output: string;
    started_at: number;
    ended_at: number | null;
}

const ENDS = {
    late: "Stopped, because its time was up",
    stopped: "Stopped",
    interrupted: "Cut off when CalHarness closed"
};

function howItIs(c: Command): string {
    const took = duration(((c.ended_at ?? Date.now()) - c.started_at) / 1000);

    if (c.state === "running") {
        return `Running for ${took}`;
    }

    return `${c.state === "ended" ? `Ended with exit code ${c.code}` : ENDS[c.state]}, after ${took}`;
}

/** The output of a command, which grows while it runs. */
export function CommandWindow({
    chat,
    id,
    may,
    onClose
}: {
    chat: string;
    id: string;
    may: boolean;
    onClose: () => void;
}) {
    const [command, setCommand] = useState<Command | null>(null);
    const [problem, setProblem] = useState("");
    const [asked, setAsked] = useState(0);
    const box = useRef<HTMLPreElement>(null);
    const atEnd = useRef(true);

    useEffect(() => {
        let live = true;
        let timer = 0;

        const look = async () => {
            try {
                const now = await api<Command>("GET", `/chats/${chat}/commands/${id}`);

                if (live) {
                    setCommand(now);
                    setProblem("");

                    if (now.state === "running") {
                        timer = window.setTimeout(() => void look(), 1000);
                    }
                }
            } catch (e) {
                if (live) {
                    setProblem((e as Error).message);
                }
            }
        };

        void look();

        return () => {
            live = false;
            clearTimeout(timer);
        };
    }, [chat, id, asked]);

    // It follows the end, unless the reader has scrolled up.
    useEffect(() => {
        if (box.current && atEnd.current) {
            box.current.scrollTop = box.current.scrollHeight;
        }
    }, [command?.output]);

    const stop = () =>
        void api("POST", `/chats/${chat}/commands/${id}/stop`).then(
            () => setAsked((n) => n + 1),
            (e: Error) => setProblem(e.message)
        );

    return (
        <Dialog title="Command in the background" onClose={onClose} wide className="command-window">
            {problem && <p role="alert">{problem}</p>}
            {command && (
                <>
                    <pre className="command-line">{command.command}</pre>
                    <p className="hint" role="status">
                        {howItIs(command)}, in {command.folder}
                    </p>
                    <pre
                        ref={box}
                        className="command-output"
                        tabIndex={0}
                        aria-label="Output"
                        onScroll={(e) => {
                            const at = e.currentTarget;

                            atEnd.current = at.scrollHeight - at.scrollTop - at.clientHeight < 30;
                        }}
                    >
                        {command.output || (command.state === "running" ? "Nothing yet" : "It wrote nothing")}
                    </pre>
                    {may && command.state === "running" && (
                        <footer>
                            <button type="button" onClick={stop}>
                                <Icon name="stop" size={14} />
                                Stop it
                            </button>
                        </footer>
                    )}
                </>
            )}
        </Dialog>
    );
}

/** Above the message box: what runs, with a way to its output and to stop it. */
export function CommandsAtWork({
    commands,
    may,
    onStop
}: {
    commands: ChatCommand[];
    may: boolean;
    onStop: (id: string) => void;
}) {
    const open = useContext(CommandContext);

    return commands.length ? (
        <section className="queue-bar commands-bar" aria-label="Commands in the background">
            {commands.map((c) => (
                <div key={c.id}>
                    <button type="button" className="from-chat" title="Show its output" onClick={() => open?.(c.id)}>
                        <span className="spinner" />
                        <code>{c.title}</code>
                        <small>runs in the background</small>
                    </button>
                    {may && <IconButton icon="stop" size={14} label={`Stop ${c.title}`} onClick={() => onStop(c.id)} />}
                </div>
            ))}
        </section>
    ) : null;
}

/** Below the call that started one. */
export function StartedCommands({ parts }: { parts: ToolPart[] }) {
    const open = useContext(CommandContext);
    const started = parts.flatMap((p) => (p.server === "files" && p.data?.command ? [p.data.command] : []));

    return open && started.length ? (
        <div className="started-commands">
            {started.map((c) => (
                <button
                    key={c.id}
                    type="button"
                    className="from-chat"
                    title="Show its output"
                    onClick={() => open(c.id)}
                >
                    <Icon name="terminal" size={14} />
                    <code>{c.title}</code>
                    <small>in the background</small>
                </button>
            ))}
        </div>
    ) : null;
}

/** Where the chat was told how one ended. */
export function CommandResult({ command }: { command: NonNullable<ContextPart["command"]> }) {
    const open = useContext(CommandContext);

    return (
        <button
            type="button"
            className="from-chat"
            title="Show its output"
            disabled={!open}
            onClick={() => open?.(command.id)}
        >
            <Icon name="terminal" size={14} />
            <code>{command.title}</code>
            <small className={command.end.startsWith("failed") ? "failed" : ""}>{command.end}</small>
        </button>
    );
}
