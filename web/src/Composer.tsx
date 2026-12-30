import { useClosing } from "./hooks";
import { flushDrafts, heldDraft, holdDraft, loadDrafts } from "./drafts";
import { CHARS_PER_TOKEN, IMAGE_TOKENS } from "./tokens";
import { Icon } from "./icons";
import { useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Attachments, goesAlong, WholeContext, withPrompt } from "./Attachments";
import { ContextBreakdown, short } from "./ContextBreakdown";
import { MenuContext, type MenuItem } from "./ContextMenu";
import { isChatFile } from "./chatFile";
import { isChatZip } from "./ImportDialog";
import type { Command } from "./commands";
import { readSlash, takesMore } from "./slash";
import { dropFile, upload, uploadAll } from "./upload";
import { ATTACH } from "./LibraryView";
import {
    CARRIED,
    hide,
    loadNames,
    NAME,
    nameInMessage,
    namesNow,
    show,
    tagOf,
    useNames,
    WHOLE,
    type Named
} from "./named";
import { cutTags, partOf, readTag, USE, type Choice, type Made, type Use } from "./tags";
import type { Attachment, ChatSize, MadePart, MarkPart, WholeFlags } from "./types";
import { roughly } from "./tokens";
import { IconButton } from "./ui";

function Meter({
    size,
    draft,
    onDetails,
    onCompact
}: {
    size: ChatSize | null;
    draft: number;
    onDetails: () => void;
    onCompact?: () => void;
}) {
    const [open, setOpen] = useState(false);
    const ref = useRef<HTMLDivElement>(null);

    useClosing(open, ref, () => setOpen(false));

    if (!size?.context_length || !size.room) {
        return null;
    }

    const mine = Math.round(draft * size.scale);
    const used = size.tokens + mine;
    const over = used > size.room;
    const near = used > size.room * 0.85;

    const warning =
        size.compact && !size.live && (size.left_out > 0 || over)
            ? "The oldest messages will become notes"
            : size.left_out > 0
              ? "The oldest messages are left out"
              : over && !size.live
                ? "Too long: the oldest messages will be left out"
                : near
                  ? size.live
                      ? `${short(Math.max(0, size.context_length - used))} left`
                      : "Almost full"
                  : "";

    const label = `${size.live ? "Now about" : "About"} ${used.toLocaleString()} of ${size.context_length.toLocaleString()} tokens`;

    return (
        <div
            className={`meter ${near ? "near" : ""}`}
            ref={ref}
            data-tip={`Context\n${label}. Click to see what fills it.`}
        >
            <span
                role="meter"
                aria-label="Context used"
                aria-valuemin={0}
                aria-valuemax={size.context_length}
                aria-valuenow={Math.min(used, size.context_length)}
                aria-valuetext={label}
                style={{ "--done": `${Math.min(100, (used / size.context_length) * 100)}%` } as React.CSSProperties}
            />
            <small>
                {warning && <span>{warning}</span>}
                <span>
                    {short(used)} / {short(size.context_length)}
                </span>
            </small>
            <button
                type="button"
                aria-label="Show what fills the context"
                aria-expanded={open}
                onClick={() => setOpen(!open)}
            />
            {open && (
                <section className="popover" role="dialog" aria-label="Context">
                    <h3>Context</h3>
                    <ContextBreakdown
                        size={size}
                        draft={mine}
                        onDetails={() => {
                            setOpen(false);
                            onDetails();
                        }}
                        onCompact={
                            onCompact &&
                            (() => {
                                setOpen(false);
                                onCompact();
                            })
                        }
                    />
                </section>
            )}
        </div>
    );
}

function savedFiles(key: string): (Attachment | MadePart)[] {
    try {
        return JSON.parse(sessionStorage.getItem(key) ?? "[]") as (Attachment | MadePart)[];
    } catch {
        return [];
    }
}

const NOTHING: Named[] = [];

/** What no notes can make smaller. */
const STAYS = [
    "Your system prompt",
    "App instructions",
    "Visual instructions",
    "Plugins",
    "Tools",
    "Notes from tool servers",
    "Project instructions"
];

