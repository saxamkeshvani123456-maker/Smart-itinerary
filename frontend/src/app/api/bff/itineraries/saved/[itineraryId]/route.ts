import {
  handleDeleteSavedItinerary,
  handleGetSavedItinerary,
} from "@/server/bff-core-handlers";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(
  request: Request,
  context: { params: Promise<{ itineraryId: string }> },
): Promise<Response> {
  const { itineraryId } = await context.params;
  return handleGetSavedItinerary(request, itineraryId);
}

export async function DELETE(
  request: Request,
  context: { params: Promise<{ itineraryId: string }> },
): Promise<Response> {
  const { itineraryId } = await context.params;
  return handleDeleteSavedItinerary(request, itineraryId);
}
