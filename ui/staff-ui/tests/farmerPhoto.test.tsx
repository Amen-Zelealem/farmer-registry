// G2R-594: a photo picked on the farmer intake form was shown and the section
// "saved", but nothing was uploaded and the record never named a document.
//
// The widget package sends a header-section photo as a "_profile" section file
// and strips it from the records; the staff UI's intake save uploads only
// "_direct_file" entries. So the section is rendered here as the intake form
// renders it (metadata from 10_sections.sql, the package's SectionRenderer and
// its Next button), and what it would send is read with the staff UI's own
// intake helpers. The document store is a stubbed fetch. Synthetic values only.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { createElement } from 'react';
import { Provider } from 'react-redux';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import {
    SectionRenderer,
    WidgetProvider,
    createWidgetStore,
    setValues,
    type SectionChanges,
    type WidgetStore,
} from '@openg2p/registry-widgets';
import { extractFilesFromSection, intakeNormalisedRecords } from '../.app/src/features/register/utils';
import '../overrides/src/oan/widgets/register';

const SQL = path.join(
    __dirname,
    '../../../farmer-extension/src/openg2p_registry_farmer_extension/meta_data/site-configuration/10_sections.sql',
);
const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const SAVED_URL = 'https://documents.invalid/synthetic-saved.jpg';

/** The intake photo section exactly as the section metadata stores it. */
function photoSection(): any {
    const sql = readFileSync(SQL, 'utf8');
    const from = sql.indexOf('\'{"section-id": "farmer_photo"') + 1;
    const to = sql.indexOf("}'::jsonb", from) + 1;
    return JSON.parse(sql.slice(from, to));
}

const translate = (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key;

const json = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const stored = (id = 'synthetic-doc-1') => json([{ document_id: id, source_filename: 'face.jpg' }]);

let upload: ReturnType<typeof vi.fn>;

beforeEach(() => {
    upload = vi.fn(async () => stored());
    vi.stubGlobal('fetch', upload);
    vi.stubGlobal('createImageBitmap', async () => ({ width: 800, height: 1000, close() {} }));
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({ drawImage() {} } as never);
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((done) =>
        done(new Blob(['synthetic-jpeg'], { type: 'image/jpeg' })),
    );
    document.cookie = 'X-CSRF-Token=synthetic-token';
});

afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
});

function mount(saved: Record<string, unknown> = {}, store: WidgetStore = createWidgetStore(), isDraft = true) {
    const schemaData = { [FARMER]: saved };
    if (!(store.getState().widget.values as any)[FARMER]) store.dispatch(setValues(schemaData as never));
    const changes: SectionChanges[] = [];
    const view = render(
        createElement(
            Provider as never,
            { store },
            createElement(
                WidgetProvider as never,
                { store, t: translate, schemaData },
                createElement(SectionRenderer as never, {
                    section: photoSection(),
                    mode: 'IntakeForm',
                    isDraft,
                    isAccessible: true,
                    sectionIndex: 0,
                    expandedSectionIndex: 0,
                    sectionRegisterId: FARMER,
                    schemaData,
                    onSectionSave: (change: SectionChanges) => {
                        changes.push(change);
                    },
                }),
            ),
        ),
    );
    return { store, changes, view };
}

const record = (store: WidgetStore) => (store.getState().widget.values as any)[FARMER] ?? {};
const preview = () => screen.queryByRole('img', { name: 'farmer_photo' }) as HTMLImageElement | null;
const button = (name: string) => screen.queryByRole('button', { name }) as HTMLButtonElement | null;

function pick(view: ReturnType<typeof render>, type = 'image/jpeg') {
    const input = view.container.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(['synthetic'], 'face.jpg', { type })] } });
}

async function next(view: ReturnType<typeof render>) {
    await act(async () => {
        fireEvent.click(view.container.querySelector('.intake-form-save-btn') as Element);
    });
}

