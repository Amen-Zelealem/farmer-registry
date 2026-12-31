import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, expect, it } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { SectionRenderer, WidgetProvider, createWidgetStore, setValues } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { section, seededEnglishTranslation, widget } from './definitions';
import { withExcludedValues } from '../overrides/src/oan/widgets/excludedValues';

const MEMBERS = '52979fdd-220c-48dd-8de0-0a434e786427';
const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const translate = (key: string, options?: { defaultValue?: string }) => {
    try { return seededEnglishTranslation(key); } catch { return options?.defaultValue ?? key; }
};
const values = [
    { value_code: 'Head', value_display: 'Head of household' },
    { value_code: 'SELF', value_display: 'Self' },
    { value_code: 'SIBLING', value_display: 'Sibling' },
];

function makeRelationshipSourceUnique(value: any): void {
    if (Array.isArray(value)) {
        value.forEach(makeRelationshipSourceUnique);
    } else if (value && typeof value === 'object') {
        if ((value['widget-id'] === 'relationship_to_the_head' || value['column-key'] === 'relationship_to_the_head') && value['widget-data-source']) {
            value['widget-data-source'].service = 'synthetic-relationship-list';
        }
        Object.values(value).forEach(makeRelationshipSourceUnique);
    }
}

afterEach(cleanup);

it('does not offer Head or SELF in either editable relationship list', async () => {
    const farmer = widget('farmer_household_lookup', 'relationship_to_head');
    const membersTable = widget('farmer_household_members', 'members_table');
    const householdMembersTable = widget('household_members', 'members_table');
    const members = membersTable['widget-data-columns'].find((column: any) => column['column-key'] === 'relationship_to_the_head');
    const householdMembers = householdMembersTable['widget-data-columns'].find((column: any) => column['column-key'] === 'relationship_to_the_head');
    expect(farmer['widget-data-source'].params.exclude_values).toEqual(['SELF', 'Head']);
    expect(members['widget-data-source'].params.exclude_values).toEqual(['SELF', 'Head']);
    expect(householdMembers['widget-data-source'].params.exclude_values).toEqual(['SELF', 'Head']);
    const filtered = await withExcludedValues(async () => values)('attributes', 'values', 'POST', {
        attribute_id: 'RELATIONSHIP_TO_HEAD', exclude_values: ['Head', 'SELF'],
    });
    expect(filtered.map((entry: any) => entry.value_code)).toEqual(['SIBLING']);
});

it('does not offer Head or SELF in a newly added member row', async () => {
    const store = createWidgetStore();
    const schemaData = { [MEMBERS]: { records: [] } };
    const memberSection = section('farmer_household_members');
    makeRelationshipSourceUnique(memberSection);
    store.dispatch(setValues(schemaData as never));
    const handler = withExcludedValues(async (_service: string, _endpoint: string, _method: string, params: any) =>
        params.attribute_id === 'RELATIONSHIP_TO_HEAD'
            ? values
            : [{ value_code: 'MALE', value_display: 'Male' }, { value_code: 'FEMALE', value_display: 'Female' }]);
    const view = render(createElement(Provider as never, { store }, createElement(WidgetProvider as never,
        { store, t: translate, schemaData, dataSourceRequestHandler: handler }, createElement(SectionRenderer as never, {
            section: memberSection, mode: 'IntakeForm', isDraft: true, isAccessible: true,
            sectionIndex: 0, expandedSectionIndex: 0, sectionRegisterId: MEMBERS, schemaData,
            dataSourceRequestHandler: handler, onSectionSave: () => undefined,
        }))));
    fireEvent.click(view.container.querySelector('.table-widget-container button') as Element);
    await waitFor(() => expect(view.container.querySelector('.dialog-table-modal')).not.toBeNull());
    const modal = view.container.querySelector('.dialog-table-modal')!;
    await waitFor(() => expect([...modal.querySelectorAll('select')].some((select) => select.options.length > 1)).toBe(true));
    for (const select of modal.querySelectorAll('select')) {
        expect([...select.options].map((option) => option.value)).not.toContain('Head');
        expect([...select.options].map((option) => option.value)).not.toContain('SELF');
    }
});

