/** The edge of a panel, to pull it wider with the mouse or the arrow keys. */
export function WidthHandle({
    label,
    value,
    min,
    max,
    step,
    widthAt,
    onResize,
    left = false,
    onReset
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
    /** The panel is at the left of the window, so its edge moves the other way. */
    left?: boolean;
    /** By a double click. */
    onReset?: () => void;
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
            onDoubleClick={onReset}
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
                const wider = left ? step : -step;
                const by = { ArrowLeft: -wider, ArrowRight: wider }[e.key];

                if (by) {
                    e.preventDefault();
                    onResize(value + by);
                }
            }}
        />
    );
}
