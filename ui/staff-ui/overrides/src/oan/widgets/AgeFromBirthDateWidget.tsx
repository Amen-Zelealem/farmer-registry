'use client';

import { useEffect, useRef } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { getValueByPath, setValueByPath, setValues, type WidgetRootState } from '@openg2p/registry-widgets';

type Config = Record<string, any>;

export const AGE_FROM_BIRTH_DATE_WIDGET = 'oan-age-from-birth-date';

function blank(value: unknown): boolean {
    return value === null || value === undefined || (typeof value === 'string' && value.trim() === '');
}

/** A birth date as YYYY-MM-DD, from an ISO value or DD/MM/YYYY; null when unreadable. */
export function isoDay(value: unknown): string | null {
    const raw = blank(value) ? '' : String(value).trim();
    const iso = /^(\d{4})-(\d{2})-(\d{2})/.exec(raw);
    if (iso) return `${iso[1]}-${iso[2]}-${iso[3]}`;
    const dmy = /^(\d{2})\/(\d{2})\/(\d{4})/.exec(raw);
    return dmy ? `${dmy[3]}-${dmy[2]}-${dmy[1]}` : null;
}

/**
 * Completed years from the birth date to today (the day of the month counts,
 * so the age goes up on the birthday). Null for a date that is not a real day
 * or is after today.
 */
export function completedYears(birthDay: string, today: Date): number | null {
    const [year, month, day] = birthDay.split('-').map(Number);
    const born = new Date(year, month - 1, day);
    if (born.getFullYear() !== year || born.getMonth() !== month - 1 || born.getDate() !== day) return null;
    let years = today.getFullYear() - year;
    if (today.getMonth() < month - 1 || (today.getMonth() === month - 1 && today.getDate() < day)) years -= 1;
    return years >= 0 ? years : null;
}

/**
 * Fills the estimated age from the birth date. Renders nothing.
 *
 * The widget library has no calculated fields: its rules show, hide, enable,
 * disable or require a widget, they do not set a value. Upstream's estimated
 * age is disabled once there is a birth date, so it stayed empty. This widget
 * sits in the same section and writes the age in completed years whenever the
 * birth date is picked or changed, and when a record with a birth date but no
 * age is opened. An age already on a record that was opened is left as it is
 * until the birth date changes. When the birth date is cleared, an age this
 * widget wrote is cleared with it, so the field opens empty for a typed age.
 * The server still checks the age against the birth date
 * (g2p_register_domain_service_farmer._validate_estimated_age).
 *
 * Section metadata (register-metadata/g2p_register_sections.sql):
 *   widget: "oan-age-from-birth-date"
 *   widget-data-path: {birthDate, age}  (the two fields' paths)
 */
export function AgeFromBirthDateWidget({ config }: { config: Config }) {
    const dispatch = useDispatch();
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const paths = (config['widget-data-path'] ?? {}) as Record<string, string>;
    const birthPath = String(paths.birthDate ?? '');
    const agePath = String(paths.age ?? '');
    const birthDay = birthPath ? isoDay(getValueByPath(values, birthPath)) : null;
    const age = agePath ? getValueByPath(values, agePath) : null;
    // The birth date last seen, and the age this widget wrote for it.
    const seen = useRef<{ birthDay: string | null; written: number | null } | null>(null);

    useEffect(() => {
        if (!birthPath || !agePath || config['widget-readonly'] === true) return;
        const previous = seen.current;
        const changed = previous !== null && previous.birthDay !== birthDay;
        let written = previous?.written ?? null;
        const save = (value: number | null) => {
            dispatch(setValues(setValueByPath({}, agePath, value) as never));
            written = value;
        };
        if (birthDay) {
            const years = completedYears(birthDay, new Date());
            if (years !== null && (blank(age) || (changed && Number(age) !== years))) save(years);
        } else if (changed && written !== null && !blank(age) && Number(age) === written) {
            save(null);
        }
        seen.current = { birthDay, written };
    }, [age, agePath, birthDay, birthPath, config, dispatch]);

    return null;
}
