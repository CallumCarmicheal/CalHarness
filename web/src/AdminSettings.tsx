import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { ModelCapabilities, type Capabilities } from "./Capabilities";
import { Input } from "./fields";
import { Icon } from "./icons";
import { nameOfSetting, SETTINGS_OF, type UserKey } from "./settingKeys";
import type { Settings } from "./types";
import { Field } from "./ui";

type Access = "change" | "see" | "hidden";

interface Rule extends Partial<Capabilities> {
    name?: string;
    off?: boolean;
    /** It may see and decide calls that have to do with passwords or keys, for auto-approve. */
    sensitive?: boolean;
}

interface Shown {
    /** What counts for everyone, and what the administrator at hand has. */
    settings: Pick<Settings, UserKey>;
    mine: Pick<Settings, UserKey>;
    access: Partial<Record<UserKey, "see" | "hidden">>;
    load_by: "admins" | "everyone";
    models: { key: string; original: string; loaded: boolean | null; told: Capabilities }[];
    rules: Record<string, Rule>;
    error: string | null;
}

const NOTHING: Capabilities = { vision: null, context_length: null, efforts: [] };

const ACCESS: Record<Access, string> = { change: "Can change it", see: "Can only see it", hidden: "Do not see it" };

function text(value: unknown, name: (id: string) => string): string {
    if (typeof value === "boolean") {
        return value ? "On" : "Off";
    }

    if (value && typeof value === "object") {
        return (
            Object.entries(value)
                .map(([k, v]) => `${k.replaceAll("_", " ")} ${v}`)
                .join(", ") || "Not set"
        );
    }

    const words = name(String(value)).trim();

    return words.length > 60 ? `${words.slice(0, 60)}…` : words || "Not set";
}

