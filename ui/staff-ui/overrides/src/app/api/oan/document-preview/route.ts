import { NextRequest, NextResponse } from 'next/server';
import { getBackendConfig } from '@/app/api/_lib/backend-config';
import { createBackendRequest } from '@/app/api/_lib/backend-request';
import { requireAuth } from '@/app/api/_lib/requireAuth';

export async function GET(request: NextRequest) {
    const auth = requireAuth(request);
    if (auth instanceof NextResponse) return auth;

    const documentId = String(request.nextUrl.searchParams.get('document_id') || '').trim();
    if (!documentId || documentId.length > 200) {
        return NextResponse.json({ statusText: 'document_id is required' }, { status: 400 });
    }

    const { backendApiUrl } = getBackendConfig();
    const host = request.headers.get('x-forwarded-host') || request.headers.get('host');
    const proto = request.headers.get('x-forwarded-proto') || 'http';
    const origin = request.headers.get('origin') || `${proto}://${host}`;
    const envelope = createBackendRequest(
        { request_payload: { document_ids: [documentId] } },
        origin,
    );

    let lookup: Response;
    try {
        lookup = await fetch(`${backendApiUrl.replace(/\/$/, '')}/documents/get_documents`, {
            method: 'POST',
            headers: { ...auth.backendHeaders, 'Content-Type': 'application/json' },
            body: JSON.stringify(envelope),
        });
    } catch {
        return NextResponse.json({ statusText: 'Document lookup failed' }, { status: 502 });
    }

    const body = await lookup.json().catch(() => null);
    if (!lookup.ok || body?.response_header?.response_status === 'ERROR') {
        const message = body?.response_header?.response_error_message || lookup.statusText || 'Not found';
        return NextResponse.json({ statusText: message }, { status: lookup.status || 404 });
    }

    const document = (body?.response_body?.response_payload?.documents || [])[0];
    const fileUrl = document?.presigned_url;
    if (!fileUrl) {
        return NextResponse.json({ statusText: 'Document has no download URL' }, { status: 404 });
    }

    let file: Response;
    try {
        file = await fetch(fileUrl);
    } catch {
        return NextResponse.json({ statusText: 'Document download failed' }, { status: 502 });
    }
    if (!file.ok || !file.body) {
        return NextResponse.json({ statusText: 'Document download failed' }, { status: file.status || 502 });
    }

    const contentType = document.content_type || document.mime_type || file.headers.get('content-type')
        || 'application/octet-stream';
    const filename = String(document.source_filename || document.label || 'document')
        .replace(/[\r\n"]/g, '');
    const headers = new Headers({
        'Content-Type': contentType,
        'Content-Disposition': `inline; filename="${filename}"`,
        'Cache-Control': 'private, max-age=60',
        'Content-Security-Policy': "frame-ancestors 'self'",
        'X-Frame-Options': 'SAMEORIGIN',
    });
    const length = file.headers.get('content-length');
    if (length) headers.set('Content-Length', length);

    return new NextResponse(file.body, { status: 200, headers });
}
