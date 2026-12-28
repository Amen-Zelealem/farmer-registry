// The rows of the intake form's tables keep their own id and fields over several saves, whatever the order the
// server answers in (oan/intake/ownRows.ts). The form's own component (IntakeFormSections) and the portal's own
// intakeNormalisedRecords run here; the server and the row window are stand-ins that follow their code.
// Invented values only.
import { createElement } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render } from '@testing-library/react';
import { createWidgetStore, getValueByPath, setValueByPath, setValues, shouldShowWidget } from '@openg2p/registry-widgets';

const MEMBERS_PATH = '52979fdd-220c-48dd-8de0-0a434e786427.records';
vi.mock('@/oan/intake/widgetConfigs', () => ({
    widgetConfig: (id: string) => (id === 'members_table' ? { 'widget-data-path': MEMBERS_PATH } : undefined),
    onWidgetMounted: () => () => undefined,
}));
vi.mock('next-intl', () => ({ useTranslations: () => (key: string) => key }));
vi.mock('@/shared/widgets', () => ({ RegistryWidgetProvider: ({ children }: any) => children }));
const form = vi.hoisted(() => ({ save: undefined as undefined | ((changes: any) => Promise<void>) }));
vi.mock('@openg2p/registry-widgets', async (original) => ({
    ...(await original<object>()),
    SectionsContainer: ({ onSectionSave }: any) => {
        form.save = onSectionSave;
        return null;
    },
}));

import IntakeFormSections from '@/features/intake-form/components/IntakeFormSections';
import { intakeNormalisedRecords } from '@/features/register/utils';
import { installFarmerHead } from '@/oan/intake/householdHead';
import { isAddedRow } from '@/oan/widgets/LandActionsWidget';
import { withRequiredFields } from '@/oan/intake/ownRows';
import { widget } from './definitions';

type Row = Record<string, any>;
const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const HOUSEHOLD = '9055ab43-c85d-4833-bd00-ca657bb72644';

// What no widget of the section shows: the location chain of a land, and what ODK, a file, Pula or iFarm brought.
const UNSEEN = { geo_code_hierarchy_json: '{"hierarchy":["a","b"]}', region: 'R', odk_instance_id: 'uuid:x', pula_id: 'P', ifarm_id: 'I', from_file: 'f' };
const TABLES: Record<string, { section: string; table: string; row: (n: number) => Row; edit: string; added: Row }> = {
    members: { section: 'household_members', table: 'members_table', edit: 'last_name', added: { first_name: 'New', middle_name: 'Mid' },
        row: (n) => ({ prefix: 'MR', first_name: `Member${n}`, middle_name: 'Mid', suffix: 'Jr', is_head: false, relationship_to_the_head: 'CHILD', link_internal_record_id: 'house-1' }) },
    phones: { section: 'farmer_phones', table: 'phones_table', edit: 'country_code', added: { phone_type: 'home', phone_number: '9' },
        row: (n) => ({ phone_type: 'mobile', phone_number: `${n}`, phone_e164: `+${n}`, date_collected: `2025-01-0${n + 1}` }) },
    lands: { section: 'farmer_lands', table: 'lands_table', edit: 'remark', added: { land_id: 'LAND-9', internal_record_id: null },
        row: (n) => ({ land_id: `LAND-${n}`, land_size: n + 1, nrlais_status: 'valid', nrlais_response: `answer ${n}` }) },
    crops: { section: 'farmer_crops_intake', table: 'crops_table', edit: 'planted_date', added: { commodity: 'NEW' },
        row: (n) => ({ commodity: `CROP${n}`, is_diseased: n === 1, disease_type: n === 1 ? ['RUST'] : null }) },
    livestock: { section: 'farmer_livestock_intake', table: 'livestock_table', edit: 'head_count', added: { livestock_type: 'NEW' },
        row: (n) => ({ livestock_type: `KIND${n}`, is_diseased: n === 1, disease_type: n === 1 ? ['MASTITIS'] : null }) },
    inputs: { section: 'farmer_farm_inputs_intake', table: 'farm_input_table', edit: 'irrigation_type', added: { fertilizer_use: false },
        row: (n) => ({ fertilizer_use: true, amount_fertilizer_utilized: n + 1, pesticide_use: false }) },
};
const ORDERS: Record<string, (ids: string[]) => string[]> = {
    given: (ids) => ids,
    reversed: (ids) => [...ids].reverse(),
    'by id': (ids) => [...ids].sort(),
};
const IDS = ['c', 'a', 'b']; // not in the order of the database
const stored = (name: string): Row[] => [0, 1, 2].map((n) =>
    ({ internal_record_id: IDS[n], link_internal_record_id: 'farmer-1', ...TABLES[name].row(n), ...UNSEEN }));

