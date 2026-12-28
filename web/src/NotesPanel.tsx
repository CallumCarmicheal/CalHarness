import { letsGo, look, newEnd, stayAtEnd } from "./atEnd";
import { useNames } from "./modelNames";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { short } from "./ContextBreakdown";
import { Icon } from "./icons";
import { Markdown } from "./Markdown";
import { ReadingPrompt } from "./MessageView";
import type { LiveNotes, Message } from "./types";
import { ago } from "./unread";

const PHASES = { reading: "Reading the chat", thinking: "Thinking about what matters", writing: "Writing the notes" };
const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

/** The seconds since the notes were begun, going on from what the server said. */
function useClock(live: LiveNotes | null) {
    const [now, setNow] = useState(Date.now);

    useEffect(() => {
        if (!live) {
            return;
        }

        const timer = setInterval(() => setNow(Date.now()), 500);

        return () => clearInterval(timer);
    }, [!live]);

    return live ? live.seconds + Math.max(0, now - live.at) / 1000 : 0;
}

/** What the model thinks and writes while it shortens the chat, or what it wrote the last time. */
export function NotesPanel({
    live,
    message,
    onStop,
    onGoTo
}: {
    live: LiveNotes | null;
    message?: Message;
    onStop?: () => void;
    onGoTo: (id: string) => void;
}) {
    const called = useNames();
    const root = useRef<HTMLDivElement>(null);
    const place = useRef(newEnd()).current;
    const passed = useClock(live);
    const [open, setOpen] = useState<boolean | null>(null);
    const notes = live ?? message?.compact;

    useLayoutEffect(() => {
        const el = root.current;

        if (live && el) {
            stayAtEnd(el, place);
        }
    }, [live]);

    if (!notes) {
        return (
            <p className="page hint">
                The model has not written notes in this chat yet. It does when the context gets full, or when you press
                Compact.
            </p>
        );
    }

    const thought = notes.thought ?? "";
    // The thought is in view while it is all there is, and steps back for the notes.
    const showThought = open ?? (!!live && !notes.text);
    const seconds = live ? passed : message!.compact!.seconds;

    return (
        <div
            className="page notes-panel"
            ref={root}
            onScroll={(e) => {
                look(e.currentTarget, place);
            }}
            onWheel={(e) => {
                letsGo(e, e.currentTarget, place);
            }}
        >
            <div className="notes-state" role="status">
                <span className={live ? "shimmer" : ""}>
                    {live
                        ? PHASES[live.phase]
                        : message!.compact!.edited
                          ? "Edited by you"
                          : `Written ${ago(message!.compact!.at)}`}
                </span>
                {!!seconds && <time>{clock(seconds)}</time>}
            </div>
            <dl>
                <div className="fact">
                    <dt>Messages above</dt>
                    <dd>{notes.messages}</dd>
                </div>
                <div className="fact">
                    <dt>Before</dt>
                    <dd>{short(notes.before)} tokens</dd>
                </div>
                {!live && (
                    <div className="fact">
                        <dt>After</dt>
                        <dd>{short(message!.compact!.after)} tokens</dd>
                    </div>
                )}
                {!live && message!.compact!.model && (
                    <div className="fact">
                        <dt>Model</dt>
                        <dd title={message!.compact!.model}>{called(message!.compact!.model)}</dd>
                    </div>
                )}
            </dl>
            {live?.phase === "reading" && live.reading && <ReadingPrompt reading={live.reading} />}
            {thought && (
                <section className="notes-thought">
                    <button
                        type="button"
                        className="link"
                        aria-expanded={showThought}
                        onClick={() => setOpen(!showThought)}
                    >
                        <Icon name={showThought ? "down" : "right"} size={12} />
                        What it thought
                    </button>
                    {showThought && (
                        <div>
                            <Markdown text={thought} />
                        </div>
                    )}
                </section>
            )}
            {notes.text && (
                <section aria-label="The notes">
                    <Markdown text={notes.text} />
                </section>
            )}
            <footer>
                {live ? (
                    onStop && (
                        <button type="button" onClick={onStop}>
                            Cancel
                        </button>
                    )
                ) : (
                    <button type="button" onClick={() => onGoTo(message!.id)}>
                        Go to the line in the chat
                    </button>
                )}
            </footer>
        </div>
    );
}
