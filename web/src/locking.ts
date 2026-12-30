import { dropDrafts, heldDraft, holdDraft } from "./drafts";

/** What the browser has of a workspace goes when that is locked. The page is loaded anew for it, as nothing else is sure to leave nothing in its memory. */
const NEWS = "calharness-locked";
const BACK = "after-unlock"; // Only the id of a chat.

const channel = "BroadcastChannel" in globalThis ? new BroadcastChannel(NEWS) : null;

/** The other tabs look at once whether they show something of it. */
export const tellLocked = () => channel?.postMessage("");

export function onLockedElsewhere(look: () => void): () => void {
    channel?.addEventListener("message", look);
    return () => channel?.removeEventListener("message", look);
}

const whole = "BroadcastChannel" in globalThis ? new BroadcastChannel("calharness-session") : null;

/** All of CalHarness was locked or opened again, for every tab of this browser. */
export const tellSession = (locked: boolean) => whole?.postMessage(locked);

export function onSession(look: (locked: boolean) => void): () => void {
    const take = (e: MessageEvent<boolean>) => look(e.data);

    whole?.addEventListener("message", take);
    return () => whole?.removeEventListener("message", take);
}

/** Texts from before there was a password are still in the browser. The server keeps them from now on. */
export async function forget(workspace: string, chats: string[]): Promise<void> {
    for (const chat of chats) {
        const key = `draft:${chat}`;
        const text = sessionStorage.getItem(key) ?? "";
        const files = JSON.parse(sessionStorage.getItem(`files:${key}`) ?? "[]") as unknown[];

        if ((text || files.length) && !heldDraft(workspace, chat)) {
            holdDraft(workspace, chat, { text, files }, true);
        }

        for (const k of [key, `files:${key}`, `whole:${key}`]) {
            sessionStorage.removeItem(k);
        }
    }

    await dropDrafts(workspace);
}

export async function startAnew(workspace: string, chats: string[], back: () => string | null): Promise<void> {
    // A server that does not answer must not keep the page as it is.
    await Promise.race([forget(workspace, chats), new Promise((done) => setTimeout(done, 1500))]);

    const chat = back();

    if (chat) {
        sessionStorage.setItem(BACK, chat);
    }

    location.reload();
}

/** The chat that was open when it was locked. */
export const chatBefore = () => sessionStorage.getItem(BACK);
export const forgetChatBefore = () => sessionStorage.removeItem(BACK);
