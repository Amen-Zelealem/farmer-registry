// A draft opened from the server (an ODK submission, or one saved earlier) is
// not "Modified": its values are in the form store before the sections take
// their starting snapshot.
import { createElement } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, waitFor } from '@testing-library/react';
import { SectionsContainer, WidgetProvider, createWidgetStore } from '@openg2p/registry-widgets';

import { SeededValues } from '../overrides/src/oan/intake/seededValues';

const REGISTER = 'register-1';
const sections = [{
    'section-id': 'personal',
    'section-title': 'Personal',
    panels: [{ 'panel-id': 'p', 'panel-type': 'form', widgets: [{
        'widget': 'text', 'widget-type': 'input', 'widget-id': 'first_name', 'widget-label': 'First name',
        'widget-data-path': `${REGISTER}.first_name`,
    }] }],
}];
const draft = { [REGISTER]: { first_name: 'Abebe', internal_record_id: 'r1' } };

afterEach(cleanup);

async function open(values: Record<string, unknown> | undefined) {
    const store = createWidgetStore();
    let handle: { hasUnsavedChanges: () => boolean } | undefined;
    const container = createElement(SectionsContainer as never, {
        sections, mode: 'IntakeForm', isDraft: true, onSectionSave: async () => undefined,
        onFormReady: (ready: never) => { handle = ready; },
    });
    const view = render(createElement(
        WidgetProvider as never, { store, schemaData: values, t: (key: string) => key },
        createElement(SeededValues as never, { store, values }, container),
    ));
    await waitFor(() => expect(handle).toBeDefined());
    await waitFor(() => expect(view.getByRole('textbox')).toBeDefined());
    return { view, handle: handle!, store };
}

describe('opening a draft', () => {
    it('shows the saved values with nothing marked as modified', async () => {
        const { view, handle } = await open(draft);
        expect((view.getByRole('textbox') as HTMLInputElement).value).toBe('Abebe');
        await new Promise((resolve) => setTimeout(resolve, 50));
        expect(handle.hasUnsavedChanges()).toBe(false);
    });

    it('still opens a new form that has no values', async () => {
        const { handle } = await open(undefined);
        expect(handle.hasUnsavedChanges()).toBe(false);
    });
});
