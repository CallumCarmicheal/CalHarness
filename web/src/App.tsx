import { chatLink, watchNewTabs } from "./newTab";
import { setNames } from "./modelNames";
import { copyText } from "./clipboard";
import { deviceLook, keepDeviceLook } from "./deviceLook";
import { letsGo, look as lookAt, newEnd, stayAtEnd, toEnd } from "./atEnd";
import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { AgentsDrop, AgentsView } from "./AgentsView";
import { Alerts, type ChangedTexts } from "./Alerts";
import { api, outdated } from "./api";
import { moveDraft } from "./drafts";
import { AppearanceGroups, AppearancePage } from "./AppearancePage";
import { Follow } from "./Follow";
import {
    applyAppearance,
    charts,
    isDark,
    layoutOf,
    readAppearance,
    rememberedAppearance,
    still,
    type Appearance,
    COMPOSER_WIDTHS,
    COMPOSERS,
    WIDTHS
} from "./appearance";
import type { Command } from "./commands";

import { AsideView } from "./AsideView";
import { Composer } from "./Composer";
import { ContextDialog } from "./ContextDialog";
import { MessageView, type MessageActions } from "./MessageView";
import { Icon, type IconName } from "./icons";
import { accessName, inherited } from "./Access";
import { ExportDialog } from "./ExportDialog";
import { ImportDialog, readChatFile, sendChat, type ChatFile, type Ready } from "./ImportDialog";
import { Inspector, Rail, VIEWS, type View } from "./Inspector";
import { useAttention } from "./attention";
import { useLinkNews, type LinkNews } from "./Visits";
import { LookContext, AskContext } from "./look";
import { Palette } from "./Palette";
import { lostWords, type Lost } from "./About";
import { LookPlaceContext, type LookPlace } from "./LookPlace";
import { PluginGroups, usualPlugins } from "./PluginsView";
import { OwnTexts } from "./OwnTexts";
import { onOwnTexts, type Wanted } from "./telling";
import { SettingsDialog, type Place } from "./SettingsDialog";
import type { Changes } from "./SettingsViews";
import { SessionView } from "./SessionView";
import { ContextMenus, type MenuItem } from "./ContextMenu";
import { ModelsDialog } from "./ModelsDialog";
import { setAnswer, setServer, useServer } from "./server";
import { TitleDialog } from "./TitleDialog";
import { ChatView, MonitorSettings, ServerNames, SettingsGroups } from "./SettingsViews";
import { THEMES } from "./themes";
import { setSystemCurrency } from "./money";
import { AccessButton, ApprovalButton, EffortButton } from "./Access";
import { MemoriesPage, type MemoryPlace } from "./MemoriesPage";
import { ChatProperties, PropertiesDialog } from "./Properties";
import { ShareDialog } from "./Sharing";
import { AdminPage } from "./AdminPage";
import { usePresence } from "./presence";
import { useUpdates, useWantedUpdate } from "./Updates";
import { atLeast, otherUsers, lockAll, signOut, switchUser, Unlock, useMe, UserButton } from "./Users";
import { effortName, effortOf } from "./efforts";
import { ModelPicker } from "./ModelPicker";
import { MountDialog } from "./MountDialog";
import { WebButton } from "./WebAccess";
import { serverName } from "./serverName";
import { QueueBar, QueuePanel } from "./QueueView";
import { JumpMarks, titleOf } from "./JumpMarks";
import { DropStepNotes, NotesLine, WritingNotes } from "./Notes";
import { NotesPanel } from "./NotesPanel";
import { MonitorPage } from "./MonitorPage";
import { NewLine, SeenContext } from "./NewLine";
import { liveSize } from "./ContextBreakdown";
import { Suggestions } from "./Suggestions";
import { actOn, TasksView, useWork } from "./TasksView";
import { Thread } from "./Thread";
import { Sidebar } from "./Sidebar";
import { activePath, goesWith, plainText, versionsOf } from "./tree";
import { findBlock, SidePanel } from "./SidePanel";
import { goToCard } from "./Quoted";
import { foldAll, foldedNow } from "./foldAll";
import type {
    ContextPart,
    MarkPart,
    Message,
    Attachment,
    Chat,
    ChatSize,
    FileChange,
    ChatFolder,
    MadePart,
    Settings,
    Status,
    Mount,
    Plugin,
    PluginList,
    WholeFlags,
    Workspace
} from "./types";
import { WholeContext } from "./Attachments";
import { Confirm, IconButton, Menu, type ConfirmRequest } from "./ui";
import { askToOpen, NOT_OPENED, webAddress } from "./webLink";
import { AgentsAtWork, ChatsContext } from "./ChatLinks";
import { CommandContext, CommandsAtWork, CommandWindow } from "./BackgroundCommands";
import { LibraryContext, LibraryView, showFolder } from "./LibraryView";
import { loadNames, namesNow, rememberTitles } from "./named";
import { GoalBar } from "./GoalBar";
import { awaitsPlan, PlanFirstBar, type Approval } from "./PlanFirst";
import { RewriteBar, RewriteDialog } from "./Rewrite";
import { RewriteView } from "./RewriteView";
import { PlanBar, planOf } from "./PlanBar";
import { MadeView } from "./MadeView";
import { flushSync } from "react-dom";
import { GalleryPage, openWith, type Of } from "./GalleryPage";
import { DeleteChat } from "./Files";
import { PictureViewer, type Acts } from "./PictureViewer";
import { DeleteContext, WriteContext } from "./Extras";
import { EditPicture, editorOf } from "./EditPicture";
import {
    byUrl,
    EditContext,
    findMade,
    MadeContext,
    madeIn,
    PictureToolsContext,
    bringPicture,
    type OfPicture,
    type PictureTool
} from "./tags";
import { markFor, readSeen, saveSeen, seenIn, type Mark } from "./unread";
import { useChat } from "./useChat";
import { chatBefore, forget, forgetChatBefore, onLockedElsewhere, startAnew, tellLocked } from "./locking";
import { Unfinished } from "./Unfinished";
import { Welcome } from "./Welcome";
import { WorkspaceHome, workspaceUsed } from "./WorkspaceHome";
import { isUnder } from "./within";
import { FIRST, MoveDialog, NameDialog, placeName, WorkspaceDialog, type Moved, type Where } from "./Workspaces";

/** The pages that cover the chat. */
const coverInUrl = () =>
    location.hash === "#/monitor"
        ? "monitor"
        : location.hash === "#/admin"
          ? "admin"
          : location.hash === "#/workspaces"
            ? "workspaces"
            : location.hash === "#/pictures"
              ? "pictures"
              : location.hash === "#/memories"
                ? "memories"
                : textsInUrl()
                  ? "texts"
                  : null;

