import { useContext, useEffect, useRef, useState } from "react";
import { MenuContext, type MenuItem } from "./ContextMenu";
import { Icon } from "./icons";
import { sectionInfo } from "./sections";
import { IconButton, openPart } from "./ui";

interface Stop {
    id: string;
    title: string;
    parts: string[];
}

const SCROLLER = ".page, .settings-content";

/** Says where the reader is in a long view of the sidebar, and takes them to another place. It reads the sections off the page, so every view with sections has it. */
export function SectionNav({
    motion,
    brief = false
}: {
    motion: boolean;
    /** Only the parts, where the sections have a list of their own. */
    brief?: boolean;
}) {
    const nav = useRef<HTMLElement>(null);
    const [stops, setStops] = useState<Stop[]>([]);
    const [at, setAt] = useState({ section: "", part: "" });
    /** Where a click leads. Near the end it cannot come to the top, so it counts until the reader scrolls on their own. */
    const wanted = useRef<{ section: string; part: string } | null>(null);
    const openMenu = useContext(MenuContext);

    const scroller = () =>
        [...(nav.current?.parentElement?.querySelectorAll<HTMLElement>(SCROLLER) ?? [])].find(
            (e) => !e.parentElement!.closest(SCROLLER)
        ) ?? null;

    useEffect(() => {
        let frame = 0;

        const look = () => {
            frame = 0;

            if (!nav.current) {
                return;
            } // Gone, and not cleaned up yet.

            const root = scroller();

            if (!root) {
                return setStops([]);
            }

            const top = root.getBoundingClientRect().top + 40;
            const shown = (all: Iterable<HTMLElement>) => [...all].filter((e) => !e.closest("[hidden]"));
            const sections = shown(root.querySelectorAll<HTMLElement>("[data-section]"));

            const next = sections.map((s) => ({
                id: s.dataset.section!,
                title: s.querySelector("h3")?.textContent ?? "",
                parts: shown(s.querySelectorAll<HTMLElement>("[data-part]")).map((p) =>
                    p.dataset.part!.slice(s.dataset.section!.length + 1)
                )
            }));

            setStops((old) => (JSON.stringify(old) === JSON.stringify(next) ? old : next));
            let now = wanted.current;

            if (!now) {
                const atEnd = root.scrollTop > 0 && root.scrollTop + root.clientHeight >= root.scrollHeight - 4;

                const past = (all: HTMLElement[]) =>
                    atEnd ? all.at(-1) : all.findLast((e) => e.getBoundingClientRect().top <= top);

                const section = past(sections) ?? sections[0];
                const part = section && past(shown(section.querySelectorAll<HTMLElement>("[data-part]")));

                now = {
                    section: section?.dataset.section ?? "",
                    part:
                        part?.dataset.part!.slice(section.dataset.section!.length + 1) ??
                        next.find((s) => s.id === section?.dataset.section)?.parts[0] ??
                        ""
                };
            }

            setAt((old) => (old.section === now.section && old.part === now.part ? old : now));
        };

        const soon = () => {
            frame ||= requestAnimationFrame(look);
        };

        const release = (e: Event) => {
            if (!nav.current?.contains(e.target as Node)) {
                wanted.current = null;
            }
        };

        const area = nav.current!.parentElement!;
        const watch = new MutationObserver(soon);

        look();
        watch.observe(area, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"] });
        area.addEventListener("scroll", soon, { capture: true, passive: true });

        for (const kind of ["wheel", "touchmove", "keydown", "pointerdown"]) {
            area.addEventListener(kind, release, { passive: true });
        }

        return () => {
            cancelAnimationFrame(frame);
            watch.disconnect();
            area.removeEventListener("scroll", soon, { capture: true });

            for (const kind of ["wheel", "touchmove", "keydown", "pointerdown"]) {
                area.removeEventListener(kind, release);
            }
        };
    }, []);

    // The parts are in one line, and the one at hand stays in view.
    const line = useRef<HTMLDivElement>(null);

    useEffect(() => {
        const box = line.current;
        const chip = box?.querySelector<HTMLElement>("[aria-current]");

        if (box && chip) {
            box.scrollTo({
                left: chip.offsetLeft - (box.clientWidth - chip.offsetWidth) / 2,
                behavior: motion ? "smooth" : "instant"
            });
        }
    }, [at, motion]);

    const go = (section: string, part = "") => {
        const root = scroller();
        const stop = stops.find((s) => s.id === section);

        const group = root?.querySelector<HTMLElement>(`[data-section="${CSS.escape(section)}"]`);

        const el = part
            ? group?.querySelector<HTMLElement>(`[data-part="${CSS.escape(`${section}/${part}`)}"]`)
            : group;

        if (!root || !el) {
            return;
        }

        if (part) {
            openPart(el);
        }

        wanted.current = { section, part: part || stop?.parts[0] || "" };
        setAt(wanted.current);
        // In the settings the title of the section stays in view above its parts.
        const above = part && brief ? group!.firstElementChild!.clientHeight : 0;

        root.scrollTo({
            top: el.getBoundingClientRect().top - root.getBoundingClientRect().top + root.scrollTop - above,
            behavior: motion ? "smooth" : "instant"
        });
    };

    const i = stops.findIndex((s) => s.id === at.section);
    const now = stops[i];

    const parts = now?.parts ?? [];
    const useful = brief ? parts.length > 1 : stops.length > 1;

    const items: MenuItem[] = stops.map((s) => ({
        label: s.title,
        icon: sectionInfo(s.title)?.icon,
        checked: s.id === at.section,
        onSelect: () => go(s.id)
    }));

    return (
        <nav
            ref={nav}
            className={`section-nav ${brief ? "brief" : ""}`}
            aria-label="Sections of this view"
            hidden={!useful}
        >
            {useful && (
                <>
                    {!brief && (
                        <div className="now">
                            <button
                                type="button"
                                aria-haspopup="menu"
                                aria-label={`Section: ${now?.title ?? ""}`}
                                onClick={(e) => openMenu(e, items, "Sections")}
                            >
                                <Icon name={sectionInfo(now?.title ?? "")?.icon ?? "layers"} size={15} />
                                <b>{now?.title}</b>
                                <small>
                                    {i + 1} of {stops.length}
                                </small>
                                <Icon name="down" size={12} />
                            </button>
                            <IconButton
                                icon="up"
                                size={14}
                                label="Section before this one"
                                disabled={i <= 0}
                                onClick={() => go(stops[i - 1].id)}
                            />
                            <IconButton
                                icon="down"
                                size={14}
                                label="Next section"
                                disabled={i >= stops.length - 1}
                                onClick={() => go(stops[i + 1].id)}
                            />
                        </div>
                    )}
                    {parts.length > 1 && (
                        <div className="parts" ref={line}>
                            {parts.map((p) => (
                                <button
                                    key={p}
                                    type="button"
                                    aria-current={p === at.part ? "true" : undefined}
                                    onClick={() => go(at.section, p)}
                                >
                                    {p}
                                </button>
                            ))}
                        </div>
                    )}
                    {!brief && (
                        <div className="dashes" aria-hidden="true">
                            {stops.map((s, n) => (
                                <i key={s.id} className={n < i ? "past" : n === i ? "here" : ""} />
                            ))}
                        </div>
                    )}
                </>
            )}
        </nav>
    );
}
