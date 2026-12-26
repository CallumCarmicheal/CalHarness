import { useCallback, useEffect, useRef, useState } from "react";
import { AppearanceGroups } from "./AppearancePage";
import type { Appearance } from "./appearance";
import { Icon } from "./icons";
import { PluginsView } from "./PluginsView";
import { ServersView } from "./ServersView";
import { SettingsGroups } from "./SettingsViews";
import type { Model, PluginList, Settings } from "./types";
import { Group, IconButton } from "./ui";

/** The titles of all groups, in the order they are on the page. `words` are other names for the whole group; a match on them shows all of it. */
const SECTIONS = {
  General: [
    ["LM Studio", "connection url"],
    ["Chats", ""],
    ["Thinking and tool calls", "steps collapse fold"],
    ["Replies", "generative"],
    ["Limits and images", "timeout pictures"],
  ],
  Appearance: [["Colour", "color palette"], ["Text", "typography"], ["Layout", "spacing"], ["Messages", ""], ["Advanced", ""]],
  Extensions: [["Tools", "mcp servers permissions"], ["Plugins", "extensions"]],
} as const;
const WORDS = new Map<string, string>(Object.values(SECTIONS).flat().map(([title, words]) => [title, words]));
export type SectionTitle = (typeof SECTIONS)[keyof typeof SECTIONS][number][0];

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
    const items = [...section.querySelectorAll<HTMLElement>(":scope > :not(h3, .page), :scope > .page > :not(.servers), :scope > .page > .servers > *")];
    const all = matches(`${title} ${WORDS.get(title) ?? ""}`.toLowerCase());
    let any = all;
    for (const item of items) {
      item.hidden = !all && !matches(`${title.toLowerCase()} ${textOf(item)}`);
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

export function SettingsDialog({ start, onClose, settings, models, onSave, look, onLook, plugins, onPlugins }: {
  start: SectionTitle | null; onClose: () => void;
  settings: Settings; models: Model[]; onSave: (changes: Partial<Settings>) => Promise<void>;
  look: Appearance; onLook: (next: Appearance) => void;
  plugins: PluginList | null; onPlugins: (list: PluginList) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const content = useRef<HTMLDivElement>(null);
  /** The section that was asked for. It stays the current one until the reader scrolls on their own. */
  const wanted = useRef<string | null>(start);
  const [current, setCurrent] = useState<string>(start ?? "LM Studio");
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Set<string> | null>(null);
  const [error, setError] = useState("");

  const goTo = useCallback((title: string, smooth: boolean) => {
    const root = content.current!;
    const el = root.querySelector<HTMLElement>(`[data-section="${title}"]`);
    if (el) root.scrollTo({ top: el.offsetTop - 12, behavior: smooth ? "smooth" : "instant" });
  }, []);
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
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
  }, [query]);
  useEffect(() => () => { if ("highlights" in CSS) CSS.highlights.delete("found"); }, []);

  const spy = () => {
    if (wanted.current) return setCurrent(wanted.current);
    const root = content.current!;
    const shown = [...root.querySelectorAll<HTMLElement>("[data-section]:not([hidden])")];
    const atEnd = root.scrollTop + root.clientHeight >= root.scrollHeight - 4 && root.scrollTop > 0;
    const now = atEnd ? shown.at(-1) : shown.findLast((s) => s.offsetTop <= root.scrollTop + root.clientHeight * 0.25) ?? shown[0];
    if (now) setCurrent(now.dataset.section!);
  };
  const save = (changes: Partial<Settings>) => void onSave(changes).then(() => setError(""), (e: Error) => setError(e.message));

  return (
    <dialog ref={dialog} className="settings-dialog" aria-label="Settings" onCancel={(e) => { if (e.target === e.currentTarget) { e.preventDefault(); onClose(); } }}
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <nav aria-label="Settings sections">
        <h2>Settings</h2>
        <div className="search"><Icon name="search" size={15} />
          <input type="search" aria-label="Search settings" placeholder="Search settings" autoFocus value={query}
            onChange={(e) => { wanted.current = null; setQuery(e.target.value); }}
            onKeyDown={(e) => { if (e.key === "Escape" && query) { e.preventDefault(); e.stopPropagation(); setQuery(""); } }} />
        </div>
        <div className="sections">
          {Object.entries(SECTIONS).map(([name, sections]) => {
            const shown = sections.filter(([title]) => !found || found.has(title));
            return (shown.length > 0 && (
              <div key={name}>
                <h3>{name}</h3>
                {shown.map(([title]) => (
                  <button key={title} type="button" aria-current={current === title ? "true" : undefined}
                    onClick={() => { wanted.current = title; setCurrent(title); goTo(title, look.motion); }}>{title}</button>
                ))}
              </div>
            ));
          })}
        </div>
        <small>Changes are saved as you make them.</small>
      </nav>
      <div className="settings-content" ref={content} onScroll={spy}>
        <div>
          {error && <p className="outcome error" role="alert">{error}</p>}
          <SettingsGroups settings={settings} models={models} onSave={save} look={look} onLook={onLook} />
          <AppearanceGroups look={look} onChange={onLook} />
          <Group title="Tools"><ServersView /></Group>
          <Group title="Plugins"><PluginsView list={plugins} onList={onPlugins} /></Group>
          {found?.size === 0 && <p className="hint nothing" role="status">No setting matches “{query.trim()}”.</p>}
        </div>
      </div>
      <IconButton icon="close" label="Close" className="close" onClick={onClose} />
    </dialog>
  );
}
