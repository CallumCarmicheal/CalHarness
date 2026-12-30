import { useRef, useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { api } from "./api";
import { Area, Dial, Input, NumberBox, within } from "./fields";
import { NamePicker } from "./NamePicker";
import { partsOf } from "./names";
import { sizeFields } from "./sizes";
import type { PluginSetting } from "./types";
import { Icon } from "./icons";
import { Field, IconButton, Switch } from "./ui";

// A setting of a plugin that is a list, such as the presets of Forge: entries with a name, each with the same fields. All fields can be left empty.

type Entry = { id: string; name?: string } & Record<string, unknown>;
export type Choices = Record<string, string[]>;

/** Several names. */
/** Names that are typed. Several at once with commas. What does not fit stays in the box, to be put right. */
function TypeNames({
    label,
    empty,
    value,
    pattern,
    wrong,
    onAdd
}: {
    label: string;
    empty: string;
    value: string[];
    pattern?: string;
    wrong?: string;
    onAdd: (names: string[]) => void;
}) {
    const [text, setText] = useState("");
    const [bad, setBad] = useState(false);

    const add = () => {
        const all = text
            .split(",")
            .map((n) => n.trim().replace(/\s+/g, " "))
            .filter(Boolean);

        const fits = new RegExp(`^(?:${pattern ?? ".*"})$`, "i");
        const left = all.filter((n) => !fits.test(n));
        const good = [...new Set(all)].filter((n) => fits.test(n) && !value.includes(n));

        if (good.length) {
            onAdd(good);
        }

        setText(left.join(", "));
        setBad(left.length > 0);
    };

    return (
        <>
            <input
                type="text"
                aria-label={label}
                aria-invalid={bad}
                placeholder={empty}
                spellCheck={false}
                value={text}
                onChange={(e) => {
                    setText(e.target.value);
                    setBad(false);
                }}
                onBlur={add}
                onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === ",") {
                        e.preventDefault();
                        add();
                    }
                }}
            />
            {bad && <small role="alert">{wrong ?? "This does not fit here."}</small>}
        </>
    );
}

function Names({
    label,
    value,
    names,
    from,
    hint,
    empty,
    pattern,
    wrong,
    onSave
}: {
    label: string;
    value: string[];
    names: string[];
    from?: string;
    hint?: string;
    /** What counts without any. */
    empty?: string;
    pattern?: string;
    wrong?: string;
    onSave: (value: string[]) => void;
}) {
    return (
        <div className="field names" role="group" aria-label={label}>
            <span>{label}</span>
            <div>
                {value.map((n) => (
                    <span key={n} className="name-chip" title={n}>
                        {partsOf(n).name}
                        <IconButton
                            icon="close"
                            size={12}
                            label={`Take out ${n}`}
                            onClick={() => onSave(value.filter((v) => v !== n))}
                        />
                    </span>
                ))}
                {from ? (
                    <NamePicker
                        label={`Add to ${label}`}
                        value=""
                        text={value.length ? "Add another" : empty || "Add one"}
                        names={names}
                        from={from}
                        without={value}
                        onSave={(n) => n && onSave([...value, n])}
                    />
                ) : (
                    <TypeNames
                        label={`Add to ${label}`}
                        empty={value.length ? "Add another" : empty || "Add one"}
                        value={value}
                        pattern={pattern}
                        wrong={wrong}
                        onAdd={(added) => onSave([...value, ...added])}
                    />
                )}
            </div>
            {hint && <small>{hint}</small>}
        </div>
    );
}

const freshId = () => Math.random().toString(36).slice(2, 10);

/** What counts where an entry has nothing: the usual value for a choice it made, such as the type of model, or else the general setting. */
const instead = (f: PluginSetting, entry: Entry, usual: PluginSetting["usual"], general: Record<string, unknown>) =>
    Object.entries(usual ?? {})
        .map(([by, of]) => of[String(entry[by] ?? "")]?.[f.key])
        .find((v) => v !== undefined) ??
    (f.general ? general[f.general] : undefined) ??
    f.default;

