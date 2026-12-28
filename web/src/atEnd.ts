/**
 * Whether a list stays at its end while text comes in. It goes by the way the reader moves, not only by how far they are from the end: the browser
 * animates a turn of the wheel over many pictures, and whoever is put back to the end after its first few pixels has to pull hard to get away.
 */
export interface Place {
    el: HTMLElement | null;
    /** Where it was last seen or put. */
    top: number;
    /** It stays at the end. */
    on: boolean;
}

export const newEnd = (): Place => ({ el: null, top: 0, on: true });

const rest = (el: HTMLElement) => el.scrollHeight - el.scrollTop - el.clientHeight;
const NEAR = 60; // On the way down this counts as the end, for that moves on meanwhile.

/** Looks where it is now, and whether the reader left the end or came back to it. */
export function look(el: HTMLElement, place: Place): boolean {
    const by = place.el === el ? el.scrollTop - place.top : 0;
    const left = rest(el);

    place.el = el;
    place.top = el.scrollTop;

    if (by < 0 && left >= 2) {
        place.on = false;
    } // At the end it is only higher up because the text got shorter.
    else if (by !== 0 && left < (by > 0 ? NEAR : 2)) {
        place.on = true;
    }

    return place.on;
}

export function toEnd(el: HTMLElement, place: Place) {
    el.scrollTop = el.scrollHeight;
    Object.assign(place, { el, top: el.scrollTop, on: true });
}

/** New text came. False if the reader is on the way up, also when no event said so yet. */
export function stayAtEnd(el: HTMLElement, place: Place): boolean {
    if (!place.on || !look(el, place)) {
        return false;
    }

    toEnd(el, place);
    return true;
}

/** The wheel says it before anything has moved. True if the reader lets go of the end with it. */
export function letsGo(
    e: { deltaY: number; ctrlKey: boolean; shiftKey: boolean; target: EventTarget },
    el: HTMLElement,
    place: Place
): boolean {
    if (!place.on || e.deltaY >= 0 || e.ctrlKey || e.shiftKey || el.scrollTop <= 0) {
        return false;
    }

    for (let at = e.target as HTMLElement | null; at && at !== el; at = at.parentElement)
    // Something in it that scrolls by itself, such as long code.
    {
        if (at.scrollTop > 0 && /auto|scroll/.test(getComputedStyle(at).overflowY)) {
            return false;
        }
    }

    place.on = false;
    return true;
}
