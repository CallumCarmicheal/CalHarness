import { useEffect, useState } from "react";
import { api } from "./api";
import type { Appearance } from "./appearance";
import { AppearancePage } from "./AppearancePage";
import type { Chat, Model, Sampling, Server, ServerList, Settings } from "./types";
import { Dialog, Field, IconButton, Switch } from "./ui";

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
const TABS = { general: "General", appearance: "Appearance", replies: "Replies", tools: "Tools and images" };

export function SettingsDialog({ settings, models, look, onLook, onSave, onClose }: {
  settings: Settings; models: Model[]; look: Appearance; onLook: (next: Appearance) => void;
  onSave: (changes: Partial<Settings>) => Promise<boolean>; onClose: () => void;
}) {
  const [tab, setTab] = useState<keyof typeof TABS>("general");
  const [draft, setDraft] = useState(settings);
  const [folders, setFolders] = useState(settings.image_folders.join("\n"));
  const set = <K extends keyof Settings>(key: K, value: Settings[K]) => setDraft({ ...draft, [key]: value });
  const save = async () => {
    // The look saves itself while it is changed.
    const { appearance: _, ...changes } = draft;
    if (await onSave({ ...changes, image_folders: folders.split("\n").map((f) => f.trim()).filter(Boolean) })) onClose();
  };
  return (
    <Dialog title="Settings" onClose={onClose} wide>
      <div className="tabbed">
        <div role="tablist" aria-label="Settings" aria-orientation="vertical" onKeyDown={(e) => {
          const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
          if (!step) return;
          e.preventDefault();
          const ids = Object.keys(TABS) as (keyof typeof TABS)[];
          const next = ids[(ids.indexOf(tab) + step + ids.length) % ids.length];
          setTab(next);
          document.getElementById(`tab-${next}`)?.focus();
        }}>
          {Object.entries(TABS).map(([id, name]) => (
            <button key={id} id={`tab-${id}`} type="button" role="tab" aria-selected={tab === id} tabIndex={tab === id ? 0 : -1} onClick={() => setTab(id as keyof typeof TABS)}>{name}</button>
          ))}
        </div>
        <form role="tabpanel" aria-labelledby={`tab-${tab}`} onSubmit={(e) => { e.preventDefault(); void save(); }}>
          {tab === "appearance" && <AppearancePage look={look} onChange={onLook} />}
          {tab === "general" && (
            <div className="page">
              <Field label="LM Studio address"><input value={draft.lmstudio_url} spellCheck={false} onChange={(e) => set("lmstudio_url", e.target.value)} /></Field>
              <Field label="LM Studio API token" hint="Only needed if LM Studio asks for one. It is never shown again.">
                <input type="password" autoComplete="off" value={draft.lmstudio_token} onChange={(e) => set("lmstudio_token", e.target.value)} />
              </Field>
              <Field label="Default model"><ModelSelect value={draft.default_model} models={models} empty="Whichever is loaded" onChange={(v) => set("default_model", v)} /></Field>
              <Field label="Default system prompt"><textarea rows={5} value={draft.system_prompt} onChange={(e) => set("system_prompt", e.target.value)} /></Field>
              <Switch label="Smart chat titles" hint="After the first reply, the model is asked for a short title. Titles you typed yourself are never changed."
                checked={draft.smart_titles} onChange={(v) => set("smart_titles", v)} />
              <Switch label="Tell the model the date and time" hint="Added to your message when an hour has passed or the day has changed."
                checked={draft.turn_context} onChange={(v) => set("turn_context", v)} />
            </div>
          )}
          {tab === "replies" && (
            <div className="page">
              <Field label="Visual replies" hint="Auto lets the model choose. Always makes every reply visual. Off tells it nothing about OpenUI.">
                <select value={draft.ui_mode} onChange={(e) => set("ui_mode", e.target.value)}>
                  {Object.entries(UI_MODES).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                </select>
              </Field>
              <Field label="Visual instructions" hint="Full covers every component but takes about three times the context.">
                <select value={draft.openui_prompt} onChange={(e) => set("openui_prompt", e.target.value)}>
                  <option value="compact">Compact</option>
                  <option value="full">Full</option>
                </select>
              </Field>
              <Field label="Continue method" hint="Auto tries prefill first, then remembers what worked for each model.">
                <select value={draft.continue_mode} onChange={(e) => set("continue_mode", e.target.value)}>
                  <option value="auto">Auto</option>
                  <option value="prefill">Prefill only</option>
                  <option value="instruction">Instruction only</option>
                </select>
              </Field>
              <Switch label="Load remote images" hint="An image address can carry text from your chat to the site that hosts it."
                checked={draft.load_remote_images} onChange={(v) => set("load_remote_images", v)} />
            </div>
          )}
          {tab === "tools" && (
            <div className="page">
              <Field label="Image folders" hint="Replies may show images from these folders and the folders in them, and the model can ask to look at them. One full path per line.">
                <textarea rows={4} className="code" value={folders} spellCheck={false} onChange={(e) => setFolders(e.target.value)} />
              </Field>
              <Field label="Tool steps per reply"><input type="number" min={1} max={200} required value={draft.max_steps} onChange={(e) => set("max_steps", e.target.valueAsNumber)} /></Field>
              <Field label="Seconds per tool call"><input type="number" min={1} max={3600} required value={draft.tool_timeout} onChange={(e) => set("tool_timeout", e.target.valueAsNumber)} /></Field>
              <Field label="Characters per tool result" hint="Longer results are cut before the model gets them.">
                <input type="number" min={1000} max={1000000} required value={draft.tool_result_limit} onChange={(e) => set("tool_result_limit", e.target.valueAsNumber)} />
              </Field>
            </div>
          )}
          {tab === "appearance"
            ? <footer><span className="hint">Changes apply straight away.</span><button type="button" className="primary" onClick={onClose}>Done</button></footer>
            : <footer><button type="button" onClick={onClose}>Cancel</button><button type="submit" className="primary">Save</button></footer>}
        </form>
      </div>
    </Dialog>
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
export function ChatPanel({ chat, defaultPrompt, defaultMode, onSave, onClose }: {
  chat: Chat; defaultPrompt: string; defaultMode: string; onSave: (changes: Partial<Chat>) => Promise<boolean>; onClose: () => void;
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
    <aside className="chat-panel" aria-label="Chat settings">
      <header><h2>Chat settings</h2><IconButton icon="close" label="Close chat settings" onClick={onClose} /></header>
      <form onSubmit={(e) => { e.preventDefault(); void onSave(next); }}>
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
    </aside>
  );
}
