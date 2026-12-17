import { handleSimpleGet } from "@/server/bff-core-handlers";
import { ALLOWED_UPSTREAM_PATHS } from "@/server/bff-spec";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(request: Request): Promise<Response> {
  return handleSimpleGet(
    request,
    ALLOWED_UPSTREAM_PATHS.databaseStatus,
    "/api/bff/status/database",
  );
}
