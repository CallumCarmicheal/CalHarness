import { useEffect, useRef } from "react";

/** How long each layer takes to come close to the mouse, in ms. The glow has two, and the second one trails behind. */
const LAG = [150, 520];

/**
 * Light behind the chat that goes after the mouse. A pattern lights up in a round window: the window moves, and the pattern in it
 * moves back by as much, so it stays in place. Only transforms change, and nothing runs once it has arrived.
 */
export function Follow({ glow }: { glow: boolean }) {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const layer = root.current!, area = layer.parentElement!, spots = [...layer.children] as HTMLElement[];
    let to: [number, number] | null = null, frame = 0, last = 0;
    const at = spots.map(() => [0, 0]);
    const draw = (now: number) => {
      const passed = Math.min(now - last, 64);
      last = now;
      let far = false;
      spots.forEach((spot, i) => {
        const share = 1 - Math.exp(-passed / LAG[i]);
        for (const axis of [0, 1]) {
          const rest = to![axis] - at[i][axis];
          at[i][axis] += rest * share;
          if (Math.abs(rest) > 0.4) far = true;
        }
        const [x, y] = at[i];
        spot.style.transform = `translate(${x}px, ${y}px)`;
        const pattern = spot.firstElementChild as HTMLElement | null;
        if (pattern) pattern.style.transform = `translate(${-x}px, ${-y}px)`;
      });
      frame = far ? requestAnimationFrame(draw) : 0;
    };
    const move = (e: PointerEvent) => {
      if (e.pointerType === "touch") return;
      const box = layer.getBoundingClientRect(), next: [number, number] = [e.clientX - box.left, e.clientY - box.top];
      if (!layer.classList.contains("near")) {
        at.forEach((spot) => { [spot[0], spot[1]] = next; });  // It comes up where the mouse is, not from a corner.
        layer.classList.add("near");
      }
      to = next;
      if (!frame) { last = performance.now(); frame = requestAnimationFrame(draw); }
    };
    const leave = () => layer.classList.remove("near");
    area.addEventListener("pointermove", move, { passive: true });
    area.addEventListener("pointerleave", leave);
    return () => { cancelAnimationFrame(frame); area.removeEventListener("pointermove", move); area.removeEventListener("pointerleave", leave); };
  }, [glow]);
  return <div ref={root} className={`mouse-light ${glow ? "glows" : ""}`} aria-hidden="true">{glow ? <><i /><i /></> : <i><b /></i>}</div>;
}
