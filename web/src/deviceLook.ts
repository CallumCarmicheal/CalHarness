/**
 * A look that counts only in this browser, kept in a cookie for each user.
 *
 * Whoever can write a cookie for this address, such as another program at another port of it, could put anything there. So nothing of it is used as it is:
 * only the options named here are looked at, and `readAppearance` lets through what is on a list, a number within its limits, a #rrggbb or the name of a font.
 * The user's own CSS is never kept or read here, for that could load things from elsewhere. It stays with the account, as do the colours they keep.
 */
import { readAppearance, type Appearance } from "./appearance";

const DAYS = 400; // The longest that browsers keep one. Each visit starts it anew.
const LIMIT = 4096;
const ORIGINAL = readAppearance(null);

export const WITH_ACCOUNT = ["css", "colours"] as const;

const KEYS = (Object.keys(ORIGINAL) as (keyof Appearance)[]).filter(
    (k) => !(WITH_ACCOUNT as readonly string[]).includes(k)
);

/** Cookies do not tell ports apart. */
const nameFor = (user: string) => `calharness_look_${location.port || "0"}_${user.replace(/\W/g, "")}`;

export const packed = (look: Appearance) =>
    encodeURIComponent(
        JSON.stringify(
            Object.fromEntries(
                KEYS.filter((k) => JSON.stringify(look[k]) !== JSON.stringify(ORIGINAL[k])).map((k) => [k, look[k]])
            )
        )
    );

export function unpacked(value: string): Appearance | null {
    if (!value || value.length > LIMIT) {
        return null;
    }

    try {
        const given: unknown = JSON.parse(decodeURIComponent(value));

        if (typeof given !== "object" || !given || Array.isArray(given)) {
            return null;
        }

        return readAppearance(
            Object.fromEntries(
                KEYS.filter((k) => Object.hasOwn(given, k)).map((k) => [k, (given as Record<string, unknown>)[k]])
            )
        );
    } catch {
        return null;
    }
}

export function deviceLook(user: string): Appearance | null {
    const start = `${nameFor(user)}=`;
    const found = document.cookie.split("; ").find((c) => c.startsWith(start));

    return found ? unpacked(found.slice(start.length)) : null;
}

/** Null takes it away. False if the browser did not keep it. */
export function keepDeviceLook(user: string, look: Appearance | null): boolean {
    document.cookie = `${nameFor(user)}=${look ? packed(look) : ""}; path=/; max-age=${look ? DAYS * 86_400 : 0}; samesite=strict${location.protocol === "https:" ? "; secure" : ""}`;
    return !look || deviceLook(user) !== null;
}
