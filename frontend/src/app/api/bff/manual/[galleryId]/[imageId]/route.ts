import { handleDeleteManualImage } from "@/server/bff-manual-handlers";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function DELETE(
  request: Request,
  context: { params: Promise<{ galleryId: string; imageId: string }> },
): Promise<Response> {
  const { galleryId, imageId } = await context.params;
  return handleDeleteManualImage(request, galleryId, imageId);
}
