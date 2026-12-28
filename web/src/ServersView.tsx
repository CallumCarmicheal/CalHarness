import { OwnTextsButton } from "./OwnTexts";
import { openOwnTexts } from "./telling";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import { serverFrom } from "./serverText";
import type { Server, ServerList } from "./types";
import { Confirm, Field, Switch, type ConfirmRequest } from "./ui";
import { WEB_CHANGED } from "./WebAccess";

const STATUS: Record<string, string> = {
    ready: "Ready",
    starting: "Starting…",
    retrying: "Trying again",
    failed: "Failed",
    stopped: "Stopped",
    off: "Off",
    invalid: "Not valid"
};

const EXAMPLE = 'uvx mcp-server-fetch\n\nor https://example.com/mcp\n\nor { "mcpServers": { … } }';

type Run = (work: Promise<ServerList>) => Promise<boolean>;

function ConfigEditor({ server, run }: { server: Server; run: Run }) {
    const saved = JSON.stringify(server.config ?? { command: "" }, null, 2);
    const [text, setText] = useState(saved);

    return (
        <details>
            <summary>Configuration</summary>
            <textarea
                aria-label={`Configuration of ${server.title}`}
                rows={Math.min(16, text.split("\n").length + 1)}
                value={text}
                spellCheck={false}
                onChange={(e) => setText(e.target.value)}
            />
            <div className="editor-buttons">
                <button
                    type="button"
                    disabled={text === saved}
                    onClick={() => run(api("PUT", `/servers/${encodeURIComponent(server.id)}`, { json: text }))}
                >
                    Save and restart
                </button>
                <span className="hint">Values shown as •••••• are hidden. Leave them as they are to keep them.</span>
            </div>
        </details>
    );
}

type Tool = Server["tools"][number];

const matches = (tool: Tool, words: string[]) =>
    words.every((w) => `${tool.name} ${tool.description}`.toLowerCase().includes(w));

/** A switch turns a tool off for every chat. Turning it on again brings back whether it asks. */
function Tools({ server, run, words }: { server: Server; run: Run; words: string[] }) {
    const set = (tools: Tool[], policy: string) =>
        void run(api("PUT", "/permissions", { server: server.id, tools: tools.map((t) => t.name), policy }));

    const { tools } = server;

    const on = tools.filter((t) => t.policy !== "deny");
    const free = tools.filter((t) => t.policy === "allow");

    return (
        <>
            {tools.length > 1 && !words.length && (
                <div className="bulk" role="group" aria-label={`All tools of ${server.title}`}>
                    <button type="button" disabled={on.length === tools.length} onClick={() => set(tools, "on")}>
                        All on
                    </button>
                    <button type="button" disabled={!on.length} onClick={() => set(tools, "deny")}>
                        All off
                    </button>
                    <button type="button" disabled={!free.length} onClick={() => set(free, "ask")}>
                        Always ask
                    </button>
                </div>
            )}
            <ul className="tool-list">
                {tools
                    .filter((t) => matches(t, words))
                    .map((tool) => (
                        <li key={tool.name} className={tool.policy === "deny" ? "off" : ""}>
                            <div>
                                <strong>{tool.name}</strong>
                                <small title={tool.description}>{tool.description.trim().split("\n")[0]}</small>
                            </div>
                            {
                                /* A question is its own approval. */
                                tool.policy !== "deny" && server.id !== "user" && (
                                    <select
                                        aria-label={`Permission for ${tool.name}`}
                                        value={tool.policy}
                                        onChange={(e) => set([tool], e.target.value)}
                                    >
                                        <option value="ask">Ask first</option>
                                        <option value="allow">Always allow</option>
                                    </select>
                                )
                            }
                            {tool.policy !== "deny" && (
                                <select
                                    className="wait"
                                    aria-label={`How long ${tool.name} waits for you`}
                                    title="How long it waits for your answer"
                                    value={tool.limit ?? ""}
                                    onChange={(e) =>
                                        void run(
                                            api("PUT", "/permissions", {
                                                server: server.id,
                                                tools: [tool.name],
                                                limit: e.target.value === "" ? null : Number(e.target.value)
                                            })
                                        )
                                    }
                                >
                                    <option value="">Waits as in general</option>
                                    {[...new Set([0, 30, 60, 300, 900, 3600, ...(tool.limit ? [tool.limit] : [])])]
                                        .sort((a, b) => a - b)
                                        .map((s) => (
                                            <option key={s} value={s}>
                                                {s === 0
                                                    ? "Waits for ever"
                                                    : `Waits ${s % 60 ? `${s} s` : `${s / 60} min`}`}
                                            </option>
                                        ))}
                                </select>
                            )}
                            <input
                                type="checkbox"
                                role="switch"
                                aria-label={`Use ${tool.name}`}
                                checked={tool.policy !== "deny"}
                                onChange={(e) => set([tool], e.target.checked ? "on" : "deny")}
                            />
                        </li>
                    ))}
            </ul>
        </>
    );
}

