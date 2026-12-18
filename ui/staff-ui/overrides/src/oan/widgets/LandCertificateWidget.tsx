'use client';

import { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { isStoredDocumentRef, useWidgetContext } from '@openg2p/registry-widgets';
import { withCsrfHeaders } from '@/shared/utils/csrf';
import { FileCellWidget } from './FileCellWidget';
import { isSerializedFile } from './files';

type Props = {
    config: Record<string, any>;
    value?: unknown;
    onChange?: (value: unknown) => void;
    onBlur?: () => void;
    isEnabled?: boolean;
};

export const LAND_CERTIFICATE_VARIANT = 'oan-land-certificate';
export const DOCUMENTS_URL = '/api/shared/get-documents';
export const PREVIEW_URL = '/api/oan/document-preview';

type Shown = { url: string; name: string; kind: 'image' | 'pdf' | 'other'; revoke?: boolean };

const LABELS: Record<string, string> = {
    land_certificate_title: 'Land certificate',
    land_certificate_preview: 'Preview',
    land_certificate_attached: 'Attached',
    land_certificate_close: 'Close',
    land_certificate_open: 'Open in a new tab',
    land_certificate_loading: 'Loading…',
    land_certificate_unavailable: 'The certificate could not be opened. Try again later.',
    land_certificate_no_preview: 'This file type has no preview.',
};

const kindOf = (name: string, type: string): Shown['kind'] => {
    const lower = `${type} ${name}`.toLowerCase();
    if (lower.includes('pdf')) return 'pdf';
    if (/image\/|\.(png|jpe?g|gif|webp)\b/.test(lower)) return 'image';
    return 'other';
};

const documentIdOf = (value: unknown): string =>
    typeof value === 'string' ? value : isStoredDocumentRef(value) ? String(value.document_id ?? '') : '';

const previewHref = (documentId: string) =>
    `${PREVIEW_URL}?document_id=${encodeURIComponent(documentId)}`;

async function blobPreview(documentId: string, name: string, typeHint: string): Promise<Shown | null> {
    const response = await fetch(previewHref(documentId), { credentials: 'include' });
    if (!response.ok) return null;
    const type = response.headers.get('content-type') || typeHint || 'application/octet-stream';
    const url = URL.createObjectURL(await response.blob());
    return { url, name, kind: kindOf(name, type), revoke: true };
}

export async function certificateUrl(value: unknown): Promise<Shown | null> {
    if (isSerializedFile(value)) {
        const bytes = Uint8Array.from(atob(value.data), (c) => c.charCodeAt(0));
        const url = URL.createObjectURL(new Blob([bytes], { type: value.type || 'application/octet-stream' }));
        return { url, name: value.name, kind: kindOf(value.name, value.type), revoke: true };
    }
    if (isStoredDocumentRef(value) && value.document_id) {
        const name = value.source_filename || value.label || '';
        return blobPreview(String(value.document_id), name, '');
    }
    const id = documentIdOf(value);
    if (!id) return null;
    const response = await fetch(DOCUMENTS_URL, {
        method: 'POST',
        credentials: 'include',
        headers: withCsrfHeaders('POST', { 'Content-Type': 'application/json' }),
        body: JSON.stringify({ document_ids: [id] }),
    });
    const documents = response.ok ? await response.json() : null;
    const document = Array.isArray(documents) ? documents[0] : null;
    if (!document?.presigned_url && !document?.document_id) return null;
    const name = document.source_filename || document.label || '';
    const type = document.content_type || document.mime_type || '';
    return blobPreview(String(document.document_id || id), name, type);
}

/**
 * The land certificate cell. In the table it reads "Attached" with Preview,
 * like the parcel shape's View map; in the row's dialog it is the file cell
 * (upload, replace, remove) with Preview beside it.
 *
 * Section metadata (a table column): widget "parent-lookup",
 * "widget-variant": "oan-land-certificate"; file limits as for "oan-file-cell".
 */
export function LandCertificateWidget(props: Props) {
    const { config, value } = props;
    const { t } = useWidgetContext();
    const [open, setOpen] = useState(false);
    // In the row's dialog: newer widget libraries pass the row setter; the one the staff UI image is built
    // with (1.1.9-dev.17) does not, and names a dialog field "<table>-dlg-<session>-<column>".
    const inDialog = typeof config['widget-set-row-value'] === 'function'
        || String(config['widget-id'] ?? '').includes('-dlg-');
    const hasFile = isSerializedFile(value) || documentIdOf(value) !== '' || isStoredDocumentRef(value);

    const label = useCallback(
        (key: string) => {
            const fallback = LABELS[key] ?? key;
            const text = t ? t(key, { defaultValue: fallback }) : fallback;
            return !text || text === key ? fallback : text;
        },
        [t],
    );

    const preview = hasFile ? (
        <button type="button" className="oan-certificate-preview" onClick={() => setOpen(true)}>
            {label('land_certificate_preview')}
        </button>
    ) : null;
    const dialog = open && typeof document !== 'undefined'
        ? createPortal(<CertificateDialog value={value} label={label} onClose={() => setOpen(false)} />, document.body)
        : null;

    if (inDialog) {
        return (
            <>
                <FileCellWidget {...props} extra={preview} />
                {dialog}
            </>
        );
    }
    if (!hasFile) return <span>–</span>;
    return (
        <span className="oan-certificate">
            <style>{`
                .oan-certificate { display: inline-flex; align-items: center; gap: 8px; white-space: nowrap; font-size: 13px; }
                .oan-certificate button {
                    padding: 2px 10px; font-size: 12px; cursor: pointer; white-space: nowrap;
                    background: var(--owt-btn-secondary-bg, #fff); color: var(--owt-btn-secondary-color, #374151);
                    border: 1px solid var(--owt-color-primary-dark, #d1d5db); border-radius: var(--owt-btn-border-radius, 6px);
                }
            `}</style>
            <span>{label('land_certificate_attached')}</span>
            {preview}
            {dialog}
        </span>
    );
}

function CertificateDialog({ value, label, onClose }:
    { value: unknown; label: (key: string) => string; onClose: () => void }) {
    const [shown, setShown] = useState<Shown | null | 'loading' | 'failed'>('loading');

    useEffect(() => {
        let alive = true;
        let made: Shown | null = null;
        certificateUrl(value)
            .then((result) => {
                made = result;
                if (alive) setShown(result ?? 'failed');
                else if (result?.revoke) URL.revokeObjectURL(result.url);
            })
            .catch(() => alive && setShown('failed'));
        return () => {
            alive = false;
            if (made?.revoke) URL.revokeObjectURL(made.url);
        };
    }, [value]);

    useEffect(() => {
        const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose();
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [onClose]);

    const file = typeof shown === 'object' && shown ? shown : null;
    return (
        <div className="oan-certificate-backdrop" role="dialog" aria-modal="true"
             aria-label={label('land_certificate_title')} onClick={onClose}>
            <style>{`
                .oan-certificate-backdrop {
                    position: fixed; inset: 0; z-index: 1000; display: flex; align-items: center; justify-content: center;
                    background: rgba(17, 24, 39, 0.45);
                }
                .oan-certificate-dialog {
                    background: var(--owt-color-surface, #fff); border-radius: 12px; padding: 14px;
                    box-shadow: 0 10px 30px rgba(0,0,0,.25); width: min(900px, 95vw); max-height: 92vh;
                    display: flex; flex-direction: column;
                }
                .oan-certificate-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; gap: 16px; }
                .oan-certificate-head h3 { font-size: 15px; font-weight: 600; margin: 0; color: var(--owt-color-text, #111827);
                    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
                .oan-certificate-head div { display: flex; gap: 8px; align-items: center; }
                .oan-certificate-dialog button, .oan-certificate-dialog a {
                    height: 30px; padding: 0 10px; font-size: 13px; cursor: pointer; display: inline-flex; align-items: center;
                    border-radius: var(--owt-btn-border-radius, 6px); background: var(--owt-btn-secondary-bg, #fff);
                    color: var(--owt-btn-secondary-color, #374151); border: 1px solid var(--owt-btn-secondary-border, #d1d5db);
                    text-decoration: none; white-space: nowrap;
                }
                .oan-certificate-body {
                    flex: 1 1 auto; min-height: 240px; display: flex; align-items: center; justify-content: center;
                    border: 1px solid var(--owt-color-border, #d1d5db); border-radius: 10px; overflow: auto; background: #f3f4f6;
                }
                .oan-certificate-body img { max-width: 100%; max-height: 78vh; object-fit: contain; }
                .oan-certificate-body iframe { width: 100%; height: 78vh; border: 0; background: #fff; }
                .oan-certificate-body p { font-size: 13px; color: var(--owt-color-text, #374151); padding: 24px; }
            `}</style>
            <div className="oan-certificate-dialog" onClick={(event) => event.stopPropagation()}>
                <div className="oan-certificate-head">
                    <h3>{file?.name || label('land_certificate_title')}</h3>
                    <div>
                        {file && (
                            <a href={file.url} target="_blank" rel="noopener noreferrer">{label('land_certificate_open')}</a>
                        )}
                        <button type="button" onClick={onClose}>{label('land_certificate_close')}</button>
                    </div>
                </div>
                <div className="oan-certificate-body">
                    {shown === 'loading' && <p>{label('land_certificate_loading')}</p>}
                    {shown === 'failed' && <p role="alert">{label('land_certificate_unavailable')}</p>}
                    {file?.kind === 'image' && <img src={file.url} alt={file.name} />}
                    {file?.kind === 'pdf' && <iframe src={file.url} title={file.name || label('land_certificate_title')} />}
                    {file?.kind === 'other' && <p>{label('land_certificate_no_preview')}</p>}
                </div>
            </div>
        </div>
    );
}
