import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { applyAppearance, readAppearance, rememberedAppearance, type Appearance } from "./appearance";
import { Composer } from "./Composer";
import { ContextDialog } from "./ContextDialog";
import { MessageView, type MessageActions } from "./MessageView";
import { ServersDialog } from "./ServersDialog";
import { ChatPanel, ModelSelect, SettingsDialog } from "./SettingsDialogs";
import { Sidebar } from "./Sidebar";
import { activePath, versionsOf } from "./tree";
import { findBlock, SidePanel } from "./SidePanel";
import type { Attachment, Chat, ChatSize, Settings, Status } from "./types";
import { Confirm, IconButton, Menu, type ConfirmRequest } from "./ui";
import { useChat } from "./useChat";

const chatInUrl = () => location.hash.match(/^#\/chat\/(\w+)$/)?.[1] ?? null;
const NO_VERSIONS: string[] = [];

/** Here the chat list lies over the chat, so it closes once a chat is chosen. */
const narrow = () => innerWidth <= 720;

export function App() {
  const [chatId, setChatId] = useState(chatInUrl);
  const [chats, setChats] = useState<Chat[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [newModel, setNewModel] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const [dialog, setDialog] = useState<"settings" | "context" | "tools" | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(() => localStorage.getItem("sidebar") !== "closed" && !narrow());
  const [look, setLook] = useState(rememberedAppearance);
  const [chatPanel, setChatPanel] = useState(false);
  const [following, setFollowing] = useState(true);
  const [panel, setPanel] = useState<{ message: string; id: string } | null>(null);
  const [target, setTarget] = useState<string | null>(null);
  const [size, setSize] = useState<ChatSize | null>(null);
  const scroller = useRef<HTMLDivElement>(null);

  // --- navigation and data ---

  const open = useCallback((id: string | null) => {
    location.hash = id ? `/chat/${id}` : "/";
    setChatId(id);
    setPanel(null);
    setEditing(null);
    setFollowing(true);
  }, []);
  useEffect(() => {
    const onHash = () => { setChatId(chatInUrl()); setPanel(null); setEditing(null); setFollowing(true); };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const fail = useCallback((error: unknown) => { setNotice(error instanceof Error ? error.message : String(error)); return false; }, []);
  const attempt = useCallback((work: Promise<unknown>) => work.then(() => true, fail), [fail]);
  const newest = useRef(0);
  const loadChats = useCallback(() => {
    // Answers can arrive out of order, and an old one would bring back a finished state.
    const mine = ++newest.current;
    api<Chat[]>("GET", "/chats").then((list) => { if (mine === newest.current) setChats(list); }, () => {});
  }, []);
  const loadStatus = useCallback(() => { api<Status>("GET", "/status").then(setStatus, () => {}); }, []);

  const { state, online } = useChat(chatId, { onNotice: setNotice, onChange: loadChats, onGone: () => { open(null); loadChats(); } });

  useEffect(() => {
    loadChats();
    api<Settings>("GET", "/settings").then((s) => {
      setSettings(s);
      if (Object.keys(s.appearance).length) setLook(readAppearance(s.appearance));
    }, fail);
  }, [loadChats, fail]);
  useEffect(() => {
    loadStatus();
    const timer = setInterval(() => !document.hidden && loadStatus(), status?.connected ? 15000 : 5000);
    return () => clearInterval(timer);
  }, [loadStatus, status?.connected]);
  // A reply in another chat finishes without an event here.
  const othersRunning = chats.some((c) => c.running && c.id !== chatId);
  useEffect(() => {
    if (!othersRunning) return;
    const timer = setInterval(loadChats, 2000);
    return () => clearInterval(timer);
  }, [othersRunning, loadChats]);

  useLayoutEffect(() => {
    applyAppearance(look);
    localStorage.setItem("appearance", JSON.stringify(look));
  }, [look]);
  const saving = useRef<number | undefined>(undefined);
  const changeLook = (next: Appearance) => {
    setLook(next);
    clearTimeout(saving.current);
    saving.current = window.setTimeout(() => void attempt(api("PATCH", "/settings", { appearance: next })), 400);
  };
  useEffect(() => localStorage.setItem("sidebar", sidebarOpen ? "open" : "closed"), [sidebarOpen]);
  useEffect(() => { document.title = state ? `${state.chat.title} · CalHarness` : "CalHarness"; }, [state?.chat.title, state === null]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), 8000);
    return () => clearTimeout(timer);
  }, [notice]);

  // --- messages ---

  const messages = state?.messages;
  const path = useMemo(() => activePath(messages ?? [], state?.chat.active_leaf_id ?? null), [messages, state?.chat.active_leaf_id]);
  // Versions depend on the shape of the tree, not on text that changes with every token.
  const shape = messages?.map((m) => m.id).join() ?? "";
  const versions = useMemo(() => versionsOf(messages ?? []), [shape]);
  const running = !!state?.running;

  const actions = useMemo<MessageActions>(() => ({
    edit: (m, texts, regenerate) => attempt(api("PATCH", `/messages/${m.id}`, { texts, regenerate })),
    regenerate: (m, model) => { setFollowing(true); void attempt(api("POST", `/messages/${m.id}/regenerate`, { model })); },
    resume: (m) => { setFollowing(true); void attempt(api("POST", `/messages/${m.id}/continue`)); },
    undoContinue: (m) => void attempt(api("POST", `/messages/${m.id}/undo-continue`)),
    activate: (id) => void attempt(api("POST", `/messages/${id}/activate`)),
    branch: (m) => void attempt(api<Chat>("POST", `/messages/${m.id}/branch`).then((c) => open(c.id))),
    remove: (m) => setConfirm({
      title: "Delete this message?", action: "Delete",
      text: "Everything below it is deleted too. Other versions are kept. This cannot be undone.",
      run: () => void attempt(api("DELETE", `/messages/${m.id}`)),
    }),
    setEditing,
    decide: (chat, call_id, decision) => attempt(api("POST", `/chats/${chat}/approve`, { call_id, decision })),
    send: (text, context) => sendRef.current(text, [], context),
    openPanel: (block) => { setPanel(block); if (block) setChatPanel(false); },
    openLink: (url) => {
      let target: URL | null = null;
      try { target = new URL(url); } catch { /* handled below */ }
      if (!target || !["http:", "https:"].includes(target.protocol)) return setNotice(`This link was not opened. Only web addresses are allowed: ${url || "(empty)"}`);
      const { href, host } = target;
      setConfirm({ title: `Open ${host}?`, text: href, action: "Open", safe: true, run: () => void window.open(href, "_blank", "noopener,noreferrer") });
    },
    notify: setNotice,
  }), [attempt, open]);

  const send = async (text: string, attachments: Attachment[], context?: string) => {
    setFollowing(true);
    try {
      let id = chatId;
      if (!id) id = (await api<Chat>("POST", "/chats", newModel ? { model: newModel } : {})).id;
      await api("POST", `/chats/${id}/send`, { text, context, attachments });
      if (!chatId) open(id);
      return true;
    } catch (error) {
      return fail(error);
    }
  };
  const sendRef = useRef(send);
  sendRef.current = send;
  const stop = useCallback(() => { if (chatId) void attempt(api("POST", `/chats/${chatId}/stop`)); }, [chatId, attempt]);
  const newChat = useCallback(() => { open(null); requestAnimationFrame(() => document.getElementById("composer")?.focus()); }, [open]);

  // --- size, search and files ---

  const model = state?.chat.model ?? "";
  useEffect(() => {
    if (!chatId || running) return;
    let current = true;
    api<ChatSize>("GET", `/chats/${chatId}/size`).then((s) => { if (current) setSize(s); }, () => {});
    return () => { current = false; };
  }, [chatId, running, path, state?.chat, settings, model]);
  useEffect(() => setSize(null), [chatId]);

  const openHit = async (chat: string, message?: string) => {
    // The match can be in a version that is not in view.
    if (message && !(await attempt(api("POST", `/messages/${message}/activate`)))) return;
    if (chat !== chatId) open(chat);
    if (message) setFollowing(false);
    setTarget(message ?? null);
  };
  useEffect(() => {
    const el = target && document.querySelector(`[data-message-id="${target}"]`);
    if (!el) return;
    setFollowing(false);
    el.scrollIntoView({ block: "start" });
    el.classList.add("found");
    setTarget(null);
    setTimeout(() => el.classList.remove("found"), 2500);
  }, [target, path]);

  const importChat = (file: File) => void attempt(
    file.text().then((text) => {
      let data: unknown;
      try { data = JSON.parse(text); } catch { throw new Error(`${file.name} is not a chat exported from CalHarness.`); }
      return api<Chat>("POST", "/chats/import", data);
    }).then((chat) => open(chat.id)));
  const exportChat = (kind: string) => {
    const link = document.createElement("a");
    link.href = `/api/chats/${chatId}/export.${kind}`;
    link.download = "";
    link.click();
  };
  const panelMessage = panel ? path.find((m) => m.id === panel.message) : undefined;
  const panelBlock = panel && findBlock(panelMessage, panel.id) ? panel : null;

  // --- scrolling: follow new text only while the reader is at the end ---

  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && following) el.scrollTop = el.scrollHeight;
  }, [path, following]);
  const onScroll = () => {
    const el = scroller.current!;
    setFollowing(el.scrollHeight - el.scrollTop - el.clientHeight < 60);
  };

  // --- keyboard ---

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (document.querySelector("dialog[open]")) return;
      if (e.key === "Escape" && running) return stop();
      if (!e.altKey || e.ctrlKey || e.metaKey) return;
      const last = path.at(-1);
      if (e.key.toLowerCase() === "n") newChat();
      else if (e.key.toLowerCase() === "r" && last && !running) actions.regenerate(last);
      else if (e.key === "ArrowUp" && !running) setEditing(path.findLast((m) => m.role === "user")?.id ?? null);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [running, path, actions, stop, newChat]);

  const models = status?.models ?? [];
  const loading = !!chatId && !state;
  const noneLoaded = status?.connected && models.length > 0 && models.every((m) => m.loaded === false);

  return (
    <div className={`app ${sidebarOpen ? "" : "no-sidebar"}`}>
      <div className="rail" role="toolbar" aria-label="App" aria-orientation="vertical">
        <IconButton icon="chats" size={19} label={sidebarOpen ? "Hide chats" : "Show chats"} aria-pressed={sidebarOpen} onClick={() => setSidebarOpen(!sidebarOpen)} />
        {!sidebarOpen && <IconButton icon="plus" size={19} label="New chat (Alt+N)" onClick={newChat} />}
        <IconButton icon="tools" size={19} label="Tools" onClick={() => setDialog("tools")} />
        <IconButton icon="gear" size={19} label="Settings" onClick={() => setDialog("settings")} />
      </div>
      {sidebarOpen && (
        <Sidebar chats={chats} current={chatId} onOpen={(id, message) => { if (narrow()) setSidebarOpen(false); void openHit(id, message); }} onImport={importChat} onNew={() => { if (narrow()) setSidebarOpen(false); newChat(); }} grouped={look.groupChats}
          onRename={(c, title) => void attempt(api("PATCH", `/chats/${c.id}`, { title }).then(loadChats))}
          onPin={(c) => void attempt(api("PATCH", `/chats/${c.id}`, { pinned: !c.pinned }).then(loadChats))}
          onDelete={(c) => setConfirm({
            title: "Delete this chat?", action: "Delete", text: `“${c.title}” and all its versions are deleted. This cannot be undone.`,
            run: () => void attempt(api("DELETE", `/chats/${c.id}`).then(() => { if (c.id === chatId) open(null); loadChats(); })),
          })} />
      )}
      <main>
        <header className="topbar">
          <h1>{state?.chat.title ?? (loading ? "" : "New chat")}</h1>
          <ModelSelect label="Model" models={models} empty="Loaded model" value={state ? state.chat.model ?? "" : newModel}
            onChange={(model) => chatId ? void attempt(api("PATCH", `/chats/${chatId}`, { model: model || null })) : setNewModel(model)} />
          <div className="topbar-tools">
          {state && <Menu icon="save" label="Export this chat" size={16} below items={[
            { label: "Markdown, to read", onSelect: () => exportChat("md") },
            { label: "JSON, to import again", onSelect: () => exportChat("json") },
          ]} />}
          <IconButton icon="eye" label="What the model sees" disabled={!state} onClick={() => setDialog("context")} />
          <IconButton icon="sliders" label="Chat settings" disabled={!state} aria-pressed={chatPanel && !!state} onClick={() => { setPanel(null); setChatPanel(!chatPanel); }} />
          </div>
        </header>

        {!online && <div className="banner error" role="alert">CalHarness is not responding. Reconnecting…</div>}
        {online && status && !status.connected && (
          <div className="banner" role="status">{status.error} <button type="button" onClick={loadStatus}>Check again</button></div>
        )}
        {online && status?.connected && models.length === 0 && <div className="banner" role="status">LM Studio has no models yet. Download one there first.</div>}
        {online && noneLoaded && <div className="banner" role="status">No model is loaded in LM Studio. Load one there, or pick one above to load it on first use.</div>}

        <div className="work">
        <div className="conversation">
        <div className="scroller" ref={scroller} onScroll={onScroll}>
          <div className="thread">
            {path.map((m, i) => (
              <MessageView key={m.id} message={m} versions={versions.get(m.id) ?? NO_VERSIONS} isLast={i === path.length - 1}
                busy={running} editing={editing === m.id} models={models} actions={actions} thinking={look.thinking} showModel={look.showModel} panel={panelBlock?.message === m.id ? panelBlock.id : null} />
            ))}
            {!path.length && !loading && <p className="empty">Ask something to start a chat.</p>}
          </div>
        </div>

        <div className="dock">
          {!following && path.length > 0 && (
            <IconButton icon="toEnd" size={18} label="Jump to latest" className="to-end" onClick={() => setFollowing(true)} />
          )}
          <Composer key={chatId ?? "new"} chatId={chatId} running={running} onSend={send} onStop={stop} onError={setNotice} sendKey={look.sendKey} size={chatId ? size : null}
            blind={models.find((m) => m.id === (state ? state.chat.model : newModel) || (!(state ? state.chat.model : newModel) && m.loaded))?.vision === false} />
        </div>
        </div>
        {panelBlock && panelMessage && <SidePanel message={panelMessage} id={panelBlock.id} actions={actions} onClose={() => setPanel(null)} />}
        {chatPanel && !panelBlock && state && (
          <ChatPanel key={state.chat.id} chat={state.chat} defaultPrompt={settings?.system_prompt ?? ""} defaultMode={settings?.ui_mode ?? "auto"} onClose={() => setChatPanel(false)}
            onSave={(changes) => attempt(api("PATCH", `/chats/${state.chat.id}`, changes))} />
        )}
        </div>
      </main>

      {notice && <div className="toast" role="alert">{notice}<IconButton icon="close" label="Dismiss" onClick={() => setNotice(null)} /></div>}
      {confirm && <Confirm request={confirm} onClose={() => setConfirm(null)} />}
      {dialog === "settings" && settings && (
        <SettingsDialog settings={settings} models={models} look={look} onLook={changeLook} onClose={() => setDialog(null)}
          onSave={(changes) => attempt(api<Settings>("PATCH", "/settings", changes).then((next) => {
            // The image rule is part of the page's security policy, so it needs a fresh page.
            if (next.load_remote_images !== settings.load_remote_images) location.reload();
            setSettings(next);
            loadStatus();
          }))} />
      )}
      {dialog === "tools" && <ServersDialog onClose={() => setDialog(null)} />}
      {dialog === "context" && state && (
        <ContextDialog chatId={state.chat.id} onClose={() => setDialog(null)}
          model={models.find((m) => m.id === (path.findLast((p) => p.model)?.model ?? state.chat.model))} />
      )}
    </div>
  );
}
