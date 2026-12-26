import { useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { nested } from "./ChatLinks";
import { MenuContext, type MenuItem } from "./ContextMenu";
import { SearchResults } from "./SearchResults";
import type { Chat, ChatFolder, Model, Mount, Workspace } from "./types";
import type { Where } from "./Workspaces";
import { ChatCard, PlaceCard, useChatCard } from "./ChatCard";
import { Icon } from "./icons";
import { IconButton } from "./ui";
import { atLeast, useMe } from "./Users";

/** The list is already in this order: pinned first, then by last use. */
function groupOf(chat: Chat): string {
  if (chat.temporary) return "Not saved";
  if (chat.pinned) return "Pinned";
  const midnight = new Date().setHours(0, 0, 0, 0);
  const days = Math.ceil((midnight - chat.updated_at) / 86_400_000);
  return days <= 0 ? "Today" : days === 1 ? "Yesterday" : days <= 7 ? "Last 7 days" : days <= 30 ? "Last 30 days" : "Older";
}

/** For the list by last use alone. The week starts on Monday. */
function usedOf(chat: Chat): string {
  if (chat.temporary) return "Not saved";
  const day = new Date();
  day.setHours(0, 0, 0, 0);
  if (chat.updated_at >= day.getTime()) return "Today";
  const month = new Date(day).setDate(1);
  day.setDate(day.getDate() - ((day.getDay() + 6) % 7));
  return chat.updated_at >= day.getTime() ? "This week" : chat.updated_at >= month ? "This month" : "Earlier";
}

export function chatAge(at: number): string {
  const minutes = Math.floor((Date.now() - at) / 60_000);
  return minutes < 1 ? "now" : minutes < 60 ? `${minutes}m` : minutes < 1440 ? `${Math.floor(minutes / 60)}h` : minutes < 525_600 ? `${Math.floor(minutes / 1440)}d` : `${Math.floor(minutes / 525_600)}y`;
}

export function Sidebar({ chats, current, onOpen, onNew, onRename, onPin, onDelete, onImport, onHide, onKeep, onSettings, onRetitle, onExport, connection, onMonitor, grouped, models, workspaces, workspace, places }: {
  workspaces: Workspace[]; workspace: Workspace | undefined;
  places: {
    choose: (workspace: string) => void; make: () => void; settings: () => void; /** To choose a folder of this computer. */ mount: () => void; explore: (mount: Mount) => void; copyPath: (mount: Mount) => void; renameMount: (mount: Mount) => void; unmount: (mount: Mount) => void; share: (kind: "workspace" | "folder" | "chat", id: string, name: string) => void; lock: () => void; /** Takes a chat out of its mount. */ unmountChat: (chat: Chat) => void; move: (chat: Chat, where: Where) => void; moveTo: (chat: Chat) => void; newChat: (where: Where) => void;
    addFolder: (where: Where) => void; rename: (folder: ChatFolder) => void; remove: (folder: ChatFolder) => void;
  };
  models: Model[]; chats: Chat[]; current: string | null; onOpen: (id: string, messageId?: string) => void; onNew: () => void;
  onRename: (chat: Chat, title: string) => void; onPin: (chat: Chat) => void; onDelete: (chat: Chat) => void; onImport: (file: File) => void; grouped: boolean;
  /** Saves a temporary chat. */ onKeep: (chat: Chat) => void; onHide: () => void; onSettings: () => void; onRetitle: (chat: Chat) => void; onExport: (chat: Chat, kind: "md" | "json") => void; connection: { ok: boolean; text: string } | null; onMonitor: () => void;
}) {
  const [renaming, setRenaming] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const openMenu = useContext(MenuContext);
  const me = useMe();
  const whole = atLeast(workspace?.level, "full") && !workspace?.locked, own = workspace?.level === "own" && !workspace.locked;
  const { card, cardOf, hideCard } = useChatCard();
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => tick((n) => n + 1), 60_000);
    return () => clearInterval(timer);
  }, []);
  const picker = useRef<HTMLInputElement>(null);
  const [closed, setClosed] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem("closed-places") ?? "[]"); } catch { return []; } });
  useEffect(() => localStorage.setItem("closed-places", JSON.stringify(closed)), [closed]);
  /** The place a chat is held over, and that chat. */
  const [over, setOver] = useState("");
  const [held, setHeld] = useState<Chat | null>(null);
  const [view, setView] = useState<"places" | "recent">(() => (localStorage.getItem("chat-list") === "recent" ? "recent" : "places"));
  useEffect(() => localStorage.setItem("chat-list", view), [view]);
  const here = useMemo(() => chats.filter((c) => c.workspace_id === workspace?.id || !workspaces.some((w) => w.id === c.workspace_id)), [chats, workspace?.id, workspaces]);
  const rows = useMemo(() => nested(here, current), [here, current]);
  /** The rows of a place: chats that name one that is gone are loose. */
  const at = useMemo(() => {
    const places = new Map<string, typeof rows>();
    let key = "";
    for (const row of rows) {
      if (!row.inner) key = [row.chat.folder_id, row.chat.mount_id].find((id) => workspace?.folders.some((f) => f.id === id) || workspace?.mounts.some((m) => m.id === id)) ?? "";
      places.set(key, [...(places.get(key) ?? []), row]);
    }
    return places;
  }, [rows, workspace]);
  const recent = useMemo(() => (view === "recent" ? nested([...here].sort((a, b) => Number(!!b.temporary) - Number(!!a.temporary) || b.updated_at - a.updated_at), current) : []), [here, current, view]);
  const finish = (chat: Chat, value: string) => {
    setRenaming(null);
    if (value.trim() && value.trim() !== chat.title) onRename(chat, value.trim());
  };
  const row = ({ chat, inner }: { chat: Chat; inner: boolean }, deep = 0, drop: object = {}) => (
          <li key={chat.id} className={`${chat.id === current ? "current" : ""} ${inner ? "agent" : ""} ${deep ? "in-place" : ""}`} style={deep ? { marginLeft: deep * 14 + (inner ? 16 : 0) } : undefined} {...cardOf(chat)} {...drop}
            draggable={!inner && atLeast(chat.level, "full") && view === "places" && renaming !== chat.id} onDragEnd={() => { setHeld(null); setOver(""); }} onDragStart={(e) => { hideCard(); setTimeout(() => setHeld(chat)); e.dataTransfer.setData("application/x-chat", chat.id); e.dataTransfer.effectAllowed = "move"; }} onContextMenu={(e) => { hideCard(); openMenu(e, [
            { label: "Open", icon: "chats", onSelect: () => onOpen(chat.id) },
            ...(!atLeast(chat.level, "full") ? [] : [chat.temporary ? { label: "Keep this chat", icon: "save" as const, onSelect: () => onKeep(chat) } : { label: chat.pinned ? "Unpin" : "Pin", icon: "pin" as const, onSelect: () => onPin(chat) },
            "line" as const,
            { label: "Rename", icon: "edit" as const, onSelect: () => setRenaming(chat.id) },
            { label: "Regenerate smart title", icon: "retry" as const, onSelect: () => onRetitle(chat) },
            { label: "Move to…", icon: "folder" as const, disabled: inner, onSelect: () => places.moveTo(chat) },
            ...(chat.mount_id && !inner ? [{ label: "Unmount", icon: "disk" as const, onSelect: () => places.unmountChat(chat) }] : [])]),
            ...(!me.alone && chat.level === "own" && !chat.temporary ? [{ label: "Share…", icon: "user" as const, onSelect: () => places.share("chat", chat.id, chat.title) }] : []),
            "line",
            { label: "Export as Markdown", icon: "save", onSelect: () => onExport(chat, "md") },
            { label: "Export as JSON", icon: "save", onSelect: () => onExport(chat, "json") },
            ...(atLeast(chat.level, "full") ? ["line" as const, { label: "Delete", icon: "trash" as const, danger: true, onSelect: () => onDelete(chat) }] : []),
          ]); }}>
            {renaming === chat.id ? (
              <input aria-label="Chat title" defaultValue={chat.title} autoFocus onFocus={(e) => e.target.select()}
                onBlur={(e) => finish(chat, e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") e.currentTarget.blur();
                  if (e.key === "Escape") { e.stopPropagation(); e.currentTarget.value = ""; e.currentTarget.blur(); }
                }} />
            ) : (
              <>
                <button type="button" className="chat-link" aria-current={chat.id === current ? "page" : undefined}
                  aria-describedby={card?.id === chat.id ? "chat-card" : undefined} onClick={() => onOpen(chat.id)} onDoubleClick={() => atLeast(chat.level, "full") && setRenaming(chat.id)}>
                  {chat.running && <span className={chat.needs_answer ? "running-dot asks" : "spinner"} role="img"
                    aria-label={chat.needs_answer ? "Needs your answer" : "Replying"} />}
                  {inner && !chat.running && <Icon name="robot" size={14} />}
                  <span>{chat.title}</span>
                </button>
                <time dateTime={new Date(chat.updated_at).toISOString()}>{chatAge(chat.updated_at)}</time>
                {chat.temporary && <span className="pin-mark"><Icon name="ghost" size={14} /></span>}
                {chat.pinned && <span className="pin-mark"><Icon name="pin" size={13} /></span>}
                {atLeast(chat.level, "full") && <span className="chat-tools">
                  {chat.temporary ? <IconButton icon="save" size={14} label={`Keep ${chat.title}`} onClick={() => onKeep(chat)} /> : <IconButton icon="pin" size={14} className={chat.pinned ? "pinned" : ""} aria-pressed={chat.pinned}
                    label={`${chat.pinned ? "Unpin" : "Pin"} ${chat.title}`} onClick={() => onPin(chat)} />}
                  <IconButton icon="edit" size={14} label={`Rename ${chat.title}`} onClick={() => setRenaming(chat.id)} />
                  <IconButton icon="trash" size={14} label={`Delete ${chat.title}`} onClick={() => onDelete(chat)} />
                </span>}
              </>
            )}
          </li>
  );
  /** Dragging only sorts a chat within its mount, or among those in none. What it can do in a folder never changes by a slip of the hand. */
  const takes = (where: Where) => !!held && (where.mount_id ?? null) === (workspace?.mounts.some((m) => m.id === held.mount_id) ? held.mount_id : null);
  const target = (key: string, where: Where) => ({
    onDragOver: (e: React.DragEvent) => { if (takes(where)) { e.preventDefault(); if (over !== key) setOver(key); } },
    onDragLeave: () => setOver(""),
    onDrop: (e: React.DragEvent) => {
      setOver("");
      const chat = chats.find((c) => c.id === e.dataTransfer.getData("application/x-chat"));
      if (chat && takes(where)) { e.preventDefault(); setHeld(null); if ((chat.folder_id ?? null) !== (where.folder_id ?? null)) places.move(chat, { workspace_id: workspace?.id, ...where }); }
    },
  });
  /** Of a place and all folders in it, without agents. */
  const countIn = (id: string): number => (at.get(id) ?? []).filter((r) => !r.inner).length
    + (workspace?.folders ?? []).filter((f) => (f.parent_id ?? f.mount_id) === id).reduce((n, f) => n + countIn(f.id), 0);
  const heading = (id: string, name: string, icon: "folder" | "disk", deep: number, where: Where, menu: MenuItem[], path?: string) => {
    const open = !closed.includes(id), may = icon === "disk" ? whole : atLeast(workspace?.folders.find((f) => f.id === id)?.level, "full");
    return (
      <li key={id} className={`place ${over === id ? "over" : ""} ${held && !takes(where) ? "closed-to" : ""}`} style={{ marginLeft: deep * 14 }} {...target(id, where)} {...cardOf({ id })} onContextMenu={(e) => { hideCard(); openMenu(e, [...(may ? [{ label: "New chat here", icon: "compose" as const, onSelect: () => places.newChat(where) }, { label: "New folder in it", icon: "folder" as const, onSelect: () => places.addFolder(where) }, "line" as const] : []), ...menu]); }}>
        <button type="button" className="chat-link" aria-expanded={open} aria-label={name} aria-describedby={card?.id === id ? "chat-card" : undefined} onClick={() => setClosed(open ? [...closed, id] : closed.filter((c) => c !== id))}>
          <Icon name={open ? "down" : "right"} size={12} /><Icon name={icon} size={15} /><span>{name}{path && <small><bdi>{path}</bdi></small>}</span></button>
        {!!countIn(id) && <span className="place-count">{countIn(id)}</span>}
        {may && <span className="chat-tools"><IconButton icon="plus" size={14} label={`New chat in ${name}`} onClick={() => places.newChat(where)} /></span>}
      </li>
    );
  };
  const folders = (mount: string | null, parent: string | null, deep: number): ReactNode[] => (workspace?.folders ?? []).filter((f) => f.mount_id === mount && f.parent_id === parent).sort((a, b) => a.name.localeCompare(b.name)).flatMap((f) => [
    heading(f.id, f.name, "folder", deep, { mount_id: mount, folder_id: f.id }, [
      ...(atLeast(f.level, "full") ? [{ label: "Rename", icon: "edit" as const, onSelect: () => places.rename(f) }, { label: "Remove the folder", icon: "trash" as const, danger: true, onSelect: () => places.remove(f) }] : []),
      ...(!me.alone && own ? [{ label: "Share…", icon: "user" as const, onSelect: () => places.share("folder", f.id, f.name) }] : [])]),
    ...(closed.includes(f.id) ? [] : [...folders(mount, f.id, deep + 1), ...(at.get(f.id) ?? []).map((r) => row(r, deep + 1, target(f.id, { mount_id: mount, folder_id: f.id })))]),
  ]);
  const mounted = (m: Mount) => (
    <li key={m.id} className={`mount-box ${held && !takes({ mount_id: m.id }) ? "closed-to" : ""}`}><ul aria-label={`Mount ${m.name}`}>
      {heading(m.id, m.name, "disk", 0, { mount_id: m.id }, [
        ...(me.computer ? [{ label: "Open in file explorer", icon: "popOut" as const, onSelect: () => places.explore(m) }] : []),
        { label: "Copy its path", icon: "copy", onSelect: () => places.copyPath(m) },
        ...(own && me.computer ? ["line" as const,
          { label: "Rename", icon: "edit" as const, onSelect: () => places.renameMount(m) },
          { label: "Access and settings", icon: "gear" as const, onSelect: places.settings },
          { label: "Take out of the workspace", icon: "trash" as const, danger: true, onSelect: () => places.unmount(m) }] : []),
      ], m.path)}
      {!closed.includes(m.id) && [...folders(m.id, null, 1), ...(at.get(m.id) ?? []).map((r) => row(r, 1, target(m.id, { mount_id: m.id })))]}
    </ul></li>
  );
  const loose = at.get("") ?? [], sorted = !!workspace && workspace.mounts.length + workspace.folders.length > 0;
  const looseName = (name: string, key: string) => <li key={key} className={`group-name ${over === key ? "over" : ""}`} {...(sorted ? target(key, {}) : {})}>{name}</li>;
  return (
    <nav className="sidebar" aria-label="Chats" onContextMenu={(e) => openMenu(e, [
      { label: "New chat", icon: "compose", onSelect: onNew },
      ...(whole ? [{ label: "New folder", icon: "folder" as const, onSelect: () => places.addFolder({}) }] : []),
      ...(own && me.computer ? [{ label: "Add a mount", icon: "disk" as const, onSelect: places.mount }] : []),
      { label: "Import a chat", icon: "upload", onSelect: () => picker.current!.click() },
      { label: "Hide chats", icon: "sidebar", onSelect: onHide },
    ])}>
      <header>
        <IconButton icon="sidebar" size={18} label="Hide chats" onClick={onHide} />
        <IconButton icon="compose" size={18} label="New chat (Alt+N)" onClick={onNew} />
        <span />
        <IconButton icon="upload" label="Import a chat" onClick={() => picker.current!.click()} />
      </header>
      {workspaces.length > 0 && (
        <button type="button" className="workspace-button" aria-haspopup="menu" title="Workspace" onClick={(e) => openMenu(e, [
          { heading: "Workspaces" },
          ...workspaces.map((w) => ({ label: w.owner ? `${w.name} · ${w.owner}` : w.name, icon: w.locked ? ("lock" as const) : undefined, checked: w.id === workspace?.id, onSelect: () => places.choose(w.id) })),
          "line",
          ...(whole ? [{ label: "New folder", icon: "folder" as const, onSelect: () => places.addFolder({}) }] : []),
          ...(own && me.computer ? [{ label: "Add a mount", icon: "disk" as const, onSelect: places.mount }] : []),
          ...(whole ? [{ label: "Mounts and settings", icon: "gear" as const, onSelect: places.settings }] : []),
          ...(own && !me.alone ? [{ label: "Share this workspace…", icon: "user" as const, onSelect: () => places.share("workspace", workspace.id, workspace.name) }] : []),
          ...(workspace?.has_password && !workspace.locked ? [{ label: "Lock it now", icon: "lock" as const, onSelect: places.lock }] : []),
          { label: "New workspace", icon: "plus", onSelect: places.make },
        ], "Workspaces")}><Icon name={workspace?.locked ? "lock" : "layers"} size={15} /><span>{workspace?.name}{workspace?.owner && <small>{workspace.owner}</small>}</span><Icon name="down" size={12} /></button>
      )}
      <div className="search"><Icon name="search" size={15} />
      <input type="search" aria-label="Search chats" placeholder="Search" value={query} onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setQuery(""); } }} /></div>
      {!query.trim() && <div className="slide" role="radiogroup" aria-label="How chats are listed" data-at={view}
        onKeyDown={(e) => { if (/^Arrow/.test(e.key)) { e.preventDefault(); setView(view === "places" ? "recent" : "places"); (e.currentTarget.querySelector('[aria-checked="false"]') as HTMLElement).focus(); } }}>
        {([["places", "layers", "Folders", "By mount and folder"], ["recent", "clock", "Recent", "All chats, last used first"]] as const).map(([id, icon, name, title]) =>
          <button key={id} type="button" role="radio" aria-checked={view === id} tabIndex={view === id ? 0 : -1} title={title} onClick={() => setView(id)}><Icon name={icon} size={14} />{name}</button>)}
      </div>}
      {query.trim() ? <SearchResults query={query.trim()} workspace={workspace?.id ?? ""} onOpen={onOpen} /> : view === "recent" ? <ul key="recent" aria-label="Recent chats">
        {recent.map((r, i) => {
          const name = usedOf(r.chat), last = i ? usedOf(recent.slice(0, i).findLast((x) => !x.inner)!.chat) : null;
          return [!r.inner && name !== last && <li key={name} className="group-name">{name}</li>, row(r)];
        })}
        {!recent.length && <li className="group-name">No chats yet</li>}
      </ul> : <ul key="places">
        {!!workspace?.mounts.length && <li className="group-name">Mounts{own && me.computer && <IconButton icon="plus" size={13} label="Add a mount" onClick={places.mount} />}</li>}
        {workspace?.mounts.map(mounted)}
        {workspace?.folders.some((f) => !f.mount_id && !f.parent_id) && <li className="group-name">Folders{whole && <IconButton icon="plus" size={13} label="New folder" onClick={() => places.addFolder({})} />}</li>}
        {folders(null, null, 0)}
        {sorted && (!grouped || !loose.length) && looseName("Other chats", "other")}
        {loose.map((r, i) => {
          const name = groupOf(r.chat);
          return [grouped && !r.inner && name !== (i ? groupOf(loose.slice(0, i).findLast((x) => !x.inner)!.chat) : null) && looseName(name, name), row(r, 0, sorted ? target("other", {}) : {})];
        })}
      </ul>}
      {card && !renaming && chats.some((c) => c.id === card.id) && <ChatCard key={card.id} place={card} chat={chats.find((c) => c.id === card.id)!} models={models} />}
      {card && workspace && (() => {
        const mount = workspace.mounts.find((m) => m.id === card.id), folder = workspace.folders.find((f) => f.id === card.id);
        return (mount || folder) && <PlaceCard key={card.id} place={card} mount={mount} folder={folder} chats={countIn(card.id)} />;
      })()}
      <footer>
        <IconButton icon="gear" size={17} label="App settings" onClick={onSettings} />
        {connection && <button type="button" className="connection" title={me.admin ? "Open the monitor" : undefined} disabled={!me.admin} onClick={onMonitor}><i className={connection.ok ? "on" : ""} />{connection.text}</button>}
      </footer>
      <input ref={picker} type="file" accept=".json,application/json" hidden aria-label="Chat file to import"
        onChange={(e) => { if (e.target.files?.[0]) onImport(e.target.files[0]); e.target.value = ""; }} />
    </nav>
  );
}
