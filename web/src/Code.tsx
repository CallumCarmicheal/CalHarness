import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { languageName, useHighlight, type Node } from "./highlight";
import type { Plugin } from "./types";
import { CopyButton } from "./ui";

/** Where a code block stands, so a plugin can offer its buttons there. */
export type BlockPlace = {
  live: boolean;
  plugins: Plugin[];
  run?: (plugin: string, action: string, label: string, text: string) => Promise<boolean>;
};
export const PlaceContext = createContext<BlockPlace>({ live: false, plugins: [] });

export const draw = (nodes: Node[]): ReactNode[] => nodes.map((n, i) =>
  n.type === "text" ? n.value : <span key={i} className={n.properties?.className?.join(" ")}>{draw(n.children ?? [])}</span>);

export function Code({ code, label }: { code: string; label: string }) {
  const highlight = useHighlight();
  const { live, plugins, run } = useContext(PlaceContext);
  const [sending, setSending] = useState(false);
  const lower = label.toLowerCase();
  const plugin = plugins.find((p) => p.ready && p.blocks.some((b) => b.labels.some((l) => l.toLowerCase() === lower)));
  const block = plugin?.blocks.find((b) => b.labels.some((l) => l.toLowerCase() === lower));
  const shown = useMemo(() => (block ? null : highlight?.(code, lower, !live) ?? null), [highlight, code, lower, live, block]);
  return (
    <div className={`code-block ${block ? "claimed" : ""}`}>
      <div className="code-title">
        <span>{block?.title ?? (shown ? languageName(shown.language) : label ? languageName(label) : "Code")}</span>
        {plugin && run && block?.actions?.map((a) => (
          <button key={a.id} type="button" title={a.hint} disabled={live || sending} onClick={async () => {
            setSending(true);
            await run(plugin.id, a.id, label, code);
            setSending(false);
          }}>{a.label}</button>
        ))}
        <CopyButton label="Copy code" text={() => code} />
      </div>
      <pre tabIndex={0}><code>{shown ? draw(shown.nodes) : code}</code></pre>
    </div>
  );
}
