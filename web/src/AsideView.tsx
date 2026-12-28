import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type WheelEvent } from "react";
import { letsGo, look as lookAt, newEnd, stayAtEnd, toEnd } from "./atEnd";
import { MessageView, type MessageActions } from "./MessageView";
import { Icon } from "./icons";
import { activePath, versionsOf } from "./tree";
import type { Appearance } from "./appearance";
import type { ContextPart, Model, Plugin } from "./types";
import { IconButton } from "./ui";
import { useChat, type ChatState } from "./useChat";

const NONE: string[] = [];

/** A small chat that knows the open one as it was when it was asked. It is only in memory. */
export function AsideView({
    id,
    base,
    look,
    models,
    plugins,
    onSend,
    onStop,
    onKeep,
    onEnd,
    onGone,
    onNotice,
    onState,
    head,
    empty,
    compose,
    page,
    after,
    label = "Ask on the side",
    placeholder = "Ask more"
}: {
    id: string | null;
    /** What the buttons do in the open chat. Some do something else here. */
    base: MessageActions;
    look: Appearance;
    models: Model[];
    plugins: Plugin[];
    onSend: (text: string, context?: string, about?: ContextPart["about"]) => Promise<boolean>;
    onStop: () => void;
    onKeep: () => void;
    onEnd: () => void;
    onGone: () => void;
    onNotice: (text: string) => void;
    /** For another use of it: what is above and what an empty one shows, and text for the box. */
    onState?: (state: ChatState | null) => void;
    /** Below the last message, once it is there. */
    after?: ReactNode;
    /** Drawn as large as the open chat, with this beside the button to send. */
    page?: ReactNode;
    head?: ReactNode;
    empty?: ReactNode;
    compose?: { text: string };
    label?: string;
    placeholder?: string;
}) {
    const { state } = useChat(id, { onNotice, onGone, onChange: () => {} });
    const [editing, setEditing] = useState<string | null>(null);
    const [text, setText] = useState("");

    const box = useRef<HTMLTextAreaElement>(null);
    const list = useRef<HTMLDivElement>(null);
    const place = useRef(newEnd()).current;

    const path = useMemo(() => {
        const all = activePath(state?.messages ?? [], state?.chat.active_leaf_id ?? null);

        return all.slice(all.findIndex((m) => m.id === state?.chat.starts_after) + 1);
    }, [state?.messages, state?.chat.active_leaf_id]);

    const versions = useMemo(() => versionsOf(state?.messages ?? []), [state?.messages]);
    const running = !!state?.running;

    useEffect(() => onState?.(state), [state]);

    useEffect(() => {
        if (compose) {
            setText(compose.text);
            box.current?.focus();
        }
    }, [compose]);

    useEffect(() => {
        box.current?.focus();
        place.on = true;
        place.el = null;
    }, [id]);

    useLayoutEffect(() => {
        if (list.current) {
            stayAtEnd(list.current, place);
        }
    }, [path, after]);

    useLayoutEffect(() => {
        const el = box.current!;

        el.style.height = "auto";
        el.style.height = `${el.scrollHeight}px`;
    }, [text]);

    const send = async (said: string, context?: string, about?: ContextPart["about"]) => {
        if (!said.trim() || running) {
            return;
        }

        if (list.current) {
            toEnd(list.current, place);
        }

        if (!context) {
            setText("");
        }

        if (!(await onSend(said, context, about)) && !context) {
            setText(said);
        }
    };

    const sendRef = useRef(send);

    sendRef.current = send;
    const all = useRef(path);

    all.current = path;

    const actions = useMemo<MessageActions>(
        () => ({
            ...base,
            history: () => all.current,
            setEditing,
            send: async (said, context, about) => {
                await sendRef.current(said, context, about);
                return true;
            },
            compose: (said) => {
                setText(said);
                box.current?.focus();
            },
            openPanel: () => onNotice("Keep this chat first to open it at the side.")
        }),
        [base]
    );

    const messages = (
        <>
            {!path.length && empty}
            {path.map((m, i) => (
                <MessageView
                    key={m.id}
                    news={null}
                    message={m}
                    found={false}
                    versions={versions.get(m.id) ?? NONE}
                    isLast={i === path.length - 1}
                    busy={running}
                    editing={editing === m.id}
                    models={models}
                    actions={actions}
                    thinking={look.thinking}
                    steps={look.steps}
                    showModel={!!page && look.showModel}
                    plugins={plugins}
                    panel={null}
                />
            ))}
            {!!path.length && !running && after}
        </>
    );

    const field = (
        <textarea
            ref={box}
            rows={1}
            value={text}
            aria-label={label}
            placeholder={running ? "Wait for the answer" : placeholder}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
                if (e.nativeEvent.isComposing) {
                    return;
                }

                if (e.key === "Enter" && (look.sendKey === "enter" ? !e.shiftKey : e.ctrlKey || e.metaKey)) {
                    e.preventDefault();
                    e.stopPropagation();
                    void send(text);
                }

                if (e.key === "Escape" && running) {
                    e.stopPropagation();
                    onStop();
                }
            }}
        />
    );

    const scrolls = {
        onScroll: (e: { currentTarget: HTMLDivElement }) => {
            lookAt(e.currentTarget, place);
        },
        onWheel: (e: WheelEvent<HTMLDivElement>) => {
            letsGo(e, e.currentTarget, place);
        }
    };

    if (page) {
        return (
            <div className="conversation">
                <div className="chat-view">
                    <div className="scroller" ref={list} {...scrolls}>
                        <div className="thread">{messages}</div>
                    </div>
                </div>
                <div className="dock">
                    <form
                        className="composer"
                        onSubmit={(e) => {
                            e.preventDefault();
                            void send(text);
                        }}
                    >
                        <div className="composer-text">
                            <div className="composer-box">{field}</div>
                        </div>
                        <div className="composer-row">
                            {page}
                            {running ? (
                                <IconButton
                                    icon="stop"
                                    label="Stop this answer (Esc)"
                                    className="round"
                                    onClick={onStop}
                                />
                            ) : (
                                <button
                                    type="submit"
                                    className="icon-button round submit"
                                    aria-label="Send"
                                    title="Send"
                                    disabled={!text.trim()}
                                >
                                    <Icon name="send" size={18} />
                                </button>
                            )}
                        </div>
                    </form>
                </div>
            </div>
        );
    }

    return (
        <div className="aside-view">
            <div className="aside-tools">
                {head ?? (
                    <>
                        <span title="Nothing here becomes part of the chat">Not saved</span>
                        <button type="button" disabled={running} title="Saves it as a chat of its own" onClick={onKeep}>
                            Keep as a chat
                        </button>
                        <button type="button" onClick={onEnd}>
                            Discard
                        </button>
                    </>
                )}
            </div>
            <div className="aside-list" ref={list} {...scrolls}>
                {messages}
            </div>
            <form
                className="aside-box"
                onSubmit={(e) => {
                    e.preventDefault();
                    void send(text);
                }}
            >
                {field}
                {running ? (
                    <IconButton icon="stop" label="Stop this answer (Esc)" className="round" onClick={onStop} />
                ) : (
                    <button
                        type="submit"
                        className="icon-button round ask"
                        aria-label="Ask"
                        title="Ask"
                        disabled={!text.trim()}
                    >
                        <Icon name="send" size={17} />
                    </button>
                )}
            </form>
        </div>
    );
}
