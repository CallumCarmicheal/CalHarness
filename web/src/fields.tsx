import {
    useEffect,
    useRef,
    useState,
    type ChangeEvent,
    type ComponentPropsWithoutRef,
    type CSSProperties,
    type KeyboardEvent
} from "react";
import { sizeIn } from "./sizes";
import { IconButton } from "./ui";

interface Text {
    value: string | number;
    onSave: (value: string) => void;
}

/** Saves when the reader is done with a field, not on every letter. */
function useText({ value, onSave }: Text) {
    const [text, setText] = useState(String(value));
    const state = useRef({ text, value: String(value), onSave, valid: true });

    Object.assign(state.current, { text, value: String(value), onSave });

    const commit = () => {
        const { text, value, onSave, valid } = state.current;

        if (text !== value && valid) {
            onSave(text);
        }
    };

    useEffect(() => setText(String(value)), [value]);
    useEffect(() => commit, []); // Closing the window with a half-finished field saves it too.
    return {
        value: text,
        onBlur: commit,
        onChange: (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
            state.current.valid = e.target.validity.valid;
            setText(e.target.value);
        },
        onKeyDown: (e: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
            if (e.key === "Enter" && e.currentTarget.tagName === "INPUT") {
                commit();
            }
        }
    };
}

export function Input({ value, onSave, ...rest }: Text & Omit<ComponentPropsWithoutRef<"input">, "value">) {
    return <input {...rest} {...useText({ value, onSave })} />;
}

export function Area({ value, onSave, ...rest }: Text & Omit<ComponentPropsWithoutRef<"textarea">, "value">) {
    return <textarea {...rest} {...useText({ value, onSave })} />;
}

export interface NumberRange {
    min: number;
    max: number;
    /** For the arrow keys and the bar. */
    step?: number;
    /** No decimals. */
    whole?: boolean;
}

/** The nearest number that is allowed. */
export function within(value: number, { min, max, whole }: NumberRange): number {
    return Math.min(max, Math.max(min, whole ? Math.round(value) : value));
}

type NumberBoxProps = NumberRange & {
    value: number | undefined;
    onSave: (value: number | undefined) => void;
    /** An empty box means no value. Otherwise it goes back to the last one. */
    optional?: boolean;
    /** This box is one half of a size, and "960x1680" was pasted into it. */
    onSize?: (width: number, height: number) => void;
} & Omit<ComponentPropsWithoutRef<"input">, "value" | "min" | "max" | "step" | "type">;

/** Takes only numbers. One outside the range becomes the nearest that is allowed. Saves when the reader is done. */
export function NumberBox({
    value,
    min,
    max,
    step = 1,
    whole,
    optional,
    onSave,
    onSize,
    onChange,
    ...rest
}: NumberBoxProps) {
    const [text, setText] = useState(String(value ?? ""));
    const box = useRef<HTMLInputElement>(null);
    const now = { text, value, optional, onSave, range: { min, max, whole } };
    const state = useRef(now);

    state.current = now;

    const commit = () => {
        const { text, value, optional, onSave, range } = state.current;

        const typed = text.trim()
            ? within(Number(text), range)
            : optional && !box.current?.validity.badInput
              ? undefined
              : value;

        setText(String(typed ?? ""));

        if (typed !== value) {
            onSave(typed);
        }
    };

    useEffect(() => setText(String(value ?? "")), [value]);
    useEffect(() => commit, []);
    return (
        <input
            {...rest}
            ref={box}
            type="number"
            inputMode={whole ? "numeric" : "decimal"}
            min={min}
            max={max}
            step={step}
            title={`From ${min.toLocaleString()} to ${max.toLocaleString()}`}
            value={text}
            onBeforeInput={(e) => {
                const data = (e.nativeEvent as InputEvent).data;

                if (
                    data?.length === 1 &&
                    !(whole ? /^[\d-]*$/ : /^[\d.,-]*$/).test(min < 0 ? data : data.replaceAll("-", "x"))
                ) {
                    e.preventDefault();
                }
            }}
            onChange={(e) => {
                setText(e.target.value);
                onChange?.(e);
            }}
            onPaste={(e) => {
                const size = onSize && sizeIn(e.clipboardData.getData("text"));

                if (size) {
                    e.preventDefault();
                    setText(String(value ?? ""));
                    onSize(...size);
                }
            }}
            onBlur={commit}
            onKeyDown={(e) => {
                if (e.key === "Enter") {
                    commit();
                }
            }}
        />
    );
}

/** A number with its box, and a bar to drag it. */
export function Dial({
    label,
    hint,
    bar,
    value,
    rest,
    placeholder,
    optional,
    onSave,
    ...range
}: NumberRange & {
    label: string;
    hint?: string;
    /** Show the bar. */
    bar?: boolean;
    value: number | undefined;
    /** Where the bar stands while there is no value. */
    rest?: number;
    placeholder?: string;
    optional?: boolean;
    onSave: (value: number | undefined) => void;
}) {
    const [dragged, setDragged] = useState<number>();
    const line = useRef<HTMLInputElement>(null);
    const save = useRef(onSave);

    save.current = onSave;
    useEffect(() => setDragged(undefined), [value]);

    useEffect(() => {
        // React has no event for the end of a drag.
        const el = line.current;
        const done = () => save.current(el!.valueAsNumber);

        el?.addEventListener("change", done);
        return () => el?.removeEventListener("change", done);
    }, [bar]);

    const shown = dragged ?? value;
    const at = within(shown ?? rest ?? range.min, range);

    return (
        <div className="dial">
            <label>
                <span>{label}</span>
                <NumberBox {...range} value={shown} optional={optional} placeholder={placeholder} onSave={onSave} />
            </label>
            {optional && (
                <IconButton
                    icon="trash"
                    size={14}
                    label={`Clear ${label}`}
                    disabled={value === undefined}
                    onClick={() => onSave(undefined)}
                />
            )}
            {bar && (
                <input
                    ref={line}
                    type="range"
                    aria-label={`Drag to set: ${label}`}
                    className={shown === undefined ? "unset" : ""}
                    min={range.min}
                    max={range.max}
                    step={range.step}
                    value={at}
                    style={{ "--done": `${((at - range.min) / (range.max - range.min)) * 100}%` } as CSSProperties}
                    onChange={(e) => setDragged(e.target.valueAsNumber)}
                />
            )}
            {hint && <small>{hint}</small>}
        </div>
    );
}

/** A web address. */
export function Address({ value, onSave }: Text) {
    return (
        <>
            <Input type="url" pattern="https?://.+" spellCheck={false} value={value} onSave={onSave} />
            <small className="wrong" role="alert">
                This must start with http:// or https://. It is not saved yet.
            </small>
        </>
    );
}
