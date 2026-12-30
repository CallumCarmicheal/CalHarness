import { chatLink } from "./newTab";
import { useUnsaved } from "./restarts";
import { timeTaken } from "./lasts";
import { roughly, shareOf, tokensOf, weightOf } from "./tokens";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, api as everywhere } from "./api";
import { Code } from "./Code";
import { Area, Input } from "./fields";
import { Icon } from "./icons";
import { CARRIED, loadNames, nameInMessage, namesNow, nameWhole, type Named } from "./named";
import { Markdown } from "./Markdown";
import { MadeFacts } from "./Extras";
import { Fold } from "./PictureInfo";
import { chatsOf, DiskFiles, UnusedFiles, UsedIn, useChosen, type Uses } from "./Files";
import { ShareDialog } from "./Sharing";
import type { Attachment, Chat, Settings, Workspace } from "./types";
import { FoldedSearch, IconButton, Menu, Picture, Switch, type ConfirmRequest } from "./ui";
import { compress, mayCompress } from "./compress";
import type { MenuItem } from "./ContextMenu";
import { ago } from "./unread";
import { fileData } from "./upload";

export interface LibraryItem {
    id: string;
    workspace_id: string;
    path: string;
    /** Bytes on the drive, with all versions. Only in the list. */
    disk?: number;
    kind: "text" | "image";
    about: string;
    /** Written by the model while nothing else was to do, of the version `summary_of`. */
    summary: string;
    tags: string;
    summary_of: string | null;
    origin: "attached" | "user" | "model";
    chat_id: string | null;
    chat_title: string | null;
    created_at: number;
    updated_at: number;
    version: string;
    size: number;
    start: string;
    by: "user" | "model";
    versions: number;
    url: string | null;
    /** A PNG that was made a JPG. */
    compressed?: boolean;
    /** In full in every chat that uses its Knowledge Base. */
    always: number;
    /** Of a picture a plugin made. In the list only `partial`. */
    made: {
        title?: string;
        label?: string;
        prompt?: string;
        from?: { tag: string }[];
        data?: Record<string, string | number>;
        seconds?: number;
        tag?: string;
        partial?: boolean;
        note?: string;
        /** Found in the file, not made here. */
        read?: boolean;
        /** Worked out from the nodes of ComfyUI. */
        graph?: boolean;
    } | null;
}

const SORTS = {
    own: { label: "My order", icon: "grip" },
    newest: { label: "Newest first", icon: "down" },
    oldest: { label: "Oldest first", icon: "up" }
} as const;

type Sort = keyof typeof SORTS;

const SORT = "library-sort"; // In this browser.

type Shown = LibraryItem & {
    text: string | null;
    history: { id: string; size: number; by: "user" | "model"; created_at: number }[];
};

interface Base {
    path: string;
    about: string;
    listed: boolean;
}

interface All {
    items: LibraryItem[];
    folders: string[];
    knowledge: Base[];
    /** Whether "All workspaces" is on here. */
    shared: boolean;
}

interface Describing {
    on: boolean;
    left: number;
    now: string;
    minutes: number;
}

interface Hit {
    id: string;
    places: number;
    lines: { line: number; hit: boolean; text: string }[];
}

/** Opens an item in the Library, from anywhere in the page. */
export const LibraryContext = createContext<(id: string) => void>(() => {});
export const ATTACH = "calharness:attach";
const FOLDER = "calharness:folder";
let wantedFolder: string | null = null;

/** Shows a folder, also when the Library is only about to open. */
export const showFolder = (path: string) => {
    wantedFolder = path;
    window.dispatchEvent(new Event(FOLDER));
};

/** A folder that is there in every workspace of the user. As in server/library.py. */
export const ROOT = "All workspaces";
export const inShared = (path: string) => `${path}/`.toLowerCase().startsWith(`${ROOT.toLowerCase()}/`);
const nameOf = (path: string) => path.split("/").pop()!;
const folderOf = (path: string) => path.split("/").slice(0, -1).join("/");
const below = (path: string, folder: string) => !folder || path.toLowerCase().startsWith(`${folder.toLowerCase()}/`);

const sizeOf = (i: { kind: string; size: number }) =>
    i.kind === "image"
        ? `${Math.ceil(i.size / 1024).toLocaleString()} KB`
        : `${i.size.toLocaleString()} character${i.size === 1 ? "" : "s"}`;

const SettingsContext = createContext<Settings | null>(null);

const GB = 1024 ** 3;

/** Grey, and only from the limits in the settings on in yellow or red. */
const bandOf = (n: number, on: boolean | undefined, yellow: number, red: number) =>
    !on ? undefined : n >= red ? "band-red" : n >= yellow ? "band-yellow" : undefined;

/** What reading all of it takes, against the context of the model in use. */
function Tokens({ tokens, length }: { tokens: number; length?: number | null }) {
    const s = useContext(SettingsContext);
    const share = shareOf(tokens, length);

    return (
        <span
            className={
                s ? bandOf(tokens, s.library_token_colours, s.library_token_yellow, s.library_token_red) : undefined
            }
            title={`An estimate${share && `: ${share}`}. Only what the model reads of it counts.`}
        >
            {roughly(tokens)} tokens
        </span>
    );
}

/** What it takes on the drive, with all versions. */
function OnDisk({ bytes }: { bytes: number }) {
    const s = useContext(SettingsContext);

    return (
        <span
            className={
                s
                    ? bandOf(bytes, s.library_size_colours, s.library_size_yellow * GB, s.library_size_red * GB)
                    : undefined
            }
            title="On the drive, with older versions"
        >
            {weightOf(bytes)}
        </span>
    );
}

const plural = (n: number, what: string) => `${n.toLocaleString()} ${what}${n === 1 ? "" : "s"}`;

interface Props {
    /** Shows only the pictures, over the whole page. */
    onPictures: () => void;
    /** The context of the model in use. */
    length?: number | null;
    /** Changes a picture with a plugin: in its chat, or with the message being written where there is none. */
    onEdit?: (chat: string | null, url: string) => void;
    /** The item that is open. */
    open: string | null;
    onOpen: (id: string | null) => void;
    /** Changes when the model may have changed something. */
    stamp: string;
    /** Whose Library. Each workspace has its own. */
    workspace: Workspace;
    /** The others of this user, to move something there. */
    others: Workspace[];
    onWorkspaces: (all: Workspace[]) => void;
    chat: Chat | null;
    onSaveChat: (changes: Partial<Chat>) => void;
    onError: (text: string) => void;
    onConfirm: (request: ConfirmRequest) => void;
    onChat: (id: string) => void;
}

/** Asks about the Library of one workspace. */
const about =
    (workspace: string) =>
    <T = unknown,>(method: string, path: string, body?: unknown) =>
        everywhere<T>(method, `${path}${path.includes("?") ? "&" : "?"}workspace=${workspace}`, body);

export function LibraryView({ settings, ...props }: Props & { settings: Settings | null }) {
    return (
        <SettingsContext value={settings}>
            <Library {...props} />
        </SettingsContext>
    );
}

