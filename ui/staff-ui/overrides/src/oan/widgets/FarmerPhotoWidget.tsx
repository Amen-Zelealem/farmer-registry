'use client';

import { useCallback, useEffect, useId, useRef, useState, type DragEvent } from 'react';
import { useDispatch, useSelector, useStore } from 'react-redux';
import {
    getValueByPath,
    setValueByPath,
    setValues,
    useWidgetContext,
    type WidgetRootState,
} from '@openg2p/registry-widgets';
import { withCsrfHeaders } from '@/shared/utils/csrf';

export const FARMER_PHOTO_VARIANT = 'oan-farmer-photo';

type Config = Record<string, any>;

const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const DEFAULTS = { maxDimension: 750, maxSizeKb: 100, imageSize: 160, jpegQuality: 0.82 };
const MIN_JPEG_QUALITY = 0.5;
const JPEG_QUALITY_STEP = 0.08;
// The staff UI's own document upload route (its section saves use it too).
const UPLOAD_URL = '/api/shared/upload-document';
const UPLOAD_TIMEOUT_MS = 60000;
const NEXT_BUTTON = '.intake-form-save-btn';

const LABELS: Record<string, string> = {
    farmer_photo_upload: 'Upload photo',
    farmer_photo_replace: 'Replace photo',
    farmer_photo_remove: 'Remove',
    farmer_photo_hint: 'JPEG, PNG or WebP (center-cropped to 4:5). On a phone, take a photo or pick one from the gallery.',
    farmer_photo_none: 'No photo',
    farmer_photo_bad_type: 'Use a JPEG, PNG or WebP image.',
    farmer_photo_too_large: 'The photo is larger than {size} KB after resizing. Choose a smaller image, or take the photo again.',
    farmer_photo_unreadable: 'The image could not be read. Choose another photo, or take it again.',
    farmer_photo_uploading: 'Saving the photo…',
    farmer_photo_upload_failed: 'The photo was not saved. Try again.',
    farmer_photo_retry: 'Try again',
};

const readAsDataUrl = (blob: Blob): Promise<string> =>
    new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = () => reject(new Error(reader.error?.message ?? 'The file could not be read'));
        reader.readAsDataURL(blob);
    });

// Store the photo as a document. Only an answer naming the stored document
// counts: anything else, including a 200 without one, is a failure.
async function uploadPhoto(file: File): Promise<string> {
    const body = new FormData();
    // The document store refuses a name with more than one dot, as phone and screenshot names often have.
    body.append('documents', file, file.name.replace(/\.(?=.*\.)/g, '-'));
    body.append('bucket', 'documents');
    const response = await fetch(UPLOAD_URL, {
        method: 'POST',
        body,
        credentials: 'include',
        headers: withCsrfHeaders('POST'),
        signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS),
    });
    const documents = response.ok ? await response.json() : null;
    const id: unknown = Array.isArray(documents) ? documents[0]?.document_id : undefined;
    if (typeof id !== 'string' || !id) throw new Error('the photo was not stored');
    return id;
}

// Crop the photo to a 4:5 portrait aspect ratio and scale it down so its
// height is at most maxDimension, as JPEG (standard MOSIP/Fayda passport specs).
// If the encoded image exceeds maxSizeBytes, step JPEG quality down until it
// fits or reaches MIN_JPEG_QUALITY.
async function shrink(file: File, maxDimension: number, initialQuality: number, maxSizeBytes: number): Promise<Blob> {
    const bitmap = await createImageBitmap(file);
    try {
        const targetRatio = 4 / 5; // 0.8 portrait aspect ratio
        const currentRatio = bitmap.width / bitmap.height;

        let cropX = 0;
        let cropY = 0;
        let cropWidth = bitmap.width;
        let cropHeight = bitmap.height;

        if (currentRatio > targetRatio) {
            // Image is wider than 4:5; crop the left and right sides
            cropWidth = Math.round(bitmap.height * targetRatio);
            cropX = Math.round((bitmap.width - cropWidth) / 2);
        } else if (currentRatio < targetRatio) {
            // Image is taller than 4:5; crop the top and bottom
            cropHeight = Math.round(bitmap.width / targetRatio);
            cropY = Math.round((bitmap.height - cropHeight) / 2);
        }

        // Scale down to maxDimension (height) while preserving 4:5 ratio
        const targetHeight = Math.min(cropHeight, maxDimension);
        const targetWidth = Math.round(targetHeight * targetRatio);

        const canvas = document.createElement('canvas');
        canvas.width = targetWidth;
        canvas.height = targetHeight;
        const context = canvas.getContext('2d');
        if (!context) return file;
        context.imageSmoothingEnabled = true;
        context.imageSmoothingQuality = 'high';
        context.drawImage(bitmap, cropX, cropY, cropWidth, cropHeight, 0, 0, targetWidth, targetHeight);

        const encode = (q: number) =>
            new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', q));

        let quality = initialQuality;
        let blob = await encode(quality);
        while (blob && maxSizeBytes > 0 && blob.size > maxSizeBytes && quality > MIN_JPEG_QUALITY) {
            quality = Math.max(MIN_JPEG_QUALITY, Math.round((quality - JPEG_QUALITY_STEP) * 100) / 100);
            const next = await encode(quality);
            if (!next) break;
            blob = next;
        }
        return blob ?? file;
    } finally {
        bitmap.close();
    }
}

