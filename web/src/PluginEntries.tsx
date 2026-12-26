import { Fragment, useId, useRef, useState } from "react";
import { api } from "./api";
import { Area, Input, NumberBox } from "./fields";
import type { PluginSetting } from "./types";
import { Field, IconButton, Switch } from "./ui";

// A setting of a plugin that is a list, such as the presets of Forge: entries with a name, each with the same fields. All fields can be left empty.

type Entry = { id: string; name: string } & Record<string, unknown>;
export type Choices = Record<string, string[]>;

/** A text with names to choose from. Others can be typed, since the program that knows them may not run. */
export function Named({ value, names, placeholder, onSave }: { value: string; names: string[]; placeholder?: string; onSave: (value: string) => void }) {
  const id = useId();
  return <><Input value={value} list={names.length ? id : undefined} placeholder={placeholder} spellCheck={false} onSave={onSave} />{names.length > 0 && <datalist id={id}>{names.map((n) => <option key={n} value={n} />)}</datalist>}</>;
}

/** Several names. */
function Names({ label, value, names, hint, onSave }: { label: string; value: string[]; names: string[]; hint?: string; onSave: (value: string[]) => void }) {
  const id = useId(), [text, setText] = useState("");
  const add = (name: string) => { if (name.trim() && !value.includes(name.trim())) onSave([...value, name.trim()]); setText(""); };
  return (
    <div className="field names" role="group" aria-label={label}>
      <span>{label}</span>
      <div>
        {value.map((n) => <span key={n} className="name-chip">{n}<IconButton icon="close" size={12} label={`Take out ${n}`} onClick={() => onSave(value.filter((v) => v !== n))} /></span>)}
        <input value={text} list={id} aria-label={`Add to ${label}`} placeholder={value.length ? "Add another" : "Add one"} spellCheck={false}
          onChange={(e) => (names.includes(e.target.value) ? add(e.target.value) : setText(e.target.value))} onBlur={() => add(text)} onKeyDown={(e) => { if (e.key === "Enter") add(text); }} />
        <datalist id={id}>{names.filter((n) => !value.includes(n)).map((n) => <option key={n} value={n} />)}</datalist>
      </div>
      {hint && <small>{hint}</small>}
    </div>
  );
}

const freshId = () => Math.random().toString(36).slice(2, 10);

function Fields({ fields, entry, usual: known, general, choices, onChange }: { fields: PluginSetting[]; usual: PluginSetting["usual"]; entry: Entry; general: Record<string, unknown>; choices: Choices; onChange: (key: string, value: unknown) => void }) {
  /** What counts where this entry has nothing: the usual value for a choice it made, such as the type of model, or else the general setting. */
  const instead = (f: PluginSetting) => Object.entries(known ?? {}).map(([by, of]) => of[String(entry[by] ?? "")]?.[f.key]).find((v) => v !== undefined) ?? (f.general ? general[f.general] : undefined);
  const shown = (f: PluginSetting) => (!f.when || entry[f.when] === true) && Object.entries(f.only ?? {}).every(([by, of]) => of.includes(String(entry[by] ?? "")));
  const groups = [...new Set(fields.map((f) => f.group ?? ""))];
  return groups.map((group) => (
    <Fragment key={group}>
      {group && !fields.some((f) => f.label === group) && <h5>{group}</h5>}
      <div className="entry-fields">
        {fields.filter((f) => (f.group ?? "") === group && shown(f)).map((f) => {
          const save = (value: unknown) => onChange(f.key, value);
          const usual = String(instead(f) ?? "").trim(), without = usual || f.empty || "";
          const wide = f.type === "long" || f.type === "names" || f.type === "switch" || f.key === fields[0].key;
          return (
            <div key={f.key} className={wide ? "wide" : undefined}>
              {f.type === "switch" ? <Switch label={f.label} hint={f.hint} checked={entry[f.key] === true} onChange={(on) => save(on || undefined)} />
                : f.type === "names" ? <Names label={f.label} hint={f.hint} value={(entry[f.key] as string[]) ?? []} names={choices[f.from ?? ""] ?? []} onSave={(v) => save(v.length ? v : undefined)} />
                  : (
                    <Field label={f.label} hint={f.hint}>
                      {f.type === "number" ? <NumberBox optional min={f.min ?? -1e9} max={f.max ?? 1e9} step={f.step} whole={f.whole} placeholder={without} value={entry[f.key] as number | undefined} onSave={save} />
                        : f.type === "choice" ? <select value={String(entry[f.key] ?? "")} onChange={(e) => save(e.target.value || undefined)}><option value="">{without || "Not chosen"}</option>{f.options?.map((o) => <option key={o}>{o}</option>)}</select>
                        : f.type === "long" ? <Area rows={2} placeholder={usual} spellCheck={false} value={String(entry[f.key] ?? "")} onSave={(v) => save(v.trim() ? v : undefined)} />
                          : <Named names={choices[f.from ?? ""] ?? f.options ?? []} placeholder={without} value={String(entry[f.key] ?? "")} onSave={(v) => save(v.trim() || undefined)} />}
                    </Field>
                  )}
            </div>
          );
        })}
      </div>
    </Fragment>
  ));
}

