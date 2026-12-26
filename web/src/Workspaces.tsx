import { useState, type ReactNode } from "react";
import { api } from "./api";
import { Area, Input } from "./fields";
import { Icon } from "./icons";
import type { Chat, Mount, Workspace } from "./types";
import { Choice, Dialog, Field, Group, IconButton, type ConfirmRequest } from "./ui";

/** Where a chat is, or where a new one goes. The most exact one counts. */
export type Where = { workspace_id?: string; mount_id?: string | null; folder_id?: string | null };
export const FIRST = "default";
const ACCESS: Record<Mount["access"], string> = { read: "Read", write: "Read and change", run: "Also run commands" };

/** The name of the place a chat is sorted under, if any. */
export function placeName(workspace: Workspace | undefined, where: Where | null): string {
  if (!workspace || !where) return "";
  const names: string[] = [];
  let folder = workspace.folders.find((f) => f.id === where.folder_id);
  const mount = workspace.mounts.find((m) => m.id === (folder ? folder.mount_id : where.mount_id));
  while (folder && names.length < 10) { names.unshift(folder.name); const up: string | null = folder.parent_id; folder = workspace.folders.find((f) => f.id === up); }
  return [mount?.name, ...names].filter(Boolean).join(" / ");
}

export function NameDialog({ title, start = "", action, onSave, onClose }: { title: string; start?: string; action: string; onSave: (name: string) => void; onClose: () => void }) {
  const [name, setName] = useState(start);
  return (
    <Dialog title={title} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); if (name.trim()) { onSave(name.trim()); onClose(); } }}>
        <Field label="Name"><input autoFocus maxLength={100} value={name} onFocus={(e) => e.target.select()} onChange={(e) => setName(e.target.value)} /></Field>
        <footer><button type="button" onClick={onClose}>Cancel</button><button type="submit" className="primary" disabled={!name.trim()}>{action}</button></footer>
      </form>
    </Dialog>
  );
}

function AddMount({ workspace, attempt }: { workspace: string; attempt: (method: string, path: string, body?: unknown) => Promise<string> }) {
  const [path, setPath] = useState("");
  const [error, setError] = useState("");
  return (
    <form className="add-mount" onSubmit={(e) => { e.preventDefault(); void attempt("POST", `/workspaces/${workspace}/mounts`, { path }).then((problem) => { setError(problem); if (!problem) setPath(""); }); }}>
      <Field label="Add a folder" hint="Its full path. In the Explorer: right-click the folder and choose Copy as path.">
        <input className="code" spellCheck={false} placeholder="C:\Projects\My project" value={path} onChange={(e) => { setPath(e.target.value); setError(""); }} />
      </Field>
      <button type="submit" disabled={!path.trim()}>Add</button>
      {error && <p className="failed" role="alert">{error}</p>}
    </form>
  );
}

