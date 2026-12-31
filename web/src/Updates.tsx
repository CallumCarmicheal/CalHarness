import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import { Markdown } from "./Markdown";
import type { Settings } from "./types";
import { Choice, Switch } from "./ui";

export interface Updates {
    version: string;
    newer: { version: string; date: string; notes: string; page: string } | null;
    /** The bell tells of it. */
    notice: boolean;
    ignored: boolean;
    /** Why it cannot be done from here: turned off, run from the source, or not started by its starter. */
    hindered: "" | "off" | "source" | "start";
    auto_off: boolean;
    /** The version that is put in place at the next start. */
    ready: string;
    failed: { version: string; why: string } | null;
    looked: number;
    error: string;
}

const LOOK = 30 * 60_000; // The server asks GitHub once a day, this only asks the server.
const CHANGED = "updates-changed";
const WANTED = "update-wanted";

/** Asks and then updates, see `askUpdate` in App.tsx. */
export const wantUpdate = (version: string) => window.dispatchEvent(new CustomEvent(WANTED, { detail: version }));

export function useWantedUpdate(run: (version: string) => void): void {
    useEffect(() => {
        const wanted = (e: Event) => run((e as CustomEvent<string>).detail);

        window.addEventListener(WANTED, wanted);
        return () => window.removeEventListener(WANTED, wanted);
    });
}

/** What is known of newer versions. Only administrators are told. */
export function useUpdates(admin: boolean): [Updates | null, (u: Updates) => void] {
    const [updates, setUpdates] = useState<Updates | null>(null);

    useEffect(() => {
        if (!admin) {
            return setUpdates(null);
        }

        const load = () => void api<Updates>("GET", "/updates").then(setUpdates, () => {});
        const timer = setInterval(load, LOOK);

        load();
        window.addEventListener(CHANGED, load);

        return () => {
            clearInterval(timer);
            window.removeEventListener(CHANGED, load);
        };
    }, [admin]);

    return [updates, setUpdates];
}

export async function answerUpdate(answer: "later" | "ignore" | "show"): Promise<void> {
    await api("POST", "/updates/answer", { answer });
    window.dispatchEvent(new Event(CHANGED));
}

const CHANNELS = { stable: "Stable", prerelease: "Pre-release" };

const HINDERED = {
    "": "",
    off: "Updating from here is turned off (CALHARNESS_DISABLE_UPDATES in the file .env). Whoever hosts this CalHarness can update it by hand.",
    source: "This CalHarness runs from its source code: git pull gets the new version.",
    start: "This CalHarness cannot restart itself, so it has to be updated by hand."
};

/** The entry of the bell. Nobody has to update. */
export function UpdateNotice({
    updates,
    onDone,
    onError
}: {
    updates: Updates;
    /** Closes the list. */
    onDone: () => void;
    onError: (text: string) => void;
}) {
    const { newer, version, hindered, ready } = updates;

    if (!newer) {
        return null;
    }

    const answer = (said: "later" | "ignore") => {
        onDone();
        answerUpdate(said).catch((e: Error) => onError(e.message));
    };

    return (
        <section className="update-notice" aria-label="Newer version">
            <Icon name="save" size={16} />
            <div>
                <b>CalHarness {newer.version} is out</b>
                <small>
                    You have {version}.{" "}
                    {ready === newer.version
                        ? "The new version is put in place at the next start. "
                        : HINDERED[hindered]}{" "}
                    {newer.page && (
                        <a href={newer.page} target="_blank" rel="noreferrer">
                            What is new
                        </a>
                    )}
                </small>
                <span>
                    {!hindered && (
                        <button
                            type="button"
                            className="primary"
                            onClick={() => {
                                onDone();
                                wantUpdate(newer.version);
                            }}
                        >
                            Update…
                        </button>
                    )}
                    <button type="button" title="It comes back tomorrow" onClick={() => answer("later")}>
                        Later
                    </button>
                    <button
                        type="button"
                        title="You are told again when there is a newer one"
                        onClick={() => answer("ignore")}
                    >
                        Ignore this version
                    </button>
                </span>
            </div>
        </section>
    );
}

