import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { ContextBreakdown, short } from "./ContextBreakdown";
import { Icon, type IconName } from "./icons";
import type { Chat, ChatSize, Message, Model, Server, ServerList } from "./types";
import { Switch } from "./ui";

function Row({ name, value }: { name: string; value: string | number | null | undefined }) {
  return value === null || value === undefined || value === "" ? null : <div className="fact"><dt>{name}</dt><dd>{value}</dd></div>;
}

const closed = () => (localStorage.getItem("session-closed") ?? "").split(",").filter(Boolean);

/** A heading with the one number that matters. The rest folds away, and stays that way. */
function Section({ id, icon, title, value, under, children }: { id: string; icon: IconName; title: string; value?: ReactNode; under?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(() => !closed().includes(id));
  return (
    <section className="facts">
      <button type="button" aria-expanded={open} onClick={() => {
        setOpen(!open);
        localStorage.setItem("session-closed", [...closed().filter((c) => c !== id), ...(open ? [id] : [])].join(","));
      }}>
        <Icon name={icon} size={15} /><strong>{title}</strong><Icon name={open ? "down" : "right"} size={12} /><span>{value}</span>
      </button>
      {under}
      {open && <div>{children}</div>}
    </section>
  );
}

/** Everything about the open chat at a glance, with its tools within reach. */
export function SessionView({ chat, path, model, size, onSave, onDetails, onTools }: {
  chat: Chat | null; path: Message[]; model?: Model; size: ChatSize | null;
  onSave: (changes: Partial<Chat>) => Promise<boolean>; onDetails: () => void; onTools: () => void;
}) {
  const [servers, setServers] = useState<Server[] | null>(null);
  const load = useCallback(() => { api<ServerList>("GET", "/servers").then((l) => setServers(l.servers.filter((s) => s.enabled)), () => {}); }, []);
  useEffect(() => {
    load();
    const timer = setInterval(() => !document.hidden && load(), 5000);
    return () => clearInterval(timer);
  }, [load]);
  const active = chat?.servers ?? (servers ?? []).filter((s) => s.by_default).map((s) => s.id);
  const written = path.reduce((n, m) => n + (m.role === "assistant" ? m.usage?.completion_tokens ?? 0 : 0), 0);
  const calls = path.reduce((n, m) => n + m.parts.filter((p) => p.type === "tool").length, 0);
  const last = size?.last;
  const used = size?.context_length ? (size.tokens / size.context_length) * 100 : null;
  return (
    <div className="page session">
      {!chat && <p className="hint">Send a message to see what fills the context.</p>}
      {chat && size && (
        <Section id="context" icon="ring" title="Context"
          value={used === null ? short(size.tokens) : `${used.toFixed(1)}% · ${short(size.tokens)} / ${short(size.context_length!)}`}
          under={used !== null && <i className="thin" style={{ "--done": `${Math.min(100, used)}%` } as React.CSSProperties} />}>
          <ContextBreakdown size={size} bare onDetails={onDetails} />
        </Section>
      )}
      <Section id="model" icon="box" title="Model" value={model?.context_length && short(model.context_length)}>
        <dl>
          <Row name="Name" value={model?.name ?? "Whichever is loaded"} />
          <Row name="Sees images" value={model?.vision == null ? null : model.vision ? "Yes" : "No"} />
        </dl>
      </Section>
      {chat && !!last?.completion_tokens && (
        <Section id="reply" icon="bolt" title="Last reply" value={last.tokens_per_second && `${last.tokens_per_second} tok/s`}>
          <dl>
            <Row name="Time to first token" value={last.time_to_first_token ? `${last.time_to_first_token.toFixed(1)} s` : null} />
            <Row name="Read" value={last.prompt_tokens && `${last.prompt_tokens.toLocaleString()} tokens`} />
            <Row name="Written" value={`${last.completion_tokens.toLocaleString()} tokens`} />
          </dl>
        </Section>
      )}
      {chat && (
        <Section id="chat" icon="chats" title="This chat" value={`${path.length} messages`}>
          <dl>
            <Row name="Tool calls" value={calls} />
            <Row name="Written in all replies" value={`${written.toLocaleString()} tokens`} />
          </dl>
        </Section>
      )}
      <Section id="tools" icon="tools" title="Tools" value={servers && `${servers.filter((s) => active.includes(s.id)).length}/${servers.length}`}>
        {servers?.map((s) => (
          <Switch key={s.id} label={s.title} checked={active.includes(s.id)} disabled={!chat}
            hint={s.status === "ready" ? undefined : "Not ready"}
            onChange={(on) => void onSave({ servers: on ? [...active, s.id] : active.filter((id) => id !== s.id) })} />
        ))}
        <button type="button" className="link" onClick={onTools}>Manage tools</button>
      </Section>
    </div>
  );
}
