import { useEffect, useMemo, useState } from "react";
import { api, download } from "./api";
import { picturesIn, without, type FileChat, type Pictures } from "./chatFile";
import { megabytes, PickChat } from "./PickChat";
import { Dialog, Switch } from "./ui";

/** Chooses what of a chat goes into a file that can be imported again. */
export function ExportDialog({ id, name, onClose }: { id: string; name: string; onClose: () => void }) {
    const [file, setFile] = useState<{ chat: FileChat; pictures: Pictures } | null>(null);
    const [left, setLeft] = useState<ReadonlySet<string>>(new Set());
    const [pack, setPack] = useState<boolean | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");

    useEffect(() => {
        api<{ chat: FileChat; sizes: Record<string, number> }>("GET", `/chats/${id}/export`).then(
            (r) =>
                setFile({
                    chat: r.chat,
                    pictures: Object.fromEntries(Object.entries(r.sizes).map(([n, size]) => [n, { size }]))
                }),
            (e: Error) => setError(e.message)
        );
    }, [id]);

    const chosen = useMemo(() => {
        if (!file) {
            return null;
        }

        const less = without(file.chat, left);
        const pictures = picturesIn(less).filter((p) => !left.has(p.name) && p.name in file.pictures);

        return {
            empty: !less.messages.length,
            text: new Blob([JSON.stringify(less)]).size,
            pictures: pictures.length,
            bytes: pictures.reduce((n, p) => n + file.pictures[p.name].size, 0)
        };
    }, [file, left]);

    // On by itself as long as there are pictures, until the user decides.
    const packed = pack ?? !!chosen?.pictures;

    const save = async () => {
        setBusy(true);
        setError("");

        try {
            await download(`/chats/${id}/export`, { left: [...left], pack: packed }, `chat.${packed ? "zip" : "json"}`);
            onClose();
        } catch (e) {
            setError((e as Error).message);
            setBusy(false);
        }
    };

    return (
        <Dialog wide title={`Export “${name}”`} onClose={onClose} className="import-dialog">
            {file ? (
                <PickChat chat={file.chat} pictures={file.pictures} left={left} onLeft={setLeft} />
            ) : (
                <p className="picker hint" role="status">
                    {error ? "" : "Looking through the chat…"}
                </p>
            )}
            <Switch
                label="Pack it as a ZIP file"
                hint="Smaller, with the pictures as ordinary files in it. Without it you get one JSON file, where pictures are text (Base64) and take a third more. Both can be imported again."
                checked={packed}
                onChange={setPack}
            />
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <footer>
                {chosen && (
                    <span className="hint">
                        About{" "}
                        {megabytes(packed ? chosen.bytes + chosen.text / 4 : chosen.text + (chosen.bytes * 4) / 3)}
                        {chosen.pictures
                            ? `, with ${chosen.pictures} picture${chosen.pictures === 1 ? "" : "s"}`
                            : ", without pictures"}
                    </span>
                )}
                <button type="button" onClick={onClose}>
                    Cancel
                </button>
                <button
                    type="button"
                    className="primary"
                    disabled={busy || !chosen || chosen.empty}
                    onClick={() => void save()}
                >
                    {busy ? "Writing…" : packed ? "Export as ZIP" : "Export as JSON"}
                </button>
            </footer>
        </Dialog>
    );
}
