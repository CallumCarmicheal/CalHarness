/** What opens a chat says which one, so that a middle click (or Ctrl and a click) opens it in a new tab, like a link. */
export const chatLink = (chat: string, message?: string | null) => ({
    "data-chat": chat,
    "data-at-message": message ?? undefined
});

/** Without `noopener` the new tab would get a copy of this one's drafts. */
export const openInNewTab = (chat: string, message?: string) =>
    void window.open(`/#/chat/${chat}${message ? `/${message}` : ""}`, "_blank", "noopener");

/** Listens for the whole page. Returns what ends it. */
export function watchNewTabs(): () => void {
    const link = (e: MouseEvent) => (e.target instanceof Element ? e.target.closest<HTMLElement>("[data-chat]") : null);

    // Else the browser starts to scroll with the mouse.
    const onDown = (e: MouseEvent) => {
        if (e.button === 1 && link(e)) {
            e.preventDefault();
        }
    };

    const onClick = (e: MouseEvent) => {
        const at = e.button === 1 || (e.button === 0 && (e.ctrlKey || e.metaKey)) ? link(e) : null;

        if (at) {
            e.preventDefault();
            e.stopPropagation();
            openInNewTab(at.dataset.chat!, at.dataset.atMessage);
        }
    };

    document.addEventListener("mousedown", onDown, true);
    document.addEventListener("click", onClick, true);
    document.addEventListener("auxclick", onClick, true);

    return () => {
        document.removeEventListener("mousedown", onDown, true);
        document.removeEventListener("click", onClick, true);
        document.removeEventListener("auxclick", onClick, true);
    };
}
