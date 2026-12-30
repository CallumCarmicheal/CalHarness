import { api } from "./api";

/** What stands in the message box. In a workspace with a password the server keeps it, so that nothing can be read in the browser while it is locked. */
export interface Draft {
    text: string;
    files: unknown[];
}

const NEW = "new";

const held = new Map<string, Map<string, Draft>>();
const loaded = new Map<string, Promise<void>>();

const waiting = new Map<string, { timer: number; save: (last?: boolean) => Promise<unknown> }>();

const of = (workspace: string) => held.get(workspace) ?? held.set(workspace, new Map()).get(workspace)!;

export const heldDraft = (workspace: string, chat: string | null) => held.get(workspace)?.get(chat ?? NEW);

export function loadDrafts(workspace: string): Promise<void> {
    if (!loaded.has(workspace)) {
        loaded.set(
            workspace,
            api<{ drafts: (Draft & { chat: string | null })[] }>("GET", `/workspaces/${workspace}/drafts`).then(
                ({ drafts }) => {
                    const here = of(workspace);

                    for (const { chat, text, files } of drafts) {
                        if (!here.has(chat ?? NEW)) {
                            here.set(chat ?? NEW, { text, files });
                        }
                    } // What was typed since then counts more.
                },
                () => void loaded.delete(workspace)
            )
        ); // Only something in it is shared. Then it is kept until the page closes.
    }

    return loaded.get(workspace)!;
}

/** `saved` is off for a chat that is kept nowhere. */
export function holdDraft(workspace: string, chat: string | null, draft: Draft, saved: boolean) {
    const place = chat ?? NEW;
    const before = of(workspace).get(place);

    if (
        before
            ? before.text === draft.text && JSON.stringify(before.files) === JSON.stringify(draft.files)
            : !draft.text && !draft.files.length
    ) {
        return;
    }

    of(workspace).set(place, draft);

    if (!saved) {
        return;
    }

    const key = `${workspace} ${place}`;

    clearTimeout(waiting.get(key)?.timer);

    const save = (last?: boolean) => {
        clearTimeout(waiting.get(key)?.timer);
        waiting.delete(key);

        return fetch(`/api/workspaces/${workspace}/drafts`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ chat, ...draft }),
            keepalive: last && draft.text.length < 20_000
        }).catch(() => {});
    };

    waiting.set(key, { save, timer: window.setTimeout(save, 800) });
}

/** What was typed in a new chat goes along into the chat that was made for it. */
export function moveDraft(workspace: string | null | undefined, chat: string, saved: boolean) {
    if (workspace) {
        const draft = heldDraft(workspace, null);

        if (draft) {
            holdDraft(workspace, chat, draft, saved);
            holdDraft(workspace, null, { text: "", files: [] }, saved);
        }

        return;
    }

    for (const kind of ["", "files:", "whole:"]) {
        const text = sessionStorage.getItem(`${kind}draft:${NEW}`);

        if (text !== null) {
            sessionStorage.setItem(`${kind}draft:${chat}`, text);
            sessionStorage.removeItem(`${kind}draft:${NEW}`);
        }
    }
}

/** Saving takes one out of the map, so this goes through a copy. */
export const flushDrafts = (last?: boolean) => Promise.all([...waiting.values()].map(({ save }) => save(last)));

/** Its password is needed again. */
export function dropDrafts(workspace: string): Promise<unknown> {
    const saved = flushDrafts();

    held.delete(workspace);
    loaded.delete(workspace);
    return saved;
}
