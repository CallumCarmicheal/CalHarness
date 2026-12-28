import { useEffect, useState } from "react";
import { api } from "./api";
import { copyText } from "./clipboard";
import { Icon } from "./icons";
import { AccountFields, checkAccount, day, PasswordFields, remember, type Account } from "./Users";
import type { Person } from "./types";
import { Confirm, Dialog, Field, IconButton, Slant, Switch, type ConfirmRequest } from "./ui";
import { serverName } from "./serverName";

export interface Invite {
    id: string;
    /** Whose password it is for, or none for a new account. */
    user: string | null;
    name: string;
    email: string;
    admin: boolean;
    computer: boolean;
    by: string;
    expires_at: number;
}

interface Look {
    /** Only a new password. */
    password: boolean;
    name: string;
    email: string;
    by: string;
    expires_at: number;
}

const EMPTY: Account = { name: "", email: "", password: "", again: "" };

const when = (at: number) =>
    `${day(at)}, ${new Date(at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`;

const onlyHere = () => /^(localhost|127\.|\[::1\])/.test(location.hostname);

/** What a link of an administrator opens, whoever is signed in with this browser. */
export function InvitePage({
    secret,
    user,
    onDone,
    onAway
}: {
    secret: string;
    /** Who is signed in here now. */
    user: Person | null;
    onDone: () => void;
    onAway: () => void;
}) {
    const [look, setLook] = useState<Look | null>(null);
    const [gone, setGone] = useState("");

    const [account, setAccount] = useState(EMPTY);
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        api<Look>("POST", "/invite", { key: secret }).then(
            (l) => {
                setLook(l);
                setAccount({ ...EMPTY, name: l.name, email: l.email });
            },
            (e: Error) => setGone(e.message)
        );
    }, [secret]);

    const save = () => {
        const problem = checkAccount(look?.password ? { ...account, name: "-", email: "a@b" } : account);

        if (problem) {
            return setError(problem);
        }

        setBusy(true);
        const { again: _, ...body } = account;

        api("POST", "/invite/use", { key: secret, ...(look?.password ? { password: body.password } : body) }).then(
            () => {
                remember({ login: body.email.trim() || body.name, name: body.name.trim() });
                onDone();
            },
            (e: Error) => {
                setError(e.message);
                setBusy(false);
            }
        );
    };

    if (gone) {
        return (
            <main className="gate">
                <h1>{serverName()}</h1>
                <p role="alert">{gone}</p>
                <button type="button" onClick={onAway}>
                    {user ? "Go on" : "Sign in"}
                </button>
            </main>
        );
    }

    if (!look) {
        return null;
    }

    return (
        <main className="gate">
            <h1>{serverName()}</h1>
            <p className="hint">
                {look.password ? `Choose a new password, ${look.name}` : `${look.by} invites you. Make your account.`}
            </p>
            <form
                onSubmit={(e) => {
                    e.preventDefault();
                    save();
                }}
            >
                {look.password ? (
                    <PasswordFields
                        value={account}
                        onChange={(v) => {
                            setAccount(v);
                            setError("");
                        }}
                    />
                ) : (
                    <AccountFields
                        value={account}
                        onChange={(v) => {
                            setAccount(v);
                            setError("");
                        }}
                    />
                )}
                {user && <p className="hint">{user.name} is signed in with this browser, and will be signed out.</p>}
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                <button type="submit" className="primary" disabled={busy}>
                    {look.password ? "Save and sign in" : "Create account"}
                </button>
            </form>
            {user && (
                <button type="button" className="link" onClick={onAway}>
                    Not now
                </button>
            )}
        </main>
    );
}

