/** A picture of an encrypted link, see `_locked` in server/links.py. */
export interface Locked {
    name: string;
    type: string;
    width: number;
    height: number;
}

// Pictures are drawn in many places, also by OpenUI. All of them get a stand-in of the right size, and `watch` puts the picture in its place when it comes near.
const MARK = "#sealed-";
const nameIn = (src: string) => (src.startsWith("data:image/svg+xml,") ? src.split(MARK)[1] : undefined);

export const standIn = (p: Locked) =>
    `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="${p.width || 320}" height="${p.height || 240}"/>`)}${MARK}${p.name}`;

let fetched: ((name: string) => Promise<string>) | null = null;

/** How to get a picture of this page, as a `data:` address. Each is asked for once. */
export function unlockWith(get: (name: string) => Promise<string>) {
    const known = new Map<string, Promise<string>>();

    fetched = (name) => {
        if (!known.has(name)) {
            known.set(
                name,
                get(name).catch((e) => {
                    known.delete(name);
                    throw e;
                })
            );
        }

        return known.get(name)!;
    };
}

/** Shows the pictures behind the stand-ins as they come near the window. */
export function watch(root: Node = document.body): () => void {
    const near = new IntersectionObserver(
        (entries) => {
            for (const { isIntersecting, target } of entries) {
                if (!isIntersecting) {
                    continue;
                }

                near.unobserve(target);

                const img = target as HTMLImageElement;
                const was = img.src;
                const name = nameIn(was);

                if (name) {
                    void fetched?.(name).then(
                        (src) => {
                            if (img.src === was) {
                                img.src = src;
                            }
                        },
                        () => {
                            img.alt ||= "This picture is not there any more";
                        }
                    );
                }
            }
        },
        { rootMargin: "1200px" }
    );

    const look = (node: Node) => {
        if (node instanceof HTMLImageElement) {
            if (nameIn(node.src)) {
                near.unobserve(node);
                near.observe(node);
            }
        } else if (node instanceof Element) {
            node.querySelectorAll("img").forEach(look);
        }
    };

    const changes = new MutationObserver((all) => {
        for (const c of all) {
            if (c.type === "attributes") {
                look(c.target);
            } else {
                c.addedNodes.forEach(look);
            }
        }
    });

    look(root);
    changes.observe(root, { subtree: true, childList: true, attributes: true, attributeFilter: ["src"] });

    return () => {
        changes.disconnect();
        near.disconnect();
    };
}

/** The file behind the address of a picture. The page's rules let nothing fetch a `data:` address. */
export async function fileOf(src: string): Promise<Blob> {
    const name = nameIn(src);
    const url = name && fetched ? await fetched(name) : src;

    const [, type, data] = url.match(/^data:([^;,]+);base64,(.*)$/s) ?? [];

    if (type) {
        return new Blob([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], { type });
    }

    const answer = await fetch(url);

    if (!answer.ok) {
        throw new Error((await answer.json().catch(() => ({}))).error ?? "It could not be loaded.");
    }

    return answer.blob();
}
