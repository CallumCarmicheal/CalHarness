import { useEffect, useRef, useState, type ReactNode } from "react";
import { readHex, toHex, toHsv, type Hsv } from "./colour";
import { Icon } from "./icons";

/** A button that opens a wheel to choose a colour, with the colours the user keeps. */
export function ColourPicker({
    label,
    value,
    saved,
    onSaved,
    onChange,
    className = "",
    children
}: {
    label: string;
    value: string;
    saved: string[];
    onSaved: (colours: string[]) => void;
    onChange: (colour: string) => void;
    className?: string;
    children?: ReactNode;
}) {
    const [open, setOpen] = useState(false);

    const button = useRef<HTMLButtonElement>(null);
    const panel = useRef<HTMLDivElement>(null);

    /** Kept apart from the value: black and grey have no hue, and it would jump to red. */
    const [hsv, setHsv] = useState<Hsv>(() => toHsv(value));
    const [typed, setTyped] = useState(value);
    const mine = useRef(value);

    useEffect(() => {
        if (value === mine.current) {
            return;
        }

        mine.current = value;
        setHsv(toHsv(value));
        setTyped(value);
    }, [value]);

    const pick = (next: Hsv) => {
        const hex = toHex(next);

        setHsv(next);
        setTyped(hex);

        if (hex === mine.current) {
            return;
        }

        mine.current = hex;
        onChange(hex);
    };

    useEffect(() => {
        if (!open) {
            return;
        }

        const box = panel.current!;
        const at = button.current!.getBoundingClientRect();

        const place = () => {
            const { width, height } = box.getBoundingClientRect();
            const below = at.bottom + 8;

            box.style.left = `${Math.max(8, Math.min(at.left, innerWidth - width - 8))}px`;
            box.style.top = `${Math.max(8, below + height > innerHeight - 8 ? (at.top - height - 8 >= 8 ? at.top - height - 8 : innerHeight - height - 8) : below)}px`;
        };

        place();
    }, [open]);

    const wheel = (e: React.PointerEvent<HTMLDivElement>) => {
        const r = e.currentTarget.getBoundingClientRect();
        const x = e.clientX - r.left - r.width / 2;
        const y = e.clientY - r.top - r.height / 2;

        pick([((Math.atan2(y, x) * 180) / Math.PI + 360) % 360, Math.min(1, Math.hypot(x, y) / (r.width / 2)), hsv[2]]);
    };

    const [h, s, v] = hsv;
    const angle = (h * Math.PI) / 180;
    const now = toHex(hsv);
    const kept = saved.includes(now);

    return (
        <>
            <button
                ref={button}
                type="button"
                className={`colour ${className}`}
                aria-label={label}
                title={label}
                aria-haspopup="dialog"
                aria-expanded={open}
                style={{ "--colour": value } as React.CSSProperties}
                onClick={() => panel.current!.togglePopover()}
            >
                {children}
            </button>
            <div
                ref={panel}
                popover="auto"
                className="colour-panel"
                role="dialog"
                aria-label={label}
                onToggle={(e) => setOpen(e.newState === "open")}
            >
                {open && (
                    <>
                        <div
                            className="wheel"
                            role="slider"
                            tabIndex={0}
                            aria-label="Colour"
                            aria-valuemin={0}
                            aria-valuemax={360}
                            aria-valuenow={Math.round(h)}
                            aria-valuetext={`Hue ${Math.round(h)}°, strength ${Math.round(s * 100)}%`}
                            title="Drag, or use the arrow keys"
                            onPointerDown={(e) => {
                                e.currentTarget.setPointerCapture(e.pointerId);
                                wheel(e);
                            }}
                            onPointerMove={(e) => {
                                if (e.buttons & 1) {
                                    wheel(e);
                                }
                            }}
                            onKeyDown={(e) => {
                                const [turn, more] = (
                                    {
                                        ArrowLeft: [-1, 0],
                                        ArrowRight: [1, 0],
                                        ArrowUp: [0, 1],
                                        ArrowDown: [0, -1]
                                    } as Record<string, [number, number]>
                                )[e.key] ?? [0, 0];

                                if (!turn && !more) {
                                    return;
                                }

                                e.preventDefault();
                                const by = e.shiftKey ? 10 : 2;

                                pick([(h + turn * by + 360) % 360, Math.min(1, Math.max(0, s + (more * by) / 100)), v]);
                            }}
                        >
                            <i style={{ opacity: 1 - v }} />
                            <b
                                style={{
                                    left: `${50 + 50 * s * Math.cos(angle)}%`,
                                    top: `${50 + 50 * s * Math.sin(angle)}%`,
                                    background: now
                                }}
                            />
                        </div>
                        <input
                            type="range"
                            className="shade"
                            aria-label="Brightness"
                            min={0}
                            max={100}
                            value={Math.round(v * 100)}
                            style={{ "--full": toHex([h, s, 1]) } as React.CSSProperties}
                            onChange={(e) => pick([h, s, e.target.valueAsNumber / 100])}
                        />
                        <div className="colour-code">
                            <i style={{ background: now }} />
                            <input
                                className="code"
                                aria-label="Colour code"
                                spellCheck={false}
                                maxLength={9}
                                value={typed}
                                aria-invalid={!readHex(typed)}
                                onBlur={() => setTyped(now)}
                                onChange={(e) => {
                                    setTyped(e.target.value);
                                    const hex = readHex(e.target.value);

                                    if (hex && hex !== mine.current) {
                                        mine.current = hex;
                                        setHsv(toHsv(hex));
                                        onChange(hex);
                                    }
                                }}
                            />
                            <button
                                type="button"
                                disabled={kept || saved.length >= MOST}
                                onClick={() => onSaved([...saved, now])}
                            >
                                <Icon name={kept ? "check" : "plus"} size={13} />
                                {kept ? "Saved" : "Save"}
                            </button>
                        </div>
                        <div className="colour-saved" role="group" aria-label="Your colours">
                            {saved.map((c) => (
                                <span key={c}>
                                    <button
                                        type="button"
                                        aria-label={`Use ${c}`}
                                        title={c}
                                        aria-pressed={c === now}
                                        style={{ background: c }}
                                        onClick={() => pick(toHsv(c))}
                                    />
                                    <button
                                        type="button"
                                        className="drop"
                                        aria-label={`Remove ${c}`}
                                        title={`Remove ${c}`}
                                        onClick={() => onSaved(saved.filter((x) => x !== c))}
                                    >
                                        <Icon name="close" size={9} />
                                    </button>
                                </span>
                            ))}
                            {!saved.length && (
                                <small>Colours you save are kept here, and beside the accent colours.</small>
                            )}
                        </div>
                    </>
                )}
            </div>
        </>
    );
}

export const MOST = 40;
