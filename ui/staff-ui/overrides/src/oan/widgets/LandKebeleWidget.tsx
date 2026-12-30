'use client';

import { type ReactNode, useCallback, useEffect, useState } from 'react';
import { useSelector } from 'react-redux';
import { getValueByPath, useWidgetContext, type WidgetRootState } from '@openg2p/registry-widgets';

type Props = {
    config: Record<string, any>;
    value?: unknown;
    onChange?: (value: unknown) => void;
    onBlur?: () => void;
    isEnabled?: boolean;
    isRequired?: boolean;
    error?: string[];
    touched?: boolean;
};

type Handler = (service: string, endpoint: string, method: string, params: Record<string, unknown>) => Promise<unknown>;
type GeoSource = { service: string; method?: string; levelsEndpoint: string; valuesEndpoint: string };
type Row = { level_id?: string; level_mnemonic?: string; parent_level_id?: string | null; level_value_id?: string;
    level_value_mnemonic?: string };

export const LAND_KEBELE_VARIANT = 'oan-land-kebele';
export const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const OTHER = '__other__';

const STYLE = (
    <style>{`
        .oan-land-kebele { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
        .oan-land-kebele select, .oan-land-kebele-input { height: 36px; padding: 0 8px; font-size: 14px; }
        .oan-land-kebele-hint { font-size: 12px; color: var(--owt-text-muted, #6b7280); }
    `}</style>
);

const LABELS: Record<string, string> = {
    land_kebele_select: 'Select kebele',
    land_kebele_other: 'Other',
    land_kebele_other_name: 'Kebele name',
    land_kebele_loading: 'Loading kebeles…',
    land_kebele_no_woreda: "Choose the farmer's woreda in Location Information to pick the kebele from the list.",
};

const rowsOf = (response: unknown): Row[] => {
    const body = response as { response_payload?: unknown; response_body?: { response_payload?: unknown } } | Row[] | null;
    if (Array.isArray(body)) return body;
    if (Array.isArray(body?.response_payload)) return body.response_payload as Row[];
    if (Array.isArray(body?.response_body?.response_payload)) return body.response_body.response_payload as Row[];
    return [];
};

/** The woreda of the farmer's location (region > zone > woreda > kebele, as the geo hierarchy widget saves it). */
export function woredaOf(raw: unknown): string | null {
    try {
        const value = typeof raw === 'string' ? (raw ? JSON.parse(raw) : null) : raw;
        const chain: Row[] = Array.isArray(value?.hierarchy) ? value.hierarchy : [];
        const woreda = chain.find((entry) => String(entry.level_mnemonic ?? '').toLowerCase() === 'woreda');
        return woreda?.level_value_id ?? null;
    } catch {
        return null;
    }
}

const reads = new Map<string, Promise<Row[]>>();
function read(request: Handler, source: GeoSource, endpoint: string, params: Record<string, unknown>): Promise<Row[]> {
    const key = JSON.stringify([source.service, endpoint, params]);
    let rows = reads.get(key);
    if (!rows) {
        rows = request(source.service, endpoint, source.method ?? 'POST', params).then(rowsOf);
        rows.catch(() => reads.delete(key));
        reads.set(key, rows);
    }
    return rows;
}

/**
 * A land's kebele, as the ODK form asks it ("Kebele Land Is In"): the kebeles of the farmer's woreda from
 * Master Data, or Other with the name typed. The kebele's name is saved, as the server keeps it
 * (derivations.py, Gen 1). Before the farmer's woreda is chosen the name is typed.
 *
 * Section metadata (a Lands column, a parent-lookup variant as the dialog table renders only those):
 *   widget-variant: "oan-land-kebele"
 *   oan-geo-source: {service, method, levelsEndpoint, valuesEndpoint} (Master Data, as the geo hierarchy widget)
 */
