import { useContext, useState } from "react";
import { chatLink } from "./newTab";
import { MenuContext, type MenuItem } from "./ContextMenu";
import { greeting } from "./greeting";
import { Icon } from "./icons";
import { chatAge } from "./Sidebar";
import type { Chat, Workspace } from "./types";
import { IconButton } from "./ui";
import { atLeast, Padlock, Avatar, useMe } from "./Users";

const USED = "workspaces-used";

type Used = Record<string, number>;

const usedNow = (): Used => {
    try {
        return JSON.parse(localStorage.getItem(USED) ?? "{}");
    } catch {
        return {};
    }
};

/** Remembers in this browser when one was open. */
export const workspaceUsed = (id: string) => {
    try {
        localStorage.setItem(USED, JSON.stringify({ ...usedNow(), [id]: Date.now() }));
    } catch {
        /* Then the chats say it. */
    }
};

const chatsOf = (w: Workspace, chats: Chat[]) =>
    chats
        .filter((c) => c.workspace_id === w.id && !c.parent_id && !c.temporary)
        .sort((a, b) => b.updated_at - a.updated_at);

/** Those used last come first: opened here, or with something new in them. */
export function byUse(workspaces: Workspace[], chats: Chat[]): Workspace[] {
    const used = usedNow();
    const at = new Map(workspaces.map((w) => [w.id, Math.max(used[w.id] ?? 0, chatsOf(w, chats)[0]?.updated_at ?? 0)]));

    return [...workspaces].sort((a, b) => at.get(b.id)! - at.get(a.id)!);
}

const count = (n: number, what: string) => (n ? `${n} ${what}${n === 1 ? "" : "s"}` : "");

/** Every workspace on one page: to go to one, to what was open last in it, or to make another. */
export function WorkspaceHome({
    workspaces,
    chats,
    current,
    onChoose,
    onOpen,
    onNew,
    onSettings,
    onShare,
    onChats
}: {
    workspaces: Workspace[];
    chats: Chat[];
    current?: string;
    onChoose: (id: string) => void;
    onOpen: (chat: string) => void;
    onNew: () => void;
    onSettings: (id: string) => void;
    onShare: (w: Workspace) => void;
    /** Missing while the chat list is there. */
    onChats?: () => void;
}) {
    const [hello] = useState(() => greeting());
    const [query, setQuery] = useState("");

    const openMenu = useContext(MenuContext);
    const me = useMe();

    const words = query.trim().toLowerCase();
    const [sorted] = useState(() => byUse(workspaces, chats).map((w) => w.id)); // They stay where they are while one looks at them.

    const place = (w: Workspace) => {
        const at = sorted.indexOf(w.id);

        return at < 0 ? -1 : at;
    };

    const all = [...workspaces].sort((a, b) => place(a) - place(b));

    const fits = (w: Workspace) =>
        !words ||
        `${w.name} ${w.owner ?? ""} ${w.mounts.map((m) => m.name).join(" ")}`.toLowerCase().includes(words) ||
        chatsOf(w, chats).some((c) => c.title.toLowerCase().includes(words));

    const shown = all.filter(fits);
    const mine = shown.filter((w) => !w.owner);
    const theirs = shown.filter((w) => w.owner);

    const card = (w: Workspace) => {
        const its = chatsOf(w, chats);
        const running = its.filter((c) => c.running).length;
        const waits = its.filter((c) => c.waits_for).length;

        const hits = words ? its.filter((c) => c.title.toLowerCase().includes(words)) : [];
        const list = (hits.length ? hits : its).slice(0, 3);

        const menu: MenuItem[] = [
            ...(atLeast(w.level || undefined, "full") && !w.locked
                ? [
                      {
                          label: me.computer && w.level === "own" ? "Mounts and settings" : "Settings",
                          icon: "gear" as const,
                          onSelect: () => onSettings(w.id)
                      }
                  ]
                : []),
            ...(w.level === "own" && !w.locked
                ? [{ label: "Share…", icon: "user" as const, onSelect: () => onShare(w) }]
                : [])
        ];

        return (
            <article
                key={w.id}
                className={w.id === current ? "place-card current" : "place-card"}
                aria-label={w.name}
                onContextMenu={(e) => menu.length && openMenu(e, menu)}
            >
                <header>
                    <button
                        type="button"
                        className="place-open"
                        title={`Open ${w.name}`}
                        onClick={() => onChoose(w.id)}
                    >
                        <Avatar place name={w.name} size={42} />
                        <span>
                            <strong>{w.name}</strong>
                            <small>
                                {w.locked
                                    ? "Locked with a password"
                                    : [
                                          w.owner && `From ${w.owner}`,
                                          count(its.length, "chat") || "No chats yet",
                                          count(w.folders.length, "folder"),
                                          count(w.mounts.length, "mount")
                                      ]
                                          .filter(Boolean)
                                          .join(" · ")}
                            </small>
                        </span>
                    </button>
                    {w.has_password && <Padlock workspace={w} />}
                    {menu.length > 0 && (
                        <IconButton
                            icon="more"
                            size={16}
                            label={`More for ${w.name}`}
                            aria-haspopup="menu"
                            onClick={(e) => openMenu(e, menu, w.name)}
                        />
                    )}
                </header>
                {(running > 0 || waits > 0) && (
                    <p className="place-state">
                        {running > 0 && (
                            <span>
                                <i className="spinner" />
                                {running === 1 ? "One chat is at work" : `${running} chats are at work`}
                            </span>
                        )}
                        {waits > 0 && (
                            <span className="waits">
                                <Icon name="bell" size={13} />
                                {waits === 1 ? "One waits for you" : `${waits} wait for you`}
                            </span>
                        )}
                    </p>
                )}
                {list.length > 0 && (
                    <ul>
                        {list.map((c) => (
                            <li key={c.id}>
                                <button type="button" {...chatLink(c.id)} onClick={() => onOpen(c.id)}>
                                    <Icon name="chats" size={14} />
                                    <span>{c.title}</span>
                                    <time dateTime={new Date(c.updated_at).toISOString()}>{chatAge(c.updated_at)}</time>
                                </button>
                            </li>
                        ))}
                    </ul>
                )}
            </article>
        );
    };

    return (
        <div className="workspace-home">
            {onChats && <IconButton icon="sidebar" size={18} label="Show chats" onClick={onChats} />}
            <div className="welcome">
                <div className="glow" aria-hidden="true">
                    <i />
                    <i />
                    <i />
                </div>
                <p className="greeting">{hello}</p>
                <h2>Where would you like to work?</h2>
                <div className="place-find">
                    <Icon name="search" size={16} />
                    <input
                        type="search"
                        autoFocus
                        aria-label="Find a workspace or chat"
                        placeholder="Find a workspace or one of its chats"
                        value={query}
                        onChange={(e) => setQuery(e.target.value)}
                        onKeyDown={(e) => {
                            if (e.key === "Enter" && words && shown[0]) {
                                onChoose(shown[0].id);
                            }
                        }}
                    />
                </div>
                <div className="place-cards">
                    {mine.map(card)}
                    {!words && (
                        <button type="button" className="place-new" onClick={onNew}>
                            <Icon name="plus" size={22} />
                            <strong>New workspace</strong>
                            <small>With its own chats, folders and Library</small>
                        </button>
                    )}
                </div>
                {theirs.length > 0 && (
                    <>
                        <h3>Shared with you</h3>
                        <div className="place-cards">{theirs.map(card)}</div>
                    </>
                )}
                {!shown.length && (
                    <p className="hint" role="status">
                        Nothing matches “{query.trim()}”.
                    </p>
                )}
            </div>
        </div>
    );
}
