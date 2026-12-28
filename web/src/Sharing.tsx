import { copyText } from "./clipboard";
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { api, download } from "./api";
import { Icon } from "./icons";
import { readAppearance } from "./appearance";
import type { Copy, Shown } from "./SharedPage";
import { Confirm, CopyButton, Dialog, Field, Group, IconButton, Row, Slant, Switch, type ConfirmRequest } from "./ui";
import { People, useMe } from "./Users";
import { Visits } from "./Visits";
import { ago } from "./unread";

export interface Link {
    token: string;
    kind: "chat" | "file";
    target: string;
    name: string;
    access: "open" | "login";
    /** It has a password. */
    locked: boolean;
    /** Its copy is encrypted with that. */
    sealed?: boolean;
    options: Shown;
    messages: number;
    /** Its address at the user's own reverse proxy, while it is open there. */
    at_proxy?: string | null;
    /** How often others opened it, and when last. */
    opened: number;
    opened_at: number | null;
    /** Its owner wants to know. */
    tell: boolean;
    /** Of the locked pictures of an encrypted one, in bytes. */
    size?: number;
    /** Sub-agents that are in it. */
    agents: number;
    created_at: number;
    updated_at: number;
    expires_at: number | null;
    over: boolean;
    /** Its address for the whole internet, while there is one. */
    public: string | null;
    /** Why that does not open on this computer. */
    trouble?: string;
}

type Kind = "workspace" | "folder" | "chat" | "file";

const ACCESS = { open: "Anyone with the link", login: "Signed-in users" };
const WHO = { open: "Anyone", login: "Signed-in" };
const WORK = { batched: "Batched", each: "One by one" };
const BATCH = { open: "Opens", line: "Summary only" };
const THINKING: Record<Shown["thinking"], string> = { full: "Full", summary: "Summary", none: "None" };
const TOOLS: Record<Shown["tools"], string> = { full: "Full", summaries: "Names", none: "None" };

/** What each choice does, and when it is the right one. */
const WHY = {
    access: {
        open: "No account needed. The easiest to send to a friend.",
        login: "Only people with an account on this CalHarness. For things that stay in the house."
    },
    work: {
        batched: "The work between two texts is folded into one line, so the conversation reads well.",
        each: "Every thought and tool call stands in the open, in order. For following exactly how the model got there."
    },
    batch: {
        open: "Readers see what was done, and can open it for what you allow below. A tidy page, with the work still there for the curious.",
        line: "Only what was done, with nothing behind it. For readers who care about the answer and not the steps."
    },
    thinking: {
        full: "Every word the model thought. For showing how it reasons.",
        summary: "One sentence for each thought. The gist, without the rambling.",
        none: "Left out. Keeps the reasoning to yourself."
    },
    tools: {
        full: "What went in and what came out, with paths and file contents. For debugging, or to prove it was done.",
        summaries: "Which tools ran and how it went. Paths, searches and results stay private.",
        none: "Left out. Pictures that a tool made are still shown."
    }
};

const ENDS = [
    ["", "Never"],
    ["1", "After a day"],
    ["7", "After a week"],
    ["30", "After 30 days"],
    ["365", "After a year"],
    ["at", "At a date and time…"]
];

interface End {
    /** Days from now, "at" for the time in `at`, empty for never. */
    after: string;
    /** As the field for a date and time has it, in the time of this place. */
    at: string;
}

