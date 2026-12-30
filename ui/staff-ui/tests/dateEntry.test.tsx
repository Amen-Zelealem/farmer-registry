import { act, createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
    DialogTableWidget,
    SectionRenderer,
    WidgetProvider,
    createWidgetStore,
    setError,
    setValues,
    widgetRegistry,
    type WidgetStore,
} from '@openg2p/registry-widgets';
import { cleanup, fireEvent, render, waitFor } from '@testing-library/react';
import { createRoot, type Root } from 'react-dom/client';
import { installDateEntry } from '../overrides/src/oan/widgets/dateEntry';
import { installNextGuard } from '../overrides/src/oan/intake/nextGuard';
import { installSubmitOnce } from '../overrides/src/oan/intake/submitOnce';
import { intakeText } from '../overrides/src/oan/intake/text';
import { recordWidgetConfigs } from '../overrides/src/oan/intake/widgetConfigs';
import '../overrides/src/oan/widgets/register';
import { section } from './definitions';

const ROOT = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const translate = (key: string) => key === 'validation_date_full' ? 'Enter the full date' : key;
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

async function mountDate(store: WidgetStore, id = 'birth_date', protect = true) {
    host = document.createElement('div');
    document.body.append(host);
    if (protect) installDateEntry(store, host);
    mounted = createRoot(host);
    recordWidgetConfigs();
    const DateWidget = widgetRegistry.getAll().find((entry) => entry.widget === 'date')?.component;
    expect(DateWidget).toBeTruthy();
    await act(async () => mounted!.render(createElement(Provider as never, { store }, createElement(
        WidgetProvider as never,
        { store, t: translate },
        createElement('div', { 'data-widget-id': id }, createElement(DateWidget as never, { config: config(id) })),
    ))));
    return host.querySelector<HTMLInputElement>('input[type="date"]')!;
}

function typeNativeValue(input: HTMLInputElement, value: string, type = 'input', badInput = false) {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
    setter?.call(input, value);
    // jsdom does not set badInput for date controls; supply it here to model a partially deleted date.
    Object.defineProperty(input, 'validity', { configurable: true, value: { badInput } });
    input.dispatchEvent(new Event(type, { bubbles: true }));
}

it('uses readable English when the date message is missing from the translation database', () => {
    const missing = Object.assign((key: string) => key, { has: () => false });
    expect(intakeText(missing)('validation_date_full')).toBe('Enter the full date');
});

afterEach(() => {
    act(() => mounted?.unmount());
    cleanup();
    document.body.replaceChildren();
    mounted = undefined;
    host = undefined;
    vi.useRealTimers();
});

