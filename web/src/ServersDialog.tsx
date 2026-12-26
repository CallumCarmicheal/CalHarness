import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { Server, ServerList } from "./types";
import { Confirm, Dialog, type ConfirmRequest } from "./ui";

const STATUS: Record<string, string> = {
  ready: "Ready", starting: "Starting…", retrying: "Trying again", failed: "Failed", stopped: "Stopped", off: "Off", invalid: "Not valid",
};
const EXAMPLE = '{\n  "mcpServers": {\n    "example": { "command": "uvx", "args": ["some-mcp-server"] }\n  }\n}';

type Run = (work: Promise<ServerList>) => Promise<boolean>;

function ConfigEditor({ server, run }: { server: Server; run: Run }) {
  const saved = JSON.stringify(server.config ?? { command: "" }, null, 2);
  const [text, setText] = useState(saved);
  return (
    <details>
      <summary>Configuration</summary>
      <textarea aria-label={`Configuration of ${server.title}`} rows={Math.min(16, text.split("\n").length + 1)} value={text} spellCheck={false} onChange={(e) => setText(e.target.value)} />
      <div className="editor-buttons">
        <button type="button" disabled={text === saved} onClick={() => run(api("PUT", `/servers/${encodeURIComponent(server.id)}`, { json: text }))}>Save and restart</button>
        <span className="hint">Values shown as •••••• are hidden. Leave them as they are to keep them.</span>
      </div>
    </details>
  );
}

function Tools({ server, run }: { server: Server; run: Run }) {
  return (
    <details open={server.tools.length <= 8}>
      <summary>{server.tools.length} {server.tools.length === 1 ? "tool" : "tools"}</summary>
      <ul className="tool-list">
        {server.tools.map((tool) => (
          <li key={tool.name}>
            <div><strong>{tool.name}</strong><small title={tool.description}>{tool.description.trim().split("\n")[0]}</small></div>
            <select aria-label={`Permission for ${tool.name}`} value={tool.policy}
              onChange={(e) => run(api("PUT", "/permissions", { server: server.id, tool: tool.name, policy: e.target.value }))}>
              <option value="ask">Ask</option>
              <option value="allow">Always allow</option>
              <option value="deny">Never</option>
            </select>
          </li>
        ))}
      </ul>
    </details>
  );
}

function ServerRow({ server, run, onRemove }: { server: Server; run: Run; onRemove: () => void }) {
  const path = `/servers/${encodeURIComponent(server.id)}`;
  const option = (changes: object) => void run(api("PATCH", path, changes));
  const bad = ["retrying", "failed", "invalid"].includes(server.status);
  return (
    <details className="server" data-server={server.id}>
      <summary>
        <strong>{server.title}</strong>
        <span className={bad ? "failed" : ""}>{STATUS[server.status]}</span>
        <span className="amount">{server.tools.length} {server.tools.length === 1 ? "tool" : "tools"}, ~{server.tokens.toLocaleString()} tokens</span>
      </summary>
      <div>
        {server.error && <p className="outcome error">{server.error}</p>}
        <div className="editor-buttons">
          <button type="button" onClick={() => option({ enabled: !server.enabled })}>{server.enabled ? "Turn off" : "Turn on"}</button>
          {server.kind === "mcp" && server.enabled && server.status !== "invalid" && <button type="button" onClick={() => run(api("POST", `${path}/restart`))}>Restart</button>}
          {server.kind === "mcp" && <button type="button" onClick={onRemove}>Remove</button>}
        </div>
        <label className="check">
          <input type="checkbox" checked={server.by_default} onChange={(e) => option({ by_default: e.target.checked })} />
          <span>Use in chats that have no choice of their own</span>
        </label>
        {server.notes && (
          <label className="check">
            <input type="checkbox" checked={server.use_notes} onChange={(e) => option({ notes: e.target.checked })} />
            <span>Give the model this server's notes<small>{server.notes.slice(0, 300)}{server.notes.length > 300 ? "…" : ""}</small></span>
          </label>
        )}
        <label className="field">
          <span>Tell the model about these tools</span>
          <select value={server.loading} onChange={(e) => option({ loading: e.target.value })}>
            <option value="auto">Automatically</option>
            <option value="always">In full, always</option>
            <option value="demand">By name, details on demand</option>
          </select>
          <small>By name takes far less context, but costs an extra step before a tool is used. Automatic does this when tools fill more than a tenth of the context.</small>
        </label>
        {server.tools.length > 0 && <Tools server={server} run={run} />}
        {server.kind === "mcp" && <ConfigEditor key={JSON.stringify(server.config)} server={server} run={run} />}
        {server.output && <details open={bad}><summary>Error output</summary><pre tabIndex={0}>{server.output}</pre></details>}
      </div>
    </details>
  );
}

