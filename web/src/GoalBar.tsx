import { useEffect, useRef, useState } from "react";
import { Icon } from "./icons";
import type { Goal } from "./types";
import { IconButton } from "./ui";

const WHY: Record<string, string> = {
    user: "Paused",
    stopped: "Paused, as you stopped the reply",
    error: "Paused, as the last turn failed",
    restart: "Paused, as CalHarness was restarted",
    stuck: "Paused, as it does not get on"
};

export function stateOf(goal: Goal): string {
    if (goal.state === "on") {
        return goal.last ? "At the limit, sums up" : "Working on it";
    }

    if (goal.state === "paused") {
        return WHY[goal.why] ?? "Paused";
    }

    return { done: "Reached", blocked: "Needs you", limit: `Stopped at the limit of ${goal.said}` }[goal.state];
}

export function spent(goal: Goal): string {
    const minutes = Math.round(goal.seconds / 60);

    const time =
        goal.seconds < 60
            ? `${goal.seconds} s`
            : minutes < 60
              ? `${minutes} min`
              : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;

    return `${goal.turns} turn${goal.turns === 1 ? "" : "s"} · ${time}`;
}

/** What the chat works towards, above the message box. */
export function GoalBar({
    goal,
    running,
    may,
    editing,
    onEditing,
    onSet,
    onPause,
    onClear
}: {
    goal: Goal;
    running: boolean;
    may: boolean;
    editing: boolean;
    onEditing: (on: boolean) => void;
    onSet: (text: string) => Promise<boolean>;
    onPause: (paused: boolean) => void;
    onClear: () => void;
}) {
    const [folded, setFolded] = useState(() => localStorage.getItem("goal") === "folded");
    const [text, setText] = useState(goal.text);
    const box = useRef<HTMLTextAreaElement>(null);

    useEffect(() => {
        if (editing) {
            setText(goal.text);
            box.current?.focus();
        }
    }, [editing]);

    const over = goal.state === "done" || goal.state === "blocked" || goal.state === "limit";
    const checking = goal.state === "on" && !running;

    return (
        <section className={`queue-bar goal-bar ${goal.state}`} aria-label="Goal">
            <header>
                <button
                    type="button"
                    className="fold-queue"
                    aria-expanded={!folded}
                    onClick={() => {
                        setFolded(!folded);
                        localStorage.setItem("goal", folded ? "" : "folded");
                    }}
                >
                    {goal.state === "on" ? (
                        <span className="spinner" />
                    ) : (
                        <Icon
                            name={goal.state === "done" ? "check" : goal.state === "paused" ? "pause" : "warning"}
                            size={14}
                        />
                    )}
                    <b>{checking ? "Checks the goal" : stateOf(goal)}</b>
                    <span>{folded ? goal.text : spent(goal)}</span>
                </button>
                {may && (
                    <>
                        {goal.state === "on" ? (
                            <IconButton
                                icon="pause"
                                size={13}
                                label="Pause the goal"
                                title="Pause the goal. The reply that is written now is finished."
                                onClick={() => onPause(true)}
                            />
                        ) : (
                            goal.state !== "done" && (
                                <IconButton
                                    icon="play"
                                    size={13}
                                    label="Go on with the goal"
                                    onClick={() => onPause(false)}
                                />
                            )
                        )}
                        <IconButton
                            icon="edit"
                            size={13}
                            label={over ? "Set another goal" : "Change the goal"}
                            onClick={() => {
                                setFolded(false);
                                onEditing(!editing);
                            }}
                        />
                        <IconButton icon="close" size={13} label="Clear the goal" onClick={onClear} />
                    </>
                )}
            </header>
            {!folded &&
                (editing && may ? (
                    <form
                        onSubmit={(e) => {
                            e.preventDefault();

                            void onSet(text).then((ok) => {
                                if (ok) {
                                    onEditing(false);
                                }
                            });
                        }}
                        onKeyDown={(e) => {
                            if (e.key === "Escape") {
                                e.stopPropagation();
                                onEditing(false);
                            }
                        }}
                    >
                        <textarea
                            ref={box}
                            aria-label="The goal"
                            rows={3}
                            maxLength={4000}
                            value={text}
                            onChange={(e) => setText(e.target.value)}
                        />
                        <div className="look-buttons">
                            <button type="submit" className="primary" disabled={!text.trim()}>
                                {over ? "Start" : "Save"}
                            </button>
                            <button type="button" onClick={() => onEditing(false)}>
                                Cancel
                            </button>
                        </div>
                    </form>
                ) : (
                    <>
                        <p className="goal-text">{goal.text}</p>
                        {goal.said && goal.state !== "limit" && (
                            <p className="hint">{goal.state === "on" ? `Still missing: ${goal.said}` : goal.said}</p>
                        )}
                    </>
                ))}
        </section>
    );
}
