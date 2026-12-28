/** Calls the user when something waits for them. However many tabs are open, only one does it. */
import { useEffect, useRef } from "react";
import type { Chat } from "./types";

const [WISH, DONE, KEPT] = ["notify", "called-for", 50];

export const wantsNotice = () =>
    localStorage.getItem(WISH) === "on" && "Notification" in window && Notification.permission === "granted";

/** Only on a click: the browser asks for permission then. False when it is refused. */
export async function setNotice(on: boolean): Promise<boolean> {
    const allowed = on && "Notification" in window && (await Notification.requestPermission()) === "granted";

    localStorage.setItem(WISH, allowed ? "on" : "off");
    return allowed;
}

let audio: AudioContext | undefined;

/** Two soft notes. Browsers keep a page silent until the user has clicked in it once. */
export async function chime() {
    try {
        audio ??= new AudioContext();

        if (audio.state === "suspended") {
            await Promise.race([audio.resume(), new Promise((done) => setTimeout(done, 300))]);
        }

        if (audio.state !== "running") {
            return;
        }

        for (const [note, at] of [
            [659, 0],
            [880, 0.14]
        ]) {
            const [tone, volume, start] = [audio.createOscillator(), audio.createGain(), audio.currentTime + at];

            tone.frequency.value = note;
            volume.gain.setValueAtTime(0, start);
            volume.gain.linearRampToValueAtTime(0.16, start + 0.015);
            volume.gain.exponentialRampToValueAtTime(0.0001, start + 0.5);
            tone.connect(volume).connect(audio.destination);
            tone.start(start);
            tone.stop(start + 0.55);
        }
    } catch {
        /* No sound on this computer. */
    }
}

/** True for the first tab that asks, and for none after it. */
export const claim = (id: string): Promise<boolean> =>
    navigator.locks.request("calharness-attention", () => {
        const done = (localStorage.getItem(DONE) ?? "").split(" ").filter(Boolean);

        if (done.includes(id)) {
            return false;
        }

        localStorage.setItem(DONE, [...done, id].slice(-KEPT).join(" "));
        return true;
    });

/** `open` is the call that waits in the chat in view, which is known sooner than the list. */
export function useAttention(
    chats: Chat[],
    chatId: string | null,
    open: string | null,
    sound: boolean,
    onOpen: (chat: string) => void
) {
    const latest = useRef({ chatId, sound, onOpen, chats });

    latest.current = { chatId, sound, onOpen, chats };

    const waiting = [
        ...(chatId && open ? [`${chatId} ${open}`] : []),
        ...chats.filter((c) => c.waits_for && c.id !== chatId).map((c) => `${c.id} ${c.waits_for}`)
    ].join();

    useEffect(() => {
        if (!waiting) {
            return;
        }

        const timers = waiting.split(",").map((pair) => {
            const [chat, call] = pair.split(" ");
            const watched = () => document.hasFocus() && !document.hidden && latest.current.chatId === chat;

            // A tab where the question is in view goes first, and stays quiet. Then one that is seen, then one that may make a sound.
            const wait = watched()
                ? 0
                : 250 + (document.hidden ? 300 : 0) + (navigator.userActivation?.hasBeenActive ? 0 : 600);

            return setTimeout(async () => {
                if (!(await claim(call)) || watched()) {
                    return;
                }

                const { sound, onOpen, chats } = latest.current;

                if (sound) {
                    void chime();
                }

                if (!wantsNotice()) {
                    return;
                }

                const note = new Notification("CalHarness needs your answer", {
                    body: chats.find((c) => c.id === chat)?.title ?? "",
                    tag: call,
                    icon: "/icon.svg",
                    silent: sound
                });

                note.onclick = () => {
                    window.focus();
                    onOpen(chat);
                    note.close();
                };
            }, wait);
        });

        return () => timers.forEach(clearTimeout);
    }, [waiting]);
}
