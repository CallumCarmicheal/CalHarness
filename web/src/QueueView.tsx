import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Attachments, withPrompt } from "./Attachments";
import { MadePreview } from "./Extras";
import { Icon } from "./icons";
import type { Chat, Queued } from "./types";
import { hide, namesNow, readable, show } from "./named";
import { IconButton } from "./ui";
import { uploadAll } from "./upload";

const WHY: Record<Chat["queue_paused"], string> = {
    "": "",
    user: "Paused.",
    stopped: "Paused, because you stopped the reply.",
    error: "Paused, because the last reply failed.",
    restart: "Paused, because CalHarness was restarted.",
    made: "Paused, because the picture for the next message was not finished. Go on sends it with what there is of the picture, or without it."
};

interface Props {
    chat: Chat;
    queue: Queued[];
    running: boolean;
    onError: (text: string) => void;
}

/** Also tells the server that a message is being edited, so it is not sent meanwhile. */
function Edit({ item, onError, onClose }: { item: Queued; onError: (text: string) => void; onClose: () => void }) {
    const [names] = useState(namesNow);
    const [text, setText] = useState(() => show(item.text, names));
    const [files, setFiles] = useState(item.attachments);
    const [busy, setBusy] = useState(false);
    const picker = useRef<HTMLInputElement>(null);
    const saved = useRef(false);

    useEffect(() => {
        const hold = () => void api("PATCH", `/queue/${item.id}`, { editing: true }).catch(() => {});

        hold();
        const timer = setInterval(hold, 10_000);

        return () => {
            clearInterval(timer);

            if (!saved.current) {
                void api("PATCH", `/queue/${item.id}`, { editing: false }).catch(() => {});
            }
        };
    }, [item.id]);

    const save = async () => {
        if (busy || (!text.trim() && !files.length)) {
            return;
        }

        setBusy(true);

        try {
            await api("PATCH", `/queue/${item.id}`, { text: hide(text, names), attachments: files, editing: false });
            saved.current = true;
            onClose();
        } catch (error) {
            onError((error as Error).message);
            setBusy(false);
        }
    };

    const add = async (list: File[]) => {
        setBusy(true);

        await uploadAll(list, (part) => setFiles((old) => [...old, part]), onError);

        setBusy(false);
    };

    return (
        <div
            className="queue-edit"
            onKeyDown={(e) => {
                if (e.key === "Escape") {
                    e.stopPropagation();
                    onClose();
                }

                if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                    e.preventDefault();
                    void save();
                }
            }}
        >
            <Attachments
                files={files}
                onRemove={(at) => setFiles(files.filter((_, i) => i !== at))}
                onFlag={(file, flags) => file.type === "image" && setFiles(withPrompt(files, file.id, !!flags.told))}
            />
            <textarea
                rows={3}
                aria-label="Queued message"
                value={text}
                autoFocus
                onChange={(e) => setText(e.target.value)}
            />
            <div>
                <input
                    ref={picker}
                    type="file"
                    multiple
                    hidden
                    aria-label="Files for this queued message"
                    onChange={(e) => {
                        void add([...(e.target.files ?? [])]);
                        e.target.value = "";
                    }}
                />
                <IconButton icon="clip" label="Attach files to this message" onClick={() => picker.current!.click()} />
                <span className="space" />
                <button type="button" onClick={onClose}>
                    Cancel
                </button>
                <button
                    type="button"
                    className="primary"
                    disabled={busy || (!text.trim() && !files.length)}
                    onClick={() => void save()}
                >
                    Save
                </button>
            </div>
        </div>
    );
}

const name = (item: Queued) =>
    readable(item.text).trim().replace(/\s+/g, " ").slice(0, 60) || item.attachments[0]?.name || "message";

