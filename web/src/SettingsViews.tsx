import { Fragment, useEffect, useId, useState, type ReactNode } from "react";
import { extrasOf, useAnswer, useServer } from "./server";
import { chime, setNotice, wantsNotice } from "./attention";
import { api } from "./api";
import type { Appearance } from "./appearance";
import { StepsSettings } from "./AppearancePage";
import { PromptBox } from "./PromptBox";
import { ModelPicker } from "./ModelPicker";
import { Address, Area, Dial, Input, NumberBox, within, type NumberRange } from "./fields";
import { ChatServers } from "./ChatServers";
import { PluginGroups, pluginSection } from "./PluginsView";
import type { Chat, Model, PluginList, Sampling, Server, ServerList, Settings } from "./types";
import { ownCurrency } from "./money";
import { NOT_IN_CHATS, sectionOf, type AppKey, type ChatKey } from "./settingKeys";
import { useNames } from "./modelNames";
import { useMe } from "./Users";
import { Icon } from "./icons";
import { weight } from "./compress";
import { effortName, EFFORTS } from "./efforts";
import { Field, Group, IconButton, Switch } from "./ui";
import { WebSettings } from "./WebAccess";

const UI_MODES: Record<string, string> = { auto: "Auto", always: "Always", off: "Off" };

/** Null goes back to what counts for everyone. */
export type Changes = { [K in keyof Settings]?: Settings[K] | null };

/** Whose settings are shown: those for every chat, or those of the open chat. */
export interface Level {
    settings: Settings;
    /** The open chat, if there is one. */
    chat: Chat | null;
    /** The system prompt that its folder, mount or workspace gives it, if one of them has its own. */
    home: { value: string; from: string } | null;
    /** Show and change that chat instead of the general settings. */
    here: boolean;
    /** Without a chat: what belongs to the app, what chats use when they set nothing, or both together, which is left out here. */
    side?: "general" | "defaults";
    /** The model its workspace gives the chat. */
    usualModel?: { value: string; from: string } | null;
    onSave: (changes: Changes) => void;
    onSaveChat: (changes: Partial<Chat>) => void;
}

/** These are older than the other settings of a chat, and have their own place in it. */
const COLUMNS = {
    system_prompt: "system_prompt",
    ui_mode: "ui_mode",
    default_model: "model",
    sampling: "sampling"
} as const;

const isColumn = (key: ChatKey): key is keyof typeof COLUMNS => key in COLUMNS;

/** What a chat sets for itself, or undefined where it follows the general setting. */
function ownValue<K extends ChatKey>(chat: Chat, key: K): Settings[K] | undefined {
    if (!isColumn(key)) {
        return chat.overrides[key] as Settings[K] | undefined;
    }

    const value = chat[COLUMNS[key]];

    if (value === null || (key === "sampling" && !Object.keys(value).length) || (key === "default_model" && !value)) {
        return undefined;
    }

    return value as Settings[K];
}

const chatChange = (key: ChatKey, value: unknown): Partial<Chat> =>
    isColumn(key) ? { [COLUMNS[key]]: key === "sampling" ? (value ?? {}) : value } : { overrides: { [key]: value } };

const THOUGHTS = { all: "All", reply: "Within one reply", none: "None" };

/** How many things the open chat does its own way, by the section they are in. */
export function ownSections(chat: Chat, plugins: PluginList | null): Map<string, number> {
    const found = new Map<string, number>();

    const add = (section: string, n = 1) => {
        if (n) {
            found.set(section, (found.get(section) ?? 0) + n);
        }
    };

    for (const [key, section] of sectionOf) {
        if (!(NOT_IN_CHATS as readonly string[]).includes(key) && ownValue(chat, key as ChatKey) !== undefined) {
            add(section);
        }
    }

    if (chat.servers || chat.overrides.tool_policy) {
        add("Tools");
    }

    if (chat.overrides.knowledge_off?.length) {
        add("Tools");
    }

    // A plugin that is off shows no settings, so they do not count either.
    for (const p of plugins?.plugins ?? []) {
        if (p.own.enabled !== undefined) {
            add("Plugins");
        }

        if (p.enabled) {
            add(pluginSection(p), Object.keys(p.own.settings ?? {}).length);
        }
    }

    return found;
}

const plain = (value: unknown) => (typeof value === "boolean" ? (value ? "On" : "Off") : String(value));

/** What an administrator keeps for everyone: it can be read and not changed. */
const Kept = ({ children }: { children: ReactNode }) => (
    <fieldset className="own fixed" disabled>
        {children}
        <p className="level">
            <Icon name="lock" size={12} />
            An administrator set this for everyone.
        </p>
    </fieldset>
);

/** The way back to what counts for everyone, for a user who has something else. */
function Everyone<K extends ChatKey | AppKey>({
    of: key,
    settings,
    show,
    onSave
}: {
    of: K;
    settings: Settings;
    show: (value: Settings[K]) => string;
    onSave: Level["onSave"];
}) {
    const usual = settings.usual[key] as Settings[K] | undefined;

    return usual === undefined ? null : (
        <p className="level">
            For everyone: <b>{show(usual)}</b>
            <button type="button" className="link" onClick={() => onSave({ [key]: null })}>
                Use that
            </button>
        </p>
    );
}

/** A setting of the user that no chat has for itself. */
function Mine<K extends AppKey>({
    of: key,
    settings,
    onSave,
    show = plain,
    children
}: {
    of: K;
    settings: Settings;
    onSave: Level["onSave"];
    show?: (value: Settings[K]) => string;
    children: ReactNode;
}) {
    const how = settings.fixed[key];

    if (how) {
        return how === "hidden" ? null : <Kept>{children}</Kept>;
    }

    return (
        <div className="own">
            {children}
            <Everyone of={key} settings={settings} show={show} onSave={onSave} />
        </div>
    );
}

/** From where on sizes and tokens in the Library are yellow and red. */
function LibraryColours({ settings, onSave }: { settings: Settings; onSave: Level["onSave"] }) {
    const kinds = [
        {
            on: "library_size_colours",
            label: "Colour large sizes in the Library",
            hint: "The space that folders and files take on the drive. Off shows them all in grey.",
            unit: "GB",
            most: 100_000,
            least: 1,
            limits: ["library_size_yellow", "library_size_red"]
        },
        {
            on: "library_token_colours",
            label: "Colour large numbers of tokens in the Library",
            hint: "An estimate of what a model would read. Off shows them all in grey.",
            unit: "tokens",
            most: 1_000_000_000,
            least: 1000,
            limits: ["library_token_yellow", "library_token_red"]
        }
    ] as const;

    return kinds.map((k) => (
        <Fragment key={k.on}>
            <Mine of={k.on} settings={settings} onSave={onSave}>
                <Switch
                    label={k.label}
                    hint={k.hint}
                    checked={settings[k.on]}
                    onChange={(v) => onSave({ [k.on]: v })}
                />
            </Mine>
            {settings[k.on] &&
                k.limits.map((key, n) => (
                    <Mine key={key} of={key} settings={settings} onSave={onSave} show={(v) => v.toLocaleString()}>
                        <Field label={`${n ? "Red" : "Yellow"} from this many ${k.unit}`}>
                            <NumberBox
                                min={k.least}
                                max={k.most}
                                whole
                                value={settings[key]}
                                onSave={(v) => onSave({ [key]: v! })}
                            />
                        </Field>
                    </Mine>
                ))}
        </Fragment>
    ));
}

