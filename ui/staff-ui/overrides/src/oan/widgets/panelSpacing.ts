// A vertical panel stacks its nested panels with no space between them, and the
// panel metadata has no spacing setting. The data migration section stacks the
// farmer's fields, the lands table and the phones table
// (register-metadata/g2p_register_sections.sql), so each table gets a top margin.
const STYLE_ID = 'oan-panel-spacing';

export const SPACED_PANELS = ['farmer_data_migration_lands', 'farmer_data_migration_phones'];

// The location's four pickers are one widget, so the metadata cannot place a field between two of them.
// Woreda (Other) and Kebele (Other) go right under the picker they answer: the location widget's rows
// (region, zone, woreda, kebele) and the two boxes become items of the panel's one column, in this order.
const LOCATION = '[data-panel-id="farmer_location_col_2"]';
export const LOCATION_ORDER_CSS = `
${LOCATION} [data-widget-id="farmer_geo_hierarchy"],
${LOCATION} [data-widget-id="farmer_geo_hierarchy"] .GeoHierarchyWidget { display: contents; }
${LOCATION} .GeoHierarchyWidget > :nth-child(1) { order: 1; }
${LOCATION} .GeoHierarchyWidget > :nth-child(2) { order: 2; }
${LOCATION} .GeoHierarchyWidget > :nth-child(3) { order: 3; }
${LOCATION} [data-widget-id="other_woreda"] { order: 4; }
${LOCATION} .GeoHierarchyWidget > :nth-child(4) { order: 5; }
${LOCATION} [data-widget-id="other_kebele"] { order: 6; }
`;

export const PANEL_SPACING_CSS = SPACED_PANELS.map((id) => `[data-panel-id="${id}"]`).join(',\n')
    + ' {\n    margin-top: 24px;\n}\n' + LOCATION_ORDER_CSS;

export function installPanelSpacing(): void {
    if (typeof document === 'undefined' || document.getElementById(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = PANEL_SPACING_CSS;
    document.head.appendChild(style);
}
