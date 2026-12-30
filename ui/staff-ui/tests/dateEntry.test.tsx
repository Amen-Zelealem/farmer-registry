import { act, createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
    WidgetProvider,
    createWidgetStore,
    setError,
    setValues,
    widgetRegistry,
    type WidgetStore,
} from '@openg2p/registry-widgets';
import { createRoot, type Root } from 'react-dom/client';
import { installDateEntry } from '../overrides/src/oan/widgets/dateEntry';
import { installNextGuard } from '../overrides/src/oan/intake/nextGuard';
import { installSubmitOnce } from '../overrides/src/oan/intake/submitOnce';
import { recordWidgetConfigs } from '../overrides/src/oan/intake/widgetConfigs';

const ROOT = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const translate = (key: string) => key;
let mounted: Root | undefined;
let host: HTMLElement | undefined;

function config(id = 'birth_date') {
    return {
        widget: 'date', 'widget-id': id, 'widget-label': id,
        'widget-data-path': `${ROOT}.${id}`, 'widget-type': 'input',
        'widget-data-format': { calendar: 'gregory', dateFormat: 'YYYY-MM-DD', inputMethod: 'picker', dateConstraint: 'past-only' },
        'widget-data-options': { minDate: '1900-01-01', maxDate: '2026-12-06' },
    };
}

async function mountDate(store: WidgetStore, id = 'birth_date') {
    host = document.createElement('div');
    document.body.append(host);
    mounted = createRoot(host);
    recordWidgetConfigs();
    const DateWidget = widgetRegistry.getAll().find((entry) => entry.widget === 'date')?.component;
    expect(DateWidget).toBeTruthy();
    await act(async () => mounted!.render(createElement(Provider as never, { store }, createElement(
        WidgetProvider as never,
        { store, t: translate },
        createElement(DateWidget as never, { config: config(id) }),
    ))));
    return host.querySelector<HTMLInputElement>('input[type="date"]')!;
}

function typeNativeValue(input: HTMLInputElement, value: string, type = 'input') {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
    setter?.call(input, value);
    input.dispatchEvent(new Event(type, { bubbles: true }));
}

afterEach(() => {
    act(() => mounted?.unmount());
    document.body.replaceChildren();
    mounted = undefined;
    host = undefined;
    vi.useRealTimers();
});