function Library({
    onPictures,
    length,
    open,
    onOpen,
    stamp,
    workspace,
    others,
    onWorkspaces,
    chat,
    onSaveChat,
    onError,
    onConfirm,
    onChat,
    onEdit
}: Props) {
    const api = useMemo(() => about(workspace.id), [workspace.id]);
    const [all, setAll] = useState<All | null>(null);
    const [folder, setFolder] = useState("");

    useEffect(() => {
        const take = () => {
            if (wantedFolder !== null) {
                setFolder(wantedFolder);
                setQuery("");
                wantedFolder = null;
            }
        };

        take();
        window.addEventListener(FOLDER, take);
        return () => window.removeEventListener(FOLDER, take);
    }, []);

    const [sort, setSort] = useState<Sort>(() => {
        const kept = localStorage.getItem(SORT);

        return kept && kept in SORTS ? (kept as Sort) : "own";
    });

    const byDate = sort !== "own";
    const [query, setQuery] = useState("");
    const [searching, setSearching] = useState(false);

    const [fresh, setFresh] = useState(false);
    const [again, setAgain] = useState(0); // The list is asked for again.

    const [found, setFound] = useState<{ query: string; hits: Hit[]; more: boolean } | null>(null);
    const [cleaning, setCleaning] = useState<"unused" | "disk" | null>(null);
    const [uses, setUses] = useState<Uses | null>(null);
    const [asking, setAsking] = useState<"folder" | "text" | null>(null);
    const [over, setOver] = useState(false);
    const [busy, setBusy] = useState(0);
    const picker = useRef<HTMLInputElement>(null);
    const words = query.trim();
    const order = useRef<string[]>([]);
    const { chosen, pick, set } = useChosen(order);

    // Escape chooses nothing. Before anything else that Escape does on the page, such as stopping a reply, but a menu, a window or a field has it first.
    useEffect(() => {
        if (!chosen.size) {
            return;
        }

        const key = (e: KeyboardEvent) => {
            if (
                e.key !== "Escape" ||
                document.querySelector("dialog[open], [role=menu]") ||
                (e.target as Element).matches?.("textarea, select, input:not([type=checkbox]), [contenteditable]")
            ) {
                return;
            }

            e.preventDefault();
            e.stopImmediatePropagation();
            set([]);
        };

        window.addEventListener("keydown", key, true);
        return () => window.removeEventListener("keydown", key, true);
    }, [chosen, set]);

    const [describing, setDescribing] = useState<Describing | null>(null);
    const [held, setHeld] = useState<{ path: string; folder: boolean } | null>(null);
    const [aim, setAim] = useState<{ path: string; where: "before" | "after" | "in" } | null>(null);
    const [writing, setWriting] = useState(false);
    const [oldAbout, setOldAbout] = useState<{ path: string; about: string } | null>(null);

    const load = useCallback(
        () =>
            api<All>("GET", "/library").then(
                (a) => {
                    setAll(a);
                    void loadNames();
                    void api<Uses>("GET", "/library/uses").then(setUses, () => {});
                },
                (e: Error) => onError(e.message)
            ),
        [api, onError]
    );

    useEffect(() => {
        void load();
    }, [load, stamp]);

    const refresh = () => {
        setFresh(true);
        setAgain((n) => n + 1);
        void Promise.all([load(), new Promise((done) => setTimeout(done, 500))]).then(() => setFresh(false));
    }; // Long enough to see that something happened.

    // Descriptions come in one by one, also while nobody does anything.
    const left = useRef(-1);

    useEffect(() => {
        let gone = false;

        const look = () =>
            void api<Describing>("GET", "/library/describing").then(
                (d) => {
                    if (gone) {
                        return;
                    }

                    if (left.current >= 0 && d.left !== left.current) {
                        void load();
                    }

                    left.current = d.left;
                    setDescribing(d);
                },
                () => {}
            );

        look();
        const timer = setInterval(look, 5000);

        return () => {
            gone = true;
            clearInterval(timer);
        };
    }, [api, load, stamp]);

    useEffect(() => {
        window.addEventListener("focus", load);
        return () => window.removeEventListener("focus", load);
    }, [load]);

    useEffect(() => {
        if (!words) {
            return setFound(null);
        }

        let late = false;

        const timer = setTimeout(
            () =>
                void api<{ found: Hit[]; more: boolean }>("GET", `/library/search?q=${encodeURIComponent(words)}`).then(
                    (r) => {
                        if (!late) {
                            setFound({ query: words, hits: r.found, more: r.more });
                        }
                    },
                    (e: Error) => onError(e.message)
                ),
            180
        );

        return () => {
            late = true;
            clearTimeout(timer);
        };
    }, [api, words, stamp, again, onError]);

    /** Does it, then shows how things are now. */
    const act = async (work: Promise<unknown>) => {
        try {
            await work;
            await load();
            return true;
        } catch (e) {
            onError((e as Error).message);
            return false;
        }
    };

    const add = async (files: File[]) => {
        setBusy((n) => n + files.length);

        for (const file of files) {
            try {
                await api("POST", "/library", { name: file.name, folder, data: await fileData(file) });
            } catch (e) {
                onError((e as Error).message);
            }

            setBusy((n) => n - 1);
        }

        void load();
    };

    const attach = (id: string) =>
        void api<Attachment>("POST", `/library/${id}/attach`).then(
            (part) => window.dispatchEvent(new CustomEvent(ATTACH, { detail: part })),
            (e: Error) => onError(e.message)
        );

    const usedIn = (id: string) => ({
        chats: (uses?.uses[id] ?? []).map((c): [string, string] => [c, uses!.chats[c]]),
        hidden: uses?.hidden[id] ?? 0
    });

    /** What to know before these go. */
    const warning = (ids: string[]) => {
        const names = [...new Set(ids.flatMap((id) => usedIn(id).chats.map(([, title]) => title)))];
        const more = Math.max(0, names.length - 3);
        const hidden = ids.some((id) => usedIn(id).hidden);

        const where = [
            ...names.slice(0, 3).map((n) => `“${n}”`),
            ...(more ? [plural(more, "other chat")] : []),
            ...(hidden ? ["chats that you cannot open now"] : [])
        ].join(", ");

        return `${ids.length === 1 ? "It is" : "They are"} deleted from the Library and from the disk, with all older versions. This cannot be undone.${where ? ` Still used in ${where}: what was sent there stays there until that is deleted too.` : ""}`;
    };

    const removeAll = (gone: LibraryItem[]) =>
        onConfirm({
            title: gone.length === 1 ? `Delete ${nameOf(gone[0].path)}?` : `Delete ${plural(gone.length, "file")}?`,
            text: warning(gone.map((i) => i.id)),
            action: "Delete",
            run: () =>
                void act(api("POST", "/library/remove", { ids: gone.map((i) => i.id) })).then((ok) => {
                    if (ok) {
                        set([]);

                        if (gone.some((i) => i.id === open)) {
                            onOpen(null);
                        }
                    }
                })
        });

    const remove = (i: LibraryItem) => removeAll([i]);

    const removeFolder = (path: string) => {
        const inIt = all!.items.filter((i) => below(i.path, path));
        const count = inIt.length;

        const run = () => void act(api("DELETE", "/library/folders", { path }));

        if (!count) {
            return run();
        }

        onConfirm({
            title: `Delete the folder ${nameOf(path)}?`,
            text: `It holds ${plural(count, "file")}. ${warning(inIt.map((i) => i.id))}`,
            action: "Delete",
            run
        });
    };

    /** Whether there is something with this name already. Then nothing is replaced: the user says what becomes of it. */
    const clash = (
        among: { folders: string[]; items: { path: string }[] },
        to: string,
        folder: boolean,
        what: string,
        run: (clash?: "merge" | "number") => void
    ) => {
        const taken = (folder ? among.folders : among.items.map((i) => i.path)).some(
            (p) => p.toLowerCase() === to.toLowerCase()
        );

        if (!taken) {
            return run();
        }

        const name = nameOf(to);

        onConfirm(
            folder
                ? {
                      title: `There is already a folder ${name}`,
                      text: `Merge them, and everything is in one folder: a file whose name is taken gets a number, and nothing is replaced. Or keep both, and the one you ${what} gets a number.`,
                      action: "Merge",
                      safe: true,
                      run: () => run("merge"),
                      other: { label: "Keep both", run: () => run("number") }
                  }
                : {
                      title: `There is already a file ${name}`,
                      text: `Keep both, and the one you ${what} gets a number. Nothing is replaced.`,
                      action: "Keep both",
                      safe: true,
                      run: () => run("number")
                  }
        );
    };

    /** The place of something in "All workspaces", without that. */
    const outside = (path: string) => folderOf(path.slice(ROOT.length + 1));

    const toShared = (path: string, folder: boolean): MenuItem[] =>
        !all?.shared
            ? []
            : inShared(path)
              ? [
                    {
                        label: `Copy to ${workspace.name}`,
                        icon: "copy" as const,
                        onSelect: () => moveInto(path, outside(path), folder, true)
                    }
                ]
              : [
                    { label: `Move to ${ROOT}`, icon: "globe" as const, onSelect: () => moveInto(path, ROOT, folder) },
                    {
                        label: `Copy to ${ROOT}`,
                        icon: "copy" as const,
                        onSelect: () => moveInto(path, ROOT, folder, true)
                    }
                ];

    const elsewhere = (what: { id: string } | { folder: string }, path: string): MenuItem[] => [
        ...(inShared(path)
            ? [
                  {
                      label: `Move to ${workspace.name}`,
                      icon: "layers" as const,
                      onSelect: () => moveInto(path, outside(path), "folder" in what)
                  }
              ]
            : []),
        ...others.slice(0, 8).map((w) => ({
            label: `Move to ${w.name}`,
            icon: "layers" as const,
            onSelect: () => {
                const move = (how?: string) => act(api("POST", "/library/move", { ...what, to: w.id, clash: how }));

                if ("id" in what) {
                    return void move();
                }

                void about(w.id)<All>("GET", "/library").then(
                    (there) =>
                        clash(
                            there,
                            inShared(path) ? path.slice(ROOT.length + 1) : path,
                            true,
                            "move",
                            (how) => void move(how)
                        ),
                    (e: Error) => onError(e.message)
                );
            }
        }))
    ];

    /** The names in a folder, as they are shown: folders first. */
    const namesIn = (parent: string) =>
        [...all!.folders, ...all!.items.map((i) => i.path)]
            .filter((p) => folderOf(p).toLowerCase() === parent.toLowerCase())
            .map(nameOf);

    const arrange = (parent: string, items: string[]) =>
        void act(api("PUT", "/library/order", { folder: parent, items }));

    const shift = (path: string, by: number, among: string[]) => {
        const names = namesIn(folderOf(path));
        const peers = among.map(nameOf);
        const to = peers[peers.indexOf(nameOf(path)) + by];

        const a = names.indexOf(nameOf(path));
        const b = names.indexOf(to);

        [names[a], names[b]] = [names[b], names[a]];
        arrange(folderOf(path), names);
    };

    const moveMenu = (path: string, among: string[]): MenuItem[] =>
        words
            ? []
            : [
                  ...(byDate
                      ? []
                      : [
                            {
                                label: "Move up",
                                icon: "up" as const,
                                disabled: among[0] === path,
                                onSelect: () => shift(path, -1, among)
                            },
                            {
                                label: "Move down",
                                icon: "down" as const,
                                disabled: among.at(-1) === path,
                                onSelect: () => shift(path, 1, among)
                            }
                        ]),
                  ...(folderOf(path)
                      ? [
                            {
                                label: "Move out of this folder",
                                icon: "left" as const,
                                onSelect: () => moveInto(path, folderOf(folderOf(path)), all!.folders.includes(path))
                            }
                        ]
                      : []),
                  "line"
              ];

    const moveInto = (path: string, parent: string, folder: boolean, copy = false, sure = false) => {
        const to = [parent, nameOf(path)].filter(Boolean).join("/");
        const what = copy ? "copy" : "move";
        const What = copy ? "Copy" : "Move";

        if (to.toLowerCase() === path.toLowerCase()) {
            return;
        }

        if (workspace.has_password && inShared(to) && !inShared(path) && !sure) {
            return onConfirm({
                title: `${What} ${nameOf(path)} to ${ROOT}?`,
                text: "This workspace has a password. What is there can be seen in your other workspaces without it.",
                action: What,
                safe: true,
                run: () => moveInto(path, parent, folder, copy, true)
            });
        }

        const id = folder ? "" : all!.items.find((i) => i.path === path)!.id;

        clash(
            all!,
            to,
            folder,
            what,
            (how) =>
                void act(
                    copy
                        ? api("POST", "/library/copy", { ...(folder ? { folder: path } : { id }), to, clash: how })
                        : folder
                          ? api("PATCH", "/library/folders", { path, to, clash: how })
                          : api("PATCH", `/library/${id}`, { path: to, clash: how })
                )
        );
    };

    /** Dropped on the edge of a row it goes there. Dropped on a folder it goes into it. */
    const idOf = (path: string, folder: boolean) =>
        (folder ? namesNow() : all!.items).find(
            (i) => i.path.toLowerCase() === path.toLowerCase() && (!folder || (i as Named).kind === "folder")
        )?.id ?? "";

    /** To the message box it takes its id, from everywhere. */
    const lift = (path: string, folder: boolean) => (e: React.DragEvent) => {
        e.dataTransfer.effectAllowed = "copyMove";
        e.dataTransfer.setData("text/plain", path);
        e.dataTransfer.setData(CARRIED, idOf(path, folder));
    };

    const carry = (path: string, folder: boolean) =>
        words
            ? { draggable: true, onDragStart: lift(path, folder) }
            : {
                  draggable: true,
                  className: `${folder ? "folder" : ""} ${held?.path === path ? "held" : ""} ${aim?.path === path ? `aim-${aim.where}` : ""}`,
                  onDragStart: (e: React.DragEvent) => {
                      lift(path, folder)(e);
                      setHeld({ path, folder });
                  },
                  onDragEnd: () => {
                      setHeld(null);
                      setAim(null);
                  },
                  onDragOver: (e: React.DragEvent) => {
                      if (!held || held.path === path) {
                          return;
                      }

                      const box = e.currentTarget.getBoundingClientRect();
                      const at = (e.clientY - box.top) / box.height;

                      // Folders stay above files, so only those of a kind have an order among them.
                      const where =
                          folder && (!held.folder || byDate || (at > 0.25 && at < 0.75))
                              ? "in"
                              : held.folder !== folder || byDate
                                ? null
                                : at < 0.5
                                  ? "before"
                                  : "after";

                      if (!where) {
                          return setAim(null);
                      }

                      e.preventDefault();
                      e.stopPropagation();
                      setAim({ path, where });
                  },
                  onDrop: (e: React.DragEvent) => {
                      if (!held || !aim) {
                          return;
                      }

                      e.preventDefault();
                      e.stopPropagation();

                      if (aim.where === "in") {
                          moveInto(held.path, path, held.folder);
                      } else {
                          const names = namesIn(folderOf(path)).filter((n) => n !== nameOf(held.path));

                          names.splice(
                              names.indexOf(nameOf(path)) + (aim.where === "after" ? 1 : 0),
                              0,
                              nameOf(held.path)
                          );

                          arrange(folderOf(path), names);
                      }

                      setHeld(null);
                      setAim(null);
                  }
              };

    /** Several at once. A name that is taken there gets a number. */
    const moveAll = (items: LibraryItem[], to: string) => {
        const run = () =>
            void act(
                (async () => {
                    for (const i of items) {
                        if (folderOf(i.path) !== to) {
                            await api("PATCH", `/library/${i.id}`, {
                                path: [to, nameOf(i.path)].filter(Boolean).join("/"),
                                clash: "number"
                            });
                        }
                    }

                    set([]);
                })()
            );

        if (workspace.has_password && inShared(to) && items.some((i) => !inShared(i.path))) {
            onConfirm({
                title: `Move ${plural(items.length, "file")} to ${ROOT}?`,
                text: "This workspace has a password. What is there can be seen in your other workspaces without it.",
                action: "Move",
                safe: true,
                run
            });
        } else {
            run();
        }
    };

    const typed = useRef<{ path: string; about: string } | null>(null); // What was just written there may not be in `base` yet.

    const describeBase = async (base: Base) => {
        setWriting(true);
        const before = typed.current?.path === base.path ? typed.current.about : base.about;

        try {
            const { about } = await api<{ about: string }>("POST", "/library/knowledge/suggest", { path: base.path });

            setOldAbout(before ? { path: base.path, about: before } : null);
            typed.current = null;
            await act(api("PUT", "/library/knowledge", { path: base.path, about }));
        } catch (e) {
            onError((e as Error).message);
        }

        setWriting(false);
    };

    const menuOf = (i: LibraryItem, among: string[]): MenuItem[] => [
        { label: "Choose", icon: "check", onSelect: () => pick(i.id, false) },
        "line",
        ...moveMenu(i.path, among),
        { label: "Name it in the message", icon: "hash", onSelect: () => nameInMessage(i.id) },
        ...(i.kind === "text"
            ? [{ label: "Put all of it in the message", icon: "text" as const, onSelect: () => nameWhole(i.id) }]
            : []),
        { label: "Attach to the message", icon: "clip", onSelect: () => attach(i.id) },
        { label: "Download", icon: "save", onSelect: () => download(i.id) },
        ...(mayCompress(i)
            ? [{ label: "Compress", icon: "shrink" as const, onSelect: () => void act(compress(i.url!)) }]
            : []),
        ...(i.chat_title !== null
            ? [{ label: `Go to its chat`, icon: "chats" as const, onSelect: () => onChat(i.chat_id!) }]
            : []),
        {
            label: i.summary ? "Write its summary again" : "Write a summary",
            icon: "retry",
            onSelect: () => void act(api("POST", `/library/${i.id}/describe`))
        },
        ...toShared(i.path, false),
        ...elsewhere({ id: i.id }, i.path),
        "line",
        { label: "Delete", icon: "trash", danger: true, onSelect: () => remove(i) }
    ];

    const drop = {
        onDragOver: (e: React.DragEvent) => {
            if (e.dataTransfer.types.includes("Files")) {
                e.preventDefault();
                e.stopPropagation();
                setOver(true);
            }
        },
        onDragLeave: () => setOver(false),
        onDrop: (e: React.DragEvent) => {
            if (e.dataTransfer.types.includes("Files")) {
                e.preventDefault();
                e.stopPropagation();
                setOver(false);
                void add([...e.dataTransfer.files]);
            }
        }
    };

    if (open) {
        return (
            <ItemPage
                used={uses ? usedIn(open) : undefined}
                bases={all?.knowledge ?? []}
                length={length}
                key={open}
                id={open}
                stamp={stamp}
                onBack={() => onOpen(null)}
                onError={onError}
                onChange={() => void load()}
                onAttach={() => attach(open)}
                onEdit={
                    onEdit &&
                    ((item) => {
                        if (item.chat_id && item.chat_title !== null) {
                            onEdit(item.chat_id, item.url!);
                        } else {
                            attach(item.id);
                            onEdit(null, item.url!);
                        }
                    })
                }
                onChat={onChat}
                onDelete={remove}
            />
        );
    }

    if (!all) {
        return (
            <div className="page">
                <p className="hint">Loading…</p>
            </div>
        );
    }

    // A folder that is gone meanwhile leads back to the one above it.
    const here = !folder || all.folders.some((f) => f.toLowerCase() === folder.toLowerCase()) ? folder : "";
    const way = sort === "newest" ? -1 : 1;

    const inside = all.folders.filter((f) => folderOf(f).toLowerCase() === here.toLowerCase());

    if (byDate) {
        // A folder is as new as what is in it. What all workspaces share stays at the top, and an empty one comes last.
        const newest = (f: string) =>
            Math.max(0, ...all.items.filter((i) => below(i.path, f)).map((i) => i.updated_at)) || way * Infinity;

        const dates = new Map(inside.map((f) => [f, f === ROOT ? way * -Infinity : newest(f)]));

        inside.sort((a, b) => (dates.get(a) === dates.get(b) ? 0 : way * (dates.get(a)! < dates.get(b)! ? -1 : 1)));
    }

    const items = words
        ? (found?.hits ?? []).flatMap((h) => {
              const i = all.items.find((x) => x.id === h.id);

              return i ? [{ i, h }] : [];
          })
        : all.items.filter((i) => folderOf(i.path).toLowerCase() === here.toLowerCase()).map((i) => ({ i, h: null }));

    if (byDate && !words) {
        items.sort((a, b) => way * (a.i.updated_at - b.i.updated_at));
    }

    order.current = items.map((x) => x.i.id);
    const picked = items.filter((x) => chosen.has(x.i.id)).map((x) => x.i);
    const trail = here ? here.split("/") : [];
    const same = (path: string) => path.toLowerCase() === here.toLowerCase();

    const base = all.knowledge.find((b) => same(b.path));
    const above = !base && all.knowledge.find((b) => below(here, b.path));

    const mark = (changes: object) => void act(api("PUT", "/library/knowledge", { path: here, ...changes }));

    const off = chat?.overrides.knowledge_off ?? [];
    const offHere = workspace.knowledge_off ?? [];

    const useHere = (on: boolean) =>
        void act(
            everywhere<{ workspaces: Workspace[] }>("PATCH", `/workspaces/${workspace.id}`, {
                knowledge_off: on ? offHere.filter((p) => !same(p)) : [...offHere, base!.path]
            }).then((r) => onWorkspaces(r.workspaces))
        );

    return (
        <div className={`page library-page ${over ? "over" : ""}`} {...drop}>
            <div className="library-top">
                <div className={`library-bar ${searching ? "searching" : ""}`}>
                    <div className="library-search">
                        <IconButton
                            icon="search"
                            size={16}
                            label={searching ? "Close the search" : "Search the Library"}
                            aria-expanded={searching}
                            aria-label={searching ? "Close the search" : "Open the search"}
                            onClick={() => {
                                setSearching(!searching);
                                setQuery("");
                            }}
                        />
                        {searching && (
                            <FoldedSearch
                                label="Search the Library"
                                placeholder="Search names, tags and contents"
                                value={query}
                                onChange={setQuery}
                                onClose={() => setSearching(false)}
                            />
                        )}
                    </div>
                    <div className="library-acts" inert={searching}>
                        <button
                            type="button"
                            aria-label="Add files"
                            data-hint="Add files to this folder"
                            onClick={() => picker.current!.click()}
                        >
                            <Icon name="upload" size={14} />
                            <span>Add files</span>
                        </button>
                        <button
                            type="button"
                            aria-label="Text"
                            data-hint="Write a new text"
                            onClick={() => setAsking("text")}
                        >
                            <Icon name="plus" size={14} />
                            <span>Text</span>
                        </button>
                        <button
                            type="button"
                            aria-label="Folder"
                            data-hint="Make a new folder"
                            onClick={() => setAsking("folder")}
                        >
                            <Icon name="folder" size={14} />
                            <span>Folder</span>
                        </button>
                    </div>
                    <Menu
                        icon="sort"
                        size={16}
                        label={`Sort: ${SORTS[sort].label}`}
                        items={(Object.keys(SORTS) as Sort[]).map((to) => ({
                            ...SORTS[to],
                            checked: to === sort,
                            onSelect: () => {
                                localStorage.setItem(SORT, to);
                                setSort(to);
                            }
                        }))}
                    />
                    <IconButton
                        icon="picture"
                        size={16}
                        label="All pictures, over the whole page"
                        aria-label="All pictures"
                        onClick={onPictures}
                    />
                    <IconButton
                        icon="retry"
                        size={16}
                        label="Refresh the list"
                        className={fresh ? "turning" : ""}
                        disabled={fresh}
                        onClick={refresh}
                    />
                    <Menu
                        icon="trash"
                        size={16}
                        label="Clean up"
                        items={[
                            { label: "Clean up unused files…", icon: "chats", onSelect: () => setCleaning("unused") },
                            { label: "Clean up removed files…", icon: "disk", onSelect: () => setCleaning("disk") }
                        ]}
                    />
                    <input
                        ref={picker}
                        type="file"
                        multiple
                        hidden
                        aria-label="Files for the Library"
                        onChange={(e) => {
                            void add([...(e.target.files ?? [])]);
                            e.target.value = "";
                        }}
                    />
                </div>
                {!words && !!trail.length && (
                    <nav className="library-trail" aria-label="Folder">
                        <button type="button" className="link" onClick={() => setFolder("")}>
                            Library
                        </button>
                        {trail.map((name, n) => (
                            <span key={n}>
                                <Icon name="right" size={11} />
                                {n === trail.length - 1 ? (
                                    <b>{name}</b>
                                ) : (
                                    <button
                                        type="button"
                                        className="link"
                                        onClick={() => setFolder(trail.slice(0, n + 1).join("/"))}
                                    >
                                        {name}
                                    </button>
                                )}
                            </span>
                        ))}
                    </nav>
                )}
            </div>
            {cleaning === "unused" && (
                <UnusedFiles workspace={workspace.id} onChanged={() => void load()} onClose={() => setCleaning(null)} />
            )}
            {cleaning === "disk" && (
                <DiskFiles workspace={workspace.id} onChanged={() => void load()} onClose={() => setCleaning(null)} />
            )}
            {!!picked.length && (
                <div className="library-chosen" role="toolbar" aria-label="Chosen files">
                    <b>{picked.length.toLocaleString()} chosen</b>
                    <button
                        type="button"
                        className="link"
                        onClick={() => set(picked.length === items.length ? [] : items.map((x) => x.i.id))}
                    >
                        {picked.length === items.length ? "None" : "All here"}
                    </button>
                    <IconButton
                        icon="clip"
                        size={15}
                        label="Attach to the message"
                        onClick={() => {
                            picked.forEach((i) => attach(i.id));
                            set([]);
                        }}
                    />
                    <Menu
                        icon="folder"
                        size={15}
                        label="Move to a folder"
                        items={["", ...all.folders].map((f): MenuItem => ({
                            label: f || "Library",
                            icon: f === ROOT ? "globe" : "folder",
                            disabled: picked.every((i) => folderOf(i.path) === f),
                            onSelect: () => moveAll(picked, f)
                        }))}
                    />
                    <IconButton icon="trash" size={15} label="Delete" onClick={() => removeAll(picked)} />
                    <IconButton icon="close" size={15} label="Choose nothing (Esc)" onClick={() => set([])} />
                </div>
            )}
            {asking && (
                <form
                    className="library-new"
                    onSubmit={(e) => {
                        e.preventDefault();

                        const name = String(new FormData(e.currentTarget).get("name") ?? "").trim();
                        const path = [here, name].filter(Boolean).join("/");

                        if (!name) {
                            return;
                        }

                        setAsking(null);

                        if (asking === "folder") {
                            void act(api("POST", "/library/folders", { path }));
                        } else {
                            void api<LibraryItem>("POST", "/library", {
                                name: /\.\w+$/.test(name) ? name : `${name}.md`,
                                folder: here,
                                text: ""
                            }).then(
                                (i) => {
                                    void load();
                                    onOpen(i.id);
                                },
                                (x: Error) => onError(x.message)
                            );
                        }
                    }}
                >
                    <input
                        name="name"
                        autoFocus
                        aria-label={asking === "folder" ? "Name of the folder" : "Name of the text"}
                        placeholder={asking === "folder" ? "Name of the folder" : "Name, such as notes.md"}
                        onKeyDown={(e) => {
                            if (e.key === "Escape") {
                                setAsking(null);
                            }
                        }}
                    />
                    <button type="submit" className="primary">
                        Make
                    </button>
                    <button type="button" onClick={() => setAsking(null)}>
                        Cancel
                    </button>
                </form>
            )}
            {busy > 0 && (
                <p className="hint" role="status">
                    Adding {plural(busy, "file")}…
                </p>
            )}
            {!words && here === ROOT && (
                <p className="hint">
                    What is in here is there in each of your workspaces. Nobody else sees it, also when you share a
                    workspace.
                </p>
            )}
            {!words &&
                !!here &&
                here !== ROOT &&
                (above ? (
                    <p className="hint">This is in the Knowledge Base {above.path}.</p>
                ) : (
                    <section className={`knowledge ${base ? "on" : ""}`} aria-label="Knowledge Base">
                        <Switch
                            label="Knowledge Base"
                            hint={
                                base
                                    ? undefined
                                    : "The model can then search the texts in this folder, and looks here first."
                            }
                            checked={!!base}
                            onChange={(on) => mark({ on })}
                        />
                        {base && (
                            <>
                                <Area
                                    aria-label="What this Knowledge Base is about"
                                    rows={3}
                                    placeholder="What it is about, so the model knows when to look here"
                                    value={base.about}
                                    maxLength={300}
                                    onSave={(about) => {
                                        typed.current = { path: base.path, about };
                                        setOldAbout(null);
                                        mark({ about: about.replace(/\s+/g, " ").trim() });
                                    }}
                                />
                                <div className="library-bar">
                                    <button type="button" disabled={writing} onClick={() => void describeBase(base)}>
                                        {writing ? <span className="spinner" /> : <Icon name="bulb" size={14} />}
                                        {writing ? "Reading the list…" : "Write this for me"}
                                    </button>
                                    {oldAbout && same(oldAbout.path) && !writing && (
                                        <button
                                            type="button"
                                            className="link"
                                            onClick={() => {
                                                mark({ about: oldAbout.about });
                                                setOldAbout(null);
                                            }}
                                        >
                                            Put the old text back
                                        </button>
                                    )}
                                </div>
                                <p className="hint">
                                    The model writes it from the names and summaries of the files in this folder, in a
                                    request of its own. Nothing goes into your chat.
                                </p>
                                <Switch
                                    label="Always show the model the list of articles"
                                    hint="With their descriptions. Good for a few skills or guides. For many articles the search is enough."
                                    checked={base.listed}
                                    onChange={(listed) => mark({ listed })}
                                />
                                {inShared(base.path) && (
                                    <Switch
                                        label={`Use it in ${workspace.name}`}
                                        hint="Your other workspaces keep their own choice."
                                        checked={!offHere.some(same)}
                                        onChange={useHere}
                                    />
                                )}
                                {chat && !offHere.some(same) && (
                                    <Switch
                                        label="Use it in this chat"
                                        checked={!off.some(same)}
                                        onChange={(on) => {
                                            const next = on ? off.filter((p) => !same(p)) : [...off, base.path];

                                            onSaveChat({
                                                overrides: {
                                                    knowledge_off: next.length ? next : null
                                                } as Chat["overrides"]
                                            });
                                        }}
                                    />
                                )}
                            </>
                        )}
                    </section>
                ))}
            <ul className="library-list" aria-label={words ? "Found in the Library" : "Library"}>
                {!words &&
                    inside.map((path) => {
                        const within = all.items.filter((i) => below(i.path, path));
                        const count = within.length;
                        const marked = all.knowledge.some((b) => b.path.toLowerCase() === path.toLowerCase());

                        return (
                            <li key={path} className="folder" {...carry(path, true)}>
                                <button type="button" className="library-row" onClick={() => setFolder(path)}>
                                    <Icon name={path === ROOT ? "globe" : marked ? "book" : "folder"} size={18} />
                                    <span>
                                        <b>{nameOf(path)}</b>
                                        <small>
                                            {count ? plural(count, "item") : "Empty"}
                                            {marked &&
                                                (offHere.some((p) => p.toLowerCase() === path.toLowerCase())
                                                    ? " · Knowledge Base, not used here"
                                                    : " · Knowledge Base")}
                                            {!!count && (
                                                <>
                                                    {" · "}
                                                    <OnDisk bytes={within.reduce((n, i) => n + (i.disk ?? 0), 0)} />
                                                    {" · "}
                                                    <Tokens
                                                        tokens={within.reduce((n, i) => n + tokensOf(i), 0)}
                                                        length={length}
                                                    />
                                                </>
                                            )}
                                        </small>
                                    </span>
                                </button>
                                <Menu
                                    icon="more"
                                    size={15}
                                    label={`More for the folder ${nameOf(path)}`}
                                    items={
                                        path === ROOT
                                            ? [
                                                  {
                                                      label: "Name it in the message",
                                                      icon: "hash",
                                                      disabled: !count,
                                                      onSelect: () => nameInMessage(idOf(path, true))
                                                  }
                                              ]
                                            : [
                                                  ...moveMenu(path, inside),
                                                  {
                                                      label: "Name it in the message",
                                                      icon: "hash",
                                                      onSelect: () => nameInMessage(idOf(path, true))
                                                  },
                                                  ...toShared(path, true),
                                                  ...elsewhere({ folder: path }, path),
                                                  {
                                                      label: "Delete",
                                                      icon: "trash",
                                                      danger: true,
                                                      onSelect: () => removeFolder(path)
                                                  }
                                              ]
                                    }
                                />
                            </li>
                        );
                    })}
                {items.map(({ i, h }) => (
                    <li key={i.id} aria-selected={chosen.has(i.id) || undefined} {...carry(i.path, false)}>
                        {picked.length > 0 && (
                            <input
                                type="checkbox"
                                aria-label={`Choose ${nameOf(i.path)}`}
                                checked={chosen.has(i.id)}
                                onChange={() => {}}
                                onClick={(e) => pick(i.id, e.shiftKey)}
                            />
                        )}
                        <Row
                            length={length}
                            item={i}
                            onOpen={(e) => {
                                if (e.ctrlKey || e.metaKey || e.shiftKey || picked.length) {
                                    pick(i.id, e.shiftKey);
                                } else {
                                    onOpen(i.id);
                                }
                            }}
                            note={[h && folderOf(i.path), chatsOf(usedIn(i.id))].filter(Boolean).join(" · ")}
                        >
                            {h?.lines.map((l) => (
                                <small key={l.line} className="library-hit">
                                    <i>{l.line}</i>
                                    {l.hit ? <Marked text={l.text} words={found!.query} /> : l.text}
                                </small>
                            ))}
                        </Row>
                        <Menu
                            icon="more"
                            size={15}
                            label={`More for ${nameOf(i.path)}`}
                            items={menuOf(
                                i,
                                items.map((x) => x.i.path)
                            )}
                        />
                    </li>
                ))}
            </ul>
            {words
                ? found && !items.length && <p className="hint">Nothing in the Library has “{words}”.</p>
                : !items.length &&
                  inside.every((f) => f === ROOT) &&
                  !inside.some((f) => all.items.some((i) => below(i.path, f))) && (
                      <p className="hint">
                          {here
                              ? "This folder is empty."
                              : "Files you attach and texts the model writes are kept here. Drop files here to add some."}
                      </p>
                  )}
            {!words &&
                describing &&
                (describing.now ? (
                    <p className="hint describing" role="status">
                        <span className="spinner" />
                        Describing {nameOf(describing.now)}
                        {describing.left > 1 && `, ${describing.left - 1} more to go`}
                    </p>
                ) : (
                    describing.on &&
                    describing.left > 0 &&
                    !!all.items.length && (
                        <p className="hint">
                            {plural(describing.left, "file")} without a summary. The model writes them when nothing
                            happened for {plural(describing.minutes, "minute")}, and stops as soon as you need it.
                        </p>
                    )
                ))}
            {!words && !!(inside.filter((f) => f !== ROOT).length + items.length > 1) && (
                <p className="hint">
                    {byDate ? (
                        "Sorted by when something was last changed. Drag onto a folder to move something there, or into the message to name it."
                    ) : (
                        <>
                            Drag to change the order, onto a folder to move something there, or into the message to name
                            it.{" "}
                            <button type="button" className="link" onClick={() => arrange(here, [])}>
                                Sort by name
                            </button>
                        </>
                    )}
                </p>
            )}
            {words && found?.more && <p className="hint">There may be more. Type more to narrow it down.</p>}
        </div>
    );
}