describe('date entry protection around the package widget', () => {
    it('reproduces the package parser defect without date entry protection', async () => {
        const store = createWidgetStore();
        const input = await mountDate(store, 'birth_date', false);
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

    it('holds an unfinished year reported by change as well as input', async () => {
        const store = createWidgetStore();
        installDateEntry(store);
        const input = await mountDate(store);
        await act(async () => typeNativeValue(input, '0019-10-05', 'change'));
        expect(input.value).toBe('0019-10-05');
        expect((store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBeUndefined();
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

    it.each([
        ['year over a stored date', '1985-10-05', '0019-10-05', false, '1985-10-05'],
        ['deleted day over a stored date', '1985-10-05', '', true, '1985-10-05'],
        ['year over an empty date', undefined, '0019-10-05', false, ''],
        ['deleted day over an empty date', undefined, '', true, ''],
    ] as const)('keeps an unfinished %s out of the page and reports it on blur', async (_case, initial, typed, badInput, visible) => {
        const store = createWidgetStore();
        installDateEntry(store);
        if (initial) act(() => store.dispatch(setValues({ [ROOT]: { birth_date: initial } } as never)));
        const input = await mountDate(store);
        await act(async () => typeNativeValue(input, typed, 'input', badInput));
        expect((store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBe(initial);
        await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
        await act(async () => {});
        expect((store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBe(initial);
        expect(input.value).toBe(visible);
        expect(store.getState().widget.errors.birth_date).toContain('Enter the full date');
    });

    it('clears the unfinished-date message after a complete date or an intentional clear', async () => {
        const store = createWidgetStore();
        installDateEntry(store);
        const input = await mountDate(store);
        await act(async () => typeNativeValue(input, '', 'input', true));
        await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
        expect(store.getState().widget.errors.birth_date).toContain('Enter the full date');
        await act(async () => typeNativeValue(input, '1985-10-05'));
        expect(store.getState().widget.errors.birth_date ?? []).toHaveLength(0);
        await act(async () => typeNativeValue(input, ''));
        expect((store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBeFalsy();
        expect(store.getState().widget.errors.birth_date ?? []).toHaveLength(0);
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
        it(`${kind}: holds an unfinished date once and then lets the next click through`, async () => {
            const page = await savePage(kind);
            act(() => page.store.dispatch(setValues({ [ROOT]: { birth_date: '1985-10-05' } } as never)));
            await act(async () => typeNativeValue(page.input, '0019-10-05'));
            await act(async () => page.input.dispatchEvent(new Event('focusout', { bubbles: true })));
            await act(async () => {});
            expect(page.message()).toContain('Enter the full date');
            expect(page.input.value).toBe('1985-10-05');
            expect(await page.save()).toBe(false);
            expect(await page.save()).toBe(true);
        });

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

    it.each(['next', 'edit', 'table', 'submit'] as const)('%s: removes the stored date when all parts are deleted, though only the first deletion is reported', async (kind) => {
        const page = await savePage(kind);
        act(() => page.store.dispatch(setValues({ [ROOT]: { birth_date: '1985-10-05' } } as never)));
        await act(async () => typeNativeValue(page.input, '', 'input', true));
        // The browser sends nothing more while the other parts are deleted.
        Object.defineProperty(page.input, 'validity', { configurable: true, value: { badInput: false } });
        await act(async () => page.input.dispatchEvent(new Event('focusout', { bubbles: true })));
        expect(page.input.value).toBe('');
        expect((page.store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBeFalsy();
        expect(page.store.getState().widget.errors.birth_date ?? []).not.toContain('Enter the full date');
        expect(await page.save()).toBe(true);
    });

    it('takes the message away when a half typed date in an empty field is deleted again', async () => {
        const page = await savePage('next');
        await act(async () => typeNativeValue(page.input, '', 'input', true));
        await act(async () => page.input.dispatchEvent(new Event('focusout', { bubbles: true })));
        expect(page.store.getState().widget.errors.birth_date).toContain('Enter the full date');
        Object.defineProperty(page.input, 'validity', { configurable: true, value: { badInput: false } });
        await act(async () => page.input.dispatchEvent(new Event('focusout', { bubbles: true })));
        expect(page.store.getState().widget.errors.birth_date ?? []).toHaveLength(0);
    });

    for (const kind of ['next', 'edit', 'table', 'submit'] as const) {
        it.each([['1990-01-15', '1990-01-15'], [undefined, '']] as const)(`${kind}: never keeps a mixture of the stored date (%s) and an unfinished one`, async (stored, back) => {
            const page = await savePage(kind);
            const saved = () => (page.store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date || '';
            if (stored) act(() => page.store.dispatch(setValues({ [ROOT]: { birth_date: stored } } as never)));
            // 22 11 19 typed: whole dates with the year that stands in the box come first, then the short year.
            for (const value of ['1990-01-22', '1990-11-22', '0001-11-22', '0019-11-22']) await act(async () => typeNativeValue(page.input, value));
            expect(saved()).toBe('1990-11-22');
            await act(async () => page.input.dispatchEvent(new Event('focusout', { bubbles: true })));
            expect(saved()).toBe(back);
            expect(page.input.value).toBe(back);
            expect(await page.save()).toBe(false);
            expect(page.message()).toContain('Enter the full date');
            expect(await page.save()).toBe(true);
            expect(saved()).toBe(back);
        });
    }

    it('keeps the message and holds every save while the date is half typed', async () => {
        const page = await savePage('next');
        await act(async () => typeNativeValue(page.input, '', 'input', true));
        for (let click = 0; click < 3; click++) {
            await act(async () => page.input.dispatchEvent(new Event('focusout', { bubbles: true })));
            expect(page.message()).toContain('Enter the full date');
            expect(await page.save()).toBe(false);
            expect(page.message()).toContain('Enter the full date');
        }
        await act(async () => typeNativeValue(page.input, '1985-10-05'));
        expect(page.store.getState().widget.errors.birth_date ?? []).toHaveLength(0);
        expect(await page.save()).toBe(true);
    });

    // A Save that turned grey under the mouse gets a pointerup, but no mouseup.
    it.each(['mouseup', 'pointerup'])('shows the message only after the mouse button is up, so the click still meets its button (%s)', async (up) => {
        const page = await savePage('next');
        act(() => page.store.dispatch(setValues({ [ROOT]: { birth_date: '1985-10-05' } } as never)));
        await act(async () => typeNativeValue(page.input, '0019-10-05'));
        await act(async () => { page.input.dispatchEvent(new Event('mousedown', { bubbles: true })); page.input.dispatchEvent(new Event('focusout', { bubbles: true })); });
        expect(page.input.value).toBe('1985-10-05');
        expect(page.message()).toBeUndefined();
        await act(async () => { page.input.dispatchEvent(new Event(up, { bubbles: true })); await new Promise((done) => setTimeout(done, 5)); });
        expect(page.message()).toContain('Enter the full date');
    });

    /** One click with the mouse. The button moves, and loses the click, if the message changes before the button is up. */
    async function clickPage(stored?: string) {
        const page = await savePage('next');
        if (stored) act(() => page.store.dispatch(setValues({ [ROOT]: { birth_date: stored } } as never)));
        act(() => page.input.focus());
        return {
            ...page,
            saved: () => (page.store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date,
            click: async () => {
                const before = page.message();
                await act(async () => { document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); page.input.blur(); });
                const moved = page.message() !== before;
                let sent = false;
                await act(async () => { document.body.dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); if (!moved) sent = await page.save(); await new Promise((done) => setTimeout(done, 5)); });
                return sent;
            },
        };
    }

    it.each([['short year', '0019-10-05', false], ['deleted parts', '', true]] as const)('lets the second mouse click through after an empty field was left unfinished (%s)', async (_name, typed, badInput) => {
        const page = await clickPage();
        if (!badInput) await act(async () => typeNativeValue(page.input, '1990-10-05'));
        await act(async () => typeNativeValue(page.input, typed, 'input', badInput));
        expect(await page.click()).toBe(false);
        expect(page.message()).toContain('Enter the full date');
        Object.defineProperty(page.input, 'validity', { configurable: true, value: { badInput: false } });
        expect(await page.click()).toBe(true);
        expect(page.message()).toBeUndefined();
        expect(page.saved()).toBeFalsy();
    });

    it('lets the first mouse click through when the unfinished parts were deleted after the message', async () => {
        const page = await clickPage();
        await act(async () => typeNativeValue(page.input, '', 'input', true));
        act(() => page.input.blur());
        expect(page.message()).toContain('Enter the full date');
        act(() => page.input.focus());
        Object.defineProperty(page.input, 'validity', { configurable: true, value: { badInput: false } });
        expect(await page.click()).toBe(true);
        expect(page.message()).toBeUndefined();
    });

    it('holds the mouse click again when a stored date is left unfinished a second time', async () => {
        const page = await clickPage('1985-10-05');
        for (let time = 0; time < 2; time++) {
            await act(async () => typeNativeValue(page.input, '0019-10-05'));
            expect(await page.click()).toBe(false);
            expect(page.input.value).toBe('1985-10-05');
            expect(page.message()).toContain('Enter the full date');
        }
        expect(await page.click()).toBe(true);
        expect(page.saved()).toBe('1985-10-05');
        expect(page.message()).toBeUndefined();
    });

    it('lets an optional empty date through after the one held click', async () => {
        const page = await savePage('next');
        await act(async () => typeNativeValue(page.input, '', 'input', true));
        await act(async () => page.input.dispatchEvent(new Event('focusout', { bubbles: true })));
        Object.defineProperty(page.input, 'validity', { configurable: true, value: { badInput: false } });
        expect(page.message()).toContain('Enter the full date');
        expect(await page.save()).toBe(false);
        expect(await page.save()).toBe(true);
        expect((page.store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBeFalsy();
    });

    it.each([
        ['year over stored date', '1985-10-05', '0019-10-05', false, '1985-10-05'],
        ['deleted day over stored date', '1985-10-05', '', true, '1985-10-05'],
        ['year over empty date', undefined, '0019-10-05', false, ''],
        ['deleted day over empty date', undefined, '', true, ''],
    ] as const)('holds first save and allows second after %s', async (_case, initial, typed, badInput, shown) => {
        const page = await savePage('next');
        if (initial) act(() => page.store.dispatch(setValues({ [ROOT]: { birth_date: initial } } as never)));
        await act(async () => typeNativeValue(page.input, typed, 'input', badInput));
        await act(async () => page.input.dispatchEvent(new Event('focusout', { bubbles: true })));
        Object.defineProperty(page.input, 'validity', { configurable: true, value: { badInput: false } });
        expect(page.input.value).toBe(shown);
        expect(await page.save()).toBe(false);
        expect(page.input.value).toBe(shown);
        expect(await page.save()).toBe(true);
        expect(page.input.value).toBe(shown);
    });
});

/** The date field inside the markup of each place that saves, with a click on its save button. */
async function savePage(kind: 'next' | 'edit' | 'table' | 'submit') {
    const store = createWidgetStore();
    installDateEntry(store, host);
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

it('routes the unfinished-date message from the real section edit portal to its store', async () => {
    const store = createWidgetStore();
    const data = { [ROOT]: { first_name: 'Synthetic', middle_name: 'Test', last_name: 'Person', gender: 'FEMALE', knows_exact_birth_date: true, birth_date: '1990-01-02' } };
    store.dispatch(setValues(data as never));
    const view = render(createElement(Provider as never, { store }, createElement(WidgetProvider as never,
        { store, t: (key: string) => key === 'validation_date_full' ? 'Enter the full date' : key, schemaData: data },
        createElement(SectionRenderer as never, {
            section: section('farmer_personal_details'), mode: 'RegistryView', isDraft: true, isAccessible: true,
            sectionRegisterId: ROOT, schemaData: data, onSectionSave: () => undefined,
        }))));
    installDateEntry(store, view.container);
    const removeGuard = installNextGuard(view.container, store, translate);
    fireEvent.click(view.getByRole('button', { name: /edit/i }));
    // The section says that it is being edited before the edit window is drawn, so wait for the box itself.
    const input = await waitFor(() => {
        const box = document.querySelector<HTMLInputElement>('.section[data-section-id$="-edit"] [data-widget-id="birth_date"] input[type="date"]');
        expect(box).not.toBeNull();
        return box!;
    });
    const sectionEdit = input.closest('.section') as HTMLElement;
    const dateField = input.closest('[data-widget-id="birth_date"]') as HTMLElement;
    fireEvent.change(sectionEdit.querySelector('[data-widget-id="first_name"] input') as Element, { target: { value: 'Updated synthetic' } });
    const saveButtons = sectionEdit.querySelectorAll('.edit-controls-container .edit-controls-buttons button');
    const save = saveButtons[saveButtons.length - 1] as HTMLButtonElement;
    let saves = 0;
    save.addEventListener('click', () => { saves++; });
    await act(async () => typeNativeValue(input, '0019-01-03'));
    await act(async () => input.dispatchEvent(new Event('focusout', { bubbles: true })));
    await waitFor(() => expect(store.getState().widget.errors[dateField.dataset.widgetId!]).toContain('Enter the full date'));
    expect(dateField.querySelector('.owt-field-error')?.textContent).toContain('Enter the full date');
    expect(input.value).toBe('1990-01-02');
    await act(async () => fireEvent.click(save));
    expect(saves).toBe(0);
    expect(input.value).toBe('1990-01-02');
    await act(async () => fireEvent.click(save));
    expect(saves).toBe(1);
    expect((store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.birth_date).toBe('1990-01-02');
    removeGuard();
});

it('routes an unfinished date in the real table row portal to its store', async () => {
    const store = createWidgetStore();
    host = document.createElement('div');
    document.body.append(host);
    mounted = createRoot(host);
    installDateEntry(store, host);
    const removeGuard = installNextGuard(host, store, translate);
    const table = {
        widget: 'dialog-table', 'widget-id': 'date_rows', 'widget-label': 'Dates', 'widget-data-path': `${ROOT}.date_rows`,
        'widget-data-operations': { add: true, edit: true, remove: true },
        'widget-data-columns': [{
            widget: 'date', 'column-key': 'occurred_on', 'widget-label': 'Date',
            'widget-data-format': { calendar: 'gregory', inputMethod: 'picker', dateFormat: 'YYYY-MM-DD' },
            'widget-data-options': { minDate: '1900-01-01', maxDate: '2026-12-06' },
        }],
    };
    await act(async () => mounted!.render(createElement(WidgetProvider as never, { store, t: (key: string) => key === 'table.addRecord' ? 'Add New Record' : translate(key) }, createElement(DialogTableWidget as never, { config: table }))));
    act(() => store.dispatch(setValues({ [ROOT]: { date_rows: [{ occurred_on: '1990-01-02' }] } } as never)));
    const edit = [...host!.querySelectorAll('tbody button')].find((button) => button.textContent === 'common.edit')!;
    await act(async () => edit.click());
    const rowInput = document.querySelector('.dialog-table-modal input[type="date"]') as HTMLInputElement;
    await waitFor(() => expect(rowInput.value).toBe('1990-01-02'));
    await act(async () => typeNativeValue(rowInput, '0019-10-05'));
    await act(async () => rowInput.dispatchEvent(new Event('focusout', { bubbles: true })));
    await waitFor(() => expect(Object.entries(store.getState().widget.errors).some(([id, errors]) => id.endsWith('-occurred_on') && errors.includes('Enter the full date'))).toBe(true));
    expect(document.querySelector('.dialog-table-modal .owt-field-error')?.textContent).toContain('Enter the full date');
    expect(rowInput.value).toBe('1990-01-02');
    const save = document.querySelector<HTMLButtonElement>('.dialog-table-modal .mt-6 button:last-child')!;
    let saves = 0;
    save.addEventListener('click', () => { saves++; });
    await act(async () => fireEvent.click(save));
    expect(saves).toBe(0);
    expect(rowInput.value).toBe('1990-01-02');
    await act(async () => fireEvent.click(save));
    expect(saves).toBe(1);
    expect((store.getState().widget.values as Record<string, Record<string, unknown>>)[ROOT]?.date_rows?.[0]?.occurred_on).toBe('1990-01-02');
    removeGuard();
});
