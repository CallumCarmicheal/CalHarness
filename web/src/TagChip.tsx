import { useContext } from "react";
import { Icon } from "./icons";
import { findMade, MadeContext } from "./tags";

/** The id of a picture in a text: a small picture that leads to where it was made. */
export function TagChip({ id }: { id: string }) {
  const { all, go } = useContext(MadeContext), made = findMade(all, id);
  if (!made) return <>#{id}</>;
  return (
    <button type="button" className="tag-chip" title={`${made.label}. Go to where it was made`} onClick={() => go(made)}>
      {made.images[0] ? <img src={made.images[0]} alt="" loading="lazy" /> : <Icon name="picture" size={13} />}#{id}
    </button>
  );
}
