/** Browsers only give the clipboard to HTTPS and to this computer. In a home network it takes the old way, which needs a field to copy from. */
export async function copyText(text: string): Promise<void> {
    if (navigator.clipboard) {
        return navigator.clipboard.writeText(text);
    }

    const before = document.activeElement;
    const field = Object.assign(document.createElement("textarea"), { value: text, readOnly: true });

    field.style.cssText = "position:fixed;top:0;opacity:0";
    ([...document.querySelectorAll("dialog[open]")].at(-1) ?? document.body).append(field); // Behind an open dialog nothing can be selected.
    field.select();
    const done = document.execCommand("copy");

    field.remove();

    if (before instanceof HTMLElement) {
        before.focus();
    }

    if (!done) {
        throw new Error("The browser did not let this be copied.");
    }
}

export async function copyPicture(png: Blob | Promise<Blob>): Promise<void> {
    if (!navigator.clipboard) {
        throw new Error("Browsers copy pictures only over HTTPS, or on the computer CalHarness runs on.");
    }

    await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]);
}
