import { MenuContext, type MenuItem } from "./ContextMenu";
import { Setup } from "./Setup";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { Input } from "./fields";
import { Icon } from "./icons";
import type { Level, Person, Workspace } from "./types";
import { Confirm, Dialog, Field, Group, IconButton, Switch, type ConfirmRequest } from "./ui";

/** Whose page this is. `alone`: there are no other users and no password, so nothing of this shows. */
export type Me = Person & { alone: boolean };
export const MeContext = createContext<Me>({ id: "first", name: "Me", email: null, admin: true, computer: true, has_password: false, alone: true });
export const useMe = () => useContext(MeContext);

const RANK: Record<Level | "", number> = { "": 0, read: 1, interact: 2, full: 3, own: 4 };
export const atLeast = (level: Level | "" | undefined, needed: Level) => RANK[level ?? "own"] >= RANK[needed];

export const LEVELS: Record<"read" | "interact" | "full", { name: string; hint: string }> = {
  read: { name: "Read", hint: "Can read the chats, and nothing else" },
  interact: { name: "Read and interact", hint: "Can also write in the chats that are there" },
  full: { name: "Full access", hint: "Can also start, change and delete chats" },
};

type Answer = { user: Person | null; alone: boolean; /** Nothing was set up yet. */ new: boolean };

/** Shows the app, or asks who is there first. */
export function Gate({ children }: { children: ReactNode }) {
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [problem, setProblem] = useState("");
  /** The welcome goes on after its first step made the account. */
  const [welcome, setWelcome] = useState(false);
  const look = useCallback(() => { api<Answer>("GET", "/me").then((a) => { setAnswer(a); if (a.new) setWelcome(true); setProblem(""); }, (e: Error) => setProblem(e.message)); }, []);
  useEffect(() => {
    look();
    window.addEventListener("signed-out", look);
    window.addEventListener("users-changed", look);
    return () => { window.removeEventListener("signed-out", look); window.removeEventListener("users-changed", look); };
  }, [look]);
  if (!answer) return problem ? <div className="gate"><p role="alert">{problem}</p><button type="button" onClick={look}>Try again</button></div> : null;
  if (welcome) return <Setup onDone={() => { setWelcome(false); look(); }} />;
  if (!answer.user) return <SignIn onDone={look} />;
  return <MeContext.Provider key={answer.user.id} value={{ ...answer.user, alone: answer.alone }}>{children}</MeContext.Provider>;
}

type Known = { login: string; name: string };
/** Who signed in with this browser before. The server tells nobody who its users are. */
const known = (): Known[] => { try { const list = JSON.parse(localStorage.getItem("accounts") ?? "[]"); return Array.isArray(list) ? list.filter((k) => typeof k?.login === "string" && typeof k?.name === "string") : []; } catch { return []; } };
export const remember = (who: Known) => localStorage.setItem("accounts", JSON.stringify([who, ...known().filter((k) => k.login.toLowerCase() !== who.login.toLowerCase())].slice(0, 12)));
const forget = (login: string) => localStorage.setItem("accounts", JSON.stringify(known().filter((k) => k.login !== login)));

/** The first letters of a name, on a colour of its own. */
export function Avatar({ name, size = 30, place = false }: { name: string; size?: number; /** A workspace, not a person. */ place?: boolean }) {
  const words = name.trim().split(/\s+/), letters = [words[0], words.length > 1 && !place ? words.at(-1)! : ""].map((w) => [...w][0] ?? "").join("").toUpperCase();
  const hue = [...name].reduce((n, c) => (n * 31 + c.codePointAt(0)!) % 360, 7);
  return <b className={place ? "avatar place" : "avatar"} aria-hidden="true" style={{ width: size, height: size, fontSize: size * (place ? 0.46 : 0.4), "--hue": hue } as React.CSSProperties}>{letters}</b>;
}

