import { NextRequest } from "next/server";
import { proxyToBackend } from "@/app/api/_lib/backend-proxy";

// The Lands table's Validate button (LandActionsWidget): the staff API looks the
// land up in NRLAIS and saves the answer (nrlais/validate.py). POST {land_internal_record_id}.
export async function POST(request: NextRequest) {
	return proxyToBackend({
		req: request,
		targetEndpoint: "/oan/lands/validate",
		buildPayload: (body) => ({
			request_payload: { land_internal_record_id: String(body?.land_internal_record_id ?? "") },
		}),
	});
}
