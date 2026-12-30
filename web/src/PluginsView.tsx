import { OwnTextsButton } from "./OwnTexts";
import { openOwnTexts } from "./telling";
import { PluginFile } from "./PluginSettingsFile";
import { Fragment, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { Address, Area, Dial, Input, NumberBox, within } from "./fields";
import { NamePicker, NamesContext } from "./NamePicker";
import { EntryList, rangeOf, summary, type Choices } from "./PluginEntries";
import { sizeFields } from "./sizes";
import type { Plugin, PluginList, PluginSetting, Usual } from "./types";
import { Field, Group, Part, Switch } from "./ui";

interface Props {
    list: PluginList | null;
    onList: (list: PluginList) => void;
    /** Show how plugins are in this chat, and change them only there. */
    chat?: string;
    general?: PluginList | null;
}

export const pluginSection = (p: Plugin) => `plugin:${p.id}`;

/** Lists are the same in every chat, and a few settings are only there for one. */
const isFor = (s: PluginSetting, chat: boolean) => (chat ? s.type !== "list" : !s.chat);

/** The headings inside a plugin's section, in the order they first appear. */
export const pluginParts = (p: Plugin, chat = false) => [
    ...new Set(p.settings.filter((s) => isFor(s, chat)).map((s) => s.group ?? ""))
];

/** An entry of a list of the plugin. */
function Picked({
    setting: s,
    value,
    plugin,
    onSave
}: {
    setting: PluginSetting;
    value: string;
    plugin: Plugin;
    onSave: (value: string) => void;
}) {
    const all = ((plugin.values[s.of!] ?? []) as { id: string; name?: string; [key: string]: unknown }[]).filter(
        (e) => !s.with || e[s.with] === true || e.id === value
    );

    return (
        <select value={all.some((e) => e.id === value) ? value : ""} onChange={(e) => onSave(e.target.value)}>
            <option value="">{s.empty || "None"}</option>
            {all.map((e) => (
                <option key={e.id} value={e.id}>
                    {e.name}
                </option>
            ))}
        </select>
    );
}

/** A switch for each entry of a list of the plugin. The value has the ids of those that are off, so a new one is on. */
function Offered({
    setting: s,
    value,
    plugin,
    onSave
}: {
    setting: PluginSetting;
    value: string[];
    plugin: Plugin;
    onSave: (off: string[] | null) => void;
}) {
    const list = plugin.settings.find((o) => o.key === s.of)!;
    const all = (plugin.values[s.of!] ?? []) as { id: string; name?: string; about?: string }[];
    const [off, setOff] = useState(value); // Shown at once, so that the next click does not undo this one.

    useEffect(() => setOff(value), [value.join()]);

    const save = (ids: string[]) => {
        setOff(ids);
        onSave(ids.length ? ids : null);
    };

    const left = all.filter((e) => !off.includes(e.id)).length;

    return (
        <fieldset className="offered">
            <legend>{s.label}</legend>
            {s.hint && <p className="hint">{s.hint}</p>}
            {all.length > 0 && (
                <div className="offered-all">
                    <span role="status">
                        {left} of {all.length} on
                    </span>
                    <button type="button" className="link" disabled={left === all.length} onClick={() => save([])}>
                        All
                    </button>
                    <button type="button" className="link" disabled={!left} onClick={() => save(all.map((e) => e.id))}>
                        None
                    </button>
                </div>
            )}
            {all.map((e) => (
                <Switch
                    key={e.id}
                    label={e.name || "Without a name"}
                    hint={[summary(list, e, plugin.values), e.about?.trim()].filter(Boolean).join(". ")}
                    checked={!off.includes(e.id)}
                    onChange={(on) => save(on ? off.filter((id) => id !== e.id) : [...off, e.id])}
                />
            ))}
            {!all.length && <p className="hint">There are none yet. They are made in the general settings.</p>}
        </fieldset>
    );
}

/** Entries that another setting picks, with what they are then. */
const marksIn = (list: PluginSetting, plugin: Plugin) => {
    const by = plugin.settings.filter((s) => s.of === list.key && s.mark);

    return by.length
        ? by.flatMap((s) => (plugin.values[s.key] ? [{ id: String(plugin.values[s.key]), text: s.mark! }] : []))
        : undefined;
};

function Control({
    setting: s,
    value,
    plugin,
    choices,
    onSave,
    onSet
}: {
    setting: PluginSetting;
    value: unknown;
    plugin: Plugin;
    choices: Choices;
    onSave: (value: unknown) => void;
    /** Several at once. */
    onSet: (values: Record<string, unknown>) => void;
}) {
    if (s.type === "switch") {
        return <Switch label={s.label} hint={s.hint} checked={value === true} onChange={onSave} />;
    }

    if (s.type === "list") {
        return (
            <EntryList
                plugin={plugin.id}
                setting={s}
                value={value as never}
                general={plugin.values}
                choices={choices}
                marks={marksIn(s, plugin)}
                onSave={onSave}
            />
        );
    }

    if (s.type === "names" && s.of) {
        return <Offered setting={s} value={(value ?? []) as string[]} plugin={plugin} onSave={onSave} />;
    }

    const range = rangeOf(s);
    const pair = sizeFields(s.key, plugin.settings);

    if (s.type === "number" && s.min !== undefined && s.max !== undefined && s.bar) {
        return <Dial label={s.label} hint={s.hint} {...range} bar value={Number(value)} onSave={onSave} />;
    }

    return (
        <Field label={s.label} hint={s.hint}>
            {s.type === "choice" ? (
                <select value={String(value)} onChange={(e) => onSave(e.target.value)}>
                    {s.options?.map((o) => (
                        <option key={o}>{o}</option>
                    ))}
                </select>
            ) : s.type === "long" ? (
                <Area rows={2} value={String(value)} onSave={onSave} />
            ) : s.of ? (
                <Picked setting={s} value={String(value)} plugin={plugin} onSave={onSave} />
            ) : s.type === "number" ? (
                <NumberBox
                    {...range}
                    value={Number(value)}
                    onSave={onSave}
                    onSize={
                        pair
                            ? (...size) =>
                                  onSet(
                                      Object.fromEntries(
                                          pair.map((half, i) => [half.key, within(size[i], rangeOf(half))])
                                      )
                                  )
                            : undefined
                    }
                />
            ) : s.type === "url" ? (
                <Address value={String(value)} onSave={onSave} />
            ) : s.from ? (
                <NamePicker
                    label={s.label}
                    from={s.from}
                    names={choices[s.from] ?? []}
                    empty=""
                    value={String(value)}
                    onSave={onSave}
                />
            ) : (
                <Input value={String(value)} spellCheck={false} onSave={onSave} />
            )}
        </Field>
    );
}

const said = (value: unknown) =>
    typeof value === "boolean" ? (value ? "On" : "Off") : String(value).trim() || "Empty";

/** The names a plugin offers in its settings. Asked for once its section is there, and again with another address. */
function useChoices(p: Plugin, wanted: boolean): { lists: Choices; note: string; asking: boolean; look: () => void } {
    const [found, setFound] = useState<{ lists: Choices; note: string }>({ lists: {}, note: "" });

    const [asking, setAsking] = useState(false);
    const [again, setAgain] = useState(0);

    const asks = wanted && p.ready && p.settings.some((s) => s.from || s.fields?.some((f) => f.from));

    const url = p.settings
        .filter((s) => s.type === "url")
        .map((s) => p.values[s.key])
        .join();

    useEffect(() => {
        let here = true;

        if (asks) {
            setAsking(true);
        }

        if (asks) {
            void api<{ lists: Choices; note: string }>("GET", `/plugins/${p.id}/choices`)
                .then(
                    (r) => {
                        if (here) {
                            setFound(r);
                        }
                    },
                    () => {}
                )
                .finally(() => {
                    if (here) {
                        setAsking(false);
                    }
                });
        }

        return () => {
            here = false;
        };
    }, [asks, p.id, url, again]);

    return { ...found, asking, look: () => setAgain((n) => n + 1) };
}

/** Every name that is set in a plugin's settings, by the list it comes from. */
function namesIn(
    settings: PluginSetting[],
    values: Record<string, unknown>,
    out: Record<string, string[]> = {}
): Record<string, string[]> {
    for (const s of settings) {
        const value = values[s.key];

        if (s.type === "list" && Array.isArray(value)) {
            value.forEach((entry) => namesIn(s.fields ?? [], entry as Record<string, unknown>, out));
        } else if (s.from) {
            (out[s.from] ??= []).push(
                ...(Array.isArray(value) ? value : [value]).filter((v): v is string => typeof v === "string" && !!v)
            );
        }
    }

    return out;
}

function PluginSettings({
    plugin: p,
    chat,
    general,
    run,
    onList
}: {
    plugin: Plugin;
    onList: (list: PluginList) => void;
    chat?: string;
    general?: Plugin;
    run: (method: string, path: string, body?: object) => void;
}) {
    const { lists, note, asking, look } = useChoices(p, true);
    /** Parts that were opened or closed by hand. Those that fold are closed in general, and open where a chat gets values of its own. */
    const [turned, setTurned] = useState<Record<string, boolean>>({});

    const names = useMemo(
        () => ({ note, asking, look, used: namesIn(p.settings, p.values) }),
        [note, asking, p.settings, p.values]
    );

    return (
        <NamesContext value={names}>
            <Group id={pluginSection(p)} title={p.name} about={p.description} icon="plugin">
                {pluginParts(p, !!chat).map((part) => {
                    const inside = p.settings.filter((s) => (s.group ?? "") === part && isFor(s, !!chat));
                    const folds = !!part && !!inside[0]?.fold;

                    const at = `${chat ? "chat" : "general"}/${part}`;
                    const open = !folds || (turned[at] ?? !!chat);

                    return (
                        <Fragment key={part}>
                            {part &&
                                (folds ? (
                                    <Part
                                        of={pluginSection(p)}
                                        name={part}
                                        open={open}
                                        note={`${inside.length} settings`}
                                        onOpen={(is) => setTurned((all) => ({ ...all, [at]: is }))}
                                    />
                                ) : (
                                    <Part of={pluginSection(p)} name={part} />
                                ))}
                            {!!note && p.settings.some((s) => (s.group ?? "") === part && s.type === "list") && (
                                <p className="hint" role="status">
                                    {note}
                                </p>
                            )}
                            {inside.map((s) => {
                                const changed = !!chat && p.own.settings?.[s.key] !== undefined;

                                return (
                                    <div
                                        key={s.key}
                                        className={`own ${chat ? "here" : "general"} ${changed ? "changed" : ""} ${open ? "" : "put-away"}`}
                                    >
                                        <Control
                                            setting={s}
                                            value={p.values[s.key]}
                                            plugin={p}
                                            choices={lists}
                                            onSave={(value) =>
                                                run("PATCH", `/${p.id}`, { settings: { [s.key]: value } })
                                            }
                                            onSet={(settings) => run("PATCH", `/${p.id}`, { settings })}
                                        />
                                        {changed && (
                                            <p className="level">
                                                Only in this chat.{" "}
                                                {!s.chat && (
                                                    <>
                                                        In general: <b>{said(general?.values[s.key])}</b>
                                                    </>
                                                )}
                                                <button
                                                    type="button"
                                                    className="link"
                                                    onClick={() =>
                                                        run("PATCH", `/${p.id}`, { settings: { [s.key]: null } })
                                                    }
                                                >
                                                    {s.chat ? "Turn all on" : "Use general"}
                                                </button>
                                            </p>
                                        )}
                                    </div>
                                );
                            })}
                        </Fragment>
                    );
                })}
                {!p.settings.length && <p className="hint">This plugin has no settings.</p>}
                {!chat && !!p.settings.length && <PluginFile plugin={p} onList={onList} />}
            </Group>
        </NamesContext>
    );
}

/** The list of plugins to turn on and off, then a section for each one that is on. */
/** The general settings as they are for the chats of one workspace. */
export const usualPlugins = (list: PluginList | null, usual: Usual | undefined): PluginList | null =>
    list && usual?.plugins
        ? { ...list, plugins: list.plugins.map((p) => ({ ...p, values: { ...p.values, ...usual.plugins![p.id] } })) }
        : list;

export function PluginGroups({ list, onList, chat, general }: Props) {
    const [error, setError] = useState("");

    const run = (method: string, path: string, body?: object) =>
        void api<PluginList>(method, `/plugins${path}${chat ? `?chat=${chat}` : ""}`, body).then(
            (next) => {
                onList(next);
                setError("");
            },
            (e: Error) => setError(e.message)
        );

    const inGeneral = (p: Plugin) => general?.plugins.find((g) => g.id === p.id);

    return (
        <>
            <Group title="Plugins">
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                {list?.plugins.map((p) => (
                    <div
                        key={p.id}
                        className={`own ${chat ? "here" : "general"} ${chat && p.own.enabled !== undefined ? "changed" : ""}`}
                        data-plugin={p.id}
                    >
                        <Switch
                            label={p.name}
                            hint={p.description}
                            checked={p.enabled}
                            onChange={(enabled) => run("PATCH", `/${p.id}`, { enabled })}
                        />
                        {!chat && p.ready && (
                            <OwnTextsButton source={`plugin-${p.id}`} state={p.texts} onOpen={openOwnTexts} />
                        )}
                        {p.error && (
                            <p className="outcome error" role="alert">
                                {p.error}
                            </p>
                        )}
                        {chat && p.own.enabled !== undefined && (
                            <p className="level">
                                Only in this chat. In general: <b>{said(inGeneral(p)?.enabled ?? false)}</b>
                                <button
                                    type="button"
                                    className="link"
                                    onClick={() => run("PATCH", `/${p.id}`, { enabled: null })}
                                >
                                    Use general
                                </button>
                            </p>
                        )}
                    </div>
                ))}
                {!chat && (
                    <div className="more-plugins">
                        <p className="hint">
                            A plugin is a program that runs with your rights, so only turn on ones you trust. Your own
                            go in {list?.folder}. How to write one is in docs/PLUGINS.md.
                        </p>
                        <button type="button" onClick={() => run("POST", "/reload")}>
                            Look for plugins again
                        </button>
                    </div>
                )}
            </Group>
            {list?.plugins
                .filter((p) => p.enabled)
                .map((p) => (
                    <PluginSettings
                        onList={onList}
                        key={p.id}
                        plugin={p}
                        chat={chat}
                        general={inGeneral(p)}
                        run={run}
                    />
                ))}
        </>
    );
}
