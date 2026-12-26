import { createContext, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { Code } from "./Code";
import { Input } from "./fields";
import { Icon } from "./icons";
import { Markdown } from "./Markdown";
import type { Attachment, Chat } from "./types";
import { IconButton, Menu, Picture, Switch, type ConfirmRequest } from "./ui";
import type { MenuItem } from "./ContextMenu";
import { ago } from "./unread";
import { fileData } from "./upload";

export type LibraryItem = {
  id: string; path: string; kind: "text" | "image"; about: string; origin: "attached" | "user" | "model"; chat_id: string | null; chat_title: string | null;
  created_at: number; updated_at: number; deleted_at: number | null; version: string; size: number; start: string; by: "user" | "model"; versions: number; url: string | null;
};
type Shown = LibraryItem & { text: string | null; history: { id: string; size: number; by: "user" | "model"; created_at: number }[] };
type Base = { path: string; about: string; listed: boolean };
type All = { items: LibraryItem[]; deleted: LibraryItem[]; folders: string[]; knowledge: Base[] };
type Hit = { id: string; places: number; lines: { line: number; hit: boolean; text: string }[] };

/** Opens an item in the Library, from anywhere in the page. */
export const LibraryContext = createContext<(id: string) => void>(() => {});
export const ATTACH = "calharness:attach";

const nameOf = (path: string) => path.split("/").pop()!;
const folderOf = (path: string) => path.split("/").slice(0, -1).join("/");
const below = (path: string, folder: string) => !folder || path.toLowerCase().startsWith(`${folder.toLowerCase()}/`);
const sizeOf = (i: { kind: string; size: number }) => (i.kind === "image" ? `${Math.ceil(i.size / 1024).toLocaleString()} KB` : `${i.size.toLocaleString()} character${i.size === 1 ? "" : "s"}`);
const plural = (n: number, what: string) => `${n.toLocaleString()} ${what}${n === 1 ? "" : "s"}`;

type Props = {
  /** The item that is open. */ open: string | null; onOpen: (id: string | null) => void;
  /** Changes when the model may have changed something. */ stamp: string;
  chat: Chat | null; onSaveChat: (changes: Partial<Chat>) => void;
  onError: (text: string) => void; onConfirm: (request: ConfirmRequest) => void; onChat: (id: string) => void;
};

export function LibraryView({ open, onOpen, stamp, chat, onSaveChat, onError, onConfirm, onChat }: Props) {
  const [all, setAll] = useState<All | null>(null);
  const [folder, setFolder] = useState("");
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<{ query: string; hits: Hit[]; more: boolean } | null>(null);
  const [gone, setGone] = useState(false);
  const [asking, setAsking] = useState<"folder" | "text" | null>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(0);
  const picker = useRef<HTMLInputElement>(null);
  const words = query.trim();

  const load = useCallback(() => api<All>("GET", "/library").then(setAll, (e: Error) => onError(e.message)), [onError]);
  useEffect(() => { void load(); }, [load, stamp]);
  useEffect(() => {
    window.addEventListener("focus", load);
    return () => window.removeEventListener("focus", load);
  }, [load]);
  useEffect(() => {
    if (!words) return setFound(null);
    let late = false;
    const timer = setTimeout(() => void api<{ found: Hit[]; more: boolean }>("GET", `/library/search?q=${encodeURIComponent(words)}`)
      .then((r) => { if (!late) setFound({ query: words, hits: r.found, more: r.more }); }, (e: Error) => onError(e.message)), 180);
    return () => { late = true; clearTimeout(timer); };
  }, [words, stamp, onError]);

  /** Does it, then shows how things are now. */
  const act = async (work: Promise<unknown>) => {
    try { await work; await load(); return true; } catch (e) { onError((e as Error).message); return false; }
  };
  const add = async (files: File[]) => {
    setBusy((n) => n + files.length);
    for (const file of files) {
      try { await api("POST", "/library", { name: file.name, folder, data: await fileData(file) }); } catch (e) { onError((e as Error).message); }
      setBusy((n) => n - 1);
    }
    void load();
  };
  const attach = (id: string) => void api<Attachment>("POST", `/library/${id}/attach`).then((part) => window.dispatchEvent(new CustomEvent(ATTACH, { detail: part })), (e: Error) => onError(e.message));
  const remove = (i: LibraryItem) => { void act(api("DELETE", `/library/${i.id}`)); if (open === i.id) onOpen(null); };
  const forGood = (what: string, body: object) => onConfirm({
    title: `Remove ${what} for good?`, text: "Its older versions go too. This cannot be undone. Messages it was attached to keep their own copy.", action: "Remove", run: () => void act(api("POST", "/library/remove", body)),
  });
  const removeFolder = (path: string) => {
    const count = all!.items.filter((i) => below(i.path, path)).length;
    const run = () => void act(api("DELETE", "/library/folders", { path }));
    if (!count) return run();
    onConfirm({ title: `Delete the folder ${nameOf(path)}?`, text: `It holds ${plural(count, "item")}. You can restore ${count === 1 ? "it" : "them"} under Deleted.`, action: "Delete", run });
  };

  const menuOf = (i: LibraryItem): MenuItem[] => [
    { label: "Attach to the message", icon: "clip", onSelect: () => attach(i.id) },
    { label: "Download", icon: "save", onSelect: () => download(i.id) },
    ...(i.chat_title !== null ? [{ label: `Go to its chat`, icon: "chats" as const, onSelect: () => onChat(i.chat_id!) }] : []),
    "line",
    { label: "Delete", icon: "trash", danger: true, onSelect: () => remove(i) },
  ];
  const drop = {
    onDragOver: (e: React.DragEvent) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); e.stopPropagation(); setOver(true); } },
    onDragLeave: () => setOver(false),
    onDrop: (e: React.DragEvent) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); e.stopPropagation(); setOver(false); void add([...e.dataTransfer.files]); } },
  };

  if (open) return <ItemPage key={open} id={open} stamp={stamp} onBack={() => onOpen(null)} onError={onError} onChange={() => void load()} onAttach={() => attach(open)} onChat={onChat} onDelete={remove} />;
  if (!all) return <div className="page"><p className="hint">Loading…</p></div>;

  if (gone) return (
    <div className="page library-page">
      <div className="library-bar">
        <button type="button" onClick={() => setGone(false)}><Icon name="left" size={14} />Back</button>
        {!!all.deleted.length && <>
          <button type="button" onClick={() => void act(api("POST", "/library/restore"))}>Restore all</button>
          <button type="button" className="danger" onClick={() => forGood(plural(all.deleted.length, "deleted item"), { all: true })}>Remove all for good</button>
        </>}
      </div>
      <p className="hint">{all.deleted.length ? "Deleted by you or by the model. The model cannot read these, but it can restore them." : "Nothing is deleted."}</p>
      <ul className="library-list" aria-label="Deleted items">
        {all.deleted.map((i) => (
          <li key={i.id}>
            <Row item={i} note={`Deleted ${ago(i.deleted_at!)}`} />
            <IconButton icon="undo" size={14} label={`Restore ${nameOf(i.path)}`} onClick={() => void act(api("POST", "/library/restore", { id: i.id }))} />
            <IconButton icon="trash" size={14} label={`Remove ${nameOf(i.path)} for good`} onClick={() => forGood(nameOf(i.path), { id: i.id })} />
          </li>
        ))}
      </ul>
    </div>
  );

  // A folder that is gone meanwhile leads back to the one above it.
  const here = !folder || all.folders.some((f) => f.toLowerCase() === folder.toLowerCase()) ? folder : "";
  const inside = all.folders.filter((f) => folderOf(f).toLowerCase() === here.toLowerCase());
  const items = words ? (found?.hits ?? []).flatMap((h) => { const i = all.items.find((x) => x.id === h.id); return i ? [{ i, h }] : []; })
    : all.items.filter((i) => folderOf(i.path).toLowerCase() === here.toLowerCase()).map((i) => ({ i, h: null }));
  const trail = here ? here.split("/") : [];
  const same = (path: string) => path.toLowerCase() === here.toLowerCase();
  const base = all.knowledge.find((b) => same(b.path)), above = !base && all.knowledge.find((b) => below(here, b.path));
  const mark = (changes: object) => void act(api("PUT", "/library/knowledge", { path: here, ...changes }));
  const off = chat?.overrides.knowledge_off ?? [];
  return (
    <div className={`page library-page ${over ? "over" : ""}`} {...drop}>
      <input type="search" aria-label="Search the Library" placeholder="Search names and contents" value={query} onChange={(e) => setQuery(e.target.value)} />
      <div className="library-bar">
        <button type="button" onClick={() => picker.current!.click()}><Icon name="upload" size={14} />Add files</button>
        <button type="button" onClick={() => setAsking("text")}><Icon name="plus" size={14} />Text</button>
        <button type="button" onClick={() => setAsking("folder")}><Icon name="folder" size={14} />Folder</button>
        <button type="button" className="link" onClick={() => setGone(true)}>Deleted{all.deleted.length ? ` (${all.deleted.length})` : ""}</button>
        <input ref={picker} type="file" multiple hidden aria-label="Files for the Library" onChange={(e) => { void add([...(e.target.files ?? [])]); e.target.value = ""; }} />
      </div>
      {asking && (
        <form className="library-new" onSubmit={(e) => {
          e.preventDefault();
          const name = String(new FormData(e.currentTarget).get("name") ?? "").trim(), path = [here, name].filter(Boolean).join("/");
          if (!name) return;
          setAsking(null);
          if (asking === "folder") void act(api("POST", "/library/folders", { path }));
          else void api<LibraryItem>("POST", "/library", { name: /\.\w+$/.test(name) ? name : `${name}.md`, folder: here, text: "" }).then((i) => { void load(); onOpen(i.id); }, (x: Error) => onError(x.message));
        }}>
          <input name="name" autoFocus aria-label={asking === "folder" ? "Name of the folder" : "Name of the text"} placeholder={asking === "folder" ? "Name of the folder" : "Name, such as notes.md"} onKeyDown={(e) => { if (e.key === "Escape") setAsking(null); }} />
          <button type="submit" className="primary">Make</button><button type="button" onClick={() => setAsking(null)}>Cancel</button>
        </form>
      )}
      {busy > 0 && <p className="hint" role="status">Adding {plural(busy, "file")}…</p>}
      {!words && !!trail.length && (
        <nav className="library-trail" aria-label="Folder">
          <button type="button" className="link" onClick={() => setFolder("")}>Library</button>
          {trail.map((name, n) => <span key={n}><Icon name="right" size={11} />{n === trail.length - 1 ? <b>{name}</b> : <button type="button" className="link" onClick={() => setFolder(trail.slice(0, n + 1).join("/"))}>{name}</button>}</span>)}
        </nav>
      )}
      {!words && !!here && (above ? <p className="hint">This is in the Knowledge Base {above.path}.</p> : (
        <section className={`knowledge ${base ? "on" : ""}`} aria-label="Knowledge Base">
          <Switch label="Knowledge Base" hint={base ? undefined : "The model can then search the texts in this folder, and looks here first."} checked={!!base} onChange={(on) => mark({ on })} />
          {base && <>
            <Input aria-label="What this Knowledge Base is about" placeholder="What it is about, so the model knows when to look here" value={base.about} maxLength={300} onSave={(about) => mark({ about })} />
            <Switch label="Always show the model the list of articles" hint="With their descriptions. Good for a few skills or guides. For many articles the search is enough." checked={base.listed} onChange={(listed) => mark({ listed })} />
            {chat && <Switch label="Use it in this chat" checked={!off.some(same)} onChange={(on) => {
              const next = on ? off.filter((p) => !same(p)) : [...off, base.path];
              onSaveChat({ overrides: { knowledge_off: next.length ? next : null } as Chat["overrides"] });
            }} />}
          </>}
        </section>
      ))}
      <ul className="library-list" aria-label={words ? "Found in the Library" : "Library"}>
        {!words && inside.map((path) => {
          const count = all.items.filter((i) => below(i.path, path)).length, marked = all.knowledge.some((b) => b.path.toLowerCase() === path.toLowerCase());
          return (
            <li key={path} className="folder">
              <button type="button" className="library-row" onClick={() => setFolder(path)}><Icon name={marked ? "book" : "folder"} size={18} /><span><b>{nameOf(path)}</b><small>{count ? plural(count, "item") : "Empty"}{marked && " · Knowledge Base"}</small></span></button>
              <Menu icon="more" size={15} label={`More for the folder ${nameOf(path)}`} items={[{ label: "Delete", icon: "trash", danger: true, onSelect: () => removeFolder(path) }]} />
            </li>
          );
        })}
        {items.map(({ i, h }) => (
          <li key={i.id}>
            <Row item={i} onOpen={() => onOpen(i.id)} note={h ? folderOf(i.path) : undefined}>
              {h?.lines.map((l) => <small key={l.line} className="library-hit"><i>{l.line}</i>{l.hit ? <Marked text={l.text} words={found!.query} /> : l.text}</small>)}
            </Row>
            <Menu icon="more" size={15} label={`More for ${nameOf(i.path)}`} items={menuOf(i)} />
          </li>
        ))}
      </ul>
      {words ? found && !items.length && <p className="hint">Nothing in the Library has “{words}”.</p>
        : !items.length && !inside.length && <p className="hint">{here ? "This folder is empty." : "Files you attach and texts the model writes are kept here. Drop files here to add some."}</p>}
      {words && found?.more && <p className="hint">There may be more. Type more to narrow it down.</p>}
    </div>
  );
}

