/** Puts a list that floats above the page beside its button, where there is more room, and never outside the window. */
export function placeList(button: HTMLElement, list: HTMLElement, least: number) {
    const box = button.getBoundingClientRect();
    const above = box.top - 16;
    const below = innerHeight - box.bottom - 16;

    const up = above > below;
    const width = Math.min(Math.max(box.width, least), innerWidth - 24);

    Object.assign(list.style, {
        width: `${width}px`,
        maxHeight: `${Math.min(520, up ? above : below)}px`,
        left: `${Math.max(12, Math.min(box.left, innerWidth - width - 12))}px`,
        top: up ? "auto" : `${box.bottom + 6}px`,
        bottom: up ? `${innerHeight - box.top + 6}px` : "auto"
    });
}
