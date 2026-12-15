// A vertical panel stacks its nested panels with no space between them, and the
// panel metadata has no spacing setting. The data migration section stacks the
// farmer's fields, the lands table and the phones table
// (register-metadata/g2p_register_sections.sql), so each table gets a top margin.
const STYLE_ID = 'oan-panel-spacing';

export const SPACED_PANELS = ['farmer_data_migration_lands', 'farmer_data_migration_phones'];

export const PANEL_SPACING_CSS = SPACED_PANELS.map((id) => `[data-panel-id="${id}"]`).join(',\n')
    + ' {\n    margin-top: 24px;\n}\n';

export function installPanelSpacing(): void {
    if (typeof document === 'undefined' || document.getElementById(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = PANEL_SPACING_CSS;
    document.head.appendChild(style);
}
