/** What CalHarness put into the address when it opened this page, such as #setup=… It is a secret, so it does not stay there. */
export function fromAddress(name: string): string {
    const found = globalThis.location?.hash.match(new RegExp(`^#${name}=([\\w-]+)$`))?.[1] ?? "";

    if (found) {
        history.replaceState(null, "", location.pathname);
    }

    return found;
}

// The password of a shared link can stand in its address, as `/s/…#key=…`. No server is sent that part, but browsers write it into their history. Taking it out
// with `replaceState` leaves the entry in the list there. A page that goes on to another address at once is left out of it, so this one opens again without the key.
// The file behind the history still has it. The key waits in this tab meanwhile.
const waiting = (link: string) => `link-password ${link}`;

/** True if this page is about to open again, without the password in its address. */
export function keyAway(link: string): boolean {
    const found = /^#key=(.+)$/.exec(location.hash)?.[1];

    if (!found) {
        return false;
    }

    try {
        sessionStorage.setItem(waiting(link), decodeURIComponent(found));
    } catch {
        /* Then it asks for it. */
    }

    location.replace(location.pathname);
    return true;
}

export const keptKey = (link: string) => sessionStorage.getItem(waiting(link)) ?? "";
export const forgetKey = (link: string) => sessionStorage.removeItem(waiting(link));
