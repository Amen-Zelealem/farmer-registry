// The woreda or kebele that is not on the list, as the ODK form asks it ("other",
// then the name typed): a tick under the location picker opens a box for the name.
//
// The widget is found the way the staff UI finds it: the section metadata
// (g2p_register_sections.sql) names the widget, the widget registry (register.ts)
// holds it. Synthetic values only.
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { WidgetProvider, createWidgetStore, setValues, widgetRegistry, type WidgetStore } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { UNLISTED_PLACE_WIDGET } from '../overrides/src/oan/widgets/UnlistedPlaceWidget';
import { widget } from './definitions';

const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

function mount(values: Record<string, unknown> = {}) {
    const config = widget('farmer_location', 'unlisted_place');
    const store: WidgetStore = createWidgetStore();
    store.dispatch(setValues({ [FARMER]: values } as never));
    const entry = widgetRegistry.get(config.widget);
    if (!entry) throw new Error(`no widget registered for "${config.widget}"`);
    render(createElement(Provider as never, { store },
        createElement(WidgetProvider as never, { store, t: translate }, createElement(entry.component as never, { config }))));
    return () => (store.getState().widget.values as any)[FARMER] ?? {};
}

const tick = (name: RegExp) => screen.getByRole('checkbox', { name });

afterEach(cleanup);

describe('section metadata', () => {
    it('asks the unlisted woreda and kebele in Location, saving other_woreda and other_kebele', () => {
        const config = widget('farmer_location', 'unlisted_place');
        expect(config.widget).toBe(UNLISTED_PLACE_WIDGET);
        expect(config['widget-data-path']).toEqual({ woreda: `${FARMER}.other_woreda`, kebele: `${FARMER}.other_kebele` });
        expect(widgetRegistry.has(UNLISTED_PLACE_WIDGET)).toBe(true);
    });
});

describe('unlisted woreda or kebele', () => {
    it('shows no name box until a tick', () => {
        mount();
        expect(screen.queryByRole('textbox')).toBeNull();
    });

    it('takes the kebele name when the kebele is not listed', () => {
        const saved = mount();
        fireEvent.click(tick(/kebele is not on the list/));
        fireEvent.change(screen.getByRole('textbox', { name: 'Other kebele' }), { target: { value: 'New Kebele' } });
        expect(saved().other_kebele).toBe('New Kebele');
        expect(saved().other_woreda ?? null).toBeNull();
    });

    it('takes both names when the woreda is not listed, as its kebeles are not listed either', () => {
        const saved = mount();
        fireEvent.click(tick(/woreda is not on the list/));
        expect((tick(/kebele is not on the list/) as HTMLInputElement).checked).toBe(true);
        fireEvent.change(screen.getByRole('textbox', { name: 'Other woreda' }), { target: { value: 'New Woreda' } });
        fireEvent.change(screen.getByRole('textbox', { name: 'Other kebele' }), { target: { value: 'New Kebele' } });
        expect(saved()).toMatchObject({ other_woreda: 'New Woreda', other_kebele: 'New Kebele' });
    });

    it('opens a saved name ticked, and untick clears it', () => {
        const saved = mount({ other_kebele: 'Typed Kebele' });
        expect((tick(/kebele is not on the list/) as HTMLInputElement).checked).toBe(true);
        expect((screen.getByRole('textbox', { name: 'Other kebele' }) as HTMLInputElement).value).toBe('Typed Kebele');
        fireEvent.click(tick(/kebele is not on the list/));
        expect(saved().other_kebele).toBeNull();
    });
});