export function LandKebeleWidget({ config, value, onChange, onBlur, isEnabled = true, isRequired = false, error = [], touched = false }: Props) {
    const { t, schemaData, dataSourceRequestHandler } = useWidgetContext();
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const source = config['oan-geo-source'] as GeoSource | undefined;
    // The table shows the name; the row's dialog (which passes its row setter) chooses it.
    // In the row's dialog: newer widget libraries pass the row setter; the one the staff UI image is built
    // with (1.1.9-dev.17) does not, and names a dialog field "<table>-dlg-<session>-<column>".
    const inDialog = typeof config['widget-set-row-value'] === 'function'
        || String(config['widget-id'] ?? '').includes('-dlg-');
    const enabled = inDialog && isEnabled && config['widget-readonly'] !== true;
    const name = typeof value === 'string' ? value : '';
    const path = `${FARMER}.geo_code_hierarchy_json`;
    const woreda = woredaOf(getValueByPath(values, path as never) ?? getValueByPath(schemaData ?? {}, path as never));

    const [kebeles, setKebeles] = useState<string[] | null>(null);
    const [other, setOther] = useState(false);

    const label = useCallback(
        (key: string) => {
            const fallback = LABELS[key] ?? key;
            const text = t ? t(key, { defaultValue: fallback }) : fallback;
            return !text || text === key ? fallback : text;
        },
        [t],
    );

    useEffect(() => {
        if (!enabled || !woreda || !source || !dataSourceRequestHandler) return;
        let live = true;
        setKebeles(null);
        const request = dataSourceRequestHandler as Handler;
        (async () => {
            try {
                const levels = await read(request, source, source.levelsEndpoint, { current_page: 1, page_size: 100 });
                const level = levels.find((row) => String(row.level_mnemonic ?? '').toLowerCase() === 'kebele');
                const rows = level?.level_id
                    ? await read(request, source, source.valuesEndpoint,
                        { current_page: 1, page_size: 500, level_id: level.level_id, parent_level_value_id: woreda })
                    : [];
                const names = [...new Set(rows.map((row) => String(row.level_value_mnemonic ?? '').trim()).filter(Boolean))];
                if (live) setKebeles(names.sort((a, b) => a.localeCompare(b)));
            } catch {
                if (live) setKebeles([]);
            }
        })();
        return () => {
            live = false;
        };
    }, [enabled, woreda, source, dataSourceRequestHandler]);

    // A saved name that is not in the woreda's list was typed as Other.
    useEffect(() => {
        if (kebeles && name && !kebeles.includes(name)) setOther(true);
    }, [kebeles, name]);

    if (!enabled) return <span>{name}</span>;

    // The library leaves it to each field to show its own message.
    const message = touched && error.length > 0 && <p className="owt-field-error text-sm mt-1" role="alert">{error[0]}</p>;

    // In the row's dialog: the label beside the field, in the library's field layout (as FileCellWidget).
    const fieldLabel = typeof config['widget-label'] === 'string' ? config['widget-label'] : '';
    const labelled = (field: ReactNode) => (!fieldLabel ? field : (
        <div className="flex">
            <label className="owt-field-label">
                <span>{t ? t(fieldLabel, { defaultValue: fieldLabel }) : fieldLabel}</span>
                {(isRequired || config['widget-required'] === true) && <span style={{ color: 'var(--owt-color-error, #dc2626)' }}> *</span>}
            </label>
            {field}
        </div>
    ));

    const typed = (
        <input
            type="text"
            className="oan-land-kebele-input"
            aria-label={label('land_kebele_other_name')}
            placeholder={label('land_kebele_other_name')}
            maxLength={100}
            value={name}
            onChange={(event) => onChange?.(event.target.value)}
            onBlur={onBlur}
        />
    );

    // No woreda chosen, or no Master Data source: the name is typed, as before.
    if (!woreda || !source || kebeles?.length === 0) {
        return labelled(
            <div className="oan-land-kebele">
                {STYLE}
                {typed}
                {!woreda && <div className="oan-land-kebele-hint">{label('land_kebele_no_woreda')}</div>}
                {message}
            </div>
        );
    }
    if (kebeles === null) return labelled(<span className="oan-land-kebele-hint">{label('land_kebele_loading')}</span>);

    return labelled(
        <div className="oan-land-kebele">
            {STYLE}
            <select
                aria-label={label('land_kebele_select')}
                value={other ? OTHER : kebeles.includes(name) ? name : ''}
                onChange={(event) => {
                    const chosen = event.target.value;
                    setOther(chosen === OTHER);
                    onChange?.(chosen === OTHER || !chosen ? null : chosen);
                }}
                onBlur={onBlur}
            >
                <option value="">{label('land_kebele_select')}</option>
                {kebeles.map((kebele) => (
                    <option key={kebele} value={kebele}>
                        {kebele}
                    </option>
                ))}
                <option value={OTHER}>{label('land_kebele_other')}</option>
            </select>
            {other && typed}
            {message}
        </div>
    );
}
