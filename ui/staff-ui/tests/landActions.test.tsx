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
import { DOCUMENTS_URL, LAND_CERTIFICATE_VARIANT, PREVIEW_URL } from '../overrides/src/oan/widgets/LandCertificateWidget';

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

describe('certificate Preview', () => {
    it('reads Attached in the table and opens the stored document', async () => {
        const pdfBytes = new Uint8Array([0x25, 0x50, 0x44, 0x46]); // %PDF
        const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
            const url = String(input);
            if (url.includes(DOCUMENTS_URL) || url.endsWith(DOCUMENTS_URL)) {
                return new Response(JSON.stringify([{ document_id: 'doc-1', presigned_url: 'https://files.test/doc-1',
                    source_filename: 'certificate.pdf' }]), { status: 200, headers: { 'Content-Type': 'application/json' } });
            }
            if (url.includes(PREVIEW_URL)) {
                return new Response(pdfBytes, { status: 200, headers: { 'Content-Type': 'application/pdf' } });
            }
            return new Response('{}', { status: 404 });
        });
        vi.stubGlobal('fetch', fetchMock);
        vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:certificate', revokeObjectURL: vi.fn() }));
        cell(LAND_CERTIFICATE_VARIANT, 'doc-1');
        expect(screen.getByText('Attached')).toBeTruthy();
        fireEvent.click(screen.getByRole('button', { name: 'Preview' }));
        const frame = await waitFor(() => {
            const found = document.querySelector('iframe');
            if (!found) throw new Error('no preview yet');
            return found;
        });
        expect(frame.getAttribute('src')).toBe('blob:certificate');
        expect(fetchMock.mock.calls.some(([u]) => String(u).includes(DOCUMENTS_URL))).toBe(true);
        expect(fetchMock.mock.calls.some(([u]) => String(u).includes(PREVIEW_URL))).toBe(true);
        expect(screen.getByRole('link', { name: 'Open in a new tab' }).getAttribute('href')).toBe('blob:certificate');
    });

    it('shows an image as an image', async () => {
        const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
            const url = String(input);
            if (url.includes(DOCUMENTS_URL)) {
                return new Response(JSON.stringify([{ document_id: 'doc-2', presigned_url: 'https://files.test/c.jpg',
                    source_filename: 'c.jpg' }]), { status: 200, headers: { 'Content-Type': 'application/json' } });
            }
            if (url.includes(PREVIEW_URL)) {
                return new Response(new Uint8Array([1, 2, 3]), { status: 200, headers: { 'Content-Type': 'image/jpeg' } });
            }
            return new Response('{}', { status: 404 });
        });
        vi.stubGlobal('fetch', fetchMock);
        vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:image', revokeObjectURL: vi.fn() }));
        cell(LAND_CERTIFICATE_VARIANT, 'doc-2');
        fireEvent.click(screen.getByRole('button', { name: 'Preview' }));
        expect((await screen.findByRole('img')).getAttribute('src')).toBe('blob:image');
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