it('shows a stored head relationship as Head of household in the closed table', async () => {
    const store = createWidgetStore();
    const row = {
        internal_record_id: 'synthetic-head-row', first_name: 'Synthetic', middle_name: 'Farmer', last_name: 'Example',
        gender: 'MALE', birth_date: '1980-02-01', is_head: true, relationship_to_the_head: 'Head',
    };
    const schemaData = { [MEMBERS]: { records: [row] } };
    store.dispatch(setValues(schemaData as never));
    const handler = async () => values.filter((entry) => !['Head', 'SELF'].includes(entry.value_code));
    render(createElement(Provider as never, { store }, createElement(WidgetProvider as never,
        { store, t: translate, schemaData, dataSourceRequestHandler: handler }, createElement(SectionRenderer as never, {
            section: section('farmer_household_members'), mode: 'RegistryView', isDraft: false, isAccessible: true,
            sectionIndex: 0, expandedSectionIndex: 0, sectionRegisterId: MEMBERS, schemaData,
            dataSourceRequestHandler: handler, onSectionSave: () => undefined,
        }))));
    expect(await screen.findByText('Head of household')).toBeTruthy();
});

it('keeps an old farmer Head value readable and in the save while the field stays editable', async () => {
    const store = createWidgetStore();
    const farmer = { is_household_head: false, is_psnp_user: false, relationship_to_head: 'Head',
        link_internal_record_id: 'synthetic-household' };
    const schemaData = { [FARMER]: farmer };
    store.dispatch(setValues(schemaData as never));
    const handler = withExcludedValues(async () => values);
    const changes: any[] = [];
    const view = render(createElement(Provider as never, { store }, createElement(WidgetProvider as never,
        { store, t: translate, schemaData, dataSourceRequestHandler: handler }, createElement(SectionRenderer as never, {
            section: section('farmer_household_lookup'), mode: 'IntakeForm', isDraft: true, isAccessible: true,
            sectionIndex: 0, expandedSectionIndex: 0, sectionRegisterId: FARMER, schemaData,
            dataSourceRequestHandler: handler, onSectionSave: (change: any) => changes.push(change),
        }))));
    const relation = widget('farmer_household_lookup', 'relationship_to_head');
    expect(relation['widget-data-source'].params.exclude_values).toEqual(['SELF', 'Head']);
    await waitFor(() => expect(view.container.querySelectorAll('select').length).toBeGreaterThan(2));
    const selects = view.container.querySelectorAll('select');
    expect([...selects[2].options].map((option) => option.value)).not.toContain('Head');
    expect((store.getState().widget.values as any)[FARMER].relationship_to_head).toBe('Head');
    await act(async () => fireEvent.change(selects[1], { target: { value: 'true' } }));
    await act(async () => fireEvent.click(view.container.querySelector('.intake-form-save-btn') as Element));
    expect(changes[0].records[0].relationship_to_head).toBe('Head');
});

it('renders the old farmer Head value as Head of household in its read-only view', async () => {
    const store = createWidgetStore();
    const schemaData = { [FARMER]: { is_household_head: false, is_psnp_user: false,
        relationship_to_head: 'Head', link_internal_record_id: 'synthetic-household' } };
    store.dispatch(setValues(schemaData as never));
    const handler = async () => values;
    render(createElement(Provider as never, { store }, createElement(WidgetProvider as never,
        { store, t: translate, schemaData, dataSourceRequestHandler: handler }, createElement(SectionRenderer as never, {
            section: section('farmer_household_lookup'), mode: 'RegistryView', isDraft: false, isAccessible: true,
            sectionIndex: 0, expandedSectionIndex: 0, sectionRegisterId: FARMER, schemaData,
            dataSourceRequestHandler: handler, onSectionSave: () => undefined,
        }))));
    expect(await screen.findByText('Head of household')).toBeTruthy();
});

it('shows the same stored value as Head of household in both change-request sides', async () => {
    for (const side of ['old', 'new']) {
        const store = createWidgetStore();
        const row = { internal_record_id: `synthetic-${side}`, first_name: 'Synthetic', last_name: 'Example',
            gender: 'MALE', is_head: true, relationship_to_the_head: 'Head' };
        const schemaData = { [MEMBERS]: { records: [row] } };
        store.dispatch(setValues(schemaData as never));
        const handler = withExcludedValues(async () => values);
        render(createElement(Provider as never, { store }, createElement(WidgetProvider as never,
            { store, t: translate, schemaData, dataSourceRequestHandler: handler }, createElement(SectionRenderer as never, {
                section: section('farmer_household_members'), mode: 'CRView', changeRequestType: side,
                sectionRegisterId: MEMBERS, schemaData, dataSourceRequestHandler: handler, hideEditButton: true,
            }))));
        expect((await screen.findAllByText('Head of household')).length).toBeGreaterThan(0);
        cleanup();
    }
});
