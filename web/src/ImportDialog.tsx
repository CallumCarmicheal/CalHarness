import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { chatsOf, picturesIn, without, type FileChat, type FileMessage, type Pictures } from "./chatFile";
import { megabytes, PickChat } from "./PickChat";
import { Dialog, Switch } from "./ui";
import { useMe } from "./Users";
import { unzip } from "./zip";

export interface ChatFile {
    chat: FileChat;
    missing: string[];
    from: string;
    pictures: Pictures;
}

/** What is sent: the chat, what stays behind, and the pictures that go along. */
export interface Ready {
    chat: FileChat;
    left: string[];
    pictures: Blob[];
    anyway: boolean;
}

/** The same as MAX_IMPORT on the server, which checks it again. */
const LIMIT = 64_000_000;

const TEXT_LIMIT = 400_000_000;
const PICTURE_LIMIT = 25 * 1024 * 1024;

const isZip = async (file: Blob) => (await file.slice(0, 4).text()) === "PK\u0003\u0004";

/** Whether a ZIP file holds a chat, so that it is opened and not attached. */
export const isChatZip = async (file: File) =>
    /\.zip$/i.test(file.name) &&
    (await isZip(file)) &&
    unzip(file).then(
        (all) => all.some((e) => /(^|\/)chat\.json$/.test(e.name)),
        () => false
    );

async function fromZip(file: Blob, neither: string): Promise<{ text: string; pictures: Pictures }> {
    const all = await unzip(file);
    const main = all.find((e) => /(^|\/)chat\.json$/.test(e.name));

    if (!main) {
        throw new Error(neither);
    }

    const folder = `${main.name.slice(0, -"chat.json".length)}media/`;
    const pictures: Pictures = {};

    for (const e of all) {
        if (!e.name.startsWith(folder) || e.name.endsWith("/")) {
            continue;
        }

        const blob = await e.read(PICTURE_LIMIT);

        pictures[e.name.slice(folder.length)] = { size: blob.size, blob };
    }

    return { text: await (await main.read(TEXT_LIMIT)).text(), pictures };
}

function fromText(files: unknown): Pictures {
    const out: Pictures = {};

    for (const [name, encoded] of Object.entries(files ?? {})) {
        try {
            const blob = new Blob([Uint8Array.from(atob(encoded as string), (c) => c.charCodeAt(0))]);

            out[name] = { size: blob.size, blob };
        } catch {
            /* A damaged picture is said to be missing where it was. */
        }
    }

    return out;
}

/** What a file holds, before it becomes a chat. The server knows how to read a conversation of LM Studio. */
export async function readChatFile(
    source: string | File,
    name = source instanceof File ? source.name : "This"
): Promise<ChatFile> {
    const neither = `${name} is neither a chat exported from CalHarness nor a conversation of LM Studio.`;
    const zipped = source instanceof File && (await isZip(source)) ? await fromZip(source, neither) : null;
    let data;

    try {
        data = JSON.parse(zipped?.text ?? (source instanceof File ? await source.text() : (source as string)));
    } catch {
        /* handled below */
    }

    if (!Array.isArray(data?.messages)) {
        throw new Error(neither);
    }

    if (!("format" in data)) {
        return {
            ...(await api<{ chat: FileChat; missing: string[] }>("POST", "/chats/convert", data)),
            from: "LM Studio",
            pictures: {}
        };
    }

    const fine = (c: FileChat | null) =>
        Array.isArray(c?.messages) &&
        c.messages.every(
            (m: FileMessage | null) => typeof m?.id === "string" && Array.isArray(m.parts) && m.parts.every(Boolean)
        );

    if (
        !fine(data) ||
        (data.agents &&
            !(
                Array.isArray(data.agents) &&
                data.agents.every((a: FileChat) => typeof a?.id === "string" && a.chat && fine(a))
            ))
    ) {
        throw new Error(`${name} is damaged.`);
    }

    const { media, ...chat } = data;

    return { chat, missing: [], from: "CalHarness", pictures: zipped?.pictures ?? fromText(media) };
}

const encoded = (blob: Blob) =>
    new Promise<string>((done, failed) => {
        const reader = new FileReader();

        reader.onload = () => done((reader.result as string).split(",", 2)[1] ?? "");
        reader.onerror = () => failed(new Error("A picture could not be read."));
        reader.readAsDataURL(blob);
    });

/** The pictures go first and one by one, so a large file never has to be in one request. */
export async function sendChat<T>(file: Ready): Promise<T> {
    for (const picture of file.pictures) {
        await api("POST", "/chats/import/picture", { data: await encoded(picture) });
    }

    return api<T>("POST", "/chats/import", { ...file.chat, left: file.left, anyway: file.anyway });
}

