// G2R-642: the Ethiopian-calendar date popup (upstream MultiCalendarDatePicker,
// shared by the plain-form date widget, dialog-table Add/Edit fields and inline
// table cells) is an absolutely positioned child of its field, so any ancestor
// with overflow (dialog body, table scroller) clips it. The OAN overlay lifts
// the open popup to viewport (fixed) positioning, anchored to its button, with
// collision handling. jsdom has no layout, so rects are supplied per element.
import { createElement, type ReactNode } from 'react';
import { Provider } from 'react-redux';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import {
    MultiCalendarDatePicker,
    WidgetProvider,
    createWidgetStore,
    widgetRegistry,
} from '@openg2p/registry-widgets';
import '../overrides/src/oan/widgets/register';

const POPUP = { width: 260, height: 300 };
let anchor = { top: 100, left: 50, width: 220, height: 30 };

function rect(r: { top: number; left: number; width: number; height: number }) {
    return { ...r, x: r.left, y: r.top, right: r.left + r.width, bottom: r.top + r.height, toJSON() {} } as DOMRect;
}

beforeEach(() => {
    anchor = { top: 100, left: 50, width: 220, height: 30 };
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
        if (this.getAttribute('role') === 'dialog' && this.getAttribute('aria-label') === 'Calendar') {
            // A capped popup (max-height set) is shorter, like a real layout.
            const cap = parseFloat((this as HTMLElement).style.maxHeight);
            return rect({ top: 0, left: 0, width: POPUP.width, height: Math.min(POPUP.height, cap || Infinity) });
        }
        return rect(anchor);
    });
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1024 });
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 768 });
});
afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
});

const clip = (children: ReactNode) =>
    createElement('div', { style: { overflow: 'hidden', width: 240 }, 'data-testid': 'clip' }, children);

const picker = () =>
    createElement(MultiCalendarDatePicker, { value: '2020-01-01', calendar: 'ethiopic', onChange: () => {} });

async function openPopup() {
    fireEvent.click(screen.getAllByRole('button')[0]);
    const popup = await screen.findByRole('dialog', { name: 'Calendar' });
    await waitFor(() => expect(popup.style.position).toBe('fixed'));
    return popup;
}

