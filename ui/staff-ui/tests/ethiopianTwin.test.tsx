// The Ethiopian calendar field follows the Gregorian date as it is picked.
import { act, createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, expect, it } from 'vitest';
import { cleanup, render } from '@testing-library/react';
import { WidgetProvider, WidgetRenderer, createWidgetStore, setValues } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { widget } from './definitions';

const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';

function mount(config: Record<string, any>) {
    const store = createWidgetStore();
    const provider = createElement(WidgetProvider as never, { store }, createElement(WidgetRenderer as never, { config }));
    render(createElement(Provider as never, { store }, provider));
    const set = (values: object) => act(() => void store.dispatch(setValues(values as never)));
    return { set, values: () => store.getState().widget.values as any };
}

afterEach(cleanup);

// The same days as farmer-extension/tests/test_derived.py.
it.each([
    ['2023-09-12', '2016-01-01'],
    ['2023-09-11', '2015-13-06'],
    ['1984-08-06', '1976-11-30'],
])('a birth date of %s fills %s, and a changed one replaces it', (gregorian, ethiopian) => {
    const { set, values } = mount(widget('farmer_personal_details', 'birth_date_ec'));
    set({ [FARMER]: { birth_date: '2002-04-12' } });
    expect(values()[FARMER].birth_date_ec).toBe('1994-08-04');
    set({ [FARMER]: { birth_date: gregorian } });
    expect(values()[FARMER].birth_date_ec).toBe(ethiopian);
});

it('fills and clears the column of a table dialog', () => {
    const { set, values } = mount({
        widget: 'oan-ethiopian-twin',
        'widget-id': 'crops-dlg-1-planted_date_ec',
        'column-key': 'planted_date_ec',
        'widget-gregorian-field': 'planted_date',
        'widget-readonly': true,
    });
    set({ 'crops-dlg-1-planted_date': '2023-09-12' });
    expect(values()['crops-dlg-1-planted_date_ec']).toBe('2016-01-01');
    set({ 'crops-dlg-1-planted_date': null });
    expect(values()['crops-dlg-1-planted_date_ec']).toBeNull();
});
