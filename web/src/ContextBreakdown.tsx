import type { ChatSize } from "./types";

const TONES = ["var(--accent)", "var(--f)", "var(--n)", "var(--t)", "var(--s)", "var(--k)"];
/** Each group keeps its colour, whichever others are there. */
const NAMES = ["Your messages", "Replies", "Tool calls and results", "Tools", "Files", "Images", "Visual instructions", "Your system prompt", "App instructions", "Plugins", "Notes from tool servers", "Draft"];
export const tone = (name: string) => {
  const at = Math.max(0, NAMES.indexOf(name));
  return at < TONES.length ? TONES[at] : `color-mix(in oklab, ${TONES[at - TONES.length]} 55%, var(--bg))`;
};
export const short = (n: number) => (n < 1000 ? `${n}` : `${(n / 1000).toFixed(n < 100_000 ? 1 : 0)}K`);
const percent = (n: number, of: number) => `${((n / of) * 100).toFixed(1)}%`;

/** What fills the context, as one bar and a list. */
export function ContextBreakdown({ size, draft = 0, bare, onDetails }: { size: ChatSize; draft?: number; /** Without the first line and bar, where they are already shown. */ bare?: boolean; onDetails?: () => void }) {
  const used = size.tokens + draft;
  const length = size.context_length;
  const groups = [...size.groups, ...(draft ? [{ name: "Draft", tokens: draft }] : [])];
  const room = length && size.room ? length - size.room : 0;
  const whole = Math.max(length ?? used, used, 1);
  return (
    <div className="breakdown">
      {!bare && <><p><strong className={length && used > (size.room ?? length) * 0.85 ? "failed" : ""}>{length ? `${percent(used, length)} used` : "In use"}</strong>
        <span>{short(used)}{length ? ` / ${short(length)}` : ""}</span></p>
      <div className="stack" aria-hidden="true">
        {groups.map((g) => <i key={g.name} style={{ flexGrow: g.tokens / whole, background: tone(g.name) }} />)}
        {length && <i className="free" style={{ flexGrow: Math.max(0, length - used - room) / whole }} />}
        {room > 0 && <i className="kept" style={{ flexGrow: room / whole }} />}
      </div></>}
      <ul>
        {groups.map((g) => <li key={g.name}><i style={{ background: tone(g.name) }} />{g.name}<span>{short(g.tokens)}</span><b>{percent(g.tokens, whole)}</b></li>)}
        {room > 0 && <li><i className="kept" />Kept for the reply<span>{short(room)}</span><b>{percent(room, whole)}</b></li>}
        {length && <li><i className="free" />Free<span>{short(Math.max(0, length - used - room))}</span><b>{percent(Math.max(0, length - used - room), whole)}</b></li>}
      </ul>
      {size.left_out > 0 && <p className="hint">The first {size.left_out} messages no longer fit and are left out. They stay in the chat.</p>}
      <p className="hint">Estimated, and corrected by LM Studio's last count.</p>
      {onDetails && <button type="button" onClick={onDetails}>What the model sees</button>}
    </div>
  );
}
