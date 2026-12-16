// G2R-595: the Fayda ID (the FAN) field takes the whitespace around a typed
// or pasted ID off before the widget library validates and stores it.
//
// The widget is found the way the staff UI finds it: the section metadata
// (g2p_register_sections.sql) names the widget, the widget registry (register.ts)
// holds it. The ID is typed with a real change event on the rendered input.
// Synthetic values only.
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import {
    WidgetProvider,
    createWidgetStore,
    setValues,
    widgetRegistry,
    type WidgetStore,
} from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { widget } from './definitions';
import { confirmProblem } from '../overrides/src/oan/widgets/FaydaIdWidget';
import { widgetProblem } from '../overrides/src/oan/intake/nextGuard';

const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';

/** The Fayda ID widget exactly as the section metadata stores it. */
function metadataConfig(): Record<string, any> {
    return widget('farmer_identity', 'foundational_id');
}

const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

function mount(config: Record<string, any>, values: Record<string, unknown> = {}) {
    const store: WidgetStore = createWidgetStore();
    store.dispatch(setValues({ [FARMER]: { has_national_id: true, ...values } } as never));
    const entry = widgetRegistry.get(config.widget);
    if (!entry) throw new Error(`no widget registered for "${config.widget}"`);
    render(
        createElement(
            Provider as never,
            { store },
            createElement(WidgetProvider as never, { store, t: translate }, createElement(entry.component as never, { config })),
        ),
    );
    return store;
}

const saved = (store: WidgetStore) => (store.getState().widget.values as any)[FARMER]?.foundational_id;
const errors = (store: WidgetStore) => (store.getState().widget.errors as any).foundational_id ?? [];
// The ID's own box; the second box (oan-confirm) is the ID typed again.
const input = () => screen.getAllByRole('textbox')[0] as HTMLInputElement;
const confirmBox = () => screen.getAllByRole('textbox')[1] as HTMLInputElement;
const type = (value: string) => fireEvent.change(input(), { target: { value } });

afterEach(cleanup);

describe('Fayda ID field', () => {
    it('is routed by its metadata to an OAN widget and keeps the pattern', () => {
        const config = metadataConfig();
        expect(config['widget-id']).toBe('foundational_id');
        expect(config.widget).toBe('oan-fayda-id');
        expect(widgetRegistry.has('oan-fayda-id')).toBe(true);
        expect(config['widget-data-validation'].pattern).toBe('^[0-9]{16}$');
    });

    it.each([
        ['  1234567890123456', '1234567890123456'],
        ['1234567890123456 \t', '1234567890123456'],
        ['\n0123456789012345\r\n', '0123456789012345'],
        [' 0123456789012345 ', '0123456789012345'],
    ])('stores %j as %j and validates the trimmed value', (typed, kept) => {
        const store = mount(metadataConfig());
        type(typed);
        expect(saved(store)).toBe(kept);
        expect(errors(store)).toEqual([]);
        expect(input().value).toBe(kept);
    });

    // A 12-digit FIN is refused too: the Fayda ID takes the FAN only (the FIN is the farmer's fin).
    it.each(['1234 567890123456', ' 1234 567890123456 ', '123456789012', '1234567890123', '123456789012345a', '12345678901234567'])(
        'still refuses %j',
        (typed) => {
            const store = mount(metadataConfig());
            type(typed);
            expect(saved(store)).toBe(typed.trim());
            expect(errors(store).length).toBeGreaterThan(0);
            fireEvent.blur(input());
            expect(screen.getByText(errors(store)[0])).toBeTruthy();
        },
    );

    it('clears the value when the field is emptied, also when only whitespace is left', () => {
        const store = mount(metadataConfig(), { foundational_id: '1234567890123456' });
        type('   ');
        expect(saved(store) ?? null).toBeNull();
        expect(errors(store)).toEqual(['This field is required']);
    });

    it('is a labelled text input, required when the farmer has a Fayda ID (as on the ODK form)', () => {
        mount(metadataConfig());
        const field = screen.getByLabelText(/Fayda/i, { selector: 'input' }) as HTMLInputElement;
        expect(field).toBe(input());
        expect(field.disabled).toBe(false);
        expect(screen.queryByText('*')).not.toBeNull();
    });

    it('is disabled once Fayda has verified the ID, and shows the ID only when read-only', () => {
        mount(metadataConfig(), { last_authentication_status: 'SUCCESS', foundational_id: '123456789012' });
        expect(input().disabled).toBe(true);
        cleanup();
        mount({ ...metadataConfig(), 'widget-readonly': true }, { foundational_id: '123456789012' });
        expect(screen.queryByRole('textbox')).toBeNull();
        expect(screen.getByText('123456789012')).toBeTruthy();
    });
});

describe('Fayda ID typed twice, as the ODK form asks it', () => {
    const values = (store: WidgetStore) => store.getState().widget.values as Record<string, unknown>;
    const say = (key: string) => key;

    it('asks the FAN and the RID again, and the RID is trimmed like the FAN', () => {
        expect(metadataConfig()['oan-confirm']).toBe('confirm_fan');
        const rid = widget('farmer_identity', 'rid');
        expect(rid.widget).toBe('oan-fayda-id');
        expect(rid['oan-confirm']).toBe('confirm_rid');
    });

    it('stops Next until the confirmation matches, and never saves the confirmation', () => {
        const config = metadataConfig();
        const store = mount(config);
        type('1234567890123456');
        expect(widgetProblem(config, values(store), say)).toBe('oan_confirm_mismatch');
        fireEvent.change(confirmBox(), { target: { value: '1234567890123457' } });
        expect(widgetProblem(config, values(store), say)).toBe('oan_confirm_mismatch');
        fireEvent.change(confirmBox(), { target: { value: ' 1234567890123456 ' } });
        expect(widgetProblem(config, values(store), say)).toBeNull();
        expect(Object.keys((values(store) as any)[FARMER])).not.toContain('oan_confirm');
    });

    it('counts an ID the record already has as confirmed, until it is changed', () => {
        const config = metadataConfig();
        const store = mount(config, { foundational_id: '1234567890123456' });
        expect(confirmBox().value).toBe('1234567890123456');
        expect(confirmProblem(config, saved(store), values(store))).toBe(false);
        type('6543210987654321');
        expect(confirmProblem(config, saved(store), values(store))).toBe(true);
    });
});