type Found = { name: string; config: object | null; problem: string };

function Import({ run, onDone }: { run: Run; onDone: () => void }) {
  const [found, setFound] = useState<Found[] | null>(null);
  const [chosen, setChosen] = useState<string[]>([]);
  const [error, setError] = useState("");
  useEffect(() => { api<Found[]>("GET", "/servers/import").then(setFound, (e: Error) => setError(e.message)); }, []);
  if (error) return <p className="outcome error">{error}</p>;
  if (!found) return null;
  if (!found.length) return <p className="hint">No servers were found in LM Studio.</p>;
  return (
    <section className="add-server" aria-label="Import from LM Studio">
      <p className="hint">Each server is a program or address that runs with your rights. Choose the ones to copy; LM Studio's own list is not changed.</p>
      {found.map((f) => (
        <div key={f.name} className="found">
          <label className="check">
            <input type="checkbox" disabled={!!f.problem} checked={chosen.includes(f.name)}
              onChange={(e) => setChosen(e.target.checked ? [...chosen, f.name] : chosen.filter((n) => n !== f.name))} />
            <span>{f.name}{f.problem && <small>{f.problem}</small>}</span>
          </label>
          {f.config && <pre tabIndex={0}>{JSON.stringify(f.config, null, 1)}</pre>}
        </div>
      ))}
      <div className="editor-buttons">
        <button type="button" className="primary" disabled={!chosen.length} onClick={async () => { if (await run(api("POST", "/servers/import", { names: chosen }))) onDone(); }}>
          Add {chosen.length || ""} {chosen.length === 1 ? "server" : "servers"}
        </button>
        <button type="button" onClick={onDone}>Cancel</button>
      </div>
    </section>
  );
}

export function ServersDialog({ onClose }: { onClose: () => void }) {
  const [list, setList] = useState<ServerList | null>(null);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState<"paste" | "import" | null>(null);
  const [text, setText] = useState("");
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);

  const run = useCallback<Run>((work) => work.then((next) => { setList(next); setError(""); return true; }, (e: Error) => { setError(e.message); return false; }), []);
  useEffect(() => {
    void run(api("GET", "/servers"));
    const timer = setInterval(() => { api<ServerList>("GET", "/servers").then(setList, () => {}); }, 2000);
    return () => clearInterval(timer);
  }, [run]);

  return (
    <Dialog title="Tools" onClose={onClose} wide>
      <div className="servers">
        {error && <p className="outcome error" role="alert">{error}</p>}
        {list?.problem && <p className="outcome error" role="alert">{list.problem}</p>}
        {list?.servers.map((s) => (
          <ServerRow key={s.id} server={s} run={run} onRemove={() => setConfirm({
            title: `Remove ${s.title}?`, action: "Remove", text: "Its configuration and permissions are deleted from CalHarness. This cannot be undone.",
            run: () => void run(api("DELETE", `/servers/${encodeURIComponent(s.id)}`)),
          })} />
        ))}
        {!adding && (
          <div className="editor-buttons">
            <button type="button" onClick={() => setAdding("paste")}>Add a server</button>
            <button type="button" onClick={() => setAdding("import")}>Import from LM Studio</button>
          </div>
        )}
        {adding === "import" && <Import run={run} onDone={() => setAdding(null)} />}
        {adding === "paste" && (
          <section className="add-server" aria-label="Add a server">
            <label className="field">
              <span>Paste the server's JSON</span>
              <textarea rows={8} value={text} placeholder={EXAMPLE} spellCheck={false} autoFocus onChange={(e) => setText(e.target.value)} />
              <small>It starts right away and runs with your rights, so only add servers you trust.</small>
            </label>
            <div className="editor-buttons">
              <button type="button" className="primary" disabled={!text.trim()} onClick={async () => {
                if (await run(api("POST", "/servers", { json: text }))) { setAdding(null); setText(""); }
              }}>Add</button>
              <button type="button" onClick={() => setAdding(null)}>Cancel</button>
            </div>
          </section>
        )}
        {list && <p className="hint">Saved in {list.file}</p>}
      </div>
      {confirm && <Confirm request={confirm} onClose={() => setConfirm(null)} />}
    </Dialog>
  );
}
