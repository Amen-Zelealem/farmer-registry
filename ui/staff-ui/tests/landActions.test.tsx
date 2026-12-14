// The Lands table's Actions column (Validate).
//
// The widget is found the way the staff UI finds it: the section metadata
// (g2p_register_sections.sql) names a parent-lookup variant, and the widget registry
// (register.ts) routes it. The staff UI's route is stubbed with fetch.
// Synthetic values only.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { WidgetProvider, createWidgetStore, widgetRegistry } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { LAND_ACTIONS_VARIANT, VALIDATE_URL } from '../overrides/src/oan/widgets/LandActionsWidget';

const SQL = readFileSync(path.join(__dirname,
    '../../../farmer-extension/src/openg2p_registry_farmer_extension/meta_data/register-metadata/g2p_register_sections.sql'), 'utf8');

const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

/** A Lands cell as the table renders it: the parent-lookup entry of the registry, given the cell value. */
function cell(variant: string, value: unknown, extra: Record<string, unknown> = {}) {
    const store = createWidgetStore();
    const entry = widgetRegistry.get('parent-lookup');
    if (!entry) throw new Error('no parent-lookup widget registered');
    const config = { widget: 'parent-lookup', 'widget-variant': variant, 'widget-id': 'cell', ...extra };
    render(createElement(Provider as never, { store },
        createElement(WidgetProvider as never, { store, t: translate },
            createElement(entry.component as never, { config, value, onChange: vi.fn(), isEnabled: true }))));
}

function answer(status: number, body: unknown) {
    return vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }));
}

let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => {
    fetchMock = answer(200, {});
    vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
});

describe('section metadata', () => {
    it('names the variant the registry routes', () => {
        expect(SQL).toContain(`"widget-variant": "${LAND_ACTIONS_VARIANT}"`);
        expect(SQL).toContain('"column-key": "internal_record_id"');
    });
});

describe('Validate', () => {
    it('needs a saved land', () => {
        cell(LAND_ACTIONS_VARIANT, '');
        const button = screen.getByRole('button', { name: 'Validate' }) as HTMLButtonElement;
        expect(button.disabled).toBe(true);
        expect(button.title).toBe('Save the land first');
    });

    it('asks the staff UI route for that land and toasts the answer', async () => {
        const toast = await import('react-toastify');
        const success = vi.spyOn(toast.toast, 'success').mockImplementation(() => '1');
        fetchMock = answer(200, { outcome: 'sent_for_approval', nrlais_status: 'valid',
            message: 'Sent for approval.' });
        vi.stubGlobal('fetch', fetchMock);
        cell(LAND_ACTIONS_VARIANT, 'land-1');
        fireEvent.click(screen.getByRole('button', { name: 'Validate' }));
        await waitFor(() => expect(success).toHaveBeenCalled());
        const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
        expect(url).toBe(VALIDATE_URL);
        expect(init.method).toBe('POST');
        expect(JSON.parse(String(init.body))).toEqual({ land_internal_record_id: 'land-1' });
        expect(success).toHaveBeenCalledWith('Valid in NRLAIS. Sent for approval.',
            expect.objectContaining({ position: 'top-right' }));
        expect(screen.queryByRole('button', { name: 'Reload' })).toBeNull();
        expect(screen.queryByRole('status')).toBeNull();
        success.mockRestore();
    });

    it('toasts when nothing changed and offers no reload', async () => {
        const toast = await import('react-toastify');
        const success = vi.spyOn(toast.toast, 'success').mockImplementation(() => '1');
        vi.stubGlobal('fetch', answer(200, { outcome: 'no_answer', message: 'NRLAIS did not answer.' }));
        cell(LAND_ACTIONS_VARIANT, 'land-1');
        fireEvent.click(screen.getByRole('button', { name: 'Validate' }));
        await waitFor(() => expect(success).toHaveBeenCalledWith('NRLAIS did not answer.',
            expect.objectContaining({ position: 'top-right' })));
        expect(screen.queryByRole('button', { name: 'Reload' })).toBeNull();
        success.mockRestore();
    });

    it("toasts the registry's reason when it refuses", async () => {
        const toast = await import('react-toastify');
        const error = vi.spyOn(toast.toast, 'error').mockImplementation(() => '1');
        vi.stubGlobal('fetch', answer(400, { statusText: 'Only a saved land with a Land ID can be validated.' }));
        cell(LAND_ACTIONS_VARIANT, 'land-1');
        fireEvent.click(screen.getByRole('button', { name: 'Validate' }));
        await waitFor(() => expect(error).toHaveBeenCalledWith(
            'Only a saved land with a Land ID can be validated.',
            expect.objectContaining({ position: 'top-right' })));
        error.mockRestore();
    });
});