function SignIn({ onDone }: { onDone: () => void }) {
  const [people, setPeople] = useState(known);
  const [chosen, setChosen] = useState<Known | null>(() => known().find((k) => k.login === sessionStorage.getItem("switch-to")) ?? (known().length === 1 ? known()[0] : null));
  const [other, setOther] = useState(!people.length);
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const pick = (who: Known | null) => { setChosen(who); setOther(!who); setPassword(""); setError(""); };
  const enter = async () => {
    const as = chosen?.login ?? login.trim();
    setBusy(true);
    try {
      await api("POST", "/session", { login: as, password });
      const { user } = await api<Answer>("GET", "/me");
      if (user) { forget(as); remember({ login: user.email ?? user.name, name: user.name }); }
      sessionStorage.removeItem("switch-to");
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setPassword("");
      setBusy(false);
    }
  };
  return (
    <main className="gate">
      <h1>CalHarness</h1>
      <p className="hint">{chosen ? "Welcome back" : people.length && !other ? "Who is there?" : "Sign in"}</p>
      {!chosen && !other && (
        <ul>
          {people.map((k) => (
            <li key={k.login}><button type="button" onClick={() => pick(k)}><Avatar name={k.name} /><span>{k.name}<small>{k.login !== k.name && k.login}</small></span></button>
              <IconButton icon="close" size={12} label={`Forget ${k.name} in this browser`} onClick={() => { forget(k.login); setPeople(known()); if (!known().length) setOther(true); }} /></li>
          ))}
        </ul>
      )}
      {(chosen || other) && (
        <form key={chosen?.login ?? ""} onSubmit={(e) => { e.preventDefault(); void enter(); }}>
          {chosen ? <div className="chosen"><Avatar name={chosen.name} size={54} /><b>{chosen.name}</b><small>{chosen.login !== chosen.name && chosen.login}</small></div>
            : <Field label="Email or name"><input autoFocus autoComplete="username" spellCheck={false} value={login} onChange={(e) => { setLogin(e.target.value); setError(""); }} /></Field>}
          <Field label="Password"><input type="password" autoComplete="current-password" autoFocus={!!chosen} value={password} onChange={(e) => { setPassword(e.target.value); setError(""); }} /></Field>
          {error && <p className="outcome error" role="alert">{error}</p>}
          <button type="submit" className="primary" disabled={busy || (!chosen && !login.trim())}>Sign in</button>
        </form>
      )}
      {(chosen || (other && people.length > 0)) && <button type="button" className="link" onClick={() => (chosen && people.length < 2 ? pick(null) : (setChosen(null), setOther(false), setError("")))}>{chosen && people.length < 2 ? "Someone else" : "Back to the list"}</button>}
      {!chosen && !other && <button type="button" className="link" onClick={() => pick(null)}>Someone else</button>}
    </main>
  );
}

export type Account = { name: string; email: string; password: string; again: string };
/** What is wrong with it, or nothing. The server looks again. */
export const checkAccount = (a: Account) => !a.name.trim() ? "Tell us your name." : !/^\S+@\S+$/.test(a.email.trim()) ? "Give an email address, such as sam@example.com." : a.password.length < 8 ? "The password needs at least 8 characters." : a.password !== a.again ? "The two passwords are not the same." : "";
export function AccountFields({ value, onChange, other = false }: { value: Account; onChange: (next: Account) => void; /** It is for someone else. */ other?: boolean }) {
  const field = (key: keyof Account, label: string, more: React.InputHTMLAttributes<HTMLInputElement>, hint?: string) => (
    <Field label={label} hint={hint}><input value={value[key]} onChange={(e) => onChange({ ...value, [key]: e.target.value })} {...more} /></Field>
  );
  return (
    <>
      {field("name", "Full name", { autoFocus: true, maxLength: 60, autoComplete: other ? "off" : "name" })}
      {field("email", "Email", { type: "email", maxLength: 200, autoComplete: other ? "off" : "email" }, other ? "They sign in with it. Nothing is sent to it." : "You sign in with it. Nothing is sent to it.")}
      {field("password", "Password", { type: "password", autoComplete: "new-password" }, "At least 8 characters.")}
      {field("again", "Password once more", { type: "password", autoComplete: "new-password" })}
    </>
  );
}

export const signOut = () => api("DELETE", "/session").then(() => { location.hash = "/"; location.reload(); });

