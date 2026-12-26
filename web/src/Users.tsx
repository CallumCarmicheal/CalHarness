import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { Input } from "./fields";
import { Icon } from "./icons";
import type { Level, Person, Workspace } from "./types";
import { Confirm, Dialog, Field, Group, IconButton, Switch, type ConfirmRequest } from "./ui";

/** Whose page this is. `alone`: there are no other users and no password, so nothing of this shows. */
export type Me = Person & { alone: boolean };
export const MeContext = createContext<Me>({ id: "first", name: "Me", admin: true, computer: true, has_password: false, alone: true });
export const useMe = () => useContext(MeContext);

const RANK: Record<Level | "", number> = { "": 0, read: 1, interact: 2, full: 3, own: 4 };
export const atLeast = (level: Level | "" | undefined, needed: Level) => RANK[level ?? "own"] >= RANK[needed];

export const LEVELS: Record<"read" | "interact" | "full", { name: string; hint: string }> = {
  read: { name: "Read", hint: "Can read the chats, and nothing else" },
  interact: { name: "Read and interact", hint: "Can also write in the chats that are there" },
  full: { name: "Full access", hint: "Can also start, change and delete chats" },
};

type Answer = { user: Person | null; alone: boolean; users: { id: string; name: string; has_password: boolean }[] };

/** Shows the app, or asks who is there first. */
export function Gate({ children }: { children: ReactNode }) {
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [problem, setProblem] = useState("");
  const look = useCallback(() => { api<Answer>("GET", "/me").then((a) => { setAnswer(a); setProblem(""); }, (e: Error) => setProblem(e.message)); }, []);
  useEffect(() => {
    look();
    window.addEventListener("signed-out", look);
    window.addEventListener("users-changed", look);
    return () => { window.removeEventListener("signed-out", look); window.removeEventListener("users-changed", look); };
  }, [look]);
  if (!answer) return problem ? <div className="gate"><p role="alert">{problem}</p><button type="button" onClick={look}>Try again</button></div> : null;
  if (!answer.user) return <SignIn users={answer.users} onDone={look} />;
  return <MeContext.Provider value={{ ...answer.user, alone: answer.alone }}>{children}</MeContext.Provider>;
}

function SignIn({ users, onDone }: { users: Answer["users"]; onDone: () => void }) {
  const [user, setUser] = useState(() => users.find((u) => u.id === localStorage.getItem("signed-in-as"))?.id ?? "");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const enter = (id: string, word: string) => {
    api("POST", "/session", { user: id, password: word }).then(() => { localStorage.setItem("signed-in-as", id); onDone(); }, (e: Error) => { setError(e.message); setPassword(""); });
  };
  const chosen = users.find((u) => u.id === user && u.has_password);
  return (
    <main className="gate">
      <h1>CalHarness</h1>
      <p className="hint">Who is there?</p>
      <ul>
        {users.map((u) => (
          <li key={u.id}><button type="button" aria-pressed={chosen?.id === u.id} onClick={() => { setError(""); setPassword(""); if (u.has_password) setUser(u.id); else enter(u.id, ""); }}>
            <Icon name="user" size={16} /><span>{u.name}</span>{u.has_password && <Icon name="lock" size={13} />}</button></li>
        ))}
      </ul>
      {chosen && (
        <form key={chosen.id} onSubmit={(e) => { e.preventDefault(); enter(chosen.id, password); }}>
          <input type="password" aria-label={`Password of ${chosen.name}`} placeholder="Password" autoComplete="current-password" autoFocus value={password} onChange={(e) => { setPassword(e.target.value); setError(""); }} />
          <button type="submit" className="primary" disabled={!password}>Sign in</button>
        </form>
      )}
      {error && <p className="outcome error" role="alert">{error}</p>}
    </main>
  );
}

