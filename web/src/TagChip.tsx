import { useContext } from "react";
import { Icon } from "./icons";
import { LibraryContext } from "./LibraryView";
import { titleOf, useNames } from "./named";
import { findMade, MadeContext } from "./tags";

/** The id of a picture in a text: the picture opens large, the words lead to where it was made, and both show it in the tooltip. */
export function TagChip({ id }: { id: string }) {
    return /^(lib|kb):/.test(id) ? (
        <NamedChip kind={id.split(":")[0]} id={id.slice(id.indexOf(":") + 1)} />
    ) : (
        <MadeChip id={id} />
    );
}

function MadeChip({ id }: { id: string }) {
    const { all, go } = useContext(MadeContext);
    const made = findMade(all, id);

    if (!made) {
        return <>#{id}</>;
    }

    return (
        <span
            className="tag-chip"
            data-hint={made.partial ? `${made.label} (not finished)` : made.label}
            {...(made.images.length ? { "data-pictures": JSON.stringify(made.images) } : {})}
        >
            {made.images[0] ? (
                <button type="button" className="picture" aria-label={`Open ${made.label} large`}>
                    <img src={made.images[0]} alt={made.label} loading="lazy" />
                </button>
            ) : (
                <Icon name="picture" size={13} />
            )}
            <button
                type="button"
                className="go"
                aria-label={`#${id}, go to where it was made`}
                onClick={() => go(made)}
            >
                #{id}
            </button>
        </span>
    );
}

/** Something of the Library, by its name as it is now. Pressed it opens there. */
function NamedChip({ kind, id }: { kind: string; id: string }) {
    const all = useNames();
    const open = useContext(LibraryContext);
    const item = all?.find((i) => i.id === id);
    const title = titleOf(id);

    if (!title) {
        return (
            <>
                #{kind}:{id}
            </>
        );
    }

    if (!item) {
        return (
            <span
                className={`tag-chip named ${all ? "gone" : ""}`}
                data-hint={all ? "This is not in the Library any more" : undefined}
            >
                <Icon name="text" size={13} />
                <span className="go">{title}</span>
            </span>
        );
    }

    return (
        <span className="tag-chip named" data-hint={item.path}>
            {item.url ? (
                <button
                    type="button"
                    className="picture"
                    data-pictures={JSON.stringify([item.url])}
                    aria-label={`Open ${title} large`}
                >
                    <img src={item.url} alt="" loading="lazy" />
                </button>
            ) : (
                <Icon name={item.kind === "folder" ? (item.base ? "book" : "folder") : "text"} size={13} />
            )}
            <button type="button" className="go" aria-label={`${title}, open in the Library`} onClick={() => open(id)}>
                {title}
            </button>
        </span>
    );
}
