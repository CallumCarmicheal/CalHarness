import { Fragment, useState } from "react";
import { api } from "./api";
import { Address, Area, Dial, Input, NumberBox } from "./fields";
import type { Plugin, PluginList, PluginSetting } from "./types";
import { Field, Group, Switch } from "./ui";

type Props = {
  list: PluginList | null; onList: (list: PluginList) => void;
  /** Show how plugins are in this chat, and change them only there. */ chat?: string;
  general?: PluginList | null;
};

export const pluginSection = (p: Plugin) => `plugin:${p.id}`;
/** The headings inside a plugin's section, in the order they first appear. */
export const pluginParts = (p: Plugin) => [...new Set(p.settings.map((s) => s.group ?? ""))];

function Control({ setting: s, value, onSave }: { setting: PluginSetting; value: unknown; onSave: (value: unknown) => void }) {
  if (s.type === "switch") return <Switch label={s.label} hint={s.hint} checked={value === true} onChange={onSave} />;
  const range = { min: s.min ?? -1e9, max: s.max ?? 1e9, step: s.step, whole: s.whole };
  if (s.type === "number" && s.min !== undefined && s.max !== undefined && s.bar) return <Dial label={s.label} hint={s.hint} {...range} bar value={Number(value)} onSave={onSave} />;
  return (
    <Field label={s.label} hint={s.hint}>
      {s.type === "choice" ? <select value={String(value)} onChange={(e) => onSave(e.target.value)}>{s.options?.map((o) => <option key={o}>{o}</option>)}</select>
        : s.type === "long" ? <Area rows={2} value={String(value)} onSave={onSave} />
          : s.type === "number" ? <NumberBox {...range} value={Number(value)} onSave={onSave} />
          : s.type === "url" ? <Address value={String(value)} onSave={onSave} />
            : <Input value={String(value)} spellCheck={false} onSave={onSave} />}
    </Field>
  );
}

const said = (value: unknown) => (typeof value === "boolean" ? (value ? "On" : "Off") : String(value).trim() || "Empty");

/** The list of plugins to turn on and off, then a section for each one that is on. */
export function PluginGroups({ list, onList, chat, general }: Props) {
  const [error, setError] = useState("");
  const run = (method: string, path: string, body?: object) =>
    void api<PluginList>(method, `/plugins${path}${chat ? `?chat=${chat}` : ""}`, body).then((next) => { onList(next); setError(""); }, (e: Error) => setError(e.message));
  const inGeneral = (p: Plugin) => general?.plugins.find((g) => g.id === p.id);
  return (
    <>
      <Group title="Plugins">
        {error && <p className="outcome error" role="alert">{error}</p>}
        {list?.plugins.map((p) => (
          <div key={p.id} className={`own ${chat ? "here" : "general"} ${chat && p.own.enabled !== undefined ? "changed" : ""}`} data-plugin={p.id}>
            <Switch label={p.name} hint={p.description} checked={p.enabled} onChange={(enabled) => run("PATCH", `/${p.id}`, { enabled })} />
            {p.error && <p className="outcome error" role="alert">{p.error}</p>}
            {chat && p.own.enabled !== undefined && (
              <p className="level">Only in this chat. In general: <b>{said(inGeneral(p)?.enabled ?? false)}</b>
                <button type="button" className="link" onClick={() => run("PATCH", `/${p.id}`, { enabled: null })}>Use general</button></p>
            )}
          </div>
        ))}
        {!chat && (
          <div className="more-plugins">
            <p className="hint">A plugin is a program that runs with your rights, so only turn on ones you trust. Your own go in {list?.folder}. How to write one is in docs/PLUGINS.md.</p>
            <button type="button" onClick={() => run("POST", "/reload")}>Look for plugins again</button>
          </div>
        )}
      </Group>
      {list?.plugins.filter((p) => p.enabled).map((p) => (
        <Group key={p.id} id={pluginSection(p)} title={p.name} about={p.description} icon="plugin">
          {pluginParts(p).map((part) => (
            <Fragment key={part}>
              {part && <h4 className="part" data-part={`${pluginSection(p)}/${part}`}>{part}</h4>}
              {p.settings.filter((s) => (s.group ?? "") === part).map((s) => {
                const changed = !!chat && p.own.settings?.[s.key] !== undefined;
                return (
                  <div key={s.key} className={`own ${chat ? "here" : "general"} ${changed ? "changed" : ""}`}>
                    <Control setting={s} value={p.values[s.key]} onSave={(value) => run("PATCH", `/${p.id}`, { settings: { [s.key]: value } })} />
                    {changed && (
                      <p className="level">Only in this chat. In general: <b>{said(inGeneral(p)?.values[s.key])}</b>
                        <button type="button" className="link" onClick={() => run("PATCH", `/${p.id}`, { settings: { [s.key]: null } })}>Use general</button></p>
                    )}
                  </div>
                );
              })}
            </Fragment>
          ))}
          {!p.settings.length && <p className="hint">This plugin has no settings.</p>}
        </Group>
      ))}
    </>
  );
}
