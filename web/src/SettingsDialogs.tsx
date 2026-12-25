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

export function SettingsDialog({ settings, models, theme, onTheme, onSave, onClose }: {
  settings: Settings; models: Model[]; theme: Theme; onTheme: (t: Theme) => void;
  onSave: (changes: Partial<Settings>) => Promise<boolean>; onClose: () => void;
}) {
  const [draft, setDraft] = useState(settings);
  const set = <K extends keyof Settings>(key: K, value: Settings[K]) => setDraft({ ...draft, [key]: value });
  return (
    <Dialog title="Settings" onClose={onClose}>
      <form onSubmit={async (e) => { e.preventDefault(); if (await onSave(draft)) onClose(); }}>
        <Field label="LM Studio address"><input value={draft.lmstudio_url} spellCheck={false} onChange={(e) => set("lmstudio_url", e.target.value)} /></Field>
        <Field label="Default model"><ModelSelect value={draft.default_model} models={models} empty="Whichever is loaded" onChange={(v) => set("default_model", v)} /></Field>
        <Field label="Default system prompt"><textarea rows={4} value={draft.system_prompt} onChange={(e) => set("system_prompt", e.target.value)} /></Field>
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

export function ChatDialog({ chat, defaultPrompt, onSave, onClose }: {
  chat: Chat; defaultPrompt: string; onSave: (changes: Partial<Chat>) => Promise<boolean>; onClose: () => void;
}) {
  const [custom, setCustom] = useState(chat.system_prompt !== null);
  const [prompt, setPrompt] = useState(chat.system_prompt ?? defaultPrompt);
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(SAMPLING.map(([key]) => [key, chat.sampling[key]?.toString() ?? ""])));
  const save = async () => {
    const sampling: Sampling = {};
    for (const [key] of SAMPLING) if (values[key].trim()) sampling[key] = Number(values[key]);
    if (await onSave({ system_prompt: custom ? prompt : null, sampling })) onClose();
  };
  return (
    <Dialog title="Chat settings" onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <label className="check">
          <input type="checkbox" checked={custom} onChange={(e) => setCustom(e.target.checked)} />
          <span>Use a system prompt just for this chat</span>
        </label>
        <Field label="System prompt"><textarea rows={5} disabled={!custom} value={custom ? prompt : defaultPrompt} onChange={(e) => setPrompt(e.target.value)} /></Field>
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
