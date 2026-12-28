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
        const layer = root.current!;
        const area = layer.parentElement!;
        const spots = [...layer.children] as HTMLElement[];

        let to: [number, number] | null = null;
        let frame = 0;
        let last = 0;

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

                    if (Math.abs(rest) > 0.4) {
                        far = true;
                    }
                }

                const [x, y] = at[i];

                spot.style.transform = `translate(${x}px, ${y}px)`;
                const pattern = spot.firstElementChild as HTMLElement | null;

                if (pattern) {
                    pattern.style.transform = `translate(${-x}px, ${-y}px)`;
                }
            });

            frame = far ? requestAnimationFrame(draw) : 0;
        };

        const move = (e: PointerEvent) => {
            if (e.pointerType !== "touch") {
                go(e.clientX, e.clientY);
            }
        };

        /** A live view is a frame, which has the mouse for itself. It says where it is. */
        const inFrame = (e: Event) => {
            const { x, y } = (e as CustomEvent<{ x: number; y: number }>).detail;

            go(x, y);
        };

        const go = (x: number, y: number) => {
            const box = layer.getBoundingClientRect();
            const next: [number, number] = [x - box.left, y - box.top];

            if (!layer.classList.contains("near")) {
                at.forEach((spot) => {
                    [spot[0], spot[1]] = next;
                }); // It comes up where the mouse is, not from a corner.

                layer.classList.add("near");
            }

            to = next;

            if (!frame) {
                last = performance.now();
                frame = requestAnimationFrame(draw);
            }
        };

        const leave = () => layer.classList.remove("near");

        area.addEventListener("pointermove", move, { passive: true, capture: true }); // Before anything in a reply can keep it.
        area.addEventListener("mouse-in-frame", inFrame);
        area.addEventListener("pointerleave", leave);

        return () => {
            cancelAnimationFrame(frame);
            area.removeEventListener("pointermove", move, { capture: true });
            area.removeEventListener("mouse-in-frame", inFrame);
            area.removeEventListener("pointerleave", leave);
        };
    }, [glow]);

    return (
        <div ref={root} className={`mouse-light ${glow ? "glows" : ""}`} aria-hidden="true">
            {glow ? (
                <>
                    <i />
                    <i />
                </>
            ) : (
                <i>
                    <b />
                </i>
            )}
        </div>
    );
}
