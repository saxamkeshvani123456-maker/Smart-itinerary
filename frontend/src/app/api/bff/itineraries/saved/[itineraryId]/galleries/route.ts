import { handleAssociateSavedGallery } from "@/server/bff-core-handlers";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function POST(
  request: Request,
  context: { params: Promise<{ itineraryId: string }> },
): Promise<Response> {
  const { itineraryId } = await context.params;
  return handleAssociateSavedGallery(request, itineraryId);
}
