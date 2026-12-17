import { handleListSavedItineraries } from "@/server/bff-core-handlers";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(request: Request): Promise<Response> {
  return handleListSavedItineraries(request);
}