function ServerRow({
    server,
    run,
    onRemove,
    words
}: {
    server: Server;
    run: Run;
    onRemove: () => void;
    words: string[];
}) {
    const [unfolded, setUnfolded] = useState(false);
    const path = `/servers/${encodeURIComponent(server.id)}`;
    const option = (changes: object) => void run(api("PATCH", path, changes));
    const bad = ["retrying", "failed", "invalid"].includes(server.status);
    const { tools } = server;

    const on = tools.filter((t) => t.policy !== "deny").length;
    const free = tools.filter((t) => t.policy === "allow").length;

    const open = unfolded || words.length > 0;

    return (
        <section className={`server ${server.enabled ? "" : "off"}`} data-server={server.id} aria-label={server.title}>
            <header>
                <button type="button" className="fold" aria-expanded={open} onClick={() => setUnfolded(!open)}>
                    <Icon name={open ? "down" : "right"} size={13} />
                    <strong>{server.title}</strong>
                    <span className={`server-status ${bad ? "failed" : ""}`}>{STATUS[server.status]}</span>
                    <span className="amount">
                        {[
                            tools.length &&
                                `${on === tools.length ? on : `${on} of ${tools.length}`} ${tools.length === 1 ? "tool" : "tools"}`,
                            free && `${free} without asking`,
                            server.tokens && `~${server.tokens.toLocaleString()} tokens`
                        ]
                            .filter(Boolean)
                            .join(" · ")}
                    </span>
                </button>
                <button
                    type="button"
                    className="everywhere"
                    aria-pressed={server.by_default}
                    disabled={!server.enabled}
                    title="A chat can still choose its own tools."
                    onClick={() => option({ by_default: !server.by_default })}
                >
                    {server.by_default ? "In every chat" : "Only where chosen"}
                </button>
                <input
                    type="checkbox"
                    role="switch"
                    aria-label={`Turn on ${server.title}`}
                    checked={server.enabled}
                    onChange={(e) => option({ enabled: e.target.checked })}
                />
            </header>
            <div hidden={!open}>
                {server.error && <p className="outcome error">{server.error}</p>}
                {tools.length > 0 ? (
                    <Tools server={server} run={run} words={words} />
                ) : (
                    <p className="hint">{server.enabled ? "It has no tools yet." : "Turn it on to see its tools."}</p>
                )}
                <details className="more" open={bad || undefined}>
                    <summary>{server.kind === "mcp" ? "Server settings" : "More"}</summary>
                    <div>
                        {server.notes && (
                            <Switch
                                label="Give the model this server's notes"
                                hint={server.notes.slice(0, 300) + (server.notes.length > 300 ? "…" : "")}
                                checked={server.use_notes}
                                onChange={(v) => option({ notes: v })}
                            />
                        )}
                        {server.kind === "mcp" && server.enabled && (
                            <OwnTextsButton source={server.id} state={server.texts} onOpen={openOwnTexts} />
                        )}
                        <Field
                            label="How the model learns about these tools"
                            hint="By name takes far less context, but costs an extra step before a tool is used. Automatic does this when tools fill more than a tenth of the context."
                        >
                            <select value={server.loading} onChange={(e) => option({ loading: e.target.value })}>
                                <option value="auto">Automatic</option>
                                <option value="always">In full, always</option>
                                <option value="demand">By name, details on demand</option>
                            </select>
                        </Field>
                        {server.kind === "mcp" && (
                            <ConfigEditor key={JSON.stringify(server.config)} server={server} run={run} />
                        )}
                        {server.output && (
                            <details open={bad}>
                                <summary>Error output</summary>
                                <pre tabIndex={0}>{server.output}</pre>
                            </details>
                        )}
                        {server.kind === "mcp" && (
                            <div className="editor-buttons">
                                {server.enabled && server.status !== "invalid" && (
                                    <button type="button" onClick={() => run(api("POST", `${path}/restart`))}>
                                        Restart
                                    </button>
                                )}
                                <button type="button" onClick={onRemove}>
                                    Remove
                                </button>
                            </div>
                        )}
                    </div>
                </details>
            </div>
        </section>
    );
}

