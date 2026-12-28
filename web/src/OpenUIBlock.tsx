import { outdated } from "./api";
import { copyText } from "./clipboard";
import { Component, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Renderer, type ActionEvent, type OpenUIError, type ParseResult } from "@openuidev/react-lang";
import { ThemeContext, useTheme } from "@openuidev/react-ui";
import { Code } from "./Code";
import { MenuContext } from "./ContextMenu";
import { partMenu, tableMenu } from "./dataMenu";
import { AskContext, LookContext } from "./look";
import { describeForm, formLabels } from "./formText";
import { localPath, withLocalImages, withIcons, withoutHalfAddress, withPlainStrings } from "./localImages";
import { BlockContext, sleeping, useLibrary, type Block } from "./pluginUi";
import type { MessageActions } from "./MessageView";
import type { Message, Plugin } from "./types";
import { CopyButton, IconButton, useShowCode } from "./ui";

interface Props {
    message: Message;
    id: string;
    code: string;
    closed: boolean;
    actions: MessageActions;
    plugins: Plugin[];
    inPanel?: boolean;
    /** What the model wrote, if a plugin made `code` from it. */
    source?: string;
}

type FormState = Record<string, unknown>;

/** Form values typed in this tab. The message in memory only has what the server sent earlier. */
const typed = new Map<string, FormState>();
const SAVE_DELAY = 400;

class Boundary extends Component<
    { code: string; onFail: (message: string) => void; children: ReactNode },
    { failed: string | null }
> {
    public state = { failed: null as string | null };
    public static getDerivedStateFromError() {
        return {};
    }

    public componentDidCatch(error: Error) {
        this.setState({ failed: this.props.code });
        this.props.onFail(error.message);
    }

    public render() {
        // New code gets a new chance, which matters while a reply is still streaming.
        return this.state.failed === this.props.code ? null : this.props.children;
    }
}

function useFormState(message: Message, id: string) {
    const key = `${message.id}/${id}`;
    const [initial] = useState(() => typed.get(key) ?? message.form_state?.[id]);
    const pending = useRef<number | undefined>(undefined);
    const save = useRef(() => {});

    save.current = () => {
        if (!pending.current || !message.chat_id) {
            return;
        } // A copy belongs to no chat.

        clearTimeout(pending.current);
        pending.current = undefined;

        void fetch(`/api/messages/${message.id}/form-state`, {
            method: "PUT",
            keepalive: true,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ block: id, state: typed.get(key) })
        }).catch(() => {});
    };

    useEffect(() => {
        const flush = () => save.current();

        window.addEventListener("pagehide", flush);

        return () => {
            window.removeEventListener("pagehide", flush);
            flush();
        };
    }, []);

    const change = (state: FormState) => {
        typed.set(key, state);
        clearTimeout(pending.current);
        pending.current = window.setTimeout(() => save.current(), SAVE_DELAY);
    };

    return { initial, change, flush: () => save.current() };
}

