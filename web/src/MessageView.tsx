import { useNow } from "./hooks";
import { useNames } from "./modelNames";
import { copyText } from "./clipboard";
import { Fragment, lazy, memo, Suspense, useCallback, useContext, useState, type ReactNode } from "react";
import { AgentResult, FromChat } from "./ChatLinks";
import { CommandResult } from "./BackgroundCommands";
import { olderQuote, Quoted } from "./Quoted";
import { MenuContext } from "./ContextMenu";
import { readable } from "./named";
import type { Appearance } from "./appearance";
import { Asked } from "./Asked";
import { Attachments, WholeContext } from "./Attachments";
import { StepNotes } from "./Notes";
import { Icon } from "./icons";
import { Code } from "./Code";
import { FileChanges } from "./FileChanges";
import { Editor } from "./Editor";
import { ClaimContext, claimOf, Extras } from "./Extras";
import { NewLine } from "./NewLine";
import { Reply } from "./Reply";
import { Steps } from "./Steps";
import { Thinking, ThoughtLine } from "./Thinking";
import { plainText } from "./tree";
import type { Attachment, ContextPart, FileChange, Message, Model, Part, Plugin, TextPart, ToolPart } from "./types";
import { isQuestion, ToolCard, type Answer } from "./ToolCard";
import { CopyButton, IconButton, Menu, Picture } from "./ui";

// It brings OpenUI with it, which is loaded when it is needed.
const PluginView = lazy(() => import("./PluginView"));

export interface MessageActions {
    edit: (m: Message, texts: Record<string, string | null>, regenerate: boolean) => Promise<boolean>;
    regenerate: (m: Message, model?: string) => void;
    resume: (m: Message) => void;
    undoContinue: (m: Message) => void;
    activate: (id: string) => void;
    branch: (m: Message) => void;
    remove: (m: Message) => void;
    setEditing: (id: string | null) => void;
    decide: (chatId: string, callId: string, answer: Answer | "recommend") => Promise<boolean>;
    send: (text: string, context?: string, about?: ContextPart["about"]) => Promise<boolean>;
    /** Scrolls to the card that a message is about. */
    goToCard: (about: NonNullable<ContextPart["about"]>) => void;
    plugin: (
        messageId: string,
        body: { plugin: string; action: string; text: string } & (
            { label: string } | { title: string; source: string; data?: Record<string, unknown>; pictures?: string[] }
        )
    ) => Promise<boolean>;
    /** The messages of the open path, for components that look back. */
    history: () => Message[];
    /** Lets the model see what a plugin made, or hides it again. */
    share: (messageId: string, extra: string, shared: boolean) => void;
    summarise: (messageId: string, /** Only this thought. */ part?: number) => Promise<boolean>;
    pin: (m: Message) => void;
    /** Puts its text in the message box as a goal. */
    asGoal: (m: Message) => void;
    openPanel: (block: { message: string; id: string } | null) => void;
    /** Puts text in the message box, to finish by hand. */
    compose: (text: string) => void;
    openLink: (url: string) => void;
    notify: (text: string) => void;
}

interface Props {
    message: Message;
    versions: string[];
    isLast: boolean;
    /** Files this reply changed, that can be put back. */
    changes?: FileChange[];
    busy: boolean;
    /** It was just jumped to. */
    found: boolean;
    editing: boolean;
    models: Model[];
    panel: string | null;
    thinking: Appearance["thinking"];
    steps: Appearance["steps"];
    showModel: boolean;
    plugins: Plugin[];
    /** Where the new text starts, when the reader was away. */
    news: { part: number; chars: number } | null;
    actions: MessageActions;
    /** It is a copy for others, with nothing to change. */
    copy?: { raw: boolean };
}

const WAITING: Record<NonNullable<Message["phase"]>, string> = {
    waiting: "Waiting for the model…",
    thinking: "",
    calling: "Preparing a tool call…",
    writing: "",
    approval: "",
    checking: "",
    tool: "",
    compacting: "Compacting: writing notes on the older messages…",
    queued: "Waiting for another sub-agent to finish…"
};