function Marked({ text, words }: { text: string; words: string }) {
    const at = text.toLowerCase().indexOf(words.toLowerCase());

    return at < 0 ? (
        <>{text}</>
    ) : (
        <>
            {text.slice(0, at)}
            <mark>{text.slice(at, at + words.length)}</mark>
            {text.slice(at + words.length)}
        </>
    );
}

const download = (id: string, version?: string) => {
    const a = document.createElement("a");

    a.href = `/api/library/${id}/file${version ? `?version=${version}` : ""}`;
    a.download = "";
    a.click();
};

function Row({
    item,
    length,
    note,
    onOpen,
    children
}: {
    item: LibraryItem;
    length?: number | null;
    note?: string;
    onOpen?: (e: React.MouseEvent) => void;
    children?: ReactNode;
}) {
    const text = item.about || item.summary || item.start;

    const inner = (
        <>
            {item.url ? <img src={item.url} alt="" loading="lazy" /> : <Icon name="text" size={18} />}
            <span>
                <b>{nameOf(item.path)}</b>
                {children || (text && <small className="library-about">{text}</small>)}
                {!children && !!item.tags && (
                    <small className="library-tags">
                        {item.tags.split(", ").map((t) => (
                            <i key={t}>{t}</i>
                        ))}
                    </small>
                )}
                <small>
                    {item.disk === undefined ? sizeOf(item) : <OnDisk bytes={item.disk} />}
                    {item.compressed && ", compressed"}
                    {" · "}
                    <Tokens tokens={tokensOf(item)} length={length} />
                    {" · "}
                    {[
                        note,
                        item.made?.partial && "Not finished",
                        item.made?.read && "Has its prompt",
                        !!item.always && "Always whole",
                        item.origin === "attached" && item.versions === 1
                            ? "Attached"
                            : `${item.by === "model" ? "Model" : "You"}`,
                        ago(item.updated_at)
                    ]
                        .filter(Boolean)
                        .join(" · ")}
                </small>
            </span>
        </>
    );

    return onOpen ? (
        <button type="button" className="library-row" title={item.path} onClick={onOpen}>
            {inner}
        </button>
    ) : (
        <div className="library-row" title={item.path}>
            {inner}
        </div>
    );
}