/** The form with one table on it, opened with `rows`; `head` adds the farmer who is the household head or not. */
function open(name: string, order: string, rows: Row[] = [], head?: Row) {
    const { section, table } = TABLES[name];
    const config = widget(section, table, TABLES[name].edit);
    const path = config['widget-data-path'] as string;
    const columns = config['widget-data-columns'] as Row[];
    const register = path.split('.')[0];
    // intake_form_data_service.py: a row is found by its id and only the sent fields are written; what is not sent goes.
    let db = new Map(rows.map((row) => [row.internal_record_id, { ...row }]));
    let ids: string[] | undefined = rows.length ? [...db.keys()] : undefined;
    let made = 0;
    let fails = false;
    let last: Row[] = [];
    const save = async ({ records }: { records: Row[] }) => {
        last = records;
        if (fails) throw new Error('Section save failed');
        const kept = new Map<string, Row>();
        for (const { edit_action, ...data } of intakeNormalisedRecords(records, undefined, ids)) {
            if (edit_action === 'DELETE') continue;
            const id = data.internal_record_id || `server-${(made += 1)}`;
            const row = kept.get(id) ?? db.get(id) ?? {};
            const link = data.link_internal_record_id || row.link_internal_record_id || (name === 'members' ? 'house-1' : 'farmer-1');
            kept.set(id, { ...row, ...data, internal_record_id: id, link_internal_record_id: link });
        }
        db = kept;
        ids = ORDERS[order]([...db.keys()]);
    };
    const store = createWidgetStore();
    const data: Row = { [register]: { records: rows }, ...head };
    store.dispatch(setValues(data));
    const root = document.createElement('div');
    root.innerHTML = '<div class="intake-form-accordion-content"><div data-widget-id="members_table"></div></div>';
    const remove = head ? installFarmerHead(root, store as never) : () => undefined;
    render(createElement(IntakeFormSections as any, {
        sectionsConfig: [{ 'section-id': section, panels: [{ widgets: [config] }] }], schemaData: data, showActions: true,
        onSectionSave: save, onFormReady: () => undefined, onCancel: () => undefined, onSubmit: () => undefined,
        isSubmitDisabled: false, widgetStore: store,
    }));
    const shown = () => (getValueByPath(store.getState().widget.values, path) ?? []) as Row[];
    const set = (at: string, value: unknown) => act(() => { store.dispatch(setValues(setValueByPath(store.getState().widget.values, at, value))); });
    // The row window's Save (DialogTableWidget): hidden columns are left out, the rest of the row stays.
    const cells = (row: Row) => Object.fromEntries(columns.filter((c) => shouldShowWidget(c['widget-data-options'], row)).map((c) => [c['column-key'], row[c['column-key']] ?? null]));
    return {
        shown, set, remove,
        values: () => store.getState().widget.values as Row,
        add: (row: Row) => set(path, [...shown(), { ...cells(row), edit_action: 'ADD' }]),
        edit: (at: number, typed: Row) => set(path, shown().map((row, n) => {
            if (n !== at) return row;
            const next = { ...row, ...typed };
            const rest = Object.fromEntries(Object.entries(row).filter(([key]) => !columns.some((c) => c['column-key'] === key)));
            return { ...rest, ...cells(next), edit_action: row.edit_action ?? 'UPDATE' };
        })),
        take: (at: number) => set(path, shown().flatMap((row, n) => (n !== at ? [row] : row.edit_action === 'ADD' ? [] : [{ ...row, edit_action: 'DELETE' }]))),
        next: (refused = false) => act(async () => {
            fails = refused;
            if (JSON.stringify(shown()) === JSON.stringify(rows)) return; // executeSectionSave: as it was opened, nothing is sent
            await form.save!({ section_id: section, section_register_id: register, records: shown() }).catch(() => undefined);
        }),
        /** A new row with only these fields, not as the row window makes it. */
        addRaw: (row: Row) => set(path, [...shown(), { ...row, edit_action: 'ADD' }]),
        sent: () => last,
        stored: () => [...db.values()],
        byId: (id: string) => db.get(id),
    };
}
const filled = (row: Row = {}) => Object.fromEntries(Object.entries(row).filter(([key, value]) => value != null && value !== '' && key !== 'edit_action'));

