// Codes a select leaves out of a Master Data list, named in its metadata.
//
// A select's API data source sends its "params" to the data source handler.
// Master Data's get_attribute_values has no filter to leave a code out, so a
// widget names the codes it does not offer in params.exclude_values, for
// example the household members' relationship to the head without SELF: the
// head is never another member's answer, as on the ODK form, whose choices are
// the same list without SELF (odk/tools/build_mds_form.py). The list stays in
// Master Data; only that widget's options are narrowed. The parameter is not
// sent to the server.

type Handler = (
    service: string,
    endpoint: string,
    method: string,
    params: Record<string, any>,
    options?: { headers?: Record<string, string> },
) => Promise<any>;

const CODE_KEYS = ['value_code', 'value_id', 'value'];

function excluded(params: Record<string, any> | undefined): Set<string> {
    const raw = params?.exclude_values;
    return new Set(Array.isArray(raw) ? raw.map((code) => String(code)) : []);
}

function code(item: unknown): string | null {
    if (item === null || typeof item !== 'object') return item === null || item === undefined ? null : String(item);
    for (const key of CODE_KEYS) {
        const value = (item as Record<string, unknown>)[key];
        if (value !== undefined && value !== null) return String(value);
    }
    return null;
}

export function withExcludedValues(handler: Handler): Handler {
    return async (service, endpoint, method, params, options) => {
        const leaveOut = excluded(params);
        if (leaveOut.size === 0) return handler(service, endpoint, method, params, options);
        const sent = { ...params };
        delete sent.exclude_values;
        const result = await handler(service, endpoint, method, sent, options);
        return Array.isArray(result) ? result.filter((item) => !leaveOut.has(code(item) ?? '')) : result;
    };
}
