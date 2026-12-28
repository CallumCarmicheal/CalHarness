import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { languageName, useHighlight, type Node } from "./highlight";
import { openOwnTexts, placeIn } from "./telling";
import type { Plugin } from "./types";
import { LookContext } from "./look";
import { CopyButton, IconButton } from "./ui";

/** Where a code block stands, so a plugin can offer its buttons there. */
export interface BlockPlace {
    live: boolean;
    plugins: Plugin[];
    run?: (plugin: string, action: string, label: string, text: string) => Promise<boolean>;
    /** Draws a block the way a plugin wants it, or `plain` if it cannot. */ view?: (
        label: string,
        code: string,
        plain: ReactNode
    ) => ReactNode;
}

export const PlaceContext = createContext<BlockPlace>({ live: false, plugins: [] });

export const draw = (nodes: Node[]): ReactNode[] =>
    nodes.map((n, i) =>
        n.type === "text" ? (
            n.value
        ) : (
            <span key={i} className={n.properties?.className?.join(" ")}>
                {draw(n.children ?? [])}
            </span>
        )
    );

export function Code({ code, label }: { code: string; label: string }) {
    const highlight = useHighlight();
    const { wrapCode, setWrapCode } = useContext(LookContext);
    const { live, plugins, run, view } = useContext(PlaceContext);
    const [sending, setSending] = useState(false);
    const lower = label.toLowerCase();

    const plugin = plugins.find(
        (p) => p.ready && p.blocks.some((b) => b.labels.some((l) => l.toLowerCase() === lower))
    );

    const block = plugin?.blocks.find((b) => b.labels.some((l) => l.toLowerCase() === lower));

    const shown = useMemo(
        () => (block ? null : (highlight?.(code, lower, !live) ?? null)),
        [highlight, code, lower, live, block]
    );

    const own = run && !live ? placeIn(label) : null;

    const plain = (
        <div className={`code-block ${wrapCode ? "wraps" : ""} ${block ? "claimed" : ""}`}>
            <div className="code-title">
                <span>
                    {block?.title ??
                        (placeIn(label)
                            ? "Your own text"
                            : shown
                              ? languageName(shown.language)
                              : label
                                ? languageName(label)
                                : "Code")}
                </span>
                {plugin &&
                    run &&
                    block?.actions?.map((a) => (
                        <button
                            key={a.id}
                            type="button"
                            title={a.hint}
                            disabled={live || sending}
                            onClick={async () => {
                                setSending(true);
                                await run(plugin.id, a.id, label, code);
                                setSending(false);
                            }}
                        >
                            {a.label}
                        </button>
                    ))}
                {own && (
                    <button
                        type="button"
                        title="Puts it into the settings, where you can look at it before you save"
                        onClick={() => openOwnTexts({ ...own, draft: code })}
                    >
                        Use this text
                    </button>
                )}
                <IconButton
                    icon="wrap"
                    size={15}
                    label={wrapCode ? "Do not wrap long lines" : "Wrap long lines"}
                    aria-pressed={wrapCode}
                    onClick={() => setWrapCode(!wrapCode)}
                />
                <CopyButton label="Copy code" text={() => code} />
            </div>
            <pre tabIndex={0}>
                <code>{shown ? draw(shown.nodes) : code}</code>
            </pre>
        </div>
    );

    return view && plugins.some((p) => p.ready && p.ui?.script && p.ui.views.includes(lower))
        ? view(lower, code, plain)
        : plain;
}
