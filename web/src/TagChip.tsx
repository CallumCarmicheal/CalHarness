import { useContext } from "react";
import { Icon } from "./icons";
import { findMade, MadeContext } from "./tags";

/** The id of a picture in a text: the picture opens large, the words lead to where it was made, and both show it in the tooltip. */
export function TagChip({ id }: { id: string }) {
  const { all, go } = useContext(MadeContext), made = findMade(all, id);
  if (!made) return <>#{id}</>;
  return (
    <span className="tag-chip" data-hint={made.label} {...(made.images.length ? { "data-pictures": JSON.stringify(made.images) } : {})}>
      {made.images[0] ? <button type="button" className="picture" aria-label={`Open ${made.label} large`}><img src={made.images[0]} alt={made.label} loading="lazy" /></button> : <Icon name="picture" size={13} />}
      <button type="button" className="go" aria-label={`#${id}, go to where it was made`} onClick={() => go(made)}>#{id}</button>
    </span>
  );
}
