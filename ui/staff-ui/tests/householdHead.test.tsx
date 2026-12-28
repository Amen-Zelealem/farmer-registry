// The farmer is the household head among the members on Yes, as on the ODK
// form, and the members' relationship choices leave out SELF.
import { describe, expect, it, vi } from 'vitest';
import { createWidgetStore, getValueByPath, setValues } from '@openg2p/registry-widgets';

const MEMBERS_PATH = '52979fdd-220c-48dd-8de0-0a434e786427.records';
vi.mock('../overrides/src/oan/intake/widgetConfigs', () => ({
    widgetConfig: (id: string) => (id === 'members_table' ? { 'widget-data-path': MEMBERS_PATH } : undefined),
    onWidgetMounted: () => () => undefined,
}));

import { installFarmerHead, rowsWithFarmerHead } from '../overrides/src/oan/intake/householdHead';
import { installNextGuard } from '../overrides/src/oan/intake/nextGuard';
import { withExcludedValues } from '../overrides/src/oan/widgets/excludedValues';

const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const HOUSEHOLD = '9055ab43-c85d-4833-bd00-ca657bb72644';
const t = (key: string) => key;

function form(farmer: Record<string, unknown>, rows: Record<string, unknown>[] = [], household: Record<string, unknown> = {}) {
    return {
        [FARMER]: {
            first_name: 'Abebe', middle_name: 'Kebede', last_name: 'Tadesse', gender: 'MALE',
            birth_date: '1980-02-01', ...farmer,
        },
        [HOUSEHOLD]: household,
        '52979fdd-220c-48dd-8de0-0a434e786427': { records: rows },
    } as Record<string, unknown>;
}

const spouse = { first_name: 'Almaz', last_name: 'Bekele', gender: 'FEMALE', is_head: false, relationship_to_the_head: 'SPOUSE' };

function screen(intake: boolean) {
    const root = document.createElement('div');
    root.innerHTML = intake
        ? '<div class="intake-form-accordion-content"><div data-widget-id="members_table"></div></div>'
        : '<div class="registry-view"><div data-widget-id="members_table"></div></div>';
    return root;
}

