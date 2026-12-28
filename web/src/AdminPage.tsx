import { useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { Input } from "./fields";
import { Icon } from "./icons";
import type { Person, Settings } from "./types";
import { Confirm, Dialog, Field, IconButton, Switch, type ConfirmRequest } from "./ui";
import { AdminSettings } from "./AdminSettings";
import { AddUser, MadeLink, OpenInvites, type Invite } from "./Invites";
import { Avatar, day, PasswordDialog, takeWanted, useMe, type Look } from "./Users";

type User = Person & {
    off: boolean;
    /** Made with CalHarness itself. */
    first: boolean;
    created_at: number;
    seen_at: number | null;
    workspaces: number;
    chats: number;
    messages: number;
    /** In the Library. */
    files: number;
    sessions: { id: string; browser: string; created_at: number; used_at: number }[];
    looks: Look[];
    storage: Sizes;
};

interface Sizes {
    /** Texts of the chats. */
    chats: number;
    /** Texts of the Library. */
    library: number;
    pictures: number;
}

interface Overview {
    users: User[];
    storage: { database: number; pictures: number; library: number };
}

const size = (bytes: number) => {
    const units = ["B", "KB", "MB", "GB", "TB"];
    const at = bytes < 1 ? 0 : Math.min(4, Math.floor(Math.log2(bytes) / 10));
    const n = bytes / 1024 ** at;

    return `${n.toLocaleString(undefined, { maximumFractionDigits: at > 1 && n < 100 ? 1 : 0 })} ${units[at]}`;
};

const sumOf = (s: Sizes) => s.chats + s.library + s.pictures;
const count = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const ago = (at: number | null) => (!at ? "Never" : Date.now() - at < 3_600_000 ? "Just now" : day(at));

/** The users of CalHarness, for those who run it. Nothing of what they write is shown here. */
export function AdminPage({
    onChanged,
    settings,
    onSettings,
    onChats
}: {
    /** Something that everyone has was changed. */
    onChanged: () => void;
    settings: Settings | null;
    onSettings: (changes: Partial<Settings>) => void;
    /** Shows the hidden chat list. */
    onChats?: () => void;
}) {
    const me = useMe();

    const [all, setAll] = useState<Overview | null>(null);
    const [problem, setProblem] = useState("");

    const [open, setOpen] = useState<string | null>(null);
    const [find, setFind] = useState("");

    const [adding, setAdding] = useState(false);
    const [invites, setInvites] = useState<Invite[]>([]);

    const look = () =>
        Promise.all([api<Overview>("GET", "/admin"), api<{ invites: Invite[] }>("GET", "/invites")]).then(
            ([o, i]) => {
                setAll(o);
                setInvites(i.invites);
                setProblem("");
            },
            (e: Error) => setProblem(e.message)
        );

    /** Something was changed, so it is read again, also by the rest of the page. */
    const after = (work: Promise<unknown>) =>
        work.then(() => {
            window.dispatchEvent(new Event("users-changed"));
            return look();
        });

    const act = (work: Promise<unknown>) => void after(work).catch((e: Error) => setProblem(e.message));

    useEffect(() => {
        void look();

        const add = () => {
            if (takeWanted()) {
                setAdding(true);
            }
        };

        add();
        window.addEventListener("user-wanted", add);
        return () => window.removeEventListener("user-wanted", add);
    }, []);

    const user = all?.users.find((u) => u.id === open);

    const shown =
        all?.users.filter((u) => `${u.name} ${u.email ?? ""}`.toLowerCase().includes(find.trim().toLowerCase())) ?? [];

    const most = Math.max(1, ...(all?.users.map((u) => sumOf(u.storage)) ?? []));

    return (
        <div className="monitor admin">
            <div className="inner">
                <header className="monitor-head">
                    {onChats && <IconButton icon="sidebar" size={18} label="Show chats" onClick={onChats} />}
                    {user && <IconButton icon="left" size={18} label="All users" onClick={() => setOpen(null)} />}
                    <div>
                        <h2>{user ? user.name : "Admin center"}</h2>
                        <p>{user ? user.email : all ? count(all.users.length, "user") : "Reading…"}</p>
                    </div>
                    <span className="space" />
                    {!user && <IconButton icon="retry" label="Read again" onClick={() => void look()} />}
                    {!user && (
                        <button type="button" className="primary" onClick={() => setAdding(true)}>
                            <Icon name="plus" size={14} />
                            Add a user
                        </button>
                    )}
                </header>
                {problem && (
                    <p className="outcome error" role="alert">
                        {problem}
                    </p>
                )}
                {all && user && (
                    <OneUser
                        key={user.id}
                        user={user}
                        told={!!settings?.show_looks}
                        admins={all.users.filter((u) => u.admin && !u.off).length}
                        act={act}
                        after={after}
                        onGone={() => setOpen(null)}
                    />
                )}
                {all && !user && (
                    <>
                        <dl className="admin-totals">
                            <div>
                                <dt>Pictures</dt>
                                <dd>{size(all.storage.pictures)}</dd>
                            </div>
                            <div>
                                <dt>Chats and settings</dt>
                                <dd>{size(all.storage.database)}</dd>
                            </div>
                            <div>
                                <dt>Texts in the Library</dt>
                                <dd>{size(all.storage.library)}</dd>
                            </div>
                            <div>
                                <dt>In all</dt>
                                <dd>{size(all.storage.pictures + all.storage.database + all.storage.library)}</dd>
                            </div>
                        </dl>
                        {all.users.length > 5 && (
                            <input
                                type="search"
                                aria-label="Find a user"
                                placeholder="Find a user"
                                value={find}
                                onChange={(e) => setFind(e.target.value)}
                            />
                        )}
                        <ul className="admin-users" aria-label="Users">
                            {shown.map((u) => (
                                <li key={u.id} className={u.off ? "off" : ""}>
                                    <button type="button" aria-label={`Open ${u.name}`} onClick={() => setOpen(u.id)}>
                                        <Avatar name={u.name} size={38} />
                                        <span className="who">
                                            <b>
                                                {u.name}
                                                {u.id === me.id && <small> (you)</small>}
                                            </b>
                                            <small>{u.email ?? "No email yet"}</small>
                                        </span>
                                        <span className="role">
                                            <Role user={u} />
                                        </span>
                                        <span className="user-fact">
                                            <small>Last here</small>
                                            {ago(u.seen_at)}
                                        </span>
                                        <span className="user-fact">
                                            <small>Chats</small>
                                            {u.chats.toLocaleString()}
                                        </span>
                                        <span className="user-fact wide">
                                            <small>Storage</small>
                                            {size(sumOf(u.storage))}
                                            <i>
                                                <i style={{ width: `${(100 * sumOf(u.storage)) / most}%` }} />
                                            </i>
                                        </span>
                                        <Icon name="right" size={16} />
                                    </button>
                                </li>
                            ))}
                            {!shown.length && <li className="hint">Nobody is called that.</li>}
                        </ul>
                        <OpenInvites invites={invites} onChanged={() => void look()} onError={setProblem} />
                        {settings && (
                            <Card title="Accounts">
                                <Switch
                                    label="People can register themselves"
                                    checked={settings.registration}
                                    hint="The sign-in page then has “Create an account”, for everyone who can reach it. They become ordinary users who may not use this computer."
                                    onChange={(registration) => onSettings({ registration })}
                                />
                                <Switch
                                    label="Tell users about Proxy as"
                                    checked={settings.show_looks}
                                    hint="They see under “Your account” when an administrator looked at CalHarness as them, also for earlier times. The record here is always kept."
                                    onChange={(show_looks) => onSettings({ show_looks })}
                                />
                            </Card>
                        )}
                        <AdminSettings onChanged={onChanged} />
                    </>
                )}
            </div>
            {adding && (
                <AddUser
                    onSaved={() => {
                        window.dispatchEvent(new Event("users-changed"));
                        void look();
                    }}
                    onClose={() => setAdding(false)}
                />
            )}
        </div>
    );
}

const Role = ({ user }: { user: User }) => (
    <>
        {user.off && <em className="role-badge off">Off</em>}
        <em className={`role-badge ${user.admin ? "admin" : ""}`}>{user.admin ? "Administrator" : "User"}</em>
    </>
);

function Card({ title, hint, children }: { title: string; hint?: ReactNode; children: ReactNode }) {
    return (
        <section className="admin-card" aria-label={title}>
            <h3>{title}</h3>
            {hint && <p className="hint">{hint}</p>}
            {children}
        </section>
    );
}

function OneUser({
    user,
    told,
    admins,
    act,
    after,
    onGone
}: {
    user: User;
    /** They see when Proxy as was used. */
    told: boolean;
    /** How many can run the app. */
    admins: number;
    act: (work: Promise<unknown>) => void;
    after: (work: Promise<unknown>) => Promise<unknown>;
    onGone: () => void;
}) {
    const me = useMe();
    const self = user.id === me.id;
    const last = user.admin && !user.off && admins < 2;
    const path = `/users/${user.id}`;

    const [asking, setAsking] = useState<ConfirmRequest | null>(null);
    const [password, setPassword] = useState(false);
    const [looking, setLooking] = useState(false);
    const [secret, setSecret] = useState("");

    const change = (body: object) => act(api("PATCH", path, body));

    return (
        <div className="admin-one">
            <Card title="Account">
                <div className="admin-account">
                    <Avatar name={user.name} size={46} />
                    <div>
                        <Input
                            aria-label={`Name of ${user.name}`}
                            maxLength={60}
                            value={user.name}
                            onSave={(name) => change({ name })}
                        />
                        <Input
                            aria-label={`Email of ${user.name}`}
                            type="email"
                            maxLength={200}
                            placeholder="Email, to sign in with"
                            value={user.email ?? ""}
                            onSave={(email) => change({ email })}
                        />
                    </div>
                </div>
                <p className="hint">
                    Here since {day(user.created_at)}, last seen: {ago(user.seen_at).toLowerCase()}.
                </p>
                {!self && (
                    <div className="admin-buttons">
                        <button
                            type="button"
                            disabled={user.off}
                            onClick={() =>
                                act(
                                    api<{ key: string }>("POST", "/invites", { user: user.id }).then((r) =>
                                        setSecret(r.key)
                                    )
                                )
                            }
                        >
                            Link for a new password
                        </button>
                        <button type="button" onClick={() => setPassword(true)}>
                            Give a new password
                        </button>
                    </div>
                )}
            </Card>
            <Card title="Rights">
                <Switch
                    label="Administrator"
                    disabled={last || user.off}
                    checked={user.admin}
                    hint={
                        last
                            ? "The last administrator stays one. Make somebody else one first."
                            : "Settings, tool servers, plugins, models, and everybody's account. As much as you can do."
                    }
                    onChange={(admin) =>
                        setAsking(
                            admin
                                ? {
                                      title: `Make ${user.name} an administrator?`,
                                      action: "Make administrator",
                                      text: `${user.name} can then change all settings and accounts, use this computer, and take your own rights away.`,
                                      run: () => change({ admin })
                                  }
                                : {
                                      title: self ? "Step back as administrator?" : `Make ${user.name} a user?`,
                                      action: self ? "Step back" : "Make a user",
                                      text: self
                                          ? "You lose this page and most settings. Another administrator can give it back."
                                          : `${user.name} loses the settings and this page. Their chats stay.`,
                                      run: () => change({ admin })
                                  }
                        )
                    }
                />
                <Switch
                    label="May use this computer"
                    disabled={user.admin}
                    checked={user.computer}
                    hint={
                        user.admin
                            ? "Comes with being an administrator."
                            : "Its files, commands, images and tool servers, in their chats and in shared ones."
                    }
                    onChange={(computer) => change({ computer })}
                />
                {!self && (
                    <Switch
                        label="Can sign in"
                        disabled={last}
                        checked={!user.off}
                        hint="Switched off, they are signed out everywhere and nothing is deleted."
                        onChange={(on) => change({ off: !on })}
                    />
                )}
            </Card>
            <Card title="Storage">
                <dl className="admin-sizes">
                    <div>
                        <dt>Pictures and attachments</dt>
                        <dd>{size(user.storage.pictures)}</dd>
                    </div>
                    <div>
                        <dt>
                            Texts of {count(user.chats, "chat")}, {count(user.messages, "message")}
                        </dt>
                        <dd>{size(user.storage.chats)}</dd>
                    </div>
                    <div>
                        <dt>Texts in the Library, of {count(user.files, "file")}</dt>
                        <dd>{size(user.storage.library)}</dd>
                    </div>
                    <div className="sum">
                        <dt>In {count(user.workspaces, "workspace")}</dt>
                        <dd>{size(sumOf(user.storage))}</dd>
                    </div>
                </dl>
            </Card>
            <Card title="Signed in">
                {user.sessions.length ? (
                    <ul className="people">
                        {user.sessions.map((s) => (
                            <li key={s.id}>
                                <Icon name="link" size={16} />
                                <span>
                                    {s.browser || "A browser"}
                                    <small>
                                        Since {day(s.created_at)}, last used {ago(s.used_at).toLowerCase()}
                                    </small>
                                </span>
                                {!self && (
                                    <button
                                        type="button"
                                        aria-label={`Sign out of ${s.browser || "a browser"}`}
                                        onClick={() => act(api("DELETE", `${path}/sessions/${s.id}`))}
                                    >
                                        Sign out
                                    </button>
                                )}
                            </li>
                        ))}
                    </ul>
                ) : (
                    <p className="hint">Nowhere at the moment.</p>
                )}
                {!self && user.sessions.length > 1 && (
                    <button type="button" onClick={() => act(api("DELETE", `${path}/sessions/all`))}>
                        Sign out everywhere
                    </button>
                )}
            </Card>
            {!self && !user.admin && (
                <Card
                    title="Proxy as"
                    hint={`See CalHarness as ${user.name} sees it, for example to find out what is wrong. You can read their chats but change nothing, and it ends after 30 minutes.${told ? ` ${user.name} can see when it was done.` : ""}`}
                >
                    <button type="button" onClick={() => setLooking(true)}>
                        <Icon name="eye" size={15} />
                        Proxy as {user.name}…
                    </button>
                </Card>
            )}
            {user.looks.length > 0 && (
                <Card title="Record of Proxy as">
                    <Looks looks={user.looks} />
                </Card>
            )}
            {!self && !user.first && (
                <Card title="Remove" hint="Their workspaces and chats are not deleted. They become yours.">
                    <button
                        type="button"
                        className="danger"
                        disabled={last}
                        onClick={() =>
                            setAsking({
                                title: `Remove ${user.name}?`,
                                action: "Remove",
                                text: `${user.name} cannot sign in any more. ${count(user.workspaces, "workspace")} with ${count(user.chats, "chat")} become yours. To keep them out for a while only, switch off “Can sign in”.`,
                                run: () => act(api("DELETE", path).then(onGone))
                            })
                        }
                    >
                        <Icon name="trash" size={14} />
                        Remove {user.name}
                    </button>
                </Card>
            )}
            {asking && <Confirm request={asking} onClose={() => setAsking(null)} />}
            {password && (
                <PasswordDialog
                    title={`Password of ${user.name}`}
                    has={false}
                    keep
                    about={`This replaces the password of ${user.name}, who then has to sign in again.`}
                    save={(_, word) => after(api("PATCH", path, { password: word })).then(() => {})}
                    onClose={() => setPassword(false)}
                />
            )}
            {secret && (
                <Dialog title={`New password for ${user.name}`} onClose={() => setSecret("")}>
                    <MadeLink secret={secret} password onClose={() => setSecret("")} />
                </Dialog>
            )}
            {looking && <ProxyDialog user={user} told={told} onClose={() => setLooking(false)} />}
        </div>
    );
}

function ProxyDialog({ user, told, onClose }: { user: User; told: boolean; onClose: () => void }) {
    const [password, setPassword] = useState("");
    const [problem, setProblem] = useState("");

    const start = () =>
        void api("POST", `/users/${user.id}/look`, { password }).then(
            () => {
                location.hash = "/";
                location.reload();
            },
            (e: Error) => setProblem(e.message)
        );

    return (
        <Dialog title={`Proxy as ${user.name}?`} onClose={onClose}>
            <form
                onSubmit={(e) => {
                    e.preventDefault();
                    start();
                }}
            >
                <p>
                    You will see their chats, Library and look, but change nothing. Workspaces with a password stay
                    closed. It is written down{told ? `, and ${user.name} can see it` : " for administrators"}.
                </p>
                <Field label="Your own password">
                    <input
                        type="password"
                        autoComplete="current-password"
                        autoFocus
                        value={password}
                        onChange={(e) => {
                            setPassword(e.target.value);
                            setProblem("");
                        }}
                    />
                </Field>
                {problem && (
                    <p className="outcome error" role="alert">
                        {problem}
                    </p>
                )}
                <footer>
                    <button type="button" onClick={onClose}>
                        Cancel
                    </button>
                    <button type="submit" className="primary" disabled={!password}>
                        Start
                    </button>
                </footer>
            </form>
        </Dialog>
    );
}

/** When an administrator looked at CalHarness as somebody. */
export function Looks({ looks }: { looks: Look[] }) {
    const time = (at: number) => new Date(at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });

    return (
        <ul className="people looks">
            {looks.map((l) => (
                <li key={l.started_at}>
                    <Icon name="eye" size={16} />
                    <span>
                        {l.by}
                        <small>
                            {day(l.started_at)}, {time(l.started_at)} to {l.ended_at ? time(l.ended_at) : "now"}
                        </small>
                    </span>
                </li>
            ))}
        </ul>
    );
}
