import { type ComponentType, createElement } from 'react';
import { FileInputWidget, HeaderSectionWidget, ParentLookupWidget, TextInputWidget, useBaseWidget, useWidgetContext, widgetRegistry } from '@openg2p/registry-widgets';
import { AGE_FROM_BIRTH_DATE_WIDGET, AgeFromBirthDateWidget } from './AgeFromBirthDateWidget';
import { ColumnHeadingWidget } from './ColumnHeadingWidget';
import { DOCUMENT_SLOT_VARIANT, DOCUMENTS_VARIANT, DocumentsWidget } from './DocumentsWidget';
import { EnumeratorPositionWidget } from './EnumeratorPositionWidget';
import { FAYDA_ID_WIDGET, FaydaIdWidget } from './FaydaIdWidget';
import { EthiopianTwinWidget } from './EthiopianTwinWidget';
import { FileCellWidget } from './FileCellWidget';
import { FARMER_PHOTO_VARIANT, FarmerPhotoWidget } from './FarmerPhotoWidget';
import { GeoPointWidget } from './GeoPointWidget';
import { LAND_ACTIONS_VARIANT, LandActionsWidget } from './LandActionsWidget';
import { LAND_CERTIFICATE_VARIANT, LandCertificateWidget } from './LandCertificateWidget';
import { LAND_KEBELE_VARIANT, LandKebeleWidget } from './LandKebeleWidget';
import { LocalNameWidget } from './LocalNameWidget';
import { LOCATION_OTHER_VARIANT, LocationOtherWidget } from './LocationOtherWidget';
import { PARCEL_SHAPE_VARIANT, ParcelShapeWidget } from './ParcelShapeWidget';
import { installCalendarPopupPlacement } from './calendarPopup';
import { installPanelSpacing } from './panelSpacing';
import { recordWidgetConfigs } from '../intake/widgetConfigs';

const CODED_READONLY_TEXT_VARIANT = 'oan-coded-readonly-text';

function CodedReadonlyTextWidget(props: Props) {
    const { value } = useBaseWidget({ config: props.config as never });
    const { t } = useWidgetContext();
    const prefix = String(props.config[CODED_READONLY_TEXT_VARIANT] ?? '');
    if (value === null || value === undefined || value === '' || !prefix) {
        return createElement(TextInputWidget, props as never);
    }
    const code = String(value);
    let translated = prefix + code;
    try {
        translated = t?.(prefix + code, { defaultValue: prefix + code }) ?? prefix + code;
    } catch {
        translated = prefix + code;
    }
    if (translated === prefix + code) return createElement(TextInputWidget, props as never);
    const label = String(props.config['widget-label'] ?? '');
    let shownLabel = label;
    try {
        shownLabel = t?.(label, { defaultValue: label }) ?? label;
    } catch {
        shownLabel = label;
    }
    return createElement('div', { className: 'mb-[10px] TextDisplayWidget' },
        createElement('div', { className: 'flex flex-col sm:flex-row sm:items-start' },
            shownLabel && createElement('div', {
                className: 'text-base owt-field-label font-medium md:min-w-[120px] sm:pr-4 mb-1 sm:mb-0',
                style: { fontFamily: 'Roboto, sans-serif' },
                title: shownLabel,
            }, `${shownLabel}:`),
            createElement('div', { className: 'flex-1' },
                createElement('div', { className: 'text-base owt-text font-medium', title: translated }, translated))));
}

// The farmer photo is a "header-section" widget in the section metadata, so the
// widget package leaves its "imageUrl" path out of the saved records
// (sectionFiles.ts), and is told apart by "widget-variant". It uploads its own
// photo (FarmerPhotoWidget). Every other header-section is upstream's widget,
// unchanged.
type Props = { config: Record<string, unknown> } & Record<string, unknown>;

function HeaderSectionOrVariant(props: Props) {
    if (props.config['widget-variant'] === FARMER_PHOTO_VARIANT) {
        return createElement(FarmerPhotoWidget, props);
    }
    return createElement(HeaderSectionWidget, props as never);
}

widgetRegistry.register({ widget: 'header-section', component: HeaderSectionOrVariant });

