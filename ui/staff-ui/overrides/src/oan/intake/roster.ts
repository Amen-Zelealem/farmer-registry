// The farmer and household members of the intake form, as householdHead.ts reads them.

export const MEMBERS_WIDGET = 'members_table';
// Household information of the intake form (the Household register's fields).
export const HOUSEHOLD = '9055ab43-c85d-4833-bd00-ca657bb72644';
// The farmer of the intake form (the Farmer register's fields): the Household
// Head answer of the household link, and the personal details.
export const FARMER = 'a1a4d25a-1cd4-4356-abac-985a0b3c6bcd';

export type Row = Record<string, unknown>;

export function isTrue(value: unknown): boolean {
    return value === true || value === 1 || (typeof value === 'string' && ['true', 'yes', '1'].includes(value.toLowerCase()));
}

function blank(value: unknown): boolean {
    return value === null || value === undefined || (typeof value === 'string' && value.trim() === '');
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