/** One item, to read and change. */
function ItemPage({
    used,
    bases,
    length,
    id,
    stamp,
    onBack,
    onError,
    onChange,
    onAttach,
    onEdit,
    onChat,
    onDelete
}: {
    /** Changes a picture with a plugin. */
    onEdit?: (item: LibraryItem) => void;
    /** The chats that use it. */
    used?: { chats: [string, string][]; hidden: number };
    bases: Base[];
    length?: number | null;
    id: string;
    stamp: string;
    onBack: () => void;
    onError: (text: string) => void;
    onChange: () => void;
    onAttach: () => void;
    onChat: (id: string) => void;
    onDelete: (item: LibraryItem) => void;
}) {
    const [item, setItem] = useState<Shown | null>(null);
    const [missing, setMissing] = useState("");
    const [version, setVersion] = useState("");
    const [draft, setDraft] = useState<string | null>(null);

    useUnsaved(draft !== null && draft !== item?.text);
    const [sharing, setSharing] = useState(false);
    const path = `/library/${id}`;

    useEffect(() => {
        let late = false;

        void api<Shown>("GET", `${path}${version ? `?version=${version}` : ""}`).then(
            (i) => {
                if (!late) {
                    setItem(i);
                    setMissing("");
                }
            },
            (e: Error) => {
                if (!late) {
                    setMissing(e.message);
                }
            }
        );

        return () => {
            late = true;
        };
    }, [path, version, stamp]);

    const change = (changes: object) =>
        api<Shown>("PATCH", path, changes).then(
            (i) => {
                setItem(i);
                setVersion("");
                onChange();
                return true;
            },
            (e: Error) => {
                onError(e.message);
                return false;
            }
        );

    if (!item) {
        return (
            <div className="page library-page">
                <div className="library-bar">
                    <button type="button" onClick={onBack}>
                        <Icon name="left" size={14} />
                        Library
                    </button>
                </div>
                <p className="hint">{missing || "Loading…"}</p>
            </div>
        );
    }

    const base = bases.find((b) => below(item.path, b.path));
    const old = !!version && version !== item.version;
    const shown = old ? { kind: "text", size: item.history.find((v) => v.id === version)!.size } : item;
    const ending = item.path.includes(".") ? item.path.split(".").pop()!.toLowerCase() : "";

    return (
        <div className="page library-page">
            <div className="library-bar">
                <button type="button" onClick={onBack}>
                    <Icon name="left" size={14} />
                    Library
                </button>
                <span className="library-tools">
                    {<IconButton icon="clip" size={15} label="Attach to the message" onClick={onAttach} />}
                    {item.kind === "text" && (
                        <IconButton
                            icon="text"
                            size={15}
                            label="Put all of it in the message, word for word"
                            onClick={() => nameWhole(id)}
                        />
                    )}
                    {onEdit && item.url && !item.made?.partial && (
                        <IconButton icon="edit" size={15} label="Edit this picture" onClick={() => onEdit(item)} />
                    )}
                    {<IconButton icon="share" size={15} label="Share" onClick={() => setSharing(true)} />}
                    <IconButton icon="save" size={15} label="Download" onClick={() => download(id, version)} />
                    {mayCompress(item) && (
                        <IconButton
                            icon="shrink"
                            size={15}
                            label="Compress as a JPG, with its prompt kept"
                            aria-label="Compress"
                            onClick={() =>
                                void compress(item.url!).then(
                                    (c) => {
                                        setItem({ ...item, size: c.size, compressed: true });
                                        onChange();
                                    },
                                    (e: Error) => onError(e.message)
                                )
                            }
                        />
                    )}
                    {item.chat_title !== null && (
                        <IconButton
                            icon="chats"
                            size={15}
                            label={`Go to its chat: ${item.chat_title}`}
                            {...chatLink(item.chat_id!)}
                            onClick={() => onChat(item.chat_id!)}
                        />
                    )}
                    {<IconButton icon="trash" size={15} label="Delete" onClick={() => onDelete(item)} />}
                </span>
            </div>
            {sharing && (
                <ShareDialog kind="file" id={item.id} name={nameOf(item.path)} onClose={() => setSharing(false)} />
            )}
            <div className="library-names">
                <Input
                    key={item.path}
                    aria-label="Name, with its folders"
                    title="Folders are part of the name, such as notes/plan.md"
                    value={item.path}
                    onSave={(to) =>
                        void change({ path: to }).then((ok) => {
                            if (!ok) {
                                setItem({ ...item });
                            }
                        })
                    }
                />
                <Input
                    aria-label="What it is"
                    placeholder="One sentence about it, for you and the model"
                    value={item.about}
                    maxLength={300}
                    onSave={(about) => void change({ about })}
                />
            </div>
            {!!item.summary && (
                <Fold id="summary" title="Summary" className="library-summary" note={item.summary}>
                    <p>{item.summary}</p>
                    {!!item.tags && (
                        <p className="library-tags">
                            {item.tags.split(", ").map((t) => (
                                <i key={t}>{t}</i>
                            ))}
                        </p>
                    )}
                    {item.summary_of !== item.version && (
                        <p className="hint">This is about an older version. A new one follows.</p>
                    )}
                </Fold>
            )}
            <p className="hint library-facts">
                {sizeOf(shown)}
                {item.compressed && ", compressed"} · <Tokens tokens={tokensOf(shown)} length={length} />
                {!!length && `, ${shareOf(tokensOf(shown), length)}`}
                {!!item.made?.seconds && ` · made in ${timeTaken(item.made.seconds)}`}
                {item.history.length > 1 ? (
                    <select
                        aria-label="Version"
                        value={version || item.version}
                        disabled={draft !== null}
                        onChange={(e) => setVersion(e.target.value === item.version ? "" : e.target.value)}
                    >
                        {item.history.map((v, n) => (
                            <option key={v.id} value={v.id}>
                                {n ? `Version ${item.history.length - n}` : "Newest version"},{" "}
                                {v.by === "model" ? "by the model" : "by you"}, {ago(v.created_at)}
                            </option>
                        ))}
                    </select>
                ) : (
                    <>
                        {" "}
                        · {item.origin === "attached"
                            ? "attached"
                            : item.by === "model"
                              ? "by the model"
                              : "by you"}{" "}
                        {ago(item.created_at)}
                    </>
                )}
            </p>
            {base && item.kind === "text" && (
                <Switch
                    label="Always give the model all of this"
                    checked={!!item.always}
                    onChange={(always) => void change({ always })}
                    hint={`Every chat that uses the Knowledge Base ${base.path} then has this article word for word from its start, and never only a part. It takes ${roughly(tokensOf(item))} tokens${length ? `, ${shareOf(tokensOf(item), length)},` : ""} in each of them.`}
                />
            )}
            {old && (
                <div className="banner" role="status">
                    This is an older version.{" "}
                    <button type="button" onClick={() => void change({ version })}>
                        Use it again
                    </button>
                </div>
            )}
            {item.url && <Picture src={item.url} alt={nameOf(item.path)} />}
            {item.made && <HowMade made={item.made} />}
            {used && (
                <Fold
                    id="used"
                    title="Used in"
                    className="library-used"
                    note={used.chats.length + used.hidden ? plural(used.chats.length + used.hidden, "chat") : "No chat"}
                >
                    {used.chats.length + used.hidden ? (
                        <UsedIn {...used} onChat={onChat} />
                    ) : (
                        <p className="hint">No chat uses it.</p>
                    )}
                </Fold>
            )}
            {item.text !== null &&
                (draft !== null ? (
                    <div className="library-edit">
                        <textarea
                            aria-label="Text"
                            className={["md", "txt", ""].includes(ending) ? "" : "code"}
                            autoFocus
                            value={draft}
                            onChange={(e) => setDraft(e.target.value)}
                            onKeyDown={(e) => {
                                if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                                    e.preventDefault();
                                    void change({ text: draft }).then((ok) => ok && setDraft(null));
                                }
                            }}
                        />
                        <div className="editor-buttons">
                            <button
                                type="button"
                                className="primary"
                                onClick={() => void change({ text: draft }).then((ok) => ok && setDraft(null))}
                            >
                                Save <kbd>Ctrl + Enter</kbd>
                            </button>
                            <button type="button" onClick={() => setDraft(null)}>
                                Cancel
                            </button>
                        </div>
                    </div>
                ) : (
                    <>
                        {!old && (
                            <div className="library-bar">
                                <button type="button" onClick={() => setDraft(item.text)}>
                                    <Icon name="edit" size={14} />
                                    Edit
                                </button>
                            </div>
                        )}
                        {!item.text ? (
                            <p className="hint">It is empty.</p>
                        ) : ending === "md" ? (
                            <div className="library-text">
                                <Markdown text={item.text} />
                            </div>
                        ) : ["txt", ""].includes(ending) ? (
                            <pre className="library-text plain" tabIndex={0}>
                                {item.text}
                            </pre>
                        ) : (
                            <Code code={item.text} label={ending} />
                        )}
                    </>
                ))}
        </div>
    );
}

