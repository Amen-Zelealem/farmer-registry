// SectionRenderer checks use the seeded Farmer sections and synthetic records.
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, expect, it } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import {
    SectionRenderer,
    WidgetProvider,
    createWidgetStore,
    setValues,
    type SectionChanges,
    type WidgetStore,
} from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { allSections, section } from './definitions';

const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

function mount(initial?: Record<string, unknown>, isDraft = false) {
    const store = createWidgetStore();
    const dataSourceRequestHandler = async (_service: string, _endpoint: string, _method: string, params: Record<string, string>) => {
        const code = params.attribute_id === 'GENDER' ? 'FEMALE' : 'AMHARIC';
        return [{ value_code: code, value_display: code }];
    };
    if (initial) store.dispatch(setValues({ [FARMER]: initial } as never));
    const dirty: boolean[] = [];
    const changes: SectionChanges[] = [];
    const schemaData = initial ? { [FARMER]: initial } : {};
    const renderTree = (data: Record<string, any>) => createElement(
        Provider as never,
        { store },
        createElement(
            WidgetProvider as never,
            { store, t: translate, schemaData: data, dataSourceRequestHandler },
            createElement(SectionRenderer as never, {
                section: section('farmer_personal_details'),
                mode: 'RegistryView',
                isDraft,
                isAccessible: true,
                sectionRegisterId: FARMER,
                dataSourceRequestHandler,
                schemaData: data,
                onSectionDirtyChange: (_sectionId: string, value: boolean) => dirty.push(value),
                onSectionSave: (change: SectionChanges) => { changes.push(change); },
            }),
        ),
    );
    const view = render(renderTree(schemaData));
    return {
        store,
        view,
        dirty,
        changes,
        hydrate: (record: Record<string, unknown>) => {
            const data = { [FARMER]: record };
            act(() => store.dispatch(setValues(data as never)));
            view.rerender(renderTree(data));
        },
    };
}

afterEach(cleanup);

async function openEdit(view: ReturnType<typeof render>) {
    fireEvent.click(view.getByRole('button', { name: /edit/i }));
    await waitFor(() => expect(view.container.querySelector('[data-edit-mode="true"]')).not.toBeNull());
}

it.each(['loaded before render', 'hydrated after first render'])(
    'keeps an old Farmer birth twin clean when the record is %s', async (arrival) => {
        const saved = { first_name: 'Synthetic', gender: 'FEMALE', knows_exact_birth_date: true, birth_date: '1990-01-02' };
        const { store, view, dirty, changes, hydrate } = mount(arrival === 'loaded before render' ? saved : undefined);
        if (arrival === 'hydrated after first render') {
            hydrate(saved);
            await waitFor(() => expect((store.getState().widget.values as any)[FARMER]?.birth_date).toBe('1990-01-02'));
        }

        await openEdit(view);
        expect(view.container.querySelector('[data-section-dirty]')?.getAttribute('data-section-dirty')).toBe('false');
        expect(dirty).not.toContain(true);
        expect(view.container.textContent).toContain('1982-04-24');
        expect((store.getState().widget.values as any)[FARMER]).not.toHaveProperty('birth_date_ec');
        expect(changes).toEqual([]);
    },
);

