import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { applyAppearance, charts, isDark, readAppearance, type Appearance } from "./appearance";
import { ChatsContext } from "./ChatLinks";
import { Code } from "./Code";
import { ContextMenus } from "./ContextMenu";
import { Icon } from "./icons";
import { forgetKey, keptKey, keyAway } from "./entry";
import { givenAddress, showGiven } from "./localImages";
import { LookContext, OpenContext } from "./look";
import { Markdown } from "./Markdown";
import { MessageView, type MessageActions } from "./MessageView";
import { PictureViewer } from "./PictureViewer";
import { activePath, versionsOf } from "./tree";
import { CopiedNotes } from "./Notes";
import { goToCard } from "./Quoted";
import { standIn, unlockWith, watch, type Locked } from "./sealed";
import type { Message } from "./types";
import { IconButton, Picture, useMedia } from "./ui";
import { SignIn } from "./Users";

/** A chat or a file as its owner chose to show it, see server/copies.py. What they left out is not in here. */
export type Copy = {
    title: string;
    at: number;
    look: unknown;
    /** Where the pictures are: a path or address as the chat names it, and where to get it. */
    given: Record<string, string>;
} & (
    | {
          kind: "chat";
          messages: Message[];
          leaf: string | null;
          options: Shown;
          /** Missing in a link from before they could be shown. */
          agents?: SharedAgent[];
      }
    | { kind: "file"; text: string | null; image: string | null }
);

/** A chat that worked for the shared one. */
interface SharedAgent {
    id: string;
    title: string;
    messages: Message[];
    leaf: string | null;
}

/** What of a chat others see. */
export interface Shown {
    /** Thinking and tool calls between two texts in one batch. Missing in older links, which look as the owner has it. */
    work?: "batched" | "each";
    /** A batch is nothing but its summary. */
    line?: boolean;
    thinking: "full" | "summary" | "none";
    tools: "full" | "summaries" | "none";
    /** What the model kept of older messages when the chat was compacted. */
    notes?: boolean;
    versions: boolean;
    raw: boolean;
    agents?: boolean;
}

/** The newest message below this one. */
function endOf(messages: Message[], id: string): string {
    for (let next: Message | undefined; (next = messages.findLast((m) => m.parent_id === id));) {
        id = next.id;
    }

    return id;
}

/** Pictures that stand in a field of their own. Those in texts are looked up when they are drawn. */
const withPictures = (messages: Message[]): Message[] =>
    messages.map((m) => ({
        ...m,
        parts: m.parts.map((p) =>
            p.type === "image"
                ? { ...p, url: givenAddress(p.url) }
                : "images" in p && p.images
                  ? { ...p, images: p.images.map(givenAddress) }
                  : p
        ),
        extras: m.extras?.map((e) => ({ ...e, images: e.images.map(givenAddress) })) ?? null
    }));

