import { useMe } from "./Users";
import { useState, type ReactNode } from "react";
import { Icon, type IconName } from "./icons";
import { SectionNav } from "./SectionNav";
import { IconButton, Menu, useMedia } from "./ui";

export const VIEWS = {
    session: { title: "Session", icon: "gauge" },
    chat: { title: "Chat settings", icon: "sliders" },
    notes: { title: "Compaction", icon: "layers" },
    library: { title: "Library", icon: "library" },
    made: { title: "Generated", icon: "picture" },
    tasks: { title: "Tasks", icon: "tasks" },
    /** Its button stands first, and only in a chat that has some. */
    agents: { title: "Sub-agents", icon: "robot" },
    appearance: { title: "Appearance", icon: "palette" },
    queue: { title: "Queue", icon: "queue" },
    aside: { title: "On the side", icon: "aside" },
    /** Only in a fork that is being rewritten. */
    rewrite: { title: "Fork with edits", icon: "edit" },
    /** The settings window, moved here. The gear opens and closes it. */
    settings: { title: "Settings", icon: "gear" }
} satisfies Record<string, { title: string; icon: IconName }>;

export type View = keyof typeof VIEWS;

const [MIN, MAX] = [280, 900];

/** The right sidebar: one view at a time, chosen on the strip beside it. */
export function Inspector({
    view,
    motion,
    onClose,
    onPopOut,
    children
}: {
    view: View;
    motion: boolean;
    onClose: () => void;
    /** Back to a window of its own. */
    onPopOut?: () => void;
    children: ReactNode;
}) {
    // The settings need more room than the others, so they remember their own width.
    const key =
        view === "settings" || view === "library" || view === "made" || view === "rewrite"
            ? `inspector-${view}`
            : "inspector";

    const [width, setWidth] = useState(
        () =>
            Number(localStorage.getItem(key)) ||
            ({ settings: 460, library: 480, made: 480, rewrite: 480 } as Partial<Record<View, number>>)[view] ||
            350
    );

    const resize = (to: number) => {
        const next = Math.round(Math.min(MAX, Math.max(MIN, to)));

        setWidth(next);
        localStorage.setItem(key, String(next));
    };

    return (
        <aside className="inspector" aria-label={VIEWS[view].title} style={{ width }}>
            <div
                role="separator"
                aria-label="Sidebar width"
                aria-orientation="vertical"
                aria-valuemin={MIN}
                aria-valuemax={MAX}
                aria-valuenow={width}
                tabIndex={0}
                onPointerDown={(e) => {
                    e.preventDefault();
                    e.currentTarget.setPointerCapture(e.pointerId);
                }}
                onPointerMove={(e) => {
                    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
                        resize(e.currentTarget.parentElement!.getBoundingClientRect().right - e.clientX);
                    }
                }}
                onKeyDown={(e) => {
                    const step = { ArrowLeft: 20, ArrowRight: -20 }[e.key];

                    if (!step) {
                        return;
                    }

                    e.preventDefault();
                    resize(width + step);
                }}
            />
            <header>
                <h2>{VIEWS[view].title}</h2>
                {onPopOut && <IconButton icon="popOut" label="Open in a large window" onClick={onPopOut} />}
                <IconButton icon="close" label="Close sidebar" onClick={onClose} />
            </header>
            {view !== "settings" && <SectionNav key={view} motion={motion} />}
            {children}
        </aside>
    );
}

