import { useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { MenuContext, type MenuItem } from "./ContextMenu";
import {
    GONE,
    grouped,
    NEAR,
    showPictures,
    small,
    type By,
    type GalleryItem,
    type GalleryPage as Page
} from "./gallery";
import { Icon } from "./icons";
import { Choice, IconButton, Slant, useMedia } from "./ui";

export type Of = "chat" | "workspace" | "library";

const STEP = 120;
const OF = "pictures-of";
const BY = "pictures-by";
const SIZE = "pictures-size";

/** Which pictures the page opens with. */
export const openWith = (of: Of) => localStorage.setItem(OF, of);

/** All pictures of a chat, a workspace or its Library over the whole page. The viewer opens on top of it. */
export function GalleryPage({
    chat,
    workspace,
    stamp,
    onChats,
    onClose,
    onChat,
    onLibrary
}: {
    chat: { id: string; title: string } | null;
    /** `own`: whether its Library is that of the user. */
    workspace: { id: string; name: string; own: boolean } | null;
    /** Changes when there may be new ones. */
    stamp: string;
    onChats?: () => void;
    onClose: () => void;
    onChat: (id: string, message?: string) => void;
    onLibrary: (id: string) => void;
}) {
    const openMenu = useContext(MenuContext);
    const phone = useMedia("(max-width: 720px)");

    const can: Record<Of, boolean> = { chat: !!chat, workspace: !!workspace, library: !!workspace?.own };
    const [wanted, setWanted] = useState<Of>(() => (localStorage.getItem(OF) as Of | null) ?? "workspace");
    const of = can[wanted] ? wanted : can.workspace ? "workspace" : "chat";

    const [by, setBy] = useState<By>(() => (localStorage.getItem(BY) as By | null) ?? "day");
    const groups: By = of === "library" ? by : by === "folder" || of === "chat" ? "day" : by;

    const [size, setSize] = useState(() => Number(localStorage.getItem(SIZE)) || 0);
    const tall = size || (phone ? 120 : 220);

    const [query, setQuery] = useState("");
    const [words, setWords] = useState("");
    const [limit, setLimit] = useState(STEP);

    const [got, setGot] = useState<(Page & { of: string }) | null>(null);
    const [problem, setProblem] = useState("");

    const base =
        of === "chat"
            ? `/chats/${chat?.id}/pictures?`
            : of === "workspace"
              ? `/workspaces/${workspace?.id}/pictures?`
              : `/library/pictures?workspace=${workspace?.id}&`;

    const which = `${base}q=${encodeURIComponent(words)}`;
    const page = got?.of === which ? got : null;
    const sorted = useMemo(() => grouped(page?.items ?? [], groups), [page, groups]);

    /** In the order of the page, which the viewer follows. */
    const items = useMemo(() => sorted.flatMap((g) => g.items), [sorted]);

    useEffect(() => {
        if (items.length) {
            showPictures({ items });
        }
    }, [items]);

    const end = useRef<HTMLDivElement>(null);
    const asked = useRef(0);

    useEffect(() => {
        const timer = setTimeout(() => {
            setWords(query.trim());
            setLimit(STEP);
        }, 200);

        return () => clearTimeout(timer);
    }, [query]);

    const load = useCallback(() => {
        if (!can[of]) {
            return;
        }

        const mine = ++asked.current;

        void api<Page>("GET", `${which}&limit=${limit}`).then(
            (p) => {
                if (mine === asked.current) {
                    setGot({ ...p, of: which });
                    setProblem("");
                }
            },
            (e: Error) => {
                if (mine === asked.current) {
                    setProblem(e.message);
                }
            }
        );
    }, [which, limit, can[of]]);

    useEffect(load, [load, stamp]);

    useEffect(() => {
        const more = () => setLimit((n) => (page?.more && items.length >= n - STEP / 2 ? n + STEP : n));
        const gone = () => load();

        window.addEventListener(NEAR, more);
        window.addEventListener(GONE, gone);
        window.addEventListener("focus", gone);

        const watch = new IntersectionObserver(
            (seen) => {
                if (seen.some((s) => s.isIntersecting)) {
                    more();
                }
            },
            { rootMargin: "800px" }
        );

        if (end.current) {
            watch.observe(end.current);
        }

        return () => {
            window.removeEventListener(NEAR, more);
            window.removeEventListener(GONE, gone);
            window.removeEventListener("focus", gone);
            watch.disconnect();
        };
    }, [page, items, load]);

    const pick = (to: Of) => {
        setWanted(to);
        setLimit(STEP);
        openWith(to);
    };

    const menu = (i: GalleryItem): MenuItem[] => [
        { label: "Open large", icon: "expand", onSelect: () => showPictures({ items, at: i.url }) },
        ...(i.chat
            ? [
                  {
                      label: i.message ? "Go to the reply" : "Go to its chat",
                      icon: "chats" as const,
                      onSelect: () => onChat(i.chat!.id, i.message ?? undefined)
                  }
              ]
            : []),
        ...(i.item
            ? [{ label: "Show in the Library", icon: "book" as const, onSelect: () => onLibrary(i.item!) }]
            : []),
        {
            label: "Save the picture",
            icon: "save",
            onSelect: () => {
                const a = document.createElement("a");

                a.href = i.url;
                a.download = `${i.name.replace(/\.\w+$/, "")}.${i.url.split(".").pop()}`;
                a.click();
            }
        }
    ];

    return (
        <div className="stage gallery" style={{ "--tall": `${tall}px` } as React.CSSProperties}>
            <header>
                {onChats && <IconButton icon="sidebar" size={18} label="Show chats" onClick={onChats} />}
                <h2>Pictures{page && <small>{page.all.toLocaleString()}</small>}</h2>
                <Slant
                    label="Of which pictures"
                    options={{ chat: "This chat", workspace: "Workspace", library: "Library" }}
                    value={of}
                    off={(Object.keys(can) as Of[]).filter((k) => !can[k])}
                    onChange={pick}
                />
                <input
                    type="search"
                    aria-label="Search the pictures"
                    placeholder={phone ? "Search" : "Search names, prompts and settings"}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                />
                {of !== "chat" && (
                    <Choice
                        label="Sorted into"
                        options={
                            { day: "Day", chat: "Chat", ...(of === "library" ? { folder: "Folder" } : {}) } as Record<
                                By,
                                string
                            >
                        }
                        value={groups}
                        onChange={(to) => {
                            setBy(to);
                            localStorage.setItem(BY, to);
                        }}
                    />
                )}
                <input
                    type="range"
                    className="tile-size"
                    aria-label="Size of the pictures"
                    data-hint="Size of the pictures"
                    min={phone ? 80 : 120}
                    max={phone ? 320 : 480}
                    step={10}
                    style={
                        {
                            "--done": `${((tall - (phone ? 80 : 120)) / (phone ? 240 : 360)) * 100}%`
                        } as React.CSSProperties
                    }
                    value={tall}
                    onChange={(e) => {
                        setSize(e.target.valueAsNumber);
                        localStorage.setItem(SIZE, e.target.value);
                    }}
                />
                <IconButton icon="close" label="Back to the chat" onClick={onClose} />
            </header>
            <div className="gallery-body">
                {problem && (
                    <p className="outcome error" role="alert">
                        {problem}{" "}
                        <button type="button" className="link" onClick={load}>
                            Try again
                        </button>
                    </p>
                )}
                {sorted.map((g) => (
                    <section key={g.key} aria-label={g.title}>
                        {of !== "chat" || groups === "day" ? (
                            <h3>
                                {g.title}
                                <small>{g.items.length.toLocaleString()}</small>
                            </h3>
                        ) : null}
                        <div className="tiles">
                            {g.items.map((i) => (
                                <button
                                    key={`${i.url} ${i.extra ?? i.item}`}
                                    type="button"
                                    title={i.name}
                                    aria-label={`Open ${i.name}`}
                                    className={i.partial ? "unfinished" : undefined}
                                    style={{
                                        flexGrow: i.w / i.h,
                                        flexBasis: `calc(var(--tall) * ${i.w / i.h})`,
                                        maxWidth: `min(100%, calc(var(--tall) * ${(i.w / i.h) * 1.7}))`,
                                        aspectRatio: `${i.w} / ${i.h}`
                                    }}
                                    onClick={() => showPictures({ items, at: i.url })}
                                    onContextMenu={(e) => openMenu(e, menu(i))}
                                >
                                    <img src={small(i.url)} alt="" loading="lazy" decoding="async" draggable={false} />
                                </button>
                            ))}
                        </div>
                    </section>
                ))}
                {!page && !problem && <p className="hint">Loading…</p>}
                {page && !items.length && (
                    <p className="empty">
                        <Icon name="picture" size={28} />
                        {words
                            ? `No picture has “${words}”.`
                            : of === "library"
                              ? "No pictures in the Library yet. Those you attach and those that are made are kept there."
                              : "Nothing yet. Pictures that are made from a reply are collected here."}
                    </p>
                )}
                <div ref={end} className="gallery-end">
                    {page?.more && "Loading more…"}
                </div>
            </div>
        </div>
    );
}
