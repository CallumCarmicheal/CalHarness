/** The address of a heading as GitHub makes it, which is what models and editors write in a list of contents. */
export const slugOf = (heading: string) =>
    heading
        .trim()
        .toLowerCase()
        .replace(/[^\p{L}\p{N}\p{M}_\- ]/gu, "")
        .replace(/ /g, "-");

const loose = (slug: string) => slug.replace(/[-_]+/g, "");

/** Which of these headings an address such as `#02--genre-and-visual-identity` means, or -1. The second "Notes" is `#notes-1`. */
export function headingFor(address: string, headings: string[]): number {
    let wanted = address.replace(/^#/, "");

    try {
        wanted = decodeURIComponent(wanted);
    } catch {
        /* A lone % is only a character. */
    }

    wanted = wanted.toLowerCase();

    if (!wanted) {
        return -1;
    }

    const seen = new Map<string, number>();

    const slugs = headings.map((h) => {
        const slug = slugOf(h);
        const n = seen.get(slug) ?? 0;

        seen.set(slug, n + 1);
        return n ? `${slug}-${n}` : slug;
    });

    const exact = slugs.indexOf(wanted);

    // Other programs join and leave out characters in ways of their own.
    return exact >= 0 || !loose(wanted) ? exact : slugs.findIndex((s) => loose(s) === loose(wanted));
}

/** Goes to the place in the same text that a link leads to: a heading, or a footnote. */
export function goToHeading(link: HTMLElement, address: string): void {
    const text = link.closest("article, .library-text, dialog, .page") ?? link.closest(".markdown");

    if (!text) {
        return;
    }

    const headings = [...text.querySelectorAll<HTMLElement>(".markdown :is(h1, h2, h3, h4, h5, h6)")];

    const to =
        text.querySelector<HTMLElement>(`[id="${CSS.escape(address.slice(1))}"]`) ??
        headings[
            headingFor(
                address,
                headings.map((h) => h.textContent ?? "")
            )
        ];

    if (!to) {
        return;
    }

    to.tabIndex = -1; // So that Tab goes on from there.
    to.focus({ preventScroll: true });
    to.scrollIntoView({ block: "start" });
}
