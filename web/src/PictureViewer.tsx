import { compress, fileBehind, weight, type FileBehind } from "./compress";
import { copyPicture, copyText } from "./clipboard";
import { useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import { DONE, useProgress, type Done } from "./Extras";
import { Icon } from "./icons";
import { ATTACH } from "./LibraryView";
import { localPath } from "./localImages";
import { byUrl, PictureToolsContext, type Made, type Use } from "./tags";
import { fileOf } from "./sealed";
import { picturesOf } from "./tips";
import type { Attachment } from "./types";
import { Confirm, IconButton, useMedia } from "./ui";
import { GONE, NEAR, SHOW, small, swiped, type GalleryItem, type Show } from "./gallery";
import { PictureInfo, SMALL_SCREEN, type Told } from "./PictureInfo";
import { upload } from "./upload";

interface Shown {
    src: string;
    alt: string;
    /** Still being made: the message and the extra. */
    live?: [string, string];
    /** Stays when a preview becomes the finished picture. */
    key?: string;
    /** Why there is no finished one. */
    note?: string;
    /** From the page of all pictures, which knows more. */
    item?: GalleryItem;
}

/** What can be done with a picture of that page. */
export interface Acts {
    chat: (id: string, message?: string) => void;
    library: (id: string) => void;
    remove: (item: GalleryItem) => Promise<unknown>;
    edit?: (chat: string, url: string, message?: string) => void;
}

const INFO = "picture-info";
const SLIDE = 170;

const keyOf = (s: Shown) => s.key ?? s.src;

/** What an image on the page stands for. A preview goes on changing. */
function shownIn(img: HTMLImageElement): Shown {
    const live = img.dataset.live?.split(" ") as [string, string] | undefined;

    return { src: img.src, alt: img.alt, ...(live && { live, key: `live ${live[1]}` }) };
}

/** The one a picture is compared with. It stays while the other side goes through the rest. */
interface Beside {
    shown: Shown;
    left: boolean;
    w?: number;
    h?: number;
}

const GAP = 14;

/** What two pictures were not made with alike, as what the first has. */
const differs = (one?: Made, other?: Made) =>
    one?.data && other?.data
        ? Object.keys(one.data)
              .filter((key) => key !== "Took" && String(one.data![key]) !== String(other.data![key] ?? ""))
              .slice(0, 4)
              .map((key) => `${key} ${String(one.data![key]).slice(0, 40)}`)
        : [];

interface View {
    k: number;
    x: number;
    y: number;
}

/** Pictures of replies, attachments, tool results and the Library. Not those that are a link or part of another button. */
const WHERE = ".openui-block img, .message .markdown img, .picture img, img[data-live]";
const SMALLEST = 48; // Below that it is an icon.

function pictureAt(target: EventTarget | null): HTMLImageElement | null {
    if (!(target instanceof Element)) {
        return null;
    }

    const el = target.matches("button.picture") ? target.querySelector("img") : target;

    if (!(el instanceof HTMLImageElement) || !el.matches(WHERE) || el.closest("a[href], button:not(.picture)")) {
        return null;
    }

    return el.complete && (el.naturalWidth >= SMALLEST || el.dataset.live) ? el : null;
}

const nameOf = ({ src, alt }: Shown) =>
    (localPath(src) ?? "").split(/[\\/]/).pop() ||
    (/\.(png|jpe?g|webp|gif|avif|bmp|svg)$/i.test(alt)
        ? alt
        : `${
              alt
                  .replace(/[^\p{L}\p{N} _-]+/gu, "")
                  .trim()
                  .slice(0, 60) || "Picture"
          }.png`);

/** Opens any picture of a chat over the whole window, with the others of the same message beside it. */
export function PictureViewer({
    own,
    acts,
    attachable,
    onLeave,
    onAsk,
    onEdit,
    onUse,
    made = [],
    blind,
    onError
}: {
    /** Not on a shared page: it can be compressed. */
    own?: boolean;
    acts?: Acts;
    /** There is a message box to put it in. */
    attachable?: boolean;
    /** Brings the chat back before something goes there. */
    onLeave?: () => void;
    /** Into the message box: the picture, or only its id. */
    onUse?: (use: Use) => void;
    /** What was made in this chat, to compare a changed picture with the one before. */
    made?: Made[];
    /** Opens it to change it, by its id. */
    onEdit?: (tag: string) => void;
    /** Missing where the user may not write. */
    onAsk?: (text: string, files: Attachment[], context?: string) => Promise<boolean>;
    blind: boolean;
    onError: (text: string) => void;
}) {
    const [open, setOpen] = useState<{
        all: Shown[];
        at: number;
        mine: boolean;
        /** From the page of all pictures. */
        page?: boolean;
    } | null>(null);

    useEffect(() => {
        const show = (e: Event) => {
            const { items, at } = (e as CustomEvent<Show>).detail;

            const all = [
                ...new Map(
                    items.map((i): [string, Shown] => [
                        i.url,
                        { src: new URL(i.url, location.href).href, alt: i.name, item: i }
                    ])
                ).values()
            ];

            // More of them, while one is open: that one stays.
            setOpen((o) =>
                at
                    ? {
                          all,
                          at: Math.max(
                              0,
                              all.findIndex((s) => s.item!.url === at)
                          ),
                          mine: false,
                          page: true
                      }
                    : !o?.page
                      ? o
                      : ((i) => (i < 0 ? o : { ...o, all, at: i }))(all.findIndex((s) => s.src === o.all[o.at].src))
            );
        };

        window.addEventListener(SHOW, show);
        return () => window.removeEventListener(SHOW, show);
    }, []);

    useEffect(() => {
        if (open?.page && open.at > open.all.length - 12) {
            window.dispatchEvent(new Event(NEAR));
        }
    }, [open?.page, open?.at, open?.all.length]);

    useEffect(() => {
        const show = (e: MouseEvent | KeyboardEvent) => {
            if (
                e instanceof KeyboardEvent &&
                (!(e.target instanceof HTMLImageElement) || (e.key !== "Enter" && e.key !== " "))
            ) {
                return;
            }

            if (e instanceof MouseEvent && (e.button || e.ctrlKey || e.metaKey || e.shiftKey)) {
                return;
            }

            const el = pictureAt(e.target);

            if (!el) {
                return;
            }

            e.preventDefault();
            e.stopPropagation(); // The gallery of the visual replies has a window of its own.

            const around =
                el.closest("article.message, .made-all, .openui-block, .attachments, .file-list") ?? el.parentElement!;

            const all: Shown[] = picturesOf(el).map((src) => ({ src: new URL(src, location.href).href, alt: el.alt })); // Of a reference, all it stands for.

            if (!all.length) {
                for (const img of around.querySelectorAll<HTMLImageElement>(WHERE)) {
                    if (
                        (pictureAt(img) || (!img.complete && img.loading === "lazy")) &&
                        !all.some((s) => keyOf(s) === keyOf(shownIn(img)))
                    ) {
                        all.push(shownIn(img));
                    }
                }
            }

            setOpen({
                all,
                at: Math.max(
                    0,
                    all.findIndex((s) => keyOf(s) === keyOf(shownIn(el)))
                ),
                mine: !!el.closest(".composer")
            });
        };

        document.addEventListener("click", show, true);
        document.addEventListener("keydown", show, true);

        return () => {
            document.removeEventListener("click", show, true);
            document.removeEventListener("keydown", show, true);
        };
    }, []);

    const live = open?.all[open.at]?.live;
    const progress = useProgress(live?.[0], live?.[1]);
    const id = live?.[1];

    useEffect(() => {
        const src = progress?.picture;

        if (id && src?.startsWith("data:image/")) {
            setOpen((o) => o && { ...o, all: o.all.map((s) => (s.live?.[1] === id ? { ...s, src } : s)) });
        }
    }, [progress?.picture]);

    useEffect(() => {
        const done = (e: Event) => {
            const { id, images, alt, note } = (e as CustomEvent<Done>).detail;

            setOpen((o) => {
                const i = o ? o.all.findIndex((s) => s.live?.[1] === id) : -1;

                if (!o || i < 0) {
                    return o;
                }

                const now = o.all[i];

                const made = images.map((src, n): Shown => ({
                    src: new URL(src, location.href).href,
                    alt,
                    note,
                    ...(n ? {} : { key: now.key })
                }));

                const all = o.all.toSpliced(
                    i,
                    1,
                    ...(made.length ? made : [{ src: now.src, alt: now.alt, key: now.key, note }])
                );

                return { ...o, all, at: o.at > i ? o.at + all.length - o.all.length : o.at };
            });
        };

        window.addEventListener(DONE, done);
        return () => window.removeEventListener(DONE, done);
    }, []);

    const gone = (src: string) =>
        setOpen((o) => {
            if (!o) {
                return o;
            }

            const all = o.all.filter((s) => s.src !== src);

            return all.length ? { ...o, all, at: Math.min(o.at, all.length - 1) } : null;
        });

    return (
        open && (
            <Spotlight
                {...open}
                own={own}
                acts={open.page ? acts : undefined}
                attachable={attachable && !open.mine}
                onLeave={onLeave}
                onGone={gone}
                made={made}
                onEdit={open.mine ? undefined : onEdit}
                onUse={open.mine ? undefined : onUse}
                progress={progress}
                onAsk={open.mine ? undefined : onAsk}
                blind={blind}
                onError={onError}
                onAt={(at) => setOpen({ ...open, at })}
                onClose={() => setOpen(null)}
            />
        )
    );
}

function Spotlight({
    own,
    acts,
    attachable,
    onLeave,
    onGone,
    page,
    all,
    at,
    progress,
    made,
    blind,
    onAsk,
    onEdit,
    onUse,
    onAt,
    onClose,
    onError
}: {
    own?: boolean;
    acts?: Acts;
    attachable?: boolean;
    onLeave?: () => void;
    onGone: (src: string) => void;
    page?: boolean;
    made: Made[];
    onEdit?: (tag: string) => void;
    onUse?: (use: Use) => void;
    all: Shown[];
    at: number;
    progress: ReturnType<typeof useProgress>;
    blind: boolean;
    onAsk?: (text: string, files: Attachment[], context?: string) => Promise<boolean>;
    onAt: (at: number) => void;
    onClose: () => void;
    onError: (text: string) => void;
}) {
    const tools = useContext(PictureToolsContext);
    const now = all[at];

    const dialog = useRef<HTMLDialogElement>(null);
    const stage = useRef<HTMLDivElement>(null);
    const field = useRef<HTMLTextAreaElement>(null);

    const [size, setSize] = useState<{ key: string; w: number; h: number } | null>(null);
    const [fill, setFill] = useState<boolean | null>(null); // Until it is set, only what began as a preview is made larger than it is.
    const [whole, setRoom] = useState({ w: 0, h: 0 });
    const [beside, setBeside] = useState<Beside | null>(null);
    const [view, setView] = useState<View | null>(null); // Null fits it into the window.
    const [asking, setAsking] = useState(false);
    const [old, setOld] = useState(false); // The picture it was made from, while a button is held.

    // Next to each other, or one above the other where it is narrow. Each has half.
    const rows = whole.w < whole.h * 0.9;

    const room = !beside
        ? whole
        : rows
          ? { w: whole.w, h: (whole.h - GAP) / 2 }
          : { w: (whole.w - GAP) / 2, h: whole.h };

    const found = now.live ? undefined : byUrl(made, now.src);
    const was = found?.made.from?.[0]?.url;

    const [text, setText] = useState("");
    const [busy, setBusy] = useState(false);
    const [said, setSaid] = useState("");

    const [fetched, setFetched] = useState<(FileBehind & { src: string; made?: Told | null }) | null>(null);
    const behind = fetched?.src === now.src ? fetched : null;

    const [pressing, setPressing] = useState(false);

    const narrow = useMedia(SMALL_SCREEN);

    const [info, setInfo] = useState(() => {
        const was = localStorage.getItem(INFO);

        return was ? was === "on" : !matchMedia(SMALL_SCREEN).matches;
    });

    const [more, setMore] = useState(false);
    const [bare, setBare] = useState(false);
    const [asked, setAsked] = useState(false); // `bare`: only the picture, after a tap.

    const [drag, setDrag] = useState<{
        x: number;
        y: number;
        /** Let go: it moves on by itself. */
        go?: boolean;
    } | null>(null);

    const began = useRef({ x: 0, y: 0, at: 0 });
    const tapped = useRef(0);
    const sides = useRef(new Map<number, HTMLImageElement>());

    const leave = (work: () => void) => {
        onClose();
        onLeave?.();
        work();
    };

    const fingers = useRef(new Map<number, { x: number; y: number }>());
    const moved = useRef(false);

    useEffect(() => {
        const el = dialog.current!;

        el.showModal();
        return () => el.close();
    }, []);

    useLayoutEffect(() => {
        const el = stage.current!;
        const look = () => setRoom({ w: el.clientWidth, h: el.clientHeight });
        const watch = new ResizeObserver(look);

        look();
        watch.observe(el);
        return () => watch.disconnect();
    }, []);

    useEffect(() => {
        if (!beside) {
            setView(null);
        }

        setSaid("");
        setOld(false);
        setDrag(null);
    }, [at]);

    // Those beside it, so that the next one is there when it is wanted.
    useEffect(() => {
        if (all.length > 1 && !now.live && size) {
            for (const by of [1, -1]) {
                new Image().src = all[(at + by + all.length) % all.length].src;
            }
        }
    }, [now.src, size?.key]);

    useEffect(() => () => clearTimeout(tapped.current), []);

    // What had the focus can be gone with the last picture, and the keys would do nothing.
    useEffect(() => {
        if (document.activeElement === document.body) {
            dialog.current?.focus();
        }
    });

    useEffect(() => {
        let late = false;

        if (own && !now.live) {
            void fileBehind(now.src).then(
                (f) => {
                    if (!late) {
                        setFetched(f && { ...f, src: now.src });
                    }
                },
                () => {}
            );
        }

        return () => {
            late = true;
        };
    }, [now.src, now.live, own]);

    useEffect(() => {
        if (asking) {
            field.current?.focus();
        }
    }, [asking]);

    useEffect(() => {
        if (!said) {
            return;
        }

        const timer = setTimeout(() => setSaid(""), 2500);

        return () => clearTimeout(timer);
    }, [said]);

    const measured = size?.key === keyOf(now) ? size : null;
    const known = measured ?? (now.item ? { key: keyOf(now), w: now.item.w, h: now.item.h } : null);
    const fills = fill ?? !!(now.key || beside);

    const most = known ? Math.min(room.w / known.w, room.h / known.h) : 1;
    const fit = fills ? most : Math.min(1, most);

    const loaded = (img: HTMLImageElement) => {
        const w = img.naturalWidth || 800;
        const h = img.naturalHeight || 600;

        if (size && size.w !== w && (measured || beside)) {
            setView((v) => v && { ...v, k: (v.k * size.w) / w });
        } // The finished one is larger than its preview, and stays as large on the screen.

        setSize({ key: keyOf(now), w, h });
    };

    const { k, x, y } = view ?? { k: fit, x: 0, y: 0 };

    /** Goes to a size and keeps what is at the point where it is. The point counts from the middle. */
    const zoom = (to: number, px = 0, py = 0) => {
        if (!known) {
            return;
        }

        const next = Math.min(Math.max(to, fit), Math.max(8, fit * 4));

        setView(
            next <= fit * 1.001
                ? null
                : within({ k: next, x: px - (px - x) * (next / k), y: py - (py - y) * (next / k) })
        );
    };

    const within = (v: View): View => {
        const most = (full: number, free: number) => Math.max(0, (full * v.k - free) / 2);

        const mx = most(known!.w, room.w);
        const my = most(known!.h, room.h);

        return { k: v.k, x: Math.min(mx, Math.max(-mx, v.x)), y: Math.min(my, Math.max(-my, v.y)) };
    };

    const zoomRef = useRef(zoom);

    zoomRef.current = zoom;
    const kRef = useRef(k);

    kRef.current = k;

    const point = (e: { clientX: number; clientY: number }) => {
        const box = stage.current!.getBoundingClientRect();

        const inside = (at: number, half: number, two: boolean) =>
            (two && at > half + GAP / 2 ? at - half - GAP : at) - half / 2;

        return [
            inside(e.clientX - box.left, room.w, !!beside && !rows),
            inside(e.clientY - box.top, room.h, !!beside && rows)
        ] as const;
    };

    const pointRef = useRef(point);

    pointRef.current = point;

    useEffect(() => {
        // Not passive, so that the page behind does not scroll or zoom.
        const el = stage.current!;

        const wheel = (e: WheelEvent) => {
            e.preventDefault();
            zoomRef.current(kRef.current * Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0016)), ...pointRef.current(e));
        };

        el.addEventListener("wheel", wheel, { passive: false });
        return () => el.removeEventListener("wheel", wheel);
    }, []);

    const move = (e: React.PointerEvent) => {
        const old = fingers.current.get(e.pointerId);

        if (!old) {
            return;
        }

        const others = [...fingers.current].filter(([id]) => id !== e.pointerId).map(([, p]) => p);

        if (!moved.current && Math.hypot(e.clientX - old.x, e.clientY - old.y) < (e.pointerType === "mouse" ? 4 : 9)) {
            return;
        }

        moved.current = true;
        fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });

        if (others.length) {
            setDrag(null);
            const gap = (p: { x: number; y: number }) => Math.hypot(p.x - others[0].x, p.y - others[0].y) || 1;

            zoom(
                k * (gap({ x: e.clientX, y: e.clientY }) / gap(old)),
                ...point({ clientX: (e.clientX + others[0].x) / 2, clientY: (e.clientY + others[0].y) / 2 })
            );
        } else if (!view && !beside && e.pointerType !== "mouse") {
            const x = e.clientX - began.current.x;
            const y = e.clientY - began.current.y;
            const across = drag && (drag.x || drag.y) ? !!drag.x : Math.abs(x) > Math.abs(y);

            setDrag(across ? { x: all.length > 1 ? x : x / 4, y: 0 } : { x: 0, y: Math.max(0, y) }); // One way or the other, as it began.
        } else if (view && known) {
            setView(within({ k, x: x + e.clientX - old.x, y: y + e.clientY - old.y }));
        }
    };

    const lift = (e: React.PointerEvent) => {
        const here = fingers.current.delete(e.pointerId);

        if (here && drag && !fingers.current.size) {
            const to = swiped(drag.x, drag.y, performance.now() - began.current.at, room.w);

            if (to === "close") {
                return onClose();
            }

            return slide(to && all.length > 1 ? (to === "next" ? 1 : -1) : 0);
        }

        if (!here || moved.current || fingers.current.size) {
            return;
        }

        if (e.pointerType === "touch") {
            // Once shows only the picture, twice makes it large.
            const again = tapped.current;

            clearTimeout(again);

            tapped.current = again
                ? 0
                : window.setTimeout(() => {
                      tapped.current = 0;
                      setBare((b) => !b);
                  }, 260);

            if (!again || beside) {
                return;
            }
        } else if (!(e.target instanceof HTMLImageElement)) {
            return beside ? undefined : onClose();
        }

        if (view) {
            setView(null);
        } else {
            zoom(fit < 1 ? 1 : fit * 2, ...point(e));
        }
    };

    const real = () => {
        if (fit > 1) {
            setFill(false);
            setView(null);
        } else {
            zoom(1);
        }
    };

    const scale = () => {
        if (most > 1) {
            setFill(!fills);
            setView(null);
        }
    };

    const other = beside && (all.find((s) => keyOf(s) === keyOf(beside.shown)) ?? beside.shown);
    const there = other ? all.findIndex((s) => keyOf(s) === keyOf(other)) : -1;

    const step = (by: number) => {
        if (all.length < 2) {
            return;
        }

        const next = (at + by + all.length) % all.length;

        onAt(next === there ? (next + by + all.length) % all.length : next);
    };

    /** Moves to the one at that side, or back to its place. */
    const slide = (by: number) => {
        setDrag({ x: -by * (room.w + GAP), y: 0, go: true });

        setTimeout(
            () => {
                setDrag(null);

                if (!by) {
                    return;
                }

                const next = all[(at + by + all.length) % all.length];
                const img = sides.current.get(by);

                if (img?.naturalWidth && !next.live) {
                    setSize({ key: keyOf(next), w: img.naturalWidth, h: img.naturalHeight });
                } // It is there already, so nothing flickers.

                step(by);
            },
            matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : SLIDE
        );
    };

    const compare = () => {
        setView(null);

        if (beside) {
            return setBeside(null);
        }

        if (was) {
            return setBeside({ shown: { src: new URL(was, location.href).href, alt: "Before" }, left: true });
        }

        setBeside({ shown: now, left: true });
        onAt((at + 1) % all.length);
    };

    /** The other side is the one that changes from now on. */
    const swap = () => {
        if (beside && there >= 0) {
            setBeside({ shown: now, left: !beside.left });
            onAt(there);
        }
    };

    const pick = (i: number) => (i === there ? swap() : onAt(i));

    // Both as large as they fit in their half, and zoomed and moved alike.
    const otherFit = beside?.w ? Math.min(room.w / beside.w, room.h / beside.h!) : 0;
    const otherK = known ? (otherFit * k) / most : 0;

    const otherView =
        beside?.w && known
            ? {
                  width: beside.w * otherK,
                  height: beside.h! * otherK,
                  transform: `translate(${(x * beside.w * otherK) / (known.w * k)}px, ${(y * beside.h! * otherK) / (known.h * k)}px)`
              }
            : { visibility: "hidden" as const };

    const otherMade = other ? byUrl(made, other.src)?.made : undefined;

    // Their names begin alike when one card made them. What differs is enough then.
    const names = other ? [other.alt, now.alt] : [];

    const shared =
        names.length && names[0] !== names[1]
            ? names[0].split(", ").findIndex((part, n) => part !== names[1].split(", ")[n])
            : 0;

    const caption = (s: Shown, i: number, mine: Made | undefined, against: Made | undefined, chosen: boolean) => {
        const more = differs(mine, against);
        const name = `${i >= 0 ? `${i + 1}. ` : ""}${s.alt.split(", ").slice(Math.max(0, shared)).join(", ") || s.alt || "Picture"}`;

        return (
            <button
                type="button"
                className="side-name"
                aria-pressed={chosen}
                disabled={i < 0}
                title={
                    i < 0
                        ? undefined
                        : `${s.alt}\n${chosen ? "The arrow keys and the small pictures change this side" : "Change this side"}`
                }
                onClick={() => {
                    if (!chosen) {
                        swap();
                    }
                }}
            >
                <b>{name}</b>
                {more.length > 0 && <small>{more.join(" · ")}</small>}
            </button>
        );
    };

    const file = async () => {
        const blob = await fileOf(now.src).catch(() => {
            throw new Error("The picture could not be fetched from where it is.");
        });

        return upload(new File([blob], nameOf(now), { type: blob.type || "image/png" }));
    };

    const path = localPath(now.src);

    const attach = async (send: boolean) => {
        if (busy || (send && !text.trim())) {
            return;
        }

        setBusy(true);

        try {
            const part = await file();

            if (!send) {
                return leave(() => window.dispatchEvent(new CustomEvent(ATTACH, { detail: part })));
            }

            if (!(await onAsk!(text.trim(), [part], path ? `The attached picture is this file: ${path}` : undefined))) {
                return setBusy(false);
            }

            onClose();
        } catch (error) {
            setBusy(false);
            onError((error as Error).message);
            setSaid((error as Error).message);
        }
    };

    const press = async () => {
        const src = now.src;

        setPressing(true);

        try {
            const { before, ...after } = await compress(src);

            setFetched({ ...after, src });
            setSaid(`${weight(before)} is now ${weight(after.size)}`);
        } catch (error) {
            setSaid((error as Error).message);
        }

        setPressing(false);
    };

    const saveAs = behind?.compressed ? nameOf(now).replace(/\.png$/i, ".jpg") : nameOf(now);

    const copy = async () => {
        try {
            // The clipboard takes PNG only.
            const png = createImageBitmap(await fileOf(now.src)).then((bitmap) => {
                const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);

                canvas.getContext("2d")!.drawImage(bitmap, 0, 0);
                return canvas.convertToBlob({ type: "image/png" });
            });

            await copyPicture(png);
            setSaid("Picture copied");
        } catch {
            setSaid("The picture could not be copied");
        }
    };

    const { item } = now;
    const from = item?.chat;

    const main = (
        <>
            {onAsk && (
                <button
                    type="button"
                    className="follow"
                    aria-pressed={asking}
                    disabled={!!now.live}
                    title={now.live ? "Once the picture is finished" : "Ask or say something about this picture (F)"}
                    onClick={() => {
                        setBare(false);
                        setAsking(!asking);
                    }}
                >
                    <Icon name="compose" size={16} />
                    <span>Follow up</span>
                </button>
            )}
            {found && onEdit && !found.made.partial && (
                <IconButton icon="edit" label="Edit this picture" onClick={() => leave(() => onEdit(found.tag))} />
            )}
            {found &&
                onEdit &&
                tools({ ...found.made, tag: found.tag }).map((t) => (
                    <IconButton
                        key={t.id}
                        icon={t.icon}
                        label={`${t.label}${t.hint ? `\n${t.hint}` : ""}`}
                        aria-label={t.label}
                        onClick={() => leave(t.run)}
                    />
                ))}
            {!(found && onEdit) && acts?.edit && item && from && !item.partial && (
                <IconButton
                    icon="edit"
                    label="Edit this picture"
                    onClick={() => leave(() => acts.edit!(from.id, item.url, item.message ?? undefined))}
                />
            )}
            {found &&
                onUse &&
                (["image", "reference"] as const)
                    .filter((as) => as === "reference" || !found.tag.startsWith("img:"))
                    .map((as) => (
                        <IconButton
                            key={as}
                            icon={as === "image" ? "clip" : "hash"}
                            label={as === "image" ? "Attach to your message" : `Name it in your message\n#${found.tag}`}
                            aria-label={as === "image" ? "Attach to your message" : "Name it in your message"}
                            onClick={() =>
                                leave(() =>
                                    onUse({ message: found.made.message, extra: found.made.extra, tag: found.tag, as })
                                )
                            }
                        />
                    ))}
            {!(found && onUse) && attachable && !now.live && (
                <IconButton
                    icon="clip"
                    label="Attach to your message"
                    disabled={busy}
                    onClick={() => void attach(false)}
                />
            )}
            {!now.live && (
                <a
                    className="icon-button"
                    href={now.src}
                    download={saveAs}
                    aria-label="Save the picture"
                    title="Save the picture"
                >
                    <Icon name="save" />
                </a>
            )}
        </>
    );

    const others = (
        <>
            {(was || all.length > 1) && (
                <IconButton
                    icon="beside"
                    aria-pressed={!!beside}
                    label={
                        beside
                            ? "Only one picture (B)"
                            : was
                              ? "Side by side with the picture it was made from (B)"
                              : "Side by side with another (B)"
                    }
                    aria-label="Side by side"
                    onClick={compare}
                />
            )}
            {was && !beside && (
                <button
                    type="button"
                    className="compare"
                    title="Hold it, or the key C, to see the picture it was made from"
                    aria-pressed={old}
                    onPointerDown={() => setOld(true)}
                    onPointerUp={() => setOld(false)}
                    onPointerLeave={() => setOld(false)}
                    onPointerCancel={() => setOld(false)}
                    onKeyDown={(e) => {
                        if (e.key === " " || e.key === "Enter") {
                            e.preventDefault();
                            setOld(true);
                        }
                    }}
                    onKeyUp={() => setOld(false)}
                    onContextMenu={(e) => e.preventDefault()}
                >
                    {old ? "Before" : "Hold to compare"}
                </button>
            )}
            {known && most > 1 && (
                <IconButton
                    icon="expand"
                    aria-pressed={fills}
                    label={fills ? "Show at its real size (S)" : "Scale to the screen (S)"}
                    onClick={scale}
                />
            )}
            <button
                type="button"
                className="zoom"
                title={view ? "Fit into the window (0)" : "Show at its real size (1)"}
                disabled={!known || (!view && fit === 1)}
                onClick={() => (view ? setView(null) : real())}
            >
                {Math.round(k * 100)}%
            </button>
            {path && (
                <IconButton
                    icon="link"
                    label="Copy the path"
                    onClick={() => void copyText(path).then(() => setSaid("Path copied"))}
                />
            )}
            {behind?.may && (
                <IconButton
                    icon="shrink"
                    label="Compress as a JPG, with its prompt kept"
                    aria-label="Compress"
                    disabled={pressing}
                    onClick={() => void press()}
                />
            )}
            {!now.live && <IconButton icon="copy" label="Copy the picture" onClick={() => void copy()} />}
            {acts && from && (
                <IconButton
                    icon="chats"
                    label={`Go to ${item!.message ? "the reply in" : "its chat:"} ${from.title || "New chat"}`}
                    aria-label="Go to its chat"
                    onClick={() => {
                        onClose();
                        acts.chat(from.id, item!.message ?? undefined);
                    }}
                />
            )}
            {acts && item?.item && (
                <IconButton
                    icon="book"
                    label="Show in the Library"
                    onClick={() => {
                        onClose();
                        acts.library(item.item!);
                    }}
                />
            )}
            {acts && item && <IconButton icon="trash" label="Delete the picture" onClick={() => setAsked(true)} />}
        </>
    );

    return (
        <dialog
            ref={dialog}
            tabIndex={-1}
            className={`spotlight ${bare ? "bare" : ""} ${drag?.y ? "falling" : ""}`}
            aria-label={now.alt || "Picture"}
            onCancel={(e) => {
                e.preventDefault();

                if (asking) {
                    setAsking(false);
                } else {
                    onClose();
                }
            }}
            onKeyDown={(e) => {
                if ((e.target as Element).closest("dialog") !== dialog.current) {
                    return;
                } // The question whether to delete it.

                const typing = e.target instanceof HTMLTextAreaElement;

                if (e.key === "Escape" || !typing) {
                    e.stopPropagation();
                } // Nothing behind it is meant.

                if (typing || e.ctrlKey || e.metaKey || e.altKey) {
                    return;
                }

                const run = {
                    ArrowLeft: () => step(-1),
                    ArrowRight: () => step(1),
                    "+": () => zoom(k * 1.4),
                    "=": () => zoom(k * 1.4),
                    "-": () => zoom(k / 1.4),
                    "0": () => setView(null),
                    "1": () => real(),
                    s: () => scale(),
                    f: () => onAsk && !now.live && setAsking(true),
                    i: () => own && setInfo(!info),
                    c: () => was && !beside && setOld(true),
                    b: () => (was || all.length > 1) && compare()
                }[e.key];

                if (run) {
                    e.preventDefault();
                    run();
                }
            }}
            onKeyUp={(e) => {
                if (e.key === "c") {
                    setOld(false);
                }
            }}
        >
            <header>
                <div>
                    <b>{now.alt || nameOf(now)}</b>
                    <small title={path ?? undefined}>
                        {[
                            all.length > 1 && `${at + 1} of ${all.length}`,
                            known && `${known.w} × ${known.h}`,
                            behind && `${weight(behind.size)}${behind.compressed ? ", compressed" : ""}`,
                            path && nameOf(now),
                            now.live && (progress?.note || "Being made"),
                            now.note
                        ]
                            .filter(Boolean)
                            .join(" · ")}
                    </small>
                </div>
                <span role="status">{said}</span>
                {!narrow && (
                    <>
                        {others}
                        {main}
                    </>
                )}
                {own && (
                    <IconButton
                        icon="info"
                        aria-pressed={info}
                        label={info ? "Hide what is known about it (I)" : "How it was made, and more (I)"}
                        aria-label="About this picture"
                        onClick={() => {
                            setInfo(!info);
                            localStorage.setItem(INFO, info ? "off" : "on");
                        }}
                    />
                )}
                <IconButton icon="close" label="Close (Esc)" autoFocus onClick={onClose} />
            </header>
            {now.live && (
                <progress
                    className="so-far"
                    {...(typeof progress?.share === "number" ? { value: progress.share } : {})}
                    aria-label="How far the picture is"
                />
            )}
            <div
                ref={stage}
                className={`stage-of-one ${view ? "large" : ""} ${beside ? `two ${rows ? "rows" : ""}` : ""}`}
                onPointerDown={(e) => {
                    if (e.button) {
                        return;
                    }

                    if (!fingers.current.size) {
                        moved.current = false;
                        began.current = { x: e.clientX, y: e.clientY, at: performance.now() };
                    }

                    fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
                }}
                onPointerMove={move}
                onPointerUp={lift}
                onPointerCancel={(e) => {
                    fingers.current.delete(e.pointerId);
                    setDrag(null);
                }}
                onPointerLeave={(e) => fingers.current.delete(e.pointerId)}
            >
                {other && (
                    <div className="half" style={{ order: beside!.left ? 0 : 2 }}>
                        <img
                            key={keyOf(other)}
                            src={other.src}
                            alt={other.alt}
                            draggable={false}
                            style={otherView}
                            onLoad={(e) => {
                                const { naturalWidth: w, naturalHeight: h } = e.currentTarget;

                                setBeside((b) => b && { ...b, w: w || 800, h: h || 600 });
                            }}
                        />
                        {caption(other, there, otherMade, found?.made, false)}
                    </div>
                )}
                <div className="half" style={{ order: 1 }}>
                    <img
                        key={keyOf(now)}
                        src={now.src}
                        alt={now.alt}
                        draggable={false}
                        decoding={measured ? "sync" : "auto"}
                        onLoad={(e) => loaded(e.currentTarget)}
                        className={drag?.go ? "sliding" : undefined}
                        style={
                            known
                                ? {
                                      width: known.w * k,
                                      height: known.h * k,
                                      transform: `translate(${x + (drag?.x ?? 0)}px, ${y + (drag?.y ?? 0)}px)`,
                                      ...(item && !measured ? { backgroundImage: `url(${small(item.url)})` } : {})
                                  }
                                : { visibility: "hidden" }
                        }
                    />
                    {!!drag?.x &&
                        all.length > 1 &&
                        [-1, 1].map((by) => (
                            <img
                                key={by}
                                ref={(el) => {
                                    if (el) {
                                        sides.current.set(by, el);
                                    } else {
                                        sides.current.delete(by);
                                    }
                                }}
                                src={all[(at + by + all.length) % all.length].src}
                                alt=""
                                className={`side ${drag.go ? "sliding" : ""}`}
                                style={{ transform: `translateX(${drag.x + by * (room.w + GAP)}px)` }}
                            />
                        ))}
                    {was && known && (
                        <img
                            src={was}
                            alt="The picture it was made from"
                            className="was"
                            hidden={!old}
                            draggable={false}
                            style={{ width: known.w * k, height: known.h * k, transform: `translate(${x}px, ${y}px)` }}
                        />
                    )}
                    {beside && caption(now, at, found?.made, otherMade, true)}
                </div>
            </div>
            {all.length > 1 && !beside && (
                <>
                    <IconButton
                        icon="left"
                        size={22}
                        className="turn before"
                        label="Previous picture (←)"
                        onClick={() => step(-1)}
                    />
                    <IconButton
                        icon="right"
                        size={22}
                        className="turn after"
                        label="Next picture (→)"
                        onClick={() => step(1)}
                    />
                </>
            )}
            {own && info && (
                <PictureInfo
                    name={nameOf(now)}
                    size={known}
                    behind={behind}
                    made={found?.made}
                    told={item?.made}
                    item={item}
                    path={path}
                />
            )}
            <footer>
                {all.length > 1 && (
                    <div className="film" role="group" aria-label={page ? "Pictures" : "Pictures of this message"}>
                        {all.map((p, i) => (
                            <button
                                key={keyOf(p)}
                                type="button"
                                aria-pressed={i === at}
                                className={i === there ? "there" : undefined}
                                aria-label={`${i + 1}. ${p.alt || "Picture"}`}
                                ref={(el) => {
                                    if (i === at) {
                                        el?.scrollIntoView({ block: "nearest", inline: "nearest" });
                                    }
                                }}
                                onClick={() => pick(i)}
                            >
                                <img
                                    src={p.item ? small(p.item.url) : p.src}
                                    alt=""
                                    loading={p.item ? "lazy" : undefined}
                                />
                            </button>
                        ))}
                    </div>
                )}
                {onAsk &&
                    (asking && !now.live ? (
                        <form
                            onSubmit={(e) => {
                                e.preventDefault();
                                void attach(true);
                            }}
                        >
                            <textarea
                                ref={field}
                                rows={2}
                                value={text}
                                aria-label="Follow-up about this picture"
                                placeholder="Ask or say something about this picture"
                                onChange={(e) => setText(e.target.value)}
                                onKeyDown={(e) => {
                                    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                                        e.preventDefault();
                                        void attach(true);
                                    }
                                }}
                            />
                            {blind && (
                                <p className="hint">This model cannot see images. It is only told the name and path.</p>
                            )}
                            <div>
                                <button type="button" disabled={busy} onClick={() => void attach(false)}>
                                    Attach to my message instead
                                </button>
                                <button type="submit" className="primary" disabled={busy || !text.trim()}>
                                    {busy ? "Sending…" : "Send"}
                                </button>
                            </div>
                        </form>
                    ) : null)}
                {narrow && (
                    <div className="picture-tools" role="toolbar" aria-label="What to do with it">
                        {main}
                        <IconButton
                            icon="more"
                            label={more ? "Less" : "More"}
                            aria-expanded={more}
                            onClick={() => setMore(!more)}
                        />
                        {more && <div>{others}</div>}
                    </div>
                )}
            </footer>
            {asked && item && acts && (
                <Confirm
                    onClose={() => setAsked(false)}
                    request={{
                        title: "Delete this picture?",
                        action: "Delete",
                        text: item.message
                            ? "It is removed from its chat and from the Library. This cannot be undone. What Forge or another program saved in its own folder stays there."
                            : "It is removed from the Library and from the disk. This cannot be undone. A chat where it was sent or made still shows it.",
                        run: () => {
                            const { src } = now;

                            void acts.remove(item).then(
                                () => {
                                    onGone(src);
                                    window.dispatchEvent(new CustomEvent(GONE, { detail: src }));
                                },
                                (e: Error) => setSaid(e.message)
                            );
                        }
                    }}
                />
            )}
        </dialog>
    );
}
