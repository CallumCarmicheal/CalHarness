import { api } from "./api";
import { Icon } from "./icons";
import type { ChatSize, LiveSize } from "./types";

const TONES = ["var(--accent)", "var(--f)", "var(--n)", "var(--t)", "var(--s)", "var(--k)"];

/** Each group keeps its colour, whichever others are there. */
const NAMES = [
    "Your messages",
    "Replies",
    "Tool calls and results",
    "Tools",
    "Files",
    "Images",
    "Visual instructions",
    "Your system prompt",
    "App instructions",
    "Plugins",
    "Notes from tool servers",
    "Draft",
    "",
    "Thoughts",
    "Pinned messages",
    "Whole files"
];

const NEW = "New in this reply";
/** What CalHarness itself puts into the chat stands out from what was said in it. */
const OWN: Record<string, string> = { Compaction: "#d6409f", System: "#7c8a9e" };

export const tone = (name: string) => {
    if (name === NEW) {
        return "var(--text)";
    }

    if (OWN[name]) {
        return OWN[name];
    }

    const at = Math.max(0, NAMES.indexOf(name));

    return `color-mix(in oklab, ${TONES[at % TONES.length]} ${[100, 55, 30][Math.floor(at / TONES.length)]}%, var(--bg))`;
};

export const short = (n: number) => (n < 1000 ? `${n}` : `${(n / 1000).toFixed(n < 100_000 ? 1 : 0)}K`);
const percent = (n: number, of: number) => `${((n / of) * 100).toFixed(1)}%`;

/** The size while a reply is written: the last full count, and everything since as one group. */
export function liveSize(size: ChatSize | null, live: LiveSize): ChatSize | null {
    const length = live.context_length;

    if (!length) {
        return size;
    }

    const known = size && live.left_out === size.left_out ? size.groups : [];
    const more = live.tokens - known.reduce((sum, g) => sum + g.tokens, 0);

    return {
        ...(size ?? { scale: 1, last: {} as ChatSize["last"] }),
        live: true,
        tokens: live.tokens,
        context_length: length,
        left_out: live.left_out,
        // The server keeps the same room free for a reply.
        room: size?.room ?? length - Math.min(4096, Math.floor(length / 4)),
        groups:
            more >= 0
                ? [...known, ...(more ? [{ name: known.length ? NEW : "This chat", tokens: more }] : [])]
                : [{ name: "This chat", tokens: live.tokens }]
    };
}

/** What fills the context, as one bar and a list. */
export function ContextBreakdown({
    size,
    draft = 0,
    bare,
    onDetails,
    onCompact
}: {
    size: ChatSize;
    draft?: number;
    /** Without the first line and bar, where they are already shown. */
    bare?: boolean;
    onDetails?: () => void;
    /** Shorten the chat now. */
    onCompact?: () => void;
}) {
    const used = size.tokens + draft;
    const length = size.context_length;
    const groups = [...size.groups, ...(draft ? [{ name: "Draft", tokens: draft }] : [])];
    const room = length && size.room ? length - size.room : 0;
    const whole = Math.max(length ?? used, used, 1);

    return (
        <div className="breakdown">
            {!bare && (
                <>
                    <p>
                        <strong className={length && used > (size.room ?? length) * 0.85 ? "failed" : ""}>
                            {length ? `${percent(used, length)} used` : "In use"}
                        </strong>
                        <span>
                            {short(used)}
                            {length ? ` / ${short(length)}` : ""}
                        </span>
                    </p>
                    <div className="stack" aria-hidden="true">
                        {groups.map((g) => (
                            <i key={g.name} style={{ flexGrow: g.tokens / whole, background: tone(g.name) }} />
                        ))}
                        {length && (
                            <i className="free" style={{ flexGrow: Math.max(0, length - used - room) / whole }} />
                        )}
                        {room > 0 && <i className="kept" style={{ flexGrow: room / whole }} />}
                    </div>
                </>
            )}
            <ul>
                {groups.map((g) => (
                    <li key={g.name}>
                        <i style={{ background: tone(g.name) }} />
                        {g.name}
                        <span>{short(g.tokens)}</span>
                        <b>{percent(g.tokens, whole)}</b>
                        {!!g.files?.length && (
                            <ul className="whole-list">
                                {g.files.map((f, i) => (
                                    <li key={`${f.id} ${i}`}>
                                        <span title={f.name}>{f.name}</span>
                                        <small>{short(f.tokens)}</small>
                                        {f.always ? (
                                            <small title="Set at the article in the Library. Every chat that uses its Knowledge Base has it.">
                                                Every chat
                                            </small>
                                        ) : (
                                            f.message &&
                                            f.id && (
                                                <button
                                                    type="button"
                                                    className="link"
                                                    aria-pressed={!!f.keep}
                                                    aria-label={`${f.keep ? "Unpin" : "Keep whole"}: ${f.name}`}
                                                    title={
                                                        f.keep
                                                            ? "Pinned: it stays through every compaction. Click to unpin."
                                                            : "Pin it, so that it stays through every compaction"
                                                    }
                                                    onClick={() =>
                                                        void api("PUT", `/messages/${f.message}/whole`, {
                                                            file: f.id,
                                                            keep: !f.keep
                                                        }).catch(() => {})
                                                    }
                                                >
                                                    <Icon name="pin" size={12} />
                                                    {f.keep ? "Kept" : "Keep"}
                                                </button>
                                            )
                                        )}
                                    </li>
                                ))}
                            </ul>
                        )}
                    </li>
                ))}
                {room > 0 && (
                    <li>
                        <i className="kept" />
                        Kept for the reply<span>{short(room)}</span>
                        <b>{percent(room, whole)}</b>
                    </li>
                )}
                {length && (
                    <li>
                        <i className="free" />
                        Free<span>{short(Math.max(0, length - used - room))}</span>
                        <b>{percent(Math.max(0, length - used - room), whole)}</b>
                    </li>
                )}
            </ul>
            {size.left_out > 0 && (
                <p className="hint">
                    The {size.left_out} oldest messages no longer fit and are left out. They stay in the chat.
                </p>
            )}
            <p className="hint">
                {size.live
                    ? "Counted while the reply is written. The model server's own count follows at its end."
                    : "Estimated, and corrected by the model server's last count."}
            </p>
            {onDetails && (
                <button type="button" onClick={onDetails}>
                    What the model sees
                </button>
            )}
            {onCompact && !size.live && (
                <button
                    type="button"
                    onClick={onCompact}
                    title="The model writes notes on the older messages and gets those in their place. You keep every message."
                >
                    Compact
                </button>
            )}
        </div>
    );
}