interface Found {
    name: string;
    config: object | null;
    problem: string;
}

function Import({ run, onDone }: { run: Run; onDone: () => void }) {
    const [found, setFound] = useState<Found[] | null>(null);
    const [chosen, setChosen] = useState<string[]>([]);
    const [error, setError] = useState("");

    useEffect(() => {
        api<Found[]>("GET", "/servers/import").then(setFound, (e: Error) => setError(e.message));
    }, []);

    if (error) {
        return <p className="outcome error">{error}</p>;
    }

    if (!found) {
        return null;
    }

    if (!found.length) {
        return <p className="hint">No servers were found in LM Studio.</p>;
    }

    return (
        <section className="add-server" aria-label="Import from LM Studio">
            <p className="hint">
                Each server is a program or address that runs with your rights. Choose the ones to copy; LM Studio's own
                list is not changed.
            </p>
            {found.filter((f) => !f.problem).length > 1 && (
                <div>
                    <button
                        type="button"
                        className="link"
                        onClick={() => setChosen(found.filter((f) => !f.problem).map((f) => f.name))}
                    >
                        Choose all
                    </button>
                </div>
            )}
            {found.map((f) => (
                <div key={f.name} className="found">
                    <label className="check">
                        <input
                            type="checkbox"
                            disabled={!!f.problem}
                            checked={chosen.includes(f.name)}
                            onChange={(e) =>
                                setChosen(e.target.checked ? [...chosen, f.name] : chosen.filter((n) => n !== f.name))
                            }
                        />
                        <span>
                            {f.name}
                            {f.problem && <small>{f.problem}</small>}
                        </span>
                    </label>
                    {f.config && <pre tabIndex={0}>{JSON.stringify(f.config, null, 1)}</pre>}
                </div>
            ))}
            <div className="editor-buttons">
                <button
                    type="button"
                    className="primary"
                    disabled={!chosen.length}
                    onClick={async () => {
                        if (await run(api("POST", "/servers/import", { names: chosen }))) {
                            onDone();
                        }
                    }}
                >
                    Add {chosen.length || ""} {chosen.length === 1 ? "server" : "servers"}
                </button>
                <button type="button" onClick={onDone}>
                    Cancel
                </button>
            </div>
        </section>
    );
}

