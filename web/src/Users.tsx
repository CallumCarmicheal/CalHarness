import { MenuContext, type MenuItem } from "./ContextMenu";
import { InvitePage, Register } from "./Invites";
import { Setup } from "./Setup";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Looks } from "./AdminPage";
import { api } from "./api";
import { fromAddress } from "./entry";
import { Input } from "./fields";
import { Icon } from "./icons";
import { onSession, tellSession } from "./locking";
import type { Level, Person, Workspace } from "./types";
import { Dialog, Field, Group, IconButton, Switch } from "./ui";
import { serverName, setServerName } from "./serverName";

/** Whose page this is. */
export type Me = Person & {
    /** CALHARNESS_AUTO_LOGIN may sign this user in. */
    auto_login?: boolean;
    /** What the model calls this user, and whether it is told a name. Only of oneself. */
    nickname?: string;
    tell_name?: boolean;
    waiting: Waiting[];
    /** An administrator looks at CalHarness as this user, until then. */
    looking: { by: string; until: number } | null;
};

export interface Look {
    by: string;
    started_at: number;
    ended_at: number | null;
}

/** Someone else who stays signed in with this browser, by their own wish. */
export interface Waiting {
    id: string;
    name: string;
    login: string;
}

export const MeContext = createContext<Me>({
    id: "first",
    name: "Me",
    email: null,
    admin: true,
    computer: true,
    has_password: true,
    waiting: [],
    looking: null
});

export const useMe = () => useContext(MeContext);

const RANK: Record<Level | "", number> = { "": 0, read: 1, interact: 2, full: 3, own: 4 };

export const atLeast = (level: Level | "" | undefined, needed: Level) => RANK[level ?? "own"] >= RANK[needed];

export const LEVELS: Record<"read" | "interact" | "full", { name: string; hint: string }> = {
    read: { name: "Read", hint: "Can read the chats, and nothing else" },
    interact: { name: "Read and interact", hint: "Can also write in the chats that are there" },
    full: { name: "Full access", hint: "Can also start, change and delete chats" }
};

interface Answer {
    user: Person | null;
    /** What this server is called, for whoever asks. */
    title: string;
    waiting: Waiting[];
    looking: Me["looking"];
    /** Whoever is signed in here has locked CalHarness. */
    locked: { name: string } | null;
    /** Nobody has an account yet. */
    setup: boolean;
    /** People can make their own account. */
    register: boolean;
    /** Nothing was set up yet. */
    new: boolean;
}

/** The page that CalHarness opens at its start can have a ticket, which signs in once. */
let ticket = fromAddress("ticket");
const invited = fromAddress("invite");

/** Shows the app, or asks who is there first. */
export function Gate({ children }: { children: ReactNode }) {
    const [answer, setAnswer] = useState<Answer | null>(null);
    const [problem, setProblem] = useState("");
    /** The welcome goes on after its first step made the account. */
    const [welcome, setWelcome] = useState(false);
    const [secret, setSecret] = useState(invited);

    const look = useCallback(() => {
        api<Answer>("GET", "/me").then(
            async (a) => {
                if (ticket && !a.user && !a.setup && !a.locked) {
                    const mine = ticket;

                    ticket = "";

                    a = await api("POST", "/session/ticket", { ticket: mine }).then(
                        () => api<Answer>("GET", "/me"),
                        () => a
                    );

                    if (a.user) {
                        remember({ login: loginOf(a.user), name: a.user.name });
                    }
                }

                setServerName(a.title);

                if (!a.user) {
                    document.title = a.title;
                }

                setAnswer(a);

                if (a.new) {
                    setWelcome(true);
                }

                setProblem("");
            },
            (e: Error) => setProblem(e.message)
        );
    }, []);

    /** The page is taken away, and comes back on the same chat, as that is in the address. */
    const shut = useCallback(() => {
        setAnswer((a) => (a?.user ? { ...a, user: null, waiting: [], locked: { name: a.user.name } } : a));
    }, []);

    useEffect(() => {
        if (answer?.locked) {
            document.title = answer.title;
        }
    }, [answer]);

    useEffect(() => {
        look();

        // A link that is opened in a tab where CalHarness is open already does not load it anew.
        const moved = () => {
            const found = fromAddress("invite");

            if (found) {
                setSecret(found);
            }
        };

        window.addEventListener("hashchange", moved);
        window.addEventListener("signed-out", look);
        window.addEventListener("users-changed", look);
        window.addEventListener("session-locked", shut);

        // A tab that is told of it closes at once, also when the server does not answer.
        const stop = onSession((locked) => {
            if (locked) {
                shut();
            } else {
                look();
            }
        });

        return () => {
            stop();
            window.removeEventListener("session-locked", shut);
            window.removeEventListener("hashchange", moved);
            window.removeEventListener("signed-out", look);
            window.removeEventListener("users-changed", look);
        };
    }, [look, shut]);

    if (!answer) {
        return problem ? (
            <div className="gate">
                <p role="alert">{problem}</p>
                <button type="button" onClick={look}>
                    Try again
                </button>
            </div>
        ) : null;
    }

    if (answer.locked) {
        return <LockedPage name={answer.locked.name} onOpen={look} />;
    }

    if (secret && !answer.setup) {
        return (
            <InvitePage
                key={secret}
                secret={secret}
                user={answer.user}
                onDone={() => {
                    location.reload();
                }}
                onAway={() => setSecret("")}
            />
        );
    }

    if (welcome) {
        return (
            <Setup
                onDone={() => {
                    setWelcome(false);
                    look();
                }}
            />
        );
    }

    if (answer.setup) {
        return <Setup short onDone={look} />;
    }

    if (!answer.user) {
        return <SignIn waiting={answer.waiting} register={answer.register} onDone={look} />;
    }

    return (
        <MeContext.Provider
            key={answer.user.id}
            value={{ ...answer.user, waiting: answer.waiting, looking: answer.looking }}
        >
            {answer.looking && <LookingBar name={answer.user.name} until={answer.looking.until} />}
            {children}
        </MeContext.Provider>
    );
}

