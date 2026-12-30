import { Fragment, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { chatLink, openInNewTab } from "./newTab";
import { nested, type ChatRow } from "./ChatLinks";
import { MenuContext, type MenuItem } from "./ContextMenu";
import { SearchResults } from "./SearchResults";
import type { MemoryPlace } from "./MemoriesPage";
import type { Chat, ChatFolder, Model, Mount, Workspace } from "./types";
import type { Where } from "./Workspaces";
import { byUse } from "./WorkspaceHome";
import { ChatCard, PlaceCard, useChatCard } from "./ChatCard";
import { Icon } from "./icons";
import { WidthHandle } from "./WidthHandle";
import { wayTo } from "./within";
import { IconButton } from "./ui";
import { atLeast, Padlock, Avatar, useMe, UserButton } from "./Users";

/** The list is already in this order: pinned first, then by last use. */
function groupOf(chat: Chat): string {
    if (chat.temporary) {
        return "Not saved";
    }

    if (chat.pinned) {
        return "Pinned";
    }

    const midnight = new Date().setHours(0, 0, 0, 0);
    const days = Math.ceil((midnight - chat.updated_at) / 86_400_000);

    return days <= 0
        ? "Today"
        : days === 1
          ? "Yesterday"
          : days <= 7
            ? "Last 7 days"
            : days <= 30
              ? "Last 30 days"
              : "Older";
}

/** For the list by last use alone. The week starts on Monday. */
function usedOf(chat: Chat): string {
    if (chat.temporary) {
        return "Not saved";
    }

    const day = new Date();

    day.setHours(0, 0, 0, 0);

    if (chat.updated_at >= day.getTime()) {
        return "Today";
    }

    const month = new Date(day).setDate(1);

    day.setDate(day.getDate() - ((day.getDay() + 6) % 7));
    return chat.updated_at >= day.getTime() ? "This week" : chat.updated_at >= month ? "This month" : "Earlier";
}

export function chatAge(at: number): string {
    const minutes = Math.floor((Date.now() - at) / 60_000);

    return minutes < 1
        ? "now"
        : minutes < 60
          ? `${minutes}m`
          : minutes < 1440
            ? `${Math.floor(minutes / 60)}h`
            : minutes < 525_600
              ? `${Math.floor(minutes / 1440)}d`
              : `${Math.floor(minutes / 525_600)}y`;
}

const WIDEST = 900;

/** Sub-agents in a folder hang below the mark of their chat, which is as far in as the titles there. */
const BELOW_CHAT = 38;

export function Sidebar({
    chats,
    current,
    onOpen,
    onNew,
    onRename,
    onPin,
    onDelete,
    onImport,
    onHide,
    onKeep,
    onAccount,
    onSettings,
    onRetitle,
    onFork,
    onExport,
    connection,
    onMonitor,
    onServer,
    onAgents,
    onAdmin,
    onError,
    grouped,
    models,
    workspaces,
    workspace,
    places,
    inside,
    onInto,
    least
}: {
    /** The folder or mount that is shown as the top level, or nothing. */
    inside: string;
    onInto: (id: string) => void;
    /** The width in the settings. It can only be pulled wider. */
    least: number;
    /** All sub-agents of a chat. */
    onAgents: (chat: Chat) => void;
    onError: (e: unknown) => void;
    onAdmin: () => void;
    workspaces: Workspace[];
    workspace: Workspace | undefined;
    places: {
        choose: (workspace: string) => void;
        /** All of them on one page. */
        home: () => void;
        make: () => void;
        settings: () => void;
        /** Of a mount, a folder or a chat. */
        properties: (id: string) => void;
        memories: (at?: MemoryPlace) => void;
        /** To choose a folder of this computer. */
        mount: () => void;
        explore: (mount: Mount) => void;
        copyPath: (mount: Mount) => void;
        renameMount: (mount: Mount) => void;
        unmount: (mount: Mount) => void;
        share: (kind: "workspace" | "folder" | "chat", id: string, name: string) => void;
        lock: () => void;
        /** Takes a chat out of its mount. */
        unmountChat: (chat: Chat) => void;
        move: (chat: Chat, where: Where) => void;
        moveFolder: (folder: ChatFolder, where: Where) => void;
        moveFolderTo: (folder: ChatFolder) => void;
        moveTo: (chat: Chat) => void;
        newChat: (where: Where) => void;
        addFolder: (where: Where) => void;
        rename: (folder: ChatFolder) => void;
        remove: (folder: ChatFolder) => void;
    };
    models: Model[];
    chats: Chat[];
    current: string | null;
    onOpen: (id: string, messageId?: string) => void;
    onNew: () => void;
    onRename: (chat: Chat, title: string) => void;
    onPin: (chat: Chat) => void;
    onDelete: (chat: Chat) => void;
    onImport: (file: File) => void;
    grouped: boolean;
    /** Saves a temporary chat. */
    onKeep: (chat: Chat) => void;
    onHide: () => void;
    /** The user in the settings. */
    onAccount: () => void;
    onSettings: () => void;
    onRetitle: (chat: Chat) => void;
    /** A copy to go on with. */
    onFork: (chat: Chat) => void;
    onExport: (chat: Chat, kind: "md" | "json") => void;
    connection: { ok: boolean; text: string } | null;
    onMonitor: () => void;
    /** The settings of the model server, for administrators. */
    onServer: () => void;
}) {
    const [renaming, setRenaming] = useState<string | null>(null);
    const [query, setQuery] = useState("");
    const openMenu = useContext(MenuContext);
    const me = useMe();

    const whole = atLeast(workspace?.level, "full") && !workspace?.locked;
    const own = workspace?.level === "own" && !workspace.locked;

    const choice = (w: Workspace): MenuItem => {
        const n = chats.filter((c) => c.workspace_id === w.id).length;

        return {
            label: w.name,
            checked: w.id === workspace?.id,
            mark: <Avatar place name={w.name} size={26} />,
            onSelect: () => places.choose(w.id),
            end: w.has_password && <Padlock workspace={w} />,
            detail: [
                w.owner,
                w.locked ? "Locked" : `${n} chat${n === 1 ? "" : "s"}`,
                w.mounts.length && `${w.mounts.length} mount${w.mounts.length === 1 ? "" : "s"}`
            ]
                .filter(Boolean)
                .join(", ")
        };
    };

    // The one that is open, and the two before it.
    const last = [
        ...workspaces.filter((w) => w.id === workspace?.id),
        ...byUse(workspaces, chats).filter((w) => w.id !== workspace?.id)
    ].slice(0, 3);

    const workspaceMenu: MenuItem[] = [
        { heading: "Workspaces" },
        ...last.map(choice),
        {
            label:
                workspaces.length > last.length
                    ? `View more (${workspaces.length - last.length})`
                    : "View all workspaces",
            icon: "layers",
            onSelect: places.home
        },
        { label: "New workspace", icon: "plus", onSelect: places.make },
        ...(workspace && (whole || own || workspace.has_password) ? [{ heading: `In ${workspace.name}` }] : []),
        ...(whole ? [{ label: "New folder", icon: "folder" as const, onSelect: () => places.addFolder({}) }] : []),
        ...(own && me.computer ? [{ label: "Add a mount", icon: "disk" as const, onSelect: places.mount }] : []),
        ...(whole ? [{ label: "Mounts and settings", icon: "gear" as const, onSelect: places.settings }] : []),
        ...(own
            ? [
                  {
                      label: "Share this workspace…",
                      icon: "user" as const,
                      onSelect: () => places.share("workspace", workspace.id, workspace.name)
                  }
              ]
            : []),
        ...(workspace?.has_password && !workspace.locked
            ? [{ label: "Lock it now", icon: "lock" as const, onSelect: places.lock }]
            : [])
    ];

    const { card, cardOf, hideCard } = useChatCard();
    const [, tick] = useState(0);

    useEffect(() => {
        const timer = setInterval(() => tick((n) => n + 1), 60_000);

        return () => clearInterval(timer);
    }, []);

    const picker = useRef<HTMLInputElement>(null);
    const [pulled, setPulled] = useState(() => Number(localStorage.getItem("sidebar-width")) || 0);
    const list = useRef<HTMLElement>(null);

    useLayoutEffect(() => {
        const app = list.current!.parentElement!;

        app.style.setProperty("--wide", `${pulled}px`);
        return () => void app.style.removeProperty("--wide");
    }, [pulled]);

    const pull = (width: number) => {
        const next = Math.round(Math.min(WIDEST, innerWidth * 0.6, width));

        setPulled(next > least ? next : 0);
        localStorage.setItem("sidebar-width", String(next > least ? next : 0));
    };

    const [closed, setClosed] = useState<string[]>(() => {
        try {
            return JSON.parse(localStorage.getItem("closed-places") ?? "[]");
        } catch {
            return [];
        }
    });

    useEffect(() => localStorage.setItem("closed-places", JSON.stringify(closed)), [closed]);
    const fold = (id: string) => setClosed((old) => (old.includes(id) ? old.filter((c) => c !== id) : [...old, id]));

    /** Which chats show their agents, where the user chose it. */
    const [agentFolds, setAgentFolds] = useState<Record<string, boolean>>(() => {
        try {
            return JSON.parse(localStorage.getItem("agent-folds") ?? "{}");
        } catch {
            return {};
        }
    });

    const foldAgents = (id: string, open: boolean) =>
        setAgentFolds((old) => {
            const { [id]: _, ...rest } = old;
            const next = Object.fromEntries([...Object.entries(rest), [id, open]].slice(-200));

            localStorage.setItem("agent-folds", JSON.stringify(next));
            return next;
        });

    /** What is dragged, and the place it is held over. */
    const [over, setOver] = useState("");
    const [held, setHeld] = useState<{ chat: Chat } | { folder: ChatFolder } | null>(null);

    // Resting on a folded place opens it, to reach what is inside.
    useEffect(() => {
        if (!held || !closed.includes(over)) {
            return;
        }

        const timer = setTimeout(() => setClosed((old) => old.filter((c) => c !== over)), 700);

        return () => clearTimeout(timer);
    }, [held, over, closed]);

    const [view, setView] = useState<"places" | "recent">(() =>
        localStorage.getItem("chat-list") === "recent" ? "recent" : "places"
    );

    useEffect(() => localStorage.setItem("chat-list", view), [view]);

    const here = useMemo(
        () => chats.filter((c) => c.workspace_id === workspace?.id || !workspaces.some((w) => w.id === c.workspace_id)),
        [chats, workspace?.id, workspaces]
    );

    const rows = useMemo(() => nested(here, current, agentFolds), [here, current, agentFolds]);

    /** The rows of a place: chats that name one that is gone are loose. */
    const at = useMemo(() => {
        const places = new Map<string, typeof rows>();
        let key = "";

        for (const row of rows) {
            if (!row.inner) {
                key =
                    [row.chat.folder_id, row.chat.mount_id].find(
                        (id) =>
                            workspace?.folders.some((f) => f.id === id) || workspace?.mounts.some((m) => m.id === id)
                    ) ?? "";
            }

            places.set(key, [...(places.get(key) ?? []), row]);
        }

        return places;
    }, [rows, workspace]);

    const recent = useMemo(
        () =>
            view === "recent"
                ? nested(
                      [...here].sort(
                          (a, b) => Number(!!b.temporary) - Number(!!a.temporary) || b.updated_at - a.updated_at
                      ),
                      current,
                      agentFolds
                  )
                : [],
        [here, current, view, agentFolds]
    );

    const finish = (chat: Chat, value: string) => {
        setRenaming(null);

        if (value.trim() && value.trim() !== chat.title) {
            onRename(chat, value.trim());
        }
    };

    const lift = (what: { chat: Chat } | { folder: ChatFolder }, id: string) => ({
        onDragStart: (e: React.DragEvent) => {
            hideCard();
            setTimeout(() => setHeld(what));
            e.dataTransfer.setData("application/x-calharness", id);
            e.dataTransfer.effectAllowed = "move";
        },
        onDragEnd: () => {
            setHeld(null);
            setOver("");
        }
    });

    const row = ({ chat, inner, below, agents, all }: ChatRow, deep = 0, drop: object = {}) => [
        <li
            key={chat.id}
            className={`${chat.id === current ? "current" : ""} ${inner ? "agent" : ""} ${below ? "below" : ""} ${deep ? "in-place" : ""}`}
            style={deep ? { marginLeft: deep * 14 + (inner ? BELOW_CHAT : 0) } : undefined}
            {...cardOf(chat)}
            {...drop}
            draggable={!inner && atLeast(chat.level, "full") && view === "places" && renaming !== chat.id}
            {...lift({ chat }, chat.id)}
            onContextMenu={(e) => {
                hideCard();

                openMenu(e, [
                    { label: "Open", icon: "chats", onSelect: () => onOpen(chat.id) },
                    { label: "Open in a new tab", icon: "popOut", onSelect: () => openInNewTab(chat.id) },
                    ...(agents
                        ? [
                              {
                                  label: agents.open ? "Fold its sub-agents" : "Show its sub-agents",
                                  icon: "robot" as const,
                                  onSelect: () => foldAgents(chat.id, !agents.open)
                              }
                          ]
                        : []),
                    ...(!atLeast(chat.level, "full")
                        ? []
                        : [
                              chat.temporary
                                  ? { label: "Keep this chat", icon: "save" as const, onSelect: () => onKeep(chat) }
                                  : {
                                        label: chat.pinned ? "Unpin" : "Pin",
                                        icon: "pin" as const,
                                        onSelect: () => onPin(chat)
                                    },
                              "line" as const,
                              { label: "Rename", icon: "edit" as const, onSelect: () => setRenaming(chat.id) },
                              {
                                  label: "Regenerate smart title",
                                  icon: "retry" as const,
                                  onSelect: () => onRetitle(chat)
                              },
                              {
                                  label: "Move to…",
                                  icon: "folder" as const,
                                  disabled: inner,
                                  onSelect: () => places.moveTo(chat)
                              },
                              ...(chat.mount_id && !inner
                                  ? [
                                        {
                                            label: "Unmount",
                                            icon: "disk" as const,
                                            onSelect: () => places.unmountChat(chat)
                                        }
                                    ]
                                  : [])
                          ]),
                    ...(chat.level === "own" && !chat.temporary
                        ? [
                              {
                                  label: "Share…",
                                  icon: "share" as const,
                                  onSelect: () => places.share("chat", chat.id, chat.title)
                              }
                          ]
                        : []),
                    "line",
                    ...(!chat.temporary && !inner && whole
                        ? [
                              {
                                  label: "Fork",
                                  icon: "branch" as const,
                                  disabled: !chat.active_leaf_id || chat.running,
                                  onSelect: () => onFork(chat)
                              }
                          ]
                        : []),
                    { label: "Export as Markdown", icon: "save", onSelect: () => onExport(chat, "md") },
                    { label: "Export as JSON or ZIP…", icon: "save", onSelect: () => onExport(chat, "json") },
                    ...(atLeast(chat.level, "full")
                        ? [
                              ...(chat.temporary
                                  ? []
                                  : [
                                        {
                                            label: "Properties",
                                            icon: "gear" as const,
                                            onSelect: () => places.properties(chat.id)
                                        }
                                    ]),
                              "line" as const,
                              { label: "Delete", icon: "trash" as const, danger: true, onSelect: () => onDelete(chat) }
                          ]
                        : [])
                ]);
            }}
        >
            {renaming === chat.id ? (
                <input
                    aria-label="Chat title"
                    defaultValue={chat.title}
                    autoFocus
                    onFocus={(e) => e.target.select()}
                    onBlur={(e) => finish(chat, e.target.value)}
                    onKeyDown={(e) => {
                        if (e.key === "Enter") {
                            e.currentTarget.blur();
                        }

                        if (e.key === "Escape") {
                            e.stopPropagation();
                            e.currentTarget.value = "";
                            e.currentTarget.blur();
                        }
                    }}
                />
            ) : (
                <>
                    {agents && (
                        <button
                            type="button"
                            className={`agents-pill ${agents.open ? "open" : ""} ${agents.busy ? "busy" : ""}`}
                            aria-expanded={agents.open}
                            aria-label={`${agents.count} sub-agent${agents.count > 1 ? "s" : ""} of ${chat.title}`}
                            title={agents.open ? "Fold its sub-agents" : "Show its sub-agents"}
                            onClick={() => foldAgents(chat.id, !agents.open)}
                        >
                            <Icon name="robot" size={13} />
                            {agents.count}
                        </button>
                    )}
                    <button
                        type="button"
                        className="chat-link"
                        aria-current={chat.id === current ? "page" : undefined}
                        aria-describedby={card?.id === chat.id ? "chat-card" : undefined}
                        {...chatLink(chat.id)}
                        onClick={() => onOpen(chat.id)}
                        onDoubleClick={() => atLeast(chat.level, "full") && setRenaming(chat.id)}
                    >
                        {chat.running && (
                            <span
                                className={chat.needs_answer ? "running-dot asks" : "spinner"}
                                role="img"
                                aria-label={chat.needs_answer ? "Needs your answer" : "Replying"}
                            />
                        )}
                        {inner && !chat.running && <Icon name="robot" size={14} />}
                        <span>{chat.title}</span>
                    </button>
                    <time dateTime={new Date(chat.updated_at).toISOString()}>{chatAge(chat.updated_at)}</time>
                    {chat.temporary && (
                        <span className="pin-mark">
                            <Icon name="ghost" size={14} />
                        </span>
                    )}
                    {chat.pinned && (
                        <span className="pin-mark">
                            <Icon name="pin" size={13} />
                        </span>
                    )}
                    {atLeast(chat.level, "full") && (
                        <span className="chat-tools">
                            {chat.temporary ? (
                                <IconButton
                                    icon="save"
                                    size={14}
                                    label={`Keep ${chat.title}`}
                                    onClick={() => onKeep(chat)}
                                />
                            ) : (
                                <IconButton
                                    icon="pin"
                                    size={14}
                                    className={chat.pinned ? "pinned" : ""}
                                    aria-pressed={chat.pinned}
                                    label={`${chat.pinned ? "Unpin" : "Pin"} ${chat.title}`}
                                    onClick={() => onPin(chat)}
                                />
                            )}
                            <IconButton
                                icon="edit"
                                size={14}
                                label={`Rename ${chat.title}`}
                                onClick={() => setRenaming(chat.id)}
                            />
                            <IconButton
                                icon="trash"
                                size={14}
                                label={`Delete ${chat.title}`}
                                onClick={() => onDelete(chat)}
                            />
                        </span>
                    )}
                </>
            )}
        </li>,
        ...(all
            ? [
                  <li
                      key={`${chat.id}-all`}
                      className="all-agents"
                      style={deep ? { marginLeft: deep * 14 + BELOW_CHAT } : undefined}
                  >
                      <button
                          type="button"
                          onClick={() => {
                              const mother = chats.find((c) => c.id === chat.parent_id);

                              if (mother) {
                                  onAgents(mother);
                              }
                          }}
                      >
                          See all {all}
                      </button>
                  </li>
              ]
            : [])
    ];

    const mayPut = (where: Where) =>
        where.folder_id ? atLeast(workspace?.folders.find((f) => f.id === where.folder_id)?.level, "full") : whole;

    /** Everything goes everywhere, but a folder not into itself. */
    const takes = (where: Where) => {
        if (!held || !mayPut(where)) {
            return false;
        }

        if ("folder" in held) {
            for (let id = where.folder_id; id; id = workspace?.folders.find((f) => f.id === id)?.parent_id) {
                if (id === held.folder.id) {
                    return false;
                }
            }
        }

        return true;
    };

    const target = (key: string, where: Where) => ({
        onDragOver: (e: React.DragEvent) => {
            if (takes(where)) {
                e.preventDefault();

                if (over !== key) {
                    setOver(key);
                }
            }
        },
        onDragLeave: () => setOver(""),
        onDrop: (e: React.DragEvent) => {
            setOver("");

            if (!held || !takes(where)) {
                return;
            }

            e.preventDefault();
            setHeld(null);

            const to = {
                workspace_id: workspace?.id,
                mount_id: where.mount_id ?? null,
                folder_id: where.folder_id ?? null
            };

            if ("chat" in held) {
                if (held.chat.folder_id !== to.folder_id || held.chat.mount_id !== to.mount_id) {
                    places.move(held.chat, to);
                }
            } else if (held.folder.parent_id !== to.folder_id || held.folder.mount_id !== to.mount_id) {
                places.moveFolder(held.folder, to);
            }
        }
    });

    /** Of a place and all folders in it, without agents. */
    const countIn = (id: string): number =>
        (at.get(id) ?? []).filter((r) => !r.inner).length +
        (workspace?.folders ?? [])
            .filter((f) => (f.parent_id ?? f.mount_id) === id)
            .reduce((n, f) => n + countIn(f.id), 0);

    const adds = (where: Where): MenuItem[] => [
        { label: "New chat", icon: "compose", onSelect: () => places.newChat(where) },
        { label: "New folder", icon: "folder", onSelect: () => places.addFolder(where) }
    ];

    const plus = (name: string, items: MenuItem[]) => (
        <IconButton icon="plus" size={14} label={name} aria-haspopup="menu" onClick={(e) => openMenu(e, items, name)} />
    );

    const folderRow = (f: ChatFolder, deep: number, where: Where) => {
        const open = !closed.includes(f.id);
        const may = atLeast(f.level, "full");
        const count = countIn(f.id);

        const menu: MenuItem[] = [
            { label: "Go into", icon: "forward" as const, onSelect: () => onInto(f.id) },
            ...(may ? [...adds(where), "line" as const] : []),
            ...(may
                ? [
                      { label: "Rename", icon: "edit" as const, onSelect: () => places.rename(f) },
                      { label: "Move to…", icon: "forward" as const, onSelect: () => places.moveFolderTo(f) }
                  ]
                : []),
            ...(own
                ? [{ label: "Share…", icon: "user" as const, onSelect: () => places.share("folder", f.id, f.name) }]
                : []),
            {
                label: "Memories",
                icon: "bulb" as const,
                onSelect: () => places.memories({ kind: "folder", id: f.id })
            },
            ...(may ? [{ label: "Properties", icon: "gear" as const, onSelect: () => places.properties(f.id) }] : []),
            ...(may
                ? [
                      "line" as const,
                      {
                          label: "Remove the folder",
                          icon: "trash" as const,
                          danger: true,
                          onSelect: () => places.remove(f)
                      }
                  ]
                : [])
        ];

        return (
            <li
                key={f.id}
                className={`place ${over === f.id ? "over" : ""} ${held && !takes(where) ? "closed-to" : ""}`}
                style={{ marginLeft: deep * 14 }}
                draggable={may}
                {...lift({ folder: f }, f.id)}
                {...target(f.id, where)}
                {...cardOf(f)}
                onContextMenu={(e) => {
                    hideCard();
                    openMenu(e, menu);
                }}
            >
                <button
                    type="button"
                    className="chat-link"
                    aria-expanded={open}
                    aria-label={f.name}
                    aria-describedby={card?.id === f.id ? "chat-card" : undefined}
                    onClick={() => fold(f.id)}
                >
                    <Icon name={open ? "down" : "right"} size={12} />
                    <Icon name="folder" size={15} />
                    <span>{f.name}</span>
                </button>
                {!!count && <span className="place-count">{count}</span>}
                {may && <span className="chat-tools">{plus(`Add to ${f.name}`, adds(where))}</span>}
            </li>
        );
    };

    const folders = (mount: string | null, parent: string | null, deep: number): ReactNode[] =>
        (workspace?.folders ?? [])
            .filter((f) => f.mount_id === mount && f.parent_id === parent)
            .sort((a, b) => a.name.localeCompare(b.name))
            .flatMap((f) => {
                const where = { mount_id: mount, folder_id: f.id };

                return [
                    folderRow(f, deep, where),
                    ...(closed.includes(f.id)
                        ? []
                        : [
                              ...folders(mount, f.id, deep + 1),
                              ...(at.get(f.id) ?? []).flatMap((r) => row(r, deep + 1, target(f.id, where)))
                          ])
                ];
            });

    /** One part of the list with its name above it. All of them fold. */
    const section = (
        key: string,
        name: string,
        items: ReactNode[],
        { mount, add, where, count = 0 }: { mount?: Mount; add?: ReactNode; where?: Where; count?: number } = {}
    ) => {
        const open = !closed.includes(key);

        return [
            <li
                key={key}
                className={`group-name ${over === key ? "over" : ""}`}
                {...(where ? target(key, where) : {})}
                {...(mount
                    ? {
                          ...cardOf(mount),
                          onContextMenu: (e: React.MouseEvent) => {
                              hideCard();
                              openMenu(e, mountMenu(mount));
                          }
                      }
                    : {})}
            >
                <button
                    type="button"
                    className="group-fold"
                    aria-expanded={open}
                    aria-describedby={mount && card?.id === mount.id ? "chat-card" : undefined}
                    onClick={() => fold(key)}
                >
                    {mount && <Icon name="folder" size={14} />}
                    <span>{name}</span>
                    <Icon name={open ? "down" : "right"} size={11} />
                </button>
                {!open && !!count && <span className="place-count">{count}</span>}
                {add}
            </li>,
            ...(open ? items : [])
        ];
    };

    const mountMenu = (m: Mount): MenuItem[] => [
        { label: "Go into", icon: "forward", onSelect: () => onInto(m.id) },
        ...(whole ? [...adds({ mount_id: m.id }), "line" as const] : []),
        ...(me.computer
            ? [{ label: "Open in file explorer", icon: "popOut" as const, onSelect: () => places.explore(m) }]
            : []),
        { label: "Copy its path", icon: "copy", onSelect: () => places.copyPath(m) },
        { label: "Memories", icon: "bulb", onSelect: () => places.memories({ kind: "mount", id: m.id }) },
        ...(own && me.computer
            ? [
                  "line" as const,
                  { label: "Rename", icon: "edit" as const, onSelect: () => places.renameMount(m) },
                  { label: "Properties", icon: "gear" as const, onSelect: () => places.properties(m.id) },
                  {
                      label: "Take out of the workspace",
                      icon: "trash" as const,
                      danger: true,
                      onSelect: () => places.unmount(m)
                  }
              ]
            : [])
    ];

    const mounted = (m: Mount) => {
        const where = { mount_id: m.id };

        const items = [
            ...folders(m.id, null, 0),
            ...(at.get(m.id) ?? []).flatMap((r) => row(r, 0, target(m.id, where)))
        ];

        return section(
            m.id,
            m.name,
            items.length
                ? items
                : [
                      <li key={`${m.id}-empty`} className="nothing" {...target(m.id, where)}>
                          {held ? "Drop it here" : "Nothing here yet"}
                      </li>
                  ],
            { mount: m, where, count: countIn(m.id), add: whole && plus(`Add to ${m.name}`, adds(where)) }
        );
    };

    const loose = at.get("") ?? [];
    const sorted = !!workspace && workspace.mounts.length + workspace.folders.length > 0;

    /** Chats that follow each other under the same name, agents with their chat. */
    const parts = (list: typeof rows, nameOf: (chat: Chat) => string) => {
        const found: { name: string; rows: typeof rows }[] = [];

        for (const r of list) {
            const name = r.inner && found.length ? found.at(-1)!.name : nameOf(r.chat);

            if (found.at(-1)?.name === name) {
                found.at(-1)!.rows.push(r);
            } else {
                found.push({ name, rows: [r] });
            }
        }

        return found;
    };

    const outside = sorted ? {} : undefined;

    const way = wayTo(workspace, inside);
    const mountAt = workspace?.mounts.find((m) => m.id === (way[0]?.mount_id ?? inside));

    const there: Where = inside ? { mount_id: mountAt?.id ?? null, folder_id: way.at(-1)?.id ?? null } : {};

    /** From the workspace to where one is. Each part leads there, and takes what is dropped on it. */
    const steps: { id: string; name: string; where: Where }[] = [
        { id: "", name: workspace?.name ?? "", where: {} },
        ...(mountAt ? [{ id: mountAt.id, name: mountAt.name, where: { mount_id: mountAt.id } }] : []),
        ...way.map((f) => ({ id: f.id, name: f.name, where: { mount_id: f.mount_id, folder_id: f.id } }))
    ];

    /** What is in the folder or mount that one went into. */
    const within = () => {
        const drop = target(`in:${inside}`, there);

        const items = [
            ...folders(there.mount_id ?? null, there.folder_id ?? null, 0),
            ...(at.get(inside) ?? []).flatMap((r) => row(r, 0, drop))
        ];

        return items.length ? (
            items
        ) : (
            <li className="nothing" {...drop}>
                {held ? "Drop it here" : "Nothing here yet"}
            </li>
        );
    };

    return (
        <nav
            ref={list}
            className="sidebar"
            aria-label="Chats"
            onContextMenu={(e) =>
                openMenu(e, [
                    { label: "New chat", icon: "compose", onSelect: onNew },
                    ...(whole
                        ? [{ label: "New folder", icon: "folder" as const, onSelect: () => places.addFolder(there) }]
                        : []),
                    ...(own && me.computer
                        ? [{ label: "Add a mount", icon: "disk" as const, onSelect: places.mount }]
                        : []),
                    { label: "Import a chat", icon: "import", onSelect: () => picker.current!.click() },
                    { label: "Hide chats", icon: "sidebar", onSelect: onHide }
                ])
            }
        >
            <header>
                <IconButton icon="sidebar" size={18} label="Hide chats" onClick={onHide} />
                <IconButton icon="compose" size={18} label="New chat (Alt+N)" onClick={onNew} />
                <span />
                <IconButton icon="import" label="Import a chat" onClick={() => picker.current!.click()} />
            </header>
            {workspaces.length > 0 && (
                <button
                    type="button"
                    className="workspace-button"
                    aria-haspopup="menu"
                    title="Workspace"
                    onClick={(e) => openMenu(e, workspaceMenu, "Workspaces")}
                >
                    {workspace?.locked ? (
                        <Icon name="lock" size={15} />
                    ) : (
                        <Avatar place name={workspace?.name ?? ""} size={20} />
                    )}
                    <span>
                        {workspace?.name}
                        {workspace?.owner && <small>{workspace.owner}</small>}
                    </span>
                    <Icon name="down" size={12} />
                </button>
            )}
            <div className="search">
                <Icon name="search" size={15} />
                <input
                    type="search"
                    aria-label="Search chats"
                    placeholder="Search"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    onKeyDown={(e) => {
                        if (e.key === "Escape") {
                            e.stopPropagation();
                            setQuery("");
                        }
                    }}
                />
            </div>
            {!query.trim() && (
                <div
                    className="slide"
                    role="radiogroup"
                    aria-label="How chats are listed"
                    data-at={view}
                    onKeyDown={(e) => {
                        if (e.key.startsWith("Arrow")) {
                            e.preventDefault();
                            setView(view === "places" ? "recent" : "places");
                            (e.currentTarget.querySelector('[aria-checked="false"]') as HTMLElement).focus();
                        }
                    }}
                >
                    {(
                        [
                            ["places", "layers", "Folders", "By mount and folder"],
                            ["recent", "clock", "Recent", "All chats, last used first"]
                        ] as const
                    ).map(([id, icon, name, title]) => (
                        <button
                            key={id}
                            type="button"
                            role="radio"
                            aria-checked={view === id}
                            tabIndex={view === id ? 0 : -1}
                            title={title}
                            onClick={() => setView(id)}
                        >
                            <Icon name={icon} size={14} />
                            {name}
                        </button>
                    ))}
                </div>
            )}
            {!query.trim() && view === "places" && inside && (
                <div className="inside">
                    <div className="crumbs" role="group" aria-label="Where you are">
                        {steps.map((s, n) =>
                            n === steps.length - 1 ? (
                                <b key={s.id}>{s.name}</b>
                            ) : (
                                <Fragment key={s.id}>
                                    <button
                                        type="button"
                                        className={`link ${over === `to:${s.id}` ? "over" : ""}`}
                                        title={n ? `Back to ${s.name}` : "Show the whole workspace"}
                                        onClick={() => onInto(s.id)}
                                        {...target(`to:${s.id}`, s.where)}
                                    >
                                        {s.name}
                                    </button>
                                    <Icon name="right" size={10} />
                                </Fragment>
                            )
                        )}
                    </div>
                    {mayPut(there) && plus(`Add to ${steps.at(-1)!.name}`, adds(there))}
                    <IconButton
                        icon="up"
                        size={14}
                        label={`Up to ${steps.at(-2)!.name}`}
                        onClick={() => onInto(steps.at(-2)!.id)}
                    />
                </div>
            )}
            {query.trim() ? (
                <SearchResults query={query.trim()} workspace={workspace?.id ?? ""} onOpen={onOpen} />
            ) : view === "recent" ? (
                <ul key="recent" aria-label="Recent chats">
                    {parts(recent, usedOf).flatMap((p) =>
                        section(
                            `recent:${p.name}`,
                            p.name,
                            p.rows.flatMap((r) => row(r)),
                            { count: p.rows.filter((r) => !r.inner).length }
                        )
                    )}
                    {!recent.length && <li className="group-name">No chats yet</li>}
                </ul>
            ) : inside ? (
                <ul key={inside} aria-label={steps.at(-1)!.name}>
                    {within()}
                </ul>
            ) : (
                <ul key="places">
                    {workspace?.mounts.flatMap(mounted)}
                    {sorted &&
                        section("folders", "Folders", folders(null, null, 0), {
                            where: {},
                            count: workspace.folders.filter((f) => !f.mount_id && !f.parent_id).length,
                            add:
                                whole &&
                                plus("Add a folder or a mount", [
                                    { label: "New folder", icon: "folder", onSelect: () => places.addFolder({}) },
                                    ...(own && me.computer
                                        ? [{ label: "Add a mount", icon: "disk" as const, onSelect: places.mount }]
                                        : [])
                                ])
                        })}
                    {sorted && !loose.length
                        ? null
                        : sorted && !grouped
                          ? section(
                                "other",
                                "Other chats",
                                loose.flatMap((r) => row(r, 0, target("other", {}))),
                                { where: {}, count: loose.filter((r) => !r.inner).length }
                            )
                          : grouped
                            ? parts(loose, groupOf).flatMap((p) =>
                                  section(
                                      `loose:${p.name}`,
                                      p.name,
                                      p.rows.flatMap((r) => row(r, 0, outside && target(`loose:${p.name}`, outside))),
                                      { where: outside, count: p.rows.filter((r) => !r.inner).length }
                                  )
                              )
                            : loose.flatMap((r) => row(r))}
                </ul>
            )}
            {card && !renaming && chats.some((c) => c.id === card.id) && (
                <ChatCard
                    key={card.id}
                    place={card}
                    chat={chats.find((c) => c.id === card.id)!}
                    models={models}
                    workspace={workspaces.find((w) => w.id === chats.find((c) => c.id === card.id)!.workspace_id)}
                />
            )}
            {card &&
                workspace &&
                (() => {
                    const mount = workspace.mounts.find((m) => m.id === card.id);
                    const folder = workspace.folders.find((f) => f.id === card.id);

                    return (
                        (mount || folder) && (
                            <PlaceCard
                                key={card.id}
                                place={card}
                                mount={mount}
                                folder={folder}
                                chats={countIn(card.id)}
                            />
                        )
                    );
                })()}
            {connection && !connection.ok && (
                <div className="offline" role="status">
                    <Icon name="warning" size={15} />
                    {me.admin ? (
                        <button type="button" title="Open the settings of the model server" onClick={onServer}>
                            {connection.text}
                        </button>
                    ) : (
                        connection.text
                    )}
                </div>
            )}
            <footer>
                <UserButton workspace={workspace} onSettings={onAccount} onAdmin={onAdmin} onError={onError} />
                <IconButton icon="gear" size={17} label="App settings" onClick={onSettings} />
                {connection && (
                    <button
                        type="button"
                        className="connection"
                        title={`${connection.text}${me.admin ? "\nOpen the monitor" : ""}`}
                        disabled={!me.admin}
                        onClick={onMonitor}
                    >
                        <i className={connection.ok ? "on" : ""} />
                        <span>{connection.text}</span>
                    </button>
                )}
            </footer>
            <input
                ref={picker}
                type="file"
                accept=".json,.zip,application/json,application/zip"
                hidden
                aria-label="Chat file to import"
                onChange={(e) => {
                    if (e.target.files?.[0]) {
                        onImport(e.target.files[0]);
                    }

                    e.target.value = "";
                }}
            />
            <WidthHandle
                left
                label="Width of the chat list"
                value={Math.max(least, pulled)}
                min={least}
                max={WIDEST}
                step={20}
                widthAt={(x, panel) => x - panel.getBoundingClientRect().left}
                onResize={pull}
                onReset={() => pull(0)}
            />
        </nav>
    );
}
