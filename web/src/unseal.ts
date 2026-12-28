import { gcm } from "@noble/ciphers/aes.js";
import { x25519 } from "@noble/curves/ed25519.js";
import { hkdf } from "@noble/hashes/hkdf.js";
import { scryptAsync } from "@noble/hashes/scrypt.js";
import { sha256 } from "@noble/hashes/sha2.js";

// Opens what server/seal.py locked. In JavaScript and not with `crypto.subtle`, which has no scrypt and is missing without HTTPS, as in a home network.

export const bytes = (text: string) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
export const text = (data: Uint8Array) => btoa(Array.from(data, (n) => String.fromCharCode(n)).join(""));

const join = (...parts: Uint8Array[]) => {
    const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));

    parts.reduce((at, p) => {
        out.set(p, at);
        return at + p.length;
    }, 0);

    return out;
};

/** What the password comes to: the key for the lock, and the proof that goes to the server in its place. */
export async function fromPassword(
    password: string,
    lock: { salt: string; cost: number }
): Promise<{ key: Uint8Array; proof: string }> {
    const made = await scryptAsync(new TextEncoder().encode(password), bytes(lock.salt), {
        N: lock.cost,
        r: 8,
        p: 1,
        dkLen: 64,
        maxmem: 256 * lock.cost * 8
    });

    return { key: made.slice(0, 32), proof: text(made.slice(32)) };
}

/** The key of the link. Throws if this is not the one that locked it. */
export function privateOf(locked: string, key: Uint8Array): Uint8Array {
    const box = bytes(locked);

    return gcm(key, box.subarray(0, 12)).decrypt(box.subarray(12));
}

export function open(privateKey: Uint8Array, box: Uint8Array): Uint8Array {
    const once = box.subarray(0, 32);
    const mine = x25519.getPublicKey(privateKey);

    const key = hkdf(
        sha256,
        x25519.getSharedSecret(privateKey, once),
        undefined,
        join(new TextEncoder().encode("calharness link"), once, mine),
        32
    );

    return gcm(key, box.subarray(32, 44)).decrypt(box.subarray(44));
}
