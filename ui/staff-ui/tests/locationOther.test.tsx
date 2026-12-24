// Woreda (Other) and Kebele (Other) show as soon as that level's "Other" unit is picked, read from the
// location path the location widget saves at every step (LocationOtherWidget), and stay where the section puts
// them. Moving the location from that "Other" to a listed unit empties the typed name; a record opened with one
// keeps it. Synthetic values only.
import { act, createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, waitFor } from '@testing-library/react';
import { WidgetProvider, createWidgetStore, getValueByPath, setValues, widgetRegistry } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { pickedUnits } from '../overrides/src/oan/widgets/LocationOtherWidget';
import { widget } from './definitions';

const LEVELS = ['region', 'zone', 'woreda', 'kebele'];
const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

const path = (...ids: string[]) => ({
    hierarchy: ids.map((id, i) => ({ level_mnemonic: LEVELS[i], level_value_id: id, level_value_mnemonic: id })),
});

/** The two boxes as the section draws them, with the location picked so far and any name already typed. */
function location(picked: unknown, typed: Record<string, string> = {}, configOf = (id: string) => widget('farmer_location', id)) {
    const store = createWidgetStore();
    store.dispatch(setValues({ [FARMER]: { geo_code_hierarchy_json: picked, ...typed } } as never));
    const text = widgetRegistry.get('text');
    if (!text) throw new Error('no text widget registered');
    const { container } = render(createElement(Provider as never, { store },
        createElement(WidgetProvider as never, { store, t: translate },
            ...['other_woreda', 'other_kebele'].map((id) => createElement('div', { key: id, 'data-widget-id': id },
                createElement(text.component as never, { config: configOf(id) }))))));
    const box = (id: string) => container.querySelector(`[data-widget-id="${id}"] input`);
    const pick = (next: unknown) => act(() => {
        store.dispatch(setValues({ [FARMER]: { geo_code_hierarchy_json: next } } as never));
    });
    const stored = (field: string) => getValueByPath(store.getState().widget.values, `${FARMER}.${field}`);
    return { container, box, pick, stored };
}

afterEach(cleanup);

describe('Woreda (Other) and Kebele (Other)', () => {
    it('reads the unit picked at each level, from the saved path as an object or as text', () => {
        const picked = path('ET05', 'ET0503', 'ET0503_OTHER_WOREDA');
        expect(pickedUnits(picked).woreda).toBe('ET0503_OTHER_WOREDA');
        expect(pickedUnits(JSON.stringify(picked)).zone).toBe('ET0503');
        expect(pickedUnits(null)).toEqual({});
    });

    it('asks the woreda once the woreda is "Other", before a kebele is picked', () => {
        const { box } = location(path('ET05', 'ET0503', 'ET0503_OTHER_WOREDA'));
        expect(box('other_woreda')).toBeTruthy();
        expect(box('other_kebele')).toBeNull();
    });

    it('asks the kebele when the kebele is "Other"', () => {
        const { box } = location(path('ET05', 'ET0503', '050301', '050301_OTHER_KEBELE'));
        expect(box('other_kebele')).toBeTruthy();
        expect(box('other_woreda')).toBeNull();
    });

    it('asks both for the "Other" kebele of an "Other" woreda', () => {
        const { box } = location(path('ET05', 'ET0503', 'ET0503_OTHER_WOREDA', 'ET0503_OTHER_WOREDA_OTHER_KEBELE'));
        expect(box('other_woreda')).toBeTruthy();
        expect(box('other_kebele')).toBeTruthy();
    });

    it('asks neither for a listed woreda and kebele', () => {
        const { container } = location(path('ET05', 'ET0503', '050301', '050301101'));
        expect(container.querySelector('input')).toBeNull();
    });

    it('is required where its require rule is, optional where the form drops it (data migration)', async () => {
        const picked = path('ET05', 'ET0503', 'ET0503_OTHER_WOREDA');
        const required = location(picked);
        await waitFor(() => expect(required.container.textContent).toContain('*'));
        cleanup();
        const relaxed = location(picked, {}, (id) => {
            const { 'widget-data-options': _rules, ...rest } = widget('farmer_location', id);
            return rest;
        });
        expect(relaxed.box('other_woreda')).toBeTruthy();
        expect(relaxed.container.textContent).not.toContain('*');
    });

    it('empties the typed names when the location moves from "Other" to a listed unit', async () => {
        const { pick, stored, box } = location(
            path('ET05', 'ET0503', 'ET0503_OTHER_WOREDA', 'ET0503_OTHER_WOREDA_OTHER_KEBELE'),
            { other_woreda: 'Typed Woreda', other_kebele: 'Typed Kebele' });
        expect(stored('other_woreda')).toBe('Typed Woreda');
        pick(path('ET05', 'ET0503', '050301', '050301101'));
        await waitFor(() => expect(stored('other_woreda')).toBeNull());
        expect(stored('other_kebele')).toBeNull();
        expect(box('other_woreda')).toBeNull();
    });

    it('keeps the typed name of a record opened with a listed location', () => {
        const { stored } = location(path('ET05', 'ET0503', '050301', '050301101'), { other_woreda: 'Gen1 Woreda' });
        expect(stored('other_woreda')).toBe('Gen1 Woreda');
    });
});