/** A setting that a chat may change. Shows which level counts, and the way back. */
function PerChat<K extends ChatKey>({
    of: key,
    level,
    show = plain,
    children
}: {
    of: K;
    level: Level;
    show?: (value: Settings[K]) => string;
    children: (value: Settings[K], set: (value: Settings[K]) => void) => ReactNode;
}) {
    const { settings, chat, here } = level;
    const own = chat ? ownValue(chat, key) : undefined;

    const changed = own !== undefined;

    const home = !here
        ? null
        : key === "system_prompt"
          ? level.home
          : key === "default_model"
            ? (level.usualModel ?? null)
            : null;

    const usual = (home ? home.value : settings[key]) as Settings[K];

    const set = (value: Settings[K]) =>
        here ? level.onSaveChat(chatChange(key, value)) : level.onSave({ [key]: value });

    const how = settings.fixed[key];

    if (level.side === "general" || how === "hidden") {
        return null;
    }

    if (how) {
        return <Kept>{children(settings[key], () => {})}</Kept>;
    }

    return (
        <div className={`own ${here ? "here" : level.side ? "defaults" : "general"} ${changed ? "changed" : ""}`}>
            {children(here && changed ? own : usual, set)}
            {!changed && home && (
                <p className="level">This is the one of “{home.from}”. A change counts only for this chat.</p>
            )}
            {changed && (
                <p className="level">
                    {here ? (
                        <>
                            Only in this chat. {home ? `In “${home.from}”` : "By default"}: <b>{show(usual)}</b>
                        </>
                    ) : (
                        <>
                            The open chat has its own: <b>{show(own)}</b>
                        </>
                    )}
                    <button type="button" className="link" onClick={() => level.onSaveChat(chatChange(key, null))}>
                        {here ? (home ? `Use that of “${home.from}”` : "Use the default") : "Remove it there"}
                    </button>
                </p>
            )}
            {!here && <Everyone of={key} settings={settings} show={show} onSave={level.onSave} />}
        </div>
    );
}

const LANGUAGES =
    "Arabic,Bengali,Bulgarian,Catalan,Chinese (Simplified),Chinese (Traditional),Croatian,Czech,Danish,Dutch,English,Estonian,Finnish,French,German,Greek,Hebrew,Hindi,Hungarian,Icelandic,Indonesian,Irish,Italian,Japanese,Korean,Latvian,Lithuanian,Malay,Norwegian,Persian,Polish,Portuguese,Portuguese (Brazil),Romanian,Russian,Scottish Gaelic,Serbian,Slovak,Slovenian,Spanish,Swahili,Swedish,Thai,Turkish,Ukrainian,Urdu,Vietnamese,Welsh".split(
        ","
    );

/** The name of a language. Any can be typed, and the usual ones are offered. */
function Language(props: { value: string; onSave: (value: string) => void; placeholder: string }) {
    const id = useId();

    return (
        <>
            <Input {...props} list={id} maxLength={40} spellCheck={false} />
            <datalist id={id}>
                {LANGUAGES.map((name) => (
                    <option key={name} value={name} />
                ))}
            </datalist>
        </>
    );
}

const GOAL_CHECK: Record<Settings["goal_check"], string> = {
    model: "The model itself",
    checked: "The model, and then it is checked",
    always: "Checked after every turn"
};

const EFFORT_USUAL = "High, where a model has it";

export const APPROVAL: Record<Settings["approval"], string> = {
    ask: "Ask me",
    auto: "Auto-approve",
    plan: "Plan first"
};

/** Who looks at a call in place of the user. */
function JudgeSettings({
    settings,
    models,
    onSave
}: {
    settings: Settings;
    models: Model[];
    onSave: (changes: Partial<Settings>) => void;
}) {
    const [tried, setTried] = useState("");

    const saved = (changes: Partial<Settings>) => {
        setTried("");
        onSave(changes);
    };

    return (
        <>
            <Field
                label="Address of a System One server"
                hint="Such as Jev of TypeSafe, https://api.typesafe.ai/v1/systemone, or a program of your own with the same API. It gets your newest messages in the chat and the whole call. If the address is not on this computer, they leave it. When empty or not reachable, the model decides."
            >
                <Input
                    className="code"
                    spellCheck={false}
                    value={settings.judge_url}
                    onSave={(judge_url) => saved({ judge_url })}
                />
            </Field>
            {settings.judge_url && (
                <>
                    <Field
                        label="Its API key"
                        hint="Never shown again. It is forgotten when the address changes to another server."
                    >
                        <Input
                            type="password"
                            autoComplete="off"
                            value={settings.judge_key}
                            onSave={(judge_key) => saved({ judge_key })}
                        />
                    </Field>
                    <Field label="Its model">
                        <Input
                            spellCheck={false}
                            value={settings.judge_model}
                            onSave={(judge_model) => saved({ judge_model })}
                        />
                    </Field>
                    <Dial
                        label="How sure it must be"
                        hint="From 0.5 to 1. Below this you are asked."
                        min={0.5}
                        max={1}
                        step={0.01}
                        bar
                        value={settings.judge_threshold}
                        onSave={(v) => saved({ judge_threshold: v! })}
                    />
                    <div className="try-row">
                        <button
                            type="button"
                            onClick={() => {
                                setTried("Asking…");

                                api<{ sure: number }>("POST", "/judge/try").then(
                                    (r) =>
                                        setTried(
                                            `It works. It is ${Math.round(r.sure * 100)}% sure that a harmless example is safe.`
                                        ),
                                    (e: Error) => setTried(e.message)
                                );
                            }}
                        >
                            Try it
                        </button>
                        {tried && <span role="status">{tried}</span>}
                    </div>
                </>
            )}
            <Field
                label="Model that decides without it"
                hint="It is asked in a request of its own, which takes a moment for each call."
            >
                <ModelPicker
                    value={settings.judge_llm}
                    models={models}
                    empty="The model of the chat"
                    onChange={(judge_llm) => saved({ judge_llm })}
                />
            </Field>
            <Field
                label="What it should know"
                hint="In your own words, for example: installing packages with pnpm is fine. This cannot lift the fixed rules."
            >
                <Area rows={3} value={settings.judge_rules} onSave={(judge_rules) => saved({ judge_rules })} />
            </Field>
            <Switch
                label="Recommendations for risky calls"
                hint="In chats with auto-approve. For a call that stays yours to decide, the model looks at it meanwhile and says what could go wrong, and where. When off, the question has a button for it."
                checked={settings.judge_advice}
                onChange={(judge_advice) => saved({ judge_advice })}
            />
        </>
    );
}

