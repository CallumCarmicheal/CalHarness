import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import type { Message, Part, PlanStep } from "./types";
import { IconButton } from "./ui";

export interface PlanNow {
    id: string;
    steps: PlanStep[];
}

const LABEL: Record<PlanStep["state"], string> = { todo: "Not started", now: "In progress", done: "Done" };

export const planIn = (part: Part): PlanStep[] | null =>
    (part.type === "tool" && part.server === "plan" && part.data?.steps) || null;

/** The plan of the chat as it stands: that of the last call that changed it, or what the user made of it since. */
export function planOf(path: Message[]): PlanNow | null {
    for (let m = path.length - 1; m >= 0; m--) {
        const { parts, plan } = path[m];
        const last = parts.findLast((p) => planIn(p)) as { call_id: string } | undefined;

        const over = (steps: PlanStep[]) =>
            steps.every((s) => s.state === "done") && path.slice(m + 1).some((later) => later.role === "user");

        if (plan && plan.after === (last?.call_id ?? "")) {
            return over(plan.steps) ? null : { id: `user:${plan.at}`, steps: plan.steps };
        }

        for (let i = parts.length - 1; i >= 0; i--) {
            const steps = planIn(parts[i]);

            // A plan that was finished is over with the next question.
            if (steps) {
                return over(steps) ? null : { id: (parts[i] as { call_id: string }).call_id, steps };
            }
        }
    }

    return null;
}

export function PlanList({
    steps,
    live = false
}: {
    steps: PlanStep[];
    /** A reply is being written, so the step is really worked on. */
    live?: boolean;
}) {
    return (
        <ol className="plan-list" aria-label="Plan">
            {steps.map((s) => (
                <li
                    key={s.id}
                    className={s.state}
                    aria-label={`${LABEL[s.state]}: ${s.text}`}
                    aria-current={s.state === "now" ? "step" : undefined}
                >
                    {s.state === "now" && live ? (
                        <span className="spinner" />
                    ) : (
                        <i>{s.state === "done" && <Icon name="check" size={11} />}</i>
                    )}
                    <span>{s.text}</span>
                </li>
            ))}
        </ol>
    );
}

/** `id` is 0 for a new one until it is saved. */
type Row = PlanStep & { key: number };

let keys = 0;
const row = (s?: PlanStep): Row => ({ id: 0, text: "", state: "todo", ...s, key: ++keys });

