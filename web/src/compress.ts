import { api } from "./api";
import type { Told } from "./PictureInfo";

/** The file of a picture. `may`: whether this user can make a JPG of it. See server/compress.py. */
export interface FileBehind {
    size: number;
    compressed: boolean;
    may: boolean;
}

export const weight = (bytes: number) =>
    bytes < 1024 * 1024
        ? `${Math.ceil(bytes / 1024).toLocaleString()} KB`
        : bytes < 1024 ** 3
          ? `${(bytes / 1024 / 1024).toFixed(1)} MB`
          : `${(bytes / 1024 ** 3).toFixed(2)} GB`;

/** Only for a picture that CalHarness keeps. Its address is the same before and after. */
const pathOf = (src: string) => /\/api(\/media\/[0-9a-f]{32}\.\w+)$/.exec(src)?.[1];

export async function fileBehind(src: string): Promise<(FileBehind & { made?: Told | null }) | null> {
    const path = pathOf(src);

    return path ? api<FileBehind & { made?: Told | null }>("GET", `${path}/file`) : null;
}

export const compress = (src: string) => api<FileBehind & { before: number }>("POST", `${pathOf(src)}/compress`);

/** What cannot be compressed after all says so when it is tried. */
export const mayCompress = (i: { url?: string | null; compressed?: boolean }) =>
    !!i.url?.endsWith(".png") && !i.compressed;