beforeEach(() => { form.save = undefined; });
afterEach(cleanup);

describe.each(Object.keys(TABLES))('%s', (name) => {
    const { edit, added } = TABLES[name];
    describe.each(Object.keys(ORDERS))('the server answers %s', (order) => {
        /** The three stored rows as they were, the second with its edit, and the new rows apart. */
        const right = (page: ReturnType<typeof open>, edited: unknown, news: Row[]) => {
            const before = stored(name);
            expect(before.map((row) => filled(page.byId(row.internal_record_id)))).toEqual(
                before.map((row, n) => filled(n === 1 && edited ? { ...row, [edit]: edited } : row)));
            const others = page.stored().filter((row) => !IDS.includes(row.internal_record_id));
            expect(others).toHaveLength(news.length);
            others.forEach((row, n) => {
                expect(row).toMatchObject(filled(news[n]));
                for (const key of Object.keys(UNSEEN)) expect(row).not.toHaveProperty(key);
            });
        };

        it('a saved row edited, three saves', async () => {
            const page = open(name, order, stored(name));
            for (const value of ['1', '2', '3']) {
                page.edit(1, { [edit]: value });
                await page.next();
                right(page, value, []);
            }
        });

        it('a row added, three saves', async () => {
            const page = open(name, order, stored(name));
            page.add(added);
            await page.next();
            await page.next();
            page.edit(3, { [edit]: '4' });
            await page.next();
            right(page, undefined, [{ ...added, [edit]: '4' }]);
        });

        it('a saved row edited and a row added, three saves', async () => {
            const page = open(name, order, stored(name));
            page.edit(1, { [edit]: '1' });
            page.add(added);
            await page.next();
            right(page, '1', [added]);
            page.edit(1, { [edit]: '2' });
            await page.next();
            await page.next();
            right(page, '2', [added]);
        });

        it('a new form: two rows, a third after a save, the first taken out', async () => {
            const page = open(name, order);
            page.add({ ...added, [edit]: '1' });
            page.add({ ...added, [edit]: '2' });
            await page.next();
            page.add({ ...added, [edit]: '3' });
            await page.next();
            page.take(0);
            await page.next();
            expect(page.stored().map((row) => row[edit]).sort()).toEqual(['2', '3']);
            expect(page.stored().map((row) => row.internal_record_id).sort()).toEqual(page.shown().map((row) => row.internal_record_id).sort());
        });
    });

    it('a row opened and saved unchanged keeps every stored value', async () => {
        const page = open(name, 'reversed', stored(name));
        page.edit(1, {});
        await page.next();
        await page.next();
        expect(page.stored().map(filled)).toEqual(stored(name).map(filled));
    });
});

