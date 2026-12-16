// The seeded form sections, read from the rows the database is seeded from
// (meta_data/register-metadata/g2p_register_sections.sql).
import { readFileSync } from 'node:fs';
import path from 'node:path';

const SECTIONS_SQL = path.join(
    __dirname,
    '../../../farmer-extension/src/openg2p_registry_farmer_extension/meta_data/register-metadata/g2p_register_sections.sql',
);

/** Every section's UI schema, as stored. */
function sections(): any[] {
    const literals = readFileSync(SECTIONS_SQL, 'utf8').matchAll(/'(\{(?:[^']|'')*\})'/g);
    return [...literals].map(([, text]) => JSON.parse(text.replace(/''/g, "'")));
}

export function section(sectionId: string): any {
    const found = sections().find((schema) => schema['section-id'] === sectionId);
    if (!found) throw new Error(`no section "${sectionId}" in the seed`);
    return found;
}

export function widget(sectionId: string, widgetId: string): Record<string, any> {
    const search = (node: any): any => {
        if (!node || typeof node !== 'object') return undefined;
        if (node['widget-id'] === widgetId) return node;
        return Object.values(node).map(search).find(Boolean);
    };
    // Two rows may carry one section-id (an unused older row); the widget is in one of them.
    section(sectionId);
    const found = sections().filter((schema) => schema['section-id'] === sectionId).map(search).find(Boolean);
    if (!found) throw new Error(`no widget "${widgetId}" in section "${sectionId}"`);
    return found;
}