const DURING: Record<string, string> = { step: "At its next step", after: "After the reply" };

const CONTINUE: Record<string, string> = { auto: "Auto", prefill: "Prefill only", instruction: "Instruction only" };

const SHARED: Record<string, string> = {
    ask: "Asks before it changes something",
    allow: "May change it",
    never: "Only reads"
};

const SIZES: Record<string, string> = { compact: "Compact", full: "Full" };

/** The server checks the same ranges. `rest` is where the bar stands while nothing is set. */
const SAMPLING: { key: string; label: string; range: NumberRange; bar?: boolean; rest?: number }[] = [
    { key: "temperature", label: "Temperature", range: { min: 0, max: 2, step: 0.05 }, bar: true, rest: 0.8 },
    { key: "top_p", label: "Top P", range: { min: 0, max: 1, step: 0.01 }, bar: true, rest: 0.95 },
    { key: "repeat_penalty", label: "Repeat penalty", range: { min: 0, max: 2, step: 0.01 }, bar: true, rest: 1 },
    { key: "top_k", label: "Top K", range: { min: 0, max: 1000, whole: true } },
    { key: "max_tokens", label: "Max tokens", range: { min: 1, max: 1_000_000, whole: true } },
    { key: "seed", label: "Seed", range: { min: 0, max: 2_147_483_647, whole: true } }
];

const samplingText = (s: Sampling) =>
    SAMPLING.filter(({ key }) => s[key] !== undefined)
        .map(({ key, label }) => `${label} ${s[key]}`)
        .join(", ") || "The model server's values";

const Options = ({ of }: { of: Record<string, string> }) =>
    Object.entries(of).map(([id, name]) => (
        <option key={id} value={id}>
            {name}
        </option>
    ));

/** How much is kept to undo changes of files. */
function Compressing({ settings, onSave }: { settings: Settings; onSave: (changes: Partial<Settings>) => void }) {
    interface State {
        count: number;
        size: number;
        running: boolean;
        done: number;
        saved: number;
    }

    const [now, setNow] = useState<State | null>(null);
    const running = now?.running;

    const ask = (method: "GET" | "POST" | "DELETE") => void api<State>(method, "/compress").then(setNow, () => {});

    useEffect(() => ask("GET"), []);

    useEffect(() => {
        if (!running) {
            return;
        }

        const timer = setInterval(() => ask("GET"), 1000);

        return () => clearInterval(timer);
    }, [running]);

    const pictures = (n: number) => `${n.toLocaleString()} ${n === 1 ? "picture" : "pictures"}`;

    return (
        <>
            <Switch
                label="Compress made pictures"
                hint="A picture that a plugin made becomes a JPG after a while, often a fifth as large or less. Its prompt and seed stay in it, and it stays where it is in every chat. One with transparent parts, or that would not be much smaller, stays a PNG. When off, you can still compress a single one where you look at it."
                checked={settings.compress_pictures}
                onChange={(v) => onSave({ compress_pictures: v })}
            />
            {settings.compress_pictures && (
                <Field label="Hours until then" hint="So long it stays exactly as it was made.">
                    <NumberBox
                        min={1}
                        max={8760}
                        whole
                        value={settings.compress_after}
                        onSave={(v) => onSave({ compress_after: v! })}
                    />
                </Field>
            )}
            <Field
                label="Quality of compressed pictures"
                hint="From 60 to 100. Above 95 they get much larger, without a difference you can see."
            >
                <NumberBox
                    min={60}
                    max={100}
                    whole
                    value={settings.compress_quality}
                    onSave={(v) => onSave({ compress_quality: v! })}
                />
            </Field>
            {now && (running || now.done > 0 || now.count > 0) && (
                <p className="level" role="status">
                    <span>
                        {now.done > 0 && (
                            <>
                                <b>{pictures(now.done)}</b> compressed, {weight(now.saved)} saved.{" "}
                            </>
                        )}
                        {now.count > 0 && (
                            <>
                                {pictures(now.count)} still {now.count === 1 ? "is a PNG" : "are PNGs"},{" "}
                                {weight(now.size)}.
                            </>
                        )}
                    </span>
                    {running ? (
                        <button type="button" className="link" onClick={() => ask("DELETE")}>
                            Stop
                        </button>
                    ) : (
                        now.count > 0 && (
                            <button type="button" className="link" onClick={() => ask("POST")}>
                                Compress them now
                            </button>
                        )
                    )}
                </p>
            )}
        </>
    );
}

function UndoSpace({ settings, onSave }: { settings: Settings; onSave: (changes: Partial<Settings>) => void }) {
    const [used, setUsed] = useState<{ changes: number; bytes: number } | null>(null);

    useEffect(() => {
        api<typeof used>("GET", "/file-changes").then(setUsed, () => {});
    }, [settings.undo_mb]);

    if (!settings.undo_files && !used?.changes) {
        return null;
    }

    return (
        <>
            <Field
                label="At most this many MB for all chats"
                hint="Above it, the oldest changes can no longer be undone."
            >
                <NumberBox min={1} max={1000} whole value={settings.undo_mb} onSave={(v) => onSave({ undo_mb: v! })} />
            </Field>
            {used && (
                <p className="level">
                    {used.changes ? (
                        <>
                            Kept now:{" "}
                            <b>
                                {used.changes.toLocaleString()} {used.changes === 1 ? "change" : "changes"},{" "}
                                {used.bytes < 100_000
                                    ? `${Math.max(1, Math.round(used.bytes / 1000))} KB`
                                    : `${(used.bytes / 1e6).toFixed(1)} MB`}
                            </b>
                            <button
                                type="button"
                                className="link"
                                onClick={() => void api<typeof used>("DELETE", "/file-changes").then(setUsed, () => {})}
                            >
                                Forget them
                            </button>
                        </>
                    ) : (
                        "Nothing is kept now."
                    )}
                </p>
            )}
        </>
    );
}