export function SharedPage({
    copy,
    download,
    print = false
}: {
    copy: Copy;
    /** Of a file. */
    download?: string;
    /** All of it unfolded, on white. */
    print?: boolean;
}) {
    const [look, setLook] = useState<Appearance>(() => {
        const l = readAppearance(copy.look);

        return { ...l, rainbow: print ? "" : l.rainbow, motion: l.motion && !print, mode: print ? "light" : l.mode };
    });

    const system = useMedia("(prefers-color-scheme: dark)");

    useEffect(() => {
        applyAppearance(look);
        document.title = copy.title;
    }, [look, copy.title]);

    const dark = look.mode === "system" ? system : look.mode === "dark";

    const context = useMemo(
        () => ({
            chartColours: charts(look),
            dark: isDark(look),
            wrapCode: look.wrapCode || print,
            setWrapCode: (wrapCode: boolean) => setLook((l) => ({ ...l, wrapCode }))
        }),
        [look, system, print]
    );

    const agents = copy.kind === "chat" ? (copy.agents ?? []) : [];
    /** The agent that is shown in place of the chat. */
    const [at, setAt] = useState("");

    const agent = agents.find((a) => a.id === at);
    const scroller = useRef<HTMLElement>(null);
    const left = useRef(0);

    const go = useCallback(
        (id: string) =>
            setAt((now) => {
                if (!now) {
                    left.current = scroller.current?.scrollTop ?? 0;
                }

                return id;
            }),
        []
    );

    useLayoutEffect(() => {
        if (scroller.current) {
            scroller.current.scrollTop = at ? 0 : left.current;
        }
    }, [at]);

    // In print all of them follow the chat, so there is nowhere to go.
    const links = useMemo(() => ({ chats: [], open: go, reload: () => {} }), [go]);
    const [notice, setNotice] = useState("");

    useEffect(() => {
        if (notice) {
            const timer = setTimeout(() => setNotice(""), 6000);

            return () => clearTimeout(timer);
        }
    }, [notice]);

    return (
        <LookContext.Provider value={context}>
            <OpenContext.Provider value={print}>
                <ContextMenus>
                    <div className={`copy-page${print ? " printing" : ""}`}>
                        <header>
                            <div>
                                <h1>{copy.title}</h1>
                                <p>
                                    {copy.kind === "chat" ? "A copy of a chat, as it was on " : "Changed on "}
                                    {new Date(copy.at).toLocaleDateString(undefined, {
                                        day: "numeric",
                                        month: "long",
                                        year: "numeric"
                                    })}
                                </p>
                            </div>
                            {download && (
                                <a className="button" href={download} download={copy.title}>
                                    <Icon name="save" size={15} />
                                    Download
                                </a>
                            )}
                            <IconButton
                                icon={dark ? "sun" : "moon"}
                                label={dark ? "Light" : "Dark"}
                                onClick={() => setLook({ ...look, mode: dark ? "light" : "dark" })}
                            />
                        </header>
                        {agents.length > 0 && !print && (
                            <nav className="copy-agents" aria-label="Sub-agents">
                                <button type="button" aria-current={at ? undefined : "page"} onClick={() => go("")}>
                                    <Icon name="chats" size={14} />
                                    <span>{agent ? "Back to the chat" : "The chat"}</span>
                                </button>
                                {agents.map((a) => (
                                    <button
                                        key={a.id}
                                        type="button"
                                        title={a.title}
                                        aria-current={at === a.id ? "page" : undefined}
                                        onClick={() => go(a.id)}
                                    >
                                        <Icon name="robot" size={14} />
                                        <span>{a.title}</span>
                                    </button>
                                ))}
                            </nav>
                        )}
                        <main ref={scroller}>
                            {copy.kind === "chat" ? (
                                <ChatsContext.Provider value={links}>
                                    {agent && (
                                        <h2 className="agent-title">
                                            <Icon name="robot" size={17} />
                                            {agent.title}
                                        </h2>
                                    )}
                                    <SharedChat
                                        key={at}
                                        copy={agent ? { ...copy, messages: agent.messages, leaf: agent.leaf } : copy}
                                        look={look}
                                        onNotice={setNotice}
                                    />
                                    {print &&
                                        agents.map((a) => (
                                            <section key={a.id} className="printed-agent">
                                                <h2 className="agent-title">
                                                    <Icon name="robot" size={17} />
                                                    Sub-agent: {a.title}
                                                </h2>
                                                <SharedChat
                                                    copy={{ ...copy, messages: a.messages, leaf: a.leaf }}
                                                    look={look}
                                                    onNotice={setNotice}
                                                />
                                            </section>
                                        ))}
                                </ChatsContext.Provider>
                            ) : (
                                <div className="shared-file">
                                    {copy.image ? (
                                        <Picture src={copy.image} alt={copy.title} />
                                    ) : /\.(md|markdown)$/i.test(copy.title) ? (
                                        <Markdown text={copy.text ?? ""} />
                                    ) : (
                                        <Code
                                            code={copy.text ?? ""}
                                            label={copy.title.includes(".") ? copy.title.split(".").pop()! : ""}
                                        />
                                    )}
                                </div>
                            )}
                        </main>
                        {notice && (
                            <div className="toast" role="alert">
                                {notice}
                                <IconButton icon="close" label="Dismiss" onClick={() => setNotice("")} />
                            </div>
                        )}
                        <PictureViewer blind onError={setNotice} />
                    </div>
                </ContextMenus>
            </OpenContext.Provider>
        </LookContext.Provider>
    );
}

