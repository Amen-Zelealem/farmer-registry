// The Lands table's certificate Preview.
//
// The widget is found the way the staff UI finds it: the section metadata
// (g2p_register_sections.sql) names a parent-lookup variant, and the widget
// registry (register.ts) routes it. The staff UI's routes are stubbed with fetch.
// Synthetic values only.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { WidgetProvider, createWidgetStore, widgetRegistry } from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';
import { DOCUMENTS_URL, LAND_CERTIFICATE_VARIANT, PREVIEW_URL } from '../overrides/src/oan/widgets/LandCertificateWidget';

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
        expect(SQL).toContain(`"widget-variant": "${LAND_CERTIFICATE_VARIANT}"`);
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

    it("can be uploaded in the row's dialog of a widget library that passes no row setter", () => {
        cell(LAND_CERTIFICATE_VARIANT, null, { 'widget-id': 'lands_table-dlg-1-certificate_storage_id' });
        expect(screen.queryByText('–')).toBeNull();
        expect(document.querySelector('input[type="file"]')).toBeTruthy();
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