export function Rail({
    agents,
    rewriting,
    view,
    visual,
    monitor,
    queued,
    aside,
    notes,
    made,
    work,
    onView,
    onVisual,
    onSettings,
    onMonitor,
    onPalette
}: {
    view: View | "visual" | null;
    visual: boolean;
    onView: (view: View | null) => void;
    onVisual: () => void;
    onSettings: () => void;
    /** The sub-agents of this chat, if it has any. The last ones are shown while the mouse is over the button. */
    agents: {
        count: number;
        busy: boolean;
        onHover: (over: boolean) => void;
    } | null;
    /** There are notes, or they are being written. */
    notes: "none" | "there" | "writing";
    /** A plugin makes things, and is at it in this chat. */
    made: "none" | "there" | "working";
    /** What goes on in the background. */
    work: { working: number; failed: number };
    /** How many messages wait. Without any, the queue has no button. */
    queued: number;
    /** This chat is a fork that is being rewritten. */
    rewriting: boolean;
    /** A question on the side is open. */
    aside: boolean;
    /** The monitor page is open. */
    monitor: boolean;
    onMonitor: () => void;
    onPalette: () => void;
}) {
    const { admin } = useMe();

    const views = (Object.keys(VIEWS) as View[]).filter(
        (id) =>
            id !== "settings" &&
            id !== "agents" &&
            (id !== "notes" || notes !== "none" || view === "notes") &&
            (id !== "queue" || queued > 0 || view === "queue") &&
            (id !== "aside" || aside) &&
            (id !== "rewrite" || rewriting) &&
            (id !== "made" || made !== "none" || view === "made")
    );

    // On a phone the strip would take width from the chat, so it is one button in the top bar.
    if (useMedia("(max-width: 720px)")) {
        return (
            <div className="rail-menu">
                <Menu
                    icon="panel"
                    size={18}
                    label="Views and settings"
                    items={[
                        ...(agents
                            ? [
                                  {
                                      label: `Sub-agents (${agents.count})`,
                                      icon: "robot" as const,
                                      onSelect: () => onView(!monitor && view === "agents" ? null : "agents")
                                  }
                              ]
                            : []),
                        ...(visual
                            ? [
                                  {
                                      label: "Visual reply",
                                      icon: "panel" as const,
                                      onSelect: () => (view === "visual" ? onView(null) : onVisual())
                                  }
                              ]
                            : []),
                        ...views.map((id) => ({
                            label: id === "queue" ? `Queue (${queued})` : VIEWS[id].title,
                            icon: VIEWS[id].icon,
                            onSelect: () => onView(!monitor && view === id ? null : id)
                        })),
                        "line",
                        ...(admin
                            ? [
                                  {
                                      label: monitor ? "Close the monitor" : "Monitor",
                                      icon: "pulse" as const,
                                      onSelect: onMonitor
                                  }
                              ]
                            : []),
                        { label: "Commands", icon: "search", onSelect: onPalette },
                        { label: "Settings", icon: "gear", onSelect: onSettings }
                    ]}
                />
            </div>
        );
    }

    return (
        <div className="rail" role="toolbar" aria-label="Right sidebar" aria-orientation="vertical">
            {agents && (
                <button
                    type="button"
                    className={`icon-button agents-button ${agents.busy ? "at-work" : ""}`}
                    aria-label={`Sub-agents (${agents.count})`}
                    aria-pressed={!monitor && view === "agents"}
                    onPointerEnter={(e) => {
                        if (e.pointerType === "mouse") {
                            agents.onHover(true);
                        }
                    }}
                    onPointerLeave={() => agents.onHover(false)}
                    onClick={() => onView(!monitor && view === "agents" ? null : "agents")}
                >
                    <Icon name="robot" size={18} />
                    <span aria-hidden="true">{agents.count > 99 ? "99+" : agents.count}</span>
                </button>
            )}
            {visual && (
                <IconButton
                    icon="panel"
                    size={18}
                    label="Visual reply"
                    aria-pressed={view === "visual"}
                    onClick={() => (view === "visual" ? onView(null) : onVisual())}
                />
            )}
            {views.map((id) => (
                <IconButton
                    key={id}
                    icon={VIEWS[id].icon}
                    size={18}
                    label={VIEWS[id].title}
                    title={
                        id === "tasks"
                            ? work.failed
                                ? `Tasks: ${work.failed} did not work`
                                : work.working
                                  ? "Tasks: at work"
                                  : "Tasks"
                            : undefined
                    }
                    data-failed={(id === "tasks" && work.failed > 0) || undefined}
                    className={
                        (id === "notes" && notes === "writing") ||
                        (id === "made" && made === "working") ||
                        (id === "tasks" && work.working > 0)
                            ? "at-work"
                            : ""
                    }
                    aria-pressed={!monitor && view === id}
                    onClick={() => onView(view === id ? null : id)}
                />
            ))}
            <IconButton icon="search" size={18} label="Commands (Ctrl+Space)" className="apart" onClick={onPalette} />
            {admin && <IconButton icon="pulse" size={18} label="Monitor" aria-pressed={monitor} onClick={onMonitor} />}
            <IconButton
                icon="gear"
                size={18}
                label="Settings"
                aria-pressed={!monitor && view === "settings"}
                onClick={onSettings}
            />
        </div>
    );
}