describe('a new row that lacks a required field', () => {
    const REQUIRED: Record<string, string[]> = { members: ['first_name', 'middle_name'], phones: ['phone_type', 'phone_number'],
        lands: ['land_ownership_type', 'unit'], crops: ['commodity'], livestock: ['livestock_type', 'head_count'] };

    // widget_rules.py check_record: a row with an id is refused for a required field only when the field is sent.
    it.each(Object.keys(REQUIRED))('%s: sends it empty at every save, so that the server refuses the row', async (name) => {
        const page = open(name, 'reversed', stored(name));
        page.addRaw({ remark: 'x' });
        for (let save = 0; save < 3; save += 1) {
            await page.next(save === 1);
            const row = page.sent().find((sent) => sent.edit_action === 'ADD')!;
            expect(row.internal_record_id).toBeTruthy();
            expect(REQUIRED[name].map((field) => [field, row[field]])).toEqual(REQUIRED[name].map((field) => [field, null]));
        }
    });

    it.each(Object.keys(REQUIRED))('%s: nothing is added to a row that was there before', async (name) => {
        const [field] = REQUIRED[name];
        const rows = stored(name).map(({ [field]: _, ...row }) => row);
        const page = open(name, 'reversed', rows);
        page.addRaw({ [field]: 'x' });
        await page.next();
        page.sent().filter((row) => IDS.includes(row.internal_record_id)).forEach((row) => expect(row).not.toHaveProperty(field));
        expect(page.sent().find((row) => row.edit_action === 'ADD')![field]).toBe('x');
    });
});

it('does not add a missing is_own_phone to an API row because its requirement is conditional', () => {
    const columns = widget('farmer_phones', 'phones_table')['widget-data-columns'] as Row[];
    const row = { internal_record_id: 'synthetic-new-phone', edit_action: 'ADD', phone_type: 'primary', phone_number: '0912345678' };
    expect(withRequiredFields(row, columns)).not.toHaveProperty('is_own_phone');
});

it('keeps the stored Head relationship when an old head member row is edited and saved', async () => {
    const existing = { ...stored('members')[0], is_head: true, relationship_to_the_head: 'Head' };
    const page = open('members', 'given', [existing]);
    page.edit(0, { last_name: 'Edited' });
    await page.next();
    expect(page.sent()[0]).not.toHaveProperty('relationship_to_the_head');
    expect(page.byId(existing.internal_record_id)?.relationship_to_the_head).toBe('Head');
});

describe('an answer changed from Yes to No', () => {
    it.each([['crops', 'is_diseased', 'disease_type'], ['livestock', 'is_diseased', 'disease_type'], ['inputs', 'fertilizer_use', 'amount_fertilizer_utilized']])(
        '%s: %s empties %s and nothing else, also after a refused save', async (name, answer, field) => {
            const page = open(name, 'reversed', stored(name));
            page.edit(1, { [answer]: false });
            await page.next(true);
            await page.next();
            expect(page.byId('a')![field]).toBeNull();
            const { [field]: _, ...rest } = stored(name)[1];
            expect(filled(page.byId('a'))).toEqual(filled({ ...rest, [answer]: false }));
            expect(filled(page.byId('c'))).toEqual(filled(stored(name)[0]));
        });

    it('leaves a field alone that the row never showed', async () => {
        // As a file can bring it: No, with an amount.
        const rows = stored('inputs').map((row) => ({ ...row, amount_pesticide_utilized: 7 }));
        const page = open('inputs', 'reversed', rows);
        page.edit(1, { irrigation_type: 'DRIP' });
        await page.next();
        await page.next();
        expect(page.stored().map((row) => row.amount_pesticide_utilized)).toEqual([7, 7, 7]);
    });

    it.each(Object.keys(TABLES))('%s: no column that can be emptied is an id, a link or a mark of the source', (name) => {
        const columns = widget(TABLES[name].section, TABLES[name].table, TABLES[name].edit)['widget-data-columns'] as Row[];
        for (const column of columns.filter((c) => JSON.stringify(c['widget-data-options'] ?? '').includes('"show"'))) {
            expect(column['column-key']).not.toMatch(/internal|link|odk|pula|farm_id|geo|region|zone|woreda|kebele|nrlais|_by$|_at$|source/);
        }
    });
});