/** The newest messages of a copy, as others would see them, beside what decides about it. */
export function CopyPreview({ copy, look }: { copy: Copy & { kind: "chat" }; look: Appearance }) {
    const [notice, setNotice] = useState("");

    useEffect(() => {
        if (notice) {
            const timer = setTimeout(() => setNotice(""), 4000);

            return () => clearTimeout(timer);
        }
    }, [notice]);

    const nowhere = useMemo(
        () => ({ chats: [], open: () => setNotice("In the link this opens the sub-agent."), reload: () => {} }),
        []
    );

    return (
        <ChatsContext.Provider value={nowhere}>
            <SharedChat copy={copy} look={look} onNotice={setNotice} newest={30} />
            {notice && (
                <p className="preview-notice" role="status">
                    {notice}
                </p>
            )}
        </ChatsContext.Provider>
    );
}

function SharedChat({
    copy,
    look,
    onNotice,
    newest
}: {
    copy: Copy & { kind: "chat" };
    look: Appearance;
    onNotice: (text: string) => void;
    /** No more than so many messages. */
    newest?: number;
}) {
    const messages = useMemo(() => withPictures(copy.messages), [copy]);
    const [leaf, setLeaf] = useState(copy.leaf);
    const path = useMemo(() => activePath(messages, leaf), [messages, leaf]);
    const versions = useMemo(() => versionsOf(messages), [messages]);

    const actions = useMemo<MessageActions>(() => {
        const no = () => onNotice("This is a copy to read. Nothing in it reaches the model.");

        const never = async () => {
            no();
            return false;
        };

        return {
            edit: never,
            regenerate: no,
            resume: no,
            undoContinue: no,
            branch: no,
            remove: no,
            setEditing: no,
            decide: never,
            send: never,
            plugin: never,
            share: no,
            asGoal: no,
            summarise: never,
            pin: no,
            openPanel: no,
            compose: no,
            activate: (id) => setLeaf(endOf(messages, id)),
            history: () => path,
            notify: onNotice,
            goToCard: (about) => goToCard(about, () => {}),
            openLink: (url) => {
                let target: URL | null = null;

                try {
                    target = new URL(url);
                } catch {
                    /* handled below */
                }

                if (target && /^https?:$/.test(target.protocol)) {
                    window.open(target.href, "_blank", "noopener,noreferrer");
                } else {
                    onNotice("This link was not opened. Only web addresses are allowed.");
                }
            }
        };
    }, [messages, path, onNotice]);

    return (
        <div className="thread">
            {!!newest && path.length > newest && (
                <p className="hint">
                    The preview shows the last {newest} of {path.length} messages.
                </p>
            )}
            {(newest ? path.slice(-newest) : path).map((m) => (
                <Fragment key={m.id}>
                    <MessageView
                        message={m}
                        versions={versions.get(m.id)!}
                        isLast={false}
                        busy={false}
                        found={false}
                        editing={false}
                        models={[]}
                        panel={null}
                        plugins={[]}
                        news={null}
                        thinking={look.thinking === "open" ? "open" : "title"}
                        steps={copy.options.work ? (copy.options.work === "each" ? "shown" : "grouped") : look.steps}
                        showModel
                        actions={actions}
                        copy={copy.options}
                    />
                    {m.compact && <CopiedNotes notes={m.compact} />}
                </Fragment>
            ))}
            {!path.length && <p className="hint">This chat is empty.</p>}
        </div>
    );
}

/** A copy that only its password opens. */
interface Sealed {
    lock: { salt: string; cost: number; private: string };
    data: string;
    look: unknown;
}

interface Answer {
    copy?: Copy;
    sealed?: Sealed;
    wants?: "password" | "login";
    /** For an encrypted one: what the browser needs to make the key from the password. */
    lock?: {
        salt: string;
        cost: number;
    };
}

/** The key of an encrypted link, for as long as this tab is open. It never leaves the browser. */
const keyName = (token: string) => `link-key ${token}`;