/** Everything about one workspace. */
export function WorkspaceDialog({ workspace, general, onWorkspaces, onConfirm, onRemoved, onClose }: {
  workspace: Workspace; /** The system prompt of all chats. */ general: string; onWorkspaces: (all: Workspace[]) => void; onConfirm: (request: ConfirmRequest) => void; onRemoved: () => void; onClose: () => void;
}) {
  const [error, setError] = useState("");
  const attempt = (method: string, path: string, body?: unknown) =>
    api<{ workspaces: Workspace[] }>(method, path, body).then((r) => { onWorkspaces(r.workspaces); setError(""); return ""; }, (e: Error) => e.message);
  const now = (method: string, path: string, body?: unknown) => void attempt(method, path, body).then(setError);
  return (
    <Dialog title="Workspace" className="workspace-dialog" wide onClose={onClose}>
      {error && <p className="outcome error" role="alert">{error}</p>}
      <Field label="Name"><Input maxLength={100} value={workspace.name} onSave={(name) => now("PATCH", `/workspaces/${workspace.id}`, { name })} /></Field>
      <Group title="Folders" icon="folder" about="Folders of this computer that the model can work in. Only chats of this workspace can use them.">
        {workspace.mounts.length > 0 && (
          <ul className="mounts">
            {workspace.mounts.map((m) => (
              <li key={m.id}>
                <div><Icon name="folder" size={16} /><Input aria-label={`Name of ${m.name}`} maxLength={100} value={m.name} onSave={(name) => now("PATCH", `/mounts/${m.id}`, { name })} />
                  <IconButton icon="trash" size={15} label={`Take ${m.name} out of the workspace`} onClick={() => onConfirm({
                    title: `Take ${m.name} out?`, action: "Take out", text: "The chats sorted under it move to the other chats. Nothing in the folder itself changes.", run: () => now("DELETE", `/mounts/${m.id}`),
                  })} /></div>
                <code>{m.path}</code>
                <Choice label="The model may" options={ACCESS} value={m.access} onChange={(access) => now("PATCH", `/mounts/${m.id}`, { access })} />
              </li>
            ))}
          </ul>
        )}
        {workspace.mounts.some((m) => m.access !== "read") && <p className="hint">You see each change before it is made, unless you always allow it.</p>}
        {workspace.mounts.some((m) => m.access === "run") && <p className="hint">You are asked about every command. A command can reach everything on this computer that you can, not only this folder.</p>}
        <AddMount workspace={workspace.id} attempt={attempt} />
      </Group>
      <Group title="System prompt" icon="text" about="For all chats of this workspace, in place of the general one.">
        {workspace.system_prompt === null ? <button type="button" onClick={() => now("PATCH", `/workspaces/${workspace.id}`, { system_prompt: general })}>Give it its own</button> : <>
          <Area aria-label="System prompt of this workspace" rows={6} value={workspace.system_prompt} onSave={(system_prompt) => now("PATCH", `/workspaces/${workspace.id}`, { system_prompt })} />
          <button type="button" className="link" onClick={() => now("PATCH", `/workspaces/${workspace.id}`, { system_prompt: null })}>Use the general one</button></>}
      </Group>
      {workspace.id !== FIRST && <footer><button type="button" className="danger" onClick={() => onConfirm({
        title: `Remove ${workspace.name}?`, action: "Remove", text: "Its chats are kept and move to the first workspace. Nothing in its folders on this computer changes.",
        run: () => void attempt("DELETE", `/workspaces/${workspace.id}`).then((problem) => (problem ? setError(problem) : onRemoved())),
      })}>Remove this workspace</button></footer>}
    </Dialog>
  );
}

/** Every place a chat can go to. */
export function MoveDialog({ chat, workspaces, onMove, onClose }: { chat: Chat; workspaces: Workspace[]; onMove: (where: Where) => void; onClose: () => void }) {
  const row = (key: string, name: string, icon: "chats" | "folder" | "disk", deep: number, where: Where): ReactNode => {
    const here = chat.workspace_id === where.workspace_id && chat.mount_id === (where.mount_id ?? null) && chat.folder_id === (where.folder_id ?? null);
    return <li key={key}><button type="button" disabled={here} style={{ paddingLeft: 10 + deep * 18 }} onClick={() => { onMove(where); onClose(); }}><Icon name={icon} size={15} /><span>{name}</span>{here && <small>It is here</small>}</button></li>;
  };
  return (
    <Dialog title={`Move “${chat.title}”`} onClose={onClose}>
      <ul className="places">
        {workspaces.map((w) => {
          const below = (mount: string | null, parent: string | null, deep: number): ReactNode[] => w.folders.filter((f) => f.mount_id === mount && f.parent_id === parent)
            .flatMap((f) => [row(f.id, f.name, "folder", deep, { workspace_id: w.id, mount_id: mount, folder_id: f.id }), ...below(mount, f.id, deep + 1)]);
          return [row(w.id, w.name, "chats", 0, { workspace_id: w.id }), ...below(null, null, 1), ...w.mounts.flatMap((m) => [row(m.id, m.name, "disk", 1, { workspace_id: w.id, mount_id: m.id }), ...below(m.id, null, 2)])];
        })}
      </ul>
    </Dialog>
  );
}