export default function OpenUIBlock({ message, id, code, closed, actions, plugins, inPanel, source }: Props) {
    const openMenu = useContext(MenuContext);
    const { library, waiting, problems: broken } = useLibrary(plugins);

    const block = useMemo<Block>(
        () => ({
            message,
            plugins,
            live: message.status === "streaming",
            history: actions.history,
            send: (text, context, card) =>
                actions.send(
                    text,
                    context,
                    card && {
                        ...card,
                        message: message.id,
                        ...(card.source === undefined
                            ? {}
                            : { source: (source === undefined ? "" : `${id}/`) + card.source })
                    }
                ),
            compose: actions.compose,
            notify: actions.notify,
            share: (extra, shared) => actions.share(message.id, extra, shared),
            scope: source === undefined ? "" : `${id}/`,
            start: (plugin, body) => actions.plugin(message.id, { plugin, ...body })
        }),
        [message, plugins, actions, id, source === undefined]
    );

    const off = useMemo(() => sleeping(code, plugins), [code, plugins]);
    const writing = message.status === "streaming" && !closed;
    const { block: frame, showCode, setShowCode } = useShowCode();
    const [errors, setErrors] = useState<OpenUIError[]>([]);
    const [parsed, setParsed] = useState<ParseResult | null>(null);
    const [crash, setCrash] = useState<{ code: string; text: string } | null>(null);
    const [blank, setBlank] = useState(false);

    const [attempt, setAttempt] = useState(0);
    const [old, setOld] = useState(false);

    const [badImages, setBadImages] = useState<string[]>([]);
    const base = useTheme();
    const { chartColours, dark } = useContext(LookContext);

    const themed = useMemo(
        () => ({
            ...base,
            mode: dark ? ("dark" as const) : ("light" as const),
            theme: { ...base.theme, defaultChartPalette: chartColours }
        }),
        [base, chartColours, dark]
    );

    const view = useRef<HTMLDivElement>(null);
    const form = useFormState(message, id);

    const response = useMemo(
        () => withLocalImages(withIcons(writing ? withoutHalfAddress(withPlainStrings(code)) : withPlainStrings(code))),
        [code, writing]
    );

    // A block can parse and still show nothing, for example a card whose parts were all dropped. On a busy computer it can also just take long, so it is looked at again whenever something changes in it.
    useEffect(() => {
        if (writing || waiting) {
            return setBlank(false);
        }

        const look = () => {
            const el = view.current;

            setBlank(
                !!el && !el.innerText.trim() && !el.querySelector("img, svg, canvas, input, textarea, button, hr")
            );
        };

        let timer = window.setTimeout(look, 300);

        const watcher = new MutationObserver(() => {
            clearTimeout(timer);
            timer = window.setTimeout(look, 60);
        });

        watcher.observe(view.current!, { childList: true, subtree: true, characterData: true });

        return () => {
            clearTimeout(timer);
            watcher.disconnect();
        };
    }, [response, writing, waiting, showCode, attempt]);

    // The library knows no keys for its pictures. `PictureViewer` takes the click and the key.
    useEffect(() => {
        if (!writing) {
            for (const img of view.current?.querySelectorAll("img") ?? []) {
                if (!img.closest("a, button")) {
                    img.tabIndex = 0;
                }
            }
        }
    }, [parsed, writing]);

    const crashed = crash?.code === response ? crash.text : null;
    const failed = !writing && !waiting && (!!crashed || !parsed?.root || blank);

    const problems = [
        ...broken,
        ...(crashed ? [crashed] : []),
        ...errors
            .filter((e) => e.severity !== "warning")
            .map((e) => [e.statementId && `${e.statementId}:`, e.message, e.hint].filter(Boolean).join(" ")),
        ...(parsed?.meta.unresolved ?? []).map((name) => `"${name}" is used but never defined.`)
    ];

    if (failed && !problems.length) {
        problems.push(
            !parsed?.root
                ? "The block could be read, but nothing in it says what to show."
                : `It was drawn without an error, but nothing came out of ${[...new Set([...response.matchAll(/=\s*([A-Z]\w*)\(/g)].map((m) => m[1]))].slice(0, 4).join(", ") || "it"}.`
        );
    }

    useEffect(() => {
        if (failed) {
            void outdated().then(setOld);
        }
    }, [failed]);

    const again = () => {
        setCrash(null);
        setErrors([]);
        setBlank(false);
        setAttempt(attempt + 1);
    };

    const partly = !writing && !waiting && !failed && problems.length > 0;

    /** This block, for a message that is about it. */
    const quoted = () => {
        const lines = (view.current?.innerText ?? "")
            .split("\n")
            .map((l) => l.trim())
            .filter(Boolean);

        return {
            message: message.id,
            card: id,
            title: (lines[0] ?? "The block that could not be shown").slice(0, 200),
            text: (lines.length ? lines.slice(1).join(" · ") : (source ?? code)).slice(0, 400)
        };
    };

    const fix = () =>
        void actions.send(
            `Your OpenUI block ${failed ? "could not be shown" : "was only partly shown"}. ${problems.length ? `The renderer reported:\n${problems.map((p) => `- ${p}`).join("\n")}` : "It produced nothing visible."}` +
                "\n\nWrite the whole block again with this corrected.",
            `The block in question:\n${source ?? code}`,
            quoted()
        );

    const onAction = (event: ActionEvent) => {
        if (event.type === "open_url") {
            return actions.openLink(String(event.params.url ?? ""));
        }

        if (event.type !== "continue_conversation") {
            return actions.notify(`This block asked for an unknown action: ${event.type}`);
        }

        form.flush();
        const values = event.formName ? describeForm(event.formState?.[event.formName], formLabels(parsed?.root)) : "";
        const text = [event.humanFriendlyMessage.trim(), values].filter(Boolean).join("\n\n");
        const extra = event.params.context;
        const below = actions.history().at(-1)?.id === message.id;

        // Right below the block it is plain what the message is about.
        if (text) {
            void actions.send(
                text,
                extra == null ? undefined : typeof extra === "string" ? extra : JSON.stringify(extra),
                extra == null && below ? undefined : quoted()
            );
        }
    };

    const onImageError = async (e: React.SyntheticEvent) => {
        if (!(e.target instanceof HTMLImageElement) || !e.target.getAttribute("src")) {
            return;
        }

        const { src } = e.target;
        let text = `An image could not be loaded: ${src}`;

        if (localPath(src)) {
            text = await fetch(src)
                .then((r) => r.json())
                .then(
                    (r) => r.error,
                    () => text
                );
        }

        setBadImages((old) => (old.includes(text) ? old : [...old, text]));
    };

    /** Charts and our own tables have their own menus, which stop the event. */
    const menu = (e: React.MouseEvent) => {
        const target = e.target as Element;

        openMenu(
            e,
            target.closest("table")
                ? tableMenu(target, actions.compose)
                : partMenu(view.current!, target, actions.compose, [
                      {
                          label: source === undefined ? "Copy OpenUI code" : "Copy the block",
                          icon: "code",
                          onSelect: () => void copyText(source ?? code).catch(() => {})
                      },
                      { label: "View code", icon: "code", onSelect: () => setShowCode(true) },
                      ...(inPanel || source !== undefined || !message.chat_id
                          ? []
                          : [
                                {
                                    label: "Open in side panel",
                                    icon: "panel" as const,
                                    onSelect: () => {
                                        form.flush();
                                        actions.openPanel({ message: message.id, id });
                                    }
                                }
                            ])
                  ])
        );
    };

    return (
        <section
            ref={frame}
            data-card={id}
            className={`openui-block ${writing ? "writing" : ""}`}
            aria-label="Visual reply"
        >
            <div className="block-tools">
                <IconButton
                    icon="code"
                    label={showCode ? "View result" : "View code"}
                    aria-pressed={showCode}
                    onClick={() => setShowCode(!showCode)}
                />
                {!inPanel && source === undefined && !!message.chat_id && (
                    <IconButton
                        icon="panel"
                        label="Open in side panel"
                        onClick={() => {
                            form.flush();
                            actions.openPanel({ message: message.id, id });
                        }}
                    />
                )}
                {!showCode && !failed && (
                    <CopyButton
                        label={source === undefined ? "Copy OpenUI code" : "Copy the block"}
                        text={() => source ?? code}
                    />
                )}
            </div>
            {(showCode || failed) && <Code code={source ?? code} label="OpenUI" />}
            {/* Kept mounted behind the code, so nothing typed into a form is lost. */}
            <div
                ref={view}
                hidden={showCode || failed}
                onContextMenu={menu}
                onErrorCapture={(e) => void onImageError(e)}
                onClick={(e) => {
                    // Another tab is read from its beginning, also when it was picked from far down in a long one.
                    const bar = (e.target as Element).closest('[role="tab"]')?.closest(".openui-tabs-list-container");
                    const tabs = bar?.closest(".openui-tabs");

                    if (bar && tabs) {
                        requestAnimationFrame(() => {
                            if (tabs.getBoundingClientRect().top < bar.getBoundingClientRect().top - 1) {
                                tabs.scrollIntoView({ block: "start" });
                            }
                        });
                    }
                }}
                onClickCapture={(e) => {
                    const link = (e.target as HTMLElement).closest("a[href]");

                    if (!link) {
                        return;
                    }

                    e.preventDefault();
                    e.stopPropagation();
                    actions.openLink(link.getAttribute("href")!);
                }}
            >
                <Boundary key={attempt} code={response} onFail={(text) => setCrash({ code: response, text })}>
                    <AskContext.Provider value={actions.compose}>
                        <ThemeContext.Provider value={themed}>
                            <BlockContext.Provider value={block}>
                                {!waiting && (
                                    <Renderer
                                        response={response}
                                        library={library}
                                        isStreaming={writing}
                                        initialState={form.initial}
                                        onStateUpdate={form.change}
                                        onAction={onAction}
                                        onError={setErrors}
                                        onParseResult={setParsed}
                                    />
                                )}
                            </BlockContext.Provider>
                        </ThemeContext.Provider>
                    </AskContext.Provider>
                </Boundary>
            </div>
            {(failed || partly) && (
                <div className="block-notice" role="status">
                    {off.length ? (
                        <span>
                            This uses the plugin {off.map((p) => p.name).join(" and ")}, which is off in this chat.
                        </span>
                    ) : old ? (
                        <>
                            <span>
                                CalHarness was updated while this page was open, so this block no longer fits the page.
                            </span>
                            <button type="button" onClick={() => location.reload()}>
                                Refresh the page
                            </button>
                        </>
                    ) : (
                        <>
                            <span>
                                {failed
                                    ? `This block could not be shown. ${problems[0]!.slice(0, 200)}`
                                    : "Some of this block could not be shown."}
                            </span>
                            {failed && (
                                <button type="button" onClick={again}>
                                    Try again
                                </button>
                            )}
                            {!!message.chat_id && (
                                <button type="button" onClick={fix}>
                                    Ask the model to fix it
                                </button>
                            )}
                        </>
                    )}
                    {problems.length > 0 && (
                        <details>
                            <summary>Details</summary>
                            <ul>
                                {problems.map((p, i) => (
                                    <li key={i}>{p}</li>
                                ))}
                            </ul>
                            <CopyButton label="Copy the details" text={() => problems.join("\n")} />
                        </details>
                    )}
                </div>
            )}
            {!writing && badImages.length > 0 && (
                <div className="block-notice" role="status">
                    <ul>
                        {badImages.map((t) => (
                            <li key={t}>{t}</li>
                        ))}
                    </ul>
                </div>
            )}
        </section>
    );
}
