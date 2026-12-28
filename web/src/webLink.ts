import type { ConfirmRequest } from "./ui";

export const NOT_OPENED = "This link was not opened. Only web addresses are allowed.";

/** The address of a link from a chat, when it is one of the web. Any other could do something on this computer. */
export function webAddress(url: string): URL | null {
    try {
        const address = new URL(url);

        return ["http:", "https:"].includes(address.protocol) ? address : null;
    } catch {
        return null;
    }
}

export const openInTab = ({ href }: URL) => void window.open(href, "_blank", "noopener,noreferrer");

/** Asks before a link is followed, since a model wrote it. */
export const askToOpen = (address: URL): ConfirmRequest => ({
    title: `Open ${address.host}?`,
    text: address.href,
    action: "Open",
    safe: true,
    run: () => openInTab(address)
});
