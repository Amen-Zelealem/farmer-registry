'use client';

import { useEffect, useMemo, useRef, type ComponentProps } from 'react';
import { WidgetProvider } from '@openg2p/registry-widgets';
import { useTranslations } from 'next-intl';
import { useRuntimeConfig } from '@/context/RuntimeConfigContext';
import { dataSourceRequestHandler } from '@/shared/services';
import { brandingToWidgetTheme } from './brandingToWidgetTheme';
// OAN: registers the OAN widgets once, after the package's defaults, wherever
// registry widgets render.
import '@/oan/widgets/register';
// OAN: the intake form's Next guard and server-refusal notification
// (src/oan/intake/). Everything else in this file is upstream's.
import { installFarmerHead } from '@/oan/intake/householdHead';
import { installNextGuard } from '@/oan/intake/nextGuard';
import { SeededValues } from '@/oan/intake/seededValues';
import { installServerNotice } from '@/oan/intake/serverNotice';
import { installSubmitOnce } from '@/oan/intake/submitOnce';
import { intakeText } from '@/oan/intake/text';
import { withExcludedValues } from '@/oan/widgets/excludedValues';
import { installDateEntry } from '@/oan/widgets/dateEntry';

type RegistryWidgetProviderProps = ComponentProps<typeof WidgetProvider>;
type Store = Parameters<typeof installNextGuard>[1];

// The form whose fields a server refusal marks: the provider mounted last.
let currentStore: Store | null = null;

export function RegistryWidgetProvider({
  t,
  theme,
  dataSourceRequestHandler: handler,
  children,
  ...props
}: RegistryWidgetProviderProps) {
  const translations = useTranslations();
  const { config } = useRuntimeConfig();
  const brandingTheme = useMemo(
    () => brandingToWidgetTheme(config.branding),
    [config.branding],
  );

  // OAN: a select's "exclude_values" (widget-data-source params) leaves those
  // codes out of its options (src/oan/widgets/excludedValues.ts).
  const excluding = useMemo(
    () => withExcludedValues(handler ?? dataSourceRequestHandler),
    [handler],
  );

  // OAN: the guard listens for this provider's Next buttons only.
  const rootRef = useRef<HTMLDivElement>(null);
  const store = (props as { store?: Store }).store;
  const values = (props as { schemaData?: unknown }).schemaData;
  const translate = useMemo(() => intakeText(translations as never), [translations]);
  const translateRef = useRef(translate);
  translateRef.current = translate;
  // Wrap setError before WidgetProvider renders any registered widget.
  if (store) installDateEntry(store, undefined, translate('validation_date_full'));
  useEffect(() => {
    if (!store || !rootRef.current) return undefined;
    installDateEntry(store, rootRef.current, translateRef.current('validation_date_full'));
    currentStore = store;
    installServerNotice(() => currentStore, () => translateRef.current);
    installSubmitOnce(rootRef.current, store);
    const remove = installNextGuard(rootRef.current, store, (key) => translateRef.current(key));
    const removeHead = installFarmerHead(rootRef.current, store as never);
    return () => {
      remove();
      removeHead();
      if (currentStore === store) currentStore = null;
    };
  }, [store]);

  return (
    <WidgetProvider
      {...props}
      t={t ?? translations}
      theme={theme ?? brandingTheme}
      dataSourceRequestHandler={excluding}
    >
      <div ref={rootRef} style={{ display: 'contents' }}>
        {/* OAN: the record's values are in the store before the form mounts. */}
        <SeededValues store={store as never} values={values}>
          {children}
        </SeededValues>
      </div>
    </WidgetProvider>
  );
}