/** Stays over everything while an administrator looks at CalHarness as somebody else. */
function LookingBar({ name, until }: { name: string; until: number }) {
    const [left, setLeft] = useState(until - Date.now());
    const [problem, setProblem] = useState("");

    const back = () => {
        location.hash = "/admin";
        location.reload();
    };

    useEffect(() => {
        document.documentElement.classList.add("looking");

        const timer = setInterval(() => {
            setLeft(until - Date.now());

            if (Date.now() > until) {
                back();
            }
        }, 1000);

        return () => {
            clearInterval(timer);
            document.documentElement.classList.remove("looking");
        };
    }, [until]);

    return (
        <div className="looking-bar" role="status" aria-label="Proxy as">
            <Icon name="eye" size={16} />
            <span>
                You see CalHarness as <b>{name}</b>. Nothing can be changed.
            </span>
            <small>{Math.max(1, Math.ceil(left / 60_000))} min left</small>
            {problem && <span role="alert">{problem}</span>}
            <button
                type="button"
                onClick={() => void api("DELETE", "/session/look").then(back, (e: Error) => setProblem(e.message))}
            >
                Stop
            </button>
        </div>
    );
}

interface Known {
    login: string;
    name: string;
}

/** Who signed in with this browser before. The server tells nobody who its users are. */
const known = (): Known[] => {
    try {
        const list = JSON.parse(localStorage.getItem("accounts") ?? "[]");

        return Array.isArray(list)
            ? list.filter((k) => typeof k?.login === "string" && typeof k?.name === "string")
            : [];
    } catch {
        return [];
    }
};

export const remember = (who: Known) =>
    localStorage.setItem(
        "accounts",
        JSON.stringify([who, ...known().filter((k) => k.login.toLowerCase() !== who.login.toLowerCase())].slice(0, 12))
    );

const forget = (login: string) =>
    localStorage.setItem("accounts", JSON.stringify(known().filter((k) => k.login !== login)));

/** The first letters of a name, on a colour of its own. */
export function Avatar({
    name,
    size = 30,
    place = false
}: {
    name: string;
    size?: number;
    /** A workspace, not a person. */
    place?: boolean;
}) {
    const words = name.trim().split(/\s+/);

    const letters = [words[0], words.length > 1 && !place ? words.at(-1)! : ""]
        .map((w) => [...w][0] ?? "")
        .join("")
        .toUpperCase();

    const hue = [...name].reduce((n, c) => (n * 31 + c.codePointAt(0)!) % 360, 7);

    return (
        <b
            className={place ? "avatar square" : "avatar"}
            aria-hidden="true"
            style={
                {
                    width: size,
                    height: size,
                    fontSize: size * (place ? 0.46 : 0.4),
                    "--hue": hue
                } as React.CSSProperties
            }
        >
            {letters}
        </b>
    );
}

const same = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
const loginOf = (me: Person) => me.email ?? me.name;

/** Who wants to stay signed in with this browser while someone else uses it. Each decides for themself. */
const staying = (): string[] => {
    try {
        const list = JSON.parse(localStorage.getItem("stay") ?? "[]");

        return Array.isArray(list) ? list.filter((s) => typeof s === "string") : [];
    } catch {
        return [];
    }
};

const stays = (login: string) => staying().some((s) => same(s, login));

const setStays = (login: string, on: boolean) =>
    localStorage.setItem("stay", JSON.stringify([...staying().filter((s) => !same(s, login)), ...(on ? [login] : [])]));

/** Someone who stayed signed in goes on without a password. */
const resume = (who: Waiting) => api("POST", "/session/resume", { user: who.id });

