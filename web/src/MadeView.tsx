import { chatLink } from "./newTab";
import { openWith } from "./GalleryPage";
import { nameOf } from "./tags";
import { useEffect, useState } from "react";
import { api } from "./api";
import { MadeNow, MadeQueue } from "./MadeQueue";
import { Again, DeletePicture, shareOf, useProgressOf, useTellDone } from "./Extras";
import { Icon } from "./icons";
import type { Use } from "./tags";
import type { Extra, Message } from "./types";
import { IconButton, Picture } from "./ui";
import { ago } from "./unread";

// What plugins made, such as pictures from Forge: all of this chat, or of the whole workspace.

export type Made = Extra & {
    message: string;
    chat_id: string;
    chat_title: string;
    /** Its place among all that is made: 0 is being made. */
    turn?: number;
    /** When it is expected to be finished. */
    ends?: number | null;
    /** Seconds that one like it takes. `rough`: from other kinds, as none like it was made yet. */
    takes?: { avg: number; min: number; max: number; of: number; rough?: boolean } | null;
};

interface Page {
    items: Made[];
    more: boolean;
    /** What this user has waiting is held back. */
    paused: boolean;
}

export function MadeView({
    onAll,
    chat,
    workspace,
    path,
    onGoTo,
    onEdit,
    onUse
}: {
    /** Shows them over the whole page. */
    onAll: () => void;
    /** Opens a picture to change it, in its own chat. */
    onEdit?: (chat: string, url: string, message: string) => void;
    /** Into the message box of the chat at hand. */
    onUse?: (use: Use) => void;
    chat: string | null;
    workspace: string | null;
    /** Its results say when to look again. */
    path: Message[];
    onGoTo: (chat: string, message: string) => void;
}) {
    const [wanted, setWanted] = useState<"chat" | "all">(() =>
        localStorage.getItem("made-of") === "all" ? "all" : "chat"
    );

    const [limit, setLimit] = useState(60);
    const [got, setGot] = useState<(Page & { of: string }) | null>(null);
    const [problem, setProblem] = useState("");
    const [asked, setAsked] = useState(0);

    const of =
        chat && (wanted === "chat" || !workspace)
            ? `/chats/${chat}/made`
            : workspace
              ? `/workspaces/${workspace}/made`
              : "";

    const here = of.startsWith("/chats/");

    const stamp = path
        .flatMap((m) => m.extras ?? [])
        .map((e) => `${e.id}${e.status}`)
        .join();

    const page = got?.of === of ? got : null;
    const busy = page?.items.some((e) => e.status === "running") ?? false;

    useEffect(() => {
        if (!of) {
            return;
        }

        let live = true;
        let timer = 0;

        const ask = async () => {
            if (!document.hidden) {
                try {
                    const next = await api<Page>("GET", `${of}?limit=${limit}`);

                    if (live) {
                        setGot({ ...next, of });
                        setProblem("");
                    }
                } catch (error) {
                    if (live) {
                        setProblem((error as Error).message);
                    }
                }
            }

            if (live) {
                timer = window.setTimeout(() => void ask(), busy ? 2500 : 10_000);
            } // Other chats tell nothing here.
        };

        void ask();

        return () => {
            live = false;
            clearTimeout(timer);
        };
    }, [of, limit, stamp, busy, asked]);

    useTellDone(page?.items ?? []);

    const pick = (to: "chat" | "all") => {
        setWanted(to);
        setLimit(60);
        localStorage.setItem("made-of", to);
    };

    const items = page?.items ?? [];
    const running = items.filter((e) => e.status === "running").reverse();

    running.sort((a, b) => (a.turn ?? 0) - (b.turn ?? 0));
    const done = items.filter((e) => e.status !== "running");
    const progress = useProgressOf(running.map((e) => e.message));

    /** The one at work. Before anything is known of them that is the oldest. */
    const current = running.some((e) => e.turn !== undefined)
        ? running.find((e) => e.turn === 0)
        : (running.find((e) => progress[e.id]?.picture || shareOf(progress[e.id])) ?? running[0]);

    const change = (path: string, body: unknown) =>
        void api("POST", path, body)
            .catch((e: Error) => setProblem(e.message))
            .then(() => setAsked((n) => n + 1));

    const pictures = done.reduce((n, e) => n + e.images.length, 0);
    const gone = (id: string) => setGot((g) => g && { ...g, items: g.items.filter((e) => e.id !== id) });
    const times = done.flatMap((e) => (e.seconds && e.images.length ? [e.seconds] : []));

    const where = (e: Made) => (
        <button
            type="button"
            className="link"
            title={`Go to the reply in ${e.chat_title || "this chat"}`}
            {...chatLink(e.chat_id, e.message)}
            onClick={() => onGoTo(e.chat_id, e.message)}
        >
            {here ? "Go to the reply" : e.chat_title || "New chat"}
        </button>
    );

    return (
        <div className="page made-page">
            <div className="made-head">
                <div
                    className="slide"
                    role="radiogroup"
                    aria-label="Of which chats"
                    data-at={here ? "chat" : "recent"}
                    onKeyDown={(e) => {
                        if (e.key.startsWith("Arrow") && chat) {
                            e.preventDefault();
                            pick(here ? "all" : "chat");
                            (e.currentTarget.querySelector('[aria-checked="false"]') as HTMLElement).focus();
                        }
                    }}
                >
                    <button
                        type="button"
                        role="radio"
                        aria-checked={here}
                        tabIndex={here ? 0 : -1}
                        disabled={!chat}
                        onClick={() => pick("chat")}
                    >
                        <Icon name="chats" size={14} />
                        This chat
                    </button>
                    <button
                        type="button"
                        role="radio"
                        aria-checked={!here}
                        tabIndex={here ? -1 : 0}
                        disabled={!workspace}
                        onClick={() => pick("all")}
                    >
                        <Icon name="layers" size={14} />
                        Workspace
                    </button>
                </div>
                <button
                    type="button"
                    className="view-all"
                    title="All finished pictures over the whole page"
                    disabled={!of}
                    onClick={() => {
                        openWith(here ? "chat" : "workspace");
                        onAll();
                    }}
                >
                    <Icon name="expand" size={14} />
                    View all
                </button>
            </div>
            {problem && (
                <p className="outcome error" role="alert">
                    {problem}
                </p>
            )}
            {current && <MadeNow key={current.id} made={current} now={progress[current.id]} where={where(current)} />}
            {running.length > (current ? 1 : 0) && (
                <MadeQueue
                    paused={page?.paused ?? false}
                    onPause={(paused) => change("/made/pause", { paused })}
                    onMove={(id, before) => change("/made/move", { id, before })}
                    made={running.filter((e) => e !== current)}
                    progress={progress}
                    chats={!here}
                    onGoTo={onGoTo}
                />
            )}
            {pictures > 0 && (
                <p className="hint made-count">
                    {pictures} {pictures === 1 ? "picture" : "pictures"}
                    {times.length > 0 &&
                        `, about ${Math.round(times.reduce((a, b) => a + b, 0) / times.length)} s each time`}
                </p>
            )}
            <div className="made-all">
                {done.map((e) => (
                    <figure key={e.id}>
                        {e.images.length ? (
                            e.images.map((url) => (
                                <span key={url} className={e.partial ? "unfinished" : undefined}>
                                    <Picture
                                        src={url}
                                        alt={`${e.partial ? "Not finished:" : "Made from"} ${e.label}`}
                                    />
                                </span>
                            ))
                        ) : (
                            <p className={e.status === "error" && !e.stopped ? "failed" : "hint"}>
                                {e.note || "Finished."}
                            </p>
                        )}
                        {e.status === "error" && e.again && <Again message={e.message} extra={e} />}
                        <figcaption
                            title={Object.entries(e.data ?? {})
                                .map(([k, v]) => `${k}: ${v}`)
                                .join("\n")}
                        >
                            <b>{e.label}</b>
                            <small>
                                {[e.data?.Preset, e.seconds && `${e.seconds} s`, e.started && ago(e.started)]
                                    .filter(Boolean)
                                    .join(" · ")}
                            </small>
                            <span className="made-tools">
                                {onEdit && e.tag && !e.partial && e.images.length === 1 && (
                                    <IconButton
                                        icon="edit"
                                        size={14}
                                        label={`Edit ${e.label}`}
                                        onClick={() => onEdit(e.chat_id, e.images[0], e.message)}
                                    />
                                )}
                                {onUse && here && e.tag && e.images.length > 0 && (
                                    <>
                                        <IconButton
                                            icon="clip"
                                            size={14}
                                            label={`Attach ${e.label} to your message`}
                                            onClick={() =>
                                                onUse({ message: e.message, extra: e.id, tag: nameOf(e), as: "image" })
                                            }
                                        />
                                        <IconButton
                                            icon="hash"
                                            size={14}
                                            label={`Name it in your message\n#${nameOf(e)}`}
                                            aria-label={`Name ${e.label} in your message`}
                                            onClick={() =>
                                                onUse({
                                                    message: e.message,
                                                    extra: e.id,
                                                    tag: nameOf(e),
                                                    as: "reference"
                                                })
                                            }
                                        />
                                    </>
                                )}
                                {here && (
                                    <IconButton
                                        icon="right"
                                        size={14}
                                        label={`Go to the reply with ${e.label}`}
                                        onClick={() => onGoTo(e.chat_id, e.message)}
                                    />
                                )}
                                {e.images.length > 0 && (
                                    <DeletePicture message={e.message} extra={e} onGone={() => gone(e.id)} />
                                )}
                            </span>
                            {!here && where(e)}
                        </figcaption>
                    </figure>
                ))}
            </div>
            {page && !items.length && (
                <p className="hint">
                    Nothing yet. What you generate from a reply is collected here, with how far it is.
                </p>
            )}
            {page?.more && (
                <button type="button" onClick={() => setLimit(limit + 60)}>
                    Show older ones
                </button>
            )}
        </div>
    );
}
