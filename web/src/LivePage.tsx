import { useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { applyAppearance, charts, isDark, rememberedAppearance } from "./appearance";
import { Icon } from "./icons";
import { LiveView } from "./LiveBlock";
import { LookContext } from "./look";
import { findBlock } from "./SidePanel";
import { onLockedElsewhere } from "./locking";
import type { Chat, Message, Workspace } from "./types";
import { Confirm, IconButton, useMedia, type ConfirmRequest } from "./ui";
import { askToOpen, NOT_OPENED, webAddress } from "./webLink";

/** A live view of a chat over a whole tab, at /view/<chat>/<message>/<block>. */
export function LivePage({ chat, message, block }: { chat: string; message: string; block: string }) {
    const [state, setState] = useState<{ chat: Chat; messages: Message[] } | null>(null);
    const [problem, setProblem] = useState("");
    const [banner, setBanner] = useState(true);
    const [notice, setNotice] = useState("");
    const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
    const system = useMedia("(prefers-color-scheme: dark)");

    const look = useMemo(() => {
        const l = rememberedAppearance();

        return { chartColours: charts(l), dark: isDark(l), wrapCode: true, setWrapCode: () => {} };
    }, [system]);

    useEffect(() => applyAppearance(rememberedAppearance()), []);

    useEffect(() => {
        api<{ chat: Chat; messages: Message[] }>("GET", `/chats/${chat}`).then(setState, (e: Error) =>
            setProblem(e.message)
        );
    }, [chat]);

    // This tab has no list of workspaces, so it asks whether that of the chat is still open.
    const place = state?.chat.workspace_id;

    useEffect(() => {
        if (!place) {
            return;
        }

        const look = () =>
            void api<{ workspaces: Workspace[] }>("GET", "/workspaces").then(
                ({ workspaces }) => workspaces.find((w) => w.id === place)?.locked && location.reload(),
                () => {}
            );

        const timer = window.setInterval(look, 30_000);
        const stop = onLockedElsewhere(look);

        return () => {
            clearInterval(timer);
            stop();
        };
    }, [place]);

    useEffect(() => {
        if (state) {
            document.title = state.chat.title;
        }
    }, [state]);

    useEffect(() => {
        if (notice) {
            const timer = setTimeout(() => setNotice(""), 6000);

            return () => clearTimeout(timer);
        }
    }, [notice]);

    const found = findBlock(
        state?.messages.find((m) => m.id === message),
        block
    );

    /** To the tab this one came from, if it is still there. */
    const back = () => {
        const from = window.opener as Window | null;

        if (from && !from.closed) {
            from.focus();
            window.close();
        }

        location.assign(`/#/chat/${chat}`);
    };

    const send = (text: string) =>
        void api("POST", `/chats/${chat}/send`, { text, queue: true }).then(
            () => setNotice("Sent to the chat. The answer is there."),
            (e: Error) => setNotice(e.message)
        );

    const link = (url: string) => {
        const address = webAddress(url);

        if (address) {
            setConfirm(askToOpen(address));
        } else {
            setNotice(NOT_OPENED);
        }
    };

    if (problem || (state && !found)) {
        return (
            <main className="gate">
                <p role="alert">{problem || "This view is not in the chat any more."}</p>
                <button type="button" onClick={back}>
                    Go back to chat
                </button>
            </main>
        );
    }

    if (!state || !found) {
        return null;
    }

    return (
        <LookContext.Provider value={look}>
            <div className="live-page">
                {banner && (
                    <header>
                        <button type="button" onClick={back}>
                            <Icon name="left" size={14} />
                            Go back to chat
                        </button>
                        <h1>{state.chat.title}</h1>
                        <IconButton
                            icon="expand"
                            size={15}
                            label="Full screen"
                            onClick={() =>
                                void (
                                    document.fullscreenElement
                                        ? document.exitFullscreen()
                                        : document.documentElement.requestFullscreen()
                                ).catch(() => {})
                            }
                        />
                        <IconButton icon="close" size={15} label="Hide this bar" onClick={() => setBanner(false)} />
                    </header>
                )}
                <LiveView
                    fill
                    code={found.text}
                    done
                    label={state.chat.title}
                    onLink={link}
                    onSend={send}
                    onError={(text) => setNotice(`Something in this view failed: ${text}`)}
                    onCompose={(text) =>
                        setConfirm({
                            title: "Send this to the chat?",
                            text,
                            action: "Send",
                            safe: true,
                            run: () => send(text)
                        })
                    }
                />
                {notice && (
                    <div className="toast" role="alert">
                        {notice}
                        <IconButton icon="close" label="Dismiss" onClick={() => setNotice("")} />
                    </div>
                )}
                {confirm && <Confirm request={confirm} onClose={() => setConfirm(null)} />}
            </div>
        </LookContext.Provider>
    );
}