/** In place of the chats of a workspace whose password was not given yet. */
export function Unlock({ workspace, onOpen }: { workspace: Workspace; onOpen: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  return (
    <form className="unlock" onSubmit={(e) => { e.preventDefault(); api("POST", `/workspaces/${workspace.id}/unlock`, { password }).then(onOpen, (problem: Error) => { setError(problem.message); setPassword(""); }); }}>
      <Icon name="lock" size={26} />
      <h2>{workspace.name} has a password</h2>
      <div><input type="password" aria-label={`Password of ${workspace.name}`} autoFocus autoComplete="off" value={password} onChange={(e) => { setPassword(e.target.value); setError(""); }} />
        <button type="submit" className="primary" disabled={!password}>Open</button></div>
      {error && <p className="outcome error" role="alert">{error}</p>}
    </form>
  );
}

/** A new password, and the old one if there is one. */
function PasswordDialog({ title, has, about, save, onClose }: { title: string; has: boolean; about: string; save: (current: string, password: string) => Promise<unknown>; onClose: () => void }) {
  const [current, setCurrent] = useState("");
  const [first, setFirst] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");
  const send = (password: string) => void save(current, password).then(onClose, (e: Error) => setError(e.message));
  return (
    <Dialog title={title} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); if (first !== again) setError("These two are not the same."); else if (first) send(first); }}>
        <p className="hint">{about}</p>
        {has && <Field label="Password now"><input type="password" autoComplete="current-password" autoFocus value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>}
        <Field label="New password"><input type="password" autoComplete="new-password" autoFocus={!has} value={first} onChange={(e) => { setFirst(e.target.value); setError(""); }} /></Field>
        <Field label="Once more"><input type="password" autoComplete="new-password" value={again} onChange={(e) => { setAgain(e.target.value); setError(""); }} /></Field>
        {error && <p className="outcome error" role="alert">{error}</p>}
        <footer>
          {has && <button type="button" onClick={() => send("")}>Remove the password</button>}
          <button type="button" onClick={onClose}>Cancel</button>
          <button type="submit" className="primary" disabled={!first || !again || (has && !current)}>Save</button>
        </footer>
      </form>
    </Dialog>
  );
}

export function WorkspacePassword({ workspace, onSaved }: { workspace: Workspace; onSaved: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <Group title="Password" icon="lock" about="Asked for before this workspace opens. It is only a check: nothing is encrypted, and someone who can open the files of this computer can still read the chats.">
      <button type="button" onClick={() => setOpen(true)}>{workspace.has_password ? "Change or remove the password" : "Set a password"}</button>
      {open && <PasswordDialog title={`Password of ${workspace.name}`} has={workspace.has_password} about="After CalHarness restarts, or when you lock the workspace, it is asked for again."
        save={(current, password) => api("PUT", `/workspaces/${workspace.id}/password`, { current, password }).then(onSaved)} onClose={() => setOpen(false)} />}
    </Group>
  );
}

/** Who else can use a workspace, a folder or a chat. */
export function ShareDialog({ kind, id, name, onClose }: { kind: "workspace" | "folder" | "chat"; id: string; name: string; onClose: () => void }) {
  const [people, setPeople] = useState<{ id: string; name: string; level: "read" | "interact" | "full" | null }[] | null>(null);
  const [error, setError] = useState("");
  const take = (work: Promise<{ users: NonNullable<typeof people> }>) => void work.then((r) => { setPeople(r.users); setError(""); }, (e: Error) => setError(e.message));
  useEffect(() => take(api("GET", `/shares/${kind}/${id}`)), [kind, id]);
  return (
    <Dialog title={`Share “${name}”`} onClose={onClose}>
      <p className="hint">{kind === "workspace" ? "This counts for all chats and folders in it, and for new ones." : kind === "folder" ? "This counts for all chats in it, also in folders below, and for new ones." : "Only this chat, with the chats of its agents."}</p>
      {error && <p className="outcome error" role="alert">{error}</p>}
      <ul className="people">
        {people?.map((p) => (
          <li key={p.id}><Icon name="user" size={16} /><span>{p.name}{p.level && <small>{LEVELS[p.level].hint}</small>}</span>
            <select aria-label={`What ${p.name} can do`} value={p.level ?? ""} onChange={(e) => take(api("PUT", `/shares/${kind}/${id}`, { user: p.id, level: e.target.value || null }))}>
              <option value="">Not shared</option>
              {Object.entries(LEVELS).map(([level, { name: title }]) => <option key={level} value={level}>{title}</option>)}
            </select></li>
        ))}
        {people?.length === 0 && <li className="hint">There is nobody else yet. Add users in the settings first.</li>}
      </ul>
      <p className="hint">Files, commands and tool servers of this computer are only used for someone who may use the computer, whatever is shared here.</p>
      <footer><button type="button" className="primary" onClick={onClose}>Done</button></footer>
    </Dialog>
  );
}

