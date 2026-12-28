import {
    useContext,
    useEffect,
    useId,
    useLayoutEffect,
    useRef,
    useState,
    type ButtonHTMLAttributes,
    type CSSProperties,
    type ReactNode
} from "react";
import { MenuContext, type MenuItem } from "./ContextMenu";
import { useCopy } from "./hooks";
import { Icon, type IconName } from "./icons";
import { sectionInfo } from "./sections";

type IconButtonProps = { icon: IconName; label: string; size?: number } & ButtonHTMLAttributes<HTMLButtonElement>;

export function IconButton({ icon, label, size, className = "", ...rest }: IconButtonProps) {
    return (
        <button
            type="button"
            className={`icon-button ${className}`}
            aria-label={label}
            data-hint={"data-tip" in rest ? undefined : label}
            {...rest}
        >
            <Icon name={icon} size={size} />
        </button>
    );
}

export function Dialog({
    title,
    onClose,
    children,
    wide,
    className = ""
}: {
    title: string;
    onClose: () => void;
    children: ReactNode;
    wide?: boolean;
    className?: string;
}) {
    const ref = useRef<HTMLDialogElement>(null);

    useEffect(() => {
        const dialog = ref.current!;

        dialog.showModal();
        return () => dialog.close();
    }, []);

    return (
        <dialog
            ref={ref}
            className={`${wide ? "wide" : ""} ${className}`}
            aria-label={title}
            onCancel={(e) => {
                e.preventDefault();
                onClose();
            }}
            onMouseDown={(e) => e.target === e.currentTarget && onClose()}
        >
            <div className="dialog-body">
                <header>
                    <h2>{title}</h2>
                    <IconButton icon="close" label="Close" onClick={onClose} />
                </header>
                {children}
            </div>
        </dialog>
    );
}

export interface ConfirmRequest {
    title: string;
    text: string;
    action: string;
    safe?: boolean;
    /** Another way to do it. */
    other?: { label: string; run: () => void };
    /** Enter does it, and Escape does not. For what was started with the keyboard. */
    enter?: boolean;
    /** Something more to do with it, off at first. */
    check?: {
        label: string;
        hint?: string;
        /** What to be warned of, and what the button says, once it is on. */
        warning?: string;
        action?: string;
        text?: string;
        /** Asked once more before it is done. */
        sure?: { title: string; text: string; action: string };
    };
    run: (checked: boolean) => void;
}

export function Confirm({ request, onClose }: { request: ConfirmRequest; onClose: () => void }) {
    const [checked, setChecked] = useState(false);
    const [asking, setAsking] = useState(false);

    const sure = checked ? request.check?.sure : undefined;
    const go = useRef<HTMLButtonElement>(null);

    useEffect(() => {
        if (request.enter) {
            go.current?.focus();
        }
    }, [request]); // The window has opened by now, and has put the focus on its first button.

    if (sure && asking) {
        return (
            <Dialog key="sure" title={sure.title} onClose={onClose}>
                <p className="confirm-warning" role="alert">
                    <Icon name="warning" size={26} />
                    <b>{sure.text}</b>
                </p>
                <footer className="sure">
                    <button type="button" autoFocus onClick={() => setAsking(false)}>
                        Go back
                    </button>
                    <button
                        type="button"
                        className="danger"
                        onClick={() => {
                            onClose();
                            request.run(true);
                        }}
                    >
                        {sure.action}
                    </button>
                </footer>
            </Dialog>
        );
    }

    return (
        <Dialog key="first" title={request.title} onClose={onClose}>
            <p className="confirm-text">{(checked && request.check?.text) || request.text}</p>
            {request.check && (
                <label className={`confirm-check ${checked && request.check.warning ? "risky" : ""}`}>
                    <input
                        type="checkbox"
                        role={request.check.warning ? "switch" : undefined}
                        checked={checked}
                        onChange={(e) => setChecked(e.target.checked)}
                    />
                    <span>
                        {request.check.label}
                        {request.check.hint && <small>{request.check.hint}</small>}
                    </span>
                </label>
            )}
            {checked && request.check?.warning && (
                <p className="confirm-warning" role="alert">
                    <Icon name="warning" size={26} />
                    <b>{request.check.warning}</b>
                </p>
            )}
            <footer>
                <button type="button" autoFocus={!request.enter} onClick={onClose}>
                    Cancel{request.enter && <kbd>Esc</kbd>}
                </button>
                {request.other && (
                    <button
                        type="button"
                        onClick={() => {
                            onClose();
                            request.other!.run();
                        }}
                    >
                        {request.other.label}
                    </button>
                )}
                <button
                    ref={go}
                    type="button"
                    className={request.safe ? "primary" : "danger"}
                    onClick={() => {
                        if (sure) {
                            return setAsking(true);
                        }

                        onClose();
                        request.run(checked);
                    }}
                >
                    {(checked && request.check?.action) || request.action}
                    {request.enter && <kbd>Enter</kbd>}
                </button>
            </footer>
        </Dialog>
    );
}

