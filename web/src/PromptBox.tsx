import { useEffect, useId, useRef, useState } from "react";
import { api } from "./api";
import { Area } from "./fields";

interface Variable {
    name: string;
    about: string;
    value: string;
}

const PLACE = /(\{\{\s*\w+\s*\}\})/;

/** A system prompt, with the variables that can stand in it and what they come to. */
export function PromptBox({
    label,
    chat,
    value,
    onSave
}: {
    label: string;
    /** Whose values are shown. */
    chat: string | null;
    value: string;
    onSave: (value: string) => void;
}) {
    const [known, setKnown] = useState<Variable[]>([]);
    const [text, setText] = useState(value);
    const box = useRef<HTMLDivElement>(null);
    const id = useId();

    useEffect(() => {
        api<Variable[]>("GET", `/variables${chat ? `?chat=${chat}` : ""}`).then(setKnown, () => {});
    }, [chat]);

    useEffect(() => setText(value), [value]);
    const valueOf = (piece: string) => known.find((v) => v.name === piece.replace(/[{}\s]/g, "").toLowerCase())?.value;

    const pieces = text.split(PLACE);
    const filled = pieces.some((p) => PLACE.test(p) && valueOf(p) !== undefined);

    const insert = (name: string) => {
        box.current!.querySelector("textarea")!.focus();
        // As if it was typed, so that it can be undone.
        document.execCommand("insertText", false, `{{${name}}}`);
    };

    return (
        <div className="prompt-box field" ref={box} onInput={(e) => setText((e.target as HTMLTextAreaElement).value)}>
            <label htmlFor={id}>{label}</label>
            <Area id={id} rows={5} value={value} onSave={onSave} />
            <div className="variables" role="group" aria-label="Variables">
                {known.map((v) => (
                    <button
                        key={v.name}
                        type="button"
                        title={`${v.about}: ${v.value}`}
                        onMouseDown={(e) => e.preventDefault()}
                        onClick={() => insert(v.name)}
                    >{`{{${v.name}}}`}</button>
                ))}
            </div>
            {filled && (
                <div className="filled" aria-label="As the model gets it">
                    {pieces.map((p, i) => {
                        const v = PLACE.test(p) ? valueOf(p) : undefined;

                        return v === undefined ? p : <b key={i}>{v}</b>;
                    })}
                </div>
            )}
            <small className="hint">
                Each chat keeps the values it started with, so that the model does not have to read it again.
            </small>
        </div>
    );
}