export function SignIn({
    onDone,
    note,
    waiting = [],
    register = false
}: {
    onDone: () => void;
    note?: string;
    waiting?: Waiting[];
    register?: boolean;
}) {
    const [registering, setRegistering] = useState(false);
    const all = () => [...known(), ...waiting.filter((w) => !known().some((k) => same(k.login, w.login)))];
    const [people, setPeople] = useState<Known[]>(all);
    const there = (k: Known) => waiting.find((w) => same(w.login, k.login));

    const [chosen, setChosen] = useState<Known | null>(
        () =>
            people.find((k) => k.login === sessionStorage.getItem("switch-to")) ??
            (people.length === 1 && !there(people[0]) ? people[0] : null)
    );

    const [other, setOther] = useState(!people.length);
    const [login, setLogin] = useState("");
    const [password, setPassword] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);

    const pick = (who: Known | null) => {
        setChosen(who);
        setOther(!who);
        setPassword("");
        setError("");
    };

    const enter = async () => {
        const as = chosen?.login ?? login.trim();

        setBusy(true);

        try {
            await api("POST", "/session", { login: as, password });
            const { user } = await api<Answer>("GET", "/me");

            if (user) {
                forget(as);
                remember({ login: user.email ?? user.name, name: user.name });
            }

            sessionStorage.removeItem("switch-to");
            onDone();
        } catch (e) {
            setError((e as Error).message);
            setPassword("");
            setBusy(false);
        }
    };

    if (registering) {
        return <Register onDone={onDone} onBack={() => setRegistering(false)} />;
    }

    return (
        <main className="gate">
            <h1>{serverName()}</h1>
            {note && <p className="hint">{note}</p>}
            <p className="hint">{chosen ? "Welcome back" : people.length && !other ? "Who is there?" : "Sign in"}</p>
            {!chosen && !other && (
                <ul>
                    {people.map((k) => (
                        <li key={k.login}>
                            <button
                                type="button"
                                onClick={() => {
                                    const w = there(k);

                                    if (w) {
                                        resume(w).then(onDone, () => pick(k));
                                    } else {
                                        pick(k);
                                    }
                                }}
                            >
                                <Avatar name={k.name} />
                                <span>
                                    {k.name}
                                    <small>
                                        {[k.login !== k.name && k.login, there(k) && "Still signed in"]
                                            .filter(Boolean)
                                            .join(" · ")}
                                    </small>
                                </span>
                            </button>
                            {!there(k) && (
                                <IconButton
                                    icon="close"
                                    size={12}
                                    label={`Forget ${k.name} in this browser`}
                                    onClick={() => {
                                        forget(k.login);
                                        setPeople(all());

                                        if (!all().length) {
                                            setOther(true);
                                        }
                                    }}
                                />
                            )}
                        </li>
                    ))}
                </ul>
            )}
            {(chosen || other) && (
                <form
                    key={chosen?.login ?? ""}
                    onSubmit={(e) => {
                        e.preventDefault();
                        void enter();
                    }}
                >
                    {chosen ? (
                        <div className="chosen">
                            <Avatar name={chosen.name} size={54} />
                            <b>{chosen.name}</b>
                            <small>{chosen.login !== chosen.name && chosen.login}</small>
                        </div>
                    ) : (
                        <Field label="Email or name">
                            <input
                                autoFocus
                                autoComplete="username"
                                spellCheck={false}
                                value={login}
                                onChange={(e) => {
                                    setLogin(e.target.value);
                                    setError("");
                                }}
                            />
                        </Field>
                    )}
                    <Field label="Password">
                        <input
                            type="password"
                            autoComplete="current-password"
                            autoFocus={!!chosen}
                            value={password}
                            onChange={(e) => {
                                setPassword(e.target.value);
                                setError("");
                            }}
                        />
                    </Field>
                    {error && (
                        <p className="outcome error" role="alert">
                            {error}
                        </p>
                    )}
                    <button type="submit" className="primary" disabled={busy || (!chosen && !login.trim())}>
                        Sign in
                    </button>
                </form>
            )}
            {(chosen || (other && people.length > 0)) && (
                <button
                    type="button"
                    className="link"
                    onClick={() =>
                        chosen && people.length < 2 ? pick(null) : (setChosen(null), setOther(false), setError(""))
                    }
                >
                    {chosen && people.length < 2 ? "Someone else" : "Back to the list"}
                </button>
            )}
            {!chosen && !other && (
                <button type="button" className="link" onClick={() => pick(null)}>
                    Someone else
                </button>
            )}
            {register && !chosen && (
                <button type="button" className="link" onClick={() => setRegistering(true)}>
                    Create an account
                </button>
            )}
        </main>
    );
}

export interface Account {
    name: string;
    email: string;
    password: string;
    again: string;
}

