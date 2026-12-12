// The Lands table's Actions column (Validate) and the certificate's Preview.
//
// The widgets are found the way the staff UI finds them: the section metadata
// (66_land_actions.sql) names a parent-lookup variant, and the widget registry
// (register.ts) routes it. The staff UI's routes are stubbed with fetch.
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
import { DOCUMENTS_URL, LAND_CERTIFICATE_VARIANT } from '../overrides/src/oan/widgets/LandCertificateWidget';

const SQL = readFileSync(path.join(__dirname,
    '../../../farmer-extension/src/openg2p_registry_farmer_extension/meta_data/site-configuration/66_land_actions.sql'), 'utf8');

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
    it('names the variants the registry routes', () => {
        expect(SQL).toContain(`"widget-variant": "${LAND_ACTIONS_VARIANT}"`);
        expect(SQL).toContain(`"widget-variant": "${LAND_CERTIFICATE_VARIANT}"`);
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

    it('asks the staff UI route for that land and shows the answer', async () => {
        fetchMock = answer(200, { outcome: 'sent_for_approval', nrlais_status: 'valid',
            message: 'Sent for approval.' });
        vi.stubGlobal('fetch', fetchMock);
        cell(LAND_ACTIONS_VARIANT, 'land-1');
        fireEvent.click(screen.getByRole('button', { name: 'Validate' }));
        await screen.findByRole('status');
        const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
        expect(url).toBe(VALIDATE_URL);
        expect(init.method).toBe('POST');
        expect(JSON.parse(String(init.body))).toEqual({ land_internal_record_id: 'land-1' });
        expect(screen.getByRole('status').textContent).toBe(
            'Valid in NRLAIS. Sent for approval.');
        expect(screen.getByRole('button', { name: 'Reload' })).toBeTruthy();
    });

    it('offers no reload when nothing changed', async () => {
        vi.stubGlobal('fetch', answer(200, { outcome: 'no_answer', message: 'NRLAIS did not answer.' }));
        cell(LAND_ACTIONS_VARIANT, 'land-1');
        fireEvent.click(screen.getByRole('button', { name: 'Validate' }));
        expect((await screen.findByRole('status')).textContent).toBe('NRLAIS did not answer.');
        expect(screen.queryByRole('button', { name: 'Reload' })).toBeNull();
    });

    it("shows the registry's reason when it refuses", async () => {
        vi.stubGlobal('fetch', answer(400, { statusText: 'Only a saved land with a Land ID can be validated.' }));
        cell(LAND_ACTIONS_VARIANT, 'land-1');
        fireEvent.click(screen.getByRole('button', { name: 'Validate' }));
        expect((await screen.findByRole('alert')).textContent).toBe('Only a saved land with a Land ID can be validated.');
    });
});

describe('certificate Preview', () => {
    it('reads Attached in the table and opens the stored document', async () => {
        vi.stubGlobal('fetch', answer(200, [{ document_id: 'doc-1', presigned_url: 'https://files.test/doc-1',
            source_filename: 'certificate.pdf' }]));
        cell(LAND_CERTIFICATE_VARIANT, 'doc-1');
        expect(screen.getByText('Attached')).toBeTruthy();
        fireEvent.click(screen.getByRole('button', { name: 'Preview' }));
        const frame = await waitFor(() => {
            const found = document.querySelector('iframe');
            if (!found) throw new Error('no preview yet');
            return found;
        });
        expect(frame.getAttribute('src')).toBe('https://files.test/doc-1');
        const [url, init] = (globalThis.fetch as any).mock.calls[0];
        expect(url).toBe(DOCUMENTS_URL);
        expect(JSON.parse(String(init.body))).toEqual({ document_ids: ['doc-1'] });
        expect(screen.getByRole('link', { name: 'Open in a new tab' }).getAttribute('href')).toBe('https://files.test/doc-1');
    });

    it('shows an image as an image', async () => {
        vi.stubGlobal('fetch', answer(200, [{ presigned_url: 'https://files.test/c.jpg', source_filename: 'c.jpg' }]));
        cell(LAND_CERTIFICATE_VARIANT, 'doc-2');
        fireEvent.click(screen.getByRole('button', { name: 'Preview' }));
        expect((await screen.findByRole('img')).getAttribute('src')).toBe('https://files.test/c.jpg');
    });

    it('says so when the document cannot be opened', async () => {
        vi.stubGlobal('fetch', answer(500, {}));
        cell(LAND_CERTIFICATE_VARIANT, 'doc-3');
        fireEvent.click(screen.getByRole('button', { name: 'Preview' }));
        expect((await screen.findByRole('alert')).textContent).toBe('The certificate could not be opened. Try again later.');
    });

    it('is a dash without a file', () => {
        cell(LAND_CERTIFICATE_VARIANT, null);
        expect(screen.getByText('–')).toBeTruthy();
        expect(screen.queryByRole('button', { name: 'Preview' })).toBeNull();
    });

    it("keeps the file cell's buttons in the row's dialog, and previews a file not uploaded yet", async () => {
        const created = vi.fn(() => 'blob:certificate');
        vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() }));
        const file = { __type: 'File', name: 'scan.png', type: 'image/png', size: 3, lastModified: 1, data: btoa('png') };
        cell(LAND_CERTIFICATE_VARIANT, file, { 'widget-set-row-value': vi.fn(), 'widget-row-values': {} });
        expect(screen.getByRole('button', { name: 'Replace' })).toBeTruthy();
        expect(screen.getByRole('button', { name: 'Remove' })).toBeTruthy();
        fireEvent.click(screen.getByRole('button', { name: 'Preview' }));
        expect((await screen.findByRole('img')).getAttribute('src')).toBe('blob:certificate');
        expect(globalThis.fetch).not.toHaveBeenCalled();
    });
});