it('uses the seeded date widget to enter, change, toggle to No, and clear agreeing values', async () => {
    const { store, view } = mount({
        first_name: 'Synthetic',
        middle_name: 'Test',
        last_name: 'Person',
        gender: 'FEMALE',
        knows_exact_birth_date: true,
        mother_tongue: 'AMHARIC',
        has_personal_phone: false,
        birth_date: null,
    }, true);
    await openEdit(view);
    const birthDate = document.querySelector('input[type="date"]') as HTMLInputElement;
    expect(birthDate).not.toBeNull();

    fireEvent.change(birthDate, { target: { value: '1990-01-02' } });
    await waitFor(() => expect((store.getState().widget.values as any)[FARMER]?.birth_date_ec).toBe('1982-04-24'));
    fireEvent.change(birthDate, { target: { value: '1990-01-03' } });
    await waitFor(() => expect((store.getState().widget.values as any)[FARMER]?.birth_date_ec).toBe('1982-04-25'));

    const noBirthDate = document.querySelector('[data-widget-id="knows_exact_birth_date"] select');
    expect(noBirthDate).not.toBeNull();
    fireEvent.change(noBirthDate as HTMLSelectElement, { target: { value: 'false' } });
    expect((store.getState().widget.values as any)[FARMER]?.birth_date).toBe('1990-01-03');
    expect((store.getState().widget.values as any)[FARMER]?.birth_date_ec).toBe('1982-04-25');

    fireEvent.change(birthDate, { target: { value: '' } });
    await waitFor(() => {
        const farmer = (store.getState().widget.values as any)[FARMER];
        expect(farmer.birth_date).toBeNull();
        expect(farmer.birth_date_ec).toBeNull();
    });
});

it('leaves an old age-only Farmer record unchanged with an empty twin on the page', async () => {
    const { store, view, dirty, changes } = mount({
        first_name: 'Synthetic',
        gender: 'FEMALE',
        knows_exact_birth_date: false,
        estimated_age: 42,
        birth_date: null,
    });
    await openEdit(view);
    expect(view.container.querySelector('[data-section-dirty]')?.getAttribute('data-section-dirty')).toBe('false');
    expect(view.container.textContent).toContain('birth_date_ec');
    expect((store.getState().widget.values as any)[FARMER]).not.toHaveProperty('birth_date_ec');
    expect(dirty).not.toContain(true);
    expect(changes).toEqual([]);
});

it('uses the seeded crop date widget in a Farmer crop row window', async () => {
    const CROP = '5fa096f8-ffdc-4b0a-ab16-9ca386c23310';
    const sectionSchema = allSections().find((schema) => schema['section-id'] === 'farmer_crops');
    expect(sectionSchema).toBeDefined();
    const store = createWidgetStore();
    const data = { [CROP]: { records: [{ internal_record_id: 'synthetic-crop', commodity: 'CROP_TEFF', planted_date: null }] } };
    store.dispatch(setValues(data as never));
    const view = render(createElement(
        Provider as never,
        { store },
        createElement(
            WidgetProvider as never,
            { store, t: translate, schemaData: data },
            createElement(SectionRenderer as never, {
                section: sectionSchema,
                mode: 'RegistryView',
                isDraft: true,
                isAccessible: true,
                sectionRegisterId: CROP,
                schemaData: data,
            }),
        ),
    ));

    fireEvent.click(view.getByRole('button', { name: /edit/i }));
    await waitFor(() => expect(view.container.querySelector('[data-edit-mode="true"]')).not.toBeNull());
    const addRecord = [...document.querySelectorAll('button')].find((button) => button.textContent?.includes('addRecord'));
    expect(addRecord).toBeDefined();
    fireEvent.click(addRecord!);
    await waitFor(() => expect(document.querySelector('input[type="date"]')).not.toBeNull());
    const plantedDate = document.querySelector('input[type="date"]') as HTMLInputElement;

    fireEvent.change(plantedDate, { target: { value: '2023-09-12' } });
    await waitFor(() => expect(Object.entries(store.getState().widget.values).find(([key]) => key.includes('planted_date_ec'))?.[1]).toBe('2016-01-01'));
    fireEvent.change(plantedDate, { target: { value: '2023-09-11' } });
    await waitFor(() => expect(Object.entries(store.getState().widget.values).find(([key]) => key.includes('planted_date_ec'))?.[1]).toBe('2015-13-06'));
    fireEvent.change(plantedDate, { target: { value: '' } });
    await waitFor(() => expect(Object.entries(store.getState().widget.values).find(([key]) => key.includes('planted_date_ec'))?.[1]).toBeNull());
});
