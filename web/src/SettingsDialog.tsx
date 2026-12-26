import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { AppearanceGroups } from "./AppearancePage";
import type { Appearance } from "./appearance";
import { Icon } from "./icons";
import { AboutGroup } from "./About";
import { PluginGroups, pluginParts, pluginSection } from "./PluginsView";
import { ServersView } from "./ServersView";
import { UsersGroup, useMe } from "./Users";
import { OPEN_TO_ALL, SECTIONS, sectionInfo, type SectionInfo } from "./sections";
import { ChatTools, countOwn, MonitorSettings, SettingsGroups, type Level } from "./SettingsViews";
import type { Chat, Model, PluginList, Settings } from "./types";
import { Choice, Group, IconButton } from "./ui";

type Entry = Pick<SectionInfo, "title" | "icon"> & { id: string; parts?: string[] };

/** Everything that can be found in one setting: its labels, choices and current values, but no secrets. */
function textOf(el: Element): string {
  const parts = [el.textContent ?? ""];
  for (const e of [el, ...el.querySelectorAll("*")]) {
    parts.push(e.getAttribute("aria-label") ?? "", e.getAttribute("placeholder") ?? "");
    if (e instanceof HTMLTextAreaElement || (e instanceof HTMLInputElement && !/^(password|checkbox|radio|color)$/.test(e.type))) parts.push(e.value);
  }
  return parts.join(" ").toLowerCase();
}

/** Hides what does not match and marks what does. Works on the page itself, so new settings are found without extra work. */
function filter(root: HTMLElement, query: string): Set<string> {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const found = new Set<string>();
  for (const section of root.querySelectorAll<HTMLElement>("[data-section]")) {
    const title = section.dataset.section!;
    const matches = (text: string) => words.every((w) => text.includes(w));
    const items = [...section.querySelectorAll<HTMLElement>(":scope > :not(header, .page), :scope > .page > :not(.servers), :scope > .page > .servers > *")];
    const all = matches(`${section.querySelector("h3")?.textContent} ${sectionInfo(title)?.words ?? ""}`.toLowerCase());
    let any = all;
    for (const item of items) {
      item.hidden = !all && !matches(`${section.querySelector("h3")?.textContent?.toLowerCase()} ${textOf(item)}`);
      any ||= !item.hidden;
    }
    section.hidden = !any;
    if (any) found.add(title);
  }
  if ("highlights" in CSS) {
    const ranges: Range[] = [];
    const nodes = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (words.length && nodes.nextNode() && ranges.length < 500) {
      const node = nodes.currentNode;
      const text = node.nodeValue!.toLowerCase();
      for (const w of words) for (let at = text.indexOf(w); at >= 0 && w.length > 1; at = text.indexOf(w, at + w.length)) {
        const range = new Range();
        range.setStart(node, at);
        range.setEnd(node, Math.min(at + w.length, node.nodeValue!.length));
        ranges.push(range);
      }
    }
    CSS.highlights.set("found", new Highlight(...ranges));
  }
  return found;
}

/** Where the reader is, to go on at the same place in the other form. `start` is a section, or a section and a setting in it with a line break between. */
export type Place = { start: string | null; scope: "general" | "chat" };

/** Where a setting has its name, also for the command palette. */
export const SETTING_NAMES = ":is(.field > span, .dial > label > span, .switch-row > label, .choice > legend)";
function settingIn(root: HTMLElement, section: string, label: string): HTMLElement | null {
  const names = [...root.querySelectorAll(`[data-section="${CSS.escape(section)}"] ${SETTING_NAMES}`)];
  return names.find((el) => el.firstChild?.textContent?.trim() === label)?.parentElement ?? null;
}

