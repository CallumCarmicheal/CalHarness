import { useState } from "react";
import type { Chat, Policy, Server } from "./types";
import { IconButton } from "./ui";

const NAMES: Record<Policy, string> = { allow: "Allowed", ask: "Ask first", deny: "Off" };

/** Which tools the open chat uses: a switch for each server or plugin, and a choice for each tool below it. */
export function ChatServers({
    chat,
    servers,
    onSave
}: {
    chat: Chat | null;
    servers: Server[];
    onSave: (changes: Partial<Chat>) => void;
}) {
    const [open, setOpen] = useState<string[]>([]);
    const active = chat?.servers ?? servers.filter((s) => s.by_default).map((s) => s.id);
    const own = chat?.overrides.tool_policy ?? {};

    const choose = (server: string, tools: string[], policy: Policy | "") =>
        onSave({
            overrides: {
                tool_policy: { [server]: Object.fromEntries(tools.map((t) => [t, policy || null])) }
            } as unknown as Chat["overrides"]
        });

    return (
        <div className="chat-servers">
            {servers.length > 1 && (
                <div className="bulk">
                    <button
                        type="button"
                        className="link"
                        disabled={!chat || active.length === servers.length}
                        onClick={() => onSave({ servers: servers.map((s) => s.id) })}
                    >
                        All on
                    </button>
                    <button
                        type="button"
                        className="link"
                        disabled={!chat || !active.length}
                        onClick={() => onSave({ servers: [] })}
                    >
                        All off
                    </button>
                </div>
            )}
            {servers.map((s) => {
                const on = active.includes(s.id);
                const shown = open.includes(s.id);
                const mine = own[s.id] ?? {};
                const changed = s.tools.filter((t) => mine[t.name]).length;

                const used = s.tools.filter((t) => (mine[t.name] ?? t.policy) !== "deny").length;

                const all =
                    s.tools.length && s.tools.every((t) => mine[t.name] === mine[s.tools[0].name])
                        ? (mine[s.tools[0].name] ?? "")
                        : "mixed";

                return (
                    <div key={s.id} className="chat-server">
                        <div className="line-row">
                            <IconButton
                                icon={shown ? "down" : "right"}
                                size={12}
                                label={`Tools of ${s.title}`}
                                aria-expanded={shown}
                                onClick={() => setOpen(shown ? open.filter((id) => id !== s.id) : [...open, s.id])}
                            />
                            <span>
                                {s.title}
                                {s.kind === "mcp" && <small>MCP</small>}
                                <small>
                                    {s.status !== "ready"
                                        ? "Not ready"
                                        : on
                                          ? `${used === s.tools.length ? used : `${used} of ${s.tools.length}`} ${changed ? "on" : s.tools.length === 1 ? "tool" : "tools"}${changed ? `, ${changed} set here` : ""}`
                                          : ""}
                                </small>
                            </span>
                            <input
                                type="checkbox"
                                role="switch"
                                aria-label={s.title}
                                checked={on}
                                disabled={!chat}
                                onChange={(e) =>
                                    onSave({
                                        servers: e.target.checked
                                            ? [...active, s.id]
                                            : active.filter((id) => id !== s.id)
                                    })
                                }
                            />
                        </div>
                        {shown && (
                            <ul>
                                {s.tools.length > 1 && (
                                    <li className="line-row">
                                        <span>All of these</span>
                                        <select
                                            aria-label={`All tools of ${s.title} in this chat`}
                                            disabled={!chat || !on}
                                            value={all}
                                            onChange={(e) =>
                                                choose(
                                                    s.id,
                                                    s.tools.map((t) => t.name),
                                                    e.target.value as Policy | ""
                                                )
                                            }
                                        >
                                            {all === "mixed" && (
                                                <option value="mixed" disabled>
                                                    Mixed
                                                </option>
                                            )}
                                            <option value="">As in general</option>
                                            {Object.entries(NAMES).map(([id, name]) => (
                                                <option key={id} value={id}>
                                                    {name}
                                                </option>
                                            ))}
                                        </select>
                                    </li>
                                )}
                                {s.tools.map((t) => (
                                    <li key={t.name} className={`line-row ${mine[t.name] ? "own" : ""}`}>
                                        <span title={t.description}>{t.name}</span>
                                        <select
                                            aria-label={`${t.name} in this chat`}
                                            disabled={!chat || !on}
                                            value={mine[t.name] ?? ""}
                                            onChange={(e) => choose(s.id, [t.name], e.target.value as Policy | "")}
                                        >
                                            <option value="">General: {NAMES[t.policy as Policy] ?? t.policy}</option>
                                            {Object.entries(NAMES).map(([id, name]) => (
                                                <option key={id} value={id}>
                                                    {name}
                                                </option>
                                            ))}
                                        </select>
                                    </li>
                                ))}
                                {!s.tools.length && (
                                    <li>
                                        <small>No tools yet.</small>
                                    </li>
                                )}
                            </ul>
                        )}
                    </div>
                );
            })}
        </div>
    );
}
