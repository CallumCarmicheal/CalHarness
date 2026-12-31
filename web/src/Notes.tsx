import { useUnsaved } from "./restarts";
import { createContext, useContext, useState } from "react";
import { api } from "./api";
import { short } from "./ContextBreakdown";
import { Icon } from "./icons";
import { OpenContext } from "./look";
import { Markdown } from "./Markdown";
import type { Message, StepNote } from "./types";
import { ago } from "./unread";

/** Deletes the notes inside a reply, at this part. Null where one cannot. */
export const DropStepNotes = createContext<((message: string, part: number) => void) | null>(null);

type Attempt = (work: Promise<unknown>) => Promise<boolean>;

/** The line across the chat that unfolds the notes. */
function NotesHead({
    title,
    notes,
    hint,
    old,
    open,
    onToggle
}: {
    title: string;
    /** Something they tell of has changed. */
    old?: boolean;
    /** To say how much shorter they are. */
    notes?: { before: number; after: number };
    hint?: string;
    open: boolean;
    onToggle: () => void;
}) {
    return (
        <button type="button" className="fold-notes" aria-expanded={open} onClick={onToggle} title={hint}>
            <i />
            <span>
                <Icon name="layers" size={14} />
                <b>{title}</b>
                {!!notes && notes.before > 0 && (
                    <small>
                        {short(notes.before)} → {short(notes.after)} tokens
                    </small>
                )}
                {old && <small className="out-of-date">Out of date</small>}
                <Icon name={open ? "up" : "down"} size={13} />
            </span>
            <i />
        </button>
    );
}

/** Where the model stops seeing the messages themselves. Everything above this line is replaced by notes for it. */
export function NotesLine({
    message,
    current,
    busy,
    attempt,
    onSide
}: {
    message: Message;
    /** Newer notes further down have replaced these otherwise. */
    current: boolean;
    busy: boolean;
    attempt: Attempt;
    /** Opens them in the sidebar, with what the model thought. */
    onSide: () => void;
}) {
    const notes = message.compact!;
    const [open, setOpen] = useState(false);
    const [draft, setDraft] = useState<string | null>(null);

    useUnsaved(draft !== null && draft !== notes.text);
    const path = `/messages/${message.id}/compact`;

    const edited = notes.changed?.length ?? 0;
    const gone = notes.gone ?? 0;
    const stale = current && edited + gone > 0;

    return (
        <section className={`notes-line ${current ? "" : "old"}`} aria-label="Shortened for the model">
            <NotesHead
                title={current ? "The model has notes on everything above" : "Older notes"}
                notes={notes}
                old={stale}
                hint={`${notes.messages} messages, from about ${notes.before.toLocaleString()} to ${notes.after.toLocaleString()} tokens`}
                open={open}
                onToggle={() => setOpen(!open)}
            />
            {open && (
                <div className="notes">
                    <p className="hint">
                        {current
                            ? "Nothing is deleted. You still see every message, but the model gets these notes in place of the ones above, and all messages below as they are. It can still read attached texts."
                            : "The newer notes further down are used in place of these."}
                    </p>
                    {stale && (
                        <p className="hint out-of-date">
                            {edited > 0 &&
                                `You edited ${edited === 1 ? "a message" : `${edited} messages`} above since. The model is told how ${edited === 1 ? "it reads" : "they read"} now. `}
                            {gone > 0 &&
                                `${gone === 1 ? "A message" : `${gone} messages`} above changed or went since, and the notes may still tell of it. `}
                            &ldquo;Write anew&rdquo; makes them from the messages as they are now.
                        </p>
                    )}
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
                                {current && (
                                    <button
                                        type="button"
                                        disabled={busy}
                                        data-tip="The model reads the messages again and writes new notes"
                                        onClick={() => void attempt(api("POST", path))}
                                    >
                                        Write anew
                                    </button>
                                )}
                                <button
                                    type="button"
                                    disabled={busy}
                                    data-tip={
                                        current
                                            ? "The model gets the messages again, back to the notes before. If that is too much, the next message makes new notes"
                                            : undefined
                                    }
                                    onClick={() => void attempt(api("DELETE", path))}
                                >
                                    Delete the notes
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
            <NotesHead title="The chat was compacted here" notes={notes} open={open} onToggle={() => setOpen(!open)} />
            {open && (
                <div className="notes">
                    <p className="hint">From here on the model had these notes in place of the messages above.</p>
                    <Markdown text={notes.text} />
                </div>
            )}
        </section>
    );
}

/** In the middle of a reply that got longer than fits, below the last part the notes stand for. */
export function StepNotes({ message, part, notes }: { message: string; part: number; notes: StepNote }) {
    const [open, setOpen] = useState(false);
    const drop = useContext(DropStepNotes);

    return (
        <section className="notes-line in-steps" aria-label="Notes to go on">
            <NotesHead title="The model made notes to go on" open={open} onToggle={() => setOpen(!open)} />
            {open && (
                <div className="notes">
                    <p className="hint">
                        The context was full, so for the model these notes stand for this reply up to here. You still
                        see all of it.
                    </p>
                    <Markdown text={notes.text} />
                    <details>
                        <summary>What the app added</summary>
                        <p className="facts-added">{notes.facts}</p>
                    </details>
                    {drop && (
                        <footer>
                            <button
                                type="button"
                                data-tip="The model gets the steps above again. If they do not fit, older messages are left out or become notes"
                                onClick={() => drop(message, part)}
                            >
                                Delete the notes
                            </button>
                        </footer>
                    )}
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