/** At the bottom of the chat list: who is signed in, and how to become someone else. */
export function UserButton({ onSettings }: { onSettings: () => void }) {
  const me = useMe();
  const openMenu = useContext(MenuContext);
  if (me.alone) return null;
  const others = known().filter((k) => ![me.email?.toLowerCase(), me.name.toLowerCase()].includes(k.login.toLowerCase()));
  const items: MenuItem[] = [
    { heading: me.email ?? me.name },
    { label: "Your account", icon: "user", onSelect: onSettings },
    ...(others.length ? ["line" as const, ...others.slice(0, 6).map((k) => ({ label: `Switch to ${k.name}`, icon: "branch" as const, onSelect: () => { sessionStorage.setItem("switch-to", k.login); void signOut(); } }))] : []),
    "line",
    ...(others.length ? [] : [{ label: "Switch user", icon: "branch" as const, onSelect: () => void signOut() }]),
    { label: "Sign out", icon: "lock", onSelect: () => void signOut() },
  ];
  return <button type="button" className="user-button" aria-haspopup="menu" title={me.name} aria-label={`Signed in as ${me.name}`} onClick={(e) => openMenu(e, items, "User")}><Avatar name={me.name} size={26} /><span>{me.name}</span></button>;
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
function PasswordDialog({ title, has, keep = false, about, save, onClose }: { title: string; has: boolean; /** It cannot be taken away. */ keep?: boolean; about: string; save: (current: string, password: string) => Promise<unknown>; onClose: () => void }) {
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
          {has && !keep && <button type="button" onClick={() => send("")}>Remove the password</button>}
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
  const [finishing, setFinishing] = useState(false);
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
            <Avatar name={u.name} />
            <span><Input aria-label={`Name of ${u.name}`} maxLength={60} value={u.name} onSave={(name) => now(api("PATCH", `/users/${u.id}`, { name }))} />
              {!me.alone && <Input aria-label={`Email of ${u.name}`} type="email" maxLength={200} placeholder="Email, to sign in with" value={u.email ?? ""} onSave={(email) => now(api("PATCH", `/users/${u.id}`, { email }))} />}
              <small>{u.admin ? "Runs CalHarness: settings, tool servers and plugins" : ""}{u.id === me.id && !me.alone ? (u.admin ? ". This is you" : "This is you") : ""}</small></span>
            {(u.has_password || !me.alone) && <button type="button" onClick={() => setPassword(u)}>{u.has_password ? "Change password" : "Set a password"}</button>}
            {me.admin && !u.admin && <IconButton icon="trash" size={15} label={`Remove ${u.name}`} onClick={() => setConfirm({
              title: `Remove ${u.name}?`, action: "Remove", text: "Their workspaces and chats are not deleted. They become yours.", run: () => now(api("DELETE", `/users/${u.id}`)),
            })} />}
            {me.admin && !u.admin && <Switch label={`${u.name} may use this computer`} hint="Its files, commands, images and tool servers, in their chats and in shared ones. That is as much as sitting at your account." checked={u.computer} onChange={(computer) => now(api("PATCH", `/users/${u.id}`, { computer }))} />}
          </li>
        ))}
      </ul>
      {me.alone && (
        <section className="finish">
          <p><b>Finish your account</b><small>With an email and a password you can add other people, and each of you sees only their own chats and Library. Until then CalHarness opens without asking.</small></p>
          <button type="button" className="primary" onClick={() => setFinishing(true)}>Set it up</button>
        </section>
      )}
      {me.admin && !me.alone && <button type="button" onClick={() => setAdding(true)}><Icon name="plus" size={14} />Add a user</button>}
      {!me.alone && <button type="button" onClick={() => void signOut().catch((e: Error) => setError(e.message))}>Sign out</button>}
      <p className="hint">Users keep the chats of several people on this computer apart. It is no protection against someone who can open the files of this Windows account.</p>
      {adding && <AccountDialog title="Add a user" action="Add" other onSave={(body) => take(api("POST", "/users", body))} onClose={() => setAdding(false)} />}
      {finishing && <AccountDialog title="Your account" action="Save" start={{ name: me.name === "Me" ? "" : me.name, email: me.email ?? "" }} onSave={(body) => take(api("PATCH", `/users/${me.id}`, body)).then(() => remember({ login: body.email, name: body.name }))} onClose={() => setFinishing(false)} />}
      {password && <PasswordDialog title={`Password of ${password.name}`} has={password.has_password && password.id === me.id} keep={users.length > 1} about={password.id === me.id ? "You are asked for it when you sign in." : `This replaces the password of ${password.name}, who then has to sign in again.`}
        save={(current, word) => take(api("PATCH", `/users/${password.id}`, { current, password: word || null }))} onClose={() => setPassword(null)} />}
      {confirm && <Confirm request={confirm} onClose={() => setConfirm(null)} />}
    </Group>
  );
}

function AccountDialog({ title, action, start, other = false, onSave, onClose }: {
  title: string; action: string; start?: Partial<Account>; other?: boolean; onSave: (body: { name: string; email: string; password: string }) => Promise<void>; onClose: () => void;
}) {
  const [account, setAccount] = useState<Account>({ name: "", email: "", password: "", again: "", ...start });
  const [error, setError] = useState("");
  return (
    <Dialog title={title} onClose={onClose}>
      <form className="account-form" onSubmit={(e) => {
        e.preventDefault();
        const problem = checkAccount(account);
        if (problem) return setError(problem);
        const { again: _, ...body } = account;
        onSave({ ...body, name: body.name.trim(), email: body.email.trim() }).then(onClose, (p: Error) => setError(p.message));
      }}>
        <AccountFields value={account} other={other} onChange={(v) => { setAccount(v); setError(""); }} />
        {error && <p className="outcome error" role="alert">{error}</p>}
        <footer><button type="button" onClick={onClose}>Cancel</button><button type="submit" className="primary">{action}</button></footer>
      </form>
    </Dialog>
  );
}