/** All settings, as a large window or, `docked`, in the sidebar beside the chat. */
export function SettingsDialog({ start, scope: first = "general", docked = false, onMove, onClose, settings, models, onSave, chat, onSaveChat, look, onLook, plugins, onPlugins, chatPlugins, onChatPlugins, onDock }: {
  start: string | null; scope?: Place["scope"]; docked?: boolean; /** Hears the place whenever it changes. */ onMove?: (place: Place) => void; /** Puts the window in the sidebar. */ onDock?: () => void; onClose: () => void;
  /** The open chat, and how to change it. */
  chat: Chat | null; onSaveChat: (changes: Partial<Chat>) => Promise<void>; chatPlugins: PluginList | null; onChatPlugins: (list: PluginList) => void;
  settings: Settings; models: Model[]; onSave: (changes: Partial<Settings>) => Promise<void>;
  look: Appearance; onLook: (next: Appearance) => void;
  plugins: PluginList | null; onPlugins: (list: PluginList) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const content = useRef<HTMLDivElement>(null);
  /** The section that was asked for. It stays the current one until the reader scrolls on their own. */
  const wanted = useRef<string | null>(start);
  const [current, setCurrent] = useState<string>(start?.split("\n")[0] ?? (first === "chat" ? "Model and prompt" : "LM Studio connection"));
  const [scope, setScope] = useState<Place["scope"]>(first);
  const here = scope === "chat" && !!chat;
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Set<string> | null>(null);
  const [error, setError] = useState("");
  useEffect(() => onMove?.({ start: current, scope: here ? "chat" : "general" }), [current, here]);

  const goTo = useCallback((place: string, smooth: boolean) => {
    const root = content.current!;
    const [title, label] = place.split("\n");
    if (label) {
      const item = settingIn(root, title, label);
      if (item) root.scrollTo({ top: item.getBoundingClientRect().top - root.getBoundingClientRect().top + root.scrollTop - root.clientHeight / 3, behavior: "instant" });
      return;
    }
    const el = root.querySelector<HTMLElement>(`[data-section="${title}"], [data-part="${title}"]`);
    // Below the title that stays in view.
    const above = el?.dataset.part ? el.parentElement!.firstElementChild!.clientHeight : 0;
    if (el) root.scrollTo({ top: el.offsetTop - above, behavior: smooth ? "smooth" : "instant" });
  }, []);
  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    const [title, label] = start?.split("\n") ?? [];
    if (!label) return;
    const item = settingIn(content.current!, title, label);
    if (!item) return;
    item.querySelector<HTMLElement>("input:checked, input, select, textarea, button")?.focus({ preventScroll: true });
    item.classList.add("found-setting");
    const timer = setTimeout(() => item.classList.remove("found-setting"), 2500);
    return () => clearTimeout(timer);
  }, [start]);
  useEffect(() => {
    const root = content.current!;
    const inner = root.firstElementChild!;
    const release = () => { wanted.current = null; };
    // Lists that load late push the section that was asked for further down.
    const watch = new ResizeObserver(() => { if (wanted.current) goTo(wanted.current, false); });
    watch.observe(inner);
    for (const kind of ["wheel", "touchmove", "keydown", "pointerdown"]) root.addEventListener(kind, release, { passive: true });
    return () => {
      watch.disconnect();
      for (const kind of ["wheel", "touchmove", "keydown", "pointerdown"]) root.removeEventListener(kind, release);
    };
  }, [goTo]);
  useEffect(() => {
    const root = content.current!;
    const apply = () => {
      const next = filter(root, query);
      setFound((old) => (!query.trim() ? null : old && old.size === next.size && [...next].every((t) => old.has(t)) ? old : next));
    };
    apply();
    if (!query.trim()) return;
    root.scrollTop = 0;
    const watch = new MutationObserver(apply);
    watch.observe(root, { childList: true, subtree: true, characterData: true });
    return () => watch.disconnect();
  }, [query, here]);
  useEffect(() => () => { if ("highlights" in CSS) CSS.highlights.delete("found"); }, []);

  const spy = () => {
    if (wanted.current) return setCurrent(wanted.current.split("\n")[0]);
    const root = content.current!;
    const shown = [...root.querySelectorAll<HTMLElement>("[data-section]:not([hidden])")];
    const atEnd = root.scrollTop + root.clientHeight >= root.scrollHeight - 4 && root.scrollTop > 0;
    const now = atEnd ? shown.at(-1) : shown.findLast((s) => s.offsetTop <= root.scrollTop + root.clientHeight * 0.25) ?? shown[0];
    if (now) setCurrent(now.dataset.section!);
  };
  const tell = (work: Promise<void>) => void work.then(() => setError(""), (e: Error) => setError(e.message));
  const level: Level = { settings, chat, here, onSave: (changes) => tell(onSave(changes)), onSaveChat: (changes) => tell(onSaveChat(changes)) };
  const own = chat ? countOwn(chat) : 0;
  const show = (next: "general" | "chat") => {
    wanted.current = null;
    setScope(next);
    setCurrent(next === "chat" ? "Model and prompt" : admin ? "LM Studio connection" : "Colours and theme");
    content.current!.scrollTop = 0;
  };

  const { admin } = useMe();
  const groups = Object.entries(SECTIONS).filter(([name]) => admin || here || OPEN_TO_ALL.includes(name)).map(([name, fixed]) => {
    const sections: Entry[] = fixed.filter((s) => !here || s.chat).map((s) => ({ ...s, id: s.title }));
    if (name === "Plugins") {
      for (const p of (here ? chatPlugins : plugins)?.plugins.filter((p) => p.enabled) ?? []) {
        sections.push({ id: pluginSection(p), title: p.name, icon: "plugin", parts: pluginParts(p).filter(Boolean) });
      }
    }
    return { name, shown: sections.filter((s) => !found || found.has(s.id)) };
  }).filter((g) => g.shown.length);
  const choose = (id: string) => { wanted.current = id; setCurrent(id); goTo(id, look.motion); };

  const scopes = chat ? <Choice label="Settings for" options={{ general: "All chats", chat: own ? `This chat (${own})` : "This chat" }} value={here ? "chat" : "general"} onChange={show} /> : null;
  const search = (
    <div className="search"><Icon name="search" size={15} />
      <input type="search" aria-label="Search settings" placeholder="Search settings" autoFocus={!docked} value={query}
        onChange={(e) => { wanted.current = null; setQuery(e.target.value); }}
        onKeyDown={(e) => { if (e.key === "Escape" && query) { e.preventDefault(); e.stopPropagation(); setQuery(""); } }} />
    </div>
  );
  const page = (
    <div className="settings-content" ref={content} onScroll={spy}>
      <div>
        {error && <p className="outcome error" role="alert">{error}</p>}
        {(admin || here) && <SettingsGroups key={scope} level={level} models={models} look={look} onLook={onLook} />}
        {here ? <ChatTools level={level} /> : <><AppearanceGroups look={look} onChange={onLook} />{admin && <><Group title="Tools"><ServersView /></Group><MonitorSettings settings={settings} onSave={level.onSave} /></>}</>}
        {here ? <PluginGroups key="plugins-chat" list={chatPlugins} onList={onChatPlugins} chat={chat!.id} general={plugins} /> : admin && <PluginGroups key="plugins-general" list={plugins} onList={onPlugins} />}
        {!here && <UsersGroup />}
        {!here && <AboutGroup />}
        {found?.size === 0 && <p className="hint nothing" role="status">No setting matches “{query.trim()}”.</p>}
      </div>
    </div>
  );
  if (docked) {
    return (
      <div className="settings-docked">
        <div className="docked-head">
          {scopes}
          <select aria-label="Settings section" value={groups.some((g) => g.shown.some((s) => s.id === current)) ? current : ""} onChange={(e) => choose(e.target.value)}>
            {!!found && <option value="">Found in {found.size}</option>}
            {groups.map(({ name, shown }) => <optgroup key={name} label={name}>{shown.map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}</optgroup>)}
          </select>
          {search}
        </div>
        {page}
      </div>
    );
  }

  return (
    <dialog ref={dialog} className="settings-dialog" aria-label="Settings" onCancel={(e) => { if (e.target === e.currentTarget) { e.preventDefault(); onClose(); } }}
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <nav aria-label="Settings sections">
        <h2>Settings</h2>
        <div className="scope">
          {scopes}
          <small>{!chat ? "Open a chat to give it settings of its own." : here ? `Only for “${chat.title}”. What you leave alone follows the general settings.` : "Anything marked “per chat” can differ in a chat."}</small>
        </div>
        {search}
        <div className="sections">
          {groups.map(({ name, shown }) => (
            <div key={name}>
              <h3>{name}</h3>
              {shown.map(({ id, title, icon, parts }) => (
                <Fragment key={id}>
                  <button type="button" aria-current={current === id ? "true" : undefined} onClick={() => choose(id)}><Icon name={icon} size={15} /><span>{title}</span></button>
                  {!found && parts?.map((part) => (
                    <button key={part} type="button" className="sub" onClick={() => { wanted.current = null; setCurrent(id); goTo(`${id}/${part}`, look.motion); }}>{part}</button>
                  ))}
                </Fragment>
              ))}
            </div>
          ))}
        </div>
        <small>Changes are saved as you make them.</small>
      </nav>
      {page}
      <div className="window-tools">
        {onDock && <IconButton icon="panel" label="Move to the sidebar, beside the chat" onClick={onDock} />}
        <IconButton icon="close" label="Close" onClick={onClose} />
      </div>
    </dialog>
  );
}