describe('the farmer as household head', () => {
    it('adds the farmer as the head on Yes, before the other members', () => {
        const rows = rowsWithFarmerHead(form({ is_household_head: true }, [spouse]), [spouse]);
        expect(rows).toHaveLength(2);
        expect(rows![0]).toMatchObject({
            first_name: 'Abebe', last_name: 'Tadesse', birth_date: '1980-02-01', gender: 'MALE',
            is_head: true, relationship_to_the_head: null, edit_action: 'ADD',
        });
        expect(rows![1]).toBe(spouse);
    });

    it('leaves the rows alone once the farmer is the head row', () => {
        const values = form({ is_household_head: true });
        const rows = rowsWithFarmerHead(values, [spouse])!;
        expect(rowsWithFarmerHead(values, rows)).toBeNull();
    });

    it('refreshes the head row when the farmer details change', () => {
        const head = { ...rowsWithFarmerHead(form({ is_household_head: true }), [])![0], internal_record_id: 'm1', edit_action: 'NO_CHANGE' };
        const rows = rowsWithFarmerHead(form({ is_household_head: true, gender: 'FEMALE', middle_name: 'Alemu' }), [head]);
        expect(rows![0]).toMatchObject({ internal_record_id: 'm1', gender: 'FEMALE', middle_name: 'Alemu', edit_action: 'UPDATE' });
    });

    it('updates the farmer\'s own saved head row in place when the farmer\'s name changes, not a second head row', () => {
        const head = { first_name: 'Abebe', last_name: 'Tadesse', birth_date: '1980-02-01', is_head: true, internal_record_id: 'm1', edit_action: 'NO_CHANGE' };
        const edited = form({ is_household_head: true, last_name: 'Tadesse Bekele' });
        const rows = rowsWithFarmerHead(edited, [head, spouse], head);
        expect(rows).toHaveLength(2);
        expect(rows![0]).toMatchObject({ internal_record_id: 'm1', last_name: 'Tadesse Bekele', edit_action: 'UPDATE' });
    });

    it('follows the farmer\'s row through name edits in a widget store (the duplicate member bug)', () => {
        const head = { first_name: 'Abebe', last_name: 'Tadesse', birth_date: '1980-02-01', is_head: true, internal_record_id: 'm1', edit_action: 'NO_CHANGE' };
        const store = createWidgetStore();
        store.dispatch(setValues(form({ is_household_head: true }, [head, spouse])));
        const remove = installFarmerHead(screen(true), store as never);
        store.dispatch(setValues(form({ is_household_head: true, last_name: 'Tadesse Bekele' }, [head, spouse])));
        const rows = getValueByPath(store.getState().widget.values, MEMBERS_PATH) as Record<string, unknown>[];
        expect(rows).toHaveLength(2);
        expect(rows[0]).toMatchObject({ internal_record_id: 'm1', last_name: 'Tadesse Bekele', edit_action: 'UPDATE' });
        remove();
    });

    it('never overwrites another person\'s head row when the answer becomes Yes', () => {
        const other = { first_name: 'Almaz', last_name: 'Bekele', birth_date: '1970-01-01', is_head: true, internal_record_id: 'm9', edit_action: 'NO_CHANGE' };
        const rows = rowsWithFarmerHead(form({ is_household_head: true }), [other]);
        expect(rows).toHaveLength(2);
        expect(rows![0]).toMatchObject({ first_name: 'Abebe', edit_action: 'ADD' });
        expect(rows![1]).toBe(other);
        const store = createWidgetStore();
        store.dispatch(setValues(form({ is_household_head: false }, [other])));
        const remove = installFarmerHead(screen(true), store as never);
        store.dispatch(setValues(form({ is_household_head: true }, [other])));
        const stored = getValueByPath(store.getState().widget.values, MEMBERS_PATH) as Record<string, unknown>[];
        expect(stored.find((row) => row.internal_record_id === 'm9')).toBe(other);
        remove();
    });

    it('does not take a head row it never saw as the farmer\'s, even when the farmer\'s name was edited', () => {
        const head = { first_name: 'Abebe', last_name: 'Tadesse', birth_date: '1980-02-01', is_head: true, internal_record_id: 'm1', edit_action: 'NO_CHANGE' };
        const rows = rowsWithFarmerHead(form({ is_household_head: true, last_name: 'Tadesse Bekele' }), [head, spouse]);
        expect(rows![0]).toMatchObject({ last_name: 'Tadesse Bekele', edit_action: 'ADD' });
        expect(rows![1]).toBe(head);
    });

    it('never marks another household\'s head row DELETE when an existing household is picked on Yes', () => {
        const other = { first_name: 'Almaz', last_name: 'Bekele', birth_date: '1970-01-01', is_head: true, internal_record_id: 'm9', link_internal_record_id: 'h2', edit_action: 'NO_CHANGE' };
        const picked = form({ is_household_head: true, link_internal_record_id: 'h2' }, [other], { internal_record_id: 'h1' });
        expect(rowsWithFarmerHead(picked, [other])).toBeNull();
        expect(rowsWithFarmerHead(picked, [other], null)).toBeNull();
        const store = createWidgetStore();
        store.dispatch(setValues(picked));
        const remove = installFarmerHead(screen(true), store as never);
        expect(getValueByPath(store.getState().widget.values, MEMBERS_PATH)).toEqual([other]);
        remove();
    });

    it('does not take another member\'s head row on No', () => {
        const head = { first_name: 'Almaz', last_name: 'Bekele', birth_date: '1970-01-01', is_head: true, internal_record_id: 'm1', edit_action: 'NO_CHANGE' };
        expect(rowsWithFarmerHead(form({ is_household_head: false }), [head])).toBeNull();
    });

    it('marks the farmer listed as an ordinary member as the head instead of adding a second row', () => {
        const listed = { first_name: 'abebe', last_name: 'TADESSE', birth_date: '1980-02-01', is_head: false, relationship_to_the_head: 'SELF' };
        const rows = rowsWithFarmerHead(form({ is_household_head: true }), [listed, spouse]);
        expect(rows).toHaveLength(2);
        expect(rows![0]).toMatchObject({ is_head: true, relationship_to_the_head: null });
    });

    it('finds the head row of a farmer known by age only by name', () => {
        const values = form({ is_household_head: true, birth_date: null, estimated_age: 40 });
        const head = { first_name: 'Abebe', middle_name: 'Kebede', last_name: 'Tadesse', gender: 'MALE', estimated_age: 40, is_head: true, internal_record_id: 'm1' };
        expect(rowsWithFarmerHead(values, [head, spouse])).toBeNull();
    });

    it('takes the head row out on No, and leaves another head the officer entered', () => {
        const added = rowsWithFarmerHead(form({ is_household_head: true }), [spouse])!;
        expect(rowsWithFarmerHead(form({ is_household_head: false }), added)).toEqual([spouse]);
        const saved = [{ ...added[0], internal_record_id: 'm1', edit_action: 'NO_CHANGE' }, spouse];
        expect(rowsWithFarmerHead(form({ is_household_head: false }), saved)![0]).toMatchObject({ edit_action: 'DELETE' });
        const otherHead = { ...spouse, is_head: true, relationship_to_the_head: null };
        expect(rowsWithFarmerHead(form({ is_household_head: false }), [otherHead])).toBeNull();
    });

    it('does nothing for an existing household, an unanswered question or an unnamed farmer', () => {
        expect(rowsWithFarmerHead(form({ is_household_head: true, link_internal_record_id: 'h1' }), [spouse])).toBeNull();
        expect(rowsWithFarmerHead(form({ is_household_head: null }), [spouse])).toBeNull();
        expect(rowsWithFarmerHead(form({ is_household_head: true, first_name: '' }), [spouse])).toBeNull();
    });

    // A saved or submitted record: the farmer is linked to the household entered in the same form.
    it('keeps the head row when the link is the household of this form', () => {
        const head = { ...rowsWithFarmerHead(form({ is_household_head: true }), [])![0], internal_record_id: 'm1', edit_action: undefined };
        const values = form({ is_household_head: true, link_internal_record_id: 'h1' }, [head], { internal_record_id: 'h1' });
        expect(rowsWithFarmerHead(values, [head])).toBeNull();
    });

    it('keeps the head row when its own link is the farmer link', () => {
        const head = {
            ...rowsWithFarmerHead(form({ is_household_head: true }), [])![0],
            internal_record_id: 'm1', link_internal_record_id: 'h1', edit_action: undefined,
        };
        expect(rowsWithFarmerHead(form({ is_household_head: true, link_internal_record_id: 'h1' }), [head])).toBeNull();
    });

    it('takes the head row out when another household is picked', () => {
        const head = {
            ...rowsWithFarmerHead(form({ is_household_head: true }), [])![0],
            internal_record_id: 'm1', link_internal_record_id: 'h1', edit_action: undefined,
        };
        const values = form({ is_household_head: true, link_internal_record_id: 'h2' }, [head], { internal_record_id: 'h1' });
        expect(rowsWithFarmerHead(values, [head])![0]).toMatchObject({ edit_action: 'DELETE' });
    });

    it('keeps the farmer row in a widget store on the intake form', () => {
        const store = createWidgetStore();
        store.dispatch(setValues(form({ is_household_head: true }, [spouse])));
        const remove = installFarmerHead(screen(true), store as never);
        const rows = getValueByPath(store.getState().widget.values, MEMBERS_PATH) as Record<string, unknown>[];
        expect(rows.map((row) => row.first_name)).toEqual(['Abebe', 'Almaz']);
        remove();
    });

    it('leaves the members table of a registered record or change request alone', () => {
        const store = createWidgetStore();
        const head = { first_name: 'Abebe', last_name: 'Tadesse', birth_date: '1980-02-01', is_head: true, internal_record_id: 'm1' };
        store.dispatch(setValues(form({ is_household_head: true, link_internal_record_id: 'h1' }, [head, spouse])));
        const remove = installFarmerHead(screen(false), store as never);
        const rows = getValueByPath(store.getState().widget.values, MEMBERS_PATH) as Record<string, unknown>[];
        expect(rows).toEqual([head, spouse]);
        remove();
    });
});

