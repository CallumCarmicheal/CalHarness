import { useUnsaved } from "./restarts";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "./icons";
import type { MessageActions } from "./MessageView";
import { hide, namesNow, show } from "./named";
import { brief } from "./ToolCard";
import type { Message, Part, TextPart, ToolPart } from "./types";
import { IconButton } from "./ui";

interface Row {
    p: TextPart | ToolPart;
    i: number;
}

const canEdit = (p: Part): p is TextPart | ToolPart => p.type === "text" || p.type === "reasoning" || p.type === "tool";
const argsOf = (p: ToolPart) => JSON.stringify(p.input ?? p.args ?? {}, null, 2);

function problemWith(json: string): string | null {
    try {
        const value: unknown = JSON.parse(json);

        return value && typeof value === "object" && !Array.isArray(value) ? null : "This must be a JSON object: { … }";
    } catch (error) {
        return `Not valid JSON: ${(error as Error).message}`;
    }
}

/** Everything a message consists of, in its order: text, and for replies also the thoughts and what tools were asked and answered. */
export function Editor({ message, actions }: { message: Message; actions: MessageActions }) {
    const mine = message.role === "user";
    const [names] = useState(namesNow); // Something of the Library is read and written by its name.
    const found = message.parts.map((p, i) => ({ p, i })).filter((x): x is Row => canEdit(x.p));

    const rows: Row[] = found.some(({ p }) => p.type === "text")
        ? found
        : [...found, { p: { type: "text", text: "" }, i: message.parts.length }];

    const saved: Record<string, string> = Object.fromEntries(
        rows.flatMap(({ p, i }) =>
            p.type !== "tool"
                ? [[String(i), mine && p.type === "text" ? show(p.text, names) : p.text]]
                : [[`${i}:args`, argsOf(p)], ...(p.result !== undefined ? [[String(i), p.result]] : [])]
        )
    );

    const [texts, setTexts] = useState(saved);
    const [gone, setGone] = useState<number[]>([]);
    // Text is what is edited most. The steps before it can be long, so they start closed.
    const [open, setOpen] = useState<number[]>([]);
    const box = useRef<HTMLDivElement>(null);

    useEffect(() => {
        const first = box.current?.querySelector<HTMLTextAreaElement>("textarea.main");

        first?.focus({ preventScroll: true });
        first?.setSelectionRange(first.value.length, first.value.length);
    }, []);

    const isChanged = (i: number) =>
        gone.includes(i) || [String(i), `${i}:args`].some((key) => texts[key] !== saved[key]);

    const changes = rows.filter(({ i }) => isChanged(i)).length;

    useUnsaved(changes > 0);

    const broken = rows.some(
        ({ p, i }) =>
            p.type === "tool" &&
            !gone.includes(i) &&
            texts[`${i}:args`] !== saved[`${i}:args`] &&
            problemWith(texts[`${i}:args`])
    );

    const steps = rows.filter(({ p }) => p.type !== "text").map(({ i }) => i);

    const save = async (regenerate: boolean) => {
        if (broken) {
            return;
        }

        const kept = Object.entries(texts)
            .filter(([key, text]) => !gone.includes(parseInt(key)) && (regenerate || text !== saved[key]))
            .map(([key, text]) => [key, mine && text !== null ? hide(text, names) : text] as const);

        if (
            await actions.edit(
                message,
                { ...Object.fromEntries(kept), ...Object.fromEntries(gone.map((i) => [i, null])) },
                regenerate
            )
        ) {
            actions.setEditing(null);
        }
    };

    const change = (key: string, text: string) => setTexts((old) => ({ ...old, [key]: text }));

    const reset = (i: number) => {
        setGone((old) => old.filter((n) => n !== i));

        setTexts((old) => ({
            ...old,
            ...Object.fromEntries(Object.entries(saved).filter(([key]) => parseInt(key) === i))
        }));
    };

    const toggle = (i: number) => setOpen((old) => (old.includes(i) ? old.filter((n) => n !== i) : [...old, i]));

    const step = ({ p, i }: Row, icon: "bulb" | "tools", title: string, about: string, body: ReactNode) => {
        const shown = open.includes(i) && !gone.includes(i);

        return (
            <section key={i} className={`edit-part ${gone.includes(i) ? "gone" : ""}`} aria-label={title}>
                <header>
                    <button
                        type="button"
                        className="fold-part"
                        aria-expanded={shown}
                        disabled={gone.includes(i)}
                        onClick={() => toggle(i)}
                    >
                        <Icon name={shown ? "down" : "right"} size={14} />
                        <Icon name={icon} size={15} />
                        <b>{title}</b>
                        {!shown && <span>{about}</span>}
                    </button>
                    {isChanged(i) && <span className="tag">{gone.includes(i) ? "Removed" : "Changed"}</span>}
                    {isChanged(i) && (
                        <IconButton icon="undo" size={15} label={`Undo changes to ${title}`} onClick={() => reset(i)} />
                    )}
                    {!gone.includes(i) && (
                        <IconButton
                            icon="trash"
                            size={15}
                            label={`Remove ${p.type === "tool" ? "the call of " : ""}${title}`}
                            onClick={() => setGone([...gone, i])}
                        />
                    )}
                </header>
                {shown && body}
            </section>
        );
    };

    return (
        <div
            className="editor"
            ref={box}
            onKeyDown={(e) => {
                if (e.key === "Escape") {
                    e.stopPropagation();
                    actions.setEditing(null);
                } else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                    e.preventDefault();
                    void save(mine);
                }
            }}
        >
            {steps.length > 0 && (
                <header>
                    <strong>Edit reply</strong>
                    <span className="space" />
                    <button type="button" className="link" onClick={() => setOpen(open.length ? [] : steps)}>
                        {open.length ? "Close all steps" : "Open all steps"}
                    </button>
                </header>
            )}
            {rows.map((row) => {
                const { p, i } = row;
                const key = String(i);

                if (p.type === "text") {
                    return (
                        <textarea
                            key={i}
                            className="main"
                            aria-label="Message text"
                            value={texts[key]}
                            spellCheck={mine}
                            onChange={(e) => change(key, e.target.value)}
                        />
                    );
                }

                if (p.type === "reasoning") {
                    return step(
                        row,
                        "bulb",
                        "Thought",
                        (p.summary ?? texts[key]).trim().slice(0, 200),
                        <textarea
                            aria-label="Thought"
                            value={texts[key]}
                            onChange={(e) => change(key, e.target.value)}
                        />
                    );
                }

                const tool = p as ToolPart;
                const name = tool.tool ?? tool.name;
                const args = `${i}:args`;

                const problem = texts[args] !== saved[args] ? problemWith(texts[args]) : null;

                return step(
                    row,
                    "tools",
                    name,
                    brief(tool.input ?? tool.args) ?? "",
                    <>
                        <label htmlFor={`args-${i}`}>Called with</label>
                        <textarea
                            id={`args-${i}`}
                            className="code args"
                            aria-label={`Arguments of ${name}`}
                            aria-invalid={!!problem}
                            spellCheck={false}
                            value={texts[args]}
                            onChange={(e) => change(args, e.target.value)}
                        />
                        {problem && (
                            <p className="failed" role="alert">
                                {problem}
                            </p>
                        )}
                        {texts[key] !== undefined && (
                            <>
                                <label htmlFor={`result-${i}`}>
                                    Result
                                    {tool.original !== undefined && texts[key] !== tool.original && (
                                        <>
                                            {" "}
                                            ·{" "}
                                            <button
                                                type="button"
                                                className="link"
                                                onClick={() => change(key, tool.original!)}
                                            >
                                                Restore the original
                                            </button>
                                        </>
                                    )}
                                </label>
                                <textarea
                                    id={`result-${i}`}
                                    className="code"
                                    aria-label={`Result of ${name}`}
                                    spellCheck={false}
                                    value={texts[key]}
                                    onChange={(e) => change(key, e.target.value)}
                                />
                            </>
                        )}
                    </>
                );
            })}
            <div className="editor-buttons">
                {mine && (
                    <button type="button" className="primary" onClick={() => save(true)}>
                        Save and regenerate
                    </button>
                )}
                <button type="button" className={mine ? "" : "primary"} disabled={broken} onClick={() => save(false)}>
                    Save{!mine && changes > 1 ? ` ${changes} changes` : ""}
                </button>
                <button type="button" onClick={() => actions.setEditing(null)}>
                    Cancel
                </button>
                <span className="hint">
                    {mine
                        ? "Regenerating keeps the old version. Save changes this one."
                        : rows.some(({ p }) => p.type === "tool")
                          ? "The model will see your edits. Tools are not run again."
                          : "The model will see your edits."}
                </span>
            </div>
        </div>
    );
}
