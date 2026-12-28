import { useCallback, useEffect, useRef } from "react";
import { flushDrafts } from "./drafts";
import type { Workspace } from "./types";

const MINUTE = 60_000;
/** Of this window, until it is loaded anew. */
const WINDOW = Math.random().toString(36).slice(2) + Date.now().toString(36);
const SIGNS = ["pointermove", "pointerdown", "keydown", "wheel", "touchstart"] as const;

/** Whether a workspace can lock by itself in a way that needs to know where the windows are. */
export const locksItself = (w: Workspace) => w.has_password && (w.lock_away !== null || w.lock_left || w.lock_closed);

/** Tells the server which workspace this window is in and whether somebody is there, for workspaces that lock by themselves. The server counts, and says what is open. */
export function usePresence({
    workspaces,
    place,
    reading,
    soon,
    onChange
}: {
    workspaces: Workspace[];
    /** The workspace on the screen. */
    place: string | null;
    /** A reply is being written. */
    reading: boolean;
    /** It is about to lock, so a sign of life is told at once. */
    soon: boolean;
    onChange: () => void;
}) {
    const on = workspaces.some(locksItself);
    const now = useRef({ workspaces, place, reading, soon, onChange });

    now.current = { workspaces, place, reading, soon, onChange };

    const seen = useRef(0);
    const told = useRef(0);
    const asked = useRef(0);

    const say = useCallback(async (more: { gone?: boolean } = {}) => {
        const { place, reading } = now.current;

        if (reading && !document.hidden && document.hasFocus()) {
            seen.current = Date.now();
        }

        const active = seen.current > told.current;
        const urgent = now.current.soon && active;

        if (active) {
            told.current = Date.now();
        }

        asked.current = Date.now();

        try {
            const r = await fetch("/api/session/here", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ window: WINDOW, workspace: place, active, ...more }),
                keepalive: !!more.gone
            });

            if (!r.ok || more.gone) {
                return;
            }

            const { open } = (await r.json()) as { open: string[] };

            if (urgent || now.current.workspaces.some((w) => w.has_password && !w.locked && !open.includes(w.id))) {
                now.current.onChange();
            }
        } catch {
            // It is told again in a minute, and the server counts on.
        }
    }, []);

    const stay = useCallback(() => {
        seen.current = Date.now();
        void say();
    }, [say]);

    useEffect(() => {
        if (on) {
            void say();
        }
    }, [on, place, say]);

    useEffect(() => {
        if (!on) {
            return;
        }

        let later: number | undefined;

        const sign = () => {
            seen.current = Date.now();

            // About to lock, it is told within a second. Otherwise once a minute is enough.
            if (now.current.soon) {
                later ??= window.setTimeout(
                    () => {
                        later = undefined;
                        void say();
                    },
                    Math.max(0, asked.current + 1000 - Date.now())
                );
            } else if (Date.now() - told.current > MINUTE) {
                void say();
            }
        };

        const back = () => {
            if (!document.hidden) {
                void say();
            }
        };

        const gone = () => void say({ gone: true });

        const timer = window.setInterval(() => void say(), MINUTE);

        for (const s of SIGNS) {
            window.addEventListener(s, sign, { passive: true, capture: true });
        }

        document.addEventListener("visibilitychange", back);
        window.addEventListener("pageshow", back);
        window.addEventListener("pagehide", gone);

        return () => {
            clearInterval(timer);
            clearTimeout(later);

            for (const s of SIGNS) {
                window.removeEventListener(s, sign, { capture: true });
            }

            document.removeEventListener("visibilitychange", back);
            window.removeEventListener("pageshow", back);
            window.removeEventListener("pagehide", gone);
        };
    }, [on, say]);

    useEffect(() => {
        const last = () => flushDrafts(true);

        window.addEventListener("pagehide", last);
        return () => window.removeEventListener("pagehide", last);
    }, []);

    return stay;
}
