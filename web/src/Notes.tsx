import { useUnsaved } from "./restarts";
import { useContext, useState } from "react";
import { api } from "./api";
import { short } from "./ContextBreakdown";
import { Icon } from "./icons";
import { OpenContext } from "./look";
import { Markdown } from "./Markdown";
import type { Message, ToolPart } from "./types";
import { ago } from "./unread";

type Attempt = (work: Promise<unknown>) => Promise<boolean>;

/** Where the model stops seeing the messages themselves. Everything above this line is replaced by notes for it. */
export function NotesLine({
    message,
    current,
    busy,
    attempt,
    onNotice,
    onSide
}: {
    message: Message;
    /** Newer notes further down have replaced these otherwise. */
    current: boolean;
    busy: boolean;
    attempt: Attempt;
    onNotice: (text: string) => void;
    /** Opens them in the sidebar, with what the model thought. */
    onSide: () => void;
}) {
    const notes = message.compact!;
    const [open, setOpen] = useState(false);
    const [draft, setDraft] = useState<string | null>(null);

    useUnsaved(draft !== null && draft !== notes.text);
    const path = `/messages/${message.id}/compact`;

    const remove = () =>
        void attempt(
            api<{ turned_off: boolean }>("DELETE", path).then(({ turned_off }) => {
                if (turned_off) {
                    onNotice(
                        "The model gets the whole chat again. Shortening by itself is now off for this chat. You can turn it on in the settings for this chat."
                    );
                }
            })
        );

    return (
        <section className={`notes-line ${current ? "" : "old"}`} aria-label="Shortened for the model">
            <button
                type="button"
                className="fold-notes"
                aria-expanded={open}
                onClick={() => setOpen(!open)}
                title={`${notes.messages} messages, from about ${notes.before.toLocaleString()} to ${notes.after.toLocaleString()} tokens`}
            >
                <i />
                <span>
                    <Icon name="layers" size={14} />
                    <b>{current ? "The model has notes on everything above" : "Older notes"}</b>
                    {notes.before > 0 && (
                        <small>
                            {short(notes.before)} → {short(notes.after)} tokens
                        </small>
                    )}
                    <Icon name={open ? "up" : "down"} size={13} />
                </span>
                <i />
            </button>
            {open && (
                <div className="notes">
                    <p className="hint">
                        {current
                            ? "Nothing is deleted. You still see every message, but the model gets these notes in place of the ones above, and all messages below as they are. It can still read attached texts."
                            : "The newer notes further down are used in place of these."}
                    </p>
                    {draft === null ? (
                        <Markdown text={notes.text} />
                    ) : (
                        <textarea
                            aria-label="Notes"
                            rows={14}
                            value={draft}
                            onChange={(e) => setDraft(e.target.value)}
                        />
                    )}
                    <footer>
                        {draft === null ? (
                            <>
                                {current && (
                                    <button type="button" disabled={busy} onClick={() => setDraft(notes.text)}>
                                        Edit
                                    </button>
                                )}
                                <button type="button" disabled={busy} onClick={remove}>
                                    {current ? "Send the messages again" : "Remove"}
                                </button>
                                <button type="button" onClick={onSide}>
                                    Open at the side
                                </button>
                                <small>
                                    {notes.edited ? "Edited by you" : `Written by the model ${ago(notes.at)}`}
                                </small>
                            </>
                        ) : (
                            <>
                                <button
                                    type="button"
                                    className="primary"
                                    disabled={busy || !draft.trim()}
                                    onClick={() =>
                                        void attempt(api("PATCH", path, { text: draft })).then(
                                            (ok) => ok && setDraft(null)
                                        )
                                    }
                                >
                                    Save
                                </button>
                                <button type="button" onClick={() => setDraft(null)}>
                                    Cancel
                                </button>
                            </>
                        )}
                    </footer>
                </div>
            )}
        </section>
    );
}

/** The same in a copy for others, where they are only to read. */
export function CopiedNotes({ notes }: { notes: NonNullable<Message["compact"]> }) {
    const [open, setOpen] = useState(useContext(OpenContext));

    return (
        <section className="notes-line" aria-label="Compacted here">
            <button type="button" className="fold-notes" aria-expanded={open} onClick={() => setOpen(!open)}>
                <i />
                <span>
                    <Icon name="layers" size={14} />
                    <b>The chat was compacted here</b>
                    {notes.before > 0 && (
                        <small>
                            {short(notes.before)} → {short(notes.after)} tokens
                        </small>
                    )}
                    <Icon name={open ? "up" : "down"} size={13} />
                </span>
                <i />
            </button>
            {open && (
                <div className="notes">
                    <p className="hint">From here on the model had these notes in place of the messages above.</p>
                    <Markdown text={notes.text} />
                </div>
            )}
        </section>
    );
}

/** In the middle of a reply that read more than fits, below the last call the notes stand for. */
export function StepNotes({ notes }: { notes: NonNullable<ToolPart["so_far"]> }) {
    const [open, setOpen] = useState(false);

    return (
        <section className="notes-line in-steps" aria-label="Notes to go on">
            <button type="button" className="fold-notes" aria-expanded={open} onClick={() => setOpen(!open)}>
                <i />
                <span>
                    <Icon name="layers" size={14} />
                    <b>The model made notes to go on</b>
                    <Icon name={open ? "up" : "down"} size={13} />
                </span>
                <i />
            </button>
            {open && (
                <div className="notes">
                    <p className="hint">
                        The context was full, so for the model these notes stand for the steps above. You still see all
                        of them.
                    </p>
                    <Markdown text={notes.text} />
                    <details>
                        <summary>What the app added</summary>
                        <p className="facts-added">{notes.facts}</p>
                    </details>
                </div>
            )}
        </section>
    );
}

/** While the notes are written after a reply. A new message stops it. */
export function WritingNotes({
    onStop,
    onWatch
}: {
    /** Not while a reply waits for them. */
    onStop?: () => void;
    onWatch: () => void;
}) {
    return (
        <div className="writing-notes" role="status">
            <button type="button" className="watch" title="Watch the notes being written" onClick={onWatch}>
                <Icon name="layers" size={14} />
                <span className="shimmer">Compacting: writing notes on the older messages</span>
            </button>
            <button type="button" className="link" onClick={onWatch}>
                Watch
            </button>
            {onStop && (
                <button type="button" className="link" onClick={onStop}>
                    Cancel
                </button>
            )}
        </div>
    );
}