/** The prompt, the seed and the rest, which stay here when the chat is gone. */
function HowMade({ made }: { made: NonNullable<LibraryItem["made"]> }) {
    const negative = String(made.data?.["Negative prompt"] ?? "");

    const facts = [
        ...Object.entries(made.data ?? {}).filter(([name]) => !made.read || name !== "Negative prompt"),
        ...(made.seconds ? [["Time taken", timeTaken(made.seconds)]] : []),
        ...(made.tag ? [["Id in its chat", `#${made.tag}`]] : []),
        ...(made.from?.length ? [["Edited from", made.from.map((p) => `#${p.tag}`).join(", ")]] : [])
    ];

    return (
        <Fold id="how-made" title="How it was made" className="how-made" note={made.prompt || made.label}>
            {made.partial && (
                <p className="hint">
                    This picture is not finished.{" "}
                    {made.note === "Stopped." ? "You stopped it while it was being made." : made.note}
                </p>
            )}
            {made.read && (
                <p className="hint">
                    Read from the file, which says it was made with {made.title}.
                    {made.graph &&
                        " It has only a graph of nodes, so the prompt is worked out from that and can be incomplete."}
                </p>
            )}
            {made.prompt && <Code code={made.prompt} label="prompt" />}
            {made.read && negative && <Code code={negative} label="Negative prompt" />}
            {facts.length > 0 && <MadeFacts facts={facts} />}
        </Fold>
    );
}

/** A file the model wrote, below the steps of its reply. */
export function WroteItem({ item, onOpen }: { item: { id: string; path: string }; onOpen: (id: string) => void }) {
    return (
        <button
            type="button"
            className="wrote-item"
            title={`Open ${item.path} in the Library`}
            onClick={() => onOpen(item.id)}
        >
            <Icon name="text" size={16} />
            <span>
                <b>{nameOf(item.path)}</b>
                <small>{folderOf(item.path) || "Library"}</small>
            </span>
        </button>
    );
}
