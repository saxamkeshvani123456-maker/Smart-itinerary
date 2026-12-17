import { handleGetManualImage } from "@/server/bff-manual-handlers";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(
  request: Request,
  context: {
    params: Promise<{ galleryId: string; imageId: string; variant: string }>;
  },
): Promise<Response> {
  const { galleryId, imageId, variant } = await context.params;
  return handleGetManualImage(request, galleryId, imageId, variant);
}