/** In About: looking by hand, what was found, and updating by itself. */
export function UpdateSettings({
    admin,
    settings,
    onSave
}: {
    admin: boolean;
    settings: Settings;
    onSave: (changes: Partial<Settings>) => void;
}) {
    const [told, setTold] = useUpdates(admin);
    const [looking, setLooking] = useState(false);
    const [asked, setAsked] = useState(false);
    const [problem, setProblem] = useState("");

    const run = useCallback((work: Promise<unknown>) => {
        setProblem("");
        return work.catch((e: Error) => setProblem(e.message));
    }, []);

    // The other channel has other versions.
    useEffect(() => void window.dispatchEvent(new Event(CHANGED)), [settings.update_channel]);

    const look = async () => {
        setLooking(true);

        await run(
            api<Updates>("POST", "/updates/look").then((u) => {
                setTold(u);
                setAsked(true);
                window.dispatchEvent(new Event(CHANGED));
            })
        );

        setLooking(false);
    };

    const newer = told?.newer;

    const looked = told?.looked
        ? new Date(told.looked * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })
        : "";

    return (
        <div className="updates">
            <div className="restart">
                <p role="status">
                    {newer ? (
                        <>
                            <b>CalHarness {newer.version} is out.</b> You have {told.version}.{" "}
                            {told.ready === newer.version && "The new version is put in place at the next start. "}
                            {admin ? HINDERED[told.hindered] : "Whoever runs this CalHarness can update it."}
                            {told.ignored && " You are not told of this version."}
                        </>
                    ) : told && (looked || asked) && !told.error ? (
                        `There is no newer version. Looked ${looked}.`
                    ) : (
                        "Whether there is a newer version is looked up on GitHub."
                    )}
                </p>
                {(problem || told?.error) && (
                    <p className="failed" role="alert">
                        {problem || told?.error}
                    </p>
                )}
                {told?.failed && (
                    <p className="failed">
                        CalHarness {told.failed.version} could not be put in place, so the version before is back.{" "}
                        {told.failed.why}. The window of the server says more, or the file server.log in your data
                        folder.
                    </p>
                )}
                <span>
                    {admin && told?.ignored && (
                        <button type="button" onClick={() => void run(answerUpdate("show"))}>
                            Tell me again
                        </button>
                    )}
                    <button type="button" disabled={looking} onClick={() => void look()}>
                        <Icon name="retry" size={14} />
                        {looking ? "Looking…" : "Look for a newer version"}
                    </button>
                    {admin && newer && !told.hindered && (
                        <button type="button" className="primary" onClick={() => wantUpdate(newer.version)}>
                            Update…
                        </button>
                    )}
                </span>
            </div>
            {newer && (newer.notes || newer.page) && (
                <details className="update-notes">
                    <summary>What is new in {newer.version}</summary>
                    {newer.notes && <Markdown text={newer.notes} />}
                    {newer.page && (
                        <a href={newer.page} target="_blank" rel="noreferrer">
                            On GitHub
                        </a>
                    )}
                </details>
            )}
            {admin && (
                <div className="update-channel">
                    <Choice
                        label="Updates to look for"
                        options={CHANNELS}
                        value={settings.update_channel}
                        onChange={(update_channel) => onSave({ update_channel })}
                    />
                    <small>Pre-releases come sooner and are tried less. Stable versions count for both.</small>
                </div>
            )}
            {admin && told && told.hindered !== "source" && (
                <Switch
                    label="Update at the next start"
                    hint={
                        told.auto_off
                            ? "Turned off for this CalHarness by CALHARNESS_DISABLE_UPDATES or CALHARNESS_DISABLE_AUTOUPDATE in the file .env."
                            : "A newer version is fetched by itself and put in place the next time CalHarness starts. It never restarts for that. When off, you are only told."
                    }
                    checked={settings.auto_update && !told.auto_off}
                    disabled={told.auto_off}
                    onChange={(auto_update) => onSave({ auto_update })}
                />
            )}
        </div>
    );
}
