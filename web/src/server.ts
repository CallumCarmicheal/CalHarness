import { useSyncExternalStore } from "react";
import type { ModelServer } from "./types";

/** The program that runs the models, as far as it is known. Texts name it, and what it cannot do is not shown. */
let server: ModelServer | null = null;
const listeners = new Set<() => void>();

export function setServer(next: ModelServer | null | undefined) {
  if (!next || JSON.stringify(next) === JSON.stringify(server)) return; // Not reachable: it still is the one from before.
  server = next;
  listeners.forEach((tell) => tell());
}

export type ServerNow = { /** Within a sentence. */ name: string; /** At the start of one. */ Name: string; can: (feature: ModelServer["features"][number]) => boolean; options: string[]; /** It has answered at least once. */ known: boolean };

export function useServer(): ServerNow {
  const now = useSyncExternalStore((tell) => { listeners.add(tell); return () => { listeners.delete(tell); }; }, () => server);
  const Name = now?.name ?? "The model server";
  return { Name, name: Name.replace(/^The /, "the "), can: (f) => !!now?.features.includes(f), options: now?.load_options ?? [], known: !!now };
}
