import { createContext, useContext, useMemo, useState } from "react";
import { Icon } from "./icons";
import { nameRows, partsOf, sameName, type NameRow } from "./names";
import { usePickList } from "./pickList";

/** What the fields of one plugin share: why there are no names, how to ask again, and the names that are set anywhere, by their list. */
export const NamesContext = createContext<{
    note: string;
    asking: boolean;
    look?: () => void;
    used: Record<string, string[]>;
}>({ note: "", asking: false, used: {} });

/** A list of names in the look of the model picker. Others can be typed, since the program that knows them may not run. */
export function NamePicker({
    label,
    value,
    names,
    from = "",
    empty,
    text,
    without = [],
    pick,
    onSave
}: {
    label: string;
    value: string;
    names: string[];
    /** The list they come from. */
    from?: string;
    /** What counts without one. Without this, one must be chosen. */
    empty?: string;
    /** Stands on the button in place of the value. */
    text?: string;
    /** Those that are chosen already. */
    without?: string[];
    /** Only those offered. */
    pick?: boolean;
    onSave: (value: string) => void;
}) {
    const { note, asking, look, used } = useContext(NamesContext);

    const [query, setQuery] = useState("");

    const typed = query.trim();

    const rows = useMemo(() => {
        const row = (value: string, name: string, folder: string): NameRow => ({
            value,
            name,
            folder,
            group: "",
            hash: "",
            kinds: []
        });

        const found = nameRows(names, used[from] ?? [], query).filter(
            (r) => !without.some((w) => sameName(w, r.value))
        );

        return [
            ...(empty !== undefined && !typed
                ? [row("", empty || "Nothing", empty ? "When nothing is chosen here" : "")]
                : []),
            ...found,
            ...(typed && !pick && !found.some((r) => sameName(r.value, typed))
                ? [row(typed, `Use “${typed}”`, names.length ? "Not in the list" : "")]
                : [])
        ];
    }, [names, used, from, query, empty, pick, without.join("\n")]);

    const chosen = (r: NameRow) => (r.value && value ? sameName(r.value, value) : r.value === value);
    const unknown = !!value && names.length > 0 && !names.some((n) => sameName(n, value));
    const shown = value ? partsOf(value) : null;

    const picks = usePickList(rows, query, setQuery);
    const { open } = picks;

    const show = () => {
        const isWide = from === "checkpoints" || names.some((n) => n.length > 40);

        picks.toggle(isWide ? 580 : 320, rows.findIndex(chosen));
    };

    const choose = (row?: NameRow) => {
        if (!row) {
            return;
        }

        picks.close();

        if (row.value !== value) {
            onSave(row.value);
        }
    };

    return (
        <span
            className="name-picker"
            onClick={(e) => {
                if (!picks.button.current!.contains(e.target as Node)) {
                    e.preventDefault();
                } /* The label around it would press the button. */
            }}
        >
            <button
                ref={picks.button}
                type="button"
                className={value ? "" : "empty"}
                aria-label={`${label}: ${text ?? (value || empty || "Not chosen")}`}
                aria-haspopup="listbox"
                aria-expanded={open}
                data-tip={
                    value && !text ? `${value}${unknown ? "\nIt is not among those that were found." : ""}` : undefined
                }
                onClick={show}
            >
                {unknown && <Icon name="info" size={14} />}
                <span>{text ?? shown?.name ?? (empty || "Not chosen")}</span>
                {!text &&
                    shown?.kinds.map((k) => (
                        <small key={k} className="tag">
                            {k}
                        </small>
                    ))}
                <Icon name="down" size={13} />
            </button>
            <div
                ref={picks.list}
                popover="auto"
                className="model-list"
                onToggle={(e) => picks.setOpen(e.newState === "open")}
            >
                <input
                    {...picks.search(choose)}
                    className="model-search"
                    aria-label={`Search ${label}`}
                    spellCheck={false}
                    placeholder={pick ? "Search" : "Search, or type a name"}
                />
                <div role="listbox" id={picks.id} aria-label={label}>
                    {open &&
                        rows.map((r, i) => {
                            const inside =
                                r.group && r.folder.startsWith(r.group) ? r.folder.slice(r.group.length + 1) : r.folder;

                            return (
                                <div key={`${r.group}\n${r.value}`} role="presentation">
                                    {r.group && r.group !== rows[i - 1]?.group && <h4>{r.group}</h4>}
                                    <div {...picks.option(i, chosen(r))} onClick={() => choose(r)}>
                                        <span>
                                            <span>{r.name}</span>
                                            {(inside || r.hash) && (
                                                <small>{[inside, r.hash].filter(Boolean).join(" · ")}</small>
                                            )}
                                        </span>
                                        {r.kinds.map((k) => (
                                            <small key={k} className="tag">
                                                {k}
                                            </small>
                                        ))}
                                        {chosen(r) && <Icon name="check" size={14} />}
                                    </div>
                                </div>
                            );
                        })}
                    {open && !rows.length && (
                        <p className="hint">
                            {names.length && typed ? `Nothing matches “${typed}”.` : "There is nothing to choose from."}
                        </p>
                    )}
                </div>
                {open && !!note && (
                    <p className="hint" role="status">
                        {note}
                    </p>
                )}
                {look && (
                    <button type="button" className="manage" disabled={asking} onClick={look}>
                        {asking ? <span className="spinner" /> : <Icon name="retry" size={14} />}Look again
                    </button>
                )}
            </div>
        </span>
    );
}
