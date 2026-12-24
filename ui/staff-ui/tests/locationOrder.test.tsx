// Woreda (Other) and Kebele (Other) sit right under the picker they answer. The location's pickers are one
// platform widget, so panelSpacing.ts orders its rows by position: this checks the widget still draws
// region, zone, woreda and kebele as its first four rows, in that order, and that the CSS puts each box
// after its row. A platform change to the widget then fails here instead of misplacing the boxes.
// Master Data is a stubbed request handler. Synthetic values only.
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, waitFor } from '@testing-library/react';
import { WidgetProvider, createWidgetStore, widgetRegistry } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { LOCATION_ORDER_CSS } from '../overrides/src/oan/widgets/panelSpacing';
import { widget } from './definitions';

const LEVELS = ['region', 'zone', 'woreda', 'kebele'];
const label = (level: string) => level[0].toUpperCase() + level.slice(1);
const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

function masterData() {
    return vi.fn(async (_service: string, endpoint: string) => {
        if (endpoint === 'get-all-g2p-geo-levels') {
            return LEVELS.map((level, i) => ({
                level_id: `level-${level}`, level_mnemonic: level, display: label(level),
                parent_level_id: i ? `level-${LEVELS[i - 1]}` : null,
            }));
        }
        return [];
    });
}

afterEach(cleanup);

describe('location order', () => {
    it('draws region, zone, woreda and kebele as the widget\'s first four rows', async () => {
        const config = widget('farmer_location', 'farmer_geo_hierarchy');
        const entry = widgetRegistry.get('geo-hierarchy');
        if (!entry) throw new Error('no geo-hierarchy widget registered');
        const store = createWidgetStore();
        const { container } = render(createElement(Provider as never, { store },
            createElement(WidgetProvider as never, { store, t: translate, dataSourceRequestHandler: masterData() },
                createElement(entry.component as never, { config, isEnabled: true }))));
        const rows = () => [...(container.querySelector('.GeoHierarchyWidget')?.children ?? [])]
            .slice(0, 4).map((row) => (row.textContent ?? '').trim().toLowerCase());
        await waitFor(() => expect(rows()).toHaveLength(4));
        rows().forEach((text, i) => expect(text.startsWith(LEVELS[i])).toBe(true));
    });

    it('puts each Other box right after the picker it answers', () => {
        const order = (selector: string) => Number(new RegExp(`${selector.replace(/[[\]()"]/g, '\\$&')} \\{ order: (\\d+); \\}`)
            .exec(LOCATION_ORDER_CSS)?.[1]);
        const row = (n: number) => order(`.GeoHierarchyWidget > :nth-child(${n})`);
        const box = (id: string) => order(`[data-widget-id="${id}"]`);
        expect([row(1), row(2), row(3), box('other_woreda'), row(4), box('other_kebele')]).toEqual([1, 2, 3, 4, 5, 6]);
    });
});
