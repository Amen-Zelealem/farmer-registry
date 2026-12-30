import { setError } from '@openg2p/registry-widgets';

// Remove this compatibility layer once the package keeps partial date input and range errors stable.
type DateStore = { dispatch: (action: unknown) => unknown; getState: () => { widget: { errors?: Record<string, string[]> } } };
type Entry = { store: DateStore; message: string };
const wrapped = new WeakSet<object>();
const roots = new Map<Element, Entry>();
let listenersInstalled = false;

function sameMessages(a: unknown, b: unknown): boolean {
    return Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((message, index) => message === b[index]);
}

export function installDateEntry(store: DateStore, root?: Element, message = 'Enter the full date'): void {
    if (root) {
        roots.set(root, { store, message });
        root.setAttribute('data-oan-date-store', '');
    }
    if (!wrapped.has(store)) {
        const original = store.dispatch.bind(store);
        store.dispatch = (action: unknown) => {
            const value = action as { type?: unknown; payload?: { widgetId?: unknown; errors?: unknown } };
            const id = value?.payload?.widgetId;
            if (keepsMessage(store, action)) return action;
            // The package repeats equal errors on each redraw; dropping them prevents the update loop.
            if (value?.type === 'widget/setError' && typeof id === 'string' &&
                sameMessages(store.getState().widget.errors?.[id], value.payload?.errors)) return action;
            return original(action);
        };
        wrapped.add(store);
    }
    if (listenersInstalled || typeof document === 'undefined') return;
    listenersInstalled = true;
    document.addEventListener('input', holdUnfinished, true);
    document.addEventListener('change', holdUnfinished, true);
    document.addEventListener('focusout', leaveDate, true);
    document.addEventListener('mousedown', () => { mouseDown = true; }, true);
    for (const up of UP) document.addEventListener(up, () => { mouseDown = false; }, true);
}

function entryFor(node: Element): Entry | undefined {
    for (const root of roots.keys()) if (!root.isConnected) roots.delete(root);
    const local = node.closest('[data-oan-date-store]');
    if (local && roots.has(local)) return roots.get(local);
    for (let ancestor: Element | null = node; ancestor; ancestor = ancestor.parentElement) {
        const id = (ancestor as HTMLElement).dataset.widgetId;
        if (!id) continue;
        const matches = [...roots.entries()].filter(([root]) =>
            [...root.querySelectorAll<HTMLElement>('[data-widget-id]')].some((field) => field.dataset.widgetId === id));
        if (matches.length === 1) return matches[0][1];
    }
    return roots.size === 1 ? roots.values().next().value : undefined;
}

// A box that is left with an unfinished date gets back the date from before it was entered. While day and month are
// typed the browser already reports whole dates with the old year, so the page may hold a mixture by then.
type Visit = { before: string; last: string; partial: boolean };
type Hold = { input: HTMLInputElement; seen: boolean; shown: boolean; over: boolean; latest?: unknown };
const visits = new WeakMap<HTMLInputElement, Visit>();
const holds = new WeakMap<object, Map<string, Hold>>();
let mouseDown = false;
/** A Save that turned grey under the mouse, because the earlier date came back, gets no mouseup, only a pointerup. */
const UP = ['pointerup', 'mouseup'];
function afterMouseUp(run: () => void): void {
    const once = new AbortController();
    for (const up of UP) document.addEventListener(up, () => { once.abort(); setTimeout(run); }, { capture: true, signal: once.signal });
}

function heldField(store: DateStore, id: unknown): Hold | undefined {
    const hold = typeof id === 'string' ? holds.get(store)?.get(id) : undefined;
    if (hold?.input.isConnected) return hold;
    if (hold) holds.get(store)?.delete(id as string);
    return undefined;
}
/** The message stays until the date is finished or cleared: the package clears it whenever the box is left. */
function keepsMessage(store: DateStore, action: unknown): boolean {
    const { type, payload } = (action ?? {}) as { type?: unknown; payload?: { widgetId?: unknown } };
    const hold = type === 'widget/setError' ? heldField(store, payload?.widgetId) : undefined;
    if (hold) hold.latest = action;
    return !!hold;
}
function release(store: DateStore, id: string): void {
    const hold = heldField(store, id);
    if (!hold) return;
    hold.over = true;
    const clear = () => {
        if (!hold.over || holds.get(store)?.get(id) !== hold) return;
        holds.get(store)?.delete(id);
        store.dispatch(hold.latest ?? setError({ widgetId: id, errors: [] }));
    };
    // A message that goes away between mouse down and mouse up moves the button away from the click.
    if (mouseDown) afterMouseUp(clear);
    else clear();
}
function showMessage(entry: Entry, id: string, hold: Hold): void {
    if (hold.shown || heldField(entry.store, id) !== hold) return;
    hold.shown = true;
    holds.get(entry.store)?.delete(id);
    entry.store.dispatch(setError({ widgetId: id, errors: [entry.message] }));
    holds.get(entry.store)?.set(id, hold);
}

