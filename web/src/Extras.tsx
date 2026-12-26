import { createContext, useContext, useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import type { Extra, Message } from "./types";
import { Picture } from "./ui";

type Share = (extra: string, shared: boolean) => void;
type Progress = { /** From 0 to 1. */ share?: number; note?: string; picture?: string };

/** A component that shows what it started says so here, so that it is not below the reply too. */
export const ClaimContext = createContext<((source: string) => () => void) | null>(null);
export const claimOf = (e: { plugin: string; source?: string }) => (e.source ? `${e.plugin}\n${e.source}` : "");

/** How far something is. Asked for only while it is looked at, and kept nowhere. */
function useProgress(message: string, extra: string): Progress | null {
  const [now, setNow] = useState<Progress | null>(null);
  useEffect(() => {
    let timer = 0, here = true;
    const ask = async () => {
      if (!document.hidden) {
        const all = await api<Record<string, Progress>>("GET", `/messages/${message}/progress`).catch(() => null);
        if (here && all?.[extra]) setNow(all[extra]);
      }
      if (here) timer = window.setTimeout(() => void ask(), 1000);
    };
    void ask();
    return () => { here = false; clearTimeout(timer); };
  }, [message, extra]);
  return now;
}

export function Running({ message, extra }: { message: string; extra: Extra }) {
  const now = useProgress(message, extra.id);
  const [stopping, setStopping] = useState(false), [problem, setProblem] = useState("");
  const stop = () => { setStopping(true); api("POST", `/messages/${message}/extras/${extra.id}/stop`).then(() => setProblem(""), (e: Error) => { setStopping(false); setProblem(e.message); }); };
  const share = typeof now?.share === "number" ? Math.min(1, Math.max(0, now.share)) : null;
  return (
    <div className="making">
      {now?.picture?.startsWith("data:image/") && <img src={now.picture} alt="How it looks so far" />}
      <p role="status"><span className="shimmer">{extra.title}…</span>{now?.note && <small>{now.note}</small>}{share !== null && <small>{Math.round(share * 100)}%</small>}<button type="button" className="link" disabled={stopping} onClick={stop}>{stopping ? "Stopping…" : "Stop"}</button></p>
      {problem && <p className="failed" role="alert">{problem}</p>}
      {share !== null && <progress value={share} aria-label={extra.title} />}
    </div>
  );
}

/** What plugins made from this reply. */
export function Extras({ message, extras, titled = true, onShare }: { message: string; extras: Extra[]; /** Say what each belongs to. */ titled?: boolean; /** Missing in a copy. */ onShare?: Share }) {
  return extras.map((e) => {
    const facts = [...(e.seconds ? [`${e.seconds} s`] : []), ...Object.entries(e.data ?? {}).map(([name, value]) => `${name} ${value}`)];
    const shared = e.shared !== false;
    return (
      <section key={e.id} className="extra" aria-label={e.title}>
        {e.status === "running" ? <Running message={message} extra={e} />
          : (e.note || !e.images.length) && <p className={e.status === "error" && !e.stopped ? "failed" : "hint"} role={e.status === "error" ? (e.stopped ? "status" : "alert") : undefined}>{e.note || "Finished."}</p>}
        {titled && e.source && e.status === "done" && <p className="hint">{e.label}</p>}
        {e.images.length > 0 && <div className="tool-images">{e.images.map((url) => <Picture key={url} src={url} alt={`Made from ${e.label}`} />)}</div>}
        {e.status === "done" && (facts.length > 0 || (onShare && e.images.length > 0)) && (
          <div className="made">
            <span>{facts.join(" · ")}</span>
            {onShare && <button type="button" className="link" aria-pressed={shared} title={shared ? "The model gets this with your messages." : "Only you see this. The model gets it with your next message once you show it."} onClick={() => onShare(e.id, !shared)}>
              <Icon name="eye" size={14} />{shared ? "Hide from the model" : "Show to the model"}
            </button>}
          </div>
        )}
      </section>
    );
  });
}

/** The same for one component of a plugin, at its own place. */
export function Results({ message, plugin, source, onShare }: { message: Message; plugin: string; source: string; onShare: Share }) {
  const claim = useContext(ClaimContext);
  useEffect(() => claim?.(claimOf({ plugin, source })), [claim, plugin, source]);
  const mine = (message.extras ?? []).filter((e) => e.plugin === plugin && e.source === source);
  return mine.length ? <Extras message={message.id} extras={mine} titled={false} onShare={message.chat_id ? onShare : undefined} /> : null;
}
