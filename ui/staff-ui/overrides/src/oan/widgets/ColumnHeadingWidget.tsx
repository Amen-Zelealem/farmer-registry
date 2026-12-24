'use client';

import { useWidgetContext } from '@openg2p/registry-widgets';

/**
 * A column heading in a section, like Gen1's "ENGLISH / AMHARIC / FARMER'S
 * LANGUAGE" over the farmer's names: the translated label in bold capitals,
 * with no colon and no value. Upstream's "display" widget shows a label and a
 * value with a colon between.
 *
 * Section metadata:
 *   widget: "oan-heading", widget-type: "layout", widget-label: {label key}
 */
export function ColumnHeadingWidget({ config }: { config: Record<string, any> }) {
    const { t } = useWidgetContext();
    const key = String(config['widget-label'] ?? '');
    if (!key) return null;
    const text = t ? t(key, { defaultValue: key }) : key;
    return (
        <div role="heading" aria-level={3} style={{ fontWeight: 700, textTransform: 'uppercase', margin: '0.25rem 0 0.5rem' }}>
            {text}
        </div>
    );
}
