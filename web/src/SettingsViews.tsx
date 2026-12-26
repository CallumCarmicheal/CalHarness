import { useEffect, useRef, useState, type ChangeEvent, type ComponentPropsWithoutRef, type KeyboardEvent } from "react";
import { api } from "./api";
import type { Appearance } from "./appearance";
import { StepsSettings } from "./AppearancePage";
import type { Chat, Model, Sampling, Server, ServerList, Settings } from "./types";
import { Field, Group, Switch } from "./ui";

export function ModelSelect({ value, models, empty, onChange, label }: {
  value: string; models: Model[]; empty: string; onChange: (id: string) => void; label?: string;
}) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{empty}</option>
      {value && !models.some((m) => m.id === value) && <option value={value}>{value} (not available)</option>}
      {models.map((m) => <option key={m.id} value={m.id}>{m.name}{m.loaded === false ? " (not loaded)" : ""}</option>)}
    </select>
  );
}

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

/** The app's own settings, for the settings dialog. */
export function SettingsGroups({ settings, models, onSave, look, onLook }: {
  settings: Settings; models: Model[]; onSave: (changes: Partial<Settings>) => void; look: Appearance; onLook: (next: Appearance) => void;
}) {
  const set = <K extends keyof Settings>(key: K) => (value: Settings[K]) => onSave({ [key]: value });
  const number = (key: "max_steps" | "tool_timeout" | "tool_result_limit" | "summary_tokens", min: number, max: number) =>
    <Input type="number" min={min} max={max} required value={settings[key]} onSave={(v) => onSave({ [key]: Number(v) })} />;
  return (
    <>
      <Group title="LM Studio">
        <Field label="LM Studio address"><Input spellCheck={false} value={settings.lmstudio_url} onSave={set("lmstudio_url")} /></Field>
        <Field label="LM Studio API token" hint="Only needed if LM Studio asks for one. It is never shown again.">
          <Input type="password" autoComplete="off" value={settings.lmstudio_token} onSave={set("lmstudio_token")} />
        </Field>
        <Field label="Default model" hint="For new chats."><ModelSelect value={settings.default_model} models={models} empty="Whichever is loaded" onChange={set("default_model")} /></Field>
      </Group>
      <Group title="Chats">
        <Field label="Default system prompt"><Area rows={5} value={settings.system_prompt} onSave={set("system_prompt")} /></Field>
        <Switch label="Smart chat titles" hint="After the first reply, the model is asked for a short title. Titles you typed yourself are never changed."
          checked={settings.smart_titles} onChange={set("smart_titles")} />
        <Switch label="Tell the model the date and time" hint="Added to your message when an hour has passed or the day has changed."
          checked={settings.turn_context} onChange={set("turn_context")} />
      </Group>
      <Group title="Thinking and tool calls">
        <StepsSettings look={look} onChange={onLook} />
        <Switch label="Generate summaries for “Worked” sections" hint="After a reply, each longer thought gets a sentence and the whole section a short headline. This happens in the background and stops when you send a message."
          checked={settings.summaries} onChange={set("summaries")} />
        <Field label="Model for summaries" hint="Also used when you ask for a new title. A model that is not loaded is loaded by LM Studio first, which takes memory.">
          <ModelSelect value={settings.summary_model} models={models} empty="Same model" onChange={set("summary_model")} />
        </Field>
        <Field label="Tokens read per summary" hint="A longer thought is cut in the middle, so its beginning and its conclusion are read. More is slower.">{number("summary_tokens", 500, 32000)}</Field>
      </Group>
      <Group title="Replies">
        <Field label="Visual replies" hint="Auto lets the model choose. Always makes every reply visual. Off tells it nothing about OpenUI.">
          <select value={settings.ui_mode} onChange={(e) => onSave({ ui_mode: e.target.value })}>
            {Object.entries(UI_MODES).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </Field>
        <Field label="Visual instructions" hint="Full covers every component but takes about three times the context.">
          <select value={settings.openui_prompt} onChange={(e) => onSave({ openui_prompt: e.target.value })}>
            <option value="compact">Compact</option>
            <option value="full">Full</option>
          </select>
        </Field>
        <Field label="Continue method" hint="Auto tries prefill first, then remembers what worked for each model.">
          <select value={settings.continue_mode} onChange={(e) => onSave({ continue_mode: e.target.value })}>
            <option value="auto">Auto</option>
            <option value="prefill">Prefill only</option>
            <option value="instruction">Instruction only</option>
          </select>
        </Field>
        <Switch label="Load remote images" hint="An image address can carry text from your chat to the site that hosts it. The page reloads for this when you close the settings."
          checked={settings.load_remote_images} onChange={set("load_remote_images")} />
      </Group>
      <Group title="Limits and images">
        <Field label="Image folders" hint="Replies may show images from these folders and the folders in them, and the model can ask to look at them. One full path per line.">
          <Area rows={3} className="code" spellCheck={false} value={settings.image_folders.join("\n")}
            onSave={(v) => onSave({ image_folders: v.split("\n").map((f) => f.trim()).filter(Boolean) })} />
        </Field>
        <Field label="Tool steps per reply">{number("max_steps", 1, 200)}</Field>
        <Field label="Seconds per tool call">{number("tool_timeout", 1, 3600)}</Field>
        <Field label="Characters per tool result" hint="Longer results are cut before the model gets them.">{number("tool_result_limit", 1000, 1000000)}</Field>
      </Group>
    </>
  );
}

const SAMPLING: [key: string, label: string, step: string, min: number][] = [
  ["temperature", "Temperature", "0.1", 0],
  ["top_p", "Top P", "0.05", 0],
  ["top_k", "Top K", "1", 0],
  ["max_tokens", "Max tokens", "1", 1],
  ["repeat_penalty", "Repeat penalty", "0.05", 0],
  ["seed", "Seed", "1", 0],
];

/** Beside the chat, so the effect of a change can be tried without closing it. */
export function ChatView({ chat, defaultPrompt, defaultMode, onSave }: {
  chat: Chat; defaultPrompt: string; defaultMode: string; onSave: (changes: Partial<Chat>) => Promise<boolean>;
}) {
  const [custom, setCustom] = useState(chat.system_prompt !== null);
  const [prompt, setPrompt] = useState(chat.system_prompt ?? defaultPrompt);
  const [mode, setMode] = useState(chat.ui_mode ?? "");
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(SAMPLING.map(([key]) => [key, chat.sampling[key]?.toString() ?? ""])));
  const [servers, setServers] = useState<Server[]>([]);
  const [chosen, setChosen] = useState(chat.servers);
  useEffect(() => { api<ServerList>("GET", "/servers").then((l) => setServers(l.servers.filter((s) => s.enabled)), () => {}); }, []);
  const active = chosen ?? servers.filter((s) => s.by_default).map((s) => s.id);
  const sampling: Sampling = {};
  for (const [key] of SAMPLING) if (values[key].trim()) sampling[key] = Number(values[key]);
  const next = { system_prompt: custom ? prompt : null, ui_mode: mode || null, sampling, servers: chosen };
  const plain = (c: typeof next) => JSON.stringify([c.system_prompt, c.ui_mode, SAMPLING.map(([key]) => c.sampling[key]), c.servers]);
  const changed = plain(next) !== plain(chat);
  return (
      <form className="settings" onSubmit={(e) => { e.preventDefault(); void onSave(next); }}>
        <div className="page">
          <Switch label="Use a system prompt just for this chat" checked={custom} onChange={setCustom} />
          <Field label="System prompt"><textarea rows={6} disabled={!custom} value={custom ? prompt : defaultPrompt} onChange={(e) => setPrompt(e.target.value)} /></Field>
          <Field label="Visual replies">
            <select value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="">Default ({UI_MODES[defaultMode]})</option>
              {Object.entries(UI_MODES).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
          </Field>
          {servers.length > 0 && (
            <fieldset>
              <legend>Tools in this chat</legend>
              <Switch label="Use the default ones" checked={chosen === null} onChange={(v) => setChosen(v ? null : active)} />
              {servers.map((s) => (
                <Switch key={s.id} label={s.title} disabled={chosen === null} checked={active.includes(s.id)}
                  onChange={(v) => setChosen(v ? [...active, s.id] : active.filter((id) => id !== s.id))} />
              ))}
            </fieldset>
          )}
          <div className="grid">
            {SAMPLING.map(([key, label, step, min]) => (
              <Field key={key} label={label}>
                <input type="number" step={step} min={min} placeholder="Default" value={values[key]}
                  onChange={(e) => setValues({ ...values, [key]: e.target.value })} />
              </Field>
            ))}
          </div>
          <p className="hint">Empty fields use the values set in LM Studio.</p>
        </div>
        <footer><button type="submit" className="primary" disabled={!changed}>{changed ? "Save" : "Saved"}</button></footer>
      </form>
  );
}