/** The group in the settings. */
export function UsersGroup() {
  const me = useMe();
  const [users, setUsers] = useState<Person[]>([]);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [password, setPassword] = useState<Person | null>(null);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const changed = () => window.dispatchEvent(new Event("users-changed"));
  const take = (work: Promise<{ users: Person[] }>) => work.then((r) => { setUsers(r.users); setError(""); changed(); });
  const now = (work: Promise<{ users: Person[] }>) => void take(work).catch((e: Error) => setError(e.message));
  useEffect(() => { api<{ users: Person[] }>("GET", "/users").then((r) => setUsers(r.users), (e: Error) => setError(e.message)); }, []);
  const shown = me.admin ? users : users.filter((u) => u.id === me.id);
  return (
    <Group title="Users">
      {error && <p className="outcome error" role="alert">{error}</p>}
      <ul className="people">
        {shown.map((u) => (
          <li key={u.id}>
            <Icon name="user" size={16} />
            <span><Input aria-label={`Name of ${u.name}`} maxLength={60} value={u.name} onSave={(name) => now(api("PATCH", `/users/${u.id}`, { name }))} />
              <small>{u.admin ? "Runs CalHarness: settings, tool servers, plugins and the Library" : ""}{u.id === me.id && !me.alone ? (u.admin ? ". This is you" : "This is you") : ""}</small></span>
            <button type="button" onClick={() => setPassword(u)}>{u.has_password ? "Change password" : "Set a password"}</button>
            {me.admin && !u.admin && <IconButton icon="trash" size={15} label={`Remove ${u.name}`} onClick={() => setConfirm({
              title: `Remove ${u.name}?`, action: "Remove", text: "Their workspaces and chats are not deleted. They become yours.", run: () => now(api("DELETE", `/users/${u.id}`)),
            })} />}
            {me.admin && !u.admin && <Switch label={`${u.name} may use this computer`} hint="Its files, commands, images and tool servers, in their chats and in shared ones. That is as much as sitting at your account." checked={u.computer} onChange={(computer) => now(api("PATCH", `/users/${u.id}`, { computer }))} />}
          </li>
        ))}
      </ul>
      {me.admin && <button type="button" onClick={() => setAdding(true)}><Icon name="plus" size={14} />Add a user</button>}
      {!me.alone && <button type="button" onClick={() => void api("DELETE", "/session").then(() => { location.hash = "/"; location.reload(); }, (e: Error) => setError(e.message))}>Sign out</button>}
      <p className="hint">Users keep the chats of several people on this computer apart. It is no protection against someone who can open the files of this Windows account.</p>
      {adding && <AddUser onAdd={(body) => take(api("POST", "/users", body))} onClose={() => setAdding(false)} />}
      {password && <PasswordDialog title={`Password of ${password.name}`} has={password.has_password && password.id === me.id} about={password.id === me.id ? "You are asked for it when you sign in." : `This replaces the password of ${password.name}, who then has to sign in again.`}
        save={(current, word) => take(api("PATCH", `/users/${password.id}`, { current, password: word || null }))} onClose={() => setPassword(null)} />}
      {confirm && <Confirm request={confirm} onClose={() => setConfirm(null)} />}
    </Group>
  );
}

function AddUser({ onAdd, onClose }: { onAdd: (body: object) => Promise<void>; onClose: () => void }) {
  const me = useMe();
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  return (
    <Dialog title="Add a user" onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); onAdd({ name, password }).then(onClose, (problem: Error) => setError(problem.message)); }}>
        <Field label="Name"><input autoFocus maxLength={60} value={name} onChange={(e) => { setName(e.target.value); setError(""); }} /></Field>
        <Field label="Password" hint="Without one, anyone at this computer can open their chats. They can change it later."><input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        {me.alone && <p className="hint">From now on CalHarness asks who is there when it opens. You stay signed in here. Give yourself a password too if your chats should not be open to others.</p>}
        {error && <p className="outcome error" role="alert">{error}</p>}
        <footer><button type="button" onClick={onClose}>Cancel</button><button type="submit" className="primary" disabled={!name.trim()}>Add</button></footer>
      </form>
    </Dialog>
  );
}