/** The user's own changes. They count once they are saved, and the model hears of them with the next message or result of a tool. */
function PlanEditor({ plan, chat, onDone }: { plan: PlanNow; chat: string; onDone: () => void }) {
    const [rows, setRows] = useState<Row[]>(() => (plan.steps.length ? plan.steps.map(row) : [row()]));
    const [from, setFrom] = useState(plan.id);
    const [error, setError] = useState("");
    const [focus, setFocus] = useState<number | null>(() => rows.at(plan.steps.length ? -1 : 0)!.key);
    const list = useRef<HTMLOListElement>(null);

    useEffect(() => {
        if (focus !== null) {
            list.current?.querySelector<HTMLInputElement>(`[data-row="${focus}"] input[type=text]`)?.focus();
            setFocus(null);
        }
    }, [focus]);

    const set = (key: number, change: Partial<Row>) =>
        setRows((all) => all.map((r) => (r.key === key ? { ...r, ...change } : r)));

    const addBelow = (at: number) => {
        const next = row();

        setRows((all) => [...all.slice(0, at + 1), next, ...all.slice(at + 1)]);
        setFocus(next.key);
    };

    const move = (at: number, by: number) =>
        setRows((all) => {
            const next = [...all];
            const [it] = next.splice(at, 1);

            next.splice(at + by, 0, it);
            return next;
        });

    const remove = (at: number) => {
        setRows((all) => all.filter((_, i) => i !== at));
        setFocus(rows[at - 1]?.key ?? rows[at + 1]?.key ?? null);
    };

    const save = (steps: PlanStep[]) =>
        void api("PUT", `/chats/${chat}/plan`, { from: plan.id, steps }).then(onDone, (e: Error) =>
            setError(e.message)
        );

    const kept = () =>
        rows.filter((r) => r.text.trim()).map(({ id, text, state }) => ({ id, text: text.trim(), state }));

    const changedMeanwhile = from !== plan.id;

    return (
        <form
            className="plan-editor"
            onSubmit={(e) => {
                e.preventDefault();
                save(kept());
            }}
            onKeyDown={(e) => {
                if (e.key === "Escape") {
                    e.stopPropagation();
                    onDone();
                }
            }}
        >
            <ol ref={list} aria-label="Steps of the plan">
                {rows.map((r, i) => (
                    <li key={r.key} data-row={r.key}>
                        <input
                            type="checkbox"
                            aria-label={`Done: ${r.text || "new step"}`}
                            checked={r.state === "done"}
                            onChange={(e) => set(r.key, { state: e.target.checked ? "done" : "todo" })}
                        />
                        <input
                            type="text"
                            aria-label={`Step ${i + 1}`}
                            value={r.text}
                            maxLength={300}
                            placeholder="What is to be done"
                            onChange={(e) => set(r.key, { text: e.target.value })}
                            onKeyDown={(e) => {
                                if (e.key === "Enter" && !e.ctrlKey && !e.nativeEvent.isComposing) {
                                    e.preventDefault();
                                    addBelow(i);
                                } else if (e.key === "Backspace" && !r.text && rows.length > 1) {
                                    e.preventDefault();
                                    remove(i);
                                } else if (
                                    e.altKey &&
                                    ((e.key === "ArrowUp" && i > 0) || (e.key === "ArrowDown" && i < rows.length - 1))
                                ) {
                                    e.preventDefault();
                                    move(i, e.key === "ArrowUp" ? -1 : 1);
                                    setFocus(r.key);
                                }
                            }}
                        />
                        <IconButton
                            icon="up"
                            size={13}
                            label="Move up (Alt+↑)"
                            disabled={!i}
                            onClick={() => move(i, -1)}
                        />
                        <IconButton
                            icon="down"
                            size={13}
                            label="Move down (Alt+↓)"
                            disabled={i === rows.length - 1}
                            onClick={() => move(i, 1)}
                        />
                        <IconButton icon="close" size={13} label="Remove this step" onClick={() => remove(i)} />
                    </li>
                ))}
            </ol>
            {changedMeanwhile && (
                <p className="outcome" role="status">
                    The model has changed the plan since. Saving puts yours in its place.{" "}
                    <button
                        type="button"
                        className="link"
                        onClick={() => {
                            setRows(plan.steps.map(row));
                            setFrom(plan.id);
                        }}
                    >
                        Show the new one
                    </button>
                </p>
            )}
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <div className="look-buttons">
                <button type="submit" className="primary" disabled={!kept().length}>
                    Save
                </button>
                <button type="button" onClick={onDone}>
                    Cancel
                </button>
                <button type="button" onClick={() => addBelow(rows.length - 1)}>
                    Add a step
                </button>
                {plan.steps.length > 0 && (
                    <button type="button" className="throw-away" onClick={() => save([])}>
                        Throw the plan away
                    </button>
                )}
            </div>
        </form>
    );
}

/** Above the message box. Folded, it is one line with the step that is worked on. */
export function PlanBar({
    plan,
    running,
    chat,
    editing,
    onEditing
}: {
    plan: PlanNow;
    running: boolean;
    /** For whoever may change it. */
    chat?: string;
    editing: boolean;
    onEditing: (on: boolean) => void;
}) {
    const [folded, setFolded] = useState(() => localStorage.getItem("plan") === "folded");
    // Taken away until the model changes the plan again.
    const [hidden, setHidden] = useState(() => sessionStorage.getItem("plan-hidden"));

    if (!editing && (hidden === plan.id || !plan.steps.length)) {
        return null;
    }

    const done = plan.steps.filter((s) => s.state === "done").length;
    const all = plan.steps.length;

    const now = plan.steps.find((s) => s.state === "now");

    return (
        <section className="queue-bar plan-bar" aria-label="Plan">
            <header>
                <button
                    type="button"
                    className="fold-queue"
                    aria-expanded={!folded}
                    onClick={() => {
                        setFolded(!folded);
                        localStorage.setItem("plan", folded ? "" : "folded");
                    }}
                >
                    <Icon name="steps" size={14} />
                    <b>{!all ? "A new plan" : done === all ? "All done" : `${done} of ${all} done`}</b>
                    {all > 0 && <progress max={all} value={done} aria-hidden />}
                    <span>{folded && now ? now.text : ""}</span>
                </button>
                {chat && !editing && (
                    <IconButton icon="edit" size={13} label="Change the plan" onClick={() => onEditing(true)} />
                )}
                <IconButton
                    icon="close"
                    size={13}
                    label="Hide the plan"
                    onClick={() => {
                        setHidden(plan.id);
                        sessionStorage.setItem("plan-hidden", plan.id);
                        onEditing(false);
                    }}
                />
            </header>
            {editing && chat ? (
                <PlanEditor chat={chat} plan={plan} onDone={() => onEditing(false)} />
            ) : (
                !folded && <PlanList steps={plan.steps} live={running} />
            )}
        </section>
    );
}