/** How far the model is with the prompt. Between two reports it goes on at the speed measured in this request. */
export function ReadingPrompt({ reading: r }: { reading: NonNullable<Message["reading"]> }) {
    const now = useNow(250);

    const passed = Math.max(0, now - r.at) / 1000;
    const read = Math.min(r.total, r.read + Math.min(passed * r.speed, 2048)); // LM Studio reports every 2,048 tokens.
    const part = Math.min(0.99, read / r.total);
    const left = Math.ceil(Math.max(0, r.seconds_left - passed));

    return (
        <div className="prompt-read">
            <div className="waiting" role="status">
                <span className="shimmer">Reading the prompt</span>
            </div>
            <div className="bar" role="progressbar" aria-label="Prompt read" aria-valuenow={Math.round(part * 100)}>
                <i style={{ width: `${part * 100}%` }} />
            </div>
            <p>
                <b>{Math.round(part * 100)}%</b>
                <span>
                    {left ? `about ${left >= 90 ? `${Math.round(left / 60)} min` : `${left} s`} left` : "almost done"}
                </span>
                <span>{Math.round(r.speed).toLocaleString()} tokens/s</span>
                <span>
                    {Math.round(read).toLocaleString()} of {r.total.toLocaleString()} tokens
                </span>
            </p>
        </div>
    );
}

function Outcome({ message }: { message: Message }) {
    const [code, detail] = message.error
        ? [message.error.split(": ", 1)[0], message.error.slice(message.error.indexOf(": ") + 2)]
        : [];

    if (message.status === "error") {
        return (
            <div className="outcome error" role="alert">
                {detail}
                {code === "whole_too_large" &&
                    " Send only its start, or load the model with a longer context. Then try again."}
                {code === "context_exceeded" &&
                    " Start a new chat, delete earlier messages, or load the model with a longer context."}
            </div>
        );
    }

    const empty = !plainText(message) && !message.parts.some((p) => p.type === "tool");

    if (message.status === "stopped") {
        return (
            <div className="outcome">{empty ? "Stopped before any text was written." : "You stopped this reply."}</div>
        );
    }

    if (message.status === "interrupted") {
        return <div className="outcome">CalHarness closed during this reply. The text so far was kept.</div>;
    }

    if (message.status === "done" && message.usage?.finish_reason === "length") {
        return <div className="outcome">This reply reached the token limit, or the model's context is full.</div>;
    }

    if (message.usage?.finish_reason === "max_steps") {
        return <div className="outcome">Stopped at the limit for tool steps in one reply. Continue gives it more.</div>;
    }

    if (message.status === "done" && empty) {
        return <div className="outcome">The model returned an empty reply.</div>;
    }

    return null;
}

function Stats({ message, showModel }: { message: Message; showModel: boolean }) {
    const { usage } = message;
    const called = useNames();

    const bits: string[] = [];

    if (usage?.completion_tokens) {
        bits.push(`${usage.estimated ? "~" : ""}${usage.completion_tokens} tokens`);
    }

    if (usage?.tokens_per_second) {
        bits.push(`${usage.tokens_per_second} tok/s`);
    }

    return (
        <span className="stats">
            {showModel && message.model && (
                <>
                    <Icon name="box" size={14} />
                    <span className="model-name" title={message.model}>
                        {called(message.model)}
                    </span>
                </>
            )}
            <span>{bits.join(" · ")}</span>
        </span>
    );
}

/** What stands behind a message: its text as the model wrote it, and everything else that was shared of it. */
function RawData({ message }: { message: Message }) {
    const { chat_id: _, undo: _1, suggestions: _2, compact: _3, pinned: _4, form_state: _5, ...rest } = message;

    return (
        <section className="raw-data" aria-label="Raw data">
            {message.parts.map(
                (p, i) => p.type === "text" && p.text.trim() && <Code key={i} code={p.text} label="markdown" />
            )}
            <Code code={JSON.stringify(rest, null, 2)} label="json" />
        </section>
    );
}

