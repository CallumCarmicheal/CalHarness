import { useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { complete, Controls, Settled, startOf, TimeLeft, type Answers } from "./Asking";
import { LinkedChats } from "./ChatLinks";
import { draw } from "./Code";
import { Changed, Diff } from "./Diff";
import { useHighlight } from "./highlight";
import { OpenContext } from "./look";
import { Icon } from "./icons";
import { StepNotes } from "./Notes";
import { LibraryContext, WroteItem } from "./LibraryView";
import { PlanList } from "./PlanBar";
import { duration } from "./Thinking";
import type { ToolPart } from "./types";
import { Picture } from "./ui";
import { WEB, WebPages } from "./WebAccess";

const STATES: Record<ToolPart["status"], string> = {
    waiting: "Waiting",
    approval: "Needs your answer",
    running: "Running",
    done: "Done",
    error: "Failed",
    denied: "Not allowed",
    cancelled: "Stopped"
};

export function pretty(text: string): string {
    try {
        const value: unknown = JSON.parse(text);

        return typeof value === "object" && value ? JSON.stringify(value, null, 2) : text;
    } catch {
        return text;
    }
}

export function brief(input: Record<string, unknown>): string {
    return Object.values(input)
        .filter((v) => v !== "" && v !== null)
        .map((v) =>
            typeof v === "string"
                ? v
                : Array.isArray(v) && v.every((x) => typeof x === "string")
                  ? v.join(" · ")
                  : JSON.stringify(v)
        )
        .join(", ")
        .replace(/\s+/g, " ")
        .slice(0, 160);
}

/** What the model wrote in the Library, once each. */
export function WroteItems({ parts }: { parts: ToolPart[] }) {
    const onOpen = useContext(LibraryContext);

    const items = new Map(
        parts.flatMap((p) =>
            p.server === "library" && /^(write|edit)_item$/.test(p.tool ?? "") && p.data?.item
                ? [[p.data.item.id, p.data.item] as const]
                : []
        )
    );

    return items.size ? (
        <div className="wrote-items">
            {[...items.values()].map((i) => (
                <WroteItem key={i.id} item={i} onOpen={onOpen} />
            ))}
        </div>
    ) : null;
}

export function ToolImages({ part }: { part: ToolPart }) {
    if (!part.images?.length) {
        return null;
    }

    return (
        <div className={`tool-images ${part.images.length > 1 || part.tool!.startsWith("view_image") ? "small" : ""}`}>
            {part.images.map((url, i) => (
                <Picture key={i} src={url} alt={`Result ${i + 1} of ${part.tool ?? part.name}`} />
            ))}
        </div>
    );
}

type Decide = (callId: string, answer: Answer) => Promise<boolean>;

export interface Answer {
    decision: "once" | "always" | "always_chat" | "always_server" | "deny" | "hold";
    answers?: Answers;
    args?: Record<string, unknown>;
    reason?: string;
}

function Json({ text }: { text: string }) {
    const highlight = useHighlight();
    const shown = useMemo(() => (/^\s*[[{]/.test(text) ? highlight?.(text, "json", false) : null), [highlight, text]);

    return <pre tabIndex={0}>{shown ? draw(shown.nodes) : text}</pre>;
}

/** Each argument by name, with text as it is instead of in quotes. */
function Arguments({ input, about }: { input: Record<string, unknown>; about?: ToolPart["about"] }) {
    const entries = Object.entries(input);

    if (!entries.length) {
        return <p className="hint">No arguments</p>;
    }

    return (
        <dl className="arguments">
            {entries.map(([key, value]) => (
                <div key={key}>
                    <dt>{key}</dt>
                    <dd>
                        {about && key === "chat" ? (
                            <a className="to-chat" href={`#/chat/${about.id}`} title="Open this chat">
                                <Icon name="chats" size={14} />
                                {about.title}
                            </a>
                        ) : typeof value === "string" ? (
                            <pre tabIndex={0}>{value}</pre>
                        ) : (
                            <Json text={JSON.stringify(value, null, 2)} />
                        )}
                    </dd>
                </div>
            ))}
        </dl>
    );
}

/** One line that unfolds, with a taste of what is in it. */
function Detail({
    title,
    preview,
    children,
    more,
    start = false
}: {
    title: string;
    preview: string;
    children: ReactNode;
    more?: ReactNode;
    start?: boolean;
}) {
    const [open, setOpen] = useState(useContext(OpenContext) || start);

    return (
        <div className="detail">
            <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
                <Icon name={open ? "down" : "right"} size={12} />
                <strong>{title}</strong>
                {!open && <span>{preview}</span>}
            </button>
            {open && (
                <div>
                    {more}
                    {children}
                </div>
            )}
        </div>
    );
}

/** Questions of the model stand in the open, not among its steps. */
export const isQuestion = (part: ToolPart) =>
    part.server === "user" && part.tool === "ask_user" && part.status !== "error";

/** Asks before a call runs. Nothing is sent until the user answers. */
function Ask({
    part,
    name,
    input,
    onDecide
}: {
    part: ToolPart;
    name: string;
    input: Record<string, unknown>;
    onDecide: Decide;
}) {
    const [sent, setSent] = useState(false);
    const [edited, setEdited] = useState<string | null>(null);
    const [reason, setReason] = useState<string | null>(null);
    const [always, setAlways] = useState<"" | "always" | "always_chat" | "always_server">("");
    const [problem, setProblem] = useState("");
    const card = useRef<HTMLElement>(null);

    const controls = part.ask?.controls ?? [];
    const question = part.ask?.kind === "question";
    const plain = part.ask?.kind === "change" || part.ask?.kind === "command";

    const [answers, setAnswers] = useState(() => startOf(controls));
    const ready = complete(controls, answers);

    const answer = async (body: Answer) => {
        if (sent) {
            return;
        }

        setSent(true);

        if (!(await onDecide(part.call_id, body))) {
            setSent(false);
        }
    };

    const deny = () => answer({ decision: "deny", reason: reason ?? undefined });

    const proceed = () => {
        if (!ready) {
            return setProblem(question ? "Pick or write an answer first." : "Something above still needs a choice.");
        }

        let args: Record<string, unknown> | undefined;

        if (edited !== null) {
            try {
                args = JSON.parse(edited) as Record<string, unknown>;

                if (typeof args !== "object" || !args || Array.isArray(args)) {
                    throw new Error("they must be one JSON object");
                }
            } catch (e) {
                return setProblem(`These arguments cannot be used: ${(e as Error).message}`);
            }
        }

        void answer({ decision: always || "once", args, answers: part.ask && answers });
    };

    const keys = useRef({ proceed, deny });

    keys.current = { proceed, deny };

    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            if (!(e.ctrlKey || e.metaKey) || e.altKey || e.repeat || (e.key !== "Enter" && e.key !== ".")) {
                return;
            }

            if (document.querySelector("dialog[open]") || document.querySelector(".tool-ask") !== card.current) {
                return;
            }

            // Someone who is writing a message means that message, not this question.
            const target = e.target as HTMLInputElement;

            if (/^(TEXTAREA|INPUT)$/.test(target.tagName) && !card.current!.contains(target) && target.value) {
                return;
            }

            e.preventDefault();

            if (e.key === "." || (card.current!.contains(target) && target.name === "reason")) {
                void keys.current.deny();
            } else {
                keys.current.proceed();
            }
        };

        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, []);

    const pick = (which: "always" | "always_chat" | "always_server") => (e: React.ChangeEvent<HTMLInputElement>) =>
        setAlways(e.target.checked ? which : "");

    return (
        <section
            ref={card}
            className="tool tool-card tool-ask"
            aria-label={question ? "The model asks you" : `Allow ${name}?`}
        >
            <div className="tool-line">
                <Icon name={question ? "chats" : "terminal"} size={15} />
                {question ? (
                    <span>The model asks you</span>
                ) : (
                    <span>
                        The model wants to use <code>{name}</code>
                    </span>
                )}
                {!question && <span className="tag">{part.server}</span>}
            </div>
            <div className="tool-body">
                {part.checking && !sent && (
                    <p className="auto-note" role="status">
                        <span className="spinner" />
                        Checking whether this can run without you. You can also answer now.
                    </p>
                )}
                {part.auto && !part.auto.ok && (
                    <p className="auto-note">
                        <Icon name="shield" size={15} />
                        <span>Not approved automatically: {part.auto.reason}</span>
                    </p>
                )}
                {!!part.until && !sent && (
                    <TimeLeft
                        until={part.until}
                        limit={part.limit ?? 1}
                        onHold={() => void onDecide(part.call_id, { decision: "hold" })}
                    />
                )}
                {part.ask && (
                    <div className={`ask-tool ${part.ask.kind}`}>
                        <p>{part.ask.text}</p>
                        {part.ask.kind === "command" && (
                            <pre className="ask-command" tabIndex={0} aria-label="Command">
                                {part.ask.code}
                            </pre>
                        )}
                        {part.ask.kind === "change" && <Diff text={part.ask.diff ?? ""} />}
                        {!!part.ask.images?.length && (
                            <div className="ask-pictures">
                                {part.ask.images.map((url) => (
                                    <Picture key={url} src={url} alt="The picture it is about" />
                                ))}
                            </div>
                        )}
                        {part.ask.details.length > 0 && (
                            <ul>
                                {part.ask.details.map((d) => (
                                    <li key={d}>
                                        <code>{d}</code>
                                    </li>
                                ))}
                            </ul>
                        )}
                        <Controls
                            controls={controls}
                            answers={answers}
                            onChange={(next) => {
                                setProblem("");
                                setAnswers(next);
                            }}
                        />
                    </div>
                )}
                {!question && (
                    <>
                        <div className="ask-title">
                            {(!plain || edited !== null) && <strong>Arguments</strong>}
                            <button
                                type="button"
                                className="link"
                                onClick={() => {
                                    setProblem("");
                                    setEdited(edited === null ? JSON.stringify(input, null, 2) : null);
                                }}
                            >
                                {edited !== null ? "Undo edits" : plain ? "Edit it" : "Edit"}
                            </button>
                        </div>
                        {edited === null ? (
                            !plain && <Arguments input={input} about={part.about} />
                        ) : (
                            <textarea
                                className="code"
                                aria-label="Arguments"
                                autoFocus
                                spellCheck={false}
                                value={edited}
                                onChange={(e) => {
                                    setProblem("");
                                    setEdited(e.target.value);
                                }}
                            />
                        )}
                    </>
                )}
                {reason === null && !question && !part.allowed && part.ask?.always !== false && (
                    <div className="ask-always">
                        <label title="You can change this in the Session view, on the right.">
                            <input
                                type="checkbox"
                                checked={always !== ""}
                                disabled={always !== "" && always !== "always_chat"}
                                onChange={pick("always_chat")}
                            />
                            <span>
                                Always allow <code>{name}</code> in this chat
                            </span>
                        </label>
                        <label title="You can change this under Tools.">
                            <input
                                type="checkbox"
                                checked={always === "always" || always === "always_server"}
                                disabled={always === "always_server"}
                                onChange={pick("always")}
                            />
                            <span>
                                Always allow <code>{name}</code> in every chat
                            </span>
                        </label>
                        <label title="Tools it adds later still ask, and tools you blocked stay blocked. You can change this under Tools.">
                            <input
                                type="checkbox"
                                checked={always === "always_server"}
                                onChange={pick("always_server")}
                            />
                            <span>
                                Always allow every tool <code>{part.server}</code> has now, in every chat
                            </span>
                        </label>
                    </div>
                )}
                {problem && (
                    <p className="failed" role="alert">
                        {problem}
                    </p>
                )}
                {reason !== null && (
                    <input
                        name="reason"
                        aria-label="Reason"
                        placeholder="Tell the model why, or what to do instead"
                        autoFocus
                        maxLength={2000}
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        onKeyDown={(e) => {
                            if (e.key === "Enter" && !e.ctrlKey && !e.nativeEvent.isComposing) {
                                void deny();
                            } else if (e.key === "Escape") {
                                e.stopPropagation();
                                setReason(null);
                            }
                        }}
                    />
                )}
                <div className="editor-buttons">
                    {reason === null ? (
                        <>
                            <button type="button" className="primary" disabled={sent} onClick={proceed}>
                                {question ? "Send answer" : "Proceed"} <kbd>Ctrl + Enter</kbd>
                            </button>
                            <button type="button" disabled={sent} onClick={() => void deny()}>
                                {question ? "Do not answer" : "Deny"} <kbd>Ctrl + .</kbd>
                            </button>
                            {!question && (
                                <button type="button" disabled={sent} onClick={() => setReason("")}>
                                    Deny with reason…
                                </button>
                            )}
                        </>
                    ) : (
                        <>
                            <button type="button" className="primary" disabled={sent} onClick={() => void deny()}>
                                Deny <kbd>Enter</kbd>
                            </button>
                            <button type="button" disabled={sent} onClick={() => setReason(null)}>
                                Back
                            </button>
                        </>
                    )}
                </div>
            </div>
        </section>
    );
}

export function ToolCard({
    part,
    onDecide,
    onCompose
}: {
    part: ToolPart;
    onDecide: Decide;
    onCompose: (text: string) => void;
}) {
    const [open, setOpen] = useState(useContext(OpenContext));
    const [original, setOriginal] = useState(false);
    const input = part.input ?? part.args;
    const name = part.tool ?? part.name;

    if (part.status === "approval") {
        return <Ask part={part} name={name} input={input} onDecide={onDecide} />;
    }

    if (isQuestion(part)) {
        return <Settled part={part} onCompose={onCompose} />;
    }

    const failed = part.status === "error" || part.status === "denied";

    if (part.brief) {
        return (
            <>
                <section className="tool tool-card" aria-label={`Tool call: ${name}`}>
                    <p className="tool-line">
                        <Icon name="terminal" size={15} />
                        <code>{name}</code>
                        <span className="brief">{part.seconds ? `Took ${duration(part.seconds)}` : ""}</span>
                        {part.status !== "done" && (
                            <span className={`tool-state ${failed ? "failed" : ""}`}>{STATES[part.status]}</span>
                        )}
                        {part.server && (
                            <span className="tag">{part.server === "chat_files" ? "this chat" : part.server}</span>
                        )}
                    </p>
                </section>
                <ToolImages part={part} />
            </>
        );
    }

    const running = part.status === "running" || part.status === "waiting";
    const result = (original ? part.original : part.result) ?? "";

    return (
        <>
            <section className="tool tool-card" aria-label={`Tool call: ${name}`}>
                <button type="button" className="tool-line" aria-expanded={open} onClick={() => setOpen(!open)}>
                    <Icon name={part.again ? "library" : "terminal"} size={15} />
                    {part.again ? (
                        <span className="brief">Model viewed {part.again}</span>
                    ) : (
                        <>
                            <code className={running ? "shimmer" : ""}>{name}</code>
                            <span className="brief">
                                {part.data?.path ?? brief(part.about ? { ...input, chat: part.about.title } : input)}
                            </span>
                        </>
                    )}
                    {part.data?.diff !== undefined && <Changed diff={part.data.diff} />}
                    {(part.original !== undefined || part.changed) && <span className="tag">Edited</span>}
                    {part.auto?.ok && (
                        <span className="tag auto" title={part.auto.reason}>
                            <Icon name="shieldCheck" size={13} />
                            Auto-approved
                        </span>
                    )}
                    {part.status !== "done" && (
                        <span className={`tool-state ${failed ? "failed" : ""}`}>{STATES[part.status]}</span>
                    )}
                    {part.server && !part.again && (
                        <span className="tag">{part.server === "chat_files" ? "this chat" : part.server}</span>
                    )}
                    <Icon name={open ? "down" : "right"} size={13} />
                </button>
                {open && (
                    <div className="tool-body">
                        {part.data?.steps && <PlanList steps={part.data.steps} />}
                        {part.data?.diff !== undefined && <Diff text={part.data.diff} />}
                        {part.server === WEB && part.data?.pages && <WebPages pages={part.data.pages} />}
                        <Detail
                            title="Arguments"
                            preview={part.raw ?? JSON.stringify(input)}
                            more={
                                part.changed && (
                                    <p className="hint">
                                        You changed these. The model had sent {JSON.stringify(part.args)}
                                    </p>
                                )
                            }
                        >
                            {part.raw ? (
                                <pre tabIndex={0}>{part.raw}</pre>
                            ) : (
                                <Arguments input={input} about={part.about} />
                            )}
                        </Detail>
                        {part.result !== undefined && (
                            <Detail
                                start={part.server === "files" && part.tool === "run"}
                                title={original ? "Original result" : "Result"}
                                preview={result.slice(0, 300)}
                                more={
                                    part.original !== undefined && (
                                        <button type="button" className="link" onClick={() => setOriginal(!original)}>
                                            {original ? "Show your edit" : "Show the original"}
                                        </button>
                                    )
                                }
                            >
                                <Json text={pretty(result)} />
                            </Detail>
                        )}
                        {part.auto?.ok && (
                            <p className="hint">
                                Approved by {part.auto.by === "model" ? "the model" : "the server for auto-approve"}:{" "}
                                {part.auto.reason}
                            </p>
                        )}
                        {!!part.seconds && <p className="hint">Took {duration(part.seconds)}</p>}
                    </div>
                )}
            </section>
            {part.full_length && (
                <p className="hint">
                    The result was cut: it had {part.full_length.toLocaleString()} characters, more than the limit in
                    Settings.
                </p>
            )}
            <ToolImages part={part} />
            <WroteItems parts={[part]} />
            <LinkedChats parts={[part]} />
            {part.so_far && <StepNotes notes={part.so_far} />}
        </>
    );
}