/** Follows a media query. */
export function useMedia(query: string): boolean {
    const [on, setOn] = useState(() => matchMedia(query).matches);

    useEffect(() => {
        const media = matchMedia(query);
        const change = () => setOn(media.matches);

        change();
        media.addEventListener("change", change);
        return () => media.removeEventListener("change", change);
    }, [query]);

    return on;
}

/** A button that opens the same kind of menu as a right-click. */
export function Menu({
    icon,
    label,
    items,
    size = 12
}: {
    icon: IconName;
    label: string;
    size?: number;
    items: MenuItem[];
}) {
    const openMenu = useContext(MenuContext);

    return (
        <IconButton
            icon={icon}
            label={label}
            size={size}
            aria-haspopup="menu"
            onClick={(e) => openMenu(e, items, label)}
        />
    );
}

export function CopyButton({ text, label = "Copy" }: { text: () => string; label?: string }) {
    const { copied, copy } = useCopy();

    return (
        <IconButton icon={copied ? "check" : "copy"} label={copied ? "Copied" : label} onClick={() => copy(text())} />
    );
}

/** A search that opens from a button in a bar. Escape empties it and folds it away again. */
export function FoldedSearch({
    label,
    placeholder,
    value,
    onChange,
    onClose
}: {
    label: string;
    placeholder: string;
    value: string;
    onChange: (query: string) => void;
    onClose: () => void;
}) {
    return (
        <input
            type="search"
            autoFocus
            aria-label={label}
            placeholder={placeholder}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={(e) => {
                if (e.key === "Escape") {
                    e.stopPropagation();
                    onChange("");
                    onClose();
                }
            }}
        />
    );
}

/** A titled set of settings. The settings dialog finds it by its title. */
export function Group({
    title,
    id = title,
    about,
    icon,
    action,
    children
}: {
    title: string;
    /** Where titles may repeat. */
    id?: string;
    about?: string;
    icon?: IconName;
    /** A button beside the title. */
    action?: ReactNode;
    children: ReactNode;
}) {
    const info = about !== undefined && icon ? { about, icon } : sectionInfo(title);

    return (
        <section className="group" data-section={id}>
            <header>
                {info && <Icon name={info.icon} size={18} />}
                <h3>{title}</h3>
                {info && <p>{info.about}</p>}
                {action}
            </header>
            {children}
        </section>
    );
}

/** A sub-heading in a section. Those of the app itself are listed in sections.ts. */
export const Part = ({
    of,
    name,
    open,
    note,
    onOpen
}: {
    of: string;
    name: string;
    /** Only for one that can be closed. */
    open?: boolean;
    /** Beside it while it is closed. */
    note?: string;
    onOpen?: (open: boolean) => void;
}) => (
    <h4 className="part" data-part={`${of}/${name}`}>
        {onOpen ? (
            <button
                type="button"
                aria-expanded={open}
                data-note={open ? undefined : note}
                onClick={() => onOpen(!open)}
            >
                <Icon name="down" size={13} />
                {name}
            </button>
        ) : (
            name
        )}
    </h4>
);

/** Opens the closed part that something is in, or that it is the heading of. Says whether there was one. */
export function openPart(el: HTMLElement): boolean {
    let head: Element | null = el;

    while (head && !(head instanceof HTMLElement && head.dataset.part)) {
        head = head.previousElementSibling;
    }

    const button = head?.querySelector<HTMLElement>("button[aria-expanded=false]");

    button?.click();
    return !!button;
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
    return (
        <label className="field">
            <span>{label}</span>
            {children}
            {hint && <small>{hint}</small>}
        </label>
    );
}