/** Which instructions this chat has, and whether the file says something else by now. */
function ProjectNotes({ chat }: { chat: Chat }) {
    interface Notes {
        on: boolean;
        used: string | null;
        there: string | null;
        changed: boolean;
    }

    const [notes, setNotes] = useState<Notes | null>(null);
    const [failed, setFailed] = useState("");

    const look = (method: "GET" | "POST") =>
        void api<Notes>(method, `/chats/${chat.id}/project`).then(
            (n) => {
                setNotes(n);
                setFailed("");
            },
            (e: Error) => setFailed(e.message)
        );

    useEffect(() => look("GET"), [chat.id, chat.updated_at, chat.mount_id]);

    if (!notes?.on) {
        return null;
    }

    return (
        <p className="level">
            {notes.used ? (
                <>
                    This chat follows <b>{notes.used}</b>.
                    {notes.changed && (notes.there ? " It has changed since." : " It is gone now.")}
                </>
            ) : notes.there ? (
                <>
                    <b>{notes.there}</b> is not used in this chat yet.
                </>
            ) : (
                "There is no AGENTS.md or CLAUDE.md in this mount."
            )}
            {notes.changed && (
                <button
                    type="button"
                    className="link"
                    title="The model has to read the whole chat again"
                    onClick={() => look("POST")}
                >
                    {notes.used ? "Read it again" : "Use it"}
                </button>
            )}
            {failed && <span role="alert"> {failed}</span>}
        </p>
    );
}

/** These have something of the look or of the browser too, on the general side. */
const OF_THE_LOOK = ["Thinking and tool calls", "When it needs you"];

/** Whether a section has something for a user who is no administrator, who only finds what is their own. */
export const hasOwn = (settings: Settings, section: string, side?: Level["side"]) =>
    (side !== "defaults" && OF_THE_LOOK.includes(section)) ||
    [...sectionOf].some(
        ([key, its]) =>
            its === section &&
            settings.fixed[key] !== "hidden" &&
            (!side || (side === "general") === (NOT_IN_CHATS as readonly string[]).includes(key))
    );

