import { useState } from "react";
import { api } from "./api";
import type { Plugin, PluginList, PluginSetting } from "./types";
import { Field, Switch } from "./ui";

function Setting({ setting: s, value, onChange }: { setting: PluginSetting; value: unknown; onChange: (value: unknown) => void }) {
  if (s.type === "switch") return <Switch label={s.label} hint={s.hint} checked={value === true} onChange={onChange} />;
  return (
    <Field label={s.label} hint={s.hint}>
      {s.type === "choice" ? <select value={String(value)} onChange={(e) => onChange(e.target.value)}>{s.options?.map((o) => <option key={o}>{o}</option>)}</select>
        : s.type === "long" ? <textarea rows={2} value={String(value)} onChange={(e) => onChange(e.target.value)} />
          : s.type === "number" ? <input type="number" step="any" required value={Number.isNaN(value) ? "" : Number(value)} onChange={(e) => onChange(e.target.valueAsNumber)} />
            : <input value={String(value)} spellCheck={false} onChange={(e) => onChange(e.target.value)} />}
    </Field>
  );
}

function Row({ plugin, run, chat, general }: { plugin: Plugin; run: (work: Promise<PluginList>) => Promise<boolean>; chat?: string; general?: Plugin }) {
  const [values, setValues] = useState(plugin.values);
  const changed = JSON.stringify(values) !== JSON.stringify(plugin.values);
  const save = (body: object) => run(api("PATCH", `/plugins/${plugin.id}${chat ? `?chat=${chat}` : ""}`, body));
  // In a chat, a value that is the same as the general one keeps following it.
  const asked = () => (chat && general ? Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v === general.values[k] ? null : v])) : values);
  const own = [...(plugin.own.enabled === undefined ? [] : [plugin.enabled ? "turned on" : "turned off"]), ...plugin.settings.filter((s) => plugin.own.settings?.[s.key] !== undefined).map((s) => s.label)];
  return (
    <section className="plugin" data-plugin={plugin.id} aria-label={plugin.name}>
      <Switch label={plugin.name} hint={plugin.description} checked={plugin.enabled} onChange={(enabled) => void save({ enabled })} />
      {chat && own.length > 0 && <p className="level">Only in this chat: <b>{own.join(", ")}</b><button type="button" className="link" onClick={() => void save({ enabled: null, settings: null })}>Use general</button></p>}
      {plugin.error && <p className="outcome error" role="alert">{plugin.error}</p>}
      {plugin.enabled && plugin.settings.length > 0 && (
        <form onSubmit={(e) => { e.preventDefault(); void save({ settings: asked() }); }}>
          <div className="grid">
            {plugin.settings.map((s) => <Setting key={s.key} setting={s} value={values[s.key]} onChange={(v) => setValues({ ...values, [s.key]: v })} />)}
          </div>
          <div><button type="submit" className="primary" disabled={!changed}>{changed ? "Save" : "Saved"}</button></div>
        </form>
      )}
    </section>
  );
}

/** In general, or with `chat` as they are in that chat. */
export function PluginsView({ list, onList, chat, general }: { list: PluginList | null; onList: (list: PluginList) => void; chat?: string; general?: PluginList | null }) {
  const [error, setError] = useState("");
  const run = (work: Promise<PluginList>) => work.then((next) => { onList(next); setError(""); return true; }, (e: Error) => { setError(e.message); return false; });
  return (
    <div className="page">
      {error && <p className="outcome error" role="alert">{error}</p>}
      {list?.plugins.map((p) => <Row key={`${p.id}${JSON.stringify(p.values)}`} plugin={p} run={run} chat={chat} general={general?.plugins.find((g) => g.id === p.id)} />)}
      {!chat && <><p className="hint">A plugin is a program that runs with your rights, so only turn on ones you trust. Your own go in {list?.folder}. How to write one is in docs/PLUGINS.md.</p>
      <div><button type="button" onClick={() => void run(api("POST", "/plugins/reload"))}>Look for plugins again</button></div></>}
    </div>
  );
}
