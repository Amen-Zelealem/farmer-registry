import { createElement } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { WidgetProvider, WidgetRenderer, createWidgetStore, setValues } from '@openg2p/registry-widgets';
import { seededEnglishTranslation, seededSectionIsShared, widget } from './definitions';

const FIELD_CASES = [
    ['farmer_consent', 'consent_form', ['consent_agree']],
    ['farmer_identity', 'has_national_id', ['YES', 'NO']],
    ['farmer_household_lookup', 'is_household_head', ['YES', 'NO']],
    ['farmer_household_lookup', 'is_psnp_user', ['YES', 'NO']],
    ['farmer_personal_details', 'knows_exact_birth_date', ['YES', 'NO']],
    ['household_information', 'other_land_owner', ['YES', 'NO']],
    ['household_other_farmers', 'other_farmer_in_household', ['YES', 'NO']],
] as const;

const translate = (key: string) => {
    try {
        return seededEnglishTranslation(key);
    } catch {
        return key;
    }
};

function mount(sectionId: string, field: string, value: boolean | null, readonly: boolean) {
    const config = { ...widget(sectionId, field), 'widget-readonly': readonly };
    const registerId = String(config['widget-data-path']).split('.')[0];
    const schemaData = { [registerId]: { [field]: value } };
    const store = createWidgetStore();
    store.dispatch(setValues(schemaData as never));
    render(createElement(
        WidgetProvider as never,
        { store, schemaData, t: translate },
        createElement(WidgetRenderer as never, { config }),
    ));
    return { store, registerId };
}

afterEach(cleanup);

describe('Farmer Yes/No dropdowns', () => {
    it('uses the seeded English Yes and No labels for plain boolean values', () => {
        expect(seededEnglishTranslation('true')).toBe(seededEnglishTranslation('YES'));
        expect(seededEnglishTranslation('false')).toBe(seededEnglishTranslation('NO'));
    });

    it.each(FIELD_CASES)('%s.%s keeps boolean choices in the edit control', (sectionId, field, labels) => {
        const config = widget(sectionId, field);
        expect(config.widget).toBe('select');
        expect(config['widget-data-source']?.options?.map((option: any) => option.label)).toEqual(labels);
        expect(config['widget-data-source']?.options?.map((option: any) => option.value)).toEqual(
            field === 'consent_form' ? [true] : [true, false],
        );

        for (const value of [false, true, null] as const) {
            const { store, registerId } = mount(sectionId, field, value, false);
            const select = screen.getByRole('combobox') as HTMLSelectElement;
            // Consent intentionally has only a Yes option, so a stored false
            // remains in the store while the select displays its empty choice.
            const expectedSelection = value === null || (field === 'consent_form' && value === false) ? '' : String(value);
            expect(select.value).toBe(expectedSelection);
            expect(store.getState().widget.values[registerId][field]).toBe(value);
            if (value === false) {
                if (field === 'consent_form') expect(select.className).toMatch(/error/i);
                else expect(select.className).not.toMatch(/red/i);
            }
            cleanup();
        }
    });

    it.each(FIELD_CASES)('%s.%s shows translated Yes/No or the record-view dash', (sectionId, field) => {
        const yes = seededEnglishTranslation(field === 'consent_form' ? 'consent_agree' : 'YES');
        const no = seededEnglishTranslation('false');
        for (const [value, expected] of [[false, no], [true, yes], [null, '-']] as const) {
            mount(sectionId, field, value, true);
            expect(screen.getByText(expected)).toBeTruthy();
            cleanup();
        }
    });

    it('shows the personal phone answer as read-only text and hides it while there is none', () => {
        const config = widget('farmer_personal_details', 'has_personal_phone');
        const label = seededEnglishTranslation('personal_phone_question');
        const registerId = String(config['widget-data-path']).split('.')[0];
        for (const [value, expected] of [[false, 'false'], [true, 'YES'], [null, null]] as const) {
            const schemaData = { [registerId]: { has_personal_phone: value } };
            const store = createWidgetStore();
            store.dispatch(setValues(schemaData as never));
            render(createElement(
                WidgetProvider as never,
                { store, schemaData, t: translate },
                createElement(WidgetRenderer as never, { config }),
            ));
            expect(screen.queryByRole('combobox')).toBeNull();
            if (expected) {
                expect(screen.getByTitle(label)).toBeTruthy();
                expect(screen.getByText(seededEnglishTranslation(expected))).toBeTruthy();
            } else {
                expect(screen.queryByTitle(label)).toBeNull();
            }
            expect(store.getState().widget.values[registerId].has_personal_phone).toBe(value);
            cleanup();
        }
    });

    it('shows the seeded household relationship label only for No and remains optional without a household', () => {
        const field = 'relationship_to_head';
        const config = widget('farmer_household_lookup', field);
        const label = seededEnglishTranslation('relationship_with_household_head');
        const registerId = String(config['widget-data-path']).split('.')[0];
        expect(seededSectionIsShared('farmer_household_lookup')).toBe(true);
        expect(config['widget-required']).toBe(false);
        expect(config['widget-data-options']?.actions).toContainEqual({
            action: 'show',
            condition: { field: `${registerId}.is_household_head`, value: false, operator: 'equals' },
        });
        expect(config['widget-data-options']?.actions).toContainEqual({
            action: 'require',
            condition: { field: `${registerId}.link_internal_record_id`, operator: 'notEmpty' },
        });

        for (const isHead of [false, true, null] as const) {
            const schemaData = {
                [registerId]: { is_household_head: isHead, relationship_to_head: null, link_internal_record_id: null },
            };
            const store = createWidgetStore();
            store.dispatch(setValues(schemaData as never));
            render(createElement(
                WidgetProvider as never,
                { store, schemaData, t: translate },
                createElement(WidgetRenderer as never, { config }),
            ));
            if (isHead === false) {
                const text = screen.getByText(label);
                expect(text.textContent).toBe(label);
                expect(text.closest('label')?.getAttribute('title')).toBe(label);
                expect(text.closest('label')?.querySelector('.owt-field-required')).toBeNull();
            } else {
                expect(screen.queryByText(label)).toBeNull();
            }
            cleanup();
        }
    });
});
