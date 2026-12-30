import { useContext, useState, type ReactNode } from "react";
import { shareOf, useStop, WriteContext, type Progress } from "./Extras";
import { Icon } from "./icons";
import type { Made } from "./MadeView";
import { IconButton } from "./ui";

// The top of "Generated": the picture that is being made, large, and below it what waits, a line for each.

/** Rows of the queue before "Show all". */
const FIRST = 5;

const percent = (share: number) => `${Math.round(share * 100)}%`;

function Bring({ made }: { made: Made }) {
    const write = useContext(WriteContext);

    if (!write || !made.tag) {
        return null;
    }

    const bring = (as: "image" | "reference") => write({ message: made.message, extra: made.id, tag: made.tag!, as });

    return (
        <>
            <IconButton
                icon="clip"
                size={14}
                label={`Attach ${made.label} to your message`}
                onClick={() => bring("image")}
            />
            <IconButton
                icon="hash"
                size={14}
                label={`Name it in your message\n#${made.tag}`}
                aria-label={`Name ${made.label} in your message`}
                onClick={() => bring("reference")}
            />
        </>
    );
}

/** The one at work. The frame keeps its height, so that nothing below it moves from one picture to the next. */
export function MadeNow({ made, now, where }: { made: Made; now?: Progress; where: ReactNode }) {
    const { stop, stopping, problem } = useStop(made.message, made.id);
    const picture = now?.picture?.startsWith("data:image/") ? now.picture : "";
    const share = shareOf(now);

    return (
        <section className="made-now" aria-label={`Working on ${made.label}`}>
            <div className={`finder ${picture ? "" : "waiting"}`}>
                {picture ? (
                    <>
                        <i style={{ backgroundImage: `url("${picture}")` }} />
                        <img src={picture} alt="How it looks so far" data-live={`${made.message} ${made.id}`} />
                    </>
                ) : (
                    <span>
                        <Icon name="picture" size={30} />
                        <small className="shimmer">{now?.note || `${made.title}…`}</small>
                    </span>
                )}
            </div>
            <progress value={share ?? 0} aria-label={made.title} />
            <header>
                <b title={made.label}>{made.label}</b>
                {share !== null && <output>{percent(share)}</output>}
            </header>
            <footer>
                <small role="status">{(picture && now?.note) || made.title}</small>
                {where}
                <span>
                    <Bring made={made} />
                    <button type="button" className="link" disabled={stopping} onClick={stop}>
                        {stopping ? "Stopping…" : "Stop"}
                    </button>
                </span>
            </footer>
            {problem && (
                <p className="failed" role="alert">
                    {problem}
                </p>
            )}
        </section>
    );
}

function Row({
    made,
    n,
    share,
    chat,
    onGoTo
}: {
    made: Made;
    n: number;
    share: number | null;
    chat: string;
    onGoTo: () => void;
}) {
    const { stop, stopping, problem } = useStop(made.message, made.id);

    return (
        <li title={problem || undefined} className={problem ? "failed" : undefined}>
            <small>{share ? percent(share) : n}</small>
            <button type="button" title={`${made.label}\nGo to the reply`} onClick={onGoTo}>
                <span>{made.label}</span>
                {chat && <small>{chat}</small>}
            </button>
            <span className="row-tools">
                <Bring made={made} />
            </span>
            <IconButton icon="close" size={14} label={`Stop ${made.label}`} disabled={stopping} onClick={stop} />
        </li>
    );
}

/** What waits, next first. */
export function MadeQueue({
    made,
    progress,
    chats,
    onGoTo
}: {
    made: Made[];
    progress: Record<string, Progress>;
    /** Say which chat each is from. */
    chats: boolean;
    onGoTo: (chat: string, message: string) => void;
}) {
    const [all, setAll] = useState(false);
    const shown = all ? made : made.slice(0, FIRST);

    return (
        <section className="made-queue" aria-label="Waiting">
            <header>
                <b>Waiting</b>
                <small>{made.length}</small>
                {made.length > FIRST && (
                    <button type="button" className="link" aria-expanded={all} onClick={() => setAll(!all)}>
                        {all ? "Show fewer" : "Show all"}
                    </button>
                )}
            </header>
            <ol>
                {shown.map((e, i) => (
                    <Row
                        key={e.id}
                        made={e}
                        n={i + 1}
                        share={shareOf(progress[e.id])}
                        chat={chats ? e.chat_title || "New chat" : ""}
                        onGoTo={() => onGoTo(e.chat_id, e.message)}
                    />
                ))}
            </ol>
        </section>
    );
}
