'use client';

import { useCallback, useState } from 'react';
import { useSelector } from 'react-redux';
import { toast } from 'react-toastify';
import { useWidgetContext, type WidgetRootState } from '@openg2p/registry-widgets';
import { withCsrfHeaders } from '@/shared/utils/csrf';

type Props = { config: Record<string, any>; value?: unknown };

export const LAND_ACTIONS_VARIANT = 'oan-land-actions';
export const VALIDATE_URL = '/api/oan/land-validate';

type Answer = { outcome: string; nrlais_status?: string | null; message?: string };
type State = { kind: 'idle' } | { kind: 'busy' } | { kind: 'done' } | { kind: 'error' };

const LABELS: Record<string, string> = {
    land_validate: 'Validate',
    land_validating: 'Checking NRLAIS…',
    land_validate_save_first: 'Save the land first',
    land_validate_failed: 'The land could not be validated. Try again later.',
    land_validate_valid: 'Valid in NRLAIS.',
    land_validate_invalid: 'Not found in NRLAIS.',
};

/** Whether the row with this id was added on the screen, in any table of the form's values. */
export function isAddedRow(values: Record<string, any> | undefined, id: string): boolean {
    return Object.values(values ?? {}).some((value) => {
        const rows = Array.isArray(value) ? value : value?.records;
        return Array.isArray(rows) && rows.some((row) => row?.internal_record_id === id && row.edit_action === 'ADD');
    });
}

/**
 * The Lands table's Actions column: Validate looks the land up in NRLAIS again
 * (the staff API's /oan/lands/validate). The cell's value is the land's
 * internal_record_id. A row added on the screen has one too (intake/ownRows.ts)
 * but the server may not know it, so it cannot be validated until the form is reopened.
 *
 * Section metadata (a table column): widget "parent-lookup",
 * "widget-variant": "oan-land-actions", "column-key": "internal_record_id".
 */
export function LandActionsWidget({ value }: Props) {
    const { t } = useWidgetContext();
    const [state, setState] = useState<State>({ kind: 'idle' });
    const id = typeof value === 'string' ? value.trim() : '';
    const added = useSelector((state: WidgetRootState) => !!id && isAddedRow(state.widget.values, id));
    const land = added ? '' : id;

    const label = useCallback(
        (key: string) => {
            const fallback = LABELS[key] ?? key;
            const text = t ? t(key, { defaultValue: fallback }) : fallback;
            return !text || text === key ? fallback : text;
        },
        [t],
    );

    const validate = async () => {
        setState({ kind: 'busy' });
        try {
            const response = await fetch(VALIDATE_URL, {
                method: 'POST',
                credentials: 'include',
                headers: withCsrfHeaders('POST', { 'Content-Type': 'application/json' }),
                body: JSON.stringify({ land_internal_record_id: land }),
            });
            const body = await response.json().catch(() => null);
            if (!response.ok || !body?.outcome) {
                const message = body?.statusText || label('land_validate_failed');
                toast.error(message, { position: 'top-right', autoClose: 8000 });
                setState({ kind: 'error' });
                return;
            }
            const answer = body as Answer;
            const status = answer.nrlais_status === 'valid'
                ? label('land_validate_valid')
                : answer.nrlais_status === 'invalid' ? label('land_validate_invalid') : '';
            const message = [status, answer.message].filter(Boolean).join(' ');
            if (message) {
                const show = answer.nrlais_status === 'invalid' ? toast.warn : toast.success;
                show(message, { position: 'top-right', autoClose: 8000 });
            }
            setState({ kind: 'done' });
        } catch {
            toast.error(label('land_validate_failed'), { position: 'top-right', autoClose: 8000 });
            setState({ kind: 'error' });
        }
    };

    return (
        <span className="oan-land-actions">
            <style>{`
                .oan-land-actions { display: inline-flex; align-items: center; gap: 8px; white-space: nowrap; font-size: 13px; }
                .oan-land-actions button {
                    padding: 2px 10px; font-size: 12px; cursor: pointer; white-space: nowrap;
                    background: var(--owt-btn-secondary-bg, #fff); color: var(--owt-btn-secondary-color, #374151);
                    border: 1px solid var(--owt-color-primary-dark, #d1d5db); border-radius: var(--owt-btn-border-radius, 6px);
                }
                .oan-land-actions button:disabled { opacity: 0.5; cursor: default; }
            `}</style>
            <button type="button" disabled={!land || state.kind === 'busy'}
                    title={land ? undefined : label('land_validate_save_first')} onClick={() => void validate()}>
                {state.kind === 'busy' ? label('land_validating') : label('land_validate')}
            </button>
        </span>
    );
}
