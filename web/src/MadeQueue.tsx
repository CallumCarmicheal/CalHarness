import { useContext, useRef, useState, type ReactNode } from "react";
import { MenuContext, type MenuItem } from "./ContextMenu";
import { shareOf, useStop, WriteContext, type Progress } from "./Extras";
import { Icon } from "./icons";
import { useNow } from "./hooks";
import { clock, lasts, roughly } from "./lasts";
import type { Made } from "./MadeView";
import { IconButton } from "./ui";

// The top of "Generated": the picture that is being made, large, and below it what waits, a line for each.

/** Rows of the queue before "Show all". */
const FIRST = 5;

const percent = (share: number) => `${Math.round(share * 100)}%`;

/** What is known of how long one like it takes. */
function usually({ takes }: Made): string {
    if (!takes) {
        return "";
    }

    return takes.rough
        ? `None like it was made yet. Others took about ${lasts(takes.avg)}`
        : `Usually ${lasts(takes.avg)}${takes.of > 1 ? `, from ${lasts(takes.min)} to ${lasts(takes.max)}` : ""}`;
}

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
                <small role="status" title={usually(made)}>
                    {made.ends ? `Done about ${clock(made.ends)}` : (picture && now?.note) || made.title}
                </small>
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
    dragged,
    onDrag,
    onMove,
    onGoTo
}: {
    /** The id of the one that is being dragged. */
    dragged: string;
    onDrag: (id: string) => void;
    /** Without a name to the front, with null to the end. */
    onMove: (id: string, before: string | null) => void;
    made: Made;
    n: number;
    share: number | null;
    chat: string;
    onGoTo: () => void;
}) {
    const { stop, stopping, problem } = useStop(made.message, made.id);
    const openMenu = useContext(MenuContext);
    const [over, setOver] = useState(false);
    const onButton = useRef(false);

    const items: MenuItem[] = [
        { label: "Make this one next", icon: "up", onSelect: () => onMove(made.id, "") },
        { label: "To the end", icon: "down", onSelect: () => onMove(made.id, null) },
        "line",
        { label: "Go to the reply", icon: "chats", onSelect: onGoTo },
        { label: "Take it out", icon: "close", danger: true, onSelect: stop }
    ];

    return (
        <li
            title={problem || undefined}
            className={`${problem ? "failed" : ""} ${over && dragged !== made.id ? "over" : ""}`}
            draggable
            onPointerDown={(e) => {
                onButton.current = !!(e.target as Element).closest("button");
            }}
            onDragStart={(e) => {
                // The whole row can be dragged, but not by its buttons.
                if (onButton.current) {
                    e.preventDefault();

                    return;
                }

                e.dataTransfer.effectAllowed = "move";
                e.dataTransfer.setData("application/x-made", made.id);
                onDrag(made.id);
            }}
            onDragEnd={() => onDrag("")}
            onDragOver={(e) => {
                if (dragged) {
                    e.preventDefault();
                    setOver(true);
                }
            }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => {
                setOver(false);

                if (dragged && dragged !== made.id) {
                    e.preventDefault();
                    onMove(dragged, made.id);
                }
            }}
            onContextMenu={(e) => openMenu(e, items)}
        >
            <span className="grip" title="Drag to move">
                <Icon name="grip" size={14} />
            </span>
            <small>{share ? percent(share) : n}</small>
            <div title={[made.label, usually(made)].filter(Boolean).join("\n")}>
                <span>{made.label}</span>
                {chat && <small>{chat}</small>}
            </div>
            <span className="row-tools">
                <Bring made={made} />
                <IconButton
                    icon="up"
                    size={14}
                    label={`Make ${made.label} the next one`}
                    onClick={() => onMove(made.id, "")}
                />
            </span>
            {!!made.ends && (
                <time dateTime={new Date(made.ends).toISOString()} title={usually(made)}>
                    {clock(made.ends)}
                </time>
            )}
            <IconButton icon="chats" size={14} label="Go to the reply in its chat" onClick={onGoTo} />
            <IconButton icon="close" size={14} label={`Stop ${made.label}`} disabled={stopping} onClick={stop} />
        </li>
    );
}

/** What waits, next first. */
export function MadeQueue({
    made,
    progress,
    chats,
    paused,
    onPause,
    onMove,
    onGoTo
}: {
    paused: boolean;
    onPause: (paused: boolean) => void;
    onMove: (id: string, before: string | null) => void;
    made: Made[];
    progress: Record<string, Progress>;
    /** Say which chat each is from. */
    chats: boolean;
    onGoTo: (chat: string, message: string) => void;
}) {
    const [all, setAll] = useState(false);
    const shown = all ? made : made.slice(0, FIRST);
    const [dragged, setDragged] = useState("");
    const ends = made.at(-1)?.ends;
    const now = useNow(10_000);

    /** Dropped on one further down it goes behind that one, else in front. */
    const drop = (id: string, on: string | null) => {
        const at = made.findIndex((e) => e.id === on);

        onMove(id, on && made.findIndex((e) => e.id === id) < at ? (made[at + 1]?.id ?? null) : on);
    };

    return (
        <section className="made-queue" aria-label="Waiting">
            <header>
                <b>Waiting</b>
                <small>{made.length}</small>
                {paused ? (
                    <span>Paused</span>
                ) : (
                    !!ends && (
                        <span>
                            All done in {roughly((ends - now) / 1000)} ({clock(ends)})
                        </span>
                    )
                )}
                {made.length > FIRST && (
                    <button type="button" className="link" aria-expanded={all} onClick={() => setAll(!all)}>
                        {all ? "Show fewer" : "Show all"}
                    </button>
                )}
                {made.some((e) => e.turn !== undefined) && (
                    <IconButton
                        icon={paused ? "play" : "pause"}
                        size={14}
                        label={paused ? "Go on with what waits" : "Hold back what waits"}
                        onClick={() => onPause(!paused)}
                    />
                )}
            </header>
            <ol>
                {shown.map((e, i) => (
                    <Row
                        key={e.id}
                        made={e}
                        n={e.turn || i + 1}
                        dragged={dragged}
                        onDrag={setDragged}
                        onMove={drop}
                        share={shareOf(progress[e.id])}
                        chat={chats ? e.chat_title || "New chat" : ""}
                        onGoTo={() => onGoTo(e.chat_id, e.message)}
                    />
                ))}
            </ol>
        </section>
    );
}