/** Which models there are for the users, what they are called, and which settings each user has a say in. */
export function AdminSettings({
    onChanged
}: {
    /** The rest of the page reads settings and models again. */
    onChanged: () => void;
}) {
    const [all, setAll] = useState<Shown | null>(null);
    const [error, setError] = useState("");
    const [find, setFind] = useState("");

    useEffect(() => {
        api<Shown>("GET", "/admin/settings").then(setAll, (e: Error) => setError(e.message));
    }, []);

    const last = useRef(0);

    /** Shown at once, so that the next change stands on this one also before the server has answered. */
    const save = (
        changes: {
            model_rules?: Record<string, Rule>;
            setting_access?: Shown["access"];
            load_by?: Shown["load_by"];
        } & Partial<Pick<Settings, UserKey>>
    ) => {
        const { model_rules, setting_access, load_by, ...settings } = changes;
        const mine = ++last.current;

        setAll(
            (old) =>
                old && {
                    ...old,
                    rules: model_rules ?? old.rules,
                    access: setting_access ?? old.access,
                    load_by: load_by ?? old.load_by,
                    settings: { ...old.settings, ...settings }
                }
        );

        void api<Shown>("PATCH", "/admin/settings", changes).then(
            (s) => {
                if (mine === last.current) {
                    setAll(s);
                }

                setError("");
                onChanged();
            },
            (e: Error) => {
                setError(e.message);
                void api<Shown>("GET", "/admin/settings").then(setAll, () => {});
            }
        );
    };

    /** Also those that have a rule and are not there just now, so that it can be taken back. */
    const models = useMemo(() => {
        if (!all) {
            return [];
        }

        const there = new Set(all.models.map((m) => m.key));

        return [
            ...all.models,
            ...Object.keys(all.rules)
                .filter((key) => !there.has(key))
                .map((key) => ({ key, original: key, loaded: null, told: NOTHING }))
        ];
    }, [all]);

    if (!all) {
        return error ? (
            <p className="outcome error" role="alert">
                {error}
            </p>
        ) : null;
    }

    const words = find.toLowerCase().split(/\s+/).filter(Boolean);

    const shown = models.filter((m) =>
        words.every((w) => `${m.original} ${m.key} ${all.rules[m.key]?.name ?? ""}`.toLowerCase().includes(w))
    );

    const rule = (key: string, change: Rule) =>
        save({ model_rules: { ...all.rules, [key]: { ...all.rules[key], ...change } } });

    const called = (id: string) => all.rules[id]?.name ?? all.models.find((m) => m.key === id)?.original ?? id;

    return (
        <>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <section className="admin-card">
                <h3>Models</h3>
                <p className="hint">
                    A name you write here stands everywhere in place of the one of the model server. A model that is off
                    is offered to nobody, and answers nothing: no reply, no title, no summary.
                </p>
                <p className="hint">
                    A model with &ldquo;Allow usage for sensitive queries&rdquo; may also decide for auto-approve about
                    calls that have to do with passwords or keys, and gets to read them. Turn it on for models that run
                    on a computer you trust. Deleting, system settings and the like stay with the user.
                </p>
                <p className="hint">
                    Model servers often do not say what a model can do, or say it wrong. Under
                    &ldquo;Capabilities&rdquo; you set it yourself. The reasoning levels can then be chosen beside the
                    message box. Only pick those that the model has: another one can do the same as its neighbour, or
                    make answers fail. &ldquo;Off&rdquo; also keeps titles and summaries short, which are then written
                    without thinking.
                </p>
                <Field label="Who loads and unloads models" hint="A model takes memory from everyone.">
                    <select value={all.load_by} onChange={(e) => save({ load_by: e.target.value as Shown["load_by"] })}>
                        <option value="admins">Only administrators</option>
                        <option value="everyone">Everyone</option>
                    </select>
                </Field>
                {all.error && <p className="outcome error">{all.error}</p>}
                {models.length > 8 && (
                    <input
                        type="search"
                        aria-label="Find a model"
                        placeholder="Find a model"
                        value={find}
                        onChange={(e) => setFind(e.target.value)}
                    />
                )}
                <ul className="admin-rows models" aria-label="Models">
                    {shown.map((m) => {
                        const own = all.rules[m.key] ?? {};

                        return (
                            <li key={m.key} className={own.off ? "off" : ""}>
                                <span>
                                    <b>{m.original}</b>
                                    {m.key !== m.original && <small>{m.key}</small>}
                                    <label className="sensitive">
                                        <input
                                            type="checkbox"
                                            aria-label={`Allow usage of ${called(m.key)} for sensitive queries`}
                                            checked={!!own.sensitive}
                                            onChange={(e) => rule(m.key, { sensitive: e.target.checked })}
                                        />
                                        Allow usage for sensitive queries
                                    </label>
                                    <ModelCapabilities
                                        name={called(m.key)}
                                        told={m.told}
                                        own={own}
                                        onChange={(change) => rule(m.key, change)}
                                    />
                                </span>
                                <Input
                                    aria-label={`Name for ${m.original}`}
                                    placeholder="Name of your own"
                                    maxLength={100}
                                    value={own.name ?? ""}
                                    onSave={(name) => rule(m.key, { name })}
                                />
                                <input
                                    type="checkbox"
                                    role="switch"
                                    aria-label={`${called(m.key)} can be used`}
                                    data-tip={own.off ? "Off\nNobody can use it" : "On\nEveryone can use it"}
                                    checked={!own.off}
                                    onChange={(e) => rule(m.key, { off: !e.target.checked })}
                                />
                            </li>
                        );
                    })}
                    {!shown.length && (
                        <li className="hint">{words.length ? "No model matches." : "There are no models."}</li>
                    )}
                </ul>
            </section>
            <section className="admin-card">
                <h3>Settings of the users</h3>
                <p className="hint">
                    Everyone has these settings for themselves, and starts with what stands here. To change that, set it
                    for yourself as you like it, then use yours for everyone. What users cannot change is for all of
                    them as it stands here, also in chats that had it another way. Administrators can always change
                    their own.
                </p>
                <div className="admin-kinds">
                    {Object.entries(SETTINGS_OF).map(([section, keys]) => (
                        <details key={section} className="admin-settings">
                            <summary>
                                <Icon name="down" size={13} />
                                {section}
                                <small>
                                    {((n) => (n ? `${n} kept by you` : ""))(keys.filter((k) => all.access[k]).length)}
                                </small>
                            </summary>
                            <ul className="admin-rows" aria-label={section}>
                                {keys.map((key) => {
                                    const differs = JSON.stringify(all.mine[key]) !== JSON.stringify(all.settings[key]);

                                    return (
                                        <li key={key}>
                                            <span>
                                                <b>{nameOfSetting[key]}</b>
                                                <small>For everyone: {text(all.settings[key], called)}</small>
                                            </span>
                                            {differs ? (
                                                <button
                                                    type="button"
                                                    aria-label={`${nameOfSetting[key]}: use mine for everyone`}
                                                    data-tip={`Yours\n${text(all.mine[key], called)}`}
                                                    onClick={() => save({ [key]: all.mine[key] })}
                                                >
                                                    Use mine for everyone
                                                </button>
                                            ) : (
                                                <i />
                                            )}
                                            <select
                                                aria-label={`${nameOfSetting[key]}: what users can do`}
                                                value={all.access[key] ?? "change"}
                                                onChange={(e) => {
                                                    const { [key]: _, ...rest } = all.access;

                                                    save({
                                                        setting_access:
                                                            e.target.value === "change"
                                                                ? rest
                                                                : { ...rest, [key]: e.target.value }
                                                    });
                                                }}
                                            >
                                                {Object.entries(ACCESS).map(([id, name]) => (
                                                    <option key={id} value={id}>
                                                        {name}
                                                    </option>
                                                ))}
                                            </select>
                                        </li>
                                    );
                                })}
                            </ul>
                        </details>
                    ))}
                </div>
            </section>
        </>
    );
}
