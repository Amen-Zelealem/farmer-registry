'use client';

import { createElement, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useSelector } from 'react-redux';
import { TextInputWidget, getValueByPath, type WidgetRootState } from '@openg2p/registry-widgets';

export const LOCATION_OTHER_VARIANT = 'oan-location-other';

/** The row of each level in the platform's location widget (region, zone, woreda, kebele). */
export const LEVEL_ROW: Record<string, number> = { region: 1, zone: 2, woreda: 3, kebele: 4 };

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
 * "Other" unit (its id ends with the level's suffix, openg2p-data ETH-OAN). It is drawn inside the location
 * widget, right after the level's picker, so the screen, the Tab key and the text follow
 * region, zone, woreda, Woreda (Other), kebele, Kebele (Other). Without the location widget beside it
 * (a view that draws the location otherwise) it stays where the section puts it.
 *
 * Section metadata (a text widget):
 *   widget-variant: "oan-location-other"
 *   oan-location-other: {level: "woreda" | "kebele", suffix: "_OTHER_WOREDA" | "_OTHER_KEBELE", hierarchy: path}
 *   widget-data-options: the require rule the server checks (data migration form: none, so optional)
 */
export function LocationOtherWidget({ config }: { config: Record<string, any> }) {
    const options = (config['oan-location-other'] ?? {}) as { level?: string; suffix?: string; hierarchy?: string };
    const level = String(options.level ?? '');
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const picked = pickedUnits(getValueByPath(values, String(options.hierarchy ?? '')))[level] ?? '';
    const shown = Boolean(options.suffix) && picked.endsWith(String(options.suffix));

    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [host, setHost] = useState<HTMLElement | null>(null);

    // A box after the level's row of the location widget in the same panel, kept there as the widget redraws.
    useEffect(() => {
        const panel = anchor?.closest('[data-panel-id]');
        const location = panel?.querySelector('.GeoHierarchyWidget');
        if (!location || !LEVEL_ROW[level]) return undefined;
        const box = document.createElement('div');
        box.dataset.locationOther = level;
        const place = () => {
            // The location's own rows: the boxes put among them do not count.
            const rows = [...location.children].filter((child) => !(child as HTMLElement).dataset.locationOther);
            const row = rows[LEVEL_ROW[level] - 1];
            if (row && row.nextElementSibling !== box) row.after(box);
        };
        place();
        const watcher = new MutationObserver(place);
        watcher.observe(location, { childList: true });
        setHost(box);
        return () => {
            watcher.disconnect();
            box.remove();
            setHost(null);
        };
    }, [anchor, level]);

    if (!shown) return createElement('span', { ref: setAnchor, hidden: true });
    const {
        'widget-variant': _variant, 'oan-location-other': _options, 'widget-data-options': rules, ...rest
    } = config;
    const field = createElement(TextInputWidget, {
        config: { ...rest, 'widget-required': Boolean(config['widget-required']) || requires(rules) },
    } as never);
    return createElement('span', { ref: setAnchor }, host ? createPortal(field, host) : field);
}
