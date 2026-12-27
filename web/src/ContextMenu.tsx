import { createContext, useCallback, useEffect, useLayoutEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { Icon, type IconName } from "./icons";

export type MenuItem = { label: string; icon?: IconName; danger?: boolean; disabled?: boolean; /** One of several choices. */ checked?: boolean; /** In place of the icon. */ mark?: ReactNode; /** A second line. */ detail?: string; /** At the right. */ end?: ReactNode; onSelect: () => void } | { heading: string } | "line";
/** With a label it is the menu of the button that was clicked, and opens beside that. */
type Open = (event: MouseEvent, items: MenuItem[], label?: string) => void;

/** Opens our menu at the pointer. The browser's own one stays for links, pictures, fields and selected text, and with Shift. */
export const MenuContext = createContext<Open>(() => {});

export function ContextMenus({ children }: { children: ReactNode }) {
  const [menu, setMenu] = useState<{ x: number; y: number; items: MenuItem[]; button?: Element; label?: string } | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const before = useRef<Element | null>(null);

  const open = useCallback<Open>((e, items, label) => {
    if (label !== undefined) {
      const button = e.currentTarget;
      const box = button.getBoundingClientRect();
      before.current = button;
      return setMenu((old) => (old?.button === button ? null : { x: box.left, y: box.bottom + 4, items, button, label }));
    }
    const target = e.target as HTMLElement;
    const selected = getSelection();
    if (e.shiftKey || target.closest("a, img, input, textarea, select") || (selected && !selected.isCollapsed && selected.containsNode(target, true))) return;
    e.preventDefault();
    e.stopPropagation();
    before.current = document.activeElement;
    setMenu({ x: e.clientX, y: e.clientY, items });
  }, []);
  const close = useCallback((refocus: boolean) => {
    setMenu(null);
    if (refocus && before.current instanceof HTMLElement) before.current.focus();
  }, []);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!menu || !el) return;
    const { width, height } = el.getBoundingClientRect();
    el.style.left = `${Math.max(6, Math.min(menu.x, innerWidth - width - 6))}px`;
    const above = menu.button && menu.y + height > innerHeight - 6;
    el.style.top = `${Math.max(6, above ? menu.button!.getBoundingClientRect().top - height - 4 : Math.min(menu.y, innerHeight - height - 6))}px`;
    el.querySelector<HTMLElement>("button:not(:disabled)")?.focus();
  }, [menu]);
  useEffect(() => {
    if (!menu) return;
    const away = (e: Event) => !ref.current?.contains(e.target as Node) && !menu.button?.contains(e.target as Node) && close(false);
    const gone = () => close(false);
    document.addEventListener("pointerdown", away, true);
    document.addEventListener("wheel", away, { capture: true, passive: true });
    window.addEventListener("blur", gone);
    window.addEventListener("resize", gone);
    return () => {
      document.removeEventListener("pointerdown", away, true);
      document.removeEventListener("wheel", away, true);
      window.removeEventListener("blur", gone);
      window.removeEventListener("resize", gone);
    };
  }, [menu, close]);

  return (
    <MenuContext.Provider value={open}>
      {children}
      {menu && (
        <div ref={ref} role="menu" aria-label={menu.label} className="context-menu" onContextMenu={(e) => e.preventDefault()} onKeyDown={(e) => {
          const options = [...ref.current!.querySelectorAll<HTMLElement>("button:not(:disabled)")];
          const at = options.indexOf(document.activeElement as HTMLElement);
          const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1 }[e.key];
          if (to !== undefined) options.at(to % options.length)?.focus();
          else if (e.key === "Escape" || e.key === "Tab") close(true);
          else return;
          e.preventDefault();
          e.stopPropagation();
        }}>
          {menu.items.map((item, i) => (item === "line" ? <hr key={i} /> : "heading" in item ? <h4 key={i}>{item.heading}</h4> : (
            <button key={i} type="button" role={item.checked === undefined ? "menuitem" : "menuitemradio"} aria-checked={item.checked} disabled={item.disabled} className={item.danger ? "failed" : ""} onClick={() => { close(true); item.onSelect(); }}>
              {item.checked !== undefined ? <span className={item.checked ? "tick" : "tick unseen"}><Icon name="check" size={15} /></span> : item.icon && <Icon name={item.icon} size={15} />}{item.mark}{item.detail ? <span className="two">{item.label}<small>{item.detail}</small></span> : item.label}{item.end && <span className="end">{item.end}</span>}
            </button>
          )))}
        </div>
      )}
    </MenuContext.Provider>
  );
}
