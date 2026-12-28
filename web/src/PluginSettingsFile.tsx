import { useRef, useState } from "react";
import { api, saveText } from "./api";
import { pluginText, readPluginFile, toSave } from "./pluginFile";
import type { Plugin, PluginList } from "./types";
import { Choice, Dialog } from "./ui";

const HOW = { add: "Add to mine", replace: "Replace mine" };

const HINTS = {
    add: "Your lists keep what they have. The same entry is replaced by the one in the file, and what you picked as default stays.",
    replace: "What is ticked becomes as it is in the file. Entries that are only here are lost."
};

/** Takes the general settings of a plugin to another CalHarness, as a file. */
export function PluginFile({ plugin: p, onList }: { plugin: Plugin; onList: (list: PluginList) => void }) {
    const file = useRef<HTMLInputElement>(null);
    const [given, setGiven] = useState<Record<string, unknown> | null>(null);
    const [note, setNote] = useState<{ text: string; bad?: boolean } | null>(null);

    const read = (from: File) =>
        void from
            .text()
            .then((text) => {
                setGiven(readPluginFile(text, p));
                setNote(null);
            })
            .catch((e: Error) => setNote({ text: e.message, bad: true }));

    return (
        <div className="plugin-file">
            <div className="look-buttons">
                <button type="button" onClick={() => saveText(pluginText(p), `${p.id}-settings.json`)}>
                    Export these settings
                </button>
                <button type="button" onClick={() => file.current?.click()}>
                    Import settings…
                </button>
            </div>
            <p className="hint">
                One JSON file with everything in this section, for another CalHarness. It also holds addresses and
                folders.
            </p>
            {note && (
                <p className={`outcome ${note.bad ? "error" : ""}`} role={note.bad ? "alert" : "status"}>
                    {note.text}
                </p>
            )}
            <input
                ref={file}
                type="file"
                accept=".json,application/json"
                hidden
                aria-label={`Settings for ${p.name} to import`}
                onChange={(e) => {
                    if (e.target.files?.[0]) {
                        read(e.target.files[0]);
                    }

                    e.target.value = "";
                }}
            />
            {given && (
                <Bring
                    plugin={p}
                    given={given}
                    onClose={() => setGiven(null)}
                    onDone={(list, text) => {
                        onList(list);
                        setGiven(null);
                        setNote({ text });
                    }}
                />
            )}
        </div>
    );
}

function Bring({
    plugin: p,
    given,
    onClose,
    onDone
}: {
    plugin: Plugin;
    given: Record<string, unknown>;
    onClose: () => void;
    onDone: (list: PluginList, note: string) => void;
}) {
    const inside = p.settings.filter((s) => s.key in given);
    const groups = [...new Set(inside.map((s) => s.group ?? ""))];

    const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set(groups));
    const [how, setHow] = useState<keyof typeof HOW>("add");
    const [error, setError] = useState("");

    const about = (group: string) =>
        inside
            .filter((s) => (s.group ?? "") === group)
            .map((s) => {
                const value = given[s.key];

                return s.type === "list"
                    ? Array.isArray(value)
                        ? value
                              .map((e) => e?.name)
                              .filter(Boolean)
                              .join(", ") || "Empty"
                        : ""
                    : s.type === "url"
                      ? String(value)
                      : "";
            })
            .filter(Boolean)
            .join(" · ");

    const run = () => {
        const settings = toSave(p.settings, p.values, given, chosen, how === "add");

        api<PluginList>("PATCH", `/plugins/${p.id}`, { settings, fit: true }).then(
            (list) => {
                const now = list.plugins.find((x) => x.id === p.id)?.values ?? {};

                const off = p.settings
                    .filter((s) => s.key in settings && JSON.stringify(now[s.key]) !== JSON.stringify(settings[s.key]))
                    .map((s) => s.label);

                onDone(
                    list,
                    off.length
                        ? `Imported. Not everything fits this version, so something was left out in: ${off.join(", ")}.`
                        : "Imported."
                );
            },
            (e: Error) => setError(e.message)
        );
    };

    return (
        <Dialog title={`Import settings for ${p.name}`} onClose={onClose}>
            <fieldset className="bring-parts">
                <legend>What to take</legend>
                {groups.map((g) => (
                    <label key={g}>
                        <input
                            type="checkbox"
                            checked={chosen.has(g)}
                            onChange={(e) => {
                                const next = new Set(chosen);

                                if (e.target.checked) {
                                    next.add(g);
                                } else {
                                    next.delete(g);
                                }

                                setChosen(next);
                            }}
                        />
                        <span>
                            {g || "General"}
                            {about(g) && <small>{about(g)}</small>}
                        </span>
                    </label>
                ))}
            </fieldset>
            <Choice label="Presets and other lists" options={HOW} value={how} onChange={setHow} />
            <p className="hint" style={{ marginTop: 8 }}>
                {HINTS[how]}
            </p>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <footer>
                <button type="button" onClick={onClose}>
                    Cancel
                </button>
                <button type="button" className="primary" disabled={!chosen.size} onClick={run}>
                    Import
                </button>
            </footer>
        </Dialog>
    );
}
