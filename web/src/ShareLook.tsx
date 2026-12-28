import { LookChip } from "./LookPlace";
import { copyText } from "./clipboard";
import { useState } from "react";
import type { Appearance } from "./appearance";
import { lookText, readLook, type LookFile } from "./lookFile";
import { Dialog, Field, Group, Switch } from "./ui";

/** Copies the look as JSON, and takes one that somebody else copied. */
export function ShareLook({ look, onChange }: { look: Appearance; onChange: (next: Appearance) => void }) {
    const [pasting, setPasting] = useState(false);
    const [before, setBefore] = useState<Appearance | null>(null);
    const [copied, setCopied] = useState(false);

    const copy = () =>
        void copyText(lookText(look)).then(
            () => {
                setCopied(true);
                setTimeout(() => setCopied(false), 2000);
            },
            () => {}
        );

    return (
        <Group title="Share your look" action={<LookChip />}>
            <div className="look-buttons">
                <button type="button" onClick={copy}>
                    {copied ? "Copied" : "Copy my look"}
                </button>
                <button type="button" onClick={() => setPasting(true)}>
                    Paste a look…
                </button>
                {before && (
                    <button
                        type="button"
                        onClick={() => {
                            onChange(before);
                            setBefore(null);
                        }}
                    >
                        Back to how it was
                    </button>
                )}
            </div>
            {pasting && (
                <PasteLook
                    look={look}
                    onClose={() => setPasting(false)}
                    onUse={(next) => {
                        setBefore(look);
                        onChange(next);
                        setPasting(false);
                    }}
                />
            )}
        </Group>
    );
}

function PasteLook({
    look,
    onUse,
    onClose
}: {
    look: Appearance;
    onUse: (next: Appearance) => void;
    onClose: () => void;
}) {
    const [text, setText] = useState("");
    const [css, setCss] = useState(false);

    let found: LookFile | null = null;
    let error = "";

    if (text.trim()) {
        try {
            found = readLook(text, look);
        } catch (e) {
            error = (e as Error).message;
        }
    }

    const nothing = found && !found.changes.length && !(css && found.css);

    return (
        <Dialog title="Paste a look" onClose={onClose} className="paste-look">
            <Field
                label="The JSON that was copied"
                hint="Only how CalHarness looks can change. What is unknown in it is left out."
            >
                <textarea
                    rows={8}
                    className="code"
                    autoFocus
                    value={text}
                    spellCheck={false}
                    onChange={(e) => {
                        setText(e.target.value);
                        setCss(false);
                    }}
                />
            </Field>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            {found && (
                <p role="status">
                    {found.changes.length ? `Changes: ${found.changes.join(", ")}.` : "It looks the same as yours."}
                </p>
            )}
            {found?.css && (
                <>
                    <Switch
                        label="Use its own CSS too"
                        hint="It replaces yours and can change or hide anything on the page. Only use it from someone you trust."
                        checked={css}
                        onChange={setCss}
                    />
                    <pre className="look-css" tabIndex={0} aria-label="CSS in this look">
                        {found.css}
                    </pre>
                </>
            )}
            <footer>
                <button type="button" onClick={onClose}>
                    Cancel
                </button>
                <button
                    type="button"
                    className="primary"
                    disabled={!found || !!nothing}
                    onClick={() => onUse({ ...found!.look, ...(css ? { css: found!.css } : {}) })}
                >
                    Use this look
                </button>
            </footer>
        </Dialog>
    );
}
