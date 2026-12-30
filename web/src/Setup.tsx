import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api, Refused } from "./api";
import { fromAddress } from "./entry";
import { applyAppearance, MODES, rememberedAppearance, type Appearance } from "./appearance";
import { Themes } from "./AppearancePage";
import { Icon, type IconName } from "./icons";
import type { Settings, Status } from "./types";
import { Choice, Field } from "./ui";
import { AccountFields, checkAccount, remember, type Account } from "./Users";

const STEPS: { title: string; icon: IconName }[] = [
    { title: "You", icon: "user" },
    { title: "Models", icon: "bolt" },
    { title: "Look", icon: "palette" },
    { title: "Ready", icon: "check" }
];

const CODE = fromAddress("setup");

/** The first start of a new CalHarness: the first user, the model server, the look. Everything in it can be changed in the settings. */
export function Setup({
    short = false,
    onDone
}: {
    /** It was used before there had to be an account. */
    short?: boolean;
    onDone: () => void;
}) {
    const [step, setStep] = useState(0);
    const [name, setName] = useState("");
    const next = () => setStep((n) => n + 1);

    return (
        <main className="gate setup">
            <h1>
                {short
                    ? "Your account"
                    : step === 0
                      ? "Welcome to CalHarness"
                      : step === 3
                        ? name
                            ? `You are all set, ${name.split(" ")[0]}`
                            : "You are all set"
                        : STEPS[step].title}
            </h1>
            {!short && (
                <ol className="setup-steps" aria-label="Steps">
                    {STEPS.map((s, i) => (
                        <li
                            key={s.title}
                            className={i < step ? "past" : ""}
                            aria-current={i === step ? "step" : undefined}
                        >
                            <i>
                                <Icon name={i < step ? "check" : s.icon} size={13} />
                            </i>
                            {s.title}
                        </li>
                    ))}
                </ol>
            )}
            <section key={step}>
                {step === 0 && (
                    <You
                        short={short}
                        onNext={(who) => {
                            if (short) {
                                return onDone();
                            }

                            setName(who);
                            next();
                        }}
                    />
                )}
                {step === 1 && <Server onNext={next} />}
                {step === 2 && <Look onNext={next} />}
                {step === 3 && <Ready onDone={onDone} />}
            </section>
        </main>
    );
}

function You({ short, onNext }: { short: boolean; onNext: (name: string) => void }) {
    const [account, setAccount] = useState<Account>({ name: "", email: "", password: "", again: "" });
    const [code, setCode] = useState(CODE);
    /** It is only asked for when the address did not have it, or an old one from before a restart. */
    const [asksCode, setAsksCode] = useState(!CODE);
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);

    const send = (body: object, name: string) => {
        setBusy(true);

        api("POST", "/setup", body).then(
            () => onNext(name),
            (e: Error) => {
                if (e instanceof Refused && e.status === 403 && !asksCode) {
                    setAsksCode(true);
                    setCode("");
                }

                setError(e.message);
                setBusy(false);
            }
        );
    };

    return (
        <form
            onSubmit={(e) => {
                e.preventDefault();
                const problem = checkAccount(account);

                if (problem) {
                    return setError(problem);
                }

                remember({ login: account.email.trim(), name: account.name.trim() });

                send(
                    { code, name: account.name, email: account.email, password: account.password },
                    account.name.trim()
                );
            }}
        >
            <p className="hint">
                {short
                    ? "CalHarness now asks everyone to sign in, also on this computer. Give yourself a name, an email and a password. All your chats stay as they are."
                    : "A private place to chat with the models on your own computer. First, who are you? You run this CalHarness, and can add other people later."}
            </p>
            {asksCode && (
                <Field
                    label="Code"
                    hint="So that nobody else can be first. “Open in the browser” at the icon beside the clock fills it in, and “calharness serve” shows it."
                >
                    <input
                        className="code"
                        autoComplete="off"
                        spellCheck={false}
                        value={code}
                        onChange={(e) => {
                            setCode(e.target.value);
                            setError("");
                        }}
                    />
                </Field>
            )}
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
            <p className="hint">
                This stays on this computer. Nothing is sent to your email, and only a bcrypt hash of the password is
                kept. It cannot be read back, so choose one you will remember.
            </p>
            <footer>
                <button type="submit" className="primary" disabled={busy}>
                    {busy ? "One moment…" : "Create my account"}
                </button>
            </footer>
        </form>
    );
}

