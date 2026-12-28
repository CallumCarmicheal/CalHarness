/** Who opened a shared link: beside the link for its owner, and as news wherever they are in the app. */
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { chime, claim, wantsNotice } from "./attention";
import { Icon } from "./icons";
import { Switch } from "./ui";
import { ago } from "./unread";

export interface LinkNews {
    token: string;
    kind: "chat" | "file";
    target: string;
    name: string;
    /** Visits since the owner last looked. */
    count: number;
    newest: number;
    at: number;
    user: string | null;
    browser: string;
    outside: boolean;
}

type Kind = "open" | "wrong" | "download" | "over" | "preview";

interface Visit {
    id: number;
    kind: Kind;
    at: number;
    last_at: number;
    count: number;
    browser: string;
    outside: boolean;
    user: string | null;
}

interface Found {
    sums: Record<Kind, number>;
    days: { day: string; count: number }[];
    visits: Visit[];
}

const SUMS: [Kind, string, string][] = [
    ["open", "visit", "visits"],
    ["download", "download", "downloads"],
    ["wrong", "wrong password", "wrong passwords"],
    ["over", "try after it was over", "tries after it was over"],
    ["preview", "preview by an app", "previews by apps"]
];

const SAID: Record<Kind, string> = {
    open: "Opened it",
    download: "Downloaded it",
    wrong: "Gave a wrong password",
    over: "Came after it was over",
    preview: "An app drew a preview"
};

const LOOK = 20_000;
const FRESH = 3 * 60_000;

const when = (at: number) =>
    new Date(at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

const dayOf = (day: string) =>
    new Date(`${day}T12:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

const whoOf = (v: { user: string | null; browser: string; outside: boolean }) =>
    [v.user ?? "A visitor", v.browser, v.outside ? "from the internet" : ""].filter(Boolean).join(", ");

export const newsText = (n: LinkNews) =>
    n.count === 1 ? `Opened ${ago(n.at)}: ${whoOf(n)}` : `${n.count} new visits, the last ${ago(n.at)}: ${whoOf(n)}`;

/** Links that were opened since their owner looked. Says so once, in whichever tab is first. */
export function useLinkNews(
    sound: boolean,
    onOpen: (news: LinkNews) => void
): { news: LinkNews[]; reload: () => void } {
    const [news, setNews] = useState<LinkNews[]>([]);
    const latest = useRef({ sound, onOpen });

    latest.current = { sound, onOpen };

    const reload = useCallback(
        () =>
            void api<{ news: LinkNews[] }>("GET", "/links/news").then(
                (r) => setNews(r.news),
                () => {}
            ),
        []
    );

    useEffect(() => {
        reload();
        const timer = setInterval(reload, LOOK);

        return () => clearInterval(timer);
    }, [reload]);

    const newest = news.map((n) => n.newest).join();

    useEffect(() => {
        for (const n of news) {
            if (Date.now() - n.at < FRESH) {
                void claim(`visit-${n.token}-${n.newest}`).then((first) => {
                    if (!first) {
                        return;
                    }

                    if (latest.current.sound) {
                        void chime();
                    }

                    if (!wantsNotice()) {
                        return;
                    }

                    const note = new Notification("Your shared link was opened", {
                        body: `${n.name}\n${whoOf(n)}`,
                        tag: `visit-${n.token}`,
                        icon: "/icon.svg",
                        silent: latest.current.sound
                    });

                    note.onclick = () => {
                        window.focus();
                        latest.current.onOpen(n);
                        note.close();
                    };
                });
            }
        }
    }, [newest]);

    return { news, reload };
}

export function Visits({
    token,
    tell,
    onTell,
    onError
}: {
    token: string;
    tell: boolean;
    onTell: (on: boolean) => void;
    onError: (text: string) => void;
}) {
    const [found, setFound] = useState<Found | null>(null);
    const [told, setTold] = useState(tell);

    useEffect(() => setTold(tell), [tell]);

    useEffect(() => {
        let over = false;
        let seen = "";

        const look = async () => {
            try {
                const r = await api<Found>("GET", `/links/${token}/visits`);
                const newest = `${r.visits.map((v) => v.id).join()} `;

                if (over) {
                    return;
                }

                setFound(r);

                if (newest === seen) {
                    return;
                } // Each change counts as somebody being there, which would keep a workspace from locking itself.

                await api("POST", `/links/${token}/seen`, {});
                seen = newest;
                window.dispatchEvent(new Event("visits-seen"));
            } catch (e) {
                if (!over) {
                    onError((e as Error).message);
                }
            }
        };

        void look();
        const timer = setInterval(() => void look(), LOOK);

        return () => {
            over = true;
            clearInterval(timer);
        };
    }, [token]);

    if (!found) {
        return null;
    }

    const most = Math.max(1, ...found.days.map((d) => d.count));
    const said = SUMS.filter(([kind]) => kind === "open" || found.sums[kind]);

    return (
        <section className="visits" aria-label="Who opened it">
            <p className="visit-sums">
                {said.map(([kind, one, more]) => (
                    <span key={kind}>
                        <b>{found.sums[kind].toLocaleString()}</b> {found.sums[kind] === 1 ? one : more}
                    </span>
                ))}
            </p>
            {found.sums.open > 0 && (
                <figure>
                    <div
                        className="visit-days"
                        role="img"
                        aria-label={`Visits by day: ${
                            found.days
                                .filter((d) => d.count)
                                .map((d) => `${dayOf(d.day)} ${d.count}`)
                                .join(", ") || "none in the last 30 days"
                        }`}
                    >
                        {found.days.map((d) => (
                            <span key={d.day} data-tip={`${dayOf(d.day)}: ${d.count}`}>
                                <i style={{ height: `${(d.count / most) * 100}%` }} />
                            </span>
                        ))}
                    </div>
                    <figcaption>
                        <span>{dayOf(found.days[0].day)}</span>
                        <span>Most in a day: {most}</span>
                        <span>Today</span>
                    </figcaption>
                </figure>
            )}
            {found.visits.length > 0 && (
                <ul>
                    {found.visits.map((v) => (
                        <li key={v.id}>
                            <Icon
                                name={
                                    v.kind === "open"
                                        ? "eye"
                                        : v.kind === "download"
                                          ? "save"
                                          : v.kind === "wrong"
                                            ? "lock"
                                            : v.kind === "over"
                                              ? "clock"
                                              : "chats"
                                }
                                size={14}
                            />
                            <span>
                                {SAID[v.kind]}
                                {v.count > 1 && ` ${v.count} times`}
                                <small>
                                    {v.kind === "preview" ? (v.outside ? "From the internet" : "") : whoOf(v)}
                                </small>
                            </span>
                            <time dateTime={new Date(v.last_at).toISOString()}>{when(v.last_at)}</time>
                        </li>
                    ))}
                </ul>
            )}
            <Switch
                label="Tell me when it is opened"
                checked={told}
                onChange={(on) => {
                    setTold(on);
                    onTell(on);
                }}
            />
            <p className="hint">
                Your own visits do not count, except at the internet address, where nobody is signed in. Coming back
                within half an hour is one visit. Single visits are kept for 30 days, and network addresses never.
            </p>
        </section>
    );
}