describe("the farmer's own row among the members", () => {
    const farmer = (more: Row = {}) => ({ [FARMER]: { first_name: 'Made', middle_name: 'Up', last_name: 'Farmer', gender: 'F', birth_date: '1980-02-01',
        prefix: 'MRS', suffix: 'Sr', is_household_head: true, link_internal_record_id: 'house-1', ...more }, [HOUSEHOLD]: { internal_record_id: 'house-1' } });
    const heads = (page: ReturnType<typeof open>) => page.stored().filter((row) => row.is_head === true);
    const others = (page: ReturnType<typeof open>) => page.stored().filter((row) => row.is_head !== true).map(filled);

    describe.each(Object.keys(ORDERS))('the server answers %s', (order) => {
        it.each([['a new form', 0], ['a reopened draft', 3]])('%s: one row, one id, over saves, a new name, No and Yes again', async (_, count) => {
            const rows = stored('members').slice(0, count as number);
            const page = open('members', order, rows, farmer());
            await page.next();
            expect(heads(page)).toHaveLength(1);
            const [{ internal_record_id: id }] = heads(page);
            expect(id).toBeTruthy();
            expect(IDS).not.toContain(id);
            await page.next();
            page.set(`${FARMER}.last_name`, 'Renamed');
            await page.next();
            await page.next();
            expect(heads(page)).toEqual([expect.objectContaining({ internal_record_id: id, first_name: 'Made', last_name: 'Renamed' })]);
            expect(others(page)).toEqual(rows.map(filled));
            page.set(`${FARMER}.is_household_head`, false);
            await page.next();
            expect(heads(page)).toHaveLength(0);
            expect(others(page)).toEqual(rows.map(filled));
            page.set(`${FARMER}.is_household_head`, true);
            await page.next();
            await page.next();
            expect(heads(page)).toEqual([expect.objectContaining({ internal_record_id: id, last_name: 'Renamed' })]);
            expect(others(page)).toEqual(rows.map(filled));
            page.remove();
        });

        it.each([false, true])('a saved head row comes back whole after No and Yes again (saved in between: %s)', async (between) => {
            const head = { internal_record_id: 'd', link_internal_record_id: 'house-1', first_name: 'Made', middle_name: 'Up', last_name: 'Farmer', gender: 'F',
                birth_date: '1980-02-01', prefix: 'DR', suffix: 'III', is_head: true, relationship_to_the_head: 'HEAD', ...UNSEEN };
            const page = open('members', order, [head, ...stored('members')], farmer());
            page.set(`${FARMER}.is_household_head`, false);
            if (between) await page.next();
            page.set(`${FARMER}.is_household_head`, true);
            await page.next();
            await page.next();
            expect(page.shown()).toHaveLength(4);
            expect(heads(page)).toHaveLength(1);
            expect(heads(page)[0]).toMatchObject({ internal_record_id: 'd', prefix: 'DR', suffix: 'III', ...UNSEEN });
            expect(others(page)).toEqual(stored('members').map(filled));
            page.remove();
        });

        it("a saved head row keeps its id, its own prefix and suffix, and what the user cannot see", async () => {
            const head = { internal_record_id: 'd', link_internal_record_id: 'house-1', first_name: 'Made', middle_name: 'Up', last_name: 'Farmer', gender: 'F',
                birth_date: '1980-02-01', prefix: 'DR', suffix: 'III', is_head: true, relationship_to_the_head: 'HEAD', ...UNSEEN };
            const page = open('members', order, [head, ...stored('members')], farmer());
            page.set(`${FARMER}.last_name`, 'Renamed');
            await page.next();
            page.edit(2, { last_name: 'Edited' });
            await page.next();
            await page.next();
            expect(heads(page)).toHaveLength(1);
            expect(heads(page)[0]).toMatchObject({ internal_record_id: 'd', last_name: 'Renamed', prefix: 'DR', suffix: 'III', ...UNSEEN });
            expect(filled(page.byId('a'))).toEqual(filled({ ...stored('members')[1], last_name: 'Edited' }));
            expect(filled(page.byId('b'))).toEqual(filled(stored('members')[2]));
            page.remove();
        });
    });
});

describe('Validate on a land', () => {
    it('knows a land added on the screen, which has its id before the server has the land', () => {
        const page = open('lands', 'given', stored('lands'));
        page.add({ land_id: 'LAND-9' });
        const ids = page.shown().map((row) => row.internal_record_id);
        expect(ids[3]).toBeTruthy();
        expect(ids.map((id) => isAddedRow(page.values(), id))).toEqual([false, false, false, true]);
    });
});
