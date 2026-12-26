import { useEffect, useRef, useState, type ChangeEvent, type ComponentPropsWithoutRef, type KeyboardEvent, type ReactNode } from "react";
import { api } from "./api";
import type { Appearance } from "./appearance";
import { StepsSettings } from "./AppearancePage";
import { ModelPicker } from "./ModelPicker";
import { PluginsView } from "./PluginsView";
import type { Chat, Model, PluginList, Sampling, Server, ServerList, Settings } from "./types";
import { Field, Group, Switch } from "./ui";

const UI_MODES: Record<string, string> = { auto: "Auto", always: "Always", off: "Off" };

type Text = { value: string | number; onSave: (value: string) => void };

/** Saves when the reader is done with a field, not on every letter. */
function useText({ value, onSave }: Text) {
  const [text, setText] = useState(String(value));
  const state = useRef({ text, value: String(value), onSave, valid: true });
  Object.assign(state.current, { text, value: String(value), onSave });
  const commit = () => {
    const { text, value, onSave, valid } = state.current;
    if (text !== value && valid) onSave(text);
  };
  useEffect(() => setText(String(value)), [value]);
  useEffect(() => commit, []); // Closing the window with a half-finished field saves it too.
  return {
    value: text, onBlur: commit,
    onChange: (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => { state.current.valid = e.target.validity.valid; setText(e.target.value); },
    onKeyDown: (e: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => { if (e.key === "Enter" && e.currentTarget.tagName === "INPUT") commit(); },
  };
}
function Input({ value, onSave, ...rest }: Text & Omit<ComponentPropsWithoutRef<"input">, "value">) {
  return <input {...rest} {...useText({ value, onSave })} />;
}
function Area({ value, onSave, ...rest }: Text & Omit<ComponentPropsWithoutRef<"textarea">, "value">) {
  return <textarea {...rest} {...useText({ value, onSave })} />;
}

/** Whose settings are shown: those for every chat, or those of the open chat. */
export type Level = {
  settings: Settings;
  /** The open chat, if there is one. */
  chat: Chat | null;
  /** Show and change that chat instead of the general settings. */
  here: boolean;
  onSave: (changes: Partial<Settings>) => void;
  onSaveChat: (changes: Partial<Chat>) => void;
};

/** These are older than the other settings of a chat, and have their own place in it. */
const COLUMNS = { system_prompt: "system_prompt", ui_mode: "ui_mode", default_model: "model", sampling: "sampling" } as const;
type ChatKey = keyof typeof COLUMNS | "openui_prompt" | "turn_context" | "continue_mode" | "suggestions" | "summaries" | "summary_model" | "summary_tokens" | "max_steps" | "tool_timeout" | "tool_result_limit";
const isColumn = (key: ChatKey): key is keyof typeof COLUMNS => key in COLUMNS;

/** What a chat sets for itself, or undefined where it follows the general setting. */
function ownValue<K extends ChatKey>(chat: Chat, key: K): Settings[K] | undefined {
  if (!isColumn(key)) return chat.overrides[key] as Settings[K] | undefined;
  const value = chat[COLUMNS[key]];
  if (value === null || (key === "sampling" && !Object.keys(value).length) || (key === "default_model" && !value)) return undefined;
  return value as Settings[K];
}
const chatChange = (key: ChatKey, value: unknown): Partial<Chat> =>
  isColumn(key) ? { [COLUMNS[key]]: key === "sampling" ? value ?? {} : value } : { overrides: { [key]: value } };

/** How many things the open chat does its own way. */
export const countOwn = (chat: Chat) =>
  (Object.keys(COLUMNS) as ChatKey[]).filter((k) => ownValue(chat, k) !== undefined).length
  + Object.keys(chat.overrides).filter((k) => k !== "plugins").length + Object.keys(chat.overrides.plugins ?? {}).length + (chat.servers ? 1 : 0);

const plain = (value: unknown) => (typeof value === "boolean" ? (value ? "On" : "Off") : String(value));

/** A setting that a chat may change. Shows which level counts, and the way back. */
function PerChat<K extends ChatKey>({ of: key, level, show = plain, children }: {
  of: K; level: Level; show?: (value: Settings[K]) => string; children: (value: Settings[K], set: (value: Settings[K]) => void) => ReactNode;
}) {
  const { settings, chat, here } = level;
  const own = chat ? ownValue(chat, key) : undefined;
  const changed = own !== undefined;
  const set = (value: Settings[K]) => (here ? level.onSaveChat(chatChange(key, value)) : level.onSave({ [key]: value }));
  return (
    <div className={`own ${here ? "here" : "general"} ${changed ? "changed" : ""}`}>
      {children(here && changed ? own : settings[key], set)}
      {changed && (
        <p className="level">
          {here ? <>Only in this chat. In general: <b>{show(settings[key])}</b></> : <>The open chat has its own: <b>{show(own)}</b></>}
          <button type="button" className="link" onClick={() => level.onSaveChat(chatChange(key, null))}>{here ? "Use general" : "Remove it there"}</button>
        </p>
      )}
    </div>
  );
}

const CONTINUE: Record<string, string> = { auto: "Auto", prefill: "Prefill only", instruction: "Instruction only" };
const SIZES: Record<string, string> = { compact: "Compact", full: "Full" };
const SAMPLING: [key: string, label: string, step: string, min: number][] = [
  ["temperature", "Temperature", "0.1", 0],
  ["top_p", "Top P", "0.05", 0],
  ["top_k", "Top K", "1", 0],
  ["max_tokens", "Max tokens", "1", 1],
  ["repeat_penalty", "Repeat penalty", "0.05", 0],
  ["seed", "Seed", "1", 0],
];
const samplingText = (s: Sampling) => SAMPLING.filter(([key]) => s[key] !== undefined).map(([key, label]) => `${label} ${s[key]}`).join(", ") || "LM Studio's values";
const Options = ({ of }: { of: Record<string, string> }) => Object.entries(of).map(([id, name]) => <option key={id} value={id}>{name}</option>);

/** All settings but looks, tools and plugins. For one chat, only those it can change. */
export function SettingsGroups({ level, models, look, onLook }: { level: Level; models: Model[]; look: Appearance; onLook: (next: Appearance) => void }) {
  const { settings, here, onSave } = level;
  const set = <K extends keyof Settings>(key: K) => (value: Settings[K]) => onSave({ [key]: value });
  const number = (key: "max_steps" | "tool_timeout" | "tool_result_limit" | "summary_tokens", label: string, min: number, max: number, hint?: string) => (
    <PerChat of={key} level={level} show={(v) => v.toLocaleString()}>
      {(value, save) => <Field label={label} hint={hint}><Input type="number" min={min} max={max} required value={value} onSave={(v) => save(Number(v))} /></Field>}
    </PerChat>
  );
  const modelName = (empty: string) => (id: string) => models.find((m) => m.id === id)?.name ?? (id || empty);
  return (
    <>
      {!here && (
        <Group title="LM Studio connection">
          <Field label="LM Studio address"><Input spellCheck={false} value={settings.lmstudio_url} onSave={set("lmstudio_url")} /></Field>
          <Field label="LM Studio API token" hint="Only needed if LM Studio asks for one. It is never shown again.">
            <Input type="password" autoComplete="off" value={settings.lmstudio_token} onSave={set("lmstudio_token")} />
          </Field>
        </Group>
      )}
      <Group title="Model and prompt">
        <PerChat of="default_model" level={level} show={modelName("Whichever is loaded")}>
          {(value, save) => <Field label={here ? "Model of this chat" : "Default model"}><ModelPicker value={value} models={models} empty="Whichever is loaded" onChange={save} /></Field>}
        </PerChat>
        <PerChat of="system_prompt" level={level} show={(v) => (v.trim() ? `${v.trim().slice(0, 80)}${v.trim().length > 80 ? "…" : ""}` : "Empty")}>
          {(value, save) => <Field label="System prompt"><Area rows={5} value={value} onSave={save} /></Field>}
        </PerChat>
        <PerChat of="turn_context" level={level}>
          {(value, save) => <Switch label="Tell the model the date and time" hint="Added to your message when an hour has passed or the day has changed." checked={value} onChange={save} />}
        </PerChat>
      </Group>
      <Group title="Sampling">
        <PerChat of="sampling" level={level} show={samplingText}>
          {(_, save) => {
            const mine = here ? level.chat!.sampling : settings.sampling;
            return (
              <div className="grid">
                {SAMPLING.map(([key, label, step, min]) => (
                  <Field key={key} label={label}>
                    <Input type="number" step={step} min={min} placeholder={here && settings.sampling[key] !== undefined ? `${settings.sampling[key]} (general)` : "LM Studio's"} value={mine[key] ?? ""}
                      onSave={(v) => { const next = { ...mine }; if (v.trim()) next[key] = Number(v); else delete next[key]; save(next); }} />
                  </Field>
                ))}
              </div>
            );
          }}
        </PerChat>
      </Group>
      <Group title="Thinking and tool calls">
        {!here && <StepsSettings look={look} onChange={onLook} />}
        <PerChat of="summaries" level={level}>
          {(value, save) => <Switch label="Generate summaries for “Worked” sections" hint="After a reply, each longer thought gets a sentence and the whole section a short headline. This happens in the background and stops when you send a message." checked={value} onChange={save} />}
        </PerChat>
        <PerChat of="summary_model" level={level} show={modelName("Same model")}>
          {(value, save) => (
            <Field label="Model for summaries" hint="Also used when you ask for a new title. A model that is not loaded is loaded by LM Studio first, which takes memory.">
              <ModelPicker value={value} models={models} empty="Same model" onChange={save} />
            </Field>
          )}
        </PerChat>
        {number("summary_tokens", "Tokens read per summary", 500, 32000, "A longer thought is cut in the middle, so its beginning and its conclusion are read. More is slower.")}
      </Group>
      <Group title="Replies">
        <PerChat of="ui_mode" level={level} show={(v) => UI_MODES[v]}>
          {(value, save) => (
            <Field label="Visual replies" hint="Auto lets the model choose. Always makes every reply visual. Off tells it nothing about OpenUI.">
              <select value={value} onChange={(e) => save(e.target.value)}><Options of={UI_MODES} /></select>
            </Field>
          )}
        </PerChat>
        <PerChat of="openui_prompt" level={level} show={(v) => SIZES[v]}>
          {(value, save) => (
            <Field label="Visual instructions" hint="Full covers every component but takes about three times the context.">
              <select value={value} onChange={(e) => save(e.target.value)}><Options of={SIZES} /></select>
            </Field>
          )}
        </PerChat>
        <PerChat of="suggestions" level={level}>
          {(value, save) => <Switch label="Suggest follow-up messages" hint="After a reply, the model writes up to four things you could say next. This does not slow down your next message." checked={value} onChange={save} />}
        </PerChat>
        <PerChat of="continue_mode" level={level} show={(v) => CONTINUE[v]}>
          {(value, save) => (
            <Field label="Continue method" hint="Auto tries prefill first, then remembers what worked for each model.">
              <select value={value} onChange={(e) => save(e.target.value)}><Options of={CONTINUE} /></select>
            </Field>
          )}
        </PerChat>
        {!here && (
          <>
            <Switch label="Smart chat titles" hint="After the first reply, the model is asked for a short title. Titles you typed yourself are never changed."
              checked={settings.smart_titles} onChange={set("smart_titles")} />
            <Switch label="Load remote images" hint="An image address can carry text from your chat to the site that hosts it. The page reloads for this when you close the settings."
              checked={settings.load_remote_images} onChange={set("load_remote_images")} />
          </>
        )}
      </Group>
      <Group title="Limits and images">
        {!here && (
          <Field label="Image folders" hint="Replies may show images from these folders and the folders in them, and the model can ask to look at them. One full path per line.">
            <Area rows={3} className="code" spellCheck={false} value={settings.image_folders.join("\n")}
              onSave={(v) => onSave({ image_folders: v.split("\n").map((f) => f.trim()).filter(Boolean) })} />
          </Field>
        )}
        {number("max_steps", "Tool steps per reply", 1, 200)}
        {number("tool_timeout", "Seconds per tool call", 1, 3600)}
        {number("tool_result_limit", "Characters per tool result", 1000, 1000000, "Longer results are cut before the model gets them.")}
      </Group>
    </>
  );
}

/** Which tool servers the open chat uses. */
export function ChatTools({ level }: { level: Level }) {
  const [servers, setServers] = useState<Server[] | null>(null);
  useEffect(() => { api<ServerList>("GET", "/servers").then((l) => setServers(l.servers.filter((s) => s.enabled)), () => {}); }, []);
  const chosen = level.chat!.servers;
  const general = (servers ?? []).filter((s) => s.by_default).map((s) => s.id);
  const active = chosen ?? general;
  return (
    <Group title="Tools">
      {servers?.map((s) => (
        <Switch key={s.id} label={s.title} checked={active.includes(s.id)}
          onChange={(on) => level.onSaveChat({ servers: on ? [...active, s.id] : active.filter((id) => id !== s.id) })} />
      ))}
      {servers?.length === 0 && <p className="hint">No tool server is turned on.</p>}
      {chosen && (
        <p className="level">Chosen for this chat. In general: <b>{servers?.filter((s) => s.by_default).map((s) => s.title).join(", ") || "None"}</b>
          <button type="button" className="link" onClick={() => level.onSaveChat({ servers: null })}>Use general</button></p>
      )}
    </Group>
  );
}

/** The settings of the open chat, beside it, so the effect of a change can be tried at once. */
export function ChatView({ level, models, look, onLook, plugins, general, onPlugins, onAll }: {
  level: Level; models: Model[]; look: Appearance; onLook: (next: Appearance) => void;
  plugins: PluginList | null; general: PluginList | null; onPlugins: (list: PluginList) => void; onAll: () => void;
}) {
  return (
    <div className="page chat-settings">
      <p className="hint">What you change here counts for this chat only. Everything else follows the <button type="button" className="link" onClick={onAll}>general settings</button>.</p>
      <SettingsGroups level={level} models={models} look={look} onLook={onLook} />
      <ChatTools level={level} />
      <Group title="Plugins"><PluginsView list={plugins} onList={onPlugins} chat={level.chat!.id} general={general} /></Group>
    </div>
  );
}