/** What is wrong with it, or nothing. The server looks again. */
export const checkAccount = (a: Account) =>
    !a.name.trim()
        ? "Tell us your name."
        : !/^\S+@\S+$/.test(a.email.trim())
          ? "Give an email address, such as sam@example.com."
          : a.password.length < 8
            ? "The password needs at least 8 characters."
            : a.password !== a.again
              ? "The two passwords are not the same."
              : "";

export function PasswordFields({ value, onChange }: { value: Account; onChange: (next: Account) => void }) {
    return (
        <>
            <Field label="New password" hint="At least 8 characters.">
                <input
                    type="password"
                    autoComplete="new-password"
                    autoFocus
                    value={value.password}
                    onChange={(e) => onChange({ ...value, password: e.target.value })}
                />
            </Field>
            <Field label="New password once more">
                <input
                    type="password"
                    autoComplete="new-password"
                    value={value.again}
                    onChange={(e) => onChange({ ...value, again: e.target.value })}
                />
            </Field>
        </>
    );
}

export function AccountFields({
    value,
    onChange,
    other = false
}: {
    value: Account;
    onChange: (next: Account) => void;
    /** It is for someone else. */
    other?: boolean;
}) {
    const field = (
        key: keyof Account,
        label: string,
        more: React.InputHTMLAttributes<HTMLInputElement>,
        hint?: string
    ) => (
        <Field label={label} hint={hint}>
            <input value={value[key]} onChange={(e) => onChange({ ...value, [key]: e.target.value })} {...more} />
        </Field>
    );

    return (
        <>
            {field("name", "Full name", { autoFocus: true, maxLength: 60, autoComplete: other ? "off" : "name" })}
            {field(
                "email",
                "Email",
                { type: "email", maxLength: 200, autoComplete: other ? "off" : "email" },
                other ? "They sign in with it. Nothing is sent to it." : "You sign in with it. Nothing is sent to it."
            )}
            {field(
                "password",
                "Password",
                { type: "password", autoComplete: "new-password" },
                "At least 8 characters."
            )}
            {field("again", "Password once more", { type: "password", autoComplete: "new-password" })}
        </>
    );
}

export const signOut = () =>
    api("DELETE", "/session").then(() => {
        location.hash = "/";
        location.reload();
    });

/** Closes CalHarness in all tabs of this browser until the password is given. What runs goes on. */
export const lockAll = () =>
    api("POST", "/session/lock").then(() => {
        tellSession(true);
        window.dispatchEvent(new Event("session-locked"));
    });

/** In place of everything while it is locked. */
function LockedPage({ name, onOpen }: { name: string; onOpen: () => void }) {
    const [password, setPassword] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const box = useRef<HTMLInputElement>(null);

    const open = () => {
        setBusy(true);

        api("POST", "/session/unlock", { password }).then(
            () => {
                tellSession(false);
                onOpen();
            },
            (e: Error) => {
                setError(e.message);
                setPassword("");
                setBusy(false);
                box.current?.focus();
            }
        );
    };

    return (
        <main className="gate">
            <h1>{serverName()}</h1>
            <form
                onSubmit={(e) => {
                    e.preventDefault();
                    open();
                }}
            >
                <div className="chosen">
                    <Avatar name={name} size={54} />
                    <b>{name}</b>
                    <small>
                        <Icon name="lock" size={13} /> Locked
                    </small>
                </div>
                <Field label="Password">
                    <input
                        ref={box}
                        type="password"
                        autoComplete="current-password"
                        autoFocus
                        value={password}
                        onChange={(e) => {
                            setPassword(e.target.value);
                            setError("");
                        }}
                    />
                </Field>
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                <button type="submit" className="primary" disabled={busy || !password}>
                    Unlock
                </button>
            </form>
            <button
                type="button"
                className="link"
                onClick={() => void signOut().catch((e: Error) => setError(e.message))}
            >
                Sign out
            </button>
        </main>
    );
}

/** Hands the browser to someone else, or to the page that asks who is there. */
export async function switchUser(me: Me, to?: { login: string }) {
    const there = me.waiting.find((w) => to && same(w.login, to.login));

    if (to) {
        sessionStorage.setItem("switch-to", to.login);
    }

    await (stays(loginOf(me)) ? api("POST", "/session/park") : api("DELETE", "/session"));

    if (there) {
        await resume(there).then(
            () => sessionStorage.removeItem("switch-to"),
            () => {}
        );
    } // Else the password is asked for.

    location.hash = "/";
    location.reload();
}

/** Those who can take over here, as far as this browser knows. */
export const otherUsers = (me: Me): (Known & { ready: boolean })[] =>
    me.looking
        ? []
        : [
              ...me.waiting.map((w) => ({ login: w.login, name: w.name, ready: true })),
              ...known()
                  .filter(
                      (k) =>
                          !same(k.login, me.email ?? "") &&
                          !same(k.login, me.name) &&
                          !me.waiting.some((w) => same(w.login, k.login))
                  )
                  .map((k) => ({ ...k, ready: false }))
          ].slice(0, 8);

