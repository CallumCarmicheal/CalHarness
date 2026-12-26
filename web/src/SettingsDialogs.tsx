import { useState, type ReactNode } from "react";
import type { Chat, Model, Sampling, Settings } from "./types";
import { Dialog } from "./ui";

export type Theme = "system" | "light" | "dark";

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;
}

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

export function SettingsDialog({ settings, models, theme, onTheme, onSave, onClose }: {
  settings: Settings; models: Model[]; theme: Theme; onTheme: (t: Theme) => void;
  onSave: (changes: Partial<Settings>) => Promise<boolean>; onClose: () => void;
}) {
  const [draft, setDraft] = useState(settings);
  const [folders, setFolders] = useState(settings.image_folders.join("\n"));
  const set = <K extends keyof Settings>(key: K, value: Settings[K]) => setDraft({ ...draft, [key]: value });
  return (
    <Dialog title="Settings" onClose={onClose}>
      <form onSubmit={async (e) => { e.preventDefault(); if (await onSave({ ...draft, image_folders: folders.split("\n").map((f) => f.trim()).filter(Boolean) })) onClose(); }}>
        <Field label="LM Studio address"><input value={draft.lmstudio_url} spellCheck={false} onChange={(e) => set("lmstudio_url", e.target.value)} /></Field>
        <Field label="Default model"><ModelSelect value={draft.default_model} models={models} empty="Whichever is loaded" onChange={(v) => set("default_model", v)} /></Field>
        <Field label="Default system prompt"><textarea rows={4} value={draft.system_prompt} onChange={(e) => set("system_prompt", e.target.value)} /></Field>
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
        <Field label="Theme">
          <select value={theme} onChange={(e) => onTheme(e.target.value as Theme)}>
            <option value="system">Match Windows</option>
            <option value="light">Light</option>
            <option value="dark">Dark</option>
          </select>
        </Field>
        <Field label="Image folders" hint="Replies may show images from these folders and the folders in them. One full path per line.">
          <textarea rows={2} value={folders} spellCheck={false} onChange={(e) => setFolders(e.target.value)} />
        </Field>
        <label className="check">
          <input type="checkbox" checked={draft.turn_context} onChange={(e) => set("turn_context", e.target.checked)} />
          <span>Tell the model the date and time<small>Added to your message when an hour has passed or the day has changed.</small></span>
        </label>
        <label className="check">
          <input type="checkbox" checked={draft.load_remote_images} onChange={(e) => set("load_remote_images", e.target.checked)} />
          <span>Load remote images<small>An image address can carry text from your chat to the site that hosts it.</small></span>
        </label>
        <footer><button type="button" onClick={onClose}>Cancel</button><button type="submit" className="primary">Save</button></footer>
      </form>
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

export function ChatDialog({ chat, defaultPrompt, defaultMode, onSave, onClose }: {
  chat: Chat; defaultPrompt: string; defaultMode: string; onSave: (changes: Partial<Chat>) => Promise<boolean>; onClose: () => void;
}) {
  const [custom, setCustom] = useState(chat.system_prompt !== null);
  const [prompt, setPrompt] = useState(chat.system_prompt ?? defaultPrompt);
  const [mode, setMode] = useState(chat.ui_mode ?? "");
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(SAMPLING.map(([key]) => [key, chat.sampling[key]?.toString() ?? ""])));
  const save = async () => {
    const sampling: Sampling = {};
    for (const [key] of SAMPLING) if (values[key].trim()) sampling[key] = Number(values[key]);
    if (await onSave({ system_prompt: custom ? prompt : null, ui_mode: mode || null, sampling })) onClose();
  };
  return (
    <Dialog title="Chat settings" onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <label className="check">
          <input type="checkbox" checked={custom} onChange={(e) => setCustom(e.target.checked)} />
          <span>Use a system prompt just for this chat</span>
        </label>
        <Field label="System prompt"><textarea rows={5} disabled={!custom} value={custom ? prompt : defaultPrompt} onChange={(e) => setPrompt(e.target.value)} /></Field>
        <Field label="Visual replies">
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="">Default ({UI_MODES[defaultMode]})</option>
            {Object.entries(UI_MODES).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </Field>
        <div className="grid">
          {SAMPLING.map(([key, label, step, min]) => (
            <Field key={key} label={label}>
              <input type="number" step={step} min={min} placeholder="Default" value={values[key]}
                onChange={(e) => setValues({ ...values, [key]: e.target.value })} />
            </Field>
          ))}
        </div>
        <p className="hint">Empty fields use the values set in LM Studio.</p>
        <footer><button type="button" onClick={onClose}>Cancel</button><button type="submit" className="primary">Save</button></footer>
      </form>
    </Dialog>
  );
}
