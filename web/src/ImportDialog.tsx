import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { partKey, shownIn, without, type FileChat, type FileMessage } from "./chatFile";
import { Icon } from "./icons";
import { Dialog, Switch } from "./ui";

export type ChatFile = { chat: FileChat; missing: string[]; from: string };

/** What a file holds, before it becomes a chat. The server knows how to read a conversation of LM Studio. */
export async function readChatFile(text: string, name = "This"): Promise<ChatFile> {
  let data;
  try { data = JSON.parse(text); } catch { /* handled below */ }
  if (!Array.isArray(data?.messages)) throw new Error(`${name} is neither a chat exported from CalHarness nor a conversation of LM Studio.`);
  if (!("format" in data)) return { ...(await api<{ chat: FileChat; missing: string[] }>("POST", "/chats/convert", data)), from: "LM Studio" };
  if (!data.messages.every((m: FileMessage | null) => typeof m?.id === "string" && Array.isArray(m.parts) && m.parts.every(Boolean))) throw new Error(`${name} is damaged.`);
  return { chat: data, missing: [], from: "CalHarness" };
}

type Item = { key: string; kind: "thought" | "tool"; name: string; text: string; /** In one line, while it is folded. */ short: string };
type Row = { message: FileMessage; other: boolean; text: string; items: Item[]; plain: number };

function rowsOf(chat: FileChat): Row[] {
  const shown = shownIn(chat);
  return chat.messages.map((message) => {
    const items: Item[] = [], texts: string[] = [];
    let plain = 0;
    message.parts.forEach((p, i) => {
      const key = partKey(message.id, i);
      if (p.type === "reasoning") items.push({ key, kind: "thought", name: "Thought", text: p.text ?? "", short: (p.text ?? "").slice(0, 1600).replace(/\s+/g, " ") });
      else if (p.type === "tool") items.push({ key, kind: "tool", name: p.tool ?? p.name ?? "Tool", text: `${JSON.stringify(p.input ?? p.args ?? {}, null, 1)}\n\n${p.result ?? ""}`, short: `${JSON.stringify(p.input ?? p.args ?? {}).slice(0, 400)} → ${(p.result ?? "nothing").slice(0, 400).replace(/\s+/g, " ")}` });
      else if (p.type !== "context") { plain++; texts.push(p.type === "text" ? p.text ?? "" : `[${p.name ?? p.type}]`); }
    });
    return { message, other: !shown.has(message.id), text: texts.join("\n").trim(), items, plain };
  });
}

const COUNT: Record<string, string> = { thought: "Thoughts", tool: "Tool calls", other: "Other versions" };

