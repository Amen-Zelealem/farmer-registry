// The rows of the intake form's tables keep their own id and fields when a section is saved more than once.
// Pure helpers; useOwnRows.ts applies them. The same code as in the Crop Registry (oan/widgets there), and markSaved.
//
// 1. A row added on the screen has no id, and the portal gives it one by its place among the ids of the
//    server's last answer (intakeNormalisedRecords). It does the same, id or not, to a row of a draft that
//    was not edited: that one has no edit_action. The server answers in no fixed order, and the farmer's own
//    row (householdHead.ts) is put before the others, so a row could be saved over another one, and two rows
//    under one id lost one of them. Here a new row has its id from the start, and every row with an id says so.
// 2. The server overwrites only the fields it is sent, and the row window leaves out hidden ones. After an
//    answer changed (diseased or fertilizer used, Yes to No) the disease or the amount stayed. Those are sent
//    as empty: the fields the row showed when it was loaded or at a save, and hides now. A field that was
//    always hidden, or has no widget, is left alone; it may hold what ODK, a file, Pula or iFarm brought.
// 3. The server refuses a row without id that lacks a required field, and a row with an id only when the field
//    is sent empty (widget_rules.py check_record); Submit does not look at the rows' fields. A new row has its
//    id here, so it sends each required field it lacks as empty and is refused as before.
type Row = Record<string, any>;
type Column = Record<string, any>;

const text = (value: unknown) => (value === null || value === undefined ? '' : String(value).trim());
const isRow = (row: unknown): row is Row => !!row && typeof row === 'object' && !Array.isArray(row);
const lacksId = (row: unknown): row is Row => isRow(row) && row.edit_action === 'ADD' && !text(row.internal_record_id);

// The form's values with an id in each new row, or null when none lacks one. A table keeps its rows twice,
// under its section ("<register>": {records}) and under its own id: both get the same.
export function withOwnIds(values: Row, newId: () => string): Row | null {
    const given = new Map<string, string>();
    const own = (rows: unknown[]) => rows.map((row, index) => {
        if (!lacksId(row)) return row;
        const key = `${index} ${JSON.stringify(row)}`;
        if (!given.has(key)) given.set(key, newId());
        return { ...row, internal_record_id: given.get(key) };
    });
    const lists = new Map<unknown[], unknown[]>();
    const once = (rows: unknown[]) => lists.get(rows) ?? lists.set(rows, own(rows)).get(rows)!;
    const change: Row = {};
    for (const [key, value] of Object.entries(values)) {
        if (Array.isArray(value)) {
            if (value.some(lacksId)) change[key] = once(value);
        } else if (Array.isArray(value?.records) && value.records.some(lacksId)) {
            change[key] = { ...value, records: once(value.records) };
        }
    }
    return Object.keys(change).length ? change : null;
}

// A row of the draft that was not edited, marked so that the portal leaves its id as it is.
export const keepsId = (row: Row): Row => (text(row.internal_record_id) && !row.edit_action ? { ...row, edit_action: 'UPDATE' } : row);

// The ids the server has, of rows added on the screen: such a row stays edit_action ADD after its save.
const saved = new Set<unknown>();
export const markSaved = (rows: Row[]) => rows.forEach((row) => saved.add(row?.internal_record_id));
export const wasSaved = (row: Row) => saved.has(row.internal_record_id);

// The columns of the section's tables.
export function tableColumns(node: any): Column[] {
    if (Array.isArray(node)) return node.flatMap(tableColumns);
    if (!isRow(node)) return [];
    return Array.isArray(node['widget-data-columns']) ? node['widget-data-columns'] : Object.values(node).flatMap(tableColumns);
}

export type Shows = (options: any, row: Row) => boolean;

// The columns with a show rule that the row shows.
export const shownColumns = (row: Row, columns: Column[], shows: Shows): string[] =>
    columns.filter((column) => column['widget-data-options'] && shows(column['widget-data-options'], row)).map((column) => column['column-key']);

// The row with the fields of its former types emptied. once: the columns it showed when loaded or at any
// save, also one that failed.
export function withoutFormerFields(row: Row, once: Set<string>, columns: Column[], shows: Shows): Row {
    if (!['ADD', 'UPDATE'].includes(row.edit_action)) return row;
    const now = shownColumns(row, columns, shows);
    const former = [...once].filter((key) => !(key in row) && !now.includes(key));
    return former.length ? { ...row, ...Object.fromEntries(former.map((key) => [key, null])) } : row;
}

// A new row with every field the server requires in it, empty where it has none. The same columns as the
// server's rule (widget_rules.py): required, without a condition, and not the link to the parent.
export function withRequiredFields(row: Row, columns: Column[]): Row {
    if (row.edit_action !== 'ADD') return row;
    const lacking = columns.filter((column) => column['widget-required'] === true && !(column['column-key'] in row)
        && !(column.widget === 'parent-lookup' && !column['widget-variant'])
        && !(column['widget-data-options']?.actions ?? []).some((rule: any) => ['show', 'hide', 'require'].includes(rule?.action)));
    return lacking.length ? { ...row, ...Object.fromEntries(lacking.map((column) => [column['column-key'], null])) } : row;
}

// The rows of the form by their ids, as the server gave them.
export function rowsById(data: Row | undefined): [string, Row][] {
    return Object.values(data ?? {})
        .flatMap((section) => (Array.isArray(section?.records) ? section.records : []))
        .filter((row) => isRow(row) && text(row.internal_record_id))
        .map((row) => [text(row.internal_record_id), row]);
}
