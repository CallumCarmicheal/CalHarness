import { lazy, Suspense, useState } from "react";
import { LiveBlock } from "./LiveBlock";
import type { MessageActions } from "./MessageView";
import { splitReply } from "./segments";
import type { Message, Plugin } from "./types";
import { IconButton } from "./ui";

const OpenUIBlock = lazy(() => import("./OpenUIBlock"));
const MIN = 20;
const MAX = 75;

/** The block a panel shows. The id is the part and the segment in it, such as "2.1". */
export function findBlock(message: Message | undefined, id: string) {
    const [part, segment] = id.split(".").map(Number);
    const source = message?.parts[part];
    const found = source?.type === "text" ? splitReply(source.text)[segment] : undefined;

    return found && found.kind !== "markdown" ? found : null;
}

export function SidePanel({
    message,
    id,
    actions,
    plugins,
    onClose
}: {
    plugins: Plugin[];
    message: Message;
    id: string;
    actions: MessageActions;
    onClose: () => void;
}) {
    const [width, setWidth] = useState(() => Number(localStorage.getItem("panel")) || 50);

    const resize = (percent: number) => {
        const next = Math.round(Math.min(MAX, Math.max(MIN, percent)));

        setWidth(next);
        localStorage.setItem("panel", String(next));
    };

    const block = findBlock(message, id);

    if (!block) {
        return null;
    }

    return (
        <aside className="side-panel" aria-label="Side panel" style={{ width: `${width}%` }}>
            <div
                role="separator"
                aria-label="Panel width"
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
                    if (!e.currentTarget.hasPointerCapture(e.pointerId)) {
                        return;
                    }

                    const area = e.currentTarget.parentElement!.parentElement!.getBoundingClientRect();

                    resize(((area.right - e.clientX) / area.width) * 100);
                }}
                onKeyDown={(e) => {
                    const step = { ArrowLeft: 5, ArrowRight: -5 }[e.key];

                    if (step) {
                        e.preventDefault();
                        resize(width + step);
                    }
                }}
            />
            <header>
                <h2>Side panel</h2>
                <IconButton icon="close" label="Close side panel" onClick={onClose} />
            </header>
            <div className="panel-body">
                <Suspense fallback={null}>
                    {block.kind === "html" || block.kind === "svg" ? (
                        <LiveBlock
                            key={`${message.id}/${id}`}
                            message={message}
                            id={id}
                            code={block.text}
                            svg={block.kind === "svg"}
                            writing={message.status === "streaming" && !block.closed}
                            actions={actions}
                            inPanel
                        />
                    ) : (
                        <OpenUIBlock
                            key={`${message.id}/${id}`}
                            message={message}
                            id={id}
                            code={block.text}
                            closed={block.closed}
                            actions={actions}
                            plugins={plugins}
                            inPanel
                        />
                    )}
                </Suspense>
            </div>
        </aside>
    );
}
