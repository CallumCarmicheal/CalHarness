import { useState } from "react";
import type { Chat, Server } from "./types";
import { IconButton } from "./ui";

/** Which tools the open chat uses: a switch for each server, and one for each tool below it. */
export function ChatServers({ chat, servers, onSave }: { chat: Chat | null; servers: Server[]; onSave: (changes: Partial<Chat>) => void }) {
  const [open, setOpen] = useState<string[]>([]);
  const active = chat?.servers ?? servers.filter((s) => s.by_default).map((s) => s.id);
  const off = chat?.overrides.tools_off ?? {};
  const setOff = (server: string, names: string[]) => {
    const next = Object.fromEntries(Object.entries({ ...off, [server]: names }).filter(([, tools]) => tools.length));
    onSave({ overrides: { tools_off: Object.keys(next).length ? next : null } as Chat["overrides"] });
  };
  return (
    <div className="chat-servers">
      {servers.length > 1 && (
        <div className="bulk"><button type="button" className="link" disabled={!chat || active.length === servers.length} onClick={() => onSave({ servers: servers.map((s) => s.id) })}>All on</button>
          <button type="button" className="link" disabled={!chat || !active.length} onClick={() => onSave({ servers: [] })}>All off</button></div>
      )}
      {servers.map((s) => {
        const on = active.includes(s.id), shown = open.includes(s.id), usable = s.tools.filter((t) => t.policy !== "deny"), mine = off[s.id] ?? [];
        const used = usable.filter((t) => !mine.includes(t.name)).length;
        return (
          <div key={s.id} className="chat-server">
            <div className="line-row">
              <IconButton icon={shown ? "down" : "right"} size={12} label={`Tools of ${s.title}`} aria-expanded={shown} onClick={() => setOpen(shown ? open.filter((id) => id !== s.id) : [...open, s.id])} />
              <span>{s.title}<small>{s.status !== "ready" ? "Not ready" : on ? `${used === s.tools.length ? used : `${used} of ${s.tools.length}`} ${s.tools.length === 1 ? "tool" : "tools"}` : ""}</small></span>
              <input type="checkbox" role="switch" aria-label={s.title} checked={on} disabled={!chat} onChange={(e) => onSave({ servers: e.target.checked ? [...active, s.id] : active.filter((id) => id !== s.id) })} />
            </div>
            {shown && (
              <ul>
                {usable.length > 1 && <li className="bulk"><button type="button" className="link" disabled={!chat || !on || !mine.length} onClick={() => setOff(s.id, [])}>All on</button>
                  <button type="button" className="link" disabled={!chat || !on || !used} onClick={() => setOff(s.id, usable.map((t) => t.name))}>All off</button></li>}
                {s.tools.map((t) => (
                  <li key={t.name} className="line-row">
                    <span title={t.description}>{t.name}{t.policy === "deny" && <small>Off for every chat</small>}</span>
                    <input type="checkbox" role="switch" aria-label={`${t.name} in this chat`} disabled={!chat || !on || t.policy === "deny"} checked={t.policy !== "deny" && !mine.includes(t.name)}
                      onChange={(e) => setOff(s.id, e.target.checked ? mine.filter((n) => n !== t.name) : [...mine, t.name])} />
                  </li>
                ))}
                {!s.tools.length && <li><small>No tools yet.</small></li>}
              </ul>
            )}
          </div>
        );
      })}
    </div>
  );
}
