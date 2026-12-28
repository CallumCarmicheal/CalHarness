import type { Told } from "./PictureInfo";

/** A picture of a chat, a workspace or a Library, see server/gallery.py. */
export interface GalleryItem {
    url: string;
    name: string;
    w: number;
    h: number;
    at: number;
    chat: { id: string; title: string } | null;
    folder: string | null;
    /** Its id in the Library. */
    item: string | null;
    message: string | null;
    extra: string | null;
    partial: boolean;
    tag: string | null;
    number: number;
    made: Told | null;
    about?: string;
    tags?: string;
}

export interface GalleryPage {
    items: GalleryItem[];
    more: boolean;
    all: number;
}

/** Opens the viewer on these, or gives the open one more of them. */
export const SHOW = "calharness:pictures";

export interface Show {
    items: GalleryItem[];
    /** Missing: only more of the same. */
    at?: string;
}

export const showPictures = (show: Show) => window.dispatchEvent(new CustomEvent<Show>(SHOW, { detail: show }));

/** The viewer is near the last one it has. */
export const NEAR = "calharness:pictures-near-end";
/** A picture was deleted. The detail is its address. */
export const GONE = "calharness:picture-gone";

export const small = (url: string) => (/\/api\/media\/[0-9a-f]{32}\.\w+$/.test(url) ? `${url}/small` : url);

export type By = "day" | "chat" | "folder";

const dayOf = (at: number, now: number) => {
    const day = (t: number) => new Date(t).setHours(0, 0, 0, 0);
    const days = Math.round((day(now) - day(at)) / 86_400_000);

    if (days === 0) {
        return "Today";
    }

    if (days === 1) {
        return "Yesterday";
    }

    return new Date(at).toLocaleDateString("en-GB", {
        weekday: "long",
        day: "numeric",
        month: "long",
        ...(new Date(at).getFullYear() === new Date(now).getFullYear() ? {} : { year: "numeric" })
    });
};

/** In groups, those with the newest picture first. */
export function grouped(
    items: GalleryItem[],
    by: By,
    now = Date.now()
): { key: string; title: string; items: GalleryItem[] }[] {
    const groups = new Map<string, { key: string; title: string; items: GalleryItem[] }>();

    for (const i of items) {
        const title =
            by === "day"
                ? i.at
                    ? dayOf(i.at, now)
                    : "Before"
                : by === "chat"
                  ? i.chat
                      ? i.chat.title || "New chat"
                      : "Without a chat"
                  : i.folder || "Library";

        const key = by === "chat" ? (i.chat?.id ?? "") : title;

        if (!groups.has(key)) {
            groups.set(key, { key, title, items: [] });
        }

        groups.get(key)!.items.push(i);
    }

    return [...groups.values()];
}

/** What a drag with one finger means when it is let go. */
export function swiped(x: number, y: number, ms: number, width: number): "next" | "before" | "close" | null {
    const fast = ms < 250;

    if (Math.abs(x) > Math.abs(y)) {
        return Math.abs(x) > (fast ? 30 : Math.min(120, width * 0.25)) ? (x < 0 ? "next" : "before") : null;
    }

    return y > (fast ? 60 : 130) ? "close" : null;
}
