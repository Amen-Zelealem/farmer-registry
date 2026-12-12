'use client';

import { useCallback, useState } from 'react';
import { useWidgetContext } from '@openg2p/registry-widgets';
import { withCsrfHeaders } from '@/shared/utils/csrf';

type Props = { config: Record<string, any>; value?: unknown };

export const LAND_ACTIONS_VARIANT = 'oan-land-actions';
export const VALIDATE_URL = '/api/oan/land-validate';

type Answer = { outcome: string; nrlais_status?: string | null; message?: string };
type State = { kind: 'idle' } | { kind: 'busy' } | { kind: 'done'; answer: Answer } | { kind: 'error'; message: string };

const LABELS: Record<string, string> = {
    land_validate: 'Validate',
    land_validating: 'Checking NRLAIS…',
    land_validate_save_first: 'Save the land first',
    land_validate_reload: 'Reload',
    land_validate_failed: 'The land could not be validated. Try again later.',
    land_validate_valid: 'Valid in NRLAIS.',
    land_validate_invalid: 'Not found in NRLAIS.',
};

/**
 * The Lands table's Actions column: Validate looks the land up in NRLAIS again
 * (the staff API's /oan/lands/validate). The cell's value is the land's
 * internal_record_id, so a row not saved yet has none and cannot be validated.
 *
 * Section metadata (a table column): widget "parent-lookup",
 * "widget-variant": "oan-land-actions", "column-key": "internal_record_id".
 */
export function LandActionsWidget({ value }: Props) {
    const { t } = useWidgetContext();
    const [state, setState] = useState<State>({ kind: 'idle' });
    const land = typeof value === 'string' ? value.trim() : '';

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
                setState({ kind: 'error', message: body?.statusText || label('land_validate_failed') });
                return;
            }
            setState({ kind: 'done', answer: body as Answer });
        } catch {
            setState({ kind: 'error', message: label('land_validate_failed') });
        }
    };

    const answer = state.kind === 'done' ? state.answer : null;
    const changed = answer && answer.outcome !== 'no_answer';
    const status = answer?.nrlais_status === 'valid'
        ? label('land_validate_valid')
        : answer?.nrlais_status === 'invalid' ? label('land_validate_invalid') : '';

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
                .oan-land-actions-error { color: var(--owt-widget-error-color, #dc2626); white-space: normal; }
            `}</style>
            <button type="button" disabled={!land || state.kind === 'busy'}
                    title={land ? undefined : label('land_validate_save_first')} onClick={() => void validate()}>
                {state.kind === 'busy' ? label('land_validating') : label('land_validate')}
            </button>
            {answer && (
                <span role="status">
                    {[status, answer.message].filter(Boolean).join(' ')}
                </span>
            )}
            {changed && (
                <button type="button" onClick={() => window.location.reload()}>{label('land_validate_reload')}</button>
            )}
            {state.kind === 'error' && (
                <span className="oan-land-actions-error" role="alert">{state.message}</span>
            )}
        </span>
    );
}
