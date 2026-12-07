'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { useWidgetContext } from '@openg2p/registry-widgets';

type Config = Record<string, any>;

type Props = {
    config: Config;
    value?: unknown;
};

export const PARCEL_SHAPE_VARIANT = 'oan-parcel-shape';

type Ring = [number, number][]; // [longitude, latitude], as GeoJSON
type Parcel = { kind: 'Polygon' | 'MultiPolygon'; polygons: Ring[][] };

const TILE = 256;
const DEFAULTS = {
    tileUrl: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '© OpenStreetMap contributors',
    width: 560,
    height: 380,
    padding: 32,
    minZoom: 2,
    maxZoom: 19,
};

const LABELS: Record<string, string> = {
    parcel_shape_title: 'Parcel shape (from NRLAIS)',
    parcel_shape_polygon: 'Polygon',
    parcel_shape_multipolygon: 'Multipolygon, {count} parts',
    parcel_shape_view: 'View map',
    parcel_shape_close: 'Close',
    parcel_shape_unreadable: 'Shape not readable',
};

// Web Mercator, in pixels of a world 256 * 2^zoom wide (as GeoPointWidget).
const project = (lat: number, lon: number, zoom: number) => {
    const world = TILE * 2 ** zoom;
    const sin = Math.min(Math.max(Math.sin((lat * Math.PI) / 180), -0.9999), 0.9999);
    return { x: ((lon + 180) / 360) * world, y: (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * world };
};

const isPoint = (point: unknown): point is [number, number] =>
    Array.isArray(point) && point.length >= 2 && Number.isFinite(point[0]) && Number.isFinite(point[1]);

const ring = (raw: unknown): Ring | null =>
    Array.isArray(raw) && raw.length >= 3 && raw.every(isPoint) ? raw.map((p) => [p[0], p[1]] as [number, number]) : null;

const polygon = (raw: unknown): Ring[] | null => {
    if (!Array.isArray(raw) || raw.length === 0) return null;
    const rings = raw.map(ring);
    return rings.every((r): r is Ring => r !== null) ? rings : null;
};

/**
 * The land's shape as the land service stores it: a GeoJSON Polygon or
 * MultiPolygon (shape_coordinates_json), as an object or as JSON text. A
 * Feature is accepted for its geometry. Anything else is unreadable.
 */
export function parseParcel(value: unknown): Parcel | null | 'unreadable' {
    if (value === null || value === undefined || value === '') return null;
    let data: any = value;
    if (typeof value === 'string') {
        try {
            data = JSON.parse(value);
        } catch {
            return 'unreadable';
        }
    }
    if (data?.type === 'Feature') data = data.geometry;
    if (data?.type === 'Polygon') {
        const shape = polygon(data.coordinates);
        return shape ? { kind: 'Polygon', polygons: [shape] } : 'unreadable';
    }
    if (data?.type === 'MultiPolygon' && Array.isArray(data.coordinates) && data.coordinates.length > 0) {
        const shapes = data.coordinates.map(polygon);
        return shapes.every((s: Ring[] | null) => s !== null) ? { kind: 'MultiPolygon', polygons: shapes } : 'unreadable';
    }
    return 'unreadable';
}

const bounds = (parcel: Parcel) => {
    const points = parcel.polygons.flatMap((rings) => rings[0]);
    const lons = points.map((p) => p[0]);
    const lats = points.map((p) => p[1]);
    return { west: Math.min(...lons), east: Math.max(...lons), south: Math.min(...lats), north: Math.max(...lats) };
};

/**
 * The parcel shape NRLAIS returned for a land (oan-land-api-integration). In
 * the Lands table it reads "Polygon" (or "Multipolygon, 2 parts") with a button
 * that opens the parcel drawn on OpenStreetMap. No area is shown: the land's
 * official size is its own column (land_size, unit). Read-only: the land
 * service writes the shape.
 *
 * Section metadata (a table column, site-configuration/64_parcel_shape_widget.sql):
 *   widget: "parent-lookup", widget-variant: "oan-parcel-shape" (register.ts says why)
 *   widget-data-format: {tileUrl, attribution} (optional)
 */
export function ParcelShapeWidget({ config, value }: Props) {
    const { t } = useWidgetContext();
    const [open, setOpen] = useState(false);
    const parcel = useMemo(() => parseParcel(value), [value]);

    const label = useCallback(
        (key: string, params?: Record<string, unknown>) => {
            const fallback = LABELS[key] ?? key;
            const text = t ? t(key, { defaultValue: fallback }) : fallback;
            const shown = !text || text === key ? fallback : text;
            return params ? shown.replace(/\{(\w+)\}/g, (_, name) => String(params[name] ?? '')) : shown;
        },
        [t],
    );

    if (parcel === null) return <span className="oan-parcel-empty">–</span>;
    if (parcel === 'unreadable') return <span className="oan-parcel-empty">{label('parcel_shape_unreadable')}</span>;

    const kind = parcel.kind === 'Polygon'
        ? label('parcel_shape_polygon')
        : label('parcel_shape_multipolygon', { count: parcel.polygons.length });

    return (
        <span className="oan-parcel">
            <style>{`
                .oan-parcel { display: inline-flex; align-items: center; gap: 8px; white-space: nowrap; font-size: 13px; }
                .oan-parcel button {
                    padding: 2px 10px; font-size: 12px; cursor: pointer; white-space: nowrap;
                    background: var(--owt-btn-secondary-bg, #fff); color: var(--owt-btn-secondary-color, #374151);
                    border: 1px solid var(--owt-color-primary-dark, #d1d5db); border-radius: var(--owt-btn-border-radius, 6px);
                }
            `}</style>
            <span>{kind}</span>
            <button type="button" onClick={() => setOpen(true)}>{label('parcel_shape_view')}</button>
            {open && typeof document !== 'undefined' &&
                createPortal(
                    <ParcelMap parcel={parcel} config={config} title={label('parcel_shape_title')}
                               close={label('parcel_shape_close')} onClose={() => setOpen(false)} />,
                    document.body,
                )}
        </span>
    );
}

function ParcelMap({ parcel, config, title, close, onClose }:
    { parcel: Parcel; config: Config; title: string; close: string; onClose: () => void }) {
    const format = { ...DEFAULTS, ...(config['widget-data-format'] ?? {}) };
    const width = Number(format.width);
    const height = Number(format.height);
    const box = useMemo(() => bounds(parcel), [parcel]);

    // The largest zoom at which the whole parcel fits inside the padding.
    const fitted = useMemo(() => {
        for (let zoom = Number(format.maxZoom); zoom > Number(format.minZoom); zoom--) {
            const nw = project(box.north, box.west, zoom);
            const se = project(box.south, box.east, zoom);
            if (se.x - nw.x <= width - 2 * format.padding && se.y - nw.y <= height - 2 * format.padding) return zoom;
        }
        return Number(format.minZoom);
    }, [box, format.maxZoom, format.minZoom, format.padding, height, width]);
    const [zoom, setZoom] = useState(fitted);

    useEffect(() => {
        const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose();
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [onClose]);

    const centre = project((box.north + box.south) / 2, (box.east + box.west) / 2, zoom);
    const origin = { x: centre.x - width / 2, y: centre.y - height / 2 };

    const tiles = useMemo(() => {
        const n = 2 ** zoom;
        const list: { key: string; src: string; left: number; top: number }[] = [];
        for (let ty = Math.floor(origin.y / TILE); ty <= Math.floor((origin.y + height) / TILE); ty++) {
            if (ty < 0 || ty >= n) continue;
            for (let tx = Math.floor(origin.x / TILE); tx <= Math.floor((origin.x + width) / TILE); tx++) {
                const wrapped = ((tx % n) + n) % n;
                list.push({
                    key: `${zoom}/${tx}/${ty}`,
                    src: String(format.tileUrl).replace('{z}', String(zoom)).replace('{x}', String(wrapped)).replace('{y}', String(ty)),
                    left: tx * TILE - origin.x,
                    top: ty * TILE - origin.y,
                });
            }
        }
        return list;
    }, [format.tileUrl, height, origin.x, origin.y, width, zoom]);

    const path = parcel.polygons
        .flatMap((rings) => rings)
        .map((points) => points.map(([lon, lat], i) => {
            const p = project(lat, lon, zoom);
            return `${i === 0 ? 'M' : 'L'}${(p.x - origin.x).toFixed(1)},${(p.y - origin.y).toFixed(1)}`;
        }).join(' ') + ' Z')
        .join(' ');

    return (
        <div className="oan-parcel-backdrop" role="dialog" aria-modal="true" aria-label={title} onClick={onClose}>
            <style>{`
                .oan-parcel-backdrop {
                    position: fixed; inset: 0; z-index: 1000; display: flex; align-items: center; justify-content: center;
                    background: rgba(17, 24, 39, 0.45);
                }
                .oan-parcel-dialog {
                    background: var(--owt-color-surface, #fff); border-radius: 12px; padding: 14px;
                    box-shadow: 0 10px 30px rgba(0,0,0,.25); max-width: 95vw;
                }
                .oan-parcel-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; gap: 16px; }
                .oan-parcel-head h3 { font-size: 15px; font-weight: 600; margin: 0; color: var(--owt-color-text, #111827); }
                .oan-parcel-map {
                    position: relative; overflow: hidden; border-radius: 10px; max-width: 100%;
                    border: 1px solid var(--owt-color-border, #d1d5db); background: #e5e3df;
                }
                .oan-parcel-map img { position: absolute; width: ${TILE}px; height: ${TILE}px; pointer-events: none; }
                .oan-parcel-map svg { position: absolute; left: 0; top: 0; pointer-events: none; }
                .oan-parcel-zoom { position: absolute; top: 8px; right: 8px; display: flex; flex-direction: column; gap: 4px; }
                .oan-parcel-dialog button {
                    min-width: 30px; height: 30px; padding: 0 10px; font-size: 14px; cursor: pointer;
                    border-radius: var(--owt-btn-border-radius, 6px); background: var(--owt-btn-secondary-bg, #fff);
                    color: var(--owt-btn-secondary-color, #374151); border: 1px solid var(--owt-btn-secondary-border, #d1d5db);
                }
                .oan-parcel-attr { position: absolute; right: 0; bottom: 0; padding: 1px 6px; font-size: 11px; background: rgba(255,255,255,.8); }
            `}</style>
            <div className="oan-parcel-dialog" onClick={(event) => event.stopPropagation()}>
                <div className="oan-parcel-head">
                    <h3>{title}</h3>
                    <button type="button" onClick={onClose}>{close}</button>
                </div>
                <div className="oan-parcel-map" style={{ width, height }}>
                    {tiles.map((tile) => (
                        <img key={tile.key} src={tile.src} alt="" draggable={false} style={{ left: tile.left, top: tile.top }} />
                    ))}
                    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
                        <path d={path} fillRule="evenodd" fill="var(--owt-color-primary, #ed7c22)" fillOpacity={0.25}
                              stroke="var(--owt-color-primary, #ed7c22)" strokeWidth={2.5} strokeLinejoin="round" />
                    </svg>
                    <div className="oan-parcel-zoom">
                        <button type="button" aria-label="Zoom in"
                                onClick={() => setZoom((z) => Math.min(z + 1, Number(format.maxZoom)))}>+</button>
                        <button type="button" aria-label="Zoom out"
                                onClick={() => setZoom((z) => Math.max(z - 1, Number(format.minZoom)))}>-</button>
                    </div>
                    <div className="oan-parcel-attr">{format.attribution}</div>
                </div>
            </div>
        </div>
    );
}