/** All settings but looks, tools and plugins. For one chat, only those it can change. */
export function SettingsGroups({
    level,
    models,
    look,
    onLook,
    tools
}: {
    /** Goes between what is about replies and what is about tools. */
    tools?: ReactNode;
    level: Level;
    models: Model[];
    look: Appearance;
    onLook: (next: Appearance) => void;
}) {
    const { settings, here, side, onSave } = level;

    /** What belongs to the app, and what is only about chats. */
    const app = !here && side !== "defaults";
    const chats = side !== "general";

    const set =
        <K extends keyof Settings>(key: K) =>
        (value: Settings[K]) =>
            onSave({ [key]: value });

    const [notices, setNotices] = useState(wantsNotice);
    const [noticeRefused, setNoticeRefused] = useState(false);

    const number = (
        key:
            | "max_steps"
            | "agent_steps"
            | "agents_at_once"
            | "tool_timeout"
            | "tool_result_limit"
            | "attach_limit"
            | "summary_tokens"
            | "summary_min"
            | "goal_turns"
            | "goal_minutes"
            | "memory_budget",
        label: string,
        min: number,
        max: number,
        hint?: string
    ) => (
        <PerChat of={key} level={level} show={(v) => v.toLocaleString()}>
            {(value, save) => (
                <Field label={label} hint={hint}>
                    <NumberBox min={min} max={max} whole value={value} onSave={(v) => save(v!)} />
                </Field>
            )}
        </PerChat>
    );

    const called = useNames();
    const { admin } = useMe();

    const modelName = (empty: string) => (id: string) => models.find((m) => m.id === id)?.name ?? (called(id) || empty);
    /** Whether there is anything in a section. */
    const has = (title: string) => admin || here || hasOwn(settings, title, side);

    return (
        <>
            {app && admin && (
                <Group title="Model server">
                    <Field
                        label="Address"
                        hint={`LM Studio and Strata are recognised by themselves, and any other server with the OpenAI API can chat too. LM Studio usually is at http://localhost:1234/v1. Strata shows its address under Serving.`}
                    >
                        <Address value={settings.lmstudio_url} onSave={set("lmstudio_url")} />
                    </Field>
                    <ServerExtras log={settings.monitor_log} />
                    <Field label="API key" hint="Only needed if the server asks for one. It is never shown again.">
                        <Input
                            type="password"
                            autoComplete="off"
                            value={settings.lmstudio_token}
                            onSave={set("lmstudio_token")}
                        />
                    </Field>
                </Group>
            )}
            {chats && has("Model and prompt") && (
                <Group title="Model and prompt">
                    <PerChat of="default_model" level={level} show={modelName("Whichever is loaded")}>
                        {(value, save) => (
                            <Field label={here ? "Model of this chat" : "Default model"}>
                                <ModelPicker
                                    value={value}
                                    models={models}
                                    empty="Whichever is loaded"
                                    onChange={save}
                                />
                            </Field>
                        )}
                    </PerChat>
                    <PerChat
                        of="system_prompt"
                        level={level}
                        show={(v) =>
                            v.trim() ? `${v.trim().slice(0, 80)}${v.trim().length > 80 ? "…" : ""}` : "Empty"
                        }
                    >
                        {(value, save) => (
                            <PromptBox
                                label="System prompt"
                                chat={here ? level.chat!.id : null}
                                value={value}
                                onSave={save}
                            />
                        )}
                    </PerChat>
                    <PerChat of="language" level={level} show={(v) => v || "None"}>
                        {(value, save) => (
                            <Field
                                label="Preferred language"
                                hint="For replies, titles, summaries and everything else the model writes, whatever language a file is in. What you ask for counts more, such as a translation. Empty: the model goes by what you write. After a change it reads the chat again."
                            >
                                <Language value={value} onSave={save} placeholder="None, such as English" />
                            </Field>
                        )}
                    </PerChat>
                    <PerChat of="language_2" level={level} show={(v) => v || "None"}>
                        {(value, save) => (
                            <Field
                                label="Second language"
                                hint="The model takes this one when it is not sure that it writes the first one well."
                            >
                                <Language value={value} onSave={save} placeholder="None" />
                            </Field>
                        )}
                    </PerChat>
                    {!here && settings.language && settings.language_2 && (
                        <Mine
                            of="language_2_models"
                            settings={settings}
                            onSave={onSave}
                            show={(v) => v.join(", ") || "None"}
                        >
                            <div className="field">
                                <span>{`Models that always write in ${settings.language_2}`}</span>
                                <div className="picked-models">
                                    {settings.language_2_models.map((id) => (
                                        <span key={id}>
                                            {modelName(id)(id)}
                                            <IconButton
                                                icon="close"
                                                size={12}
                                                label={`Remove ${modelName(id)(id)}`}
                                                onClick={() =>
                                                    onSave({
                                                        language_2_models: settings.language_2_models.filter(
                                                            (v) => v !== id
                                                        )
                                                    })
                                                }
                                            />
                                        </span>
                                    ))}
                                    <ModelPicker
                                        value=""
                                        models={models.filter((m) => !settings.language_2_models.includes(m.id))}
                                        placeholder="Add a model"
                                        label="Add a model"
                                        onChange={(id) =>
                                            id && onSave({ language_2_models: [...settings.language_2_models, id] })
                                        }
                                    />
                                </div>
                                <small>{`A model can think that its ${settings.language} is better than it is. Add it here, and it takes ${settings.language_2} every time.`}</small>
                            </div>
                        </Mine>
                    )}
                    <PerChat of="reasoning_effort" level={level} show={(v) => (v ? effortName(v) : EFFORT_USUAL)}>
                        {(value, save) => (
                            <Field
                                label="Reasoning effort"
                                hint="How long a model thinks before it answers. It counts for models that have this level, and the others use high, or do it their own way. The message box shows the levels of the model at hand. Where the model server does not tell them, an administrator can set them in the admin center, under Models, Capabilities."
                            >
                                <select value={value} onChange={(e) => save(e.target.value)}>
                                    <option value="">{EFFORT_USUAL}</option>
                                    {[
                                        ...new Set([
                                            ...Object.keys(EFFORTS),
                                            ...models.flatMap((m) => m.efforts ?? []),
                                            ...(value ? [value] : [])
                                        ])
                                    ].map((id) => (
                                        <option key={id} value={id}>
                                            {effortName(id)}
                                        </option>
                                    ))}
                                </select>
                            </Field>
                        )}
                    </PerChat>
                    <PerChat of="turn_context" level={level}>
                        {(value, save) => (
                            <Switch
                                label="Tell the model the date and time"
                                hint="Added to your message when an hour has passed or the day has changed."
                                checked={value}
                                onChange={save}
                            />
                        )}
                    </PerChat>
                    <PerChat of="project_notes" level={level}>
                        {(value, save) => (
                            <Switch
                                label="Give the model the instructions of the project"
                                hint="AGENTS.md, or else CLAUDE.md, at the top of the mount a chat is in. It is read when a chat begins and then stays the same, so that the model need not read the chat again."
                                checked={value}
                                onChange={save}
                            />
                        )}
                    </PerChat>
                    {here && level.chat?.mount_id && <ProjectNotes key={level.chat.id} chat={level.chat} />}
                </Group>
            )}
            {chats && has("Sampling") && (
                <Group title="Sampling">
                    <PerChat of="sampling" level={level} show={samplingText}>
                        {(_, save) => {
                            const mine = here ? level.chat!.sampling : settings.sampling;

                            const change = (key: string, value: number | undefined) => {
                                const next = { ...mine, [key]: value };

                                // Older values may be outside the range.
                                save(
                                    Object.fromEntries(
                                        SAMPLING.flatMap(({ key, range }) =>
                                            next[key] === undefined ? [] : [[key, within(next[key], range)]]
                                        )
                                    )
                                );
                            };

                            return (
                                <div className="dials">
                                    {SAMPLING.map(({ key, label, range, bar, rest }) => {
                                        const general = here ? settings.sampling[key] : undefined;

                                        return (
                                            <Dial
                                                key={key}
                                                label={label}
                                                {...range}
                                                bar={bar}
                                                optional
                                                value={mine[key]}
                                                rest={general ?? rest}
                                                placeholder={
                                                    general !== undefined ? `${general} (general)` : "the server's"
                                                }
                                                onSave={(v) => change(key, v)}
                                            />
                                        );
                                    })}
                                </div>
                            );
                        }}
                    </PerChat>
                </Group>
            )}
            {chats && has("Long chats") && (
                <Group title="Long chats">
                    <PerChat of="send_thoughts" level={level} show={(v) => THOUGHTS[v]}>
                        {(value, save) => (
                            <Field
                                label="Thoughts the model gets again"
                                hint="Its earlier thoughts help it to stay on course, and take up context. Some models leave out old ones by themselves. A change makes the model read the chat again."
                            >
                                <select
                                    value={value}
                                    onChange={(e) => save(e.target.value as Settings["send_thoughts"])}
                                >
                                    {Object.entries(THOUGHTS).map(([id, name]) => (
                                        <option key={id} value={id}>
                                            {name}
                                        </option>
                                    ))}
                                </select>
                            </Field>
                        )}
                    </PerChat>
                    <PerChat of="compact" level={level}>
                        {(value, save) => (
                            <Switch
                                label="Shorten long chats for the model"
                                hint="Before the context is full, the model writes notes on the older messages and gets those in their place. You keep every message, and attached texts can still be read. When off, the oldest messages are left out once nothing else fits."
                                checked={value}
                                onChange={save}
                            />
                        )}
                    </PerChat>
                    <PerChat of="compact_at" level={level} show={(v) => `${v}%`}>
                        {(value, save) => (
                            <Dial
                                label="Shorten when this full, in percent"
                                hint="Of the model's context. About a fifth of the context stays as the newest messages."
                                min={30}
                                max={95}
                                whole
                                bar
                                value={value}
                                onSave={(v) => save(v!)}
                            />
                        )}
                    </PerChat>
                    {number(
                        "memory_budget",
                        "Tokens for memories",
                        100,
                        20_000,
                        "Up to this they go along word for word. Above it the model gets a headline of each, and reads the rest when it needs it. At most 15% of the context."
                    )}
                    {number(
                        "attach_limit",
                        "Characters of an attached text",
                        4000,
                        5_000_000,
                        "Of a longer one the model gets the start, and reads the parts it needs in the Library."
                    )}
                </Group>
            )}
            {has("Visual replies") && (
                <Group title="Visual replies">
                    <PerChat of="ui_mode" level={level} show={(v) => UI_MODES[v]}>
                        {(value, save) => (
                            <Field
                                label="Visual replies"
                                hint="Auto lets the model choose. Always makes every reply visual. Off tells it nothing about OpenUI."
                            >
                                <select value={value} onChange={(e) => save(e.target.value)}>
                                    <Options of={UI_MODES} />
                                </select>
                            </Field>
                        )}
                    </PerChat>
                    <PerChat of="openui_prompt" level={level} show={(v) => SIZES[v]}>
                        {(value, save) => (
                            <Field
                                label="Visual instructions"
                                hint="Full covers every component but takes about three times the context."
                            >
                                <select value={value} onChange={(e) => save(e.target.value)}>
                                    <Options of={SIZES} />
                                </select>
                            </Field>
                        )}
                    </PerChat>
                    <PerChat of="live_html" level={level}>
                        {(value, save) => (
                            <Switch
                                label="Live HTML and SVG"
                                hint="The model may draw, or build something small that works, right in the chat. It runs closed off from your chats, your files and the network. Only when visual replies are on Auto."
                                checked={value}
                                onChange={save}
                            />
                        )}
                    </PerChat>
                    {app && (
                        <Mine of="load_remote_images" settings={settings} onSave={onSave}>
                            <Switch
                                label="Load remote images"
                                hint="An image address can carry text from your chat to the site that hosts it. The page reloads for this when you close the settings."
                                checked={settings.load_remote_images}
                                onChange={set("load_remote_images")}
                            />
                        </Mine>
                    )}
                    {app && admin && (
                        <Field
                            label="Image folders"
                            hint="Replies may show images from these folders and the folders in them, and the model can ask to look at them. One full path per line. When empty, it asks you for a folder, or uses the mounts of the chat."
                        >
                            <Area
                                rows={3}
                                className="code"
                                spellCheck={false}
                                value={settings.image_folders.join("\n")}
                                onSave={(v) =>
                                    onSave({
                                        image_folders: v
                                            .split("\n")
                                            .map((f) => f.trim())
                                            .filter(Boolean)
                                    })
                                }
                            />
                        </Field>
                    )}
                </Group>
            )}
            {has("After a reply") && (
                <Group title="After a reply">
                    <PerChat of="suggestions" level={level}>
                        {(value, save) => (
                            <Switch
                                label="Suggest follow-up messages"
                                hint="After a reply, the model writes up to four things you could say next. This does not slow down your next message."
                                checked={value}
                                onChange={save}
                            />
                        )}
                    </PerChat>
                    <PerChat of="during_reply" level={level} show={(v) => DURING[v]}>
                        {(value, save) => (
                            <Field
                                label="Messages during a reply"
                                hint="When the model gets what you write while it works. Messages with files always wait for the end of the reply."
                            >
                                <select value={value} onChange={(e) => save(e.target.value)}>
                                    <Options of={DURING} />
                                </select>
                            </Field>
                        )}
                    </PerChat>
                    <PerChat of="continue_mode" level={level} show={(v) => CONTINUE[v]}>
                        {(value, save) => (
                            <Field
                                label="Continue method"
                                hint="Auto tries prefill first, then remembers what worked for each model."
                            >
                                <select value={value} onChange={(e) => save(e.target.value)}>
                                    <Options of={CONTINUE} />
                                </select>
                            </Field>
                        )}
                    </PerChat>
                    {app && (
                        <>
                            <Mine of="recaps" settings={settings} onSave={onSave}>
                                <Switch
                                    label="Recaps in the chat list"
                                    hint="Point at a chat in the list to read where it stands. The model writes this after a reply, in the same request as the suggested messages when those are on."
                                    checked={settings.recaps}
                                    onChange={set("recaps")}
                                />
                            </Mine>
                            <Mine of="finish_jobs" settings={settings} onSave={onSave}>
                                <Switch
                                    label="Finish pictures that were cut off"
                                    hint="Pictures that were still to be made when CalHarness closed are made once you open it again. When this is off, you are asked."
                                    checked={settings.finish_jobs}
                                    onChange={set("finish_jobs")}
                                />
                            </Mine>
                            <Mine of="smart_titles" settings={settings} onSave={onSave}>
                                <Switch
                                    label="Smart chat titles"
                                    hint="After the first reply, the model is asked for a short title. Titles you typed yourself are never changed."
                                    checked={settings.smart_titles}
                                    onChange={set("smart_titles")}
                                />
                            </Mine>
                        </>
                    )}
                </Group>
            )}
            {has("Thinking and tool calls") && (
                <Group title="Thinking and tool calls">
                    {app && <StepsSettings look={look} onChange={onLook} />}
                    <PerChat of="summaries" level={level}>
                        {(value, save) => (
                            <Switch
                                label="Generate summaries for “Worked” sections"
                                hint="After a reply, each longer thought gets a sentence and the whole section a short headline. This happens in the background and stops when you send a message."
                                checked={value}
                                onChange={save}
                            />
                        )}
                    </PerChat>
                    <PerChat of="summary_model" level={level} show={modelName("Same model")}>
                        {(value, save) => (
                            <Field
                                label="Model for summaries"
                                hint="Also used when you ask for a new title. A model that is not loaded is loaded first, which takes memory. Not every model server does that by itself."
                            >
                                <ModelPicker value={value} models={models} empty="Same model" onChange={save} />
                            </Field>
                        )}
                    </PerChat>
                    {number(
                        "summary_min",
                        "Summarise thoughts longer than",
                        0,
                        100000,
                        "In characters. A shorter thought is shown as it is. 0 summarises every thought."
                    )}
                    {number(
                        "summary_tokens",
                        "Tokens read per summary",
                        500,
                        32000,
                        "A longer thought is cut in the middle, so its beginning and its conclusion are read. More is slower."
                    )}
                </Group>
            )}
            {tools}
            {app && admin && (
                <Group title="Web search">
                    <WebSettings settings={settings} onSave={onSave} />
                </Group>
            )}
            {has("Approval of tool calls") && (
                <Group title="Approval of tool calls">
                    <PerChat of="approval" level={level} show={(v) => APPROVAL[v]}>
                        {(value, save) => (
                            <Field
                                label="Calls that would ask you"
                                hint="Auto-approve only lets through what is clearly harmless and wanted. A picture is made with what its card has chosen. You are still asked about the rest, and always about deleting, passwords, system settings, publishing and the like. What you turned off stays off. With Plan first the model only looks and writes a plan, and nothing is changed until you accept it."
                            >
                                <select value={value} onChange={(e) => save(e.target.value as Settings["approval"])}>
                                    <Options of={APPROVAL} />
                                </select>
                            </Field>
                        )}
                    </PerChat>
                    {app && admin && <JudgeSettings settings={settings} models={models} onSave={onSave} />}
                </Group>
            )}
            {has("When it needs you") && (
                <Group title="When it needs you">
                    {app && (
                        <>
                            <Switch
                                label="Show a notification"
                                hint={
                                    noticeRefused
                                        ? "This browser does not allow it. Allow notifications for this address in the browser's settings, then try again."
                                        : "When a tool waits for your answer and you are not looking at that chat. Only for this browser, and only one of its tabs does it."
                                }
                                checked={notices}
                                onChange={(on) =>
                                    void setNotice(on).then((ok) => {
                                        setNotices(ok);
                                        setNoticeRefused(on && !ok);

                                        if (ok) {
                                            new Notification("CalHarness", {
                                                body: "This is how it looks when something needs your answer.",
                                                icon: "/icon.svg"
                                            });
                                        }
                                    })
                                }
                            />
                            <Mine of="attention_sound" settings={settings} onSave={onSave}>
                                <Switch
                                    label="Play a sound"
                                    hint="Two soft notes at the same moment. A browser stays silent until you have clicked in the page once."
                                    checked={settings.attention_sound}
                                    onChange={(on) => {
                                        if (on) {
                                            void chime();
                                        }

                                        onSave({ attention_sound: on });
                                    }}
                                />
                            </Mine>
                        </>
                    )}
                    <PerChat of="answer_limit" level={level} show={(v) => (v ? `${v} s` : "No limit")}>
                        {(value, save) => (
                            <Field
                                label="Seconds a tool waits for your answer"
                                hint="0 waits for as long as you need. Without an answer in time the call is not allowed, and the model is told so. Under Tools each tool can have its own."
                            >
                                <NumberBox min={0} max={86400} whole value={value} onSave={(v) => save(v!)} />
                            </Field>
                        )}
                    </PerChat>
                </Group>
            )}
            {has("Files") && (
                <Group title="Files">
                    <PerChat of="undo_files" level={level}>
                        {(value, save) => (
                            <Switch
                                label="Be able to undo what the model changes in files"
                                hint="Each reply then has a button that puts its files back. Only the lines that were replaced are kept, compressed, in CalHarness's own database: no copies of your files. When off, nothing is written for this. What a command changes cannot be undone."
                                checked={value}
                                onChange={save}
                            />
                        )}
                    </PerChat>
                    {app && admin && <UndoSpace settings={settings} onSave={onSave} />}
                    {app && admin && (
                        <Switch
                            label="Delete files that nothing uses any more"
                            hint="When you take away an image, a message or a chat, its files are deleted too, also from the Library, unless something else still uses them. A file you moved out of the folder Attachments, described or changed always stays. When off, everything stays."
                            checked={settings.delete_unused_files}
                            onChange={(v) => onSave({ delete_unused_files: v })}
                        />
                    )}
                    {app && admin && <Compressing settings={settings} onSave={onSave} />}
                    {app && admin && (
                        <Switch
                            label="Describe the files of the Library"
                            hint="While nothing else is to do, the model writes a short summary and tags for each text and image, so that you and it find them again. It stops the moment you need the model, and goes on later from where it was. Only a model that is loaded already is used, and images need one that can see."
                            checked={settings.library_summaries}
                            onChange={(v) => onSave({ library_summaries: v })}
                        />
                    )}
                    {app && (
                        <Mine of="library_shared" settings={settings} onSave={onSave} show={(v) => SHARED[v]}>
                            <Field
                                label="The model in “All workspaces” of the Library"
                                hint="What it changes there is changed in each workspace. In a workspace with a password you are always asked."
                            >
                                <select
                                    value={settings.library_shared}
                                    onChange={(e) =>
                                        onSave({ library_shared: e.target.value as Settings["library_shared"] })
                                    }
                                >
                                    <Options of={SHARED} />
                                </select>
                            </Field>
                        </Mine>
                    )}
                    {app && admin && settings.library_summaries && (
                        <Field
                            label="Minutes of quiet before that"
                            hint="Nothing written, clicked or changed here, and no other program using the model, as far as that is known."
                        >
                            <NumberBox
                                min={1}
                                max={1440}
                                whole
                                value={settings.library_idle}
                                onSave={(v) => onSave({ library_idle: v! })}
                            />
                        </Field>
                    )}
                    {app && <LibraryColours settings={settings} onSave={onSave} />}
                </Group>
            )}
            {chats && has("Goals") && (
                <Group title="Goals">
                    <PerChat of="goal_check" level={level} show={(v) => GOAL_CHECK[v]}>
                        {(value, save) => (
                            <Field
                                label="Who says that a goal is reached"
                                hint="The check is a short question of its own, to a model that did not do the work and only goes by what the chat shows. After every turn it is asked more often, which costs time on one graphics card."
                            >
                                <select value={value} onChange={(e) => save(e.target.value as Settings["goal_check"])}>
                                    {Object.entries(GOAL_CHECK).map(([id, label]) => (
                                        <option key={id} value={id}>
                                            {label}
                                        </option>
                                    ))}
                                </select>
                            </Field>
                        )}
                    </PerChat>
                    <PerChat of="goal_model" level={level} show={modelName("The model of the chat")}>
                        {(value, save) => (
                            <Field label="Model that checks">
                                <ModelPicker
                                    value={value}
                                    models={models}
                                    empty="The model of the chat"
                                    onChange={save}
                                />
                            </Field>
                        )}
                    </PerChat>
                    {number(
                        "goal_turns",
                        "Turns until it stops",
                        0,
                        1000,
                        "Then there is one last turn that sums up. 0 is no limit. Letting it go on counts from the start again."
                    )}
                    {number(
                        "goal_minutes",
                        "Minutes until it stops",
                        0,
                        10080,
                        "Without the time it waits for you. 0 is no limit."
                    )}
                </Group>
            )}
            {chats && has("Limits") && (
                <Group title="Limits">
                    {number("max_steps", "Tool steps per reply", 1, 200)}
                    {number(
                        "agent_steps",
                        "Tool steps per sub-agent",
                        1,
                        1000,
                        "Then it sums up what it found and what is missing."
                    )}
                    {number(
                        "agents_at_once",
                        "Sub-agents at the same time",
                        1,
                        8,
                        "Others wait. More only helps if the model server answers several requests at once."
                    )}
                    {number("tool_timeout", "Seconds per tool call", 1, 3600)}
                    {number(
                        "tool_result_limit",
                        "Characters per tool result",
                        1000,
                        1000000,
                        "Longer results are cut before the model gets them."
                    )}
                </Group>
            )}
        </>
    );
}

