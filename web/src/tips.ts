/** What something does, next to it as soon as the mouse rests there: `data-hint`, or any `title` in place of the slow tooltip of the browser. One element for the whole page, in the top layer, so it is also above dialogs. */
const FIRST = 300, NEXT = 600; // Before the first one, and for how long after it the others come at once.
const TEXT = 650; // For what is no button, such as the words of a prompt, which the mouse only passes over.
const GAP = 7;

export function installTips(): void {
  const tip = document.createElement("div");
  tip.className = "hover-tip";
  tip.popover = "manual";
  tip.setAttribute("aria-hidden", "true"); // The button has the same words as its label.
  document.body.append(tip);
  let on: HTMLElement | null = null, timer = 0, last = -Infinity, words = "", taken = false;

  const hide = () => {
    clearTimeout(timer);
    if (tip.matches(":popover-open")) { tip.hidePopover(); last = performance.now(); }
    if (on && taken && !on.title) on.title = words;
    on = null;
    taken = false;
  };
  const show = (el: HTMLElement) => {
    const now = el.dataset.hint || el.title || words; // It can have changed since the mouse came.
    if (!el.isConnected || !now) return;
    tip.textContent = now;
    tip.showPopover();
    const at = el.getBoundingClientRect(), { width, height } = tip.getBoundingClientRect();
    tip.style.left = `${Math.max(6, Math.min(innerWidth - width - 6, at.left + at.width / 2 - width / 2))}px`;
    tip.style.top = `${at.top - height - GAP >= 4 ? at.top - height - GAP : at.bottom + GAP}px`;
  };
  const wait = (target: EventTarget | null) => {
    const el = target instanceof Element ? target.closest<HTMLElement>("[data-hint], [title]") : null;
    if (el === on) return;
    hide();
    on = el instanceof HTMLElement ? el : null;
    if (!el || !on) return;
    words = el.dataset.hint || el.title;
    if (!el.dataset.hint) { el.title = ""; taken = true; } // Or the browser shows it too. It is back when the mouse leaves.
    const control = el.matches("button, a, input, select, label, summary");
    timer = window.setTimeout(() => show(el), !control ? TEXT : performance.now() - last < NEXT ? 0 : FIRST);
  };
  document.addEventListener("pointerover", (e) => { if (e.pointerType !== "touch") wait(e.target); });
  document.addEventListener("focusin", (e) => { if (e.target instanceof Element && e.target.matches(":focus-visible")) wait(e.target); });
  for (const end of ["pointerdown", "keydown", "scroll", "focusout", "wheel"]) document.addEventListener(end, hide, { capture: true, passive: true });
  document.documentElement.addEventListener("pointerleave", hide);
}
