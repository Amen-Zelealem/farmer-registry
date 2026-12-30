import { createElement } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { WidgetProvider, WidgetRenderer, createWidgetStore, setValues } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { seededEnglishTranslation, widget } from './definitions';

const CODES = ['ID_CHANGED', 'BAD_FORMAT', 'NIDP_ERROR', 'NO_STATUS'];
const translate = (key: string) => {
    try {
        return seededEnglishTranslation(key);
    } catch {
        return key;
    }
};

afterEach(cleanup);

describe('Fayda response status', () => {
    it('translates only known codes in the registered text widget without changing the stored value', () => {
        const config = widget('farmer_identity', 'national_id_fayda_response');
        const registerId = String(config['widget-data-path']).split('.')[0];
        expect(config.widget).toBe('text');
        expect(config['widget-variant']).toBe('oan-coded-readonly-text');
        expect(config['widget-readonly']).toBe(true);

        for (const value of [...CODES, 'PROCESSED', 'UNRECOGNIZED', '']) {
            const store = createWidgetStore();
            const schemaData = { [registerId]: { fayda_response: value } };
            store.dispatch(setValues(schemaData as never));
            render(createElement(
                WidgetProvider as never,
                { store, schemaData, t: translate },
                createElement(WidgetRenderer as never, { config }),
            ));
            if (CODES.includes(value)) {
                expect(screen.getByText(seededEnglishTranslation(`fayda_response_${value}`))).toBeTruthy();
            } else if (value) {
                expect(screen.getByText(value)).toBeTruthy();
            } else {
                expect(document.querySelector('.TextDisplayWidget .owt-text')?.textContent ?? '').toBe('');
            }
            expect(store.getState().widget.values[registerId].fayda_response).toBe(value);
            cleanup();
        }
    });
});
