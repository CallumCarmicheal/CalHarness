import { createContext } from "react";
import type { Extra, MadePart, Message } from "./types";

/** `#forge:fox-snow-2`, a picture in this chat by its id. The same rule as in server/tags.py. */
export const TAG = /(?<![\w/#&])#([a-z][\w-]*):([\p{L}\p{N}][\p{L}\p{N}_-]*)(?:\.(\d{1,3})(?!\w))?/gu;

/** Something a plugin made in this chat, or still makes. */
export type Made = { message: string; extra: string; tag: string; label: string; status: Extra["status"]; images: string[]; numbers?: number[] };

export const madeIn = (messages: Message[]): Made[] =>
  messages.flatMap((m) => (m.extras ?? []).flatMap((e) => (e.tag && (e.images.length || e.status === "running") ? [{ message: m.id, extra: e.id, tag: e.tag, label: e.label, status: e.status, images: e.images, numbers: e.numbers }] : [])));

export const MadeContext = createContext<{ all: Made[]; go: (made: Made) => void }>({ all: [], go: () => {} });

/** What an id such as `forge:fox-snow-2.3` stands for, with only the picture that is meant. */
export function findMade(all: Made[], id: string): Made | undefined {
  const [, whole, number] = id.toLowerCase().match(/^(.*?)(?:\.(\d+))?$/)!;
  const made = all.find((m) => m.tag === whole);
  if (!made || !number || made.status === "running") return made;
  const one = made.numbers ? made.images[made.numbers.indexOf(Number(number))] : made.images.length > 1 ? made.images[Number(number) - 1] : undefined;
  return one ? { ...made, images: [one] } : undefined;
}

/** A text in pieces: those with `made` are tags of something there is. */
export function cutTags(text: string, all: Made[]): { text: string; at: number; made?: Made }[] {
  const out: { text: string; at: number; made?: Made }[] = [];
  let from = 0;
  for (const m of text.matchAll(TAG)) {
    const made = findMade(all, m[0].slice(1));
    if (!made) continue;
    if (m.index > from) out.push({ text: text.slice(from, m.index), at: from });
    out.push({ text: m[0], at: m.index, made });
    from = m.index + m[0].length;
  }
  if (from < text.length || !out.length) out.push({ text: text.slice(from), at: from });
  return out;
}

/** The tag that is being written before the cursor, and what fits it, newest first. */
export function readTag(text: string, cursor: number, all: Made[]): { from: number; items: Made[] } | null {
  const word = text.slice(0, cursor).match(/(?:^|[\s([“"'])#([\p{L}\p{N}_:.-]*)$/u);
  if (!word || /^[\p{L}\p{N}_:.-]/u.test(text.slice(cursor))) return null;
  const wanted = word[1].toLowerCase(), from = cursor - word[1].length - 1;
  const [prefix, rest] = wanted.includes(":") ? [wanted.slice(0, wanted.indexOf(":")), wanted.slice(wanted.indexOf(":") + 1)] : ["", wanted];
  const items = all.filter((m) => {
    const [kind, name] = m.tag.split(":");
    if (prefix) return kind === prefix && (name.includes(rest) || m.label.toLowerCase().includes(rest)) && name !== rest;
    return !rest || kind.startsWith(rest) || name.includes(rest) || m.label.toLowerCase().includes(rest);
  }).reverse().slice(0, 12);
  return items.length ? { from, items } : null;
}

/** For the message box: the picture itself, or only its id in the text. */
export type Use = { message: string; extra: string; tag: string; as: "image" | "reference" };
export const USE = "calharness:use";
export const usePicture = (use: Use) => window.dispatchEvent(new CustomEvent<Use>(USE, { detail: use }));

export const partOf = (m: Made, ref = false): MadePart => ({ type: "made", message: m.message, extra: m.extra, name: m.label, tag: m.tag, status: m.status, images: m.images, ...(ref ? { ref } : {}) });