// The same for documents: the package saves a section's files only from
// widgets of type "file" (sectionFiles.ts), one file per widget. A documents
// category is several "file" widgets; the first shows the category's files and
// the others render nothing. Every other file widget is upstream's.
function FileOrVariant(props: Props) {
    const variant = props.config['widget-variant'];
    if (variant === DOCUMENTS_VARIANT) return createElement(DocumentsWidget, props as never);
    if (variant === DOCUMENT_SLOT_VARIANT) return null;
    return createElement(FileInputWidget, props as never);
}

widgetRegistry.register({ widget: 'file', component: FileOrVariant });

// Woreda (Other) and Kebele (Other) are text widgets shown when "Other" is picked at their level of the
// location (LocationOtherWidget). Every other text widget is upstream's.
function TextOrVariant(props: Props) {
    if (props.config['widget-variant'] === LOCATION_OTHER_VARIANT) return createElement(LocationOtherWidget, props as never);
    if (props.config['widget-variant'] === CODED_READONLY_TEXT_VARIANT) return createElement(CodedReadonlyTextWidget, props);
    return createElement(TextInputWidget, props as never);
}

widgetRegistry.register({ widget: 'text', component: TextOrVariant });

// Dates use upstream's date widget, set to the Gregorian calendar in metadata
// ("widget-data-format": {"calendar": "gregory"}, register-metadata/g2p_register_sections.sql).

// OAN's own widget types. A widget with an object "widget-data-path" saves
// every field it names (sectionSnapshot.ts), so each of these saves its pair
// or set of fields with the section. A table cell widget gets the cell value
// and onChange from the table.
widgetRegistry.register({ widget: 'oan-ethiopian-twin', component: EthiopianTwinWidget as never });
widgetRegistry.register({ widget: 'oan-file-cell', component: FileCellWidget as never });
widgetRegistry.register({ widget: 'oan-geo-point', component: GeoPointWidget as never });
widgetRegistry.register({ widget: 'oan-enumerator-position', component: EnumeratorPositionWidget as never });
widgetRegistry.register({ widget: 'oan-local-name', component: LocalNameWidget as never });
widgetRegistry.register({ widget: 'oan-heading', component: ColumnHeadingWidget as never });

// Lands table cells drawn in the table as well as in the row's dialog: the table
// renders a cell's widget only for "select" and "parent-lookup" columns, so these
// are parent-lookup variants. The parcel shape (View map), the certificate
// (Preview, and the file cell in the dialog), the kebele (the farmer's woreda's kebeles from Master Data)
// and the Actions column (Validate).
const PARENT_LOOKUP_VARIANTS: Record<string, ComponentType<any>> = {
    [PARCEL_SHAPE_VARIANT]: ParcelShapeWidget,
    [LAND_CERTIFICATE_VARIANT]: LandCertificateWidget,
    [LAND_KEBELE_VARIANT]: LandKebeleWidget,
    [LAND_ACTIONS_VARIANT]: LandActionsWidget,
};

function ParentLookupOrVariant(props: Props) {
    const variant = PARENT_LOOKUP_VARIANTS[String(props.config['widget-variant'] ?? '')];
    return createElement(variant ?? ParentLookupWidget, props as never);
}

widgetRegistry.register({ widget: 'parent-lookup', component: ParentLookupOrVariant });

// The estimated age, filled from the birth date (the library has no calculated fields).
widgetRegistry.register({ widget: AGE_FROM_BIRTH_DATE_WIDGET, component: AgeFromBirthDateWidget as never });
// The Fayda ID field: the library's text input, with the whitespace around a
// typed or pasted ID taken off before it is validated (G2R-595).
widgetRegistry.register({ widget: FAYDA_ID_WIDGET, component: FaydaIdWidget });

// The Ethiopian-calendar date popup is lifted out of clipping ancestors
// (G2R-642); one fix covers every date entry that renders it.
installCalendarPopupPlacement();

// Space between the tables stacked in one section (panelSpacing.ts).
installPanelSpacing();

// Record every registered widget's config while it is on screen, for the
// intake Next guard (src/oan/intake/). Last, so it wraps OAN's widgets too.
recordWidgetConfigs();
