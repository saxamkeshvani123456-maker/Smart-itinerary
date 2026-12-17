import { handleCreateManualGallery } from "@/server/bff-manual-handlers";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function POST(request: Request): Promise<Response> {
  return handleCreateManualGallery(request);
}