/** What the staff UI's intake save sends: the section payload and the files it uploads. */
const intakeRequest = (change: SectionChanges) => ({
    payload: intakeNormalisedRecords(change.records as any[]),
    uploads: extractFilesFromSection(change.section_files, '_direct_file').filesToUpload,
});

describe('Farmer intake photo', () => {
    it('is stored on selection, and the intake save names the stored document', async () => {
        const { store, changes, view } = mount();
        pick(view);
        await waitFor(() => expect(record(store).record_image_document_id).toBe('synthetic-doc-1'));

        expect(upload).toHaveBeenCalledTimes(1);
        const [url, init] = upload.mock.calls[0];
        expect(url).toBe('/api/shared/upload-document');
        expect(init.method).toBe('POST');
        expect(init.credentials).toBe('include');
        expect(init.headers['X-CSRF-Token']).toBe('synthetic-token');
        expect((init.body as FormData).get('bucket')).toBe('documents');
        expect(((init.body as FormData).get('documents') as File).name).toBe('face.jpg');
        expect(preview()?.src).toMatch(/^data:image\/jpeg;base64,/);

        await next(view);
        expect(changes).toHaveLength(1);
        const sent = intakeRequest(changes[0]);
        expect(sent.payload[0].record_image_document_id).toBe('synthetic-doc-1');
        expect(sent.payload[0]).not.toHaveProperty('record_image_url');
        expect(changes[0].section_files ?? []).toEqual([]);
        expect(sent.uploads).toEqual([]);
    });

    // The document store refuses a name with more than one dot ("multiple extensions").
    it('is uploaded under a name with a single dot', async () => {
        const { view } = mount();
        const input = view.container.querySelector('input[type="file"]') as HTMLInputElement;
        const name = 'WhatsApp Image 2026-12-13 at 10.25.33.jpeg';
        fireEvent.change(input, { target: { files: [new File(['synthetic'], name, { type: 'image/jpeg' })] } });
        await waitFor(() => expect(upload).toHaveBeenCalled());
        const sent = (upload.mock.calls[0][1].body as FormData).get('documents') as File;
        expect(sent.name.split('.')).toHaveLength(2);
    });

    it('is not shown or saved before storage confirms it, and Next waits', async () => {
        let confirm!: (response: Response) => void;
        upload.mockImplementation(() => new Promise<Response>((resolve) => (confirm = resolve)));
        const { store, changes, view } = mount();
        pick(view);
        await waitFor(() => expect(upload).toHaveBeenCalled());

        expect(screen.getByRole('status').textContent).toBe('Saving the photo…');
        expect(preview()).toBeNull();
        expect(record(store).record_image_document_id).toBeUndefined();
        await next(view);
        expect(changes).toHaveLength(0);

        await act(async () => confirm(stored()));
        await waitFor(() => expect(record(store).record_image_document_id).toBe('synthetic-doc-1'));
        expect(screen.queryByRole('status')).toBeNull();
        await next(view);
        expect(changes).toHaveLength(1);
    });

    it('keeps what was typed elsewhere while the upload ran', async () => {
        let confirm!: (response: Response) => void;
        upload.mockImplementation(() => new Promise<Response>((resolve) => (confirm = resolve)));
        const { store, view } = mount();
        pick(view);
        await waitFor(() => expect(upload).toHaveBeenCalled());
        act(() => {
            store.dispatch(setValues({ [FARMER]: { first_name: 'Synthetic' } } as never));
        });
        await act(async () => confirm(stored()));
        await waitFor(() => expect(record(store).record_image_document_id).toBe('synthetic-doc-1'));
        expect(record(store).first_name).toBe('Synthetic');
    });

    it.each<[string, () => Promise<Response>]>([
        ['no network', async () => Promise.reject(new TypeError('synthetic network failure'))],
        ['a server error', async () => json({ statusText: 'synthetic' }, 500)],
        ['an expired session', async () => json({ statusText: 'synthetic' }, 401)],
        ['an error status with a document list', async () => json([{ document_id: 'x' }], 502)],
        ['a body that is not JSON', async () => new Response('<html>', { status: 200 })],
        ['an empty-response notice', async () => json({ statusText: 'Empty response from backend', code: 200 })],
        ['no documents', async () => json([])],
        ['a document without an id', async () => json([{ source_filename: 'face.jpg' }])],
        ['an empty id', async () => json([{ document_id: '' }])],
        ['an id that is not text', async () => json([{ document_id: 5 }])],
        ['null', async () => json(null)],
    ])('reports %s as not saved', async (_case, answer) => {
        upload.mockImplementation(answer);
        const { store, changes, view } = mount();
        pick(view);

        expect((await screen.findByRole('alert')).textContent).toBe('The photo was not saved. Try again.');
        expect(preview()).toBeNull();
        expect(record(store).record_image_document_id).toBeUndefined();
        expect(button('Try again')).not.toBeNull();
        await next(view);
        expect(JSON.stringify(changes)).not.toContain('document_id":"');
    });

    it('saves the same photo on Try again', async () => {
        upload.mockResolvedValueOnce(json({ statusText: 'synthetic' }, 500));
        const { store, view } = mount();
        pick(view);
        await screen.findByRole('alert');

        fireEvent.click(button('Try again')!);
        await waitFor(() => expect(record(store).record_image_document_id).toBe('synthetic-doc-1'));
        expect(upload).toHaveBeenCalledTimes(2);
        expect(screen.queryByRole('alert')).toBeNull();
        expect(button('Try again')).toBeNull();
        expect(preview()?.src).toMatch(/^data:image\/jpeg;base64,/);
    });

    it('keeps the saved photo when its replacement fails', async () => {
        upload.mockResolvedValue(json([]));
        const { store, view } = mount({ record_image_document_id: 'synthetic-old', record_image_url: SAVED_URL });
        pick(view);
        await screen.findByRole('alert');
        expect(record(store).record_image_document_id).toBe('synthetic-old');
        expect(preview()?.src).toBe(SAVED_URL);
    });

    it('shows the saved photo on reopening, and uploads nothing', async () => {
        const { changes, view } = mount({ record_image_document_id: 'synthetic-old', record_image_url: SAVED_URL });
        expect(preview()?.src).toBe(SAVED_URL);
        await next(view);
        expect(upload).not.toHaveBeenCalled();
        expect(changes).toHaveLength(0);
    });

    it('shows the stored photo on a submitted request, with nothing to change it', () => {
        mount({ record_image_document_id: 'synthetic-old', record_image_url: SAVED_URL }, createWidgetStore(), false);
        expect(preview()?.src).toBe(SAVED_URL);
        expect(button('Replace photo')).toBeNull();
        expect(button('Remove')).toBeNull();
    });

    it('still shows the new photo when the section is opened again', async () => {
        const first = mount();
        pick(first.view);
        await waitFor(() => expect(record(first.store).record_image_document_id).toBe('synthetic-doc-1'));
        first.view.unmount();

        mount({}, first.store);
        expect(preview()?.src).toMatch(/^data:image\/jpeg;base64,/);
    });

    it('removes the saved photo, and the save says so', async () => {
        const { store, changes, view } = mount({
            record_image_document_id: 'synthetic-old',
            record_image_url: SAVED_URL,
        });
        fireEvent.click(button('Remove')!);
        expect(preview()).toBeNull();
        expect(record(store).record_image_document_id).toBeNull();
        await next(view);
        expect(intakeRequest(changes[0]).payload[0].record_image_document_id).toBeNull();
    });

    it('uploads nothing for a file that is not a photo', async () => {
        const { view } = mount();
        pick(view, 'application/pdf');
        expect((await screen.findByRole('alert')).textContent).toBe('Use a JPEG, PNG or WebP image.');
        expect(upload).not.toHaveBeenCalled();
    });
});