/** Opens an encrypted copy here, with the key that is kept in this tab. Null without the right one. */
async function unsealed(token: string, sealed: Sealed): Promise<Copy | null> {
    const kept = sessionStorage.getItem(keyName(token));

    if (!kept) {
        return null;
    }

    const { bytes, open, privateOf } = await import("./unseal");

    try {
        const key = privateOf(sealed.lock.private, bytes(kept));

        const copy = JSON.parse(new TextDecoder().decode(open(key, bytes(sealed.data)))) as Omit<
            Copy & { kind: "chat" },
            "given" | "look"
        > & { given: Record<string, Locked> };

        unlockWith(async (name) => {
            const answer = await fetch(`/api/s/${token}/sealed/${name}`);

            if (!answer.ok) {
                throw new Error("This picture is not there any more.");
            }

            const data = open(key, new Uint8Array(await answer.arrayBuffer()));
            const type = Object.values(copy.given).find((p) => p.name === name)!.type;

            return new Promise((done, failed) => {
                const reader = new FileReader();

                reader.onload = () => done(reader.result as string);
                reader.onerror = () => failed(reader.error);
                reader.readAsDataURL(new Blob([data as BlobPart], { type }));
            });
        });

        return {
            ...copy,
            look: sealed.look,
            given: Object.fromEntries(Object.entries(copy.given).map(([at, p]) => [at, standIn(p)]))
        };
    } catch {
        sessionStorage.removeItem(keyName(token)); // It got another password since.
        return null;
    }
}

/** What someone who opens a shared link sees. */
export function SharedLink({ token }: { token: string }) {
    const [answer, setAnswer] = useState<Answer | null>(null);
    const [problem, setProblem] = useState("");
    const [given] = useState(() => keptKey(token));

    useEffect(() => {
        // The same link with a password, while it is open already.
        const changed = () => void keyAway(token);

        window.addEventListener("hashchange", changed);
        return () => window.removeEventListener("hashchange", changed);
    }, [token]);

    useEffect(() => forgetKey(token), [token]);

    const look = useCallback(() => {
        api<Answer>("GET", `/s/${token}`)
            .then(async (a) => {
                const copy = a.copy ?? (a.sealed ? await unsealed(token, a.sealed) : null);

                if (copy) {
                    showGiven(copy.given);
                }

                setAnswer(copy ? { copy } : a.sealed ? { wants: "password", lock: a.sealed.lock } : a);
            })
            .catch((e: Error) => setProblem(e.message));
    }, [token]);

    useEffect(look, [look]);
    useEffect(() => watch(), []);

    if (problem) {
        return (
            <main className="gate">
                <Icon name="link" size={28} />
                <p role="alert">{problem}</p>
            </main>
        );
    }

    if (!answer) {
        return null;
    }

    if (answer.wants === "login") {
        return <SignIn note="This link is for people who have an account here." onDone={look} />;
    }

    if (answer.wants) {
        return <LinkPassword token={token} key={given} given={given} lock={answer.lock} onOpen={look} />;
    }

    return (
        <SharedPage copy={answer.copy!} download={answer.copy!.kind === "file" ? `/api/s/${token}/file` : undefined} />
    );
}

function LinkPassword({
    token,
    given,
    lock,
    onOpen
}: {
    token: string;
    /** Came with the address, so it is tried at once. */
    given: string;
    lock?: Answer["lock"];
    onOpen: () => void;
}): ReactNode {
    const [busy, setBusy] = useState(false);

    const enter = async (password: string) => {
        if (!lock) {
            return void (await api("POST", `/s/${token}`, { password }));
        }

        const { fromPassword, text } = await import("./unseal");
        const { key, proof } = await fromPassword(password, lock);

        await api("POST", `/s/${token}`, { password: proof }); // The password itself stays here.
        sessionStorage.setItem(keyName(token), text(key));
    };

    const [password, setPassword] = useState("");
    const [error, setError] = useState("");

    const attempt = (password: string) => {
        setBusy(true);

        enter(password)
            .then(onOpen, (problem: Error) => {
                setError(problem.message);
                setPassword("");
            })
            .finally(() => setBusy(false));
    };

    const tried = useRef(false);

    useEffect(() => {
        if (given && !tried.current) {
            tried.current = true;
            attempt(given);
        }
    }, []);

    return (
        <form
            className="unlock"
            onSubmit={(e) => {
                e.preventDefault();
                attempt(password);
            }}
        >
            <Icon name="lock" size={26} />
            <h2>This link has a password</h2>
            <div>
                <input
                    type="password"
                    aria-label="Password of the link"
                    autoFocus
                    autoComplete="off"
                    value={password}
                    onChange={(e) => {
                        setPassword(e.target.value);
                        setError("");
                    }}
                />
                <button type="submit" className="primary" disabled={!password || busy}>
                    {busy ? "Opening…" : "Open"}
                </button>
            </div>
            {lock && (
                <p className="hint">
                    This chat is encrypted. It is opened here in your browser, and the password is not sent anywhere.
                </p>
            )}
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
        </form>
    );
}
