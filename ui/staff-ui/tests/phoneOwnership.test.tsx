import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, expect, it } from 'vitest';
import { act, cleanup, fireEvent, render, waitFor } from '@testing-library/react';
import { SectionRenderer, WidgetProvider, createWidgetStore, setValues, type SectionChanges } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { section, seededEnglishTranslation, widget } from './definitions';

const PHONE = 'c4f1d8e2-7a9b-4c5d-8e6f-1a2b3c4d5e6f';
const translate = (key: string, options?: { defaultValue?: string }) => {
    try { return seededEnglishTranslation(key); } catch { return options?.defaultValue ?? key; }
};

afterEach(cleanup);

function mount() {
    const store = createWidgetStore();
    const schemaData = { [PHONE]: { records: [] } };
    store.dispatch(setValues(schemaData as never));
    const changes: SectionChanges[] = [];
    const handler = async () => [{ value_code: 'primary', value_display: 'Primary' }];
    const view = render(createElement(Provider as never, { store }, createElement(WidgetProvider as never,
        { store, t: translate, schemaData, dataSourceRequestHandler: handler }, createElement(SectionRenderer as never, {
            section: section('farmer_phones'), mode: 'IntakeForm', isDraft: true, isAccessible: true,
            sectionIndex: 0, expandedSectionIndex: 0, sectionRegisterId: PHONE, schemaData,
            dataSourceRequestHandler: handler, onSectionSave: (change: SectionChanges) => changes.push(change),
        }))));
    return { store, view, changes };
}

async function addPhone(view: ReturnType<typeof render>, own: boolean | null) {
    fireEvent.click(view.container.querySelector('.table-widget-container button') as Element);
    await waitFor(() => expect(view.container.querySelector('.dialog-table-modal')).not.toBeNull());
    const modal = view.container.querySelector('.dialog-table-modal') as HTMLElement;
    const selects = modal.querySelectorAll('select');
    await waitFor(() => expect(selects[1].options.length).toBeGreaterThan(1));
    fireEvent.change(selects[1], { target: { value: 'primary' } });
    fireEvent.change(modal.querySelector('input[type="tel"]') as Element, { target: { value: '0912345678' } });
    if (own !== null) fireEvent.change(selects[0], { target: { value: String(own) } });
    fireEvent.click([...modal.querySelectorAll('button')].find((button) => button.textContent === 'common.save')!);
}

it('starts without an ownership answer, requires one in the row, accepts No, and sends false', async () => {
    const { store, view, changes } = mount();
    expect(view.container.textContent).toContain("Enter a phone number, either the farmer's own or another person's");
    const table = widget('farmer_phones', 'phones_table');
    const ownership = table['widget-data-columns'].find((column: any) => column['column-key'] === 'is_own_phone');
    expect(ownership).not.toHaveProperty('widget-data-default');
    await addPhone(view, null);
    expect(view.container.querySelectorAll('.dialog-table-modal')).toHaveLength(1);
    expect((view.container.querySelectorAll('.dialog-table-modal select')[0] as HTMLSelectElement).value).toBe('');
    fireEvent.change(view.container.querySelectorAll('.dialog-table-modal select')[0], { target: { value: 'false' } });
    const modal = view.container.querySelector('.dialog-table-modal')!;
    fireEvent.click([...modal.querySelectorAll('button')].find((button) => button.textContent === 'common.save')!);
    const rows = (store.getState().widget.values as any)[PHONE].records;
    expect(rows).toHaveLength(1);
    expect(rows[0].is_own_phone).toBe(false);
    await act(async () => fireEvent.click(view.container.querySelector('.intake-form-save-btn') as Element));
    expect((changes[0] as any).records[0].is_own_phone).toBe(false);
});

it('saves Yes as true', async () => {
    const { store, view } = mount();
    await addPhone(view, true);
    expect(((store.getState().widget.values as any)[PHONE].records)[0].is_own_phone).toBe(true);
});
