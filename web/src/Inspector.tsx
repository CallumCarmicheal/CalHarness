import { useState, type ReactNode } from "react";
import type { IconName } from "./icons";
import { IconButton } from "./ui";

export const VIEWS = {
  session: { title: "Session", icon: "gauge" },
  chat: { title: "Chat settings", icon: "sliders" },
  appearance: { title: "Appearance", icon: "palette" },
  /** The settings window, moved here. The gear opens and closes it. */
  settings: { title: "Settings", icon: "gear" },
} satisfies Record<string, { title: string; icon: IconName }>;
export type View = keyof typeof VIEWS;

const [MIN, MAX] = [280, 900];

/** The right sidebar: one view at a time, chosen on the strip beside it. */
export function Inspector({ view, onClose, onPopOut, children }: { view: View; onClose: () => void; /** Back to a window of its own. */ onPopOut?: () => void; children: ReactNode }) {
  // The settings need more room than the others, so they remember their own width.
  const key = view === "settings" ? "inspector-settings" : "inspector";
  const [width, setWidth] = useState(() => Number(localStorage.getItem(key)) || (view === "settings" ? 460 : 350));
  const resize = (to: number) => {
    const next = Math.round(Math.min(MAX, Math.max(MIN, to)));
    setWidth(next);
    localStorage.setItem(key, String(next));
  };
  return (
    <aside className="inspector" aria-label={VIEWS[view].title} style={{ width }}>
      <div role="separator" aria-label="Sidebar width" aria-orientation="vertical" aria-valuemin={MIN} aria-valuemax={MAX} aria-valuenow={width} tabIndex={0}
        onPointerDown={(e) => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); }}
        onPointerMove={(e) => { if (e.currentTarget.hasPointerCapture(e.pointerId)) resize(e.currentTarget.parentElement!.getBoundingClientRect().right - e.clientX); }}
        onKeyDown={(e) => {
          const step = { ArrowLeft: 20, ArrowRight: -20 }[e.key];
          if (!step) return;
          e.preventDefault();
          resize(width + step);
        }} />
      <header><h2>{VIEWS[view].title}</h2>{onPopOut && <IconButton icon="popOut" label="Open in a large window" onClick={onPopOut} />}<IconButton icon="close" label="Close sidebar" onClick={onClose} /></header>
      {children}
    </aside>
  );
}

export function Rail({ view, visual, monitor, onView, onVisual, onSettings, onMonitor }: {
  view: View | "visual" | null; visual: boolean; onView: (view: View | null) => void; onVisual: () => void; onSettings: () => void;
  /** The monitor page is open. */ monitor: boolean; onMonitor: () => void;
}) {
  return (
    <div className="rail" role="toolbar" aria-label="Right sidebar" aria-orientation="vertical">
      {visual && <IconButton icon="panel" size={18} label="Visual reply" aria-pressed={view === "visual"} onClick={() => (view === "visual" ? onView(null) : onVisual())} />}
      {(Object.keys(VIEWS) as View[]).filter((id) => id !== "settings").map((id) => (
        <IconButton key={id} icon={VIEWS[id].icon} size={18} label={VIEWS[id].title} aria-pressed={!monitor && view === id} onClick={() => onView(view === id ? null : id)} />
      ))}
      <IconButton icon="pulse" size={18} label="Monitor" className="apart" aria-pressed={monitor} onClick={onMonitor} />
      <IconButton icon="gear" size={18} label="Settings" aria-pressed={!monitor && view === "settings"} onClick={onSettings} />
    </div>
  );
}