export function EntryList({ plugin, setting: s, value, general, choices, onSave }: {
  plugin: string; setting: PluginSetting; value: Entry[]; /** The other settings, which count where an entry has nothing. */ general: Record<string, unknown>; choices: Choices; onSave: (value: Entry[]) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [gone, setGone] = useState<{ entry: Entry; at: number } | null>(null);
  const [problem, setProblem] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const now = useRef(value);
  now.current = value; // Fields save when they are left, also at once after another change.
  const save = (next: Entry[]) => { now.current = next; onSave(next); };
  const what = s.item ?? "entry";
  const free = (name: string) => { let n = 2, out = name; while (now.current.some((e) => e.name === out)) out = `${name} ${n++}`; return out; };
  const add = (entry: Omit<Entry, "id">) => { const id = freshId(); save([...now.current, { ...entry, id, name: free(String(entry.name)) }]); setOpen(id); setGone(null); };
  const change = (id: string, key: string, to: unknown) => save(now.current.map((e) => {
    if (e.id !== id) return e;
    const { [key]: _, ...rest } = e;
    return (to === undefined ? rest : { ...rest, [key]: to }) as Entry;
  }));
  const read = async (picked: File) => {
    try {
      const data = await new Promise<string>((done, fail) => { const r = new FileReader(); r.onload = () => done(String(r.result).split(",")[1] ?? ""); r.onerror = () => fail(new Error("This file could not be read.")); r.readAsDataURL(picked); });
      add({ name: picked.name.replace(/\.\w+$/, "").slice(0, 60), ...(await api<object>("POST", `/plugins/${plugin}/read`, { data })) });
      setProblem("");
    } catch (error) {
      setProblem((error as Error).message);
    }
  };
  const move = (at: number, by: number) => { const next = [...now.current]; next.splice(at + by, 0, ...next.splice(at, 1)); save(next); };
  return (
    <div className="entries">
      {s.hint && <p className="hint">{s.hint}</p>}
      {value.map((e, i) => (
        <section key={e.id} aria-label={e.name} className={open === e.id ? "open" : ""}>
          <header>
            <button type="button" className="entry-name" aria-expanded={open === e.id} onClick={() => setOpen(open === e.id ? null : e.id)}>{e.name}{i === 0 && value.length > 1 && <small>used first</small>}</button>
            {i > 0 && <IconButton icon="up" size={14} label={`Move ${e.name} up`} onClick={() => move(i, -1)} />}
            <IconButton icon="copy" size={14} label={`Copy ${e.name}`} onClick={() => add(e)} />
            <IconButton icon="trash" size={14} label={`Delete ${e.name}`} onClick={() => { save(now.current.filter((x) => x.id !== e.id)); setGone({ entry: e, at: i }); }} />
          </header>
          {open === e.id && (
            <div className="entry">
              <Field label="Name"><Input value={e.name} maxLength={80} onSave={(name) => name.trim() && change(e.id, "name", name.trim())} /></Field>
              <Fields fields={s.fields ?? []} usual={s.usual} entry={e} general={general} choices={choices} onChange={(key, to) => change(e.id, key, to)} />
            </div>
          )}
        </section>
      ))}
      {gone && <p className="hint" role="status">{gone.entry.name} is deleted. <button type="button" className="link" onClick={() => { const next = [...now.current]; next.splice(gone.at, 0, gone.entry); save(next); setGone(null); }}>Undo</button></p>}
      {problem && <p className="outcome error" role="alert">{problem}</p>}
      <div className="entry-buttons">
        <button type="button" onClick={() => add({ name: `New ${what}` })}>New {what}</button>
        {s.read && <button type="button" onClick={() => file.current?.click()}>{s.read}</button>}
        {s.read && <input ref={file} type="file" accept="image/*" hidden aria-label={s.read} onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void read(f); }} />}
      </div>
    </div>
  );
}