/** One chat with everything in it, to tick what should come along. */
function Picker({ file, left, title, onLeft, onTitle }: { file: ChatFile; left: ReadonlySet<string>; title: string; onLeft: (left: ReadonlySet<string>) => void; onTitle: (title: string) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const rows = useMemo(() => rowsOf(file.chat), [file]);
  const set = (keys: string[], on: boolean) => {
    const next = new Set(left);
    for (const key of keys) if (on) next.delete(key); else next.add(key);
    onLeft(next);
  };
  const groups = {
    thought: rows.flatMap((r) => r.items.filter((i) => i.kind === "thought").map((i) => i.key)),
    tool: rows.flatMap((r) => r.items.filter((i) => i.kind === "tool").map((i) => i.key)),
    other: rows.filter((r) => r.other).map((r) => r.message.id),
  };
  const all = rows.map((r) => r.message.id);
  const count = without(file.chat, left).messages.length;
  const more = (key: string, text: string, name: string, short = text.slice(0, 1600).replace(/\n\s*\n/g, "\n")) => (
    <button type="button" className="pick-text" aria-expanded={open === key} aria-label={`${name}, show all of it`} disabled={!text} onClick={() => setOpen(open === key ? null : key)}>{open === key ? text : short || "Empty"}</button>
  );
  return (
    <div className="picker">
      <label className="pick-title">Title<input value={title} onChange={(e) => onTitle(e.target.value)} /></label>
      {!!file.missing.length && <p className="hint">Not everything could be read: {file.missing.join(", ")}.</p>}
      <div className="pick-groups">
        {Object.entries(groups).filter(([, keys]) => keys.length).map(([name, keys]) => {
          const on = keys.filter((k) => !left.has(k)).length;
          return <label key={name}><input type="checkbox" checked={on === keys.length} ref={(el) => { if (el) el.indeterminate = on > 0 && on < keys.length; }} onChange={(e) => set(keys, e.target.checked)} />{COUNT[name]} <small>{on === keys.length ? on : `${on} of ${keys.length}`}</small></label>;
        })}
        <span role="status">{count} of {all.length} messages</span>
        <button type="button" onClick={() => onLeft(count ? new Set(all) : new Set())}>{count ? "Untick all" : "Tick all"}</button>
      </div>
      <ul className="pick-list" aria-label="Messages">
        {rows.map((r, i) => {
          const id = r.message.id, who = r.message.role === "user" ? "You" : "Reply", off = left.has(id);
          return (
            <li key={id} className={off ? "off" : ""}>
              <div className="pick-row">
                <input type="checkbox" aria-label={`${who}, message ${i + 1}`} checked={!off} onChange={(e) => set([id], e.target.checked)} />
                <b>{who}{r.other && <small>Other version</small>}</b>
                {r.plain || !r.items.length ? more(id, r.text, who) : <span className="pick-text">Only {r.items.length === 1 ? "a step" : "steps"}</span>}
              </div>
              {r.items.map((item) => (
                <div key={item.key} className={`pick-row step ${left.has(item.key) ? "off" : ""}`}>
                  <input type="checkbox" aria-label={`${item.name}, message ${i + 1}`} disabled={off} checked={!off && !left.has(item.key)} onChange={(e) => set([item.key], e.target.checked)} />
                  <b><Icon name={item.kind === "tool" ? "tools" : "bulb"} size={13} />{item.name}</b>
                  {more(item.key, item.text, item.name, item.short)}
                </div>
              ))}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

const NOTHING: ReadonlySet<string> = new Set();

/** Asks once for everything that was dropped, pasted or picked. */
export function ImportDialog({ files, onImport, onClose }: { files: ChatFile[]; onImport: (chats: FileChat[], postProcess: boolean) => void; onClose: () => void }) {
  const [post, setPost] = useState(true);
  const [left, setLeft] = useState<Record<number, ReadonlySet<string>>>({});
  const [titles, setTitles] = useState<Record<number, string>>({});
  const [at, setAt] = useState(0);
  const go = useRef<HTMLButtonElement>(null);
  useEffect(() => go.current?.focus(), []); // After the dialog has opened, which gives it to the first button.
  useEffect(() => setAt(files.length - 1), [files.length]);
  const titleOf = (i: number) => titles[i] ?? files[i].chat.chat?.title ?? "";
  const chats = files.map((f, i) => {
    const chat = without(f.chat, left[i] ?? NOTHING);
    // A title the user wrote is not replaced by one the model finds.
    return titles[i] !== undefined ? { ...chat, chat: { ...chat.chat, title: titles[i], unnamed: !titles[i].trim() } } : chat;
  }).filter((c) => c.messages.length);
  const many = files.length > 1, i = Math.min(at, files.length - 1);
  return (
    <Dialog wide title={many ? `Import ${files.length} chats` : `Import a chat from ${files[0].from}`} onClose={onClose} className="import-dialog">
      {many && <div className="pick-files" role="tablist" aria-label="Chats">{files.map((_, n) => <button key={n} type="button" role="tab" aria-selected={n === i} onClick={() => setAt(n)}>{titleOf(n) || "Untitled chat"}</button>)}</div>}
      <Picker key={i} file={files[i]} left={left[i] ?? NOTHING} title={titleOf(i)} onLeft={(next) => setLeft({ ...left, [i]: next })} onTitle={(title) => setTitles({ ...titles, [i]: title })} />
      <Switch label="Post process" hint="Your model writes a recap, short summaries of the thoughts and tool calls, and a title if there is none. This runs in the background after the import." checked={post} onChange={setPost} />
      <footer>
        <button type="button" onClick={onClose}>Cancel</button>
        <button type="button" ref={go} className="primary" disabled={!chats.length} onClick={() => { onClose(); onImport(chats, post); }}>{chats.length > 1 ? `Import ${chats.length} chats` : "Import"}</button>
      </footer>
    </Dialog>
  );
}
