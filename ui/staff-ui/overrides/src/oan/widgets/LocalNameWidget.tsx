'use client';

import { useEffect } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { getValueByPath, setValueByPath, setValues, type WidgetRootState } from '@openg2p/registry-widgets';

type Config = Record<string, any>;

/**
 * Keeps the farmer's own-language name in step with their language. Renders
 * nothing.
 *
 * Fayda gives the name in Amharic. The server fills it in as the farmer's
 * own-language name when that language is Amharic or not chosen yet, and
 * marks it as Fayda's, which locks the name fields. When the staff then choose
 * another language, Fayda's Amharic name is not the farmer's name in that
 * language: this clears it and the mark, so the fields open for typing.
 *
 * The farmer's language is the first of languagePaths that is filled: the
 * Local Language, else the mother tongue, as the ODK form asks them (the
 * server keeps language_spoken the same way). Its object data path saves the
 * mark with the section.
 *
 * Section metadata:
 *   widget: "oan-local-name"
 *   widget-data-path: {marker}  (the "name is Fayda's" field)
 *   widget-data-options: {languagePaths (or one languagePath), language (Fayda's), fields (the name paths)}
 */
export function LocalNameWidget({ config }: { config: Config }) {
    const dispatch = useDispatch();
    const values = useSelector((state: WidgetRootState) => state.widget.values);
    const marker = String((config['widget-data-path'] ?? {}).marker ?? '');
    const options = (config['widget-data-options'] ?? {}) as Record<string, any>;
    const paths = (options.languagePaths ?? [options.languagePath]) as unknown[];
    const language = paths
        .map((path) => getValueByPath(values, String(path ?? '')) as string | undefined)
        .find((value) => typeof value === 'string' && value.trim() !== '');
    const fromFayda = marker ? getValueByPath(values, marker) === true : false;

    useEffect(() => {
        if (!marker || !fromFayda || !language || language === options.language) return;
        let patch: Record<string, unknown> = setValueByPath({}, marker, false);
        for (const path of (options.fields ?? []) as string[]) patch = setValueByPath(patch, path, null);
        dispatch(setValues(patch as never));
    }, [dispatch, fromFayda, language, marker, options.fields, options.language]);

    return null;
}
