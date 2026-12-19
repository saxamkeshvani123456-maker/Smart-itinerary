import { handleGenerateItinerary } from "@/server/bff-core-handlers";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  return handleGenerateItinerary(request, undefined, true);
}