/** The admin center should open with a new user. */
let wanted = false;

export const takeWanted = () => {
    const is = wanted;

    wanted = false;
    return is;
};

export const askForUser = () => {
    wanted = true;
    window.dispatchEvent(new Event("user-wanted"));
};

/** At the bottom of the chat list: whose page this is and in which workspace, and how to change either. */
export function UserButton({
    workspace,
    onSettings,
    onAdmin,
    onError
}: {
    workspace?: Workspace;
    /** Missing on the page that asks for a password. */
    onSettings?: () => void;
    onAdmin?: () => void;
    onError: (e: unknown) => void;
}) {
    const me = useMe();
    const openMenu = useContext(MenuContext);
    const others = otherUsers(me);
    const go = (to?: { login: string }) => void switchUser(me, to).catch(onError);

    const items: MenuItem[] = [
        { heading: loginOf(me) },
        ...(onSettings ? [{ label: "Your account", icon: "user" as const, onSelect: onSettings }] : []),
        ...(me.admin && onAdmin ? [{ label: "Admin center", icon: "shield" as const, onSelect: onAdmin }] : []),
        ...(me.looking
            ? []
            : [
                  ...others.map((k) => ({
                      label: `Switch to ${k.name}`,
                      mark: <Avatar name={k.name} size={22} />,
                      detail: k.ready ? "Still signed in here" : "",
                      onSelect: () => go(k)
                  })),
                  {
                      label: others.length ? "Someone else…" : "Switch user",
                      icon: "branch" as const,
                      onSelect: () => go()
                  },
                  ...(me.admin && onAdmin
                      ? [
                            {
                                label: "Add a user…",
                                icon: "plus" as const,
                                onSelect: () => {
                                    onAdmin();
                                    askForUser();
                                }
                            }
                        ]
                      : []),
                  {
                      label: "Lock",
                      icon: "lock" as const,
                      detail: "All tabs, by Alt+L",
                      onSelect: () => void lockAll().catch(onError)
                  },
                  { label: "Sign out", icon: "leave" as const, onSelect: () => void signOut().catch(onError) }
              ])
    ];

    return (
        <button
            type="button"
            className="user-button"
            aria-haspopup="menu"
            title="Your account"
            aria-label={`Signed in as ${me.name}${workspace ? `, in ${workspace.name}` : ""}`}
            onClick={(e) => openMenu(e, items, "User")}
        >
            <Avatar name={me.name} size={28} />
            <span>
                <b>{me.name}</b>
                {workspace && <small>{workspace.name}</small>}
            </span>
        </button>
    );
}

/** On a workspace with a password: closed until it was given. */
export const Padlock = ({ workspace }: { workspace: Workspace }) => {
    const says = workspace.locked ? "Locked with a password" : "Has a password, and is open";

    return (
        <span className={workspace.locked ? "padlock" : "padlock open"} role="img" aria-label={says} title={says}>
            <Icon name={workspace.locked ? "lock" : "unlock"} size={15} />
        </span>
    );
};

/** In place of the chats of a workspace whose password was not given yet. */
export function Unlock({
    workspace,
    onOpen,
    onCancel
}: {
    workspace: Workspace;
    onOpen: () => void;
    onCancel: () => void;
}) {
    const [password, setPassword] = useState("");
    const [error, setError] = useState("");

    return (
        <form
            className="unlock"
            onKeyDown={(e) => {
                if (e.key === "Escape") {
                    e.stopPropagation();
                    onCancel();
                }
            }}
            onSubmit={(e) => {
                e.preventDefault();

                api("POST", `/workspaces/${workspace.id}/unlock`, { password }).then(onOpen, (problem: Error) => {
                    setError(problem.message);
                    setPassword("");
                });
            }}
        >
            <Icon name="lock" size={26} />
            <h2>{workspace.name} has a password</h2>
            <div>
                <input
                    type="password"
                    aria-label={`Password of ${workspace.name}`}
                    autoFocus
                    autoComplete="off"
                    value={password}
                    onChange={(e) => {
                        setPassword(e.target.value);
                        setError("");
                    }}
                />
                <button type="submit" className="primary" disabled={!password}>
                    Open
                </button>
                <button type="button" onClick={onCancel}>
                    Cancel
                </button>
            </div>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
        </form>
    );
}