describe('calendar popup placement', () => {
    it('is lifted out of a clipping ancestor with fixed positioning', async () => {
        render(clip(picker()));
        const popup = await openPopup();
        expect(popup.style.top).toBe('134px'); // below the 100+30 anchor, 4px gap
        expect(popup.style.left).toBe('50px');
        expect(Number(popup.style.zIndex)).toBeGreaterThanOrEqual(50);
    });

    it('flips above the anchor when there is no room below', async () => {
        anchor = { top: 700, left: 50, width: 220, height: 30 };
        render(clip(picker()));
        const popup = await openPopup();
        expect(popup.style.top).toBe(`${700 - 4 - POPUP.height}px`);
    });

    it('is clamped inside a narrow viewport', async () => {
        Object.defineProperty(window, 'innerWidth', { configurable: true, value: 320 });
        anchor = { top: 100, left: 200, width: 100, height: 30 };
        render(clip(picker()));
        const popup = await openPopup();
        expect(parseInt(popup.style.left, 10) + POPUP.width).toBeLessThanOrEqual(320 - 8);
        expect(parseInt(popup.style.left, 10)).toBeGreaterThanOrEqual(8);
    });

    it('follows the anchor on scroll', async () => {
        render(clip(picker()));
        const popup = await openPopup();
        anchor = { ...anchor, top: 220 };
        fireEvent.scroll(window);
        await waitFor(() => expect(popup.style.top).toBe('254px'));
    });

    it('caps its height in a short viewport and re-expands when the viewport grows', async () => {
        Object.defineProperty(window, 'innerHeight', { configurable: true, value: 200 });
        anchor = { top: 20, left: 50, width: 220, height: 30 };
        render(clip(picker()));
        const popup = await openPopup();
        expect(popup.style.maxHeight).not.toBe('');
        expect(popup.style.overflowY).toBe('auto');

        Object.defineProperty(window, 'innerHeight', { configurable: true, value: 768 });
        fireEvent(window, new Event('resize'));
        await waitFor(() => expect(popup.style.maxHeight).toBe(''));
        expect(popup.style.overflowY).toBe('');
        expect(popup.style.top).toBe('54px');
    });

    it('re-expands after a scroll moves the field into more room', async () => {
        Object.defineProperty(window, 'innerHeight', { configurable: true, value: 400 });
        anchor = { top: 170, left: 50, width: 220, height: 30 }; // 188px below, 158px above: neither fits 300
        render(clip(picker()));
        const popup = await openPopup();
        expect(popup.style.maxHeight).not.toBe('');

        anchor = { top: 20, left: 50, width: 220, height: 30 };
        fireEvent.scroll(window);
        await waitFor(() => expect(popup.style.maxHeight).toBe(''));
        expect(popup.style.top).toBe('54px');
    });

    it('is placed against the viewport inside an ancestor that makes fixed children relative to it', async () => {
        const wrap = (children: ReactNode) =>
            createElement('div', { style: { transform: 'translateZ(0)' }, 'data-testid': 'ctx' }, children);
        // The transformed ancestor sits at (30, 40); fixed offsets are relative to it.
        vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
            if (this.getAttribute('role') === 'dialog') return rect({ top: 0, left: 0, ...POPUP });
            if (this.getAttribute('data-testid') === 'ctx') return rect({ top: 40, left: 30, width: 600, height: 600 });
            return rect(anchor);
        });
        render(wrap(clip(picker())));
        const popup = await openPopup();
        expect(popup.style.top).toBe(`${134 - 40}px`);
        expect(popup.style.left).toBe(`${50 - 30}px`);
    });

    describe('with the popover API (top layer)', () => {
        const shown: HTMLElement[] = [];
        beforeEach(() => {
            shown.length = 0;
            const opened = new WeakSet<Element>();
            Object.defineProperty(HTMLElement.prototype, 'showPopover', {
                configurable: true,
                value(this: HTMLElement) {
                    opened.add(this);
                    shown.push(this);
                },
            });
            const matches = Element.prototype.matches;
            vi.spyOn(Element.prototype, 'matches').mockImplementation(function (this: Element, sel: string) {
                return sel === ':popover-open' ? opened.has(this) : matches.call(this, sel);
            });
        });
        afterEach(() => {
            delete (HTMLElement.prototype as { showPopover?: unknown }).showPopover;
        });

        it('promotes the mounted popup to a manual popover once, with the UA inset and margin reset', async () => {
            render(clip(picker()));
            const popup = await openPopup();
            expect(popup.getAttribute('popover')).toBe('manual');
            expect(shown).toEqual([popup]);
            expect(popup.style.margin).toBe('0px');
            expect(popup.style.right).toBe('auto');
            expect(popup.style.bottom).toBe('auto');

            fireEvent.scroll(window);
            fireEvent(window, new Event('resize'));
            expect(shown).toHaveLength(1);
            expect(popup.parentElement?.className).toContain('relative'); // not moved in the DOM
        });

        it('uses viewport coordinates, with no offset, under a transformed ancestor', async () => {
            vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
                if (this.getAttribute('role') === 'dialog') return rect({ top: 0, left: 0, ...POPUP });
                if (this.getAttribute('data-testid') === 'ctx') return rect({ top: 40, left: 30, width: 600, height: 600 });
                return rect(anchor);
            });
            render(createElement('div', { style: { transform: 'translateZ(0)' }, 'data-testid': 'ctx' }, clip(picker())));
            const popup = await openPopup();
            expect(shown).toEqual([popup]);
            expect(popup.style.top).toBe('134px');
            expect(popup.style.left).toBe('50px');
        });

        it('falls back to fixed placement when showPopover throws', async () => {
            Object.defineProperty(HTMLElement.prototype, 'showPopover', {
                configurable: true,
                value() {
                    throw new Error('not allowed');
                },
            });
            render(clip(picker()));
            const popup = await openPopup();
            expect(popup.hasAttribute('popover')).toBe(false);
            expect(popup.style.top).toBe('134px');
        });
    });

    it('keeps date selection and closing behaviour of the upstream picker', async () => {
        const onChange = vi.fn();
        render(clip(createElement(MultiCalendarDatePicker, { value: '', calendar: 'ethiopic', onChange })));
        const popup = await openPopup();
        const day = Array.from(popup.querySelectorAll('button')).find((b) => b.textContent === '15' && !b.disabled)!;
        fireEvent.click(day);
        expect(onChange).toHaveBeenCalledTimes(1);
        expect(onChange.mock.calls[0][0]).toMatch(/^\d{4}-\d{2}-\d{2}$/);
        expect(screen.queryByRole('dialog', { name: 'Calendar' })).toBeNull();
    });

    it('applies to the registered date widget used by plain forms and dialog fields', async () => {
        const store = createWidgetStore();
        const entry = widgetRegistry.get('date')!;
        const config = {
            'widget-id': 'd',
            widget: 'date',
            'widget-label': 'Date',
            'widget-data-path': 'd',
            'widget-data-format': { calendar: 'ethiopic' },
        };
        render(
            createElement(
                Provider as never,
                { store },
                createElement(
                    WidgetProvider as never,
                    { store, t: (k: string) => k },
                    clip(createElement(entry.component as never, { config })),
                ),
            ),
        );
        const popup = await openPopup();
        expect(popup.style.position).toBe('fixed');
    });
});

describe('Ethiopian year list', () => {
    it('names each year by the Ethiopian calendar (EC), not the Amete Alem era', async () => {
        render(clip(picker()));
        const popup = await openPopup();
        const year = popup.querySelector('select[aria-label="Year"]') as HTMLSelectElement;
        const chosen = [...year.options].find((option) => option.value === year.value);
        // 2020-01-01 is in Ethiopian year 2012.
        expect(chosen?.textContent).toBe('2012 EC');
        expect([...year.options].every((option) => /^\d+ EC$/.test(option.textContent ?? ''))).toBe(true);
    });
});