/** On the sign-in page, while an administrator allows it. */
export function Register({ onDone, onBack }: { onDone: () => void; onBack: () => void }) {
    const [account, setAccount] = useState(EMPTY);
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);

    const save = () => {
        const problem = checkAccount(account);

        if (problem) {
            return setError(problem);
        }

        setBusy(true);
        const { again: _, ...body } = account;

        api("POST", "/register", body).then(
            () => {
                remember({ login: body.email.trim(), name: body.name.trim() });
                onDone();
            },
            (e: Error) => {
                setError(e.message);
                setBusy(false);
            }
        );
    };

    return (
        <main className="gate">
            <h1>{serverName()}</h1>
            <p className="hint">Create an account</p>
            <form
                onSubmit={(e) => {
                    e.preventDefault();
                    save();
                }}
            >
                <AccountFields
                    value={account}
                    onChange={(v) => {
                        setAccount(v);
                        setError("");
                    }}
                />
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                <button type="submit" className="primary" disabled={busy}>
                    Create account
                </button>
            </form>
            <button type="button" className="link" onClick={onBack}>
                I have an account
            </button>
        </main>
    );
}

/** The link, which is only known now. */
export function MadeLink({
    secret,
    password = false,
    onClose
}: {
    secret: string;
    password?: boolean;
    onClose: () => void;
}) {
    const [copied, setCopied] = useState(false);
    const address = `${location.origin}/#invite=${secret}`;

    return (
        <div className="made-link">
            <p>
                {password
                    ? "Send this link to them. They choose a new password with it, and are signed out everywhere else."
                    : "Send this link to them. They choose their password themselves, and you never see it."}
            </p>
            <input className="code" readOnly aria-label="The link" value={address} onFocus={(e) => e.target.select()} />
            <p className="hint">
                It works once and for 48 hours, for whoever has it. It is not shown again.
                {onlyHere()
                    ? " It starts with an address that only this computer knows. For somebody else, open CalHarness at the address they use and make the link there."
                    : ""}
            </p>
            <footer>
                <button type="button" onClick={onClose}>
                    Done
                </button>
                <button
                    type="button"
                    className="primary"
                    onClick={() =>
                        void copyText(address).then(
                            () => setCopied(true),
                            () => {}
                        )
                    }
                >
                    <Icon name={copied ? "check" : "copy"} size={14} />
                    {copied ? "Copied" : "Copy the link"}
                </button>
            </footer>
        </div>
    );
}

/** A new user: by a link, or with a password that the administrator gives them. */
export function AddUser({ onSaved, onClose }: { onSaved: () => void; onClose: () => void }) {
    const [way, setWay] = useState<"link" | "password">("link");
    const [secret, setSecret] = useState("");

    const [account, setAccount] = useState(EMPTY);
    const [admin, setAdmin] = useState(false);
    const [computer, setComputer] = useState(false);

    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);

    const save = async () => {
        const { again: _, password, ...who } = account;
        const problem = way === "password" ? checkAccount(account) : "";

        if (problem) {
            return setError(problem);
        }

        setBusy(true);

        try {
            if (way === "password") {
                await api("POST", "/users", { ...who, password, computer });
            } else {
                setSecret(
                    (
                        await api<{ key: string }>("POST", "/invites", {
                            name: who.name.trim(),
                            email: who.email.trim(),
                            admin,
                            computer
                        })
                    ).key
                );
            }

            onSaved();

            if (way === "password") {
                onClose();
            }
        } catch (e) {
            setError((e as Error).message);
        }

        setBusy(false);
    };

    const change = (next: Account) => {
        setAccount(next);
        setError("");
    };

    return (
        <Dialog title="Add a user" onClose={onClose}>
            {secret ? (
                <MadeLink secret={secret} onClose={onClose} />
            ) : (
                <form
                    className="account-form"
                    onSubmit={(e) => {
                        e.preventDefault();
                        void save();
                    }}
                >
                    <Slant
                        label="How"
                        options={{ link: "Send a link", password: "Set a password" }}
                        value={way}
                        onChange={(w) => {
                            setWay(w);
                            setError("");
                        }}
                    />
                    {way === "password" ? (
                        <AccountFields value={account} other onChange={change} />
                    ) : (
                        <>
                            <Field label="Full name" hint="Can stay empty. They can change it.">
                                <input
                                    autoFocus
                                    maxLength={60}
                                    autoComplete="off"
                                    value={account.name}
                                    onChange={(e) => change({ ...account, name: e.target.value })}
                                />
                            </Field>
                            <Field label="Email" hint="Can stay empty too. Nothing is sent to it.">
                                <input
                                    type="email"
                                    maxLength={200}
                                    autoComplete="off"
                                    value={account.email}
                                    onChange={(e) => change({ ...account, email: e.target.value })}
                                />
                            </Field>
                            <Switch
                                label="Administrator"
                                checked={admin}
                                hint="All settings and everybody's account, as you."
                                onChange={setAdmin}
                            />
                        </>
                    )}
                    <Switch
                        label="May use this computer"
                        disabled={way === "link" && admin}
                        checked={computer || (way === "link" && admin)}
                        hint="Its files, commands, images and tool servers."
                        onChange={setComputer}
                    />
                    {error && (
                        <p className="outcome error" role="alert">
                            {error}
                        </p>
                    )}
                    <footer>
                        <button type="button" onClick={onClose}>
                            Cancel
                        </button>
                        <button type="submit" className="primary" disabled={busy}>
                            {way === "link" ? "Make the link" : "Add"}
                        </button>
                    </footer>
                </form>
            )}
        </Dialog>
    );
}

