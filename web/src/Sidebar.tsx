import { Fragment, useRef, useState } from "react";
import { SearchResults } from "./SearchResults";
import type { Chat } from "./types";
import { Icon } from "./icons";
import { IconButton } from "./ui";

/** The list is already in this order: pinned first, then by last use. */
function groupOf(chat: Chat): string {
  if (chat.pinned) return "Pinned";
  const midnight = new Date().setHours(0, 0, 0, 0);
  const days = Math.ceil((midnight - chat.updated_at) / 86_400_000);
  return days <= 0 ? "Today" : days === 1 ? "Yesterday" : days <= 7 ? "Last 7 days" : days <= 30 ? "Last 30 days" : "Older";
}

export function Sidebar({ chats, current, onOpen, onNew, onRename, onPin, onDelete, onImport, grouped }: {
  chats: Chat[]; current: string | null; onOpen: (id: string, messageId?: string) => void; onNew: () => void;
  onRename: (chat: Chat, title: string) => void; onPin: (chat: Chat) => void; onDelete: (chat: Chat) => void; onImport: (file: File) => void; grouped: boolean;
}) {
  const [renaming, setRenaming] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const picker = useRef<HTMLInputElement>(null);
  const finish = (chat: Chat, value: string) => {
    setRenaming(null);
    if (value.trim() && value.trim() !== chat.title) onRename(chat, value.trim());
  };
  return (
    <nav className="sidebar" aria-label="Chats">
      <header>
        <h2>Chats</h2>
        <IconButton icon="upload" label="Import a chat" onClick={() => picker.current!.click()} />
        <IconButton icon="plus" label="New chat (Alt+N)" onClick={onNew} />
      </header>
      <input type="search" aria-label="Search chats" placeholder="Search" value={query} onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setQuery(""); } }} />
      {query.trim() ? <SearchResults query={query.trim()} onOpen={onOpen} /> : <ul>
        {chats.map((chat, i) => (
          <Fragment key={chat.id}>
          {grouped && groupOf(chat) !== (i ? groupOf(chats[i - 1]) : null) && <li className="group-name">{groupOf(chat)}</li>}
          <li className={chat.id === current ? "current" : ""}>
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
                  title={chat.title} onClick={() => onOpen(chat.id)} onDoubleClick={() => setRenaming(chat.id)}>
                  {chat.running && <span className={`running-dot ${chat.needs_answer ? "asks" : ""}`} role="img"
                    aria-label={chat.needs_answer ? "Needs your answer" : "Replying"} />}
                  <span>{chat.title}</span>
                </button>
                {chat.pinned && <span className="pin-mark"><Icon name="pin" size={13} /></span>}
                <span className="chat-tools">
                  <IconButton icon="pin" size={14} className={chat.pinned ? "pinned" : ""} aria-pressed={chat.pinned}
                    label={`${chat.pinned ? "Unpin" : "Pin"} ${chat.title}`} onClick={() => onPin(chat)} />
                  <IconButton icon="edit" size={14} label={`Rename ${chat.title}`} onClick={() => setRenaming(chat.id)} />
                  <IconButton icon="trash" size={14} label={`Delete ${chat.title}`} onClick={() => onDelete(chat)} />
                </span>
              </>
            )}
          </li>
          </Fragment>
        ))}
      </ul>}
      <input ref={picker} type="file" accept=".json,application/json" hidden aria-label="Chat file to import"
        onChange={(e) => { if (e.target.files?.[0]) onImport(e.target.files[0]); e.target.value = ""; }} />
    </nav>
  );
}