function dateInput(target: EventTarget | null): HTMLInputElement | null {
    return target instanceof HTMLInputElement && target.type === 'date' ? target : null;
}
function isUnfinished(input: HTMLInputElement): boolean {
    return /^0\d{3}-/.test(input.value) || (input.value === '' && input.validity.badInput);
}
function idOf(input: HTMLInputElement): string | undefined {
    return input.closest<HTMLElement>('[data-widget-id]')?.dataset.widgetId;
}
function report(input: HTMLInputElement): void {
    input.dispatchEvent(new Event('input', { bubbles: true }));
}

/** The typing since the box was last left. React keeps the date the page holds in the box's value attribute. */
function visitOf(input: HTMLInputElement): Visit {
    const visit = visits.get(input) ?? { before: input.defaultValue, last: input.defaultValue, partial: false };
    visits.set(input, visit);
    return visit;
}
function holdUnfinished(event: Event): void {
    const input = dateInput(event.target);
    if (!input) return;
    const visit = visitOf(input);
    if (isUnfinished(input)) {
        visit.partial = true;
        event.stopImmediatePropagation();
        return;
    }
    Object.assign(visit, { last: input.value, partial: false });
    const entry = entryFor(input);
    const id = idOf(input);
    if (entry && id) release(entry.store, id);
}
function leaveDate(event: Event): void {
    const input = dateInput(event.target);
    if (!input) return;
    settle(input);
    visits.delete(input);
}
function settle(input: HTMLInputElement): void {
    const visit = visitOf(input);
    const entry = entryFor(input);
    const id = idOf(input);
    if (!entry || !id) return;
    if (input.value === '' && !input.validity.badInput) {
        // Every part was deleted. The browser reported only the first deletion, so the empty box is reported now.
        if (visit.last || heldField(entry.store, id)) report(input);
        return;
    }
    if (!visit.partial && !isUnfinished(input)) return;
    if (visit.before || visit.last) {
        // The prototype's setter, as a user's change: React keeps its own on the box to notice what the page wrote.
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set?.call(input, visit.before);
        report(input);
    }
    const held = heldField(entry.store, id);
    if (held) {
        // Left unfinished once more, with the message still there: the next save waits again.
        if (held.over) Object.assign(held, { over: false, seen: false });
        return;
    }
    const hold: Hold = { input, seen: false, shown: false, over: false };
    if (!holds.has(entry.store)) holds.set(entry.store, new Map());
    holds.get(entry.store)?.set(id, hold);
    // A message that appears between mouse down and mouse up moves the button away from the click.
    if (mouseDown) afterMouseUp(() => showMessage(entry, id, hold));
    else showMessage(entry, id, hold);
}
/** True when a save must wait: always while the date is half typed, once after the earlier date came back. */
function mustWait(input: HTMLInputElement, entry: Entry, id: string): boolean {
    if (isUnfinished(input)) settle(input);
    const hold = heldField(entry.store, id);
    if (!hold) return false;
    if ((hold.seen || hold.over) && !isUnfinished(input)) {
        release(entry.store, id);
        return false;
    }
    hold.seen = true;
    showMessage(entry, id, hold);
    return true;
}

/** Stop one save after the package restores its controlled value; keep holding while the input is partial. */
export function blockDateErrors(event: Event, store: DateStore, scope: Element): boolean {
    const before = document.activeElement;
    for (const input of Array.from(scope.querySelectorAll<HTMLInputElement>('input[type="date"]'))) {
        const field = input.closest<HTMLElement>('[data-widget-id]');
        const id = field?.dataset.widgetId;
        const owner = entryFor(input);
        if (!field || !id || !owner || owner.store !== store || input.disabled || input.readOnly) continue;
        if (mustWait(input, owner, id)) {
            event.preventDefault();
            event.stopImmediatePropagation();
            field.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
            input.focus({ preventScroll: true });
            return true;
        }
        if (!owner.store.getState().widget.errors?.[id]?.length || !input.value) continue;
        input.focus({ preventScroll: true });
        input.blur();
        if (!owner.store.getState().widget.errors?.[id]?.length) continue;
        event.preventDefault();
        event.stopImmediatePropagation();
        field.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
        input.focus({ preventScroll: true });
        return true;
    }
    if (before instanceof HTMLElement && before !== document.activeElement) before.focus({ preventScroll: true });
    return false;
}
