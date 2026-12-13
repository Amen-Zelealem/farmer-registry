import { getWidgetValue, setValueByPath, setValues } from '@openg2p/registry-widgets';
import { FARMER, HOUSEHOLD, isTrue, MEMBERS_WIDGET, personKey, type Row } from './roster';
import { onWidgetMounted, widgetConfig } from './widgetConfigs';

// The farmer who answered Yes to Household Head is the head among the members,
// as on the ODK form.
//
// ODK asks "Are you the household head?" and, on Yes, lists only the other
// members; the farmer becomes the head row and the household size counts the
// farmer (odk/transform.py, intake_sections). The web form left that row to the
// officer, so a household entered with only the other members could not pass
// the roster rules (exactly one head, and on Yes that head is the farmer).
//
// Here the farmer's row is kept in the members table while the table is on
// screen: added from the farmer's own details on Yes, refreshed when they
// change, and taken out again when the answer becomes No or an existing
// household is picked. The officer adds the other members only; the household
// size includes the farmer. The server's roster rules are unchanged. The head
// row carries no relationship: the server stores the head without one
// (g2p_register_domain_service_household_member).

// The farmer's fields copied to the head row: the member columns of the same name.
const PERSON_FIELDS = [
    'first_name',
    'middle_name',
    'last_name',
    'first_name_local',
    'middle_name_local',
    'last_name_local',
    'first_name_amharic',
    'father_name_amharic',
    'grandfather_name_amharic',
    'gender',
    'birth_date',
    'estimated_age',
] as const;
const ROW_FIELDS = [...PERSON_FIELDS, 'is_head', 'relationship_to_the_head'];

type Values = Record<string, unknown>;

function farmerValue(values: Values, field: string): unknown {
    return getWidgetValue(values, `${FARMER}.${field}` as never, field);
}

function blank(value: unknown): boolean {
    return value === null || value === undefined || (typeof value === 'string' && value.trim() === '');
}

function text(value: unknown): string {
    return blank(value) ? '' : String(value).normalize('NFKC').split(/\s+/).filter(Boolean).join(' ').toLowerCase();
}

function live(row: Row): boolean {
    return !!row && row.edit_action !== 'DELETE';
}

/** The farmer's details as the head row; null until the farmer has a first and last name. */
export function farmerHeadRow(values: Values): Row | null {
    const row: Row = {};
    for (const field of PERSON_FIELDS) {
        const value = farmerValue(values, field);
        row[field] = blank(value) ? null : value;
    }
    if (blank(row.first_name) || blank(row.last_name)) return null;
    row.is_head = true;
    row.relationship_to_the_head = null;
    return row;
}

/**
 * The index of the farmer's row, or -1: the row with the farmer's first name,
 * last name and birth date (the server's key, household_roster_head.person_key),
 * else a head row with the farmer's first and last name (a farmer known by an
 * estimated age only).
 */
export function farmerRowIndex(rows: Row[], farmer: Row): number {
    const key = personKey(farmer);
    if (key) {
        const byPerson = rows.findIndex((row) => live(row) && personKey(row) === key);
        if (byPerson >= 0) return byPerson;
    }
    return rows.findIndex(
        (row) => live(row) && isTrue(row.is_head) && text(row.first_name) === text(farmer.first_name)
            && text(row.last_name) === text(farmer.last_name));
}

function same(a: Row, b: Row): boolean {
    return ROW_FIELDS.every((key) => (blank(a[key]) && blank(b[key])) || String(a[key]) === String(b[key]));
}

function withoutRow(rows: Row[], index: number): Row[] {
    const row = rows[index];
    const saved = typeof row.internal_record_id === 'string' && row.internal_record_id.length > 0;
    if (!saved || row.edit_action === 'ADD') return rows.filter((_, i) => i !== index);
    return rows.map((r, i) => (i === index ? { ...r, edit_action: 'DELETE' } : r));
}

/**
 * Whether an existing household was picked. Once a submission is saved the
 * farmer is linked to the household entered in the same form, which is not a
 * pick (household_intake.check_farmer_household on the server).
 */
function pickedAnotherHousehold(values: Values, head: Row | undefined): boolean {
    const link = farmerValue(values, 'link_internal_record_id');
    if (blank(link)) return false;
    const entered = getWidgetValue(values, `${HOUSEHOLD}.internal_record_id` as never, 'internal_record_id');
    return link !== entered && link !== head?.link_internal_record_id;
}

/**
 * The members rows with the farmer's head row in place, or null when they are
 * already right. Nothing changes while the Household Head answer or the
 * farmer's names are missing.
 */
export function rowsWithFarmerHead(values: Values, rows: Row[]): Row[] | null {
    const answer = farmerValue(values, 'is_household_head');
    if (answer === null || answer === undefined || answer === '') return null;
    const farmer = farmerHeadRow(values);
    if (!farmer) return null;
    const index = farmerRowIndex(rows, farmer);
    const picked = pickedAnotherHousehold(values, rows[index]);
    if (isTrue(answer) && !picked) {
        if (index < 0) return [{ ...farmer, edit_action: 'ADD' }, ...rows];
        if (same(rows[index], farmer)) return null;
        const edit = rows[index].edit_action === 'ADD' ? 'ADD' : 'UPDATE';
        return rows.map((row, i) => (i === index ? { ...row, ...farmer, edit_action: edit } : row));
    }
    // No, or an existing household picked: the farmer is not this list's head.
    return index >= 0 && isTrue(rows[index].is_head) ? withoutRow(rows, index) : null;
}

type Store = {
    getState: () => { widget: { values: Values } };
    dispatch: (action: unknown) => unknown;
    subscribe?: (listener: () => void) => () => void;
};

// The intake form's open section (nextGuard.ts uses the same class). The same
// members table is on the Farmer record's household tab and in change request
// views; there the farmer's household is already registered and its roster is
// left exactly as it is.
const INTAKE_SECTION = '.intake-form-accordion-content';

/** Whether the members table shown inside `root` belongs to an intake form. */
export function onIntakeForm(root: ParentNode): boolean {
    const table = root.querySelector(`[data-widget-id="${MEMBERS_WIDGET}"]`);
    return !!table?.closest(INTAKE_SECTION);
}

/**
 * Keep the farmer's head row while the members table of the intake form inside
 * `root` is on screen. Returns the remover.
 */
export function installFarmerHead(root: ParentNode, store: Store): () => void {
    if (typeof store.subscribe !== 'function') return () => undefined;
    let writing = false;
    const sync = () => {
        if (writing || !onIntakeForm(root)) return;
        const path = widgetConfig(MEMBERS_WIDGET)?.['widget-data-path'];
        if (typeof path !== 'string') return;
        const values = store.getState().widget.values;
        const raw = getWidgetValue(values, path as never, MEMBERS_WIDGET);
        const next = rowsWithFarmerHead(values, Array.isArray(raw) ? (raw as Row[]) : []);
        if (!next) return;
        writing = true;
        try {
            store.dispatch(setValues(setValueByPath(values, path, next)));
        } finally {
            writing = false;
        }
    };
    const unsubscribe = store.subscribe(sync);
    // Mounting the table changes nothing in the store: sync when it appears.
    const unmounted = onWidgetMounted(MEMBERS_WIDGET, sync);
    sync();
    return () => {
        unsubscribe();
        unmounted();
    };
}
