import { Fragment, lazy, memo, Suspense, useMemo, type ReactNode } from "react";
import { PlaceContext } from "./Code";
import { LiveBlock } from "./LiveBlock";
import { Markdown } from "./Markdown";
import type { MessageActions } from "./MessageView";
import { NewLine } from "./NewLine";
import { splitReply } from "./segments";
import type { Message, Plugin } from "./types";
import { cutAt } from "./unread";

// OpenUI is most of the app's code, so it is loaded when the first block appears.
const OpenUIBlock = lazy(() => import("./OpenUIBlock"));
const PluginView = lazy(() => import("./PluginView"));

/** One text part of a reply: markdown with OpenUI blocks in between. */
export const Reply = memo(function Reply({
    message,
    index,
    text,
    actions,
    panel,
    plugins,
    newAt
}: {
    message: Message;
    index: number;
    text: string;
    actions: MessageActions;
    panel: string | null;
    plugins: Plugin[];
    /** The reader saw this many characters before they went away. */
    newAt?: number;
}) {
    const segments = useMemo(() => splitReply(text), [text]);

    // The segment where the new text starts, and where in it. Segments are found again by their text, in order.
    const news = useMemo(() => {
        let from = 0;
        let at = -1;
        let start = 0;

        if (newAt !== undefined) {
            segments.forEach((s, i) => {
                const begin = Math.max(from, text.indexOf(s.text, from));

                from = begin + s.text.length;

                if (begin <= newAt) {
                    [at, start] = [i, begin];
                }
            });
        }

        return at < 0
            ? null
            : { at, cut: segments[at].kind === "markdown" ? cutAt(segments[at].text, newAt! - start) : null };
    }, [segments, newAt]);

    const live = message.status === "streaming";

    const place = useMemo(
        () => ({
            live,
            plugins,
            run: (plugin: string, action: string, label: string, code: string) =>
                actions.plugin(message.id, { plugin, action, label, text: code }),
            view: (label: string, code: string, plain: ReactNode) => (
                <Suspense fallback={plain}>
                    <PluginView message={message} label={label} code={code} actions={actions} plugins={plugins}>
                        {plain}
                    </PluginView>
                </Suspense>
            )
        }),
        [live, plugins, actions, message]
    );

    return (
        <PlaceContext.Provider value={place}>
            {segments.map((s, i) =>
                s.kind === "markdown" ? (
                    news?.at === i ? (
                        <Fragment key={i}>
                            {news.cut && <Markdown text={news.cut[0]} />}
                            <NewLine />
                            <Markdown text={news.cut ? news.cut[1] : s.text} />
                        </Fragment>
                    ) : (
                        <Markdown key={i} text={s.text} />
                    )
                ) : panel === `${index}.${i}` ? (
                    <p key={i} className="hint">
                        Shown in the side panel.{" "}
                        <button type="button" onClick={() => actions.openPanel(null)}>
                            Bring it back
                        </button>
                    </p>
                ) : s.kind === "html" || s.kind === "svg" ? (
                    <Fragment key={i}>
                        {news?.at === i && <NewLine />}
                        <LiveBlock
                            message={message}
                            id={`${index}.${i}`}
                            code={s.text}
                            svg={s.kind === "svg"}
                            writing={live && !s.closed}
                            actions={actions}
                        />
                    </Fragment>
                ) : (
                    <Suspense key={i} fallback={<div className="waiting">Loading the view…</div>}>
                        {news?.at === i && <NewLine />}
                        <OpenUIBlock
                            message={message}
                            id={`${index}.${i}`}
                            code={s.text}
                            closed={s.closed}
                            actions={actions}
                            plugins={plugins}
                        />
                    </Suspense>
                )
            )}
        </PlaceContext.Provider>
    );
});
