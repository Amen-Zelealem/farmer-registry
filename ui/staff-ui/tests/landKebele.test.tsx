// The Lands table's Kebele: the kebeles of the farmer's woreda from Master Data, or Other with a typed name.
//
// The widget is found the way the staff UI finds it: the section metadata
// (g2p_register_sections.sql) names a parent-lookup variant, and the widget
// registry (register.ts) routes it. Master Data is a stubbed request handler.
// Synthetic values only.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { SectionRenderer, WidgetProvider, createWidgetStore, setValues, widgetRegistry } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { FARMER, LAND_KEBELE_VARIANT, woredaOf } from '../overrides/src/oan/widgets/LandKebeleWidget';
import { allSections } from './definitions';

const SQL = readFileSync(path.join(__dirname,
    '../../../farmer-extension/src/openg2p_registry_farmer_extension/meta_data/register-metadata/g2p_register_sections.sql'), 'utf8');

const SOURCE = { service: 'master-data', method: 'POST', levelsEndpoint: 'get-all-g2p-geo-levels', valuesEndpoint: 'geo-level-values' };
const LOCATION = { hierarchy: [
    { level_mnemonic: 'region', level_value_id: 'region-ET03', level_value_mnemonic: 'Amhara' },
    { level_mnemonic: 'zone', level_value_id: 'zone-ET0306', level_value_mnemonic: 'East Gojam' },
    { level_mnemonic: 'woreda', level_value_id: 'woreda-ET030617', level_value_mnemonic: 'Aneded' },
    { level_mnemonic: 'kebele', level_value_id: 'kebele-ET030617888010', level_value_mnemonic: 'Shumbirima' },
] };

const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

function masterData() {
    return vi.fn(async (_service: string, endpoint: string, _method: string, params: Record<string, unknown>) => {
        if (endpoint === SOURCE.levelsEndpoint) {
            return [{ level_id: 'level-woreda', level_mnemonic: 'woreda' }, { level_id: 'level-kebele', level_mnemonic: 'kebele' }];
        }
        if (params.level_id === 'level-kebele' && params.parent_level_value_id === 'woreda-ET030617') {
            return [{ level_value_id: 'k2', level_value_mnemonic: 'Shumbirima' }, { level_value_id: 'k1', level_value_mnemonic: 'Adis Alem' }];
        }
        return [];
    });
}

/** A Lands cell in the row's dialog: the parent-lookup entry of the registry, with the farmer's location in the form. */
function cell(value: unknown, location: unknown = LOCATION, handler = masterData(), inDialog = true, id = 'cell',
    extra: Record<string, unknown> = {}) {
    const store = createWidgetStore();
    if (location) store.dispatch(setValues({ [FARMER]: { geo_code_hierarchy_json: location } } as never));
    const entry = widgetRegistry.get('parent-lookup');
    if (!entry) throw new Error('no parent-lookup widget registered');
    const config = { widget: 'parent-lookup', 'widget-variant': LAND_KEBELE_VARIANT, 'widget-id': id, 'oan-geo-source': SOURCE,
        ...(inDialog ? { 'widget-set-row-value': vi.fn() } : {}), ...extra };
    const onChange = vi.fn();
    render(createElement(Provider as never, { store },
        createElement(WidgetProvider as never, { store, t: translate, dataSourceRequestHandler: handler },
            createElement(entry.component as never, { config, value, onChange, isEnabled: true }))));
    return { onChange, handler };
}

afterEach(cleanup);

describe('section metadata', () => {
    it('makes the land kebele the variant the registry routes, read from Master Data', () => {
        expect(SQL).toContain(`"widget-variant": "${LAND_KEBELE_VARIANT}"`);
        expect(SQL).toContain('"oan-geo-source"');
    });
});

