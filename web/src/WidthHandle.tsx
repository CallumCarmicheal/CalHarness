/** The edge of a panel at the right, to pull it wider with the mouse or the arrow keys. It stands first in the panel. */
export function WidthHandle({
    label,
    value,
    min,
    max,
    step,
    widthAt,
    onResize
}: {
    label: string;
    value: number;
    min: number;
    max: number;
    /** What one press of an arrow key does. */
    step: number;
    /** The width when the edge is at this place in the window. */
    widthAt: (x: number, panel: HTMLElement) => number;
    onResize: (width: number) => void;
}) {
    return (
        <div
            role="separator"
            aria-label={label}
            aria-orientation="vertical"
            aria-valuemin={min}
            aria-valuemax={max}
            aria-valuenow={value}
            tabIndex={0}
            onPointerDown={(e) => {
                e.preventDefault();
                e.currentTarget.setPointerCapture(e.pointerId);
            }}
            onPointerMove={(e) => {
                if (e.currentTarget.hasPointerCapture(e.pointerId)) {
                    onResize(widthAt(e.clientX, e.currentTarget.parentElement!));
                }
            }}
            onKeyDown={(e) => {
                const by = { ArrowLeft: step, ArrowRight: -step }[e.key];

                if (by) {
                    e.preventDefault();
                    onResize(value + by);
                }
            }}
        />
    );
}
