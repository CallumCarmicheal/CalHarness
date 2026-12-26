import { useRef, useState } from "react";
import { SearchResults } from "./SearchResults";
import type { Chat } from "./types";
import { Icon } from "./icons";
import { IconButton } from "./ui";

export function Sidebar({ chats, current, onOpen, onNew, onRename, onPin, onDelete, onSettings, onTools, onImport }: {
  chats: Chat[]; current: string | null; onOpen: (id: string, messageId?: string) => void; onNew: () => void;
  onRename: (chat: Chat, title: string) => void; onPin: (chat: Chat) => void; onDelete: (chat: Chat) => void; onSettings: () => void; onTools: () => void; onImport: (file: File) => void;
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
      <button type="button" className="new-chat" title="New chat (Alt+N)" onClick={onNew}>New chat</button>
      <input type="search" aria-label="Search chats" placeholder="Search" value={query} onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setQuery(""); } }} />
      {query.trim() ? <SearchResults query={query.trim()} onOpen={onOpen} /> : <ul>
        {chats.map((chat) => (
          <li key={chat.id} className={chat.id === current ? "current" : ""}>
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
        ))}
      </ul>}
      <input ref={picker} type="file" accept=".json,application/json" hidden aria-label="Chat file to import"
        onChange={(e) => { if (e.target.files?.[0]) onImport(e.target.files[0]); e.target.value = ""; }} />
      <button type="button" className="settings-link" onClick={() => picker.current!.click()}>Import a chat</button>
      <button type="button" className="settings-link" onClick={onTools}>Tools</button>
      <button type="button" className="settings-link" onClick={onSettings}>Settings</button>
    </nav>
  );
}