export const CURRENCIES = [
    "GBP",
    "EUR",
    "USD",
    "CAD",
    "AUD",
    "NZD",
    "CHF",
    "SEK",
    "NOK",
    "DKK",
    "PLN",
    "CZK",
    "HUF",
    "JPY",
    "CNY",
    "KRW",
    "INR",
    "BRL",
    "MXN",
    "ZAR"
];

const currencyName = (code: string) => new Intl.DisplayNames(undefined, { type: "currency" }).of(code);

/** Which program answers at the address, and what it adds to chatting. */
function ServerExtras({ log }: { log: boolean }) {
    const status = useAnswer();

    if (!status) {
        return null;
    }

    if (!status.connected || !status.server) {
        return (
            <div className="server-extras" role="status">
                <Icon name="warning" size={16} />
                <p>
                    No model server answers here.<small>{status.error}</small>
                </p>
            </div>
        );
    }

    const { there, missing } = extrasOf(status);
    const { id, name, patched } = status.server;
    const known = id !== "standard";

    return (
        <div className={`server-extras ${known ? "on" : ""}`} role="status">
            <Icon name={known ? "check" : "info"} size={16} />
            <p>
                {known
                    ? `Enhanced features enabled: ${name}${patched ? " Patched" : ""} discovered`
                    : "Enhanced features not available with this server"}
                {there.length > 0 && <small>Available: {there.join(", ")}.</small>}
                {missing.length > 0 && (
                    <small>
                        {known
                            ? `Not available${id === "lmstudio" && !status.told?.timing ? " now" : ` with ${name}`}`
                            : "Missing"}
                        : {missing.join(", ")}.
                    </small>
                )}
                {status.server.unsure && (
                    <small>Whether it is the patched Strata, which can do more, shows once a model is loaded.</small>
                )}
                {id === "lmstudio" && !status.told?.timing && (
                    <small>
                        {log
                            ? "Times come from LM Studio's log, which can only be read when it runs on this computer."
                            : "Times come from LM Studio's log. Reading it is turned off under Monitor."}
                    </small>
                )}
            </p>
        </div>
    );
}

