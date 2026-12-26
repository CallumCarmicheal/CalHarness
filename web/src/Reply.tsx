import { lazy, memo, Suspense, useMemo } from "react";
import { PlaceContext } from "./Code";
import { Markdown } from "./Markdown";
import type { MessageActions } from "./MessageView";
import { splitReply } from "./segments";
import type { Message, Plugin } from "./types";

// OpenUI is most of the app's code, so it is loaded when the first block appears.
const OpenUIBlock = lazy(() => import("./OpenUIBlock"));

/** One text part of a reply: markdown with OpenUI blocks in between. */
export const Reply = memo(function Reply({ message, index, text, actions, panel, plugins }: {
  message: Message; index: number; text: string; actions: MessageActions; panel: string | null; plugins: Plugin[];
}) {
  const segments = useMemo(() => splitReply(text), [text]);
  const live = message.status === "streaming";
  const place = useMemo(() => ({
    live, plugins, run: (plugin: string, action: string, label: string, code: string) => actions.plugin(message.id, { plugin, action, label, text: code }),
  }), [live, plugins, actions, message.id]);
  return <PlaceContext.Provider value={place}>{segments.map((s, i) => s.kind === "markdown"
    ? <Markdown key={i} text={s.text} />
    : panel === `${index}.${i}` ? (
      <p key={i} className="hint">Shown in the side panel. <button type="button" onClick={() => actions.openPanel(null)}>Bring it back</button></p>
    ) : (
      <Suspense key={i} fallback={<div className="waiting">Loading the view…</div>}>
        <OpenUIBlock message={message} id={`${index}.${i}`} code={s.text} closed={s.closed} actions={actions} />
      </Suspense>
    ))}</PlaceContext.Provider>;
});
