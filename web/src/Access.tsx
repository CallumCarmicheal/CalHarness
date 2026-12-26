import { useContext, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { MenuContext } from "./ContextMenu";
import { Icon, type IconName } from "./icons";
import { IconButton } from "./ui";
import type { Chat, Mount, ServerList, Workspace } from "./types";

type Flag = "r" | "w" | "x";
export const FLAGS: Record<Flag, { name: string; icon: IconName; hint: string }> = {
  r: { name: "Read", icon: "eye", hint: "List folders, read files and search in them" },
  w: { name: "Write", icon: "edit", hint: "Create and change files without asking. You are still asked about deleting, and about files such as .env" },
  x: { name: "Execute", icon: "terminal", hint: "Run commands without asking. They can reach everything on this computer that you can, also outside this folder. You are still asked about risky ones, such as deleting" },
};
const EACH = Object.keys(FLAGS) as Flag[];

export const accessName = (access: string) => EACH.filter((f) => access.includes(f)).map((f) => FLAGS[f].name).join(", ") || "No access";
/** What a chat may do in a mount. It starts with the flags of the mount it is in, and with none in others. */
export const accessIn = (mount: Mount, chat: Chat | null, chosen: Record<string, string>, home: string | null) => (chat ? chat.access : chosen)[mount.id] ?? (mount.id === home ? mount.access : "");

/** Three switches of their own: none of them brings another one along. */
export function Flags({ value, label, onChange }: { value: string; label: string; onChange: (value: string) => void }) {
  return (
    <div className="flags" role="group" aria-label={label}>
      {EACH.map((f) => (
        <button key={f} type="button" aria-pressed={value.includes(f)} title={FLAGS[f].hint} onClick={() => onChange(EACH.filter((x) => value.includes(x) !== (x === f)).join(""))}>
          <Icon name={FLAGS[f].icon} size={14} />{FLAGS[f].name}
        </button>
      ))}
    </div>
  );
}

/** Beside the model below the message box: what this chat may do in the mounts of its workspace. */
export function AccessButton({ workspace, chat, home, chosen, onChange, onSettings }: {
  /** The mount the chat is in. */ home: string | null; workspace: Workspace | undefined; chat: Chat | null; /** For a chat that does not exist yet. */ chosen: Record<string, string>; onChange: (mount: string, access: string) => void; onSettings: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [tools, setTools] = useState<ServerList["servers"][number] | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    api<ServerList>("GET", "/servers").then((l) => setTools(l.servers.find((s) => s.id === "files") ?? null), () => {});
    const away = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  const mounts = workspace?.mounts ?? [];
  /** Folders that are no mounts and were opened to this chat. Their id is the path. */
  const own = Object.entries(chat ? chat.access : chosen).filter(([id]) => /[\\/]/.test(id));
  if (!mounts.length && !own.length) return null;
  const all = mounts.map((m) => accessIn(m, chat, chosen, home));
  const given = [...mounts.map((m, i) => ({ name: m.name, access: all[i] })), ...own.map(([path, access]) => ({ name: path, access }))].filter((m) => m.access);
  const words = !given.length ? "Asks for access" : given.every((m) => m.access === given[0].access) ? accessName(given[0].access) : "Mixed access";
  return (
    <div className="access" ref={ref} onKeyDown={(e) => { if (open && e.key === "Escape") { e.stopPropagation(); setOpen(false); ref.current?.querySelector("button")?.focus(); } }}>
      <button type="button" className="access-button" aria-expanded={open} aria-label={`Access to mounts: ${words}`}
        data-tip={given.length ? `What this chat may do\n${given.map((m) => `${m.name}: ${accessName(m.access)}`).join("\n")}` : "This chat has no access yet. The model asks you when it needs a folder."} onClick={() => setOpen(!open)}>
        <Icon name="disk" size={15} /><span>{words}</span>
        <i aria-hidden="true">{EACH.map((f) => <b key={f} className={given.some((m) => m.access.includes(f)) ? "on" : ""}>{f}</b>)}</i>
      </button>
      {open && (
        <section className="popover" role="dialog" aria-label="Access to mounts">
          <h3>What this chat may do</h3>
          <ul>
            {mounts.map((m, i) => (
              <li key={m.id}><strong title={m.path}><Icon name="disk" size={14} />{m.name}{m.id === home && <small>This chat's mount</small>}</strong>
                <Flags label={`Access to ${m.name}`} value={all[i]} onChange={(access) => onChange(m.id, access)} /></li>
            ))}
            {own.map(([path, access]) => (
              <li key={path}><strong title={path}><Icon name="folder" size={14} />{path.split(/[\\/]/).filter(Boolean).pop()}<small>Opened to this chat</small><IconButton icon="close" size={13} label={`Close ${path} again`} onClick={() => onChange(path, "")} /></strong>
                <Flags label={`Access to ${path}`} value={access} onChange={(next) => onChange(path, next)} /></li>
            ))}
          </ul>
          {tools && !tools.enabled && <p className="hint">The tools for files are off. <button type="button" className="link" onClick={() => void api("PATCH", "/servers/files", { enabled: true }).then(() => setTools({ ...tools, enabled: true }), () => {})}>Turn them on</button></p>}
          <p className="hint">What is off is asked for when the model needs it. <button type="button" className="link" onClick={() => { setOpen(false); onSettings(); }}>What new chats in a mount start with</button></p>
        </section>
      )}
    </div>
  );
}

/** Whether this chat asks the user about calls, or lets a judge look first. */
export function ApprovalButton({ value, onChange, onSettings }: { value: "ask" | "auto"; onChange: (value: "ask" | "auto") => void; onSettings: () => void }) {
  const openMenu = useContext(MenuContext);
  const auto = value === "auto";
  return (
    <button type="button" className={`access-button ${auto ? "auto" : ""}`} aria-haspopup="menu" aria-label={`Tool calls: ${auto ? "Auto-approve" : "Ask me"}`}
      data-tip={auto ? "Auto-approve\nCalls that would ask you run by themselves when they are clearly harmless and wanted" : "Ask me\nYou are asked about calls that are not allowed yet"}
      onClick={(e) => openMenu(e, [
        { heading: "Tool calls in this chat" },
        { label: "Ask me", checked: !auto, onSelect: () => onChange("ask") },
        { label: "Auto-approve what is safe", checked: auto, onSelect: () => onChange("auto") },
        "line",
        { label: "Settings of auto-approve", icon: "gear", onSelect: onSettings },
      ], "Tool calls")}>
      <Icon name={auto ? "shieldCheck" : "shield"} size={15} /><span>{auto ? "Auto" : "Ask"}</span>
    </button>
  );
}
