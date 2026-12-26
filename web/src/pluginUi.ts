import * as React from "react";
import { createParser, defineComponent, useGetFieldValue, useIsStreaming, useSetFieldValue, type DefinedComponent } from "@openuidev/react-lang";
import { z } from "zod/v4";
import { Icon } from "./icons";
import { withPlainStrings } from "./localImages";
import { library as own } from "./openuiLibrary";
import { splitReply } from "./segments";
import type { Extra, Message, Plugin } from "./types";
import { CopyButton, IconButton } from "./ui";

// Components that plugins add to the OpenUI toolkit. How to write one is in docs/PLUGINS.md. What `kit` holds is a promise to plugins.

export type Earlier = { props: Record<string, any>; /** What the user changed in that block, by the names given to `useSaved`. */ saved: Record<string, unknown> };
export type Block = {
  message: Message; live: boolean; plugins: Plugin[]; history: () => Message[];
  send: (text: string, context?: string) => Promise<boolean>; compose: (text: string) => void; notify: (text: string) => void;
  start: (plugin: string, body: { action: string; text: string; title: string; source: string; data?: Record<string, unknown> }) => Promise<boolean>;
};
export const BlockContext = React.createContext<Block | null>(null);

/** Everything a component can do, for the plugin it belongs to. */
function useBlock(plugin: string) {
  const block = React.useContext(BlockContext)!;
  const mine = block.plugins.find((p) => p.id === plugin);
  return {
    /** The reply is still being written, so buttons should wait. */ live: useIsStreaming() || block.live,
    settings: mine?.values ?? {},
    /** The buttons of `ui.actions` in plugin.json. */ actions: mine?.ui?.actions ?? [],
    /** What runs or came back for this component, oldest first. */
    results: (source: string): Extra[] => (block.message.extras ?? []).filter((e) => e.plugin === plugin && e.source === source),
    run: (action: string, given: { text: string; title: string; source: string; data?: Record<string, unknown> }) => block.start(plugin, { action, ...given }),
    /** Sends a message as the user. The model also gets `context`, which the chat shows folded. */ send: block.send,
    /** Puts a text in the message box. */ compose: block.compose,
    notify: block.notify,
    /** The same component in earlier replies of this chat, newest first. */
    earlier: (component: string): Earlier[] => earlier(component, block.message.id, block.history(), block.plugins),
  };
}

/** Like useState, but kept with the message. The name must be one of a kind in the block. */
function useSaved<T>(name: string, initial: T): [T, (value: T) => void] {
  const get = useGetFieldValue(), set = useSetFieldValue();
  const value = get(undefined, name) as T | undefined;
  return [value ?? initial, (next) => set(undefined, "Saved", name, next)];
}

export const kit = { React, h: React.createElement, z, define: defineComponent, Icon, IconButton, CopyButton, useBlock, useSaved };

const loading = new Map<string, Promise<void>>();
const ready = new Map<string, DefinedComponent<any>[]>();
const failed = new Map<string, string>();

function load(plugin: Plugin): Promise<void> {
  const address = plugin.ui!.script!;
  let work = loading.get(address);
  if (!work) {
    work = (async () => {
      try {
        const module = await import(/* @vite-ignore */ address);
        const made: DefinedComponent<any>[] = module.default(kit);
        const names = made.map((c) => c.name);
        const wrong = names.filter((n) => n in own.components || !plugin.ui!.components.includes(n));
        if (wrong.length) throw new Error(`${wrong.join(", ")} must be listed in plugin.json and not be a name OpenUI has already`);
        if (plugin.ui!.style && !document.querySelector(`link[href="${plugin.ui!.style}"]`)) {
          document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href: plugin.ui!.style }));
        }
        ready.set(address, made);
      } catch (error) {
        console.error(error);
        failed.set(address, `The components of ${plugin.name} could not be loaded: ${error instanceof Error ? error.message : error}`);
      }
    })();
    loading.set(address, work);
  }
  return work;
}

const built = new Map<string, typeof own>();

function libraryOf(plugins: Plugin[]): typeof own {
  const parts = plugins.filter((p) => ready.has(p.ui!.script!));
  const key = parts.map((p) => p.ui!.script).join(" ");
  if (!key) return own;
  if (!built.has(key)) {
    const seen = new Set<string>();
    const add = parts.flatMap((p) => ready.get(p.ui!.script!)!).filter((c) => !seen.has(c.name) && seen.add(c.name));
    built.set(key, own.extend({ components: { add } }) as typeof own);
  }
  return built.get(key)!;
}

const withUi = (plugins: Plugin[]) => plugins.filter((p) => p.ready && p.ui?.script);

/** The toolkit with what the plugins of this chat add. `waiting` while their code is fetched. */
export function useLibrary(plugins: Plugin[]): { library: typeof own; waiting: boolean; problems: string[] } {
  const [, again] = React.useReducer((n: number) => n + 1, 0);
  const wanted = withUi(plugins);
  const open = wanted.filter((p) => !ready.has(p.ui!.script!) && !failed.has(p.ui!.script!));
  React.useEffect(() => {
    let here = true;
    if (open.length) void Promise.all(open.map(load)).then(() => here && again());
    return () => { here = false; };
  }, [open.map((p) => p.ui!.script).join(" ")]);
  return { library: libraryOf(wanted), waiting: open.length > 0, problems: wanted.flatMap((p) => failed.get(p.ui!.script!) ?? []) };
}

/** Plugins whose components this code uses while they are off here. */
export const sleeping = (code: string, plugins: Plugin[]) =>
  plugins.filter((p) => !p.ready && p.ui?.components.some((name) => new RegExp(`\\b${name}\\s*\\(`).test(code)));

const LOOK_BACK = 40;

function earlier(component: string, before: string, path: Message[], plugins: Plugin[]): Earlier[] {
  const library = libraryOf(withUi(plugins)), found: Earlier[] = [];
  const parser = createParser(library.toJSONSchema(), "Card");
  const end = path.findIndex((m) => m.id === before);
  for (const message of path.slice(Math.max(0, end - LOOK_BACK), end < 0 ? 0 : end).reverse()) {
    if (message.role !== "assistant") continue;
    const here: Earlier[] = [];
    message.parts.forEach((part, index) => {
      if (part.type !== "text" || !part.text.includes(component)) return;
      splitReply(part.text).forEach((segment, i) => {
        if (segment.kind !== "openui") return;
        const values = message.form_state?.[`${index}.${i}`] ?? {};
        const saved = Object.fromEntries(Object.entries(values).map(([k, v]) => [k, (v as any)?.value ?? v]));
        const walk = (node: any): void => {
          if (Array.isArray(node)) return node.forEach(walk);
          if (typeof node !== "object" || !node) return;
          if (node.typeName === component) here.push({ props: node.props, saved });
          Object.values(node.props ?? {}).forEach(walk);
        };
        walk(parser.parse(withPlainStrings(segment.text)).root);
      });
    });
    found.push(...here);
  }
  return found;
}