function Marked({ text, words }: { text: string; words: string }) {
  const at = text.toLowerCase().indexOf(words.toLowerCase());
  return at < 0 ? <>{text}</> : <>{text.slice(0, at)}<mark>{text.slice(at, at + words.length)}</mark>{text.slice(at + words.length)}</>;
}

const download = (id: string, version?: string) => {
  const a = document.createElement("a");
  a.href = `/api/library/${id}/file${version ? `?version=${version}` : ""}`;
  a.download = "";
  a.click();
};

function Row({ item, note, onOpen, children }: { item: LibraryItem; note?: string; onOpen?: () => void; children?: ReactNode }) {
  const text = item.about || item.start;
  const inner = (
    <>
      {item.url ? <img src={item.url} alt="" loading="lazy" /> : <Icon name="text" size={18} />}
      <span>
        <b>{nameOf(item.path)}</b>
        {children || (text && <small className="library-about">{text}</small>)}
        <small>{[note, sizeOf(item), item.origin === "attached" && item.versions === 1 ? "Attached" : `${item.by === "model" ? "Model" : "You"}`, ago(item.updated_at)].filter(Boolean).join(" · ")}</small>
      </span>
    </>
  );
  return onOpen ? <button type="button" className="library-row" title={item.path} onClick={onOpen}>{inner}</button> : <div className="library-row" title={item.path}>{inner}</div>;
}