export function ServerNames({
    settings,
    onSave
}: {
    settings: Settings;
    onSave: (changes: Partial<Settings>) => void;
}) {
    const linked = settings.titles_linked;

    return (
        <Group title="Name of this server">
            <Field label="Title" hint="In the tab of the browser, for everyone who is signed in.">
                <Input maxLength={80} value={settings.title} onSave={(title) => onSave({ title })} />
            </Field>
            <Switch
                label="Linked"
                hint="Both titles are the same, so visitors see the title as well."
                checked={linked}
                onChange={(titles_linked) => onSave({ titles_linked })}
            />
            <Field
                label="Public title"
                hint="In the tab and above the sign-in, for everyone who is not signed in. A shared chat shows its own title."
            >
                <Input
                    maxLength={80}
                    disabled={linked}
                    value={linked ? settings.title : settings.public_title}
                    onSave={(public_title) => onSave({ public_title })}
                />
            </Field>
        </Group>
    );
}

export function MonitorSettings({
    settings,
    onSave
}: {
    settings: Settings;
    onSave: (changes: Partial<Settings>) => void;
}) {
    const server = useServer();

    return (
        <Group title="Monitor">
            {(!server.known || server.can("log")) && (
                <Switch
                    label="Read timings from LM Studio's log"
                    hint="LM Studio only writes there how far it is with reading a prompt and how much it could reuse. This also shows the time left in a chat. Only timings are read, never what was written. It works when LM Studio runs on this computer."
                    checked={settings.monitor_log}
                    onChange={(monitor_log) => onSave({ monitor_log })}
                />
            )}
            <Dial
                label="Seconds between measurements"
                hint="Nothing is measured while the monitor is closed."
                min={1}
                max={10}
                whole
                bar
                value={settings.monitor_seconds}
                onSave={(v) => onSave({ monitor_seconds: v! })}
            />
            <Field
                label="Electricity price per kWh"
                hint="Shows what your replies cost, from what the graphics card draws while CalHarness waits for them. The rest of the computer is not measured. A new price counts for earlier days too. 0 shows no cost."
            >
                <NumberBox
                    min={0}
                    max={1000}
                    step={0.01}
                    value={settings.energy_price}
                    onSave={(v) => onSave({ energy_price: v! })}
                />
            </Field>
            <Field label="Currency">
                <select value={settings.energy_currency} onChange={(e) => onSave({ energy_currency: e.target.value })}>
                    <option value="">Automatic ({ownCurrency()})</option>
                    {CURRENCIES.map((code) => (
                        <option key={code} value={code}>
                            {code} · {currencyName(code)}
                        </option>
                    ))}
                </select>
            </Field>
        </Group>
    );
}