describe('land kebele', () => {
    it("reads the farmer's woreda from the location", () => {
        expect(woredaOf(LOCATION)).toBe('woreda-ET030617');
        expect(woredaOf(JSON.stringify(LOCATION))).toBe('woreda-ET030617');
        expect(woredaOf(null)).toBeNull();
    });

    it("offers the kebeles of the farmer's woreda and saves the chosen name", async () => {
        const { onChange, handler } = cell('');
        const select = (await screen.findByRole('combobox')) as HTMLSelectElement;
        expect([...select.options].map((o) => o.textContent)).toEqual(['Select kebele', 'Adis Alem', 'Shumbirima', 'Other']);
        expect(handler).toHaveBeenCalledWith('master-data', 'geo-level-values', 'POST',
            expect.objectContaining({ level_id: 'level-kebele', parent_level_value_id: 'woreda-ET030617' }));
        fireEvent.change(select, { target: { value: 'Shumbirima' } });
        expect(onChange).toHaveBeenLastCalledWith('Shumbirima');
    });

    it('takes a typed name under Other', async () => {
        const { onChange } = cell('');
        fireEvent.change(await screen.findByRole('combobox'), { target: { value: '__other__' } });
        fireEvent.change(screen.getByRole('textbox'), { target: { value: 'New Kebele' } });
        expect(onChange).toHaveBeenLastCalledWith('New Kebele');
    });

    it('opens a saved name that is not in the list as Other', async () => {
        cell('Old Kebele Name');
        const select = (await screen.findByRole('combobox')) as HTMLSelectElement;
        await waitFor(() => expect(select.value).toBe('__other__'));
        expect((screen.getByRole('textbox') as HTMLInputElement).value).toBe('Old Kebele Name');
    });

    it('shows the name in the table, without a list', () => {
        const { handler } = cell('Shumbirima', LOCATION, masterData(), false);
        expect(screen.getByText('Shumbirima')).toBeTruthy();
        expect(screen.queryByRole('combobox')).toBeNull();
        expect(handler).not.toHaveBeenCalled();
    });

    it("is typed, with a hint, before the farmer's woreda is chosen", () => {
        const { handler } = cell('', null);
        expect(screen.getByRole('textbox')).toBeTruthy();
        expect(screen.queryByRole('combobox')).toBeNull();
        expect(screen.getByText(/Location Information/)).toBeTruthy();
        expect(handler).not.toHaveBeenCalled();
    });
});

describe("the row's dialog", () => {
    // After the tests above: kebeles read from Master Data are cached for the page.
    it('is told apart by its field id when the widget library passes no row setter', async () => {
        cell('', LOCATION, masterData(), false, 'lands_table-dlg-1-land_kebele');
        expect(await screen.findByRole('combobox')).toBeTruthy();
    });

    it('is labelled, as the other fields of the dialog are', () => {
        cell('', null, masterData(), true, 'cell', { 'widget-label': 'land_kebele', 'widget-required': true });
        expect(screen.getByText('land_kebele')).toBeTruthy();
        expect(screen.getByText('*')).toBeTruthy();
    });
});

describe('the seeded Lands table', () => {
    /** Add New Record in the seeded section, with the farmer's location in the form. */
    async function openNewLand(location: unknown) {
        const LANDS = '493153d5-07ef-4743-8efd-07f4099772b9';
        const lands = allSections().find((schema) => JSON.stringify(schema).includes(`"widget-variant":"${LAND_KEBELE_VARIANT}"`));
        const store = createWidgetStore();
        const data = { [LANDS]: { records: [] }, [FARMER]: { geo_code_hierarchy_json: location } };
        store.dispatch(setValues(data as never));
        const handler = masterData();
        const view = render(createElement(Provider as never, { store },
            createElement(WidgetProvider as never, { store, t: translate, schemaData: data, dataSourceRequestHandler: handler },
                createElement(SectionRenderer as never, { section: lands, mode: 'RegistryView', isDraft: true, isAccessible: true,
                    sectionRegisterId: LANDS, schemaData: data, dataSourceRequestHandler: handler }))));
        fireEvent.click(view.getByRole('button', { name: /edit/i }));
        await waitFor(() => expect([...document.querySelectorAll('button')].some((b) => /addRecord/.test(b.textContent ?? ''))).toBe(true));
        fireEvent.click([...document.querySelectorAll('button')].find((b) => /addRecord/.test(b.textContent ?? ''))!);
        const dialog = await waitFor(() => {
            const found = document.querySelector<HTMLElement>('.dialog-table-modal');
            expect(found).not.toBeNull();
            return found!;
        });
        const field = (column: string) => dialog.querySelector<HTMLElement>(`[data-widget-id$="-${column}"]`)!;
        const save = () => fireEvent.click(dialog.querySelector('.mt-6 button:last-child') as HTMLButtonElement);
        return { field, save };
    }
    const message = (field: HTMLElement) => field.querySelector('.owt-field-error')?.textContent;

    it('says that an empty kebele is required, as the other fields do, until one is chosen', async () => {
        const { field, save } = await openNewLand(LOCATION);
        const select = await waitFor(() => {
            const found = field('land_kebele').querySelector('select');
            expect(found).not.toBeNull();
            return found!;
        });
        expect(message(field('land_kebele'))).toBeUndefined();
        save();
        await waitFor(() => expect(message(field('land_kebele'))).toBe('This field is required'));
        expect(message(field('land_ownership_type'))).toBe('This field is required');
        fireEvent.change(select, { target: { value: 'Shumbirima' } });
        await waitFor(() => expect(message(field('land_kebele'))).toBeUndefined());
    });

    it('says so too while the name is typed', async () => {
        const { field, save } = await openNewLand(null);
        save();
        await waitFor(() => expect(message(field('land_kebele'))).toBe('This field is required'));
        fireEvent.change(field('land_kebele').querySelector('input')!, { target: { value: 'New Kebele' } });
        await waitFor(() => expect(message(field('land_kebele'))).toBeUndefined());
    });
});