/** One line about an entry that is closed. */
export function summary(s: PluginSetting, entry: Entry, general: Record<string, unknown>): string {
    const said = (key: string) => {
        const f = s.fields?.find((x) => x.key === key);
        const value = f && (entry[key] ?? instead(f, entry, s.usual, general));

        return f?.type === "switch" ? (value === true ? f.label : "") : String(value ?? "").trim();
    };

    return (s.summary ?? [])
        .flatMap((part) => {
            let whole = true;

            const text = part.replace(/\{(\w+)\}/g, (_, key: string) => {
                const v = said(key);

                whole &&= !!v;
                return v;
            });

            return whole ? [text] : [];
        })
        .join(" · ");
}

export const rangeOf = (s: PluginSetting) => ({ min: s.min ?? -1e9, max: s.max ?? 1e9, step: s.step, whole: s.whole });

/** Says how much still fits, when there is a limit. */
function LongText({
    setting: f,
    value,
    placeholder,
    onSave
}: {
    setting: PluginSetting;
    value: string;
    placeholder: string;
    onSave: (value: string) => void;
}) {
    const [length, setLength] = useState(value.length);

    useEffect(() => setLength(value.length), [value]);
    return (
        <>
            <Area
                rows={f.rows ?? 3}
                style={f.rows ? { minHeight: `${f.rows * 1.5 + 1.5}em` } : undefined}
                maxLength={f.limit}
                placeholder={placeholder}
                spellCheck={false}
                value={value}
                onInput={(e) => setLength(e.currentTarget.value.length)}
                onSave={onSave}
            />
            {f.limit && (
                <small className={`letters ${length >= f.limit ? "full" : ""}`}>
                    {length.toLocaleString()} of {f.limit.toLocaleString()} letters
                </small>
            )}
        </>
    );
}