export const MessageView = memo(function MessageView({
    message,
    versions,
    isLast,
    changes,
    busy,
    found,
    editing,
    models,
    panel,
    thinking,
    steps,
    showModel,
    plugins,
    news,
    actions,
    copy
}: Props) {
    const openMenu = useContext(MenuContext);
    const { change: setWhole } = useContext(WholeContext);
    const [raw, setRaw] = useState(false);
    const live = message.status === "streaming";
    const mine = message.role === "user";
    const at = versions.indexOf(message.id);
    const lastPart = message.parts.length - 1;
    const [claimed, setClaimed] = useState<string[]>([]);

    const claim = useCallback((source: string) => {
        setClaimed((all) => [...all, source]);
        return () => setClaimed((all) => all.filter((_, i) => i !== all.indexOf(source)));
    }, []);

    const below = message.extras?.filter((e) => !claimed.includes(claimOf(e)));

    const show = (part: Part, i: number): ReactNode =>
        "so_far" in part && part.so_far ? (
            <Fragment key={i}>
                {showPart(part, i)}
                <StepNotes message={message.id} part={i} notes={part.so_far} />
            </Fragment>
        ) : (
            showPart(part, i)
        );

    const showPart = (part: Part, i: number): ReactNode => {
        if (part.type === "reasoning" && part.brief) {
            return <ThoughtLine key={i} summary={part.summary} seconds={part.seconds} />;
        }

        if (part.type === "reasoning") {
            return (
                <Thinking
                    key={i}
                    text={part.text}
                    seconds={part.seconds}
                    summary={part.summary}
                    live={live && i === lastPart && part.seconds === undefined}
                    look={thinking}
                    onSummarise={copy || live ? undefined : () => actions.summarise(message.id, i)}
                />
            );
        }

        if (part.type === "context" && part.gone) {
            return (
                <p key={i} className="hint">
                    Picture deleted
                </p>
            );
        }

        if (part.type === "context" && part.goal) {
            return (
                <p key={i} className="hint goal-turn">
                    {part.turn ? (
                        <>
                            <b>{part.limit ? "At the limit" : `Goal, turn ${part.turn}`}</b>
                            {part.why ? ` ${part.why}` : ""}
                        </>
                    ) : (
                        <b>Goal</b>
                    )}
                </p>
            );
        }

        if (part.type === "context" && part.plan_first === "accepted") {
            return (
                <p key={i} className="hint">
                    You accepted the plan
                </p>
            );
        }

        if (part.type === "context" && part.plan_at) {
            return (
                <p key={i} className="hint">
                    You changed the plan
                </p>
            );
        }

        if (part.type === "context" && part.said) {
            return (
                <div key={i} className="said-meanwhile" title="You wrote this during the reply">
                    {readable(part.text)}
                </div>
            );
        }

        if (part.type === "context" && part.agent) {
            return <AgentResult key={i} agent={part.agent} />;
        }

        if (part.type === "context" && part.command) {
            return <CommandResult key={i} command={part.command} />;
        }

        if (part.type === "context" && part.from?.kind === "result") {
            return null;
        } // The results beside it say why this turn began.

        if (part.type === "context" && part.from) {
            return <FromChat key={i} from={part.from} />;
        }

        if (part.type === "context" && part.tag) {
            return null;
        } // Its picture is in the text already, where it is named.

        if (part.type === "context" && part.about) {
            return <Quoted key={i} about={part.about} onGo={actions.goToCard} />;
        }

        if (part.type === "context" && !part.at && !part.quiet) {
            return <Quoted key={i} about={olderQuote(part, message.parent_id ?? "")} onGo={actions.goToCard} />;
        }

        if (part.type === "tool") {
            const card = (
                <ToolCard
                    key={i}
                    part={part}
                    onDecide={(call, answer) => actions.decide(message.chat_id, call, answer)}
                    onCompose={actions.compose}
                />
            );

            const shown = part.data?.show;

            return shown ? (
                <Fragment key={i}>
                    {card}
                    <Suspense fallback={null}>
                        <PluginView
                            message={message}
                            id={shown.id}
                            label={shown.label}
                            code={shown.text}
                            actions={actions}
                            plugins={plugins}
                        >
                            {null}
                        </PluginView>
                    </Suspense>
                </Fragment>
            ) : (
                card
            );
        }

        if (part.type === "worked") {
            if (part.thought !== undefined) {
                return <ThoughtLine key={i} summary={part.text} seconds={part.thought} />;
            }

            return (
                <div key={i} className="worked-line">
                    {part.text && (
                        <p>
                            <Icon name="steps" size={15} />
                            <strong>Worked</strong>
                            <span>{part.text}</span>
                        </p>
                    )}
                    {part.images.length > 0 && (
                        <div className="tool-images">
                            {part.images.map((url) => (
                                <Picture key={url} src={url} alt="Made by a tool" />
                            ))}
                        </div>
                    )}
                </div>
            );
        }

        if (part.type === "image" && part.given) {
            return (
                <p key={i} className="hint given">
                    <Icon name="eye" size={14} /> The model got {part.tag ? `#${part.tag}` : "a picture"} here
                </p>
            );
        }

        if (part.type !== "text") {
            return null;
        }

        return mine ? (
            <Asked key={i} text={part.text} />
        ) : (
            <Reply
                key={i}
                message={message}
                index={i}
                text={part.text}
                actions={actions}
                panel={panel}
                plugins={plugins}
                newAt={news?.part === i && news.chars ? news.chars : undefined}
            />
        );
    };

    const isStep = (p?: Part): p is TextPart | ToolPart =>
        p?.type === "reasoning" || (p?.type === "tool" && !isQuestion(p) && !p.data?.show);

    const body: ReactNode[] = [];

    for (let i = 0; i < message.parts.length;) {
        let end = i;

        while (isStep(message.parts[end])) {
            end++;
        }

        // Work that went on is not cut in two, so the line stands above all of it.
        const inText = news?.part === i && news.chars > 0 && message.parts[i].type === "text";

        if (news && news.part >= i && news.part < Math.max(end, i + 1) && !inText) {
            body.push(<NewLine key="new" />);
        }

        const run = message.parts.slice(i, end) as (TextPart | ToolPart)[];

        if (
            steps === "grouped" &&
            ((run.length > 1 && run.some((p) => p.type === "tool")) || (copy && run[0]?.worked))
        ) {
            // What still goes on, or needs an answer, stays in view below the line.
            const goesOn = (p: TextPart | ToolPart, at: number) =>
                live &&
                (p.type === "tool"
                    ? ["waiting", "approval", "running"].includes(p.status)
                    : at === lastPart && p.seconds === undefined);

            const shown = run.map((p, n) => ({ p, at: i + n }));
            const done = shown.filter(({ p, at }) => !goesOn(p, at));

            if (done.length) {
                body.push(
                    <Steps
                        key={`steps-${i}`}
                        parts={done.map(({ p }) => p)}
                        live={live && end > lastPart}
                        onSummarise={copy ? undefined : () => actions.summarise(message.id)}
                    >
                        {done.map(({ p, at }) => show(p, at))}
                    </Steps>
                );
            }

            for (const { p, at } of shown) {
                if (goesOn(p, at)) {
                    body.push(show(p, at));
                }
            }

            i = end;
        } else {
            body.push(show(message.parts[i], i++));
        }
    }

    const menu = (e: React.MouseEvent) => {
        if (live || editing || copy) {
            return;
        }

        openMenu(e, [
            { label: "Copy", icon: "copy", onSelect: () => void copyText(plainText(message)).catch(() => {}) },
            {
                label: message.pinned ? "Unpin" : "Pin, so the model always gets it as it is",
                icon: "pin",
                onSelect: () => actions.pin(message)
            },
            { label: "Edit", icon: "edit", disabled: busy, onSelect: () => actions.setEditing(message.id) },
            "line",
            ...(!mine || isLast
                ? [
                      {
                          label: mine ? "Get a reply" : "Regenerate",
                          icon: "retry" as const,
                          disabled: busy,
                          onSelect: () => actions.regenerate(message)
                      }
                  ]
                : []),
            ...(!mine && isLast
                ? [
                      {
                          label: "Continue",
                          icon: "forward" as const,
                          disabled: busy,
                          onSelect: () => actions.resume(message)
                      }
                  ]
                : []),
            ...(mine && plainText(message).trim()
                ? [{ label: "Make this the goal…", icon: "check" as const, onSelect: () => actions.asGoal(message) }]
                : []),
            { label: "Branch into a new chat", icon: "branch", onSelect: () => actions.branch(message) },
            "line",
            { label: "Delete", icon: "trash", danger: true, disabled: busy, onSelect: () => actions.remove(message) }
        ]);
    };

    return (
        <article
            className={`message ${message.role}${found ? " found" : ""}`}
            data-message-id={message.id}
            data-kept={message.pinned || undefined}
            aria-label={mine ? "You" : "Assistant"}
            aria-busy={live}
            onContextMenu={menu}
        >
            {message.pinned && !editing && (
                <button
                    type="button"
                    className="kept-sign"
                    title="Pinned. The model always gets this message as it is, also after compaction. Click to unpin."
                    aria-label="Pinned. Unpin"
                    onClick={() => actions.pin(message)}
                >
                    <Icon name="pin" size={13} />
                </button>
            )}
            {editing ? (
                <Editor message={message} actions={actions} />
            ) : (
                <div className="content">
                    {!!message.usage?.context_changed?.length && (
                        <div className="hint">
                            Changed since the last reply: {message.usage.context_changed.join(", ")}. The model had to
                            reread the chat.
                        </div>
                    )}
                    {!!message.usage?.left_out && (
                        <div className="hint">
                            The {message.usage.left_out} oldest messages no longer fit and were left out of this
                            request.
                        </div>
                    )}
                    <Attachments
                        files={message.parts.filter(
                            (p): p is Attachment =>
                                ((p.type === "image" && !p.given) || p.type === "file") &&
                                (!p.named || (p.type === "file" && !!(p.whole || p.size)))
                        )}
                        onFlag={!copy && setWhole ? (file, flags) => setWhole(message.id, file.id!, flags) : undefined}
                    />
                    <ClaimContext.Provider value={claim}>{body}</ClaimContext.Provider>
                    {!!below?.length && (
                        <Extras
                            message={message.id}
                            chat={copy ? undefined : message.chat_id}
                            extras={below}
                            onShare={copy ? undefined : (extra, shared) => actions.share(message.id, extra, shared)}
                        />
                    )}
                    {live && message.phase === "waiting" && message.reading ? (
                        <ReadingPrompt reading={message.reading} />
                    ) : (
                        live && (
                            <div className="waiting" role="status">
                                <span className="shimmer">{WAITING[message.phase ?? "waiting"]}</span>
                            </div>
                        )
                    )}
                    {!live && !mine && changes && (
                        <FileChanges message={message.id} isLast={isLast} changes={changes} busy={busy} />
                    )}
                    {!live && !mine && <Outcome message={message} />}
                    {raw && <RawData message={message} />}
                </div>
            )}
            {!editing && !live && (
                <div className={`actions ${isLast ? "shown" : ""}`}>
                    {!mine && <Stats message={message} showModel={showModel} />}
                    {versions.length > 1 && (
                        <span className="versions">
                            <IconButton
                                icon="left"
                                label="Previous version"
                                disabled={at === 0}
                                onClick={() => actions.activate(versions[at - 1])}
                            />
                            <span aria-label={`Version ${at + 1} of ${versions.length}`}>
                                {at + 1}/{versions.length}
                            </span>
                            <IconButton
                                icon="right"
                                label="Next version"
                                disabled={at === versions.length - 1}
                                onClick={() => actions.activate(versions[at + 1])}
                            />
                        </span>
                    )}
                    {copy ? (
                        <span className="tools">
                            <CopyButton label="Copy message" text={() => plainText(message)} />
                            {copy.raw && (
                                <IconButton
                                    icon="code"
                                    label={raw ? "Hide the raw data" : "Raw data"}
                                    aria-pressed={raw}
                                    onClick={() => setRaw(!raw)}
                                />
                            )}
                        </span>
                    ) : (
                        <span className="tools">
                            <IconButton
                                icon="pin"
                                label={message.pinned ? "Unpin" : "Pin: the model always gets this as it is"}
                                aria-pressed={message.pinned}
                                onClick={() => actions.pin(message)}
                            />
                            <CopyButton label="Copy message" text={() => plainText(message)} />
                            <IconButton
                                icon="edit"
                                label="Edit"
                                disabled={busy}
                                onClick={() => actions.setEditing(message.id)}
                            />
                            {!mine && (
                                <>
                                    <span className="split">
                                        <IconButton
                                            icon="retry"
                                            label="Regenerate"
                                            disabled={busy}
                                            onClick={() => actions.regenerate(message)}
                                        />
                                        {models.length > 0 && !busy && (
                                            <Menu
                                                icon="down"
                                                label="Regenerate with another model"
                                                items={models.map((m) => ({
                                                    label: m.name,
                                                    onSelect: () => actions.regenerate(message, m.id)
                                                }))}
                                            />
                                        )}
                                    </span>
                                    {isLast && (
                                        <IconButton
                                            icon="forward"
                                            label="Continue"
                                            disabled={busy}
                                            onClick={() => actions.resume(message)}
                                        />
                                    )}
                                    {message.undo && (
                                        <IconButton
                                            icon="undo"
                                            label="Undo continue"
                                            disabled={busy}
                                            onClick={() => actions.undoContinue(message)}
                                        />
                                    )}
                                </>
                            )}
                            {mine && isLast && (
                                <IconButton
                                    icon="retry"
                                    label="Get a reply"
                                    disabled={busy}
                                    onClick={() => actions.regenerate(message)}
                                />
                            )}
                            <IconButton
                                icon="branch"
                                label="Branch into a new chat"
                                onClick={() => actions.branch(message)}
                            />
                            <IconButton
                                icon="trash"
                                label="Delete"
                                disabled={busy}
                                onClick={() => actions.remove(message)}
                            />
                        </span>
                    )}
                </div>
            )}
        </article>
    );
});