const jpegName = (name: string) => `${name.replace(/\.[^.]+$/, '') || 'photo'}.jpg`;

/**
 * Farmer photo for the intake form: one picker, see it, replace or remove it.
 * A phone offers its camera or its gallery for an image input, and a computer
 * a file dialog, so one picker covers both.
 *
 * The widget stores the picked photo itself. The staff UI's intake save
 * uploads only "_direct_file" section files, not the "_profile" file the
 * widget package makes of a header-section photo, so a photo left to the save
 * is never stored. On selection it is uploaded, and only once the document
 * store names it is the document id set at the widget's "image" path
 * (record_image_document_id, saved with the section) and the photo shown. The
 * "imageUrl" path holds what to show: the picked photo, or the URL a read
 * returns for a saved one. It is not saved.
 *
 * Section metadata:
 *   widget: "header-section", widget-variant: "oan-farmer-photo"
 *   widget-data-path: {image, imageUrl}
 *   widget-data-format: {imageSize, maxDimension, jpegQuality} (all optional)
 *   widget-data-validation: {maxSizeKb} (optional)
 */
export function FarmerPhotoWidget({ config }: { config: Config }) {
    const dispatch = useDispatch();
    const store = useStore<WidgetRootState>();
    const { t, schemaData } = useWidgetContext();
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const inputId = useId();
    const fileInput = useRef<HTMLInputElement>(null);
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    // A prepared photo that was not stored, kept for "Try again".
    const [unsaved, setUnsaved] = useState<File | null>(null);
    const [dragging, setDragging] = useState(false);

    const paths = (config['widget-data-path'] ?? {}) as Record<string, string>;
    const format = { ...DEFAULTS, ...(config['widget-data-format'] ?? {}) };
    const maxSizeKb = Number(config['widget-data-validation']?.maxSizeKb ?? DEFAULTS.maxSizeKb);
    const readonly = config['widget-readonly'] !== false;

    const label = useCallback(
        (key: string, params?: Record<string, unknown>) => {
            const fallback = LABELS[key] ?? key;
            const text = t ? t(key, { defaultValue: fallback, ...params }) : fallback;
            const shown = !text || text === key ? fallback : text;
            return params ? shown.replace(/\{(\w+)\}/g, (_, name) => String(params[name] ?? '')) : shown;
        },
        [t],
    );
    const title = config['widget-label'] ? label(String(config['widget-label'])) : '';

    // null is a removed photo: only a value never set falls back to the read.
    const current = paths.imageUrl ? getValueByPath(values, paths.imageUrl) : undefined;
    const value =
        current === undefined && paths.imageUrl ? getValueByPath(schemaData ?? {}, paths.imageUrl) : current;
    const preview: string | null =
        typeof value === 'string' && value
            ? value
            : value && typeof value === 'object' && typeof value.presigned_url === 'string'
              ? value.presigned_url
              : null;

    // Read the store when writing: other fields may have changed during the upload.
    const keep = useCallback(
        (documentId: string | null, shown: string | null) => {
            if (!paths.image || !paths.imageUrl) return;
            const withId = setValueByPath(store.getState().widget.values, paths.image, documentId);
            dispatch(setValues(setValueByPath(withId, paths.imageUrl, shown)));
        },
        [dispatch, paths.image, paths.imageUrl, store],
    );

    const save = useCallback(
        async (file: File) => {
            setError(null);
            setUnsaved(null);
            setBusy(true);
            try {
                const shown = await readAsDataUrl(file);
                keep(await uploadPhoto(file), shown);
            } catch {
                setUnsaved(file);
                setError(label('farmer_photo_upload_failed'));
            } finally {
                setBusy(false);
            }
        },
        [keep, label],
    );

    // A section saved while the photo is on its way would be saved without it.
    useEffect(() => {
        if (!busy) return;
        const hold = (event: Event) => {
            if (!(event.target as Element | null)?.closest?.(NEXT_BUTTON)) return;
            event.preventDefault();
            event.stopPropagation();
        };
        document.addEventListener('click', hold, true);
        return () => document.removeEventListener('click', hold, true);
    }, [busy]);

    const accept = useCallback(
        async (file: File | undefined) => {
            if (!file) return;
            setError(null);
            setUnsaved(null);
            if (!ACCEPTED_TYPES.includes(file.type)) {
                setError(label('farmer_photo_bad_type'));
                return;
            }
            setBusy(true);
            try {
                const blob = await shrink(
                    file,
                    Number(format.maxDimension),
                    Number(format.jpegQuality),
                    maxSizeKb * 1024,
                );
                if (blob.size > maxSizeKb * 1024) {
                    setError(label('farmer_photo_too_large', { size: maxSizeKb }));
                    return;
                }
                const resized = blob !== file;
                await save(
                    new File([blob], resized ? jpegName(file.name) : file.name, {
                        type: resized ? 'image/jpeg' : file.type,
                        lastModified: file.lastModified || Date.now(),
                    }),
                );
            } catch {
                // save() reports its own failures; this is the image itself.
                setError(label('farmer_photo_unreadable'));
            } finally {
                setBusy(false);
            }
        },
        [format.jpegQuality, format.maxDimension, label, maxSizeKb, save],
    );

    const onDrop = (event: DragEvent<HTMLDivElement>) => {
        event.preventDefault();
        setDragging(false);
        if (!readonly) void accept(event.dataTransfer.files?.[0]);
    };

    const size = Number(format.imageSize);
    const disabled = readonly || busy;

    return (
        <div className="oan-photo">
            <style>{`
                .oan-photo { display: flex; gap: 16px; align-items: center; flex-wrap: wrap; }
                .oan-photo-frame {
                    width: ${size}px; height: ${Math.round(size * 1.25)}px; border-radius: 12px; overflow: hidden;
                    display: flex; align-items: center; justify-content: center; flex-shrink: 0;
                    background: var(--owt-color-bg-alt, #f5f5f5);
                    border: 2px dashed var(--owt-color-border, #d1d5db);
                    color: var(--owt-color-text-muted, #6b7280); font-size: 13px; text-align: center;
                }
                .oan-photo-frame.has-photo { border-style: solid; }
                .oan-photo-frame.dragging { border-color: var(--owt-color-primary, #ed7c22); }
                .oan-photo-frame img { width: 100%; height: 100%; object-fit: cover; }
                .oan-photo-side { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
                .oan-photo-title { font-weight: 600; color: var(--owt-color-text, #111827); }
                .oan-photo-actions { display: flex; gap: 8px; flex-wrap: wrap; }
                .oan-photo-actions button {
                    height: 30px; padding: 0 12px; font-size: 14px; cursor: pointer;
                    border-radius: var(--owt-btn-border-radius, 6px);
                    background: var(--owt-btn-secondary-bg, #fff);
                    color: var(--owt-btn-secondary-color, #374151);
                    border: 1px solid var(--owt-btn-secondary-border, #d1d5db);
                }
                .oan-photo-actions button.primary {
                    background: var(--owt-btn-primary-bg, #ed7c22);
                    color: var(--owt-btn-primary-color, #fff);
                    border-color: var(--owt-btn-primary-border, #ed7c22);
                }
                .oan-photo-actions button:disabled { opacity: 0.5; cursor: default; }
                .oan-photo-hint { font-size: 12px; color: var(--owt-widget-helptext-color, #6b7280); }
                .oan-photo-error { font-size: 12px; color: var(--owt-widget-error-color, #dc2626); }
            `}</style>
            <div
                className={`oan-photo-frame${preview ? ' has-photo' : ''}${dragging ? ' dragging' : ''}`}
                onDragOver={(event) => {
                    if (readonly) return;
                    event.preventDefault();
                    setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={onDrop}
            >
                {preview ? <img src={preview} alt={title || 'Farmer photo'} /> : <span>{label('farmer_photo_none')}</span>}
            </div>
            <div className="oan-photo-side">
                {title && <span className="oan-photo-title">{title}</span>}
                {!readonly && (
                    <>
                        <div className="oan-photo-actions">
                            <button type="button" className="primary" disabled={disabled} onClick={() => fileInput.current?.click()}>
                                {label(preview ? 'farmer_photo_replace' : 'farmer_photo_upload')}
                            </button>
                            {preview && (
                                <button
                                    type="button"
                                    disabled={disabled}
                                    onClick={() => {
                                        setError(null);
                                        setUnsaved(null);
                                        keep(null, null);
                                    }}
                                >
                                    {label('farmer_photo_remove')}
                                </button>
                            )}
                            {unsaved && (
                                <button type="button" disabled={disabled} onClick={() => void save(unsaved)}>
                                    {label('farmer_photo_retry')}
                                </button>
                            )}
                        </div>
                        {busy && (
                            <span className="oan-photo-hint" role="status">
                                {label('farmer_photo_uploading')}
                            </span>
                        )}
                        <span className="oan-photo-hint">{label('farmer_photo_hint')}</span>
                        {error && (
                            <span className="oan-photo-error" role="alert">
                                {error}
                            </span>
                        )}
                        <input
                            ref={fileInput}
                            id={`${inputId}-file`}
                            type="file"
                            accept={ACCEPTED_TYPES.join(',')}
                            hidden
                            onChange={(event) => {
                                void accept(event.target.files?.[0]);
                                event.target.value = '';
                            }}
                        />
                    </>
                )}
            </div>
        </div>
    );
}
