import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import {
    SectionRenderer,
    WidgetProvider,
    createWidgetStore,
    setValues,
    type SectionChanges,
} from '@openg2p/registry-widgets';
import { section, widget } from './definitions';

const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

afterEach(cleanup);

it('shows the derived phone answer read-only and saves other personal fields', async () => {
    const original = section('farmer_personal_details');
    const personal = {
        ...original,
        panels: [{
            'panel-id': 'personal-phone-readonly-test',
            widgets: [
                widget('farmer_personal_details', 'first_name'),
                widget('farmer_personal_details', 'has_personal_phone'),
            ],
        }],
    };
    const saved = { first_name: 'Abebe', has_personal_phone: true, internal_record_id: 'synthetic-farmer' };
    const data = { [FARMER]: saved };
    const store = createWidgetStore();
    store.dispatch(setValues(data as never));
    const changes: SectionChanges[] = [];
    const view = render(createElement(
        Provider as never,
        { store },
        createElement(
            WidgetProvider as never,
            { store, t: translate, schemaData: data },
            createElement(SectionRenderer as never, {
                section: personal,
                mode: 'RegistryView',
                isDraft: false,
                isAccessible: true,
                sectionRegisterId: FARMER,
                schemaData: data,
                onSectionSave: (change: SectionChanges) => { changes.push(change); },
            }),
        ),
    ));

    fireEvent.click(view.getByRole('button', { name: /edit/i }));
    const saveButton = await screen.findByRole('button', { name: 'common.save' });
    const editPanel = saveButton.closest('[id$="-edit"]') as HTMLElement;
    expect(editPanel).not.toBeNull();

    const personalPhone = editPanel.querySelector('[data-widget-id="has_personal_phone"] select') as HTMLSelectElement;
    expect(personalPhone).not.toBeNull();
    expect(personalPhone.disabled).toBe(true);
    expect(personalPhone.selectedOptions[0]?.textContent).toBe('YES');
    const firstName = editPanel.querySelector('[data-widget-id="first_name"] input') as HTMLInputElement;
    expect(firstName).not.toBeNull();
    fireEvent.change(firstName, { target: { value: 'Abebe Changed' } });
    fireEvent.click(saveButton);

    await waitFor(() => expect(changes).toHaveLength(1));
    expect(changes[0].records).toEqual([expect.objectContaining({
        first_name: 'Abebe Changed',
        has_personal_phone: true,
        edit_action: 'UPDATE',
    })]);
});
