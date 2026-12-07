import { createElement } from 'react';
import { FileInputWidget, HeaderSectionWidget, ParentLookupWidget, widgetRegistry } from '@openg2p/registry-widgets';
import { AGE_FROM_BIRTH_DATE_WIDGET, AgeFromBirthDateWidget } from './AgeFromBirthDateWidget';
import { DOCUMENT_SLOT_VARIANT, DOCUMENTS_VARIANT, DocumentsWidget } from './DocumentsWidget';
import { EnumeratorPositionWidget } from './EnumeratorPositionWidget';
import { FAYDA_ID_WIDGET, FaydaIdWidget } from './FaydaIdWidget';
import { FileCellWidget } from './FileCellWidget';
import { FARMER_PHOTO_VARIANT, FarmerPhotoWidget } from './FarmerPhotoWidget';
import { GeoPointWidget } from './GeoPointWidget';
import { LocalNameWidget } from './LocalNameWidget';
import { PARCEL_SHAPE_VARIANT, ParcelShapeWidget } from './ParcelShapeWidget';
import { installCalendarPopupPlacement } from './calendarPopup';
import { recordWidgetConfigs } from '../intake/widgetConfigs';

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

// Dates use upstream's date widget, set to the Ethiopian calendar in metadata
// ("widget-data-format": {"calendar": "ethiopic"}, site-configuration/15_sections.sql).

// OAN's own widget types. A widget with an object "widget-data-path" saves
// every field it names (sectionSnapshot.ts), so each of these saves its pair
// or set of fields with the section. A table cell widget gets the cell value
// and onChange from the table.
widgetRegistry.register({ widget: 'oan-file-cell', component: FileCellWidget as never });
widgetRegistry.register({ widget: 'oan-geo-point', component: GeoPointWidget as never });
widgetRegistry.register({ widget: 'oan-enumerator-position', component: EnumeratorPositionWidget as never });
widgetRegistry.register({ widget: 'oan-local-name', component: LocalNameWidget as never });

// The NRLAIS parcel shape (GeoJSON) as a summary and a map; read-only. Upstream's
// table prints a cell it is not editing with toString(), whatever its widget, so
// an object shows "[object Object]"; only select, date and parent-lookup cells
// are drawn through a widget when viewed (TableWidget getDisplayValue). The shape
// column is therefore a parent-lookup with this variant, so the same widget draws
// it when viewed and when edited (site-configuration/64_parcel_shape_widget.sql). Every other
// parent-lookup is upstream's widget, unchanged.
function ParentLookupOrVariant(props: Props) {
    if (props.config['widget-variant'] === PARCEL_SHAPE_VARIANT) {
        return createElement(ParcelShapeWidget, props as never);
    }
    return createElement(ParentLookupWidget, props as never);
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

// Record every registered widget's config while it is on screen, for the
// intake Next guard (src/oan/intake/). Last, so it wraps OAN's widgets too.
recordWidgetConfigs();
