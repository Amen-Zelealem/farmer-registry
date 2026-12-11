import { getWidgetValue } from '@openg2p/registry-widgets';
import { widgetConfig } from './widgetConfigs';

// The household roster on the members section's Next, not only on Submit.
//
// The server checks the roster when the submission is finalized
// (household_submission_validation.validate_household_roster): members entered,
// no more than the household size, exactly one head, a relationship for every
// other member, and no more than the male/female counts (not every member has to
// be entered). Those rules span two sections
// (Household information and Household members), so no field rule catches them
// and the officer used to learn of them only on Submit. The same rules run here,
// in the same order, with the same words the officer sees from the server
// (upstream_messages.py), so Next on the members section stops on the spot.

type Translate = (key: string) => string;

export const MEMBERS_WIDGET = 'members_table';
// Household information of the intake form (the Household register's fields).
const HOUSEHOLD = '9055ab43-c85d-4833-bd00-ca657bb72644';
// The farmer of the intake form (the Farmer register's fields): the Household
// Head answer of the household link, and the personal details.
export const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';
const COUNT_FIELDS = {
    size: 'size_of_group',
    male: 'number_of_male_members',
    female: 'number_of_female_members',
} as const;

export type Row = Record<string, unknown>;

function count(values: Record<string, unknown>, field: string): number | null {
    const config = widgetConfig(field);
    const path = (config?.['widget-data-path'] as string | undefined) ?? `${HOUSEHOLD}.${field}`;
    const value = getWidgetValue(values, path as never, field);
    if (value === null || value === undefined || value === '') return null;
    const number = Number(value);
    return Number.isInteger(number) ? number : null;
}

export function isTrue(value: unknown): boolean {
    return value === true || value === 1 || (typeof value === 'string' && ['true', 'yes', '1'].includes(value.toLowerCase()));
}

function blank(value: unknown): boolean {
    return value === null || value === undefined || (typeof value === 'string' && value.trim() === '');
}

function fill(template: string, params: Record<string, string | number>): string {
    return template.replace(/\{(\w+)\}/g, (_, key: string) => String(params[key] ?? ''));
}

function text(value: unknown): string {
    return blank(value) ? '' : String(value).normalize('NFKC').split(/\s+/).filter(Boolean).join(' ').toLowerCase();
}

/** A birth date as YYYY-MM-DD, from an ISO value or DD/MM/YYYY; '' when unreadable. */
function day(value: unknown): string {
    const raw = blank(value) ? '' : String(value).trim();
    const iso = /^(\d{4})-(\d{2})-(\d{2})/.exec(raw);
    if (iso) return `${iso[1]}-${iso[2]}-${iso[3]}`;
    const dmy = /^(\d{2})\/(\d{2})\/(\d{4})/.exec(raw);
    return dmy ? `${dmy[3]}-${dmy[2]}-${dmy[1]}` : '';
}

/** First name, last name and birth date (the server's household_roster_head.person_key); null unless all three. */
export function personKey(person: Row): string | null {
    const first = text(person.first_name);
    const last = text(person.last_name);
    const born = day(person.birth_date);
    return first && last && born ? `${first}|${last}|${born}` : null;
}

function fullName(person: Row): string {
    return ['first_name', 'middle_name', 'last_name']
        .map((key) => (blank(person[key]) ? '' : String(person[key]).trim()))
        .filter(Boolean)
        .join(' ');
}

function farmerField(values: Record<string, unknown>, field: string): unknown {
    return getWidgetValue(values, `${FARMER}.${field}` as never, field);
}

/**
 * The head marked among the members against the farmer's Household Head
 * answer (household_intake.member_head_problems on the server): answered Yes,
 * only the farmer's own row may be the head; answered No, the farmer's row may
 * not be. The farmer's row is the one with the farmer's first name, last name
 * and birth date. Nothing is said while the answer or those details are missing.
 */
export function headProblem(values: Record<string, unknown>, members: Row[], t: Translate): string | null {
    const answer = farmerField(values, 'is_household_head');
    if (answer === null || answer === undefined || answer === '') return null;
    const farmer: Row = {
        first_name: farmerField(values, 'first_name'),
        middle_name: farmerField(values, 'middle_name'),
        last_name: farmerField(values, 'last_name'),
        birth_date: farmerField(values, 'birth_date'),
    };
    const farmerKey = personKey(farmer);
    if (!farmerKey) return null;
    const name = fullName(farmer);
    const farmerIsHead = isTrue(answer);
    for (const row of members) {
        if (!isTrue(row.is_head)) continue;
        const isFarmer = personKey(row) === farmerKey;
        if (farmerIsHead && !isFarmer) {
            return fill(t('oan_roster_head_not_farmer'), { member: fullName(row) || t('oan_roster_another_member'), farmer: name });
        }
        if (!farmerIsHead && isFarmer) return fill(t('oan_roster_head_farmer_said_no'), { farmer: name });
    }
    return null;
}

/** The members rows the officer has entered (rows marked for deletion left out). */
export function memberRows(values: Record<string, unknown>): Row[] {
    const config = widgetConfig(MEMBERS_WIDGET);
    if (!config) return [];
    const rows = getWidgetValue(values, config['widget-data-path'] as never, MEMBERS_WIDGET);
    return (Array.isArray(rows) ? rows : []).filter((row: Row) => row && row.edit_action !== 'DELETE');
}

/** The first roster problem, worded as the server words it, or null. */
export function rosterProblem(values: Record<string, unknown>, t: Translate): string | null {
    const members = memberRows(values);
    const size = count(values, COUNT_FIELDS.size);
    if (members.length === 0) {
        // `expected` stays so a translation written with it renders.
        return fill(t('oan_roster_none'), { expected: '' });
    }
    if (size !== null && members.length > size) {
        return fill(t('oan_roster_count'), { entered: members.length, size });
    }
    // Before the head count, so a member wrongly marked as the head is named.
    const head = headProblem(values, members, t);
    if (head) return head;
    const heads = members.filter((row) => isTrue(row.is_head)).length;
    if (heads === 0) return t('oan_roster_no_head');
    if (heads > 1) return t('oan_roster_two_heads');
    if (members.some((row) => !isTrue(row.is_head) && blank(row.relationship_to_the_head))) {
        return t('oan_roster_relationship');
    }
    // Self is the head's own answer (the server's upstream_relationship_self).
    if (members.some((row) => !isTrue(row.is_head) && String(row.relationship_to_the_head ?? '').toUpperCase() === 'SELF')) {
        return t('oan_roster_relationship_self');
    }
    const expectedMale = count(values, COUNT_FIELDS.male);
    const expectedFemale = count(values, COUNT_FIELDS.female);
    if (expectedMale === null || expectedFemale === null) return null;
    const gender = (row: Row) => String(row.gender ?? '').toUpperCase();
    const male = members.filter((row) => gender(row) === 'MALE').length;
    const female = members.filter((row) => gender(row) === 'FEMALE').length;
    if (male > expectedMale || female > expectedFemale) {
        return fill(t('oan_roster_genders'), { male, female, expectedMale, expectedFemale });
    }
    return null;
}
