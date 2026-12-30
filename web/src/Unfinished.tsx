import { useCallback, useEffect, useRef, useState } from "react";
import { chatLink } from "./newTab";
import { api } from "./api";
import { IconButton } from "./ui";

interface Cut {
    message: string;
    id: string;
    chat_id: string;
    chat_title: string;
    label: string;
}

/** Pictures that were still to be made when CalHarness closed: make them now, or leave them. Asked once after a start, also when a workspace opens later. */
export function Unfinished({
    stamp,
    byItself,
    onOpen,
    onNotice
}: {
    /** Another one when a workspace was opened or locked. */
    stamp: string;
    byItself: boolean;
    onOpen: (chat: string) => void;
    onNotice: (text: string) => void;
}) {
    const [cut, setCut] = useState<Cut[]>([]);
    const [busy, setBusy] = useState(false);
    const [away, setAway] = useState(false);

    const going = useRef(false);

    const answer = useCallback(
        async (run: boolean) => {
            if (going.current) {
                return;
            }

            going.current = true;
            setBusy(true);

            try {
                const { begun, problem } = await api<{ begun: number; problem: string }>("POST", "/unfinished", {
                    run
                });

                if (problem) {
                    onNotice(problem);
                } else if (run && begun) {
                    onNotice(
                        begun === 1
                            ? "The picture that was cut off is being made"
                            : `${begun} pictures that were cut off are being made, one after another`
                    );
                }

                setCut(problem ? (await api<{ items: Cut[] }>("GET", "/unfinished")).items : []);
            } catch (e) {
                onNotice((e as Error).message);
            }

            going.current = false;
            setBusy(false);
        },
        [onNotice]
    );

    useEffect(() => {
        let off = false;

        api<{ items: Cut[] }>("GET", "/unfinished").then(
            ({ items }) => {
                if (off) {
                    return;
                }

                setCut(items);

                if (items.length && byItself) {
                    void answer(true);
                }
            },
            () => {}
        );

        return () => {
            off = true;
        };
    }, [stamp, byItself, answer]);

    if (!cut.length || away || (byItself && busy)) {
        return null;
    }

    const chats = new Map(cut.map((c) => [c.chat_id, c.chat_title]));
    const [first] = chats;

    return (
        <div className="toast unfinished" role="status">
            <span>
                {cut.length === 1 ? "A picture was" : `${cut.length} pictures were`} not finished when CalHarness
                closed, in{" "}
                <button type="button" className="link" {...chatLink(first![0])} onClick={() => onOpen(first![0])}>
                    {first![1]}
                </button>
                {chats.size > 1 && ` and ${chats.size - 1} other ${chats.size === 2 ? "chat" : "chats"}`}.
            </span>
            <button
                type="button"
                className="primary"
                disabled={busy}
                title="With the same prompts, settings and seeds"
                onClick={() => void answer(true)}
            >
                {cut.length === 1 ? "Make it now" : "Make them now"}
            </button>
            <button type="button" disabled={busy} title="Each keeps its own button" onClick={() => void answer(false)}>
                {cut.length === 1 ? "Leave it" : "Leave them"}
            </button>
            <IconButton icon="close" label="Ask me later" onClick={() => setAway(true)} />
        </div>
    );
}