function Fields({
    plugin,
    colours,
    fields,
    entry,
    offers,
    usual: known,
    general,
    choices,
    first,
    onChange
}: {
    plugin: string;
    colours: PluginSetting["colours"];
    fields: PluginSetting[];
    usual: PluginSetting["usual"];
    entry: Entry;
    /** What the file it was read from has for some fields, to be taken over by hand. */
    offers?: Record<string, string>;
    general: Record<string, unknown>;
    choices: Choices;
    /** Stands before all others. */
    first: ReactNode;
    onChange: (key: string, value: unknown) => void;
}) {
    const shown = (f: PluginSetting) =>
        (!f.when || entry[f.when] === true) &&
        Object.entries(f.only ?? {}).every(([by, of]) => of.includes(String(entry[by] ?? "")));

    const groups = [...new Set(fields.map((f) => f.group ?? ""))];

    const field = (f: PluginSetting) => {
        const save = (value: unknown) => onChange(f.key, value);

        const usual = String(instead(f, entry, known, general) ?? "").trim();
        const without = usual || f.empty || "";

        const size =
            f.type === "list"
                ? "wide list"
                : f.wide || f.type === "names" || f.type === "switch"
                  ? "wide"
                  : f.type === "number" && !f.bar
                    ? "small"
                    : undefined;

        const range = rangeOf(f);
        const pair = sizeFields(f.key, fields);
        const offered = choices[f.from ?? ""] ?? [];
        const own = String(entry[f.key] ?? "");

        return (
            <div key={f.key} className={size}>
                {f.type === "list" ? (
                    <EntryList
                        plugin={plugin}
                        setting={f}
                        value={(entry[f.key] as Entry[]) ?? []}
                        general={{}}
                        choices={choices}
                        onSave={(v) => save(v.length ? v : undefined)}
                    />
                ) : f.type === "number" && f.bar ? (
                    <Dial
                        label={f.label}
                        hint={f.hint}
                        {...range}
                        bar
                        value={Number(entry[f.key] ?? instead(f, entry, known, general) ?? range.min)}
                        onSave={save}
                    />
                ) : f.type === "switch" ? (
                    <Switch
                        label={f.label}
                        hint={f.hint}
                        checked={entry[f.key] === true}
                        onChange={(on) => save(on || undefined)}
                    />
                ) : f.type === "names" ? (
                    <Names
                        label={f.label}
                        hint={f.hint}
                        empty={f.empty}
                        value={(entry[f.key] as string[]) ?? []}
                        names={offered}
                        from={f.from}
                        pattern={f.pattern}
                        wrong={f.wrong}
                        onSave={(v) => save(v.length ? v : undefined)}
                    />
                ) : (
                    <Field label={f.label} hint={f.hint}>
                        {f.type === "number" ? (
                            <NumberBox
                                optional
                                {...range}
                                placeholder={without}
                                value={entry[f.key] as number | undefined}
                                onSave={save}
                                onSize={
                                    pair
                                        ? (...size) =>
                                              pair.forEach((half, i) =>
                                                  onChange(half.key, within(size[i], rangeOf(half)))
                                              )
                                        : undefined
                                }
                            />
                        ) : f.type === "choice" ? (
                            <select
                                value={String(entry[f.key] ?? "")}
                                onChange={(e) => save(e.target.value || undefined)}
                            >
                                <option value="">{without || "Not chosen"}</option>
                                {f.options?.map((o) => (
                                    <option key={o}>{o}</option>
                                ))}
                            </select>
                        ) : f.type === "long" ? (
                            <LongText
                                setting={f}
                                placeholder={without}
                                value={String(entry[f.key] ?? "")}
                                onSave={(v) => save(v.trim() ? v : undefined)}
                            />
                        ) : f.from || f.options ? (
                            <NamePicker
                                label={f.label}
                                from={f.from}
                                names={f.from ? offered : f.options!}
                                empty={without}
                                pick={f.pick}
                                value={own}
                                onSave={(v) => save(v || undefined)}
                            />
                        ) : (
                            <Input
                                value={own}
                                placeholder={without}
                                spellCheck={false}
                                onSave={(v) => save(v.trim() || undefined)}
                            />
                        )}
                    </Field>
                )}
                {offers?.[f.key] && offers[f.key] !== entry[f.key] && (
                    <button
                        type="button"
                        className="load-offer"
                        title={offers[f.key]}
                        onClick={() => save(offers[f.key])}
                    >
                        <Icon name="import" size={14} />
                        {f.load ?? "Load what the file has"}
                    </button>
                )}
            </div>
        );
    };

    return groups.map((group, at) => {
        const all = fields.filter((f) => (f.group ?? "") === group && shown(f));

        // A part that can be turned off has its switch for a heading.
        const lead = all[0]?.type === "switch" && all[0].label === group ? all[0] : undefined;
        const rest = lead ? all.slice(1) : all;

        if (!all.length && at) {
            return null;
        }

        const colour = colours?.[group];
        const style = colour ? ({ "--part": colour } as CSSProperties) : undefined;

        const body = (rest.length > 0 || at === 0) && (
            <div className="entry-fields">
                {at === 0 && first}
                {rest.map(field)}
            </div>
        );

        if (all[0]?.fold) {
            const set = all.filter((f) => entry[f.key] !== undefined).length;

            return (
                <details key={group} className="entry-part" style={style}>
                    <summary>
                        <Icon name="down" size={13} />
                        <b>{group}</b>
                        {set > 0 && <small>{set} set</small>}
                    </summary>
                    {body}
                </details>
            );
        }

        return (
            <div key={group} className="entry-part" style={style}>
                {lead ? (
                    <Switch
                        label={lead.label}
                        hint={lead.hint}
                        checked={entry[lead.key] === true}
                        onChange={(on) => onChange(lead.key, on || undefined)}
                    />
                ) : (
                    <h5>{group}</h5>
                )}
                {body}
            </div>
        );
    });
}