// Gen1 has no rule on who is listed in a household: what the server refuses, it says itself.
describe('Next on the members section', () => {
    it('goes on with no member listed', () => {
        const root = document.createElement('div');
        root.innerHTML = '<div class="intake-form-accordion-content"><div data-widget-id="members_table"></div>'
            + '<button class="intake-form-save-btn">Next</button></div>';
        document.body.appendChild(root);
        const store = createWidgetStore();
        store.dispatch(setValues(form({ is_household_head: true })));
        const remove = installNextGuard(root, store as never, t);
        const next = vi.fn();
        root.querySelector('button')!.addEventListener('click', next);
        root.querySelector('button')!.click();
        expect(next).toHaveBeenCalledTimes(1);
        remove();
        root.remove();
    });
});

describe('exclude_values', () => {
    const list = [{ value_code: 'Head' }, { value_code: 'SELF' }, { value_code: 'SPOUSE' }, { value_code: 'CHILD' }];

    it('leaves Head and SELF out and does not send the parameter', async () => {
        const handler = vi.fn(async () => list);
        const options = await withExcludedValues(handler)('attributes', 'values', 'POST',
            { attribute_id: 'RELATIONSHIP_TO_HEAD', exclude_values: ['Head', 'SELF'] });
        expect(options).toEqual([{ value_code: 'SPOUSE' }, { value_code: 'CHILD' }]);
        expect(handler).toHaveBeenCalledWith('attributes', 'values', 'POST', { attribute_id: 'RELATIONSHIP_TO_HEAD' }, undefined);
    });

    it('passes other requests through unchanged', async () => {
        const handler = vi.fn(async () => list);
        expect(await withExcludedValues(handler)('attributes', 'values', 'POST', { attribute_id: 'GENDER' })).toBe(list);
    });
});
