import { handleUploadManualImage } from "@/server/bff-manual-handlers";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function POST(
  request: Request,
  context: { params: Promise<{ galleryId: string }> },
): Promise<Response> {
  const { galleryId } = await context.params;
  return handleUploadManualImage(request, galleryId);
}
