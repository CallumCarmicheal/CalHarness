import { Icon } from "./icons";
import type { Extra } from "./types";
import { Picture } from "./ui";

/** What plugins made from this reply. */
export function Extras({ extras, onShare }: { extras: Extra[]; /** Missing in a copy. */ onShare?: (extra: string, shared: boolean) => void }) {
  return extras.map((e) => {
    const facts = [...(e.seconds ? [`${e.seconds} s`] : []), ...Object.entries(e.data ?? {}).map(([name, value]) => `${name} ${value}`)];
    const shared = e.shared !== false;
    return (
      <section key={e.id} className="extra" aria-label={e.title}>
        {e.status === "running" ? <p role="status"><span className="shimmer">{e.title}…</span></p>
          : (e.note || !e.images.length) && <p className={e.status === "error" ? "failed" : "hint"} role={e.status === "error" ? "alert" : undefined}>{e.note || "Finished."}</p>}
        {e.source && e.status === "done" && <p className="hint">{e.label}</p>}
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
