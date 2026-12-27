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

/** The widget of a section; `column`: the one with this column, where two sections have a table of the same id. */
export function widget(sectionId: string, widgetId: string, column?: string): Record<string, any> {
    const search = (node: any): any => {
        if (!node || typeof node !== 'object') return undefined;
        if (node['widget-id'] === widgetId
            && (!column || node['widget-data-columns']?.some((c: any) => c['column-key'] === column))) return node;
        return Object.values(node).map(search).find(Boolean);
    };
    // Two registers can each have a section of this id: the widget is in one of them.
    const found = sections().filter((schema) => schema['section-id'] === sectionId).map(search).find(Boolean);
    if (!found) throw new Error(`no widget "${widgetId}" in section "${sectionId}"`);
    return found;
}