/** Which tool servers the open chat uses. */
export function ChatTools({ level }: { level: Level }) {
    const [servers, setServers] = useState<Server[] | null>(null);

    useEffect(() => {
        api<ServerList>("GET", "/servers").then(
            (l) => setServers(l.servers.filter((s) => s.enabled)),
            () => {}
        );
    }, []);

    const chosen = level.chat!.servers;

    return (
        <Group title="Tools">
            {servers && <ChatServers chat={level.chat} servers={servers} onSave={level.onSaveChat} />}
            {servers?.length === 0 && <p className="hint">No tool server is turned on.</p>}
            {(chosen || level.chat!.overrides.tool_policy) && (
                <p className="level">
                    Chosen for this chat. In general:{" "}
                    <b>
                        {servers
                            ?.filter((s) => s.by_default)
                            .map((s) => s.title)
                            .join(", ") || "None"}
                    </b>
                    <button
                        type="button"
                        className="link"
                        onClick={() =>
                            level.onSaveChat({
                                servers: null,
                                overrides: { tool_policy: null } as unknown as Chat["overrides"]
                            })
                        }
                    >
                        Use general
                    </button>
                </p>
            )}
            {!!level.chat!.overrides.knowledge_off?.length && (
                <p className="level">
                    Knowledge Bases this chat does not use: <b>{level.chat!.overrides.knowledge_off.join(", ")}</b>
                    <button
                        type="button"
                        className="link"
                        onClick={() =>
                            level.onSaveChat({ overrides: { knowledge_off: null } as unknown as Chat["overrides"] })
                        }
                    >
                        Use them
                    </button>
                </p>
            )}
        </Group>
    );
}

/** The settings of the open chat, beside it, so the effect of a change can be tried at once. */
export function ChatView({
    level,
    models,
    look,
    onLook,
    plugins,
    general,
    onPlugins,
    onAll
}: {
    level: Level;
    models: Model[];
    look: Appearance;
    onLook: (next: Appearance) => void;
    plugins: PluginList | null;
    general: PluginList | null;
    onPlugins: (list: PluginList) => void;
    onAll: () => void;
}) {
    return (
        <div className="page chat-settings">
            <p className="hint">
                What you change here counts for this chat only. Everything else follows the{" "}
                <button type="button" className="link" onClick={onAll}>
                    defaults
                </button>
                .
            </p>
            <SettingsGroups
                level={level}
                models={models}
                look={look}
                onLook={onLook}
                tools={<ChatTools level={level} />}
            />
            <PluginGroups list={plugins} onList={onPlugins} chat={level.chat!.id} general={general} />
        </div>
    );
}
