// A cooperative's or a union's name: a Master Data choice, or Other with the name
// typed, as the ODK form asks them.
//
// The widget is found the way the staff UI finds it: the section metadata
// (g2p_register_sections.sql) names the widget, the widget registry (register.ts)
// holds it. Master Data is a stubbed request handler. Synthetic values only.
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { WidgetProvider, createWidgetStore, setValues, widgetRegistry, type WidgetStore } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { CHOICE_OR_OTHER_WIDGET } from '../overrides/src/oan/widgets/ChoiceOrOtherWidget';
import { widget } from './definitions';

const MEMBERSHIP = '495f251c-83a5-4025-a307-1925712c9d0b';
const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

function masterData(names: string[]) {
    return vi.fn(async (_service: string, _endpoint: string, _method: string, params: Record<string, unknown>) =>
        names.map((name) => ({ value_code: name, value_display: name, attribute_id: params.attribute_id })));
}

function mount(field: string, value: unknown, names: string[], readonly = false) {
    const config = { ...widget('farmer_membership', field), 'widget-readonly': readonly };
    const store: WidgetStore = createWidgetStore();
    store.dispatch(setValues({ [MEMBERSHIP]: { is_cooperative_union_member: true, is_primary_cooperative_member: true,
        [field]: value } } as never));
    const entry = widgetRegistry.get(config.widget);
    if (!entry) throw new Error(`no widget registered for "${config.widget}"`);
    const handler = masterData(names);
    render(createElement(Provider as never, { store },
        createElement(WidgetProvider as never, { store, t: translate, dataSourceRequestHandler: handler },
            createElement(entry.component as never, { config }))));
    return { store, handler, saved: () => (store.getState().widget.values as any)[MEMBERSHIP]?.[field] };
}

afterEach(cleanup);

describe('section metadata', () => {
    it('asks both names from their Master Data lists, with Other', () => {
        for (const [field, list] of [['primary_cooperative_name', 'PRIMARY_COOPERATIVE'], ['cooperative_union_name', 'COOPERATIVE_UNION']]) {
            const config = widget('farmer_membership', field);
            expect(config.widget).toBe(CHOICE_OR_OTHER_WIDGET);
            expect(config['oan-choice-source'].params.attribute_id).toBe(list);
            expect(config['widget-data-source']).toBeUndefined();
        }
        expect(widgetRegistry.has(CHOICE_OR_OTHER_WIDGET)).toBe(true);
    });
});

describe('choice or other', () => {
    it('offers the list and saves the chosen name', async () => {
        const { handler, saved } = mount('cooperative_union_name', null, ['Hadnet raya', 'Simret']);
        const select = (await screen.findByRole('combobox')) as HTMLSelectElement;
        expect([...select.options].map((o) => o.textContent)).toEqual(['Select', 'Hadnet raya', 'Simret', 'Other']);
        expect(handler).toHaveBeenCalledWith('attributes', 'values', 'POST', expect.objectContaining({ attribute_id: 'COOPERATIVE_UNION' }));
        fireEvent.change(select, { target: { value: 'Simret' } });
        expect(saved()).toBe('Simret');
    });

    it('takes a typed name under Other', async () => {
        const { saved } = mount('cooperative_union_name', null, ['Hadnet raya']);
        fireEvent.change(await screen.findByRole('combobox'), { target: { value: '__other__' } });
        fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Own Union' } });
        expect(saved()).toBe('Own Union');
    });

    it('opens a saved name that is not on the list as Other', async () => {
        mount('cooperative_union_name', 'Old Union', ['Hadnet raya']);
        const select = (await screen.findByRole('combobox')) as HTMLSelectElement;
        await waitFor(() => expect(select.value).toBe('__other__'));
        expect((screen.getByRole('textbox') as HTMLInputElement).value).toBe('Old Union');
    });

    it('narrows a long list as the name is typed', async () => {
        const names = Array.from({ length: 60 }, (_, i) => `Coop ${i}`).concat('Ayebar');
        mount('primary_cooperative_name', null, names);
        fireEvent.change(await screen.findByRole('searchbox'), { target: { value: 'aye' } });
        const select = screen.getByRole('combobox') as HTMLSelectElement;
        expect([...select.options].map((o) => o.textContent)).toEqual(['Select', 'Ayebar', 'Other']);
    });

    it('shows the name when read-only', async () => {
        mount('primary_cooperative_name', 'Ayebar', ['Ayebar'], true);
        expect(await screen.findByText('Ayebar')).toBeTruthy();
        expect(screen.queryByRole('combobox')).toBeNull();
    });
});
