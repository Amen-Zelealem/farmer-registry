// Woreda (Other) and Kebele (Other) sit right after the picker they answer, and show as soon as that level's
// "Other" unit is picked (LocationOtherWidget). The pickers are the platform's location widget: the first test
// checks it still draws region, zone, woreda and kebele as its first four rows, the rows the boxes follow, so
// a platform change fails here instead of misplacing them. Master Data is a stubbed request handler.
// Synthetic values only.
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, waitFor } from '@testing-library/react';
import { WidgetProvider, createWidgetStore, setValues, widgetRegistry } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { LEVEL_ROW, pickedUnits } from '../overrides/src/oan/widgets/LocationOtherWidget';
import { widget } from './definitions';

const LEVELS = ['region', 'zone', 'woreda', 'kebele'];
const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

function masterData() {
    return vi.fn(async (_service: string, endpoint: string) => {
        if (endpoint !== 'get-all-g2p-geo-levels') return [];
        return LEVELS.map((level, i) => ({
            level_id: `level-${level}`, level_mnemonic: level, display: level[0].toUpperCase() + level.slice(1),
            parent_level_id: i ? `level-${LEVELS[i - 1]}` : null,
        }));
    });
}

const path = (...ids: string[]) => ({
    hierarchy: ids.map((id, i) => ({ level_mnemonic: LEVELS[i], level_value_id: id, level_value_mnemonic: id })),
});

/** The location's rows and the two boxes in one panel, as the section draws them, with the path picked so far. */
function location(picked: unknown, configOf = (id: string) => widget('farmer_location', id)) {
    const store = createWidgetStore();
    store.dispatch(setValues({ [FARMER]: { geo_code_hierarchy_json: picked } } as never));
    const text = widgetRegistry.get('text');
    if (!text) throw new Error('no text widget registered');
    const rows = LEVELS.map((level) => createElement('div', { key: level, 'data-row': level }, level));
    const { container } = render(createElement(Provider as never, { store },
        createElement(WidgetProvider as never, { store, t: translate },
            createElement('div', { 'data-panel-id': 'farmer_location_col_2' },
                createElement('div', { className: 'GeoHierarchyWidget' }, rows),
                ...['other_woreda', 'other_kebele'].map((id) => createElement('div', { key: id, 'data-widget-id': id },
                    createElement(text.component as never, { config: configOf(id) })))))));
    const after = (level: string) => container.querySelector(`[data-row="${level}"]`)?.nextElementSibling;
    return { container, after };
}

afterEach(cleanup);

describe('location rows', () => {
    it('the platform widget draws region, zone, woreda and kebele as its first four rows', async () => {
        const entry = widgetRegistry.get('geo-hierarchy');
        if (!entry) throw new Error('no geo-hierarchy widget registered');
        const store = createWidgetStore();
        const { container } = render(createElement(Provider as never, { store },
            createElement(WidgetProvider as never, { store, t: translate, dataSourceRequestHandler: masterData() },
                createElement(entry.component as never, { config: widget('farmer_location', 'farmer_geo_hierarchy'), isEnabled: true }))));
        const rows = () => [...(container.querySelector('.GeoHierarchyWidget')?.children ?? [])]
            .slice(0, 4).map((row) => (row.textContent ?? '').trim().toLowerCase());
        await waitFor(() => expect(rows()).toHaveLength(4));
        rows().forEach((text, i) => expect(text.startsWith(LEVELS[i])).toBe(true));
        expect(LEVELS.map((level) => LEVEL_ROW[level])).toEqual([1, 2, 3, 4]);
    });
});

describe('Woreda (Other) and Kebele (Other)', () => {
    it('reads the unit picked at each level, from the saved path as an object or as text', () => {
        const picked = path('ET05', 'ET0503', 'ET0503_OTHER_WOREDA');
        expect(pickedUnits(picked).woreda).toBe('ET0503_OTHER_WOREDA');
        expect(pickedUnits(JSON.stringify(picked)).zone).toBe('ET0503');
        expect(pickedUnits(null)).toEqual({});
    });

    it('asks the woreda right after its picker once the woreda is "Other", before a kebele is picked', async () => {
        const { after } = location(path('ET05', 'ET0503', 'ET0503_OTHER_WOREDA'));
        await waitFor(() => expect(after('woreda')?.querySelector('input')).toBeTruthy());
        expect(after('kebele')?.querySelector('input')).toBeFalsy();
    });

    it('asks the kebele right after its picker when the kebele is "Other"', async () => {
        const { after } = location(path('ET05', 'ET0503', '050301', '050301_OTHER_KEBELE'));
        await waitFor(() => expect(after('kebele')?.querySelector('input')).toBeTruthy());
        expect(after('woreda')?.querySelector('input')).toBeFalsy();
    });

    it('asks both for the "Other" kebele of an "Other" woreda, each after its own picker', async () => {
        const { after } = location(path('ET05', 'ET0503', 'ET0503_OTHER_WOREDA', 'ET0503_OTHER_WOREDA_OTHER_KEBELE'));
        await waitFor(() => expect(after('kebele')?.querySelector('input')).toBeTruthy());
        expect(after('woreda')?.querySelector('input')).toBeTruthy();
    });

    it('asks neither for a listed woreda and kebele', () => {
        const { container } = location(path('ET05', 'ET0503', '050301', '050301101'));
        expect(container.querySelector('input')).toBeNull();
    });

    it('is required where its require rule is, optional where the form drops it (data migration)', async () => {
        const picked = path('ET05', 'ET0503', 'ET0503_OTHER_WOREDA');
        const required = location(picked);
        await waitFor(() => expect(required.after('woreda')?.textContent).toContain('*'));
        cleanup();
        const relaxed = location(picked, (id) => {
            const { 'widget-data-options': _rules, ...rest } = widget('farmer_location', id);
            return rest;
        });
        await waitFor(() => expect(relaxed.after('woreda')?.querySelector('input')).toBeTruthy());
        expect(relaxed.after('woreda')?.textContent).not.toContain('*');
    });
});
