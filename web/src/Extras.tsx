import type { Extra } from "./types";
import { Picture } from "./ui";

/** What plugins made from this reply. */
export function Extras({ extras }: { extras: Extra[] }) {
  return extras.map((e) => (
    <section key={e.id} className="extra" aria-label={e.title}>
      {e.status === "running" ? <p role="status"><span className="shimmer">{e.title}…</span></p>
        : (e.note || !e.images.length) && <p className={e.status === "error" ? "failed" : "hint"} role={e.status === "error" ? "alert" : undefined}>{e.note || "Finished."}</p>}
      {e.images.length > 0 && <div className="tool-images">{e.images.map((url) => <Picture key={url} src={url} alt={`Made from ${e.label}`} />)}</div>}
    </section>
  ));
}