/** A new password, and the old one if there is one. */
export function PasswordDialog({
    title,
    has,
    keep = false,
    about,
    save,
    onClose
}: {
    title: string;
    has: boolean;
    /** It cannot be taken away. */
    keep?: boolean;
    about: string;
    save: (current: string, password: string) => Promise<unknown>;
    onClose: () => void;
}) {
    const [current, setCurrent] = useState("");
    const [first, setFirst] = useState("");
    const [again, setAgain] = useState("");
    const [error, setError] = useState("");
    const send = (password: string) => void save(current, password).then(onClose, (e: Error) => setError(e.message));

    return (
        <Dialog title={title} onClose={onClose}>
            <form
                onSubmit={(e) => {
                    e.preventDefault();

                    if (first !== again) {
                        setError("These two are not the same.");
                    } else if (first) {
                        send(first);
                    }
                }}
            >
                <p className="hint">{about}</p>
                {has && (
                    <Field label="Password now">
                        <input
                            type="password"
                            autoComplete="current-password"
                            autoFocus
                            value={current}
                            onChange={(e) => setCurrent(e.target.value)}
                        />
                    </Field>
                )}
                <Field label="New password">
                    <input
                        type="password"
                        autoComplete="new-password"
                        autoFocus={!has}
                        value={first}
                        onChange={(e) => {
                            setFirst(e.target.value);
                            setError("");
                        }}
                    />
                </Field>
                <Field label="Once more">
                    <input
                        type="password"
                        autoComplete="new-password"
                        value={again}
                        onChange={(e) => {
                            setAgain(e.target.value);
                            setError("");
                        }}
                    />
                </Field>
                {error && (
                    <p className="outcome error" role="alert">
                        {error}
                    </p>
                )}
                <footer>
                    {has && !keep && (
                        <button type="button" onClick={() => send("")}>
                            Remove the password
                        </button>
                    )}
                    <button type="button" onClick={onClose}>
                        Cancel
                    </button>
                    <button type="submit" className="primary" disabled={!first || !again || (has && !current)}>
                        Save
                    </button>
                </footer>
            </form>
        </Dialog>
    );
}

export function WorkspacePassword({ workspace, onSaved }: { workspace: Workspace; onSaved: () => void }) {
    const [open, setOpen] = useState(false);
    const days = workspace.relock !== null && workspace.relock % 24 === 0;
    const unit = workspace.relock === null ? "" : days ? "days" : "hours";

    const [many, setMany] = useState(
        String(workspace.relock === null ? 4 : days ? workspace.relock / 24 : workspace.relock)
    );

    const [error, setError] = useState("");

    const relock = (unit: string, many: string) => {
        const n = Number(many);
        const hours = unit ? n * (unit === "days" ? 24 : 1) : null;

        if (hours !== null && (!Number.isInteger(n) || n < 1 || hours > 8760)) {
            return setError("A whole number, for up to 365 days.");
        }

        if (hours !== null && unit === "hours" && n % 24 === 0) {
            setMany(String(n / 24));
        }

        setError(""); // Not once it is saved: by then it can be about something newer.

        void api("PUT", `/workspaces/${workspace.id}/relock`, { hours }).then(onSaved, (e: Error) =>
            setError(e.message)
        );
    };

    const [away, setAway] = useState(String(workspace.lock_away ?? 30));

    const [auto, setAuto] = useState({
        away: workspace.lock_away,
        left: workspace.lock_left,
        closed: workspace.lock_closed
    });

    const lock = (to: Partial<typeof auto>) => {
        const next = { ...auto, ...to };

        setAuto(next); // At once, so that a second change right after it knows of the first.
        setError("");

        void api("PUT", `/workspaces/${workspace.id}/autolock`, next).then(onSaved, (e: Error) => {
            setAuto(auto);
            setError(e.message);
        });
    };

    const awayFor = (text: string) => {
        const n = Number(text);

        if (!Number.isInteger(n) || n < 5 || n > 1440) {
            return setError("A whole number of minutes, from 5 to 1440.");
        }

        setError("");

        if (n !== auto.away) {
            lock({ away: n });
        }
    };

    return (
        <Group
            title="Password"
            icon="lock"
            about="Asked for before this workspace opens. It is only a check: nothing is encrypted, and someone who can open the files of this computer can still read the chats."
        >
            <button type="button" onClick={() => setOpen(true)}>
                {workspace.has_password ? "Change or remove the password" : "Set a password"}
            </button>
            {workspace.has_password && (
                <Field
                    label="Expire password session"
                    hint="How long the password counts after it was typed. Then it is asked for again, also while you stay signed in. This holds for everyone who can open the workspace."
                >
                    <div className="relock">
                        {unit && (
                            <input
                                type="number"
                                min={1}
                                max={days ? 365 : 8760}
                                aria-label="How many"
                                value={many}
                                onChange={(e) => setMany(e.target.value)}
                                onBlur={() => relock(unit, many)}
                                onKeyDown={(e) => {
                                    if (e.key === "Enter") {
                                        relock(unit, many);
                                    }
                                }}
                            />
                        )}
                        <select
                            aria-label="Expire password session"
                            value={unit}
                            onChange={(e) => relock(e.target.value, many)}
                        >
                            <option value="">Off</option>
                            <option value="hours">Hours</option>
                            <option value="days">Days</option>
                        </select>
                    </div>
                </Field>
            )}
            {workspace.has_password && (
                <>
                    <Switch
                        label="Lock when you are away"
                        hint="Once there was no key, mouse or touch in any window of CalHarness for so long. A closed browser and a computer that sleeps count too. Reading a reply while it is written does not."
                        checked={auto.away !== null}
                        onChange={(on) => lock({ away: on ? 30 : null })}
                    />
                    {auto.away !== null && (
                        <Field label="Minutes away">
                            <div className="relock">
                                <input
                                    type="number"
                                    min={5}
                                    max={1440}
                                    value={away}
                                    onChange={(e) => setAway(e.target.value)}
                                    onBlur={() => awayFor(away)}
                                    onKeyDown={(e) => {
                                        if (e.key === "Enter") {
                                            awayFor(away);
                                        }
                                    }}
                                />
                            </div>
                        </Field>
                    )}
                    <Switch
                        label="Lock when you leave it"
                        hint="At once when you go to another workspace or to the page with all of them, and when CalHarness is closed in the browser. With several windows, when the last one leaves. Loading the page anew is not leaving."
                        checked={auto.left}
                        onChange={(left) => lock({ left })}
                    />
                    {!auto.left && (
                        <Switch
                            label="Lock when CalHarness is closed"
                            hint="When its last window in this browser is closed."
                            checked={auto.closed}
                            onChange={(closed) => lock({ closed })}
                        />
                    )}
                    <p className="hint">
                        Replies and pictures that are being made go on while it is locked. What you were typing is there
                        again after the password.
                    </p>
                </>
            )}
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            {open && (
                <PasswordDialog
                    title={`Password of ${workspace.name}`}
                    has={workspace.has_password}
                    about="After CalHarness restarts, or when you lock the workspace, it is asked for again."
                    save={(current, password) =>
                        api("PUT", `/workspaces/${workspace.id}/password`, { current, password }).then(onSaved)
                    }
                    onClose={() => setOpen(false)}
                />
            )}
        </Group>
    );
}

