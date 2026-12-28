// The Ethiopian calendar field follows the Gregorian date as it is picked.
import { act, createElement, useEffect } from 'react';
import { Provider } from 'react-redux';
import { afterEach, expect, it } from 'vitest';
import { cleanup, render, waitFor } from '@testing-library/react';
import {
    WidgetProvider,
    WidgetRenderer,
    createWidgetStore,
    setValues,
    useWidgetEventBus,
    type WidgetEventBus,
} from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { allSections, widget } from './definitions';

const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';

function mount(config: Record<string, any>) {
    const store = createWidgetStore();
    let eventBus: WidgetEventBus | null = null;
    function EventCapture({ onReady }: { onReady: (bus: WidgetEventBus | null) => void }) {
        const bus = useWidgetEventBus();
        useEffect(() => { onReady(bus); }, [bus, onReady]);
        return null;
    }
    const provider = createElement(
        WidgetProvider as never,
        { store },
        createElement(WidgetRenderer as never, { config }),
        createElement(EventCapture, { onReady: (bus) => { eventBus = bus; } }),
    );
    render(createElement(Provider as never, { store }, provider));
    const set = (values: object) => act(() => void store.dispatch(setValues(values as never)));
    const change = (widgetId: string, value: unknown, values: object) => act(() => {
        store.dispatch(setValues(values as never));
        eventBus?.publish({ type: 'widget:change', widgetId, value, timestamp: Date.now() });
    });
    return { set, change, values: () => store.getState().widget.values as any };
}

afterEach(cleanup);

const twins = (node: any): Record<string, any>[] => {
    if (Array.isArray(node)) return node.flatMap(twins);
    if (!node || typeof node !== 'object') return [];
    return [ ...(node.widget === 'oan-ethiopian-twin' ? [node] : []), ...Object.values(node).flatMap(twins) ];
};

it('saves only schema-backed twins and keeps their new table columns out of grid views', () => {
    const configured = allSections().flatMap(twins);
    const save = configured.filter((item) => item['widget-twin-save'] === true);
    const displayOnly = configured.filter((item) => item['widget-gregorian-field'] === 'year_of_acquisition');

    expect(save).toHaveLength(9);
    expect(save.every((item) => Boolean(item['widget-data-path']))).toBe(true);
    expect(displayOnly).toHaveLength(2);
    expect(displayOnly.every((item) => item['widget-readonly'] === true
        && item['widget-required'] !== true
        && item['widget-twin-save'] !== true
        && item['column-visible-in-table'] === false
        && !item['widget-data-path'])).toBe(true);
});

// The same days as farmer-extension/tests/test_derived.py.
it.each([
    ['2023-09-12', '2016-01-01'],
    ['2023-09-11', '2015-13-06'],
    ['1984-08-06', '1976-11-30'],
])('a birth date of %s fills %s, and a changed one replaces it', async (gregorian, ethiopian) => {
    const { set, change, values } = mount(widget('farmer_personal_details', 'birth_date_ec'));
    set({ [FARMER]: { birth_date: '2002-04-12' } });
    expect(values()[FARMER]).not.toHaveProperty('birth_date_ec');
    change('birth_date', gregorian, { [FARMER]: { birth_date: gregorian } });
    await waitFor(() => expect(values()[FARMER].birth_date_ec).toBe(ethiopian));
    change('birth_date', null, { [FARMER]: { birth_date: null } });
    expect(values()[FARMER].birth_date).toBeNull();
    await waitFor(() => expect(values()[FARMER].birth_date_ec).toBeNull());
});

it('fills and clears the column of a table dialog', async () => {
    const { set, change, values } = mount({
        widget: 'oan-ethiopian-twin',
        'widget-id': 'crops-dlg-1-planted_date_ec',
        'column-key': 'planted_date_ec',
        'widget-gregorian-field': 'planted_date',
        'widget-readonly': true,
        'widget-twin-save': true,
    });
    set({ 'crops-dlg-1-planted_date': '2023-09-12' });
    expect(values()).not.toHaveProperty('crops-dlg-1-planted_date_ec');
    change('crops-dlg-1-planted_date', '2023-09-11', { 'crops-dlg-1-planted_date': '2023-09-11' });
    await waitFor(() => expect(values()['crops-dlg-1-planted_date_ec']).toBe('2015-13-06'));
    change('crops-dlg-1-planted_date', null, { 'crops-dlg-1-planted_date': null });
    await waitFor(() => expect(values()['crops-dlg-1-planted_date_ec']).toBeNull());
});
