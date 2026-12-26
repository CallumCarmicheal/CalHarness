import { Fragment, useContext, useEffect, useMemo, useRef, useState } from "react";
import { nested } from "./ChatLinks";
import { MenuContext } from "./ContextMenu";
import { SearchResults } from "./SearchResults";
import type { Chat, Model } from "./types";
import { ChatCard, useChatCard } from "./ChatCard";
import { Icon } from "./icons";
import { IconButton } from "./ui";

/** The list is already in this order: pinned first, then by last use. */
function groupOf(chat: Chat): string {
  if (chat.temporary) return "Not saved";
  if (chat.pinned) return "Pinned";
  const midnight = new Date().setHours(0, 0, 0, 0);
  const days = Math.ceil((midnight - chat.updated_at) / 86_400_000);
  return days <= 0 ? "Today" : days === 1 ? "Yesterday" : days <= 7 ? "Last 7 days" : days <= 30 ? "Last 30 days" : "Older";
}

export function chatAge(at: number): string {
  const minutes = Math.floor((Date.now() - at) / 60_000);
  return minutes < 1 ? "now" : minutes < 60 ? `${minutes}m` : minutes < 1440 ? `${Math.floor(minutes / 60)}h` : minutes < 525_600 ? `${Math.floor(minutes / 1440)}d` : `${Math.floor(minutes / 525_600)}y`;
}

export function Sidebar({ chats, current, onOpen, onNew, onRename, onPin, onDelete, onImport, onHide, onKeep, onSettings, onRetitle, onExport, connection, onMonitor, grouped, models }: {
  models: Model[]; chats: Chat[]; current: string | null; onOpen: (id: string, messageId?: string) => void; onNew: () => void;
  onRename: (chat: Chat, title: string) => void; onPin: (chat: Chat) => void; onDelete: (chat: Chat) => void; onImport: (file: File) => void; grouped: boolean;
  /** Saves a temporary chat. */ onKeep: (chat: Chat) => void; onHide: () => void; onSettings: () => void; onRetitle: (chat: Chat) => void; onExport: (chat: Chat, kind: "md" | "json") => void; connection: { ok: boolean; text: string } | null; onMonitor: () => void;
}) {
  const [renaming, setRenaming] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const openMenu = useContext(MenuContext);
  const { card, cardOf, hideCard } = useChatCard();
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => tick((n) => n + 1), 60_000);
    return () => clearInterval(timer);
  }, []);
  const picker = useRef<HTMLInputElement>(null);
  const rows = useMemo(() => nested(chats, current), [chats, current]);
  const finish = (chat: Chat, value: string) => {
    setRenaming(null);
    if (value.trim() && value.trim() !== chat.title) onRename(chat, value.trim());
  };
  return (
    <nav className="sidebar" aria-label="Chats" onContextMenu={(e) => openMenu(e, [
      { label: "New chat", icon: "compose", onSelect: onNew },
      { label: "Import a chat", icon: "upload", onSelect: () => picker.current!.click() },
      { label: "Hide chats", icon: "sidebar", onSelect: onHide },
    ])}>
      <header>
        <IconButton icon="sidebar" size={18} label="Hide chats" onClick={onHide} />
        <IconButton icon="compose" size={18} label="New chat (Alt+N)" onClick={onNew} />
        <span />
        <IconButton icon="upload" label="Import a chat" onClick={() => picker.current!.click()} />
      </header>
      <div className="search"><Icon name="search" size={15} />
      <input type="search" aria-label="Search chats" placeholder="Search" value={query} onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setQuery(""); } }} /></div>
      {query.trim() ? <SearchResults query={query.trim()} onOpen={onOpen} /> : <ul>
        {rows.map(({ chat, inner }, i) => (
          <Fragment key={chat.id}>
          {grouped && !inner && groupOf(chat) !== (i ? groupOf(rows.slice(0, i).findLast((r) => !r.inner)!.chat) : null) && <li className="group-name">{groupOf(chat)}</li>}
          <li className={`${chat.id === current ? "current" : ""} ${inner ? "agent" : ""}`} {...cardOf(chat)} onContextMenu={(e) => { hideCard(); openMenu(e, [
            { label: "Open", icon: "chats", onSelect: () => onOpen(chat.id) },
            chat.temporary ? { label: "Keep this chat", icon: "save", onSelect: () => onKeep(chat) } : { label: chat.pinned ? "Unpin" : "Pin", icon: "pin", onSelect: () => onPin(chat) },
            "line",
            { label: "Rename", icon: "edit", onSelect: () => setRenaming(chat.id) },
            { label: "Regenerate smart title", icon: "retry", onSelect: () => onRetitle(chat) },
            "line",
            { label: "Export as Markdown", icon: "save", onSelect: () => onExport(chat, "md") },
            { label: "Export as JSON", icon: "save", onSelect: () => onExport(chat, "json") },
            "line",
            { label: "Delete", icon: "trash", danger: true, onSelect: () => onDelete(chat) },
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
                  aria-describedby={card?.id === chat.id ? "chat-card" : undefined} onClick={() => onOpen(chat.id)} onDoubleClick={() => setRenaming(chat.id)}>
                  {chat.running && <span className={chat.needs_answer ? "running-dot asks" : "spinner"} role="img"
                    aria-label={chat.needs_answer ? "Needs your answer" : "Replying"} />}
                  {inner && !chat.running && <Icon name="robot" size={14} />}
                  <span>{chat.title}</span>
                </button>
                <time dateTime={new Date(chat.updated_at).toISOString()}>{chatAge(chat.updated_at)}</time>
                {chat.temporary && <span className="pin-mark"><Icon name="ghost" size={14} /></span>}
                {chat.pinned && <span className="pin-mark"><Icon name="pin" size={13} /></span>}
                <span className="chat-tools">
                  {chat.temporary ? <IconButton icon="save" size={14} label={`Keep ${chat.title}`} onClick={() => onKeep(chat)} /> : <IconButton icon="pin" size={14} className={chat.pinned ? "pinned" : ""} aria-pressed={chat.pinned}
                    label={`${chat.pinned ? "Unpin" : "Pin"} ${chat.title}`} onClick={() => onPin(chat)} />}
                  <IconButton icon="edit" size={14} label={`Rename ${chat.title}`} onClick={() => setRenaming(chat.id)} />
                  <IconButton icon="trash" size={14} label={`Delete ${chat.title}`} onClick={() => onDelete(chat)} />
                </span>
              </>
            )}
          </li>
          </Fragment>
        ))}
      </ul>}
      {card && !renaming && chats.some((c) => c.id === card.id) && <ChatCard key={card.id} place={card} chat={chats.find((c) => c.id === card.id)!} models={models} />}
      <footer>
        <IconButton icon="gear" size={17} label="App settings" onClick={onSettings} />
        {connection && <button type="button" className="connection" title="Open the monitor" onClick={onMonitor}><i className={connection.ok ? "on" : ""} />{connection.text}</button>}
      </footer>
      <input ref={picker} type="file" accept=".json,application/json" hidden aria-label="Chat file to import"
        onChange={(e) => { if (e.target.files?.[0]) onImport(e.target.files[0]); e.target.value = ""; }} />
    </nav>
  );
}