export function Composer({
    guard,
    passing,
    made,
    chatId,
    running,
    blind,
    size,
    sendKey,
    pasteLimit,
    children,
    onSend,
    onStop,
    onError,
    onDetails,
    onCompact,
    onChatText,
    commands,
    onPalette,
    onLook
}: {
    /** The workspace, if it has a password. */
    guard: string | null;
    /** The chat is kept nowhere. */
    passing: boolean;
    /** What can be attached or named here. */
    made: Made[];
    chatId: string | null;
    running: boolean;
    blind: boolean;
    size: ChatSize | null;
    /** Opens the command palette with this typed. */
    onPalette: (start: string) => void;
    sendKey: "enter" | "ctrl";
    /** Longer pasted text becomes a file. */
    pasteLimit: number;
    onSend: (text: string, files: (Attachment | MadePart | MarkPart)[]) => Promise<boolean>;
    onStop: () => void;
    onError: (text: string) => void;
    onDetails: () => void;
    onCompact?: () => void;
    /** A chat was dropped or pasted, to open it. */
    onChatText: (chat: string | File) => void;
    /** For a slash at the start. */
    commands: () => Command[];
    /** The menu for how this box looks. */
    onLook: MenuItem[];
    children: ReactNode;
}) {
    const openMenu = useContext(MenuContext);
    const key = `draft:${chatId ?? "new"}`;

    /** What is in the Library, by name. The box has the names, and what is kept or sent has the ids. */
    const library = useNames() ?? NOTHING;
    const known = useRef(library);

    // Behind a password nothing stays in the browser. What was there before there was one goes over to the server.
    const [text, setText] = useState(() =>
        show(
            (guard && heldDraft(guard, chatId)?.text) || (guard && !chatId ? "" : (sessionStorage.getItem(key) ?? "")),
            library
        )
    );

    const [files, setFiles] = useState(
        () =>
            (guard && (heldDraft(guard, chatId)?.files as (Attachment | MadePart)[] | undefined)) ||
            (guard && !chatId ? [] : savedFiles(`files:${key}`))
    );

    const latest = useRef({ text, files });

    latest.current = { text, files };

    useEffect(() => {
        if (!guard) {
            return;
        }

        if (chatId) {
            sessionStorage.removeItem(key);
            sessionStorage.removeItem(`files:${key}`);
        }

        let here = true;

        void loadDrafts(guard).then(() => {
            const kept = heldDraft(guard, chatId);

            if (!here || !kept || latest.current.text || latest.current.files.length) {
                return;
            }

            setText(show(kept.text, known.current));
            setFiles(kept.files as (Attachment | MadePart)[]);
        });

        return () => {
            here = false;
            flushDrafts();
        };
    }, []);

    useEffect(() => {
        if (guard) {
            holdDraft(guard, chatId, { text: hide(text, library), files }, !passing);
        }
    }, [text, files]);

    /** What was chosen for texts of the Library that the message names, by their id. */
    const [marks, setMarks] = useState<Record<string, WholeFlags>>(() => {
        try {
            return guard
                ? {}
                : (JSON.parse(sessionStorage.getItem(`whole:${key}`) ?? "{}") as Record<string, WholeFlags>);
        } catch {
            return {};
        }
    });

    useEffect(() => {
        if (guard) {
            return;
        }

        if (Object.keys(marks).length) {
            sessionStorage.setItem(`whole:${key}`, JSON.stringify(marks));
        } else {
            sessionStorage.removeItem(`whole:${key}`);
        }
    }, [marks, key, guard]);

    const { limit, length } = useContext(WholeContext);
    const [uploading, setUploading] = useState(0);
    const [dragging, setDragging] = useState<"files" | "named" | null>(null);
    const box = useRef<HTMLTextAreaElement>(null);

    const picker = useRef<HTMLInputElement>(null);
    const under = useRef<HTMLDivElement>(null);

    useLayoutEffect(() => {
        const el = box.current!;
        let width = el.clientWidth;

        const fit = () => {
            el.style.height = "auto";
            el.style.height = `${el.scrollHeight}px`;
        };

        fit();

        // The page can begin in a window that is still very narrow, where even the hint takes many lines.
        const watch = new ResizeObserver(() => {
            if (el.clientWidth !== width) {
                width = el.clientWidth;
                fit();
            }
        });

        watch.observe(el);
        return () => watch.disconnect();
    }, [text]);

    useEffect(() => {
        if (guard) {
            return;
        }

        try {
            if (files.length) {
                sessionStorage.setItem(`files:${key}`, JSON.stringify(files));
            } else {
                sessionStorage.removeItem(`files:${key}`);
            }
        } catch {
            // Too large to keep over a reload. It is still attached.
        }
    }, [files, key, guard]);

    // Something got another name, or the names have just come.
    useEffect(() => {
        const before = known.current;

        known.current = library;

        if (before !== library) {
            setText((now) => show(hide(now, before), library));
        }
    }, [library]);

    const change = (value: string) => {
        setText(value);

        if (guard) {
            return;
        }

        if (value) {
            sessionStorage.setItem(key, hide(value, library));
        } else {
            sessionStorage.removeItem(key);
        }
    };

    const add = async (list: File[]) => {
        setUploading((n) => n + list.length);

        await uploadAll(
            list,
            (part) => setFiles((old) => [...old, part]),
            onError,
            () => setUploading((n) => n - 1)
        );
    };

    /** Chats among the files are opened. The button for attaching still attaches them. */
    const receive = async (list: File[]) => {
        const rest: File[] = [];

        for (const file of list) {
            const text = /\.json$/i.test(file.name) ? await file.text() : "";

            if (isChatFile(text) || (await isChatZip(file))) {
                onChatText(file);
            } else {
                rest.push(file);
            }
        }

        if (rest.length) {
            await add(rest);
        }
    };

    const addRef = useRef(receive);

    addRef.current = receive;

    useEffect(() => {
        const take = (e: Event) => {
            const part = (e as CustomEvent<Attachment>).detail;

            setFiles((old) => (old.some((f) => f.type !== "made" && f.id === part.id) ? old : [...old, part]));
            box.current?.focus();
        };

        window.addEventListener(ATTACH, take);
        return () => window.removeEventListener(ATTACH, take);
    }, []);

    const [cursor, setCursor] = useState(0);
    const write = useRef((_from: number, _to: number, _text: string) => {});

    /** Through the box itself, so that Ctrl+Z takes it back. */
    write.current = (from, to, put) => {
        const el = box.current!;

        el.focus();
        el.setSelectionRange(from, to);

        if (!document.execCommand("insertText", false, put)) {
            el.setRangeText(put, from, to, "end");
            el.dispatchEvent(new Event("input", { bubbles: true }));
        }
    };

    /** A tag where the cursor is, with a space on each side. */
    const put = useRef((tag: string) => {
        const el = box.current!;
        const at = el.selectionEnd;
        const before = el.value.slice(0, at);
        const after = el.value.slice(at);

        write.current(at, at, `${before && !/\s$/.test(before) ? " " : ""}${tag}${/^\s/.test(after) ? "" : " "}`);
    });

    useEffect(() => {
        const take = (e: Event) => {
            const { as, message, extra, tag } = (e as CustomEvent<Use>).detail;
            const el = box.current!;

            if (as === "image") {
                setFiles((old) =>
                    old.some((f) => f.type === "made" && f.extra === extra)
                        ? old
                        : [...old, { type: "made", message, extra, tag }]
                );

                return el.focus();
            }

            put.current(`#${tag}`);
        };

        const name = async (e: Event) => {
            const id = (e as CustomEvent<string>).detail;
            const is = (i: Named) => i.id === id;

            const item = namesNow().find(is) ?? (await loadNames()).find(is);

            if (item) {
                put.current(tagOf(item));
            }
        };

        window.addEventListener(USE, take);
        window.addEventListener(NAME, name);

        const whole = (e: Event) =>
            setMarks((old) => ({ ...old, [(e as CustomEvent<string>).detail]: { whole: true } }));

        window.addEventListener(WHOLE, whole);

        return () => {
            window.removeEventListener(WHOLE, whole);
            window.removeEventListener(USE, take);
            window.removeEventListener(NAME, name);
        };
    }, []);

    // Files can be dropped anywhere. Without this the browser would leave the app to open them.
    useEffect(() => {
        let leaving: number | undefined;

        /** Files from outside, or something of the Library, which has its own use for both. */
        const what = (e: DragEvent) =>
            e.dataTransfer?.types.includes("Files")
                ? "files"
                : e.dataTransfer?.types.includes(CARRIED) &&
                    !(e.target as Element).closest?.(".library-page") &&
                    !document.querySelector("dialog[open]")
                  ? "named"
                  : null;

        const over = (e: DragEvent) => {
            const kind = what(e);

            if (!kind) {
                return;
            }

            e.preventDefault();

            if (kind === "named") {
                e.dataTransfer!.dropEffect = "copy";
            }

            setDragging(kind);
            clearTimeout(leaving);
            leaving = window.setTimeout(() => setDragging(null), 300);
        };

        const drop = (e: DragEvent) => {
            const kind = what(e);

            if (!kind) {
                return;
            }

            e.preventDefault();
            setDragging(null);

            if (kind === "named") {
                nameInMessage(e.dataTransfer!.getData(CARRIED));
            } else if (!document.querySelector("dialog[open]")) {
                void addRef.current([...e.dataTransfer!.files]);
            }
        };

        window.addEventListener("dragover", over);
        window.addEventListener("drop", drop);

        return () => {
            clearTimeout(leaving);
            window.removeEventListener("dragover", over);
            window.removeEventListener("drop", drop);
        };
    }, []);

    const paste = async (pasted: string) => {
        const at = box.current!.selectionStart;
        const end = box.current!.selectionEnd;

        setUploading((n) => n + 1);

        try {
            const used = files.filter((f) => f.name?.startsWith("Pasted text")).length;

            const part = await upload(
                new File([pasted], `Pasted text${used ? ` ${used + 1}` : ""}.txt`, { type: "text/plain" })
            );

            setFiles((old) => [...old, part]);
        } catch (error) {
            onError((error as Error).message);
            setText((now) => now.slice(0, at) + pasted + now.slice(end)); // Never lose it.
        }

        setUploading((n) => n - 1);
    };

    const putBack = (index: number) => {
        const file = files[index];

        if (file.type !== "file") {
            return;
        }

        const at = box.current!.selectionEnd;

        change(text.slice(0, at) + file.text + text.slice(at));
        setFiles(files.filter((_, i) => i !== index));
        box.current!.focus();
    };

    // --- pictures of this chat ---
    /** As they are right now. The box only keeps which ones they are. */
    const now = files.map((f) => {
        const one = f.type === "made" && made.find((m) => m.extra === f.extra);

        return one ? partOf(one) : f;
    });

    /** What stands in the box: after the name of a command, or everything. */
    const slash = readSlash(text, commands);
    const command = slash?.state === "rest" ? slash.command : null;
    const typed = slash?.state === "rest" ? slash.rest : text;

    const nameable = !command || !!command.ask?.files; // Commands that take pictures understand their names too.
    const rewrite = (next: string) => change(command ? `/${command.slash![0]} ${next}` : next);
    const pieces = cutTags(typed, nameable ? made : [], nameable ? library : []);

    const names = [
        ...new Map(pieces.flatMap((p) => (p.made ? [[p.made.extra, partOf(p.made, true)] as const] : []))).values()
    ];

    /** Texts of the Library go along with the message that names them, so they are shown like the others. */
    const texts = command
        ? []
        : [...new Set(pieces.flatMap((p) => p.item ?? []))]
              .filter((i) => i.kind === "text")
              .map((i): Extract<Attachment, { type: "file" }> => ({
                  type: "file",
                  id: i.id,
                  named: i.id,
                  name: i.name,
                  text: "",
                  size: i.size,
                  ...marks[i.id]
              }));

    const flag = (file: Attachment, flags: WholeFlags) => {
        if (file.type === "image") {
            setFiles((old) => withPrompt(old, file.id, !!flags.told));
            return;
        }

        const next = {
            ...(flags.whole !== undefined ? { whole: flags.whole, ...(flags.whole ? {} : { keep: false }) } : {}),
            ...(flags.keep !== undefined ? { keep: flags.keep, ...(flags.keep ? { whole: true } : {}) } : {})
        };

        if (file.named) {
            setMarks((old) => ({ ...old, [file.id!]: { ...old[file.id!], ...next } }));
        } else {
            setFiles((old) => old.map((f) => (f.type === "file" && f.id === file.id ? { ...f, ...next } : f)));
        }
    };

    const lost = now.some((f) => f.type === "made" && f.status !== "running" && !f.images?.length && made.length > 0);
    const waits = [...now, ...names].some((f) => f.type === "made" && f.status === "running");

    const remove = (index: number) => {
        if (index < files.length) {
            const file = files[index];

            if (file.type !== "made") {
                dropFile(file);
            }

            return setFiles(files.filter((_, i) => i !== index));
        }

        if (index >= files.length + names.length) {
            const item = texts[index - files.length - names.length].id!;

            setMarks((old) => {
                const { [item]: _, ...rest } = old;

                return rest;
            });

            return rewrite(
                pieces
                    .filter((p) => p.item?.id !== item)
                    .map((p) => p.text)
                    .join("")
                    .replace(/ {2,}/g, " ")
                    .trimStart()
            );
        }

        const gone = names[index - files.length].extra;

        rewrite(
            pieces
                .filter((p) => p.made?.extra !== gone)
                .map((p) => p.text)
                .join("")
                .replace(/ {2,}/g, " ")
                .trimStart()
        );
    };

    const [tagAt, setTagAt] = useState(0);
    const [tagClosed, setTagClosed] = useState<string | null>(null);

    const tagging =
        tagClosed === text || !nameable || (slash && !command) ? null : readTag(typed, cursor, made, library);

    const tagChosen = tagging?.items[Math.min(tagAt, tagging.items.length - 1)];

    useEffect(() => setTagAt(0), [text]);

    useEffect(() => {
        document.getElementById("tag-at")?.scrollIntoView({ block: "nearest" });
    }, [tagChosen?.key]);

    const pickTag = (m: Choice) =>
        write.current(
            tagging!.from,
            cursor,
            `#${m.tag}${tagging!.prefixes || /^\s/.test(typed.slice(cursor)) ? "" : " "}`
        );

    // --- slash commands ---
    const [at, setAt] = useState(0);
    const [closed, setClosed] = useState<string | null>(null); // The text for which the list was closed with Escape.
    const items = slash && closed !== text ? slash.items : null;
    const chosen = items?.[Math.min(at, items.length - 1)];

    useEffect(() => setAt(0), [text]);

    useEffect(() => {
        document.getElementById("slash-at")?.scrollIntoView({ block: "nearest" });
    }, [chosen]);

    /** Runs it, or puts it into the box when it wants more. */
    const pick = (c: Command | undefined) => {
        if (!c || c.off) {
            return;
        }

        if (takesMore(c)) {
            change(`/${c.slash![0]} `);
        } else {
            change(slash?.state === "name" ? (slash.after ?? "") : "");
            c.run?.();
        } // What it does not take stays in the box.

        box.current!.focus();
    };

    /** The list of a command was closed. It is still a command, so it opens again and nothing is sent. */
    const shut = !!slash?.items && closed === text;

    const ready =
        !shut &&
        !(slash?.state === "name" && !items?.length) &&
        (command
            ? !command.off &&
              (items ? !!chosen : !!slash && slash.state === "rest" && (!!command.ask?.empty || !!slash.rest.trim()))
            : items?.length
              ? !chosen?.off
              : !!text.trim() || files.length > 0) &&
        !uploading &&
        !lost;

    const elsewhere = slash?.state === "name" && slash.elsewhere ? slash : null;

    /** What was typed after the name stays in the box. */
    const toPalette = () => {
        change(elsewhere!.after ?? "");
        onPalette(`>${elsewhere!.query}`);
    };

    const send = async (asText = false) => {
        if (shut) {
            return setClosed(null);
        }

        if (elsewhere && !asText) {
            return toPalette();
        }

        if (!ready && !asText) {
            return;
        }

        if (items?.length) {
            return pick(chosen);
        }

        if (command && slash?.state === "rest") {
            if (!command.ask) {
                return;
            }

            const given = command.ask.files ? files.filter((f) => f.type !== "made") : [];
            const [was, had] = [text, files];

            const picked = command.ask.files
                ? files.flatMap((f) => (f.type === "made" && !typed.includes(`#${f.tag}`) ? [`#${f.tag}`] : []))
                : []; // Pictures of this chat go by their names.

            change("");

            if (command.ask.files) {
                setFiles([]);
            }

            if (
                (await command.ask.run(hide([...picked, slash.rest.trim()].join(" ").trim(), library), given)) === false
            ) {
                change(was);
                setFiles(had);
            } // It did not work, so nothing typed is lost.

            return;
        }

        const [oldText, oldFiles, oldMarks] = [text, files, marks];

        change("");
        setFiles([]);
        setMarks({});

        if (
            !(await onSend(hide(oldText, library), [
                ...oldFiles,
                ...texts.flatMap((t): MarkPart[] =>
                    t.whole ? [{ type: "whole", id: t.id!, name: t.name, ...(t.keep ? { keep: true } : {}) }] : []
                )
            ]))
        ) {
            change(oldText);
            setFiles(oldFiles);
            setMarks(oldMarks);
        }
    };

    const draft =
        text.length / CHARS_PER_TOKEN +
        files.reduce(
            (n, f) =>
                n +
                (f.type !== "file"
                    ? IMAGE_TOKENS
                    : goesAlong({ length: f.text.length, whole: f.whole }, limit) / CHARS_PER_TOKEN),
            0
        ) +
        [...new Set(pieces.flatMap((p) => p.item ?? []))].reduce(
            (n, i) =>
                n +
                (i.kind === "image"
                    ? IMAGE_TOKENS
                    : goesAlong({ length: i.size, whole: marks[i.id]?.whole }, limit) / CHARS_PER_TOKEN),
            0
        );

    // Notes can make room for a whole file, but not in what always goes along.
    const whole =
        [...files, ...texts].reduce(
            (n, f) => n + (f.type === "file" && f.whole ? (f.size ?? f.text.length) / CHARS_PER_TOKEN : 0),
            0
        ) * (size?.scale ?? 1);

    const stays =
        size?.groups.reduce(
            (n, g) =>
                n +
                (STAYS.includes(g.name)
                    ? g.tokens
                    : (g.files?.reduce((m, f) => m + (f.keep || f.always ? f.tokens : 0), 0) ?? 0)),
            0
        ) ?? 0;

    const free = (size?.room ?? (length ? length - Math.min(4096, Math.floor(length / 4)) : 0)) - stays;
    const tooMuch = whole && (size?.room || length) ? whole - free : 0;

    const submitLabel = command
        ? `Run /${command.slash![0]}`
        : items?.length
          ? `Choose ${chosen!.title}`
          : `${running || waits ? "Add to the queue" : "Send"} (${sendKey === "enter" ? "Enter" : "Ctrl+Enter"})`;

    return (
        <form
            className={`composer ${dragging ? "dragging" : ""} ${running ? "queueing" : ""}`}
            onContextMenu={(e) => openMenu(e, onLook)}
            onSubmit={(e) => {
                e.preventDefault();
                void send();
            }}
        >
            <Attachments
                files={[...now, ...names, ...texts]}
                onRemove={remove}
                onPutBack={putBack}
                onFlag={command ? undefined : flag}
            />
            {tooMuch > 0 && (
                <p className="hint failed" role="status">
                    This does not fit: what goes along whole takes {roughly(Math.round(whole))} tokens,{" "}
                    {roughly(Math.round(tooMuch)).slice(1)} more than there can be room for. A whole file is never cut,
                    so nothing would be sent to the model.
                </p>
            )}
            {lost ? (
                <p className="hint" role="status">
                    There is no picture to send. Take it out, or run it again where it was made.
                </p>
            ) : (
                waits &&
                !command && (
                    <p className="hint" role="status">
                        What you send now waits in the queue until the picture is finished.
                    </p>
                )
            )}
            {blind && [...now, ...names].some((f) => f.type !== "file") && (
                <p className="hint">This model cannot see images. It is only told their names.</p>
            )}
            {uploading > 0 && (
                <p className="hint" role="status">
                    Adding {uploading === 1 ? "a file" : `${uploading} files`}…
                </p>
            )}
            {items && (
                <div
                    className="slash-list"
                    id="slash-list"
                    role="listbox"
                    aria-label={command ? command.title.replace(/…$/, "") : "Commands"}
                >
                    {items.map((c, i) => (
                        <div
                            key={c.id}
                            id={c === chosen ? "slash-at" : undefined}
                            role="option"
                            aria-selected={c === chosen}
                            aria-disabled={!!c.off}
                            onPointerMove={() => c !== chosen && setAt(i)}
                            onMouseDown={(e) => e.preventDefault()}
                            onClick={() => pick(c)}
                        >
                            {!command && <b>/{c.slash![0]}</b>}
                            <span>
                                {c.title.replace(/…$/, "")}
                                {!command && c.ask && <i>{c.ask.placeholder}</i>}
                            </span>
                            <small>
                                {c.off ??
                                    (slash?.state === "name" && slash.after
                                        ? "Takes nothing more. The rest stays in the box."
                                        : c.hint)}
                            </small>
                            {c.on && <Icon name="check" size={14} />}
                            {!command && c.keys && <kbd>{c.keys}</kbd>}
                        </div>
                    ))}
                    {!items.length && (
                        <p className="hint" role="status">
                            {command ? (
                                "Nothing matches."
                            ) : elsewhere ? (
                                <>
                                    This is in the command palette.{" "}
                                    <button
                                        type="button"
                                        className="link"
                                        onMouseDown={(e) => e.preventDefault()}
                                        onClick={toPalette}
                                    >
                                        Open it there
                                    </button>{" "}
                                    <kbd>Enter</kbd>
                                </>
                            ) : (
                                <>
                                    There is no such command here, so nothing is sent.{" "}
                                    <button
                                        type="button"
                                        className="link"
                                        onMouseDown={(e) => e.preventDefault()}
                                        onClick={() => void send(true)}
                                    >
                                        Send it as a message
                                    </button>
                                </>
                            )}
                        </p>
                    )}
                    {!!items.length && (
                        <p className="palette-foot">
                            <kbd>↑↓</kbd> choose <kbd>Tab</kbd> complete <kbd>Enter</kbd>{" "}
                            {chosen && takesMore(chosen) ? "go on" : "run"} <kbd>Esc</kbd> close
                        </p>
                    )}
                </div>
            )}
            {tagging?.prefixes && (
                <div className="slash-list tag-prefixes" role="listbox" aria-label="What a # can name">
                    {tagging.items.map((m, i) => (
                        <div
                            key={m.key}
                            id={m.key === tagChosen?.key ? "tag-at" : undefined}
                            role="option"
                            aria-selected={m.key === tagChosen?.key}
                            onPointerMove={() => m.key !== tagChosen?.key && setTagAt(i)}
                            onMouseDown={(e) => e.preventDefault()}
                            onClick={() => pickTag(m)}
                        >
                            <kbd>#{m.tag}</kbd> {m.label}
                        </div>
                    ))}
                    <p>or type a name</p>
                </div>
            )}
            {tagging && !tagging.prefixes && (
                <div className="slash-list tag-list" id="tag-list" role="listbox" aria-label="What can be named">
                    {tagging.items.map((m, i) => (
                        <div
                            key={m.key}
                            id={m.key === tagChosen?.key ? "tag-at" : undefined}
                            role="option"
                            aria-selected={m.key === tagChosen?.key}
                            onPointerMove={() => m.key !== tagChosen?.key && setTagAt(i)}
                            onMouseDown={(e) => e.preventDefault()}
                            onClick={() => pickTag(m)}
                        >
                            {m.image ? <img src={m.image} alt="" /> : <Icon name={m.icon} size={18} />}
                            <span>{m.label}</span>
                            <small>{m.note}</small>
                        </div>
                    ))}
                    <p className="palette-foot">
                        <kbd>↑↓</kbd> choose <kbd>Enter</kbd> name it <kbd>Esc</kbd> close
                    </p>
                </div>
            )}
            <div className="composer-text">
                {command && (
                    <span className="slash-chip" title={command.off ?? command.title}>
                        /{command.slash![0]}
                    </span>
                )}
                <div className="composer-box">
                    {/* Colours the tags. The words themselves are those of the box above it, so writing, undo and spell checking stay as they are. */}
                    {pieces.some((p) => p.made || p.item) && (
                        <div className="composer-tags" ref={under} aria-hidden="true">
                            {pieces.map((p) => (p.made || p.item ? <mark key={p.at}>{p.text}</mark> : p.text))}
                            {"\n"}
                        </div>
                    )}
                    <textarea
                        ref={box}
                        id="composer"
                        rows={1}
                        value={typed}
                        autoFocus
                        aria-label="Message"
                        aria-autocomplete="list"
                        aria-controls={items ? "slash-list" : undefined}
                        aria-activedescendant={chosen ? "slash-at" : undefined}
                        placeholder={
                            command
                                ? (command.off ?? command.ask?.placeholder ?? "Type to find one")
                                : dragging === "named"
                                  ? "Drop to name it here"
                                  : dragging
                                    ? "Drop to attach"
                                    : running
                                      ? "Write the next message. The model gets it as soon as it can."
                                      : "Write a message, or / for commands"
                        }
                        onScroll={(e) => {
                            if (under.current) {
                                under.current.scrollTop = e.currentTarget.scrollTop;
                            }
                        }}
                        onSelect={(e) => setCursor(e.currentTarget.selectionEnd)}
                        onChange={(e) => {
                            setCursor(e.target.selectionEnd);
                            rewrite(e.target.value);
                        }}
                        onPaste={(e) => {
                            // Copied cells and pages come with a picture of themselves; their text is what is wanted.
                            const pasted = e.clipboardData.getData("text/plain");

                            if (isChatFile(pasted)) {
                                e.preventDefault();
                                return onChatText(pasted);
                            }

                            if (pasteLimit && pasted.length > pasteLimit) {
                                e.preventDefault();
                                return void paste(pasted);
                            }

                            if (!e.clipboardData.files.length || e.clipboardData.types.includes("text/plain")) {
                                return;
                            }

                            e.preventDefault();
                            void receive([...e.clipboardData.files]);
                        }}
                        onKeyDown={(e) => {
                            if (e.nativeEvent.isComposing) {
                                return;
                            }

                            const plain = !e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey;

                            const taken = () => {
                                e.preventDefault();
                                e.stopPropagation();
                            };

                            if (tagging && plain) {
                                const move = { ArrowDown: 1, ArrowUp: -1 }[e.key];

                                if (move) {
                                    taken();
                                    return setTagAt(
                                        (Math.min(tagAt, tagging.items.length - 1) + move + tagging.items.length) %
                                            tagging.items.length
                                    );
                                }

                                if (e.key === "Escape") {
                                    taken();
                                    return setTagClosed(text);
                                }

                                if (e.key === "Tab" || e.key === "Enter") {
                                    taken();
                                    return pickTag(tagChosen!);
                                }
                            }

                            // A tag goes as a whole. The browser itself deletes what is selected.
                            if (
                                plain &&
                                (e.key === "Backspace" || e.key === "Delete") &&
                                e.currentTarget.selectionStart === e.currentTarget.selectionEnd
                            ) {
                                const at = e.currentTarget.selectionEnd;

                                const tag = pieces.find(
                                    (p) =>
                                        (p.made || p.item) &&
                                        (e.key === "Backspace"
                                            ? p.at < at && at <= p.at + p.text.length
                                            : p.at <= at && at < p.at + p.text.length)
                                );

                                if (tag) {
                                    e.currentTarget.setSelectionRange(tag.at, tag.at + tag.text.length);
                                }
                            }

                            if (items && plain) {
                                const move = { ArrowDown: 1, ArrowUp: -1 }[e.key];

                                if (move && items.length) {
                                    taken();
                                    return setAt((Math.min(at, items.length - 1) + move + items.length) % items.length);
                                }

                                if (e.key === "Escape") {
                                    taken();
                                    return setClosed(text);
                                }

                                if (e.key === "Tab" && chosen) {
                                    taken();
                                    return command || takesMore(chosen) ? pick(chosen) : change(`/${chosen.slash![0]}`);
                                }

                                if (e.key === "Enter" && items.length) {
                                    taken();
                                    return pick(chosen);
                                } // Also when Ctrl+Enter sends.
                            }

                            // At the start of what follows, the command itself is what is before the cursor.
                            if (
                                command &&
                                slash?.state === "rest" &&
                                e.key === "Backspace" &&
                                plain &&
                                !e.currentTarget.selectionStart &&
                                !e.currentTarget.selectionEnd
                            ) {
                                taken();
                                return change(slash.rest || `/${command.slash![0]}`);
                            }

                            if (
                                e.key === "Enter" &&
                                (sendKey === "enter" ? !e.shiftKey : e.ctrlKey || e.metaKey) &&
                                !e.nativeEvent.isComposing
                            ) {
                                e.preventDefault();

                                if (ready) {
                                    e.stopPropagation();
                                } // Ctrl+Enter is for this message then, not for a tool that asks.

                                void send();
                            }
                        }}
                    />
                </div>
            </div>
            <div className="composer-row">
                <input
                    ref={picker}
                    type="file"
                    multiple
                    hidden
                    aria-label="Files to attach"
                    onChange={(e) => {
                        void add([...(e.target.files ?? [])]);
                        e.target.value = "";
                    }}
                />
                <IconButton
                    icon="clip"
                    label="Attach images or text files"
                    data-tip="Attach images or text files"
                    className="attach"
                    onClick={() => picker.current!.click()}
                />
                {children}
                <Meter size={size} draft={Math.round(draft)} onDetails={onDetails} onCompact={onCompact} />
                {/* Both stay on the page, so that they can glide in and out. */}
                <IconButton
                    icon="stop"
                    label="Stop (Esc)"
                    className={`round ${running ? "" : "away"}`}
                    disabled={!running}
                    onClick={onStop}
                />
                <button
                    type="submit"
                    className={`icon-button round submit ${running ? "to-queue" : ""} ${running && !ready ? "away" : ""}`}
                    disabled={!ready}
                    aria-label={submitLabel}
                    title={submitLabel}
                >
                    <Icon name="send" size={18} />
                    <Icon name="queue" size={17} />
                </button>
            </div>
        </form>
    );
}