/** The plugin or server whose texts are shown. */
const textsInUrl = () => {
    const found = location.hash.match(/^#\/texts\/([^/]+)$/)?.[1];

    try {
        return found ? decodeURIComponent(found) : null;
    } catch {
        return null;
    }
};

const chatInUrl = () => location.hash.match(/^#\/chat\/(\w+)$/)?.[1] ?? null;

/** A link into a chat, from a new tab. */
const messageInUrl = () => location.hash.match(/^#\/chat\/(\w+)\/(\w+)$/);

const NO_VERSIONS: string[] = [];
const NO_PLUGINS: Plugin[] = [];

function savedView(): View | null {
    if (innerWidth <= 1100) {
        return null;
    } // There it would lie over the chat.

    const saved = localStorage.getItem("view");

    if (saved !== null) {
        return saved in VIEWS ? (saved as View) : null;
    }

    return innerWidth >= 1400 ? "session" : null;
}

const NO_MODELS: Status["models"] = [];

/** Here the chat list lies over the chat, so it closes once a chat is chosen. */
/** Such a mount, folder or chat does not share its memories with what is above it. */
const keepsApart = (it: { memory_inherit: boolean; memory_contribute: boolean }) =>
    !it.memory_inherit || !it.memory_contribute;

const narrow = () => innerWidth <= 720;

/** Goes through the box's own input event, so its state and saved draft follow. */
function composerText(text: string) {
    const box = document.getElementById("composer") as HTMLTextAreaElement;

    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(box, text);
    box.dispatchEvent(new Event("input", { bubbles: true }));
    box.focus();
}

/** How long someone has to be away from a chat for the "New" line. */
const AWAY = 3 * 60_000;
/** How long the "New" line stays once the end of the chat was in view. */
const LINE_STAYS = 10_000;

export function App() {
    const [chatId, setChatId] = useState(chatInUrl);
    const [chats, setChats] = useState<Chat[]>([]);
    const [settings, setSettings] = useState<Settings | null>(null);
    const me = useMe();
    const workspaceKey = me.id === "first" ? "workspace" : `workspace ${me.id}`;
    const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
    const [workspaceId, setWorkspaceId] = useState(() => localStorage.getItem(workspaceKey) ?? FIRST);
    const workspace = workspaces.find((w) => w.id === workspaceId) ?? workspaces.find((w) => !w.owner) ?? workspaces[0];

    useEffect(() => localStorage.setItem(workspaceKey, workspaceId), [workspaceKey, workspaceId]);
    /** The look of this user everywhere, and those of single workspaces as they were changed here. The list of workspaces has the saved ones. */
    const [shared, setShared] = useState(() => rememberedAppearance("appearance-shared"));
    const [placeLooks, setPlaceLooks] = useState<Record<string, Appearance | null>>({});
    const [first] = useState(() => rememberedAppearance());

    const placeLook = useMemo(() => {
        if (!workspace || workspace.locked) {
            return null;
        }

        const here = placeLooks[workspace.id];

        return here !== undefined ? here : workspace.look ? readAppearance(workspace.look) : null;
    }, [workspace, placeLooks]);

    // Until the workspaces are there, it stays as it was last. A page that just opened does not change its colours twice.
    /** One for this browser counts more than either. Only the own CSS and the kept colours are always those of the account, see deviceLook.ts. */
    const [device, setDevice] = useState(() => deviceLook(me.id));

    useEffect(() => {
        if (device) {
            keepDeviceLook(me.id, device);
        }
    }, []); // So that it is kept for as long again.

    const base = workspace ? (placeLook ?? shared) : first;
    const look = useMemo(() => (device ? { ...device, css: base.css, colours: base.colours } : base), [device, base]);
    /** Where the next new chat goes. */
    const [newPlace, setNewPlace] = useState<Where | null>(null);
    /** What the next new chat may do in the mounts, where that differs from them. */
    const [newEffort, setNewEffort] = useState<string | null>(null);
    const [newApproval, setNewApproval] = useState<Approval | null>(null);
    const [newAccess, setNewAccess] = useState<Record<string, string>>({});
    const [newServers, setNewServers] = useState<string[] | null>(null);
    const [newPolicy, setNewPolicy] = useState<NonNullable<Chat["overrides"]["tool_policy"]>>({});

    const [placing, setPlacing] = useState<
        | { title: string; start?: string; action: string; save: (name: string) => void }
        | "settings"
        | "mount"
        | { properties: string }
        | { what: Moved; move: (where: Where) => void }
        | { share: "workspace" | "folder" | "chat" | "file"; id: string; name: string; visits?: string }
        | null
    >(null);

    const [status, setStatus] = useState<Status | null>(null);
    const server = useServer();
    const [newModel, setNewModel] = useState("");
    /** The next new chat is not saved. */
    const [temporary, setTemporary] = useState(false);

    /** The question on the side of each chat, for as long as this tab is open. */
    const [asides, setAsides] = useState<Record<string, string>>(() => {
        try {
            return JSON.parse(sessionStorage.getItem("asides") ?? "{}");
        } catch {
            return {};
        }
    });

    useEffect(() => sessionStorage.setItem("asides", JSON.stringify(asides)), [asides]);
    const aside = chatId ? asides[chatId] : undefined;
    const [notice, setNotice] = useState<string | null>(null);
    const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
    const [deleting, setDeleting] = useState<Chat | null>(null);
    const [allSettings, setAllSettings] = useState<Place | null>(null);

    const [managing, setManaging] = useState(false);
    const mayLoad = me.admin || settings?.load_by === "everyone";

    const [retitling, setRetitling] = useState<Chat | null>(null);
    const [dialog, setDialog] = useState<"context" | null>(null);
    const [editing, setEditing] = useState<string | null>(null);
    const [sidebarOpen, setSidebarOpen] = useState(() => localStorage.getItem("sidebar") !== "closed" && !narrow());
    const [view, setView] = useState<View | "visual" | null>(savedView);

    const [agentsPeek, setAgentsPeek] = useState(false);
    const peeking = useRef(0);

    /** With a moment on the way to it, and one to get from the button onto it. */
    const peekAgents = (over: boolean) => {
        clearTimeout(peeking.current);

        peeking.current = window.setTimeout(
            () => {
                if (over || !document.querySelector("dialog[open]")) {
                    setAgentsPeek(over);
                }
            },
            over ? 150 : 400
        );
    };

    const showAgents = () => {
        clearTimeout(peeking.current);
        setAgentsPeek(false);
        setView("agents");
    };

    const [plugins, setPlugins] = useState<PluginList | null>(null);
    const [chatPlugins, setChatPlugins] = useState<PluginList | null>(null);
    const [systemDark, setSystemDark] = useState(() => matchMedia("(prefers-color-scheme: dark)").matches);
    const [following, setFollowing] = useState(true);

    const end = useRef(newEnd()).current;
    const followed = useRef(true);

    const [panel, setPanel] = useState<{ message: string; id: string } | null>(null);
    const [target, setTarget] = useState<string | null>(null);
    /** Notes the user opened in the sidebar. Otherwise it shows the newest. */
    const [shownNotes, setShownNotes] = useState<string | null>(null);
    const [found, setFound] = useState<string | null>(null);
    const [size, setSize] = useState<ChatSize | null>(null);
    const [askModel, setAskModel] = useState(0);
    /** The command palette: what it starts with, and the text that was marked when it opened. */
    /** The picture a message is being written about. */
    const [palette, setPalette] = useState<{ start: string; marked: string } | null>(null);

    /** The monitor or the admin center covers the chat, which stays open behind it. */
    const [cover, setCover] = useState<"monitor" | "admin" | "workspaces" | "texts" | "pictures" | "memories" | null>(
        coverInUrl
    );

    const [memoriesAt, setMemoriesAt] = useState<MemoryPlace | null>(null);
    const [mark, setMark] = useState<Mark | null>(null);
    const [seenAt, setSeenAt] = useState<number | undefined>();
    const [libraryItem, setLibraryItem] = useState<string | null>(null);

    const openInLibrary = useCallback((id: string) => {
        const folder = namesNow().find((i) => i.id === id && i.kind === "folder");

        if (folder) {
            showFolder(folder.path);
        }

        setLibraryItem(folder ? null : id);
        setView("library");
    }, []);

    const pathNow = useRef<Message[]>([]);
    const scroller = useRef<HTMLDivElement>(null);

    // --- navigation and data ---

    const [ownTexts, setOwnTexts] = useState<Wanted | null>(() => {
        const source = textsInUrl();

        return source ? { source } : null;
    });

    const open = useCallback((id: string | null) => {
        location.hash = id ? `/chat/${id}` : "/";
        setChatId(id);
        setTemporary(false);
        setNewPlace(null);
        setNewAccess({});
        setNewServers(null);
        setNewPolicy({});
        setNewApproval(null);
        setNewEffort(null);
        setCover(null);
        setPanel(null);
        setEditing(null);
        setFollowing(true);
    }, []);

    useEffect(() => {
        const onHash = () => {
            setCover(coverInUrl());
            const source = textsInUrl();

            if (source) {
                setOwnTexts((now) => (now?.source === source ? now : { source }));
            }

            if (coverInUrl()) {
                return;
            }

            setChatId(chatInUrl());
            setPanel(null);
            setEditing(null);
            setFollowing(true);
        };

        window.addEventListener("hashchange", onHash);
        return () => window.removeEventListener("hashchange", onHash);
    }, []);

    const fail = useCallback((error: unknown) => {
        setNotice(error instanceof Error ? error.message : String(error));
        return false;
    }, []);

    const attempt = useCallback((work: Promise<unknown>) => work.then(() => true, fail), [fail]);
    const newest = useRef(0);

    const loadChats = useCallback(() => {
        // Answers can arrive out of order, and an old one would bring back a finished state.
        const mine = ++newest.current;

        api<Chat[]>("GET", "/chats").then(
            (list) => {
                if (mine === newest.current) {
                    setChats(list);
                }
            },
            () => {}
        );
    }, []);

    const loadWorkspaces = useCallback(() => {
        api<{ workspaces: Workspace[] }>("GET", "/workspaces").then(
            (r) => setWorkspaces(r.workspaces),
            () => {}
        );
    }, []);

    useEffect(() => {
        const told = () =>
            setNotice(
                "CalHarness was restarted. This page loads anew when you have saved or closed what you are editing."
            );

        window.addEventListener("restarted", told);
        return () => window.removeEventListener("restarted", told);
    }, []);

    const [updates] = useUpdates(me.admin);

    const loadStatus = useCallback(() => {
        api<Status>("GET", "/status").then(
            (s) => {
                setSystemCurrency(s.currency ?? "");
                setServer(s.server);
                setAnswer(s);
                setNames(s.names);
                setStatus(s);
            },
            () => {}
        );
    }, []);

    const { state, online, visible } = useChat(chatId, {
        onNotice: setNotice,
        onChange: loadChats,
        onGone: () => {
            open(null);
            loadChats();
        },
        onLocked: () => shut(chatId!)
    });

    // A chat whose workspace was locked, by its own time or elsewhere. It opens again with the password.
    const waiting = useRef<string | null>(chatBefore());

    useEffect(forgetChatBefore, []);

    const shut = (id: string) => {
        if (cover === "workspaces") {
            setChatId(null);
            setPanel(null);
        } else {
            open(null);
        } // On the page with all of them, one stays there.

        waiting.current = id;
        loadWorkspaces();
        loadChats();
    };

    const inLocked = state && workspaces.find((w) => w.id === state.chat.workspace_id)?.locked ? state.chat.id : null;

    useEffect(() => {
        if (inLocked) {
            shut(inLocked);
        }
    }, [inLocked]);

    useEffect(() => {
        // A minute before, there is a notice.
        const left = workspaces.flatMap((w) =>
            w.locks_in === null ? [] : [w.locks_in > 60 ? w.locks_in - 60 : w.locks_in]
        );

        if (!left.length) {
            return;
        }

        // A browser counts no further than 24 days.
        const timer = window.setTimeout(
            () => {
                loadWorkspaces();
                loadChats();
            },
            Math.min(Math.min(...left) + 1, 86_400) * 1000
        );

        return () => clearTimeout(timer);
    }, [workspaces, loadChats, loadWorkspaces]);

    useEffect(
        () =>
            onLockedElsewhere(() => {
                loadWorkspaces();
                loadChats();
            }),
        [loadChats, loadWorkspaces]
    );

    /** The workspaces that were open in this page, and where each chat was seen. */
    const wasOpen = useRef(new Set<string>());
    const seenIds = useRef(new Map<string, string>());

    useEffect(() => {
        for (const c of chats) {
            seenIds.current.set(c.id, c.workspace_id);
        }
    }, [chats]);

    useEffect(() => {
        for (const w of workspaces) {
            if (!w.locked) {
                wasOpen.current.add(w.id);
            } else if (wasOpen.current.delete(w.id)) {
                const its = [...seenIds.current].filter(([, place]) => place === w.id).map(([id]) => id);

                tellLocked();
                void (w.id === workspace?.id ? startAnew(w.id, its, () => waiting.current) : forget(w.id, its));
            }
        }
    }, [workspaces]);

    const shutOut = !!workspace?.locked && cover !== "workspaces";

    // What a key opens would come up behind the password otherwise.
    useEffect(() => {
        if (shutOut) {
            setPalette(null);
            setAllSettings(null);
            setPlacing(null);
        }
    }, [shutOut, palette, allSettings, placing]);

    const soon =
        !!workspace &&
        !workspace.locked &&
        workspace.locks_in !== null &&
        workspace.locks_in <= 60 &&
        cover !== "workspaces";

    const stay = usePresence({
        workspaces: me.looking ? [] : workspaces,
        place: cover === "workspaces" ? null : (workspace?.id ?? null),
        reading: !!state?.running,
        soon: soon && workspace.locks_by === "away",
        onChange: () => {
            loadWorkspaces();
            loadChats();
        }
    });

    const chatPlace = chats.find((c) => c.id === chatId)?.workspace_id ?? state?.chat.workspace_id;

    const guard = workspaces.find((w) => w.id === (chatId ? (chatPlace ?? workspace?.id) : workspace?.id))?.has_password
        ? chatId
            ? (chatPlace ?? workspace!.id)
            : workspace!.id
        : null;

    // The list shows the workspace of the chat that is open.
    const inWorkspace = state?.chat.workspace_id;

    useEffect(() => {
        if (inWorkspace) {
            setWorkspaceId(inWorkspace);
        }
    }, [inWorkspace, state?.chat.id]);

    /** The command whose output is shown. */
    const [command, setCommand] = useState<string | null>(null);

    const chatsForLinks = useMemo(
        () => ({ chats, open: (id: string) => open(id), reload: loadChats }),
        [chats, loadChats]
    );

    // Only the reply that is being written can have a question.
    const changes = useMemo(() => {
        const byMessage = new Map<string, FileChange[]>();

        for (const c of state?.changes ?? []) {
            byMessage.set(c.message_id, [...(byMessage.get(c.message_id) ?? []), c]);
        }

        return byMessage;
    }, [state?.changes]);

    const asks = state?.running
        ? state.messages
              .find((m) => m.id === state.running)
              ?.parts.find((p) => p.type === "tool" && p.status === "approval" && !p.checking)
        : undefined;

    const showVisits = (n: LinkNews) => setPlacing({ share: n.kind, id: n.target, name: n.name, visits: n.token });
    const { news: linkNews, reload: lookAtLinks } = useLinkNews(settings?.attention_sound ?? false, showVisits);

    useEffect(() => {
        window.addEventListener("visits-seen", lookAtLinks);
        return () => window.removeEventListener("visits-seen", lookAtLinks);
    }, [lookAtLinks]);

    useAttention(
        chats,
        chatId,
        asks?.type === "tool" ? asks.call_id : null,
        settings?.attention_sound ?? false,
        (id) => void openHit(id)
    );

    useEffect(() => {
        loadChats();

        api<Settings>("GET", "/settings").then((s) => {
            setSettings(s);

            if (Object.keys(s.appearance).length) {
                setShared(readAppearance(s.appearance));
            }
        }, fail);
    }, [loadChats, fail]);

    useEffect(() => {
        loadStatus();
        let last = Date.now();

        const timer = setInterval(
            () => {
                // Out of sight, once a minute tells the server that somebody still has it open, see running.py.
                if (!document.hidden || Date.now() - last > 55_000) {
                    last = Date.now();
                    loadStatus();
                }
            },
            status?.connected ? 15000 : 5000
        );

        return () => clearInterval(timer);
    }, [loadStatus, status?.connected]);

    useEffect(() => {
        api<PluginList>("GET", "/plugins").then(setPlugins, () => {});
        loadWorkspaces();
    }, [loadWorkspaces]);

    // A window made narrow puts away what would lie over the chat, and a wider one brings it back.
    const putAway = useRef({ sidebar: false, view: null as View | "visual" | null });
    const isOpen = useRef({ sidebarOpen, view });

    isOpen.current = { sidebarOpen, view };

    useEffect(() => {
        const [list, side] = [matchMedia("(max-width: 720px)"), matchMedia("(max-width: 1100px)")];

        const onList = () => {
            if (list.matches) {
                putAway.current.sidebar = isOpen.current.sidebarOpen;
                setSidebarOpen(false);
            } else if (putAway.current.sidebar) {
                putAway.current.sidebar = false;
                setSidebarOpen(true);
            }
        };

        const onSide = () => {
            if (side.matches) {
                putAway.current.view = isOpen.current.view;
                setView(null);
            } else if (putAway.current.view) {
                const before = putAway.current.view;

                putAway.current.view = null;
                setView((now) => now ?? before);
            }
        };

        list.addEventListener("change", onList);
        side.addEventListener("change", onSide);

        return () => {
            list.removeEventListener("change", onList);
            side.removeEventListener("change", onSide);
        };
    }, []);

    useEffect(() => {
        if (view !== "visual" && !putAway.current.view) {
            localStorage.setItem("view", view ?? "");
        }
    }, [view]);

    useEffect(() => {
        const system = matchMedia("(prefers-color-scheme: dark)");
        const onChange = () => setSystemDark(system.matches);

        system.addEventListener("change", onChange);
        return () => system.removeEventListener("change", onChange);
    }, []);

    const wrapRef = useRef((_: boolean) => {});

    wrapRef.current = (wrapCode) => changeLook({ ...look, wrapCode });
    const [lineLeaving, setLineLeaving] = useState(false);

    const seenLine = useMemo(
        () => ({
            at: seenAt,
            leaving: lineLeaving,
            onDismiss: () => {
                setMark(null);

                if (chatId) {
                    saveSeen(chatId, seenIn(pathNow.current));
                }
            }
        }),
        [seenAt, chatId, lineLeaving]
    );

    const lookForScripts = useMemo(
        () => ({
            chartColours: charts(look),
            dark: isDark(look),
            wrapCode: look.wrapCode,
            setWrapCode: (on: boolean) => wrapRef.current(on)
        }),
        [look, systemDark]
    );

    // A reply in another chat finishes without an event here.
    const mother = chats.find((c) => c.id === state?.chat.parent_id);
    /** The chat whose sub-agents belong here: this one, or the one this agent works for. */
    const family = mother ?? (state ? chats.find((c) => c.id === state.chat.id) : undefined);
    const agents = family ? chats.filter((c) => c.parent_id === family.id) : [];

    /** With `onAll` only the last ones. */
    const agentsList =
        family &&
        ((onAll?: () => void) => {
            const away = () => {
                setAgentsPeek(false);

                if (narrow()) {
                    setView(null);
                }
            };

            return (
                <AgentsView
                    key={family.id}
                    onAll={onAll}
                    chat={family}
                    current={chatId}
                    stamp={agents.map((a) => `${a.id}${a.running}${a.needs_answer}${a.updated_at}`).join()}
                    may={levelHere === "full" || levelHere === "own"}
                    onOpen={(id) => {
                        away();
                        open(id);
                    }}
                    onError={setNotice}
                    onStarted={(id) => {
                        const at =
                            state?.chat.id === family.id &&
                            state.messages.find((m) =>
                                m.parts.some((p) => p.type === "tool" && p.data?.chat?.id === id)
                            );

                        return at
                            ? () => {
                                  away();
                                  void goTo(at.id);
                              }
                            : null;
                    }}
                />
            );
        });

    const work = useWork();
    const othersRunning = chats.some((c) => c.running && c.id !== chatId);

    useEffect(() => {
        if (!othersRunning) {
            return;
        }

        const timer = setInterval(loadChats, 2000);

        return () => clearInterval(timer);
    }, [othersRunning, loadChats]);

    useLayoutEffect(() => {
        applyAppearance(look);
        localStorage.setItem("appearance", JSON.stringify(look));
    }, [look]);

    useEffect(() => localStorage.setItem("appearance-shared", JSON.stringify(shared)), [shared]);
    /** What is about to be saved, and for which workspace ("" for the shared look). */
    const saving = useRef<{ of: string; timer: number; now: () => void } | null>(null);

    const saveLook = (of: string, next: Appearance | null, wait = 400) => {
        clearTimeout(saving.current?.timer);

        if (saving.current && saving.current.of !== of) {
            saving.current.now();
        }

        const now = () => {
            saving.current = null;

            void attempt(
                of
                    ? api("PUT", `/workspaces/${of}/look`, { look: next })
                    : api("PATCH", "/settings", { appearance: next })
            );
        };

        saving.current = { of, now, timer: window.setTimeout(now, wait) };
    };

    const changeLook = (next: Appearance) => {
        if (device) {
            setDevice(next);

            if (!keepDeviceLook(me.id, next)) {
                setNotice(
                    "This browser does not keep cookies, so the appearance for this device is gone when you reload."
                );
            }

            if (next.css === look.css && next.colours === look.colours) {
                return;
            }

            next = { ...base, css: next.css, colours: next.colours };
        }

        if (placeLook && workspace) {
            setPlaceLooks((all) => ({ ...all, [workspace.id]: next }));
        } else {
            setShared(next);
        }

        saveLook(placeLook && workspace ? workspace.id : "", next);
    };

    const lookPlace: LookPlace =
        workspace && workspace.level && !workspace.locked
            ? {
                  name: workspace.name,
                  own: !!placeLook,
                  device: !!device,
                  onDevice: (on) => {
                      const next = on ? look : null;

                      setDevice(next);

                      if (!keepDeviceLook(me.id, next)) {
                          setNotice(
                              "This browser does not keep cookies, so the appearance for this device is gone when you reload."
                          );
                      }
                  },
                  onOwn: (own) => {
                      const next = own ? look : null;

                      setPlaceLooks((all) => ({ ...all, [workspace.id]: next }));
                      saveLook(workspace.id, next, 0);
                  }
              }
            : null;

    useEffect(() => {
        if (!putAway.current.sidebar) {
            localStorage.setItem("sidebar", sidebarOpen ? "open" : "closed");
        }
    }, [sidebarOpen]);

    useEffect(() => {
        const name = settings?.title ?? serverName();

        document.title = cover
            ? `${cover === "admin" ? "Admin center" : cover === "workspaces" ? "Workspaces" : cover === "texts" ? "What the model is told" : cover === "pictures" ? "Pictures" : cover === "memories" ? "Memories" : "Monitor"} · ${name}`
            : state
              ? `${state.chat.title} · ${name}`
              : name;
    }, [state?.chat.title, state === null, cover, settings?.title]);

    useEffect(() => {
        if (!notice) {
            return;
        }

        const timer = setTimeout(() => setNotice(null), 8000);

        return () => clearTimeout(timer);
    }, [notice]);

    // --- messages ---

    const models = status?.models ?? NO_MODELS;

    const messages = state?.messages;

    const path = useMemo(
        () => activePath(messages ?? [], state?.chat.active_leaf_id ?? null),
        [messages, state?.chat.active_leaf_id]
    );

    const notesAt = path.findLast((m) => m.compact)?.id;

    /** Only offered when there is something that can be shortened. */
    const compact =
        chatId && !state?.running && !state?.compacting && path.length - path.findIndex((m) => m.id === notesAt) > 3
            ? () =>
                  void attempt(api("POST", `/chats/${chatId}/compact`)).then((ok) => {
                      if (ok) {
                          setShownNotes(null);

                          if (!matchMedia("(max-width: 1100px)").matches) {
                              setView((now) => now ?? "notes");
                          }
                      }
                  })
            : undefined;

    const stopNotes = () => void attempt(api("DELETE", `/chats/${chatId}/compact`));

    const goTo = (id: string) => {
        setFollowing(false);
        setTarget(id);
    };

    // Versions depend on the shape of the tree, not on text that changes with every token.
    const shape = messages?.map((m) => m.id).join() ?? "";

    pathNow.current = path;

    const libraryStamp = useMemo(
        () =>
            `${chatId} ${path.length} ${path.reduce((n, m) => n + m.parts.filter((p) => p.type === "tool" && p.server === "library" && p.status === "done").length + (m.extras ?? []).reduce((all, e) => all + e.images.length, 0), 0)}`,
        [path, chatId]
    );

    const plan = useMemo(() => planOf(path), [path]);
    /** The chat whose plan the user is changing. */
    const [planning, setPlanning] = useState<string | null>(null);
    /** The chat whose goal the user is changing. */
    const [aiming, setAiming] = useState<string | null>(null);
    const goal = state?.chat.goal ?? null;
    /** "Fork with edits": the chat it is asked for with what was typed after the command, and the fork whose changes are looked at. */
    const [rewriting, setRewriting] = useState<{ chat: string; text: string } | null>(null);

    useEffect(() => {
        if (visible && chatId && goal && !goal.seen && ["done", "blocked", "limit"].includes(goal.state)) {
            void api("PATCH", `/chats/${chatId}/goal`, { seen: true }).then(loadChats, () => {});
        }
    }, [visible, chatId, goal?.id, goal?.state]);

    const versions = useMemo(() => versionsOf(messages ?? []), [shape]);
    const running = !!state?.running;

    // Without a chosen model this is what the server would use too: the default, the one that answered last, or the only one that is loaded.
    // What the workspace of the open chat gives its chats. The list knows of a change first, but not for everyone.
    const itsPlace = state && workspaces.find((w) => w.id === state.chat.workspace_id);
    const usual = itsPlace && atLeast(itsPlace.level, "full") ? itsPlace.defaults : state?.chat.usual;

    const wantedModel =
        (state ? state.chat.model || usual?.model : newModel || workspace?.defaults.model) ||
        settings?.default_model ||
        "";

    const loaded = models.filter((m) => m.loaded !== false);
    const lastModel = path.findLast((m) => m.model)?.model;

    const activeModel =
        models.find((m) => m.id === wantedModel) ??
        (wantedModel && (server.can("at_use") || !models.length)
            ? undefined
            : (loaded.find((m) => m.id === lastModel) ?? (loaded.length === 1 ? loaded[0] : undefined)));

    const wantedEffort =
        (state ? state.chat.overrides.reasoning_effort : newEffort) ?? settings?.reasoning_effort ?? "";

    const effort = effortOf(activeModel, wantedEffort);

    const setEffort = (level: string) =>
        chatId
            ? void attempt(api("PATCH", `/chats/${chatId}`, { overrides: { reasoning_effort: level } }))
            : setNewEffort(level);

    // Until the settings are here, only the server knows the usual model.
    const mustChoose = !!settings && !wantedModel && !activeModel && loaded.length > 1;
    const loading = !!chatId && !state;
    const noneLoaded = status?.connected && models.length > 0 && models.every((m) => m.loaded === false);

    const pathRef = useRef(path);

    pathRef.current = path;
    const messagesRef = useRef(messages);

    messagesRef.current = messages;

    const actions = useMemo<MessageActions>(
        () => ({
            history: () => pathRef.current,
            edit: (m, texts, regenerate) => attempt(api("PATCH", `/messages/${m.id}`, { texts, regenerate })),
            regenerate: (m, model) => {
                setFollowing(true);
                void attempt(api("POST", `/messages/${m.id}/regenerate`, { model }));
            },
            resume: (m) => {
                setFollowing(true);
                void attempt(api("POST", `/messages/${m.id}/continue`));
            },
            undoContinue: (m) => void attempt(api("POST", `/messages/${m.id}/undo-continue`)),
            activate: (id) => void attempt(api("POST", `/messages/${id}/activate`)),
            branch: (m) => void attempt(api<Chat>("POST", `/messages/${m.id}/branch`).then((c) => open(c.id))),
            remove: (m) => {
                const at = pathRef.current.findIndex((p) => p.id === m.id);
                const after = at < 0 ? 0 : pathRef.current.length - 1 - at;

                const { versions, all } = goesWith(messagesRef.current, m);
                const others = versions - 1;

                const what = `this message${others ? `, its ${others} other version${others > 1 ? "s" : ""}` : ""} and everything after ${others ? "them" : "it"}`;

                setConfirm({
                    title: "Delete this message?",
                    action: "Delete",
                    text: `Only this ${others ? "version of the message" : "message"} is deleted${after ? `, and the ${after === 1 ? "message after it stays" : `${after} messages after it stay`}` : ""}. This cannot be undone.`,
                    ...(after
                        ? {
                              check: {
                                  label: "Also delete everything after it",
                                  text: "This cannot be undone.",
                                  action: "Delete everything…",
                                  warning: `This deletes ${what}, in every version.`,
                                  sure: {
                                      title: `Really delete ${all} messages?`,
                                      text: `You are about to delete ${what}: ${all} messages with all versions. They are gone for good.`,
                                      action: `Yes, delete ${all} messages`
                                  }
                              }
                          }
                        : {}),
                    run: (below) => void attempt(api("DELETE", `/messages/${m.id}${below ? "?below=1" : ""}`))
                });
            },
            setEditing,
            decide: (chat, call_id, answer) =>
                attempt(
                    answer === "recommend"
                        ? api("POST", `/chats/${chat}/recommend`, { call_id })
                        : api("POST", `/chats/${chat}/approve`, { call_id, ...answer })
                ),
            send: (text, context, about) => sendRef.current(text, [], context, false, about),
            goToCard: (about) => {
                setFollowing(false);
                goToCard(about, () => void openHitRef.current(about.message));
            },
            openPanel: (block) => {
                if (block) {
                    setPanel(block);
                }

                setView((now) => (block ? "visual" : now === "visual" ? null : now));
            },
            asGoal: (m) => composerText(`/goal ${plainText(m).trim()}`),
            pin: (m) => void attempt(api("PUT", `/messages/${m.id}/pin`, { pinned: !m.pinned })),
            summarise: (id, part) => attempt(api("POST", `/messages/${id}/summarise`, { part })),
            plugin: (id, body) =>
                attempt(
                    api<{ extra: string; tag: string; attach: boolean | "reference" }>(
                        "POST",
                        `/messages/${id}/plugin`,
                        body
                    ).then((begun) => {
                        if (begun.attach) {
                            bringPicture({
                                message: id,
                                extra: begun.extra,
                                tag: begun.tag,
                                as: begun.attach === "reference" ? "reference" : "image"
                            });
                        }
                    })
                ),
            share: (id, extra, shared) => void attempt(api("PATCH", `/messages/${id}/extras/${extra}`, { shared })),
            compose: composerText,
            openLink: (url) => {
                const address = webAddress(url);

                if (!address) {
                    return setNotice(`${NOT_OPENED.slice(0, -1)}: ${url || "(empty)"}`);
                }

                setConfirm(askToOpen(address));
            },
            notify: setNotice
        }),
        [attempt, open]
    );

    /** A chat as the page has it now, for its first message. */
    const begin = () =>
        api<Chat>("POST", "/chats", {
            ...(newModel ? { model: newModel } : {}),
            ...(temporary ? { temporary } : {}),
            ...(workspace ? { workspace_id: workspace.id } : {}),
            ...newPlace,
            ...(me.computer ? { access: newAccess } : {}),
            ...(me.computer && newServers ? { servers: newServers } : {}),
            overrides: {
                ...(newApproval ? { approval: newApproval } : {}),
                ...(newEffort === null ? {} : { reasoning_effort: newEffort }),
                ...(me.computer && Object.keys(newPolicy).length ? { tool_policy: newPolicy } : {})
            }
        });

    /** The tools of a chat that has not begun. They go along with its first message. */
    const chooseTools = ({ servers, overrides }: Partial<Chat>) => {
        if (servers !== undefined) {
            setNewServers(servers);
        }

        for (const [server, tools] of Object.entries(overrides?.tool_policy ?? {})) {
            setNewPolicy((all) => ({
                ...all,
                [server]: Object.fromEntries(Object.entries({ ...all[server], ...tools }).filter(([, how]) => how))
            }));
        }
    };

    /** Makes the chat before its first message, so that all its settings can be changed. */
    const setUp = async () => {
        try {
            const { id } = await begin();

            moveDraft(guard, id, !temporary);
            open(id);
        } catch (error) {
            fail(error);
        }
    };

    const setGoal = async (text: string) => {
        if (mustChoose) {
            setAskModel((n) => n + 1);
            return fail(new Error("Several models are loaded. Choose the one that should answer."));
        }

        try {
            const id = chatId ?? (await begin()).id;

            await api("PUT", `/chats/${id}/goal`, { text });

            if (!chatId) {
                open(id);
            }

            setFollowing(true);
            return true;
        } catch (error) {
            return fail(error);
        }
    };

    const send = async (
        text: string,
        attachments: (Attachment | MadePart | MarkPart)[],
        context?: string,
        queue = false,
        about?: ContextPart["about"],
        command?: { plugin: string; command: string }
    ) => {
        if (mustChoose && !command) {
            setAskModel((n) => n + 1);
            return fail(new Error("Several models are loaded. Choose the one that should answer."));
        }

        setFollowing(true);
        setMark(null);

        try {
            let id = chatId;

            if (!id) {
                id = (await begin()).id;
            }

            await api("POST", `/chats/${id}/send`, {
                text,
                context,
                about,
                attachments,
                queue,
                ...(command ? { command } : {})
            });

            if (!chatId) {
                open(id);
            }

            return true;
        } catch (error) {
            return fail(error);
        }
    };

    const sendRef = useRef(send);

    sendRef.current = send;

    const stop = useCallback(() => {
        if (chatId) {
            void attempt(api("POST", `/chats/${chatId}/stop`));
        }
    }, [chatId, attempt]);

    /** The folder or mount that the list of chats shows as its top level, if this workspace has it. */
    const [insideId, setInsideId] = useState(() => localStorage.getItem("inside") ?? "");

    const goInto = useCallback((id: string) => {
        setInsideId(id);
        localStorage.setItem("inside", id);
    }, []);

    const rootPlace = useMemo<Where | null>(() => {
        const folder = workspace?.folders.find((f) => f.id === insideId);

        return folder
            ? { mount_id: folder.mount_id, folder_id: folder.id }
            : workspace?.mounts.some((m) => m.id === insideId)
              ? { mount_id: insideId, folder_id: null }
              : null;
    }, [workspace, insideId]);

    const insideNow = rootPlace ? insideId : "";

    // The page of a new chat that is open already goes there too.
    useEffect(() => {
        if (!chatId) {
            setNewPlace(rootPlace);
        }
    }, [insideNow]);

    /** A chat that lies elsewhere leads out of it, once when it is opened. */
    const cameTo = useRef<string | null>(null);

    useEffect(() => {
        let chat = chats.find((c) => c.id === chatId);

        if (!chatId || !chat || !workspace || cameTo.current === chatId) {
            cameTo.current = chatId && cameTo.current;
            return;
        }

        cameTo.current = chatId;

        while (chat?.parent_id) {
            const mother: string = chat.parent_id;

            chat = chats.find((c) => c.id === mother);
        }

        if (insideNow && chat?.workspace_id === workspace.id && !isUnder(workspace, chat, insideNow)) {
            goInto("");
        }
    }, [chatId, chats, workspace, insideNow, goInto]);

    const newChat = useCallback(() => {
        open(null);
        setNewPlace(rootPlace);
        requestAnimationFrame(() => document.getElementById("composer")?.focus());
    }, [open, rootPlace]);

    /** Own words for what plugins and servers tell the model: the page for them, and those whose original has changed. */
    const [newTexts, setNewTexts] = useState<ChangedTexts[]>([]);

    const showTexts = useCallback((wanted: Wanted) => {
        setOwnTexts(wanted);
        setAllSettings(null);
        location.hash = `/texts/${encodeURIComponent(wanted.source)}`;
        setCover("texts");

        if (narrow()) {
            setSidebarOpen(false);
            setView(null);
        }
    }, []);

    useEffect(() => onOwnTexts(showTexts), []);

    const lookAtTexts = useCallback(() => {
        if (me.admin) {
            api<{ changed: ChangedTexts[] }>("GET", "/texts").then(
                (r) => setNewTexts(r.changed),
                () => {}
            );
        }
    }, [me.admin]);

    useEffect(() => {
        lookAtTexts();

        const timer = setInterval(lookAtTexts, 10 * 60_000);
        const early = setTimeout(lookAtTexts, 20_000); // Servers say their texts once they have started.

        return () => {
            clearInterval(timer);
            clearTimeout(early);
        };
    }, [lookAtTexts]);

    const mergeInChat = (request: string) => {
        setAllSettings(null);
        newChat();

        setTimeout(() => {
            const box = document.getElementById("composer") as HTMLTextAreaElement | null;

            if (!box) {
                return;
            }

            box.focus();
            box.setSelectionRange(box.value.length, box.value.length);
            const put = box.value.trim() ? `\n\n${request}` : request;

            if (!document.execCommand("insertText", false, put)) {
                box.setRangeText(put);
                box.dispatchEvent(new Event("input", { bubbles: true }));
            }

            box.scrollTop = 0;
        }, 150);
    };

    const newTemporary = useCallback(() => {
        newChat();
        setTemporary(true);
    }, [newChat]);

    const keepChat = (id: string) => attempt(api("POST", `/chats/${id}/keep`).then(loadChats));

    // --- questions on the side ---

    const forgetAside = (chat: string) => {
        setAsides(({ [chat]: _, ...rest }) => rest);
        setView((now) => (now === "aside" ? null : now));
    };

    const askAside = (question: string, files: Attachment[] = []) => {
        const chat = chatId!;
        const before = asides[chat];

        void attempt(
            api<Chat>("POST", `/chats/${chat}/aside`, { text: question, attachments: files }).then((made) => {
                setAsides((old) => ({ ...old, [chat]: made.id }));
                setView("aside");

                if (before) {
                    void api("DELETE", `/chats/${before}`).catch(() => {});
                } // One at a time. The older one can be gone already.
            })
        );
    };

    const endAside = (keep: boolean) => {
        const chat = chatId!;
        const id = asides[chat];

        void attempt(
            api(keep ? "POST" : "DELETE", `/chats/${id}${keep ? "/keep" : ""}`).then(() => {
                forgetAside(chat);

                if (keep) {
                    open(id);
                    loadChats();
                }
            })
        );
    };

    // --- size, search and files ---

    const model = state?.chat.model ?? "";

    useEffect(() => {
        if (!chatId || running) {
            return;
        }

        let current = true;

        api<ChatSize>("GET", `/chats/${chatId}/size`).then(
            (s) => {
                if (current) {
                    setSize(s);
                }
            },
            () => {}
        );

        return () => {
            current = false;
        };
    }, [chatId, running, path, state?.chat, settings, model, plugins]);

    useEffect(() => setSize(null), [chatId]);
    const live = running ? path.at(-1)?.size : undefined;
    const sizeNow = useMemo(() => (chatId ? (live ? liveSize(size, live) : size) : null), [chatId, size, live]);
    // The buttons on code blocks follow the settings of the chat.
    const ownPlugins = JSON.stringify([state?.chat.overrides.plugins, usual?.plugins]);

    useEffect(() => {
        if (!chatId) {
            return setChatPlugins(null);
        }

        let current = true;

        api<PluginList>("GET", `/plugins?chat=${chatId}`).then(
            (list) => {
                if (current) {
                    setChatPlugins(list);
                }
            },
            () => {}
        );

        return () => {
            current = false;
        };
    }, [chatId, plugins, ownPlugins]);

    useEffect(() => {
        if (!found) {
            return;
        }

        const timer = setTimeout(() => setFound(null), 2500);

        return () => clearTimeout(timer);
    }, [found]);

    const openHit = async (chat: string, message?: string) => {
        // The match can be in a version that is not in view.
        if (message && !(await attempt(api("POST", `/messages/${message}/activate`)))) {
            return;
        }

        if (chat !== chatId || cover) {
            open(chat);
        }

        if (message) {
            setFollowing(false);
        }

        setTarget(message ?? null);
    };

    const madeAll = useMemo(() => {
        rememberTitles(messages ?? []);
        return madeIn(messages ?? []);
    }, [messages]);

    const shelf = workspace?.owner === null && !workspace.locked ? workspace.id : null;

    useEffect(() => {
        void loadNames(shelf);
    }, [shelf, libraryStamp]);

    const madeHere = useMemo(
        () => ({
            all: madeAll,
            go: (m: { message: string; label: string }) => {
                setFollowing(false);
                goToCard({ message: m.message, title: m.label, text: "" }, () => void openHitRef.current(m.message));
            }
        }),
        [madeAll]
    );

    /** To a message of this chat, also one in a version that is not in view. */
    // A new tab that was opened at a message.
    useEffect(() => {
        const at = messageInUrl();

        if (at) {
            history.replaceState(null, "", `#/chat/${at[1]}`);
            void openHit(at[1], at[2]);
        }

        return watchNewTabs();
    }, []);

    const openHitRef = useRef<(id: string) => unknown>(() => {});

    openHitRef.current = (id) => (path.some((m) => m.id === id) ? goTo(id) : openHit(chatId!, id));

    useEffect(() => {
        const el = target && document.querySelector(`[data-message-id="${target}"]`);

        if (!el) {
            return;
        }

        setFollowing(false);
        el.scrollIntoView({ block: "start" });
        setTarget(null);
        setFound(target);
    }, [target, path]);

    /** Everything that is dropped together is asked about together. */
    const [importing, setImporting] = useState<ChatFile[]>([]);

    const importChat = (source: string | File) =>
        void readChatFile(source).then((file) => setImporting((old) => [...old, file]), fail);

    const runImport = async (file: Ready, postProcess: boolean) => {
        const chat = await sendChat<Chat>(file);

        open(chat.id);

        if (postProcess) {
            void attempt(api("POST", `/chats/${chat.id}/post-process`));
        }
    };

    const [exporting, setExporting] = useState<{ id: string; name: string } | null>(null);

    const exportChat = (id: string, kind: string) => {
        if (kind === "json") {
            return setExporting({ id, name: chats.find((c) => c.id === id)?.title ?? state?.chat.title ?? "Chat" });
        }

        const link = document.createElement("a");

        link.href = `/api/chats/${id}/export.${kind}`;
        link.download = "";
        link.click();
    };

    const panelMessage = panel ? path.find((m) => m.id === panel.message) : undefined;
    const anyBlock = panel && findBlock(panelMessage, panel.id) ? panel : null;

    const panelBlock = view === "visual" ? anyBlock : null;
    const shownView = view === "visual" || (view === "rewrite" && !state?.chat.rewrite) ? null : view;

    /** Where the settings are open, for the way between window and sidebar. */
    const place = useRef<Place>({ start: null, scope: "general" });

    const onPlace = useCallback((next: Place) => {
        place.current = next;
    }, []);

    const docked = view === "settings" && !cover;

    const openSettings = (start: string | null = null, scope: Place["scope"] = "general") => {
        if (view === "settings") {
            setView(null);
        }

        setAllSettings({ start, scope });
    };

    // The answer to a question can change settings of a plugin, see `lasting` in server/plugins.py.
    const settingsShown = !!allSettings || docked;

    // After it was away, it can have come back as another version.
    const [newer, setNewer] = useState(false);
    const away = useRef(false);

    useEffect(() => {
        if (!online) {
            away.current = true;
        } else if (away.current) {
            away.current = false;
            void outdated().then(setNewer);
        }
    }, [online]);

    useEffect(() => {
        const again = () => {
            api<PluginList>("GET", "/plugins").then(setPlugins, () => {});

            if (chatId) {
                api<PluginList>("GET", `/plugins?chat=${chatId}`).then(setChatPlugins, () => {});
            }
        };

        window.addEventListener("plugins-changed", again); // See `save` in pluginUi.ts, which is only loaded with a visual reply.
        return () => window.removeEventListener("plugins-changed", again);
    }, [chatId]);

    useEffect(() => {
        if (settingsShown) {
            api<PluginList>("GET", "/plugins").then(setPlugins, () => {});
        }
    }, [settingsShown]);

    // The image rule is part of the page's security policy, so a change needs a fresh page once the settings are closed.
    const remoteImages = useRef<boolean | null>(null);

    useEffect(() => {
        if (!settings) {
            return;
        }

        remoteImages.current ??= settings.load_remote_images;

        if (!allSettings && !docked && settings.load_remote_images !== remoteImages.current) {
            location.reload();
        }
    }, [settings, allSettings, docked]);

    const home =
        state &&
        inherited(
            workspaces.find((w) => w.id === state.chat.workspace_id),
            state.chat,
            "system_prompt"
        );

    const usualModel = usual?.model ? { value: usual.model, from: itsPlace?.name ?? "its workspace" } : null;
    const pluginsThere = useMemo(() => usualPlugins(plugins, usual), [plugins, usual]);

    const allProps = settings && {
        usualModel,
        usual: pluginsThere,
        settings,
        models,
        look,
        onLook: changeLook,
        plugins,
        onPlugins: setPlugins,
        chatPlugins,
        onChatPlugins: setChatPlugins,
        chat: state?.chat ?? null,
        home,
        onMove: onPlace,
        onSaveChat: async (changes: Partial<Chat>) => {
            await api("PATCH", `/chats/${state!.chat.id}`, changes);
        },
        onSave: async (changes: Changes) => {
            setSettings(await api<Settings>("PATCH", "/settings", changes));
            loadStatus();
        }
    };

    const rename = (chat: Chat, title: string) =>
        void attempt(api("PATCH", `/chats/${chat.id}`, { title }).then(loadChats));

    const inside = mark && "inside" in mark ? mark : null;

    // --- scrolling: follow new text only while the reader is at the end ---

    useLayoutEffect(() => {
        const el = scroller.current;

        if (!el) {
            return;
        }

        if (following && (!followed.current || end.el !== el)) {
            toEnd(el, end);
        } // Asked for, or a chat that comes into view.
        else if (following) {
            stayAtEnd(el, end);
        } else {
            end.on = false;
        }

        followed.current = following;
    }, [path, following, cover]);

    // Coming back to a chat, the line goes where the reader stopped. After that, all they have in view counts as read.
    const reading = useRef<string | null>(null);

    useLayoutEffect(() => {
        const id = visible && !cover ? (state?.chat.id ?? null) : null;

        if (id && id !== reading.current) {
            const seen = readSeen(id);

            // Someone who only looked elsewhere for a moment knows where they were.
            setMark(seen?.at && Date.now() - seen.at < AWAY ? null : markFor(path, seen));
            setSeenAt(seen?.at);
        }

        reading.current = id;

        if (id) {
            saveSeen(id, following ? seenIn(path) : null);
        }
    }, [visible, cover, state?.chat.id, path, following]);

    // Notes the time for as long as the chat is in view, and once more when it goes out of view.
    const inView = visible && !cover ? state?.chat.id : undefined;

    useEffect(() => {
        if (!inView) {
            return;
        }

        const note = () => saveSeen(inView);
        const timer = setInterval(note, 20_000);

        window.addEventListener("pagehide", note);

        return () => {
            clearInterval(timer);
            window.removeEventListener("pagehide", note);
            note();
        };
    }, [inView]);

    // Read to the end, the line has done its work: it goes a while later, as long as the chat stays in view.
    useEffect(() => {
        if (!mark || !inView || !following) {
            return;
        }

        const timers = [
            setTimeout(() => setLineLeaving(true), LINE_STAYS),
            setTimeout(() => setMark(null), LINE_STAYS + 400)
        ];

        return () => {
            timers.forEach(clearTimeout);
            setLineLeaving(false);
        };
    }, [mark, inView, following]);

    useLayoutEffect(() => {
        const el = scroller.current;
        const line = mark && el?.querySelector(".new-line");

        if (!el || !line) {
            return;
        }

        // Start at the line when there is more below it than fits.
        const above = line.getBoundingClientRect().top - el.getBoundingClientRect().top;

        if (above < 0) {
            setFollowing(false);
            el.scrollTop += above - 24;
        }
    }, [mark]);

    const onScroll = () => {
        const el = scroller.current!;

        setFollowing(lookAt(el, end));
    };

    const openPalette = (start: string) => {
        const field = document.activeElement;

        const marked =
            field instanceof HTMLTextAreaElement
                ? field.value.slice(field.selectionStart, field.selectionEnd)
                : (getSelection()?.toString() ?? "");

        setPalette({ start, marked: marked.trim().slice(0, 4000) });
    };

    useEffect(() => {
        if (workspace) {
            workspaceUsed(workspace.id);
        }
    }, [workspace?.id]);

    const goToWorkspace = (id: string) => {
        if (id === workspace?.id && cover) {
            open(null);
        } else {
            chooseWorkspace(id);
        }
    };

    const chooseWorkspace = (id: string) => {
        if (id !== workspace?.id) {
            waiting.current = null;
            open(null);
            setWorkspaceId(id);
        }
    };

    /** As in the menu: first those of this user. Alt and a number goes there. */
    const inOrder = [...workspaces.filter((w) => !w.owner), ...workspaces.filter((w) => w.owner)];

    // --- keyboard ---

    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            const commands =
                e.key === "F1" || (e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey && e.code === "Space"); // Not Ctrl+Shift+P, which browsers take for a private window.

            if (commands || ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "p")) {
                e.preventDefault(); // Not the print window.
                const start = commands ? ">" : "";

                if (palette) {
                    setPalette(palette.start === start ? null : { ...palette, start });
                } else if (!document.querySelector("dialog[open]:not(.settings-dialog)")) {
                    openPalette(start);
                }

                return;
            }

            if (e.altKey && !e.ctrlKey && !e.metaKey && e.key.toLowerCase() === "l" && !me.looking) {
                e.preventDefault();
                return void lockAll().catch(fail);
            }

            if (document.querySelector("dialog[open]")) {
                return;
            }

            if (e.key === "Escape" && running && !cover) {
                return stop();
            }

            if (!e.altKey || e.ctrlKey || e.metaKey) {
                return;
            }

            const last = cover ? undefined : path.at(-1);

            if (e.key.toLowerCase() === "n") {
                newChat();
            } else if (e.key.toLowerCase() === "r" && last && !running) {
                actions.regenerate(last);
            } else if (/^Digit[1-9]$/.test(e.code) && inOrder[+e.code[5] - 1]) {
                chooseWorkspace(inOrder[+e.code[5] - 1].id);
            } else if (e.key === "ArrowUp" && !running) {
                setEditing(path.findLast((m) => m.role === "user")?.id ?? null);
            } else {
                return;
            }

            e.preventDefault();
        };

        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [running, path, actions, stop, newChat, cover, palette, workspaces, workspaceId]);

    const placed = (method: string, path: string, body?: unknown) =>
        api<{ workspaces: Workspace[]; id?: string }>(method, path, body).then((r) => {
            setWorkspaces(r.workspaces);
            return r.id;
        });

    /** Another mount means other rights, so that is said. */
    const arrived = (from: string | null, to: string | null | undefined) => {
        const mounts = workspaces.flatMap((w) => w.mounts);
        const there = mounts.find((m) => m.id === to);
        const left = mounts.find((m) => m.id === from);

        if (there && to !== from) {
            setNotice(`Moved to ${there.name}. What it may do there: ${accessName(there.access)}`);
        } else if (left && !to) {
            setNotice(`Moved out of ${left.name}. It has no access there any more.`);
        }
    };

    const moveChat = (c: Chat, where: Where) =>
        void attempt(
            api("PATCH", `/chats/${c.id}`, where).then(() => {
                loadChats();
                arrived(c.mount_id, where.mount_id);
            })
        );

    const moveFolder = (f: ChatFolder, where: Where) =>
        void attempt(
            placed("PATCH", `/folders/${f.id}`, {
                mount_id: where.mount_id ?? null,
                parent_id: where.folder_id ?? null
            }).then(() => {
                loadChats();
                arrived(f.mount_id, where.mount_id);
            })
        );

    /** What this user may do here: with the open chat, or in the place where a new one would go. */
    const levelHere = chatId
        ? chats.find((c) => c.id === chatId)?.level
        : newPlace?.folder_id
          ? workspace?.folders.find((f) => f.id === newPlace.folder_id)?.level
          : workspace?.level;

    const mayWrite = atLeast(levelHere, chatId ? "interact" : "full");
    const mayChange = atLeast(levelHere, "full");

    const dropStepNotes =
        mayChange && !running
            ? (call: string) => {
                  const m = path.find((m) => m.parts.some((p) => p.type === "tool" && p.call_id === call));

                  void attempt(api("DELETE", `/messages/${m!.id}/compact?call=${encodeURIComponent(call)}`));
              }
            : null;

    const approval = (state ? state.chat.overrides.approval : newApproval) ?? settings?.approval;

    const planWaits =
        !!state &&
        mayChange &&
        me.computer &&
        !running &&
        awaitsPlan(state.chat, path[path.length - 1], settings?.approval);

    const setApproval = (next: Approval) => {
        if (state) {
            void attempt(api("PATCH", `/chats/${state.chat.id}`, { overrides: { approval: next } }));
        } else {
            setNewApproval(next);
        }

        setNotice(
            {
                ask: "Tool calls in this chat ask you first again",
                auto: "Tool calls in this chat are now approved automatically",
                plan: "Nothing is changed in this chat until you accept a plan"
            }[next]
        );
    };

    const acceptPlan = (then: "ask" | "auto") =>
        void attempt(api("POST", `/chats/${state!.chat.id}/accept`, { approval: then }));

    const propertiesOf =
        placing && typeof placing === "object" && "properties" in placing
            ? chats.find((c) => c.id === placing.properties)
            : undefined;

    const homeOf = workspaces.find((w) => w.id === propertiesOf?.workspace_id);

    const attachLimit = state?.chat.overrides.attach_limit ?? settings?.attach_limit ?? 60_000;
    const contextLength = size?.context_length ?? activeModel?.context_length;

    const wholeFiles = useMemo(
        () => ({
            limit: attachLimit,
            length: contextLength,
            change: mayWrite
                ? (message: string, file: string, flags: WholeFlags) =>
                      void attempt(api("PUT", `/messages/${message}/whole`, { file, ...flags }))
                : undefined
        }),
        [attachLimit, contextLength, mayWrite, attempt]
    );

    const [changing, setChanging] = useState<{ tag: string; message: string } | null>(null);
    const stopChanging = useCallback(() => setChanging(null), []);

    useEffect(stopChanging, [chatId]);
    const editor = mayWrite ? editorOf((chatPlugins ?? plugins)?.plugins ?? NO_PLUGINS)?.ui?.picture : null;

    const edits = useMemo(
        () =>
            editor && {
                label: editor.label,
                hint: editor.hint,
                edit: (tag: string) => {
                    const from = findMade(madeAll, tag)?.message;
                    const at = path.findIndex((m) => m.id === from);
                    const done = (m: Message) => m.role === "assistant" && m.status !== "streaming";

                    // It is kept with a reply. Of a picture the user attached that is the next one, or else the last.
                    const home =
                        messages?.find((m) => m.id === from && done(m)) ??
                        path.slice(Math.max(0, at)).find(done) ??
                        path.findLast(done);

                    if (home) {
                        setChanging({ tag, message: home.id });
                    } else {
                        setNotice("You can edit it here once the model has replied.");
                    }
                }
            },
        [editor, madeAll, messages, path]
    );

    /** What a plugin offers for the pictures it made. */
    const pictureTools = useCallback(
        (p: OfPicture): PictureTool[] => {
            const plugin =
                mayWrite && p.plugin && p.status === "done" && !p.partial
                    ? (chatPlugins ?? plugins)?.plugins.find((one) => one.id === p.plugin && one.ready)
                    : undefined;

            return (plugin?.ui?.pictures ?? [])
                .filter((t) => !t.unless?.some((fact) => fact in (p.data ?? {})))
                .map((t) => ({
                    id: t.id,
                    label: t.label,
                    hint: t.hint,
                    icon: (t.icon ?? "plugin") as IconName,
                    run: () =>
                        void (t.command
                            ? sendRef.current(
                                  `/${plugin!.id}:${t.command} #${p.tag}`,
                                  [],
                                  undefined,
                                  false,
                                  undefined,
                                  { plugin: plugin!.id, command: t.command }
                              )
                            : attempt(
                                  api("POST", `/messages/${p.message}/plugin`, {
                                      plugin: plugin!.id,
                                      action: t.action,
                                      of: p.extra,
                                      number: Number(p.tag.match(/\.(\d+)$/)?.[1] ?? 1)
                                  })
                              ))
                }));
        },
        [mayWrite, chatPlugins, plugins, attempt]
    );

    // One that belongs to another chat: that one is opened first.
    const [toEdit, setToEdit] = useState<{ chat: string; url: string } | null>(null);

    useEffect(() => {
        if (!toEdit || state?.chat.id !== toEdit.chat || chatId !== toEdit.chat) {
            return;
        }

        setToEdit(null);
        const found = byUrl(madeAll, toEdit.url);

        if (found && edits) {
            edits.edit(found.tag);
        } else {
            setNotice(
                found
                    ? "You cannot change pictures in this chat."
                    : "This picture is not in its chat any more. Attach it to a message and say what to change."
            );
        }
    }, [toEdit, state, chatId, madeAll, edits]);

    /** Without a chat it goes along with the message being written, and the model starts the edit. */
    const editIn = !editorOf((chatPlugins ?? plugins)?.plugins ?? NO_PLUGINS)
        ? undefined
        : (chat: string | null, url: string, message?: string) => {
              if (narrow()) {
                  setView(null);
              }

              if (!chat) {
                  const box = document.getElementById("composer") as HTMLTextAreaElement | null;

                  if (box && !box.value.trim()) {
                      composerText("Edit this picture: ");
                  }

                  return;
              }

              setToEdit({ chat, url });

              if (chat !== chatId || cover) {
                  void openHit(chat, message);
              }
          };

    const changed = changing && messages?.find((m) => m.id === changing.message);

    const places = {
        share: (share: "workspace" | "folder" | "chat", id: string, name: string) => setPlacing({ share, id, name }),
        lock: () =>
            void attempt(
                api("POST", `/workspaces/${workspace!.id}/lock`).then(() => {
                    open(null);
                    loadWorkspaces();
                    loadChats();
                })
            ),
        choose: goToWorkspace,
        home: () => showPage("workspaces"),
        move: moveChat,
        unmountChat: (c: Chat) => moveChat(c, { workspace_id: c.workspace_id, mount_id: null, folder_id: null }),
        moveTo: (c: Chat) => setPlacing({ what: c, move: (where) => moveChat(c, where) }),
        moveFolder,
        moveFolderTo: (f: ChatFolder) =>
            setPlacing({
                what: {
                    title: f.name,
                    workspace_id: workspace!.id,
                    mount_id: f.mount_id,
                    folder_id: f.parent_id,
                    folder: f.id
                },
                move: (where) => moveFolder(f, where)
            }),
        settings: () => setPlacing("settings"),
        properties: (id: string) => setPlacing({ properties: id }),
        memories: (at?: MemoryPlace) => showMemories(at),
        mount: () => setPlacing("mount"),
        explore: (m: Mount) => void attempt(api("POST", `/mounts/${m.id}/open`)),
        copyPath: (m: Mount) =>
            void copyText(m.path).then(
                () => setNotice("Copied"),
                () => setNotice(m.path)
            ),
        renameMount: (m: Mount) =>
            setPlacing({
                title: "Rename the mount",
                start: m.name,
                action: "Rename",
                save: (name) => void attempt(placed("PATCH", `/mounts/${m.id}`, { name }))
            }),
        unmount: (m: Mount) =>
            setConfirm({
                title: `Take ${m.name} out?`,
                action: "Take out",
                text: `The chats sorted under it move to the other chats, and what is remembered for it to the workspace${keepsApart(m) ? ", where all chats get it" : ""}. Nothing in the folder itself changes.`,
                run: () => void attempt(placed("DELETE", `/mounts/${m.id}`).then(loadChats))
            }),
        make: () =>
            setPlacing({
                title: "New workspace",
                action: "Create",
                save: (name) =>
                    void attempt(
                        placed("POST", "/workspaces", { name }).then((id) => {
                            chooseWorkspace(id!);
                            setPlacing("settings");
                        })
                    )
            }),
        newChat: (where: Where) => {
            if (narrow()) {
                setSidebarOpen(false);
            }

            newChat();
            setNewPlace(where);
        },
        addFolder: (where: Where) =>
            setPlacing({
                title: "New folder",
                action: "Create",
                save: (name) =>
                    void attempt(
                        placed("POST", `/workspaces/${workspace!.id}/folders`, {
                            name,
                            mount_id: where.mount_id,
                            parent_id: where.folder_id
                        })
                    )
            }),
        rename: (f: Workspace["folders"][number]) =>
            setPlacing({
                title: "Rename the folder",
                start: f.name,
                action: "Rename",
                save: (name) => void attempt(placed("PATCH", `/folders/${f.id}`, { name }))
            }),
        remove: (f: ChatFolder) => {
            const inside = new Set([f.id]);

            for (const _ of workspace!.folders) {
                for (const g of workspace!.folders) {
                    if (g.parent_id && inside.has(g.parent_id)) {
                        inside.add(g.id);
                    }
                }
            }

            const count = chats.filter((c) => !c.parent_id && c.folder_id && inside.has(c.folder_id)).length;

            setConfirm({
                title: `Remove ${f.name}?`,
                action: "Remove",
                text: `What is in it moves one level up${count ? ", unless you delete it too" : ""}.${keepsApart(f) ? " So does what is remembered for it, and all chats there get it." : ""}`,
                check: count
                    ? {
                          label: count === 1 ? "Also delete the chat in it" : `Also delete the ${count} chats in it`,
                          hint: `${inside.size > 1 ? "Also those in the folders inside, which go too. " : ""}${settings?.delete_unused_files ? "Files that nothing else uses are deleted as well. " : ""}This cannot be undone.`
                      }
                    : undefined,
                run: (all) => void attempt(placed("DELETE", `/folders/${f.id}`, { chats: all }).then(loadChats))
            });
        }
    };

    const nowAt = placeName(workspace, state ? state.chat : newPlace);
    const removeChat = (c: Chat) => setDeleting(c);

    const deleteChat = (c: Chat, files: boolean) => {
        if (c.id === chatId) {
            open(null);
        } // First, so that nothing asks for a chat that is gone.

        void attempt(api("DELETE", `/chats/${c.id}`, { files }).then(loadChats));
    };

    const showPage = (page: "monitor" | "admin" | "workspaces" | "pictures" | "memories") => {
        setAllSettings(null);
        location.hash = `/${page}`;
        setCover(page);

        if (narrow()) {
            setSidebarOpen(false);
        }
    };

    const toggleMonitor = () => {
        if (cover === "monitor") {
            open(chatId);
        } else {
            showPage("monitor");
        }
    };

    const openAdmin = () => showPage("admin");

    /** Without a place it opens with the whole workspace. */
    const showMemories = (at?: MemoryPlace) => {
        setMemoriesAt(at ?? null);

        if (narrow()) {
            setView(null);
        }

        showPage("memories");
    };

    const allPictures = (of?: Of) => {
        if (of) {
            openWith(of);
        }

        if (narrow()) {
            setView(null);
        }

        showPage("pictures");
    };

    /** The message box is only there with its chat. */
    const backToChat = () => {
        if (cover) {
            flushSync(() => open(chatId));
        }
    };

    const pictureActs: Acts = {
        chat: (id, message) => void openHit(id, message),
        library: (id) => {
            if (cover) {
                open(chatId);
            }

            openInLibrary(id);
        },
        edit: editIn,
        remove: (i) =>
            i.message
                ? api("DELETE", `/messages/${i.message}/extras/${i.extra}/pictures/${i.url.split("/").pop()}`)
                : api("POST", `/library/remove?workspace=${workspace?.id}`, { ids: [i.item] })
    };

    const sizeMenu: MenuItem[] = [
        { heading: "Text box size" },
        ...["chat", ...Object.keys(WIDTHS)].map((id) => ({
            label: COMPOSER_WIDTHS[id],
            checked: look.composerWidth === id,
            onSelect: () => changeLook({ ...look, composerWidth: id })
        })),
        { heading: "Text box style" },
        ...(Object.keys(COMPOSERS) as Appearance["composer"][]).map((id) => ({
            label: COMPOSERS[id],
            checked: look.composer === id,
            onSelect: () => changeLook({ ...look, composer: id })
        })),
        { heading: "Chat size" },
        ...Object.entries(WIDTHS).map(([id, name]) => ({
            label: name,
            checked: String(look.width) === id,
            onSelect: () => changeLook({ ...look, width: Number(id) })
        }))
    ];

    /** Like the button in About. The page loads anew by itself when the server is back, see restarts.ts. With a version, that one is put in place meanwhile. */
    const askRestart = (version = "") => {
        const restart = async (force: boolean, wait = false) => {
            if (version) {
                setNotice(`Fetching CalHarness ${version}…`);
            }

            const { lost, waiting } = await api<{ lost?: Lost; waiting?: number }>(
                "POST",
                version ? "/updates" : "/restart",
                { force, wait, ...(version ? { version } : {}) }
            );

            if (waiting) {
                return setNotice(`CalHarness ${version ? "updates" : "restarts"} when the last picture is finished`);
            }

            if (lost) {
                setNotice(null);

                setConfirm({
                    title: version ? "Update now anyway?" : "Restart anyway?",
                    text: `This cuts off or ends: ${lostWords(lost)}.`,
                    action: version ? "Update anyway" : "Restart anyway",
                    enter: true,
                    ...(lost.jobs
                        ? {
                              check: {
                                  label: "Wait for the pictures first",
                                  hint: "Otherwise you are asked after the restart whether they are to be made again.",
                                  action: version ? "Update after that" : "Restart after that"
                              }
                          }
                        : {}),
                    run: (wait) => void attempt(restart(true, wait))
                });
            } else {
                setNotice(`CalHarness is ${version ? "updating" : "restarting"}. The page comes back by itself.`);
            }
        };

        setConfirm({
            title: version ? `Update to CalHarness ${version}?` : "Restart CalHarness?",
            text: version
                ? "It is fetched from GitHub and CalHarness restarts, for everyone who uses it. Chats, settings and your own plugins stay. If the new version does not start, the one you have comes back."
                : "It starts again with the files as they are now. The page comes back by itself.",
            action: version ? "Update" : "Restart",
            safe: true,
            enter: true,
            run: () => void attempt(restart(false))
        });
    };

    useWantedUpdate(askRestart);

    /** What the command palette offers beside tools, settings and chats. */
    /** `slash` is for what acts on this chat or on what is being written. What belongs to the app (its look, its windows, workspaces, users) is only in the palette. */
    const commands = (): Command[] => {
        const chat = state?.chat;
        const last = path.at(-1);

        /** The settings window would cover what these show. */
        const bare = (work: () => void) => () => {
            setAllSettings(null);
            work();
        };

        const inChat = (work: () => void) =>
            bare(() => {
                if (cover) {
                    open(chatId);
                }

                work();
            });

        const show = (id: View) => inChat(() => setView(id));
        const put = (changes: Partial<Appearance>) => changeLook({ ...look, ...changes });

        const togglePlugin = (p: Plugin) =>
            void api<PluginList>("PATCH", `/plugins/${p.id}`, { enabled: !p.enabled }).then(setPlugins, fail);

        const below = !chat
            ? "Open a chat first"
            : running
              ? "Wait for the reply"
              : last?.role !== "assistant"
                ? "Needs a reply to go below"
                : undefined;

        const group = "Actions";

        return [
            {
                id: "new",
                slash: ["new", "clear"],
                group,
                title: "New chat",
                icon: "compose",
                keys: "Alt+N",
                run: bare(newChat)
            },
            {
                id: "new-temporary",
                slash: ["temporary", "temp"],
                group,
                title: "New temporary chat",
                icon: "ghost",
                hint: "Not saved",
                words: "private incognito secret unsaved",
                run: bare(newTemporary)
            },
            ...(running
                ? [
                      {
                          id: "stop",
                          slash: ["stop"],
                          group,
                          title: "Stop this reply",
                          icon: "stop" as const,
                          keys: "Esc",
                          run: stop
                      }
                  ]
                : []),
            ...(chat && last && !running
                ? [
                      {
                          id: "regenerate",
                          slash: ["retry", "regenerate"],
                          group,
                          title: "Regenerate the last reply",
                          icon: "retry" as const,
                          keys: "Alt+R",
                          words: "again retry",
                          run: inChat(() => actions.regenerate(last))
                      },
                      ...(last.role === "assistant"
                          ? [
                                {
                                    id: "continue",
                                    slash: ["continue"],
                                    group,
                                    title: "Continue the last reply",
                                    icon: "play" as const,
                                    quiet: true,
                                    run: inChat(() => actions.resume(last))
                                }
                            ]
                          : []),
                      {
                          id: "edit",
                          slash: ["edit"],
                          group,
                          title: "Edit your last message",
                          icon: "edit" as const,
                          keys: "Alt+↑",
                          quiet: true,
                          run: inChat(() => setEditing(path.findLast((m) => m.role === "user")?.id ?? null))
                      }
                  ]
                : []),
            ...(mayWrite && !chat?.parent_id
                ? [
                      {
                          id: "goal",
                          slash: ["goal"],
                          group,
                          title: goal ? "Change the goal" : "Set a goal",
                          icon: "check" as const,
                          hint: "Works on it until it is reached",
                          words: "goal until done autonomous loop target",
                          ask: {
                              placeholder: "What is to be true at the end",
                              empty: !!goal,
                              run: (text: string) => (text.trim() ? setGoal(text) : setAiming(chat!.id))
                          }
                      }
                  ]
                : []),
            ...(chat && last && mayWrite
                ? [
                      {
                          id: "plan",
                          slash: ["plan"],
                          group,
                          title: plan?.steps.length ? "Change the plan" : "Write a plan",
                          icon: "steps" as const,
                          words: "steps todo list tasks",
                          run: inChat(() => setPlanning(chat.id))
                      }
                  ]
                : []),
            ...(chat && state.queue.length
                ? [
                      {
                          id: "pause",
                          group,
                          title: chat.queue_paused ? "Go on with the queue" : "Pause the queue",
                          icon: chat.queue_paused ? ("play" as const) : ("pause" as const),
                          run: () =>
                              void attempt(api("PATCH", `/chats/${chat.id}/queue`, { paused: !chat.queue_paused }))
                      }
                  ]
                : []),
            {
                id: "model",
                slash: ["model"],
                group,
                title: "Change the model…",
                icon: "box",
                hint: activeModel?.name,
                words: "switch llm",
                list: () =>
                    models.map((m) => ({
                        id: m.id,
                        group: "Models",
                        title: m.name,
                        words: m.id,
                        hint: m.loaded ? "Loaded" : "",
                        on: m.id === (activeModel?.id ?? wantedModel) || undefined,
                        run: () =>
                            chatId ? void attempt(api("PATCH", `/chats/${chatId}`, { model: m.id })) : setNewModel(m.id)
                    }))
            },
            ...(activeModel?.efforts?.length && !settings?.fixed?.reasoning_effort
                ? [
                      {
                          id: "effort",
                          slash: ["effort"],
                          group,
                          title: "Change the reasoning effort…",
                          icon: "bulb" as const,
                          hint: effort ? effortName(effort) : "",
                          words: "thinking level think longer",
                          list: () =>
                              activeModel.efforts!.map((level) => ({
                                  id: level,
                                  group: "Reasoning effort",
                                  title: effortName(level),
                                  on: level === effort || undefined,
                                  run: () => setEffort(level)
                              }))
                      }
                  ]
                : []),
            {
                id: "theme",
                group,
                title: "Change the theme…",
                icon: "palette",
                words: "colours colors appearance",
                list: () =>
                    Object.entries(THEMES).map(([id, t]) => ({
                        id,
                        group: "Themes",
                        title: t.name,
                        on: id === ((isDark(look) && look.darkTheme) || look.theme) || undefined,
                        run: () => put({ [isDark(look) && look.darkTheme ? "darkTheme" : "theme"]: id, accent: "" })
                    }))
            },
            {
                id: "dark",
                group,
                title: "Dark mode",
                icon: "moon",
                on: isDark(look) || undefined,
                words: "dark light mode theme",
                quiet: isDark(look),
                run: () => put({ mode: "dark" })
            },
            {
                id: "light",
                group,
                title: "Light mode",
                icon: "sun",
                on: !isDark(look) || undefined,
                words: "dark light mode theme",
                quiet: !isDark(look),
                run: () => put({ mode: "light" })
            },
            {
                id: "wrap",
                group,
                title: "Wrap long lines in code blocks",
                hint: "Instead of scrolling sideways",
                icon: "wrap",
                on: look.wrapCode,
                words: "word code lines",
                quiet: true,
                run: () => {
                    put({ wrapCode: !look.wrapCode });

                    setNotice(
                        look.wrapCode
                            ? "Long lines in code blocks scroll sideways again"
                            : "Long lines in code blocks now wrap"
                    );
                }
            },
            {
                id: "pictures",
                group,
                title: "All pictures",
                icon: "picture",
                words: "gallery images library generated grid",
                run: bare(() => allPictures())
            },
            {
                id: "memories",
                group,
                title: "Memories",
                icon: "bulb",
                words: "remember forget facts notes knows about me",
                run: bare(() => showMemories())
            },
            {
                id: "monitor",
                group,
                title: cover === "monitor" ? "Close the monitor" : "Open the monitor",
                icon: "pulse",
                words: "gpu speed power cost",
                run: bare(toggleMonitor)
            },
            {
                id: "approval",
                slash: ["auto"],
                group,
                title: "Auto-approve tool calls in this chat",
                icon: "shieldCheck",
                words: "permission ask judge",
                on: approval === "auto",
                quiet: true,
                run: () => setApproval(approval === "auto" ? "ask" : "auto")
            },
            {
                id: "plan-first",
                slash: ["plan-first"],
                group,
                title: "Plan first in this chat",
                icon: "eye",
                words: "permission read only look change nothing accept",
                on: approval === "plan",
                quiet: true,
                run: () => setApproval(approval === "plan" ? "ask" : "plan")
            },
            ...(planWaits
                ? [
                      {
                          id: "accept-plan",
                          slash: ["accept"],
                          group,
                          title: "Accept the plan",
                          icon: "check" as const,
                          words: "start work carry out",
                          run: () => acceptPlan("ask")
                      }
                  ]
                : []),
            {
                id: "tasks",
                slash: ["tasks"],
                group,
                title: "Tasks: work in the background",
                icon: "tasks",
                hint: work.failed ? `${work.failed} did not work` : work.working ? "At work" : undefined,
                words: "jobs pending queue summaries running scheduler",
                run: show("tasks")
            },
            {
                id: "tasks-start",
                group,
                title: "Start all waiting work now",
                icon: "play",
                words: "tasks summaries titles recap library background jobs",
                quiet: true,
                run: () =>
                    void attempt(
                        actOn("all", "start").then(() => setNotice("What waits is made now, one after another"))
                    )
            },
            {
                id: "tasks-stop",
                group,
                title: "Stop all work in the background for now",
                icon: "stop",
                words: "tasks summaries cancel pause library jobs",
                quiet: true,
                run: () =>
                    void attempt(
                        actOn("all", "stop").then(() => setNotice("Stopped. It goes on later, when all is quiet"))
                    )
            },
            {
                id: "library",
                group,
                title: "Open the Library",
                icon: "library",
                words: "files documents attachments notes",
                run: show("library")
            },
            {
                id: "workspace",
                group,
                title: "Switch workspace…",
                icon: "layers",
                hint: workspace?.name,
                words: "project folder switch",
                list: () =>
                    inOrder
                        .map(
                            (w, i) =>
                                ({
                                    id: w.id,
                                    group: w.owner ? "Shared with you" : "Workspaces",
                                    title: w.name,
                                    hint: w.owner ?? undefined,
                                    keys: i < 9 ? `Alt+${i + 1}` : undefined,
                                    on: w.id === workspace?.id || undefined,
                                    run: bare(() => chooseWorkspace(w.id))
                                }) as Command
                        )
                        .concat({
                            id: "make-workspace",
                            group: "New",
                            title: "New workspace…",
                            icon: "plus",
                            run: bare(places.make)
                        })
            },
            {
                id: "workspaces",
                group,
                title: "All workspaces",
                icon: "layers",
                words: "home dashboard overview",
                run: bare(places.home)
            },
            {
                id: "new-workspace",
                group,
                title: "New workspace…",
                icon: "plus",
                words: "project add create",
                quiet: true,
                run: bare(places.make)
            },
            ...(workspace?.has_password && !workspace.locked
                ? [
                      {
                          id: "lock",
                          group,
                          title: "Lock this workspace",
                          icon: "lock" as const,
                          hint: workspace.name,
                          words: "password close",
                          quiet: true,
                          run: bare(places.lock)
                      }
                  ]
                : []),
            {
                id: "account",
                group,
                title: "Your account",
                icon: "user",
                hint: me.name,
                words: "user name email password profile sessions browsers",
                quiet: true,
                run: () => openSettings("Your account")
            },
            ...(me.admin
                ? [
                      {
                          id: "admin",
                          group,
                          title: "Open the admin center",
                          icon: "shield" as const,
                          words: "users people accounts storage roles proxy manage",
                          quiet: true,
                          run: openAdmin
                      }
                  ]
                : []),
            ...(me.looking
                ? []
                : [
                      {
                          id: "switch-user",
                          group,
                          title: "Switch user…",
                          icon: "branch" as const,
                          hint: me.name,
                          words: "account someone person",
                          list: () => [
                              ...otherUsers(me).map((k) => ({
                                  id: k.login,
                                  group: "Users",
                                  title: k.name,
                                  hint: k.ready ? "Still signed in here" : k.login,
                                  icon: "user" as const,
                                  run: () => void switchUser(me, k).catch(fail)
                              })),
                              {
                                  id: "someone else",
                                  group: "Users",
                                  title: "Someone else…",
                                  icon: "user" as const,
                                  run: () => void switchUser(me).catch(fail)
                              }
                          ]
                      },
                      {
                          id: "lock-all",
                          group,
                          title: "Lock CalHarness",
                          icon: "lock" as const,
                          hint: "All tabs, until your password is given",
                          keys: "Alt+L",
                          words: "password close away screen",
                          quiet: true,
                          run: () => void lockAll().catch(fail)
                      },
                      {
                          id: "sign-out",
                          group,
                          title: "Sign out",
                          icon: "leave" as const,
                          hint: me.name,
                          words: "log out leave",
                          quiet: true,
                          run: () => void signOut().catch(fail)
                      }
                  ]),
            {
                id: "workspace-settings",
                group,
                title: "Mounts and settings of the workspace",
                icon: "disk",
                words: "folder project directory files access read write execute",
                quiet: true,
                run: bare(() => setPlacing("settings"))
            },
            ...(mayLoad
                ? [
                      {
                          id: "models",
                          group,
                          title: "Load or unload models",
                          icon: "box" as const,
                          words: "lm studio strata vram context length",
                          run: () => setManaging(true)
                      }
                  ]
                : []),
            ...(me.admin
                ? [
                      {
                          id: "restart",
                          group,
                          title: "Restart CalHarness…",
                          icon: "retry" as const,
                          words: "reload server reboot update",
                          quiet: true,
                          run: bare(() => askRestart())
                      }
                  ]
                : []),
            { id: "settings", group, title: "Settings", icon: "gear", run: () => openSettings() },
            ...(plugins?.plugins.some((p) => p.ready && p.overview)
                ? [
                      {
                          id: "made",
                          group,
                          title: "What was generated",
                          icon: "picture" as const,
                          words: "images pictures forge overview progress",
                          run: show("made")
                      }
                  ]
                : []),
            {
                id: "settings-side",
                group,
                title: "Settings beside the chat",
                icon: "panel",
                words: "dock sidebar",
                quiet: true,
                run: show("settings")
            },
            {
                id: "chat-list",
                group,
                title: sidebarOpen ? "Hide the chat list" : "Show the chat list",
                icon: "sidebar",
                words: "sidebar",
                quiet: true,
                run: bare(() => setSidebarOpen(!sidebarOpen))
            },
            {
                id: "import",
                group,
                title: "Import a chat…",
                icon: "import",
                words: "lm studio conversation open json zip",
                quiet: true,
                run: () => {
                    const input = Object.assign(document.createElement("input"), {
                        type: "file",
                        accept: ".json,.zip,application/json,application/zip"
                    });

                    input.onchange = () => {
                        if (input.files?.[0]) {
                            setAllSettings(null);
                            importChat(input.files[0]);
                        }
                    };

                    input.click();
                }
            },
            {
                id: "tools",
                slash: ["tools", "mcp"],
                group,
                title: "Turn tools on or off",
                icon: "tools",
                quiet: true,
                run: () => openPalette("!")
            },
            {
                id: "help",
                slash: ["help", "commands"],
                group,
                title: "All commands",
                icon: "search",
                quiet: true,
                run: () => openPalette(">")
            },
            ...(chat
                ? [
                      {
                          id: "context",
                          slash: ["context"],
                          group: "This chat",
                          title: "What the model sees",
                          icon: "eye" as const,
                          words: "context tokens",
                          run: inChat(() => setDialog("context"))
                      },
                      {
                          id: "aside",
                          slash: ["aside", "btw"],
                          group: "This chat",
                          title: "Ask something on the side",
                          icon: "aside" as const,
                          hint: "Not part of the chat",
                          words: "question btw throwaway quick",
                          off: path.length ? undefined : "It is still empty",
                          ask: {
                              placeholder: "Your question",
                              files: true,
                              run: (text: string, files?: Attachment[]) => inChat(() => askAside(text, files))()
                          }
                      },
                      ...(chat.temporary
                          ? [
                                {
                                    id: "keep",
                                    slash: ["keep"],
                                    group: "This chat",
                                    title: "Keep this chat",
                                    icon: "save" as const,
                                    hint: "Saves it",
                                    off: running ? "Wait for the reply" : undefined,
                                    run: () => void keepChat(chat.id)
                                }
                            ]
                          : []),
                      {
                          id: "compact",
                          slash: ["compact"],
                          group: "This chat",
                          title: "Compact this chat",
                          icon: "layers" as const,
                          words: "make room context compaction shorten summarise notes",
                          hint: "Notes in place of older messages",
                          quiet: !compact,
                          off: compact
                              ? undefined
                              : running
                                ? "Wait for the reply"
                                : state.compacting
                                  ? "It is being done"
                                  : "Nothing to shorten yet",
                          run: compact && inChat(compact)
                      },
                      ...(levelHere === "own" && !chat.temporary
                          ? [
                                {
                                    id: "share",
                                    slash: ["share"],
                                    group: "This chat",
                                    title: "Share this chat…",
                                    icon: "share" as const,
                                    words: "link people users html pdf",
                                    quiet: true,
                                    run: bare(() => setPlacing({ share: "chat", id: chat.id, name: chat.title }))
                                }
                            ]
                          : []),
                      {
                          id: "fork",
                          slash: ["fork", "branch"],
                          group: "This chat",
                          title: "Fork this chat",
                          icon: "branch" as const,
                          words: "branch copy duplicate",
                          hint: "A copy to go on with",
                          quiet: true,
                          off: !last ? "It is still empty" : running ? "Wait for the reply" : undefined,
                          run: () => last && actions.branch(last)
                      },
                      ...(mayWrite && !chat.parent_id
                          ? [
                                {
                                    id: "fork-edits",
                                    slash: ["fork-with-edits"],
                                    group: "This chat",
                                    title: "Fork with edits…",
                                    icon: "edit" as const,
                                    words: "find replace rewrite translate change whole chat branch copy",
                                    hint: "A copy with something changed all through it",
                                    quiet: true,
                                    off: !last ? "It is still empty" : running ? "Wait for the reply" : undefined,
                                    ask: {
                                        placeholder: "What to change in the whole chat",
                                        empty: true,
                                        run: (text: string) => setRewriting({ chat: chat.id, text: text.trim() })
                                    }
                                }
                            ]
                          : []),
                      {
                          id: "rename",
                          slash: ["rename", "title"],
                          group: "This chat",
                          title: "Rename this chat",
                          icon: "edit" as const,
                          words: "title name",
                          quiet: true,
                          ask: { placeholder: "New title", run: (text: string) => rename(chat, text) }
                      },
                      {
                          id: "move",
                          slash: ["move"],
                          group: "This chat",
                          title: "Move this chat…",
                          icon: "folder" as const,
                          words: "folder workspace project",
                          quiet: true,
                          off: mother ? "It moves with the chat it works for" : undefined,
                          run: bare(() => places.moveTo(chat))
                      },
                      {
                          id: "export",
                          slash: ["export"],
                          group: "This chat",
                          title: "Export this chat…",
                          icon: "save" as const,
                          quiet: true,
                          list: () => [
                              {
                                  id: "export-md",
                                  group: "",
                                  title: "Markdown",
                                  hint: "To read",
                                  icon: "save" as const,
                                  run: () => exportChat(chat.id, "md")
                              },
                              {
                                  id: "export-json",
                                  group: "",
                                  title: "JSON or ZIP…",
                                  hint: "To import again",
                                  icon: "save" as const,
                                  run: () => exportChat(chat.id, "json")
                              }
                          ]
                      },
                      {
                          id: "chat-settings",
                          group: "This chat",
                          title: "Settings for this chat",
                          icon: "sliders" as const,
                          words: "prompt sampling",
                          run: show("chat")
                      },
                      ...(!running && !state.working
                          ? [
                                {
                                    id: "post-process",
                                    slash: ["summarise", "summarize"],
                                    group: "This chat",
                                    title: "Post process this chat",
                                    icon: "bulb" as const,
                                    words: "summaries summarise thoughts recap",
                                    hint: "Recap and summaries of all replies",
                                    quiet: true,
                                    run: inChat(() => void attempt(api("POST", `/chats/${chat.id}/post-process`)))
                                }
                            ]
                          : []),
                      ...(agents.length
                          ? [
                                {
                                    id: "agents",
                                    slash: ["agents"],
                                    group: "This chat",
                                    title: "Sub-agents",
                                    icon: "robot" as const,
                                    hint: String(agents.length),
                                    words: "subagents children delegated",
                                    run: showAgents
                                }
                            ]
                          : []),
                      {
                          id: "session",
                          group: "This chat",
                          title: "Session",
                          icon: "gauge" as const,
                          words: "context tokens tools",
                          quiet: true,
                          run: show("session")
                      },
                      {
                          id: "retitle",
                          group: "This chat",
                          title: "Regenerate smart title",
                          icon: "retry" as const,
                          words: "rename name",
                          quiet: true,
                          run: () => setRetitling(chat)
                      },
                      ...(chat.temporary
                          ? []
                          : [
                                {
                                    id: "pin",
                                    slash: ["pin"],
                                    group: "This chat",
                                    title: chat.pinned ? "Unpin this chat" : "Pin this chat",
                                    icon: "pin" as const,
                                    quiet: true,
                                    run: () =>
                                        void attempt(
                                            api("PATCH", `/chats/${chat.id}`, { pinned: !chat.pinned }).then(() => {
                                                setNotice(
                                                    chat.pinned
                                                        ? "The chat is unpinned"
                                                        : "The chat is pinned to the top of the list"
                                                );

                                                return loadChats();
                                            })
                                        )
                                }
                            ]),
                      {
                          id: "md",
                          group: "This chat",
                          title: "Export as Markdown",
                          icon: "save" as const,
                          words: "save download",
                          quiet: true,
                          run: () => exportChat(chat.id, "md")
                      },
                      {
                          id: "json",
                          group: "This chat",
                          title: "Export as JSON or ZIP…",
                          icon: "save" as const,
                          words: "save download backup pictures",
                          quiet: true,
                          run: () => exportChat(chat.id, "json")
                      },
                      {
                          id: "delete",
                          slash: ["delete"],
                          group: "This chat",
                          title: "Delete this chat…",
                          icon: "trash" as const,
                          words: "remove",
                          quiet: true,
                          run: () => removeChat(chat)
                      }
                  ]
                : []),
            ...(chat ? ((chatPlugins ?? plugins)?.plugins ?? []) : [])
                .filter((p) => p.enabled && p.ready && p.ui?.folding)
                .flatMap((p): Command[] => {
                    const there = path.some(
                        (m) =>
                            m.extras?.some((e) => e.plugin === p.id) ||
                            p.ui!.views.some((v) => JSON.stringify(m.parts).includes(v))
                    );

                    return [
                        {
                            id: `plugin ${p.id} folding`,
                            group: "This chat",
                            title: `${p.ui!.folding!}: Change visibility`,
                            hint: p.name,
                            words: "fold unfold collapse expand close open hide show all only prompts pictures images",
                            icon: "layers",
                            quiet: true,
                            off: there ? undefined : "There are none in this chat",
                            form: {
                                fields: () => [
                                    {
                                        id: "blocks",
                                        label: "Collapse prompts",
                                        value: foldedNow(chatId!, p.id, "blocks")
                                    },
                                    {
                                        id: "pictures",
                                        label: "Collapse pictures",
                                        value: foldedNow(chatId!, p.id, "pictures")
                                    }
                                ],
                                run: (to) => inChat(() => foldAll(chatId!, p.id, to))()
                            }
                        }
                    ];
                }),
            ...((chatPlugins ?? plugins)?.plugins ?? [])
                .filter((p) => p.enabled && p.ready)
                .flatMap((p) =>
                    p.commands.map((c): Command => {
                        if (c.shows) {
                            const name = `${p.id}:${c.id}`;

                            return {
                                id: `plugin ${p.id} ${c.id}`,
                                slash: [name],
                                group: "Plugins",
                                title: c.label,
                                hint: c.hint ?? p.name,
                                words: `${p.name} ${name}`,
                                icon: "picture",
                                off: running ? "Wait for the reply" : !mayWrite ? "You can only read here" : undefined,
                                ask: {
                                    placeholder: c.placeholder ?? "Text",
                                    empty: true,
                                    files: c.files,
                                    run: async (text, files = []) => {
                                        setAllSettings(null);

                                        if (cover) {
                                            open(chatId);
                                        }

                                        return send(`/${name} ${text}`.trim(), files, undefined, false, undefined, {
                                            plugin: p.id,
                                            command: c.id
                                        });
                                    }
                                }
                            };
                        }

                        const start = (text: string) => {
                            setFollowing(true);

                            void attempt(
                                api("POST", `/chats/${chatId}/command`, { plugin: p.id, command: c.id, text })
                            );
                        };

                        return {
                            id: `plugin ${p.id} ${c.id}`,
                            slash: [c.id],
                            group: "Plugins",
                            title: c.label,
                            hint: p.name,
                            words: c.hint,
                            icon: "plugin",
                            off: below,
                            ...(c.input
                                ? {
                                      ask: {
                                          placeholder: c.placeholder ?? "Text",
                                          run: (text) => inChat(() => start(text))()
                                      }
                                  }
                                : { run: inChat(() => start("")) })
                        };
                    })
                ),
            ...path.map((m): Command => ({
                id: `message ${m.id}`,
                group: "Messages",
                title: titleOf(m),
                icon: m.role === "user" ? "chats" : "text",
                hint: m.role === "user" ? "You" : "Reply",
                quiet: true,
                run: inChat(() => {
                    setFollowing(false);
                    setTarget(m.id);
                })
            })),
            ...(plugins?.plugins ?? []).map((p): Command => ({
                id: `plugin-switch ${p.id}`,
                group: "Plugins",
                title: `${p.name}, all chats`,
                words: "plugin turn",
                icon: "plugin",
                on: p.enabled,
                quiet: true,
                run: () => togglePlugin(p)
            }))
        ];
    };

    // Nothing else is on the page, so that nothing of it can be found there.
    if (shutOut) {
        return (
            <ContextMenus>
                <main className="shut">
                    <Unlock
                        key={workspace.id}
                        workspace={workspace}
                        onCancel={places.home}
                        onOpen={() => {
                            loadWorkspaces();
                            loadChats();

                            if (waiting.current) {
                                open(waiting.current);
                            }

                            waiting.current = null;
                        }}
                    />
                    <UserButton onError={fail} />
                </main>
                {notice && (
                    <div className="toast" role="alert">
                        {notice}
                        <IconButton icon="close" label="Dismiss" onClick={() => setNotice(null)} />
                    </div>
                )}
            </ContextMenus>
        );
    }

    /** All workspaces, while the last one is locked. */
    const alone = !!workspace?.locked;

    return (
        <LookPlaceContext.Provider value={lookPlace}>
            <LookContext.Provider value={lookForScripts}>
                <ContextMenus>
                    <div className={`app ${alone ? "alone" : sidebarOpen ? "" : "no-sidebar"}`}>
                        {sidebarOpen && !alone && (
                            <Sidebar
                                workspaces={workspaces}
                                workspace={workspace}
                                places={places}
                                inside={insideNow}
                                onInto={goInto}
                                least={look.sidebar}
                                models={models}
                                chats={chats}
                                current={cover ? null : chatId}
                                onMonitor={toggleMonitor}
                                onAgents={(c) => {
                                    if (narrow()) {
                                        setSidebarOpen(false);
                                    }

                                    if (c.id !== family?.id || cover) {
                                        open(c.id);
                                    }

                                    showAgents();
                                }}
                                grouped={look.groupChats}
                                onImport={importChat}
                                onHide={() => setSidebarOpen(false)}
                                onError={fail}
                                onAccount={() => openSettings("Your account")}
                                onServer={() => openSettings("Model server\nAddress")}
                                onAdmin={openAdmin}
                                onSettings={() => openSettings()}
                                onRetitle={setRetitling}
                                onFork={(c) =>
                                    void attempt(
                                        api<Chat>("POST", `/messages/${c.active_leaf_id}/branch`).then((copy) =>
                                            open(copy.id)
                                        )
                                    )
                                }
                                onExport={(c, kind) => exportChat(c.id, kind)}
                                connection={
                                    status && {
                                        ok: status.connected,
                                        text: status.connected ? "Model server" : "Model server is not connected"
                                    }
                                }
                                onOpen={(id, message) => {
                                    if (narrow()) {
                                        setSidebarOpen(false);
                                    }

                                    void openHit(id, message);
                                }}
                                onNew={() => {
                                    if (narrow()) {
                                        setSidebarOpen(false);
                                    }

                                    newChat();
                                }}
                                onRename={rename}
                                onPin={(c) =>
                                    void attempt(api("PATCH", `/chats/${c.id}`, { pinned: !c.pinned }).then(loadChats))
                                }
                                onKeep={(c) => void keepChat(c.id)}
                                onDelete={removeChat}
                            />
                        )}
                        {sidebarOpen && !alone && <div className="scrim" onClick={() => setSidebarOpen(false)} />}
                        {cover === "texts" && me.admin && ownTexts ? (
                            <OwnTexts
                                key={JSON.stringify(ownTexts)}
                                wanted={ownTexts}
                                beside={{
                                    base: actions,
                                    look,
                                    models,
                                    model: activeModel?.id ?? "",
                                    suggest: settings?.suggestions ?? false,
                                    workspace: workspace?.id ?? null,
                                    onNotice: setNotice
                                }}
                                onChats={sidebarOpen ? undefined : () => setSidebarOpen(true)}
                                onClose={() => open(chatId)}
                                onMerge={mergeInChat}
                                onChanged={() => {
                                    lookAtTexts();
                                    api<PluginList>("GET", "/plugins").then(setPlugins, () => {});
                                }}
                            />
                        ) : cover === "admin" && me.admin ? (
                            <div className="stage">
                                <AdminPage
                                    onChanged={() => {
                                        loadStatus();
                                        api<Settings>("GET", "/settings").then(setSettings, () => {});
                                    }}
                                    settings={settings}
                                    onSettings={(changes) =>
                                        attempt(api<Settings>("PATCH", "/settings", changes).then(setSettings))
                                    }
                                    onChats={sidebarOpen ? undefined : () => setSidebarOpen(true)}
                                />
                            </div>
                        ) : cover === "workspaces" ? (
                            <div className="stage">
                                <WorkspaceHome
                                    workspaces={workspaces}
                                    chats={chats}
                                    current={workspace?.id}
                                    onChoose={goToWorkspace}
                                    onOpen={(id) => void openHit(id)}
                                    onNew={places.make}
                                    onSettings={(id) => {
                                        goToWorkspace(id);
                                        setPlacing("settings");
                                    }}
                                    onShare={(w) => places.share("workspace", w.id, w.name)}
                                    onChats={sidebarOpen || alone ? undefined : () => setSidebarOpen(true)}
                                />
                            </div>
                        ) : cover === "pictures" ? (
                            <GalleryPage
                                chat={state?.chat ? { id: state.chat.id, title: state.chat.title } : null}
                                workspace={
                                    workspace && !workspace.locked
                                        ? { id: workspace.id, name: workspace.name, own: workspace.owner === null }
                                        : null
                                }
                                stamp={path
                                    .flatMap((m) => m.extras ?? [])
                                    .map((e) => `${e.id}${e.status}${e.images.length}`)
                                    .join()}
                                onChats={sidebarOpen ? undefined : () => setSidebarOpen(true)}
                                onClose={() => open(chatId)}
                                onChat={pictureActs.chat}
                                onLibrary={pictureActs.library}
                            />
                        ) : cover === "memories" && workspace ? (
                            <MemoriesPage
                                key={`${workspace.id} ${memoriesAt?.id}`}
                                workspace={workspace}
                                chat={state?.chat.workspace_id === workspace.id ? state.chat.id : null}
                                start={memoriesAt}
                                inherits={state ? `${state.chat.memory_inherit} ${state.chat.memory_contribute}` : ""}
                                onSwitched={setWorkspaces}
                                onChats={sidebarOpen ? undefined : () => setSidebarOpen(true)}
                                onClose={() => open(chatId)}
                            />
                        ) : cover === "monitor" ? (
                            <div className="stage">
                                <MonitorPage
                                    settings={settings}
                                    onPrice={() => openSettings("Monitor\nElectricity price per kWh")}
                                    onChats={sidebarOpen ? undefined : () => setSidebarOpen(true)}
                                />
                            </div>
                        ) : (
                            <div className="stage">
                                <header className="topbar">
                                    {!sidebarOpen && (
                                        <>
                                            <IconButton
                                                icon="sidebar"
                                                size={18}
                                                label="Show chats"
                                                onClick={() => setSidebarOpen(true)}
                                            />
                                            <IconButton
                                                icon="compose"
                                                size={18}
                                                label="New chat (Alt+N)"
                                                onClick={newChat}
                                            />
                                        </>
                                    )}
                                    <h1>
                                        {state?.chat.title ??
                                            (loading ? "" : temporary ? "New temporary chat" : "New chat")}
                                    </h1>
                                    {nowAt && !mother && (
                                        <button
                                            type="button"
                                            className="from-chat"
                                            title={
                                                state
                                                    ? "Move this chat"
                                                    : "Where the new chat goes. Click to sort it nowhere."
                                            }
                                            onClick={() =>
                                                state ? mayChange && places.moveTo(state.chat) : setNewPlace(null)
                                            }
                                        >
                                            <Icon
                                                name={(state ? state.chat : newPlace)?.mount_id ? "disk" : "folder"}
                                                size={14}
                                            />
                                            <span>{nowAt}</span>
                                        </button>
                                    )}
                                    {mother && (
                                        <button
                                            type="button"
                                            className="from-chat"
                                            title="An agent that works for this chat"
                                            {...chatLink(mother.id)}
                                            onClick={() => open(mother.id)}
                                        >
                                            <Icon name="robot" size={14} />
                                            <span>Agent of {mother.title}</span>
                                        </button>
                                    )}
                                    {state?.chat.temporary && (
                                        <span className="unsaved" title="This chat is gone when CalHarness closes">
                                            <Icon name="ghost" size={14} />
                                            Not saved
                                            <button
                                                type="button"
                                                disabled={running}
                                                onClick={() => void keepChat(state.chat.id)}
                                            >
                                                Keep
                                            </button>
                                        </span>
                                    )}
                                    {!chatId && (
                                        <IconButton
                                            icon="ghost"
                                            size={17}
                                            label="Temporary chat, not saved"
                                            className="ghost"
                                            aria-pressed={temporary}
                                            onClick={() => {
                                                setTemporary(!temporary);
                                                document.getElementById("composer")?.focus();
                                            }}
                                        />
                                    )}
                                    {state && levelHere === "own" && !state.chat.temporary && (
                                        <IconButton
                                            icon="share"
                                            size={17}
                                            label="Share this chat"
                                            onClick={() =>
                                                setPlacing({ share: "chat", id: state.chat.id, name: state.chat.title })
                                            }
                                        />
                                    )}
                                    {state && (
                                        <Menu
                                            icon="more"
                                            label="Chat menu"
                                            size={18}
                                            items={[
                                                {
                                                    label: "What the model sees",
                                                    icon: "eye",
                                                    onSelect: () => setDialog("context")
                                                },
                                                ...(levelHere === "own" && !state.chat.temporary
                                                    ? [
                                                          {
                                                              label: "Share…",
                                                              icon: "share" as const,
                                                              onSelect: () =>
                                                                  setPlacing({
                                                                      share: "chat",
                                                                      id: state.chat.id,
                                                                      name: state.chat.title
                                                                  })
                                                          }
                                                      ]
                                                    : []),
                                                {
                                                    label: "Regenerate smart title",
                                                    icon: "retry",
                                                    disabled: !mayChange,
                                                    onSelect: () => setRetitling(state.chat)
                                                },
                                                {
                                                    label: "Move to…",
                                                    icon: "folder",
                                                    disabled: !!mother || !mayChange,
                                                    onSelect: () => places.moveTo(state.chat)
                                                },
                                                ...(mayChange && !state.chat.temporary
                                                    ? [
                                                          {
                                                              label: "Properties",
                                                              icon: "gear" as const,
                                                              onSelect: () => places.properties(state.chat.id)
                                                          }
                                                      ]
                                                    : []),
                                                "line",
                                                ...(levelHere !== "own" || state.chat.temporary
                                                    ? []
                                                    : [
                                                          {
                                                              label: "Export as HTML or PDF…",
                                                              icon: "save" as const,
                                                              onSelect: () =>
                                                                  setPlacing({
                                                                      share: "chat",
                                                                      id: state.chat.id,
                                                                      name: state.chat.title
                                                                  })
                                                          }
                                                      ]),
                                                {
                                                    label: "Export as Markdown, to read",
                                                    icon: "save",
                                                    onSelect: () => exportChat(state.chat.id, "md")
                                                },
                                                {
                                                    label: "Export as JSON or ZIP, to import again…",
                                                    icon: "save",
                                                    onSelect: () => exportChat(state.chat.id, "json")
                                                }
                                            ]}
                                        />
                                    )}
                                </header>
                                <main>
                                    {look.follow && look.backdrop !== "none" && !still(look) && (
                                        <Follow glow={look.backdrop === "glow"} />
                                    )}
                                    <DeleteContext.Provider value={mayChange}>
                                        <WriteContext.Provider value={mayWrite ? bringPicture : null}>
                                            <MadeContext.Provider value={madeHere}>
                                                <EditContext.Provider value={edits ?? null}>
                                                    <PictureToolsContext.Provider value={pictureTools}>
                                                        <ChatsContext.Provider value={chatsForLinks}>
                                                            <CommandContext.Provider value={setCommand}>
                                                                <AskContext.Provider value={composerText}>
                                                                    <LibraryContext.Provider value={openInLibrary}>
                                                                        <WholeContext.Provider value={wholeFiles}>
                                                                            <div
                                                                                className={`conversation ${mayWrite ? "" : "only-read"} ${mayChange ? "" : "no-change"}`}
                                                                            >
                                                                                {online && newer && (
                                                                                    <div
                                                                                        className="banner"
                                                                                        role="status"
                                                                                    >
                                                                                        CalHarness was updated.{" "}
                                                                                        <button
                                                                                            type="button"
                                                                                            onClick={() =>
                                                                                                location.reload()
                                                                                            }
                                                                                        >
                                                                                            Refresh the page
                                                                                        </button>
                                                                                    </div>
                                                                                )}
                                                                                {!online && (
                                                                                    <div
                                                                                        className="banner error"
                                                                                        role="alert"
                                                                                    >
                                                                                        CalHarness is not responding.
                                                                                        Reconnecting…
                                                                                    </div>
                                                                                )}
                                                                                {online &&
                                                                                    status &&
                                                                                    !status.connected && (
                                                                                        <div
                                                                                            className="banner"
                                                                                            role="status"
                                                                                        >
                                                                                            {status.error}{" "}
                                                                                            <button
                                                                                                type="button"
                                                                                                onClick={loadStatus}
                                                                                            >
                                                                                                Check again
                                                                                            </button>
                                                                                        </div>
                                                                                    )}
                                                                                {online &&
                                                                                    status?.connected &&
                                                                                    models.length === 0 && (
                                                                                        <div
                                                                                            className="banner"
                                                                                            role="status"
                                                                                        >
                                                                                            {server.can("at_use")
                                                                                                ? `${server.Name} has no models yet. Download one there first.`
                                                                                                : `${server.Name} has no model loaded. Load one there first.`}
                                                                                        </div>
                                                                                    )}
                                                                                {online && noneLoaded && (
                                                                                    <div
                                                                                        className="banner"
                                                                                        role="status"
                                                                                    >
                                                                                        No model is loaded in{" "}
                                                                                        {server.name}.{" "}
                                                                                        {server.can("at_use")
                                                                                            ? "Load one there, or pick one below to load it on first use."
                                                                                            : server.can("load")
                                                                                              ? "Load one under “Load or unload models”."
                                                                                              : "Load one there."}
                                                                                    </div>
                                                                                )}

                                                                                <div className="chat-view">
                                                                                    {look.jumpMarks && (
                                                                                        <JumpMarks
                                                                                            key={chatId}
                                                                                            limit={
                                                                                                look.jumpLimit ===
                                                                                                "count"
                                                                                                    ? look.jumpCount
                                                                                                    : Infinity
                                                                                            }
                                                                                            path={path}
                                                                                            scroller={scroller}
                                                                                            onJump={(id) => {
                                                                                                setFollowing(false);
                                                                                                setTarget(id);
                                                                                            }}
                                                                                        />
                                                                                    )}
                                                                                    <div
                                                                                        className="scroller"
                                                                                        ref={scroller}
                                                                                        onScroll={onScroll}
                                                                                        onWheel={(e) => {
                                                                                            if (
                                                                                                letsGo(
                                                                                                    e,
                                                                                                    scroller.current!,
                                                                                                    end
                                                                                                )
                                                                                            ) {
                                                                                                setFollowing(false);
                                                                                            }
                                                                                        }}
                                                                                    >
                                                                                        <div className="thread">
                                                                                            <DropStepNotes.Provider
                                                                                                value={dropStepNotes}
                                                                                            >
                                                                                                <SeenContext.Provider
                                                                                                    value={seenLine}
                                                                                                >
                                                                                                    <Thread
                                                                                                        key={
                                                                                                            state?.chat
                                                                                                                .id ??
                                                                                                            "none"
                                                                                                        }
                                                                                                        path={path}
                                                                                                        scroller={
                                                                                                            scroller
                                                                                                        }
                                                                                                        place={end}
                                                                                                        look={layoutOf(
                                                                                                            look
                                                                                                        )}
                                                                                                        keep={(m) =>
                                                                                                            m.status ===
                                                                                                                "streaming" ||
                                                                                                            editing ===
                                                                                                                m.id ||
                                                                                                            inside?.inside ===
                                                                                                                m.id ||
                                                                                                            target ===
                                                                                                                m.id ||
                                                                                                            found ===
                                                                                                                m.id
                                                                                                        }
                                                                                                        message={(
                                                                                                            m,
                                                                                                            i,
                                                                                                            slot
                                                                                                        ) => (
                                                                                                            <Fragment
                                                                                                                key={
                                                                                                                    m.id
                                                                                                                }
                                                                                                            >
                                                                                                                {mark &&
                                                                                                                    "before" in
                                                                                                                        mark &&
                                                                                                                    mark.before ===
                                                                                                                        m.id && (
                                                                                                                        <NewLine />
                                                                                                                    )}
                                                                                                                {slot(
                                                                                                                    <MessageView
                                                                                                                        news={
                                                                                                                            inside?.inside ===
                                                                                                                            m.id
                                                                                                                                ? inside
                                                                                                                                : null
                                                                                                                        }
                                                                                                                        message={
                                                                                                                            m
                                                                                                                        }
                                                                                                                        found={
                                                                                                                            found ===
                                                                                                                            m.id
                                                                                                                        }
                                                                                                                        versions={
                                                                                                                            versions.get(
                                                                                                                                m.id
                                                                                                                            ) ??
                                                                                                                            NO_VERSIONS
                                                                                                                        }
                                                                                                                        isLast={
                                                                                                                            i ===
                                                                                                                            path.length -
                                                                                                                                1
                                                                                                                        }
                                                                                                                        changes={changes.get(
                                                                                                                            m.id
                                                                                                                        )}
                                                                                                                        busy={
                                                                                                                            running
                                                                                                                        }
                                                                                                                        editing={
                                                                                                                            editing ===
                                                                                                                            m.id
                                                                                                                        }
                                                                                                                        models={
                                                                                                                            models
                                                                                                                        }
                                                                                                                        actions={
                                                                                                                            actions
                                                                                                                        }
                                                                                                                        thinking={
                                                                                                                            look.thinking
                                                                                                                        }
                                                                                                                        steps={
                                                                                                                            look.steps
                                                                                                                        }
                                                                                                                        showModel={
                                                                                                                            look.showModel
                                                                                                                        }
                                                                                                                        plugins={
                                                                                                                            (
                                                                                                                                chatPlugins ??
                                                                                                                                plugins
                                                                                                                            )
                                                                                                                                ?.plugins ??
                                                                                                                            NO_PLUGINS
                                                                                                                        }
                                                                                                                        panel={
                                                                                                                            panelBlock?.message ===
                                                                                                                            m.id
                                                                                                                                ? panelBlock.id
                                                                                                                                : null
                                                                                                                        }
                                                                                                                    />
                                                                                                                )}
                                                                                                                {m.compact && (
                                                                                                                    <NotesLine
                                                                                                                        message={
                                                                                                                            m
                                                                                                                        }
                                                                                                                        current={
                                                                                                                            m.id ===
                                                                                                                            notesAt
                                                                                                                        }
                                                                                                                        busy={
                                                                                                                            running
                                                                                                                        }
                                                                                                                        attempt={
                                                                                                                            attempt
                                                                                                                        }
                                                                                                                        onSide={() => {
                                                                                                                            setShownNotes(
                                                                                                                                m.id
                                                                                                                            );

                                                                                                                            setView(
                                                                                                                                "notes"
                                                                                                                            );
                                                                                                                        }}
                                                                                                                    />
                                                                                                                )}
                                                                                                            </Fragment>
                                                                                                        )}
                                                                                                    />
                                                                                                </SeenContext.Provider>
                                                                                            </DropStepNotes.Provider>
                                                                                            {state?.compacting && (
                                                                                                <WritingNotes
                                                                                                    onWatch={() => {
                                                                                                        setShownNotes(
                                                                                                            null
                                                                                                        );

                                                                                                        setView(
                                                                                                            "notes"
                                                                                                        );
                                                                                                    }}
                                                                                                    onStop={
                                                                                                        running
                                                                                                            ? undefined
                                                                                                            : stopNotes
                                                                                                    }
                                                                                                />
                                                                                            )}
                                                                                            {!running &&
                                                                                                !!path.at(-1)
                                                                                                    ?.suggestions
                                                                                                    ?.length &&
                                                                                                editing !==
                                                                                                    path.at(-1)!.id && (
                                                                                                    <Suggestions
                                                                                                        items={
                                                                                                            path.at(-1)!
                                                                                                                .suggestions!
                                                                                                        }
                                                                                                        onSend={(
                                                                                                            text
                                                                                                        ) =>
                                                                                                            void send(
                                                                                                                text,
                                                                                                                []
                                                                                                            )
                                                                                                        }
                                                                                                        onEdit={
                                                                                                            composerText
                                                                                                        }
                                                                                                    />
                                                                                                )}
                                                                                            {!path.length &&
                                                                                                !loading && (
                                                                                                    <Welcome
                                                                                                        temporary={
                                                                                                            temporary
                                                                                                        }
                                                                                                        chats={chats.filter(
                                                                                                            (c) =>
                                                                                                                !workspace ||
                                                                                                                c.workspace_id ===
                                                                                                                    workspace.id
                                                                                                        )}
                                                                                                        model={
                                                                                                            status?.connected
                                                                                                                ? activeModel
                                                                                                                : undefined
                                                                                                        }
                                                                                                        onPick={
                                                                                                            composerText
                                                                                                        }
                                                                                                        onOpen={(id) =>
                                                                                                            void openHit(
                                                                                                                id
                                                                                                            )
                                                                                                        }
                                                                                                    />
                                                                                                )}
                                                                                        </div>
                                                                                    </div>
                                                                                </div>

                                                                                <div className="dock">
                                                                                    {!following && path.length > 0 && (
                                                                                        <IconButton
                                                                                            icon="toEnd"
                                                                                            size={18}
                                                                                            label="Jump to latest"
                                                                                            className="to-end"
                                                                                            onClick={() =>
                                                                                                setFollowing(true)
                                                                                            }
                                                                                        />
                                                                                    )}
                                                                                    {state?.chat.rewrite && (
                                                                                        <RewriteBar
                                                                                            rewrite={state.chat.rewrite}
                                                                                            may={mayWrite}
                                                                                            onOpen={() =>
                                                                                                setView("rewrite")
                                                                                            }
                                                                                            onSource={() =>
                                                                                                open(
                                                                                                    state.chat.rewrite!
                                                                                                        .from.id
                                                                                                )
                                                                                            }
                                                                                            onDo={(method, body) =>
                                                                                                void attempt(
                                                                                                    api(
                                                                                                        method,
                                                                                                        `/chats/${state.chat.id}/rewrite`,
                                                                                                        body
                                                                                                    )
                                                                                                )
                                                                                            }
                                                                                        />
                                                                                    )}
                                                                                    {state && (
                                                                                        <CommandsAtWork
                                                                                            commands={state.commands}
                                                                                            may={mayWrite}
                                                                                            onStop={(id) =>
                                                                                                void attempt(
                                                                                                    api(
                                                                                                        "POST",
                                                                                                        `/chats/${state.chat.id}/commands/${id}/stop`
                                                                                                    )
                                                                                                )
                                                                                            }
                                                                                        />
                                                                                    )}
                                                                                    {state && !running && (
                                                                                        <AgentsAtWork
                                                                                            chat={state.chat.id}
                                                                                        />
                                                                                    )}
                                                                                    {planWaits && (
                                                                                        <PlanFirstBar
                                                                                            onAccept={acceptPlan}
                                                                                        />
                                                                                    )}
                                                                                    {state && goal && (
                                                                                        <GoalBar
                                                                                            key={goal.id}
                                                                                            goal={goal}
                                                                                            running={running}
                                                                                            may={mayWrite}
                                                                                            editing={
                                                                                                aiming === state.chat.id
                                                                                            }
                                                                                            onEditing={(on) =>
                                                                                                setAiming(
                                                                                                    on
                                                                                                        ? state.chat.id
                                                                                                        : null
                                                                                                )
                                                                                            }
                                                                                            onSet={setGoal}
                                                                                            onPause={(paused) =>
                                                                                                void attempt(
                                                                                                    api(
                                                                                                        "PATCH",
                                                                                                        `/chats/${state.chat.id}/goal`,
                                                                                                        { paused }
                                                                                                    )
                                                                                                )
                                                                                            }
                                                                                            onClear={() =>
                                                                                                void attempt(
                                                                                                    api(
                                                                                                        "DELETE",
                                                                                                        `/chats/${state.chat.id}/goal`
                                                                                                    )
                                                                                                )
                                                                                            }
                                                                                        />
                                                                                    )}
                                                                                    {state &&
                                                                                        (plan ||
                                                                                            planning ===
                                                                                                state.chat.id) && (
                                                                                            <PlanBar
                                                                                                plan={
                                                                                                    plan ?? {
                                                                                                        id: "",
                                                                                                        steps: []
                                                                                                    }
                                                                                                }
                                                                                                running={running}
                                                                                                chat={
                                                                                                    mayWrite &&
                                                                                                    path.length
                                                                                                        ? state.chat.id
                                                                                                        : undefined
                                                                                                }
                                                                                                editing={
                                                                                                    planning ===
                                                                                                    state.chat.id
                                                                                                }
                                                                                                onEditing={(on) =>
                                                                                                    setPlanning(
                                                                                                        on
                                                                                                            ? state.chat
                                                                                                                  .id
                                                                                                            : null
                                                                                                    )
                                                                                                }
                                                                                            />
                                                                                        )}
                                                                                    {state && (
                                                                                        <QueueBar
                                                                                            chat={state.chat}
                                                                                            queue={state.queue}
                                                                                            running={running}
                                                                                            onError={setNotice}
                                                                                            open={view === "queue"}
                                                                                            onOpen={() =>
                                                                                                setView("queue")
                                                                                            }
                                                                                        />
                                                                                    )}
                                                                                    {!mayWrite ? (
                                                                                        <p className="no-writing">
                                                                                            {chatId
                                                                                                ? "You can read this chat, but not write in it."
                                                                                                : `You cannot start chats in this workspace${workspace?.owner ? `. It belongs to ${workspace.owner}` : ""}.`}
                                                                                        </p>
                                                                                    ) : (
                                                                                        <Composer
                                                                                            commands={commands}
                                                                                            onPalette={openPalette}
                                                                                            onChatText={importChat}
                                                                                            pasteLimit={look.pasteLimit}
                                                                                            onLook={sizeMenu}
                                                                                            key={`${guard ?? ""} ${chatId ?? "new"}`}
                                                                                            guard={guard}
                                                                                            passing={
                                                                                                state
                                                                                                    ? !!state.chat
                                                                                                          .temporary
                                                                                                    : temporary
                                                                                            }
                                                                                            chatId={chatId}
                                                                                            running={running}
                                                                                            made={madeHere.all}
                                                                                            onSend={(text, files) =>
                                                                                                send(
                                                                                                    text,
                                                                                                    files,
                                                                                                    undefined,
                                                                                                    true
                                                                                                )
                                                                                            }
                                                                                            onStop={stop}
                                                                                            onError={setNotice}
                                                                                            onCompact={compact}
                                                                                            onDetails={() =>
                                                                                                setDialog("context")
                                                                                            }
                                                                                            sendKey={look.sendKey}
                                                                                            size={sizeNow}
                                                                                            blind={
                                                                                                activeModel?.vision ===
                                                                                                false
                                                                                            }
                                                                                        >
                                                                                            {mayChange && (
                                                                                                <ModelPicker
                                                                                                    label="Model"
                                                                                                    placeholder={
                                                                                                        status
                                                                                                            ? "Choose a model"
                                                                                                            : "Looking for models…"
                                                                                                    }
                                                                                                    models={models}
                                                                                                    value={
                                                                                                        activeModel?.id ??
                                                                                                        wantedModel
                                                                                                    }
                                                                                                    ask={askModel}
                                                                                                    onOpen={loadStatus}
                                                                                                    onManage={
                                                                                                        mayLoad
                                                                                                            ? () =>
                                                                                                                  setManaging(
                                                                                                                      true
                                                                                                                  )
                                                                                                            : undefined
                                                                                                    }
                                                                                                    onChange={(
                                                                                                        model
                                                                                                    ) =>
                                                                                                        chatId
                                                                                                            ? void attempt(
                                                                                                                  api(
                                                                                                                      "PATCH",
                                                                                                                      `/chats/${chatId}`,
                                                                                                                      {
                                                                                                                          model
                                                                                                                      }
                                                                                                                  )
                                                                                                              )
                                                                                                            : setNewModel(
                                                                                                                  model
                                                                                                              )
                                                                                                    }
                                                                                                />
                                                                                            )}
                                                                                            {mayChange &&
                                                                                                !settings?.fixed
                                                                                                    ?.reasoning_effort && (
                                                                                                    <EffortButton
                                                                                                        model={
                                                                                                            activeModel
                                                                                                        }
                                                                                                        wanted={
                                                                                                            wantedEffort
                                                                                                        }
                                                                                                        onChange={
                                                                                                            setEffort
                                                                                                        }
                                                                                                        onSettings={() =>
                                                                                                            openSettings(
                                                                                                                "Model and prompt\nReasoning effort",
                                                                                                                "defaults"
                                                                                                            )
                                                                                                        }
                                                                                                    />
                                                                                                )}
                                                                                            {mayChange &&
                                                                                                me.computer && (
                                                                                                    <AccessButton
                                                                                                        workspace={
                                                                                                            workspace
                                                                                                        }
                                                                                                        chat={
                                                                                                            state?.chat ??
                                                                                                            null
                                                                                                        }
                                                                                                        place={
                                                                                                            state
                                                                                                                ? state.chat
                                                                                                                : newPlace
                                                                                                        }
                                                                                                        home={
                                                                                                            (state
                                                                                                                ? state
                                                                                                                      .chat
                                                                                                                      .mount_id
                                                                                                                : newPlace?.mount_id) ??
                                                                                                            null
                                                                                                        }
                                                                                                        chosen={
                                                                                                            newAccess
                                                                                                        }
                                                                                                        onSettings={() => {
                                                                                                            const at =
                                                                                                                state
                                                                                                                    ? state.chat
                                                                                                                    : newPlace;

                                                                                                            const id =
                                                                                                                at?.folder_id ??
                                                                                                                at?.mount_id;

                                                                                                            setPlacing(
                                                                                                                id
                                                                                                                    ? {
                                                                                                                          properties:
                                                                                                                              id
                                                                                                                      }
                                                                                                                    : "settings"
                                                                                                            );
                                                                                                        }}
                                                                                                        onChange={(
                                                                                                            mount,
                                                                                                            access
                                                                                                        ) =>
                                                                                                            chatId
                                                                                                                ? void attempt(
                                                                                                                      api(
                                                                                                                          "PATCH",
                                                                                                                          `/chats/${chatId}`,
                                                                                                                          {
                                                                                                                              access: {
                                                                                                                                  [mount]:
                                                                                                                                      access
                                                                                                                              }
                                                                                                                          }
                                                                                                                      )
                                                                                                                  )
                                                                                                                : setNewAccess(
                                                                                                                      (
                                                                                                                          old
                                                                                                                      ) => ({
                                                                                                                          ...old,
                                                                                                                          [mount]:
                                                                                                                              access
                                                                                                                      })
                                                                                                                  )
                                                                                                        }
                                                                                                    />
                                                                                                )}
                                                                                            {mayChange &&
                                                                                                me.computer && (
                                                                                                    <WebButton
                                                                                                        chat={
                                                                                                            state?.chat ??
                                                                                                            null
                                                                                                        }
                                                                                                        chosen={
                                                                                                            newServers
                                                                                                        }
                                                                                                        onChange={(
                                                                                                            servers
                                                                                                        ) =>
                                                                                                            chatId
                                                                                                                ? void attempt(
                                                                                                                      api(
                                                                                                                          "PATCH",
                                                                                                                          `/chats/${chatId}`,
                                                                                                                          {
                                                                                                                              servers
                                                                                                                          }
                                                                                                                      )
                                                                                                                  )
                                                                                                                : setNewServers(
                                                                                                                      servers
                                                                                                                  )
                                                                                                        }
                                                                                                    />
                                                                                                )}
                                                                                            {settings &&
                                                                                                mayChange &&
                                                                                                me.computer && (
                                                                                                    <ApprovalButton
                                                                                                        value={
                                                                                                            state
                                                                                                                ? (state
                                                                                                                      .chat
                                                                                                                      .overrides
                                                                                                                      .approval ??
                                                                                                                  settings.approval)
                                                                                                                : (newApproval ??
                                                                                                                  settings.approval)
                                                                                                        }
                                                                                                        onSettings={() =>
                                                                                                            openSettings(
                                                                                                                "Approval of tool calls"
                                                                                                            )
                                                                                                        }
                                                                                                        onChange={(
                                                                                                            approval
                                                                                                        ) =>
                                                                                                            chatId
                                                                                                                ? void attempt(
                                                                                                                      api(
                                                                                                                          "PATCH",
                                                                                                                          `/chats/${chatId}`,
                                                                                                                          {
                                                                                                                              overrides:
                                                                                                                                  {
                                                                                                                                      approval
                                                                                                                                  }
                                                                                                                          }
                                                                                                                      )
                                                                                                                  )
                                                                                                                : setNewApproval(
                                                                                                                      approval
                                                                                                                  )
                                                                                                        }
                                                                                                    />
                                                                                                )}
                                                                                            {state?.working && (
                                                                                                <span
                                                                                                    className="working"
                                                                                                    role="status"
                                                                                                >
                                                                                                    <span className="spinner" />
                                                                                                    <span>
                                                                                                        {state.working
                                                                                                            .total
                                                                                                            ? `${running ? "Post processing goes on after this reply" : state.working.what || "Post processing"} · ${state.working.done} of ${state.working.total}`
                                                                                                            : state
                                                                                                                  .working
                                                                                                                  .what}
                                                                                                    </span>
                                                                                                    <IconButton
                                                                                                        icon="close"
                                                                                                        size={13}
                                                                                                        label="Stop this work in the background"
                                                                                                        onClick={() =>
                                                                                                            void attempt(
                                                                                                                api(
                                                                                                                    "DELETE",
                                                                                                                    `/chats/${chatId}/post-process`
                                                                                                                )
                                                                                                            )
                                                                                                        }
                                                                                                    />
                                                                                                </span>
                                                                                            )}
                                                                                        </Composer>
                                                                                    )}
                                                                                </div>
                                                                            </div>

                                                                            {changing && changed && (
                                                                                <EditPicture
                                                                                    key={changing.tag}
                                                                                    tag={changing.tag}
                                                                                    message={changed}
                                                                                    plugins={
                                                                                        (chatPlugins ?? plugins)
                                                                                            ?.plugins ?? NO_PLUGINS
                                                                                    }
                                                                                    actions={actions}
                                                                                    onClose={stopChanging}
                                                                                />
                                                                            )}
                                                                        </WholeContext.Provider>
                                                                    </LibraryContext.Provider>
                                                                </AskContext.Provider>
                                                            </CommandContext.Provider>
                                                        </ChatsContext.Provider>
                                                    </PictureToolsContext.Provider>
                                                </EditContext.Provider>
                                            </MadeContext.Provider>
                                        </WriteContext.Provider>
                                    </DeleteContext.Provider>

                                    {panelBlock && panelMessage && (
                                        <SidePanel
                                            message={panelMessage}
                                            id={panelBlock.id}
                                            plugins={(chatPlugins ?? plugins)?.plugins ?? NO_PLUGINS}
                                            actions={actions}
                                            onClose={() => setView(null)}
                                        />
                                    )}
                                    {shownView && (
                                        <Inspector
                                            motion={look.motion}
                                            key={
                                                shownView === "settings" ||
                                                shownView === "library" ||
                                                shownView === "made" ||
                                                shownView === "rewrite"
                                                    ? shownView
                                                    : "other"
                                            }
                                            view={shownView}
                                            onClose={() => setView(null)}
                                            onPopOut={
                                                shownView === "settings"
                                                    ? () => {
                                                          setAllSettings(place.current);
                                                          setView(null);
                                                      }
                                                    : undefined
                                            }
                                        >
                                            {shownView === "session" && (
                                                <SessionView
                                                    chat={state?.chat ?? null}
                                                    fresh={
                                                        !chatId && me.computer
                                                            ? {
                                                                  servers: newServers,
                                                                  overrides: { tool_policy: newPolicy }
                                                              }
                                                            : null
                                                    }
                                                    memories={state?.memories ?? []}
                                                    remembers={
                                                        !!workspace?.memory_levels.includes("chat") ||
                                                        (!!workspace?.memory_on && !!state && keepsApart(state.chat))
                                                    }
                                                    onMemories={() =>
                                                        showMemories(
                                                            state ? { kind: "chat", id: state.chat.id } : undefined
                                                        )
                                                    }
                                                    path={path}
                                                    model={activeModel}
                                                    size={sizeNow}
                                                    onDetails={() => setDialog("context")}
                                                    onCompact={compact}
                                                    onTools={() => openSettings("Tools")}
                                                    onGoTo={goTo}
                                                    onUnpin={actions.pin}
                                                    onSave={(changes) =>
                                                        chatId
                                                            ? attempt(api("PATCH", `/chats/${chatId}`, changes))
                                                            : chooseTools(changes)
                                                    }
                                                />
                                            )}
                                            {shownView === "chat" &&
                                                (state && !mayChange ? (
                                                    <p className="page hint">
                                                        Only someone with full access to this chat can change its
                                                        settings.
                                                    </p>
                                                ) : state ? (
                                                    settings && (
                                                        <ChatView
                                                            key={state.chat.id}
                                                            models={models}
                                                            look={look}
                                                            onLook={changeLook}
                                                            plugins={chatPlugins}
                                                            general={pluginsThere}
                                                            onPlugins={setChatPlugins}
                                                            onAll={() =>
                                                                openSettings(null, me.admin ? "defaults" : "general")
                                                            }
                                                            level={{
                                                                settings,
                                                                chat: state.chat,
                                                                home,
                                                                usualModel,
                                                                here: true,
                                                                onSave: () => {},
                                                                onSaveChat: (changes) =>
                                                                    void attempt(
                                                                        api("PATCH", `/chats/${state.chat.id}`, changes)
                                                                    )
                                                            }}
                                                        />
                                                    )
                                                ) : (
                                                    <div className="page set-up">
                                                        <p className="hint">
                                                            These belong to one chat. You can set them before the first
                                                            message: the chat then stands in the list already, and what
                                                            you typed stays in the box.
                                                        </p>
                                                        {!chatId && (
                                                            <button type="button" onClick={() => void setUp()}>
                                                                Set up this chat
                                                            </button>
                                                        )}
                                                    </div>
                                                ))}
                                            {shownView === "notes" && (
                                                <NotesPanel
                                                    live={state?.compacting ?? null}
                                                    message={
                                                        path.find((m) => m.id === shownNotes && m.compact) ??
                                                        path.findLast((m) => m.compact)
                                                    }
                                                    onStop={running ? undefined : stopNotes}
                                                    onGoTo={goTo}
                                                />
                                            )}
                                            {shownView === "library" && workspace?.owner && (
                                                <div className="page">
                                                    <p className="hint">
                                                        This workspace belongs to {workspace.owner}, and only they see
                                                        its Library. Yours are in your own workspaces.
                                                    </p>
                                                </div>
                                            )}
                                            {shownView === "library" && workspace?.owner === null && (
                                                <LibraryView
                                                    onPictures={() => allPictures("library")}
                                                    onWorkspaces={setWorkspaces}
                                                    length={activeModel?.context_length}
                                                    settings={settings}
                                                    key={workspace.id}
                                                    workspace={workspace}
                                                    others={workspaces.filter(
                                                        (w) => w.owner === null && w.id !== workspace.id
                                                    )}
                                                    open={libraryItem}
                                                    onOpen={setLibraryItem}
                                                    stamp={libraryStamp}
                                                    chat={state?.chat ?? null}
                                                    onSaveChat={(changes) =>
                                                        void attempt(api("PATCH", `/chats/${chatId}`, changes))
                                                    }
                                                    onError={setNotice}
                                                    onConfirm={setConfirm}
                                                    onChat={(id) => {
                                                        if (narrow()) {
                                                            setView(null);
                                                        }

                                                        void openHit(id);
                                                    }}
                                                    onEdit={editIn}
                                                />
                                            )}
                                            {shownView === "made" && (
                                                <MadeView
                                                    onAll={() => allPictures()}
                                                    chat={state?.chat.id ?? null}
                                                    workspace={state?.chat.temporary ? null : (workspace?.id ?? null)}
                                                    path={path}
                                                    onGoTo={(id, message) => {
                                                        if (narrow()) {
                                                            setView(null);
                                                        }

                                                        void openHit(id, message);
                                                    }}
                                                    onEdit={editIn}
                                                    onUse={chatId && mayWrite ? bringPicture : undefined}
                                                />
                                            )}
                                            {shownView === "agents" && (
                                                <div className="page">
                                                    {agentsList?.() ?? (
                                                        <p className="hint">
                                                            Sub-agents belong to one chat. Open one to see its own.
                                                        </p>
                                                    )}
                                                </div>
                                            )}
                                            {shownView === "tasks" && (
                                                <TasksView
                                                    workspace={workspace?.id ?? null}
                                                    onOpen={(id, message) => {
                                                        if (narrow()) {
                                                            setView(null);
                                                        }

                                                        void openHit(id, message);
                                                    }}
                                                    onFile={openInLibrary}
                                                    onSettings={() =>
                                                        openSettings("Files\nDescribe the files of the Library")
                                                    }
                                                    onError={setNotice}
                                                />
                                            )}
                                            {shownView === "queue" &&
                                                (state ? (
                                                    <QueuePanel
                                                        chat={state.chat}
                                                        queue={state.queue}
                                                        running={running}
                                                        onError={setNotice}
                                                    />
                                                ) : (
                                                    <p className="page hint">A queue belongs to one chat.</p>
                                                ))}
                                            {shownView === "aside" &&
                                                (aside ? (
                                                    <AsideView
                                                        key={aside}
                                                        id={aside}
                                                        base={actions}
                                                        look={look}
                                                        models={models}
                                                        plugins={(chatPlugins ?? plugins)?.plugins ?? NO_PLUGINS}
                                                        onNotice={setNotice}
                                                        onGone={() => forgetAside(chatId!)}
                                                        onSend={(text, context, about) =>
                                                            attempt(
                                                                api("POST", `/chats/${aside}/send`, {
                                                                    text,
                                                                    context,
                                                                    about
                                                                })
                                                            )
                                                        }
                                                        onStop={() => void attempt(api("POST", `/chats/${aside}/stop`))}
                                                        onKeep={() => endAside(true)}
                                                        onEnd={() => endAside(false)}
                                                    />
                                                ) : (
                                                    <p className="page hint">
                                                        Type /aside and a question to ask something without adding it to
                                                        the chat.
                                                    </p>
                                                ))}
                                            {shownView === "settings" && allProps && (
                                                <SettingsDialog
                                                    onAdmin={openAdmin}
                                                    docked
                                                    start={place.current.start}
                                                    scope={place.current.scope}
                                                    onClose={() => setView(null)}
                                                    {...allProps}
                                                />
                                            )}
                                            {shownView === "rewrite" && state?.chat.rewrite && (
                                                <RewriteView
                                                    key={state.chat.id}
                                                    chat={state.chat}
                                                    may={mayWrite}
                                                    onGo={(id) => void goTo(id)}
                                                    onNotice={setNotice}
                                                />
                                            )}
                                            {shownView === "appearance" && (
                                                <AppearancePage
                                                    look={look}
                                                    onChange={changeLook}
                                                    onAll={() => openSettings("Colours and theme")}
                                                />
                                            )}
                                        </Inspector>
                                    )}
                                </main>
                            </div>
                        )}
                        <Alerts
                            chats={chats}
                            texts={newTexts}
                            links={linkNews}
                            updates={updates}
                            onError={setNotice}
                            onLink={showVisits}
                            onTexts={(source) => showTexts({ source })}
                            onOpen={(id) => {
                                if (id !== chatId || cover) {
                                    open(id);
                                }

                                if (narrow()) {
                                    setView(null);
                                }

                                setFollowing(true);
                            }}
                        />
                        {agentsPeek && shownView !== "agents" && !cover && agentsList && (
                            <AgentsDrop onHover={peekAgents} onClose={() => setAgentsPeek(false)}>
                                {agentsList(() => showAgents())}
                            </AgentsDrop>
                        )}
                        {!alone && (
                            <Rail
                                rewriting={!!state?.chat.rewrite}
                                agents={
                                    family && agents.length && !cover
                                        ? {
                                              count: agents.length,
                                              busy: agents.some((a) => a.running),
                                              onHover: peekAgents
                                          }
                                        : null
                                }
                                work={work}
                                made={
                                    !(chatPlugins ?? plugins)?.plugins.some((p) => p.ready && p.overview)
                                        ? "none"
                                        : path.some((m) => m.extras?.some((e) => e.status === "running"))
                                          ? "working"
                                          : "there"
                                }
                                aside={!!aside}
                                notes={state?.compacting ? "writing" : notesAt ? "there" : "none"}
                                queued={state?.queue.length ?? 0}
                                monitor={cover === "monitor"}
                                onMonitor={toggleMonitor}
                                view={view === "visual" && !panelBlock ? null : view}
                                visual={!!anyBlock}
                                onView={(v) => {
                                    if (cover) {
                                        open(chatId);
                                        setView(v ?? view);
                                    } else {
                                        setView(v);
                                    }
                                }}
                                onVisual={() => {
                                    if (cover) {
                                        open(chatId);
                                    }

                                    setView("visual");
                                }}
                                onSettings={() => {
                                    if (docked) {
                                        setView(null);
                                    } else {
                                        openSettings();
                                    }
                                }}
                                onPalette={() => openPalette(">")}
                            />
                        )}

                        <PictureToolsContext.Provider value={pictureTools}>
                            <PictureViewer
                                own
                                acts={pictureActs}
                                attachable={mayWrite && !alone}
                                onLeave={backToChat}
                                made={madeAll}
                                onEdit={edits?.edit}
                                onUse={chatId && mayWrite ? bringPicture : undefined}
                                blind={activeModel?.vision === false}
                                onError={setNotice}
                                onAsk={
                                    chatId && mayWrite
                                        ? (text, files, context) => {
                                              backToChat();
                                              return send(text, files, context, true);
                                          }
                                        : undefined
                                }
                            />
                        </PictureToolsContext.Provider>
                        {soon && !notice && (
                            <div className="toast" role="status">
                                {workspace.locks_by === "away" ? (
                                    <>
                                        “{workspace.name}” locks in a minute, as nobody seems to be here.{" "}
                                        <button type="button" className="link" onClick={stay}>
                                            Stay
                                        </button>
                                    </>
                                ) : (
                                    `“${workspace.name}” asks for its password again in a minute. What you typed is kept.`
                                )}
                            </div>
                        )}
                        {settings && me.computer && !notice && !soon && (
                            <Unfinished
                                stamp={workspaces.map((w) => `${w.id}${w.locked}`).join()}
                                byItself={settings.finish_jobs}
                                onOpen={open}
                                onNotice={setNotice}
                            />
                        )}
                        {notice && (
                            <div className="toast" role="alert">
                                {notice}
                                <IconButton icon="close" label="Dismiss" onClick={() => setNotice(null)} />
                            </div>
                        )}
                        {allSettings && allProps && (
                            <SettingsDialog
                                onAdmin={openAdmin}
                                key={allSettings.start}
                                start={allSettings.start}
                                scope={allSettings.scope}
                                onClose={() => setAllSettings(null)}
                                {...allProps}
                                onDock={() => {
                                    if (cover) {
                                        open(chatId);
                                    }

                                    setView("settings");
                                    setAllSettings(null);
                                }}
                            />
                        )}
                        {palette && (
                            <Palette
                                start={palette.start}
                                commands={commands()}
                                chats={chats}
                                selected={palette.marked}
                                chat={state?.chat ?? null}
                                onChat={(changes) => void attempt(api("PATCH", `/chats/${chatId}`, changes))}
                                onError={fail}
                                onClose={() => setPalette(null)}
                                onOpenChat={(id, message) => {
                                    setAllSettings(null);
                                    void openHit(id, message);
                                }}
                                onSetting={(section, label) => openSettings(`${section}\n${label}`)}
                                settings={
                                    settings && (
                                        <>
                                            <SettingsGroups
                                                level={{
                                                    settings,
                                                    chat: null,
                                                    home: null,
                                                    here: false,
                                                    onSave: () => {},
                                                    onSaveChat: () => {}
                                                }}
                                                models={models}
                                                look={look}
                                                onLook={() => {}}
                                            />
                                            <AppearanceGroups look={look} onChange={() => {}} />
                                            <ServerNames settings={settings} onSave={() => {}} />
                                            <MonitorSettings settings={settings} onSave={() => {}} />
                                            <PluginGroups list={plugins} onList={() => {}} />
                                        </>
                                    )
                                }
                            />
                        )}
                        {managing && settings && (
                            <ModelsDialog
                                models={models}
                                settings={settings}
                                loading={status?.loading ?? null}
                                onClose={() => setManaging(false)}
                                onChanged={() => {
                                    loadStatus();
                                    api<Settings>("GET", "/settings").then(setSettings, () => {});
                                }}
                            />
                        )}
                        {state && rewriting?.chat === state.chat.id && (
                            <RewriteDialog
                                chat={state.chat}
                                start={rewriting.text}
                                onClose={() => setRewriting(null)}
                                onMade={(fork) => {
                                    setRewriting(null);
                                    loadChats();
                                    open(fork);
                                    setView("rewrite");
                                }}
                            />
                        )}
                        {command && chatId && (
                            <CommandWindow chat={chatId} id={command} may={mayWrite} onClose={() => setCommand(null)} />
                        )}
                        {retitling && (
                            <TitleDialog
                                chat={retitling}
                                onRename={(title) => rename(retitling, title)}
                                onClose={() => setRetitling(null)}
                            />
                        )}
                        {!!importing.length && (
                            <ImportDialog files={importing} onImport={runImport} onClose={() => setImporting([])} />
                        )}
                        {exporting && (
                            <ExportDialog
                                key={exporting.id}
                                id={exporting.id}
                                name={exporting.name}
                                onClose={() => setExporting(null)}
                            />
                        )}
                        {placing === "settings" ? (
                            workspace && (
                                <WorkspaceDialog
                                    key={workspace.id}
                                    models={models}
                                    plugins={plugins}
                                    workspace={workspace}
                                    general={settings?.system_prompt ?? ""}
                                    onWorkspaces={(all) => {
                                        setWorkspaces(all);
                                        loadChats();
                                    }}
                                    onLook={() => {
                                        setPlacing(null);
                                        openSettings("Where it counts");
                                    }}
                                    onConfirm={setConfirm}
                                    others={workspaces.filter(
                                        (w) => w.id !== workspace.id && w.owner === null && !w.locked
                                    )}
                                    onRemoved={(to) => {
                                        setPlacing(null);
                                        setWorkspaceId(to || FIRST);
                                        loadChats();
                                    }}
                                    onClose={() => setPlacing(null)}
                                />
                            )
                        ) : placing === "mount" ? (
                            workspace && (
                                <MountDialog
                                    workspace={workspace}
                                    onDone={setWorkspaces}
                                    onClose={() => setPlacing(null)}
                                />
                            )
                        ) : placing && "properties" in placing ? (
                            propertiesOf && homeOf ? (
                                <ChatProperties
                                    chat={propertiesOf}
                                    workspace={homeOf}
                                    onChanged={loadChats}
                                    onMemories={
                                        propertiesOf.id === chatId
                                            ? () => {
                                                  setPlacing(null);
                                                  showMemories({ kind: "chat", id: propertiesOf.id });
                                              }
                                            : undefined
                                    }
                                    onClose={() => setPlacing(null)}
                                />
                            ) : (
                                workspace && (
                                    <PropertiesDialog
                                        key={placing.properties}
                                        workspace={workspace}
                                        id={placing.properties}
                                        chats={chats}
                                        general={settings?.system_prompt ?? ""}
                                        onWorkspaces={setWorkspaces}
                                        onExplore={(id) => places.explore(workspace.mounts.find((m) => m.id === id)!)}
                                        onMemories={() => {
                                            const kind = workspace.mounts.some((m) => m.id === placing.properties)
                                                ? "mount"
                                                : "folder";

                                            setPlacing(null);
                                            showMemories({ kind, id: placing.properties });
                                        }}
                                        onClose={() => setPlacing(null)}
                                        onRemove={() => {
                                            const m = workspace.mounts.find((x) => x.id === placing.properties);

                                            setPlacing(null);

                                            if (m) {
                                                places.unmount(m);
                                            } else {
                                                places.remove(
                                                    workspace.folders.find((f) => f.id === placing.properties)!
                                                );
                                            }
                                        }}
                                    />
                                )
                            )
                        ) : placing && "share" in placing ? (
                            <ShareDialog
                                kind={placing.share}
                                id={placing.id}
                                name={placing.name}
                                visits={placing.visits}
                                onClose={() => setPlacing(null)}
                            />
                        ) : placing && "what" in placing ? (
                            <MoveDialog
                                what={placing.what}
                                workspaces={workspaces}
                                onMove={placing.move}
                                onClose={() => setPlacing(null)}
                            />
                        ) : (
                            placing && (
                                <NameDialog
                                    key={placing.title}
                                    title={placing.title}
                                    start={placing.start}
                                    action={placing.action}
                                    onSave={placing.save}
                                    onClose={() => setPlacing((now) => (now === placing ? null : now))}
                                />
                            )
                        )}
                        {deleting && (
                            <DeleteChat
                                chat={deleting}
                                agents={chats.some((k) => k.parent_id === deleting.id)}
                                onDelete={(files) => deleteChat(deleting, files)}
                                onClose={() => setDeleting(null)}
                            />
                        )}
                        {confirm && <Confirm request={confirm} onClose={() => setConfirm(null)} />}
                        {dialog === "context" && state && (
                            <ContextDialog chatId={state.chat.id} onClose={() => setDialog(null)} models={models} />
                        )}
                    </div>
                </ContextMenus>
            </LookContext.Provider>
        </LookPlaceContext.Provider>
    );
}