export function EntryList({
    plugin,
    setting: s,
    value,
    general,
    choices,
    marks,
    onSave
}: {
    plugin: string;
    setting: PluginSetting;
    value: Entry[];
    /** The other settings, which count where an entry has nothing. */
    general: Record<string, unknown>;
    choices: Choices;
    /** What some entries are, by their id. Without this the first one is the default. */
    marks?: {
        id: string;
        text: string;
    }[];
    onSave: (value: Entry[]) => void;
}) {
    const [open, setOpen] = useState<string | null>(null);
    const [gone, setGone] = useState<{ entry: Entry; at: number } | null>(null);
    const [problem, setProblem] = useState("");
    // Only as long as the settings are open. By the id of the entry.
    const [offers, setOffers] = useState<Record<string, Record<string, string>>>({});
    const file = useRef<HTMLInputElement>(null);
    const now = useRef(value);

    now.current = value; // Fields save when they are left, also at once after another change.

    const save = (next: Entry[]) => {
        now.current = next;
        onSave(next);
    };

    const what = s.item ?? "entry";

    const free = (name: string) => {
        let n = 2;
        let out = name;

        while (now.current.some((e) => e.name === out)) {
            out = `${name} ${n++}`;
        }

        return out;
    };

    /** Entries without a name of their own are called after a field, and by their place. */
    const called = (e: Entry, i: number) =>
        s.by ? `${what[0].toUpperCase()}${what.slice(1)} ${i + 1}` : (e.name ?? "");

    const add = (entry: Omit<Entry, "id">) => {
        const id = freshId();

        save([...now.current, { ...entry, id, ...(s.by ? {} : { name: free(String(entry.name)) }) }]);
        setOpen(id);
        setGone(null);

        return id;
    };

    const change = (id: string, key: string, to: unknown) =>
        save(
            now.current.map((e) => {
                if (e.id !== id) {
                    return e;
                }

                const { [key]: _, ...rest } = e;

                return (to === undefined ? rest : { ...rest, [key]: to }) as Entry;
            })
        );

    const read = async (picked: File) => {
        try {
            const data = await new Promise<string>((done, fail) => {
                const r = new FileReader();

                r.onload = () => done(String(r.result).split(",")[1] ?? "");
                r.onerror = () => fail(new Error("This file could not be read."));
                r.readAsDataURL(picked);
            });

            const { offers: found, ...fields } = await api<{ offers?: Record<string, string> }>(
                "POST",
                `/plugins/${plugin}/read`,
                { data }
            );

            const id = add({ name: picked.name.replace(/\.\w+$/, "").slice(0, 60), ...fields });

            if (found) {
                setOffers((old) => ({ ...old, [id]: found }));
            }

            setProblem("");
        } catch (error) {
            setProblem((error as Error).message);
        }
    };

    const move = (at: number, by: number) => {
        const next = [...now.current];

        next.splice(at + by, 0, ...next.splice(at, 1));
        save(next);
    };

    /** By their handles, within this list. A list in an entry of another one has its own. */
    const [dragged, setDragged] = useState<string | null>(null);
    const [over, setOver] = useState<string | null>(null);

    const drop = (to: string) => {
        const all = now.current;
        const from = all.findIndex((e) => e.id === dragged);
        const at = all.findIndex((e) => e.id === to);

        if (from >= 0 && at >= 0 && from !== at) {
            move(from, at - from);
        }
    };

    return (
        <div className="entries">
            {s.hint && <p className="hint">{s.hint}</p>}
            {value.map((e, i) => {
                const title = called(e, i);

                return (
                    <section
                        key={e.id}
                        aria-label={title}
                        className={`${open === e.id ? "open" : ""} ${e.off === true ? "off" : ""} ${dragged === e.id ? "dragged" : ""} ${over === e.id && dragged !== e.id ? "over" : ""}`}
                        onDragOver={(d) => {
                            if (dragged) {
                                d.preventDefault();
                                d.stopPropagation();
                                setOver(e.id);
                            }
                        }}
                        onDrop={(d) => {
                            if (dragged) {
                                d.preventDefault();
                                d.stopPropagation();
                                drop(e.id);
                                setDragged(null);
                                setOver(null);
                            }
                        }}
                    >
                        <header>
                            {value.length > 1 && (
                                <span
                                    className="grip"
                                    draggable
                                    title={`Drag to move ${title}`}
                                    onDragStart={(d) => {
                                        d.stopPropagation();
                                        d.dataTransfer.effectAllowed = "move";
                                        d.dataTransfer.setData("application/x-entry", e.id);
                                        d.dataTransfer.setDragImage(d.currentTarget.closest("section")!, 12, 20);
                                        setDragged(e.id);
                                    }}
                                    onDragEnd={() => {
                                        setDragged(null);
                                        setOver(null);
                                    }}
                                >
                                    <Icon name="grip" size={15} />
                                </span>
                            )}
                            <button
                                type="button"
                                className="entry-name"
                                aria-expanded={open === e.id}
                                onClick={() => setOpen(open === e.id ? null : e.id)}
                            >
                                <Icon name="down" size={14} />
                                <span>
                                    {s.by ? (
                                        <>
                                            <i>{i + 1}</i>
                                            {String(e[s.by] ?? "") || `New ${what}`}
                                        </>
                                    ) : (
                                        e.name
                                    )}
                                    {marks
                                        ? marks.filter((m) => m.id === e.id).map((m) => <em key={m.text}>{m.text}</em>)
                                        : !s.by && i === 0 && value.length > 1 && <em>Default</em>}
                                </span>
                                {open !== e.id && s.summary && <small>{summary(s, e, general)}</small>}
                            </button>
                            {value.length > 1 && (
                                <>
                                    <IconButton
                                        icon="up"
                                        size={14}
                                        label={`Move ${title} up`}
                                        disabled={!i}
                                        onClick={() => move(i, -1)}
                                    />
                                    <IconButton
                                        icon="down"
                                        size={14}
                                        label={`Move ${title} down`}
                                        disabled={i === value.length - 1}
                                        onClick={() => move(i, 1)}
                                    />
                                </>
                            )}
                            <IconButton icon="copy" size={14} label={`Copy ${title}`} onClick={() => add(e)} />
                            <IconButton
                                icon="trash"
                                size={14}
                                label={`Delete ${title}`}
                                onClick={() => {
                                    save(now.current.filter((x) => x.id !== e.id));
                                    setGone({ entry: e, at: i });
                                }}
                            />
                        </header>
                        {open === e.id && (
                            <div className="entry">
                                <Fields
                                    plugin={plugin}
                                    colours={s.colours}
                                    fields={s.fields ?? []}
                                    usual={s.usual}
                                    entry={e}
                                    offers={offers[e.id]}
                                    general={general}
                                    choices={choices}
                                    onChange={(key, to) => change(e.id, key, to)}
                                    first={
                                        !s.by && (
                                            <div>
                                                <Field label="Name">
                                                    <Input
                                                        value={e.name ?? ""}
                                                        maxLength={80}
                                                        onSave={(name) =>
                                                            name.trim() && change(e.id, "name", name.trim())
                                                        }
                                                    />
                                                </Field>
                                            </div>
                                        )
                                    }
                                />
                            </div>
                        )}
                    </section>
                );
            })}
            {gone && (
                <p className="hint" role="status">
                    {s.by ? String(gone.entry[s.by] ?? "") || `The ${what}` : gone.entry.name} is deleted.{" "}
                    <button
                        type="button"
                        className="link"
                        onClick={() => {
                            const next = [...now.current];

                            next.splice(gone.at, 0, gone.entry);
                            save(next);
                            setGone(null);
                        }}
                    >
                        Undo
                    </button>
                </p>
            )}
            {problem && (
                <p className="outcome error" role="alert">
                    {problem}
                </p>
            )}
            <div className="entry-buttons">
                <button
                    type="button"
                    className={s.by ? "add" : undefined}
                    onClick={() => add(s.by ? {} : { name: `New ${what}` })}
                >
                    {s.by ? (
                        <>
                            <Icon name="plus" size={14} />
                            Add {value.length ? "another" : "a"} {what}
                        </>
                    ) : (
                        `New ${what}`
                    )}
                </button>
                {s.read && (
                    <button type="button" onClick={() => file.current?.click()}>
                        {s.read}
                    </button>
                )}
                {s.read && (
                    <input
                        ref={file}
                        type="file"
                        accept="image/*"
                        hidden
                        aria-label={s.read}
                        onChange={(e) => {
                            const f = e.target.files?.[0];

                            e.target.value = "";

                            if (f) {
                                void read(f);
                            }
                        }}
                    />
                )}
            </div>
        </div>
    );
}
