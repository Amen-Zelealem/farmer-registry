'use client';

import { useCallback, useEffect, useId, useMemo, useState } from 'react';
import { useBaseWidget, useWidgetContext, type BaseWidgetConfig } from '@openg2p/registry-widgets';

export const CHOICE_OR_OTHER_WIDGET = 'oan-choice-or-other';
const OTHER = '__other__';
// A list longer than this gets a box to narrow it (the primary cooperatives are thousands).
const FILTER_FROM = 50;

type Handler = (service: string, endpoint: string, method: string, params: Record<string, unknown>) => Promise<unknown>;
type Source = { service: string; endpoint: string; method?: string; params?: Record<string, unknown>;
    labelKey?: string; valueKey?: string };
type Choice = { value: string; label: string };

const LABELS: Record<string, string> = {
    choice_select: 'Select',
    choice_other: 'Other',
    choice_other_name: 'Please specify',
    choice_filter: 'Type to narrow the list',
    choice_loading: 'Loading…',
};

const rowsOf = (response: unknown): Record<string, unknown>[] => {
    const body = response as { response_payload?: unknown; response_body?: { response_payload?: unknown } } | unknown[] | null;
    if (Array.isArray(body)) return body as Record<string, unknown>[];
    if (Array.isArray(body?.response_payload)) return body.response_payload as Record<string, unknown>[];
    if (Array.isArray(body?.response_body?.response_payload)) return body.response_body.response_payload as Record<string, unknown>[];
    return [];
};

const reads = new Map<string, Promise<Choice[]>>();
function read(request: Handler, source: Source): Promise<Choice[]> {
    const params = { current_page: 1, page_size: 20000, ...(source.params ?? {}) };
    const key = JSON.stringify([source.service, source.endpoint, params]);
    let choices = reads.get(key);
    if (!choices) {
        const valueKey = source.valueKey ?? 'value_code';
        const labelKey = source.labelKey ?? 'value_display';
        choices = request(source.service, source.endpoint, source.method ?? 'POST', params).then((response) => {
            const seen = new Set<string>();
            return rowsOf(response).flatMap((row) => {
                const value = String(row[valueKey] ?? '').trim();
                if (!value || seen.has(value)) return [];
                seen.add(value);
                return [{ value, label: String(row[labelKey] ?? value).trim() || value }];
            });
        });
        choices.catch(() => reads.delete(key));
        reads.set(key, choices);
    }
    return choices;
}

/**
 * A choice from a Master Data list, or "Other" with the name typed, as the ODK
 * form asks a primary cooperative's or a cooperative union's name. The chosen
 * code (these lists' codes are the names) or the typed name is saved in the
 * one field. A saved name that is not on the list opens as Other.
 *
 * Section metadata:
 *   widget: "oan-choice-or-other"
 *   oan-choice-source: {service, endpoint, method, params, labelKey, valueKey} (as a select's data source;
 *     under its own key, as the platform checks a widget-data-source list's values and a typed name is none)
 *   widget-label, widget-required, widget-readonly, widget-data-path,
 *   widget-data-validation (checks a typed name), widget-data-options (show, require)
 */
export function ChoiceOrOtherWidget({ config }: { config: BaseWidgetConfig }) {
    const { value, error, touched, isRequired, onChange, onBlur } = useBaseWidget({ config });
    const { t, dataSourceRequestHandler } = useWidgetContext();
    const id = useId();
    const source = (config as Record<string, unknown>)['oan-choice-source'] as Source | undefined;
    const name = value === null || value === undefined ? '' : String(value);

    const [choices, setChoices] = useState<Choice[] | null>(null);
    const [other, setOther] = useState(false);
    const [filter, setFilter] = useState('');

    const say = useCallback(
        (key?: string) => {
            if (!key) return '';
            const fallback = LABELS[key] ?? key;
            const text = t ? t(key, { defaultValue: fallback }) : fallback;
            return !text || text === key ? fallback : text;
        },
        [t],
    );

    useEffect(() => {
        if (!source || !dataSourceRequestHandler) return;
        let live = true;
        read(dataSourceRequestHandler as Handler, source)
            .then((list) => live && setChoices(list))
            .catch(() => live && setChoices([]));
        return () => {
            live = false;
        };
    }, [source, dataSourceRequestHandler]);

    // A saved name that is not on the list was typed as Other.
    useEffect(() => {
        if (choices && name && !choices.some((choice) => choice.value === name)) setOther(true);
    }, [choices, name]);

    const shown = useMemo(() => {
        if (!choices) return [];
        const words = filter.trim().toLowerCase();
        const list = words ? choices.filter((choice) => choice.label.toLowerCase().includes(words)) : choices;
        // The chosen value stays in the list while it is narrowed.
        const chosen = choices.find((choice) => choice.value === name);
        return chosen && !list.includes(chosen) ? [chosen, ...list] : list;
    }, [choices, filter, name]);

    const label = say(config['widget-label']);
    const labelOf = choices?.find((choice) => choice.value === name)?.label ?? name;

    if (config['widget-readonly']) {
        return (
            <div className="mb-[10px] flex flex-col sm:flex-row sm:items-start">
                {label && <div className="text-base owt-field-label font-medium md:min-w-[120px] sm:pr-4">{label}:</div>}
                <div className="flex-1 text-base owt-text font-medium">{labelOf}</div>
            </div>
        );
    }

    const showError = touched && error.length > 0;
    const typed = (
        <input
            type="text"
            className="owt-field-input w-full mt-1"
            aria-label={say('choice_other_name')}
            placeholder={say('choice_other_name')}
            maxLength={100}
            value={name}
            onChange={(event) => onChange(event.target.value)}
            onBlur={onBlur}
        />
    );

    return (
        <div className="mb-[10px]">
            <div className="flex flex-col sm:flex-row sm:items-start">
                <label
                    htmlFor={id}
                    className="flex items-baseline min-w-0 max-w-full owt-field-label text-base font-medium md:min-w-[120px] sm:pr-4 sm:pt-1 mb-1 sm:mb-0"
                    title={label}
                >
                    <span className="min-w-0 truncate">{label}</span>
                    {isRequired && (
                        <span className="ml-1 shrink-0 owt-field-required" aria-hidden="true">
                            *
                        </span>
                    )}
                </label>
                <div className="flex-1 min-w-0">
                    {choices === null ? (
                        <span className="owt-text-muted text-sm">{say('choice_loading')}</span>
                    ) : (
                        <>
                            {choices.length > FILTER_FROM && !other && (
                                <input
                                    type="search"
                                    className="owt-field-input w-full mb-1"
                                    aria-label={say('choice_filter')}
                                    placeholder={say('choice_filter')}
                                    value={filter}
                                    onChange={(event) => setFilter(event.target.value)}
                                />
                            )}
                            <select
                                id={id}
                                className="owt-field-input w-full"
                                value={other ? OTHER : choices.some((choice) => choice.value === name) ? name : ''}
                                onChange={(event) => {
                                    const chosen = event.target.value;
                                    setOther(chosen === OTHER);
                                    onChange(chosen === OTHER || !chosen ? null : chosen);
                                }}
                                onBlur={onBlur}
                            >
                                <option value="">{say('choice_select')}</option>
                                {shown.map((choice) => (
                                    <option key={choice.value} value={choice.value}>
                                        {choice.label}
                                    </option>
                                ))}
                                <option value={OTHER}>{say('choice_other')}</option>
                            </select>
                            {other && typed}
                        </>
                    )}
                    {showError && <div className="owt-field-error text-sm mt-1">{error.join(' ')}</div>}
                </div>
            </div>
        </div>
    );
}
