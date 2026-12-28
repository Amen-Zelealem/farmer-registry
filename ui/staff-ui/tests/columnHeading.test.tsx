// The column headings over the farmer's names (English, Amharic, the farmer's
// language): bold capitals, no colon. Found the way the staff UI finds them:
// the section metadata names "oan-heading" and the registry (register.ts) routes it.
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { WidgetProvider, createWidgetStore, widgetRegistry } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { widget } from './definitions';

const LABELS: Record<string, string> = { personal_heading_local: "Farmer's language" };
const translate = (key: string, options?: { defaultValue?: string }) => LABELS[key] ?? options?.defaultValue ?? key;

function heading(label?: string) {
    const store = createWidgetStore();
    const entry = widgetRegistry.get('oan-heading');
    if (!entry) throw new Error('no oan-heading widget registered');
    const config = { widget: 'oan-heading', 'widget-id': 'h', 'widget-type': 'layout', 'widget-label': label };
    return render(createElement(Provider as never, { store },
        createElement(WidgetProvider as never, { store, t: translate },
            createElement(entry.component as never, { config }))));
}

afterEach(cleanup);

describe('column heading', () => {
    it('heads the three name columns of Personal Information', () => {
        for (const id of ['personal_heading_english', 'personal_heading_amharic', 'personal_heading_local']) {
            expect(widget('farmer_personal_details', id).widget).toBe('oan-heading');
        }
    });

    it('shows the translated label in bold capitals, with no colon', () => {
        heading('personal_heading_local');
        const shown = screen.getByRole('heading');
        expect(shown.textContent).toBe("Farmer's language");
        expect(shown.style.textTransform).toBe('uppercase');
        expect(shown.style.fontWeight).toBe('700');
    });

    it('renders nothing without a label', () => {
        heading();
        expect(screen.queryByRole('heading')).toBeNull();
    });
});