/** Who else can use a workspace, a folder or a chat. */
export function People({ kind, id }: { kind: "workspace" | "folder" | "chat"; id: string }) {
    const [people, setPeople] = useState<
        { id: string; name: string; level: "read" | "interact" | "full" | null }[] | null
    >(null);

    const [error, setError] = useState("");

    const take = (work: Promise<{ users: NonNullable<typeof people> }>) =>
        void work.then(
            (r) => {
                setPeople(r.users);
                setError("");
            },
            (e: Error) => setError(e.message)
        );

    useEffect(() => take(api("GET", `/shares/${kind}/${id}`)), [kind, id]);
    return (
        <>
            <p className="hint">
                {kind === "workspace"
                    ? "This counts for all chats and folders in it, and for new ones."
                    : kind === "folder"
                      ? "This counts for all chats in it, also in folders below, and for new ones."
                      : "Only this chat, with the chats of its agents."}
            </p>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <ul className="people">
                {people?.map((p) => (
                    <li key={p.id}>
                        <Icon name="user" size={16} />
                        <span>
                            {p.name}
                            {p.level && <small>{LEVELS[p.level].hint}</small>}
                        </span>
                        <select
                            aria-label={`What ${p.name} can do`}
                            value={p.level ?? ""}
                            onChange={(e) =>
                                take(api("PUT", `/shares/${kind}/${id}`, { user: p.id, level: e.target.value || null }))
                            }
                        >
                            <option value="">Not shared</option>
                            {Object.entries(LEVELS).map(([level, { name: title }]) => (
                                <option key={level} value={level}>
                                    {title}
                                </option>
                            ))}
                        </select>
                    </li>
                ))}
                {people?.length === 0 && (
                    <li className="hint">There is nobody else yet. Add users in the settings first.</li>
                )}
            </ul>
            <p className="hint">
                Files, commands and tool servers of this computer are only used for someone who may use the computer,
                whatever is shared here.
            </p>
        </>
    );
}

