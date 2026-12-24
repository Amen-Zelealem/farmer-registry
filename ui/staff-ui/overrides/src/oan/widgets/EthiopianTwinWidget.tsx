'use client';

import { createElement, useEffect } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import {
    TextInputWidget,
    formatInCalendar,
    getValueByPath,
    setValue,
    setValueByPath,
    setValues,
    type WidgetRootState,
} from '@openg2p/registry-widgets';

/**
 * A date's Ethiopian calendar field (birth_date_ec and the like). It follows the
 * Gregorian date named by "widget-gregorian-field" as it is picked; the server
 * derives the same value when the section is saved (ethiopic_twin in derived.py).
 */
export function EthiopianTwinWidget({ config }: { config: Record<string, any> }) {
    const dispatch = useDispatch();
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const source = String(config['widget-gregorian-field']);
    const path = config['widget-data-path'] as string | undefined;
    const widgetId = String(config['widget-id']);
    // A table dialog's field has no data path: values are kept by widget id, which ends with the column key.
    const date = path
        ? getValueByPath(values, source)
        : values[widgetId.slice(0, -String(config['column-key']).length) + source];
    const twin = (date && formatInCalendar(String(date), 'ethiopic')) || null;
    const stored = (path ? getValueByPath(values, path) : values[widgetId]) || null;

    useEffect(() => {
        if (stored === twin) return;
        dispatch(path ? setValues(setValueByPath({}, path, twin) as never) : setValue({ widgetId, value: twin }));
    }, [dispatch, path, stored, twin, widgetId]);

    return createElement(TextInputWidget, { config } as never);
}
