// The farmer's estimated age is calculated from the birth date on the form.
//
// The widget is found the way the staff UI finds it: the section metadata
// (12_form_sections.sql) names the widget, the widget registry (register.ts)
// holds it. Values go through the widget store, as the date and number
// widgets write them. Synthetic values only.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { act, createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render } from '@testing-library/react';
import {
    WidgetProvider,
    createWidgetStore,
    setValues,
    widgetRegistry,
    type WidgetStore,
} from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { completedYears, isoDay } from '../overrides/src/oan/widgets/AgeFromBirthDateWidget';

const SQL = path.join(
    __dirname,
    '../../../farmer-extension/src/openg2p_registry_farmer_extension/meta_data/site-configuration/12_form_sections.sql',
);
const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';

/** The age widget exactly as the section metadata stores it. */
function metadataConfig(): Record<string, any> {
    const sql = readFileSync(SQL, 'utf8');
    const at = sql.indexOf('"widget-id": "age_from_birth_date"');
    const from = sql.lastIndexOf("'{", at) + 1;
    const to = sql.indexOf("}'),", at) + 1;
    return JSON.parse(sql.slice(from, to));
}

const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

function mount(values: Record<string, unknown> = {}, config: Record<string, any> = metadataConfig()) {
    const store: WidgetStore = createWidgetStore();
    store.dispatch(setValues({ [FARMER]: { first_name: 'Test', ...values } } as never));
    const entry = widgetRegistry.get(config.widget);
    if (!entry) throw new Error(`no widget registered for "${config.widget}"`);
    const view = render(
        createElement(
            Provider as never,
            { store },
            createElement(WidgetProvider as never, { store, t: translate }, createElement(entry.component as never, { config })),
        ),
    );
    return { store, view };
}

const farmer = (store: WidgetStore) => (store.getState().widget.values as any)[FARMER] ?? {};
const pick = (store: WidgetStore, field: string, value: unknown) =>
    act(() => {
        store.dispatch(setValues({ [FARMER]: { [field]: value } } as never));
    });

beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 11, 6, 10, 0, 0)); // 6 December 2026, local time
});

afterEach(() => {
    cleanup();
    vi.useRealTimers();
});

describe('completed years', () => {
    it.each([
        ['1980-12-06', 46], // birthday today
        ['1980-12-07', 45], // birthday tomorrow
        ['1980-12-05', 46],
        ['2026-11-13', 0],
        ['2000-02-29', 26],
    ])('%s is %i years on 6 December 2026', (born, years) => {
        expect(completedYears(born, new Date(2026, 11, 6))).toBe(years);
    });

    it('has no age for a day after today or a day that does not exist', () => {
        expect(completedYears('2026-12-07', new Date(2026, 11, 6))).toBeNull();
        expect(completedYears('1990-02-30', new Date(2026, 11, 6))).toBeNull();
    });

    it('reads ISO dates and DD/MM/YYYY', () => {
        expect(isoDay('1980-01-02')).toBe('1980-01-02');
        expect(isoDay('1980-01-02T00:00:00')).toBe('1980-01-02');
        expect(isoDay('02/01/1980')).toBe('1980-01-02');
        expect(isoDay('')).toBeNull();
        expect(isoDay(null)).toBeNull();
    });
});

describe('estimated age from the birth date', () => {
    it('is placed by the metadata next to the age and registered', () => {
        const config = metadataConfig();
        expect(config.widget).toBe('oan-age-from-birth-date');
        expect(widgetRegistry.has('oan-age-from-birth-date')).toBe(true);
        expect(config['widget-data-path']).toEqual({ birthDate: `${FARMER}.birth_date`, age: `${FARMER}.estimated_age` });
    });

    it('renders nothing (the page holds only the widget provider theme style)', () => {
        const { view } = mount();
        expect(view.container.querySelectorAll('*:not(div):not(style)').length).toBe(0);
        expect(view.container.querySelectorAll('input, label').length).toBe(0);
    });

    it('fills the age when a birth date is picked', () => {
        const { store } = mount();
        expect(farmer(store).estimated_age ?? null).toBeNull();
        pick(store, 'birth_date', '1980-05-17');
        expect(farmer(store).estimated_age).toBe(46);
    });

    it('fills an age of 0 for a baby', () => {
        const { store } = mount();
        pick(store, 'birth_date', '2026-11-13');
        expect(farmer(store).estimated_age).toBe(0);
    });

    it('recalculates when the birth date is changed', () => {
        const { store } = mount();
        pick(store, 'birth_date', '1980-05-17');
        pick(store, 'birth_date', '1990-12-07');
        expect(farmer(store).estimated_age).toBe(35);
    });

    it('replaces a typed age when a birth date is then picked', () => {
        const { store } = mount();
        pick(store, 'estimated_age', 30);
        pick(store, 'birth_date', '1980-05-17');
        expect(farmer(store).estimated_age).toBe(46);
    });

    it('clears the age it calculated when the birth date is cleared', () => {
        const { store } = mount();
        pick(store, 'birth_date', '1980-05-17');
        pick(store, 'birth_date', null);
        expect(farmer(store).estimated_age ?? null).toBeNull();
    });

    it('keeps a typed age when there is no birth date', () => {
        const { store } = mount();
        pick(store, 'estimated_age', 40);
        expect(farmer(store).estimated_age).toBe(40);
    });

    it('fills the age of an opened record that has a birth date but no age', () => {
        const { store } = mount({ birth_date: '1975-01-01' });
        expect(farmer(store).estimated_age).toBe(51);
    });

    it('leaves the age of an opened record as it is until the birth date changes', () => {
        const { store } = mount({ birth_date: '1975-01-01', estimated_age: 52 });
        expect(farmer(store).estimated_age).toBe(52);
        pick(store, 'birth_date', '1975-01-02');
        expect(farmer(store).estimated_age).toBe(51);
    });

    it('leaves the age alone when clearing a birth date of an opened record', () => {
        const { store } = mount({ birth_date: '1975-01-01', estimated_age: 52 });
        pick(store, 'birth_date', null);
        expect(farmer(store).estimated_age).toBe(52);
    });

    it('writes nothing on a read-only view', () => {
        const { store } = mount({ birth_date: '1975-01-01' }, { ...metadataConfig(), 'widget-readonly': true });
        expect(farmer(store).estimated_age ?? null).toBeNull();
    });
});
