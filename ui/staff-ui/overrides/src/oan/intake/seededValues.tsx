'use client';

import { useLayoutEffect, useState, type ReactNode } from 'react';
import { setValues } from '@openg2p/registry-widgets';

// A record's saved values, put in the form store before the form mounts.
//
// Each section takes its "unchanged" snapshot when it mounts, but the widget
// provider copies the record into the store afterwards (child effects run
// first). A draft opened from the server, such as an ODK submission, showed
// every filled section as "Modified" and Submit refused until each was saved.

type Store = { dispatch: (action: never) => unknown };

export function SeededValues({ store, values, children }: {
    store: Store | undefined;
    values: unknown;
    children: ReactNode;
}) {
    const [seeded, setSeeded] = useState(!store || !values);
    useLayoutEffect(() => {
        if (seeded) return;
        if (values) store!.dispatch(setValues(values as never) as never);
        setSeeded(true);
    }, [seeded, store, values]);
    return seeded ? <>{children}</> : null;
}
