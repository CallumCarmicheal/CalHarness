/** What a button with only an icon does, next to it as soon as the mouse rests there. One element for the whole page, in the top layer, so it is also above dialogs. */
const FIRST = 300, NEXT = 600; // Before the first one, and for how long after it the others come at once.
const GAP = 7;

export function installTips(): void {
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.popover = "manual";
  tip.setAttribute("aria-hidden", "true"); // The button has the same words as its label.
  document.body.append(tip);
  let on: HTMLElement | null = null, timer = 0, last = -Infinity;

  const hide = () => {
    clearTimeout(timer);
    if (tip.matches(":popover-open")) { tip.hidePopover(); last = performance.now(); }
    on = null;
  };
  const show = (el: HTMLElement) => {
    if (!el.isConnected || !el.dataset.hint) return;
    tip.textContent = el.dataset.hint;
    tip.showPopover();
    const at = el.getBoundingClientRect(), { width, height } = tip.getBoundingClientRect();
    tip.style.left = `${Math.max(6, Math.min(innerWidth - width - 6, at.left + at.width / 2 - width / 2))}px`;
    tip.style.top = `${at.top - height - GAP >= 4 ? at.top - height - GAP : at.bottom + GAP}px`;
  };
  const wait = (target: EventTarget | null) => {
    const el = target instanceof Element ? target.closest<HTMLElement>("[data-hint]") : null;
    if (el === on) return;
    hide();
    on = el;
    if (el) timer = window.setTimeout(() => show(el), performance.now() - last < NEXT ? 0 : FIRST);
  };
  document.addEventListener("pointerover", (e) => { if (e.pointerType !== "touch") wait(e.target); });
  document.addEventListener("focusin", (e) => { if (e.target instanceof Element && e.target.matches(":focus-visible")) wait(e.target); });
  for (const end of ["pointerdown", "keydown", "scroll", "focusout", "wheel"]) document.addEventListener(end, hide, { capture: true, passive: true });
  document.documentElement.addEventListener("pointerleave", hide);
}