/** The messages in the order they will be sent. Drag one by its number, or use the arrows. */
export function QueueList({ queue, running, onError }: Omit<Props, "chat">) {
    const [editing, setEditing] = useState<string | null>(null);
    /** While the reply is being stopped for it. */
    const [sending, setSending] = useState<string | null>(null);
    const [dragged, setDragged] = useState<string | null>(null);
    const [over, setOver] = useState<string | null>(null);
    const made = (item: Queued) => item.attachments.filter((f) => f.type === "made");
    const waits = (item: Queued) => made(item).some((f) => f.status === "running");

    const call = (method: string, path: string, body?: object) =>
        void api(method, path, body).catch((e: Error) => onError(e.message));

    /** Puts a message in front of the one that is now at `to`. */
    const move = (id: string, to: number) => {
        const rest = queue.filter((q) => q.id !== id);

        call("PATCH", `/queue/${id}`, { before: rest[to]?.id ?? null });
    };

    return (
        <ol className="queue-list" aria-label="Queued messages">
            {queue.map((item, i) => (
                <li
                    key={item.id}
                    className={`${dragged === item.id ? "dragged" : ""} ${over === item.id && dragged !== item.id ? "over" : ""}`}
                    onDragOver={(e) => {
                        if (dragged) {
                            e.preventDefault();
                            setOver(item.id);
                        }
                    }}
                    onDrop={(e) => {
                        if (dragged) {
                            e.preventDefault();

                            if (dragged !== item.id) {
                                move(dragged, i);
                            }

                            setDragged(null);
                            setOver(null);
                        }
                    }}
                >
                    {editing === item.id ? (
                        <Edit item={item} onError={onError} onClose={() => setEditing(null)} />
                    ) : (
                        <>
                            <span
                                className="grip"
                                draggable
                                title="Drag to move"
                                onDragStart={(e) => {
                                    e.dataTransfer.effectAllowed = "move";
                                    e.dataTransfer.setData("application/x-queued", item.id);
                                    setDragged(item.id);
                                }}
                                onDragEnd={() => {
                                    setDragged(null);
                                    setOver(null);
                                }}
                            >
                                {i + 1}
                            </span>
                            {made(item).map((f) => (
                                <MadePreview key={f.extra} part={f} />
                            ))}
                            <div className="queued" title={readable(item.text)}>
                                {item.text.trim() && <p>{readable(item.text)}</p>}
                                {item.from && (
                                    <small>
                                        <Icon name="chats" size={12} /> From {item.from.title}
                                    </small>
                                )}
                                {running && item.soon && (
                                    <small>The model gets it at its next step, or after the reply</small>
                                )}
                                {waits(item) && (
                                    <small className="waits">Sent as soon as the picture is finished</small>
                                )}
                                {item.attachments.length > made(item).length && (
                                    <small>
                                        <Icon name="clip" size={12} />{" "}
                                        {item.attachments
                                            .filter((f) => f.type !== "made")
                                            .map((f) => f.name || "Image")
                                            .join(", ")}
                                    </small>
                                )}
                            </div>
                            <span className="queue-tools">
                                <button
                                    type="button"
                                    className="send-now"
                                    disabled={sending !== null || waits(item)}
                                    aria-label={`Send now: ${name(item)}`}
                                    title={
                                        running
                                            ? "Stops the reply, keeps what is written so far, and sends this next. The model may have to read the chat again."
                                            : "Sends this next"
                                    }
                                    onClick={() => {
                                        setSending(item.id);

                                        void api("POST", `/queue/${item.id}/send`)
                                            .catch((e: Error) => onError(e.message))
                                            .finally(() => setSending(null));
                                    }}
                                >
                                    <Icon name="send" size={13} />
                                    {sending === item.id ? "Sending…" : "Send now"}
                                </button>
                                <IconButton
                                    icon="up"
                                    size={14}
                                    label={`Move up: ${name(item)}`}
                                    disabled={!i}
                                    onClick={() => move(item.id, i - 1)}
                                />
                                <IconButton
                                    icon="down"
                                    size={14}
                                    label={`Move down: ${name(item)}`}
                                    disabled={i === queue.length - 1}
                                    onClick={() => move(item.id, i + 1)}
                                />
                                <IconButton
                                    icon="edit"
                                    size={14}
                                    label={`Edit: ${name(item)}`}
                                    onClick={() => setEditing(item.id)}
                                />
                                <IconButton
                                    icon="trash"
                                    size={14}
                                    label={`Remove: ${name(item)}`}
                                    onClick={() => call("DELETE", `/queue/${item.id}`)}
                                />
                            </span>
                        </>
                    )}
                </li>
            ))}
        </ol>
    );
}

function PauseButton({ chat, onError }: Pick<Props, "chat" | "onError">) {
    const paused = !!chat.queue_paused;

    return (
        <button
            type="button"
            className="pause"
            onClick={() =>
                void api("PATCH", `/chats/${chat.id}/queue`, { paused: !paused }).catch((e: Error) =>
                    onError(e.message)
                )
            }
        >
            <Icon name={paused ? "play" : "pause"} size={13} />
            {paused ? "Go on" : "Pause"}
        </button>
    );
}

/** Above the text box. Folded, it is one line. */
export function QueueBar({
    onOpen,
    open,
    ...props
}: Props & { /** Shows it in the sidebar. */ onOpen: () => void; /** It is there already. */ open: boolean }) {
    const { chat, queue } = props;
    const [folded, setFolded] = useState(() => localStorage.getItem("queue") === "folded");

    if (!queue.length) {
        return null;
    }

    const list = !folded && !open;

    return (
        <section className={`queue-bar ${chat.queue_paused ? "paused" : ""}`} aria-label="Queue">
            <header>
                <button
                    type="button"
                    className="fold-queue"
                    aria-expanded={list}
                    disabled={open}
                    onClick={() => {
                        setFolded(!folded);
                        localStorage.setItem("queue", folded ? "" : "folded");
                    }}
                >
                    <Icon name="queue" size={14} />
                    <b>{queue.length} queued</b>
                    <span>
                        {WHY[chat.queue_paused] ||
                            (list || open
                                ? "Sent one by one, also when this page is closed."
                                : `Next: ${name(queue[0])}`)}
                    </span>
                </button>
                <PauseButton chat={chat} onError={props.onError} />
                {!open && <IconButton icon="panel" size={15} label="Show the queue in the sidebar" onClick={onOpen} />}
            </header>
            {list && <QueueList {...props} />}
        </section>
    );
}

/** The same in the sidebar, with room for longer messages. */
export function QueuePanel(props: Props) {
    const { chat, queue } = props;

    return (
        <div className="page queue-page">
            <p className="hint">
                Each message is sent when the reply before it is done. The server does this, so you can close the page.
            </p>
            {queue.length ? (
                <div className="queue-state">
                    <span>{WHY[chat.queue_paused] || `${queue.length} waiting`}</span>
                    <PauseButton chat={chat} onError={props.onError} />
                </div>
            ) : (
                <p className="hint">
                    Nothing is queued. Send a message while a reply is being written, and it waits here.
                </p>
            )}
            <QueueList {...props} />
        </div>
    );
}
