import { useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { LookContext } from "./look";
import type { MessageActions } from "./MessageView";
import { shownPicture } from "./localImages";
import { fileOf } from "./sealed";
import type { Message } from "./types";
import { CopyButton, IconButton, useShowCode } from "./ui";

// HTML and SVG from the model, shown in a frame that has no access to this page, to the server or to the network. See docs/ARCHITECTURE.md, "Live blocks".

/** Where the empty page of the frame comes from. A file that was exported brings its own. */
let page: { src: string } | { srcDoc: string } = { src: "/live" };

export const liveFrom = (where: typeof page) => {
    page = where;
};

const PASSED = [
    "bg",
    "side",
    "raised",
    "hover",
    "line",
    "text",
    "muted",
    "accent",
    "bubble",
    "radius",
    "font",
    "code-font",
    "size"
];

const TALLEST = 4000;
/** Content as high as its window grows for ever, so after this many equal steps in a row the frame stops following. */
const STEPS = 6;
/** So many different pictures one block can ask for. */
const PICTURES = 500;
const DRAW_EVERY = 200;

/** Browsers remember for five seconds that the user did something, but not where. Clicks in a frame do not reach this page, so what does was not in the frame. */
const REMEMBERED = 5000;
let here = -Infinity;

for (const kind of ["pointerdown", "pointerup", "keydown", "touchend"]) {
    window.addEventListener(
        kind,
        (e) => {
            if (e.isTrusted) {
                here = performance.now();
            }
        },
        true
    );
}

const clickedInside = () => navigator.userActivation?.isActive && performance.now() - here > REMEMBERED;

type FromFrame = { live: true } & (
    | { type: "ready" }
    | { type: "height"; height: number }
    | { type: "error"; text: string }
    | { type: "send"; text: string }
    | { type: "link"; url: string }
    | { type: "picture"; src: string }
    | { type: "mouse"; x: number; y: number }
    | { type: "key"; key: string; code: string; ctrl: boolean; shift: boolean; alt: boolean }
);

/** The part that is a picture or a page. While it is written, a line that is not finished would flicker as text. */
const drawable = (code: string, done: boolean) => (done ? code : code.slice(0, code.lastIndexOf(">") + 1));

export function LiveView({
    code,
    done,
    label,
    fill = false,
    onSend,
    onCompose,
    onLink,
    onError
}: {
    code: string;
    done: boolean;
    label: string;
    /** It is as high as the place it is in, and scrolls in itself. */
    fill?: boolean;
    onSend: (text: string) => void;
    /** Puts it in the message box. */
    onCompose: (text: string) => void;
    onLink: (url: string) => void;
    onError?: (text: string) => void;
}) {
    const look = useContext(LookContext);
    const frame = useRef<HTMLIFrameElement>(null);
    const [ready, setReady] = useState(false);
    const [height, setHeight] = useState(0);

    const [grown, setTall] = useState(false);
    const tall = grown || fill;

    const scheme = look.dark ? "dark" : "light";
    const post = (message: object) => frame.current?.contentWindow?.postMessage(message, "*"); // It has no origin to name.
    const handlers = useRef({ onSend, onCompose, onLink, onError });

    handlers.current = { onSend, onCompose, onLink, onError };

    // Before anything else runs: a frame whose page is already here is ready at once, and says so only once.
    useLayoutEffect(() => {
        let last = 0;
        let step = 0;
        let same = 0;
        let asked = 0;

        /** The frame may load nothing itself. It gets pictures only, and only from where replies may show them too. */
        const picture = async (src: string) => {
            const url = ++asked <= PICTURES ? shownPicture(src) : null;

            try {
                if (!url) {
                    throw new Error("Only pictures from folders of this computer can be shown.");
                }

                const blob = await fileOf(url);

                if (!blob.type.startsWith("image/")) {
                    throw new Error("It is not a picture.");
                }

                post({ picture: src, blob });
            } catch (error) {
                post({ picture: src });

                handlers.current.onError?.(
                    `The picture ${src} was not shown. ${(error as Error).message}`.slice(0, 500)
                );
            }
        };

        const listen = (e: MessageEvent<FromFrame>) => {
            if (!frame.current || e.source !== frame.current.contentWindow || !e.data?.live) {
                return;
            }

            const m = e.data;

            if (m.type === "ready") {
                setReady(true);
            } else if (m.type === "height" && Number.isFinite(m.height)) {
                same = m.height > last && m.height - last === step ? same + 1 : 0;
                step = m.height - last;
                last = m.height;

                if (same >= STEPS) {
                    return setTall(true);
                }

                setHeight(Math.min(TALLEST, Math.max(0, m.height)));
                setTall(m.height > TALLEST);
            } else if (m.type === "error") {
                handlers.current.onError?.(String(m.text).slice(0, 500));
            } else if (m.type === "mouse") {
                const box = frame.current.getBoundingClientRect();
                const x = box.left + Number(m.x);
                const y = box.top + Number(m.y);

                if (x >= box.left && x <= box.right && y >= box.top && y <= box.bottom) {
                    frame.current.dispatchEvent(new CustomEvent("mouse-in-frame", { bubbles: true, detail: { x, y } }));
                }
            } else if (m.type === "picture") {
                void picture(String(m.src));
            } else if (m.type === "link") {
                handlers.current.onLink(String(m.url));
            }
            // Only as the answer to a click or a key in the frame, never by itself. When that is not certain, the user sends it.
            else if (m.type === "send" && String(m.text).trim() && document.activeElement === frame.current) {
                (clickedInside() ? handlers.current.onSend : handlers.current.onCompose)(
                    String(m.text).slice(0, 20_000)
                );
            }
            // The app's own shortcuts work in there too.
            else if (m.type === "key") {
                window.dispatchEvent(
                    new KeyboardEvent("keydown", {
                        key: m.key,
                        code: m.code,
                        ctrlKey: m.ctrl,
                        shiftKey: m.shift,
                        altKey: m.alt,
                        bubbles: true
                    })
                );
            }
        };

        window.addEventListener("message", listen);
        return () => window.removeEventListener("message", listen);
    }, []);

    useEffect(() => {
        if (!ready) {
            return;
        }

        const style = getComputedStyle(document.documentElement);

        const values = PASSED.map(
            (name) =>
                `--${name}:${style
                    .getPropertyValue(`--${name}`)
                    .trim()
                    .replace(/[<{};]/g, "")}`
        );

        look.chartColours.forEach((c, i) => values.push(`--chart-${i + 1}:${c}`));
        post({ look: `:root{${values.join(";")}}`, scheme, tall });
    }, [ready, look, scheme, tall]);

    const drawn = useRef(0);

    useEffect(() => {
        if (!ready) {
            return;
        }

        const draw = () => {
            drawn.current = Date.now();
            post({ code: drawable(code, done), done, tall });
        };

        if (done) {
            return draw();
        }

        const timer = setTimeout(draw, Math.max(0, drawn.current + DRAW_EVERY - Date.now()));

        return () => clearTimeout(timer);
    }, [ready, code, done]);

    return (
        <iframe
            ref={frame}
            className="live-view"
            title={label}
            {...page}
            sandbox="allow-scripts"
            style={{ height: fill ? "100%" : height, colorScheme: scheme }}
        />
    );
}

/** A live block in a reply, with the same buttons as other visual replies. */
export function LiveBlock({
    code,
    svg,
    writing,
    actions,
    message,
    id,
    inPanel = false
}: {
    code: string;
    svg: boolean;
    writing: boolean;
    actions: MessageActions;
    message: Message;
    /** Its place in the message, see SidePanel. */
    id: string;
    inPanel?: boolean;
}) {
    const { block: frame, showCode, setShowCode } = useShowCode();
    const [error, setError] = useState("");
    const name = svg ? "Drawing" : "Live view";
    const [turn, setTurn] = useState(0);

    const view = useMemo(
        () => (
            <LiveView
                key={turn}
                fill={inPanel && !svg}
                code={code}
                done={!writing}
                label={name}
                onSend={(text) => void actions.send(text)}
                onCompose={actions.compose}
                onLink={actions.openLink}
                onError={setError}
            />
        ),
        [turn, code, writing, name, actions, inPanel, svg]
    );

    return (
        <section
            ref={frame}
            className={`openui-block live-block ${inPanel && !svg ? "filling" : ""}`}
            aria-label={name}
        >
            <div className="block-tools">
                <IconButton
                    icon="code"
                    label={showCode ? "View result" : "View code"}
                    aria-pressed={showCode}
                    onClick={() => setShowCode(!showCode)}
                />
                {!svg && (
                    <IconButton
                        icon="retry"
                        label="Start again"
                        onClick={() => {
                            setError("");
                            setTurn(turn + 1);
                        }}
                    />
                )}
                {!inPanel && !!message.chat_id && (
                    <IconButton
                        icon="panel"
                        label="Open in side panel"
                        onClick={() => actions.openPanel({ message: message.id, id })}
                    />
                )}
                {!!message.chat_id && (
                    <IconButton
                        icon="expand"
                        label="Open in a new tab"
                        disabled={writing}
                        onClick={() => window.open(`/view/${message.chat_id}/${message.id}/${id}`, "_blank")}
                    />
                )}
                <CopyButton label="Copy the code" text={() => code} />
            </div>
            {showCode && (
                <div className="code-block wraps">
                    <pre tabIndex={0}>
                        <code>{code}</code>
                    </pre>
                </div>
            )}
            <div className="live-place" hidden={showCode}>
                {view}
            </div>
            {error && !writing && (
                <div className="block-notice" role="status">
                    <span>Something in this block failed.</span>
                    {!!message.chat_id && (
                        <button
                            type="button"
                            onClick={() =>
                                void actions.send(
                                    `Your live block failed with this error: ${error}\n\nWrite the whole block again with this corrected.`,
                                    `The block in question:\n${code}`
                                )
                            }
                        >
                            Ask the model to fix it
                        </button>
                    )}
                    <details>
                        <summary>Details</summary>
                        <p>{error}</p>
                    </details>
                </div>
            )}
        </section>
    );
}
