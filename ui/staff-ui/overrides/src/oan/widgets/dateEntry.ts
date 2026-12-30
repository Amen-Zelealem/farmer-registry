import { setError } from '@openg2p/registry-widgets';

// Remove this compatibility layer once the package keeps partial date input and range errors stable.
type DateStore = { dispatch: (action: unknown) => unknown; getState: () => { widget: { errors?: Record<string, string[]> } } };
type Entry = { store: DateStore; message: string };
const wrapped = new WeakSet<object>();
const roots = new Map<Element, Entry>();
const unfinished = new WeakSet<HTMLInputElement>();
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
    document.addEventListener('focusout', reportUnfinished, true);
}

function dateBox(event: Event): HTMLInputElement | null {
    const target = event.target;
    return target instanceof HTMLInputElement && target.type === 'date' ? target : null;
}

function isUnfinished(input: HTMLInputElement): boolean {
    return /^0\d{3}-/.test(input.value) || (input.value === '' && input.validity.badInput);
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

function widgetId(input: HTMLInputElement): string | undefined {
    return input.closest<HTMLElement>('[data-widget-id]')?.dataset.widgetId;
}

function showFullDate(input: HTMLInputElement, afterBlur = false): void {
    const entry = entryFor(input);
    const id = widgetId(input);
    if (!entry || !id) return;
    queueMicrotask(() => {
        if ((afterBlur || unfinished.has(input)) && input.isConnected && entryFor(input) === entry)
            entry.store.dispatch(setError({ widgetId: id, errors: [entry.message] }));
    });
}

function holdUnfinished(event: Event): void {
    const input = dateBox(event);
    if (!input) return;
    if (isUnfinished(input)) {
        // A year starting with 0 is still being typed; wait until the browser reports all four digits.
        unfinished.add(input);
        event.stopImmediatePropagation();
        return;
    }
    unfinished.delete(input);
}

function reportUnfinished(event: Event): void {
    const input = dateBox(event);
    if (!input || (!unfinished.has(input) && !isUnfinished(input))) return;
    if (input.value === '' && !input.validity.badInput) {
        // Every part was deleted. The browser reported only the first deletion, so the empty box is reported now.
        const entry = entryFor(input);
        const id = widgetId(input);
        if (entry && id && entry.store.getState().widget.errors?.[id]?.length) entry.store.dispatch(setError({ widgetId: id, errors: [] }));
        unfinished.delete(input);
        input.dispatchEvent(new Event('input', { bubbles: true }));
        return;
    }
    // Keep the browser's partial value out of the store; let the package restore its controlled value.
    unfinished.add(input);
    showFullDate(input);
}

/** Stop one save after the package restores its controlled value; keep holding while the input is partial. */
export function blockDateErrors(event: Event, store: DateStore, scope: Element): boolean {
    const before = document.activeElement;
    for (const input of Array.from(scope.querySelectorAll<HTMLInputElement>('input[type="date"]'))) {
        const field = input.closest<HTMLElement>('[data-widget-id]');
        const id = field?.dataset.widgetId;
        const owner = entryFor(input);
        if (!field || !id || !owner || owner.store !== store || input.disabled || input.readOnly) continue;
        if (isUnfinished(input)) {
            unfinished.add(input);
            showFullDate(input);
            event.preventDefault();
            event.stopImmediatePropagation();
            field.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
            input.focus({ preventScroll: true });
            return true;
        }
        if (unfinished.has(input)) {
            showFullDate(input, true);
            unfinished.delete(input);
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
