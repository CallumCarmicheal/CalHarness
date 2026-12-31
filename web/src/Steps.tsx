import { useContext, useEffect, useState, type ReactNode } from "react";
import { LinkedChats } from "./ChatLinks";
import { StartedCommands } from "./BackgroundCommands";
import { MenuContext } from "./ContextMenu";
import { Icon } from "./icons";
import { OpenContext } from "./look";
import { duration } from "./Thinking";
import { ToolImages, WroteItems } from "./ToolCard";
import type { TextPart, ToolPart } from "./types";

const PAST: Record<string, string> = {
    list: "listed",
    read: "read",
    view: "viewed",
    get: "got",
    search: "searched",
    find: "searched for",
    run: "ran",
    execute: "ran",
    write: "wrote",
    create: "created",
    edit: "edited",
    update: "updated",
    delete: "deleted",
    remove: "removed",
    fetch: "fetched",
    open: "opened",
    show: "showed",
    query: "queried",
    add: "added",
    move: "moved",
    set: "set",
    ask: "asked",
    send: "sent",
    restore: "restored"
};

/** "list_images" is "listed images". A name that does not start with a known verb is "used name". */
export function phrase(tool: string): string {
    const [first, ...rest] = tool
        .replace(/([a-z])([A-Z])/g, "$1 $2")
        .toLowerCase()
        .split(/[\s_.-]+/)
        .filter(Boolean);

    return Object.hasOwn(PAST, first ?? "") && rest.length ? `${PAST[first]} ${rest.join(" ")}` : `used ${tool}`;
}

export function tally(parts: (TextPart | ToolPart)[]): string {
    const counts = new Map<string, number>();

    for (const t of parts) {
        if (t.type === "tool" && t.status !== "denied" && t.status !== "cancelled") {
            counts.set(phrase(t.tool ?? t.name), (counts.get(phrase(t.tool ?? t.name)) ?? 0) + 1);
        }
    }

    const seconds = parts.reduce((n, p) => n + (p.type === "reasoning" ? (p.seconds ?? 0) : 0), 0);

    const text =
        [...counts].map(([what, n]) => (n > 1 ? `${what} ×${n}` : what)).join(", ") ||
        (seconds ? `thought for ${duration(seconds)}` : "");

    return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Thinking and tool calls on one line, with what they came to. */
export function Steps({
    parts,
    live,
    children,
    onSummarise
}: {
    parts: (TextPart | ToolPart)[];
    live: boolean;
    children: ReactNode;
    /** Missing in a copy. */
    onSummarise?: () => Promise<boolean>;
}) {
    const [open, setOpen] = useState(useContext(OpenContext));
    const [asked, setAsked] = useState(false);
    const openMenu = useContext(MenuContext);
    const worked = !live && parts[0].worked?.steps === parts.length ? parts[0].worked.text : "";

    useEffect(() => {
        if (!asked) {
            return;
        }

        const timer = setTimeout(() => setAsked(false), 90_000);

        return () => clearTimeout(timer);
    }, [asked]);

    useEffect(() => {
        if (worked) {
            setAsked(false);
        }
    }, [worked]);

    const tools = parts.filter((p): p is ToolPart => p.type === "tool");
    const failed = tools.filter((t) => t.status === "error" || t.status === "denied").length;
    const line = [tally(parts), worked].filter(Boolean).join(" – ");

    return (
        <>
            <section
                className={`steps ${open ? "open" : ""}`}
                aria-label="Steps"
                onContextMenu={
                    live
                        ? undefined
                        : (e) =>
                              openMenu(e, [
                                  { label: open ? "Fold" : "Unfold", icon: "steps", onSelect: () => setOpen(!open) },
                                  ...(onSummarise
                                      ? [
                                            {
                                                label: worked ? "Summarise again" : "Summarise",
                                                icon: "retry" as const,
                                                onSelect: () => {
                                                    setAsked(true);
                                                    void onSummarise().then((ok) => ok || setAsked(false));
                                                }
                                            }
                                        ]
                                      : [])
                              ])
                }
            >
                <button
                    type="button"
                    className="steps-title"
                    aria-expanded={open}
                    title={line}
                    onClick={() => setOpen(!open)}
                >
                    <Icon name="steps" size={15} />
                    <strong className={live ? "shimmer" : ""}>{live ? "Working" : "Worked"}</strong>
                    <span className="brief">{line}</span>
                    {asked && !worked && <span className="shimmer">Summarising…</span>}
                    {failed > 0 && <span className="failed">{failed} failed</span>}
                    <Icon name={open ? "down" : "right"} size={13} />
                </button>
                {open && <div>{children}</div>}
            </section>
            {/* What a tool made is part of the answer, but what the model only looked at is not. */}
            {!open &&
                tools
                    .filter((t) => !t.tool?.startsWith("view_image"))
                    .map((t) => <ToolImages key={t.call_id} part={t} />)}
            {!open && (
                <>
                    <WroteItems parts={tools} />
                    <LinkedChats parts={tools} />
                    <StartedCommands parts={tools} />
                </>
            )}
        </>
    );
}