const NOTHING: ReadonlySet<string> = new Set();

/** Asks once for everything that was dropped, pasted or picked. */
export function ImportDialog({
    files,
    onImport,
    onClose
}: {
    files: ChatFile[];
    onImport: (file: Ready, postProcess: boolean) => Promise<unknown>;
    onClose: () => void;
}) {
    const { admin } = useMe();
    const [post, setPost] = useState(true);
    const [anyway, setAnyway] = useState(false);
    const [left, setLeft] = useState<Record<number, ReadonlySet<string>>>({});
    const [titles, setTitles] = useState<Record<number, string>>({});
    const [at, setAt] = useState(0);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const done = useRef(new Set<number>()); // So that none comes twice after one of them failed.
    const go = useRef<HTMLButtonElement>(null);

    useEffect(() => go.current?.focus(), []); // After the dialog has opened, which gives it to the first button.
    useEffect(() => setAt(files.length - 1), [files.length]);
    const titleOf = (i: number) => titles[i] ?? files[i].chat.chat?.title ?? "";

    const chosen = useMemo(
        () =>
            files.map((f, i) => {
                const gone = left[i] ?? NOTHING;
                const less = without(f.chat, gone);

                const pictures = picturesIn(less)
                    .filter((p) => !gone.has(p.name) && f.pictures[p.name]?.blob)
                    .map((p) => f.pictures[p.name].blob!);

                return {
                    empty: !less.messages.length,
                    pictures,
                    size: new Blob([JSON.stringify(less)]).size + pictures.reduce((n, p) => n + p.size, 0),
                    agents: chatsOf(less).length - 1
                };
            }),
        [files, left]
    );

    const going = chosen.flatMap((c, i) => (c.empty ? [] : [i]));
    const large = going.filter((i) => chosen[i].size > LIMIT);

    const many = files.length > 1;
    const i = Math.min(at, files.length - 1);

    const run = async () => {
        setBusy(true);
        setError("");

        try {
            for (const n of going) {
                if (done.current.has(n)) {
                    continue;
                }

                const { chat } = files[n];

                // A title the user wrote is not replaced by one the model finds.
                const named =
                    titles[n] === undefined
                        ? chat
                        : { ...chat, chat: { ...chat.chat, title: titles[n], unnamed: !titles[n].trim() } };

                await onImport(
                    { chat: named, left: [...(left[n] ?? NOTHING)], pictures: chosen[n].pictures, anyway },
                    post
                );

                done.current.add(n);
            }

            onClose();
        } catch (e) {
            setError((e as Error).message);
            setBusy(false);
        }
    };

    return (
        <Dialog
            wide
            title={many ? `Import ${files.length} chats` : `Import a chat from ${files[0].from}`}
            onClose={onClose}
            className="import-dialog"
        >
            {many && (
                <div className="pick-files" role="tablist" aria-label="Chats">
                    {files.map((_, n) => (
                        <button key={n} type="button" role="tab" aria-selected={n === i} onClick={() => setAt(n)}>
                            {titleOf(n) || "Untitled chat"}
                        </button>
                    ))}
                </div>
            )}
            <PickChat
                key={i}
                chat={files[i].chat}
                pictures={files[i].pictures}
                missing={files[i].missing}
                left={left[i] ?? NOTHING}
                title={titleOf(i)}
                onLeft={(next) => setLeft({ ...left, [i]: next })}
                onTitle={(title) => setTitles({ ...titles, [i]: title })}
            />
            <Switch
                label="Post process"
                hint="Your model writes a recap, short summaries of the thoughts and tool calls, and a title if there is none. This runs in the background after the import."
                checked={post}
                onChange={setPost}
            />
            {!!large.length && (
                <div className="too-large" role="note">
                    <p>
                        {many ? `“${titleOf(large[0]) || "Untitled chat"}” has` : "This has"}{" "}
                        {megabytes(chosen[large[0]].size)}, and the limit is {megabytes(LIMIT)}.{" "}
                        {admin
                            ? "Leave some pictures out, or import it all the same."
                            : "Leave some pictures out, or ask an administrator to import it."}
                    </p>
                    {admin && (
                        <label>
                            <input type="checkbox" checked={anyway} onChange={(e) => setAnyway(e.target.checked)} />
                            Import anyway
                        </label>
                    )}
                </div>
            )}
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <footer>
                <button type="button" onClick={onClose}>
                    Cancel
                </button>
                <button
                    type="button"
                    ref={go}
                    className="primary"
                    disabled={busy || !going.length || (!!large.length && !(admin && anyway))}
                    onClick={() => void run()}
                >
                    {busy ? "Importing…" : going.length > 1 ? `Import ${going.length} chats` : "Import"}
                </button>
            </footer>
        </Dialog>
    );
}
