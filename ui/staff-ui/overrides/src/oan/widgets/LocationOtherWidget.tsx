'use client';

import { createElement, useEffect, useRef } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import {
    TextInputWidget,
    getValueByPath,
    setValueByPath,
    setValues,
    type WidgetRootState,
} from '@openg2p/registry-widgets';

export const LOCATION_OTHER_VARIANT = 'oan-location-other';

/** The unit picked at each level of a saved location path: { woreda: 'ET0503_OTHER_WOREDA', ... }. */
export function pickedUnits(hierarchy: unknown): Record<string, string> {
    let parsed = hierarchy;
    if (typeof parsed === 'string') {
        try {
            parsed = JSON.parse(parsed);
        } catch {
            return {};
        }
    }
    const units = Array.isArray(parsed) ? parsed : ((parsed as { hierarchy?: unknown })?.hierarchy ?? []);
    if (!Array.isArray(units)) return {};
    return Object.fromEntries(units.map((u: Record<string, unknown>) => [
        String(u.level_mnemonic ?? u.level ?? '').toLowerCase(), String(u.level_value_id ?? ''),
    ]));
}

const requires = (options: unknown) => {
    const actions = (options as { actions?: unknown[] })?.actions ?? (options ? [options] : []);
    return actions.some((a) => (a as { action?: string })?.action === 'require');
};

/**
 * Woreda (Other) / Kebele (Other): the name typed when "Other" is picked at that level of the location.
 *
 * The platform's location widget holds back the picked unit while a required location is not complete, so
 * a rule on it cannot show this box when the woreda is picked and the kebele not yet. It does save the path
 * picked so far at every step: the box reads the level's unit from that path and shows when it is the
 * "Other" unit (its id ends with the level's suffix, openg2p-data ETH-OAN). It stays where the section puts
 * it, under the location widget. When the location moves from that "Other" to a listed unit, the typed name
 * is emptied, so a record never holds both; a record opened with a typed name keeps it.
 *
 * Section metadata (a text widget):
 *   widget-variant: "oan-location-other"
 *   oan-location-other: {level: "woreda" | "kebele", suffix: "_OTHER_WOREDA" | "_OTHER_KEBELE", hierarchy: path}
 *   widget-data-options: the require rule the server checks (data migration form: none, so optional)
 */
export function LocationOtherWidget({ config }: { config: Record<string, any> }) {
    const dispatch = useDispatch();
    const options = (config['oan-location-other'] ?? {}) as { level?: string; suffix?: string; hierarchy?: string };
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const picked = pickedUnits(getValueByPath(values, String(options.hierarchy ?? '')))[String(options.level ?? '')] ?? '';
    const shown = Boolean(options.suffix) && picked.endsWith(String(options.suffix));
    const path = String(config['widget-data-path'] ?? '');
    const typed = path ? getValueByPath(values, path) : undefined;

    const wasShown = useRef(shown);
    useEffect(() => {
        if (wasShown.current && !shown && path && typed) {
            dispatch(setValues(setValueByPath({}, path, null) as never));
        }
        wasShown.current = shown;
    }, [dispatch, path, shown, typed]);

    if (!shown) return null;
    const {
        'widget-variant': _variant, 'oan-location-other': _options, 'widget-data-options': rules, ...rest
    } = config;
    return createElement(TextInputWidget, {
        config: { ...rest, 'widget-required': Boolean(config['widget-required']) || requires(rules) },
    } as never);
}