const field = (at: number) => {
    const d = new Date(at);

    return new Date(at - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
};

/** Tomorrow, at the next full hour. */
const tomorrow = () => {
    const d = new Date();

    d.setDate(d.getDate() + 1);
    d.setHours(d.getHours() + 1, 0, 0, 0);
    return field(d.getTime());
};

const wrong = (end: End) => {
    if (end.after !== "at") {
        return "";
    }

    const at = new Date(end.at).getTime();

    return Number.isNaN(at)
        ? "Choose a date and a time."
        : at <= Date.now()
          ? "That time is over already."
          : at > Date.now() + 3650 * 86_400_000
            ? "At most ten years from now."
            : "";
};

const until = (end: End) =>
    end.after === "at" ? { until: new Date(end.at).getTime() } : { days: end.after ? Number(end.after) : null };

const START: Shown = {
    work: "batched",
    line: false,
    thinking: "full",
    tools: "full",
    notes: true,
    versions: false,
    raw: false,
    agents: false
};

const remembered = (): Shown => {
    try {
        const kept = JSON.parse(localStorage.getItem("shared-options") ?? "{}");

        if (typeof kept.thinking === "boolean") {
            kept.thinking = kept.thinking ? "full" : "none";
        } // From before there were batches.

        if (kept.tools === "summary") {
            Object.assign(kept, { tools: "full", line: true });
        }

        return { ...START, ...kept };
    } catch {
        return START;
    }
};

/** What cannot be seen in the form counts for nothing. */
const sent = (shown: Shown): Shown =>
    shown.work !== "each" && shown.line ? { ...shown, thinking: "full", tools: "full" } : shown;

const addressOf = (l: Link) => `${location.origin}/s/${l.token}`;

const moment = (at: number) =>
    new Date(at).toLocaleString(undefined, {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit"
    });

const day = (at: number) =>
    new Date(at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

/** Five groups of four, about 100 bits. Without letters that look alike. */
function randomPassword(): string {
    const letters = "abcdefghjkmnpqrstuvwxyz23456789";
    const out: string[] = [];

    while (out.length < 20) {
        for (const n of crypto.getRandomValues(new Uint8Array(32))) {
            if (n < 248 && out.length < 20) {
                out.push(letters[n % letters.length]);
            }
        }
    } // 248 is 8 × 31, so each is as likely.

    return out.join("").replace(/.{4}(?=.)/g, "$&-");
}

/** Passwords of links that were made since this page was loaded. They are kept nowhere else, so later nobody can look them up. */
const passwords = new Map<string, string>();
/** Opens the link without asking. What stands after # is not sent to a server, and the page takes it out of the address at once, see `keyAway`. */
const withPassword = (address: string, password: string) => `${address}#key=${encodeURIComponent(password)}`;

/** How many sub-agents a chat has. */
function useAgents(chat: string): number {
    const [count, setCount] = useState(0);

    useEffect(() => {
        if (chat) {
            api<unknown[]>("GET", `/chats/${chat}/agents`).then(
                (a) => setCount(a.length),
                () => {}
            );
        }
    }, [chat]);

    return count;
}

/** When a link stops working. */
function Ends({ value, onChange }: { value: End; onChange: (next: End) => void }) {
    return (
        <Row name="It stops working" why={wrong(value) || undefined}>
            <select
                aria-label="It stops working"
                value={value.after}
                onChange={(e) => onChange({ after: e.target.value, at: value.at || tomorrow() })}
            >
                {ENDS.map(([n, text]) => (
                    <option key={n} value={n}>
                        {text}
                    </option>
                ))}
            </select>
            {value.after === "at" && (
                <input
                    type="datetime-local"
                    aria-label="Date and time it stops working"
                    min={field(Date.now())}
                    value={value.at}
                    onChange={(e) => onChange({ ...value, at: e.target.value })}
                />
            )}
        </Row>
    );
}

function WhatToShow({ value, agents, onChange }: { value: Shown; agents: number; onChange: (next: Shown) => void }) {
    const whole = value.work === "each" || !value.line;
    const hides = !whole || value.thinking !== "full" || value.tools !== "full";

    return (
        <div className="share-rows">
            <Row name="Steps" why={WHY.work[value.work ?? "batched"]}>
                <Slant
                    label="Steps"
                    options={WORK}
                    value={value.work ?? "batched"}
                    onChange={(work) => onChange({ ...value, work })}
                />
            </Row>
            {value.work !== "each" && (
                <Row name="A batch" why={WHY.batch[value.line ? "line" : "open"]}>
                    <Slant
                        label="A batch"
                        options={BATCH}
                        value={value.line ? "line" : "open"}
                        onChange={(v) => onChange({ ...value, line: v === "line" })}
                    />
                </Row>
            )}
            {whole && (
                <>
                    <Row name="Thinking" why={WHY.thinking[value.thinking]}>
                        <Slant
                            label="Thinking"
                            options={THINKING}
                            value={value.thinking}
                            onChange={(thinking) => onChange({ ...value, thinking })}
                        />
                    </Row>
                    <Row name="Tool calls" why={WHY.tools[value.tools]}>
                        <Slant
                            label="Tool calls"
                            options={TOOLS}
                            value={value.tools}
                            onChange={(tools) => onChange({ ...value, tools })}
                        />
                    </Row>
                </>
            )}
            {agents > 0 && (
                <Switch
                    label={agents === 1 ? "Its sub-agent" : `Its ${agents} sub-agents`}
                    hint="Each one\'s whole chat, to open from where it was started. Your choices above count for them too."
                    checked={!!value.agents}
                    onChange={(on) => onChange({ ...value, agents: on })}
                />
            )}
            <Switch
                label="Notes of compactions"
                hint={
                    hides && value.notes !== false
                        ? "What the model kept of older messages. They can repeat what you hide above."
                        : "What the model kept of older messages when the chat got long."
                }
                checked={value.notes !== false}
                onChange={(notes) => onChange({ ...value, notes })}
            />
            <Switch
                label="Previous and next versions"
                hint="Your retries and edits, to page through. Off shows only the ones you settled on."
                checked={value.versions}
                onChange={(versions) => onChange({ ...value, versions })}
            />
            <Switch
                label="Raw data"
                hint="A button at each message for its source, numbers and attached files in full. For the technical reader. What you hide above stays hidden."
                checked={value.raw}
                onChange={(raw) => onChange({ ...value, raw })}
            />
        </div>
    );
}

/** Only once it is needed: it draws whole messages. */
const CopyPreview = lazy(() => import("./SharedPage").then((m) => ({ default: m.CopyPreview })));

/** What others would see with these choices. The server makes it, just as for the link. */
function Preview({ id, shown }: { id: string; shown: Shown }) {
    const [copy, setCopy] = useState<(Copy & { kind: "chat" }) | null>(null);
    const [error, setError] = useState("");

    const pane = useRef<HTMLDivElement>(null);
    const first = useRef(true);

    const wanted = JSON.stringify(sent(shown));

    useEffect(() => {
        let over = false;

        const timer = setTimeout(
            () => {
                api<{ copy: Copy & { kind: "chat" } }>("POST", `/chats/${id}/copy.json`, {
                    options: JSON.parse(wanted)
                }).then(
                    (r) => {
                        if (!over) {
                            setCopy(r.copy);
                            setError("");
                        }
                    },
                    (e: Error) => {
                        if (!over) {
                            setError(e.message);
                        }
                    }
                );
            },
            first.current ? 0 : 200
        );

        first.current = false;

        return () => {
            over = true;
            clearTimeout(timer);
        };
    }, [id, wanted]);

    const look = useMemo(() => readAppearance(copy?.look), [copy]);

    return (
        <section className="share-preview" aria-label="Preview">
            <header>
                <Icon name="eye" size={14} />
                Preview
            </header>
            <div ref={pane} tabIndex={0}>
                {error ? (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                ) : (
                    copy && (
                        <Suspense fallback={null}>
                            <CopyPreview copy={copy} look={look} />
                        </Suspense>
                    )
                )}
            </div>
        </section>
    );
}

/** Everything about letting others see something. */
export function ShareDialog({
    kind,
    id,
    name,
    visits,
    onClose
}: {
    kind: Kind;
    id: string;
    name: string;
    /** The link whose visits are open at once. */
    visits?: string;
    onClose: () => void;
}) {
    const tabs = [
        ...(kind === "chat" || kind === "file" ? ["link" as const] : []),
        ...(kind === "chat" ? ["file" as const] : []),
        ...(kind !== "file" ? ["people" as const] : [])
    ];

    const [tab, setTab] = useState(tabs[0]);
    const [adding, setAdding] = useState(false);
    const large = kind === "chat" && (tab === "file" || (tab === "link" && adding));
    const names = { link: "Link", file: "HTML or PDF", people: "People here" };

    return (
        <Dialog title={`Share “${name}”`} className={`share-dialog${large ? " with-preview" : ""}`} onClose={onClose}>
            {tabs.length > 1 && (
                <div className="share-tabs" role="tablist">
                    {tabs.map((t) => (
                        <button key={t} type="button" role="tab" aria-selected={t === tab} onClick={() => setTab(t)}>
                            <Icon name={t === "link" ? "link" : t === "file" ? "save" : "user"} size={15} />
                            {names[t]}
                        </button>
                    ))}
                </div>
            )}
            {tab === "link" && kind !== "workspace" && kind !== "folder" && (
                <Links kind={kind} id={id} adding={adding} onAdd={setAdding} visits={visits} />
            )}
            {tab === "file" && <AsFile id={id} />}
            {tab === "people" && kind !== "file" && <People kind={kind} id={id} />}
        </Dialog>
    );
}

function LinkRow({
    link: l,
    onChange,
    onError,
    proxy,
    named = false,
    visits = false
}: {
    /** What public links start with, if there is a proxy. */
    proxy?: string | null;
    /** Its visits are open at once. */
    visits?: boolean;
    link: Link;
    onChange: (links: Link[]) => void;
    onError: (text: string) => void;
    /** Says what it is to. */
    named?: boolean;
}) {
    const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
    const [busy, setBusy] = useState(false);
    const [opening, setOpening] = useState(false);
    const [who, setWho] = useState(visits);
    const [end, setEnd] = useState<End | null>(null);
    const { computer } = useMe();

    const publish = (on: boolean, again = false) => {
        setOpening(on);
        act(api<{ links: Link[] }>("POST", `/links/${l.token}/public`, { on, again }).finally(() => setOpening(false)));
    };

    const atProxy = (on: boolean) => act(api<{ links: Link[] }>("POST", `/links/${l.token}/proxy`, { on }));

    const act = (work: Promise<{ links: Link[] }>) => {
        setBusy(true);

        void work
            .then(
                (r) => onChange(r.links),
                (e: Error) => onError(e.message)
            )
            .finally(() => setBusy(false));
    };

    const askPublic = () =>
        setConfirm({
            title: "Open this link to the internet?",
            action: "Open it",
            text: `${l.locked ? "Whoever has the address and the password can read it from anywhere." : "Whoever has the address can read it from anywhere, without a password."} Only this link can be reached, not CalHarness itself. It goes through Cloudflare, with an address that ends when you stop it or CalHarness closes. The first time, Cloudflare's program for it is downloaded (about 60 MB).`,
            run: () => publish(true)
        });

    const facts = [
        l.locked ? `${ACCESS[l.access]}, with a password${l.sealed ? ", encrypted" : ""}` : ACCESS[l.access],
        ...(l.kind === "chat"
            ? [
                  `${l.messages} message${l.messages === 1 ? "" : "s"} as of ${day(l.updated_at)}`,
                  ...(l.agents ? [`${l.agents} sub-agent${l.agents === 1 ? "" : "s"}`] : []),
                  ...(l.size ? [`${(l.size / 1e6).toFixed(1)} MB of pictures`] : [])
              ]
            : []),
        l.over ? "Over" : l.expires_at ? `until ${moment(l.expires_at)}` : ""
    ].filter(Boolean);

    return (
        <li className={l.over ? "over" : ""}>
            <Icon name={l.locked ? "lock" : l.access === "login" ? "user" : "link"} size={16} />
            <span>
                {named && <b>{l.name ?? "Deleted"}</b>}
                <a href={addressOf(l)} target="_blank" rel="noreferrer">
                    {addressOf(l)}
                </a>
                <small>{facts.join(", ")}</small>
                <button type="button" className="visited" aria-expanded={who} onClick={() => setWho(!who)}>
                    <Icon name={who ? "down" : "right"} size={12} />
                    {l.opened
                        ? `Opened ${l.opened === 1 ? "once" : `${l.opened} times`}, last ${ago(l.opened_at ?? 0)}`
                        : "Not opened yet"}
                </button>
                {opening && (
                    <small role="status">Opening a way in through Cloudflare. The first time takes a minute…</small>
                )}
            </span>
            <CopyButton label="Copy the link" text={() => addressOf(l)} />
            {computer && l.access !== "login" && !l.over && (
                <>
                    {proxy && !l.at_proxy && (
                        <IconButton
                            icon="globe"
                            size={15}
                            label={`Open it to the internet at ${proxy.replace(/^https?:\/\//, "")}`}
                            disabled={busy}
                            onClick={() => atProxy(true)}
                        />
                    )}
                    {!l.public && (
                        <IconButton
                            icon={proxy ? "bolt" : "globe"}
                            size={15}
                            label={`Open it to the internet for a while${proxy ? ", through Cloudflare" : ""}`}
                            disabled={busy}
                            onClick={askPublic}
                        />
                    )}
                </>
            )}
            {l.kind === "chat" && (
                <IconButton
                    icon="retry"
                    size={15}
                    label={
                        l.public
                            ? "Update it to the chat as it is now, for both addresses"
                            : "Update it to the chat as it is now"
                    }
                    disabled={busy}
                    onClick={() => act(api("PATCH", `/links/${l.token}`, { update: true }))}
                />
            )}
            <IconButton
                icon="clock"
                size={15}
                label="Change when it stops working"
                disabled={busy}
                onClick={() =>
                    setEnd(
                        end
                            ? null
                            : l.expires_at && !l.over
                              ? { after: "at", at: field(l.expires_at) }
                              : { after: l.over ? "at" : "", at: tomorrow() }
                    )
                }
            />
            <IconButton
                icon="trash"
                size={15}
                label="Take the link back"
                disabled={busy}
                onClick={() =>
                    setConfirm({
                        title: "Take this link back?",
                        action: "Take back",
                        text: `It stops working at once, for everyone who has it.${l.public ? " So does its address on the internet." : ""}`,
                        run: () => act(api("DELETE", `/links/${l.token}`))
                    })
                }
            />
            {who && (
                <Visits
                    token={l.token}
                    tell={l.tell}
                    onError={onError}
                    onTell={(tell) => act(api("PATCH", `/links/${l.token}`, { tell }))}
                />
            )}
            {l.locked && passwords.has(l.token) && (
                <div className="link-key">
                    <Icon name="lock" size={14} />
                    <code>{passwords.get(l.token)}</code>
                    <CopyWords text={passwords.get(l.token)!} label="Copy password" />
                    <CopyWords
                        text={withPassword(l.at_proxy ?? l.public ?? addressOf(l), passwords.get(l.token)!)}
                        label="Copy link with password"
                    />
                    <small>Shown until you reload the page. The link with the password opens without asking.</small>
                </div>
            )}
            {end && (
                <form
                    className="link-end"
                    onSubmit={(e) => {
                        e.preventDefault();

                        act(
                            api<{ links: Link[] }>("PATCH", `/links/${l.token}`, until(end)).then((r) => {
                                setEnd(null);
                                return r;
                            })
                        );
                    }}
                >
                    <Ends value={end} onChange={setEnd} />
                    <footer>
                        <button type="button" onClick={() => setEnd(null)}>
                            Cancel
                        </button>
                        <button type="submit" className="primary" disabled={busy || !!wrong(end)}>
                            Save
                        </button>
                    </footer>
                </form>
            )}
            {l.at_proxy && (
                <div className="public-link">
                    <Icon name="globe" size={16} />
                    <a href={l.at_proxy} target="_blank" rel="noreferrer">
                        {l.at_proxy.replace(/^https?:\/\//, "")}
                    </a>
                    <CopyPublic address={l.at_proxy} />
                    <button type="button" className="stop-public" disabled={busy} onClick={() => atProxy(false)}>
                        Close it there
                    </button>
                </div>
            )}
            {l.public && (
                <div className="public-link">
                    <Icon name="globe" size={16} />
                    <a href={l.public} target="_blank" rel="noreferrer">
                        {l.public.replace("https://", "")}
                    </a>
                    <CopyPublic address={l.public} />
                    <button
                        type="button"
                        className="new-address"
                        disabled={busy}
                        title="For when this address does not work"
                        onClick={() =>
                            setConfirm({
                                title: "Get a new address?",
                                action: "New address",
                                text: "The tunnel is opened again with another address. The one there is now stops working, also for other links that are open to the internet.",
                                run: () => publish(true, true)
                            })
                        }
                    >
                        New address
                    </button>
                    <button
                        type="button"
                        className="stop-public"
                        disabled={busy}
                        onClick={() =>
                            setConfirm({
                                title: "Close this address?",
                                action: "Close it",
                                text: "Nobody can open the link from the internet any more. If you open it again later, it can get another address, so you would have to send that to everyone again.",
                                run: () => publish(false)
                            })
                        }
                    >
                        <Icon name="stop" size={13} />
                        Stop
                    </button>
                    {l.trouble && <small role="status">{l.trouble}</small>}
                </div>
            )}
            {confirm && <Confirm request={confirm} onClose={() => setConfirm(null)} />}
        </li>
    );
}

function CopyWords({ text, label }: { text: string; label: string }) {
    const [copied, setCopied] = useState(false);

    useEffect(() => {
        if (copied) {
            const timer = setTimeout(() => setCopied(false), 1500);

            return () => clearTimeout(timer);
        }
    }, [copied]);

    return (
        <button
            type="button"
            onClick={() =>
                void copyText(text).then(
                    () => setCopied(true),
                    () => {}
                )
            }
        >
            <Icon name={copied ? "check" : "copy"} size={14} />
            {copied ? "Copied" : label}
        </button>
    );
}

function CopyPublic({ address }: { address: string }) {
    const [copied, setCopied] = useState(false);

    useEffect(() => {
        if (copied) {
            const timer = setTimeout(() => setCopied(false), 1500);

            return () => clearTimeout(timer);
        }
    }, [copied]);

    return (
        <button
            type="button"
            className="copy-public"
            aria-label="Copy the public address"
            onClick={() =>
                void copyText(address).then(
                    () => setCopied(true),
                    () => {}
                )
            }
        >
            <Icon name={copied ? "check" : "copy"} size={14} />
            {copied ? "Copied" : "Copy"}
        </button>
    );
}

function Links({
    kind,
    id,
    adding,
    onAdd,
    visits
}: {
    visits?: string;
    kind: "chat" | "file";
    id: string;
    adding: boolean;
    onAdd: (on: boolean) => void;
}) {
    const [links, setLinks] = useState<Link[] | null>(null);
    const [error, setError] = useState("");
    const [access, setAccess] = useState<Link["access"]>("open");
    const [locked, setLocked] = useState(false);
    const [sealed, setSealed] = useState(false);
    const [password, setPassword] = useState("");
    const [visible, setVisible] = useState(false);
    const [end, setEnd] = useState<End>({ after: "", at: "" });
    const [shown, setShown] = useState(remembered);
    const [made, setMade] = useState("");

    const [proxy, setProxy] = useState<string | null>(null);
    const [outside, setOutside] = useState(localStorage.getItem("share-outside") === "on");

    const agents = useAgents(kind === "chat" ? id : "");

    useEffect(() => {
        api<{ links: Link[]; proxy: string | null }>("GET", `/links?kind=${kind}&target=${id}`).then(
            (r) => {
                setLinks(r.links);
                setProxy(r.proxy);
            },
            (e: Error) => setError(e.message)
        );
    }, [kind, id]);

    const least = sealed && kind === "chat" ? 8 : 4;

    const make = () => {
        setError("");

        if (kind === "chat") {
            localStorage.setItem("shared-options", JSON.stringify(shown));
        }

        api<{ token: string; links: Link[] }>("POST", "/links", {
            kind,
            target: id,
            access,
            password: locked ? password : null,
            sealed: locked && sealed && kind === "chat",
            ...until(end),
            options: sent(shown)
        }).then(
            async (r) => {
                let all = r.links;

                if (proxy) {
                    localStorage.setItem("share-outside", outside ? "on" : "off");
                }

                if (proxy && outside && access === "open") {
                    await api<{ links: Link[] }>("POST", `/links/${r.token}/proxy`, { on: true }).then(
                        (next) => {
                            all = next.links;
                        },
                        (e: Error) => setError(e.message)
                    );
                }

                setLinks(all);

                if (locked) {
                    passwords.set(r.token, password);
                }

                setPassword("");
                setVisible(false);

                const copied = await copyText(
                    all.find((l) => l.token === r.token)?.at_proxy ?? `${location.origin}/s/${r.token}`
                ).then(
                    () => true,
                    () => false
                );

                setMade(copied ? "The link is made and copied." : "The link is made.");
                onAdd(false);
            },
            (e: Error) => setError(e.message)
        );
    };

    if (!adding) {
        return (
            <div className="share-list">
                {!!links?.length && (
                    <ul className="links" aria-label="Links">
                        {links.map((l) => (
                            <LinkRow
                                key={l.token}
                                link={l}
                                proxy={proxy}
                                visits={l.token === visits}
                                onChange={(all) => {
                                    setLinks(all);
                                    setMade("");
                                }}
                                onError={setError}
                            />
                        ))}
                    </ul>
                )}
                {links && !links.length && <p className="hint">There is no link to this {kind} yet.</p>}
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                <footer>
                    {made && (
                        <span className="hint" role="status">
                            {made}
                        </span>
                    )}
                    <button
                        type="button"
                        className="primary"
                        onClick={() => {
                            setMade("");
                            setError("");
                            onAdd(true);
                        }}
                    >
                        <Icon name="plus" size={14} />
                        Add a new one
                    </button>
                </footer>
            </div>
        );
    }

    const form = (
        <form
            onSubmit={(e) => {
                e.preventDefault();
                make();
            }}
        >
            <div className="share-rows">
                <Row name="Who can open it" why={WHY.access[access]}>
                    <Slant label="Who can open it" options={WHO} value={access} onChange={setAccess} />
                </Row>
                <Ends value={end} onChange={setEnd} />
                {proxy && access === "open" && (
                    <Switch
                        label="Open to the internet"
                        hint={`At ${proxy.replace(/^https?:\/\//, "")}, until you close it there or the link ends.`}
                        checked={outside}
                        onChange={setOutside}
                    />
                )}
                <Switch label="Ask for a password" checked={locked} onChange={setLocked} />
                {locked && (
                    <Field
                        label="Password of the link"
                        hint={`At least ${least} characters. You can copy it once the link is made, but not look it up later.`}
                    >
                        <span className="link-password">
                            <input
                                aria-label="Password of the link"
                                type={visible ? "text" : "password"}
                                autoComplete="new-password"
                                spellCheck={false}
                                value={password}
                                onChange={(e) => setPassword(e.target.value)}
                            />
                            <IconButton
                                icon={visible ? "eyeOff" : "eye"}
                                size={15}
                                label={visible ? "Hide the password" : "Show the password"}
                                onClick={() => setVisible(!visible)}
                            />
                            <button
                                type="button"
                                onClick={() => {
                                    setPassword(randomPassword());
                                    setVisible(true);
                                }}
                            >
                                Random
                            </button>
                        </span>
                    </Field>
                )}
                {locked && kind === "chat" && (
                    <Switch
                        label="Encrypt the shared copy"
                        hint={
                            sealed
                                ? "Text and pictures are opened in the reader's browser, without sending the password. Nobody on the way can read along, Cloudflare included. If the password is forgotten, make a new link. The chat itself stays as it is on this computer."
                                : undefined
                        }
                        checked={sealed}
                        onChange={setSealed}
                    />
                )}
            </div>
            {kind === "chat" && <WhatToShow agents={agents} value={shown} onChange={setShown} />}
            <p className="hint">
                {kind === "chat"
                    ? "It shows the chat as it is now, until you update it."
                    : "It shows the file as it is at that time, also after changes."}{" "}
                {proxy ? "" : "To send it outside your network, press the globe beside the link once it is made."}
            </p>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <footer>
                <button
                    type="button"
                    onClick={() => {
                        setError("");
                        onAdd(false);
                    }}
                >
                    Back
                </button>
                <button
                    type="submit"
                    className="primary"
                    disabled={(locked && password.length < least) || !!wrong(end)}
                >
                    Make a link
                </button>
            </footer>
        </form>
    );

    return kind === "chat" ? (
        <div className="share-new">
            {form}
            <Preview id={id} shown={shown} />
        </div>
    ) : (
        form
    );
}

function AsFile({ id }: { id: string }) {
    const [shown, setShown] = useState(remembered);
    const [busy, setBusy] = useState("");
    const [error, setError] = useState("");
    const agents = useAgents(id);

    const save = async (kind: "html" | "pdf") => {
        localStorage.setItem("shared-options", JSON.stringify(shown));
        setBusy(kind);
        setError("");

        try {
            await download(`/chats/${id}/copy.${kind}`, { options: sent(shown) }, `chat.${kind}`);
        } catch (e) {
            setError((e as Error).message);
        }

        setBusy("");
    };

    return (
        <div className="share-new">
            <form onSubmit={(e) => e.preventDefault()}>
                <WhatToShow agents={agents} value={shown} onChange={setShown} />
                <p className="hint">
                    The HTML file holds everything it needs, also the pictures, and works without CalHarness. In the PDF
                    all that is shown is unfolded, and other versions are not in it.
                </p>
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                <footer>
                    <button type="button" disabled={!!busy} onClick={() => void save("pdf")}>
                        {busy === "pdf" ? "Printing…" : "Export as PDF"}
                    </button>
                    <button type="button" className="primary" disabled={!!busy} onClick={() => void save("html")}>
                        {busy === "html" ? "Writing…" : "Export as HTML"}
                    </button>
                </footer>
            </form>
            <Preview id={id} shown={shown} />
        </div>
    );
}

/** All links of this user, in the settings. */
export function LinksGroup() {
    const [links, setLinks] = useState<Link[] | null>(null);
    const [error, setError] = useState("");
    const [proxy, setProxy] = useState<string | null>(null);

    const load = () =>
        api<{ links: Link[]; proxy: string | null }>("GET", "/links").then(
            (r) => {
                setLinks(r.links);
                setProxy(r.proxy);
            },
            (e: Error) => setError(e.message)
        );

    useEffect(() => void load(), []);
    return (
        <Group title="Shared links">
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            {links?.length ? (
                <ul className="links">
                    {links.map((l) => (
                        <LinkRow
                            key={l.token}
                            link={l}
                            proxy={proxy}
                            named
                            onChange={() => void load()}
                            onError={setError}
                        />
                    ))}
                </ul>
            ) : (
                links && (
                    <p className="hint">
                        You have shared nothing with a link. Choose Share in the menu of a chat, or on the page of a
                        file in the Library.
                    </p>
                )
            )}
        </Group>
    );
}