/** The links that nobody has used yet. */
export function OpenInvites({
    invites,
    onChanged,
    onError
}: {
    invites: Invite[];
    onChanged: () => void;
    onError: (text: string) => void;
}) {
    const [made, setMade] = useState<{ secret: string; password: boolean } | null>(null);
    const [asking, setAsking] = useState<ConfirmRequest | null>(null);

    const failed = (e: Error) => onError(e.message);

    if (!invites.length && !made) {
        return null;
    }

    return (
        <section className="admin-card" aria-label="Open links">
            <h3>Links nobody has used yet</h3>
            <ul className="people">
                {invites.map((i) => {
                    const who = i.name || i.email || "Somebody new";

                    return (
                        <li key={i.id}>
                            <Icon name={i.user ? "lock" : "user"} size={16} />
                            <span>
                                {i.user ? `New password for ${who}` : who}
                                <small>
                                    {[
                                        i.name && i.email,
                                        !i.user &&
                                            (i.admin
                                                ? "Administrator"
                                                : i.computer
                                                  ? "User, may use this computer"
                                                  : "User"),
                                        `by ${i.by}`,
                                        `until ${when(i.expires_at)}`
                                    ]
                                        .filter(Boolean)
                                        .join(" · ")}
                                </small>
                            </span>
                            <IconButton
                                icon="retry"
                                size={15}
                                label={`New link for ${who}`}
                                onClick={() =>
                                    setAsking({
                                        title: `Make a new link for ${who}?`,
                                        action: "New link",
                                        safe: true,
                                        text: "The one from before stops working. The new one works for 48 hours.",
                                        run: () =>
                                            void api<{ key: string }>("POST", `/invites/${i.id}/renew`).then((r) => {
                                                setMade({ secret: r.key, password: !!i.user });
                                                onChanged();
                                            }, failed)
                                    })
                                }
                            />
                            <IconButton
                                icon="trash"
                                size={15}
                                label={`Take back the link for ${who}`}
                                onClick={() => void api("DELETE", `/invites/${i.id}`).then(onChanged, failed)}
                            />
                        </li>
                    );
                })}
            </ul>
            {made && (
                <Dialog title="The new link" onClose={() => setMade(null)}>
                    <MadeLink {...made} onClose={() => setMade(null)} />
                </Dialog>
            )}
            {asking && <Confirm request={asking} onClose={() => setAsking(null)} />}
        </section>
    );
}