describe('date entry protection around the package widget', () => {
    it('reproduces the package parser defect without date entry protection', async () => {
        const store = createWidgetStore();
        const input = await mountDate(store);
        await act(async () => typeNativeValue(input, '0001-10-05'));
        expect((store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBe('1901-10-05');
        expect(input.value).toBe('1901-10-05');
    });

    it('keeps the browser year buffer until all four digits are typed', async () => {
        const store = createWidgetStore();
        installDateEntry(store);
        const input = await mountDate(store);
        const values = ['0001-10-05', '0019-10-05', '0198-10-05', '1985-10-05'];
        const expected = [undefined, undefined, undefined, '1985-10-05'];
        for (let i = 0; i < values.length; i++) {
            await act(async () => typeNativeValue(input, values[i]));
            expect(input.value).toBe(values[i]);
            expect((store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBe(expected[i]);
        }
    });

    it('takes the same date again after it was removed', async () => {
        const store = createWidgetStore();
        installDateEntry(store);
        const input = await mountDate(store);
        const saved = () => (store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date;
        await act(async () => typeNativeValue(input, '1985-10-05'));
        await act(async () => typeNativeValue(input, ''));
        expect(saved()).toBeFalsy();
        await act(async () => typeNativeValue(input, '0198-10-05'));
        await act(async () => typeNativeValue(input, '1985-10-05'));
        expect(saved()).toBe('1985-10-05');
    });

    it('empties a stored date whose year is left unfinished', async () => {
        const store = createWidgetStore();
        installDateEntry(store);
        act(() => store.dispatch(setValues({ [ROOT]: { birth_date: '1985-10-05' } } as never)));
        const input = await mountDate(store);
        await act(async () => typeNativeValue(input, '0019-10-05'));
        await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
        expect(input.value).toBe('');
        expect((store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBeFalsy();
    });

    it('clears an unfinished short year on focusout', async () => {
        const store = createWidgetStore();
        installDateEntry(store);
        const input = await mountDate(store);
        await act(async () => typeNativeValue(input, '0198-10-05'));
        expect(input.value).toBe('0198-10-05');
        await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
        expect(input.value).toBe('');
        expect((store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBeFalsy();
    });

    it.each(['1700-01-01', '2030-01-01'])('shows one message for the pasted date %s and does not redraw without end', async (value) => {
        const store = createWidgetStore();
        installDateEntry(store);
        const input = await mountDate(store);
        let updates = 0;
        store.subscribe(() => updates++);
        await act(async () => typeNativeValue(input, value));
        await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
        expect(host!.querySelectorAll('.owt-field-error')).toHaveLength(1);
        expect(store.getState().widget.errors.birth_date).toHaveLength(1);
        expect(updates).toBeLessThan(8);
    });

    it.each(['1700-01-01', '2027-01-01', '2030-01-01'])('stabilizes package range error for loaded value %s', async (value) => {
        const store = createWidgetStore();
        installDateEntry(store);
        act(() => store.dispatch(setValues({ [ROOT]: { birth_date: value } } as never)));
        let updates = 0;
        store.subscribe(() => updates++);
        const input = await mountDate(store);
        expect(input.value).toBe(value);
        expect(store.getState().widget.errors.birth_date?.length).toBeGreaterThan(0);
        expect(updates).toBeLessThan(5);
    });

    for (const kind of ['next', 'edit', 'table', 'submit'] as const) {
        it(`${kind}: stops on a date outside the range and shows its message`, async () => {
            const page = await savePage(kind);
            await act(async () => typeNativeValue(page.input, '2099-01-01'));
            expect(await page.save()).toBe(false);
            expect(page.message()).toBeTruthy();
            await act(async () => typeNativeValue(page.input, '1985-10-05'));
            expect(await page.save()).toBe(true);
        });

        it(`${kind}: goes through at the first click when the date became valid from outside the box`, async () => {
            const page = await savePage(kind);
            await act(async () => typeNativeValue(page.input, '2099-01-01'));
            await act(async () => page.store.dispatch(setValues({ [ROOT]: { birth_date: '1985-10-05' } } as never)));
            expect(page.store.getState().widget.errors.birth_date).toHaveLength(1);
            expect(await page.save()).toBe(true);
        });

        it(`${kind}: leaves alone a field that nobody can correct`, async () => {
            const page = await savePage(kind);
            await act(async () => typeNativeValue(page.input, '2099-01-01'));
            page.input.disabled = true;
            expect(await page.save()).toBe(true);
        });

        it(`${kind}: leaves an empty field to the checks for required fields`, async () => {
            const page = await savePage(kind);
            act(() => { page.store.dispatch(setError({ widgetId: 'birth_date', errors: ['Required'] })); });
            expect(await page.save()).toBe(true);
        });
    }
});

/** The date field inside the markup of each place that saves, with a click on its save button. */
async function savePage(kind: 'next' | 'edit' | 'table' | 'submit') {
    const store = createWidgetStore();
    installDateEntry(store);
    const input = await mountDate(store);
    const page = document.createElement('div');
    page.innerHTML = {
        next: `<div class="intake-form-accordion-item"><div class="intake-form-accordion-content"><div data-widget-id="birth_date"></div></div>
               <button data-save class="intake-form-save-btn"></button></div>`,
        edit: `<div class="section"><div data-widget-id="birth_date"></div><div class="edit-controls-container">
               <div class="edit-controls-buttons"><button></button><button data-save></button></div></div></div>`,
        table: `<div class="dialog-table-modal"><div data-widget-id="birth_date"></div>
                <div class="mt-6 flex shrink-0 flex-wrap justify-end gap-3"><button></button><button data-save></button></div></div>`,
        submit: `<div class="intake-form-accordion-content"><div data-widget-id="birth_date"></div></div>
                 <div class="fixed inset-0"><div class="flex gap-4 w-full justify-center"><button data-save></button></div></div>`,
    }[kind];
    page.querySelector('[data-widget-id]')!.append(host!);
    document.body.append(page);
    const button = page.querySelector<HTMLButtonElement>('[data-save]')!;
    let sent = false;
    button.addEventListener('click', () => { sent = true; });
    if (kind === 'submit') installSubmitOnce(page, store);
    return {
        store,
        input,
        message: () => host!.querySelector('.owt-field-error')?.textContent,
        save: async () => {
            sent = false;
            const remove = kind === 'submit' ? () => undefined : installNextGuard(page, store, translate);
            await act(async () => button.click());
            remove();
            return sent;
        },
    };
}