export function Switch({
    label,
    hint,
    checked,
    disabled,
    onChange
}: {
    label: string;
    hint?: string;
    checked: boolean;
    disabled?: boolean;
    onChange: (on: boolean) => void;
}) {
    const id = useId();

    return (
        <div className={`switch-row ${disabled ? "disabled" : ""}`}>
            <label htmlFor={id}>{label}</label>
            <input
                id={id}
                type="checkbox"
                role="switch"
                checked={checked}
                disabled={disabled}
                aria-describedby={hint && `${id}-hint`}
                onChange={(e) => onChange(e.target.checked)}
            />
            {hint && <small id={`${id}-hint`}>{hint}</small>}
        </div>
    );
}

/** A few options side by side. Radio buttons underneath, so the arrow keys work. */
export function Choice<T extends string>({
    label,
    options,
    value,
    onChange
}: {
    label: string;
    options: Record<T, string>;
    value: T;
    onChange: (value: T) => void;
}) {
    const name = useId();

    return (
        <fieldset className="choice">
            <legend>{label}</legend>
            <div>
                {(Object.entries(options) as [T, string][]).map(([id, text]) => (
                    <label key={id}>
                        <input type="radio" name={name} checked={value === id} onChange={() => onChange(id)} />
                        <span>{text}</span>
                    </label>
                ))}
            </div>
        </fieldset>
    );
}

/** One of a few that are always there, as a bar with cuts at an angle and a marker that slides. */
export function Slant<T extends string>({
    label,
    options,
    value,
    off = [],
    onChange
}: {
    label: string;
    options: Partial<Record<T, ReactNode>>;
    value: T;
    /** Those that cannot be chosen now. */
    off?: T[];
    onChange: (value: T) => void;
}) {
    const name = useId();
    const all = Object.entries(options) as [T, ReactNode][];
    const at = all.findIndex(([id]) => id === value);

    return (
        <fieldset
            className="slant"
            style={{ "--of": all.length, "--at": at } as CSSProperties}
            data-end={at === 0 ? "first" : at === all.length - 1 ? "last" : undefined}
        >
            <legend>{label}</legend>
            <div>
                <i aria-hidden="true" />
                {all.map(([id, text]) => (
                    <label key={id}>
                        <input
                            type="radio"
                            name={name}
                            checked={value === id}
                            disabled={off.includes(id)}
                            onChange={() => onChange(id)}
                        />
                        <span>{text}</span>
                    </label>
                ))}
            </div>
        </fieldset>
    );
}

/** One setting on one line, and below it what the choice means. */
export const Row = ({ name, why, children }: { name: string; why?: string; children: ReactNode }) => (
    <div className="share-row">
        <span aria-hidden="true">{name}</span>
        {children}
        {why && <small aria-live="polite">{why}</small>}
    </div>
);

export function Slider({
    label,
    value,
    min,
    max,
    step = 1,
    show,
    onChange
}: {
    label: string;
    value: number;
    min: number;
    max: number;
    step?: number;
    show: (value: number) => string;
    onChange: (value: number) => void;
}) {
    return (
        <label className="field slider">
            <span>
                {label}
                <output>{show(value)}</output>
            </span>
            <input
                type="range"
                aria-label={label}
                aria-valuetext={show(value)}
                min={min}
                max={max}
                step={step}
                value={value}
                style={{ "--done": `${((value - min) / (max - min)) * 100}%` } as React.CSSProperties}
                onChange={(e) => onChange(e.target.valueAsNumber)}
            />
        </label>
    );
}

/** An image that opens large: `PictureViewer` takes the click. */
export function Picture({ src, alt }: { src: string; alt: string }) {
    return (
        <button type="button" className="picture" title="Open large">
            <img src={src} alt={alt} />
        </button>
    );
}

/** Between a result and its code. The other one can be much shorter, so its start is shown when that was scrolled past. */
export function useShowCode() {
    const block = useRef<HTMLElement>(null);
    const [showCode, setShowCode] = useState(false);
    const turned = useRef(false);

    useLayoutEffect(() => {
        if (!turned.current) {
            return;
        }

        turned.current = false;
        let scroller = block.current?.parentElement;

        while (scroller && !/auto|scroll/.test(getComputedStyle(scroller).overflowY)) {
            scroller = scroller.parentElement;
        }

        if (scroller && block.current!.getBoundingClientRect().top < scroller.getBoundingClientRect().top) {
            block.current!.scrollIntoView({ block: "start", behavior: "instant" });
        }
    }, [showCode]);

    return {
        block,
        showCode,
        setShowCode: (next: boolean) => {
            turned.current = true;
            setShowCode(next);
        }
    };
}