/** The group in the settings. */
/** One's own account. The others are in the admin center. */
export function AccountGroup({ onAdmin }: { onAdmin: () => void }) {
    const me = useMe();
    const [error, setError] = useState("");
    const [password, setPassword] = useState(false);

    const save = (body: object) =>
        api("PATCH", `/users/${me.id}`, body).then(() => {
            setError("");
            window.dispatchEvent(new Event("users-changed"));
        });

    const now = (body: object) => void save(body).catch((e: Error) => setError(e.message));

    return (
        <Group title="Your account">
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <div className="own-account">
                <Avatar name={me.name} size={46} />
                <div>
                    <Input
                        aria-label="Your name"
                        placeholder="Name"
                        maxLength={60}
                        value={me.name}
                        onSave={(name) => now({ name })}
                    />
                    <Input
                        aria-label="Your email"
                        type="email"
                        maxLength={200}
                        placeholder="Email, to sign in with"
                        value={me.email ?? ""}
                        onSave={(email) => now({ email })}
                    />
                </div>
                <button type="button" onClick={() => setPassword(true)}>
                    Change password
                </button>
            </div>
            <Field
                label="Nickname for the model"
                hint="What the model calls you in place of your name. Your name is what stands at the bottom left."
            >
                <Input
                    maxLength={60}
                    value={me.nickname ?? ""}
                    disabled={!!me.looking}
                    onSave={(nickname) => now({ nickname })}
                />
            </Field>
            <Switch
                label="Give my name to the model"
                hint={
                    me.tell_name
                        ? `In your chats it reads: “The user's ${me.nickname ? "nickname" : "name"} is ${me.nickname || me.name}.”`
                        : "Your nickname, or your name when there is no nickname. Never both."
                }
                checked={!!me.tell_name}
                disabled={!!me.looking}
                onChange={(tell_name) => now({ tell_name })}
            />
            <SignedIn onError={setError} />
            <Switch
                label="Allow auto-login"
                hint="CALHARNESS_AUTO_LOGIN in the .env file can sign you in when CalHarness starts. Without this it always asks for your password. Only you can change it."
                checked={me.auto_login !== false}
                disabled={!!me.looking}
                onChange={(auto_login) => now({ auto_login })}
            />
            {me.admin && (
                <section className="to-admin">
                    <p>
                        <b>Other users</b>
                        <small>Who uses CalHarness, what they may do and how much they store.</small>
                    </p>
                    <button type="button" onClick={onAdmin}>
                        <Icon name="shield" size={14} />
                        Open the admin center
                    </button>
                </section>
            )}
            <p className="hint">
                Users keep the chats of several people on this computer apart. It is no protection against someone who
                can open the files of this Windows account.
            </p>
            {password && (
                <PasswordDialog
                    title="Your password"
                    has={me.has_password}
                    keep
                    about="You are asked for it when you sign in."
                    save={(current, word) => save({ current, password: word || null })}
                    onClose={() => setPassword(false)}
                />
            )}
        </Group>
    );
}

interface Session {
    id: string;
    browser: string;
    created_at: number;
    used_at: number;
    here: boolean;
}

export const day = (at: number) =>
    new Date(at).toLocaleDateString(undefined, {
        day: "numeric",
        month: "short",
        year: new Date(at).getFullYear() === new Date().getFullYear() ? undefined : "numeric"
    });

/** Every browser one is signed in with, to sign out of each. */
function SignedIn({ onError }: { onError: (text: string) => void }) {
    const me = useMe();

    const [list, setList] = useState<Session[]>([]);
    const [looks, setLooks] = useState<Look[]>([]);
    const [stay, setStay] = useState(() => stays(loginOf(me)));

    const take = (work: Promise<{ sessions: Session[]; looks: Look[] }>) =>
        void work.then(
            (r) => {
                setList(r.sessions);
                setLooks(r.looks);
            },
            (e: Error) => onError(e.message)
        );

    useEffect(() => take(api("GET", "/sessions")), [me.id]);
    return (
        <section className="signed-in" aria-label="Where you are signed in">
            <h4>Where you are signed in</h4>
            <ul className="people">
                {list.map((s) => (
                    <li key={s.id}>
                        <Icon name="link" size={16} />
                        <span>
                            {s.browser || "A browser"}
                            {s.here && " (this one)"}
                            <small>
                                Since {day(s.created_at)}, last used{" "}
                                {Date.now() - s.used_at < 3_600_000 ? "just now" : day(s.used_at)}
                            </small>
                        </span>
                        <button
                            type="button"
                            aria-label={s.here ? "Sign out" : `Sign out of ${s.browser || "a browser"}`}
                            onClick={() =>
                                s.here
                                    ? void signOut().catch((e: Error) => onError(e.message))
                                    : take(api("DELETE", `/sessions/${s.id}`))
                            }
                        >
                            Sign out
                        </button>
                    </li>
                ))}
            </ul>
            {list.length > 1 && (
                <button type="button" onClick={() => take(api("DELETE", "/sessions/others"))}>
                    Sign out everywhere else
                </button>
            )}
            <Switch
                label="Stay signed in when I switch user"
                hint="Only in this browser. You come back without a password, and so can anyone who sits at it."
                checked={stay}
                onChange={(on) => {
                    setStays(loginOf(me), on);
                    setStay(on);
                }}
            />
            {looks.length > 0 && (
                <>
                    <h4>An administrator looked at CalHarness as you</h4>
                    <Looks looks={looks} />
                </>
            )}
        </section>
    );
}
