import { useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { NumberBox } from "./fields";
import { Icon } from "./icons";
import { useServer } from "./server";
import type { LoadOptions, Model, Settings } from "./types";
import { Choice, Dialog, Field, Switch } from "./ui";

const gb = (bytes: number) => `${(bytes / 1e9).toFixed(1)} GB`;

type OnOff = "auto" | "on" | "off";

const three: Record<OnOff, string> = { auto: "The server decides", on: "On", off: "Off" };
const state = (v?: boolean): OnOff => (v === undefined ? "auto" : v ? "on" : "off");

function LoadForm({
    model,
    loaded,
    before,
    busy,
    onLoad,
    onClose
}: {
    model: Model;
    loaded: Model[];
    before: LoadOptions;
    busy: boolean;
    onLoad: (options: LoadOptions, unload: string[]) => void;
    onClose: () => void;
}) {
    const [options, setOptions] = useState<LoadOptions>(before);
    const [alone, setAlone] = useState(true);
    const put = (changes: LoadOptions) => setOptions((old) => ({ ...old, ...changes }));
    const others = loaded.flatMap((m) => m.instances ?? []);

    const { options: known, name } = useServer();
    const can = (key: keyof LoadOptions) => known.includes(key);

    const flag = (key: "flash_attention" | "offload_kv_cache_to_gpu", label: string) =>
        can(key) && (
            <Choice
                label={label}
                options={three}
                value={state(options[key])}
                onChange={(v) => put({ [key]: v === "auto" ? undefined : v === "on" })}
            />
        );

    return (
        <form
            className="load-form"
            aria-label={`Load ${model.name}`}
            onSubmit={(e) => {
                e.preventDefault();
                onLoad(options, alone ? others.map((i) => i.id) : []);
            }}
        >
            <div className="load-numbers">
                {can("context_length") && (
                    <Field
                        label="Context length"
                        hint={
                            model.max_context_length
                                ? `Up to ${model.max_context_length.toLocaleString()} tokens. More takes more video memory.`
                                : undefined
                        }
                    >
                        <NumberBox
                            min={256}
                            max={model.max_context_length ?? 10_000_000}
                            whole
                            optional
                            placeholder="The server decides"
                            value={options.context_length}
                            onSave={(v) => put({ context_length: v })}
                        />
                    </Field>
                )}
                {can("eval_batch_size") && (
                    <Field label="Batch size" hint="Tokens read in one go.">
                        <NumberBox
                            min={1}
                            max={65_536}
                            whole
                            optional
                            placeholder="The server decides"
                            value={options.eval_batch_size}
                            onSave={(v) => put({ eval_batch_size: v })}
                        />
                    </Field>
                )}
                {can("num_experts") && (
                    <Field label="Experts" hint="Only for models made of experts (MoE).">
                        <NumberBox
                            min={1}
                            max={1024}
                            whole
                            optional
                            placeholder="The server decides"
                            value={options.num_experts}
                            onSave={(v) => put({ num_experts: v })}
                        />
                    </Field>
                )}
            </div>
            {flag("flash_attention", "Flash attention")}
            {flag("offload_kv_cache_to_gpu", "Keep the cache on the GPU")}
            {!known.length && <p className="hint">It is loaded as it is set up in {name}.</p>}
            {others.length > 0 && (
                <Switch
                    label="Unload first what is loaded"
                    hint={loaded.map((m) => m.name).join(", ")}
                    checked={alone}
                    onChange={setAlone}
                />
            )}
            <div className="editor-buttons">
                <button type="submit" className="primary" disabled={busy}>
                    Load
                </button>
                <button type="button" onClick={onClose}>
                    Cancel
                </button>
            </div>
        </form>
    );
}

/** Loads and unloads models, where the model server can do that. Nothing here happens without a click. */
export function ModelsDialog({
    models,
    settings,
    loading,
    onChanged,
    onClose
}: {
    models: Model[];
    settings: Settings;
    /** What is being loaded, as the server knows it. */
    loading: { key: string; name: string; since: number } | null;
    onChanged: () => void;
    onClose: () => void;
}) {
    const server = useServer();
    const [query, setQuery] = useState("");
    const [open, setOpen] = useState<string | null>(null);
    const [work, setWork] = useState<{ key: string; since: number } | null>(null);
    const [error, setError] = useState("");
    const [used, setUsed] = useState(settings.load_options);
    const [, tick] = useState(0);
    const now = work ?? loading;

    useEffect(() => {
        if (!now) {
            return;
        }

        const timer = setInterval(() => {
            tick((n) => n + 1);

            if (!work) {
                onChanged();
            }
        }, 1000);

        return () => clearInterval(timer);
    }, [!!now, !!work]);

    const loaded = models.filter((m) => m.loaded);

    const rest = useMemo(() => {
        const words = query.toLowerCase().split(/\s+/).filter(Boolean);

        return models.filter(
            (m) => !m.loaded && words.every((w) => `${m.name} ${m.key ?? m.id}`.toLowerCase().includes(w))
        );
    }, [models, query]);

    const run = async (key: string, call: Promise<unknown>) => {
        setWork({ key, since: Date.now() });
        setError("");

        try {
            await call;
            setOpen(null);
        } catch (e) {
            setError((e as Error).message);
        }

        setWork(null);
        onChanged();
    };

    const load = (m: Model, options: LoadOptions, unload: string[]) => {
        setUsed((old) => ({ ...old, [m.key!]: options }));
        void run(m.key!, api("POST", "/models/load", { model: m.key, options, unload }));
    };

    const facts = (m: Model) => [m.quantization, m.size && gb(m.size)].filter(Boolean).join(" · ");
    const known = server.can("load") && models.some((m) => m.key);

    return (
        <Dialog title={`Models in ${server.name}`} onClose={onClose} wide>
            <div className="models-dialog">
                {error && (
                    <p className="banner error" role="alert">
                        {error}
                    </p>
                )}
                {!known && (
                    <p className="hint">
                        {models.length
                            ? "Models cannot be loaded or unloaded from here with this server."
                            : `${server.Name} is not reachable, or has no models.`}
                    </p>
                )}
                {known && (
                    <section aria-label="Loaded models">
                        <h3>Loaded</h3>
                        {!loaded.length && <p className="hint">None</p>}
                        <ul>
                            {loaded.flatMap((m) =>
                                (m.instances ?? []).map((i) => (
                                    <li key={i.id}>
                                        <Icon name="box" size={17} />
                                        <span>
                                            <b>{m.name}</b>
                                            <small>{i.id}</small>
                                            <small>
                                                {[
                                                    facts(m),
                                                    typeof i.config.context_length === "number" &&
                                                        `context ${i.config.context_length.toLocaleString()}`
                                                ]
                                                    .filter(Boolean)
                                                    .join(" · ")}
                                            </small>
                                        </span>
                                        <button
                                            type="button"
                                            disabled={!!now}
                                            onClick={() => void run(i.id, api("POST", "/models/unload", { id: i.id }))}
                                        >
                                            {work?.key === i.id ? "Unloading…" : "Unload"}
                                        </button>
                                    </li>
                                ))
                            )}
                        </ul>
                    </section>
                )}
                {known && (
                    <section aria-label="Other models">
                        <h3>Not loaded</h3>
                        {models.length - loaded.length > 8 && (
                            <input
                                type="search"
                                aria-label="Search models to load"
                                placeholder="Search"
                                value={query}
                                onChange={(e) => setQuery(e.target.value)}
                            />
                        )}
                        {!rest.length && <p className="hint">{query ? "No model matches." : "None"}</p>}
                        <ul>
                            {rest.map((m) => (
                                <li key={m.key} className={open === m.key ? "open" : ""}>
                                    <Icon name="box" size={17} />
                                    <span>
                                        <b>{m.name}</b>
                                        <small>{m.key}</small>
                                        <small>{facts(m)}</small>
                                    </span>
                                    {now?.key === m.key ? (
                                        <span className="working" role="status">
                                            <span className="spinner" />
                                            Loading for {Math.max(0, Math.round((Date.now() - now!.since) / 1000))} s
                                        </span>
                                    ) : (
                                        open !== m.key && (
                                            <button type="button" disabled={!!now} onClick={() => setOpen(m.key!)}>
                                                Load…
                                            </button>
                                        )
                                    )}
                                    {open === m.key && now?.key !== m.key && (
                                        <LoadForm
                                            model={m}
                                            loaded={loaded}
                                            before={used[m.key!] ?? {}}
                                            busy={!!now}
                                            onLoad={(options, unload) => load(m, options, unload)}
                                            onClose={() => setOpen(null)}
                                        />
                                    )}
                                </li>
                            ))}
                        </ul>
                    </section>
                )}
            </div>
        </Dialog>
    );
}
