// A multiple-choice column of a table shows the choices' labels, not their codes.
// The library translates only single-choice cells; scripts/patch-registry-widgets.mjs
// makes it do the same for multi-select (farm inputs' machinery, water sources, ...).
// Synthetic values only.
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { WidgetProvider, WidgetRenderer, createWidgetStore, setValues } from '@openg2p/registry-widgets';

const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

const COLUMN = {
    widget: 'multi-select',
    'column-key': 'machinery_types',
    'column-label': 'Machinery',
    'widget-type': 'input',
    'widget-data-source': {
        type: 'static',
        options: [
            { label: 'Tractor', value: 'tractor' },
            { label: 'Combine harvester', value: 'combine_harvester' },
        ],
    },
};

function table(widget: 'table' | 'dialog-table', value: unknown) {
    const store = createWidgetStore();
    store.dispatch(setValues({ rows: [{ machinery_types: value }] }));
    const config = { widget, 'widget-type': 'table', 'widget-id': `t-${widget}`, 'widget-label': 'Inputs',
        'widget-readonly': true, 'widget-data-path': 'rows', 'widget-data-columns': [COLUMN] };
    render(createElement(Provider as never, { store },
        createElement(WidgetProvider as never, { store, t: translate },
            createElement(WidgetRenderer as never, { config }))));
}

afterEach(cleanup);

describe.each(['table', 'dialog-table'] as const)('%s', (widget) => {
    it('shows the labels of the chosen values', async () => {
        table(widget, ['tractor', 'combine_harvester']);
        expect(await screen.findByText('Tractor, Combine harvester')).toBeTruthy();
    });

    it('keeps a value that is not on the list as it is', async () => {
        table(widget, ['tractor', 'ox_plough']);
        expect(await screen.findByText('Tractor, ox_plough')).toBeTruthy();
    });
});
