import { useContext, useEffect, useId, useState } from "react";
import { Icon } from "./icons";
import { findMade, MadeContext } from "./tags";
import type { AskControl, ToolPart } from "./types";

export type Answers = Record<string, string | string[] | boolean>;

export const startOf = (controls: AskControl[]): Answers =>
    Object.fromEntries(
        controls.map((c) => [
            c.id,
            c.kind === "switch"
                ? c.default === true
                : c.kind === "text"
                  ? ""
                  : typeof c.default === "string"
                    ? [c.default]
                    : []
        ])
    );

export const complete = (controls: AskControl[], answers: Answers) =>
    controls.every((c) => {
        const a = answers[c.id];

        return !c.required || (typeof a === "string" ? a.trim() : typeof a === "boolean" || a.some((v) => v.trim()));
    });

/** One choice or several, with a box for an answer that is not on the list. */
function Choices({
    control,
    value,
    onChange
}: {
    control: AskControl;
    value: string[];
    onChange: (next: string[]) => void;
}) {
    const known = control.options.map((o) => o.value);
    const one = control.kind === "choice";

    const [own, setOwn] = useState<string | null>(null);
    const picked = value.filter((v) => known.includes(v));

    const pick = (v: string, on: boolean) => {
        if (one) {
            setOwn(null);
            onChange([v]);
        } else {
            onChange([...value.filter((x) => x !== v), ...(on ? [v] : [])]);
        }
    };

    const write = (text: string | null) => {
        setOwn(text);
        onChange([...(one ? [] : picked), ...(text ? [text] : [])]);
    };

    const type = one ? "radio" : "checkbox";
    const name = useId(); // Several questions can be open at once, and the browser links radio buttons of one name.

    // A choice that is the id of a picture of this chat shows it, also when the model wrote the question.
    const { all } = useContext(MadeContext);

    const pictures = control.options.map((o) =>
        /^#[a-z][\w-]*:\S+$/.test(o.label) ? findMade(all, o.label.slice(1))?.images[0] : undefined
    );

    return (
        <fieldset className={`choices ${pictures.some(Boolean) ? "of-pictures" : ""}`}>
            <legend>{control.label || (one ? "Pick one" : "Pick any")}</legend>
            {control.options.map((o, i) => (
                <label key={o.value}>
                    {pictures[i] && <img src={pictures[i]} alt="" loading="lazy" />}
                    <input
                        type={type}
                        name={name}
                        checked={picked.includes(o.value)}
                        onChange={(e) => pick(o.value, e.target.checked)}
                    />
                    <span>
                        {o.label}
                        {o.hint && <small>{o.hint}</small>}
                    </span>
                </label>
            ))}
            {control.other && (
                <label>
                    <input
                        type={type}
                        name={name}
                        aria-label="Other"
                        checked={own !== null}
                        onChange={(e) => write(e.target.checked ? "" : null)}
                    />
                    <input
                        type="text"
                        aria-label="Your own answer"
                        placeholder="Other…"
                        value={own ?? ""}
                        onFocus={() => own === null && write("")}
                        onChange={(e) => write(e.target.value)}
                    />
                </label>
            )}
        </fieldset>
    );
}

/** What a tool wants to know. Any tool can use these, see server/asking.py. */
export function Controls({
    controls,
    answers,
    onChange
}: {
    controls: AskControl[];
    answers: Answers;
    onChange: (next: Answers) => void;
}) {
    return controls.map((c) => {
        const value = answers[c.id];
        const set = (v: Answers[string]) => onChange({ ...answers, [c.id]: v });

        if (c.kind === "text") {
            return (
                <textarea
                    key={c.id}
                    aria-label={c.label || "Your answer"}
                    placeholder="Your answer"
                    rows={2}
                    value={value as string}
                    onChange={(e) => set(e.target.value)}
                />
            );
        }

        if (c.kind === "switch") {
            return (
                <label key={c.id} className="ask-switch">
                    <input
                        type="checkbox"
                        role="switch"
                        checked={value as boolean}
                        onChange={(e) => set(e.target.checked)}
                    />
                    {c.label}
                </label>
            );
        }

        return <Choices key={c.id} control={c} value={value as string[]} onChange={set} />;
    });
}

/** The time that is left, and a way to take more. */
export function TimeLeft({ until, limit, onHold }: { until: number; limit: number; onHold: () => void }) {
    const [now, setNow] = useState(Date.now);

    useEffect(() => {
        const timer = setInterval(() => setNow(Date.now()), 250);

        return () => clearInterval(timer);
    }, []);

    const left = Math.max(0, Math.ceil((until - now) / 1000));
    const text = left >= 60 ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} min` : `${left} s`;

    return (
        <p className={`time-left ${left <= 10 ? "soon" : ""}`}>
            <i
                style={{ "--left": `${Math.min(100, ((until - now) / (limit * 1000)) * 100)}%` } as React.CSSProperties}
            />
            <span>{text} left to answer</span>
            <button type="button" className="link" onClick={onHold}>
                Take your time
            </button>
        </p>
    );
}

/** A question of the model that is settled, with the answer in plain sight. */
export function Settled({ part, onCompose }: { part: ToolPart; onCompose: (text: string) => void }) {
    const question = part.ask?.text ?? String(part.args.question ?? "");
    const answer = part.answers?.answer;

    return (
        <section className="settled" aria-label="Question from the model">
            <Icon name="chats" size={15} />
            <div>
                <p>{question}</p>
                {answer !== undefined && part.status !== "denied" ? (
                    <p>
                        <b>{Array.isArray(answer) ? answer.join(", ") : String(answer)}</b>
                    </p>
                ) : (
                    <p className="hint">
                        {part.late
                            ? "You did not answer in time."
                            : part.status === "cancelled"
                              ? "The reply was stopped."
                              : "Not answered."}
                        {part.late && (
                            <button
                                type="button"
                                className="link"
                                onClick={() => onCompose(`> ${question.replace(/\n/g, "\n> ")}\n\n`)}
                            >
                                Answer now
                            </button>
                        )}
                    </p>
                )}
            </div>
        </section>
    );
}
