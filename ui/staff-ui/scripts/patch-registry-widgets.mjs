// Table cells of @openg2p/registry-widgets translate a single-choice code into its
// label but print a multi-select's codes as they are (machinery, water sources, ...).
// This makes multi-select cells use the same label lookup. Every edit must match
// exactly as often as stated, so a new library version fails the build here
// instead of silently losing the fix. Drop this once the library does it.
//
//   node patch-registry-widgets.mjs <path to node_modules/@openg2p/registry-widgets>
import { readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';

const MARK = '/* oan: multi-select labels */';
const CHOICE = "(widgetType === 'select' || widgetType === 'multi-select')";

// [text in the library, replacement, times it occurs]
const EDITS = [
    // The cell's text: leave a multi-select to the label component too.
    ["if (widgetType === 'select') {\n            return null; // Will be handled",
        `if ${CHOICE} {\n            return null; // Will be handled`, 1],
    ["if (widgetType === 'select')\n            return null;",
        `if ${CHOICE}\n            return null;`, 1],
    // Which cells are drawn by the label component.
    ["if (widgetType === 'select' && displayValue === null) {",
        `if (${CHOICE} && displayValue === null) {`, 2],
    // The label component: one value or a list of them.
    [`const selectedOption = dataSourceOptions.find((option) => option.value === value || String(option.value) === String(value));
    return (jsxRuntimeExports.jsx("span", { children: selectedOption
            ? tSchema(t, selectedOption.label)
            : tSchema(t, String(value)) }));`,
        `const labels = [].concat(value).map((chosen) => {
        const option = dataSourceOptions.find((o) => String(o.value) === String(chosen));
        return tSchema(t, option ? option.label : String(chosen));
    });
    return (jsxRuntimeExports.jsx("span", { children: labels.join(', ') || '-' }));`, 2],
];

// The Ethiopian date popup's year list: the library labels each year with the
// era its Temporal polyfill gives (era 0, Amete Alem, which browsers print "AA")
// although the number is the Ethiopian calendar's (E.C.) year. It shows "2019 EC".
const ERA_MARK = '/* oan: EC year */';
const ERA_EDITS = [
    ['children: years.map((y) => (jsxRuntimeExports.jsx("option", { value: y.value, children: y.label }, y.value)))',
        `children: years.map((y) => (jsxRuntimeExports.jsx("option", { value: y.value, children: ${ERA_MARK} `
            + "String(resolvedCalendar).startsWith('ethiop') ? `${y.value} EC` : y.label }, y.value)))", 1],
];

// [marker, edits]: a file that has a patch's marker has that patch.
const PATCHES = [[MARK, EDITS], [ERA_MARK, ERA_EDITS]];

const root = process.argv[2];
if (!root) throw new Error('usage: patch-registry-widgets.mjs <registry-widgets directory>');

for (const name of ['dist/index.js', 'dist/index.esm.js']) {
    const file = path.join(root, name);
    let text = readFileSync(file, 'utf8');
    for (const [mark, edits] of PATCHES) {
        if (text.includes(mark)) continue;
        for (const [from, to, times] of edits) {
            const found = text.split(from).length - 1;
            if (found !== times) throw new Error(`${name}: expected ${times} of ${JSON.stringify(from.slice(0, 60))}, found ${found}`);
            text = text.split(from).join(to);
        }
        if (mark === MARK) text = `${MARK}\n${text}`;
        console.log(`patched ${name}: ${mark}`);
    }
    writeFileSync(file, text);
}
