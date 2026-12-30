import { timeTaken } from "./lasts";
import { useState, type ReactNode } from "react";
import { weight, type FileBehind } from "./compress";
import type { GalleryItem } from "./gallery";
import type { Made } from "./tags";
import { CopyButton, useMedia } from "./ui";

/** How a picture was made, as the Library, a chat or its own file tells it. */
export interface Told {
    title?: string;
    label?: string;
    prompt?: string;
    data?: Record<string, unknown>;
    seconds?: number;
    from?: { tag?: string }[];
    read?: boolean;
    graph?: boolean;
}

const KEY = "folded";

const read = (): Record<string, boolean> => {
    try {
        return JSON.parse(localStorage.getItem(KEY) ?? "{}") as Record<string, boolean>;
    } catch {
        return {};
    }
};

export const SMALL_SCREEN = "(max-width: 900px)";

/** A part that folds, and stays as the user left it, everywhere this part is shown. On a small screen it is folded until then. */
export function Fold({
    id,
    title,
    note,
    extra,
    open = true,
    className = "",
    children
}: {
    id: string;
    title: string;
    /** What is in it, in a few words, while it is folded. */
    note?: ReactNode;
    /** At the right of the title. */
    extra?: ReactNode;
    /** On a large screen, until the user says otherwise. */
    open?: boolean;
    className?: string;
    children: ReactNode;
}) {
    const small = useMedia("(max-width: 720px)");
    const [own, setOwn] = useState<boolean | undefined>(() => read()[id]);
    const shown = own ?? (open && !small);

    return (
        <section className={`foldable ${shown ? "open" : ""} ${className}`} aria-label={title}>
            <header>
                <button
                    type="button"
                    aria-expanded={shown}
                    onClick={() => {
                        setOwn(!shown);
                        localStorage.setItem(KEY, JSON.stringify({ ...read(), [id]: !shown }));
                    }}
                >
                    <i aria-hidden="true" />
                    <b>{title}</b>
                    {!shown && note && <small>{note}</small>}
                </button>
                {extra}
            </header>
            {shown && children}
        </section>
    );
}

const NEGATIVE = /^(negative prompt|kept out)$/i;
const PROMPT = /^prompt$/i;

/** The parts of a picture's story, each to fold on its own. */
export function PictureInfo({
    name,
    size,
    behind,
    made,
    told,
    item,
    path
}: {
    name: string;
    size: { w: number; h: number } | null;
    behind: (FileBehind & { made?: Told | null }) | null;
    /** From this chat. */
    made?: Made;
    told?: Told | null;
    item?: GalleryItem;
    path?: string | null;
}) {
    const file = behind?.made;
    const best = { ...file, ...told };
    const own = (made?.data ?? told?.data ?? {}) as Record<string, unknown>;
    const data = Object.keys(own).length ? own : (file?.data ?? {});

    const find = (what: RegExp) => {
        for (const from of [file?.data, own]) {
            for (const [k, v] of Object.entries(from ?? {})) {
                if (what.test(k) && String(v).trim()) {
                    return String(v);
                }
            }
        }

        return "";
    };

    const prompt = file?.prompt || told?.prompt || find(PROMPT);
    const negative = find(NEGATIVE);

    const facts = Object.entries(data).filter(
        ([k, v]) => !NEGATIVE.test(k) && !PROMPT.test(k) && String(v ?? "").trim()
    );

    const seconds = told?.seconds;

    const from = (made?.from ?? told?.from ?? []).flatMap((p) => (p.tag ? [`#${p.tag}`] : []));
    const about = [item?.about, item?.tags].filter(Boolean);

    const words = (text: string) => <p className="story">{text}</p>;

    return (
        <aside className="picture-info" aria-label="About this picture">
            {prompt && (
                <Fold
                    id="prompt"
                    title="Prompt"
                    note={prompt.slice(0, 80)}
                    extra={<CopyButton text={() => prompt} label="Copy the prompt" />}
                >
                    {words(prompt)}
                </Fold>
            )}
            {negative && (
                <Fold
                    id="negative"
                    title="Kept out"
                    open={false}
                    note={negative.slice(0, 80)}
                    extra={<CopyButton text={() => negative} label="Copy what is kept out" />}
                >
                    {words(negative)}
                </Fold>
            )}
            {(facts.length > 0 || !!seconds) && (
                <Fold
                    id="how"
                    title="Settings"
                    note={facts
                        .slice(0, 3)
                        .map(([, v]) => String(v))
                        .join(" · ")}
                >
                    <dl>
                        {facts.map(([k, v]) => (
                            <div key={k}>
                                <dt>{k}</dt>
                                <dd>{String(v)}</dd>
                            </div>
                        ))}
                        {!!seconds && (
                            <div>
                                <dt>Time taken</dt>
                                <dd>{timeTaken(seconds)}</dd>
                            </div>
                        )}
                    </dl>
                    {best.graph && <p className="hint">Worked out from a graph of nodes, so it can be incomplete.</p>}
                </Fold>
            )}
            {about.length > 0 && (
                <Fold id="about" title="What it shows" note={about[0]}>
                    {about.map((t) => (
                        <p key={t} className="story">
                            {t}
                        </p>
                    ))}
                </Fold>
            )}
            <Fold id="file" title="Picture" open={!prompt} note={size ? `${size.w} × ${size.h}` : undefined}>
                <dl>
                    <div>
                        <dt>Name</dt>
                        <dd>{name}</dd>
                    </div>
                    {size && (
                        <div>
                            <dt>Size</dt>
                            <dd>
                                {size.w} × {size.h}
                            </dd>
                        </div>
                    )}
                    {behind && (
                        <div>
                            <dt>File</dt>
                            <dd>
                                {weight(behind.size)}
                                {behind.compressed && ", compressed"}
                            </dd>
                        </div>
                    )}
                    {!!item?.at && (
                        <div>
                            <dt>From</dt>
                            <dd>
                                {new Date(item.at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}
                            </dd>
                        </div>
                    )}
                    {item?.chat && (
                        <div>
                            <dt>Chat</dt>
                            <dd>{item.chat.title || "New chat"}</dd>
                        </div>
                    )}
                    {item?.folder && (
                        <div>
                            <dt>Folder</dt>
                            <dd>{item.folder}</dd>
                        </div>
                    )}
                    {(made?.tag || item?.tag) && (
                        <div>
                            <dt>Id</dt>
                            <dd>#{made?.tag ?? item?.tag}</dd>
                        </div>
                    )}
                    {from.length > 0 && (
                        <div>
                            <dt>Made from</dt>
                            <dd>{from.join(", ")}</dd>
                        </div>
                    )}
                    {path && (
                        <div>
                            <dt>Path</dt>
                            <dd>{path}</dd>
                        </div>
                    )}
                </dl>
            </Fold>
            {!prompt && !facts.length && behind && (
                <p className="hint">Nothing is written in this picture about how it was made.</p>
            )}
        </aside>
    );
}
