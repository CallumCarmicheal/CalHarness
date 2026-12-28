import { useEffect, useState } from "react";
import { api } from "./api";
import { Input } from "./fields";
import type { Chat, Server, ServerList, Settings, ToolPart } from "./types";
import { Field, IconButton, Switch } from "./ui";
import { webAddress } from "./webLink";

export const WEB = "internet";

/** Whether the web is turned on at all, which the message box and the settings have to know from each other. */
export const WEB_CHANGED = "calharness:web";

function useWeb() {
    const [servers, setServers] = useState<Server[] | null>(null);

    useEffect(() => {
        const load = () =>
            void api<ServerList>("GET", "/servers").then(
                (list) => setServers(list.servers),
                () => {}
            );

        load();
        window.addEventListener(WEB_CHANGED, load);

        return () => window.removeEventListener(WEB_CHANGED, load);
    }, []);

    const web = servers?.find((s) => s.id === WEB);

    const save = async (changes: Partial<Pick<Server, "enabled" | "by_default">>) => {
        const list = await api<ServerList>("PATCH", `/servers/${WEB}`, changes);

        setServers(list.servers);
        window.dispatchEvent(new Event(WEB_CHANGED));
    };

    return { servers, web, save };
}

/** Beside the message box: whether this chat may use the web. Only there once the web is turned on in the settings. */
export function WebButton({
    chat,
    chosen,
    onChange
}: {
    chat: Chat | null;
    /** For a chat that is not there yet. Null is what new chats start with. */
    chosen: string[] | null;
    onChange: (servers: string[]) => void;
}) {
    const { servers, web } = useWeb();

    if (!servers || !web?.enabled) {
        return null;
    }

    const active = (chat ? chat.servers : chosen) ?? servers.filter((s) => s.enabled && s.by_default).map((s) => s.id);

    const on = active.includes(WEB);

    return (
        <IconButton
            icon="globe"
            label="Web search in this chat"
            className="web-button"
            aria-pressed={on}
            data-tip={
                on
                    ? "Web search is on\nThe model can search the web and open pages from this chat"
                    : "Web search is off\nNothing of this chat goes to the web"
            }
            onClick={() => onChange(on ? active.filter((id) => id !== WEB) : [...active, WEB])}
        />
    );
}

const ENGINES = [
    {
        id: "duckduckgo",
        name: "DuckDuckGo",
        hint: "Gets the words and the address of your network. It often refuses programs, above all behind a VPN. Then the next one is asked."
    },
    {
        id: "exa",
        name: "Exa",
        hint: "Answers most reliably. A company that makes a search engine for AI models, so it gets the words and the address of your network. Without a key it answers a limited number of searches."
    }
];

export function WebSettings({
    settings,
    onSave
}: {
    settings: Settings;
    onSave: (changes: Partial<Settings>) => void;
}) {
    const { web, save } = useWeb();
    const [error, setError] = useState("");

    if (!web) {
        return null;
    }

    const change = (changes: Parameters<typeof save>[0]) =>
        void save(changes).then(
            () => setError(""),
            (e: Error) => setError(e.message)
        );

    return (
        <>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <Switch
                label="Web search"
                hint="The model can search the web and read pages. The search words and the addresses of the pages leave this computer, through the network it uses now. You are asked first, until you allow it for good."
                checked={web.enabled}
                onChange={(enabled) => change({ enabled })}
            />
            {web.enabled && (
                <>
                    <Switch
                        label="On in new chats"
                        hint="The globe below the message box turns it on or off for one chat."
                        checked={web.by_default}
                        onChange={(by_default) => change({ by_default })}
                    />
                    <Field
                        label="Your own SearXNG"
                        hint="Its address, such as http://127.0.0.1:8888. The most private way: it is asked first, and passes your words on without saying who you are. Its settings.yml needs json below search, formats."
                    >
                        <Input
                            className="code"
                            spellCheck={false}
                            value={settings.web_searxng}
                            onSave={(web_searxng) => onSave({ web_searxng })}
                        />
                    </Field>
                    {ENGINES.map((e) => (
                        <Switch
                            key={e.id}
                            label={e.name}
                            hint={e.hint}
                            checked={settings.web_engines.includes(e.id)}
                            onChange={(on) =>
                                onSave({
                                    web_engines: on
                                        ? [...settings.web_engines, e.id]
                                        : settings.web_engines.filter((id) => id !== e.id)
                                })
                            }
                        />
                    ))}
                </>
            )}
        </>
    );
}

/** What a search found, or the page that was read, as links. */
export function WebPages({ pages }: { pages: NonNullable<NonNullable<ToolPart["data"]>["pages"]> }) {
    return (
        <ul className="web-pages" aria-label="Pages">
            {pages.map((p) => {
                const address = webAddress(p.url);

                return address ? (
                    <li key={p.url}>
                        <a href={address.href} title={address.href} target="_blank" rel="noopener noreferrer">
                            {p.title}
                        </a>
                        <small>{[address.host, p.date].filter(Boolean).join(" · ")}</small>
                    </li>
                ) : null;
            })}
        </ul>
    );
}
