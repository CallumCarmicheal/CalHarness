import { useNames } from "./modelNames";
import { useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "./icons";
import { usePickList } from "./pickList";
import type { Model } from "./types";

interface Row {
    id: string;
    name: string;
    detail: string;
    model?: Model;
    group: string;
}

/** A short name is often shared by several versions, so the id is always shown too. */
export function ModelPicker({
    value,
    models,
    empty,
    placeholder = "Choose a model",
    label,
    onChange,
    onOpen,
    onManage,
    ask = 0
}: {
    value: string;
    models: Model[];
    /** The name of "no fixed model", if that can be chosen. */
    empty?: string;
    placeholder?: string;
    label?: string;
    onChange: (id: string) => void;
    onOpen?: () => void;
    /** Loading and unloading. */
    onManage?: () => void;
    /** Opens the list when it goes up. */
    ask?: number;
}) {
    const [query, setQuery] = useState("");

    const rows = useMemo(() => {
        const words = query.toLowerCase().split(/\s+/).filter(Boolean);

        const row =
            (group: string) =>
            (m: Model): Row => ({ id: m.id, name: m.name, detail: m.id, model: m, group });

        const all = [...models.filter((m) => m.loaded).map(row("Loaded")), ...models.map(row("All models"))];
        const found = all.filter((r) => words.every((w) => `${r.name} ${r.id}`.toLowerCase().includes(w)));

        return empty && !words.length ? [{ id: "", name: empty, detail: "", group: "" }, ...found] : found;
    }, [models, query, empty]);

    const picks = usePickList(rows, query, setQuery);

    const show = () => {
        const chosen = rows.findIndex((r) => r.id === value);

        if (picks.toggle(580, chosen)) {
            onOpen?.();
        }
    };

    const showNow = useRef(show);

    showNow.current = show;

    useEffect(() => {
        if (ask && !picks.list.current!.matches(":popover-open")) {
            showNow.current();
        }
    }, [ask]);

    const choose = (row?: Row) => {
        if (!row) {
            return;
        }

        picks.close();

        if (row.id !== value) {
            onChange(row.id);
        }
    };

    const called = useNames();
    const current = models.find((m) => m.id === value);

    const name = value ? (current?.name ?? `${called(value)} (not available)`) : (empty ?? placeholder);

    return (
        <span
            className="model-picker"
            data-tip={`Model\n${name}${current ? (current.loaded === false ? "\nNot loaded yet" : current.loaded ? "\nLoaded" : "") : ""}`}
        >
            <button
                ref={picks.button}
                type="button"
                className={!value && !empty ? "unset" : ""}
                aria-label={label && `${label}: ${name}`}
                aria-haspopup="listbox"
                aria-expanded={picks.open}
                onClick={show}
            >
                {current && <i className={current.loaded ? "on" : ""} />}
                <span>{name}</span>
                <Icon name="down" size={13} />
            </button>
            {/* In a label, a click in the list would press the button again and open it anew. */}
            <div
                ref={picks.list}
                popover="auto"
                className="model-list"
                onClick={(e) => e.preventDefault()}
                onToggle={(e) => picks.setOpen(e.newState === "open")}
            >
                <input {...picks.search(choose)} aria-label="Search models" placeholder="Search models" />
                <div role="listbox" id={picks.id} aria-label="Models">
                    {rows.map((r, i) => (
                        <div key={`${r.group}${r.id}`} role="presentation">
                            {r.group && r.group !== rows[i - 1]?.group && <h4>{r.group}</h4>}
                            <div {...picks.option(i, r.id === value)} onClick={() => choose(r)}>
                                {r.model && <i className={r.model.loaded ? "on" : ""} />}
                                <span>
                                    <span>{r.name}</span>
                                    {r.detail && <small>{r.detail}</small>}
                                </span>
                                {r.model?.vision && <small className="tag">Images</small>}
                                {!!r.model?.context_length && (
                                    <small>{Math.round(r.model.context_length / 1000)}K</small>
                                )}
                                {r.id === value && <Icon name="check" size={14} />}
                            </div>
                        </div>
                    ))}
                    {!rows.length && (
                        <p className="hint">
                            {models.length ? `No model matches “${query}”.` : "There are no models."}
                        </p>
                    )}
                </div>
                {onManage && (
                    <button
                        type="button"
                        className="manage"
                        onClick={() => {
                            picks.list.current!.hidePopover();
                            onManage();
                        }}
                    >
                        <Icon name="sliders" size={14} />
                        Load or unload models…
                    </button>
                )}
            </div>
        </span>
    );
}