/** One item, to read and change. */
function ItemPage({ id, stamp, onBack, onError, onChange, onAttach, onChat, onDelete }: {
  id: string; stamp: string; onBack: () => void; onError: (text: string) => void; onChange: () => void; onAttach: () => void; onChat: (id: string) => void; onDelete: (item: LibraryItem) => void;
}) {
  const [item, setItem] = useState<Shown | null>(null);
  const [missing, setMissing] = useState("");
  const [version, setVersion] = useState("");
  const [draft, setDraft] = useState<string | null>(null);
  const path = `/library/${id}`;
  useEffect(() => {
    let late = false;
    void api<Shown>("GET", `${path}${version ? `?version=${version}` : ""}`).then((i) => { if (!late) { setItem(i); setMissing(""); } }, (e: Error) => { if (!late) setMissing(e.message); });
    return () => { late = true; };
  }, [path, version, stamp]);
  const change = (changes: object) => api<Shown>("PATCH", path, changes).then((i) => { setItem(i); setVersion(""); onChange(); return true; }, (e: Error) => { onError(e.message); return false; });

  if (!item) return <div className="page library-page"><div className="library-bar"><button type="button" onClick={onBack}><Icon name="left" size={14} />Library</button></div><p className="hint">{missing || "Loading…"}</p></div>;
  const old = !!version && version !== item.version, dead = !!item.deleted_at;
  const ending = item.path.includes(".") ? item.path.split(".").pop()!.toLowerCase() : "";
  return (
    <div className="page library-page">
      <div className="library-bar">
        <button type="button" onClick={onBack}><Icon name="left" size={14} />Library</button>
        <span className="library-tools">
          {!dead && <IconButton icon="clip" size={15} label="Attach to the message" onClick={onAttach} />}
          <IconButton icon="save" size={15} label="Download" onClick={() => download(id, version)} />
          {item.chat_title !== null && <IconButton icon="chats" size={15} label={`Go to its chat: ${item.chat_title}`} onClick={() => onChat(item.chat_id!)} />}
          {!dead && <IconButton icon="trash" size={15} label="Delete" onClick={() => onDelete(item)} />}
        </span>
      </div>
      {dead && <div className="banner" role="status">This is deleted. <button type="button" onClick={() => void api("POST", "/library/restore", { id }).then(() => change({}), (e: Error) => onError(e.message))}>Restore</button></div>}
      <div className="library-names">
        <Input key={item.path} aria-label="Name, with its folders" title="Folders are part of the name, such as notes/plan.md" value={item.path} disabled={dead} onSave={(to) => void change({ path: to }).then((ok) => { if (!ok) setItem({ ...item }); })} />
        <Input aria-label="What it is" placeholder="One sentence about it, for you and the model" value={item.about} maxLength={300} disabled={dead} onSave={(about) => void change({ about })} />
      </div>
      <p className="hint library-facts">
        {sizeOf(old ? { kind: "text", size: item.history.find((v) => v.id === version)!.size } : item)}
        {item.history.length > 1 ? (
          <select aria-label="Version" value={version || item.version} disabled={draft !== null} onChange={(e) => setVersion(e.target.value === item.version ? "" : e.target.value)}>
            {item.history.map((v, n) => <option key={v.id} value={v.id}>{n ? `Version ${item.history.length - n}` : "Newest version"}, {v.by === "model" ? "by the model" : "by you"}, {ago(v.created_at)}</option>)}
          </select>
        ) : <> · {item.origin === "attached" ? "attached" : item.by === "model" ? "by the model" : "by you"} {ago(item.created_at)}</>}
      </p>
      {old && <div className="banner" role="status">This is an older version. <button type="button" disabled={dead} onClick={() => void change({ version })}>Use it again</button></div>}
      {item.url && <Picture src={item.url} alt={nameOf(item.path)} />}
      {item.text !== null && (draft !== null ? (
        <div className="library-edit">
          <textarea aria-label="Text" className={["md", "txt", ""].includes(ending) ? "" : "code"} autoFocus value={draft} onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void change({ text: draft }).then((ok) => ok && setDraft(null)); } }} />
          <div className="editor-buttons">
            <button type="button" className="primary" onClick={() => void change({ text: draft }).then((ok) => ok && setDraft(null))}>Save <kbd>Ctrl + Enter</kbd></button>
            <button type="button" onClick={() => setDraft(null)}>Cancel</button>
          </div>
        </div>
      ) : (
        <>
          {!old && !dead && <div className="library-bar"><button type="button" onClick={() => setDraft(item.text)}><Icon name="edit" size={14} />Edit</button></div>}
          {!item.text ? <p className="hint">It is empty.</p> : ending === "md" ? <div className="library-text"><Markdown text={item.text} /></div>
            : ["txt", ""].includes(ending) ? <pre className="library-text plain" tabIndex={0}>{item.text}</pre> : <Code code={item.text} label={ending} />}
        </>
      ))}
    </div>
  );
}

/** A file the model wrote, below the steps of its reply. */
export function WroteItem({ item, onOpen }: { item: { id: string; path: string }; onOpen: (id: string) => void }) {
  return <button type="button" className="wrote-item" title={`Open ${item.path} in the Library`} onClick={() => onOpen(item.id)}><Icon name="text" size={16} /><span><b>{nameOf(item.path)}</b><small>{folderOf(item.path) || "Library"}</small></span></button>;
}