function Server({ onNext }: { onNext: () => void }) {
    const [address, setAddress] = useState("");
    const [state, setState] = useState<Status | null>(null);
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(true);
    const asked = useRef(0); // Only the newest check counts: an older one may answer last.

    const look = useCallback(() => {
        const mine = ++asked.current;

        const newest = (then: () => void) => {
            if (mine === asked.current) {
                then();
                setBusy(false);
            }
        };

        return api<Status>("GET", "/status").then(
            (s) =>
                newest(() => {
                    setState(s);
                    setError("");
                }),
            (e: Error) => newest(() => setError(e.message))
        );
    }, []);

    useEffect(() => {
        void api<Settings>("GET", "/settings").then(
            (s) => setAddress((typed) => typed || s.lmstudio_url),
            () => {}
        );

        void look();
    }, [look]);

    const check = () => {
        asked.current++;
        setBusy(true);

        api("PATCH", "/settings", { lmstudio_url: address.trim() }).then(look, (e: Error) => {
            setError(e.message);
            setBusy(false);
        });
    };

    const loaded = state?.models.filter((m) => m.loaded) ?? [];
    const name = (state?.server?.name ?? "the server").replace(/^The /, "the ");

    return (
        <form
            onSubmit={(e) => {
                e.preventDefault();
                check();
            }}
        >
            <p className="hint">
                The models run in a program of their own, LM Studio or Strata. In LM Studio, start the server on the
                Developer page. In Strata, load a model; the address is under Serving. Any other server with the OpenAI
                API works too.
            </p>
            <Field label="Address of the model server">
                <input
                    className="code"
                    spellCheck={false}
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                />
            </Field>
            <p className={`setup-check ${busy ? "" : state?.connected && !error ? "good" : "bad"}`} role="status">
                {busy ? (
                    <span className="spinner" />
                ) : (
                    <Icon name={state?.connected && !error ? "check" : "close"} size={15} />
                )}
                <span>
                    {busy
                        ? "Looking for the model server…"
                        : error ||
                          (!state?.connected
                              ? state?.error || "Nothing answers there."
                              : !state.models.length
                                ? `Connected to ${name}, but it has no models yet. Get one there.`
                                : `Connected to ${name}. ${state.models.length} model${state.models.length === 1 ? "" : "s"}${loaded.length ? `, ${loaded[0].name} is loaded` : ", and none is loaded yet"}.`)}
                </span>
            </p>
            <footer>
                <button type="submit" disabled={busy || !address.trim()}>
                    Check again
                </button>
                <button type="button" className="primary" onClick={onNext}>
                    {state?.connected ? "Next" : "Do this later"}
                </button>
            </footer>
        </form>
    );
}

function Look({ onNext }: { onNext: () => void }) {
    const [look, setLook] = useState<Appearance>(rememberedAppearance);

    const change = (next: Appearance) => {
        setLook(next);
        applyAppearance(next);
        localStorage.setItem("appearance", JSON.stringify(next));
    };

    return (
        <form
            onSubmit={(e) => {
                e.preventDefault();
                void api("PATCH", "/settings", { appearance: look }).then(onNext, onNext);
            }}
        >
            <Choice
                label="Light or dark"
                options={MODES}
                value={look.mode}
                onChange={(mode) => change({ ...look, mode })}
            />
            <Themes
                label="Theme"
                value={look.theme}
                look={look}
                onPick={(theme) => change({ ...look, theme, accent: "" })}
            />
            <p className="hint">
                Your own colours, fonts and much more are under Appearance, at the right of the window.
            </p>
            <footer>
                <button type="submit" className="primary">
                    Next
                </button>
            </footer>
        </form>
    );
}

const Tip = ({ icon, title, children }: { icon: IconName; title: string; children: ReactNode }) => (
    <li>
        <Icon name={icon} size={17} />
        <span>
            <b>{title}</b>
            <small>{children}</small>
        </span>
    </li>
);

function Ready({ onDone }: { onDone: () => void }) {
    return (
        <form
            onSubmit={(e) => {
                e.preventDefault();
                onDone();
            }}
        >
            <ul className="setup-tips">
                <Tip icon="layers" title="Workspaces">
                    Keep work, home and hobbies apart. Each has its own chats, folders and Library. Switch at the top
                    left.
                </Tip>
                <Tip icon="user" title="Other people">
                    Add them in the settings under Users. Everyone sees only their own things, and what is shared with
                    them.
                </Tip>
                <Tip icon="disk" title="Your files">
                    Mount a folder in a workspace, and choose what the model may do there. It asks before it changes
                    anything.
                </Tip>
                <Tip icon="search" title="Everything else">
                    Ctrl+Space finds every command, and / in the message box does too.
                </Tip>
            </ul>
            <footer>
                <button type="submit" className="primary" autoFocus>
                    Start chatting
                </button>
            </footer>
        </form>
    );
}