export function ServersView() {
    const [list, setList] = useState<ServerList | null>(null);
    const [error, setError] = useState("");
    const [adding, setAdding] = useState<"paste" | "import" | null>(null);
    const [text, setText] = useState("");
    const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);

    const [query, setQuery] = useState("");
    // An answer to a question from before a change would show the old state for a moment.
    const changes = useRef(0);

    const run = useCallback<Run>((work) => {
        changes.current++;
        return work.then(
            (next) => {
                changes.current++;
                setList(next);
                setError("");
                window.dispatchEvent(new Event(WEB_CHANGED));
                return true;
            },
            (e: Error) => {
                setError(e.message);
                return false;
            }
        );
    }, []);

    useEffect(() => {
        void run(api("GET", "/servers"));

        const timer = setInterval(() => {
            const now = changes.current;

            api<ServerList>("GET", "/servers").then(
                (next) => {
                    if (now === changes.current) {
                        setList(next);
                    }
                },
                () => {}
            );
        }, 2000);

        return () => clearInterval(timer);
    }, [run]);

    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const many = (list?.servers.reduce((n, s) => n + s.tools.length, 0) ?? 0) > 8;
    const shown = list?.servers.filter((s) => !words.length || s.tools.some((t) => matches(t, words)));
    const made = serverFrom(text);

    return (
        <div className="page">
            <div className="servers">
                {many && (
                    <div className="search">
                        <Icon name="search" size={15} />
                        <input
                            type="search"
                            aria-label="Find a tool"
                            placeholder="Find a tool"
                            value={query}
                            onChange={(e) => setQuery(e.target.value)}
                            onKeyDown={(e) => {
                                if (e.key === "Escape" && query) {
                                    e.preventDefault();
                                    e.stopPropagation();
                                    setQuery("");
                                }
                            }}
                        />
                    </div>
                )}
                {!!words.length && !shown?.length && <p className="hint">No tool matches.</p>}
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                {list?.problem && (
                    <p className="outcome error" role="alert">
                        {list.problem}
                    </p>
                )}
                {shown?.map((s) => (
                    <ServerRow
                        key={s.id}
                        server={s}
                        run={run}
                        words={words}
                        onRemove={() =>
                            setConfirm({
                                title: `Remove ${s.title}?`,
                                action: "Remove",
                                text: "Its configuration and permissions are deleted from CalHarness. This cannot be undone.",
                                run: () => void run(api("DELETE", `/servers/${encodeURIComponent(s.id)}`))
                            })
                        }
                    />
                ))}
                {!adding && (
                    <div className="editor-buttons">
                        <button type="button" onClick={() => setAdding("paste")}>
                            Add a server
                        </button>
                        <button type="button" onClick={() => setAdding("import")}>
                            Import from LM Studio
                        </button>
                    </div>
                )}
                {adding === "import" && <Import run={run} onDone={() => setAdding(null)} />}
                {adding === "paste" && (
                    <section className="add-server" aria-label="Add a server">
                        <label className="field">
                            <span>Paste a command, an address or JSON</span>
                            <textarea
                                rows={5}
                                value={text}
                                placeholder={EXAMPLE}
                                spellCheck={false}
                                autoFocus
                                onChange={(e) => setText(e.target.value)}
                            />
                            <small>
                                It starts right away and runs with your rights, so only add servers you trust.
                            </small>
                        </label>
                        {made && (
                            <div className="made-server">
                                <small>
                                    This will be added as <b>{made.name}</b>:
                                </small>
                                <pre>{made.json}</pre>
                            </div>
                        )}
                        <div className="editor-buttons">
                            <button
                                type="button"
                                className="primary"
                                disabled={!text.trim()}
                                onClick={async () => {
                                    if (await run(api("POST", "/servers", { json: made?.json ?? text }))) {
                                        setAdding(null);
                                        setText("");
                                    }
                                }}
                            >
                                Add
                            </button>
                            <button type="button" onClick={() => setAdding(null)}>
                                Cancel
                            </button>
                        </div>
                    </section>
                )}
                {list && <p className="hint">Saved in {list.file}</p>}
            </div>
            {confirm && <Confirm request={confirm} onClose={() => setConfirm(null)} />}
        </div>
    );
}
