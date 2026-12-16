'use client';

import { useCallback, useEffect, useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { getValueByPath, setValueByPath, setValues, useWidgetContext, type WidgetRootState } from '@openg2p/registry-widgets';

type Config = Record<string, any>;

export const UNLISTED_PLACE_WIDGET = 'oan-unlisted-place';

const LABELS: Record<string, string> = {
    woreda_not_listed: 'The woreda is not on the list',
    kebele_not_listed: 'The kebele is not on the list',
    other_woreda: 'Other woreda',
    other_kebele: 'Other kebele',
};

const filled = (value: unknown) => typeof value === 'string' ? value.trim() !== '' : value !== null && value !== undefined;

/**
 * The woreda or kebele that is not on Master Data's list, as the ODK form asks
 * it ("other", then its name typed). Under the location picker: a tick for each,
 * which opens a box for the name. The picker is then chosen down to the zone
 * (woreda not listed) or the woreda (kebele not listed). A woreda that is not
 * listed has no listed kebele either, as on the ODK form. Untick clears the name.
 *
 * Section metadata:
 *   widget: "oan-unlisted-place"
 *   widget-data-path: {woreda, kebele}  (the other_woreda and other_kebele paths)
 */
export function UnlistedPlaceWidget({ config }: { config: Config }) {
    const dispatch = useDispatch();
    const { t } = useWidgetContext();
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const paths = (config['widget-data-path'] ?? {}) as Record<string, string>;
    const woreda = paths.woreda ? getValueByPath(values, paths.woreda) : null;
    const kebele = paths.kebele ? getValueByPath(values, paths.kebele) : null;
    const [woredaTicked, setWoredaTicked] = useState(filled(woreda));
    const [kebeleTicked, setKebeleTicked] = useState(filled(kebele) || filled(woreda));

    // A record opened with a typed name shows its tick.
    useEffect(() => {
        if (filled(woreda)) {
            setWoredaTicked(true);
            setKebeleTicked(true);
        } else if (filled(kebele)) setKebeleTicked(true);
    }, [woreda, kebele]);

    const say = useCallback(
        (key: string) => {
            const fallback = LABELS[key] ?? key;
            const text = t ? t(key, { defaultValue: fallback }) : fallback;
            return !text || text === key ? fallback : text;
        },
        [t],
    );
    const save = (path: string | undefined, value: string | null) => {
        if (path) dispatch(setValues(setValueByPath({}, path, value) as never));
    };

    if (config['widget-readonly'] === true) {
        return (
            <div className="mb-[10px]">
                {filled(woreda) && <div className="text-base owt-text">{say('other_woreda')}: {String(woreda)}</div>}
                {filled(kebele) && <div className="text-base owt-text">{say('other_kebele')}: {String(kebele)}</div>}
            </div>
        );
    }

    const box = (key: 'other_woreda' | 'other_kebele', path: string | undefined, value: unknown) => (
        <input
            type="text"
            className="owt-field-input w-full mt-1 mb-2"
            aria-label={say(key)}
            placeholder={say(key)}
            maxLength={100}
            value={filled(value) ? String(value) : ''}
            onChange={(event) => save(path, event.target.value)}
        />
    );

    return (
        <div className="mb-[10px] flex flex-col gap-1">
            <label className="flex items-center gap-2 text-base owt-field-label">
                <input
                    type="checkbox"
                    checked={woredaTicked}
                    onChange={(event) => {
                        const ticked = event.target.checked;
                        setWoredaTicked(ticked);
                        if (ticked) setKebeleTicked(true);
                        else save(paths.woreda, null);
                    }}
                />
                {say('woreda_not_listed')}
            </label>
            {woredaTicked && box('other_woreda', paths.woreda, woreda)}
            <label className="flex items-center gap-2 text-base owt-field-label">
                <input
                    type="checkbox"
                    checked={kebeleTicked}
                    disabled={woredaTicked}
                    onChange={(event) => {
                        const ticked = event.target.checked;
                        setKebeleTicked(ticked);
                        if (!ticked) save(paths.kebele, null);
                    }}
                />
                {say('kebele_not_listed')}
            </label>
            {kebeleTicked && box('other_kebele', paths.kebele, kebele)}
        </div>
    );
}
