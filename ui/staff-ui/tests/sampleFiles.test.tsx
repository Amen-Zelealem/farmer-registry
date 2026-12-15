// The Import from file dialog offers the template workbook as a sample file.
import { readFileSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { sampleFileFor } from '../overrides/src/oan/intake/sampleFiles';

const REPO = resolve(__dirname, '../../..');
// The image build runs these tests without the rest of the repository.
const inRepository = existsSync(resolve(REPO, 'docker/staff-ui/Dockerfile'));

describe('sample files', () => {
    it('offers the Farmer intake template', () => {
        expect(sampleFileFor('file_import_to_farmer_intake')).toEqual({
            href: '/import-templates/farmer_intake_import_template.xlsx',
            fileName: 'farmer_intake_import_template.xlsx',
        });
    });

    it('offers nothing for a data model without one', () => {
        expect(sampleFileFor('odk_to_farmer_intake')).toBeNull();
        expect(sampleFileFor(undefined)).toBeNull();
    });

    it.skipIf(!inRepository)('names a workbook that is in the repository and copied into the image', () => {
        const sample = sampleFileFor('file_import_to_farmer_intake')!;
        expect(existsSync(resolve(REPO, 'import-templates', sample.fileName))).toBe(true);
        const dockerfile = readFileSync(resolve(REPO, 'docker/staff-ui/Dockerfile'), 'utf8');
        expect(dockerfile).toContain(`COPY import-templates/${sample.fileName} ./public/import-templates/`);
    });
});
