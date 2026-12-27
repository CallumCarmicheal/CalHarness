import { useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { Area, Input } from "./fields";
import { Flags } from "./Access";
import { atLeast, useMe, WorkspacePassword } from "./Users";
import { Icon } from "./icons";
import { MountDialog } from "./MountDialog";
import { inShared, ROOT } from "./LibraryView";
import { OwnLook } from "./LookPlace";
import { ModelPicker } from "./ModelPicker";
import type { Model, Mount, PluginList, Usual, Workspace } from "./types";
import { Dialog, Field, Group, IconButton, Switch, type ConfirmRequest } from "./ui";

/** Where a chat is, or where a new one goes. The most exact one counts. */
export type Where = { workspace_id?: string; mount_id?: string | null; folder_id?: string | null };
export const FIRST = "default";

/** The mount a chat is in, and the folders it is sorted under, from the outside in. */
export function placeOf(workspace: Workspace | undefined, where: Where | null): { mount?: Mount; folders: string[] } {
  const folders: string[] = [];
  if (!workspace || !where) return { folders };
  let folder = workspace.folders.find((f) => f.id === where.folder_id);
  const mount = workspace.mounts.find((m) => m.id === (folder ? folder.mount_id : where.mount_id));
  while (folder && folders.length < 10) { folders.unshift(folder.name); const up: string | null = folder.parent_id; folder = workspace.folders.find((f) => f.id === up); }
  return { mount, folders };
}

/** The name of the place a chat is sorted under, if any. */
export function placeName(workspace: Workspace | undefined, where: Where | null): string {
  const { mount, folders } = placeOf(workspace, where);
  return [mount?.name, ...folders].filter(Boolean).join(" / ");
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

/** Everything about one workspace. */
export function WorkspaceDialog({ workspace, general, models, plugins, onLook, onWorkspaces, onConfirm, onRemoved, onClose }: {
  /** Opens the settings of the look. */ onLook: () => void; models: Model[]; plugins: PluginList | null; workspace: Workspace; /** The system prompt of all chats. */ general: string; onWorkspaces: (all: Workspace[]) => void; onConfirm: (request: ConfirmRequest) => void; onRemoved: () => void; onClose: () => void;
}) {
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const { computer } = useMe(), own = workspace.level === "own";
  const attempt = (method: string, path: string, body?: unknown) =>
    api<{ workspaces: Workspace[] }>(method, path, body).then((r) => { onWorkspaces(r.workspaces); setError(""); return ""; }, (e: Error) => e.message);
  const now = (method: string, path: string, body?: unknown) => void attempt(method, path, body).then(setError);
  const [shared, setShared] = useState<string[]>([]); // The Knowledge Bases in "All workspaces".
  const reads = own && !!workspace.shared_library && !workspace.locked;
  useEffect(() => {
    if (!reads) return setShared([]);
    void api<{ knowledge: { path: string }[] }>("GET", `/library?workspace=${workspace.id}`).then((l) => setShared(l.knowledge.map((b) => b.path).filter(inShared)), () => {});
  }, [reads, workspace.id]);
  const off = workspace.knowledge_off ?? [], isOff = (path: string) => off.some((p) => p.toLowerCase() === path.toLowerCase());
  const usual = (defaults: Usual) => now("PATCH", `/workspaces/${workspace.id}`, { defaults });
  return (
    <Dialog title="Workspace" className="workspace-dialog" wide onClose={onClose}>
      {error && <p className="outcome error" role="alert">{error}</p>}
      <Field label="Name"><Input maxLength={100} value={workspace.name} onSave={(name) => now("PATCH", `/workspaces/${workspace.id}`, { name })} /></Field>
      {own && computer && <Group title="Mounts" icon="disk" about="Folders of this computer that the model can work in. Only chats of this workspace can use them.">
        {workspace.mounts.length > 0 && (
          <ul className="mounts">
            {workspace.mounts.map((m) => (
              <li key={m.id}>
                <div><Icon name="disk" size={16} /><Input aria-label={`Name of ${m.name}`} maxLength={100} value={m.name} onSave={(name) => now("PATCH", `/mounts/${m.id}`, { name })} />
                  <IconButton icon="trash" size={15} label={`Take ${m.name} out of the workspace`} onClick={() => onConfirm({
                    title: `Take ${m.name} out?`, action: "Take out", text: "The chats sorted under it move to the other chats. Nothing in the folder itself changes.", run: () => now("DELETE", `/mounts/${m.id}`),
                  })} /></div>
                <code>{m.path}</code>
                <div><span>New chats may</span><Flags label={`New chats may, in ${m.name}`} value={m.access} onChange={(access) => now("PATCH", `/mounts/${m.id}`, { access })} /></div>
              </li>
            ))}
          </ul>
        )}
        {workspace.mounts.length > 0 ? <p className="hint">Each chat keeps the access it started with. Change it for one chat below its message box.</p> : <p className="hint">None yet.</p>}
        <button type="button" onClick={() => setAdding(true)}><Icon name="plus" size={14} />Add a mount</button>
        {workspace.mounts.some((m) => m.access.includes("x")) && <p className="hint">With Execute, commands run without asking, except risky ones. A command can reach everything on this computer that you can, not only this folder.</p>}
      </Group>}
      <Group title="System prompt" icon="text" about="For all chats of this workspace, in place of the general one.">
        {workspace.system_prompt === null ? <button type="button" onClick={() => now("PATCH", `/workspaces/${workspace.id}`, { system_prompt: general })}>Give it its own</button> : <>
          <Area aria-label="System prompt of this workspace" rows={6} value={workspace.system_prompt} onSave={(system_prompt) => now("PATCH", `/workspaces/${workspace.id}`, { system_prompt })} />
          <button type="button" className="link" onClick={() => now("PATCH", `/workspaces/${workspace.id}`, { system_prompt: null })}>Use the general one</button></>}
      </Group>
      <Group title="Model and presets" icon="box" about="For the chats of this workspace that set nothing themselves, in place of the general ones.">
        <Field label="Default model"><ModelPicker value={workspace.defaults.model ?? ""} models={models} empty="As in general" onChange={(model) => usual({ ...workspace.defaults, model })} /></Field>
        {plugins?.plugins.filter((p) => p.enabled).flatMap((p) => p.settings.filter((s) => s.of).map((s) => {
          const mine = workspace.defaults.plugins?.[p.id] ?? {}, list = ((p.values[s.of!] ?? []) as { id: string; name?: string; [key: string]: unknown }[]).filter((e) => !s.with || e[s.with] === true);
          return list.length > 0 && <Field key={`${p.id}/${s.key}`} label={`${p.name}: ${s.label.charAt(0).toLowerCase()}${s.label.slice(1)}`}>
            <select value={list.some((e) => e.id === mine[s.key]) ? mine[s.key] : ""} onChange={(e) => usual({ ...workspace.defaults, plugins: { ...workspace.defaults.plugins, [p.id]: { ...mine, [s.key]: e.target.value } } })}>
              <option value="">As in general</option>{list.map((e) => <option key={e.id} value={e.id}>{e.name || "Without a name"}</option>)}
            </select></Field>;
        }))}
      </Group>
      {own && <Group title="Library" icon="library" about="What this workspace has of the folder that all your workspaces share.">
        <Switch label="All workspaces" hint="The folder that you have in each of your workspaces, with its Knowledge Bases. Turned off, neither you nor the model has it here." checked={!!workspace.shared_library} onChange={(shared_library) => now("PATCH", `/workspaces/${workspace.id}`, { shared_library })} />
        {shared.map((path) => <Switch key={path} label={path.slice(ROOT.length + 1)} hint="A Knowledge Base there. Turned off, the chats of this workspace do not use it." checked={!isOff(path)}
          onChange={(on) => now("PATCH", `/workspaces/${workspace.id}`, { knowledge_off: on ? off.filter((p) => p.toLowerCase() !== path.toLowerCase()) : [...off, path] })} />)}
      </Group>}
      <Group title="Appearance" icon="palette" about="How this workspace looks for you. Others who use it have their own.">
        <OwnLook />
        <button type="button" onClick={onLook}>Change the appearance</button>
      </Group>
      {own && <WorkspacePassword workspace={workspace} onSaved={() => now("GET", "/workspaces")} />}
      {workspace.id !== FIRST && own && <footer><button type="button" className="danger" onClick={() => onConfirm({
        title: `Remove ${workspace.name}?`, action: "Remove", text: "Its chats and its Library are kept and move to the first workspace. Nothing in its mounts on this computer changes.",
        check: { label: `Put its Library into ${ROOT} instead`, hint: `In a folder ${workspace.name}, there in each of your workspaces.` },
        run: (share) => void attempt("DELETE", `/workspaces/${workspace.id}`, share ? { library: "shared" } : {}).then((problem) => (problem ? setError(problem) : onRemoved())),
      })}>Remove this workspace</button></footer>}
      {adding && <MountDialog workspace={workspace} onDone={onWorkspaces} onClose={() => setAdding(false)} />}
    </Dialog>
  );
}

/** A chat, or a folder with all that is in it. `folder_id` is what it is in. */
export type Moved = { title: string; workspace_id: string; mount_id: string | null; folder_id: string | null; /** Set for a folder, which cannot go into itself or another workspace. */ folder?: string };

/** Every place it can go to. */
export function MoveDialog({ what, workspaces, onMove, onClose }: { what: Moved; workspaces: Workspace[]; onMove: (where: Where) => void; onClose: () => void }) {
  const row = (key: string, name: string, icon: "chats" | "folder" | "disk", deep: number, where: Where): ReactNode => {
    const here = what.workspace_id === where.workspace_id && what.mount_id === (where.mount_id ?? null) && what.folder_id === (where.folder_id ?? null);
    return <li key={key}><button type="button" disabled={here} style={{ paddingLeft: 10 + deep * 18 }} onClick={() => { onMove(where); onClose(); }}><Icon name={icon} size={15} /><span>{name}</span>{here && <small>It is here</small>}</button></li>;
  };
  return (
    <Dialog title={`Move “${what.title}”`} onClose={onClose}>
      <ul className="places">
        {workspaces.filter((w) => !w.locked && atLeast(w.level, "full") && (!what.folder || w.id === what.workspace_id)).map((w) => {
          const below = (mount: string | null, parent: string | null, deep: number): ReactNode[] => w.folders.filter((f) => f.mount_id === mount && f.parent_id === parent && f.id !== what.folder)
            .flatMap((f) => [row(f.id, f.name, "folder", deep, { workspace_id: w.id, mount_id: mount, folder_id: f.id }), ...below(mount, f.id, deep + 1)]);
          return [row(w.id, w.name, "chats", 0, { workspace_id: w.id }), ...below(null, null, 1), ...w.mounts.flatMap((m) => [row(m.id, m.name, "disk", 1, { workspace_id: w.id, mount_id: m.id }), ...below(m.id, null, 2)])];
        })}
      </ul>
    </Dialog>
  );
}
